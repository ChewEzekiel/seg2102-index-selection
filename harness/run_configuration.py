"""Run the whole workload under one index configuration: base plus the indexes you name.

Usage:
  python harness/run_configuration.py --design s2 --sf 0.1 --label base
  python harness/run_configuration.py --design s2 --sf 0.1 --label all --set all
  python harness/run_configuration.py --design s2 --sf 0.1 --label minimize --set minimize
  python harness/run_configuration.py --design s2 --sf 0.1 --label greedy50 --indexes NAME [NAME ...]
Builds exactly that configuration on top of base, runs every frozen pipeline with the timing rule,
checks each result against the baseline rows, then returns the database to base. Sets: `all` =
every selectable candidate, `minimize` = the selectable candidates with in_minimize_true = true.
Writes to results/raw/measurement/<design>_sf<sf>/:
  config_<label>.csv   query, rows, hash, median_s, mean_s, sd_s, tie_at_limit, check
  configurations.csv   one row per label: indexes, size, build time, total time (even and
                       skewed weights = sum of weight x median), failed checks
  runs.csv             + the timed runs, configuration = "config:<label>"
"""

import argparse
import time

from measure import (
    create_index,
    failed,
    index_size,
    load_baseline_rows,
    load_candidates,
    load_weights,
    log_wall,
    out_dir,
    run_workload,
    sf_tag,
    to_base,
    upsert_csv,
    write_csv,
)
from pymongo import MongoClient


def pick(cands, chosen_set, names):
    """The selectable candidates of a named set, or those with the given names."""
    selectable = [c for c in cands if c["role"] == "selectable"]
    if chosen_set == "all":
        return selectable
    if chosen_set == "minimize":
        return [c for c in selectable if c["in_minimize_true"] == "true"]
    by_name = {c["name"]: c for c in selectable}
    unknown = [n for n in names if n not in by_name]
    if unknown:
        raise SystemExit(f"not a selectable candidate: {unknown}")
    return [by_name[n] for n in dict.fromkeys(names)]  # a name given twice counts once


def weighted_totals(results, weights):
    """{"even": s, "skewed": s}: sum over queries of weight x median."""
    return {
        mix: sum(weights[r["query"]][mix] * float(r["median_s"]) for r in results)
        for mix in ("even", "skewed")
    }


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--sf", type=float, required=True)
    p.add_argument(
        "--label", required=True, help="name of this configuration in the output"
    )
    which = p.add_mutually_exclusive_group()
    which.add_argument("--set", choices=["all", "minimize"], dest="chosen_set")
    which.add_argument("--indexes", nargs="*", default=[], help="candidate names")
    p.add_argument("--uri", default="mongodb://localhost:27017")
    args = p.parse_args()

    start = time.perf_counter()
    db = MongoClient(args.uri)[f"tpch_{args.design}_{sf_tag(args.sf)}"]
    db.command("ping")
    folder = out_dir(args.design, args.sf)
    cands = load_candidates(args.design)
    chosen = pick(cands, args.chosen_set, args.indexes)

    to_base(db, cands)
    try:
        build_s = sum(create_index(db, c) for c in chosen)
        size = sum(index_size(db, c) for c in chosen)
        results, _ = run_workload(
            db, args.design, f"config:{args.label}", folder, load_baseline_rows(folder)
        )
    finally:
        to_base(db, cands)

    totals = weighted_totals(results, load_weights(args.design))
    write_csv(folder / f"config_{args.label}.csv", results)
    upsert_csv(
        folder / "configurations.csv",
        "label",
        {
            "label": args.label,
            "n_indexes": len(chosen),
            "size_bytes": size,
            "build_s": f"{build_s:.3f}",
            "total_even_s": f"{totals['even']:.6f}",
            "total_skewed_s": f"{totals['skewed']:.6f}",
            "failed_checks": ";".join(failed(results)),
            "indexes": ";".join(c["name"] for c in chosen),
        },
    )
    log_wall(folder, f"configuration:{args.label}", time.perf_counter() - start)
    print(
        f"{args.label}: {len(chosen)} indexes, {size / 1e6:.2f} MB, "
        f"even {totals['even']:.3f} s, skewed {totals['skewed']:.3f} s"
    )
    if failed(results):
        raise SystemExit(f"result check failed: {failed(results)}")


if __name__ == "__main__":
    main()
