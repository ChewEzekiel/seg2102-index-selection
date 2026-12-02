import pytest
from additivity import additivity
from measure import upsert_csv
from run_configuration import pick, weighted_totals

CANDS = [
    {"name": "a", "role": "selectable", "in_minimize_true": "true"},
    {"name": "b", "role": "selectable", "in_minimize_true": "false"},
    {"name": "lookup", "role": "base", "in_minimize_true": "true"},
]


def test_pick_never_returns_a_base_index():
    assert [c["name"] for c in pick(CANDS, "all", [])] == ["a", "b"]
    assert [c["name"] for c in pick(CANDS, "minimize", [])] == ["a"]
    assert [c["name"] for c in pick(CANDS, None, ["b", "b"])] == ["b"]
    assert pick(CANDS, None, []) == []
    with pytest.raises(SystemExit):
        pick(CANDS, None, ["lookup"])


def test_weighted_totals():
    results = [{"query": "q1", "median_s": "2.0"}, {"query": "q2", "median_s": "4.0"}]
    weights = {"q1": {"even": 1, "skewed": 1.0}, "q2": {"even": 1, "skewed": 0.5}}
    assert weighted_totals(results, weights) == {"even": 6.0, "skewed": 4.0}


def test_upsert_csv_replaces_the_row_with_the_same_key(tmp_path):
    path = tmp_path / "c.csv"
    upsert_csv(path, "label", {"label": "base", "t": 1})
    upsert_csv(path, "label", {"label": "all", "t": 2})
    upsert_csv(path, "label", {"label": "base", "t": 3, "extra": "x"})
    assert path.read_text(encoding="utf-8").splitlines() == [
        "label,t,extra",
        "all,2,",
        "base,3,x",
    ]


def test_additivity_takes_the_best_single_index_and_flags_slower_queries():
    base = [
        {"query": "q1", "median_s": "1.0", "sd_s": "0.01"},
        {"query": "q2", "median_s": "1.0", "sd_s": "0.01"},
    ]
    build_all = [
        {"query": "q1", "median_s": "0.4", "sd_s": "0.01"},
        {"query": "q2", "median_s": "1.5", "sd_s": "0.01"},
    ]
    matrix = [
        {"query": "q1", "index": "a", "delta_s": "0.5", "t0_median": "2.0"},
        {"query": "q1", "index": "b", "delta_s": "0.2", "t0_median": "2.0"},
        {"query": "q2", "index": "a", "delta_s": "-0.5", "t0_median": "2.0"},
    ]
    q1, q2, total = additivity(base, build_all, matrix)
    assert (q1["best_single"], q1["best_index"], q1["slower_under_all"]) == (
        "0.500000",
        "a",
        "no",
    )
    assert (q2["best_single"], q2["best_index"], q2["slower_under_all"]) == (
        "0",
        "",
        "yes",
    )
    assert (
        q1["best_single_scaled"] == "0.250000"
    )  # 0.5 of a T0 of 2.0, on a base of 1.0
    assert (total["saving_all"], total["best_single"]) == ("0.100000", "0.500000")
