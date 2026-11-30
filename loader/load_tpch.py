"""Load TPC-H customer, orders and lineitem into MongoDB as design S2 or S3.

Usage: python loader/load_tpch.py --sf 0.1 --design s2
Layout and types: docs/tpch_layout.md. The target database is dropped first.
"""

import argparse
import time
from itertools import batched, groupby
from pathlib import Path

import duckdb
from builders import customer_doc, lineitem_doc_s2, order_doc_s2, order_doc_s3
from pymongo import MongoClient

BATCH = 10_000
DEFAULT_DATA_DIR = (
    Path(__file__).resolve().parents[2] / "tpch-data"
)  # sibling of the repo


def tpch_connection(sf, data_dir):
    """Open the cached TPC-H DuckDB file for this scale factor, generating it on first use."""
    path = data_dir / f"tpch_sf{sf:g}.duckdb"
    if not path.exists():
        # DuckDB does not create missing folders
        data_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(
            ".tmp"
        )  # renamed only after dbgen finishes, so no half-built cache
        tmp.unlink(missing_ok=True)
        with duckdb.connect(str(tmp)) as con:
            con.execute("INSTALL tpch; LOAD tpch")
            con.execute(f"CALL dbgen(sf={sf})")
        tmp.rename(path)
    return duckdb.connect(str(path), read_only=True)


def rows(con, sql):
    """Stream query results as dicts, BATCH rows at a time (never all in memory)."""
    cur = con.cursor()  # own cursor, so two streams can be read side by side
    cur.execute(sql)
    cols = [d[0] for d in cur.description]
    while chunk := cur.fetchmany(BATCH):
        for r in chunk:
            yield dict(zip(cols, r, strict=True))


def s3_orders(con):
    """Merge two key-sorted streams: each order gets the group of line items with its key."""
    orders = rows(con, "SELECT * FROM orders ORDER BY o_orderkey")
    lines = rows(con, "SELECT * FROM lineitem ORDER BY l_orderkey, l_linenumber")
    groups = groupby(lines, key=lambda r: r["l_orderkey"])
    for order in orders:
        group = next(groups, None)
        if group is None:
            raise ValueError(f"order {order['o_orderkey']} has no line items")
        yield order_doc_s3(order, group[1])  # raises ValueError if the keys drift apart
    if next(groups, None) is not None:
        raise ValueError("line items left over without an order")


def insert(coll, docs):
    n = 0
    for chunk in batched(docs, BATCH):
        coll.insert_many(chunk)
        n += len(chunk)
    return n


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--sf", type=float, required=True, help="TPC-H scale factor, e.g. 0.1"
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--uri", default="mongodb://localhost:27017")
    p.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    args = p.parse_args()

    db_name = f"tpch_{args.design}_sf{args.sf:g}".replace(".", "_")
    con = tpch_connection(args.sf, args.data_dir)
    client = MongoClient(args.uri)
    client.drop_database(db_name)
    db = client[db_name]

    start = time.perf_counter()
    insert(
        db.customer,
        map(customer_doc, rows(con, "SELECT * FROM customer ORDER BY c_custkey")),
    )
    if args.design == "s2":
        insert(
            db.orders,
            map(order_doc_s2, rows(con, "SELECT * FROM orders ORDER BY o_orderkey")),
        )
        lines = rows(con, "SELECT * FROM lineitem ORDER BY l_orderkey, l_linenumber")
        insert(db.lineitem, map(lineitem_doc_s2, lines))
    else:
        insert(db["orders-lineitem"], s3_orders(con))
    seconds = time.perf_counter() - start

    # Check: what MongoDB stored must equal what DuckDB generated.
    expected = {
        t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
        for t in ("customer", "orders", "lineitem")
    }
    if args.design == "s2":
        stored = {t: db[t].count_documents({}) for t in expected}
    else:
        embedded = db["orders-lineitem"].aggregate(
            [{"$group": {"_id": None, "n": {"$sum": {"$size": "$o_lineitems"}}}}]
        )
        stored = {
            "customer": db.customer.count_documents({}),
            "orders": db["orders-lineitem"].count_documents({}),
            "lineitem": next(embedded)["n"],
        }
    print(f"{db_name}: loaded in {seconds:.1f} s")
    for t, n in expected.items():
        print(
            f"  {t:<9} duckdb {n:>9,}  mongodb {stored[t]:>9,}  {'OK' if n == stored[t] else 'MISMATCH'}"
        )
    if stored != expected:
        raise SystemExit("count mismatch")


if __name__ == "__main__":
    main()
