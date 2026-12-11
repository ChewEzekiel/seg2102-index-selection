"""Check the stored documents against the schemas, then switch the validators on.

Usage: python security/apply_validators.py --design s2 --sf 0.1
For every collection of the design: count the stored documents that fail the schema
({$nor: [{$jsonSchema: ...}]}). Only when that count is 0 is the validator set (collMod,
validationLevel "strict", validationAction "error"). The collection options are then read back.
Writes results/raw/security/conformance.csv (the rows of this database are replaced):
  database, collection, documents, failing, validation_level, validation_action, validator_is_schema
Ends with an error if any stored document fails: then the schema is wrong, never the data.
"""

import argparse
import csv
import sys
from pathlib import Path

from pymongo import MongoClient
from schemas import SCHEMAS

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "results/raw/security"

sys.path.insert(0, str(REPO / "harness"))
from measure import sf_tag, write_csv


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
    args = p.parse_args()

    db = MongoClient(args.uri)[f"tpch_{args.design}_{sf_tag(args.sf)}"]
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
