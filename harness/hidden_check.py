"""Check that hidden indexes behave like absent ones, so a hidden block is a fair base block.

Usage: python harness/hidden_check.py --design s2 --sf 0.1
Three passes over the workload (`warmup` + `runs` per query), back to back:
  true1   base configuration, no selectable index built
  hidden  every selectable candidate built, all hidden
  true2   base configuration again (indexes dropped)
During the hidden pass no selectable index may be used: `explain` must name none in a winning
plan and the $indexStats counter of every selectable index must not move.
Writes hidden_check.csv: query, true1_s, hidden_s, true2_s (medians), explain_selectable (index
names explain picked while hidden; must be empty). Last row TOTAL: the sums, and in
explain_selectable the total rise of the selectable $indexStats counters (must be 0).
Runs go to runs.csv as "hidden_check:true1", "hidden_check:hidden", "hidden_check:true2".
"""

import argparse
import time

from benefit_matrix import index_ops, items, ixscans
from measure import (
    create_index,
    finish,
    load_candidates,
    load_workload,
    out_dir,
    power_state,
    set_hidden,
    sf_tag,
    stats,
    time_pipeline,
    to_base,
    write_csv,
    write_runs,
)
from pymongo import MongoClient


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--sf", type=float, required=True)
    p.add_argument("--uri", default="mongodb://localhost:27017")
    args = p.parse_args()

    start, power = time.perf_counter(), power_state()
    db = MongoClient(args.uri)[f"tpch_{args.design}_{sf_tag(args.sf)}"]
    folder = out_dir(args.design, args.sf)
    cands = load_candidates(args.design)
    selectable = [c for c in cands if c["role"] == "selectable"]
    names = {c["name"] for c in selectable}
    workload = load_workload(args.design)
    rows = {q: {"query": q} for q in workload}

    def timed_pass(label):
        runs = []
        for query, spec in workload.items():
            seconds, _ = time_pipeline(db, spec)
            rows[query][f"{label}_s"] = f"{stats(seconds)[0]:.6f}"
            runs += [(query, i + 1, s) for i, s in enumerate(seconds)]
        write_runs(folder / "runs.csv", f"hidden_check:{label}", runs)

    to_base(db, cands)
    timed_pass("true1")
    try:
        for c in selectable:
            create_index(db, c)
        set_hidden(db, selectable, True)
        ops_before = sum(index_ops(db, c) for c in selectable)
        timed_pass("hidden")
        ops_rise = sum(index_ops(db, c) for c in selectable) - ops_before
        for (
            query,
            spec,
        ) in workload.items():  # after the ops count: explain is not a query run
            cmd = {
                "aggregate": spec["collection"],
                "pipeline": spec["pipeline"],
                "cursor": {},
            }
            plan = db.command("explain", cmd, verbosity="queryPlanner")
            winning = [v for k, v in items(plan) if k == "winningPlan"]
            picked = sorted({s[0] for s in ixscans(winning)} & names)
            rows[query]["explain_selectable"] = ";".join(picked)
    finally:
        to_base(db, cands)
    timed_pass("true2")

    out = list(rows.values())
    total = {"query": "TOTAL", "explain_selectable": str(ops_rise)}
    for col in ("true1_s", "hidden_s", "true2_s"):
        total[col] = f"{sum(float(r[col]) for r in out):.6f}"
    cols = ["query", "true1_s", "hidden_s", "true2_s", "explain_selectable"]
    write_csv(
        folder / "hidden_check.csv", [{c: r[c] for c in cols} for r in [*out, total]]
    )
    print({c: total[c] for c in cols})
    if ops_rise or any(r["explain_selectable"] for r in out):
        raise SystemExit("a hidden index was used")
    finish(folder, "hidden_check", start, power)


if __name__ == "__main__":
    main()
