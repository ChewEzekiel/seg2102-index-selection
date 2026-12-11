# Selection method (points, not finished text)

Tools: `selectors/selection.py` (model and selectors), `run_selection.py` (computed selections),
`validate.py` (measured check), `visible_overhead.py` (diagnostic). Output:
`results/raw/selection/<design>_sf<sf>/`. All tools take `--design s2|s3` and `--sf`.
Inputs (not edited): `results/raw/measurement/<design>_sf<sf>/candidates.csv` and
`benefit_matrix.csv`, `workloads/frozen/weights_<design>.csv`. Measurement method:
`docs/measurement.md`.

## 1. Problem

- Given: selectable candidate indexes, each with a size on disk (`size_bytes`) and a measured
  saving per query (`delta_s = T0 - T`, one paired block; positive = faster, negative = slower).
- Choose: a set of indexes whose total size is within a memory budget and whose predicted
  weighted saving of the workload is as large as possible.
- The base configuration (`_id` and `$lookup` join-key indexes) is always present and is not part
  of the choice or of the budget.

## 2. Noise filter (which savings count)

- A (query, index) pair counts with its signed `delta_s` only if `used = yes` (the index was
  used, `$indexStats`) and `above_noise = yes` (`|T0 - T| > 2 * sqrt(sd0^2 + sd^2)`).
- Every other pair counts as 0.
- Negative savings are kept (not clipped): an index can slow a query.
- Reported: number of pairs with `|delta_s| > 0.1 s` that the filter sets to 0 (`report.txt`).

## 3. Two saving models (one function, `evaluate`)

- A query reads one or more collections. Per (query q, collection c), among the chosen indexes
  on c:
  - **optimistic**: `s(q,c) = max(0, best positive delta)`. Slowdowns ignored. The model of
    prior work (Kain et al.; Ameri 2018, eq. 5.10b): each query uses its best index.
  - **harm-aware**: `s(q,c) = max(0, best positive delta) + min(0, worst negative delta)`.
    Reason: the planner, not the selector, picks the index, so a chosen index that slows a
    query will be used.
- Predicted saving of a set S: `sum over q of weight(q) x sum over c of s(q,c)`.
- Both models assume one index per collection access per query (no index intersection) and that
  savings on different collections of one query add up.
- Weights: `even` (every query 1) and `skewed`; every selection is made for both.

## 4. Budget

- `B = share x total size_bytes of the selectable candidates of the design` (integer bytes,
  rounded down).
- Deployed shares: 25%, 50%, 75%. Sweep (computed only, no timing): 10% to 90% in steps of 10.
- Constraint: `sum of size_bytes of the chosen indexes <= B`.

## 5. Three selectors

- **Naive greedy**: stand-alone saving of each index (`evaluate` of the index alone); rank by
  saving per byte; go down the list and take every index that still fits; indexes with a
  stand-alone saving <= 0 are left out. Nothing is recomputed.
- **Greedy**: start empty; each round compute, for every index that still fits, the extra saving
  it adds to the current set (`evaluate(S + i) - evaluate(S)`) per byte; add the largest; stop
  when nothing fits or nothing adds a positive saving. Ties: by index name.
- **Exact**: OR-Tools CP-SAT (integer program).
  - `x(i)` binary: build index i.
  - `y(q,c,i)` binary for every pair with a positive delta: "q uses i on c"; `y <= x(i)`; at most
    one `y` per (q, c).
  - Harm-aware only: integer `h(q,c) <= 0` with `h(q,c) <= delta(q,i) * x(i)` for every index i
    on c with a negative delta. Maximising pushes `h` up to the worst loss among the built ones.
  - Maximise `sum of weight(q) * (sum of delta * y + h)`; subject to the budget.
  - Integers only: times in microseconds, weights x 10,000 (the weights file has 4 decimals).
  - Status must be OPTIMAL (else the tool stops).
  - Second pass: among the sets with the optimal saving, the smallest in bytes (so no index
    without a contribution is returned).
- Time to select: wall time of the call (`select_ms`); for exact also CP-SAT's own time
  (`solver_ms`).

## 6. Checks of the selectors

- Unit tests (`selectors/test_selection.py`): a case where greedy is not optimal (A 80 MB saves
  60 s; B and C 50 MB each save 35 s on different queries; budget 100 MB: greedy takes A, exact
  takes B and C); an index that helps one query and hurts another more (optimistic takes it,
  harm-aware refuses it); exact against all subsets on random instances; CP-SAT objective equal
  to `evaluate` of the returned set.
- On the real data (`enumeration_check.csv`): for every share, both models, both
  weights, the exact saving is compared with the best of all 2^n subsets (n = 17 in S2, 18 in S3).
- **Optimality gap** of a method = (exact saving - method saving) / exact saving, in the model.

## 7. Measured check of the chosen sets

- Every distinct set among the deployed selections (3 shares x 2 models x 2 weights x 3 methods;
  equal sets run once), plus build-all and the `minimize = true` set: `deployed_sets.csv`.
- Each set is built on top of base and the whole workload is timed in paired blocks
  (`harness/run_configuration.py`, unchanged timing method): saving = base-block total -
  configuration-block total, for the even and the skewed weights.
- **Repeat rule**: 3 rounds in one session; each round = one base-against-base control run (A/A,
  no index built) and one run of every set. Reported: mean and sample SD of the 3 paired savings.
- **Real saving**: the absolute mean saving is larger than the largest absolute A/A saving of the
  session (same weights). Otherwise "not real" (not distinguishable from the machine's drift).
- **Speed-up retention** = saving(set) / saving(build-all); defined only where the build-all
  saving is positive and real; otherwise "undefined" with the reason.
- **Prediction error** of a model for a set = predicted saving - measured mean saving.
- No query is dropped. Sensitivity rows: the same totals without q12, q13, q22 (the queries
  whose time moved in the measurement step for reasons other than an index they use; their
  variants q12v2 and q22v2 stay in).
- Result check: rows of the two blocks compared, and the base block with the stored baseline rows.

## 8. Visible-index overhead (diagnostic, not in the model)

- Question: do q13 and q22 (both `$lookup` into `orders`) get slower when more selectable
  `orders` indexes are visible, although they use none of them?
- Method: build only the selectable `orders` indexes (n); for k = 0 .. n the first k visible, the
  rest hidden; each query timed in paired blocks against "all hidden". k = 0 = control. Two
  passes (k rising, k falling) to separate drift from the effect of k.
- Output: `visible_overhead.csv`.

## 9. Limitations

- One index per collection access per query; index intersection not modelled.
- Savings come from single-index measurements; with several indexes present the planner may
  choose differently (savings are not additive: `additivity.csv` of the measurement step).
- No write-cost term: the measured write cost `w_s` at SF 0.1 is inside the noise, so it cannot
  rank indexes; the write cost of the chosen sets is not measured (`write_cost.py` times
  single candidates only).
- Visible-index overhead (section 8) is in neither model.
- Savings inside the noise count as 0; a real but small effect can be lost, a large effect with
  a noisy block too (listed in `report.txt`).
- Budget counts index size on disk at this scale factor only.
- Single machine, single user, warm cache; totals move between sessions, hence the A/A rule.

## 10. Files and commands

```
python selectors/run_selection.py --design s2 --sf 0.1      # selections.csv, deployed_sets.csv,
                                                            # enumeration_check.csv, report.txt
python selectors/validate.py --design s2 --sf 0.1           # runs + validation.csv,
                                                            # validation_report.txt
python selectors/validate.py --design s2 --sf 0.1 --no-run  # summary only
python selectors/visible_overhead.py --design s2 --sf 0.1   # visible_overhead.csv
```

- Restricted check (SF 0.3 and SF 1): `validate.py --shares 50 --weights even` runs only the sets
  selected at that share for those weights, plus build-all and the A/A control; `--no-minimize`
  leaves out the minimize set; `--rounds N`; `--root ROOT` reads and writes under ROOT in place
  of `results/raw`. Totals are still reported for both weight mixes. `harness/run_scale.py` runs
  baseline, benefit matrix, selections and this check for one scale factor with the values of
  `config.yaml` (`scale`).
- `validate.py` skips labels already in `configurations.csv`, so a stopped session continues;
  runs from a continued session are not "the same session" for the A/A rule (check the times in
  `power_state.csv`).
