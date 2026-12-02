# Measurement method (points, not finished text)

Tools: `harness/measure.py`, `benefit_matrix.py`, `write_cost.py`, `run_configuration.py`,
`additivity.py`. Parameters: `config.yaml`. Output: `results/raw/measurement/<design>_sf<sf>/`.
All tools take `--design s2|s3` and `--sf`.

## 1. Configurations

- **Base configuration** = default `_id` indexes + every `role = base` index of
  `candidates_<design>.csv` (the index on each `$lookup` foreign field). This is the paper's
  "no index" baseline. Every tool first drops all other indexes and creates missing base indexes.
- **Single-index configuration** = base + one selectable candidate (benefit matrix, write cost).
- **Named configuration** = base + a list of candidates (`run_configuration.py`): `base`, `all`
  (build-all), `minimize` (generator's `minimize=true` set), later every selected set.

## 2. Timing rule

- Per pipeline: 1 warm-up run (discarded), then 5 timed runs.
- Timed span: wall clock (`time.perf_counter`) from sending `aggregate` until the cursor is
  drained. `allowDiskUse = true`.
- Rows kept as `RawBSONDocument` during timing (no BSON-to-Python decoding inside the timed span;
  results are 1 to 100 rows). Decoding happens after the clock stops.
- Reported: median, mean, sample SD of the 5 runs. Every single run is kept in `runs.csv`
  (`configuration, query, run, seconds`).
- Total workload time of a configuration = sum over queries of weight x median, for the even and
  the skewed weights (`workloads/frozen/weights_<design>.csv`).

## 3. Cache state

- Standalone `mongod` 9.0.8, WiredTiger cache 4 GB, one client, no other database activity.
- Warm cache: the warm-up run loads what the pipeline needs; data at SF 0.1 fits in the cache.
- Plan cache: creating or dropping an index clears the collection's cached plans; the warm-up run
  lets the planner choose again before the timed runs.
- Jargon: *warm cache* = data already in memory, so times show processing cost, not disk reads.

## 4. Index size and build time

- Size: `collStats` -> `indexSizes[<name>]`, bytes on disk (WiredTiger prefix compression
  included), read right after the build.
- Build time: wall clock around `createIndex` on the loaded collection, one build per candidate.

## 5. Index use (which query uses which index)

- A (query, index) pair is *eligible* when the query reads the index's collection: its start
  collection or the `from` of any `$lookup`.
- *Used* = the index's `$indexStats` counter (`accesses.ops`) rises after one run of the query.
  Works for `$lookup` too, where `explain` shows no index scan for the joined collection.
- Cross-check: for every pair where the query starts on the index's collection, `explain` (winning
  plan only) must name the index. Both methods agree on every such pair (see `benefit_matrix.csv`,
  columns `used`, `explain_used`).
- Index bounds of each scan are stored in `explain_bounds.csv` (shows multikey limits in S3).
- Only used pairs are timed. Every other pair keeps `T0` and benefit 0.

## 6. Benefit

- `delta_s = T0 - T` (medians), signed, never clipped: a negative value is an index that slows the
  query.
- `above_noise` = `|delta| > 2 * sqrt(sd0^2 + sd^2)`, from the SDs of the two blocks of 5 runs.
- The matrix is measured twice (`benefit_matrix.csv`, `benefit_matrix_repeat.csv`). A delta is
  called *stable* when both passes give the same sign and both are above noise.
- Order per design: baseline -> matrix -> baseline again (`base_repeat.csv`), so the two baselines
  bracket the drift of the session.

## 7. Result check

- The result rows of every query under the base configuration are stored
  (`baseline_rows.json`). Every later run of that query, under any index, is compared with them.
- Comparison = `diff` from `harness/check_answers.py`: columns matched by name, rows as a set
  (order ignored), numbers equal to 2 decimals, dates by day. Nested `_id` fields are flattened.
- SHA-256 of the normalised rows in `baseline.csv` (for a table in the paper). The comparison,
  not the hash, decides: a number on a rounding edge could change the hash only.
- Ties at `$limit`: for each pipeline with `$sort` then `$limit n`, the pipeline is cut after the
  limit and run with `n + 1`; a tie = rows `n` and `n + 1` have equal sort keys. A result
  difference on a tied query is reported as a tie, not as a failure.

## 8. Write cost

- Batch: every order with `o_orderkey % 100 = 0` (share from `config.yaml`) with all its line
  items, read from the DuckDB cache, built with `loader/builders.py`.
- Re-keyed: order key + 1,000,000,000, so no key clashes and the batch is easy to delete.
- S2: `insert_many` into `orders`, then `lineitem`. S3: `insert_many` into `orders-lineitem`.
  Ordered inserts, default write concern (acknowledged, no wait for the journal).
- Timed: the inserts only. The delete (by the offset keys) is outside the clock.
- 1 warm-up + 5 timed inserts for base and for each selectable candidate alone.
- `w_i` = median with index i - median with base only. Base is measured again at the end
  (`base_repeat` in `write_cost.csv`) to show the drift.
- Candidates on `customer`: the batch never writes there, so `w = 0` is recorded, not measured.
- Document counts are compared before and after; the run fails if they differ.
  (`write_counts.csv`; the SF 0.1 run predates that file, its counts were printed only).

## 9. Noise check (S2, SF 0.1, quiet machine on the charger)

Tool: `harness/noise_check.py`. Files: `s2_sf0_1/noise_passes.csv` (26 passes x 21 queries),
`s2_sf0_1/noise_cpu.csv` (CPU counters every 4 s).

- 20 base-workload passes back to back: total per pass 15.47 to 16.37 s, one outlier at 18.73 s.
- No heat build-up: mean of the first 5 passes and of the last 5 passes agree for every query.
- No recovery after a 3-minute rest: 15.63 to 16.00 s, one outlier at 17.75 s.
- CPU speed counter (`% Processor Performance`) 100 to 105% for the whole test; load from
  everything except `mongod` 4 to 10%.
- Spread of single runs over the 20 passes (SD / mean): long queries 3 to 6%, short queries
  (under 0.2 s) 10 to 19%.
- **Two speed levels.** In this test the total sits near 15.8 s. Earlier the same workload ran at
  11.5 to 12.6 s (`config_base.csv`) and the closing base of that session at 15.5 s
  (`config_base_after.csv`). The cause is not established: no CPU counter was recorded during the
  faster runs. A change in CPU boost (turbo) is the likely cause but is a guess; heat build-up and
  background load are ruled out for this test only.
- Consequence: a configuration and its base run are comparable only when both ran at the same
  speed level. The SD inside one block of 5 runs cannot show a state change.
- Jargon: *CPU boost* (turbo) = the processor briefly running above its nominal clock speed.

## 10. Known threats

- **Single machine**: one laptop (Ryzen 5 7535HS, 24 GB), client and server on the same host.
- **Machine speed level** (section 9): the same workload ran about 30% apart at two levels, cause
  not established; the largest threat found.
- **Background load**: bursts of other activity can shift all 5 runs of one pair together; the SD
  inside the 5 runs does not show this. Countered by the second matrix pass and repeated baselines.
- **Warm cache only**: cold-start cost (first read from disk) is not measured.
- **Fixed order of runs**: queries and candidates always run in the same order; no randomising or
  interleaving, so slow drift during a session lands on the later runs.
- **Small write batch**: at SF 0.1 the batch inserts in under 0.1 s; differences of a few
  milliseconds are inside the noise.
- **Single build per index**: build time is one observation.
- **One data size so far**: all numbers at SF 0.1; larger sizes may change which indexes help.
- **Single-index benefits are not additive**: two indexes that serve the same query overlap; the
  planner uses one per collection access. In `additivity.csv` compare `saving_all` with
  `best_single_scaled` (single-index savings rescaled to that run's base times), not with the raw
  `best_single`, which was measured in another session, at another speed level.
