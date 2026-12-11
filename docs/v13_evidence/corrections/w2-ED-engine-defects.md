# w2-ED-engine-defects: settlement float noise, print age, benchmark base, stale VIX fallback

## Outcome
Four engine fixes went in. Each has a regression test, and each test FAILS on the HEAD code (checked against a `git archive HEAD` copy in
$S/ed_old) and PASSES on the working tree.
1. recompute-backtests-1 (settlement against float32 closes): FIXED in the engine and, separately, in the audit.
2. recompute-backtests-2 (print age measured from the bar end): FIXED in the engine and, separately, in the audit. Ages are now limited by the
   bar's START, so a trade is at most 300 s old.
3. statistics-12, benchmark part: the ENGINE PART IS DONE. Each daily row now records `benchmark_prev_close`. The metric still has to read it,
   in analytics/metrics.py, which is not my file (patch below).
4. data-time-2, engine part: FIXED. The legacy `vix` value and the modeled-chain volatility no longer use a VIX row of any age.

## Files changed
- backend/strata/engine/market.py
  - New `TRADE_BAR_SECONDS = 60`.
  - New `DayChain.print_start`: the oldest moment a row's price can be from. For a trade-bar row this is quote_ts - 60; for a quote it is the
    quote time.
  - The official closes are rounded to the cent in `UnderlyingSeries` (`np.round(..., 2)`).
  - Updated the expand_trade_bars docstring.
- backend/strata/engine/engine.py
  - Stale-mark check: a trade-based leg is stale when t - (quote_ts - 60) > max_age.
  - settle_expiring: the intrinsic value is rounded to the cent before the worthless test (218.01 - 218 = 0.00999... in floating point).
  - `vix` fallback: the previous VIX close is used only when it is dated on or after the instrument's previous session; otherwise NaN.
  - Modeled-chain volatility: same rule (`fresh`).
  - The daily row gets `benchmark_prev_close` (new static method `_bench_prev_close`).
- backend/strata/engine/selection.py
  - The stale filter and the two listed-strike recency checks use `print_start`.
  - In the "all candidates filtered" branch, an atm_offset leg whose money is outside the stored strike band is reported as "outside the stored
    strike range" (contract_not_stored).
  - Why the second change was needed: without it, test_v7_readiness failed. An order that expires 5 minutes after a print in the minute before
    its signal now finds every neighbour stale first, so the more basic reason (the contract is not stored at all) was lost.
- backend/strata/engine/rules.py
  - The listed-contract recency check uses print_start.
  - Selection wording: "printed A-Bs earlier, in the one-minute bar ending As before". It used to say "printed 0s earlier".
- backend/strata/plan/audit.py (independent recomputation; nothing imported from the engine)
  - `_Data.official_close` rounds to the cent.
  - `_Data.price` and `_recent` accept bars that START at most 300 s before the minute: range m-1 .. m-5, where it used to be m-1 .. m-6.
  - Entry age check: bar-end age is 0 to 240 s. Entry-bar staleness is measured from the bar start.
  - Exit checks: older_trade at the decision means a bar-end age of 60 to 240 s. "More than 300" means bar-end age + 60 > 300, at the decision
    and for delayed exits.
  - Docstring updated.
- New tests:
  - backend/tests/test_v13_fix2_engine_print_age_settlement.py: 8 tests on a SYNTHETIC store (fix_a_fixture), each run with the audit stubbed
    and with the real audit.
  - backend/tests/test_v13_fix2_engine_vix_benchmark.py: 5 tests on SYNTHETIC series.

## Verification (what I ran, what it printed)
- Root causes confirmed by reading the code (lines as found):
  - market.py applied the official closes unrounded.
  - engine.py `intr < 0.01` received 0.0099999.
  - audit.py's intrinsic came from the same unrounded close.
  - expand_trade_bars sets `end = ts + 60`, and every age test was `t - quote_ts <= 300`.
  - engine.py vix fallback: `return float(ser.d_c[i]) if i >= 0` with no age test.
  - The modeled chain did the same with `float(vser.d_c[pi]) if pi >= 0`.
  - metrics.benchmark_return = b[-1]/b[first finite] - 1, where b[0] is the close of session 1. The strategy's rets start from `initial`,
    before session 1.
- New tests, working tree: 13/13 PASSED.
- The same tests on HEAD code: 9 FAILED. The 2 "uses the bar that started 300 s before" cases and the 2 positive VIX cases pass there too,
  as they should. HEAD showed exactly the reported defects:
  - entry filled from the 301-360 s bar: `'confirmed' == 'empty'`;
  - exit at 2.00, not 3.00;
  - settlement `0.0 == 0.01`;
  - real audit `'withheld'`;
  - stale VIX used;
  - no `_bench_prev_close`.
- Real data, in-process on sandbox `$S/sandbox/ed-engine` (copy-on-write clone), script $S/ed_run_plans.py, plans from
  findings/recompute-backtests/plans.json:
  - Plan 10 (IWM 2025-07-01 218 call held to expiration): `status confirmed trades 1 net -32.66`. Leg `(218.0, 0.3296, 0.01, 'cash_settled')`.
    The stored reference had exit 0.0 and status withheld.
  - Plan 7 (SPY 0DTE call, 720 trades): `confirmed 720 sum of trade pnl -9990.51 figures net_pnl -9990.51`. The reference had figures
    net_pnl -9990.4829, against an exact value with cent closes of -9990.51.
  - Plan 6 (QQQ call spread, 703 trades): `status confirmed ... net -9645.31`; exit kinds `{'on_time': 485, 'older_trade': 175, 'delayed': 43}`;
    max exit bar-end age 240.
    - The reference (strata_6_trades.json): on_time 485, older_trade 183, delayed 35, net -9572.12.
    - So 8 exits moved from older_trade to delayed (the finding's "8 of 703"), and net changed by -73.19. The real audit confirms it.
  - (The toolkit route through st.py could not start its worker process in this environment: multiprocessing spawn failed inside the tool's
    sandbox. That is why I ran the plans in-process with strata.plan.backtest.run, the function the worker calls.)
- Related suites:
  - Command: tests/test_v11_backtest.py test_v12_plan_execution.py test_v13_fix_a_*.py test_v13_fix_b_metrics.py test_v13_fix_c1_*.py
    test_v13_fix_c2_{events,fingerprint,iv_halfdays,import}.py test_v13_fix2_engine_*.py test_v11_audit_leftovers.py test_v11_plan_audit.py
    test_v11_posteval_plan.py test_v11_posteval_withheld.py test_v12_engine_exits.py test_v12_fill.py test_v12_plan_audit.py test_v12_insight.py
    test_v6_bars.py test_v7_hires.py test_v7_engine.py test_v5_engine.py test_v3_trades.py test_v7_replay.py test_v6_audit.py test_v9.py
    test_v7_readiness.py test_v11_toolkit_backtest.py test_v7_performance.py test_v12_library.py test_v11_posteval_capped_readers.py
  - Result: 651 passed, 1 skipped, 3 failed.
  - The 3 failures are all in test_v11_posteval_withheld.py and are not caused by this change:
    - each asserts tool-description text (get_trades, run_backtest, get_trade descriptions);
    - the same file passes on the HEAD copy;
    - strata/plan/toolkit.py, guide.py and mcp_server.py are being edited in the working tree by other engineers.
    - Names: test_the_trade_tools_hand_a_withheld_backtests_trades_over_only_as_unconfirmed,
      test_a_confirmed_backtest_says_how_many_trades_had_their_prices_read,
      test_a_leg_hands_over_how_its_exit_was_priced_when_the_record_says.

## Effect on stored results (none were altered; these change when re-run)
- Settlement fix:
  - Every backtest with an expiration settlement, or shares closed at an official close, now uses cent closes.
  - Net figures move by fractions of a cent per settled trade (plan 7: -9990.4829 -> -9990.51).
  - A $0.01 settlement on a day whose close is stored just below X.01 is now paid. The reference found only IWM 2025-07-01, strike 218 calls,
    in 2024-2026; plan 10 and plan 11 trade 326 each gain $1 a contract.
  - Plan 10 goes from withheld to confirmed.
  - Day-level rules that read the daily close also see the cent value (differences under a cent).
- Print-age fix:
  - Backtests on intraday option trade bars: entries or exits whose only recent print was in the bar that ended exactly 300 s before (a
    trade 301-360 s old) no longer fill there. An entry waits or expires; an exit is delayed to the next recent print, or goes to the
    close or settlement.
  - Reference sizes for exits: plan 6, 8 of 703 (recomputed above: net -73.19); plan 2, 1 of 719; plan 5, 1 of 712. I did not count entries.
  - The recorded `*_print_age_seconds` keep their meaning (seconds since the END of the bar), and their maximum is now 240.
  - Some skip reasons change from contract_not_stored to no_recent_trade. The selection.py change keeps the strike-range reason first for
    atm_offset legs.
- VIX fix: only legacy-engine runs with a VIX condition, or modeled-chain runs, on sessions with no VIX row change. Such a session now gets no
  VIX value (the modeled chain falls back to realised volatility) when the last VIX row is older than the instrument's previous session.
  Up-to-date data is unchanged.
- benchmark_prev_close: no stored figure changes until analytics/metrics.py reads it (patch below). Daily frames gain one column.

## NOT done / not verified
- analytics/metrics.py benchmark_return and series_payload still start from session 1's close (not my file; patch below).
- plan/insight.py still describes an older_trade exit as "which was N minutes old", from the bar-end age. With the fix, that understates the
  trade's age by up to 60 s (not my file; patch below).
- docs/PLAN_BACKTEST.md wording not reviewed (not mine).
- ENGINE_VERSION not bumped: strata/config.py is not mine. Results made under "7.2.0" at HEAD and now differ, so a bump is recommended
  (patch below).
- Plans 2 and 5 were not re-run on real data. Their sizes above come from the reference.
- The tool path (st.py and the worker) was not exercised, because the worker could not spawn here.

## PATCHES FOR OTHERS
1. backend/strata/config.py (lead):
   - Old: `ENGINE_VERSION = "7.2.0"`
   - New: `ENGINE_VERSION = "7.2.1"`
   - Reason: settlement and print-age results change. Check tests/test_v13_mac_app.py, which mentions 7.2.0.
2. backend/strata/analytics/metrics.py, statistics-12 consumer:
   - Old:
     ```
         b = daily["benchmark"].to_numpy().astype(float)
         if np.isfinite(b).sum() > 1:
             m["benchmark_return"] = b[-1] / b[np.isfinite(b)][0] - 1
     ```
   - New:
     ```
         b = daily["benchmark"].to_numpy().astype(float)
         b0 = float(daily["benchmark_prev_close"][0]) if "benchmark_prev_close" in daily.columns and daily["benchmark_prev_close"][0] is not None else math.nan
         if np.isfinite(b).sum() > 1:
             # from the close before the first session (as the strategy's equity starts from `initial`); else the first close
             m["benchmark_return"] = b[-1] / (b0 if math.isfinite(b0) and b0 > 0 else b[np.isfinite(b)][0]) - 1
     ```
   - In series_payload:
     - Old: `first = b[np.isfinite(b)][0] if np.isfinite(b).any() else np.nan`
     - New: the same base (b0 when finite and > 0, else the first finite b).
   - Reason: the benchmark's return left out session 1. Effect: every stored engine result's benchmark_return and benchmark line change by
     session 1's benchmark move.
3. backend/strata/plan/insight.py (~line 222, older_trade):
   - Old: `(f", which was {_span(age)} old." if age else ", made in the five minutes before.")`
   - New: `(f", made in the one-minute bar that ended {_span(age)} earlier ({int(age)}-{int(age) + 60} s before)." if age else ", made in the five minutes before.")`
   - Reason: exit_print_age_seconds counts from the bar's end, and the trade is up to 60 s older (recompute-backtests-2).
4. Toolkit/guide owners: tests/test_v11_posteval_withheld.py fails 3 tests on tool-description text in the working tree. It passes at HEAD.
   This is not caused by the engine.
