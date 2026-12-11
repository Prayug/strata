# Fixer B: statistics and claims (started 04:19 PST 2026-12-11)

## statistics-1 (high) engine drawdown from the starting capital: FIXED
- Reproduced: metrics_by_hand.py printed max_drawdown -1.05% (expected -6.0%), dollars -1,000 (-6,000), longest 1 (5); 100,000 -> 99,546 gave 0.0 / Calmar None.
- Root cause: analytics/metrics.py `drawdown(equity)` started the running peak at the first END-of-session value, not at the capital.
- Change: metrics.py `drawdown(equity, initial=None)` + helper `_peaks()`; compute_metrics passes `initial` (max_drawdown, longest,
  max_drawdown_dollars uses the same peaks), series_payload passes `initial` (drawdown curve); portfolio/portfolio.py:56-57 pass `init`
  (combined and naive-sum drawdown). Without `initial` the function behaves as before.
- After: metrics_by_hand.py prints OK for all drawdown lines.
- Test: tests/test_v13_fix_b_metrics.py (drawdown from capital, only-lost account, series curve).
- Stored results: engine results (results/<id>/result.json) metrics.max_drawdown, max_drawdown_dollars, longest_drawdown_sessions, calmar,
  series.drawdown: new runs give an equal or DEEPER drawdown (auditor: 50 of 152 stored differ, 28 stored as 0). Calmar smaller in size / defined
  where it was None. Portfolio combined_max_dd/naive_max_dd equal or deeper. Stored files untouched.

## statistics-12 (low) CAGR annualisation: FIXED (CAGR part); benchmark part NOT fixed
- Reproduced: 5-session account annualised over 6 calendar days (0.01643 y) not 5 sessions.
- Change: metrics.py `years = len(days) / TRADING_DAYS` (same 252 as Sharpe) with a comment why.
- Test: test_cagr_annualises_over_the_sessions_tested (252 sessions doubling -> CAGR 1.0, years 1.0).
- Stored: every engine result's cagr, years, calmar, exposure_adjusted_return change slightly (short tests most). The direction depends on
  calendar density: a 1-year test (365 calendar days, 252 sessions) is unchanged to ~0.4%.
- Benchmark first-session move: needs the benchmark's prior close/first open in the engine's daily row (engine/engine.py:1763, not mine). Not changed.

## statistics-2 (high) + verification-claims-6 (medium) backtest chance/range with overlapping trades: FIXED
- Reproduced with my own synthetic null (b_overlap_null.py in the scratchpad, 300 histories): t-test over trades p<0.05 in 20.3% / 43.0% / 55.3%
  for holds of 2 / 5 / 10 sessions (h=1 control 7.0%).
- Root cause: plan/backtest.py figures used `stats.mean_interval(pnl)` over trades; insight stated it with no caveat.
- Change: plan/stats.py new `overlap(trades)` (sessions with >1 entry; most later entry sessions a position was open at, by entry_ts/exit_ts
  when present, else by date) and `trade_mean_interval(trades)`: independent trades -> the same t-test as before (method "trades");
  otherwise per-entry-session sums with a Hansen-Hodrick s.e. over `lag` lags (Newey-West weights if negative), df = stretches-1, interval
  scaled to an average trade; fewer than 12 non-overlapping stretches -> no interval, no p, `withheld` reason.
  After: 7.3% / 8.0% / 6.3% (h=2/5/10), 300 histories.
  OUTSIDE OWNERSHIP plan/backtest.py (2 lines in `figures`): `mi = stats.trade_mean_interval(trades)` and interval None when `mi["low"] is None`.
  plan/insight.py: new `trade_test(trades, fig)`; sample finding says the trades are not independent draws and why, chance finding uses
  the session test and says so (or says no chance figure and why); the answer's range point too. For a STORED record whose trades overlap,
  insight recomputes the session test from its trades (stored figures.p_value is left as stored).
  research/stats.py backtest_robustness: same session test for dependent trades (detail says so; no test -> a failed check with the reason).
- Tests: tests/test_v13_fix_b_trade_significance.py (null at h=5 <= 10% while the old test > 25%; plain test kept for independent trades;
  close-before-next-entry is not overlap; 4 entries/session = t-test of session sums; too few stretches -> withheld; analysis wording).
- Corrected existing test: tests/test_v11_audit_leftovers.py::test_a_backtest_keeps_its_wording_byte_for_byte: its synthetic trades
  share 108 entry dates (about 6 a date), so the range is now of per-session sums: -$18.81..-$8.78 -> -$18.85..-$8.87 and +$7.10..+$115.39
  -> +$7.91..+$115.26 (wording unchanged).
- Stored results: V12 plan backtests with overlapping trades or several entries a session: figures.p_value, t_stat, average_pnl_interval_95
  of NEW runs differ (wider interval, larger p, or none). Auditor found 0 of 28 stored V12 backtests and 1 stored engine backtest with
  dependent trades; for those, the analysis read now shows the session test (stored figures untouched). Independent-trade results: identical.

## statistics-11 (low) short-premium payoffs: FIXED (caution, as suggested)
- Root cause: t range is narrowest when a left-skewed sample happens to lack its large losses.
- Change: insight.trade_test `tail`: >=3 trades, fewer than 10 losers and skewness < -1 (or no loser and largest_max_loss > 10x the average):
  a caution finding "tail"; the sample text no longer says "does not include zero"; the chance sentence is not given.
- Test: test_a_short_premium_sample_without_its_large_losses_gets_a_caution_and_no_chance_sentence.
- Stored: no figure changes; the analysis of such results reads with the caution (auditor: none of 28 stored has a range excluding zero).

## statistics-3 (high) study range and chance figure for outcomes spanning several sessions: FIXED
- Reproduced in my regression test (synthetic walk, outcome 10 sessions ahead, condition below the 50-session average): the Wilson range
  missed the true 50% in more than 25% of 60 histories.
- Root cause: plan/result.py figures used Wilson + pooled z-test, which take overlapping-outcome sessions as independent.
- Change: plan/stats.py `horizon(node)` (span of `day`/`ending_day` offsets: max - min(min,0)), `block_mean_interval` (seeded resampling of
  whole calendar blocks of ceil(span/5) weeks; fewer than 12 blocks -> no range, with the reason), `allow_for_overlap(out, m, span)`
  (span >= 2: frequency `interval_95` / statistics `mean_interval_95` from blocks + `interval_method`, or `interval_withheld`;
  `against_other_sessions.p_value` None + `p_value_withheld`; statistics `t_against_zero` None) and `withhold_difference` (two groups).
  The other-sessions z-test cannot be replaced by a cluster test because the stored baseline keeps only k/n, not its dates (would need
  study.py AND recheck.py to agree on a new field): so it is said plainly that no chance figure is given, and why.
  OUTSIDE OWNERSHIP plan/result.py: 3 lines (the two `return out` of frequency/statistics in `figures` now
  `return stats.allow_for_overlap(out, m, stats.horizon(measure))`; one added line after the two-group difference calling `withhold_difference`).
  plan/insight.py study(): `_study_span(record)` from the stored plan; `_range_words` says the range allows for overlap, or (stored before the fix)
  that it takes overlapping sessions as independent "so the real range is wider"; baseline and group findings give no chance figure with the
  reason; `_study_short` too. frontend StudyView.tsx: shows `p_value_withheld` / `interval_withheld` reason instead of a chance sentence.
- After: block range missed <= 15% in 60 histories (test), z-test absent.
- Tests: tests/test_v13_fix_b_study_significance.py.
- Stored results: NEW study results whose measure spans >= 2 sessions: interval_95 / mean_interval_95 change (wider), against_other_sessions.p_value,
  t_against_zero and difference.p_value become None with a reason. Stored ones (auditor: 2 of 13: 09541381a8ba, 6af032d47cd7) keep their
  figures; their analysis now omits the chance sentence and says the range is too narrow. StudyView for a STORED overlapping study still shows the
  stored chance sentence (the page has no horizon logic; the analysis findings carry the caveat).

## statistics-4 (medium) small qualifying group chance statement: FIXED
- Reproduced: study_small_group_pvalue.py: 1 of 1 vs 3% -> p 1.38e-08 with "fewer than 1 time in 100".
- Root cause: insight gated on other_n only; two_proportions used the normal approximation with tiny expected counts.
- Change: plan/stats.py two_proportions: Fisher exact (two-sided) when any expected count < 5, `method` returned ("z"/"fisher_exact").
  insight.study baseline: below 30 qualifying sessions no chance sentence ("too small to say whether the difference is more than chance"), below 100
  on either side caution; `_study_short` requires min(n, other_n) >= 100. StudyView.tsx: same gate (f.n < TOO_FEW, f.n < ENOUGH caution).
- After: script prints exact p equal to Fisher and the "too small" sentence for all four cases.
- Tests: test_small_expected_counts_use_fishers_exact_test, test_one_qualifying_session_gets_no_chance_sentence.
- Stored: p_value of new studies/groups with small expected counts changes (larger, exact). Stored: 09541381a8ba gate changes when read (22 sessions:
  no chance sentence). Two-group difference p (result.py) also goes through two_proportions -> exact when counts small.

## verification-claims-1 (high) cost grid / recalculation when the account limits trades: FIXED
- Reproduced on the auditor's stored records (read-only, b_vc1_check.py): before, 5bf07fa842eb recostable yes and cell 1.00/5% = -9,290.80
  against a real run of -6,000.00; 97de9f479047 and f3d8bf482be8 recostable yes although their runs skipped entries for buying power.
- Root cause: compare.recostable measured ONE trade's share of the account on the account path at the record's own costs.
- Change (plan/compare.py): `_skipped_for_money(record)` -> recostable refuses when the run's own entries.skipped holds a buying-power reason;
  `_account_use(record, pnls)` walks trades in entry order, at each entry the buying power of EVERY position open at that moment (sweep with
  bisect) over capital + closed profit; `affordable_at(record, c, s, d, pnls)` does that walk at the asked costs. `recost` raises when not
  affordable; `rows_of`/view fall back to own costs with the reason in notes; `cost_grid` leaves an unaffordable cell None, with
  `empty[id]` reason and a sentence in `how`. (Frontend Costs.tsx and toolkit already handle None cells.)
- After: 5bf07fa842eb: 16 of 20 cells empty (incl. 1.00/5%), 0/0 cell = own net 4,484.00; the other two refused with the buying-power reason.
- Limit: the buying power of a trade is its recorded max_risk at its own costs (a debit grows slightly with slippage; the 25% threshold is the margin).
- Tests: tests/test_v13_fix_b_compare.py (empty cell + recost raises + view note; skipped-for-buying-power refused; open-together positions).
- Stored: no stored figure; comparisons are computed when read. Comparisons of small accounts / concurrent positions now show fewer cells.

## statistics-5 (medium) comparison pairs with no multiplicity correction: FIXED
- Root cause: compare.view ran up to 66 pair tests each worded at its own 5%.
- Change: compare.py `holm(ps)`; `paired` verdict moved to `_pair_verdict(pr, na, nb, p_adjusted, tests)`; view stores `p_adjusted` on every
  pair (equal to p_value with one pair), re-words verdicts from the adjusted value, adds a note "N pairs were tested ... (Holm's adjustment)".
- Test: 12 noise strategies x 250 sessions: at most one pair called unlikely to be chance; Holm vs its definition.
- Stored: none (computed when read). Toolkit compare_results passes `verdict` (adjusted wording); it does not yet copy `p_adjusted` into its
  pair keys (toolkit.py:1006 is not mine) - suggested one-word patch: add "p_adjusted" to that key tuple.

## verification-claims-8 (low) constant difference t = -2.7e15: FIXED
- Change: plan/stats.py `_usable(se, m)`: a standard error below 64 ulps of the mean counts as zero (mean_interval t/p None); compare.paired:
  `same_every_session` when every rounded difference is the same non-zero amount -> verdict "a fixed difference (such as a cost), not a matter of
  chance, so no test is made", t/p/sign_p None.
- Corrected existing test tests/test_v12_compare.py::test_a_clear_difference_is_said_to_be_unlikely_to_be_chance_...: it used an EXACTLY constant
  $8.00 difference and pinned "unlikely to be chance alone" (the defect); its differences now vary +-0.50 around $8.00.
- Tests: test_a_difference_of_the_same_amount_every_session_is_not_a_chance_statement, test_an_exactly_constant_sample_has_no_t_statistic.

## verification-claims-7 (low) comparison drawdown not the result's own: FIXED
- Change: compare.view full scope uses the record's own figures.max_drawdown_dollars (when not recalculated) with `drawdown_basis: "account"`;
  common scope and recalculated figures keep the entry-date running total with `drawdown_basis: "entry_date"`; a note when positions were held past
  their entry session. Test: test_the_full_scope_shows_the_results_own_largest_fall.

## verification-claims-4 (medium) two cost totals on quote-priced trades: FIXED
- Reproduced with f4_costs_two_totals.py: 5,136.95 (headline) vs 6,393.45 (analysis, answer, comparison).
- Change: insight.py `trade_slippage(t)` = backtest._leg_slippage summed over legs (lazy import; falls back to the stored trade slippage when legs
  carry no fills, e.g. older records), used by `before_costs`, `costs`; compare.trade_row uses it.
- After: the script prints 5,136.95 everywhere, difference 0.00. Tests: quote leg $4.50 not $14.50; legless trade keeps stored slippage.
- Stored: none (all stored backtests are trade-print, where the definitions agree). library.py:1031 `costs` column still uses t["slippage"]
  (not mine; suggested patch: use I.trade_slippage(t)).

## verification-claims-10 (low) "without its worst three, $0.00": FIXED
- Change: insight.backtest writes the three-trade clause only when n > 3. Test: test_three_trades_or_fewer_get_no_worst_three_clause.

## ai-bridge-12 (low) run_backtests `next` promises a comparison that is a note: FIXED
- Root cause: toolkit.py `next` tested `"comparison" in out` (also true for {"note": ...}).
- OUTSIDE OWNERSHIP plan/toolkit.py (tool_run_backtests `next`, 2 lines): the side-by-side sentence only when the comparison has `scopes`; otherwise
  "There is no comparison: <note> compare_results takes at most 12 of these result ids at a time." Also toolkit.py:1006 pair keys now include
  "p_adjusted" (statistics-5).
- Test: tests/test_v13_fix_b_batch_next.py (stubbed runs: 13 -> no comparison and the next says so; 2 -> comparison kept). Stored: none.

## statistics-6 (medium) optimizer ranks no-loser / no-drawdown configurations last; zero dropped from the front: FIXED
- Reproduced: optimizer_best_discarded.py scores [-inf, 1.5, 1.246], best B; front [B].
- Change: optimize/optimizer.py `UNBOUNDED_SCORE = 1000.0` and `unbounded_note(r, objective)`: profit_factor None with trades and a gain
  ("no losing trade"), calmar None with max_drawdown 0, CAGR > 0 and a gain ("no drawdown") score the cap (finite so the GP search and the averages
  work), each table row gets `objective_note`; Pareto arrays use an explicit None test (`_or_nan`) instead of `or np.nan`.
- After: scores [1000, 1.5, 1.246], best A for both objectives; front [A].
- Test: tests/test_v13_fix_b_optimizer.py. Stored: the one stored optimization has no such configuration (auditor); new optimizations with
  objective profit_factor/calmar may rank differently. The optimizer page could show `objective_note` instead of 1000 (frontend optimizer page
  is not in my files; not changed).

## statistics-7 (medium) Research Lab 'Consistent across years' only counts years above: FIXED
- Reproduced: study_years_direction.py: 30% vs 55% -> 'above the overall baseline in 0 of 8 years', [mixed]; mirror [supported].
- Change: research/stats.py study_robustness: side = sign of the whole-period lift; years counted on that side, each against its own year's
  baseline from baseline_sessions (>= 5 sessions; else the pooled one); text "below/above its own year's baseline in N of M years";
  direction check multiplied by the same side, with matching wording.
- After: both fixtures 8 of 8, [supported] both. Test: tests/test_v13_fix_b_research_years.py.
- Stored: computed when read; auditor's 3 stored studies (5ee864a4cf1f, 6471fd8bc38c, 71b67dcf14c1) now pass the years check (and the direction
  check where their end returns go with the finding). Positive-lift studies: the year check now uses each year's own baseline (can change N).

## statistics-8 (medium) matching says 'changes sign' for a matched estimate that is zero: FIXED
- Reproduced: matching_reverses_null.py: reverses 102 of 200 (93 with an interval including zero).
- Change: research/matching.py `_verdict`: 'reverses' only when the interval excludes zero on the other side (or no interval and other sign);
  otherwise 'not_distinguishable'. After: reverses 9 of 200 (all with interval excluding zero), not_distinguishable 180.
- Test: tests/test_v13_fix_b_matching.py. Stored: none (no stored 'changes sign').

## statistics-13 (low) rolling and Monte Carlo Sharpe without the risk-free rate: FIXED
- Root cause: metrics.series_payload rolling Sharpe and montecarlo.block_bootstrap used raw returns; the headline subtracts the rate.
- Change: metrics.py series_payload(..., risk_free=0.0) subtracts the daily rate in the 63-session window; montecarlo.py
  block_bootstrap(..., risk_free=0.0) subtracts it in each path's Sharpe (equity paths unchanged).
  OUTSIDE OWNERSHIP: api/results.py save_backtest passes `risk_free=cap.risk_free_rate`; api/app.py backtest_mc passes the stored
  config's risk_free_rate (one argument each).
- Test: test_rolling_and_monte_carlo_sharpe_subtract_the_risk_free_rate_as_the_headline_does (synthetic account earning exactly 4%).
- Stored: none differ (all 152 stored engine results ran with rate 0.0, per auditor); new runs with a non-zero rate get a lower rolling Sharpe.
  The Monte Carlo panel is computed on request, so for stored results with rate > 0 it now subtracts it.

## data-time-8 (low) legacy study VIX regime from the VIX file's previous row: FIXED
- Reproduced (sandbox clone, read-only): session 2026-11-27 used 26.80 (the Thanksgiving row) instead of 28.29.
- Change: research/study.py new `vix_prev_session(vser, ser, di)` (VIX row dated the instrument's previous session, None if absent), used for
  `vix_prev`. b_vix_check.py on the sandbox prints 28.29.
- Test: tests/test_v13_fix_b_research_vix.py. Stored: legacy studies with a VIX regime breakdown that include a session after a market holiday
  since 2022 (vix_prev of those rows and their regime bucket) differ on a rerun; stored files untouched.

## statistics-14 (low) signal-timed Research Lab study tested against a longer-window baseline: FIXED (no test, as the finding's interim fix)
- Reproduced: signal_baseline_window.py: 'Different from the baseline' ok=True, p 0.0000 for a noise signal.
- Change: research/stats.py study_block: for a signal-timed or sequence study no z-test and no week-resampled test (p None);
  study_robustness adds a failed 'Different from the baseline' check "no test: ... observed from the moment the rule fires and the baseline from
  every session's open ...". Verdict: "There is no test against the baseline for this study ..." [none].
  The full fix (measure the baseline over the same clock window, research/study.py) is not done.
- Corrected existing test: tests/test_v11_audit_leftovers.py::test_a_signal_timed_study_names_the_sessions_its_p_value_is_measured_against
  pinned a p-value against every session for a signal-timed study; it now asserts no p-value and the "no test" detail.
- Test: test_a_signal_timed_study_is_not_tested_against_a_baseline_measured_from_the_open. Stored: none (0 of 103 stored are signal-timed).
- Note: the 'Holds in later data' and 'Consistent across years' checks of such a study still compare against the open-to-close baseline.

## statistics-9 (low) contrast tests the most different category as if named in advance: FIXED
- Change: research/contrast.py `_perm_max` (max-statistic permutation over the categories, each shuffle re-picks its most different category),
  used for the categorical rows. Check: 60 random groups: old 18.3% < 0.05, new 6.7%.
- Test: tests/test_v13_fix_b_contrast.py (random groups <= 12%; a real difference still p < 0.01). Stored: none.

## statistics-10 (low) resampled p-value below the resampling floor: NOT FIXED
- The sub-floor t-approximation is deliberate and pinned by tests/test_v4_stats.py:92 ("must not be floored at 1/(draws+1) when many hypotheses
  are corrected for"). The suggested fix (floor at 1/(1+draws) plus ADAPTIVE resampling where a correction needs smaller p) touches four callers
  (lift_test, mean_diff_test, bootstrap_p, the paired test, graph.py:914) and the hypothesis/sensitivity corrections; flooring alone would make
  Holm over many cells unable to reach significance with 400-2000 draws. Left for a dedicated change.

## statistics-2 addendum: engine results t-stat and the results page
- analytics/metrics.py compute_metrics: `t_stat` from plan.stats.trade_mean_interval (per-session sums when trades overlap; None when too few
  stretches), with `t_stat_method`. Independent trades: same value as before. Test: test_the_engine_t_stat_of_trades_entered_together_uses_the_session_sums.
- frontend RunDetail.tsx: t-stat says "(per session)" with a tooltip when `t_stat_method` is "sessions"; Max DD tooltip says the starting capital
  is the first peak (results run before V13 left it out). `pnpm typecheck` passes.
- Stored: engine results with overlapping trades: metrics.t_stat of new runs differs (auditor: 1 stored engine backtest has dependent trades).

## statistics-12 benchmark part: NOT FIXED
- benchmark_return starts at the benchmark's close of the first session; the strategy's return starts before it. The fix needs the engine's
  daily row (engine/engine.py:1763, not mine) to carry the benchmark's previous close (or first open). Suggested: store `benchmark_prev_close`
  on the first daily row and use it as the base in metrics.benchmark_return and series_payload's benchmark line.

## Final check (04:49 PST)
- f6_chance_overlapping_trades.py on the auditor's stored records: the analysis now gives exactly the auditor's EXPECTED per-session figures
  (t -0.72 / p 0.4721 / -30.56..14.32; t -1.85 / p 0.0692 / -41.39..1.61); stored figures untouched.
- Tests run: `cd backend && .venv/bin/python -m pytest -p no:warnings -q tests/test_v13_fix_b_*.py tests/test_v12_insight.py tests/test_v12_compare.py
  tests/test_v11_backtest.py tests/test_v11_audit_leftovers.py tests/test_data_research_opt.py tests/test_v4_stats.py tests/test_v5_graph.py tests/test_v9.py`
  -> 339 passed, 0 failed. Also passed: test_v5_engine, test_v11_regression, test_v11_toolkit, test_v12_tools, test_v11_plan_api, test_v12_plan_execution,
  test_v11_toolkit_backtest, test_v11_posteval_withheld, test_v11_posteval_capped_study, test_v11_posteval_capped_readers, test_v11_mcp,
  test_v11_study, test_v11_agree, test_v11_audit_levels, test_v5_forward_ml, test_v3_stateful, test_v7_planner. Frontend `pnpm typecheck` passes.
- Edits outside my files (smallest exact): plan/backtest.py figures (2 lines), plan/result.py (3 lines), plan/toolkit.py (run_backtests `next`, pair key
  p_adjusted), api/results.py (risk_free arg), api/app.py (risk_free arg), tests/test_v11_audit_leftovers.py (2 pinned-wrong assertions),
  tests/test_v12_compare.py (1 pinned-wrong fixture). ENGINE_VERSION not touched; no stored result rewritten.
