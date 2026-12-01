# Selection workload checks (SF 0.1)

All runs use the base indexes only; times are one run per pipeline, not benchmark timings.
The base indexes were built by hand in mongosh (index tooling comes with the measurement harness):

```
use tpch_s2_sf0_1
db.orders.createIndex({o_custkey: 1}, {name: "combine_lookup_o_custkey_idx"})
db.lineitem.createIndex({"_id.l_orderkey": 1}, {name: "combine_lookup__id.l_orderkey_idx"})
use tpch_s3_sf0_1
db["orders-lineitem"].createIndex({o_custkey: 1}, {name: "combine_lookup_o_custkey_idx"})
```

- `pipelines_<design>_sf0_1.csv`: the 14 new pipelines in `workloads/extended/<design>` (`harness/run_pipelines.py`).
- `pipelines_frozen_<design>_sf0_1.csv`: all 21 pipelines in `workloads/frozen/<design>`.
- `first_filter_<design>_sf0_1.csv`: documents kept by each pipeline's first `$match` (`harness/first_filter_share.py`).
- `candidates_<design>.csv`: generator indexes for the frozen folder, with role (base or selectable) and
  whether `minimize=true` keeps them (`generator/candidates.js`).
- `candidates_by_pipeline_<design>.csv`: generator indexes when run on one pipeline file at a time.

Answers: `python harness/check_answers.py --sf 0.1 --dir workloads/extended/<design> --sql-dir workloads/extended/s2`
reports every new pipeline equal to its DuckDB query in both designs.
