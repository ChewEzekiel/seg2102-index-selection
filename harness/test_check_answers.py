import datetime
from decimal import Decimal

from check_answers import diff

SQL = [
    {"k": "a", "n": Decimal("10.675"), "d": datetime.date(1994, 1, 1)},
    {"k": "b", "n": Decimal("2.00"), "d": None},
]


def test_same_rows_in_another_order_with_float_noise():
    mongo = [
        {"d": None, "n": 2.0000001, "k": "b"},
        {"k": "a", "n": 10.674999999, "d": datetime.datetime(1994, 1, 1)},
    ]
    assert diff(mongo, SQL) == ""


def test_differences_are_reported():
    assert "no rows" in diff([], SQL)
    assert "row counts" in diff(SQL[:1], SQL)
    assert "columns" in diff([{"k": "a"}], SQL[:1])
    assert "row 0 differs" in diff([{**SQL[0], "n": 10.69}], SQL[:1])
    assert "row 0 differs" in diff(
        [{"s": 5.6e9 + 5}], [{"s": 5.6e9}]
    )  # no relative slack
    assert "columns" in diff([{"a": 1}, {"a": 2, "b": 3}], [{"a": 1}, {"a": 2}])


def test_missing_field_is_null_and_float_noise_does_not_misalign_rows():
    assert (
        diff([{"a": 1, "b": 2}, {"a": 2}], [{"a": 1, "b": 2}, {"a": 2, "b": None}])
        == ""
    )
    mongo = [{"avg": 0.12500001, "k": "b"}, {"avg": 0.13, "k": "a"}]
    sql = [{"avg": Decimal("0.125"), "k": "b"}, {"avg": Decimal("0.13"), "k": "a"}]
    assert diff(mongo, sql) == ""
