"""The invalid-document generator: every case differs from a valid document in exactly the
stated way. Uses hand-made documents and its own small rule checker; no database needed."""

import re
from collections import Counter
from datetime import datetime

import pytest
from integrity_check import OFFSET, changed, fields, get, invalid_cases, reasons, rekey
from schemas import SCHEMAS

DAY = datetime(1996, 1, 2)
CUSTOMER = {
    "_id": 1,
    "c_name": "Customer#000000001",
    "c_address": "IVhzIApeRb",
    "c_nationkey": 15,
    "c_phone": "25-989-741-2988",
    "c_acctbal": 711.56,
    "c_mktsegment": "BUILDING",
    "c_comment": "regular",
}
ORDER = {
    "_id": 1,
    "o_custkey": 37,
    "o_orderstatus": "O",
    "o_totalprice": 1000.5,
    "o_orderdate": DAY,
    "o_orderpriority": "5-LOW",
    "o_clerk": "Clerk#000000951",
    "o_shippriority": 0,
    "o_comment": "furiously",
}
LINE = {
    "l_partkey": 2,
    "l_suppkey": 3,
    "l_quantity": 17.0,
    "l_extendedprice": 100.5,
    "l_discount": 0.04,
    "l_tax": 0.02,
    "l_returnflag": "N",
    "l_linestatus": "O",
    "l_shipdate": DAY,
    "l_commitdate": DAY,
    "l_receiptdate": DAY,
    "l_shipinstruct": "NONE",
    "l_shipmode": "TRUCK",
    "l_comment": "above",
}
ONE = {  # one stored document per collection
    "s2": {
        "customer": CUSTOMER,
        "orders": ORDER,
        "lineitem": {"_id": {"l_orderkey": 1, "l_linenumber": 1}, **LINE},
    },
    "s3": {
        "customer": CUSTOMER,
        "orders-lineitem": {
            **ORDER,
            "o_lineitems": [{"l_linenumber": 1, **LINE}, {"l_linenumber": 2, **LINE}],
        },
    },
}
PYTHON_TYPE = {
    "int": int,
    "long": int,
    "double": float,
    "string": str,
    "date": datetime,
    "object": dict,
    "array": list,
}


def stored(design, n=13):
    """n stored documents per collection: the sample with keys 1..n."""
    out = {}
    for coll, doc in ONE[design].items():
        path = ("_id", "l_orderkey") if coll == "lineitem" else ("_id",)
        out[coll] = [changed(doc, path, key) for key in range(1, n + 1)]
    return out


def broken(rule, value):
    """Keywords of `rule` that `value` breaks (an independent, minimal reading of the schema)."""
    names = rule["bsonType"]
    names = names if isinstance(names, list) else [names]
    if not any(type(value) is PYTHON_TYPE[n] for n in names):
        return {"bsonType"}
    checks = {
        "minimum": lambda limit: value < limit,
        "maximum": lambda limit: value > limit,
        "enum": lambda allowed: value not in allowed,
        "pattern": lambda regex: not re.search(regex, value),
        "maxLength": lambda limit: len(value) > limit,
        "minItems": lambda limit: len(value) < limit,
        "maxItems": lambda limit: len(value) > limit,
    }
    return {k for k, fails in checks.items() if k in rule and fails(rule[k])}


def parent_rule(schema, path):
    """The sub-schema of the object that holds the field at `path`."""
    for key in path[:-1]:
        schema = schema["items"] if isinstance(key, int) else schema["properties"][key]
    return schema


@pytest.fixture(params=["s2", "s3"])
def design(request):
    return request.param


def cases_of(design):
    docs = stored(design)
    valid = {c: [rekey(d) for d in ds] for c, ds in docs.items()}
    return invalid_cases(SCHEMAS[design], valid, docs), valid, docs


def test_sample_documents_are_valid(design):
    for coll, schema in SCHEMAS[design].items():
        doc = ONE[design][coll]
        assert set(doc) == set(schema["required"])
        for path, rule in fields(schema):
            assert broken(rule, get(doc, path)) == set(), (coll, path)


def test_100_cases_25_per_category(design):
    cases, _, _ = cases_of(design)
    assert Counter(c["category"] for c in cases) == {
        "wrong_type": 25,
        "missing_field": 25,
        "out_of_range": 25,
        "duplicate_key": 25,
    }
    assert cases_of(design)[0] == cases  # fixed rule: the same cases every time


def test_each_case_has_exactly_the_stated_change(design):
    cases, valid, docs = cases_of(design)
    seen = set()
    for case in cases:
        coll, path, doc, base = (case[k] for k in ("collection", "path", "doc", "base"))
        if case["category"] == "duplicate_key":
            assert doc == base and base in docs[coll]
            assert case["expected_code"] == 11000
            continue
        assert base in valid[coll] and case["expected_code"] == 121
        if case["category"] == "missing_field":
            assert path[-1] in get(base, path[:-1])
            assert path[-1] not in get(doc, path[:-1])
            assert doc == changed(base, path)  # the base without that one field
            assert path[-1] in parent_rule(SCHEMAS[design][coll], path)["required"]
        else:  # only that field differs, and it breaks the stated keyword
            assert changed(doc, path) == changed(base, path)
            rule = dict(fields(SCHEMAS[design][coll]))[path]
            assert broken(rule, get(base, path)) == set()
            assert broken(rule, get(doc, path)) == {case["keyword"]}
        seen.add((coll, case["category"], path, case["keyword"]))
    assert len(seen) == 75  # no change is tested twice


def test_changed_touches_one_nested_field_and_keeps_the_input():
    order = ONE["s3"]["orders-lineitem"]
    path = ("o_lineitems", 0, "l_tax")
    removed, replaced = changed(order, path), changed(order, path, 0.5)
    assert "l_tax" not in removed["o_lineitems"][0]
    assert replaced["o_lineitems"][0]["l_tax"] == 0.5
    for doc in (
        removed,
        replaced,
    ):  # the second item and every other field are untouched
        assert doc["o_lineitems"][1] == order["o_lineitems"][1]
        assert {k: v for k, v in doc.items() if k != "o_lineitems"} == ORDER
        assert set(doc["o_lineitems"][0]) | {"l_tax"} == set(order["o_lineitems"][0])
    assert order["o_lineitems"][0]["l_tax"] == 0.02


def test_rekey_adds_the_offset_and_keeps_the_input():
    line = ONE["s2"]["lineitem"]
    assert rekey(CUSTOMER)["_id"] == OFFSET + 1
    assert rekey(line)["_id"] == {"l_orderkey": OFFSET + 1, "l_linenumber": 1}
    assert CUSTOMER["_id"] == 1 and line["_id"]["l_orderkey"] == 1


def test_reasons_flattens_the_server_explanation():
    details = [
        {
            "operatorName": "properties",
            "propertiesNotSatisfied": [
                {"propertyName": "c_acctbal", "details": [{"operatorName": "maximum"}]},
                {
                    "propertyName": "o_lineitems",
                    "details": [
                        {
                            "operatorName": "items",
                            "itemIndex": 0,
                            "details": [
                                {
                                    "operatorName": "required",
                                    "missingProperties": ["l_tax"],
                                }
                            ],
                        }
                    ],
                },
            ],
        },
        {"operatorName": "required", "missingProperties": ["c_name"]},
    ]
    assert reasons(details) == [
        "c_acctbal: maximum",
        "o_lineitems.0.l_tax: required",
        "c_name: required",
    ]
