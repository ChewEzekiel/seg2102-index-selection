"""Do single-index savings add up? Compare build-all with the best single index per query.

Usage: python harness/additivity.py --design s2 --sf 0.1
Needs config_base.csv and config_all.csv (run_configuration.py) and benefit_matrix.csv.
Writes additivity.csv: query, t_base, t_all, saving_all (= t_base - t_all), best_single (largest
single-index delta_s for that query, 0 when no index helps), best_single_scaled, best_index,
slower_under_all (yes when build-all is slower than base by more than
2 * sqrt(sd_base^2 + sd_all^2)). The last row, query = TOTAL, holds the sums.
best_single was measured against the matrix's own T0, which may come from another machine speed
level than t_base here. best_single_scaled = t_base * best_single / T0 puts it on this run's
scale; compare saving_all with that column.
"""

import argparse
import csv

from measure import out_dir, write_csv


def read(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def additivity(base, build_all, matrix):
    """Rows of additivity.csv from the three inputs (lists of CSV dicts)."""
    all_by_query = {r["query"]: r for r in build_all}
    rows = []
    for b in base:
        q, a = b["query"], all_by_query[b["query"]]
        t_base, t_all = float(b["median_s"]), float(a["median_s"])
        best = max(
            (m for m in matrix if m["query"] == q),
            key=lambda m: float(m["delta_s"]),
            default=None,
        )
        helps = best is not None and float(best["delta_s"]) > 0
        scaled = (
            t_base * float(best["delta_s"]) / float(best["t0_median"]) if helps else 0
        )
        noise = 2 * (float(b["sd_s"]) ** 2 + float(a["sd_s"]) ** 2) ** 0.5
        rows.append(
            {
                "query": q,
                "t_base": f"{t_base:.6f}",
                "t_all": f"{t_all:.6f}",
                "saving_all": f"{t_base - t_all:.6f}",
                "best_single": f"{float(best['delta_s']):.6f}" if helps else "0",
                "best_single_scaled": f"{scaled:.6f}",
                "best_index": best["index"] if helps else "",
                "slower_under_all": "yes" if t_all - t_base > noise else "no",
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
        read(folder / "config_base.csv"),
        read(folder / "config_all.csv"),
        read(folder / "benefit_matrix.csv"),
    )
    write_csv(folder / "additivity.csv", rows)
    for r in rows:
        print(
            f"{r['query']:<6} base {r['t_base']}  all {r['t_all']}  saving {r['saving_all']}"
            f"  best single scaled {r['best_single_scaled']}  {r['slower_under_all']}"
        )


if __name__ == "__main__":
    main()
