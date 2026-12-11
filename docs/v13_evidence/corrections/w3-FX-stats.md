# w3 FX-stats: review findings S1-S8 (statistics)

Engineer key FX-stats, wave 3, 2026-12-11 05:21-05:45 PST (by `date`). Git untouched (read-only). Real data only through the
sandboxes `sandbox/fx3-stats` (market) and `sandbox/fx3-stats-lib` (market + library snapshot); no server started.
Scripts and outputs are under <scratch>/review/statistics/ (prefix `fix3_`) and
<scratch>/work/fx3/. "Before" = the frozen copy code_w1, "after" = the live tree.

## Files changed (all owned)
- backend/strata/plan/stats.py: `horizon` rewritten on `_reach` (S1), `span_words`, `UNBOUNDED_SPAN`, `PERIOD_SESSIONS`;
  `block_weeks` / `block_mean_interval` (S3); `allow_for_overlap` / `withhold_difference` wording; new `session_mean_interval`
  (S2; `trade_mean_interval` now calls it, numbers identical); `EXACT_BELOW = 10` in `two_proportions` (S8).
- backend/strata/plan/compare.py: `pair_lag`, `paired(..., lag=)`, `_pair_verdict` withheld branch, `view` passes the lag, notes (S2).
- backend/strata/analytics/metrics.py: `expectancy_std_err` = the per-session standard error when the t-stat is per session (S6).
- backend/strata/optimize/optimizer.py: `objective_value` cap needs `min_trades`; walk-forward fallback (S7).
- backend/strata/plan/study.py `Evaluator.select` and backend/strata/plan/recheck.py `_choose` (S4), each written from the rule.
- backend/strata/plan/insight.py: `_overlap_why` / `_range_words` use the shared span wording (a streak does not read "10000 sessions").
- New tests: backend/tests/test_v13_fix3_stats_overlap.py (20), test_v13_fix3_stats_pairs.py (7), test_v13_fix3_stats_any.py (4).
  31 pass on the live tree; on the frozen copy 25 of them fail (the 6 that pass there are controls: 5-session close, close vs open,
  gap, weekday, the z-test kept at 10 expected, an `all` with every part known).

## Calibration (the standard: on a null with the same dependence, a 95% range misses ~5%, a 5% test rejects ~5%)
Harness: review/statistics/fix3_calibration.py (reuses the reviewer's generators), run on both trees, 300 SYNTHETIC histories each
(fix3_before.out / fix3_after.out); S8: fix3_calib_s8.py, 4,000 histories (fix3_calib_s8_before.out / _after.out).

| case (SYNTHETIC null) | before: range missed / test p<0.05 | after |
|---|---|---|
| A month's final close > close (2,500 sessions, clustered condition) | 48.7% / 46.7% | 5.3% / no p given (withheld, reason) |
| B close > last month's final close | 52.7% / 45.7% | 4.0% / none |
| C close > its 20-session average | 46.3% / 41.7% | 5.7% / none |
| D next close > today's open | 8.7% / 8.3% | 3.3% / none |
| E close 5 later (block range) | 7.3% / none | 3.3% / none |
| F close 10 later | 8.0% / none | 5.3% / none |
| block range, span 2 / 5 / 21, 2,500 sessions | 5.3 / 9.3 / 8.0% | 4.7 / 6.0 / 5.7% |
| block range, span 10, persistent condition | 8.7% | 5.7% |
| block range 180 s. span 5 / 360 s. span 10 / 900 s. span 21 | 12.0 / 9.3 / 9.3% | 6.3 / 6.0 / 6.0% |
| block range 60 s. span 5 / 120 s. span 10 / 300 s. span 21 | 13.0 / 14.0 / 13.3% | no range given (fewer than 12 of the longer blocks; the reason is printed) |
| paired, hold 1 / 5 / 10 / 21, entry every session, 250 s. | 2.7 / 38.7 / 52.7 / 70.0% | 2.7 / 7.7 / 6.3% / none given (11 stretches) |
| paired, hold 5, entry every 3rd session | 13.0% | 3.0% |
| two_proportions 10 v 10, 12 v 12, 50 v 950, 20 v 500, 30 v 3000 (exp. 5-8) | 1.25 / 4.53 / 3.73 / 5.42 / 4.60% | 1.25 / 2.00 / 3.02 / 3.92 / 3.58% |

Where no honest figure exists the product now gives none and says why in one sentence (z-test against the other sessions for
any outcome spanning 2+ sessions: the stored baseline keeps no dates; block ranges under 12 blocks; streak outcomes; pairs
with fewer than 12 non-overlapping stretches).

## S1 (high) horizon blind to rolling / period_close / streak / open-to-next-close: FIXED
- Reproduced on live code before editing: horizon 0, 0, 0, 1, 5 for A-E (same as the review).
- Root cause: `horizon` collected only `day`/`ending_day` integers. Fix: `_reach` walks the plan and returns (earliest session,
  whether the earliest value is read inside its session, latest session): a node's parts shift with its `day` (the study engine
  computes a node on day 0 and shifts the whole of it); `rolling` covers `ending_day - (sessions-1) .. ending_day` of its value;
  `period_close` reaches size x offset back (offset < 0) or size x (offset+1) ahead (week 5, month 23, quarter 66, year 253);
  `streak` is unbounded (`UNBOUNDED_SPAN`, no range, no test, reason in words); `calendar` reads no market move. Span =
  latest - min(earliest, 0) + 1 when the earliest value is intraday (open, price at a time other than the close, high/low, a
  window, volume). Untyped dicts count as closes, so the existing pinned case `{"day":5},{"day":-1}` still gives 6.
  New horizons: A 23, B 23, C 19, D 2, E 5; rolling max of highs over 5 ending -1: 6; month +1: 46; quarter -2: 132.
- Reviewer's repro re-run (fix3_horizon_gaps_after.out, REAL SPY sandbox): A interval [53.58, 61.89] by blocks (was Wilson
  [55.89, 59.56]) and p_value None withheld (was 0.00016); B [24.56, 31.72] p None (was 0.0); C [22.23, 27.25] p None (was 0.0);
  D [51.99, 56.25] p None (was 0.96). (Its synthetic block computes Wilson directly, not through the product, so those lines
  are unchanged by design; the product path is fix3_calibration part 1.) insight_sentence.py now prints "No chance figure is
  given: the outcome spans 23 sessions ..." instead of "fewer than 1 time in 100 by chance" (fix3_insight_sentence_after.out).
- Tests: test_horizon_counts_every_session_an_outcome_reads (11 cases), test_a_streak_outcome_has_no_bound_...,
  test_rolling_and_month_outcomes_on_a_driftless_walk_... (80 histories: the four measures miss <= 12%, Wilson > 30%),
  test_the_analysis_of_a_month_outcome_gives_no_chance_sentence.
- Stored results: none rewritten. Library snapshot scan (work/fx3/scan_library.py on fx3-stats-lib, old vs new horizon of every
  stored study measure): no stored study changes horizon (all 15 studies have outcomes of 0, 1 or 5-6 sessions). Read-time
  effect: `insight._study_span`, `affected._spans_sessions` and R2's groups test use `horizon`, so any record (in the user's real
  library) whose measure uses rolling / period_close / streak / open-to-later-close now reads with the "real range is wider"
  caveat, no chance sentence, and is flagged by affected.py statistics-5. New runs of such studies: block range (wider) or none,
  p_value None with the reason, difference.p_value None for two groups.

## S2 (high) paired comparison of overlapping backtests: FIXED
- Reproduced: frozen and live both 38.7% (hold 5) / 52.7% (hold 10) "unlikely to be chance alone" (fix3_before.out part 2).
- Root cause: `paired` ran `mean_interval` (independent sessions) over per-entry-date differences while each trade's whole
  profit is booked on its entry date. Fix: `stats.session_mean_interval(xs, lag)` (Hansen-Hodrick, Newey-West fallback,
  df = stretches - 1, none under 12 stretches; lag 0 = the ordinary t-test, checked equal); `compare.pair_lag(trades_a,
  trades_b)` = `stats.overlap` of both strategies' trades entered on shared sessions (so the lag is counted in shared sessions,
  entry/exit moments respected); `paired(..., lag)` uses it when lag > 0, gives `sign_p_value` None (needs independence),
  `method` "t"/"hansen_hodrick", `lag`, `withheld`; the verdict says "No range or chance figure is given: positions stay open
  across up to N later shared sessions, so neighbouring differences share market moves, and give only K non-overlapping
  stretches (at least 12 are needed for a test)." `view` passes the lag from the records' trades (recosting keeps the trades);
  Holm runs over the corrected p-values; the page note says which test was used.
- Reviewer's repro adapted (its `paired(a, b)` call carries no trades; the harness builds synthetic trades and passes
  `pair_lag`): 7.7% (hold 5), 6.3% (hold 10), none given at hold 21 / 250 sessions.
- Tests: session_mean_interval by hand (24 values, lag 1: se 0.123685, [0.394438, 0.938895], p 0.00021996), pair_lag,
  200-history null (<= 10%; the old test > 25% on the same data), view passes the lag and the note, too few stretches -> no figure.
- Stored results: none (calculated when read). Library snapshot: every stored backtest has overlap lag 0 (706/709/36 trades), so
  no comparison of stored results changes; comparisons of backtests holding positions across later entries do.

## S3 (medium) block "95% range" too narrow: FIXED
- Reproduced (frozen and live identical before the change): 9.3% / 8.0% at 2,500 sessions, 12-14% at the 12-block minimum.
- Root cause: blocks only as long as the outcome's window are not independent, and a percentile of 12-13 resampled blocks is
  too narrow. Fix (the reviewer's measured candidate, written from its formula): blocks of ceil(3 x span / 5) weeks; mean +-
  t(G-1) x sqrt(G/(G-1) x sum over blocks of (block sum - block count x mean)^2) / n; still at least 12 blocks; a share clipped
  to 0..100; no spread -> withheld. Deterministic (no resampling; `reps`/`seed` kept in the signature). `interval_method` now
  reads "whole 6-week blocks taken as the independent draws, 74 of them, with a cluster-robust standard error, because ...".
- After: 4.7-6.3% everywhere measured (table above); the 60/120/300-session cases that missed 13-14% now get no range.
- Tests: hand formula (12 blocks: [0.168189, 0.831811]; 11 blocks withheld), 200-history null at 180 sessions (<= 10%).
- Stored results: none rewritten. New runs of studies spanning 2+ sessions: wider ranges or `interval_withheld` for small
  samples. Example on the snapshot: 09541381a8ba (SPY 5% swing, 22 sessions, span 6): stored Wilson [23.26, 61.27] (pre-V13
  record); recomputed now [15.53, 66.28] from 12 four-week blocks, p None.

## S4 (medium) ANY with an unknown arm biased count/baseline: FIXED (both calculators)
- Reproduced on live code: baseline_any.py selected 19 (c2 unknown), count 5 of 5, baseline 2 of 5.
- Root cause: selected = every top-level condition true (three-valued), evaluable = selected OR all known, so in an era without
  one arm's data a session was kept when the other arm was true and dropped when false. Fix (one definition): evaluable = every
  condition known at every depth; selected = evaluable and every condition true; a true-but-unchecked session is not evaluable.
  study.py `select`: `sel = per & all_true & known; ne = per & ~known`; cumulative_true also requires known. recheck.py
  `_choose`: `not all(checked) -> not_evaluable` before `all true -> selected`; cumulative count requires the condition checked.
  Per-condition true/false/unknown counts stay three-valued (documented in the test).
- Reviewer's repro re-run: synthetic fixture selected 22,25,26,27; not evaluable 18-21; k/n 2/4, baseline 2/4; both engines agree,
  De Morgan form identical (fix3_baseline_any_after.out). REAL SPY (fix3_baseline_any_real_after.out): whole history now
  "2,191 of the 2,750 sessions on which the conditions can be checked (79.7%)", rate 58.0% (1,270/2,191), baseline 54.1% -
  the same as the plan from 2016-01-06 (2,190/2,748, 58.0%, 54.1%); before: 90.5%, 54.0%, 52.6%.
- Tests: test_v13_fix3_stats_any.py (both engines through agree.compare, any and not-all-not, count, funnel, unchanged `all`).
  Calculator suites: test_v13_fix_c1_baseline, test_v11_agree/edges/fuzz/recheck/study, test_v13_r2_study_holes,
  test_v11_posteval_withheld: 539 passed, 5 failed: test_v13_fix_c1_baseline::test_a_selected_session_stays_evaluable_when_an_
  any_has_an_unknown_part (pins the old rule; patch 2 below) and 4 test_v11_posteval_withheld cases failing on extra keys
  'engine_version', 'stale', 'stale_next' in the toolkit brief (another engineer's in-progress toolkit work, not this change).
- Stored results: studies whose `where` (or a group's) holds `any`/`not` over conditions with different coverage change
  selected, k of n, baseline, count.evaluable/percent, against_other_sessions when run again. Library snapshot: no stored study
  has any/not in its where. Backtests are not affected (they do not use these selectors).

## S5 (medium) compare_results p-value for studies: NOT DONE (toolkit.py not mine; w2-RS-results.md had not appeared). Patch 4.
## S6 (low) expectancy_std_err: FIXED
- Reproduced: 5.28 beside t -0.73 (implied 11.89). Now 11.89 = expectancy / t (fix3_opt_and_se_after.out). None when the
  per-session test is withheld. Test: test_the_engine_standard_error_of_the_average_trade_is_the_one_its_t_stat_uses.
- Stored results: `metrics.expectancy_std_err` of new engine runs with several entries a session or overlapping positions
  (larger, or None); stored result.json files unchanged. Frontend shows "±— s.e." when None (patch 7).
## S7 (low) optimizer cap: FIXED
- Reproduced: one winning trade scored 1000 at min_trades 30. Now -inf below `min_trades` (at least 1), cap kept with enough
  trades; the walk-forward fallback picks the best finite score, never the cap. test_v13_fix_b_optimizer still passes.
  Not run end to end (needs engine runs). Stored optimizations unchanged; new profit_factor/calmar searches may pick differently.
## S8 (low) exact test below 10 expected: FIXED in stats.py; `method` copy NOT DONE (result.py not mine). Patch 3.
- 9/10 v 1/10 now fisher_exact 0.0010933 (by definition 0.0010933; z gave 0.00035). Null rejection (table above): the z-test
  was 1.3-5.4% at these sizes, Fisher 1.3-3.9%: conservative at the 5% level (discreteness), but each printed p is the exact
  conditional chance the sentence states, where z overstated rarity ~3x in the tail. Stored results: p_value of new studies /
  two-group differences with a smallest expected count in [5, 10) (larger).

## Other tests run
- Related files (test_data_research_opt, test_v11_audit_answers, test_v11_toolkit, test_v11_toolkit_backtest, test_v12_insight,
  test_v12_library, test_v12_tools, test_v12_compare, test_v13_fix_b_compare/metrics/optimizer/research_years/
  study_significance/trade_significance, test_v13_lab_stats, test_v13_r2_break_even, test_v13_r2_groups_test + mine):
  325 passed, 3 failed: test_v13_fix_b_study_significance (wording "blocks resampled", patch 1); test_v12_library
  (['stale'] == [], not mine); test_v12_tools::test_a_result_run_again_... (result ids differ on re-run; toolkit.py has ~600
  changed lines from another engineer, `_identity`/ids untouched by me - not caused by this change, not proven by a revert).

## NOT done
- S5 and the S8 `method` copy (files owned by RS; patches 3-4). The p-value in compare_results stays until applied.
- No z-test of a condition against the other sessions for multi-session outcomes: it would need the baseline's dates (not
  stored); withheld with the reason, as before.
- Frontend not edited (patches 5-7). docs/PLAN_CALCULATION.md not edited (patch 8). affected.py not edited (patch 9).
- The real library (~/data) was not scanned (rules); the snapshot scan is above.
- S8 makes the 5% test conservative at small counts (measured 1.3-3.9%); a mid-p correction would be closer to 5% but is not
  an exact statement; left as exact.

## PATCHES FOR OTHERS
1. backend/tests/test_v13_fix_b_study_significance.py line 60
   old `        assert "blocks resampled" in f["interval_method"]`
   new `        assert "-week blocks taken as the independent draws" in f["interval_method"]`
   Reason: S3 replaced the resampled percentile by the cluster-robust t interval; the calibration assertion beside it is kept.
2. backend/tests/test_v13_fix_c1_baseline.py, test `test_a_selected_session_stays_evaluable_when_an_any_has_an_unknown_part`:
   rename to `test_a_session_true_through_one_part_of_an_any_with_another_part_unknown_is_not_evaluable` and replace its body's
   comment and three asserts with
   ```
       # any(gap up, up at 10:00): every session with a part unknown (0-3, session 1 included though its `any` is true) is not
       # evaluable; 4-7 are known and all four meet it (6: gap false, up at 10 true)
       a = both(store, {"symbol": "SPY", "where": [{"type": "any", "of": [GAP_UP, UP_AT_10]}], "measure": {"type": "count"}})
       assert a["selected"] == [ISO[4], ISO[5], ISO[6], ISO[7]]
       assert a["not_evaluable"] == [ISO[0], ISO[1], ISO[2], ISO[3]]
       assert a["measure"]["evaluable"] == 4
   ```
   Reason: S4 (the old test pinned the biased rule).
3. backend/strata/plan/result.py (S8: say which test made the figure)
   - in `figures`: old `"difference_points": rest["difference_points"], "p_value": rest["p_value"]}`
     new `"difference_points": rest["difference_points"], "p_value": rest["p_value"], "method": rest["method"]}`
   - in `_all_figures`: old `out["difference"] = {"between": [g1.label, g2.label], "difference_points": tp["difference_points"], "p_value": tp["p_value"]}`
     new `out["difference"] = {"between": [g1.label, g2.label], "difference_points": tp["difference_points"], "p_value": tp["p_value"], "method": tp["method"]}`
     and old `out["difference"] = {"between": [g1.label, g2.label], "difference_of_means": tm["difference"], "p_value": tm["p_value"]}`
     new `out["difference"] = {"between": [g1.label, g2.label], "difference_of_means": tm["difference"], "p_value": tm["p_value"], "method": "welch"}`
4. backend/strata/plan/toolkit.py `compare_results`, study branch (S5):
   old `                    out["difference"] = {"percentage_points": tp["difference_points"], "p_value": tp["p_value"]}`
   new `                    out["difference"] = {"percentage_points": tp["difference_points"], "p_value": tp["p_value"], "method": tp["method"]}`
   then, right before `            if any((r.get("plan") or {}).get("groups") or (r.get("plan") or {}).get("split_by") for r in recs):` insert
   ```
               if isinstance(out.get("difference"), dict):
                   # the same rule as run_study: no independent-samples test for an outcome several sessions long, nor for two
                   # results that share sessions (one result's sessions inside the other's are not an independent sample)
                   ST.withhold_difference(out["difference"], max(ST.horizon((r.get("plan") or {}).get("measure")) for r in recs))
                   days = [set((m.get("hits") or []) + (m.get("misses") or [])) | {str(v[0]) for v in m.get("values") or []} for m in ms]
                   shared = len(days[0] & days[1]) if len(days) == 2 else 0
                   if shared and out["difference"].get("p_value") is not None:
                       out["difference"]["p_value"] = None
                       out["difference"]["p_value_withheld"] = f"the two results share {shared:,} sessions, so they are not independent samples"
   ```
   and in the pair fields list of `_comparison` (line ~1099) add `"lag", "method", "withheld"` after `"sign_p_value"`.
   Re-run scratchpad/review/statistics/compare_studies.py: expected difference p_value None (10-session outcome; subset).
5. frontend/src/pages/v12/StudyView.tsx (the duplicated chance gate): a record stored before this fix (or before V13) whose
   outcome spans 2+ sessions still carries a z-test p_value without `p_value_withheld`; insight withholds it (from the stored
   plan's horizon) but the page prints it. Pass `findings={s.insight?.findings ?? []}` from the main view into `FirstMeasure` and
   `FrequencyMeasure`, and replace
   `const withheld: string | null = typeof (f.against_other_sessions as any)?.p_value_withheld === "string" ? (f.against_other_sessions as any).p_value_withheld : null;`
   with
   `const fromInsight = (findings.find((x) => x.id === "baseline")?.numbers as any)?.p_value_withheld;`
   `const withheld: string | null = typeof (f.against_other_sessions as any)?.p_value_withheld === "string" ? (f.against_other_sessions as any).p_value_withheld : typeof fromInsight === "string" ? fromInsight : null;`
   and for the range sentence: when `!(f as any).interval_method` and the insight `sample` finding text contains "the real range
   is wider", end the range sentence with ", but it takes each session as independent although neighbouring sessions share the
   outcome, so the real range is wider." The ENOUGH (100) / TOO_FEW gates are unchanged by this work.
6. frontend/src/pages/v12/api.ts line 270-271 (pair type): `interval_95: [number, number] | null; t: number | null; p_value: number | null;`
   `sign_p_value: number | null; lag?: number; method?: "t" | "hansen_hodrick"; withheld?: string;` (compare/util.ts already
   handles a null interval and p; the verdict carries the reason).
7. frontend/src/pages/results/RunDetail.tsx:95 and frontend/src/components/research/BacktestReport.tsx:60: when
   `m.expectancy_std_err == null && m.t_stat_method === "sessions"` show "no s.e.: trades overlap" instead of "±— s.e."; when
   `t_stat_method === "sessions"` the hint should read "Mean P&L per trade; standard error from per-session sums (trades overlap)".
8. docs/PLAN_CALCULATION.md section 6, replace the "Selected"/"Not evaluable" bullet (lines 137-144) with:
   "- **Evaluable**: sessions of the period on which every condition in `where` is known. "Every condition" goes into `all`,
   `any` and `not`: such a condition is known only when each of its parts is (whatever its own truth: an `all` with one part
   false and another unknown is false, and an `any` with one part true and another unknown is true, and either way the session
   is not evaluable), and an `on_day` k only when its condition is known looked at from session `i + k`. **Selected**: evaluable
   sessions on which every condition is true. **Not evaluable**: the other sessions of the period; they are counted and left out.
   A session kept for the part of an `any` that could be checked and dropped when that part was false would choose the sessions
   by that part alone (before V13 wave 3 such sessions were selected). Every condition is also counted by itself (true, false,
   unknown over the period, three-valued), in the order written, and cumulatively (true and known, with every one before it)."
9. backend/strata/plan/affected.py: (a) statistics-5 sentence: old "its range now comes from resampled blocks and it gets no
   z-test" new "its range now comes from whole calendar blocks taken as independent draws (or is not given) and it gets no
   z-test". (b) add, after 7.2.0, if ENGINE_VERSION moves:
   `Fix("statistics-review-S1-S3", "7.2.1", ("study",), _spans_sessions, "Its outcome reads several sessions (a rolling window, a calendar period's final close, a streak, or an open to a later close count now), so neighbouring sessions share it; its range now comes from blocks three times the outcome's window (or is not given) and it gets no z-test."),`
   `Fix("statistics-review-S4", "7.2.1", ("study",), _any_or_not, "A session chosen through one part of an any (or not) while another part could not be checked is now not evaluable, so its count, baseline and comparison can differ."),`
   `Fix("statistics-review-S8", "7.2.1", ("study",), _small_counts_10, "A smallest expected count under 10 now gets the exact test instead of the normal approximation."),`
   with `def _any_or_not(rec): import json; return None if any(k in json.dumps(_plan(rec).get("where") or []) for k in ('"type": "any"', '"type": "not"')) else False`
   and `_small_counts_10` = `_small_counts` with `< 10` and the expected count `min(n*p, n*(1-p))` of both groups (the baseline's
   other sessions included). The S1 predicate already widens automatically because `_spans_sessions` calls `stats.horizon`.
