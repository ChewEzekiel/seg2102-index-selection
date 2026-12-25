"""Numbers of the report that are in no file of results/tables: recomputed from the raw run
files and compared with the printed values. Nothing is measured and no file is written.

    python analysis/report_numbers.py      # exit code 1 if a value differs from the report

S2, 50% budget, even weights, mean of three rounds. A model column is the mean of its naive
greedy, greedy and exact sets. A saving is the time without the set minus the time with it.
"""

import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "selectors"))
from selection import MODELS, exact, load, read, sf_tag

RAW = REPO / "results/raw"
ROOT = {0.1: RAW, 0.3: RAW / "scale", 1: RAW / "scale"}
METHODS = ("naive_greedy", "greedy", "exact")
# Table XIII as printed: SF 0.1 optimistic, harm-aware, build-all; the same three at SF 1
PRINTED = {
    "q1v2": (-0.94, 0.03, -0.91, -10.12, 0.13, -9.86),
    "q1": (0.45, 0.01, 0.46, 3.22, -0.01, 3.18),
    "q6": (0.33, -0.01, 0.32, 1.67, 0.05, 2.22),
    "q13": (-0.17, -0.19, -0.23, -0.98, -1.42, -2.03),
    "q22": (-0.18, -0.13, -0.23, -1.10, -1.03, -1.98),
    "Other 16": (1.25, 1.45, 1.55, 7.20, 7.58, 9.98),
    "All 21": (0.74, 1.15, 0.95, -0.10, 5.30, 1.51),
}
bad = 0


def show(name, value, printed, digits=2):
    global bad
    ok = abs(value - printed) <= 0.5 * 10**-digits + 1e-9
    bad += not ok
    print(
        f"  {name:<58} {value:9.4f}   report {printed:7.2f}   {'ok' if ok else 'DIFF'}"
    )


def folder(sf):
    return ROOT[sf] / "selection" / f"s2_{sf_tag(sf)}"


def sets(sf):
    """{(model, method): label} of the sets chosen at the 50% budget with even weights."""
    out = {}
    for r in read(folder(sf) / "deployed_sets.csv"):
        for use in r["stands_for"].split(";"):
            part = use.strip().split("/")
            if part[1:3] == ["even", "50"]:
                out[part[0], part[3]] = r["label"]
    return out


def savings(sf, label):
    """One {query: saving in s} per round."""
    return [
        {
            r["query"]: float(r["t0_median"]) - float(r["t_median"])
            for r in read(folder(sf) / f"config_{label}_r{n}.csv")
        }
        for n in (1, 2, 3)
    ]


def mean_query(sf, labels):
    runs = [r for label in labels for r in savings(sf, label)]
    return {q: statistics.mean(r[q] for r in runs) for q in runs[0]}


def ranks(values):
    s = sorted(values)
    return [statistics.mean(i for i, y in enumerate(s) if y == x) for x in values]


columns = []
for sf in (0.1, 1):
    chosen = sets(sf)
    for labels in ([chosen[m, k] for k in METHODS] for m in MODELS):
        columns.append(mean_query(sf, labels))
    columns.append(mean_query(sf, ["all"]))

named = [q for q in PRINTED if q.startswith("q")]
rows = {q: [c[q] for c in columns] for q in named}
rows["Other 16"] = [sum(v for q, v in c.items() if q not in named) for c in columns]
rows["All 21"] = [sum(c.values()) for c in columns]
print(
    "Table XIII, saving per query (s): SF 0.1 and SF 1, each optimistic, harm-aware, all"
)
for name, values in rows.items():
    ok = [
        abs(v - p) <= 0.005 + 1e-9 for v, p in zip(values, PRINTED[name], strict=True)
    ]
    bad += ok.count(False)
    cells = " ".join(f"{v:8.2f}" for v in values)
    print(f"  {name:<9}{cells}   {ok.count(True)} of 6 equal the report")

print("SF 1 saving without q1v2 (s)")
for name, c, printed in zip(
    ("optimistic sets", "harm-aware sets", "build-all"),
    columns[3:],
    (10.02, 5.17, 11.37),
    strict=True,
):
    show(name, sum(v for q, v in c.items() if q != "q1v2"), printed)

print("Exact selection when q1v2 is left out before the selection")
for sf in (0.3, 1):
    inst = load("s2", sf, ROOT[sf])
    inst["delta"] = {k: v for k, v in inst["delta"].items() if k[0] != "q1v2"}
    budget = sum(inst["size"].values()) * 50 // 100
    a, b = (exact(inst, m, "even", budget)[0] for m in MODELS)
    bad += a != b
    print(f"  SF {sf}: both models choose the same set: {'yes' if a == b else 'NO'}")

print("SF 0.1: rank correlation of predicted and measured saving, 21 selected sets")
deployed = [
    r for r in read(folder(0.1) / "deployed_sets.csv") if r["label"][:3] == "set"
]
measured = [
    statistics.mean(sum(r.values()) for r in savings(0.1, d["label"])) for d in deployed
]
for m, printed in zip(MODELS, (0.39, 0.93), strict=True):
    predicted = [float(d[f"saving_{m}_even_s"]) for d in deployed]
    show(m, statistics.correlation(ranks(predicted), ranks(measured)), printed)

print("Harm-aware model: exact minus greedy in the same round (s)")
ahead = 0
for sf in (0.1, 0.3, 1):
    e, g = (savings(sf, sets(sf)["harm_aware", k]) for k in ("exact", "greedy"))
    diff = [sum(x.values()) - sum(y.values()) for x, y in zip(e, g, strict=True)]
    ahead += sum(d > 0 for d in diff)
    print(f"  SF {sf}: " + "  ".join(f"{d:+.3f}" for d in diff))
bad += ahead != 8
print(f"  exact ahead in {ahead} of 9 pairs   report 8 of 9")

print(f"\n{'all values equal the report' if not bad else f'{bad} values differ'}")
sys.exit(bool(bad))
