"""The strict rule and the retention rule of the tables, on hand-made rows."""

from build_tables import RAW, judged, read, visible_overhead


def row(label, mean, sd, aa="0.4"):
    return {
        "label": label,
        "saving_mean_s": mean,
        "saving_sd_s": sd,
        "aa_max_abs_s": aa,
        "base_total_mean_s": "100",
        "real": "yes",
        "minus_all_s": "0",
        "retention": "",
    }


def test_strict_rule_takes_the_sd_off():
    build_all = row("all", "2.0", "0.5")
    assert judged(row("set01", "1.0", "0.5"), build_all)["real_strict"] == "yes"
    assert judged(row("set02", "1.0", "0.7"), build_all)["real_strict"] == "no"
    assert judged(row("set03", "-1.0", "0.5"), build_all)["real_strict"] == "yes"
    assert judged(row("aa", "0.1", "0.2"), build_all)["real_strict"] == ""


def test_retention_only_against_a_positive_real_build_all():
    s = row("set01", "1.0", "0.1")
    assert judged(s, row("all", "2.0", "0.5"))["retention"] == "0.5000"
    assert judged(s, row("all", "5.0", "8.0"))["retention"].startswith(
        "undefined: build-all saving not real"
    )
    assert judged(s, row("all", "-3.0", "0.1"))["retention"].startswith(
        "undefined: build-all saving is negative"
    )


def test_visible_overhead_slowdown_is_minus_delta():
    raw = read(RAW / "selection/s2_sf0_1/visible_overhead.csv")
    rows = visible_overhead()
    assert len(rows) == len(raw) == 32
    assert float(rows[0]["slowdown_s"]) == -float(raw[0]["delta_s"])
