"""Check that every pipeline (*.json) in a folder returns the same rows as its DuckDB query (*.sql).

Usage:
  python harness/check_answers.py --sf 0.1 --dir workloads/extended/s2
  python harness/check_answers.py --sf 0.1 --dir workloads/extended/s3 --sql-dir workloads/extended/s2
`q6_mongo_s2.json` is compared with `q6.sql`. The database is `tpch_<folder name>_sf<sf>`.
Rows are matched by column name and compared as a set (row order is ignored). Numbers are equal
when they agree to 2 decimals (MongoDB sums doubles, DuckDB sums exact decimals); dates by day.
Read-only. Exit code 1 if any pipeline differs.
"""

import argparse
import datetime
import math
import sys
from decimal import Decimal
from pathlib import Path

import duckdb
from bson import json_util
from pymongo import MongoClient

DEFAULT_DATA_DIR = (
    Path(__file__).resolve().parents[2] / "tpch-data"
)  # same as the loader


def norm(v):
    if isinstance(v, datetime.datetime):
        return v.date().isoformat()
    if isinstance(v, datetime.date):
        return v.isoformat()
    if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool):
        return float(v)
    return v


def table(rows):
    """Rows (dicts) -> (column names, row tuples), both sorted so two sources line up."""
    cols = sorted(set().union(*rows))  # a missing field is None, like a SQL NULL
    body = [tuple(norm(r.get(c)) for c in cols) for r in rows]
    # Text, dates and None decide the order first; numbers only break ties, so float noise
    # cannot pair a row with the wrong partner unless the rows differ in numbers alone.
    return cols, sorted(
        body,
        key=lambda r: (
            [str(v) for v in r if not isinstance(v, float)],
            [v for v in r if isinstance(v, float)],
        ),
    )


def same(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=0, abs_tol=0.005)
    return a == b


def diff(mongo_rows, sql_rows):
    """Return '' when the two results agree, else a short reason."""
    (mc, mr), (sc, sr) = table(mongo_rows), table(sql_rows)
    if not mr:
        return "pipeline returned no rows"
    if mc != sc:
        return f"columns differ: {mc} vs {sc}"
    if len(mr) != len(sr):
        return f"row counts differ: {len(mr)} vs {len(sr)}"
    for i, (m, s) in enumerate(zip(mr, sr, strict=True)):
        if not all(same(x, y) for x, y in zip(m, s, strict=True)):
            return f"row {i} differs: {m} vs {s}"
    return ""


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--sf", type=float, required=True)
    p.add_argument(
        "--dir",
        type=Path,
        required=True,
        help="folder of pipelines; its name is the design",
    )
    p.add_argument("--sql-dir", type=Path, help="folder of .sql files (default: --dir)")
    p.add_argument("--uri", default="mongodb://localhost:27017")
    p.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    args = p.parse_args()

    db = MongoClient(args.uri)[f"tpch_{args.dir.name}_sf{args.sf:g}".replace(".", "_")]
    db.command("ping")
    con = duckdb.connect(
        str(args.data_dir / f"tpch_sf{args.sf:g}.duckdb"), read_only=True
    )
    paths = sorted(args.dir.glob("*.json"))
    if not paths:
        sys.exit(f"no *.json pipelines in {args.dir}")
    failed = 0
    for path in paths:
        spec = json_util.loads(path.read_text(encoding="utf-8-sig"))
        sql = (args.sql_dir or args.dir) / (path.name.split("_mongo_")[0] + ".sql")
        if not sql.exists():
            failed += 1
            print(f"{path.name:<24}            DIFF: no {sql.name}")
            continue
        mongo_rows = list(
            db[spec["collection"]].aggregate(spec["pipeline"], allowDiskUse=True)
        )
        cur = con.execute(sql.read_text(encoding="utf-8"))
        cols = [d[0] for d in cur.description]
        problem = diff(
            mongo_rows, [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
        )
        failed += bool(problem)
        print(
            f"{path.name:<24} {len(mongo_rows):>4} rows  {'DIFF: ' + problem if problem else 'ok'}"
        )
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
