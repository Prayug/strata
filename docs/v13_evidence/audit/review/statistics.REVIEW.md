# Adversarial review: statistics (commit e526ec0, frozen copy code_w1)

Reviewed 05:04-05:15 PST 2026-12-11. Every figure below was printed by a script in this folder, run against the frozen copy.
"SYNTHETIC" means a generated driftless walk (no real prices); "REAL" means the sandbox clone
`<scratch>/sandbox/review-statistics` (SPY 1993-01-29..2026-12-10, 8,525 daily rows).
Paths are relative to `<scratch>/review/statistics/` unless they start with `backend/`.

## Findings (most severe first)

### S1 (high, reproduced) The overlap rule does not see rolling, period-close or streak outcomes: they still get Wilson and a z-test
- Where: `backend/strata/plan/stats.py:192-210` (`horizon` reads only the keys `day` and `ending_day`), used at `backend/strata/plan/result.py:116,123,621` and `backend/strata/plan/insight.py:794-808`.
- Script: `horizon_gaps.py` -> `horizon_gaps.out`; `real_autocorr.py` -> `real_autocorr.out`.
- `horizon()` printed 0 for (A) "the month's final close is above this close" (`period_close` month 0), (B) "close above last month's
  final close" (`period_close` month -1), (C) "close above its own 20-session average" (`rolling`, `sessions` 20, `ending_day` 0);
  1 for (D) "next close above today's OPEN"; 5 for the control (E) close 5 sessions later.
- SYNTHETIC null, 2,500 sessions, 400 histories, true rate 50%: the Wilson "95% range" the product prints missed 50% in
  54.5% (A), 55.2% (B), 50.8% (C), 10.2% (D); the z-test against the other sessions gave p < 0.05 for an unrelated condition in
  46.8% (A), 48.0% (B), 47.8% (C), 9.2% (D). Nominal: 5%.
- REAL SPY: neighbouring sessions' outcomes correlate +0.72 (A), +0.76 (B), +0.74 (C), +0.26 (D) at lag 1 (control, close above
  the same session's open: -0.02); the variance of the rate is 8.1x, 12.2x, 10.2x, 1.6x what Wilson assumes.
- REAL SPY through `result.run_study` (where: previous close below its 50-session average): A confirmed, 1,608 of 2,785 = 57.7%,
  `interval_95` [55.89, 59.56], no `interval_method`, `against_other_sessions.p_value` 0.00016; B p 0.0; C p 0.0; only E got the block range and a withheld p.
  `insight_sentence.py` -> the analysis of A prints: "On the 5,682 other sessions with a value it was 53.4%, 4.3 points lower
  than 57.7%. If both had one underlying rate, a difference this large or larger would come up fewer than 1 time in 100 by
  chance." With the variance 8x Wilson's, a statistician would not sign that sentence.
- Fix: make `horizon` count every session an outcome reaches: `rolling` adds `sessions - 1` (plus the horizon of its `value`);
  `period_close` adds the period's length in sessions times max(1, |offset|) (week 5, month 23, quarter 66, year 253); `streak`
  has no bound, so give it at least 21 (or withhold); and an outcome whose two ends are on different sessions with the earlier end
  not a close (open or a clock time on day d to any price on day d+1) counts one more session, so D becomes span 2.
  A regression test: the four measures above on a driftless walk must miss 50% in under 10% of histories.
- Stored results: new studies with such measures get a block range (wider) and `p_value` None with the reason. Stored records keep
  their figures; `insight._study_span` uses the same `horizon`, so after the fix they read with the "real range is wider" caveat
  and no chance sentence.

### S2 (high, reproduced) The paired comparison of two backtests still treats overlapping positions as independent sessions
- Where: `backend/strata/plan/compare.py:277-298` (`paired`: `stats.mean_interval(diffs)` over per-entry-date sums, each trade's
  whole profit booked on its entry date), verdict at `compare.py:300-330`, Holm at `compare.py:641-650`. statistics-2 corrected the
  single-backtest test (`trade_mean_interval`) but not this one.
- Script: `misc_checks.py` part 1 -> `misc_checks.out`. SYNTHETIC: strategy A holds h sessions entered every session, B is the
  same position at half size plus noise; neither has an edge (true mean difference 0); 250 sessions, 600 histories.
  `paired` printed p < 0.05 and the verdict "That is unlikely to be chance alone" in 3.8% (h=1), 37.7% (h=5), 53.8% (h=10).
  Nominal 5%. Holm's adjustment over the page does not help: each raw p is wrong.
- Fix: move the core of `trade_mean_interval` into `stats.session_mean_interval(xs, lag)` (Hansen-Hodrick, df = stretches - 1,
  None under 12 stretches) and have `paired` call it on the differences with `lag = max(overlap(trades_a)["lag"],
  overlap(trades_b)["lag"])` (the per-session dicts must carry the lag, or `paired` must take the trades). When withheld, the
  verdict says no chance figure is given because positions overlap, and `sign_p_value` is None for the same reason.
- Stored results: none stored (the comparison is calculated when read). Comparison pages and `compare_results` of backtests whose
  positions are open at later entries change: wider range, larger p, or none.

### S3 (medium, reproduced) The block-resampled "95% range" misses about twice as often as it says, three times at 12 blocks
- Where: `backend/strata/plan/stats.py:213-240` (`block_weeks` = ceil(span/5) weeks; percentile of 2,000 resamples; minimum 12 blocks).
  An outcome measured from a block's last sessions lies almost wholly inside the next block, so blocks no longer than the
  window are not independent; and a percentile interval over 12-13 blocks is too narrow by itself.
- Script: `sim_blocks.py` -> `sim_blocks.out`; `block_fix.py` -> `block_fix.out`. SYNTHETIC null, 600 histories, true rate 50%:
  2,500 sessions: span 2: 4.8%; span 5: 9.3%; span 10: 10.0%; span 21: 8.0%; with a persistent condition (below a 50-session
  average) span 5: 8.8%, span 10: 10.3%. At the smallest sample that is given a range: 60 sessions/span 5: 13.5% (mean: 16.8%);
  120/span 10: 12.7% (14.5%); 300/span 21: 12.3% (14.8%). (The engineers' own test accepts up to 15% in 60 histories.)
  The old Wilson missed 31-64%, so this is a large improvement, but the result still says "95% range".
- Fix measured in `block_fix.out`: blocks of ceil(3*span/5) weeks and mean +- t(G-1) x cluster-robust standard error
  (sqrt(G/(G-1) * sum of squared block residual sums) / n), still at least 12 blocks: missed 5.3% (span 5), 5.2% (span 10),
  5.8% (span 21) at 2,500 sessions; 6.3% at 180 sessions/span 5; 5.2% at 360/span 10. (Percentile with 3x blocks: 6.0-9.8%.)
- Stored results: new studies whose measure spans 2 or more sessions: `interval_95` / `mean_interval_95` wider; samples with fewer
  than 12 of the longer blocks get `interval_withheld` instead. Stored records unchanged.

### S4 (medium, reproduced) A session selected through one arm of ANY while the other arm could not be checked is counted; one that failed the checkable arm is dropped
- Where: `backend/strata/plan/study.py:845` (`ne = per & ~sel & ~known`) and `backend/strata/plan/recheck.py:858` (`_choose`): evaluable =
  selected OR every condition known. Under `any` (and `not all`) the sessions of an era in which one arm has no data are kept
  when the other arm is true and removed when it is false, so the count's denominator, the baseline and the headline rate are
  selected on the condition itself. The two calculators agree with each other (same rule), so the result is "confirmed".
- Script: `baseline_any.py` (the engineers' own 8-session fixture, conditions joined by `any`): selected includes 2024-11-19 (c2
  unknown), count "5 of 5 = 100%", baseline 2 of 5 = 40%; by hand over the four sessions where both conditions are known:
  4 of 4 and 2 of 4 = 50%.
- REAL SPY, `baseline_any_real.py` -> `baseline_any_real.out`, where ANY(gap up, price at 10:00 above the open): whole history:
  "5,336 of the 5,895 sessions on which the conditions can be checked (90.5%) meet them", rate 2,881/5,336 = 54.0%, baseline 52.6%.
  The same plan from 2016-01-06 (first session with a 10:00 price): 2,190 of 2,748 = 79.7%, rate 58.0%, baseline 54.1%.
  The whole-history count holds 3,146 more selected sessions (5,336 - 2,190) and only 3,147 more evaluable ones (5,895 - 2,748): before 2016 a session is counted when it gapped up and left out when it did not.
  The headline's "on which the conditions can be checked" is false for them.
- Fix: one definition for all three sets: a session is evaluable only when `known` (every condition has a value). A session true by
  three-valued logic with an unknown arm leaves `selected` and is listed in `not_evaluable` (or, if the lead wants to keep it,
  it is reported as its own count and left out of the count's percent, the baseline and `against_other_sessions`). Both
  calculators, and section 6 of docs/PLAN_CALCULATION.md.
- Stored results: studies whose `where` holds `any` / `not` over conditions with different data coverage: selected, k of n,
  baseline, count.evaluable/percent and against_other_sessions change. Backtests entering on such a rule lose entries in the era
  without data. I did not scan the saved library for such plans.

### S5 (medium, reproduced) `compare_results` on two studies gives a p-value that `run_study` itself withholds
- Where: `backend/strata/plan/toolkit.py:1054-1059` (`two_proportions` / `two_means` on the two results' first measures, no call to
  `stats.withhold_difference`, no check that one result's sessions contain the other's).
- Script: `compare_studies.py` -> `compare_studies.out`. REAL SPY, outcome "close ten sessions later above this close": study 1
  (close below its 50-session average) 1,663 of 2,784, block range, `against_other_sessions.p_value` None; study 2 (every session)
  5,149 of 8,515. `compare_results` returned `difference: {percentage_points: -0.74, p_value: 0.491}`. The 2,784 sessions are a
  subset of the 8,515 and the outcome spans 10 sessions. The tool's `note` does say the p-value "treats them as independent
  samples", but the figure is still handed to the assistant as a p-value.
- Fix: `ST.withhold_difference(out["difference"], max(ST.horizon(plan_a.measure), ST.horizon(plan_b.measure)))`; and when the two
  results share sessions, give no p-value (or test the subset against its complement).
- Stored results: none (calculated when asked).

### S6 (low, reproduced) The engine's "± s.e." of the average trade is still the independent-trades figure beside a per-session t-stat
- Where: `backend/strata/analytics/metrics.py:99` (`expectancy_std_err = pnls.std/sqrt(n)`), shown at
  `frontend/src/pages/results/RunDetail.tsx:80` and `frontend/src/components/research/BacktestReport.tsx:60`.
- Script: `opt_and_se.py`. SYNTHETIC, 60 sessions x 5 entries that move together: expectancy -8.62, `expectancy_std_err` 5.28
  (ratio -1.63), `t_stat` -0.73 (sessions), which implies a standard error of 11.89.
- Fix: when `trade_mean_interval` returns method "sessions", set `expectancy_std_err = tm["standard_error"]` (None when withheld).
- Stored results: `metrics.expectancy_std_err` of new engine runs with several entries a session or overlapping positions (larger).

### S7 (low; score reproduced, effect on the search suspected) The optimizer's cap of 1000 is given to a one-trade configuration inside the search
- Where: `backend/strata/optimize/optimizer.py:179-187` and `:400` (`make_eval` returns `objective_value` with no `min_trades`
  filter; the filter is applied only afterwards at `:408`), walk-forward fallback `:427-428`.
- Script: `opt_and_se.py`: one winning trade -> profit_factor score 1000.0 ("no losing trade") and calmar score 1000.0; a
  200-trade configuration with profit factor 3.0 scores 3.0. The final ranking excludes it (`eligible`), but the search is fed
  1000 for it, and a walk-forward fold in which no configuration reaches `min_trades` picks it as its best. Not run end to end
  (an optimization needs engine runs); the path is from reading the code.
- Fix: in `objective_value`, apply the cap only when `trades >= min_trades`; otherwise return -inf (the parameter is already passed).
- Stored results: new optimizations with objective profit_factor or calmar may search differently.

### S8 (low, reproduced) At an expected count of exactly 5 the z-test is still used and is 3x too small; `method` is dropped from the result
- Where: `backend/strata/plan/stats.py:43` (`min(expected) < 5`), `backend/strata/plan/result.py:112-114,616-618` (only `difference_points`
  and `p_value` are copied).
- Script: `misc_checks.py` part 2: 9/10 v 1/10 (min expected 5.000): method z, p 0.00035; exact 0.00109. 9/10 v 2/12: z 0.00061;
  exact 0.00191. 4/50 v 96/950: z 0.629; exact 0.810.
- Fix: switch to the exact test when any expected count is under 10 (it is cheap at these sizes), and copy `method` into
  `against_other_sessions` and `difference` so the reader can see which test produced the figure.
- Stored results: `p_value` of new studies with an expected count between 5 and 10 (larger, exact).

## Attacked and found sound
- `trade_mean_interval` calibration (`sim_trades.py`, SYNTHETIC null, 1,000 histories each): 95% range missed zero in 4.7% (hold 1),
  6.3% (hold 5, 250 sessions), 7.1% (hold 5, 72 sessions = exactly 12 stretches), 8.0% (hold 10, 132 sessions), 6.4% (hold 10, 500),
  6.6% (hold 21, 504), 5.7% (fat tails t3), 5.7% (GARCH volatility), 5.0% (entries every third session), 5.2% (4 entries a session);
  held to Friday's close: 4.2% (250 sessions), 5.5% (120). Slightly liberal at the 12-stretch minimum, otherwise close to nominal.
- `overlap` lag: by entry sessions, so calendar gaps between entries do not inflate it; exit before the next entry is not overlap.
- Degenerate inputs (`trade_edges.py`): zero trades None; one trade None; identical losses: no t, no p; 30 trades on one day: withheld
  (1 stretch); one long position among 300 one-session trades: withheld (lag 35, 8 stretches; conservative).
- Fisher's exact p equals the two-sided definition (sum of tables no more likely than the observed) on the 7 cases that have a p (the 2 with a pooled rate of 0 or 1 give no test).
- `compare.holm`: 2,000 random families: equals the step-down definition, never below the raw p, capped at 1, monotone, None kept.
- `metrics.drawdown` / Calmar / CAGR by hand (SYNTHETIC 8-session account): -12.6214%, -13,000, longest 3, CAGR and Calmar equal
  the hand values; one losing session -0.454%; empty and flat accounts 0.
- `matching._verdict` and `research/stats.py` year/direction changes: read only, no defect found; not run.

## Not done
- `contrast._perm_max`, Monte Carlo risk-free change, portfolio drawdown: read only.
- No scan of the saved library for plans affected by S1 or S4.
