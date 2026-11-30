"""Run every aggregation pipeline (*.json) under a folder and record rows returned and wall time.

Usage:
  python harness/run_pipelines.py --db tpch_s2_sf0_1 --dir workloads/espona/s2 --out results/raw/b1_loader/pipelines_s2_sf0_1.csv
Each JSON file holds {"collection": ..., "pipeline": [...]}; other keys in the file are ignored.
Read-only: nothing is written to the database.
"""

import argparse
import csv
import time
from pathlib import Path

from bson import json_util
from pymongo import MongoClient
from pymongo.errors import ExecutionTimeout, OperationFailure


def run(db, spec, timeout_s):
    """Return (status, rows, seconds). Rows are counted by draining the cursor."""
    start = time.perf_counter()
    try:
        cursor = db[spec["collection"]].aggregate(
            spec["pipeline"], allowDiskUse=True, maxTimeMS=timeout_s * 1000
        )
        status, rows = "ok", sum(1 for _ in cursor)
    except ExecutionTimeout:  # must come before OperationFailure, its parent class
        status, rows = "timeout", ""
    except OperationFailure as e:
        status, rows = f"error {e.code}", ""
    return status, rows, round(time.perf_counter() - start, 3)


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--db", required=True)
    p.add_argument("--dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--uri", default="mongodb://localhost:27017")
    p.add_argument("--timeout", type=int, default=120, help="seconds per pipeline")
    args = p.parse_args()

    db = MongoClient(args.uri)[args.db]
    db.command("ping")  # fail here, before the output file below is overwritten
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(["pipeline", "collection", "status", "rows", "seconds"])
        for path in sorted(args.dir.rglob("*.json")):
            spec = json_util.loads(
                path.read_text(encoding="utf-8-sig")
            )  # Extended JSON, e.g. {"$date": ...}
            status, rows, seconds = run(db, spec, args.timeout)
            name = path.relative_to(args.dir).as_posix()
            out.writerow([name, spec["collection"], status, rows, seconds])
            f.flush()  # keep finished rows if a later pipeline hangs
            print(f"{name:<26} {status:<8} {rows!s:>7} {seconds:9.2f} s")


if __name__ == "__main__":
    main()
