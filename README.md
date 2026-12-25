# seg2102-index-selection

Code, frozen workload, raw result files, tables and figures for a study of memory-budgeted index
selection for MongoDB aggregation pipelines. It compares naive greedy, greedy and exact selection
(OR-Tools CP-SAT) on measured costs. Data: TPC-H in two document designs (S2 linked, S3 embedded
line items) at scale factors 0.1, 0.3 and 1.

Paper: "Memory-Budgeted Index Selection for MongoDB Aggregation Workloads: Greedy versus Exact
Selection with Measured Costs".

Base paper: L. de Espona Pernas et al., "Automatic Indexing for MongoDB," ADBIS 2023,
doi 10.1007/978-3-031-42941-5_46. Its index generator `mongodb-auto-index` produces the candidate
indexes.

## Two levels of reproduction

| Level | Needs | What it does | Time |
|---|---|---|---|
| A | no database | Re-check and rebuild tables, figures and selections from the committed raw files | minutes |
| B | MongoDB | Load TPC-H and measure again | hours; timings differ by machine |

## Execution evidence

Screenshots of real runs on the study machine ([docs/setup.md](docs/setup.md)): 01 to 11 on
19 Dec 2026 at commit `df78d5e`, 12 to 16 on 26 Dec 2026 at commit `b447e5b`. They are in
[docs/evidence/](docs/evidence/).

| Objective of the report | Evidence |
|---|---|
| O1 index selection quality | 08 to 11 (live), 04, 05 and 12 (stored) |
| O2 write cost | 14a (live), 14b (stored) |
| O3 scalability | 13a (SF 1), 13b (SF 0.3) and 12, all stored; SF 1 takes 11.2 hours and was not run again |
| O4 integrity and access control | 15a, 15b (live) |
| Tables and graphs | 01, 02, 16 and [the figures below](#the-main-graphs) |

- Each PNG is a capture of the window that ran the commands. 07a and 16 have no text output.
- The first line in the window gives the date, time, commit and the Python, Node and MongoDB
  versions. Each command ends with a line `[exit code N, seconds, finished time]`, or `[done time]`
  for a PowerShell command. In long windows the first lines have scrolled off the picture; the text
  file has them. 14a is cut off below the last visible command, where the window left the screen.
- The full output of each window is in the `.txt` file with the same name.

### Part 1: the numbers in the report, reproduced from the stored raw files

These commands read the committed raw result files of the paper's runs. The last column names the
part of the report that uses the values. Two differences to know:

- `validate.py` prints "real" by its first rule (mean above the A/A band). The report marks results
  by the stricter rule (12), which also takes off the SD ([docs/experiments.md](docs/experiments.md),
  section 3).
- The selection times in 04a and 04b are single calls. The report uses the 30 repeated calls in
  `results/raw/selection_time/`.

| Screenshot | Command | Result shown | In the report |
|---|---|---|---|
| [01](docs/evidence/01_check_tables.png) | `python analysis/check_tables.py` | `all 4488 values agree with the raw files` | The 11 tables in `results/tables/` |
| [02](docs/evidence/02_build_tables_figures.png) | `build_tables.py`, `build_figures.py`, `git status --short` | 11 tables and 10 figures rebuilt; no file changed | All result tables and figures |
| [03](docs/evidence/03_pytest_ruff.png) | `python -m pytest -q`, `ruff check`, `ruff format --check` | `57 passed`, `All checks passed!` | |
| [04a](docs/evidence/04a_run_selection_s2.png), [04b](docs/evidence/04b_run_selection_s3.png) | `python selectors/run_selection.py --design s2/s3 --sf 0.1` | CP-SAT `OPTIMAL in 44 of 44`; exact equals the best of all 131,072 (S2) and 262,144 (S3) subsets in 44 of 44 cases | Selection method; selection time |
| [05a](docs/evidence/05a_validate_s2_no_run_top.png) ([end](docs/evidence/05a_validate_s2_no_run.png)) | `python selectors/validate.py --design s2 --sf 0.1 --no-run` | Build-all saving 0.949788 s; best selected set 1.277483 s; largest A/A 0.167180 s; 72 runs | Table "Measured Saving of the Selected Sets, S2 (Linked), SF 0.1" |
| [05b](docs/evidence/05b_validate_s3_no_run_top.png) ([end](docs/evidence/05b_validate_s3_no_run.png)) | `python selectors/validate.py --design s3 --sf 0.1 --no-run` | Build-all saving -2.984134 s; best selected set 0.231077 s; 27 runs | Table "Measured Saving of the Selected Sets, S3 (Embedded), SF 0.1" |
| [06a](docs/evidence/06a_generator_table2.png), [06b](docs/evidence/06b_generator_candidates_compare.png), [06c](docs/evidence/06c_generator_git_line_endings.png) | `node generator/reproduce_table2.js`, `candidates.js`, `compare_fixed.js` | `All sets match Table 2.`; 19 candidates per design (17 selectable in S2, 18 in S3); `SAME` for each of the 4 sets | Candidate indexes; reproduction of the base paper |
| [12](docs/evidence/12_report_numbers.png) | `python analysis/report_numbers.py` | `all values equal the report` | Table XIII, rank correlations, savings without q1v2, exact against greedy per round |
| [13a](docs/evidence/13a_scale_sf1_stored.png) | `python selectors/validate.py --design s2 --sf 1 --root results/raw/scale --shares 50 --weights even --no-minimize --no-run` | SF 1: harm-aware sets 4.774 to 6.329 s, build-all 1.510 s; 24 runs, 11.2 hours | Table XV, SF 1 |
| [13b](docs/evidence/13b_scale_sf0_3_stored.png) | the same with `--sf 0.3` and without `--no-minimize` | SF 0.3: harm-aware sets 1.838 to 3.295 s | Table XV, SF 0.3 |
| [14b](docs/evidence/14b_write_cost_stored.png) | `Import-Csv results/tables/o2_write_cost.csv` | Insert slowdown of every set, S2 and S3 | Table XIV |

### Part 2: a new live run on MongoDB, 19 Dec 2026 (O1)

MongoDB 9.0.8 with the loaded TPC-H databases, S2 at SF 0.1. Everything was written to a new folder
outside the repository and then copied to
[docs/evidence/live_run_2026-12-19/](docs/evidence/live_run_2026-12-19/). The committed results
were not changed.

| Screenshot | Command | Result shown |
|---|---|---|
| [07a](docs/evidence/07a_mongod_window.png), [07b](docs/evidence/07b_mongosh_databases_counts.png) | `mongod --config ...`, `mongosh` | mongod running; 6 TPC-H databases; customer 15,000, orders 150,000, lineitem 600,572; on the charger, Performance mode |
| [08](docs/evidence/08_measure_baseline_s2.png) | `python harness/measure.py --design s2 --sf 0.1 --root ..\rerun_1218` | 21 queries `ok`; sum of medians 13.401 s |
| [09](docs/evidence/09_check_answers_s2.png) | `python harness/check_answers.py --sf 0.1 --dir workloads/extended/s2` | 14 pipelines, MongoDB answers equal DuckDB answers (`ok`) |
| [10a](docs/evidence/10a_benefit_matrix_s2.png) | `python harness/benefit_matrix.py --design s2 --sf 0.1 --root ..\rerun_1218` | Each candidate built and measured; 341 s |
| [10b](docs/evidence/10b_run_selection_rerun_s2.png) | `python selectors/run_selection.py --design s2 --sf 0.1 --root ..\rerun_1218` | CP-SAT `OPTIMAL in 44 of 44`; enumeration equal in 44 of 44 |
| [11a](docs/evidence/11a_validate_short_rerun_s2.png), [11b](docs/evidence/11b_validation_report_part1.png), [11c](docs/evidence/11c_validation_report_part2.png), [11d](docs/evidence/11d_power_state_rerun_files.png) | `python selectors/validate.py --design s2 --sf 0.1 --root ..\rerun_1218 --shares 50 --weights even --rounds 1 --no-minimize` | 7 runs, 159 s per run, `result check failed in: none`, all power states valid |

How the live run compares with the paper's runs:

- Times differ, as expected on a new session. This run also used the laptop's Performance mode; the
  paper's runs used Turbo mode. Example: baseline sum of medians 13.401 s; 159 s per
  configuration run against 210 s in the paper's runs.
- New measurements also give a new benefit matrix, so the set labels differ.
- One round only, so it has no SD and does not replace the paper's three rounds.
- The pattern is the same. All queries, even weights, 50% budget:
  - the harm-aware sets saved 0.849 s (greedy) and 0.756 s (exact)
  - build-all saved 0.580 s with all 17 candidates
  - the largest A/A difference was 0.100 s
- In the paper's runs: 1.082 and 1.277 s against 0.950 s for build-all.
- The sizes of all 17 candidate indexes are the same as in the paper's runs.

### Part 3: new live runs on MongoDB, 26 Dec 2026 (O2 and O4)

The databases were the ones of the paper's runs, on the charger in Turbo mode. No committed result
file changed. The raw files of 14a are in
[docs/evidence/live_run_2026-12-26/](docs/evidence/live_run_2026-12-26/).

| Screenshot | Command | Result shown | In the report |
|---|---|---|---|
| [14a](docs/evidence/14a_write_cost_live_s2.png) ([summary](docs/evidence/14a_write_cost_live_s2_end.png), printed again in a second window) | `python harness/write_cost_sets.py --design s2 --sf 0.1 --weights even --root ..\rerun_1226`, after copying `deployed_sets.csv` into that folder | Three rounds of inserts for the 50% sets, build-all and the control; 186 s | New times for Table XIV, see below |
| [15a](docs/evidence/15a_integrity_live.png) | `python security/integrity_check.py --design s2` and `s3` | 100 of 100 invalid documents rejected and 100 of 100 valid documents accepted per design | Table XVI, same counts |
| [15b](docs/evidence/15b_access_control_live.png) | `python security/access_check.py`, with mongod started with `--auth` in another window (not shown) | 25 of 25 operations as expected: 13 completed, 12 denied with code 13 | Table XVI, same counts |

How the insert run compares with the paper's run (S2, SF 0.1):

- Same pattern in the means: every selected set is slower than no extra index, and build-all is the
  slowest. In round 3, set15 was slower than build-all, and set15 does not pass the strict rule here.
- The values differ. Selected sets 64% to 87% slower here, 54% to 71% in the paper; build-all 129%
  here, 158% in the paper.
- This run was noisier: the control differed by up to 26.6% (15.7% in the paper), because the first
  timing of round 1 was slow and the laptop was in use. It does not replace the paper's run.

### The main graphs

[16](docs/evidence/16_figures_window.png) shows these files opened after `build_figures.py`.

| Measured saving by memory used (S2, SF 0.1) | Insert throughput (O2) |
|---|---|
| ![Measured saving by memory used](figures/saving_vs_memory_s2.png) | ![Insert throughput](figures/insert_throughput.png) |

| Scale factors 0.1, 0.3 and 1 (O3) | Selection time by number of candidates (O3) |
|---|---|
| ![Scale factors](figures/scale_factor_s2.png) | ![Selection time](figures/selection_time.png) |

## Prerequisites

| Item | Version |
|---|---|
| OS | Windows 11 |
| MongoDB Community Server | 9.0.8 (level B) |
| mongosh | 2.14.1 (level B, stopping mongod) |
| Node.js | 24.19.0 |
| Python | 3.12.16 |
| Git | any recent version |

- Level A: Python and Git. Node only for the generator step.
- Level B: everything above.
- All versions, packages and the machine: [docs/setup.md](docs/setup.md).
- The timing tools run on Windows only (they call `powercfg` and the Windows API).
- The other level A tools do not need Windows.
- Byte-equal rebuilds were only tested on Windows with Git `core.autocrlf=true`.

## Setup

All commands are for Windows PowerShell, run from the repository root with the Python
environment active.

1. Clone.

   ```
   git clone https://github.com/ChewEzekiel/seg2102-index-selection.git
   cd seg2102-index-selection
   ```

2. Python environment (about 30 packages from PyPI).

   ```
   conda create -n seg2102 python=3.12
   conda activate seg2102
   python -m pip install -r requirements.txt
   ```

   Alternative without conda:

   ```
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

   - Use `python -m pip`, not `pip`: `requirements.txt` pins pip itself, and plain `pip` stops
     with `ERROR: To modify pip, please run ...` and installs nothing.
   - If PowerShell refuses to run `Activate.ps1`, skip it and write `.venv\Scripts\python.exe`
     in place of `python`.
   - About 70 s.

3. Node packages for the generator (installs `mongodb-auto-index` 1.1.0 from `package-lock.json`).

   ```
   cd generator
   npm ci
   cd ..
   ```

4. Level B only: start mongod. Example `mongod.conf`:

   ```yaml
   storage:
     dbPath: D:\mongo\data
     wiredTiger:
       engineConfig:
         cacheSizeGB: 4
   systemLog:
     destination: file
     path: D:\mongo\log\mongod.log
     logAppend: true
   net:
     bindIp: 127.0.0.1
     port: 27017
   ```

   Start it in its own terminal (standalone, no authorization):

   ```
   mongod --config D:\mongo\mongod.conf
   ```

## Level A: without a database

1. Check every table value against the raw files (about 1 s).

   ```
   python analysis/check_tables.py
   ```

   Last line: `all 4488 values agree with the raw files`.

   Numbers of the report that are in none of these tables (Table XIII, rank correlations, savings
   without q1v2):

   ```
   python analysis/report_numbers.py
   ```

   Last line: `all values equal the report`.

2. Rebuild tables (2 s) and figures (7 s), then check that nothing changed.

   ```
   python analysis/build_tables.py
   python analysis/build_figures.py
   git status --short
   ```

   Expected: no output. 11 tables, 10 figures as PNG and PDF, same bytes as committed.

3. Variant that writes outside the repository.

   ```
   python analysis/build_tables.py --out ..\out\tables
   python analysis/check_tables.py --tables ..\out\tables
   python analysis/build_figures.py --tables ..\out\tables --out ..\out\figures
   ```

4. Selections from the measured files (S2 18 s, S3 28 s).

   ```
   python selectors/run_selection.py --design s2 --sf 0.1
   python selectors/run_selection.py --design s3 --sf 0.1
   ```

   - Expected output lines: CP-SAT status OPTIMAL in 44 of 44; enumeration check equal in 44 of 44.
   - Expected `git status`: `selections.csv`, `enumeration_check.csv` and `report.txt` of that
     folder modified, in the time columns only (`select_ms`, `solver_ms`, `enumeration_s`, the time
     lines of `report.txt`). `deployed_sets.csv` unchanged.
   - Restore the committed files:

   ```
   git checkout -- results/raw/selection
   ```

5. Summary of the measured check from the stored runs. `git status` shows no change.

   ```
   python selectors/validate.py --design s2 --sf 0.1 --no-run
   python selectors/validate.py --design s3 --sf 0.1 --no-run
   ```

6. Candidate indexes from the generator (needs Setup step 3).

   ```
   node generator/reproduce_table2.js
   node generator/candidates.js
   node generator/compare_fixed.js
   ```

   - `reproduce_table2.js` ends with `All sets match Table 2.`
   - `candidates.js` prints `s2: 19 indexes, 2 base, 17 selectable, 15 with minimize=true` and
     `s3: 19 indexes, 1 base, 18 selectable, 15 with minimize=true`.
   - `compare_fixed.js` prints `SAME` for each of the 4 sets, between lines of the generator.
   - With `core.autocrlf=true`, `git status` lists the 12 rewritten files under
     `results/raw/a5_generator` and `results/raw/b2_workload` as modified. `git diff` shows no
     difference (line endings only).

7. Tests and lint. No database needed.

   ```
   python -m pytest -q
   python -m ruff check .
   python -m ruff format --check .
   ```

   Expected: `57 passed`.

8. Not part of the quick level A: selection time. No database, about 20 minutes. It refuses an
   existing folder.

   ```
   python selectors/selection_time.py --out ..\out\selection_time
   ```

## Level B: with a database

Before you start, read [Warnings](#warnings). The steps below are for S2 at SF 0.1. For S3 repeat
with `--design s3`. For other scale factors use `--sf 0.3` or `--sf 1`. Measuring commands write
to a new folder next to the repository (`--root ..\rerun`), so committed files stay untouched.
Times are from the study machine.

1. Load (S2 19 s, S3 15 s at SF 0.1; 60 s and 50 s at SF 0.3; 269 s and 221 s at SF 1).

   ```
   python loader/load_tpch.py --sf 0.1 --design s2
   ```

   - Drops the target database first.
   - The first run per scale factor generates the data with DuckDB `dbgen` into `..\tpch-data\`.
     This downloads DuckDB's `tpch` extension once.
   - Expected: a line `<db>: loaded in <n> s`, then three lines ending `OK`. Counts at SF 0.1:
     customer 15,000, orders 150,000, lineitem 600,572.

2. Baseline (75 s). Also creates the base (join-key) indexes.

   ```
   python harness/measure.py --design s2 --sf 0.1 --root ..\rerun
   ```

3. Answer check against DuckDB. Read-only. Run it after step 2, because the join-key indexes
   exist then.

   ```
   python harness/check_answers.py --sf 0.1 --dir workloads/extended/s2
   python harness/check_answers.py --sf 0.1 --dir workloads/extended/s3 --sql-dir workloads/extended/s2
   ```

   Expected: one line per pipeline, `<file>  <n> rows  ok`. Exit code 1 if any line says `DIFF`.
   The S3 command needs the S3 database from step 1 and its baseline.

4. Validators. Writes the rows of this database in `results/raw/security/conformance.csv`
   (no `--root`).

   ```
   python security/apply_validators.py --design s2 --sf 0.1
   ```

5. Benefit matrix (317 s).

   ```
   python harness/benefit_matrix.py --design s2 --sf 0.1 --root ..\rerun
   ```

6. Selection (18 s). No database connection.

   ```
   python selectors/run_selection.py --design s2 --sf 0.1 --root ..\rerun
   ```

7. Measured check. S2: 72 runs of about 210 s each (about 4.2 hours). S3: 27 runs of about 184 s
   (about 1.4 hours).

   ```
   python selectors/validate.py --design s2 --sf 0.1 --root ..\rerun
   ```

   - Short variant: one round of the sets chosen at the 50% budget with even weights, build-all
     and the A/A control (7 runs with the committed S2 selections, about 25 minutes).

   ```
   python selectors/validate.py --design s2 --sf 0.1 --root ..\rerun --shares 50 --weights even --rounds 1 --no-minimize
   ```

   - Output in `..\rerun\selection\s2_sf0_1\`: `validation.csv`, `validation_report.txt`.

8. Write cost of whole sets (S2 at SF 0.1: 231 s; S2 at SF 1 with `--weights even`: 2,377 s,
   about 40 minutes). Needs the DuckDB file from step 1 and the selection from step 6.

   ```
   python harness/write_cost_sets.py --design s2 --sf 0.1 --root ..\rerun
   ```

9. Integrity test (after step 4). Writes into `results/raw/security/`.

   ```
   python security/integrity_check.py --design s2
   ```

10. Access-control test (from `docs/security.md`, section 3). Needs `tpch_s2_sf0_1` and
    `tpch_s3_sf0_1` loaded (both designs, step 1). `tpch_s2_sf0_3` is the target of one
    forbidden read. Writes into `results/raw/security/`.

    ```
    mongosh --quiet --eval "db.getSiblingDB('admin').shutdownServer()"
    mongod --config D:\mongo\mongod.conf --auth
    python security/access_check.py
    python security/access_check.py --shutdown
    mongod --config D:\mongo\mongod.conf
    python security/access_check.py --plain-check
    ```

    Run each `mongod` line in its own terminal. Expected: every operation `as_expected = yes`
    (25 operations: 13 completed, 12 denied with code 13).

11. Larger scale factors in one command (load first with
    `python loader/load_tpch.py --sf 0.3 --design s2`).
    Baseline 222 s, matrix 923 s, 27 runs of about 456 s at SF 0.3. Baseline 788 s, matrix
    3,146 s, 24 runs of about 1,676 s at SF 1 (about 11 hours of timing).

    ```
    python harness/run_scale.py --design s2 --sf 0.3 --root ..\rerun
    ```

12. Selection time. No database. Reads the committed measurement files.

    ```
    python selectors/selection_time.py --out ..\rerun\selection_time
    ```

13. Tables and figures. `analysis/build_tables.py` reads `results/raw` only, so it rebuilds the
    committed tables. Results of a re-run are read in these files:
    - `..\rerun\selection\s2_sf0_1\validation_report.txt`
    - `..\rerun\selection\s2_sf0_1\report.txt`
    - `..\rerun\write_cost\s2_sf0_1\write_summary.csv`

### What should match and what will differ

| Should match | Will differ |
|---|---|
| Document counts | Every time in seconds, build times |
| Candidate indexes: 19 per design, 17 selectable in S2, 18 in S3 | The benefit matrix |
| Every result check `ok`, and the answer check | Wall times, `power_state.csv` |
| CP-SAT `OPTIMAL`, enumeration check equal | Index sizes on disk (can differ between builds) |
| Integrity: 100 of 100 rejected, 100 of 100 accepted | The chosen sets and their labels (`set01`, ...) |
| Access control: 25 of 25 | |

### Another port or host

- Every tool that connects has `--uri` (default `mongodb://localhost:27017`).
- `selectors/validate.py` and `harness/run_scale.py` start other tools without passing `--uri` on.
  `run_scale.py` accepts `--uri` but uses it only for its own warm pass.
- On another port, do their steps by hand, in this order: `measure.py`, `benefit_matrix.py`,
  `run_selection.py`, one `run_configuration.py` call per label, then `validate.py --no-run`.
- Labels to run for `--shares 50 --weights even`: every row of `deployed_sets.csv` whose
  `stands_for` cell contains `/even/50/`, plus the row `all`.
- `--root` may be relative; the tools resolve it against the current folder.
- The `indexes` column of `deployed_sets.csv` holds index names separated by `;` with no spaces.
  `run_configuration.py --indexes` takes them as separate arguments.

```
python harness/measure.py --design s2 --sf 0.1 --root ..\rerun --uri mongodb://localhost:27018
python harness/benefit_matrix.py --design s2 --sf 0.1 --root ..\rerun --uri mongodb://localhost:27018
python selectors/run_selection.py --design s2 --sf 0.1 --root ..\rerun
```

A/A control (no index names):

```
python harness/run_configuration.py --design s2 --sf 0.1 --label aa_r1 --root ..\rerun --out ..\rerun\selection\s2_sf0_1 --uri mongodb://localhost:27018 --indexes
```

One set (label `<set>_r1`, for example `set03_r1`; `all_r1` takes the names of the `all` row):

```
$names = "<paste the indexes cell of the row>" -split ";"
python harness/run_configuration.py --design s2 --sf 0.1 --label set03_r1 --root ..\rerun --out ..\rerun\selection\s2_sf0_1 --uri mongodb://localhost:27018 --indexes $names
```

Then the summary:

```
python selectors/validate.py --design s2 --sf 0.1 --root ..\rerun --shares 50 --weights even --rounds 1 --no-minimize --no-run
```

## Warnings

- `loader/load_tpch.py` drops its target database before loading.
- Run without a redirect, these tools rewrite committed files:

| Tool | Writes into | Redirect option |
|---|---|---|
| `harness/measure.py`, `benefit_matrix.py`, `run_configuration.py` | `results/raw/measurement/<design>_sf<tag>/` | `--root` |
| `selectors/run_selection.py`, `validate.py` | `results/raw/selection/<design>_sf<tag>/` | `--root` |
| `harness/write_cost_sets.py` | `results/raw/write_cost/<design>_sf<tag>/` | `--root` |
| `harness/run_scale.py` | `ROOT/measurement`, `ROOT/selection` | `--root` (required) |
| `selectors/selection_time.py` | `results/raw/selection_time/` | `--out` (it refuses an existing folder, so without `--out` it stops and rewrites nothing) |
| `harness/hidden_check.py`, `noise_check.py`, `additivity.py`, `write_cost.py` | `results/raw/measurement/<design>_sf<tag>/` | none (fixed folder) |
| `selectors/visible_overhead.py` | `results/raw/selection/<design>_sf<tag>/` | none (fixed folder) |
| `security/apply_validators.py`, `integrity_check.py`, `access_check.py` | `results/raw/security/` | none (fixed folder) |
| `generator/reproduce_table2.js` | `results/raw/a5_generator/` | none |
| `generator/candidates.js` | `results/raw/b2_workload/` | none |

- `validate.py`, `run_scale.py` and `write_cost_sets.py` skip stored runs but write their summary
  files again.
- Other options (`--rounds`, `--shares`, `--weights`) change or extend the files in that folder
  (`docs/experiments.md`, section 9).
- `validate.py` and `run_scale.py` always measure on `mongodb://localhost:27017`
  (see "Another port or host").
- Timing: laptop on the charger, one power mode for the whole session, nothing else running.
  A run whose power state changes stops as invalid (`power_state.csv`).
- Do not run two tools against the same database at once. Each tool resets the indexes to the
  base configuration when it starts.
- `security/access_check.py` creates users and roles in `admin` and needs mongod started with
  `--auth`. Test passwords are generated into `security/users.local.yaml` (git-ignored).

## Repository map

| Path | Content |
|---|---|
| `analysis/` | Table, figure and consistency-check scripts |
| `config.yaml` | Measurement and experiment parameters |
| `docs/` | Method notes |
| `docs/evidence/` | Execution screenshots, their full output, and the raw files of the live runs of 19 and 26 Dec 2026 |
| `figures/` | The 10 figures, PNG and PDF |
| `generator/` | Node scripts around the `mongodb-auto-index` candidate generator |
| `harness/` | Measurement tools and their tests |
| `loader/` | TPC-H to MongoDB loader for S2 and S3, with tests |
| `results/raw/` | All raw result files (map below) |
| `results/tables/` | The 11 derived CSV tables |
| `security/` | Validators, integrity test, access-control test, schemas |
| `selectors/` | Saving model, selectors, selection and validation tools |
| `workloads/` | Aggregation pipelines (4 sub-folders below) |
| `requirements.txt` | Pinned Python packages |
| `LICENSE` | MIT licence of this repository |
| `THIRD_PARTY_NOTICES.md` | Licences of copied and installed third-party parts |

`workloads/` sub-folders:

| Folder | Content |
|---|---|
| `espona/` | Pipelines of Espona et al., unchanged |
| `espona_fixed/` | Same, with real date literals in 6 files |
| `extended/` | 14 new pipelines with DuckDB SQL answer keys (S2 SQL used for both designs) |
| `frozen/` | The 21 pipelines per design used for measurement, and `weights_<design>.csv` |

### results/raw

| Folder | Content | Written by |
|---|---|---|
| `a5_generator/` | Generator output for the four pipeline sets of Espona et al., `minimize` false and true: the reproduction of Table 2 of the base paper | `generator/reproduce_table2.js` |
| `b1_loader/` | Load checks: document counts per scale factor, database sizes, first runs of the pipelines of Espona et al. | `loader/load_tpch.py` (output copied by hand), `harness/run_pipelines.py` |
| `b2_workload/` | Frozen workload: candidate indexes, pipeline runs, first-filter shares behind the weights | `generator/candidates.js`, `harness/run_pipelines.py`, `harness/first_filter_share.py` |
| `measurement/` | Per design and SF: baseline, benefit matrix, candidates with size and build time, method checks | `harness/measure.py`, `benefit_matrix.py`, `run_configuration.py`, `write_cost.py`, `additivity.py`, `hidden_check.py`, `noise_check.py` |
| `measurement/s2_sf0_1_discarded/` | First attempt, kept as evidence, not used | |
| `measurement/s2_sf1/`, `s3_sf1/` | SF 1 pilot (one build-all run each) | `harness/run_configuration.py` |
| `selection/` | Computed selections, measured check of the chosen sets, visible-index overhead (S2 only) | `selectors/run_selection.py`, `validate.py`, `visible_overhead.py` |
| `selection_time/` | Time to select, real and synthetic instances | `selectors/selection_time.py` |
| `scale/measurement/` | Baseline and benefit matrix at SF 0.3 and SF 1 (S2) | `harness/run_scale.py` with `--root results/raw/scale` |
| `scale/selection/` | Selections and measured check at SF 0.3 and SF 1 (S2) | `harness/run_scale.py` |
| `scale/write_cost/` | Write cost of sets at SF 1 (S2) | `harness/write_cost_sets.py` |
| `scale/events*.txt` | Two notes on events during the runs, not tool output. The wording was made neutral on 12 Dec 2026 (commit `1c21091`); times, values and decisions are unchanged | by hand |
| `security/` | Validator conformance, integrity test, access-control test | `security/*.py` |
| `write_cost/` | Write cost of whole sets at SF 0.1 | `harness/write_cost_sets.py` |

- `a5_generator`, `b1_loader` and `b2_workload` keep their names because frozen code reads
  `results/raw/b2_workload`.
- `results/raw/scale/*.log` captures are git-ignored and not in the repository.

## Reproduction check

Followed from a fresh clone of this repository on 12 Dec 2026, on the machine of
[docs/setup.md](docs/setup.md), with a new virtual environment and a second mongod on port 27018.

| Part | Tested | Not tested |
|---|---|---|
| Setup | Steps 1 to 3 with the `venv` variant, `npm ci` | The conda variant, other operating systems |
| Level A | Steps 1 to 7 | Step 8 (selection time) |
| Level B | Steps 1 to 6 for S2 at SF 0.1; steps 1 to 5 each with `--uri mongodb://localhost:27018` (step 6 does not connect) | Steps 8 to 13, S3, SF 0.3, SF 1 |
| Measured check | One round by the route of "Another port or host": A/A control, the sets chosen at the 50% budget with even weights, build-all (7 runs of about 150 s), then `validate.py --no-run` | `validate.py` without `--no-run` and `run_scale.py`, because they do not pass `--uri` on |

## Tags

| Tag | Commit | Meaning |
|---|---|---|
| `pre-experiments` | `3331297` | State before the scale, write-cost and selection-time runs (after 11 Dec 2026 14:22, until 12 Dec 2026). Holds the SF 0.1 runs (10 Dec, and 11 Dec until 07:00). Files that existed then were not changed by the later runs. |
| `v1-frozen` | `9926e5d` | Measurement and selection code and the parameters (`config.yaml`), frozen before the scale and write-cost runs. `selectors/selection_time.py` and `analysis/` were added later. |
| `v1.0-paper` | `a5e3c17` | First paper version: the frozen code and results, plus this README, the notices, the tables and the figures. |
| `v1.1-submission` | see the tag | The same results, with corrected figures and the first execution evidence. |
| `v1.2-submission` | see the tag | The same results, with evidence for all four objectives and `analysis/report_numbers.py`. |
| `v1.3-submission` | see the tag | State cited in the submitted report: the same results, with corrected wording in the README and the docs. Changes since the first version: `git log v1.0-paper..v1.3-submission`. |

## Documentation

- [docs/setup.md](docs/setup.md): machine, versions, data loading
- [docs/tpch_layout.md](docs/tpch_layout.md): TPC-H document layout, S2 and S3
- [docs/workload.md](docs/workload.md): the frozen selection workload
- [docs/measurement.md](docs/measurement.md): measurement method and tools
- [docs/selection.md](docs/selection.md): saving model and selectors
- [docs/security.md](docs/security.md): validators and access control
- [docs/experiments.md](docs/experiments.md): runs, rules, limits, commands

## Licences and reuse

- This repository: MIT ([LICENSE](LICENSE)).
- Pipelines of Espona et al.: ISC, `pier4all/auto-index`, commit `84a3fca`. In `workloads/espona/`.
  Changed copies in `workloads/espona_fixed/` and 7 files per design in `workloads/frozen/`.
- Index generator `mongodb-auto-index` 1.1.0: MIT. npm dependency, not copied.
- Details: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- TPC-H data is generated with DuckDB's `tpch` extension and is not committed.
