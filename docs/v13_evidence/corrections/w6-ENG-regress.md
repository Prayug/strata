# w6-ENG-regress: the engine passes its older tests again (V13 fix 6)

Private copies used for bisecting and as the "before" of the harness (never a git checkout/stash in the repository):
- $S/regress/tree  = the working tree's backend/strata + tests as they were at 07:13, before any change of mine (the "before").
- $S/regress/tree2 = the same with only the official-close rounding of market.py undone (bisect of the research failures).
Sandbox: $S/sandbox/regress6 (mk_sandbox.sh, copy-on-write market store). Logs and scripts: $S/regress/.

## Failures found that involve my files: 9 tests, two causes

### Cause A: print age from the bar's start (w2-ED-engine-defects item 2) x the order of checks in select_contracts (5 tests)
Tests (all passed at e526ec0):
1. test_v7_expansion::test_a_percent_out_of_the_money_strike_beyond_the_band_is_not_replaced_by_the_outermost_one
2. test_v7_expansion::test_a_fixed_strike_is_that_strike_or_no_trade
3. test_v7_expansion::test_a_delta_or_premium_target_the_band_cannot_reach_is_not_filled_at_its_edge
4. test_v7_expansion::test_a_strike_whose_neighbours_have_not_traded_is_not_filled_somewhere_else
5. test_v7_experiment::test_a_configuration_reports_the_signals_the_stored_observations_could_not_price (fetchable 2 == 10)

Cause, verified: the fixtures print in the 09:59 bar (quote_ts 10:00); the signal is 10:00 and the order works until 10:05. Since
w2-ED's change of `selection._filters` (`t - ch.print_start <= max_age`, print_start = bar end - 60) every print is stale at 10:05,
the order's last minute (age 300-360 s). select_contracts returns "all N candidates filtered (stale_quote=N)" BEFORE it reaches the
stored-band check of pct_otm / fixed / delta / premium / strike counts, so a contract beyond the stored band (515 call, band 495-505)
was counted no_recent_trade (rules.py second branch: no marker words) and the readiness check said "stale" instead of "contract".
w2-ED had seen it for atm_offset only (special case in that branch) and wrote "Some skip reasons change from contract_not_stored to
no_recent_trade". The order of rules.py's two branches was not the cause (the first branch is not taken: a snapshot exists at every
minute). Bisect: in $S/regress/tree, putting `quote_ts` back in that one line of _filters makes all 12 test_v7_expansion tests pass;
test_v7_experiment fails on the pre-fix copy (`2 == 10`) and passes after.

Which is right: the tests, for the kind (the product rule: a contract outside what is stored is "not stored", never "did not trade
recently"). The print-age correction itself is right and stays.

Fix (selection.py): new `_beyond_band_when_all_filtered`, called in the all-filtered branch on selective data in place of w2-ED's
atm-only block. It makes the same stored-band tests, in the same order and with the same words, as select_contracts makes when some
candidate is usable: pct_otm target, fixed strike, the money (atm_offset), strike counts (atm_offset/leg_offset "strikes"), the money
+p%. These need no price. A delta or a premium does: it is judged, for these words only (nothing is filled from it), on the prints
whose bar ENDED within max_age (the prints that were usable before fix 2); with none, it is not judged (stays no_recent_trade). No
trade can change (the branch returns None either way).

Readiness words (tests 2 and 4, three assertions): at 10:05 no stored strike has a usable print under the corrected age rule, so the
old words "strike 503 has no usable trade print ... (nearest printed: 504)", "(the nearest with one is 499)" and "no contract near
|delta| 0.85 has a usable trade print (the nearest with one is ...)" named a neighbour "with a usable print" that the corrected rule
refuses. These three expectations were updated, each with a comment naming V13 fix 2 / w2-ED item 2 and why, to the exact new detail
"no usable trade print between 10:00 and 10:05 (leg lc: all 11 candidates filtered (stale_quote=11))". The counts there
(no_recent_trade), trades == [] and status "stale" are asserted unchanged. Nothing else in any test was changed.

### Cause B: official closes rounded to the cent (w2-ED-engine-defects item 1) (4 tests)
6-9. test_v4_research::test_vectorised_outcomes_reproduce_the_session_by_session_study[preds2-oc2, preds3-oc3, preds5-oc5, preds6-oc6]
(failed in suite_0720.log and in my run: end return 1.92168 vs 1.9249, about 0.003 points apart; tolerance 1e-3).
Cause, verified: market.py `oc = np.round(official close, 2)` moves every close, including closes that really have fractions of a
cent (the synthetic store; an adjusted series would be the same); the study engine reads UnderlyingSeries, the session features read
the closes unrounded, so the two calculations no longer agree. Bisect: $S/regress/tree2 (only that line undone): 13 passed.
Which is right: the test (two calculations of one figure must agree; a real sub-cent close must not be moved: no invented price).
The intent of item 1 (218.00999450683594 is 218.01 stored as float32) is right and kept.
Fix: market.py `cent_close`: a close is snapped to the cent only when it lies within float32's rounding of a cent (2e-7 of the price,
three times float32's resolution); otherwise kept. audit.py `_Data.official_close` applies the same rule with its own code (nothing
imported from the engine). On real data (cent prices stored as float32) the result is exactly item 1's.

## Step 3: one decision for the kind of refusal
Done as the shared function (the safe option in the time): selection.py `NOT_STORED_WORDS` and `refusal_is_not_stored(why)`; both
branches of rules.py `_try_fill` call it (the words of the reasons are unchanged). Behaviour is identical in the first branch: its
reason comes from `listed_not_traded`, which returns only "... expiration in the stored chain" (not stored, as before) or "the chosen
contract ... had not traded ..." (no recent trade, as before), never the strike-range words. Pinned by
tests/test_v13_fix6_engine_refusal_kind.py: the kind of each of the 42 refusal texts selection.py and engine.py (Context.select,
_inexact_offset) can give, enumerated from the source; a tripwire that counts the refusal sites in selection.py (51) and
_inexact_offset (2) and fails when one is added or removed without being classified; that rules.py has no word test of its own left.
NOT done: returning the KIND from select_contracts beside the words (about 50 return sites; not safe in 40 minutes).

## Proof
- New tests: tests/test_v13_fix6_engine_refusal_kind.py (48) and tests/test_v13_fix6_engine_cent_close.py (3): all pass. On the
  pre-fix copy the two end-to-end ones that pin cause A fail (`assert ([] == [] and {'no_recent_trade': 1} == ...`): the +8 strikes
  beyond the band, and the delta beyond the band.
- Differential harness: $S/regress/diff_regress.py (a copy of exits/diff_exits.py: trees before=$S/regress/tree, after=the
  repository, sandbox $S/sandbox/regress6, output $S/regress/out, and NOTHING stripped: every field of every record compared).
  37 plans (the 32 of perf2/diff2.py + 5 at zero slippage) on real SPY/QQQ/IWM data. The "after" run started 07:23:47, after
  every code change of mine (selection, rules, market, audit). RESULT ($S/regress/compare.txt): 37 of 37 IDENTICAL in every field
  (only wall-clock fields dropped by diff2._clean), trades changed 0 on each, nets equal (e.g. r10 -32.66, r6 -9645.31, z_r3
  -2759.7), statuses equal (35 confirmed, y_hold_multi and y_weekly_time withheld on both). So on these plans no trade, price,
  figure, count or reason changed; the snapped closes equal the rounded ones on real data.

## Tests run (cwd backend, .venv/bin/python -m pytest -p no:warnings --timeout=900)
- Final, 07:27-07:29, after the last code change: the 70 files of $S/regress/files_all.txt (every test_v7_*, test_v9*.py,
  test_v10_heldout, test_v11_backtest, test_v12_plan_audit, test_v13_perf_identity, every test_v13_fix*_engine_* incl. the two new
  ones, test_lookahead_repro (the no-look-ahead test), and every other file that imports strata.engine / strata.plan.backtest /
  strata.plan.audit, test_v2..test_v6 among them): `1178 passed, 1 skipped in 130.49s`, 0 failed ($S/regress/final_tests.log).
  There are no test_v8_* or test_v11_engine* files.
- Also after the changes: test_v13_rs_results, test_v13_fix4_engine_ladder_words, test_v13_fix5_engine_exits_audit (46 passed),
  test_v13_fix4_assistant_r1 + test_v13_int_b (27 passed; they read affected.py), test_v6_ml (6 passed).
- Before the market/audit change the same list minus one file gave `4 failed, 1171 passed, 1 skipped` (the 4 test_v4_research).
- `.venv/bin/python -c "import strata.api.app"`: `import ok` after the last edit.

## Stored results
- Cause A fix: for the boundary case it restores what e526ec0 recorded (a correction of tonight's uncommitted code). It also
  changes what a record from BEFORE tonight would say in one case: a skipped entry whose target (pct_otm, fixed, strike count, money
  +p%) lies beyond the stored band at a minute when even by the bar's end no stored contract had printed within 5 minutes; 7.2.0
  counted it no_recent_trade ("no recorded price within five minutes" in a plan record), now contract_not_stored (the strike is not
  stored). No trade, price, figure or trade count changes; only the count of skipped entries by reason (and their words). ENGINE_VERSION
  7.2.3 is not released and is already above the 7.2.0 of older records, so no new version: affected.py gets
  Fix("v13-fix6-not-stored-kind", "7.2.3"), "may be" (None) for a backtest whose skipped entries include "no recorded price within
  five minutes", else not affected.
- Cause B fix: on cent prices stored as float32 identical to item 1 (already in affected.py as recompute-backtests-1, 7.2.1); a
  genuinely sub-cent close is what e526ec0 used. No new entry.

## Files changed (mine)
backend/strata/engine/selection.py, backend/strata/engine/rules.py, backend/strata/engine/market.py, backend/strata/plan/audit.py,
backend/strata/plan/affected.py, backend/tests/test_v7_expansion.py (3 expectations, with comments), docs/PLAN_BACKTEST.md (one row),
new backend/tests/test_v13_fix6_engine_refusal_kind.py, backend/tests/test_v13_fix6_engine_cent_close.py.

## Failures in suite_0720.log NOT caused by my files (untouched)
test_v12_tools::test_the_mcp_server_lists_the_new_tool_and_keeps_the_conversation_with_every_result; test_v13_fix_d_jobs (3:
worker that cannot be started, done clears an error, error scrubbed of credentials); test_v13_r2_break_even::
test_a_plan_with_a_stop_gets_the_reason_and_no_number; test_v6_ml::test_the_final_test_is_pinned_to_what_validation_froze. Run alone
at 07:25 all of them pass (44 passed; test_v6_ml 6 passed, also on the pre-fix copy): mcp_server/jobs/breakeven/research.ml are
other engineers' files in progress; test_v6_ml looks order- or load-dependent.

## NOT done
- The refusal KIND returned by select_contracts (step 3, first option).
- strata/data/planner.py (not mine) still classifies the readiness by its own words ("beyond / outside the stored strike range"). It
  calls select_contracts without the listed strikes, so the ladder-gap words never reach it and those two words cover every
  not-stored refusal it can get today; it could call selection.refusal_is_not_stored instead (not needed for any test).

## PATCHES FOR OTHERS
None needed: every change was in my files.
