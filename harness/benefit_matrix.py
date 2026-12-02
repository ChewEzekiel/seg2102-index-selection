"""Per-index benefit matrix: build each selectable candidate alone on the base configuration.

Usage: python harness/benefit_matrix.py --design s2 --sf 0.1      (needs baseline.csv from measure.py)
For each candidate: build it (time, size), then for each query that reads its collection decide
`used` from the index's $indexStats counter before and after one run. Used pairs are timed with
the timing rule and checked against the baseline rows; every other pair keeps T0 and delta 0.
Writes to results/raw/measurement/<design>_sf<sf>/:
  candidates.csv      name, collection, key, role, in_minimize_true, size_bytes, build_s
  benefit_matrix.csv  query, index, reads_collection, used, explain_used, t0_median, t0_sd,
                      t_median, t_sd, delta_s (= T0 - T, signed), above_noise, check
  explain_bounds.csv  query, index, multikey, bounds  (index scans seen by explain)
  runs.csv            + the timed runs, configuration = index name
With --repeat the whole pass is done again and written to benefit_matrix_repeat.csv (runs under
"<index name>#repeat"), leaving the other files alone: two passes show which deltas are stable.
`explain_used` is filled only when the query starts on the index's collection (explain shows
nothing for $lookup). `above_noise` = |delta| > 2 * sqrt(t0_sd^2 + t_sd^2).
"""

import argparse
import csv
import json
import time

from measure import (
    check,
    create_index,
    drop_index,
    index_size,
    load_baseline_rows,
    load_candidates,
    load_workload,
    log_wall,
    out_dir,
    sf_tag,
    stats,
    tie_at_limit,
    time_pipeline,
    to_base,
    write_csv,
    write_runs,
)
from pymongo import MongoClient
from pymongo.errors import OperationFailure


def collections_read(spec):
    """The start collection plus every $lookup / $unionWith collection, at any depth."""
    found = {spec["collection"]}

    def walk(node):
        if isinstance(node, list):
            for x in node:
                walk(x)
        elif isinstance(node, dict):
            for k, v in node.items():
                if k == "$lookup":
                    found.add(v["from"])
                elif k == "$unionWith":
                    found.add(v if isinstance(v, str) else v["coll"])
                walk(v)

    walk(spec["pipeline"])
    return found


def index_ops(db, cand):
    """How many times the index has been used so far ($indexStats accesses.ops)."""
    for d in db[cand["collection"]].aggregate([{"$indexStats": {}}]):
        if d["name"] == cand["name"]:
            return d["accesses"]["ops"]
    raise KeyError(cand["name"])


def items(node):
    """All (key, value) pairs of a nested document."""
    if isinstance(node, list):
        for x in node:
            yield from items(x)
    elif isinstance(node, dict):
        for k, v in node.items():
            yield k, v
            yield from items(v)


def ixscans(node):
    """Every index scan in an explain document: [(index name, isMultiKey, indexBounds), ...]."""
    if isinstance(node, list):
        return [s for x in node for s in ixscans(x)]
    if not isinstance(node, dict):
        return []
    here = (
        [(node["indexName"], node.get("isMultiKey"), node.get("indexBounds"))]
        if "indexName" in node
        else []
    )
    return here + [s for v in node.values() for s in ixscans(v)]


def explain_scans(db, spec, cand):
    """Scans of this candidate in the winning plan of the pipeline, per explain."""
    cmd = {"aggregate": spec["collection"], "pipeline": spec["pipeline"], "cursor": {}}
    plan = db.command("explain", cmd, verbosity="queryPlanner")
    # rejected plans may name the index without using it, so read winning plans only
    winning = [v for k, v in items(plan) if k == "winningPlan"]
    return [s for s in ixscans(winning) if s[0] == cand["name"]]


def measure_candidate(db, cand, workload, baseline, baseline_rows):
    """Matrix rows, explain rows and runs for one candidate that is already built."""
    matrix, bounds, runs = [], [], []
    for query, spec in workload.items():
        t0, sd0 = float(baseline[query]["median_s"]), float(baseline[query]["sd_s"])
        row = {
            "query": query,
            "index": cand["name"],
            "reads_collection": "no",
            "used": "no",
            "explain_used": "",
            "t0_median": f"{t0:.6f}",
            "t0_sd": f"{sd0:.6f}",
            "t_median": f"{t0:.6f}",
            "t_sd": "",
            "delta_s": "0",
            "above_noise": "",
            "check": "",
        }
        matrix.append(row)
        if cand["collection"] not in collections_read(spec):
            continue
        row["reads_collection"] = "yes"
        before = index_ops(db, cand)
        list(db[spec["collection"]].aggregate(spec["pipeline"], allowDiskUse=True))
        row["used"] = "yes" if index_ops(db, cand) > before else "no"
        if spec["collection"] == cand["collection"]:
            scans = explain_scans(db, spec, cand)
            row["explain_used"] = "yes" if scans else "no"
            bounds += [
                {
                    "query": query,
                    "index": cand["name"],
                    "multikey": multikey,
                    "bounds": json.dumps(b, default=str),
                }
                for _, multikey, b in scans
            ]
        if row["used"] == "no":
            continue
        seconds, rows = time_pipeline(db, spec)
        median, _, sd = stats(seconds)
        problem = check(rows, baseline_rows[query])
        if problem and tie_at_limit(db, spec) == "yes":
            problem = "tie: " + problem
        noise = 2 * (sd0**2 + sd**2) ** 0.5
        row.update(
            t_median=f"{median:.6f}",
            t_sd=f"{sd:.6f}",
            delta_s=f"{t0 - median:.6f}",
            above_noise="yes" if abs(t0 - median) > noise else "no",
            check=problem or "ok",
        )
        runs += [(query, i + 1, s) for i, s in enumerate(seconds)]
        print(
            f"  {query:<6} T0 {t0:.3f}  T {median:.3f}  delta {t0 - median:+.3f}  {problem or 'ok'}"
        )
    return matrix, bounds, runs


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--sf", type=float, required=True)
    p.add_argument("--uri", default="mongodb://localhost:27017")
    p.add_argument("--repeat", action="store_true", help="second pass, own files")
    args = p.parse_args()

    start = time.perf_counter()
    db = MongoClient(args.uri)[f"tpch_{args.design}_{sf_tag(args.sf)}"]
    db.command("ping")
    folder = out_dir(args.design, args.sf)
    with (folder / "baseline.csv").open(newline="", encoding="utf-8") as f:
        baseline = {r["query"]: r for r in csv.DictReader(f)}
    baseline_rows = load_baseline_rows(folder)
    workload = load_workload(args.design)
    cands = load_candidates(args.design)

    to_base(db, cands)
    cand_rows, matrix, bounds = [], [], []
    for cand in cands:
        out = {
            "name": cand["name"],
            "collection": cand["collection"],
            "key": cand["key_json"],
            "role": cand["role"],
            "in_minimize_true": cand["in_minimize_true"],
            "size_bytes": "",
            "build_s": "",
        }
        cand_rows.append(out)
        if cand["role"] == "base":  # already built; part of every configuration
            out["size_bytes"] = index_size(db, cand)
            continue
        try:
            out["build_s"] = f"{create_index(db, cand):.3f}"
        except OperationFailure as e:
            out["build_s"] = f"error {e.code}"
            print(f"{cand['name']}: cannot be built ({e})")
            continue
        out["size_bytes"] = index_size(db, cand)
        print(f"{cand['name']}: {out['size_bytes']} bytes, built in {out['build_s']} s")
        try:
            m, b, runs = measure_candidate(db, cand, workload, baseline, baseline_rows)
        finally:
            drop_index(db, cand)
        matrix += m
        bounds += b
        write_runs(
            folder / "runs.csv", cand["name"] + ("#repeat" if args.repeat else ""), runs
        )

    if args.repeat:
        write_csv(folder / "benefit_matrix_repeat.csv", matrix)
    else:
        old = {}  # keep columns another tool added (write cost) when this pass is re-run
        if (folder / "candidates.csv").exists():
            with (folder / "candidates.csv").open(newline="", encoding="utf-8") as f:
                old = {r["name"]: r for r in csv.DictReader(f)}
        write_csv(
            folder / "candidates.csv",
            [{**old.get(r["name"], {}), **r} for r in cand_rows],
        )
        write_csv(folder / "benefit_matrix.csv", matrix)
        write_csv(
            folder / "explain_bounds.csv",
            bounds or [{"query": "", "index": "", "multikey": "", "bounds": ""}],
        )
    log_wall(
        folder,
        "benefit_matrix_repeat" if args.repeat else "benefit_matrix",
        time.perf_counter() - start,
    )
    print(f"wall time {time.perf_counter() - start:.0f} s")
    bad = [
        (r["query"], r["index"])
        for r in matrix
        if r["check"] not in ("", "ok") and not r["check"].startswith("tie")
    ]
    if bad:
        raise SystemExit(f"result check failed: {bad}")


if __name__ == "__main__":
    main()
