import pytest
from write_cost_sets import configurations, slowdown, summarise

SETS = [
    {"label": "set01", "indexes": "a", "stands_for": "optimistic/even/25/greedy"},
    {
        "label": "set02",
        "indexes": "a;b",
        "stands_for": "optimistic/even/50/greedy; harm_aware/skewed/75/exact",
    },
    {"label": "set03", "indexes": "b;c", "stands_for": "harm_aware/skewed/50/exact"},
    {"label": "all", "indexes": "a;b;c", "stands_for": "build_all"},
    {"label": "minimize", "indexes": "a;c", "stands_for": "minimize"},
]


def test_configurations_take_the_sets_of_the_share_and_frame_them_with_the_controls():
    assert configurations(SETS, 50, ["even", "skewed"]) == [
        ("none", []),
        ("set02", ["a", "b"]),
        ("set03", ["b", "c"]),
        ("all", ["a", "b", "c"]),
        ("none_again", []),
    ]
    assert [n for n, _ in configurations(SETS, 50, ["even"])] == [
        "none",
        "set02",
        "all",
        "none_again",
    ]


def row(n, name, median):
    return {
        "round": n,
        "configuration": name,
        "n_indexes": 0,
        "size_bytes": 0,
        "docs": 1000,
        "median_s": str(median),
        "docs_per_s": str(1000 / median),
    }


def test_slowdown_is_against_none_of_the_same_round_and_judged_against_the_control():
    rows = []
    for n, (none, all_, again) in enumerate([(1.0, 1.5, 1.1), (2.0, 2.8, 1.9)], 1):
        rows += slowdown(
            [row(n, "none", none), row(n, "all", all_), row(n, "none_again", again)]
        )
    assert [r["slowdown_pct"] for r in rows] == [
        "0.000",
        "50.000",
        "10.000",
        "0.000",
        "40.000",
        "-5.000",
    ]
    none, build_all, again = summarise(rows)
    assert build_all["slowdown_pct_mean"] == "45.000"
    assert float(build_all["slowdown_pct_sd"]) == pytest.approx(7.071, abs=1e-3)
    assert build_all["aa_max_abs_pct"] == "10.000"  # the larger of |10| and |-5|
    assert (build_all["above_aa"], build_all["above_aa_strict"]) == ("yes", "yes")
    assert build_all["docs_per_s_mean"] == f"{(1000 / 1.5 + 1000 / 2.8) / 2:.1f}"
    assert (none["above_aa"], again["above_aa"]) == ("", "")
    # a mean above the control whose SD reaches back into it passes only the plain rule
    weak = summarise(
        slowdown([row(1, "none", 1.0), row(1, "all", 1.30), row(1, "none_again", 1.1)])
        + slowdown(
            [row(2, "none", 1.0), row(2, "all", 1.02), row(2, "none_again", 1.0)]
        )
    )[1]
    assert (weak["above_aa"], weak["above_aa_strict"]) == ("yes", "no")
