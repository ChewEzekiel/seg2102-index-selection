"""Turn TPC-H rows (dicts from DuckDB) into MongoDB documents for S2 and S3.

Layout and type decisions: docs/tpch_layout.md.
"""

from datetime import UTC, date, datetime
from decimal import Decimal


def to_bson(value):
    """DECIMAL -> float, DATE -> datetime at 00:00 UTC; everything else unchanged."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    return value


def convert(row):
    return {key: to_bson(value) for key, value in row.items()}


def customer_doc(row):
    doc = convert(row)
    return {"_id": doc.pop("c_custkey"), **doc}


def order_doc_s2(row):
    doc = convert(row)
    return {"_id": doc.pop("o_orderkey"), **doc}


def lineitem_doc_s2(row):
    doc = convert(row)
    key = {"l_orderkey": doc.pop("l_orderkey"), "l_linenumber": doc.pop("l_linenumber")}
    return {"_id": key, **doc}


def order_doc_s3(order_row, lineitem_rows):
    """One order with its line items embedded in o_lineitems, sorted by l_linenumber."""
    doc = order_doc_s2(order_row)
    items = []
    for row in sorted(lineitem_rows, key=lambda r: r["l_linenumber"]):
        item = convert(row)
        if item.pop("l_orderkey") != doc["_id"]:
            raise ValueError(f"line item {row} does not belong to order {doc['_id']}")
        items.append(item)
    doc["o_lineitems"] = items
    return doc
