"""Check the stored documents against the schemas, then switch the validators on.

Usage: python security/apply_validators.py --design s2 --sf 0.1
For every collection of the design: count the stored documents that fail the schema
({$nor: [{$jsonSchema: ...}]}). Only when that count is 0 is the validator set (collMod,
validationLevel "strict", validationAction "error"). The collection options are then read back.
Writes results/raw/security/conformance.csv (the rows of this database are replaced):
  database, collection, documents, failing, validation_level, validation_action, validator_is_schema
Ends with an error if any stored document fails: then the schema is wrong, never the data.

  python security/apply_validators.py --design s2 --sf 0.1 --control
Changes nothing. Shows that the count above is not blind: with one maximum tightened on purpose
(CONTROL), the failing count must be above 0 and equal the number of documents beyond the new
limit. Writes conformance_control.csv:
  database, collection, tightened_rule, failing, documents_beyond_limit
"""

import argparse
import copy
import csv
from pathlib import Path

from pymongo import MongoClient
from schemas import SCHEMAS

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "results/raw/security"
# design -> (collection, path of a rule in its schema, tightened maximum, documents beyond it)
CONTROL = {
    "s2": ("lineitem", ("properties", "l_quantity"), 49, {"l_quantity": {"$gt": 49}}),
    "s3": (
        "orders-lineitem",
        ("properties", "o_lineitems", "items", "properties", "l_tax"),
        0.07,
        {"o_lineitems.l_tax": {"$gt": 0.07}},
    ),
}


def sf_tag(sf):
    """0.1 -> "sf0_1", as in the database names (same rule as harness/measure.py)."""
    return f"sf{sf:g}".replace(".", "_")


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)


def collection_options(db, name):
    reply = db.command("listCollections", filter={"name": name})
    return reply["cursor"]["firstBatch"][0]["options"]


def apply(db, schemas):
    """Count failing documents and set the validator of each collection; one result row each."""
    rows = []
    for name, schema in schemas.items():
        validator = {"$jsonSchema": schema}
        failing = db[name].count_documents({"$nor": [validator]})
        if failing == 0:
            db.command(
                "collMod",
                name,
                validator=validator,
                validationLevel="strict",
                validationAction="error",
            )
        options = collection_options(db, name)
        rows.append(
            {
                "database": db.name,
                "collection": name,
                "documents": db[name].count_documents({}),
                "failing": failing,
                "validation_level": options.get("validationLevel", ""),
                "validation_action": options.get("validationAction", ""),
                "validator_is_schema": "yes"
                if options.get("validator") == validator
                else "no",
            }
        )
    return rows


def control(db, design):
    """Failing count under a schema with one maximum tightened, next to the direct count."""
    name, path, limit, beyond = CONTROL[design]
    schema = copy.deepcopy(SCHEMAS[design][name])
    rule = schema
    for key in path:
        rule = rule[key]
    rule["maximum"] = limit
    return {
        "database": db.name,
        "collection": name,
        "tightened_rule": f"{path[-1]} maximum {limit}",
        "failing": db[name].count_documents({"$nor": [{"$jsonSchema": schema}]}),
        "documents_beyond_limit": db[name].count_documents(beyond),
    }


def replace_rows(path, key, rows):
    """Write `rows` into a CSV file, replacing older rows that have the same value in `key`."""
    old = []
    if path.exists():
        with path.open(newline="", encoding="utf-8") as f:
            old = [r for r in csv.DictReader(f) if r[key] != str(rows[0][key])]
    path.parent.mkdir(parents=True, exist_ok=True)
    write_csv(path, sorted([*old, *rows], key=lambda r: str(r[key])))


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--sf", type=float, required=True)
    p.add_argument("--uri", default="mongodb://localhost:27017")
    p.add_argument("--control", action="store_true", help="only run the control count")
    args = p.parse_args()

    db = MongoClient(args.uri)[f"tpch_{args.design}_{sf_tag(args.sf)}"]
    if args.control:
        row = control(db, args.design)
        replace_rows(OUT / "conformance_control.csv", "database", [row])
        print(row)
        if not 0 < row["failing"] == row["documents_beyond_limit"]:
            raise SystemExit("the control count is not as expected")
        return
    rows = apply(db, SCHEMAS[args.design])
    replace_rows(OUT / "conformance.csv", "database", rows)
    for r in rows:
        print(
            f"{r['database']}.{r['collection']:<16} {r['documents']:>9,} documents, "
            f"{r['failing']} failing, {r['validation_level']}/{r['validation_action']}"
        )
    if any(r["failing"] or r["validator_is_schema"] != "yes" for r in rows):
        raise SystemExit("stored documents fail the schema: validator not applied")


if __name__ == "__main__":
    main()
