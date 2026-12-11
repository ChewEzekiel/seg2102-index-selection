"""Compute every selection of one design and scale factor from the measured files (no timing).

Usage:
  python selectors/run_selection.py --design s2 --sf 0.1
For both models, both weight mixes and every budget share (10% to 90% in steps of 10, plus the
deployed 25/50/75%) it runs naive greedy, greedy and exact. Budget = share x total size of the
selectable candidates. Reads and writes under results/raw, or under --root ROOT in its place.
Writes to results/raw/selection/<design>_sf<sf>/:
  selections.csv         one row per (model, weights, share, method): the chosen indexes, size,
                         predicted saving under its own model and under each model, gap to
                         exact, time to select; also the empty set, build-all and minimize
  deployed_sets.csv      the distinct sets among the deployed shares plus build-all and
                         minimize: label, what each stands for, predicted savings
  enumeration_check.csv  exact against the best of all 2^n subsets, every share
  report.txt             the derived facts: noise filter, gaps, where methods and models differ
Ends with an error if CP-SAT is below greedy, below the enumerated optimum or not OPTIMAL.
"""

import argparse
import csv
import statistics
import time

from selection import (
    MIXES,
    MODELS,
    US,
    evaluate,
    exact,
    exhaustive,
    greedy,
    load,
    naive_greedy,
    raw_root,
    seconds,
    sf_tag,
    size_of,
)

DEPLOYED = (25, 50, 75)
SHARES = sorted({*range(10, 100, 10), *DEPLOYED})
METHODS = ("naive_greedy", "greedy", "exact")


def s(value):
    return f"{seconds(value):.6f}"


def names(joined):
    """The index names of an `indexes` cell ("" = the empty set)."""
    return joined.split(";") if joined else []


def run_method(method, inst, model, mix, budget):
    """(indexes, time to select in ms, CP-SAT's own time in ms or '', status or '')."""
    start = time.perf_counter()
    if method == "exact":
        chosen, total, solver_ms, status = exact(inst, model, mix, budget)
    else:
        chosen = {"naive_greedy": naive_greedy, "greedy": greedy}[method](
            inst, model, mix, budget
        )
        solver_ms, status = "", ""
    ms = (time.perf_counter() - start) * 1000  # the self-check below is not timed
    if method == "exact" and total != evaluate(set(chosen), inst, model, mix):
        raise SystemExit(f"CP-SAT objective differs from evaluate: {model} {mix}")
    return chosen, ms, solver_ms, status


def row(inst, model, mix, method, chosen, **more):
    return {
        "model": model,
        "weights": mix,
        "share_pct": "",
        "deployed": "",
        "budget_bytes": "",
        "method": method,
        "n_indexes": len(chosen),
        "size_bytes": size_of(chosen, inst),
        "saving_s": s(evaluate(set(chosen), inst, model, mix)),
        **{f"saving_{m}_s": s(evaluate(set(chosen), inst, m, mix)) for m in MODELS},
        "gap_s": "",
        "gap_pct": "",
        "select_ms": "",
        "solver_ms": "",
        "status": "",
        **more,
        "indexes": ";".join(chosen),
    }


def select_all(inst):
    """The rows of selections.csv."""
    total_size = sum(inst["size"].values())
    rows = []
    for model in MODELS:
        for mix in MIXES:
            for name, chosen in (
                ("empty", []),
                ("build_all", sorted(inst["size"])),
                ("minimize", inst["minimize"]),
            ):
                rows.append(row(inst, model, mix, name, chosen))
            for share in SHARES:
                budget = total_size * share // 100
                found = {m: run_method(m, inst, model, mix, budget) for m in METHODS}
                best = evaluate(set(found["exact"][0]), inst, model, mix)
                for method, (chosen, ms, solver_ms, status) in found.items():
                    value = evaluate(set(chosen), inst, model, mix)
                    if value > best:
                        raise SystemExit(
                            f"exact below {method}: {model} {mix} {share}%"
                        )
                    rows.append(
                        row(
                            inst,
                            model,
                            mix,
                            method,
                            chosen,
                            share_pct=share,
                            deployed="yes" if share in DEPLOYED else "no",
                            budget_bytes=budget,
                            gap_s=s(best - value),
                            gap_pct=f"{100 * (best - value) / best:.2f}"
                            if best
                            else "",
                            select_ms=f"{ms:.3f}",
                            solver_ms=f"{solver_ms:.3f}" if status else "",
                            status=status,
                        )
                    )
    return rows


def deployed_sets(inst, rows):
    """The distinct sets to build and time: every deployed selection, build-all, minimize."""
    stands = {}
    for r in rows:
        if r["method"] in ("build_all", "minimize"):
            what = r["method"]
        elif r["deployed"] == "yes":
            what = f"{r['model']}/{r['weights']}/{r['share_pct']}/{r['method']}"
        else:
            continue
        found = stands.setdefault(r["indexes"], [])
        if what not in found:
            found.append(what)
    fixed = {
        ";".join(sorted(inst["size"])): "all",
        ";".join(inst["minimize"]): "minimize",
    }
    chosen_only = sorted(
        (k for k in stands if k not in fixed),
        key=lambda k: (size_of(names(k), inst), k),
    )
    labels = {k: f"set{n:02d}" for n, k in enumerate(chosen_only, 1)} | fixed
    out = []
    for key in [*chosen_only, *fixed]:
        chosen = names(key)
        out.append(
            {
                "label": labels[key],
                "n_indexes": len(chosen),
                "size_bytes": size_of(chosen, inst),
                **{
                    f"saving_{model}_{mix}_s": s(
                        evaluate(set(chosen), inst, model, mix)
                    )
                    for model in MODELS
                    for mix in MIXES
                },
                "n_stands_for": len(stands[key]),
                "stands_for": "; ".join(stands[key]),
                "indexes": key,
            }
        )
    return out


def enumeration_check(inst, rows):
    """Exact against every subset, for every share."""
    total_size = sum(inst["size"].values())
    budgets = {total_size * share // 100: share for share in SHARES}
    out = []
    for model in MODELS:
        for mix in MIXES:
            start = time.perf_counter()
            best = exhaustive(inst, model, mix, list(budgets))
            took = time.perf_counter() - start
            for budget, share in budgets.items():
                (mine,) = (
                    evaluate(set(names(r["indexes"])), inst, model, mix)
                    for r in rows
                    if (r["model"], r["weights"], r["share_pct"], r["method"])
                    == (model, mix, share, "exact")
                )
                out.append(
                    {
                        "model": model,
                        "weights": mix,
                        "share_pct": share,
                        "budget_bytes": budget,
                        "subsets": 1 << len(inst["size"]),
                        "exact_saving_s": s(mine),
                        "enumerated_saving_s": s(best[budget]),
                        "equal": "yes" if mine == best[budget] else "no",
                        "enumeration_s": f"{took:.1f}",
                    }
                )
    return out


def report(inst, rows, sets, check):
    """The derived facts as text lines."""
    picked = {
        (r["model"], r["weights"], r["share_pct"], r["method"]): r
        for r in rows
        if r["share_pct"] != ""
    }
    total_size = sum(inst["size"].values())
    kept = sum(len(d) for d in inst["delta"].values())
    lines = [
        f"candidates: {len(inst['size'])}, total size {total_size} bytes",
        "budgets (bytes): "
        + ", ".join(f"{sh}% = {total_size * sh // 100}" for sh in DEPLOYED),
        "",
        f"noise filter: {kept} (query, index) pairs count with their signed saving",
        f"pairs with |delta_s| > 0.1 s set to 0: {len(inst['dropped'])}",
        *(f"  {q}  {i}  {d / US:+.6f} s" for q, i, d in inst["dropped"]),
        "",
        "gap to exact in model saving, % (naive greedy / greedy), by share:",
    ]
    for model in MODELS:
        for mix in MIXES:
            cells = [
                f"{sh}%: {picked[model, mix, sh, 'naive_greedy']['gap_pct']} / "
                f"{picked[model, mix, sh, 'greedy']['gap_pct']}"
                for sh in SHARES
            ]
            lines.append(f"  {model} {mix}: " + "; ".join(cells))
    lines += ["", "shares at which the methods do not all choose the same set:"]
    for model in MODELS:
        for mix in MIXES:
            differ = [
                f"{sh}%" + ("" if sh in DEPLOYED else " (sweep)")
                for sh in SHARES
                if len({picked[model, mix, sh, m]["indexes"] for m in METHODS}) > 1
            ]
            lines.append(f"  {model} {mix}: {', '.join(differ) or 'none'}")
    lines += ["", "shares that give the same set (per method):"]
    for model in MODELS:
        for mix in MIXES:
            for method in METHODS:
                groups = {}
                for sh in SHARES:
                    groups.setdefault(
                        picked[model, mix, sh, method]["indexes"], []
                    ).append(sh)
                same = [
                    "=".join(f"{sh}%" for sh in g)
                    for g in groups.values()
                    if len(g) > 1
                ]
                lines.append(f"  {model} {mix} {method}: {', '.join(same) or 'none'}")
    distinct = len(
        {
            r["indexes"]
            for r in rows
            if r["deployed"] == "yes" and r["method"] in METHODS
        }
    )
    lines += [
        "",
        (
            f"distinct sets among the deployed selections: {distinct}"
            f" (of {len(MODELS) * len(MIXES) * len(DEPLOYED) * len(METHODS)} selections)"
        ),
        "",
        "exact, optimistic against harm_aware (indexes only one of them chooses):",
    ]
    for mix in MIXES:
        for sh in SHARES:
            opt = set(names(picked["optimistic", mix, sh, "exact"]["indexes"]))
            harm = set(names(picked["harm_aware", mix, sh, "exact"]["indexes"]))
            lines.append(
                f"  {mix} {sh}%: only optimistic: {', '.join(sorted(opt - harm)) or '-'}"
                f" | only harm_aware: {', '.join(sorted(harm - opt)) or '-'}"
            )
    never = sorted(
        set(inst["size"])
        - {
            i
            for r in picked.values()
            if r["model"] == "harm_aware"
            for i in names(r["indexes"])
        }
    )
    lines += [
        "",
        f"indexes harm_aware never chooses (any method, share, weights): {len(never)}",
    ]
    lines += [f"  {i}" for i in never]
    lines += ["", "time to select, ms (min / median / max over all selections):"]
    for method in METHODS:
        ms = [float(r["select_ms"]) for r in picked.values() if r["method"] == method]
        lines.append(
            f"  {method}: {min(ms):.3f} / {statistics.median(ms):.3f} / {max(ms):.3f}"
        )
    solver = [float(r["solver_ms"]) for r in picked.values() if r["solver_ms"]]
    lines.append(
        f"  CP-SAT's own time: {min(solver):.3f} / {statistics.median(solver):.3f}"
        f" / {max(solver):.3f}; status OPTIMAL in"
        f" {sum(r['status'] == 'OPTIMAL' for r in picked.values())} of {len(solver)}"
    )
    ok = sum(r["equal"] == "yes" for r in check)
    lines += [
        "",
        (
            f"enumeration check: exact equals the best of {check[0]['subsets']} subsets"
            f" in {ok} of {len(check)} cases"
        ),
    ]
    return lines


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--design", choices=["s2", "s3"], required=True)
    p.add_argument("--sf", type=float, required=True)
    p.add_argument(
        "--root", help="folder used in place of results/raw (new runs, smoke tests)"
    )
    args = p.parse_args()

    inst = load(args.design, args.sf, args.root)
    folder = raw_root(args.root) / "selection" / f"{args.design}_{sf_tag(args.sf)}"
    folder.mkdir(parents=True, exist_ok=True)
    rows = select_all(inst)
    sets = deployed_sets(inst, rows)
    check = enumeration_check(inst, rows)
    if any(r["equal"] != "yes" for r in check):
        raise SystemExit("enumeration check FAILED: exact is not the true optimum")
    write_csv(folder / "selections.csv", rows)
    write_csv(folder / "deployed_sets.csv", sets)
    write_csv(folder / "enumeration_check.csv", check)
    text = "\n".join(report(inst, rows, sets, check))
    (folder / "report.txt").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
