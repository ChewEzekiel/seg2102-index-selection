"""Build every table of the paper from the raw result files. Nothing is measured here.

Reads results/raw/ (never writes there) and writes CSV tables to results/tables/.
analysis/check_tables.py recomputes every number from the raw files in a second way.

Rules applied here and nowhere in the raw files:

- real_strict: |mean saving| - SD is above the largest |A/A saving| of the session.
- retention: saving(set) / saving(build-all), only where the build-all saving is positive and
  real by the strict rule; otherwise "undefined: <reason>". "minus_build_all_s" stands next to it.
  retention_first_rule is the `retention` column of validation.csv, unchanged (build-all real
  by the first rule, without the SD).

    python analysis/build_tables.py            # all tables
    python analysis/build_tables.py setup o4_security   # only these
"""

import argparse
import csv
import statistics
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "selectors"))
from selection import MODELS, evaluate, load, read, seconds, sf_tag

RAW = REPO / "results/raw"
SCALE = RAW / "scale"  # runs made after the tag pre-experiments (SF 0.3, SF 1)
METHODS = ("naive_greedy", "greedy", "exact")
REFERENCE = {"all": "build_all", "minimize": "minimize", "aa": "aa_control"}
CONFIG = yaml.safe_load((REPO / "config.yaml").read_text(encoding="utf-8"))


def root(sf):
    return RAW if sf == 0.1 else SCALE


def judged(v, build_all):
    """The measured columns of one validation.csv row, with the strict rule and retention."""
    mean, sd, aa = (
        float(v[k]) for k in ("saving_mean_s", "saving_sd_s", "aa_max_abs_s")
    )
    all_mean, all_sd = (
        float(build_all["saving_mean_s"]),
        float(build_all["saving_sd_s"]),
    )
    if abs(all_mean) - all_sd <= aa:
        kept = "undefined: build-all saving not real by the strict rule"
    elif all_mean <= 0:
        kept = "undefined: build-all saving is negative"
    else:
        kept = f"{mean / all_mean:.4f}"
    control = v["label"] == "aa"
    return {
        "base_total_s": v["base_total_mean_s"],
        "with_set_total_s": f"{float(v['base_total_mean_s']) - mean:.6f}",
        "measured_saving_s": v["saving_mean_s"],
        "measured_sd_s": v["saving_sd_s"],
        "aa_max_abs_s": v["aa_max_abs_s"],
        "real": v["real"],
        "real_strict": "" if control else "yes" if abs(mean) - sd > aa else "no",
        "retention": "" if control else kept,
        "retention_first_rule": v["retention"],
        "minus_build_all_s": v["minus_all_s"],
    }


def set_rows(design, sf, pairs, shares):
    """One row per selection (and per reference set) of one design and scale factor.
    pairs: (weights the set was selected with, weights the measured totals are reported with)."""
    folder = root(sf) / "selection" / f"{design}_{sf_tag(sf)}"
    measured = {
        (r["label"], r["weights"]): r
        for r in read(folder / "validation.csv")
        if r["queries"] == "all"
    }
    label_of = {
        entry.strip(): r["label"]
        for r in read(folder / "deployed_sets.csv")
        for entry in r["stands_for"].split(";")
    }
    selected = {
        (r["model"], r["weights"], r["share_pct"], r["method"]): r
        for r in read(folder / "selections.csv")
    }
    for chosen_with, reported in pairs:
        build_all = measured["all", reported]
        head = {
            "design": design,
            "sf": f"{sf:g}",
            "selected_with_weights": chosen_with,
            "reported_weights": reported,
        }
        for model in MODELS:
            for share in shares:
                for method in METHODS:
                    s = selected[model, chosen_with, str(share), method]
                    v = measured[
                        label_of[f"{model}/{chosen_with}/{share}/{method}"], reported
                    ]
                    yield {
                        **head,
                        "model": model,
                        "share_pct": share,
                        "method": method,
                        "set": v["label"],
                        "n_indexes": v["n_indexes"],
                        "size_bytes": v["size_bytes"],
                        "budget_bytes": s["budget_bytes"],
                        "predicted_saving_s": v[f"predicted_{model}_s"],
                        **judged(v, build_all),
                        "predicted_minus_measured_s": v[f"error_{model}_s"],
                        "gap_to_exact_s": s["gap_s"],
                        "gap_to_exact_pct": s["gap_pct"],
                        "select_ms": s["select_ms"],
                    }
        for label, name in REFERENCE.items():
            if (label, reported) in measured:
                v = measured[label, reported]
                yield {
                    **head,
                    "model": "",
                    "share_pct": "",
                    "method": name,
                    "set": label,
                    "n_indexes": v["n_indexes"],
                    "size_bytes": v["size_bytes"],
                    "budget_bytes": "",
                    "predicted_saving_s": "",
                    **judged(v, build_all),
                    "predicted_minus_measured_s": "",
                    "gap_to_exact_s": "",
                    "gap_to_exact_pct": "",
                    "select_ms": "",
                }


def quartiles(values):
    q1, median, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return {
        "median_ms": f"{median:.3f}",
        "q1_ms": f"{q1:.3f}",
        "q3_ms": f"{q3:.3f}",
        "iqr_ms": f"{q3 - q1:.3f}",
    }


def grouped(rows, keys):
    groups = {}
    for r in rows:
        groups.setdefault(tuple(r[k] for k in keys), []).append(r)
    return groups


def o1(design):
    weights = (("even", "even"), ("skewed", "skewed"))
    return list(set_rows(design, 0.1, weights, CONFIG["deployed_shares"]))


def o3():
    scale = CONFIG["scale"]
    pairs = [(w, reported) for w in scale["weights"] for reported in ("even", "skewed")]
    timing = {
        key: quartiles([float(r["ms"]) for r in rows])
        for key, rows in grouped(
            read(RAW / "selection_time/measured.csv"),
            ("design", "sf", "model", "method"),
        ).items()
    }
    rows = []
    for sf in (0.1, 0.3, 1):
        for r in set_rows("s2", sf, pairs, scale["shares"]):
            t = timing.get(("s2", f"{sf:g}", r["model"], r["method"]), {})
            rows.append(
                {
                    **r,
                    "select_median_ms": t.get("median_ms", ""),
                    "select_iqr_ms": t.get("iqr_ms", ""),
                }
            )
    return rows


def o2():
    rows = []
    for design, sf in (("s2", 0.1), ("s3", 0.1), ("s2", 1)):
        tag = f"{design}_{sf_tag(sf)}"
        share = f"/{CONFIG['write_cost_share']}/"
        stands_for = {
            r["label"]: "; ".join(
                e.strip() for e in r["stands_for"].split(";") if share in e
            )
            for r in read(root(sf) / "selection" / tag / "deployed_sets.csv")
        }
        folder = root(sf) / "write_cost" / tag
        per_round = grouped(read(folder / "write_sets.csv"), ("configuration",))
        for r in read(folder / "write_summary.csv"):
            built = [int(x["size_bytes"]) for x in per_round[(r["configuration"],)]]
            rows.append(
                {
                    "design": design,
                    "sf": f"{sf:g}",
                    **r,
                    "size_bytes_min": min(built),
                    "size_bytes_max": max(built),
                    "stands_for": stands_for.get(r["configuration"], ""),
                }
            )
    return rows


def o4():
    sec = RAW / "security"
    rows = [
        {
            "check": "schema validation rejects bad documents",
            "group": r["design"],
            "item": r["category"],
            "cases": r["cases"],
            "as_expected": r["as_expected"],
            "percent": r["percent"],
        }
        for r in read(sec / "integrity_totals.csv")
    ]
    rows += [
        {
            "check": "access control by role",
            "group": r["role"],
            "item": r["expected"],
            "cases": r["operations"],
            "as_expected": r["as_expected"],
            "percent": r["percent"],
        }
        for r in read(sec / "access_totals.csv")
    ]
    for r in read(sec / "conformance.csv"):
        docs, ok = int(r["documents"]), int(r["documents"]) - int(r["failing"])
        rows.append(
            {
                "check": "loaded documents pass the validator",
                "group": r["database"],
                "item": r["collection"],
                "cases": docs,
                "as_expected": ok,
                "percent": f"{100 * ok / docs:.1f}",
            }
        )
    return rows


def candidates(design):
    inst = load(design, 0.1)
    rows = []
    for r in read(RAW / "measurement" / f"{design}_sf0_1" / "candidates.csv"):
        if r["role"] != "selectable":
            continue
        name = r["name"]
        deltas = [col[name] for col in inst["delta"].values() if name in col]
        rows.append(
            {
                "design": design,
                "index": name,
                "collection": r["collection"],
                "key": r["key"],
                "in_minimize": r["in_minimize_true"],
                "size_bytes": r["size_bytes"],
                "build_s": r["build_s"],
                **{
                    f"saving_alone_{m}_even_s": f"{seconds(evaluate({name}, inst, m, 'even')):.6f}"
                    for m in MODELS
                },
                "queries_faster": sum(d > 0 for d in deltas),
                "queries_slower": sum(d < 0 for d in deltas),
            }
        )
    return rows


def setup():
    rows = []

    def add(group, parameter, value, source):
        rows.append(
            {"group": group, "parameter": parameter, "value": value, "source": source}
        )

    for line in (REPO / "docs/setup.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if line.startswith("|") and len(cells) == 2 and cells[0] not in ("Item", "---"):
            add("environment", cells[0], cells[1].replace("`", ""), "docs/setup.md")
    for key, value in CONFIG.items():
        for sub, v in value.items() if isinstance(value, dict) else [("", value)]:
            add("parameter", f"{key}.{sub}".rstrip("."), v, "config.yaml")
    for r in read(RAW / "security/conformance.csv"):
        add(
            "data",
            f"{r['database']}.{r['collection']} documents",
            r["documents"],
            "results/raw/security/conformance.csv",
        )
    for design in ("s2", "s3"):
        folder = RAW / "measurement" / f"{design}_sf0_1"
        cands = [
            r for r in read(folder / "candidates.csv") if r["role"] == "selectable"
        ]
        source = f"results/raw/measurement/{design}_sf0_1/"
        add(
            "workload",
            f"{design} queries",
            len(read(folder / "baseline.csv")),
            source + "baseline.csv",
        )
        add(
            "workload",
            f"{design} candidate indexes",
            len(cands),
            source + "candidates.csv",
        )
        add(
            "workload",
            f"{design} size of all candidates at SF 0.1 (bytes)",
            sum(int(r["size_bytes"]) for r in cands),
            source + "candidates.csv",
        )
    return rows


def visible_overhead():
    """Slowdown of q13 and q22 by number of visible `orders` indexes they do not use (S2, SF 0.1).
    slowdown_s is minus the raw delta_s: positive = slower with the indexes visible."""
    raw = read(RAW / "selection/s2_sf0_1/visible_overhead.csv")
    return [
        {
            "query": r["query"],
            "pass": r["pass"],
            "visible_indexes": r["k"],
            "added_index": r["added"],
            "base_median_s": r["t0_median"],
            "base_sd_s": r["t0_sd"],
            "visible_median_s": r["t_median"],
            "visible_sd_s": r["t_sd"],
            "slowdown_s": f"{-float(r['delta_s']):.6f}",
            "above_noise": r["above_noise"],
            "check": r["check"],
        }
        for r in raw
    ]


def selection_time(name, keys, instance=None):
    """Median and quartiles of the call times of each group. With `instance`: of the median
    of each instance (config.yaml: repeats_per_instance, "median kept")."""
    table = []
    for key, rows in grouped(read(RAW / "selection_time" / name), keys).items():
        per = grouped(rows, (instance,)).values() if instance else [[r] for r in rows]
        values = [statistics.median(float(r["ms"]) for r in g) for g in per]
        table.append(
            {
                **dict(zip(keys, key, strict=True)),
                "calls": len(rows),
                "values": len(values),
                **quartiles(values),
            }
        )
    return table


TABLES = {
    "setup": setup,
    "candidates_s2_sf0_1": lambda: candidates("s2"),
    "candidates_s3_sf0_1": lambda: candidates("s3"),
    "o1_s2_sf0_1": lambda: o1("s2"),
    "o1_s3_sf0_1": lambda: o1("s3"),
    "o2_write_cost": o2,
    "o3_s2_scale": o3,
    "o4_security": o4,
    "visible_overhead_s2_sf0_1": visible_overhead,
    "selection_time_measured": lambda: selection_time(
        "measured.csv", ("design", "sf", "n_candidates", "model", "method")
    ),
    "selection_time_candidates": lambda: selection_time(
        "candidates.csv", ("kind", "n_candidates", "model", "method"), "instance"
    ),
}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("tables", nargs="*", help=f"default: all of {', '.join(TABLES)}")
    ap.add_argument("--out", default=str(REPO / "results/tables"))
    args = ap.parse_args()
    out = Path(args.out).resolve()
    if RAW in (out, *out.parents):
        raise SystemExit("tables are never written under results/raw")
    out.mkdir(parents=True, exist_ok=True)
    for name in args.tables or TABLES:
        rows = TABLES[name]()
        with (out / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"{name}.csv: {len(rows)} rows")


if __name__ == "__main__":
    main()
