# w7-words: the words of price exits (E2-4, R2-3) and the block range (E2-7)

Files edited: backend/strata/plan/insight.py, backend/strata/plan/stats.py (docstring only), backend/tests/test_v13_fix4_assistant_r1.py
(one existing assertion moved to a 7.2.3-shaped trade, see below), new backend/tests/test_v13_fix7_words_exits.py (10 tests). All records
in the tests are SYNTHETIC.

## E2-4 words: a stop or target reached on last known prices and never carried out. REAL (accepted by the lead; the engine side is "eng"'s)
- Root cause (words side): insight had no reading of the new 7.2.4 fields, so a trade closed by a time exit or settlement while its stop
  stood read "planned closing time, on time" with no word of the stop, and "Targets and stops carried out late" was silent.
- Change (insight.py): `unfilled_exit(trade)` reads `trade["price_exit_unfilled"]` (reason, condition_ts as ISO or Unix seconds,
  waited_for, level_pnl, beyond_level_dollars). `exit_words` puts it first: "stop reached 10:04 on last known prices, never carried out
  (the 95 put had no recent trade while it stood); closed at 15:45 (planned closing time, on time)". `exit_detail` adds a sentence to
  the note ("Before that, the stop was reached at 10:04 on the legs' last known prices, but the 95 put had no recent trade while it
  stood, so it was never carried out. The trade ended $41.50 beyond the stop's level (at recorded prices).") and a new key
  `unfilled_price_exit`. `late_exits_finding` (same id and title) appends, when `never_carried_out` > 0: how many, how many stops (and
  targets or trailing stops), how those trades ended (counted from the trades' exit_reason), and `never_carried_out_beyond_stop_dollars`.
  It is also given when none was late but some were never carried out. Absent keys or a 0 count: nothing (never "0").
- Records without the new keys: every existing word unchanged (tests assert the exact old strings).
- Tests: test_v13_fix7_words_exits.py, 7 tests for E2-4. Against the committed insight.py (copy of the package in
  $S/words7/old with `git show HEAD:backend/strata/plan/insight.py`) 6 of them FAIL; the 2 guard tests that pin unchanged words pass on
  both, as they should (8 failed, 2 passed over the whole file).
- Seen fixed: on synthetic records with exactly the LEAD.md names (printed wordings above). NOT seen end to end on a real engine
  record: at 08:12 the engine does not yet write `price_exit_unfilled` (grep finds only the config.py comment). When "eng" lands it, run
  $S/review2/engine2/a2_plan_audit.py S2 and look at the trade's exit_words.

## R2-3: a stop or target of a record before engine 7.2.3 worded "on time" / "fired at". REAL, reproduced
- Ran $S/review2/results/old_stop_words.py before: "exit_words: stop, on time", note "Closed when the plan's stop fired, 14:13, ...".
- Root cause: with no `price_exit`, `late_exit` returns None (right) and the words fell through to the stored kind "on_time".
- Change: `reach_not_recorded(trade)` = exit_reason is profit_target/stop_loss/trailing_stop, no `price_exit`, and trigger_basis is not
  "recorded" (7.2.3+ write both). Then `exit_words` -> "stop, carried out 14:13 (whether its level was reached earlier is not recorded
  before engine 7.2.3)"; `exit_detail` label "carried out; when its level was reached is not recorded" and the note "Carried out by the
  plan's stop, 14:13, ... whether it was reached earlier is not known." (never "fired"; the older_trade note's "Closed when ... fired"
  becomes "Carried out by ..." too). "How the exits were made" no longer counts them among the exits "made at the planned time": they are
  a bit of their own and `numbers.price_exits_reach_not_recorded`. The stored `kind` (on_time) and the exit-kind counts are unchanged.
- After: the same script prints "stop, carried out 14:13 (whether its level was reached earlier is not recorded before engine 7.2.3)",
  label without "on time", note without "fired"; the stale notice now has eng's affected.py sentence as well.
- Tests: 3 in test_v13_fix7_words_exits.py; all 3 FAIL against the committed insight.py.
- Existing test changed: tests/test_v13_fix4_assistant_r1.py::test_a_trade_closed_by_its_stop_says_the_stop_fired... used an old-shape
  stop (no price_exit) and expected "Closed when the plan's stop fired" (the behaviour R2-3 corrects). It now gives that stop a 7.2.3
  `price_exit` for the "fired" assertion (unchanged), and asserts the old shape says "Carried out by the plan's stop" and never "fired".
  Comment in the test says why. Nothing was weakened.

## E2-7: the 95% block range on short outcomes. MEASURED; NO CHANGE (the 4x blocks do not reach 5% within sampling error)
- $S/words7/calib4.py (SYNTHETIC driftless walk, current tree, 2,000 draws each, sampling error +-0.5), outputs
  $S/words7/calib_3x.out and calib_4x.out. Miss rate of the 95% range, 3x window (now) -> 4x window:
  span 2: 4.4 -> 4.4; span 3: 6.0 -> 5.3; span 5 / 1500 sessions: 5.8 -> 5.5; span 5 with a condition: 6.3 -> 5.7;
  span 5 / 400 sessions: 7.0 -> 6.7; span 8: 7.2 -> 7.1; span 9 / 800: 6.2 -> 5.9; span 10 (not under 10): 7.0 -> 6.8.
  Span 5/400 (6.7) and span 8 (7.1) stay 3-4 sampling errors above 5%, and the miss is ~7% at span 10 too, so the fault is not only
  under 10 sessions. Per the lead's rule nothing was changed in the calculation, and no affected.py entry is proposed.
- Only the docstring of `block_mean_interval` was corrected (it claimed 5.2-6.3%; it now says 4.4-7.2% and what was tried). No page text
  claims a miss rate. Open for the owner: say "about 93%" for spans 3-10, or a small-sample correction (the t with G-1 is not enough).

## Stored results affected
- No figure, trade or count of any stored result changes (words only). Older 7.2.2-and-before backtests with target/stop exits read
  differently (R2-3); the affected.py entry "users-r1-A2" is eng's and is already in the tree.

## Tests run
- tests/test_v13_fix7_words_exits.py: 10 passed (8 fail without the fix, 2 guards pass on both).
- The insight/stats related files (test_v12_tools, test_v12_insight, test_v12_library, test_v13_fix4_assistant_w5, test_v13_fix_b_compare,
  test_v13_fix6_reporting, test_v13_fix7_words_exits, test_v13_fix_b_study_significance, test_v13_fix3_stats_overlap,
  test_v13_fix4_assistant_r1, test_v13_fix_b_trade_significance, test_v13_fix_a_exit_note_at_expiration, test_v13_r2_groups_test,
  test_v13_r2_break_even, test_v4_stats, test_v13_fix3_stats_any, test_v13_fix3_stats_pairs, test_v13_lab_stats): all pass but one,
  test_v12_tools.py::test_a_result_run_again_names_the_one_it_was_run_again_from_and_never_itself (KeyError 'run_again_from' for
  "0123456789ab", a record that is not stored): that is the assistant engineer's R2-7 change in toolkit.py, not these words.
- `.venv/bin/python -c "import strata.api.app"`: OK.

## NOT done
- End-to-end check of E2-4 on a real 7.2.4 record (engine field not written yet at the time of this pass).
- The trade filter's exit-kind counts still put old stops under "On time" (the kind is the stored contract; only words changed).

## PATCHES FOR OTHERS
1. backend/strata/plan/toolkit.py (assistant): the assistant's legend of exit kinds should say the two new cases, so it does not call
   them "closed at the planned time". Old text (end of EXIT_KINDS):
       "not traded: say when it was reached and how much later it was carried out (`exit_words`). Never describe a delayed, "
       "settled or older_trade exit as made at the planned time at that minute's price")
   New text:
       "not traded: say when it was reached and how much later it was carried out (`exit_words`). A target or stop of a result made "
       "before engine 7.2.3 has no record of when its level was reached: say only when it was carried out, as `exit_words` does. "
       "`exit_words` that begin \"stop reached\" or \"target reached ... never carried out\" = a price rule met on last known prices "
       "that was never carried out (engine 7.2.4): say it. Never describe a delayed, "
       "settled or older_trade exit as made at the planned time at that minute's price")
2. Optional, backend/strata/plan/toolkit.py `_trade_row` and backend/strata/plan/library.py trade row: add the structured object beside
   the words, e.g. in `_trade_row` after `row["exit_late"] = late`:
       unf = IN.unfilled_exit(t)
       if unf:  # a target or stop reached on last known prices and never carried out (engine 7.2.4, review 2 E2-4)
           row["exit_unfilled"] = unf
   (the words already reach both through `exit_words`; the trade view gets `exit.unfilled_price_exit` from exit_detail.)

## Browser tests affected
- None changed. The pages show the server's `exit_words` and `exit.note` (TradeSheet.rowExitWords / trade-exit), so the new words reach
  them without a page change. grep of frontend/e2e: zz_w4_result_pages.spec.ts:97 ("Stop, on time") strips `exit_words` from the
  rows and checks the page's own fallback for an older server; zz_w5_result_pages.spec.ts:44 injects its own `exit_words`. Neither reads
  the server's words, so neither is affected. Browser specs were not run (no page change).
