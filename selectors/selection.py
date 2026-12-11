"""Index selection under a memory budget: the saving model and the three selectors.

A problem ("inst") is a plain dict:
  size      {index: bytes}                      every selectable candidate
  delta     {(query, collection): {index: saving}}   only the pairs that count, signed
  weight    {query: {"even": w, "skewed": w}}
  minimize  the indexes of Espona's minimize=true set
  dropped   pairs with |saving| > 0.1 s that the noise filter set to 0
Everything is an integer, so the selectors agree to the last digit: a saving is in
microseconds, a weight is the file's value x W_SCALE. `seconds()` turns a total back.

A pair (query, index) counts with its measured `delta_s` (T0 - T, negative = slower) only when
the index was used and the difference is outside the noise; every other pair is 0.

Two models (`evaluate`), per query and per collection the query reads, among the chosen
indexes on that collection:
  optimistic  best positive saving, or 0 (the model of prior work; slowdowns ignored)
  harm_aware  best positive saving (or 0) plus the worst negative saving (or 0), because the
              planner, not the selector, picks the index
Total = sum over queries of weight x sum over its collections. Budget = sum of sizes.
"""

import csv
from pathlib import Path

from ortools.sat.python import cp_model

REPO = Path(__file__).resolve().parents[1]
MODELS = ("optimistic", "harm_aware")
MIXES = ("even", "skewed")
US = 1_000_000  # microseconds per second
W_SCALE = 10_000  # the weights files have 4 decimals


def sf_tag(sf):
    return f"sf{sf:g}".replace(".", "_")  # same folder names as harness/measure.py


def read(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def raw_root(root=None):
    """results/raw, or the folder given in its place (new runs, smoke tests)."""
    return Path(root).resolve() if root else REPO / "results/raw"


def load(design, sf, root=None):
    """The problem of one design and scale factor, from the measured files."""
    folder = raw_root(root) / "measurement" / f"{design}_{sf_tag(sf)}"
    cands = [r for r in read(folder / "candidates.csv") if r["role"] == "selectable"]
    coll = {r["name"]: r["collection"] for r in cands}
    delta, dropped = {}, []
    for r in read(folder / "benefit_matrix.csv"):
        d = round(float(r["delta_s"]) * US)
        if r["used"] == "yes" and r["above_noise"] == "yes":
            if d:
                delta.setdefault((r["query"], coll[r["index"]]), {})[r["index"]] = d
        elif abs(d) > US // 10:
            dropped.append((r["query"], r["index"], d))
    weights = read(REPO / "workloads/frozen" / f"weights_{design}.csv")
    return {
        "size": {r["name"]: int(r["size_bytes"]) for r in cands},
        "delta": delta,
        "weight": {
            r["pipeline"].split("_mongo_")[0]: {
                m: round(float(r[m]) * W_SCALE) for m in MIXES
            }
            for r in weights
        },
        "minimize": sorted(r["name"] for r in cands if r["in_minimize_true"] == "true"),
        "dropped": dropped,
    }


def seconds(value):
    """A total of `evaluate` (microseconds x W_SCALE) as weighted seconds."""
    return value / (US * W_SCALE)


def size_of(chosen, inst):
    return sum(inst["size"][i] for i in chosen)


def evaluate(chosen, inst, model, mix):
    """Predicted weighted saving of a set of indexes under one model and one weight mix."""
    total = 0
    for (query, _), deltas in inst["delta"].items():
        mine = [d for i, d in deltas.items() if i in chosen]
        saving = max((d for d in mine if d > 0), default=0)
        if model == "harm_aware":
            saving += min((d for d in mine if d < 0), default=0)
        total += inst["weight"][query][mix] * saving
    return total


def naive_greedy(inst, model, mix, budget):
    """Rank once by stand-alone saving per byte; go down the list and take what still fits.
    Indexes whose stand-alone saving is not positive are left out. Nothing is recomputed."""
    alone = {i: evaluate({i}, inst, model, mix) for i in inst["size"]}
    order = sorted(
        (i for i in alone if alone[i] > 0),
        key=lambda i: (-alone[i] / inst["size"][i], i),
    )
    chosen, left = [], budget
    for i in order:
        if inst["size"][i] <= left:
            chosen.append(i)
            left -= inst["size"][i]
    return sorted(chosen)


def greedy(inst, model, mix, budget):
    """Start empty. Each round add the index with the largest extra saving per byte that still
    fits, measured against the set chosen so far. Stop when nothing fits or nothing adds."""
    chosen, left = set(), budget
    while True:
        now = evaluate(chosen, inst, model, mix)
        best, best_ratio = None, 0
        for i in sorted(inst["size"]):  # by name, so a tie always resolves the same way
            if i in chosen or inst["size"][i] > left:
                continue
            ratio = (evaluate(chosen | {i}, inst, model, mix) - now) / inst["size"][i]
            if ratio > best_ratio:
                best, best_ratio = i, ratio
        if best is None:
            return sorted(chosen)
        chosen.add(best)
        left -= inst["size"][best]


def exact(inst, model, mix, budget):
    """The best set by OR-Tools CP-SAT. Returns (indexes, total as `evaluate` gives it, solve
    time in ms, status). x[i] = build index i. y = "this query uses index i on this
    collection", only for positive savings, at most one per (query, collection). For
    harm_aware, h <= 0 per (query, collection) is forced down to the worst loss among the
    built indexes. Raises unless the solver proves the optimum."""
    m = cp_model.CpModel()
    x = {i: m.new_bool_var(i) for i in inst["size"]}
    size = sum(s * x[i] for i, s in inst["size"].items())
    m.add(size <= budget)
    terms = []
    for (query, _), deltas in inst["delta"].items():
        w = inst["weight"][query][mix]
        uses = []
        for i, d in deltas.items():
            if d > 0:
                y = m.new_bool_var("")
                m.add(y <= x[i])
                uses.append(y)
                terms.append(w * d * y)
        if uses:
            m.add_at_most_one(uses)
        losses = {i: d for i, d in deltas.items() if d < 0}
        if model == "harm_aware" and losses:
            h = m.new_int_var(min(losses.values()), 0, "")
            for i, d in losses.items():
                m.add(h <= d * x[i])
            terms.append(w * h)
    total = sum(terms)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1  # tiny problem; same set on every run

    def solve():
        status = solver.status_name(solver.solve(m))
        if status != "OPTIMAL":
            raise RuntimeError(f"CP-SAT returned {status}, not OPTIMAL")
        return solver.wall_time * 1000

    m.maximize(total)
    ms = solve()
    best = round(solver.objective_value)
    # Second pass: of all sets with this best total take the smallest, so the answer never
    # carries an index that adds nothing.
    m.add(total == best)
    m.minimize(size)
    ms += solve()
    return sorted(i for i in x if solver.value(x[i])), best, ms, "OPTIMAL"


def exhaustive(inst, model, mix, budgets):
    """{budget: best total} by trying every subset. The independent check of `exact`."""
    names = sorted(inst["size"])
    best = dict.fromkeys(budgets, 0)  # the empty set always fits and saves 0
    for mask in range(1 << len(names)):
        chosen = {n for k, n in enumerate(names) if mask >> k & 1}
        size = size_of(chosen, inst)
        fits = [b for b in budgets if size <= b]
        if fits:
            value = evaluate(chosen, inst, model, mix)
            for b in fits:
                best[b] = max(best[b], value)
    return best
