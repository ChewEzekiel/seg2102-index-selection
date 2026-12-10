r"""Noise check: run the base workload many times in a row to see how steady the machine is.

Usage: python harness/noise_check.py --design s2 --sf 0.1
One untimed-cache pass ("warm"), 20 passes back to back ("hot"), a 3-minute rest, 5 more passes
("after_rest"). Each pass runs every frozen pipeline once under the base configuration.
Writes results/raw/measurement/<design>_sf<sf>/noise_passes.csv: pass, phase, start_s, query, seconds.
The CPU speed was sampled beside it every 4 s into noise_cpu.csv (t, perf_pct, cpu_pct,
mongod_pct, freq_mhz) with PowerShell:
  Get-Counter '\Processor Information(_Total)\% Processor Performance',
              '\Processor(_Total)\% Processor Time', '\Process(mongod)\% Processor Time',
              '\Processor Information(_Total)\Processor Frequency'
mongod_pct is per core (100 = one core busy); perf_pct above 100 means the CPU boost is active.
"""

import argparse
import csv
import time

from measure import (
    finish,
    load_candidates,
    load_workload,
    out_dir,
    power_state,
    sf_tag,
    time_pipeline,
    to_base,
)
from pymongo import MongoClient


def main():
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--sf", type=float, required=True)
    p.add_argument("--uri", default="mongodb://localhost:27017")
    args = p.parse_args()

    start, power = time.perf_counter(), power_state()
    db = MongoClient(args.uri)[f"tpch_{args.design}_{sf_tag(args.sf)}"]
    to_base(db, load_candidates(args.design))
    workload = load_workload(args.design)
    t0 = time.time()
    path = out_dir(args.design, args.sf) / "noise_passes.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(["pass", "phase", "start_s", "query", "seconds"])

        def passes(n, first, phase):
            for number in range(first, first + n):
                total = 0
                for query, spec in workload.items():
                    started = time.time() - t0
                    seconds = time_pipeline(db, spec, runs=1, warmup=0)[0][0]
                    out.writerow(
                        [number, phase, f"{started:.1f}", query, f"{seconds:.4f}"]
                    )
                    total += seconds
                f.flush()
                print(f"{number:>2} {phase:<10} total {total:.2f} s", flush=True)

        passes(1, 0, "warm")
        passes(20, 1, "hot")
        time.sleep(180)
        passes(5, 21, "after_rest")
    finish(path.parent, "noise_check", start, power)


if __name__ == "__main__":
    main()
