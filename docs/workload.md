# Selection workload (TPC-H-derived)

The workload that index selection is run on. It extends the TPC-H pipelines of Espona et al.
(ADBIS 2023), whose own set gives too few candidate indexes for greedy and exact selection to differ.
All numbers below are for scale factor 0.1 and come from running draft pipelines, the index
generator (`mongodb-auto-index` 1.1.0), MongoDB 9.0.8 and DuckDB; nothing is predicted by reading.

## 1. Rules

- **Three collections only**: customer, orders, lineitem (S2) or customer, orders-lineitem (S3). Queries
  that need supplier, nation, region or part are left out or cut down, so the set is "TPC-H-derived".
- **Base configuration**: every configuration, including the baseline, has an index on every `$lookup`
  foreignField that is not `_id`: `orders.o_custkey` and `lineitem._id.l_orderkey` (S2),
  `orders-lineitem.o_custkey` (S3). A generator index whose name starts with `combine_lookup_` is
  **base**; every other generator index is a **selectable** candidate.
- **Espona's pipelines** are used unchanged from `workloads/espona_fixed/<design>/tpch`. The `pqe` sets
  are not part of the selection workload.
- Every new pipeline has an equivalent DuckDB query (`.sql`) and must return the same rows.

## 2. Query list

21 pipelines per design, the same 21 queries in both. "New" = added here.

| Query | Origin | Starts on (S2) | Starts on (S3) |
|---|---|---|---|
| q1 | Espona | lineitem | orders-lineitem |
| q3v1 | Espona | orders | orders-lineitem |
| q3v2 | Espona | customer | customer |
| q4 | Espona | orders | orders-lineitem |
| q12 | Espona | orders | orders-lineitem |
| q13 | Espona | customer | customer |
| q22 | Espona | customer | customer |
| q1v2 | new, TPC-H Q1 | lineitem | orders-lineitem |
| q1v3 | new, Q1 variant | lineitem | orders-lineitem |
| q3v4 | new, Q3 variant | orders | orders-lineitem |
| q3v5 | new, Q3 variant | customer | customer |
| q4v2 | new, Q4 variant | orders | orders-lineitem |
| q4v3 | new, Q4 variant | orders | orders-lineitem |
| q4v4 | new, Q4 variant | lineitem | orders-lineitem |
| q6 | new, TPC-H Q6 | lineitem | orders-lineitem |
| q10 | new, TPC-H Q10 without nation | orders | orders-lineitem |
| q10v2 | new, Q10 variant | lineitem | orders-lineitem |
| q12v2 | new, TPC-H Q12 | lineitem | orders-lineitem |
| q18 | new, TPC-H Q18 | lineitem | orders-lineitem |
| q18v2 | new, Q18 variant | orders | orders-lineitem |
| q22v2 | new, Q22 variant | customer | customer |

Espona's S2 `q3v3` is left out (section 6).

## 3. New queries

Parameter values are the TPC-H validation values unless a change is listed. "Share" is the part of the
start collection that the first `$match` keeps. S2: line items, orders or customers that satisfy it.
S3: orders for which every single bound is met by some line item, not necessarily the same one (so
the two ends of a date window count separately; see section 7). The stored counts are MongoDB's
(`first_filter_*.csv`); the same counts were obtained in DuckDB while drafting. "Candidates" is the
generator's output for that one file with `minimize=false`; base indexes are not repeated here.

### q1v2: Q1 with the TPC-H parameter
- Source: Q1, DELTA = 90, so `l_shipdate <= 1998-09-02`. No change to the query. (Espona's `q1` uses 1992-02-02.)
- S2 stages: `$match` l_shipdate, `$group` (l_returnflag, l_linestatus), `$sort`, `$project`.
- S3 stages: `$match` o_lineitems.l_shipdate, `$unwind`, `$match`, `$group`, `$sort`, `$project`.
- Share: S2 98.55% (591,856 of 600,572). S3 99.55% (149,322 of 150,000).
- Candidates: S2 `lineitem {l_shipdate}`. S3 `orders-lineitem {o_lineitems.l_shipdate}`.

### q1v3: pricing summary of open line items by ship mode
- Source: Q1. Changes: adds `l_linestatus = 'O'`, date `l_shipdate <= 1995-09-17`, groups by `l_shipmode`
  instead of (l_returnflag, l_linestatus). Same eight aggregates.
- S2 stages: `$match` l_linestatus, l_shipdate; `$group` l_shipmode; `$sort`; `$project`.
- S3 stages: `$match` o_lineitems.l_linestatus, o_lineitems.l_shipdate; `$unwind`; `$match`; `$group`; `$sort`; `$project`.
- Share: S2 3.89% (23,334). S3 6.45% (9,679). The date alone keeps 53.81% of lineitem.
- Candidates: S2 `lineitem {l_linestatus, l_shipdate}`. S3 `orders-lineitem {o_lineitems.l_linestatus, o_lineitems.l_shipdate}`.

### q3v4: Q3 for partly shipped orders
- Source: Q3, SEGMENT = BUILDING, DATE = 1995-03-15. Change: adds `o_orderstatus = 'P'`.
- S2 stages: `$match` o_orderstatus, o_orderdate; `$lookup` customer; `$match` segment; `$lookup` lineitem;
  `$unwind`; `$match` l_shipdate; `$group`; `$sort`; `$limit` 10; `$project`.
- S3 stages: `$match` o_orderstatus, o_orderdate, o_lineitems.l_shipdate; `$lookup` customer; `$match` segment;
  `$unwind`; `$match` l_shipdate; `$group`; `$sort`; `$limit` 10; `$project`.
- Share: 0.35% (526) in both designs. The date alone keeps 48.45% of orders.
- Candidates: S2 `orders {o_orderstatus, o_orderdate}`. S3 `orders-lineitem {o_orderstatus, o_orderdate, o_lineitems.l_shipdate}`.

### q3v5: Q3 for customers with a negative balance
- Source: Q3, same parameters. Change: adds `c_acctbal < 0`; starts on customer (as Espona's `q3v2`).
- S2 stages: `$match` c_mktsegment, c_acctbal; `$lookup` orders; `$unwind`; `$match` o_orderdate;
  `$lookup` lineitem; `$unwind`; `$match` l_shipdate; `$group`; `$sort`; `$limit` 10; `$project`.
- S3 stages: same, with one `$lookup` on orders-lineitem and `$unwind` of the embedded line items.
- Share: 2.13% (319 of 15,000) in both designs.
- Candidates: `customer {c_mktsegment, c_acctbal}` in both designs.

### q4v2: Q4 for urgent and high-priority orders
- Source: Q4, DATE = 1993-07-01. Change: adds `o_orderpriority in ('1-URGENT', '2-HIGH')`.
- S2 stages: `$match` o_orderpriority, o_orderdate; `$lookup` lineitem; `$project` (`$filter` late line items);
  `$match` not empty; `$group` o_orderpriority; `$sort`; `$project`.
- S3 stages: same without the `$lookup`.
- Share: 1.46% (2,184) in both designs.
- Candidates: `{o_orderpriority, o_orderdate}` on orders (S2) or orders-lineitem (S3).

### q4v3: Q4 for one clerk
- Source: Q4. Change: the date window is replaced by `o_clerk = 'Clerk#000000042'`.
- Stages: as q4v2 with the other first `$match`.
- Share: 0.09% (136) in both designs.
- Candidates: `{o_clerk}` on orders (S2) or orders-lineitem (S3).

### q4v4: Q4 from the line item side
- Source: Q4, DATE = 1993-07-01. Change: the three-month window is on `l_receiptdate` of the late line
  item instead of `o_orderdate`.
- S2 stages: `$match` l_receiptdate window and l_commitdate < l_receiptdate; `$group` order key;
  `$lookup` orders; `$unwind`; `$group` o_orderpriority; `$sort`; `$project`.
- S3 stages: `$match` o_lineitems.l_receiptdate window; `$project` (`$filter`); `$match` not empty; `$group`; `$sort`; `$project`.
- Share: S2 2.40% (14,403). S3 6.39% (9,581).
- Candidates: S2 `lineitem {l_receiptdate, l_commitdate}` (the generator takes the first field of the
  field-to-field comparison). S3 `orders-lineitem {o_lineitems.l_receiptdate}`.

### q6: TPC-H Q6
- Source: Q6, DATE = 1994-01-01, DISCOUNT = 0.06, QUANTITY = 24. No change. The discount bounds are
  written as the literals 0.05 and 0.07, because 0.06 + 0.01 is not exactly 0.07 in floating point.
- S2 stages: `$match` l_shipdate, l_discount, l_quantity; `$group`; `$project`.
- S3 stages: `$match` on the three `o_lineitems.` fields; `$unwind`; `$match`; `$group`; `$project`.
- Share: S2 1.93% (11,618). S3 13.42% (20,128).
- Candidates: S2 `lineitem {l_shipdate, l_discount, l_quantity}`. S3 the same three fields under `o_lineitems.`.

### q10: TPC-H Q10 without nation
- Source: Q10, DATE = 1993-10-01. Change: no join to nation, no `n_name` column.
- S2 stages: `$match` o_orderdate; `$lookup` lineitem; `$unwind`; `$match` l_returnflag; `$group` o_custkey;
  `$sort`; `$limit` 20; `$lookup` customer; `$unwind`; `$project`.
- S3 stages: `$match` o_orderdate, o_lineitems.l_returnflag; `$unwind`; `$match`; `$group`; `$sort`; `$limit` 20;
  `$lookup` customer; `$unwind`; `$project`.
- Share: S2 3.78% (5,677). S3 3.24% (4,866).
- Candidates: S2 `orders {o_orderdate}` (already in Espona's set). S3 `orders-lineitem {o_orderdate, o_lineitems.l_returnflag}`.

### q10v2: Q10 by receipt date
- Source: Q10 as above. Change: the three-month window is on `l_receiptdate` instead of `o_orderdate`;
  starts on lineitem.
- S2 stages: `$match` l_returnflag, l_receiptdate; `$lookup` orders; `$unwind`; `$group` o_custkey; `$sort`;
  `$limit` 20; `$lookup` customer; `$unwind`; `$project`.
- S3 stages: `$match` on the two `o_lineitems.` fields; `$unwind`; `$match`; then as S2 without the orders `$lookup`.
- Share: S2 1.87% (11,225). S3 5.69% (8,536).
- Candidates: S2 `lineitem {l_returnflag, l_receiptdate}`. S3 the same two fields under `o_lineitems.`.

### q12v2: TPC-H Q12, line items first
- Source: Q12, SHIPMODE1 = MAIL, SHIPMODE2 = SHIP, DATE = 1994-01-01. No change to the query; Espona's
  `q12` starts on orders with no filter and uses other parameter values.
- S2 stages: `$match` l_shipmode, l_receiptdate, l_commitdate < l_receiptdate, l_shipdate < l_commitdate;
  `$lookup` orders; `$unwind`; `$group` l_shipmode; `$sort`; `$project`.
- S3 stages: `$match` o_lineitems.l_shipmode, o_lineitems.l_receiptdate; `$unwind`; `$match` (all four conditions);
  `$group`; `$sort`; `$project`.
- Share: S2 0.53% (3,155). S3 12.42% (18,631).
- Candidates: S2 `lineitem {l_shipmode, l_receiptdate, l_commitdate, l_shipdate}`. S3 `orders-lineitem {o_lineitems.l_shipmode, o_lineitems.l_receiptdate}`.

### q18: TPC-H Q18 (control query)
- Source: Q18, QUANTITY = 300. No change.
- S2 stages: `$group` order key with sum of l_quantity; `$match` sum > 300; `$lookup` orders; `$unwind`;
  `$lookup` customer; `$unwind`; `$sort`; `$limit` 100; `$project`.
- S3 stages: `$match` (`$expr` sum of o_lineitems.l_quantity > 300); `$sort` o_totalprice, o_orderdate;
  `$limit` 100; `$lookup` customer; `$unwind`; `$project`.
- Share: S2 has no first filter (100%). S3 5 of 150,000 orders, but the filter is computed per document
  and cannot use an index.
- Candidates: S2 none. S3 `orders-lineitem {o_totalprice: -1, o_orderdate: 1}` (sort).
- Role: a query that indexes are not expected to help. In S3 the sort index would mean walking the
  whole index and fetching every order, which may be slower than a scan.

### q18v2: Q18 for urgent orders
- Source: Q18. Change: `having sum(l_quantity) > 300` is replaced by `o_orderpriority = '1-URGENT'`.
- S2 stages: `$match` o_orderpriority; `$sort` o_totalprice, o_orderdate; `$limit` 100; `$lookup` lineitem;
  `$lookup` customer; `$unwind`; `$project`.
- S3 stages: same without the lineitem `$lookup`.
- Share: 20.07% (30,111) in both designs.
- Candidates (both designs, on orders or orders-lineitem): `{o_orderpriority}`,
  `{o_totalprice: -1, o_orderdate: 1}` (sort), `{o_orderpriority: 1, o_totalprice: -1, o_orderdate: 1}` (match + sort).

### q22v2: Q22 with nation keys
- Source: Q22 with Espona's country codes (30, 17, 25, 10, 22, 15, 21), not the TPC-H validation set.
  Change: the phone prefix test `substr(c_phone, 1, 2) in (...)` is written as
  `c_nationkey in (20, 7, 15, 0, 12, 5, 11)`. In TPC-H the country code is the nation key plus 10
  (checked: no customer breaks this), so the answer is the same as Espona's `q22`, but the filter is on a
  stored field that an index can serve.
- Stages: `$match` c_nationkey, c_acctbal; `$group` average; `$project`; `$lookup` customer with a
  sub-pipeline (`$lookup` orders, `$match`, `$project`); `$unwind`; `$match`; `$group` country code; `$sort`; `$project`.
  The sub-pipeline keeps Espona's stage order; `explain` shows MongoDB moves its filter ahead of the orders lookup.
- Share: 25.34% (3,801 of 15,000) in both designs.
- Candidates: `customer {c_nationkey, c_acctbal}` in both designs.

## 4. Candidates of the whole workload

Generator run on one folder per design (Espona's 7 files plus the 14 new ones).

| Design | All | Base | Selectable | With `minimize=true` (base included) |
|---|---|---|---|---|
| S2 | 19 | 2 | **17** | 15 |
| S3 | 19 | 1 | **18** | 15 |

`minimize=true` now differs from build-all. It drops an index that is a prefix of a longer one, and,
within one pipeline, the separate match and sort indexes once it has merged them into a match + sort
index (this is why S2 loses `{o_totalprice, o_orderdate}` from q18v2; S3 keeps it because q18 also
produces it on its own).

S2 selectable (17); `*` = dropped by `minimize=true`:

| Collection | Key |
|---|---|
| customer | `{c_acctbal}` |
| customer | `{c_mktsegment}` * |
| customer | `{c_mktsegment, c_acctbal}` |
| customer | `{c_nationkey, c_acctbal}` |
| orders | `{o_orderdate}` |
| orders | `{o_clerk}` |
| orders | `{o_orderpriority}` * |
| orders | `{o_orderpriority, o_orderdate}` |
| orders | `{o_orderstatus, o_orderdate}` |
| orders | `{o_totalprice: -1, o_orderdate: 1}` * |
| orders | `{o_orderpriority: 1, o_totalprice: -1, o_orderdate: 1}` |
| lineitem | `{l_shipdate}` * |
| lineitem | `{l_shipdate, l_discount, l_quantity}` |
| lineitem | `{l_linestatus, l_shipdate}` |
| lineitem | `{l_returnflag, l_receiptdate}` |
| lineitem | `{l_receiptdate, l_commitdate}` |
| lineitem | `{l_shipmode, l_receiptdate, l_commitdate, l_shipdate}` |

S3 selectable (18); `ol.` stands for `o_lineitems.`:

| Collection | Key |
|---|---|
| customer | `{c_acctbal}` |
| customer | `{c_mktsegment}` * |
| customer | `{c_mktsegment, c_acctbal}` |
| customer | `{c_nationkey, c_acctbal}` |
| orders-lineitem | `{o_orderdate}` * |
| orders-lineitem | `{o_orderdate, ol.l_returnflag}` |
| orders-lineitem | `{o_clerk}` |
| orders-lineitem | `{o_orderpriority}` * |
| orders-lineitem | `{o_orderpriority, o_orderdate}` |
| orders-lineitem | `{o_orderstatus, o_orderdate, ol.l_shipdate}` |
| orders-lineitem | `{o_totalprice: -1, o_orderdate: 1}` |
| orders-lineitem | `{o_orderpriority: 1, o_totalprice: -1, o_orderdate: 1}` |
| orders-lineitem | `{ol.l_shipdate}` * |
| orders-lineitem | `{ol.l_shipdate, ol.l_discount, ol.l_quantity}` |
| orders-lineitem | `{ol.l_linestatus, ol.l_shipdate}` |
| orders-lineitem | `{ol.l_returnflag, ol.l_receiptdate}` |
| orders-lineitem | `{ol.l_receiptdate}` |
| orders-lineitem | `{ol.l_shipmode, ol.l_receiptdate}` |

Notes on the lists:

- The measurement step built every index and recorded which queries used it (`benefit_matrix.csv`).
- In S2, `l_commitdate` and `l_shipdate` at the end of the q12v2 and q4v4 keys come from field-to-field
  comparisons. They narrow nothing and only make the index larger. The S3 twins do not have them, so
  index sizes are not like for like across the two designs.

## 5. Design targets

| # | Target | Result |
|---|---|---|
| 1 | Selectable candidates: S2 at least 12 (aim 16-20), S3 at least 12 | Met: S2 17, S3 18 |
| 2 | At least 3 overlap pairs per design | Met, see below |
| 3 | Some first filters keep under 5%, at least two keep over 50% | Met. S2: 13 under 5%; over 50% are q1v2 (98.55%) and q22 (90.64%), plus q12, q13, q18 with no first filter. S3: 8 under 5%; over 50% are q1v2 (99.55%) and q22 (90.64%), plus q1, q12, q13 with no first filter |
| 4 | Candidates on every collection, clearly different sizes | Met: in S2 customer (15,000 documents) 4, orders (150,000) 7, lineitem (600,572) 6; one to four fields per key |
| 5 | Small final result | Met: every pipeline reduces its result with `$group` or `$limit` (q10, q10v2, q18 and q18v2 then add customer fields to those rows); largest result 100 rows |
| 6 | 10 s or less per pipeline at SF 0.1 with base indexes | Met after leaving out S2 q3v3: slowest S2 q12 3.41 s, slowest S3 q13 2.79 s (one run each) |
| 7 | Every `$lookup` uses `_id` or a base-index field | Met: customer._id, orders._id, lineitem._id.l_orderkey, orders.o_custkey, orders-lineitem.o_custkey; no new base index. q22 and q22v2 also have one `$lookup` with a sub-pipeline and no foreignField, which reads customer once |

Overlap pairs (two candidates that can serve the same query). S2:

1. `lineitem {l_shipdate}` and `{l_shipdate, l_discount, l_quantity}`: q6 (also q1, q1v2).
2. `lineitem {l_shipdate}` and `{l_linestatus, l_shipdate}`: q1v3.
3. `lineitem {l_receiptdate, l_commitdate}` and `{l_returnflag, l_receiptdate}`: q10v2 (both can bound the receipt date).
4. `orders {o_orderdate}` and `{o_orderpriority, o_orderdate}`: q4v2.
5. `orders {o_orderdate}` and `{o_orderstatus, o_orderdate}`: q3v4.
6. `orders {o_orderpriority}`, `{o_orderpriority, o_orderdate}`, `{o_orderpriority, o_totalprice, o_orderdate}` and
   `{o_totalprice, o_orderdate}`: q18v2 (the first three also q4v2, through the shared first field).
7. `customer {c_mktsegment}`, `{c_acctbal}` and `{c_mktsegment, c_acctbal}`: q3v5 (the first and third also q3v2).
8. `customer {c_acctbal}` and `{c_nationkey, c_acctbal}`: q22v2.

S3: pairs 4, 6, 7 and 8 carry over unchanged; pairs 1 and 2 carry over on the `o_lineitems.` fields; and
`{o_orderdate}` with `{o_orderdate, o_lineitems.l_returnflag}` (q10, also q3v1, q4) and
`{o_lineitems.l_receiptdate}` with `{o_lineitems.l_returnflag, o_lineitems.l_receiptdate}` (q10v2) are new.

Run time at SF 0.1 with the base indexes only, one run per pipeline, seconds:

| Query | S2 | S3 | Query | S2 | S3 |
|---|---|---|---|---|---|
| q1 | 0.55 | 0.63 | q4v4 | 0.76 | 0.35 |
| q1v2 | 1.02 | 2.42 | q6 | 0.35 | 0.61 |
| q1v3 | 0.48 | 0.46 | q10 | 0.91 | 0.27 |
| q3v1 | 0.14 | 0.09 | q10v2 | 1.17 | 0.38 |
| q3v2 | 0.46 | 0.46 | q12 | 3.41 | 0.87 |
| q3v4 | 0.10 | 0.12 | q12v2 | 0.74 | 0.47 |
| q3v5 | 0.29 | 0.08 | q13 | 3.08 | 2.79 |
| q4 | 0.23 | 0.17 | q18 | 0.70 | 0.49 |
| q4v2 | 0.12 | 0.12 | q18v2 | 0.11 | 0.15 |
| q4v3 | 0.07 | 0.11 | q22 | 2.15 | 2.29 |
| | | | q22v2 | 0.65 | 0.64 |

## 6. Decision on S2 `q3v3`: left out

Espona's S2 `q3v3` (Q3 starting on lineitem) takes 80 s at SF 0.1 with the base indexes and about ten
times that at SF 1. Reasons to leave it out of the selection workload:

- Its first filter (`l_shipdate > 1992-01-02`) keeps all 600,572 line items at SF 0.1, so every line
  item is joined to its order one by one. No selectable index can change that; the time is the join.
- It is the same Q3, with the same answer, as `q3v1` and `q3v2`, which stay.
- With one warm-up and five timed runs per configuration, 80 s per run (about 800 s at SF 1) would
  dominate the experiment.
- The candidate set does not change: the generator returns the same 19 indexes with and without it
  (`lineitem {l_shipdate}` also comes from q1 and q1v2).
- It leaves the same 21 queries in both designs (S3 never had a `q3v3`).

It stays in `workloads/espona_fixed` for the reproduction check. Changing its date instead would make it
a different pipeline from Espona's, and Espona's pipelines are used as they are.

## 7. S3 notes

- A filter on a line item field gives a candidate only when a `$match` on `o_lineitems.<field>` comes
  before `$unwind`. So each S3 pipeline that filters line items starts with such a `$match` and repeats
  the exact condition after `$unwind` (or inside `$filter`).
- The first `$match` is only a pre-filter. On an array, `{"o_lineitems.a": x, "o_lineitems.b": y}` is
  true when some line item matches `a` and some line item, maybe another one, matches `b`. The same
  holds for the two ends of a range on one field: `>= x` and `< y` may be met by different line items. It never
  drops a correct order, but it keeps more orders than the exact condition (q12v2: 12.42% of orders
  against 0.53% of line items in S2).
- `$elemMatch` would be exact, but the generator does not parse it: a test pipeline with
  `{"o_lineitems": {"$elemMatch": {...}}}` returned the single index `{o_lineitems: 1}` (the whole
  array), which is useless. Dotted fields are used instead.
- **Limitation to carry into the measurements.** Without `$elemMatch`, MongoDB's documented rule for
  array fields is that an index can use only one end of a range on such a field, and cannot bound a
  second field of the same array in a compound key. This affects S3 q6, q4v4, q10v2, q12v2 and q1v3,
  so their index gains are smaller than in S2. `explain` confirms it: in
  `results/raw/measurement/s3_sf0_1/explain_bounds.csv` only one end of the date range is bounded and
  the other fields of the key are open.
- These indexes are multikey (one entry per line item). A compound key may hold several fields of the
  one array `o_lineitems`; no candidate mixes two arrays.

## 8. Notes for the measurement step

- **Ties at `$limit`.** q3v4, q3v5, q10, q10v2, q18 and q18v2 sort on keys that are not unique and then
  cut with `$limit`, exactly as TPC-H does. MongoDB sums doubles and DuckDB sums exact decimals, so a
  tie at the cut-off row could keep a different row in each. It does not happen at SF 0.1. No
  tie-breaker is added, because that would be one more deviation from TPC-H; check again at SF 0.3 and 1.
- All answers are compared with numbers equal to 2 decimals.

## 9. Weights

Two mixes per design, in `workloads/frozen/weights_<design>.csv` (columns `pipeline, even, skewed`):

- **even**: every pipeline has weight 1.
- **skewed**: `weight = 1 / rank`, where rank 1 is the query whose first filter keeps the smallest
  share of its start collection in **S2** at SF 0.1, ties broken by file name. Selective look-ups run
  often, full scans rarely.

Both designs get the same weight for the same query, so S2 and S3 are compared on one mix. The S2
shares are used because there the first filter is the exact condition; in S3 it is only a pre-filter,
and q18 would rank first although no index can serve its filter. The weights are fixed at SF 0.1 and
reused at SF 0.3 and 1.

## 10. Where the files go

| What | Where |
|---|---|
| New pipelines with their `.sql` | `workloads/extended/s2`, `workloads/extended/s3` (the `.sql` files live in `s2` and serve both) |
| Answer check | `harness/check_answers.py` |
| Frozen sets (Espona's 7 + 14 new per design) | `workloads/frozen/s2`, `workloads/frozen/s3` |
| Candidate lists, first-filter shares, run times | `results/raw/b2_workload/` |

The numbers in this document were taken from draft files. The frozen files give the same counts and
shares in `results/raw/b2_workload/` (`candidates_*.csv`, `first_filter_*.csv`). Run times there
(`pipelines_frozen_*.csv`) come from a later single run and are lower than in the table above because
the data was already in memory; neither set is a benchmark timing.
