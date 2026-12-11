"""One scale factor from start to end: baseline, benefit matrix, selections, measured check.

Usage:
  python harness/run_scale.py --design s2 --sf 0.3 --root results/raw/scale
  python harness/run_scale.py --design s2 --sf 1 --root results/raw/scale
Runs, in this order, each as its own tool so every step records its wall time and power state:
  1. one untimed pass of the workload on the base configuration (fills the cache)
  2. harness/measure.py           baseline
  3. harness/benefit_matrix.py    size, build time and paired saving of every candidate
  4. selectors/run_selection.py   every selection, all shares, both weights (no timing)
  5. selectors/validate.py        measured check of the sets chosen at `scale.shares` for
                                  `scale.weights` (config.yaml), build-all and the A/A control;
                                  the minimize set only at the scale factors `scale.minimize_at`
A step whose result file exists is skipped and validate.py skips finished runs, so a stopped
run continues where it was. Windows is asked not to sleep while this runs.
"""

import argparse
import csv
import ctypes
import subprocess
import sys
from pathlib import Path

from measure import CONFIG, REPO, load_candidates, load_workload, sf_tag, to_base
from pymongo import MongoClient


def run(cmd):
    """Run a tool and wait for it. On Ctrl-C the tool gets the signal too: wait until its own
    clean-up has put the database back to base, instead of killing it after a moment."""
    proc = subprocess.Popen(cmd)
    try:
        proc.wait()
    except KeyboardInterrupt:
        proc.wait()
        raise
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, cmd)


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--sf", type=float, required=True)
    p.add_argument("--root", required=True, help="folder used in place of results/raw")
    p.add_argument("--rounds", type=int, default=CONFIG["rounds"])
    p.add_argument("--uri", default="mongodb://localhost:27017")
    args = p.parse_args()

    ctypes.windll.kernel32.SetThreadExecutionState(
        0x80000001
    )  # no sleep while this runs
    root, tag = Path(args.root).resolve(), f"{args.design}_{sf_tag(args.sf)}"
    common = ["--design", args.design, "--sf", str(args.sf), "--root", str(root)]

    def step(script, *more, unless=None):
        if unless is not None and (root / unless).exists():
            print(f"--- skip {script}: {unless} exists", flush=True)
            return
        print(f"--- {script}", flush=True)
        run([sys.executable, str(REPO / script), *common, *more])

    db = MongoClient(args.uri)[f"tpch_{tag}"]
    to_base(db, load_candidates(args.design))
    for query, spec in load_workload(args.design).items():
        list(db[spec["collection"]].aggregate(spec["pipeline"], allowDiskUse=True))
        print(f"warm pass {query}", flush=True)

    step("harness/measure.py", unless=f"measurement/{tag}/baseline.csv")
    step("harness/benefit_matrix.py", unless=f"measurement/{tag}/benefit_matrix.csv")
    with (root / f"measurement/{tag}/benefit_matrix.csv").open(encoding="utf-8") as f:
        bad = [  # the file is written even when a check failed; never select from such a matrix
            (r["query"], r["index"])
            for r in csv.DictReader(f)
            if r["check"] not in ("", "ok") and not r["check"].startswith("tie")
        ]
    if bad:
        raise SystemExit(f"benefit matrix has failed result checks: {bad}")
    step("selectors/run_selection.py", unless=f"selection/{tag}/deployed_sets.csv")
    scale = CONFIG["scale"]
    step(
        "selectors/validate.py",
        *("--shares", *map(str, scale["shares"]), "--weights", *scale["weights"]),
        *("--rounds", str(args.rounds)),
        *([] if args.sf in scale["minimize_at"] else ["--no-minimize"]),
    )


if __name__ == "__main__":
    main()
