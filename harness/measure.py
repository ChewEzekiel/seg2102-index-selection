"""Measurement core: index helpers, timing rule, result check, and the baseline run.

Usage:
  python harness/measure.py --design s2 --sf 0.1                      # writes baseline.csv
  python harness/measure.py --design s2 --sf 0.1 --label base_repeat  # second run, checked against it
Brings the database to the base configuration (`_id` plus the role=base indexes), then runs every
frozen pipeline: `warmup` untimed runs, then `runs` timed runs (config.yaml). Output goes to
results/raw/measurement/<design>_sf<sf>/ (with --root ROOT: ROOT/measurement/<design>_sf<sf>/):
  baseline.csv        query, rows, hash, median_s, mean_s, sd_s, tie_at_limit, check
  baseline_rows.json  the result rows of each query; every later run is compared with these
  runs.csv            configuration, query, run, seconds (every single timed run)
"""

import argparse
import copy
import csv
import ctypes
import hashlib
import json
import statistics
import subprocess
import time
from pathlib import Path

import bson
import yaml
from bson import json_util
from bson.codec_options import CodecOptions
from bson.raw_bson import RawBSONDocument
from check_answers import diff, table
from pymongo import MongoClient

REPO = Path(__file__).resolve().parents[1]
CONFIG = yaml.safe_load((REPO / "config.yaml").read_text(encoding="utf-8"))
RAW = CodecOptions(document_class=RawBSONDocument)  # no decoding inside the timed part


# ---- inputs -------------------------------------------------------------------------------


def sf_tag(sf):
    return f"sf{sf:g}".replace(".", "_")


def out_dir(design, sf, root=None):
    """Folder of the measurement files. `root` replaces results/raw, so new runs and smoke tests
    cannot touch the files of earlier runs."""
    base = (
        Path(root).resolve() / "measurement" if root else REPO / CONFIG["output_root"]
    )
    d = base / f"{design}_{sf_tag(sf)}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_candidates(design):
    """Rows of candidates_<design>.csv; `key` becomes [(field, direction), ...] in key order."""
    path = REPO / "results/raw/b2_workload" / f"candidates_{design}.csv"
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["key_json"] = r["key"]  # as written in the file, for output
        r["key"] = list(json.loads(r["key"]).items())
    return rows


def load_workload(design):
    """{query name: {"collection": ..., "pipeline": [...]}} for the frozen pipelines, by name."""
    paths = sorted((REPO / "workloads/frozen" / design).glob("*.json"))
    return {
        p.name.split("_mongo_")[0]: json_util.loads(p.read_text(encoding="utf-8-sig"))
        for p in paths
    }


def load_weights(design):
    """{query name: {"even": w, "skewed": w}}."""
    path = REPO / "workloads/frozen" / f"weights_{design}.csv"
    with path.open(newline="", encoding="utf-8") as f:
        return {
            r["pipeline"].split("_mongo_")[0]: {
                "even": float(r["even"]),
                "skewed": float(r["skewed"]),
            }
            for r in csv.DictReader(f)
        }


# ---- indexes ------------------------------------------------------------------------------


def create_index(db, cand):
    """Build one candidate; return the build time in seconds (about 0 if it already exists)."""
    start = time.perf_counter()
    db[cand["collection"]].create_index(cand["key"], name=cand["name"])
    return time.perf_counter() - start


def drop_index(db, cand):
    db[cand["collection"]].drop_index(cand["name"])


def index_size(db, cand):
    """Size on disk in bytes, from collStats indexSizes."""
    return db.command("collStats", cand["collection"])["indexSizes"][cand["name"]]


def to_base(db, cands):
    """Drop every index that is neither `_id` nor base; create the base indexes that are missing."""
    base = [c for c in cands if c["role"] == "base"]
    keep = {"_id_"} | {c["name"] for c in base}
    for coll in db.list_collection_names():
        for name in db[coll].index_information():
            if name not in keep:
                db[coll].drop_index(name)
    for c in base:
        create_index(db, c)


def set_hidden(db, cands, hidden):
    """Hide or unhide indexes (collMod). The planner ignores a hidden index but it stays built
    and maintained, so "with" and "without" can alternate with no rebuild."""
    for c in cands:
        db.command(
            "collMod", c["collection"], index={"name": c["name"], "hidden": hidden}
        )


# ---- timing -------------------------------------------------------------------------------


def time_pipeline(db, spec, runs=None, warmup=None):
    """Run one pipeline warmup + runs times. Return (seconds of the timed runs, result rows).

    The clock stops when the cursor is drained; rows are decoded after it stops.
    """
    runs = CONFIG["runs"] if runs is None else runs
    warmup = CONFIG["warmup"] if warmup is None else warmup
    coll = db.get_collection(spec["collection"], codec_options=RAW)
    seconds, raw = [], []
    for i in range(warmup + runs):
        start = time.perf_counter()
        raw = list(coll.aggregate(spec["pipeline"], allowDiskUse=True))
        elapsed = time.perf_counter() - start
        if i >= warmup:
            seconds.append(elapsed)
    return seconds, [bson.decode(r.raw) for r in raw]


def stats(seconds):
    """(median, mean, sample SD)."""
    sd = statistics.stdev(seconds) if len(seconds) > 1 else 0.0
    return statistics.median(seconds), statistics.mean(seconds), sd


def noise(sd_a, sd_b):
    """The one rule for "larger than the noise": a difference of two medians counts when it is
    above 2 * sqrt(sd_a^2 + sd_b^2), the SDs of the two blocks of timed runs."""
    return 2 * (sd_a**2 + sd_b**2) ** 0.5


def paired_result(db, spec, cands, anchor=None):
    """Time one pipeline in two blocks back to back: `cands` hidden (base block), then visible
    (configuration block); warm-up + timed runs each. Both blocks see the same machine state.
    Returns (CSV fields, base seconds, configuration seconds). The result check compares the
    rows of the two blocks and, when `anchor` (the stored baseline rows of the query) is given,
    the base block with it, so changed data cannot pass unnoticed. A difference on a query tied
    at its $limit is reported as a tie."""
    set_hidden(db, cands, True)
    try:
        base_s, base_rows = time_pipeline(db, spec)
    finally:
        set_hidden(db, cands, False)
    cfg_s, cfg_rows = time_pipeline(db, spec)
    (t0, _, sd0), (t, mean, sd) = stats(base_s), stats(cfg_s)
    tie = tie_at_limit(db, spec)
    problem = check(cfg_rows, base_rows)
    if not problem and anchor is not None and check(base_rows, anchor):
        problem = "base block differs from baseline: " + check(base_rows, anchor)
    if problem and tie == "yes":
        problem = "tie: " + problem
    fields = {
        "rows": len(cfg_rows),
        "hash": rows_hash(cfg_rows),
        "t0_median": f"{t0:.6f}",
        "t0_sd": f"{sd0:.6f}",
        "t_median": f"{t:.6f}",
        "t_mean": f"{mean:.6f}",
        "t_sd": f"{sd:.6f}",
        "delta_s": f"{t0 - t:.6f}",
        "above_noise": "yes" if abs(t0 - t) > noise(sd0, sd) else "no",
        "tie_at_limit": tie,
        "check": problem or "ok",
    }
    return fields, base_s, cfg_s


# ---- result check -------------------------------------------------------------------------


def flat(row):
    """{"_id": {"a": 1}, "n": 2} -> {"_id.a": 1, "n": 2}, so nested values are normalised too."""
    out = {}
    for k, v in row.items():
        if isinstance(v, dict):
            out.update({f"{k}.{k2}": v2 for k2, v2 in flat(v).items()})
        else:
            out[k] = v
    return out


def rows_hash(rows):
    """SHA-256 of the normalised rows: order ignored, numbers rounded to 2 decimals.

    For the paper's table only. A number sitting on a rounding edge can change the hash while
    `check` still passes; `check` is the test that counts.
    """
    cols, body = table([flat(r) for r in rows])
    body = [[round(v, 2) if isinstance(v, float) else v for v in r] for r in body]
    return hashlib.sha256(json.dumps([cols, body], default=str).encode()).hexdigest()


def check(rows, baseline_rows):
    """'' when the rows equal the baseline rows (check_answers.diff), else a short reason."""
    return diff([flat(r) for r in rows], [flat(r) for r in baseline_rows])


def cut_at_limit(pipeline):
    """For `... $sort, $limit n ...` return (pipeline cut after the limit, raised to n + 1,
    sort fields, n); None when the pipeline has no $sort directly followed by $limit."""
    for i in range(len(pipeline) - 1):
        if "$sort" in pipeline[i] and "$limit" in pipeline[i + 1]:
            n = pipeline[i + 1]["$limit"]
            cut = copy.deepcopy(pipeline[: i + 2])
            cut[-1]["$limit"] = n + 1
            return cut, list(pipeline[i]["$sort"]), n
    return None


def tie_at_limit(db, spec):
    """'yes' if row n and row n + 1 have equal sort keys (the cut-off is arbitrary), 'no' if not,
    '' when the pipeline has no $sort + $limit."""
    found = cut_at_limit(spec["pipeline"])
    if not found:
        return ""
    cut, fields, n = found
    rows = [flat(r) for r in db[spec["collection"]].aggregate(cut, allowDiskUse=True)]
    if len(rows) <= n:
        return "no"
    # rows[...][f], not .get: a sort field missing from the rows must fail loudly, not look tied
    return "yes" if all(rows[n - 1][f] == rows[n][f] for f in fields) else "no"


# ---- output -------------------------------------------------------------------------------


def write_runs(path, configuration, rows):
    """Put (query, run, seconds) rows into runs.csv, replacing older rows of this configuration."""
    old = []
    if path.exists():
        with path.open(newline="", encoding="utf-8") as f:
            old = [r for r in list(csv.reader(f))[1:] if r[0] != configuration]
    with path.open("w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(["configuration", "query", "run", "seconds"])
        out.writerows(old)
        out.writerows([configuration, q, n, f"{s:.6f}"] for q, n, s in rows)


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        # columns of every row, in first-seen order: rows may differ (upsert_csv, added columns)
        out = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for r in rows for k in r))
        )
        out.writeheader()
        out.writerows(rows)


def upsert_csv(path, key, row):
    """Add `row` to a CSV file, replacing an older row with the same value in column `key`."""
    old = []
    if path.exists():
        with path.open(newline="", encoding="utf-8") as f:
            old = [r for r in csv.DictReader(f) if r[key] != str(row[key])]
    write_csv(path, [*old, row])


def power_state():
    """Active Windows power scheme and whether the charger is in, as one string."""
    scheme = subprocess.run(
        ["powercfg", "/getactivescheme"], capture_output=True, text=True, check=True
    ).stdout.strip()
    status = (ctypes.c_ubyte * 12)()  # SYSTEM_POWER_STATUS; byte 0 = ACLineStatus
    ctypes.windll.kernel32.GetSystemPowerStatus(status)
    return f"{scheme.split(': ')[-1]} | charger {'in' if status[0] == 1 else 'out'}"


def finish(folder, step, start, power_at_start):
    """Record wall time (wall_time.csv) and power state at start and end (power_state.csv, one
    row per run, never replaced) of a tool run. A run whose power state changed is marked
    invalid and ends with an error; tools call this before they write their result files, so an
    invalid run does not overwrite a valid one."""
    power_at_end = power_state()
    valid = power_at_start == power_at_end
    seconds = f"{time.perf_counter() - start:.0f}"
    upsert_csv(folder / "wall_time.csv", "step", {"step": step, "seconds": seconds})
    row = [
        step,
        time.strftime("%Y-%m-%d %H:%M:%S"),
        power_at_start,
        power_at_end,
        "yes" if valid else "no",
    ]
    path = folder / "power_state.csv"
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        if new:
            out.writerow(["step", "finished", "at_start", "at_end", "valid"])
        out.writerow(row)
    print(f"{step}: wall time {seconds} s, power state {power_at_end}")
    if not valid:
        raise SystemExit(
            f"INVALID RUN: power state changed ({power_at_start} -> {power_at_end})"
        )


def load_baseline_rows(folder):
    """{query: rows} stored by the baseline run; {} when there is none (for example a pilot)."""
    path = folder / "baseline_rows.json"
    return json_util.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def run_workload(db, design, label, folder, baseline_rows=None):
    """Time every frozen pipeline on the database as it is. Puts the runs into runs.csv under
    `label` and returns (one dict per query, {query: rows}). With baseline_rows, each result is
    checked against them; a difference on a query with a tie at its $limit is reported as a
    tie, not a failure."""
    results, runs, all_rows = [], [], {}
    for query, spec in load_workload(design).items():
        seconds, rows = time_pipeline(db, spec)
        median, mean, sd = stats(seconds)
        tie = tie_at_limit(db, spec)
        problem = check(rows, baseline_rows[query]) if baseline_rows else ""
        if problem and tie == "yes":
            problem = "tie: " + problem
        all_rows[query] = rows
        runs += [(query, i + 1, s) for i, s in enumerate(seconds)]
        results.append(
            {
                "query": query,
                "rows": len(rows),
                "hash": rows_hash(rows),
                "median_s": f"{median:.6f}",
                "mean_s": f"{mean:.6f}",
                "sd_s": f"{sd:.6f}",
                "tie_at_limit": tie,
                "check": problem or "ok",
            }
        )
        print(
            f"{query:<6} {len(rows):>4} rows  median {median:7.3f} s  sd {sd:.3f}  {problem or 'ok'}"
        )
    write_runs(folder / "runs.csv", label, runs)
    return results, all_rows


def failed(results):
    """Queries whose result differs from the baseline for a reason other than a tie."""
    return [
        r["query"]
        for r in results
        if r["check"] != "ok" and not r["check"].startswith("tie")
    ]


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--sf", type=float, required=True)
    p.add_argument(
        "--label",
        default="base",
        help="'base' defines the baseline; any other name is checked against it",
    )
    p.add_argument("--uri", default="mongodb://localhost:27017")
    p.add_argument(
        "--root", help="folder used in place of results/raw (new runs, smoke tests)"
    )
    args = p.parse_args()

    start, power = time.perf_counter(), power_state()
    db = MongoClient(args.uri)[f"tpch_{args.design}_{sf_tag(args.sf)}"]
    db.command("ping")
    folder = out_dir(args.design, args.sf, args.root)
    to_base(db, load_candidates(args.design))
    first = args.label == "base"
    results, rows = run_workload(
        db,
        args.design,
        args.label,
        folder,
        None if first else load_baseline_rows(folder),
    )
    finish(folder, "baseline" if first else f"baseline_{args.label}", start, power)
    if first:
        (folder / "baseline_rows.json").write_text(
            json_util.dumps(rows, indent=1), encoding="utf-8"
        )
    write_csv(folder / ("baseline.csv" if first else f"{args.label}.csv"), results)
    total = sum(float(r["median_s"]) for r in results)
    print(f"{args.design} {sf_tag(args.sf)} {args.label}: sum of medians {total:.3f} s")
    if failed(results):
        raise SystemExit(f"result check failed: {failed(results)}")


if __name__ == "__main__":
    main()
