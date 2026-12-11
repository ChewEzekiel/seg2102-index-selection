"""Access-control test: two custom roles on the SF 0.1 databases, on a mongod with authorization on.

Usage (mongod started with --auth, see docs/security.md):
  python security/access_check.py              set up the accounts and roles, then run the test
  python security/access_check.py --shutdown   stop that mongod cleanly (as the administrator)
  python security/access_check.py --plain-check   afterwards, on the mongod without authorization:
                                               read every tpch database with no credentials
Accounts: security/users.local.yaml (git-ignored; created from users.example.yaml with generated
passwords on first use). The administrator is created through the localhost exception when the
server has no users yet. Roles (ROLES below) are defined in `admin` and cover only the two SF 0.1
databases; each role has one user.
Every operation is attempted as the role's user and logged. Allowed ones must complete; forbidden
ones must fail with Unauthorized (code 13). The forbidden ones are chosen so that, even if one got
through, it could touch only a test document or a test index (update and delete match no
document; the validator collMod sets the value it already has). The administrator then removes
the test document and test indexes; document counts, indexes and validators must be as before.
Writes to results/raw/security/:
  access_control.csv  role, operation, target, expected, outcome, error_code, result, as_expected
  access_totals.csv   role, expected, operations, as_expected, percent
  access_roles.csv    role, user, database, collection, actions  (read back from the server)
  access_state.csv    database, collection, before, after  (documents | indexes | validator)
  plain_connection.csv  database, collection, state  (--plain-check; same three values)
"""

import argparse
import secrets

import yaml
from apply_validators import OUT, REPO, collection_options, write_csv
from integrity_check import rekey, remove_test_docs
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, OperationFailure
from schemas import SCHEMAS

EXAMPLE = REPO / "security/users.example.yaml"
LOCAL = REPO / "security/users.local.yaml"
S2, S3, OTHER = "tpch_s2_sf0_1", "tpch_s3_sf0_1", "tpch_s2_sf0_3"
DATABASES = [S2, S3]  # the roles cover these and nothing else
ROLES = {  # role -> privilege actions on every collection of DATABASES
    "indexTuner": [
        "find",
        "collStats",
        "indexStats",
        "listIndexes",
        "createIndex",
        "dropIndex",
    ],
    "appWriter": ["find", "insert", "update", "remove"],
}
UNAUTHORIZED = 13
# built by the administrator: the target of the forbidden index operations
TEST_INDEX = "access_test_idx"
ROLE_INDEX = "access_test_role_idx"  # built and dropped by indexTuner
# matches nothing: a forbidden update or delete could change nothing
NO_DOC = {"_id": -1}


def operations(doc):
    """(role, operation, database, collection, expected, action) for every test operation.
    `doc` is a valid re-keyed customer document. An action gets the database, opened as the
    role's user, and returns a short result text."""
    c, ol = "customer", "orders-lineitem"
    key = {"_id": doc["_id"]}

    def find(db):
        return f"read _id {db[c].find_one({'_id': 1})['_id']}"

    def find_order(db):
        return f"read _id {db[ol].find_one({'_id': 1})['_id']}"

    def coll_stats(db):
        return f"count {db.command('collStats', c)['count']}"

    def index_stats(db):
        return f"{len(list(db[c].aggregate([{'$indexStats': {}}])))} indexes"

    def list_indexes(db):
        return " ".join(sorted(i["name"] for i in db[c].list_indexes()))

    def create_index(db):
        return f"built {db[c].create_index('c_mktsegment', name=ROLE_INDEX)}"

    def drop_own_index(db):
        db[c].drop_index(ROLE_INDEX)
        return f"dropped {ROLE_INDEX}"

    def insert(db):
        return f"inserted _id {db[c].insert_one(dict(doc)).inserted_id}"

    def update(db):
        change = {"$set": {"c_comment": "access test"}}
        return f"modified {db[c].update_one(key, change).modified_count}"

    def delete(db):
        return f"deleted {db[c].delete_one(key).deleted_count}"

    def update_nothing(db):
        return db[c].update_one(NO_DOC, {"$set": {"c_comment": "x"}})

    def delete_nothing(db):
        return db[c].delete_one(NO_DOC)

    def set_validator(
        db,
    ):  # the setting it already has: no change even if it got through
        return db.command("collMod", c, validationAction="error")

    def hide_index(db):
        return db.command("collMod", c, index={"name": TEST_INDEX, "hidden": True})

    def drop_test_index(db):
        return db[c].drop_index(TEST_INDEX)

    tuner = [
        ("find", S2, c, "completed", find),
        ("find", S3, ol, "completed", find_order),
        ("collStats", S2, c, "completed", coll_stats),
        ("aggregate $indexStats", S2, c, "completed", index_stats),
        ("listIndexes", S2, c, "completed", list_indexes),
        ("createIndex", S2, c, "completed", create_index),
        ("dropIndex", S2, c, "completed", drop_own_index),
        ("insert", S2, c, "denied", insert),
        ("update", S2, c, "denied", update_nothing),
        ("delete", S2, c, "denied", delete_nothing),
        ("collMod (validator)", S2, c, "denied", set_validator),
        ("collMod (hide index)", S2, c, "denied", hide_index),
        ("find", OTHER, c, "denied", find),
    ]
    writer = [
        ("find", S2, c, "completed", find),
        ("insert", S2, c, "completed", insert),
        ("update", S2, c, "completed", update),
        ("delete", S2, c, "completed", delete),
        ("insert", S3, c, "completed", insert),
        ("delete", S3, c, "completed", delete),
        ("createIndex", S2, c, "denied", create_index),
        ("dropIndex", S2, c, "denied", drop_test_index),
        ("collMod (validator)", S2, c, "denied", set_validator),
        ("collMod (hide index)", S2, c, "denied", hide_index),
        ("find", OTHER, c, "denied", find),
    ]
    return [("indexTuner", *op) for op in tuner] + [("appWriter", *op) for op in writer]


def attempt(db, action):
    """Run one operation. Return (outcome, error code, result text)."""
    try:
        result = action(db)
    except OperationFailure as e:
        return ("denied" if e.code == UNAUTHORIZED else "error"), e.code, ""
    return "completed", "", result if isinstance(result, str) else ""


# ---- accounts and roles ---------------------------------------------------------------------


def load_accounts():
    """{admin | role: {user, password}} from the local file; made with new passwords if absent."""
    if not LOCAL.exists():
        accounts = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
        for account in accounts.values():
            account["password"] = secrets.token_urlsafe(24)
        LOCAL.write_text(yaml.safe_dump(accounts), encoding="utf-8")
    return yaml.safe_load(LOCAL.read_text(encoding="utf-8"))


def login(uri, account):
    return MongoClient(
        uri,
        username=account["user"],
        password=account["password"],
        authSource="admin",
        serverSelectionTimeoutMS=5000,
    )


def set_up(admin, accounts):
    """Create or update the two roles and one user for each (`admin` is the admin database)."""
    for role, actions in ROLES.items():
        privileges = [
            {"resource": {"db": name, "collection": ""}, "actions": actions}
            for name in DATABASES
        ]
        exists = admin.command("rolesInfo", role)["roles"]
        command = "updateRole" if exists else "createRole"
        admin.command(command, role, privileges=privileges, roles=[])
        user = accounts[role]
        exists = admin.command("usersInfo", user["user"])["users"]
        command = "updateUser" if exists else "createUser"
        admin.command(command, user["user"], pwd=user["password"], roles=[role])


def role_rows(admin, accounts):
    """The roles and their users as the server reports them."""
    rows = []
    for role in ROLES:
        info = admin.command("rolesInfo", role, showPrivileges=True)["roles"][0]
        user = admin.command("usersInfo", accounts[role]["user"])["users"][0]
        if [r["role"] for r in user["roles"]] != [role]:
            raise SystemExit(f"{user['user']} does not have exactly the role {role}")
        for p in info["privileges"]:
            rows.append(
                {
                    "role": role,
                    "user": user["user"],
                    "database": p["resource"]["db"],
                    "collection": p["resource"]["collection"] or "(all)",
                    "actions": " ".join(sorted(p["actions"])),
                }
            )
    return rows


# ---- state of the test databases ------------------------------------------------------------


def state(client, names=DATABASES):
    """{(database, collection): "documents | indexes | validator"} of the given databases."""
    out = {}
    for name in names:
        db, schemas = client[name], SCHEMAS[name.split("_")[1]]
        for coll in sorted(db.list_collection_names()):
            options = collection_options(db, coll)
            same = options.get("validator") == {"$jsonSchema": schemas[coll]}
            out[name, coll] = (
                f"{db[coll].count_documents({})} | "
                f"{' '.join(sorted(db[coll].index_information()))} | "
                f"{options.get('validationLevel')}/{options.get('validationAction')}"
                f"{'' if same else ' (validator changed)'}"
            )
    return out


def clean_up(client):
    """Remove the test documents and test indexes, whatever happened."""
    for name in DATABASES:
        remove_test_docs(client[name])
    customer = client[S2].customer
    for index in (TEST_INDEX, ROLE_INDEX):
        if index in customer.index_information():
            customer.drop_index(index)


def totals(rows):
    groups = {}
    for r in rows:
        groups.setdefault((r["role"], r["expected"]), []).append(r)
    out = []
    for (role, expected), group in groups.items():
        ok = sum(r["as_expected"] == "yes" for r in group)
        out.append(
            {
                "role": role,
                "expected": expected,
                "operations": len(group),
                "as_expected": ok,
                "percent": f"{100 * ok / len(group):.1f}",
            }
        )
    return out


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--uri", default="mongodb://localhost:27017")
    p.add_argument("--shutdown", action="store_true", help="stop mongod and exit")
    p.add_argument(
        "--plain-check", action="store_true", help="read without credentials"
    )
    args = p.parse_args()

    if args.plain_check:  # raises Unauthorized (13) if authorization is still on
        plain = MongoClient(args.uri, serverSelectionTimeoutMS=5000)
        names = sorted(n for n in plain.list_database_names() if n.startswith("tpch_"))
        found = state(plain, names)
        write_csv(
            OUT / "plain_connection.csv",
            [
                {"database": d, "collection": c, "state": s}
                for (d, c), s in found.items()
            ],
        )
        print(
            f"no credentials: read {len(found)} collections in {len(names)} databases"
        )
        return

    if args.shutdown and not LOCAL.exists():
        raise SystemExit(
            f"{LOCAL} is missing: no administrator account to stop mongod with"
        )
    accounts = load_accounts()

    if args.shutdown:
        admin = login(args.uri, accounts["admin"]).admin
        admin.command(
            "ping"
        )  # fails loudly if mongod is not running or the login is wrong
        try:
            admin.command("shutdown")
        except ConnectionFailure:  # the server closes the connection as it stops
            pass
        print("mongod stopped")
        return

    rows = []

    def record(role, operation, database, collection, expected, outcome, code, result):
        rows.append(
            {
                "role": role,
                "operation": operation,
                "target": f"{database}.{collection}",
                "expected": "denied (code 13)" if expected == "denied" else expected,
                "outcome": outcome,
                "error_code": code,
                "result": result,
                "as_expected": "yes" if outcome == expected else "no",
            }
        )

    # 1. without credentials nothing may be read; if it can, authorization is off
    plain = MongoClient(args.uri, serverSelectionTimeoutMS=5000)
    outcome, code, _ = attempt(plain[S2], lambda db: db.customer.find_one())
    if outcome == "completed":
        raise SystemExit("authorization is off: start mongod with --auth")
    record("none (no credentials)", "find", S2, "customer", "denied", outcome, code, "")

    # 2. administrator (first user: localhost exception), then roles and users
    try:
        account = accounts["admin"]
        plain.admin.command(
            "createUser", account["user"], pwd=account["password"], roles=["root"]
        )
        print("administrator created through the localhost exception")
    except OperationFailure as e:
        if e.code != UNAUTHORIZED:  # 13 here means: the server already has users
            raise
    admin = login(args.uri, accounts["admin"])
    try:
        admin.admin.command("ping")
    except OperationFailure as e:
        raise SystemExit(
            "cannot log in as the administrator of users.local.yaml: "
            "see 'How to reproduce' in docs/security.md"
        ) from e
    set_up(admin.admin, accounts)
    write_csv(OUT / "access_roles.csv", role_rows(admin.admin, accounts))

    # 3. the operations, each as the role's user
    clean_up(admin)  # leftovers of an interrupted run
    before = state(admin)
    try:  # from here on the databases hold test objects: clean_up runs whatever happens
        admin[S2].customer.create_index("c_nationkey", name=TEST_INDEX)
        doc = rekey(admin[S2].customer.find_one({"_id": 1}))
        clients = {role: login(args.uri, accounts[role]) for role in ROLES}
        for role, operation, database, collection, expected, action in operations(doc):
            outcome, code, result = attempt(clients[role][database], action)
            record(
                role, operation, database, collection, expected, outcome, code, result
            )
    finally:
        clean_up(admin)
    after = state(admin)

    summary = totals(rows)
    write_csv(OUT / "access_control.csv", rows)
    write_csv(OUT / "access_totals.csv", summary)
    write_csv(
        OUT / "access_state.csv",
        [
            {
                "database": d,
                "collection": c,
                "before": before[d, c],
                "after": after[d, c],
            }
            for d, c in before
        ],
    )
    for r in rows:
        print(
            f"{r['role']:<22} {r['operation']:<22} {r['target']:<30} "
            f"{r['outcome']:<10} {r['error_code']!s:<3} {r['as_expected']}"
        )
    for r in summary:
        print(
            f"{r['role']:<22} {r['expected']:<17} "
            f"{r['as_expected']} of {r['operations']} ({r['percent']} %)"
        )
    if any(r["as_expected"] != "yes" for r in rows):
        raise SystemExit("an operation was not handled as expected")
    if before != after:
        raise SystemExit("the test databases are not as before")


if __name__ == "__main__":
    main()
