# Frozen selection workload

The pipelines that index selection is measured on: 21 per design, the same 21 queries in `s2` and `s3`.
Do not edit these files; the candidate lists and weights below are derived from them. Design and
reasons: `docs/workload.md`.

| Files | Origin | Licence |
|---|---|---|
| `q1`, `q3v1`, `q3v2`, `q4`, `q12`, `q13`, `q22` | Copied from `workloads/espona_fixed/<design>/tpch`: Espona et al.'s pipelines, pier4all/auto-index commit 84a3fca, date literals fixed in `q3v1` (S3), `q3v2` and `q4`, nothing else changed | ISC (see `workloads/espona/README.md`) |
| `q1v2`, `q1v3`, `q3v4`, `q3v5`, `q4v2`, `q4v3`, `q4v4`, `q6`, `q10`, `q10v2`, `q12v2`, `q18`, `q18v2`, `q22v2` | Copied from `workloads/extended/<design>`: written for this project, TPC-H-derived | MIT (this repository) |

Espona's S2 `q3v3` is not included (`docs/workload.md`, section 6). The `.sql` answer keys stay in
`workloads/extended/s2`.

## Derived files

| File | Made by |
|---|---|
| `weights_<design>.csv` (`pipeline, even, skewed`) | `python harness/first_filter_share.py --db tpch_<design>_sf0_1 --dir workloads/frozen/<design> --out results/raw/b2_workload/first_filter_<design>_sf0_1.csv --weights workloads/frozen/weights_<design>.csv --rank-from results/raw/b2_workload/first_filter_s2_sf0_1.csv` (run S2 first) |
| `results/raw/b2_workload/candidates_<design>.csv`, `candidates_by_pipeline_<design>.csv` | `node generator/candidates.js` |

`even` = 1 for every pipeline. `skewed` = 1 / rank, rank 1 being the pipeline whose first `$match` keeps
the smallest share of its start collection in S2 at SF 0.1, ties by file name. A query has the same
weights in both designs.

Load the files with `bson.json_util` (Python) or `EJSON` (Node), not plain `JSON.parse`.
