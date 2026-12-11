"""$jsonSchema rules for the five collections of the two designs (S2 and S3).

Types follow the loaded data (docs/tpch_layout.md): keys are integers, DECIMAL columns are doubles,
dates are BSON dates. Ranges, code lists and text lengths follow the TPC-H column definitions and
were confirmed against the loaded data (results/raw/security/conformance.csv: 0 failing documents).
Every listed field is required and no other field is allowed.
"""

# pymongo stores a Python int as int32, or int64 when it does not fit
INT = ["int", "long"]
DATE = {"bsonType": "date"}


def obj(properties):
    """An object whose listed fields are all required; any other field is refused."""
    return {
        "bsonType": "object",
        "required": list(properties),
        "additionalProperties": False,
        "properties": properties,
    }


def integer(minimum, maximum=None):
    rule = {"bsonType": INT, "minimum": minimum}
    return rule if maximum is None else {**rule, "maximum": maximum}


def double(minimum, maximum=None):
    rule = {"bsonType": "double", "minimum": minimum}
    return rule if maximum is None else {**rule, "maximum": maximum}


def text(max_length):
    return {"bsonType": "string", "maxLength": max_length}


def code(*allowed):
    return {"bsonType": "string", "enum": list(allowed)}


CUSTOMER = obj(
    {
        "_id": integer(1),  # c_custkey
        "c_name": text(25),
        "c_address": text(40),
        "c_nationkey": integer(0, 24),
        "c_phone": {
            "bsonType": "string",
            "pattern": "^[0-9]{2}-[0-9]{3}-[0-9]{3}-[0-9]{4}$",
        },
        "c_acctbal": double(-999.99, 9999.99),
        "c_mktsegment": code(
            "AUTOMOBILE", "BUILDING", "FURNITURE", "HOUSEHOLD", "MACHINERY"
        ),
        "c_comment": text(117),
    }
)

ORDER_FIELDS = {
    "_id": integer(1),  # o_orderkey
    "o_custkey": integer(1),
    "o_orderstatus": code("F", "O", "P"),
    "o_totalprice": double(0),
    "o_orderdate": DATE,
    "o_orderpriority": code(
        "1-URGENT", "2-HIGH", "3-MEDIUM", "4-NOT SPECIFIED", "5-LOW"
    ),
    "o_clerk": text(15),
    "o_shippriority": integer(0, 0),
    "o_comment": text(79),
}

LINE_NUMBER = integer(1, 7)
LINE_FIELDS = {
    "l_partkey": integer(1),
    "l_suppkey": integer(1),
    "l_quantity": double(1, 50),
    "l_extendedprice": double(0),
    "l_discount": double(0, 0.10),
    "l_tax": double(0, 0.08),
    "l_returnflag": code("R", "A", "N"),
    "l_linestatus": code("O", "F"),
    "l_shipdate": DATE,
    "l_commitdate": DATE,
    "l_receiptdate": DATE,
    "l_shipinstruct": code(
        "DELIVER IN PERSON", "COLLECT COD", "NONE", "TAKE BACK RETURN"
    ),
    "l_shipmode": code("REG AIR", "AIR", "RAIL", "SHIP", "TRUCK", "MAIL", "FOB"),
    "l_comment": text(44),
}

# {design: {collection: schema}}
SCHEMAS = {
    "s2": {
        "customer": CUSTOMER,
        "orders": obj(ORDER_FIELDS),
        "lineitem": obj(
            {
                "_id": obj({"l_orderkey": integer(1), "l_linenumber": LINE_NUMBER}),
                **LINE_FIELDS,
            }
        ),
    },
    "s3": {
        "customer": CUSTOMER,
        "orders-lineitem": obj(
            {
                **ORDER_FIELDS,
                "o_lineitems": {  # every embedded line item is checked
                    "bsonType": "array",
                    "minItems": 1,
                    "maxItems": 7,
                    "items": obj({"l_linenumber": LINE_NUMBER, **LINE_FIELDS}),
                },
            }
        ),
    },
}
