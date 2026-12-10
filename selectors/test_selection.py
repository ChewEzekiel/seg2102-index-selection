import random

import pytest
from selection import (
    MODELS,
    US,
    W_SCALE,
    evaluate,
    exact,
    exhaustive,
    greedy,
    load,
    naive_greedy,
    seconds,
    size_of,
)

MB = 1_000_000


def make(sizes_mb, savings_s):
    """A problem from {index: MB} and {(query, collection): {index: seconds}}, all weights 1."""
    return {
        "size": {i: mb * MB for i, mb in sizes_mb.items()},
        "delta": {
            k: {i: round(s * US) for i, s in d.items()} for k, d in savings_s.items()
        },
        "weight": {q: {"even": W_SCALE, "skewed": W_SCALE} for q, _ in savings_s},
    }


def toy(a_saves):
    """A is big and good; B and C are smaller, help different queries and together beat A."""
    return make(
        {"A": 80, "B": 50, "C": 50},
        {("q1", "c"): {"A": a_saves}, ("q2", "c"): {"B": 35}, ("q3", "c"): {"C": 35}},
    )


def test_toy_case_greedy_takes_a_exact_takes_b_and_c():
    # A: 60 s / 80 MB = 0.75 s per MB; B, C: 35 s / 50 MB = 0.70. Budget 100 MB.
    inst = toy(60)
    for model in MODELS:
        assert greedy(inst, model, "even", 100 * MB) == ["A"]
        assert naive_greedy(inst, model, "even", 100 * MB) == ["A"]
        chosen, total, ms, status = exact(inst, model, "even", 100 * MB)
        assert (chosen, seconds(total), status) == (["B", "C"], 70, "OPTIMAL")
        assert ms > 0
    # With A at 50 s (0.625 s per MB, below B and C) a per-MB greedy finds B and C by itself.
    assert greedy(toy(50), "optimistic", "even", 100 * MB) == ["B", "C"]


def test_index_that_hurts_more_than_it_helps():
    inst = make({"M": 10}, {("q1", "c"): {"M": 1}, ("q2", "c"): {"M": -3}})
    assert seconds(evaluate({"M"}, inst, "optimistic", "even")) == 1
    assert seconds(evaluate({"M"}, inst, "harm_aware", "even")) == -2
    for method in (naive_greedy, greedy):
        assert method(inst, "optimistic", "even", 10 * MB) == ["M"]
        assert method(inst, "harm_aware", "even", 10 * MB) == []
    assert exact(inst, "optimistic", "even", 10 * MB)[0] == ["M"]
    assert exact(inst, "harm_aware", "even", 10 * MB)[0] == []


def test_model_takes_best_gain_and_worst_loss_per_collection():
    # q1 reads two collections; on "c" two indexes help (only the best counts) and one hurts.
    inst = make(
        {"a": 1, "b": 1, "bad": 1, "d": 1},
        {("q1", "c"): {"a": 2, "b": 5, "bad": -1}, ("q1", "other"): {"d": 3}},
    )
    everything = {"a", "b", "bad", "d"}
    assert seconds(evaluate(everything, inst, "optimistic", "even")) == 5 + 3
    assert seconds(evaluate(everything, inst, "harm_aware", "even")) == 5 - 1 + 3
    assert evaluate(set(), inst, "harm_aware", "even") == 0


def random_instance(rng):
    names = [f"i{k}" for k in range(rng.randint(3, 8))]
    queries = [f"q{k}" for k in range(rng.randint(3, 6))]
    coll = {i: rng.choice("xyz") for i in names}
    delta = {}
    for q in queries:
        for i in names:
            if rng.random() < 0.4:
                delta.setdefault((q, coll[i]), {})[i] = rng.randint(-2 * US, 2 * US)
    return {
        "size": {i: rng.randint(1, 20) * MB for i in names},
        "delta": delta,
        "weight": {
            q: {"even": W_SCALE, "skewed": rng.randint(1, W_SCALE)} for q in queries
        },
    }


def test_exact_equals_trying_every_subset():
    rng = random.Random(2102)
    for _ in range(15):
        inst = random_instance(rng)
        budget = int(rng.uniform(0.1, 0.9) * sum(inst["size"].values()))
        for model in MODELS:
            for mix in ("even", "skewed"):
                chosen, total, _, status = exact(inst, model, mix, budget)
                assert status == "OPTIMAL"
                assert total == exhaustive(inst, model, mix, [budget])[budget]
                assert total == evaluate(set(chosen), inst, model, mix)
                assert size_of(chosen, inst) <= budget
                for method in (naive_greedy, greedy):
                    picked = method(inst, model, mix, budget)
                    assert size_of(picked, inst) <= budget
                    assert evaluate(set(picked), inst, model, mix) <= total


def test_exact_carries_no_index_without_a_saving():
    inst = make({"useful": 5, "idle": 1}, {("q1", "c"): {"useful": 2}})
    assert exact(inst, "optimistic", "even", 10 * MB)[0] == ["useful"]


def test_load_keeps_signed_savings_and_zeroes_noise():
    inst = load("s2", 0.1)
    mixed = "combine_match_l_shipdate_l_discount_l_quantity_idx"
    assert len(inst["size"]) == 17 and sum(inst["size"].values()) == 67_153_920
    assert inst["delta"][("q1", "lineitem")][mixed] > 0
    assert inst["delta"][("q1v2", "lineitem")][mixed] == -1_346_207  # not clipped
    assert mixed not in inst["delta"][("q1v3", "lineitem")]  # -0.28 s, inside the noise
    assert inst["dropped"] == [("q1v3", mixed, -281_461)]
    assert inst["weight"]["q3v1"] == {"even": W_SCALE, "skewed": W_SCALE}


def test_selection_table_and_distinct_sets():
    from run_selection import SHARES, deployed_sets, names, select_all

    inst = toy(60) | {"minimize": ["B"]}
    rows = select_all(inst)
    assert len(rows) == 2 * 2 * (
        3 + len(SHARES) * 3
    )  # models x mixes x (reference sets + shares)
    assert names("") == [] and names("A;B") == ["A", "B"]
    exact_rows = [r for r in rows if r["method"] == "exact"]
    assert all(r["status"] == "OPTIMAL" and float(r["gap_s"]) == 0 for r in exact_rows)
    assert all(
        r["size_bytes"] <= r["budget_bytes"] for r in rows if r["budget_bytes"] != ""
    )
    sets = deployed_sets(inst, rows)
    by_label = {r["label"]: r for r in sets}
    assert by_label["all"]["indexes"] == "A;B;C"
    assert by_label["minimize"]["stands_for"].startswith("minimize")  # B alone = 50 MB
    # every deployed selection is covered by exactly one set, and no set appears twice
    assert len({r["indexes"] for r in sets}) == len(sets)
    assert sum(r["n_stands_for"] for r in sets) == 2 * 2 * 3 * 3 + 2


def test_real_rule_and_retention():
    from validate import judge, retention

    mean, sd, limit, real = judge([0.5, 0.7, 0.6], aa=[0.1, -0.4, 0.2])
    assert (round(mean, 6), round(sd, 6), limit, real) == (0.6, 0.1, 0.4, True)
    assert judge([-0.5, -0.7, -0.6], aa=[0.1, -0.4, 0.2])[3]  # a real loss counts too
    assert not judge([0.3, 0.5, 0.4], aa=[0.1, -0.4, 0.2])[3]  # mean equal to the limit
    assert retention(0.3, 0.6, True) == "0.5000"
    assert retention(0.3, 0.6, False).startswith("undefined")
    assert retention(0.3, -0.6, True).startswith("undefined")


def test_validation_summary_from_run_files(tmp_path):
    from run_selection import write_csv
    from selection import REPO, read
    from validate import ROUNDS, report, summarise

    sets = read(REPO / "results/raw/selection/s3_sf0_1/deployed_sets.csv")
    queries = list(load("s3", 0.1)["weight"])
    for label in ["aa", *(s["label"] for s in sets)]:
        for n in ROUNDS:
            gain = (
                0.0 if label == "aa" else 0.1 * n
            )  # every query 0.1, 0.2, 0.3 s faster
            write_csv(
                tmp_path / f"config_{label}_r{n}.csv",
                [
                    {
                        "query": q,
                        "t0_median": "1.0",
                        "t_median": 1 - gain,
                        "check": "ok",
                    }
                    for q in queries
                ],
            )
    write_csv(tmp_path / "wall_time.csv", [{"step": "configuration:x", "seconds": 5}])
    rows = summarise("s3", 0.1, tmp_path, sets)
    assert len(rows) == 2 * 2 * (1 + len(sets))  # scopes x mixes x (A/A + sets)
    first = next(r for r in rows if r["label"] == "set01" and r["weights"] == "even")
    assert first["queries"] == "all" and first["base_total_mean_s"] == "21.000000"
    assert (first["saving_mean_s"], first["real"]) == ("4.200000", "yes")  # 21 x 0.2
    assert first["minus_all_s"] == "0.000000" and first["retention"] == "1.0000"
    without = next(
        r
        for r in rows
        if r["label"] == "all" and r["weights"] == "even" and r["queries"] != "all"
    )
    assert without["saving_mean_s"] == "3.600000"  # 18 queries x 0.2
    assert float(without["predicted_optimistic_s"]) >= float(
        without["predicted_harm_aware_s"]
    )
    assert any(
        "selected sets with a real saving: 6 of 6" in x
        for x in report(tmp_path, sets, rows)
    )


def test_stored_run_with_other_indexes_stops(tmp_path):
    from run_selection import write_csv
    from validate import stored_runs

    sets = [{"label": "set01", "indexes": "a;b"}]
    assert stored_runs(tmp_path, sets) == set()
    runs = [{"label": "aa_r1", "indexes": ""}, {"label": "set01_r1", "indexes": "b;a"}]
    write_csv(tmp_path / "configurations.csv", runs)
    assert stored_runs(tmp_path, sets) == {"aa_r1", "set01_r1"}
    with pytest.raises(SystemExit):
        stored_runs(tmp_path, [{"label": "set01", "indexes": "a;c"}])
