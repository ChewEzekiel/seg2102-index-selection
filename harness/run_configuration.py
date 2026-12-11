"""Run the whole workload under one index configuration, each query paired with its own base.

Usage:
  python harness/run_configuration.py --design s2 --sf 0.1 --label all --set all
  python harness/run_configuration.py --design s2 --sf 0.1 --label minimize --set minimize
  python harness/run_configuration.py --design s2 --sf 0.1 --label greedy50 --indexes NAME [NAME ...]
  python harness/run_configuration.py --design s2 --sf 0.1 --label base      (no index: base against base)
Builds exactly that configuration on top of base. Then, per query, two blocks back to back:
base block (the selectable indexes hidden) and configuration block (visible), each `warmup` +
`runs` runs. Saving = base-block median - configuration-block median. The rows of the two
blocks are compared (result check). Afterwards the database is returned to base. Sets: `all` =
every selectable candidate, `minimize` = those with in_minimize_true = true.
Writes to results/raw/measurement/<design>_sf<sf>/:
  config_<label>.csv   query, rows, hash, t0_median, t0_sd, t_median, t_mean, t_sd, delta_s,
                       above_noise, tie_at_limit, check
  configurations.csv   one row per label: indexes, size, build time; for the even and the skewed
                       weights: base total, configuration total, saving, noise, outside_noise
  runs.csv             + the timed runs: "config:<label>" and "config:<label>#base"
Total = sum of weight x median. Noise of a total = 2 * sqrt(sum of weight^2 x (sd0^2 + sd^2)).
With --out FOLDER the files go to that folder instead (the stored baseline rows are still read
from the measurement folder), so repeated runs do not mix with the measurement files. With
--root ROOT the measurement folder is ROOT/measurement/<design>_sf<sf>/ instead.
"""

import argparse
import time
from pathlib import Path

from measure import (
    create_index,
    failed,
    finish,
    index_size,
    load_baseline_rows,
    load_candidates,
    load_weights,
    load_workload,
    out_dir,
    paired_result,
    power_state,
    sf_tag,
    to_base,
    upsert_csv,
    write_csv,
    write_runs,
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


def weighted_totals(results, weights, mix):
    """Base total, configuration total, saving and noise of one weight mix ("even", "skewed")."""
    w = [weights[r["query"]][mix] for r in results]
    base = sum(x * float(r["t0_median"]) for x, r in zip(w, results, strict=True))
    total = sum(x * float(r["t_median"]) for x, r in zip(w, results, strict=True))
    variance = sum(
        x**2 * (float(r["t0_sd"]) ** 2 + float(r["t_sd"]) ** 2)
        for x, r in zip(w, results, strict=True)
    )
    noise = 2 * variance**0.5
    return {
        f"base_{mix}_s": f"{base:.6f}",
        f"total_{mix}_s": f"{total:.6f}",
        f"saving_{mix}_s": f"{base - total:.6f}",
        f"noise_{mix}_s": f"{noise:.6f}",
        f"outside_noise_{mix}": "yes" if abs(base - total) > noise else "no",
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
    p.add_argument("--out", help="folder for the result files (default: measurement)")
    p.add_argument(
        "--root", help="folder used in place of results/raw (new runs, smoke tests)"
    )
    args = p.parse_args()

    start, power = time.perf_counter(), power_state()
    db = MongoClient(args.uri)[f"tpch_{args.design}_{sf_tag(args.sf)}"]
    db.command("ping")
    measured = out_dir(args.design, args.sf, args.root)
    folder = Path(args.out) if args.out else measured
    folder.mkdir(parents=True, exist_ok=True)
    cands = load_candidates(args.design)
    chosen = pick(cands, args.chosen_set, args.indexes)

    to_base(db, cands)
    anchor = load_baseline_rows(measured)
    results, base_runs, cfg_runs = [], [], []
    try:
        build_s = sum(create_index(db, c) for c in chosen)
        size = sum(index_size(db, c) for c in chosen)
        for query, spec in load_workload(args.design).items():
            fields, base_s, cfg_s = paired_result(db, spec, chosen, anchor.get(query))
            results.append({"query": query, **fields})
            base_runs += [(query, i + 1, s) for i, s in enumerate(base_s)]
            cfg_runs += [(query, i + 1, s) for i, s in enumerate(cfg_s)]
            print(
                f"{query:<6} base {fields['t0_median']}  with {fields['t_median']}"
                f"  saving {float(fields['delta_s']):+.3f}  {fields['above_noise']:<3} {fields['check']}"
            )
    finally:
        to_base(db, cands)

    finish(folder, f"configuration:{args.label}", start, power)
    write_runs(folder / "runs.csv", f"config:{args.label}#base", base_runs)
    write_runs(folder / "runs.csv", f"config:{args.label}", cfg_runs)
    write_csv(folder / f"config_{args.label}.csv", results)
    weights = load_weights(args.design)
    bad = failed(results)
    row = {
        "label": args.label,
        "n_indexes": len(chosen),
        "size_bytes": size,
        "build_s": f"{build_s:.3f}",
        **weighted_totals(results, weights, "even"),
        **weighted_totals(results, weights, "skewed"),
        "failed_checks": ";".join(bad),
        "indexes": ";".join(c["name"] for c in chosen),
    }
    upsert_csv(folder / "configurations.csv", "label", row)
    print(
        f"{args.label}: {len(chosen)} indexes, {size / 1e6:.2f} MB; even: base {row['base_even_s']}"
        f" with {row['total_even_s']} saving {row['saving_even_s']} noise {row['noise_even_s']}"
        f" outside noise {row['outside_noise_even']}"
    )
    if bad:
        raise SystemExit(f"result check failed: {bad}")


if __name__ == "__main__":
    main()
