# Measurement method

Tools: `harness/measure.py`, `benefit_matrix.py`, `write_cost.py`, `run_configuration.py`,
`additivity.py`, `hidden_check.py`, `noise_check.py`. Parameters: `config.yaml`.
Output: `results/raw/measurement/<design>_sf<sf>/`. All tools take `--design s2|s3` and `--sf`.
`measure.py`, `benefit_matrix.py` and `run_configuration.py` also take `--root ROOT`: the files
then go to `ROOT/measurement/<design>_sf<sf>/`, so a new run cannot overwrite an earlier one (the
runs at SF 0.3 and SF 1 use `--root results/raw/scale`; the SF 1 pilot stays in
`results/raw/measurement/<design>_sf1/`).

## 1. Configurations

- **Base configuration** = default `_id` indexes + every `role = base` index of
  `candidates_<design>.csv` (the index on each `$lookup` foreign field). This is the paper's
  "no index" baseline. Every tool first drops all other indexes and creates missing base indexes.
- **Single-index configuration** = base + one selectable candidate (benefit matrix, write cost).
- **Named configuration** = base + a list of candidates (`run_configuration.py`): `base`, `all`
  (build-all), `minimize` (generator's `minimize=true` set), later every selected set.

## 2. Timing rule

- One *block* = 1 warm-up run (discarded), then 5 timed runs of one pipeline.
- Timed span: wall clock (`time.perf_counter`) from sending `aggregate` until the cursor is
  drained. `allowDiskUse = true`.
- Rows kept as `RawBSONDocument` during timing (no BSON-to-Python decoding inside the timed span;
  results are 1 to 100 rows). Decoding happens after the clock stops.
- Reported per block: median, mean, sample SD of the 5 runs. Every single run is kept in
  `runs.csv` (`configuration, query, run, seconds`), rounded to 6 decimals; the statistics use
  the unrounded times, so a recomputation from `runs.csv` can differ in the last digit.

## 3. Paired blocks with hidden indexes

- Why: the same base workload ran at two speed levels about 30% apart in the first design
  (section 11), so a configuration timed minutes after its baseline could not be compared with it.
- **Hidden index** (`collMod` with `hidden: true`): the planner ignores the index, but it stays
  built and maintained. "With" and "without" can alternate with no rebuild.
- **Paired block**: for one query, a *base block* (the selectable indexes under test hidden),
  then at once a *configuration block* (the same indexes visible). The base (lookup) indexes are
  never hidden. Both blocks see the same machine state, seconds apart.
- Used for: every used (query, index) pair of the benefit matrix (one index built, hidden, then
  visible) and every query of a named configuration (the whole set built, hidden, then visible).
- Saving per query = base-block median - configuration-block median. Total of a configuration =
  sum over queries of weight x median, for the even and the skewed weights
  (`workloads/frozen/weights_<design>.csv`), for both blocks.
- Order inside a pair is fixed: base block first. The control for this is the configuration
  `base` (no index built): both blocks are then the same thing (an *A/A* comparison) and the
  saving should be 0.
- Jargon: *A/A comparison* = comparing a thing with itself to see how large a difference the
  method reports when there is none.

## 4. Noise rule (one rule everywhere)

- Per pair: `above_noise = yes` when `|T0 - T| > 2 * sqrt(sd0^2 + sd^2)`, the sample SDs of the
  two blocks of 5 runs.
- Per configuration total: `outside_noise_<mix> = yes` when
  `|saving| > 2 * sqrt(sum over queries of w^2 * (sd0^2 + sd^2))` (`noise_<mix>_s` in
  `configurations.csv`).
- Limit of the rule: one outlier among 5 runs inflates the SD, and a query that switches between
  two speeds between the blocks passes the rule without any index effect. Seen at SF 0.1 in S3:
  q13 and q22 in the A/A control (section 11), and q12 under build-all (+0.35 s flagged, though
  no candidate is used by q12).

## 5. Power state

- Laptop on the charger, one ASUS mode (Windows power scheme "Turbo") for all timing runs.
- Every tool run reads the active power scheme (`powercfg /getactivescheme`) and the charger
  state at its start and at its end and stores both in `power_state.csv` (`step, finished,
  at_start, at_end, valid`; one row per run, rows are never replaced). A run whose state changed
  is marked `valid = no`, ends with an error before it writes its result files, and is repeated.
  Its single runs may already be in `runs.csv`; the repeat replaces them.
- Wall time of every tool run: `wall_time.csv` (`step, seconds`).
- What the record does not do: it shows the scheme and the charger only. In the S3 noise check
  the pass total moved between 10.55 and 14.35 s while the recorded state stayed the same, so
  the power scheme is not the (only) cause of the speed changes. The cause is still not known.

## 6. Cache state

- Standalone `mongod` 9.0.8, WiredTiger cache 4 GB, one client, no other database activity.
- Warm cache: the warm-up run loads what the pipeline needs; data at SF 0.1 fits in the cache.
- Plan cache: creating, dropping, hiding or unhiding an index clears the collection's cached
  plans; the warm-up run lets the planner choose again before the timed runs.
- Jargon: *warm cache* = data already in memory, so times show processing cost, not disk reads.

## 7. Index size and build time

- Size: `collStats` -> `indexSizes[<name>]`, bytes on disk (WiredTiger prefix compression
  included), read right after the build.
- Build time: wall clock around `createIndex` on the loaded collection, one build per candidate.

## 8. Index use (which query uses which index)

- A (query, index) pair is *eligible* when the query reads the index's collection: its start
  collection or the `from` of any `$lookup`.
- *Used* = the index's `$indexStats` counter (`accesses.ops`) rises after one run of the query.
  Works for `$lookup` too, where `explain` shows no index scan for the joined collection.
- Cross-check: for every pair where the query starts on the index's collection, `explain` (winning
  plan only) must name the index. Both methods agree on every such pair (see `benefit_matrix.csv`,
  columns `used`, `explain_used`).
- Index bounds of each scan are stored in `explain_bounds.csv` (shows multikey limits in S3).
- Only used pairs are timed (as paired blocks). Every other pair keeps `T0` from `baseline.csv`
  and benefit 0.

## 9. Benefit

- `delta_s = T0 - T` (medians of the pair's two blocks), signed, never clipped: a negative value
  is an index that slows the query.
- `above_noise` as in section 4, stored in `benefit_matrix.csv`.
- One pass only. The earlier second pass (`benefit_matrix_repeat.csv`) and repeated baselines are
  replaced by the paired blocks.

## 10. Result check

- Benefit matrix and configurations: the rows of the configuration block are compared with the
  rows of its own base block, and the base block with the rows stored by the baseline run
  (`baseline_rows.json`) when that file exists (not for the SF 1 pilot: no baseline run there). The second
  comparison was added after the runs reported here; for them the stored hashes show the same
  thing (every `hash` in `config_*.csv` at SF 0.1 equals the one in `baseline.csv`).
- Comparison = `diff` from `harness/check_answers.py`: columns matched by name, rows as a set
  (order ignored), numbers equal to 2 decimals, dates by day. Nested `_id` fields are flattened.
- SHA-256 of the normalised rows in the CSV files (for a table in the paper). The comparison,
  not the hash, decides: a number on a rounding edge could change the hash only.
- Ties at `$limit`: for each pipeline with `$sort` then `$limit n`, the pipeline is cut after the
  limit and run with `n + 1`; a tie = rows `n` and `n + 1` have equal sort keys. A result
  difference on a tied query is reported as a tie, not as a failure. No tie at SF 0.1 or SF 1.
- Against DuckDB (`check_answers.py`) at SF 1: the 14 pipelines written for this project, both
  designs, all equal (`<design>_sf1/answer_check.txt`). At SF 0.1 that check belongs to the
  workload step and was not repeated here. The 7 pipelines copied from Espona et al. have no SQL
  answer key.

## 11. Checks of the method itself

### Hidden index = absent index (`hidden_check.py`, `hidden_check.csv`)

- Three passes back to back: true base (no selectable index built), all selectable indexes built
  and hidden, true base again.
- While hidden: `explain` names no selectable index in any winning plan, and the `$indexStats`
  counters of the selectable indexes do not move (rise 0), in both designs.
- Totals (sum of 21 medians): S2 13.43 / 12.55 / 13.00 s; S3 13.79 / 12.81 / 13.54 s. The hidden
  pass is not slower than a true base pass; it is 3 to 5% below the nearer one.
- By the rule of section 4 (from `runs.csv`, `hidden_check:*`) hidden agrees with both true
  passes: hidden - true = -0.88 and -0.45 s against noise 1.04 and 0.74 s (S2); -0.98 and
  -0.73 s against 1.82 and 1.49 s (S3). The file itself stores medians only, no flag.

### Noise check (`noise_check.py`, `noise_passes.csv`, `noise_cpu.csv`)

- Warm pass, 20 base-workload passes back to back, 3-minute rest, 5 more passes.
- S2: 11.93 to 13.29 s per pass (mean 12.39, SD 0.36); after the rest 11.42 to 12.93 s.
- S3: 10.55 to 14.35 s per pass (mean 12.70, SD 1.21); after the rest 10.32 to 10.54 s.
- CPU counters sampled beside it about every 4 s (`noise_cpu.csv`; sampler = PowerShell
  `Get-Counter`, counter names in the docstring of `noise_check.py`): `% Processor Performance`
  100 to 130%, so the CPU boost was active throughout.
- A first S2 attempt started right after a restart of the laptop and showed 23 to 26 s per pass
  falling to 12 to 13 s; all S2 files were measured again on the settled machine and the first
  attempt was discarded (its base-against-build-all verdict was the same: inside the noise).
  Kept as evidence in `s2_sf0_1_discarded/`: its noise passes, CPU samples, power state,
  `configurations.csv` and `config_all.csv`. Not to be used for results.
- Jargon: *CPU boost* (turbo) = the processor running above its nominal clock speed.

### A/A control (`run_configuration.py --label base`, `config_base.csv`)

- S2: saving -0.09 s, noise 0.85 s: inside the noise, as it should be.
- S3: "saving" +2.08 s, noise 1.53 s: a false alarm. q13 (4.12 s then 2.87 s) and q22 (2.11 s
  then 1.66 s) carry it. So the rule in section 4 can report a difference that is not there when
  one long query changes speed between its two blocks.

### Order of the two blocks

- The base block always comes first. The 252 per-query differences of the A/A runs of the measured
  check (`config_aa_r*.csv`, all four sessions) average -0.1% of the query time, with a range of two
  standard errors from -0.8% to +0.6%. An order effect below about 0.8% cannot be ruled out.

### Why the design changed (first design, 1 Dec)

- First design: baseline, then the matrix, then configurations, each a separate pass; the matrix
  measured twice. The base total moved from 11.52 s to 15.53 s inside one session (S2), and a
  noise test sat at 15.8 s: two speed levels about 30% apart, cause not established.
- Those files are replaced by the paired runs; they remain in the Git history (PRs #16 to #20).

## 12. Write cost

- Batch: every order with `o_orderkey % 100 = 0` (share from `config.yaml`) with all its line
  items, read from the DuckDB cache, built with `loader/builders.py`.
- Re-keyed: order key + 1,000,000,000, so no key clashes and the batch is easy to delete.
- S2: `insert_many` into `orders`, then `lineitem`. S3: `insert_many` into `orders-lineitem`.
  Ordered inserts, default write concern (acknowledged, no wait for the journal).
- Timed: the inserts only. The delete (by the offset keys) is outside the clock.
- 1 warm-up + 5 timed inserts for base and for each selectable candidate alone. Not paired:
  a hidden index is still maintained, so hiding cannot give a "without" block for writes.
- `w_i` = median with index i - median with base only. Base is measured again at the end
  (`base_repeat` in `write_cost.csv`) to show the drift.
- Candidates on `customer`: the batch never writes there, so `w = 0` is recorded, not measured.
- Document counts are compared before and after (`write_counts.csv`); the run fails if they differ.
- **Whole sets** (`write_cost_sets.py`, output `results/raw/write_cost/<design>_sf<sf>/`): same
  batch and timing. One round = `none` (base only), each distinct set selected at the 50% budget,
  `all` (build-all), `none_again` (base only once more = A/A control); per configuration: build the
  set, 1 warm-up + 5 timed inserts, drop the set. 3 rounds. Throughput = documents / median insert
  time. Slowdown % = 100 x (median - median of `none` in the same round) / that median. Reported
  over the rounds: mean and SD, and whether the mean slowdown is above the largest |slowdown| of
  `none_again` (plain rule) and still above it with the SD taken off (strict rule).
  Validators are on for every configuration.

## 13. Known threats

- **Single machine**: one laptop (Ryzen 5 7535HS, 24 GB), client and server on the same host.
- **Machine speed level**: countered by paired blocks, not removed; the power-state record did
  not explain it (section 5).
  Times from different runs still differ and must not be compared: the S3 base total is 11.41 s
  in `baseline.csv` and 13.99, 15.53 and 16.99 s as the base blocks of the three configuration
  runs that followed within 20 minutes.
- **Fixed order inside a pair**: base block first, configuration block second; no randomising.
  The A/A control shows the size of what this can produce (S3: 2.08 s on a 14 s workload).
- **Long unstable queries**: q13, q12 and q22 make up 41% (S3) to 51% (S2) of the base total at
  SF 0.1 and most of its noise; no candidate serves q13 or q12. Totals with and without them
  should be reported.
- **Noise rule**: 5 runs per block; one outlier widens the SD, and a speed switch between the
  blocks passes the rule (section 11).
- **Warm cache only**: cold-start cost (first read from disk) is not measured.
- **Small write batch**: at SF 0.1 the batch inserts in under 0.1 s; the base insert time itself
  moved from 0.067 s to 0.109 s within the S2 run, more than most `w_i`.
- **Single build per index**: build time is one observation.
- **SF 1 in this folder is a pilot** (`results/raw/measurement/*_sf1/`): one paired build-all run per
  design, no matrix, no noise check. The full S2 runs at SF 0.3 and SF 1 are in `results/raw/scale/`.
- **Single-index benefits are not additive**: two indexes that serve the same query overlap; the
  planner uses one per collection access. In `additivity.csv` compare `saving_all` with
  `best_single_scaled` (single-index savings rescaled to the base times of the build-all run).
