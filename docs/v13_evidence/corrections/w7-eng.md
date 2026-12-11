# w7-eng: engine 7.2.4 (review2 LEAD items 1 to 7 for key "eng")

Window 08:04-08:24 PST by `date`. Git read-only. Sandbox: $S/sandbox/eng-w7 (made by mk_sandbox.sh). "Before" tree for every
comparison: $S/w7eng/tree = a copy of the committed backend/strata taken at 08:05 while `git status` was clean (31281de).
Pre-fix test runs: $S/w7eng/bt (that copy + copies of the test files). ENGINE_VERSION 7.2.3 -> 7.2.4 once, with a history
comment in config.py.

## 1. E2-1 (high) sizing by the loss at the stop: REAL, fixed
- Reproduced with the reviewer's fixture (size_at_stop.py, SYNTHETIC): 7.2.3 bought 75 / 100 / 300 units at 0 / 1 / 3 cents of
  slippage on a $600 budget; at 1 cent the trade lost $1,200 at the stop.
- Root cause: engine/rules.py `_units` took `abs(cash) * value / 100` with `cash` after slippage, while since 7.2.3 the stop fires
  at its level on RECORDED prices; the money lost then also holds the entry and exit slippage.
- Change: rules.py new `RuleStrategy._loss_at_stop` = level at recorded prices (value% of the recorded entry cash, the premium
  Position.trigger_basis uses, or the dollars) + entry slippage (recorded cash - cash after slippage) + exit slippage at the stop's
  prices (slippage_per_contract x contract shares + extra_slippage_pct x |level + recorded cash| = the net value bought back or
  sold at the stop; + the pct x per cross term when not slippage_percent_first), capped at the maximum loss as before. No
  commissions (the present rule counts none). At zero slippage the expression is `abs(rec_cash) * value / 100`, the same
  operation order as before, so the size is identical to the bit. Audit: audit.py `_loss_at_stop_unit` (same formula from the
  record's own recorded prices `_rec_in` and the plan's costs) used by `_unit_risks` for records with trigger_basis "recorded":
  range [min(at_stop, max loss), at_stop + commissions]; the old figure is refused. Older records keep the old range. The check's
  description gained one sentence saying so.
- Test: tests/test_v13_fix7_engine_sizing_at_stop.py (5). On the pre-fix copy 3 FAIL (units 100 not 50; 300 not 30; audit range
  6 not 12), 2 pass (zero slippage, unchanged by design).
- Seen fixed: the same fixture now gives 75 / 50 / 30 units; at 1 cent pnl -600.00 = 1.0 x the budget.
- Harness (the predecessors' w6 harness, copied as $S/w7eng/diff_w7.py: 32 plans of perf2/diff2.py + 5 at zero slippage + two
  new ones sized by the stop, s_stop_zero and s_stop_slip; real SPY/QQQ/IWM data in the sandbox; NOTHING stripped except
  engine_version; before = $S/w7eng/tree, after = $S/w7eng/after1 = the repository right after item 1):
  $S/w7eng/compare_item1.txt: 38 of 39 records identical in every trade, figure, count and status; their ONE difference each is
  the audit size check's description sentence (words). That includes s_stop_zero (sized by the stop, zero slippage). s_stop_slip
  (3% + $0.01) changes as intended: trades 215 -> 286, net -87,070.10 -> -90,189.98, confirmed on both.
- Second harness run on the tree after items 1-5 ($S/w7eng/diff_w7b.py, after = $S/w7eng/after2, the new trade key
  price_exit_unfilled and the three new late_price_exits keys stripped): $S/w7eng/compare_final.txt, the same result (38
  identical but for that sentence; s_stop_slip as above). never_carried_out was 0 on all 39 real-data runs.
- Stored results affected: every backtest sized by the loss at the stop (size.basis "stop_loss") with slippage above zero, made
  by an engine before 7.2.4: units, hence every dollar figure (and, via buying power, which entries were taken). affected.py entry
  "review2-E2-1" added (my file), sentence exactly as LEAD.md gives it.

## 2. E2-2 with E2-6: REAL, fixed
- Reproduced: a2_cases.py S1 / a2_plan_audit.py S1 (SYNTHETIC; run against the repository from $S/w7eng/repro): 7.2.3 recorded
  "stop reached at 11:00" (the target's minute), delayed, and the audit withheld; S3: waited_for only ["95 put"].
- Root cause: rules.py `_note_cross` kept one first-met minute for any price rule; `_record_price_exit` used it for the rule
  chosen; waited_for was the stale legs of the first minute only.
- Change: Position.price_cross is now {"day", "date", "use_mid", "rules": {rule: {ts, waited_for, pnl, level_pnl}}}; a rule's
  entry is created the first minute it is met on last known prices and dropped the first minute it is not met (in `_note_cross`
  and on fresh minutes in `check_exits`); waited_for gathers every stale leg of any minute of that rule's wait;
  `_record_price_exit` uses only the entry of the rule chosen. Audit: `_price_exit_timing` already judges the chosen rule's own
  minute (met at C, not at C-1); its waited_for check now requires the legs stale at C to be among those named and every leg named
  to have been stale at some minute from C to the decision.
- Tests: tests/test_v13_fix7_engine_late_exits.py (S1: on time, no late words; S3: both legs named) FAIL on the pre-fix copy;
  tests/test_v13_fix7_engine_audit_late_exit.py third test (a named leg that was never stale is failed; one stale in the wait is
  accepted): its "bad" half fails on the pre-fix copy, its "ok" half passes there too (only one option leg in that fixture).
- Seen fixed: a2_cases S1 now `kind=on_time requested=11:21`, condition 11:21; a2_plan_audit S1 status confirmed (was withheld);
  S3/S4/S5 name "95 put and 100 put" (in S4 and S5 the 100 put also had no print for more than 5 minutes inside the wait).
- Stored results: only the late-exit fields, reason words, exit_kind and late_price_exits of such trades; no fill, no P&L. No
  affected.py entry was asked for; 7.2.3 records of this shape say "stop reached at <the target's minute>".

## 3. E2-4: REAL, fixed (field names as LEAD.md fixes them)
- Reproduced: a2_plan_audit S2 (held to expiration) and a2_cases S2 (time exit): no trace of the stop.
- Change: engine.py `_price_exit_unfilled` writes trade["price_exit_unfilled"] = {reason, condition_ts (ISO, New York),
  waited_for, level_pnl, beyond_level_dollars} when the trade ends with no price exit while a rule's entry of that same session
  still stands (stop first, then trailing stop, then target); beyond = max(0, level - P&L at recorded prices at the end) for a
  stop, else 0. None for every other trade. A second root cause found on the way: at the close instant an expiring leg that never
  traded again is valued at its settlement and counted fresh, which cleared the cross (S2b). rules.py `_settles_unprinted`: at
  the last tick, when an open option leg expiring that session has no print within the recent-price age, the cross is kept (that
  valuation is the trade's end, not a leg trading again). backtest.py `late_price_exits` gains never_carried_out,
  never_carried_out_stops, never_carried_out_beyond_stop_dollars, ONLY when every trade carries the field (7.2.4 records); an older
  record has none of the keys.
- Tests: test_v13_fix7_engine_late_exits.py (time exit; settlement, beyond 0.0 since it ended at +40; old record has no keys).
  The first two FAIL on the pre-fix copy.
- Seen fixed: a2_plan_audit S2 now `never_carried_out 1, never_carried_out_stops 1, beyond 0.0`, status confirmed.
- Stored results: reporting only (new fields); none change.

## 4. E2-3: REAL, fixed
- Root cause: audit.py `_price_exit_timing.gain` summed the option legs only. Change: each stock leg adds
  shares x (data.spot(d, minute) - its recorded entry price) (the engine's `_note_cross` values shares at the underlying's price;
  `_trigger` already put the stock leg in the percent basis).
- Test: test_v13_fix7_engine_audit_late_exit.py first test (put + 100 shares: right record failed "already met at 09:39" before)
  FAILS on the pre-fix copy; second test (a wrong minute is still failed with the shares) passes on both.
- Seen fixed: withheld3.py (the reviewer's differential fixture, run against the repository) plan 24 trade 4: status confirmed.

## 5. E2-5: REAL, fixed; one rule, engine = audit, documented
- Rule: a leg settled at its own expiration on a session BEFORE the one on which a rule decided to close the rest is not part of
  that exit; the kind is the kind of the rule's exit. A leg settled on the session of the decision or later still makes it a
  settlement. engine.py `exit_kind` and audit.py `_kind_record` (the "was settled (the kind is then settlement)" test) both.
  docs/PLAN_BACKTEST.md section 7 says it.
- Test: tests/test_v13_fix7_engine_exit_kind.py (3): 2 FAIL on the pre-fix copy.
- Seen fixed: withheld3.py plans 96 and 140: status confirmed, kind on_time (both withheld before; after the engine change alone
  the audit's record check still said "was settled": hence the audit change).
- Stored results: exit_kind and figures.exit_kinds of such trades; results withheld for this reason can confirm when run again.
  No affected.py entry was asked for (a "may be" entry like engine-review-E2 would be the pattern if wanted).

## 6. R2-4: REAL, fixed
- Reproduced: $S/review2/results/eod_after.py on the sandbox: an EOD backtest tested to 2025-12-12 was told "249 sessions were
  stored after its last one". Change: affected.py `_source(rec)` (prices.used, else plan.prices: end_of_day -> the end-of-day
  quotes through backtest.option_sessions, modeled -> daily bars, else the intraday trades; studies daily), threaded through
  facts_of / stale_of_facts. Now: no such reason (only the engine version sentence).
- Test: tests/test_v13_fix7_engine_affected.py last test: FAILS on the pre-fix copy.

## 7. users-r1-A2 entry: done
- affected.py "users-r1-A2", fixed_in 7.2.3, kinds backtest: a trade closed by profit_target / stop_loss / trailing_stop with no
  price_exit -> "May be affected: before engine 7.2.3 a target or stop was held while a leg had no fresh trade, and the record does
  not say when its level was reached." Test in test_v13_fix7_engine_affected.py (fails on the pre-fix copy).

## Version pins updated (with comments, to the corrected behaviour)
- tests/test_v13_fix4_engine_ladder_words.py `test_the_7_2_2_entries_do_not_apply_to_its_own_records`: 7.2.4; a 7.2.3 record now
  says its engine; a 7.2.4 record is not stale.
- tests/test_v13_fix5_engine_exits_audit.py `test_affected_does_not_mark_a_7_2_3_record`: the engine sentence only.

## Tests run (cwd backend, after the last code change)
- tests/test_v13_perf2_identity.py + tests/test_v13_perf_identity.py: 64 passed (fast path = plain loop).
- New: test_v13_fix7_engine_{sizing_at_stop,late_exits,audit_late_exit,exit_kind,affected}.py: 20 passed.
- Related (exit 0, about 239 passed): the new five + test_v11_audit_sizing, test_v12_engine_exits, test_v12_plan_audit,
  test_v12_plan_execution, test_v13_fix2_engine_print_age_settlement, test_v13_fix3_engine_settle_at_close,
  test_v13_fix4_engine_ladder_words, test_v13_fix5_engine_exits_audit, test_v13_fix5_engine_recorded_triggers, test_v13_fix6_reporting,
  test_v13_fix_a_exit_note_at_expiration, test_v13_fix4_assistant_r1, test_v13_r2_break_even, test_v13_rs_results.
- Second batch (exit 0, about 612 passed): test_v11_backtest, test_v12_tools, test_v12_library, test_v12_insight,
  test_v13_lab_registry, test_v13_fix7_words_exits (the words engineer's), test_v11_validate, test_v11_guide, test_v9,
  test_v6_access, test_v13_fix6_engine_refusal_kind, test_v13_fix6_engine_cent_close.
- `.venv/bin/python -c "import strata.api.app"`: ok.

## NOT done
- Item 8, E2-9 ("never downloaded" said of a strike stored in the index that prints later that session): not started.
- E2-8: not touched (owner's decision, as LEAD says).
- No affected.py entries for E2-2 (wrong late-exit words in 7.2.3 records) or E2-5 (withheld runs that can now confirm): not asked.
- The exit slippage of the sizing uses the NET value at the stop for the percentage part (per-leg gross is unknown at entry);
  other slippage kinds of the older engine path (multi-leg, auction, expiration day, trade print, stock bps) are not in the sizing,
  as they were not before (all 0 on the plan path).

## PATCHES FOR OTHERS
None: every change is in my files (engine/**, plan/{audit,backtest,affected}.py, config.py, docs/PLAN_BACKTEST.md, tests).
For the words engineer: the names are exactly LEAD.md's; condition_ts in price_exit_unfilled is an ISO string (New York time),
while price_exit.condition_ts stays an epoch integer as before.

## Browser tests affected
None known (no page or API shape changed; two new optional keys in trade records and in figures.late_price_exits).
