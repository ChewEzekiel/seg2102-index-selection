from first_filter_share import skewed_weights


def test_rank_by_share_then_name():
    weights = skewed_weights(
        {"b.json": 1.0, "a.json": 1.0, "c.json": 0.01, "d.json": 0.5}
    )
    assert weights == {"c.json": 1.0, "d.json": 0.5, "a.json": 0.3333, "b.json": 0.25}
