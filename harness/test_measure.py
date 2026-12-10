import datetime

import measure
import pytest
from measure import check, cut_at_limit, flat, rows_hash, stats, write_runs

ROWS = [
    {"_id": {"k": "a", "d": datetime.datetime(1995, 3, 15)}, "revenue": 10.6712},
    {"_id": {"k": "b", "d": datetime.datetime(1995, 3, 16)}, "revenue": 2.0},
]


def test_flat_and_stats():
    assert flat({"_id": {"a": 1, "b": {"c": 2}}, "n": 3}) == {
        "_id.a": 1,
        "_id.b.c": 2,
        "n": 3,
    }
    assert stats([1.0, 2.0, 6.0]) == (2.0, 3.0, 7.0**0.5)
    assert stats([1.0]) == (1.0, 1.0, 0.0)


def test_hash_and_check_ignore_row_order_and_float_noise():
    other = [{**ROWS[1]}, {**ROWS[0], "revenue": 10.6713}]
    assert check(other, ROWS) == ""
    assert rows_hash(other) == rows_hash(ROWS)
    changed = [ROWS[0], {**ROWS[1], "revenue": 2.5}]
    assert "differs" in check(changed, ROWS)
    assert rows_hash(changed) != rows_hash(ROWS)


def test_cut_at_limit():
    pipeline = [
        {"$match": {}},
        {"$sort": {"revenue": -1, "_id.d": 1}},
        {"$limit": 10},
        {"$project": {"x": 1}},
    ]
    cut, fields, n = cut_at_limit(pipeline)
    assert cut == [
        {"$match": {}},
        {"$sort": {"revenue": -1, "_id.d": 1}},
        {"$limit": 11},
    ]
    assert (fields, n) == (["revenue", "_id.d"], 10)
    assert pipeline[2] == {"$limit": 10}  # the frozen pipeline is not changed
    assert cut_at_limit([{"$sort": {"a": 1}}, {"$project": {"a": 1}}]) is None


def test_write_runs_replaces_only_its_own_configuration(tmp_path):
    path = tmp_path / "runs.csv"
    write_runs(path, "base", [("q1", 1, 0.5), ("q1", 2, 0.6)])
    write_runs(path, "idx_a", [("q1", 1, 0.1)])
    write_runs(path, "base", [("q1", 1, 0.7)])
    assert path.read_text(encoding="utf-8").splitlines() == [
        "configuration,query,run,seconds",
        "idx_a,q1,1,0.100000",
        "base,q1,1,0.700000",
    ]


def test_paired_result_hides_then_unhides(monkeypatch):
    events = []

    class Db:
        def command(self, name, coll, index):
            events.append("hide" if index["hidden"] else "show")

    def fake_time(db, spec):
        events.append("block")
        return [1.0, 1.0, 1.0], [{"a": 1}]

    monkeypatch.setattr(measure, "time_pipeline", fake_time)
    monkeypatch.setattr(measure, "tie_at_limit", lambda db, spec: "")
    cand = {"collection": "c", "name": "i"}
    fields, _, _ = measure.paired_result(Db(), {}, [cand])
    assert events == ["hide", "block", "show", "block"]
    assert fields["delta_s"] == "0.000000" and fields["check"] == "ok"
    # same rows in both blocks but not the stored baseline rows: must not pass
    fields, _, _ = measure.paired_result(Db(), {}, [cand], anchor=[{"a": 2}])
    assert fields["check"].startswith("base block differs from baseline")


def test_finish_marks_changed_power_state_invalid(monkeypatch, tmp_path):
    monkeypatch.setattr(measure, "power_state", lambda: "Turbo | charger out")
    with pytest.raises(SystemExit):
        measure.finish(tmp_path, "step", 0.0, "Turbo | charger in")
    measure.finish(tmp_path, "step", 0.0, "Turbo | charger out")
    lines = (tmp_path / "power_state.csv").read_text().splitlines()
    assert [line.split(",")[-1] for line in lines] == ["valid", "no", "yes"]
