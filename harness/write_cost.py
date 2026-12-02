"""Write cost of each selectable candidate: time a fixed insert batch with and without it.

Usage: python harness/write_cost.py --design s2 --sf 0.1      (needs candidates.csv from benefit_matrix.py)
The batch is every order with o_orderkey % (1 / batch_share) = 0 and all its line items, read from
the DuckDB cache and re-keyed by adding OFFSET to the order key so nothing clashes. S2 inserts into
`orders` and `lineitem`, S3 into `orders-lineitem`. For the base configuration and for each
selectable candidate alone: insert (timed), delete (not timed), `warmup` + `runs` times.
w_s = median with the index - median with base only. An index on `customer` is not touched by the
batch, so it gets 0 without a measurement. Writes to results/raw/measurement/<design>_sf<sf>/:
  write_cost.csv   configuration, docs, median_s, mean_s, sd_s, docs_per_s  (base, base_repeat, each index)
  candidates.csv   + w_s, w_sd, docs_per_s
  write_counts.csv collection, before, after  (document counts around the whole run)
  runs.csv         + the timed inserts, configuration = "write:<name>", query = "insert_batch"
"""

import argparse
import csv
import sys
import time
from itertools import groupby
from pathlib import Path

from measure import (
    CONFIG,
    REPO,
    create_index,
    drop_index,
    load_candidates,
    log_wall,
    out_dir,
    sf_tag,
    stats,
    to_base,
    write_csv,
    write_runs,
)
from pymongo import MongoClient

sys.path.insert(0, str(REPO / "loader"))
from builders import lineitem_doc_s2, order_doc_s2, order_doc_s3
from load_tpch import DEFAULT_DATA_DIR, rows, tpch_connection

OFFSET = (
    1_000_000_000  # above every TPC-H order key up to SF 100, still a 32-bit integer
)


def build_batch(design, orders, lines):
    """{collection: documents} for the re-keyed batch. `lines` must be sorted by l_orderkey."""
    orders = [{**o, "o_orderkey": o["o_orderkey"] + OFFSET} for o in orders]
    lines = [{**x, "l_orderkey": x["l_orderkey"] + OFFSET} for x in lines]
    if design == "s2":
        return {
            "orders": [order_doc_s2(o) for o in orders],
            "lineitem": [lineitem_doc_s2(x) for x in lines],
        }
    by_order = {k: list(g) for k, g in groupby(lines, key=lambda x: x["l_orderkey"])}
    return {
        "orders-lineitem": [order_doc_s3(o, by_order[o["o_orderkey"]]) for o in orders]
    }


def read_batch(design, sf, data_dir):
    step = round(1 / CONFIG["batch_share"])
    con = tpch_connection(sf, data_dir)
    orders = rows(
        con, f"SELECT * FROM orders WHERE o_orderkey % {step} = 0 ORDER BY o_orderkey"
    )
    lines = rows(
        con,
        f"SELECT * FROM lineitem WHERE l_orderkey % {step} = 0 ORDER BY l_orderkey, l_linenumber",
    )
    return build_batch(design, list(orders), list(lines))


def delete_batch(db):
    """Remove everything the batch inserted (keys at or above OFFSET)."""
    for coll in ("orders", "orders-lineitem"):
        db[coll].delete_many({"_id": {"$gte": OFFSET}})
    db["lineitem"].delete_many({"_id.l_orderkey": {"$gte": OFFSET}})


def time_inserts(db, batch):
    """Seconds of each timed insert of the whole batch; the batch is deleted after every run."""
    seconds = []
    for i in range(CONFIG["warmup"] + CONFIG["runs"]):
        try:
            start = time.perf_counter()
            for coll, docs in batch.items():
                db[coll].insert_many(docs)
            elapsed = time.perf_counter() - start
        finally:
            delete_batch(db)
        if i >= CONFIG["warmup"]:
            seconds.append(elapsed)
    return seconds


def counts(db):
    return {c: db[c].count_documents({}) for c in sorted(db.list_collection_names())}


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--sf", type=float, required=True)
    p.add_argument("--uri", default="mongodb://localhost:27017")
    p.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    args = p.parse_args()

    start = time.perf_counter()
    db = MongoClient(args.uri)[f"tpch_{args.design}_{sf_tag(args.sf)}"]
    db.command("ping")
    folder = out_dir(args.design, args.sf)
    with (folder / "candidates.csv").open(newline="", encoding="utf-8") as f:
        cand_rows = {r["name"]: r for r in csv.DictReader(f)}
    cands = load_candidates(args.design)
    batch = read_batch(args.design, args.sf, args.data_dir)
    docs = sum(len(d) for d in batch.values())
    print({c: len(d) for c, d in batch.items()})

    to_base(db, cands)
    delete_batch(db)  # leftovers of an interrupted run
    before = counts(db)
    summary, medians = [], {}

    def measure(name):
        seconds = time_inserts(db, batch)
        median, mean, sd = stats(seconds)
        medians[name] = (median, sd)
        write_runs(
            folder / "runs.csv",
            f"write:{name}",
            [("insert_batch", i + 1, s) for i, s in enumerate(seconds)],
        )
        summary.append(
            {
                "configuration": name,
                "docs": docs,
                "median_s": f"{median:.6f}",
                "mean_s": f"{mean:.6f}",
                "sd_s": f"{sd:.6f}",
                "docs_per_s": f"{docs / median:.0f}",
            }
        )
        print(f"{name:<75} median {median:.4f} s  sd {sd:.4f}")

    measure("base")
    for cand in cands:
        row = cand_rows[cand["name"]]
        row.update(w_s="", w_sd="", docs_per_s="")
        if cand["role"] == "base":
            continue
        if (
            cand["collection"] not in batch
        ):  # e.g. customer: the batch never writes there
            row.update(w_s="0", w_sd="0")
            continue
        if row["build_s"].startswith("error"):  # could not be built (benefit_matrix.py)
            continue
        create_index(db, cand)
        try:
            measure(cand["name"])
        finally:
            drop_index(db, cand)
        median, sd = medians[cand["name"]]
        row.update(
            w_s=f"{median - medians['base'][0]:.6f}",
            w_sd=f"{sd:.6f}",
            docs_per_s=f"{docs / median:.0f}",
        )
    measure("base_repeat")  # same configuration as "base", at the end: shows the drift

    after = counts(db)
    print(f"counts before {before}  after {after}")
    write_csv(folder / "write_cost.csv", summary)
    write_csv(
        folder / "write_counts.csv",
        [{"collection": c, "before": before[c], "after": after.get(c)} for c in before],
    )
    write_csv(folder / "candidates.csv", list(cand_rows.values()))
    log_wall(folder, "write_cost", time.perf_counter() - start)
    print(f"wall time {time.perf_counter() - start:.0f} s")
    if after != before:
        raise SystemExit("document counts changed")


if __name__ == "__main__":
    main()
