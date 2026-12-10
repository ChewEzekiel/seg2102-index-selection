"""Measured check of the chosen sets: the repeated runs and the summary table.

Usage:
  python selectors/validate.py --design s2 --sf 0.1            # run what is missing, summarise
  python selectors/validate.py --design s2 --sf 0.1 --no-run   # only rebuild the summary
Reads deployed_sets.csv (run_selection.py). Three rounds; each round runs the base-against-base
control (A/A, label aa_r<n>) and then every set (label <set>_r<n>) with
harness/run_configuration.py, which builds the set and times the workload in paired blocks. A
label that already has a row in configurations.csv is not run again, so a stopped session can
be continued. All files are in results/raw/selection/<design>_sf<sf>/:
  configurations.csv, config_<label>.csv, runs.csv, wall_time.csv, power_state.csv   (the runs)
  validation.csv         per set, weight mix and query scope (all 21, or without q12 q13 q22):
                         the three paired savings, mean, SD, the A/A savings, real or not,
                         predicted saving and error per model, difference to build-all and
                         minimize, retention, result check
  validation_report.txt  the derived facts
A saving is real only if its absolute mean is above the largest absolute A/A saving.
Retention = saving / build-all saving, only where the build-all saving is positive and real.
"""

import argparse
import copy
import ctypes
import statistics
import subprocess
import sys

from run_selection import DEPLOYED, METHODS, names, write_csv
from selection import (
    MIXES,
    MODELS,
    REPO,
    W_SCALE,
    evaluate,
    load,
    read,
    seconds,
    sf_tag,
)

ROUNDS = (1, 2, 3)
SCOPES = {"all": (), "without q12 q13 q22": ("q12", "q13", "q22")}


def keep_awake():
    """Ask Windows not to go to sleep while this process runs (a sleep kills a timing run)."""
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)


def stored_runs(folder, sets):
    """Labels already run; stops if one was run with other indexes than its set has now."""
    if not (folder / "configurations.csv").exists():
        return set()
    now = {s["label"]: sorted(names(s["indexes"])) for s in sets} | {"aa": []}
    done = {
        r["label"]: sorted(names(r["indexes"]))
        for r in read(folder / "configurations.csv")
    }
    for label, indexes in done.items():
        if now.get(label.rsplit("_r", 1)[0]) != indexes:
            raise SystemExit(
                f"{label}: the stored run does not match deployed_sets.csv;"
                " move the old run files away and run again"
            )
    return set(done)


def run_missing(design, sf, folder, sets, done):
    todo = [
        (f"{label}_r{n}", indexes)
        for n in ROUNDS
        for label, indexes in [
            ("aa", []),
            *((s["label"], names(s["indexes"])) for s in sets),
        ]
    ]
    keep_awake()
    for label, indexes in todo:
        if label in done:
            continue
        print(f"--- {label}", flush=True)
        subprocess.run(
            [
                sys.executable,
                str(REPO / "harness/run_configuration.py"),
                *("--design", design, "--sf", str(sf), "--label", label),
                *("--out", str(folder), "--indexes", *indexes),
            ],
            check=True,  # an invalid run or a failed result check stops the session
        )


def saving(config_rows, weight, mix, skip):
    """(base total, saving) of one run: sum of weight x median over the queries not skipped."""
    base = cfg = 0.0
    for r in config_rows:
        if r["query"] not in skip:
            w = weight[r["query"]][mix] / W_SCALE
            base += w * float(r["t0_median"])
            cfg += w * float(r["t_median"])
    return base, base - cfg


def judge(savings, aa):
    """(mean, SD, largest |A/A saving|, real?) of the paired savings of one set."""
    mean = statistics.mean(savings)
    limit = max(abs(a) for a in aa)
    return mean, statistics.stdev(savings), limit, abs(mean) > limit


def retention(mean, all_mean, all_real):
    """Share of the build-all saving a set keeps, or why that is undefined."""
    if not all_real:
        return "undefined: build-all saving not above the A/A savings"
    if all_mean <= 0:
        return "undefined: build-all saving is negative"
    return f"{mean / all_mean:.4f}"


def summarise(design, sf, folder, sets):
    """The rows of validation.csv."""
    inst = load(design, sf)
    labels = ["aa", *(s["label"] for s in sets)]
    runs = {
        (label, n): read(folder / f"config_{label}_r{n}.csv")
        for label in labels
        for n in ROUNDS
    }
    by_label = {s["label"]: s for s in sets}
    rows = []
    for scope, skip in SCOPES.items():
        scoped = copy.deepcopy(inst)  # the model's prediction for the same queries
        for q in skip:
            scoped["weight"][q] = dict.fromkeys(MIXES, 0)
        for mix in MIXES:
            got = {
                label: [
                    saving(runs[label, n], inst["weight"], mix, skip) for n in ROUNDS
                ]
                for label in labels
            }
            aa = [s for _, s in got["aa"]]
            stat = {k: judge([s for _, s in v], aa) for k, v in got.items()}
            for label in labels:
                mean, sd, limit, real = stat[label]
                chosen = (
                    set(names(by_label[label]["indexes"])) if label != "aa" else set()
                )
                row = {
                    "label": label,
                    "weights": mix,
                    "queries": scope,
                    "n_indexes": len(chosen),
                    "size_bytes": sum(inst["size"][i] for i in chosen),
                    "base_total_mean_s": f"{statistics.mean(b for b, _ in got[label]):.6f}",
                    **{f"saving_r{n}_s": f"{got[label][n - 1][1]:.6f}" for n in ROUNDS},
                    "saving_mean_s": f"{mean:.6f}",
                    "saving_sd_s": f"{sd:.6f}",
                    "aa_max_abs_s": f"{limit:.6f}",
                    "real": "" if label == "aa" else "yes" if real else "no",
                }
                for model in MODELS:
                    predicted = seconds(evaluate(chosen, scoped, model, mix))
                    row[f"predicted_{model}_s"] = f"{predicted:.6f}"
                    row[f"error_{model}_s"] = f"{predicted - mean:.6f}"
                row["minus_all_s"] = f"{mean - stat['all'][0]:.6f}"
                row["minus_minimize_s"] = f"{mean - stat['minimize'][0]:.6f}"
                row["retention"] = (
                    ""
                    if label in ("aa", "all")
                    else retention(mean, stat["all"][0], stat["all"][3])
                )
                row["failed_checks"] = ";".join(
                    sorted(
                        {
                            r["query"]
                            for n in ROUNDS
                            for r in runs[label, n]
                            if r["check"] != "ok" and not r["check"].startswith("tie")
                        }
                    )
                )
                row["stands_for"] = (
                    "" if label == "aa" else by_label[label]["stands_for"]
                )
                rows.append(row)
    return rows


def report(folder, sets, rows):
    """The derived facts as text lines."""
    at = {(r["label"], r["weights"], r["queries"]): r for r in rows}
    chosen = [s["label"] for s in sets if s["label"].startswith("set")]
    label_of = {
        what: s["label"] for s in sets for what in s["stands_for"].split("; ")
    }  # "model/mix/share/method" -> label
    lines = []
    for scope in SCOPES:
        lines += [f"=== queries: {scope} ==="]
        for mix in MIXES:
            aa = at["aa", mix, scope]
            lines += [
                "",
                f"[{mix}] A/A savings: "
                + ", ".join(aa[f"saving_r{n}_s"] for n in ROUNDS)
                + f" s; largest absolute {aa['aa_max_abs_s']} s",
            ]
            for label in ("all", "minimize"):
                r = at[label, mix, scope]
                lines.append(
                    f"[{mix}] {label}: saving {r['saving_mean_s']} s (SD {r['saving_sd_s']}),"
                    f" real {r['real']}"
                )
            real = [x for x in chosen if at[x, mix, scope]["real"] == "yes"]
            gain = [x for x in real if float(at[x, mix, scope]["saving_mean_s"]) > 0]
            lines.append(
                f"[{mix}] selected sets with a real saving: {len(real)} of {len(chosen)}"
                f" ({len(gain)} faster than base, {len(real) - len(gain)} slower)"
            )
            best = max(chosen, key=lambda x: float(at[x, mix, scope]["saving_mean_s"]))
            r = at[best, mix, scope]
            lines.append(
                f"[{mix}] best selected set: {best}, saving {r['saving_mean_s']} s"
                f" (SD {r['saving_sd_s']}), real {r['real']}, minus build-all"
                f" {r['minus_all_s']} s, minus minimize {r['minus_minimize_s']} s,"
                f" retention {r['retention']}"
            )
            for other in ("all", "minimize"):
                limit = float(aa["aa_max_abs_s"])
                above = [
                    x
                    for x in chosen
                    if float(at[x, mix, scope][f"minus_{other}_s"]) > limit
                ]
                lines.append(
                    f"[{mix}] selected sets above {other} by more than the largest A/A"
                    f" saving: {len(above)} of {len(chosen)}"
                )
            for model in MODELS:
                errors = [
                    abs(float(at[x, mix, scope][f"error_{model}_s"]))
                    for x in [*chosen, "all", "minimize"]
                ]
                lines.append(
                    f"[{mix}] {model}: mean |predicted - measured| {statistics.mean(errors):.6f} s,"
                    f" largest {max(errors):.6f} s, over {len(errors)} sets"
                )
            lines.append(
                f"[{mix}] measured saving of each selection (mean of {len(ROUNDS)}, s):"
            )
            for model in MODELS:
                for share in DEPLOYED:
                    cells = []
                    for method in METHODS:
                        label = label_of[f"{model}/{mix}/{share}/{method}"]
                        r = at[label, mix, scope]
                        cells.append(
                            f"{method} {label} {float(r['saving_mean_s']):+.3f}"
                            f" ({'real' if r['real'] == 'yes' else 'not real'})"
                        )
                    lines.append(f"  {model} {share}%: " + "; ".join(cells))
        lines.append("")
    wall = [
        float(r["seconds"])
        for r in read(folder / "wall_time.csv")
        if r["step"].startswith("configuration:")
    ]
    failed = sorted({r["label"] for r in rows if r["failed_checks"]})
    lines += [
        (
            f"configuration runs: {len(wall)}, {sum(wall):.0f} s in total,"
            f" {statistics.mean(wall):.0f} s per run"
        ),
        f"result check failed in: {', '.join(failed) or 'none'}",
    ]
    return lines


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--sf", type=float, required=True)
    p.add_argument("--no-run", action="store_true", help="only rebuild the summary")
    args = p.parse_args()

    folder = REPO / "results/raw/selection" / f"{args.design}_{sf_tag(args.sf)}"
    sets = read(folder / "deployed_sets.csv")
    done = stored_runs(folder, sets)
    if not args.no_run:
        run_missing(args.design, args.sf, folder, sets, done)
    rows = summarise(args.design, args.sf, folder, sets)
    write_csv(folder / "validation.csv", rows)
    text = "\n".join(report(folder, sets, rows))
    (folder / "validation_report.txt").write_text(text + "\n", encoding="utf-8")
    print(text)
    if any(r["failed_checks"] for r in rows):
        raise SystemExit("result check FAILED under a chosen set")


if __name__ == "__main__":
    main()
