from write_cost import OFFSET, build_batch

ORDERS = [{"o_orderkey": 100, "o_custkey": 7}, {"o_orderkey": 200, "o_custkey": 8}]
LINES = [
    {"l_orderkey": 100, "l_linenumber": 1, "l_quantity": 5},
    {"l_orderkey": 100, "l_linenumber": 2, "l_quantity": 6},
    {"l_orderkey": 200, "l_linenumber": 1, "l_quantity": 7},
]


def test_s2_batch_is_rekeyed():
    batch = build_batch("s2", ORDERS, LINES)
    assert [d["_id"] for d in batch["orders"]] == [OFFSET + 100, OFFSET + 200]
    assert batch["lineitem"][1] == {
        "_id": {"l_orderkey": OFFSET + 100, "l_linenumber": 2},
        "l_quantity": 6,
    }
    assert ORDERS[0]["o_orderkey"] == 100  # the input rows are not changed


def test_s3_batch_embeds_each_order_s_lines():
    (docs,) = build_batch("s3", ORDERS, LINES).values()
    assert [(d["_id"], len(d["o_lineitems"])) for d in docs] == [
        (OFFSET + 100, 2),
        (OFFSET + 200, 1),
    ]
    assert docs[0]["o_lineitems"][0] == {"l_linenumber": 1, "l_quantity": 5}
