"""The two instance builders of the selection-time study, on a hand-made problem."""

import random

from selection_time import subset, synthetic

INST = {
    "size": {"a": 100, "b": 200, "c": 300},
    "delta": {("q1", "orders"): {"a": 1000, "b": -500}, ("q2", "orders"): {"c": 700}},
}


def test_subset_keeps_only_the_named_candidates():
    small = subset(INST, ["a", "c"])
    assert small["size"] == {"a": 100, "c": 300}
    assert small["delta"] == {
        ("q1", "orders"): {"a": 1000},
        ("q2", "orders"): {"c": 700},
    }


def test_synthetic_copies_real_candidates_within_the_jitter():
    made = synthetic(INST, 50, random.Random(1), 0.2)
    assert len(made["size"]) == 50
    assert all(80 <= s <= 360 for s in made["size"].values())
    again = synthetic(INST, 50, random.Random(1), 0.2)
    assert made["size"] == again["size"] and made["delta"] == again["delta"]
