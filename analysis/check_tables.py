"""Re-check every number in results/tables/ against the raw result files; fail on a mismatch.

This script shares no code with build_tables.py and takes a second route where one exists:
measured means and SDs come from the per-run lines of configurations.csv (not validation.csv),
predicted savings from selections.csv and deployed_sets.csv, stand-alone savings from
benefit_matrix.csv and the weights file, write cost from the per-round lines of write_sets.csv,
quartiles from numpy. It also fails if a table or a row is missing, and if a set above SF 0.1
was not selected with the weights and share of `scale` in config.yaml. It writes nothing.

    python analysis/check_tables.py
"""

import argparse
import csv
import statistics
import sys
from pathlib import Path

import numpy as np
import yaml

REPO = Path(__file__).resolve().parents[1]
RAW = REPO / "results/raw"
SECONDS, RATIO, MS, PCT = 5e-6, 2e-4, 2e-3, 0.06  # rounding of the stored values
DIFF_OF_ROUNDED = (
    2e-6  # t_median - t0_median: two medians stored to 6 decimals, one 6-decimal value
)
CONFIG = yaml.safe_load((REPO / "config.yaml").read_text(encoding="utf-8"))
TABLES = (
    "setup",
    "candidates_s2_sf0_1",
    "candidates_s3_sf0_1",
    "o1_s2_sf0_1",
    "o1_s3_sf0_1",
    "o2_write_cost",
    "o3_s2_scale",
    "o4_security",
    "visible_overhead_s2_sf0_1",
    "selection_time_measured",
    "selection_time_candidates",
)
REFERENCE = {"all": "build_all", "minimize": "minimize", "aa": "aa_control"}
problems, checked = [], 0


def read(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def tag(design, sf):
    return f"{design}_sf{sf}".replace(".", "_")


def root(sf):
    return RAW if sf == "0.1" else RAW / "scale"


def same(where, column, shown, raw, tol=0.0):
    """Count one check; record it if the table value differs from the raw value."""
    global checked
    checked += 1
    try:
        ok = abs(float(shown) - float(raw)) <= tol
    except (TypeError, ValueError):
        ok = str(shown) == str(raw)
    if not ok:
        problems.append(
            f"{where}: {column} is {shown!r} in the table, {raw!r} from the raw files"
        )


def yes(flag):
    return "yes" if flag else "no"


def retention(mean, all_mean, all_spread, aa, not_real):
    """Share of the build-all saving a set keeps; all_spread is the SD (strict rule) or 0."""
    if abs(all_mean) - all_spread <= aa:
        return f"undefined: build-all saving not {not_real}"
    if all_mean <= 0:
        return "undefined: build-all saving is negative"
    return mean / all_mean


def check_sets(name, rows):
    scale, expected = CONFIG["scale"], 0
    sessions = {(r["design"], r["sf"]) for r in rows}
    for design, sf in sessions:
        labels = {
            x["label"].rsplit("_r", 1)[0]
            for x in read(
                root(sf) / "selection" / tag(design, sf) / "configurations.csv"
            )
        }
        shares = (
            CONFIG["deployed_shares"] if name.startswith("o1_") else scale["shares"]
        )
        expected += 2 * (2 * len(shares) * 3 + len(labels & set(REFERENCE)))
    same(f"{name}.csv", "number of rows", len(rows), expected)
    for n, r in enumerate(rows, start=2):
        where, w = f"{name}.csv line {n}", r["reported_weights"]
        folder = root(r["sf"]) / "selection" / tag(r["design"], r["sf"])
        runs = {x["label"]: x for x in read(folder / "configurations.csv")}

        def rounds(label, column, runs=runs):
            return [
                float(x[column])
                for k, x in runs.items()
                if k.rsplit("_r", 1)[0] == label
            ]

        saving = rounds(r["set"], f"saving_{w}_s")
        mean, sd = statistics.mean(saving), statistics.stdev(saving)
        base = statistics.mean(rounds(r["set"], f"base_{w}_s"))
        aa = max(abs(x) for x in rounds("aa", f"saving_{w}_s"))
        build_all = rounds("all", f"saving_{w}_s")
        all_mean, all_sd = statistics.mean(build_all), statistics.stdev(build_all)
        same(where, "base_total_s", r["base_total_s"], base, SECONDS)
        same(where, "with_set_total_s", r["with_set_total_s"], base - mean, SECONDS)
        same(where, "measured_saving_s", r["measured_saving_s"], mean, SECONDS)
        same(where, "measured_sd_s", r["measured_sd_s"], sd, SECONDS)
        same(where, "aa_max_abs_s", r["aa_max_abs_s"], aa, SECONDS)
        same(
            where, "minus_build_all_s", r["minus_build_all_s"], mean - all_mean, SECONDS
        )
        built = runs[f"{r['set']}_r1"]
        same(where, "n_indexes", r["n_indexes"], built["n_indexes"])
        same(where, "size_bytes", r["size_bytes"], built["size_bytes"])
        strict = retention(mean, all_mean, all_sd, aa, "real by the strict rule")
        first = retention(mean, all_mean, 0, aa, "above the A/A savings")
        blank = r["set"] == "aa"
        same(where, "real", r["real"], "" if blank else yes(abs(mean) > aa))
        same(
            where,
            "real_strict",
            r["real_strict"],
            "" if blank else yes(abs(mean) - sd > aa),
        )
        same(where, "retention", r["retention"], "" if blank else strict, RATIO)
        same(
            where,
            "retention_first_rule",
            r["retention_first_rule"],
            "" if r["set"] in ("aa", "all") else first,
            RATIO,
        )
        chosen_with = r["selected_with_weights"]
        if r["sf"] != "0.1" or name.startswith("o3_"):
            same(
                where,
                "selected with the weights of `scale`",
                chosen_with in scale["weights"],
                True,
            )
            same(
                where,
                "share of `scale`",
                r["share_pct"] in ("", *map(str, scale["shares"])),
                True,
            )
        if not r["model"]:
            same(where, "method", r["method"], REFERENCE[r["set"]])
            continue
        (s,) = [
            x
            for x in read(folder / "selections.csv")
            if (x["model"], x["weights"], x["share_pct"], x["method"])
            == (r["model"], chosen_with, r["share_pct"], r["method"])
        ]
        same(
            where,
            "the set is the selection",
            sorted(built["indexes"].split(";")),
            sorted(s["indexes"].split(";")),
        )
        for column, source in (
            ("budget_bytes", "budget_bytes"),
            ("gap_to_exact_s", "gap_s"),
            ("gap_to_exact_pct", "gap_pct"),
            ("select_ms", "select_ms"),
        ):
            same(where, column, r[column], s[source])
        (deployed,) = [
            x for x in read(folder / "deployed_sets.csv") if x["label"] == r["set"]
        ]
        predicted = float(deployed[f"saving_{r['model']}_{w}_s"])
        if chosen_with == w:
            same(
                where,
                "predicted (selections.csv)",
                r["predicted_saving_s"],
                s["saving_s"],
                SECONDS,
            )
        same(where, "predicted_saving_s", r["predicted_saving_s"], predicted, SECONDS)
        same(
            where,
            "predicted_minus_measured_s",
            r["predicted_minus_measured_s"],
            predicted - mean,
            SECONDS,
        )
        if "select_median_ms" in r:
            ms = [
                float(x["ms"])
                for x in read(RAW / "selection_time/measured.csv")
                if (x["design"], x["sf"], x["model"], x["method"])
                == (r["design"], r["sf"], r["model"], r["method"])
            ]
            q1, median, q3 = np.percentile(ms, [25, 50, 75])
            same(where, "select_median_ms", r["select_median_ms"], median, MS)
            same(where, "select_iqr_ms", r["select_iqr_ms"], q3 - q1, MS)


def check_candidates(name, rows):
    design = rows[0]["design"]
    folder = RAW / "measurement" / f"{design}_sf0_1"
    raw = {x["name"]: x for x in read(folder / "candidates.csv")}
    weight = {
        x["pipeline"].split("_mongo_")[0]: float(x["even"])
        for x in read(REPO / "workloads/frozen" / f"weights_{design}.csv")
    }
    matrix = [
        x
        for x in read(folder / "benefit_matrix.csv")
        if x["used"] == "yes" and x["above_noise"] == "yes"
    ]
    same(
        f"{name}.csv",
        "number of rows",
        len(rows),
        sum(x["role"] == "selectable" for x in raw.values()),
    )
    for n, r in enumerate(rows, start=2):
        where, c = f"{name}.csv line {n}", raw[r["index"]]
        deltas = [
            (weight[x["query"]], round(float(x["delta_s"]), 6))
            for x in matrix
            if x["index"] == r["index"]
        ]
        for column, source in (
            ("collection", "collection"),
            ("key", "key"),
            ("in_minimize", "in_minimize_true"),
            ("size_bytes", "size_bytes"),
            ("build_s", "build_s"),
        ):
            same(where, column, r[column], c[source])
        same(
            where,
            "saving_alone_optimistic_even_s",
            r["saving_alone_optimistic_even_s"],
            sum(w * d for w, d in deltas if d > 0),
            SECONDS,
        )
        same(
            where,
            "saving_alone_harm_aware_even_s",
            r["saving_alone_harm_aware_even_s"],
            sum(w * d for w, d in deltas),
            SECONDS,
        )
        same(
            where, "queries_faster", r["queries_faster"], sum(d > 0 for _, d in deltas)
        )
        same(
            where, "queries_slower", r["queries_slower"], sum(d < 0 for _, d in deltas)
        )


def check_write_cost(name, rows):
    share, expected = f"/{CONFIG['write_cost_share']}/", 0
    for design, sf in {(r["design"], r["sf"]) for r in rows}:
        folder = root(sf) / "write_cost" / tag(design, sf)
        expected += len({x["configuration"] for x in read(folder / "write_sets.csv")})
    same(f"{name}.csv", "number of rows", len(rows), expected)
    for n, r in enumerate(rows, start=2):
        where = f"{name}.csv line {n}"
        folder = root(r["sf"]) / "write_cost" / tag(r["design"], r["sf"])
        per_round = read(folder / "write_sets.csv")
        deployed = read(
            root(r["sf"])
            / "selection"
            / tag(r["design"], r["sf"])
            / "deployed_sets.csv"
        )
        stands_for = [
            e.strip()
            for x in deployed
            if x["label"] == r["configuration"]
            for e in x["stands_for"].split(";")
            if share in e
        ]
        same(where, "stands_for", r["stands_for"], "; ".join(stands_for))
        mine = [x for x in per_round if x["configuration"] == r["configuration"]]
        rate = [float(x["docs_per_s"]) for x in mine]
        slow = [float(x["slowdown_pct"]) for x in mine]
        aa = max(
            abs(float(x["slowdown_pct"]))
            for x in per_round
            if x["configuration"] == "none_again"
        )
        same(where, "rounds", r["rounds"], len(mine))
        same(where, "n_indexes", r["n_indexes"], mine[0]["n_indexes"])
        same(where, "size_bytes", r["size_bytes"], mine[0]["size_bytes"])
        same(where, "docs", r["docs"], mine[0]["docs"])
        sizes = [int(x["size_bytes"]) for x in mine]
        same(where, "size_bytes_min", r["size_bytes_min"], min(sizes))
        same(where, "size_bytes_max", r["size_bytes_max"], max(sizes))
        same(
            where, "docs_per_s_mean", r["docs_per_s_mean"], statistics.mean(rate), 0.06
        )
        same(where, "docs_per_s_sd", r["docs_per_s_sd"], statistics.stdev(rate), 0.06)
        same(
            where,
            "slowdown_pct_mean",
            r["slowdown_pct_mean"],
            statistics.mean(slow),
            MS,
        )
        same(where, "slowdown_pct_sd", r["slowdown_pct_sd"], statistics.stdev(slow), MS)
        same(where, "aa_max_abs_pct", r["aa_max_abs_pct"], aa, MS)
        mean, sd = statistics.mean(slow), statistics.stdev(slow)
        blank = r["configuration"] in ("none", "none_again")
        same(where, "above_aa", r["above_aa"], "" if blank else yes(mean > aa))
        same(
            where,
            "above_aa_strict",
            r["above_aa_strict"],
            "" if blank else yes(mean - sd > aa),
        )


def check_security(name, rows):
    sec = RAW / "security"
    raw = {
        ("schema validation rejects bad documents", x["design"], x["category"]): (
            x["cases"],
            x["as_expected"],
        )
        for x in read(sec / "integrity_totals.csv")
    }
    raw |= {
        ("access control by role", x["role"], x["expected"]): (
            x["operations"],
            x["as_expected"],
        )
        for x in read(sec / "access_totals.csv")
    }
    raw |= {
        ("loaded documents pass the validator", x["database"], x["collection"]): (
            x["documents"],
            int(x["documents"]) - int(x["failing"]),
        )
        for x in read(sec / "conformance.csv")
    }
    same(f"{name}.csv", "number of rows", len(rows), len(raw))
    for n, r in enumerate(rows, start=2):
        where = f"{name}.csv line {n}"
        cases, ok = raw[r["check"], r["group"], r["item"]]
        same(where, "cases", r["cases"], cases)
        same(where, "as_expected", r["as_expected"], ok)
        same(where, "percent", r["percent"], 100 * int(ok) / int(cases), PCT)


def check_visible_overhead(name, rows):
    raw = read(RAW / "selection/s2_sf0_1/visible_overhead.csv")
    same(f"{name}.csv", "number of rows", len(rows), len(raw))
    for n, (r, x) in enumerate(zip(rows, raw, strict=False), start=2):
        where = f"{name}.csv line {n}"
        for column, source in (
            ("query", "query"),
            ("pass", "pass"),
            ("visible_indexes", "k"),
            ("added_index", "added"),
            ("base_median_s", "t0_median"),
            ("base_sd_s", "t0_sd"),
            ("visible_median_s", "t_median"),
            ("visible_sd_s", "t_sd"),
            ("above_noise", "above_noise"),
            ("check", "check"),
        ):
            same(where, column, r[column], x[source])
        same(where, "slowdown_s", r["slowdown_s"], -float(x["delta_s"]), SECONDS)
        same(
            where,
            "slowdown_s (from the medians)",
            r["slowdown_s"],
            float(x["t_median"]) - float(x["t0_median"]),
            DIFF_OF_ROUNDED,
        )


def check_setup(name, rows):
    config = CONFIG
    setup_doc = (REPO / "docs/setup.md").read_text(encoding="utf-8").replace("`", "")
    documents = {
        f"{x['database']}.{x['collection']} documents": x["documents"]
        for x in read(RAW / "security/conformance.csv")
    }
    for n, r in enumerate(rows, start=2):
        where = f"{name}.csv line {n}"
        if r["group"] == "environment":
            same(
                where,
                "value",
                f"| {r['parameter']} | {r['value']} |" in setup_doc,
                True,
            )
        elif r["group"] == "parameter":
            value = config
            for part in r["parameter"].split("."):
                value = value[part]
            same(where, "value", r["value"], value)
        elif r["group"] == "data":
            same(where, "value", r["value"], documents[r["parameter"]])
        else:
            design, what = r["parameter"].split(" ", 1)
            folder = RAW / "measurement" / f"{design}_sf0_1"
            sizes = [
                int(x["size_bytes"])
                for x in read(folder / "candidates.csv")
                if x["role"] == "selectable"
            ]
            raw = {
                "queries": len(read(folder / "baseline.csv")),
                "candidate indexes": len(sizes),
            }
            same(where, "value", r["value"], raw.get(what, sum(sizes)))


def check_selection_time(name, rows):
    source = name.removeprefix("selection_time_") + ".csv"
    raw = read(RAW / "selection_time" / source)
    keys = [k for k in rows[0] if k in raw[0]]
    for n, r in enumerate(rows, start=2):
        where = f"{name}.csv line {n}"
        mine = [x for x in raw if all(x[k] == r[k] for k in keys)]
        # candidates.csv: the median of the calls of each instance; measured.csv: every call
        instances = {x.get("instance", x["repeat"]) for x in mine}
        values = [
            np.median(
                [float(x["ms"]) for x in mine if x.get("instance", x["repeat"]) == i]
            )
            for i in instances
        ]
        q1, median, q3 = np.percentile(values, [25, 50, 75])
        same(where, "calls", r["calls"], len(mine))
        same(where, "values", r["values"], len(values))
        for column, value in (
            ("median_ms", median),
            ("q1_ms", q1),
            ("q3_ms", q3),
            ("iqr_ms", q3 - q1),
        ):
            same(where, column, r[column], value, MS)
    same(
        f"{name}.csv", "calls in all rows", sum(int(r["calls"]) for r in rows), len(raw)
    )


CHECKS = {
    "setup": check_setup,
    "candidates_": check_candidates,
    "o1_": check_sets,
    "o2_": check_write_cost,
    "o3_": check_sets,
    "o4_": check_security,
    "visible_overhead_": check_visible_overhead,
    "selection_time_": check_selection_time,
}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tables", default=str(REPO / "results/tables"))
    args = ap.parse_args()
    files = sorted(Path(args.tables).glob("*.csv"))
    if sorted(f.stem for f in files) != sorted(TABLES):
        raise SystemExit(f"{args.tables} must hold exactly these tables: {TABLES}")
    for path in files:
        (check,) = [f for prefix, f in CHECKS.items() if path.stem.startswith(prefix)]
        before = checked
        check(path.stem, read(path))
        print(f"{path.name}: {checked - before} values checked")
    if problems:
        print(*problems, sep="\n", file=sys.stderr)
        raise SystemExit(
            f"{len(problems)} of {checked} values differ from the raw files"
        )
    print(f"all {checked} values agree with the raw files")


if __name__ == "__main__":
    main()
