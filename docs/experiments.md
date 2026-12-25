# Experiments

What was run for O1 to O4, with which rules, and what limits the results. Measurement method:
`docs/measurement.md`. Selection method: `docs/selection.md`. Security method:
`docs/security.md`. Every number below is in a table under `results/tables/` or in the raw file
named next to it. Every table value is recomputed from the raw files by
`analysis/check_tables.py`; numbers quoted from a report file are not covered by that check.

## 1. Runs

| Run | Design, SF | Dates | Raw files |
|---|---|---|---|
| Baseline, benefit matrix, selections, measured check (shares 25, 50, 75; both weight mixes) | S2 and S3, 0.1 | 10 Dec 2026, and 11 Dec 2026 until 07:00 | `results/raw/measurement/`, `results/raw/selection/` |
| Integrity and access control | S2 and S3 | before 11 Dec 2026 | `results/raw/security/` |
| Baseline, matrix, selections, measured check (50% share, even weights) | S2, 0.3 | 11 Dec 2026 | `results/raw/scale/` |
| Same | S2, 1 | 11 and 12 Dec 2026 | `results/raw/scale/` |
| Write cost of whole sets | S2 and S3, 0.1; S2, 1 | 12 Dec 2026 | `results/raw/write_cost/`, `results/raw/scale/write_cost/` |
| Selection time | no database | 12 Dec 2026 | `results/raw/selection_time/` |

- Code and parameters frozen at tag `v1-frozen` before the runs of 11 and 12 Dec; `config.yaml`
  and the timing code did not change after it.
- Files that existed at tag `pre-experiments` were not changed; new runs wrote to new folders:
  `results/raw/scale/` (option `--root`), `results/raw/write_cost/`,
  `results/raw/selection_time/`.

## 2. Method by objective

### O1 (existing SF 0.1 data)

- Sets chosen by naive greedy, greedy and exact (CP-SAT) under the optimistic and the
  harm-aware model, at 25%, 50% and 75% of the size of all candidates, for even and skewed
  weights.
- Each distinct set built and timed in 3 rounds; one round = one A/A control run and one run of
  every set, build-all and the minimize set.
- Per run: paired blocks with hidden indexes, 1 warm-up and 5 timed runs per query, median.
- Tables: `o1_s2_sf0_1.csv`, `o1_s3_sf0_1.csv`, `candidates_*.csv`.

### O2 (write cost of whole sets)

- Tool: `harness/write_cost_sets.py`. Validators on.
- One round: no extra index, each distinct set of the 50% share, build-all, no extra index
  again (A/A control).
- Per configuration: build the set, insert a fixed re-keyed batch 1 + 5 times (deleted after
  each insert, delete not timed), drop the set. 3 rounds.
- Batch: 1% of the orders (`batch_share` in `config.yaml`): 7,557 documents for S2 at SF 0.1,
  1,500 for S3 at SF 0.1, 74,647 for S2 at SF 1.
- Sets: both weight mixes at SF 0.1 (8 sets for S2, 3 for S3); even weights at SF 1 (6 sets,
  chosen at SF 1).
- Reported: documents per second, slowdown in % against no index of the same round, mean and SD
  over the rounds, and whether the slowdown is above the largest A/A difference (also with the
  SD taken off).
- The older per-index write cost (`w_s` in `candidates.csv`) is not used.
- Document counts compared before and after every round: equal in all 9 rounds
  (`write_counts.csv`).
- Table: `o2_write_cost.csv`.

### O3 (scale factor)

- S2 only, SF 0.3 and SF 1, compared with SF 0.1.
- At each SF: new baseline, new benefit matrix, selections for all shares and both weight mixes
  (computed), measured check of the distinct sets of the 50% share with even weights, plus
  build-all and the A/A control. Minimize set measured at SF 0.3, not at SF 1.
- Skewed totals come from the same runs (same sets, other weights on the per-query times).
- 3 complete rounds at each SF: 27 runs at SF 0.3, 24 runs at SF 1.
- Table: `o3_s2_scale.csv`.

### O4 (existing security data)

- Schema validation: 100 invalid and 100 valid documents per design; conformance of the loaded
  data of all six databases. Access control: two roles and no credentials, 25 operations.
- Table: `o4_security.csv`, from `results/raw/security/`.

### Selection time

- Tool: `selectors/selection_time.py`. Parameters: `selection_time` in `config.yaml`.
- Real problems: each model and method at the 50% share with even weights, 30 calls each, for S2
  and S3 at SF 0.1 and S2 at SF 0.3 and SF 1. Median and interquartile range.
- Against the number of candidates:
  - real subsets: random subsets of the 17 real S2 candidates, n = 4, 6, ..., 16, 17; 20 subsets
    per n, 5 calls each; fixed seed. At n = 17 the 20 subsets are the same problem (all 17).
  - synthetic instances: n = 25, 50, 100, 200; each made-up index copies the size and the
    savings of one real S2 index, each changed by up to 20%; 20 instances per n, 5 calls each.
    These are not measurements of any index. Labelled "synthetic" in the table and the figure.
  - per subset or instance the median of its 5 calls is kept; the table gives the median and
    the quartiles of these 20 values (`values` = 20, `calls` = 100).
- The exact selector stops with an error unless CP-SAT reports OPTIMAL, so every stored exact
  call is an optimal solve (by construction, not an observation).
- Tables: `selection_time_measured.csv`, `selection_time_candidates.csv`.

## 3. Rules applied in the tables only

- **real** (in the raw `validation.csv`, unchanged): |mean saving| above the largest |A/A
  saving| of the session.
- **real_strict** (tables only): |mean saving| minus SD above the largest |A/A saving|.
- **retention** = saving(set) / saving(build-all), only where the build-all saving is positive
  and real by the strict rule; otherwise "undefined" with the reason. "Saving minus build-all
  saving (s)" stands next to it in every row.
- **retention_first_rule**: the `retention` column of `validation.csv`, unchanged (build-all
  real by the first rule). `retention_rule` in `config.yaml` says "positive and real"; the
  tables read "real" as the strict rule, the raw files as the first rule. The two columns
  differ only at SF 0.3 with even weights.
- Mean, SD and the A/A band are shown in every row, so a reader can apply another rule.

## 4. Reduced scope and reason

- S3 not measured above SF 0.1; S2 measured at SF 0.3 and SF 1.
- Above SF 0.1 only the 50% share with even weights was built and timed.
- Reason: one run of one set takes 456 s at SF 0.3 and 1,676 s at SF 1; the three rounds at
  SF 1 took 11.2 hours of timing on a laptop that must stay untouched. All shares, both weight
  mixes and both designs at three scale factors did not fit before the deadline. The full plan at
  SF 1 was estimated at about 89 hours: the SF 0.1 time of the 99 configuration runs
  (`wall_time.csv`: 15,145 s for S2, 4,958 s for S3) times the measured growth from SF 0.1 to SF 1
  (18.3 for S2, 8.7 for S3).
- O1 uses the SF 0.1 data measured earlier; O4 uses the security data measured earlier.

## 5. Observations (points for the paper; source table in brackets)

### O1, S2, SF 0.1, even weights (`o1_s2_sf0_1.csv`)

- Largest A/A saving 0.167 s on a base workload of about 16.7 s (A/A runs); build-all saves
  0.950 s (SD 0.036).
- Harm-aware sets save 1.065 to 1.277 s at every share, all real by the strict rule; all are
  above build-all (retention 1.12 to 1.35).
- Optimistic sets save -0.384 to 0.996 s; the naive-greedy set at 25% slows the workload
  (-0.384 s, real by the strict rule).
- Greedy against exact in the model: gap 0.00% to 0.01% (optimistic) and 0.00% to 2.16%
  (harm-aware); naive greedy up to 23.08% below exact.
- Mean |predicted - measured| over the 23 measured configurations: 0.904 s (optimistic),
  0.419 s (harm-aware) (`results/raw/selection/s2_sf0_1/validation_report.txt`).

### O1, S3, SF 0.1, even weights (`o1_s3_sf0_1.csv`)

- Build-all slows the workload: -2.984 s (SD 0.078); minimize set -2.705 s. Retention is
  therefore undefined for S3.
- No selected set has a real saving by the strict rule (range -0.242 to +0.231 s, A/A 0.194 s).
- The selected sets avoid the slowdown of build-all: every set is at least 2.7 s better than
  build-all.

### O2 (`o2_write_cost.csv`)

- S2, SF 0.1: 65,316 documents/s with no extra index; selected sets 54% to 73% slower;
  build-all 158% slower; A/A difference 15.7%.
- S3, SF 0.1: 20,882 documents/s; selected sets 54% to 63% slower; build-all 233% slower;
  A/A difference 5.3%.
- S2, SF 1: 71,223 documents/s; selected sets 139% to 215% slower; build-all 758% slower;
  A/A difference 1.5%.
- Every set and build-all is above the A/A difference, also with the SD taken off.
- S2, SF 0.1: the selected sets lie 19.2 percentage points apart (set09 53.7%, set11 72.9%)
  against an A/A difference of 15.7; without set09, 13.1 points. No ranking of the selected
  sets at SF 0.1.
- set09 at S2 SF 0.1 has an odd first round: 36.8% slower with a reported index size of
  17,723,392 bytes; 62.8% and 61.6% with 32,342,016 bytes in rounds 2 and 3 (section 7). That
  round sets the low end of "54%".

### O3, S2, 50% share, even weights (`o3_s2_scale.csv`)

- Base workload: about 16.7 s (SF 0.1), 35.6 s (SF 0.3), 131.0 s (SF 1) in the A/A runs.
- SF 0.3: largest A/A 0.403 s. Harm-aware sets 1.838 to 3.295 s (exact 3.295 s, SD 0.856);
  optimistic sets 0.900 to 1.199 s. Build-all 5.581 s with SD 8.616 s, not real by the strict
  rule, so retention is undefined at SF 0.3 (see section 6). By the first rule the harm-aware
  sets keep 0.33 to 0.59 of the build-all saving (`retention_first_rule`).
- SF 1: largest A/A 0.366 s. Harm-aware sets 4.774 to 6.329 s (greedy 6.329 s, SD 1.091), all
  real by the strict rule. Optimistic sets -0.533 to +0.706 s, none real by the strict rule.
  Build-all 1.510 s (SD 0.483).
- At SF 1 the harm-aware sets save 3.3 to 4.8 s more than build-all with half of its memory.
- Mean |predicted - measured| over all measured configurations (8 at SF 0.3, 7 at SF 1, each
  model predicting every set): 2.009 s (optimistic) and 0.975 s (harm-aware) at SF 0.3; 9.748 s
  and 2.498 s at SF 1 (`validation_report.txt` of each scale factor).
- The same for each model's own three sets (`predicted_minus_measured_s`): 3.449 s and 0.552 s
  at SF 0.3; 13.588 s and 3.386 s at SF 1.
- Exact below greedy in the measurement at SF 1 (harm-aware: 4.774 s against 6.329 s) although
  exact is best in the model; the exact set has the largest SD (4.168 s, see section 6).

### Selection time (`selection_time_measured.csv`, `selection_time_candidates.csv`)

- Real problems (17 or 18 candidates), median: naive greedy 0.27 to 0.74 ms, greedy 1.7 to
  5.1 ms, exact 7.1 to 28.8 ms.
- Synthetic, 200 candidates, median: naive greedy 5.3 and 7.1 ms, greedy 116 and 117 ms, exact
  52 and 78 ms (optimistic and harm-aware).
- On the synthetic instances the exact selector is faster than greedy from 100 candidates;
  greedy evaluates the whole set again for every candidate in every step (`selection.py`).

### O4 (`o4_security.csv`)

- Invalid documents rejected: 100 of 100 for S2 and for S3; valid documents accepted: 100 of
  100 for each.
- Access control: 25 of 25 operations as expected (13 completed, 12 denied with code 13).
- Loaded documents that pass the validator: 100% in all six databases.

## 6. Events during the runs (hand-written records)

- `results/raw/scale/events.txt` (SF 0.3):
  - charger out for 9 s; the one run in progress was stopped before it wrote a file and was
    repeated.
  - two slow runs in round 2, cause not known; kept as measured. The build-all run of that
    round gives the SD of 8.616 s.
- `results/raw/scale/events_s2_sf1.txt` (SF 1):
  - laptop in use for other work during the first part of round 1; noise of the
    even-weight total up to 20.4 s in round 1, at most 2.0 s in rounds 2 and 3.
  - run stopped at the operator's request, laptop shut down, MongoDB restarted, run resumed; round
    1 was measured in two sittings.
  - effect: set12 (harm-aware, exact) saves -0.03 s in round 1 and 7.36 s and 6.99 s in rounds
    2 and 3.
- No run was removed or repeated because of its value.
- Two corrections to `events.txt` (the record itself is not edited):
  - "other rounds 0.78 and 0.43 s" are the savings of the build-all runs of rounds 1 and 3;
    their noise is 1.27 s and 1.26 s (`configurations.csv`).
  - the slow stretch began at 16:37 (start of set13_r2), not "about 16:40".

## 7. Threats to validity

- **Single laptop**: client and server on one machine (Ryzen 5 7535HS, 24 GB); no second
  machine, no server hardware.
- **Two speed levels**: the machine changes speed between runs; countered by paired blocks and
  the A/A control, not removed.
- **Warm cache only**: cold-start cost not measured.
- **Authorization off during timing**: access control was tested separately (O4), not during
  the timed runs.
- **S3 only at SF 0.1**: no statement about S3 at larger scale.
- **Even weights only above SF 0.1**: the sets at SF 0.3 and SF 1 were chosen with even
  weights; skewed totals are for the same sets.
- **Synthetic instances for large n**: resampled from 17 real candidates, so they repeat the
  structure of the real problem; selection times for n above 17 are not from real workloads.
- **Disturbed rounds**: round 2 at SF 0.3 and round 1 at SF 1 (section 6); 3 rounds give a
  wide SD when one round is disturbed.
- **Sets depend on the matrix run**: a new benefit matrix gives slightly different savings, so
  the chosen sets differ between scale factors and between matrix runs.
- **Small write batch at SF 0.1**: the two no-index measurements of a round differ by up to
  15.7% for S2.
- **Index size on disk differs between builds** of the same indexes, in round 1 of the
  write-cost run for S2 at SF 0.1: set09 17,723,392 bytes against 32,342,016 in every other
  build; build-all 65,343,488 against 67,153,920. `o2_write_cost.csv` gives `size_bytes`
  (round 1) with `size_bytes_min` and `size_bytes_max`. Cause not known.
- **Tools can rewrite their own summary files**: the frozen tools write `validation.csv`,
  `validation_report.txt` and `write_summary.csv` again on every run (section 9).

## 8. Tables and figures

| File | Content |
|---|---|
| `results/tables/setup.csv` | environment, parameters, data sizes, workload sizes |
| `results/tables/candidates_s2_sf0_1.csv`, `candidates_s3_sf0_1.csv` | candidate indexes: size, build time, stand-alone saving |
| `results/tables/o1_s2_sf0_1.csv`, `o1_s3_sf0_1.csv` | O1 |
| `results/tables/o2_write_cost.csv` | O2 |
| `results/tables/o3_s2_scale.csv` | O3 |
| `results/tables/o4_security.csv` | O4 |
| `results/tables/visible_overhead_s2_sf0_1.csv` | visible-index overhead of q13 and q22 (from `results/raw/selection/s2_sf0_1/visible_overhead.csv`) |
| `results/tables/selection_time_measured.csv`, `selection_time_candidates.csv` | selection time |
| `figures/saving_vs_budget_s2`, `_s3` | measured saving by budget, per method and model |
| `figures/saving_vs_memory_s2`, `_s3` | measured saving by memory used, build-all marked |
| `figures/predicted_vs_measured_s2`, `_s3` | predicted against measured saving, both models |
| `figures/insert_throughput` | insert throughput per configuration |
| `figures/scale_factor_s2` | workload time and saving by scale factor |
| `figures/selection_time` | selection time by number of candidates (log axes) |
| `figures/visible_overhead_s2` | slowdown of q13 and q22 by number of visible `orders` indexes |

- Figures as PNG and PDF. Methods differ in colour, marker and line style; bars carry hatches.
- The three O1 figures show even weights only; skewed weights are in the O1 tables.
- Index sizes in the figures are in MiB (2^20 bytes); the tables give bytes.
- Scatter figures use open markers of falling size: methods that chose the same set show as
  nested shapes.
- `figures/scale_factor_s2`: y-axis limited to the range of the selected sets. Left panel: baseline
  runs (sum of `median_s` in each `baseline.csv` under `results/raw/`, filled circles with line)
  and measured-check sessions (`o3_s2_scale.csv`, open circles). Build-all is a star with its SD bar;
  where mean plus or minus SD lies outside the y-axis (SF 0.3), each round is drawn as its own open
  star (`saving_even_s` / `base_even_s` of `all_r1` to `all_r3` in `configurations.csv`), and a
  round above the axis is marked by an arrow at the top edge with its value.

## 9. Commands

```
python analysis/build_tables.py     # raw files -> results/tables/
python analysis/check_tables.py     # recompute every table value from the raw files
python analysis/build_figures.py    # results/tables/ -> figures/
python analysis/report_numbers.py   # report numbers that are in no table
```

- The runs were made with these commands (they need the databases):
  `python harness/run_scale.py --design s2 --sf 0.3 --root results/raw/scale` (and `--sf 1`),
  `python harness/write_cost_sets.py --design s2 --sf 0.1` (and `s3`; `--sf 1 --root
  results/raw/scale --weights even`), `python selectors/selection_time.py`.
- Do not run them again on this repository as they are:
  - `run_scale.py`, `validate.py` and `write_cost_sets.py` skip stored runs but write their
    summary files again, and with other options (`--rounds`, `--shares`, `--weights`) they
    would change or extend committed files. `selection_time.py` refuses an existing folder.
  - for a new run give a new folder: `--root <new folder>` (`--out` for `selection_time.py`).
  - these tools are frozen at `v1-frozen`; they do not refuse to write into an existing
    folder.
