"""Write cost of whole index sets: time a fixed insert batch under each configuration.

Usage:
  python harness/write_cost_sets.py --design s2 --sf 0.1
  python harness/write_cost_sets.py --design s2 --sf 1 --root results/raw/scale --weights even
One round runs these configurations in this order: `none` (base configuration only), every
distinct set of deployed_sets.csv that stands for a selection at the budget share
`write_cost_share` (config.yaml) for one of --weights, `all` (build-all), and `none_again` (base
only a second time: the A/A control). For each one: build the set on top of base, insert the
batch `warmup` + `runs` times (deleted after every insert; the delete is not timed), drop the
set. Batch, re-keying and delete are those of write_cost.py. Validators stay on. `rounds`
rounds (config.yaml); a round already in write_sets.csv is skipped, so a stopped run continues.
Reads ROOT/selection/<design>_sf<sf>/deployed_sets.csv and writes to
ROOT/write_cost/<design>_sf<sf>/ (ROOT = results/raw, or --root):
  write_sets.csv     round, configuration, n_indexes, size_bytes, build_s, docs, median_s, mean_s,
                     sd_s, docs_per_s, slowdown_pct (against `none` of the same round)
  write_summary.csv  per configuration over the rounds: mean and SD of docs_per_s and of
                     slowdown_pct, the largest |slowdown| of `none_again`, and whether the mean
                     slowdown is above it (also with the SD taken off: the strict rule)
  write_counts.csv   round, collection, before, after (document counts around each round)
  runs.csv           every timed insert: configuration "write:<name>_r<n>", query "insert_batch"
"""

import argparse
import csv
import ctypes
import statistics
import time
from pathlib import Path

from measure import (
    CONFIG,
    REPO,
    create_index,
    drop_index,
    finish,
    index_size,
    load_candidates,
    power_state,
    sf_tag,
    stats,
    to_base,
    write_csv,
    write_runs,
)
from pymongo import MongoClient
from write_cost import (
    DEFAULT_DATA_DIR,
    counts,
    delete_batch,
    read_batch,
    time_inserts,
)


def read(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def configurations(sets, share, mixes):
    """[(name, [index names])] of one round, from the rows of deployed_sets.csv."""
    chosen = [
        (s["label"], s["indexes"].split(";") if s["indexes"] else [])
        for s in sets
        if s["label"] != "all"
        and any(  # "model/weights/share/method"; "build_all" and "minimize" have no "/"
            "/" in what
            and what.split("/")[1] in mixes
            and int(what.split("/")[2]) == share
            for what in s["stands_for"].split("; ")
        )
    ]
    (build_all,) = (s["indexes"].split(";") for s in sets if s["label"] == "all")
    return [("none", []), *chosen, ("all", build_all), ("none_again", [])]


def slowdown(rows):
    """Fill slowdown_pct of the rows of one round: 100 x (median - median of `none`) / that."""
    (base,) = (float(r["median_s"]) for r in rows if r["configuration"] == "none")
    for r in rows:
        r["slowdown_pct"] = f"{100 * (float(r['median_s']) - base) / base:.3f}"
    return rows


def summarise(rows):
    """One row per configuration over the rounds of write_sets.csv."""
    by = {}
    for r in rows:
        by.setdefault(r["configuration"], []).append(r)
    aa = max(abs(float(r["slowdown_pct"])) for r in by["none_again"])
    out = []
    for name, mine in by.items():
        rate = [float(r["docs_per_s"]) for r in mine]
        slow = [float(r["slowdown_pct"]) for r in mine]
        sd = statistics.stdev(slow) if len(slow) > 1 else 0.0
        mean = statistics.mean(slow)
        control = name in ("none", "none_again")
        out.append(
            {
                "configuration": name,
                "rounds": len(mine),
                "n_indexes": mine[0]["n_indexes"],
                "size_bytes": mine[0]["size_bytes"],
                "docs": mine[0]["docs"],
                "docs_per_s_mean": f"{statistics.mean(rate):.1f}",
                "docs_per_s_sd": f"{statistics.stdev(rate) if len(rate) > 1 else 0:.1f}",
                "slowdown_pct_mean": f"{mean:.3f}",
                "slowdown_pct_sd": f"{sd:.3f}",
                "aa_max_abs_pct": f"{aa:.3f}",
                "above_aa": "" if control else "yes" if abs(mean) > aa else "no",
                "above_aa_strict": ""
                if control
                else "yes"
                if abs(mean) - sd > aa
                else "no",
            }
        )
    return out


def run_round(db, n, configs, by_name, batch, folder):
    """Time every configuration once; return the rows of this round (slowdown filled)."""
    docs = sum(len(d) for d in batch.values())
    rows = []
    for name, indexes in configs:
        chosen = [by_name[i] for i in indexes]
        build_s = sum(
            create_index(db, c) for c in chosen
        )  # main() restores base on an error
        size = sum(index_size(db, c) for c in chosen)
        seconds = time_inserts(db, batch)
        for c in chosen:
            drop_index(db, c)
        median, mean, sd = stats(seconds)
        write_runs(
            folder / "runs.csv",
            f"write:{name}_r{n}",
            [("insert_batch", i + 1, s) for i, s in enumerate(seconds)],
        )
        rows.append(
            {
                "round": n,
                "configuration": name,
                "n_indexes": len(chosen),
                "size_bytes": size,
                "build_s": f"{build_s:.3f}",
                "docs": docs,
                "median_s": f"{median:.6f}",
                "mean_s": f"{mean:.6f}",
                "sd_s": f"{sd:.6f}",
                "docs_per_s": f"{docs / median:.1f}",
            }
        )
        print(
            f"r{n} {name:<10} {len(chosen):>2} indexes  median {median:.4f} s  sd {sd:.4f}",
            flush=True,
        )
    return slowdown(rows)


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--sf", type=float, required=True)
    p.add_argument(
        "--weights", nargs="+", choices=["even", "skewed"], default=["even", "skewed"]
    )
    p.add_argument("--rounds", type=int, default=CONFIG["rounds"])
    p.add_argument("--uri", default="mongodb://localhost:27017")
    p.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    p.add_argument(
        "--root", help="folder used in place of results/raw (new runs, smoke tests)"
    )
    args = p.parse_args()

    ctypes.windll.kernel32.SetThreadExecutionState(
        0x80000001
    )  # no sleep while this runs
    root = Path(args.root).resolve() if args.root else REPO / "results/raw"
    tag = f"{args.design}_{sf_tag(args.sf)}"
    configs = configurations(
        read(root / "selection" / tag / "deployed_sets.csv"),
        CONFIG["write_cost_share"],
        args.weights,
    )
    folder = root / "write_cost" / tag
    folder.mkdir(parents=True, exist_ok=True)
    db = MongoClient(args.uri)[f"tpch_{tag}"]
    db.command("ping")
    cands = load_candidates(args.design)
    by_name = {c["name"]: c for c in cands if c["role"] == "selectable"}
    batch = read_batch(args.design, args.sf, args.data_dir)
    print({c: len(d) for c, d in batch.items()}, [name for name, _ in configs])

    path, count_path = folder / "write_sets.csv", folder / "write_counts.csv"
    rows = read(path) if path.exists() else []
    count_rows = read(count_path) if count_path.exists() else []
    for n in range(1, args.rounds + 1):
        stored = [r["configuration"] for r in rows if int(r["round"]) == n]
        if stored:
            if stored != [name for name, _ in configs]:
                raise SystemExit(f"round {n} was run with other configurations")
            continue
        start, power = time.perf_counter(), power_state()
        to_base(db, cands)
        delete_batch(db)  # leftovers of an interrupted run
        before = counts(db)
        try:
            new = run_round(db, n, configs, by_name, batch, folder)
        finally:
            to_base(db, cands)
            delete_batch(db)
        after = counts(db)
        finish(folder, f"write_sets_r{n}", start, power)
        count_rows = [r for r in count_rows if int(r["round"]) != n]  # a repeated round
        count_rows += [
            {"round": n, "collection": c, "before": before[c], "after": after.get(c)}
            for c in before
        ]
        write_csv(count_path, count_rows)
        if after != before:
            raise SystemExit(f"document counts changed: {before} -> {after}")
        rows += new
        write_csv(path, rows)
    write_csv(folder / "write_summary.csv", summarise(rows))


if __name__ == "__main__":
    main()
