from datetime import UTC, date, datetime
from decimal import Decimal

import bson
import pytest
from builders import customer_doc, lineitem_doc_s2, order_doc_s2, order_doc_s3

ORDER = {
    "o_orderkey": 1,
    "o_custkey": 7,
    "o_totalprice": Decimal("173665.47"),
    "o_orderdate": date(1996, 1, 2),
    "o_orderpriority": "5-LOW",
}
LINES = [  # deliberately out of l_linenumber order
    {
        "l_orderkey": 1,
        "l_linenumber": 2,
        "l_discount": Decimal("0.04"),
        "l_shipdate": date(1996, 2, 1),
    },
    {
        "l_orderkey": 1,
        "l_linenumber": 1,
        "l_discount": Decimal("0.10"),
        "l_shipdate": date(1996, 3, 1),
    },
]


def test_customer():
    assert customer_doc({"c_custkey": 7, "c_acctbal": Decimal("-10.01")}) == {
        "_id": 7,
        "c_acctbal": -10.01,
    }


def test_s2_shapes():
    assert order_doc_s2(ORDER) == {
        "_id": 1,
        "o_custkey": 7,
        "o_totalprice": 173665.47,
        "o_orderdate": datetime(1996, 1, 2, tzinfo=UTC),
        "o_orderpriority": "5-LOW",
    }
    line = lineitem_doc_s2(LINES[0])
    assert line == {
        "_id": {"l_orderkey": 1, "l_linenumber": 2},
        "l_discount": 0.04,
        "l_shipdate": datetime(1996, 2, 1, tzinfo=UTC),
    }
    # embedded _id equality in MongoDB depends on field order
    assert list(line["_id"]) == ["l_orderkey", "l_linenumber"]


def test_s3_shape():
    doc = order_doc_s3(ORDER, LINES)
    assert doc == {
        **order_doc_s2(ORDER),
        "o_lineitems": [
            {
                "l_linenumber": 1,
                "l_discount": 0.10,
                "l_shipdate": datetime(1996, 3, 1, tzinfo=UTC),
            },
            {
                "l_linenumber": 2,
                "l_discount": 0.04,
                "l_shipdate": datetime(1996, 2, 1, tzinfo=UTC),
            },
        ],
    }
    bson.encode(doc)  # fails if a Decimal or date slipped through


def test_s3_rejects_line_item_of_other_order():
    with pytest.raises(ValueError):
        order_doc_s3(ORDER, [{**LINES[0], "l_orderkey": 2}])
