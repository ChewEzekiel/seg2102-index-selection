# B1 loader checks (SF 0.1)

- `counts_sf0_1.txt`: documents loaded vs DuckDB counts (`loader/load_tpch.py`).
- `pipelines_<design>_sf0_1.csv`: every Espona pipeline, no secondary indexes, 120 s cap per pipeline (`harness/run_pipelines.py`).
- `pipelines_<design>_sf0_1_joinidx.csv`: same, 300 s cap, with indexes on the join fields only
  (`orders.o_custkey`, `lineitem._id.l_orderkey`, `orders-lineitem.o_custkey`) so the capped pipelines finish.
  Indexes change speed, not results. Run on a separate scratch mongod loaded from the same DuckDB file.

Zero-row pipelines (both runs agree): s2 tpch q3v2, q3v3, q4; s3 tpch q3v1, q3v2, q4, i.e. exactly the
six that compare dates with the string "ISODate('...')". See docs/tpch_layout.md.
