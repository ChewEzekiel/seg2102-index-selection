# TPC-H document layout for S2 and S3

Source of truth: the 29 pipelines in `workloads/espona` (Espona et al., ADBIS 2023). Every field below
is one those pipelines read. The loader still stores **all** TPC-H columns of the three tables, so the
extended workload can filter on more fields without reloading.

## Databases

`tpch_<design>_sf<sf>` with `.` replaced by `_`, e.g. `tpch_s2_sf0_1`, `tpch_s3_sf1`.
Only three TPC-H tables are loaded: customer, orders, lineitem (as in the paper's Table 1).

## Keys

| Collection | `_id` | Key column kept separately? |
|---|---|---|
| customer | `c_custkey` (int) | no |
| orders (S2) | `o_orderkey` (int) | no (pipelines only alias `orders._id` as `o_orderkey`) |
| lineitem (S2) | `{l_orderkey, l_linenumber}` (embedded doc, this field order) | no |
| orders-lineitem (S3) | `o_orderkey` (int) | no |

S3 line items sit in the array `o_lineitems`, sorted by `l_linenumber`. Each element keeps `l_linenumber`
and drops `l_orderkey` (it equals the parent `_id`; no S3 pipeline reads it).

## Fields read by the pipelines

| Collection | Fields read | Pipelines |
|---|---|---|
| customer (S2 = S3) | `_id`, `c_name`, `c_acctbal`, `c_phone`, `c_mktsegment` | pqe q2-q5, tpch q3v2, q13, q22 |
| orders (S2) | `_id`, `o_custkey`, `o_orderdate`, `o_orderpriority`, `o_shippriority`, `o_totalprice`, `o_comment` | pqe q3, q5, tpch q3, q4, q12, q13 |
| lineitem (S2) | `_id.l_orderkey`, `l_shipdate`, `l_commitdate`, `l_receiptdate`, `l_shipmode`, `l_returnflag`, `l_linestatus`, `l_quantity`, `l_extendedprice`, `l_discount`, `l_tax` | pqe q3v3-v4, tpch q1, q3, q4, q12 |
| orders-lineitem (S3) | orders fields above + `o_lineitems.<same lineitem fields>` | all S3 pipelines on that collection |

Joins (`$lookup`): `orders.o_custkey -> customer._id`; `lineitem._id.l_orderkey -> orders._id`.
Both sides must have the same numeric type; both are Python `int` from DuckDB, so they match.

## Types

| TPC-H type | Python from DuckDB | Stored as | Why |
|---|---|---|---|
| INTEGER / BIGINT keys | `int` | int32 (int64 if too large; pymongo decides) | keys up to 6,000,000 at SF 1 |
| DATE | `datetime.date` | BSON date: `datetime` at 00:00 UTC | pipelines compare with `$toDate`; pymongo cannot encode `date` |
| DECIMAL(15,2) | `decimal.Decimal` | double (`float`) | see below |
| VARCHAR / CHAR | `str` | string | |

Decimal choice, double over Decimal128:
- All arithmetic in the pipelines (`$multiply`, `$subtract: [1, l_discount]`, `$add`, `$sum`, `$avg`)
  and all literals (`37500`, `-10`, `0.0`) are plain numbers; both types would work.
- Double is 8 bytes vs 16 for Decimal128, so index sizes (the memory budget) are not inflated by a
  type choice the paper does not make.
- Cost: tiny rounding in sums. The result-hash check of the measurement harness must round numeric
  results (e.g. to 2 decimals).

## Known problems in the original pipelines (for the smoke test and the date-literal fix)

1. **String date literals (expected zero rows).** These compare a BSON date with the string
   `"ISODate('...')"` inside `$match`. Query comparison only matches within one BSON type, so nothing
   matches: `s2/tpch/q3v2`, `s2/tpch/q3v3`, `s2/tpch/q4`, `s3/tpch/q3v1`, `s3/tpch/q3v2`, `s3/tpch/q4`.
   Confirm in the smoke test (`harness/run_pipelines.py`).
2. **`q5v2` filter never filters** (s2 and s3 pqe): `"cond": { "gt": [...] }` lacks the `$`, so the
   condition is an object literal, which is always true. Returns all orders, unlike q5v1.
3. **`q13` regex is literal** (s2 and s3 tpch): `"$regex": "/.*express.*packages.*/"` is a string, so the
   slashes are part of the pattern and almost nothing is excluded.
4. **`q13` zero-order count**: `{"$eq": ["$ordercomment", "undefined"]}` compares with the string
   `"undefined"`, so customers with no orders get `c_count` 1 instead of 0.
5. `pqe/q4v1`, `q4v2`, `q4v3` are identical (same `$match` on `c_acctbal`).

Problems 2-5 return rows, so they do not block the measurements; they are recorded, not fixed, unless
the date-literal fix decides otherwise.

## Note for the extended workload

The planned extra queries Q5, Q7, Q14, Q19 need `supplier`, `nation`, `region` or `part`, which this
layout (and the paper) does not load. Q10 needs `nation` only for `n_name`. The extended workload
must either add those collections or use variants that stay within customer, orders and lineitem
(e.g. Q6, Q10 without `n_name`, Q12/Q4/Q3 parameter variants, Q18).
