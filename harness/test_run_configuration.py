import pytest
from additivity import additivity
from measure import noise, upsert_csv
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


def test_weighted_totals_and_noise():
    results = [
        {
            "query": "q1",
            "t0_median": "2.0",
            "t_median": "1.0",
            "t0_sd": "0.03",
            "t_sd": "0.04",
        },
        {
            "query": "q2",
            "t0_median": "4.0",
            "t_median": "4.0",
            "t0_sd": "0",
            "t_sd": "0",
        },
    ]
    weights = {"q1": {"even": 1, "skewed": 1.0}, "q2": {"even": 1, "skewed": 0.5}}
    assert noise(0.03, 0.04) == pytest.approx(0.1)
    assert weighted_totals(results, weights, "skewed") == {
        "base_skewed_s": "4.000000",
        "total_skewed_s": "3.000000",
        "saving_skewed_s": "1.000000",
        "noise_skewed_s": "0.100000",
        "outside_noise_skewed": "yes",
    }
    same = [{**results[0], "t_median": "1.95"}]
    assert weighted_totals(same, weights, "even")["outside_noise_even"] == "no"


def test_upsert_csv_replaces_the_row_with_the_same_key(tmp_path):
    path = tmp_path / "c.csv"
    upsert_csv(path, "label", {"label": "base", "t": 1})
    upsert_csv(path, "label", {"label": "all", "t": 2})
    upsert_csv(
        path, "label", {"label": "base", "t": 3, "extra": "x"}
    )  # a new column is fine
    assert path.read_text(encoding="utf-8").splitlines() == [
        "label,t,extra",
        "all,2,",
        "base,3,x",
    ]


def test_additivity_takes_the_best_used_single_index_and_flags_slower_queries():
    build_all = [
        {
            "query": "q1",
            "t0_median": "1.0",
            "t_median": "0.4",
            "delta_s": "0.6",
            "above_noise": "yes",
        },
        {
            "query": "q2",
            "t0_median": "1.0",
            "t_median": "1.5",
            "delta_s": "-0.5",
            "above_noise": "yes",
        },
    ]
    matrix = [
        {
            "query": "q1",
            "index": "a",
            "used": "yes",
            "delta_s": "0.5",
            "t0_median": "2.0",
        },
        {
            "query": "q1",
            "index": "b",
            "used": "yes",
            "delta_s": "0.2",
            "t0_median": "2.0",
        },
        {"query": "q1", "index": "c", "used": "no", "delta_s": "0", "t0_median": "2.0"},
        {
            "query": "q2",
            "index": "a",
            "used": "yes",
            "delta_s": "-0.5",
            "t0_median": "2.0",
        },
    ]
    q1, q2, total = additivity(build_all, matrix)
    assert (q1["best_single"], q1["best_index"], q1["slower_under_all"]) == (
        "0.5",
        "a",
        "no",
    )
    assert (
        q1["best_single_scaled"] == "0.250000"
    )  # 0.5 of a T0 of 2.0, on a base of 1.0
    assert (q2["best_single"], q2["best_index"], q2["slower_under_all"]) == (
        "0",
        "",
        "yes",
    )
    assert (total["saving_all"], total["best_single"]) == ("0.100000", "0.500000")
