"""Diagnostic: does a query get slower as more indexes it does not use become visible?

Usage:
  python selectors/visible_overhead.py --design s2 --sf 0.1
Builds only the selectable indexes of one collection (default `orders`), n of them. For
k = 0 .. n the first k are visible and the rest hidden; each query (default q13 and q22, which
$lookup into `orders`) is timed in paired blocks against "all n hidden" with the harness's
paired_result. k = 0 is a base-against-base control. Two passes, k rising then falling, so a
drift of the machine does not look like an effect of k. Afterwards the database is back at base.
Writes results/raw/selection/<design>_sf<sf>/visible_overhead.csv:
  query, pass, k, added (the index that k adds), t0_median, t0_sd, t_median, t_sd, delta_s,
  above_noise, check
"""

import argparse
import sys
import time

from pymongo import MongoClient
from selection import REPO, sf_tag
from validate import keep_awake

sys.path.insert(0, str(REPO / "harness"))  # the timing rule lives in harness/measure.py
from measure import (
    create_index,
    finish,
    load_baseline_rows,
    load_candidates,
    load_workload,
    out_dir,
    paired_result,
    power_state,
    set_hidden,
    to_base,
    write_csv,
)


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--sf", type=float, required=True)
    p.add_argument("--collection", default="orders")
    p.add_argument("--queries", nargs="+", default=["q13", "q22"])
    p.add_argument("--uri", default="mongodb://localhost:27017")
    args = p.parse_args()

    keep_awake()
    start, power = time.perf_counter(), power_state()
    db = MongoClient(args.uri)[f"tpch_{args.design}_{sf_tag(args.sf)}"]
    db.command("ping")
    folder = REPO / "results/raw/selection" / f"{args.design}_{sf_tag(args.sf)}"
    folder.mkdir(parents=True, exist_ok=True)
    cands = load_candidates(args.design)
    mine = [
        c
        for c in cands
        if c["role"] == "selectable" and c["collection"] == args.collection
    ]
    workload = load_workload(args.design)
    anchor = load_baseline_rows(out_dir(args.design, args.sf))
    steps = range(len(mine) + 1)
    rows = []
    to_base(db, cands)
    try:
        for c in mine:
            create_index(db, c)
        for name, ks in (("rising", steps), ("falling", reversed(steps))):
            for k in ks:
                set_hidden(db, mine[k:], True)  # paired_result toggles only mine[:k]
                for query in args.queries:
                    fields, _, _ = paired_result(
                        db, workload[query], mine[:k], anchor.get(query)
                    )
                    rows.append(
                        {
                            "query": query,
                            "pass": name,
                            "k": k,
                            "added": mine[k - 1]["name"] if k else "",
                            **{
                                f: fields[f]
                                for f in (
                                    "t0_median",
                                    "t0_sd",
                                    "t_median",
                                    "t_sd",
                                    "delta_s",
                                    "above_noise",
                                    "check",
                                )
                            },
                        }
                    )
                    print(
                        f"{query} {name} k={k}: base {fields['t0_median']}"
                        f" with {fields['t_median']} delta {fields['delta_s']}"
                        f" {fields['above_noise']} {fields['check']}",
                        flush=True,
                    )
    finally:
        to_base(db, cands)
    finish(folder, "visible_overhead", start, power)
    write_csv(folder / "visible_overhead.csv", rows)


if __name__ == "__main__":
    main()
