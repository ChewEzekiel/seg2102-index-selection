from validate import measured_sets

SETS = [
    {"label": "set01", "stands_for": "optimistic/even/25/greedy"},
    {
        "label": "set02",
        "stands_for": "optimistic/even/50/greedy; harm_aware/skewed/75/exact",
    },
    {"label": "set03", "stands_for": "harm_aware/skewed/50/exact"},
    {"label": "all", "stands_for": "build_all"},
    {"label": "minimize", "stands_for": "minimize"},
]


def labels(*args):
    return [s["label"] for s in measured_sets(SETS, *args)]


def test_default_options_keep_every_set():
    assert labels([25, 50, 75], ["even", "skewed"], True) == [
        "set01",
        "set02",
        "set03",
        "all",
        "minimize",
    ]


def test_restricted_check_keeps_the_sets_of_the_share_and_weights_and_build_all():
    assert labels([50], ["even"], False) == ["set02", "all"]
    assert labels([50], ["even"], True) == ["set02", "all", "minimize"]
    assert labels([50, 75], ["skewed"], False) == ["set02", "set03", "all"]


def test_a_minimize_set_that_is_also_a_wanted_selection_is_still_run():
    sets = [
        *SETS[:4],
        {"label": "minimize", "stands_for": "minimize; optimistic/even/50/exact"},
    ]
    assert [s["label"] for s in measured_sets(sets, [50], ["even"], False)] == [
        "set02",
        "all",
        "minimize",
    ]
