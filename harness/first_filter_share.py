"""Share of a collection's documents that each pipeline's first $match keeps, and the workload weights.

Usage:
  python harness/first_filter_share.py --db tpch_s2_sf0_1 --dir workloads/frozen/s2 \
      --out results/raw/b2_workload/first_filter_s2_sf0_1.csv --weights workloads/frozen/weights_s2.csv
A pipeline that does not start with $match reads the whole collection (kept = total).
Weights file: even = 1 for every pipeline; skewed = 1 / rank, where rank 1 is the pipeline whose first
filter keeps the smallest share, ties broken by file name. With --rank-from <first_filter csv of
another design>, the shares of that file are used instead (matched on the query name before
"_mongo_"), so both designs get the same weights. Read-only on the database.
"""

import argparse
import csv
from pathlib import Path

from bson import json_util
from pymongo import MongoClient


def skewed_weights(shares):
    """{pipeline: share kept} -> {pipeline: 1 / rank}, most selective first, ties by name."""
    ranked = sorted(shares, key=lambda name: (shares[name], name))
    return {name: round(1 / rank, 4) for rank, name in enumerate(ranked, start=1)}


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([header, *rows])


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--db", required=True)
    p.add_argument("--dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--weights", type=Path, help="also write pipeline, even, skewed")
    p.add_argument("--rank-from", type=Path, help="first_filter csv to rank by")
    p.add_argument("--uri", default="mongodb://localhost:27017")
    args = p.parse_args()

    db = MongoClient(args.uri)[args.db]
    db.command("ping")
    rows, shares = [], {}
    for path in sorted(args.dir.glob("*.json")):
        spec = json_util.loads(path.read_text(encoding="utf-8-sig"))
        coll, first = db[spec["collection"]], spec["pipeline"][0]
        total = coll.count_documents({})
        kept = coll.count_documents(first["$match"]) if "$match" in first else total
        shares[path.name] = kept / total
        rows.append(
            [
                path.name,
                spec["collection"],
                next(iter(first)),
                kept,
                total,
                round(100 * kept / total, 2),
            ]
        )
        print(*rows[-1])
    write_csv(
        args.out,
        ["pipeline", "collection", "first_stage", "kept", "total", "share_pct"],
        rows,
    )
    if args.weights:
        if args.rank_from:
            with args.rank_from.open(encoding="utf-8") as f:
                other = {
                    r["pipeline"].split("_mongo_")[0]: int(r["kept"]) / int(r["total"])
                    for r in csv.DictReader(f)
                }
            shares = {name: other[name.split("_mongo_")[0]] for name in shares}
        skewed = skewed_weights(shares)
        write_csv(
            args.weights,
            ["pipeline", "even", "skewed"],
            [[n, 1, skewed[n]] for n in sorted(skewed)],
        )


if __name__ == "__main__":
    main()
