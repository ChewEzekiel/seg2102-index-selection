"""How long each method takes to choose a set (no database is used).

Two files in a new folder (default results/raw/selection_time/, which must not exist yet):

- measured.csv: the real problems. Every model and method at the 50% budget with even weights,
  timed `repeats` times, for S2 and S3 at SF 0.1 and S2 at SF 0.3 and SF 1.
- candidates.csv: time against the number of candidate indexes.
  - real_subset: random subsets of the real S2 candidates at SF 0.1.
  - synthetic: made-up problems. Each made-up index copies the size and the savings of one real
    S2 index picked at random, each changed by up to +/- `synthetic_jitter`. They are not
    measurements of any index and are labelled "synthetic" everywhere.

Every parameter comes from `selection_time` in config.yaml. The time of one call covers the
whole method, as in run_selection.py. `exact` stops with an error if CP-SAT does not report
OPTIMAL, so every stored exact call is an optimal solve.

    python selectors/selection_time.py
"""

import argparse
import random
import time
from pathlib import Path

import yaml
from run_selection import write_csv
from selection import MODELS, REPO, exact, greedy, load, naive_greedy

METHODS = {"naive_greedy": naive_greedy, "greedy": greedy, "exact": exact}
SCALE_ROOT = "results/raw/scale"
MEASURED = (
    ("s2", 0.1, None),
    ("s3", 0.1, None),
    ("s2", 0.3, SCALE_ROOT),
    ("s2", 1, SCALE_ROOT),
)


def subset(inst, names):
    """The same problem with only the named candidates."""
    delta = {}
    for key, col in inst["delta"].items():
        kept = {i: d for i, d in col.items() if i in names}
        if kept:
            delta[key] = kept
    return {**inst, "size": {i: inst["size"][i] for i in names}, "delta": delta}


def synthetic(inst, n, rng, jitter):
    """A made-up problem with n candidates, resampled from the real ones."""
    real = sorted(inst["size"])
    size, delta = {}, {}
    for k in range(n):
        src, name = rng.choice(real), f"syn{k:03d}"
        f_size = 1 + rng.uniform(-jitter, jitter)
        f_save = 1 + rng.uniform(-jitter, jitter)
        size[name] = max(1, round(inst["size"][src] * f_size))
        for key, col in inst["delta"].items():
            if src in col:
                delta.setdefault(key, {})[name] = round(col[src] * f_save)
    return {**inst, "size": size, "delta": delta}


def timed(method, inst, model, share):
    """(ms, solver status or "") of one call at the given budget share, even weights."""
    budget = sum(inst["size"].values()) * share // 100
    start = time.perf_counter()
    found = METHODS[method](inst, model, "even", budget)
    ms = (time.perf_counter() - start) * 1000
    return ms, found[3] if method == "exact" else ""


def rows_for(inst, share, repeats, **labels):
    for model in MODELS:
        for method in METHODS:
            for repeat in range(1, repeats + 1):
                ms, status = timed(method, inst, model, share)
                yield {
                    **labels,
                    "n_candidates": len(inst["size"]),
                    "model": model,
                    "method": method,
                    "repeat": repeat,
                    "ms": f"{ms:.3f}",
                    "status": status,
                }


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(REPO / "results/raw/selection_time"))
    args = ap.parse_args()
    p = yaml.safe_load((REPO / "config.yaml").read_text(encoding="utf-8"))[
        "selection_time"
    ]
    out = Path(args.out).resolve()
    if out.exists():
        raise SystemExit(f"{out} exists: nothing is ever overwritten")

    measured = []
    for design, sf, root in MEASURED:
        inst = load(design, sf, REPO / root if root else None)
        measured += rows_for(inst, p["share"], p["repeats"], design=design, sf=sf)

    base, rng, cands = load("s2", 0.1), random.Random(p["seed"]), []
    for n in p["subset_sizes"]:
        for k in range(1, p["subsets_per_size"] + 1):
            inst = subset(base, rng.sample(sorted(base["size"]), n))
            cands += rows_for(
                inst,
                p["share"],
                p["repeats_per_instance"],
                kind="real_subset",
                instance=k,
            )
    for n in p["synthetic_sizes"]:
        for k in range(1, p["synthetic_per_size"] + 1):
            inst = synthetic(base, n, rng, p["synthetic_jitter"])
            cands += rows_for(
                inst,
                p["share"],
                p["repeats_per_instance"],
                kind="synthetic",
                instance=k,
            )
    out.mkdir(parents=True)  # only now: a run that fails leaves no folder behind
    for name, rows in (("measured.csv", measured), ("candidates.csv", cands)):
        write_csv(out / name, rows)
        print(f"{name}: {len(rows)} rows")


if __name__ == "__main__":
    main()
