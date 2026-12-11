"""Integrity test at SF 0.1: 100 invalid and 100 valid inserts per design against the validators.

Usage: python security/integrity_check.py --design s2     (after apply_validators.py)
Valid documents: the first stored documents of each collection, re-keyed by adding OFFSET to the
key so nothing clashes (the idea of harness/write_cost.py). Invalid documents: 25 per category,
each a valid document with exactly one change, chosen by a fixed rule (no randomness):
  wrong_type     one field gets a value of another BSON type          -> error 121
  missing_field  one required field is removed                        -> error 121
  out_of_range   one field breaks one range, code list or length rule -> error 121
  duplicate_key  a stored document is inserted again, unchanged       -> error 11000
Every document is inserted on its own. Everything inserted is deleted again; the document counts
before and after must be equal. Writes to results/raw/security/:
  integrity_<design>.csv  case, collection, category, changed, expected, outcome, error_code,
                          server_reason (the rule the server names), as_expected, reason_as_expected
  integrity_totals.csv    design, category, cases, as_expected, percent, reason_as_expected
  integrity_counts.csv    design, collection, before, with_valid_documents, after
"""

import argparse
import copy
from datetime import datetime

from apply_validators import OUT, collection_options, replace_rows, write_csv
from pymongo import MongoClient
from pymongo.errors import WriteError
from schemas import SCHEMAS

SF_TAG = "sf0_1"
# same as harness/write_cost.py: above every TPC-H key, still int32
OFFSET = 1_000_000_000
PER_CATEGORY = 25
VALID = {  # how many valid documents per collection (100 per design)
    "s2": {"customer": 20, "orders": 30, "lineitem": 50},
    "s3": {"customer": 20, "orders-lineitem": 80},
}
DROP = object()
BSON = {  # Python type -> BSON type name, for the description of a case
    int: "int",
    float: "double",
    str: "string",
    datetime: "date",
    dict: "object",
    list: "array",
}

# How to break each kind of range rule: keyword -> bad value (from the rule and the valid value).
RANGE_RULES = {
    "minimum": lambda rule, v: rule["minimum"] - (1 if isinstance(v, int) else 0.01),
    "maximum": lambda rule, v: rule["maximum"] + (1 if isinstance(v, int) else 0.01),
    "enum": lambda rule, v: "?",
    "pattern": lambda rule, v: "not a phone number",
    "maxLength": lambda rule, v: "x" * (rule["maxLength"] + 1),
    "minItems": lambda rule, v: [],
    "maxItems": lambda rule, v: v[:1] * (rule["maxItems"] + 1),
}


# ---- documents ----------------------------------------------------------------------------


def fields(schema, path=()):
    """(path, rule) of every field of a schema, nested ones included. A path is a tuple of
    keys; the items of an array are reached through item 0."""
    for name, rule in schema.get("properties", {}).items():
        yield (*path, name), rule
        yield from fields(rule, (*path, name))
    if "items" in schema:
        yield from fields(schema["items"], (*path, 0))


def get(doc, path):
    for key in path:
        doc = doc[key]
    return doc


def changed(doc, path, value=DROP):
    """Copy of `doc` with the value at `path` replaced, or removed when no value is given."""
    doc = copy.deepcopy(doc)
    parent = get(doc, path[:-1])
    if value is DROP:
        del parent[path[-1]]
    else:
        parent[path[-1]] = value
    return doc


def dotted(path):
    return ".".join(map(str, path))


def short(value):
    text = repr(value)
    return text if len(text) <= 40 else f"{type(value).__name__} of length {len(value)}"


def rekey(doc):
    """Copy of a stored document with OFFSET added to its key."""
    doc = copy.deepcopy(doc)
    if isinstance(doc["_id"], dict):
        doc["_id"]["l_orderkey"] += OFFSET
    else:
        doc["_id"] += OFFSET
    return doc


def invalid_cases(schemas, valid, stored):
    """The 100 invalid documents of a design, 25 per category.

    schemas {collection: schema}; valid {collection: [re-keyed valid documents]}; stored
    {collection: [stored documents]}. Each case: collection, category, path and keyword of the
    one change, `changed` (text), expected_code, base (the valid document) and doc.
    """
    every = [(c, p, rule) for c, s in schemas.items() for p, rule in fields(s)]
    pools = {
        "wrong_type": [(c, p, rule, "bsonType") for c, p, rule in every],
        # a document without _id gets a new one from the driver, so _id is not removed
        "missing_field": [
            (c, p, rule, "required") for c, p, rule in every if p != ("_id",)
        ],
        "out_of_range": [
            (c, p, rule, k) for c, p, rule in every for k in RANGE_RULES if k in rule
        ],
    }
    cases = []
    for category, pool in pools.items():
        assert len(pool) >= PER_CATEGORY, f"{category}: only {len(pool)} cases"
        for i in range(PER_CATEGORY):
            # spread the 25 cases evenly over the pool, in schema order
            coll, path, rule, keyword = pool[i * len(pool) // PER_CATEGORY]
            base = valid[coll][i % len(valid[coll])]
            value = get(base, path)
            if category == "wrong_type":  # text becomes a number, the rest becomes text
                bad = 12345 if isinstance(value, str) else str(value)
                was, now = BSON[type(value)], BSON[type(bad)]
                text = f"{dotted(path)}: {was} replaced by {now}"
            elif category == "missing_field":
                bad, text = DROP, f"{dotted(path)} removed"
            else:
                bad = RANGE_RULES[keyword](rule, value)
                text = f"{dotted(path)} = {short(bad)} ({keyword} {rule[keyword]})"
            cases.append(
                {
                    "collection": coll,
                    "category": category,
                    "path": path,
                    "keyword": keyword,
                    "changed": text,
                    "expected_code": 121,
                    "base": base,
                    "doc": changed(base, path, bad),
                }
            )
    names = list(schemas)
    for i in range(PER_CATEGORY):  # collections in turn, each time the next document
        coll = names[i % len(names)]
        base = stored[coll][i // len(names)]
        cases.append(
            {
                "collection": coll,
                "category": "duplicate_key",
                "path": ("_id",),
                "keyword": "",
                "changed": "none: a stored document inserted again with its _id",
                "expected_code": 11000,
                "base": base,
                "doc": copy.deepcopy(base),
            }
        )
    return cases


# ---- database -----------------------------------------------------------------------------


def reasons(details, prefix=""):
    """Flatten the server's explanation of a validation failure: ["field: keyword", ...]."""
    out = []
    for rule in details:
        op = rule["operatorName"]
        if op == "properties":
            for p in rule["propertiesNotSatisfied"]:
                out += reasons(p["details"], f"{prefix}{p['propertyName']}.")
        elif op == "items":
            out += reasons(rule["details"], f"{prefix}{rule['itemIndex']}.")
        elif op == "required":
            out += [f"{prefix}{name}: required" for name in rule["missingProperties"]]
        else:
            out.append(f"{prefix.rstrip('.')}: {op}")
    return out


def attempt(coll, doc):
    """Insert one document. Return (outcome, error code, server reasons)."""
    try:
        coll.insert_one(doc)
    except WriteError as e:  # includes DuplicateKeyError
        info = (e.details or {}).get("errInfo", {})
        rules = info.get("details", {}).get("schemaRulesNotSatisfied", [])
        return "rejected", e.code, reasons(rules)
    return "accepted", "", []


def remove_test_docs(db):
    """Delete every document keyed at or above OFFSET."""
    for name in db.list_collection_names():
        key = "_id.l_orderkey" if name == "lineitem" else "_id"
        db[name].delete_many({key: {"$gte": OFFSET}})


def counts(db):
    return {c: db[c].count_documents({}) for c in sorted(db.list_collection_names())}


def run(db, design):
    """Run the 200 inserts. Return (case rows, count rows)."""
    schemas = SCHEMAS[design]
    for name, schema in schemas.items():
        options = collection_options(db, name)
        if (
            options.get("validator") != {"$jsonSchema": schema}
            or options.get("validationAction") != "error"
        ):
            raise SystemExit(f"{db.name}.{name}: run apply_validators.py first")
    remove_test_docs(db)  # leftovers of an interrupted run
    before = counts(db)
    stored = {
        c: list(db[c].find().sort("_id", 1).limit(n)) for c, n in VALID[design].items()
    }
    valid = {c: [rekey(d) for d in docs] for c, docs in stored.items()}
    rows = []

    def record(coll, category, text, expected_code, expected_reason, doc):
        outcome, code, why = attempt(db[coll], doc)
        expected = ("rejected", expected_code) if expected_code else ("accepted", "")
        ok = (outcome, code) == expected
        reason_ok = ok and (not expected_reason or expected_reason in why)
        rows.append(
            {
                "case": len(rows) + 1,
                "collection": coll,
                "category": category,
                "changed": text,
                "expected": f"rejected, code {expected_code}"
                if expected_code
                else "accepted",
                "outcome": outcome,
                "error_code": code,
                "server_reason": "; ".join(why),
                "as_expected": "yes" if ok else "no",
                "reason_as_expected": "yes" if reason_ok else "no",
            }
        )
        return outcome

    try:
        for case in invalid_cases(schemas, valid, stored):
            reason = f"{dotted(case['path'])}: {case['keyword']}"
            outcome = record(
                case["collection"],
                case["category"],
                case["changed"],
                case["expected_code"],
                reason if case["keyword"] else "",
                case["doc"],
            )
            if outcome == "accepted" and case["category"] != "duplicate_key":
                # must not happen; take it out by its exact _id (it may not be re-keyed)
                db[case["collection"]].delete_one({"_id": case["doc"]["_id"]})
        for coll, docs in valid.items():
            for doc in docs:
                text = "none: re-keyed copy of a stored document"
                record(coll, "valid", text, 0, "", doc)
        during = counts(db)
    finally:
        remove_test_docs(db)
    after = counts(db)
    count_rows = [
        {
            "design": design,
            "collection": c,
            "before": before[c],
            "with_valid_documents": during[c],
            "after": after[c],
        }
        for c in before
    ]
    return rows, count_rows


def totals(design, rows):
    """One row per category, plus all invalid cases together and the valid ones."""
    invalid = [r for r in rows if r["category"] != "valid"]
    groups = {}
    for r in invalid:
        groups.setdefault(r["category"], []).append(r)
    groups["invalid (all)"] = invalid
    groups["valid"] = [r for r in rows if r["category"] == "valid"]
    out = []
    for category, group in groups.items():
        ok = sum(r["as_expected"] == "yes" for r in group)
        out.append(
            {
                "design": design,
                "category": category,
                "cases": len(group),
                "as_expected": ok,
                "percent": f"{100 * ok / len(group):.1f}",
                "reason_as_expected": sum(
                    r["reason_as_expected"] == "yes" for r in group
                ),
            }
        )
    return out


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--uri", default="mongodb://localhost:27017")
    args = p.parse_args()

    db = MongoClient(args.uri)[f"tpch_{args.design}_{SF_TAG}"]
    rows, count_rows = run(db, args.design)
    summary = totals(args.design, rows)
    write_csv(OUT / f"integrity_{args.design}.csv", rows)
    replace_rows(OUT / "integrity_totals.csv", "design", summary)
    replace_rows(OUT / "integrity_counts.csv", "design", count_rows)
    for r in summary:
        print(
            f"{r['category']:<14} {r['as_expected']:>3} of {r['cases']:>3} as expected "
            f"({r['percent']} %), server reason as expected {r['reason_as_expected']}"
        )
    for r in count_rows:
        print(
            f"{r['collection']:<16} before {r['before']}  "
            f"with valid {r['with_valid_documents']}  after {r['after']}"
        )
    if any(r["as_expected"] != r["cases"] for r in summary):
        raise SystemExit("a document was not handled as expected")
    if any(r["reason_as_expected"] != r["cases"] for r in summary):
        raise SystemExit(
            "a document was rejected, but not for the rule that was broken"
        )
    if any(r["before"] != r["after"] for r in count_rows):
        raise SystemExit("document counts changed")


if __name__ == "__main__":
    main()
