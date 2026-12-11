# Fixes A: engine and plan backtest (owner A)

Started 04:19. Files owned: backend/strata/engine/**, plan/backtest.py, plan/audit.py, docs/PLAN_BACKTEST.md.
Shared new test helper: backend/tests/fix_a_fixture.py (SYNTHETIC trade-bar store builder, adapted from the auditor's fx.py).

## backtest-engine-1 (high): entry at the minute another strategy's position exits depends on strategy order
- Reproduced: e1_same_minute_exit_entry.py: from Mon 12 of 14 entries (+600 vs +700), from Fri 9 of 10; e1b: 3 or 2 of 4 by alternative order.
- Root cause: Backtester.run called each strategy's on_snapshot (its own exits then its own entries) strategy by strategy, so an entry of
  an earlier strategy saw a position that a later strategy closes at the same tick (max_concurrent_positions).
- Change: engine/engine.py `Strategy.phases()` (new, default None); `Backtester.run` computes `phased` once after on_start and at
  every tick runs every strategy's exit phase, then every strategy's entry phase (strategies without phases get on_snapshot whole
  in the second pass). engine/rules.py: `RuleStrategy.on_snapshot` = `exit_phase` + `entry_phase`; `phases()` returns them unless
  a subclass redefines on_snapshot (research/explain_day.py, engine/scan.py, api/ide.py keep their own). Module docstring updated.
- After: e1 14/14 (+700) and 10/10 (+500); e1b 4 trades (+200) in both orders.
- Test: tests/test_v13_fix_a_same_minute_exit_entry.py (3 tests; all 3 fail with RuleStrategy.phases patched to None, see
  fixes/prefix_check_e1.py; pass after).
- Existing tests: test_engine_hand, test_v5_engine, test_v7_engine, test_v12_engine_exits, test_v11_posteval_engine,
  test_v11_posteval_exit_basis, test_v12_plan_execution, test_v11_backtest: 256 passed.
- Stored results: plan backtests with more than one engine strategy and moments skipped as "a position was already open" at a
  minute another strategy closed: trade count and every figure change (more trades). The auditor's library scan found none of the 28
  stored plan backtests affected. Engine-configuration results with several strategies and an account-wide position or capital
  limit can also change (entries at a tick now see the exits of all strategies). Not re-run here.
- Not done: the suggested audit cross-check of "already open" skips against the trades (the root cause is removed instead).

## verification-claims-2 (high): every end-of-day or modeled backtest withheld
- Reproduced: f2_eod_always_withheld.py Part A: withheld, entries 2/2 and exits 2/2 "carries no entry_print_ts"; a modeled plan on the
  test_v11_backtest synthetic store was withheld the same way.
- Root cause: audit.py `_entry_prints` and `_kind_record` demanded trade-print times of every leg of an engine-7.1.0 record whatever
  the price mode; quote and model legs have none.
- Change: plan/audit.py: `SOURCE_OF` and `_source_problem` (new); `_entry_prints(..., prices)` and `_kind_record(..., prices)` take the
  run's price mode (from `_Data.prices`, i.e. the run, not the record). On intraday nothing changes. On end_of_day / modeled a leg
  must carry the price_source of that mode ("quote" / "model") and no print time or age; the price itself stays with the `prices`
  check. No age rule is added for quotes (the end-of-day snapshot is the 16:00 snapshot; the `prices` check compares with it).
- After: f2 Part A confirmed; synthetic modeled plan confirmed.
- Test: tests/test_v13_fix_a_audit_price_modes.py (3 tests, all fail with the old behaviour, fixes/prefix_check_vc2.py).
- Stored results: every end-of-day or modeled backtest stored as withheld since engine 7.1.0 would be confirmed if re-run (status
  withheld -> confirmed, figures appear). None of the 28 library backtests.
- Existing audit tests after the change: test_v11_plan_audit, test_v12_plan_audit, test_v11_toolkit_backtest: 156 passed.

## verification-claims-3 (high): strike never downloaded reported as "no strike near enough", coverage says complete
- Reproduced by reading the code path and by the new synthetic test (before the fix the Tuesday moment read "no strike near enough",
  no note, coverage detail "every one of the N contract-days ... is in the store's index"). The auditor's real-data scripts were not re-run.
- Root cause: plan/backtest.py `plain_reason` folded the engine's `contract_not_stored` "outside the stored strike range" into
  "no strike near enough"; nothing counted such moments as a store gap.
- Change (plan/backtest.py): `STRIKE_NOT_STORED` reason (new constant) given by `plain_reason` when the engine's reason holds
  "stored strike range" (at-the-money outside the band, or so many strikes beyond it); a note like the V12 note for unstored
  expirations; `coverage.entries_strike_not_stored` and a clause in the coverage check's detail; a sentence in the headline.
  docs/PLAN_BACKTEST.md section 4 table: the new reason. Decision: the result stays confirmed with the gap stated (same convention as
  the V12 "no option trades are stored for an expiration" skips), not withheld; the lead may decide otherwise.
- Not done: the audit does not verify skip reasons from the index (see verification-claims-9).
- Test: tests/test_v13_fix_a_strike_not_downloaded.py (2 tests).
- Stored results: no figure changes; skip reason wording, notes, headline and coverage block of new runs only. None of the 28
  library backtests has this skip (auditor's scan).

## backtest-engine-2 (medium): dividends on shares in a position
- Reproduced by reading (grep: dividends only used in early_assignment) and e6 output on file (pnl +94.00, no dividend note).
  Not re-run on real data.
- Root cause: the engine has no cash flow for stock legs on an ex-dividend date; nothing says so.
- Change (disclosure, not crediting): plan/backtest.py `dividends_left_out()` (new) builds the record block `dividends_left_out`
  (counted_in_figures false, trades, ex_dates, dollars, examples) from the store's corporate actions: shares held at the close of the
  session before the ex-date, signed by side; a note with the dollars; docs/PLAN_BACKTEST.md section 8 bullet.
- Why not credited: crediting needs a cash flow in Position/Account (equity, gross_pnl), a trade field, figures, and the audit's
  independent P&L recomputation from the fills plus its own reading of corporate actions; too large to finish and test safely in
  this window. That is the full fix and should be scheduled; the figures of such positions remain understated (long shares) or
  overstated (short shares) by the amount the block now states.
- Test: tests/test_v13_fix_a_dividends_left_out.py (2 tests).
- Stored results: no figure changes; new block and note on new runs. None of the 28 library plan backtests has shares.

## backtest-engine-3 (medium): percent-out-of-the-money / fixed strike filled with a traded neighbour
- Reproduced: e8_percent_otm_neighbour.py and e8d_fixed_strike_neighbour.py (bought the 505 call, withheld on `strikes`).
- Root cause: engine/selection.py applied the listed-strike rule only to atm/leg offsets; pct_otm and fixed chose among strikes that had
  printed so far (all_k from the snapshot).
- Change: engine/selection.py `_listed_nearest()` (new): the listed strike nearest the target (lower on an exact tie; the audit accepts
  either), refused beyond the listed band by more than half a spacing. `select_contracts` and `listed_not_traded` route pct_otm and
  fixed through it when `listed` is given (plans on trade bars), then demand a recent print of exactly that contract (NOT_TRADED).
  docs/PLAN_BACKTEST.md section 5 updated (the skip reads "the chosen contract had not traded in the five minutes before the entry",
  like atm; before the doc said "no recorded price within five minutes").
- After: e8 and e8d: status empty, 1 skip "the chosen contract had not traded...".
- Test: tests/test_v13_fix_a_listed_strike_percent_fixed.py (4 tests; skip without a recent print, taken and confirmed with one).
- Existing test corrected: tests/test_v11_backtest.py::test_a_percentage_out_of_the_money_is_the_listed_strike_nearest_it_or_no_trade
  pinned the skip wording "no recorded price within five minutes"; the behaviour (no trade) is unchanged, the words are now those of
  the listed-strike rule.
- Stored results: plan backtests with percent_otm or fixed strikes on trade bars: a trade that had a neighbour strike is now skipped
  (trades down, figures change) - those were withheld anyway by the audit's `strikes` check; the reason words of such skips change.
  Engine-configuration runs do not pass `listed` unless exact_strike_offsets is on, so they are unchanged. None of the 28 library
  backtests (all at the money).

## verification-claims-5 (medium): exit-at-close-of-expiration note says every exit missed the plan
- Reproduced in the new synthetic test (3 trades 0DTE call exit {"time": "close"}: old note present).
- Root cause: plan/backtest.py `_exit_note` counted every settlement that had an exit_requested_ts as waited, including one due at the
  very minute of expiration.
- Change: `_exit_note` counts a settlement only when `not insight.settled_as_planned(t)` (the analysis's own rule, imported lazily).
  plan/insight.py not edited.
- Test: tests/test_v13_fix_a_exit_note_at_expiration.py (2 tests; the first fails with the old rule, fixes/prefix_check_vc5.py).
- Stored results: no figure changes; the false note disappears from new runs. Stored records keep their note.

## backtest-engine-4 (low): dollar target/stop after a stage exit
- Reproduced: e9b_dollar_stop_after_stage.py: stop_loss at 13:00, pnl -60.00 (expected 12:00, +20.00).
- Root cause: engine/rules.py check_exits compared the whole position's gross P&L (with the stage's realised cash) against value x units
  LEFT.
- Decision: "dollars a unit" means a unit OPEN. Change (engine/rules.py check_exits): `open_pnl` = the open units' share of the entry
  cash + the open legs' value (equal to the whole P&L when no stage has closed units); dollar-mode target and stop compare it;
  `tgt_thr`/`stop_thr` (used by the intrabar-ambiguity flag and the breakeven stop) are converted back to whole-position terms; the
  exit explanation names both numbers. Percent mode unchanged (whole position over the original premium). engine/models.py:
  `Threshold` docstring states the meaning. Not changed: a dollar-mode trailing stop (`scale = u`) is still on whole-position peak P&L.
- After: e9b stop_loss at 12:00, pnl +20.00.
- Test: tests/test_v13_fix_a_dollar_stop_after_stage.py (2 tests: stop and target; both fail with the old formula by hand arithmetic:
  old target hit at 12:00 since +180 >= 120).
- Existing engine tests (posteval exit basis, posteval engine, v12 exits, hand, v5, v7, margin_execution) pass.
- Stored results: engine-configuration results combining exits.stages with a dollar target or stop: exit time, exit reason and pnl of
  trades that had a stage exit. Auditor: 0 of 152 stored engine results combine the two. Plans unaffected (no stages).

## backtest-engine-5 (low, latent): option bar stamped at or after the close used as the close price
- Reproduced: e2_after_close_bar.py: entry at 3.00 (the 16:05 bar), pnl -100.
- Root cause: engine/market.py expand_trade_bars clamped every bar's end to the close, including bars that start after it.
- Change: engine/market.py expand_trade_bars keeps only bars whose start is in [open, close); returns empty when none remain.
  Not done: refusing such rows at write time in data/store.py (not my file; the read side is now safe).
- After: entry 1.00, pnl +100, confirmed with stub and real audit.
- Test: tests/test_v13_fix_a_bar_after_close.py (2 tests: stub and real audit).
- Stored results: none (auditor's full scan found no bar at or after a close or before an open).

## backtest-engine-6 (low, suspected): beyond 20,000 skip signals, moments read "the engine never reached this moment"
- Reproduced in a unit test of Diagnostics (cap 2: 3 of 5 signals silently dropped, nothing counted). A >20,000-signal plan run was not
  built (the auditor did not run one either).
- Root cause: engine/engine.py Diagnostics.skip_signal dropped signals beyond 20,000 silently; plan/backtest.py then invented a reason.
- Change: engine/engine.py Diagnostics `signal_cap` (default 20000, None = keep all) and `signals_not_kept` (counted); Backtester kwarg
  `keep_every_skip` sets the cap to None. plan/backtest.py: the plan's engine run passes keep_every_skip=True; should a signal still be
  lost, an unaccounted moment gets `UNKNOWN_SKIP` ("not taken, for a reason the engine did not keep ...") instead of "never reached",
  and the check "every entry moment is a trade or skipped with a reason" fails (result withheld).
- Test: tests/test_v13_fix_a_skip_signal_cap.py (3 tests).
- Stored results: none (no stored plan reached the cap). `diagnostics` of new engine results carry two more keys.

## verification-claims-9 (low): METHOD overstated what the audit checks
- Not a script; confirmed by reading audit.py (SAMPLE = 200 for strikes and prices; entries detail "the run's own count of skipped
  entries explains them"; profit_and_loss recomputed on every trade except those with an exercised/assigned leg).
- Change: plan/backtest.py METHOD reworded (no digit): entry moment, exit and profit (from the fills, unless a leg was exercised into
  shares) on every trade; strike rule and stored prices on a sample spread over the period when prices are recorded; skipped
  entries carry the engine's own reasons, not verified by the audit. The toolkit shows the current METHOD for stored records too, so
  stored backtests will read the new sentence (wording only).
- Test: none new beyond the existing no-digit rule (checked by hand: no digit); tests/test_v11_posteval_withheld.py uses B.METHOD.
- Stored results: no number changes.

## Real-data confirmation (sandbox fixA-engine, made by mk_sandbox.sh; never the real data folder)
- e1d_real_data_order.py: from 2025-09-02: confirmed, 44 moments, 44 trades, +1280.00, no skip; from 2025-09-05: 41/41, +955.00
  (the auditor's expected values with max_open 2).
- e8b_percent_otm_real.py: SPY 44 confirmed; IWM 43 confirmed + 1 skip "the chosen contract had not traded..."; QQQ 44 confirmed.
- fixes/vc2_real.py: end-of-day 2023Q1 62 trades confirmed, modeled 2019Q1 61 trades confirmed, no failed check.
- fixes/vc3_real.py (plan of 764e04be06cd, Mar-Apr 2025): confirmed, 35 trades, 4 skips with the store-gap reason on 2025-03-10,
  04-04, 04-09, 04-21; coverage block entries_strike_not_stored 4; note and headline clause present.

## Tests run (final)
cd backend && .venv/bin/python -m pytest -p no:warnings -o console_output_style=count tests/test_v13_fix_a_*.py tests/test_v11_backtest.py
tests/test_v12_plan_execution.py tests/test_v11_plan_audit.py tests/test_v12_plan_audit.py tests/test_v11_toolkit_backtest.py
tests/test_v11_posteval_withheld.py tests/test_engine_hand.py tests/test_v5_engine.py tests/test_v7_engine.py tests/test_v12_engine_exits.py
tests/test_v11_posteval_engine.py tests/test_v11_posteval_exit_basis.py tests/test_margin_execution.py tests/test_v4_execution_data.py
tests/test_v5_market.py tests/test_v3_trades.py tests/test_v7_hires.py tests/test_v7_quotes.py tests/test_v7_expansion.py
-> 481 passed in 108.96s. (One earlier failure in test_v11_toolkit_backtest was an ImportError in plan/compare.py from another
engineer's in-progress change to insight.py; it passed on re-run.)

## New and changed test files
- new: tests/fix_a_fixture.py (helper, not collected), tests/test_v13_fix_a_same_minute_exit_entry.py, _audit_price_modes.py,
  _strike_not_downloaded.py, _dividends_left_out.py, _listed_strike_percent_fixed.py, _exit_note_at_expiration.py,
  _dollar_stop_after_stage.py, _bar_after_close.py, _skip_signal_cap.py, _method_sentence.py (24 tests).
- corrected: tests/test_v11_backtest.py (pct skip wording), tests/test_v12_plan_execution.py (two pinned coverage dicts gain
  `entries_strike_not_stored: 0`). Both outside my ownership list (tests), smallest edits.

## Not changed
- ENGINE_VERSION; no stored result rewritten. data/store.py (write-time refusal of after-close bars), plan/insight.py.
