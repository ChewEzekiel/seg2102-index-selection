import duckdb
import pytest
from load_tpch import s3_orders


def tiny_tpch(orderkeys, line_orderkeys):
    """In-memory DuckDB with just the columns s3_orders needs."""
    con = duckdb.connect()
    con.execute("CREATE TABLE orders (o_orderkey BIGINT)")
    con.execute("CREATE TABLE lineitem (l_orderkey BIGINT, l_linenumber BIGINT)")
    con.executemany("INSERT INTO orders VALUES (?)", [[k] for k in orderkeys])
    lines = [[k, n] for n, k in enumerate(line_orderkeys, start=1)]
    con.executemany("INSERT INTO lineitem VALUES (?, ?)", lines)
    return con


def test_each_order_gets_its_own_line_items():
    docs = list(s3_orders(tiny_tpch([2, 1], [1, 2, 1])))
    assert [d["_id"] for d in docs] == [1, 2]
    assert [len(d["o_lineitems"]) for d in docs] == [2, 1]


@pytest.mark.parametrize(
    "orderkeys, line_orderkeys",
    [
        ([1, 2], [1]),  # last order has no line items
        ([1, 3], [1, 2, 3]),  # line item for an order that does not exist
        ([1], [1, 2]),  # line items left over at the end
    ],
)
def test_misaligned_data_fails_loudly(orderkeys, line_orderkeys):
    with pytest.raises(ValueError):
        list(s3_orders(tiny_tpch(orderkeys, line_orderkeys)))
