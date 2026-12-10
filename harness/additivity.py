"""Do single-index savings add up? Compare build-all with the best single index per query.

Usage: python harness/additivity.py --design s2 --sf 0.1
Needs config_all.csv (run_configuration.py --set all) and benefit_matrix.csv. Both hold paired
measurements: each saving is against a base block timed right before it.
Writes additivity.csv: query, t_base, t_all, saving_all (base block - build-all block),
best_single (largest single-index delta_s for that query, 0 when no index helps),
best_single_scaled (= t_base x best_single / that pair's own T0, i.e. on this run's scale),
best_index, slower_under_all (yes when build-all is slower than its base block by more than
the noise). The last row, query = TOTAL, holds the sums.
"""

import argparse
import csv

from measure import out_dir, write_csv


def read(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def additivity(build_all, matrix):
    """Rows of additivity.csv from config_all.csv and benefit_matrix.csv (lists of CSV dicts)."""
    rows = []
    for a in build_all:
        t_base, saving = float(a["t0_median"]), float(a["delta_s"])
        best = max(
            (m for m in matrix if m["query"] == a["query"] and m["used"] == "yes"),
            key=lambda m: float(m["delta_s"]),
            default=None,
        )
        helps = best is not None and float(best["delta_s"]) > 0
        scaled = (
            t_base * float(best["delta_s"]) / float(best["t0_median"]) if helps else 0
        )
        rows.append(
            {
                "query": a["query"],
                "t_base": a["t0_median"],
                "t_all": a["t_median"],
                "saving_all": a["delta_s"],
                "best_single": best["delta_s"] if helps else "0",
                "best_single_scaled": f"{scaled:.6f}",
                "best_index": best["index"] if helps else "",
                "slower_under_all": "yes"
                if saving < 0 and a["above_noise"] == "yes"
                else "no",
            }
        )
    total = {"query": "TOTAL", "best_index": "", "slower_under_all": ""}
    for col in ("t_base", "t_all", "saving_all", "best_single", "best_single_scaled"):
        total[col] = f"{sum(float(r[col]) for r in rows):.6f}"
    return [*rows, total]


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--sf", type=float, required=True)
    args = p.parse_args()
    folder = out_dir(args.design, args.sf)
    rows = additivity(
        read(folder / "config_all.csv"), read(folder / "benefit_matrix.csv")
    )
    write_csv(folder / "additivity.csv", rows)
    for r in rows:
        print(
            f"{r['query']:<6} base {r['t_base']}  all {r['t_all']}  saving {r['saving_all']}"
            f"  best single scaled {r['best_single_scaled']}  {r['slower_under_all']}"
        )


if __name__ == "__main__":
    main()
