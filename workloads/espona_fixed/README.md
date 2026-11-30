# Espona pipelines with date literals fixed

Copy of `workloads/espona` (unchanged originals, see its README) with one change in 6 files:
the string `"ISODate('<date>')"` becomes Extended JSON `{"$date": "<date>"}`.

Changed: `s2/tpch/q3v2`, `s2/tpch/q3v3`, `s2/tpch/q4`, `s3/tpch/q3v1`, `s3/tpch/q3v2`, `s3/tpch/q4`.

Why: MongoDB compares values only within the same BSON type, so a date field never matches a string
and these pipelines return 0 rows when sent through a driver. Espona's generator (`mongodb-auto-index`,
`replaceISODates`) converts such strings internally, so the problem only shows when the files are executed.

Checks: `results/raw/b1_loader/pipelines_fixed_*` (all return rows); `node generator/compare_fixed.js`
(candidate indexes identical to the originals for all four sets).

Load these files with `bson.json_util` (Python) or `EJSON` (Node), not plain `JSON.parse`.
