# w3-FX-engine: corrections to the reviewer's engine findings (review key "review:engine", E1-E5)

Working folder for scripts and outputs: <scratch>/fixes/w3fxengine
Sandbox: <scratch>/sandbox/fx-engine (made with --with-library). The real data folder and port
8765 were not touched. Git was only read.

Files changed (all owned): backend/strata/engine/selection.py, backend/strata/engine/rules.py, backend/strata/plan/audit.py,
docs/PLAN_BACKTEST.md. New tests: backend/tests/test_v13_fix3_engine_ladder_hole.py (34), test_v13_fix3_engine_settle_at_close.py (2),
test_v13_fix3_engine_trailing_after_stage.py (3), test_v13_fix3_engine_roll_order.py (2). Every fixture is SYNTHETIC and says so.

"Old code" below = an overlay at fixes/w3fxengine/oldtree: a copy of the live backend/strata taken at 05:58 with only my changes
switched off (`_in_hole`/`_gap_between` return None, `_ladder_hole` returns "", the scan ends at close_m, rules.py from before
my edits). "New code" = fixes/w3fxengine/newtree, the same copy with my selection.py and audit.py (diff -rq against the live tree at
06:03 showed nothing else had changed). No other engineer edited strata/ between the snapshot and the runs.

## E1 (high): a hole in the listed strike ladder filled with a far strike, confirmed by the audit

Reproduced on the live code: yes. fixes/w3fxengine/r11_before.out: SPY 2025-04-10 at-the-money call traded the 524 call at 12:15
(516.27), 12:45, 13:15 (514.61, 9.39 away), 14:15, 11:45, 13:45; 2026-11-20 at-the-money put traded 700 at 697.90 and 695 at 696.29;
0.5% OTM 2025-04-10 traded 524; all "confirmed". r3_before.out (synthetic): fixed 512 -> 510, fixed 513 -> 515, 2.4% OTM -> 510,
confirmed by the real audit.

Root cause: `_listed_choice` and `_listed_nearest` (selection.py) checked only that the target lay between the lowest and highest
listed strike, then took the nearest listed strike however far, and counted "N strikes" by position in the stored list. The audit's
`_strike_rule` used the same nearest-in-the-list rule, so it agreed.

Change (the written rule, implemented twice, separately):
- The usual spacing of a ladder is the median distance between neighbouring listed strikes (1 with one strike). The underlying's
  price for `atm`, the target of `percent_otm`, and a `fixed` strike each need a listed strike within half that spacing (+1e-9);
  `strikes` n (from the money or from another leg) may not count across two neighbours further apart than that spacing. Otherwise
  no trade, with words containing "stored strike range" so the record's reason is STRIKE_NOT_STORED and it is counted in
  coverage.entries_strike_not_stored. `points` offsets were already exact; their base (the money) now passes the hole test.
- Engine: selection.py `_ladder_step`, `_in_hole`, `_gap_between`, used in `_listed_choice` (atm, atm strikes, leg strikes) and
  `_listed_nearest` (percent, fixed). Both the plan path and `listed_not_traded` go through these two functions; the plain loop
  (STRATA_ENGINE_PLAIN_LOOP=1) and the array fast path call the same `select_contracts`.
- Audit: audit.py `_ladder_hole` (plain Python, statistics.median, its own neighbour and crossing tests; it does not import the
  engine's helpers), applied in `_strikes` to EVERY trade of a 7.1.0+ record on intraday prices with a full index (it needs the
  index and the underlying only), not just the 200 sampled trades.
- Strike band: the live engine has no strike band (w2-PERF did not land item 3b). Its fast path filters the chain by EXPIRATION
  (`_expirations_in_play`); the listed ladder is read from the index, independently of the chain read, so no filter can hide or
  create a hole in it.

Tests (test_v13_fix3_engine_ladder_hole.py, synthetic ladder 500..510 and 515, hand-worked in its comments):
- 6 hole cases (atm at 512.60, fixed 512, fixed 513, 2.4% OTM, atm +6 strikes, leg +3 strikes) x fast path and plain loop: empty,
  one STRIKE_NOT_STORED skip, coverage count 1.
- 7 controls x both paths (atm 510.40, atm tie at 500.50 -> 500, fixed 510, 2% OTM, atm +5, atm 515.20 above the hole, leg +2):
  traded at the hand-worked strike and confirmed.
- The audit alone: with the engine's half switched off (monkeypatched), each of the 6 hole trades is withheld with a "strikes"
  failure naming review E1; and with audit.SAMPLE = 0 (no trade in the price sample) the hole is still found.
- `_ladder_step`/`_in_hole`/`_gap_between` by hand.
- On the old code: all 20 hole/audit tests (plus the 2 E2 tests) FAIL, the 14 controls pass (22 failed, 14 passed). On the new code
  all 34 pass.

Reviewer's reproductions re-run on the new code:
- r11 (fixes/w3fxengine/r11_after.out): 2025-04-10 atm call 6 trades and 6 STRIKE_NOT_STORED skips (was 12 trades), none more than
  $1 from the money; 2026-11-20 atm put 9 trades, 3 skips (the 700 at 697.90 and the 695 at 696.29 are gone); 0.5% OTM 2025-04-10:
  9 trades, 3 skips (12:15, 12:45, 13:15, whose targets lie in 496-524); every result confirmed.
- r3b (r3b_after.out): fixed 652 / 653 (2026-03-19), 702 (2025-12-04), 688 / 687 (2026-11-20): every one now empty with the
  STRIKE_NOT_STORED skip (each was a confirmed trade at 650 / 655 / 700 / 690 / 685).
- r14 (r14_after.out): "-16 strikes" on 2026-11-20 now 0 trades and 10 skips (was the 685 put at 712.63 and the 690 put at 713.83);
  -8 and -12 unchanged.
- r3 synthetic (r3_after.out): fixed 512, 2.4% OTM, fixed 513: empty, STRIKE_NOT_STORED, with the stub and the real audit.

Differential harness (fixes/w3fxengine/harness/: the 22 plans of $S/perf/diff.py over the full stored history, old vs new code,
sandbox $S/sandbox/perf; compare.log, summary.out):
- 16/22 identical. The 6 that differ, every one still confirmed:
  - r1, r3, prof_0935 (SPY atm call 09:35): the 2025-03-31 09:35 trade (SPY 548.69, ladder 547 then 550, traded 550) becomes a
    STRIKE_NOT_STORED skip. r1 net -9,557.10 -> -9,627.74; r3 -9,418.39 -> -9,340.62; prof_0935 -8,466.90 -> -8,971.13.
  - r7 (12:00 entries): the 2025-04-10 12:00 trade (518.61, traded 524, -200.20) becomes a skip; net -9,990.51 -> -9,790.31.
  - r6: no trade changes; one moment already skipped as "no strike near enough" is now STRIKE_NOT_STORED.
  - x_after_minutes (IWM puts, premium sizing, three entries a day): the 2024-03-01 10:10 trade (IWM 204.43, traded the 204 put) is
    refused, and the account path then differs: trades 1,358 -> 1,370 (13 fewer buying-power skips), net -99,614.35 -> -99,499.35.
    See NOT done: this one is probably a FALSE refusal of the median rule on a half-dollar ladder.
  - For kept trades only `id` and `group` change (renumbering after the removed trade).
- Plain loop on the 6 changed plans (PLAIN=1, out/plain): identical to the fast path, all 6.

Library scan (sandbox copy of the stored library, script fixes/w3fxengine/scan_library.py, output scan_library.out; judged with the
audit's own `_ladder_hole` over the index; 28 stored plan backtests, 15,102 trades, 0 unmatched). All 28 hold records OLDER than
7.1.0 (no exit_kind: chosen by the older traded-by-the-entry rule, which had the same hole: 548 and 549 are in neither the index
nor the chain). 21 results hold exactly one hole trade each, all SPY 2025-03-31 09:35, underlying 548.69, rule `atm`, asked for the
strike at the money (549; no listed strike within 0.50; neighbours 547 and 550), traded 550:

| result id | leg | strike traded | P&L of that trade |
|---|---|---|---|
| 055ff3d704f6 | call | 550 | 533.60 |
| 062080530bb0 | put | 550 | -352.00 |
| 12c6f24bce80 | put | 550 | -352.00 |
| 155f0c393fc0 | call | 550 | 535.00 |
| 15ffe88f28b2 | put | 550 | -353.40 |
| 28188161f50b | call | 550 | 504.23 |
| 42581c8b3156 | put | 550 | -352.00 |
| 4d18f752f148 | put | 550 | -364.08 |
| 573f04b44c79 | call | 550 | 533.60 |
| 71be377dbe2a | put | 550 | -353.40 |
| 830f87c2f082 | call | 550 | 523.81 |
| 83c019ee8086 | call | 550 | 504.23 |
| 86c630f46065 | put | 550 | -352.00 |
| 8a011e379612 | put | 550 | -364.08 |
| 9c86c59aa60b | put | 550 | -356.96 |
| a056957201e7 | put | 550 | -364.08 |
| b6af98490e41 | put | 550 | -356.96 |
| c4b95a2c9fb5 | call | 550 | 535.00 |
| c4d0a176e914 | call | 550 | 535.00 |
| d43d1b2d6296 | call | 550 | 523.81 |
| e9e6204d25ad | call | 550 | 535.00 |

The other 7 (12c8f11b3093, 16f2e8603f8b, 43c08969200c, 9c6fe6a95730, a3284eff6108, b44eb810530b, ec0341b52748; 36 trades each)
hold none. Not scanned: engine-configuration results (results/, app.db runs) for E1, since the listed-strike rule applies only with
exact_strike_offsets on recorded trades.

Effect on stored results: any plan backtest of engine 7.1.0+ (and, through the older rule, the 21 pre-7.1.0 records above) that
entered while the money, a percent target or a fixed strike lay in a hole, or counted strikes across one: that trade becomes a
STRIKE_NOT_STORED skip, trade counts and every figure change, and with sizing from the account the later trades can change too
(x_after_minutes). On SPY the sessions found are 2025-03-31, 2025-04-10, 2025-12-04 (fixed 702), 2026-03-19 (fixed 652/653),
2026-11-20. ENGINE_VERSION must move for stored 7.2.1 results to be recalculated (PATCHES FOR OTHERS).

## E2 (medium): the audit withheld a correct run when a waiting exit reached the expiration's closing minute with fresh prints

Reproduced on the live code: yes. r5b_before.out: the reviewer's 0DTE call spread, 2024-10-28..2025-03-14, 94 trades, status
withheld, exits failed 1 of 94: trade 48 (2025-01-06) "recorded as settlement, but the stored bars make it delayed ... 16:00".

Root cause: `_scan_exit` (audit.py, rule b) scanned minutes up to and including the session's close, so on a leg's last session it
expected a delayed sale at 16:00 from the bars ending at 16:00. The engine settles there, and the audit's own ruling R1 (an exit
decided at the close of a leg's last session is settlement, never priced from the last intraday bar) and the doc ("A leg still open
at the close of its last session is settled") say the same; the audit's own missed-exits scan already stops at close_m - 1 on the
expiring legs' session ("at the expiring legs' close nothing is traded any more").

Change: in `_scan_exit`, on a session that is the last session of a live leg the scan ends at close_m - 1, so reaching that close
falls to the existing amendment-A1 settlement branch. Other sessions keep the close (rule b/c there are unchanged). Engine unchanged.
Doc (PLAN_BACKTEST.md section 7) now says the close itself is not a minute at which a waiting exit can still be sold.

Test: test_v13_fix3_engine_settle_at_close.py (synthetic, fast path and plain loop): SPY flat 499.90, sell the 500 call / buy the 503
call (+3 listed strikes), exit 15:59, the 503 call silent from 15:52 (its last trade 480 s old at 15:59), both printing in the bar
ending 16:00: one trade, kind settlement at 16:00, both legs 0.00, P&L +80.00 by hand, status confirmed. Fails on the old code
(withheld), passes on the new.

Reviewer's reproduction re-run (r5b_after.out): status confirmed, 94 trades, no failed check; 2025-01-06 custom_exit / settlement,
P&L 90.46.

Effect on stored results: no figure changes. Results of this shape stored as withheld become confirmed when asked again.

Conflict with two existing tests (not mine, not edited): tests/test_v12_plan_audit.py
`test_a1_a_settlement_where_a_minute_from_the_decision_qualified_fails` codifies the opposite reading (lines 366-371: "only the
bar 15:59 to 16:00: case b at the close" must be delayed and a delayed record there must pass), and
`test_an_exit_at_the_close_of_a_legs_last_session_is_its_settlement_and_never_an_on_time_sale` asserts that without R1 the
forged on-time sale at the close passes every check (now the scan rejects it too). Both fail with this correction; the exact patch
is below and was run (patched copy in fixes/w3fxengine/patchcheck: 27 passed).

## E3 (suspected): are the listed strikes of a session hindsight?

Established from the data layer (read, not run):
- A row of the option-bar index is written for every (session, contract) the download ASKED for and fetched to completion, whether
  or not the contract printed: `OptionBarSource.acquire`, backend/strata/data/providers/sources.py:897-904, status "ok" if it has
  bars, "empty" otherwise. So the reviewer's mechanism (a row created by a later print) does not occur: a row never comes from a
  print.
- What is asked for has two sources. (1) The bulk band, `session_strikes` (sources.py:761): around the PREVIOUS close, widened by
  the session's OPENING price only, and its docstring says why it is never widened by where the session went: no hindsight. (2)
  The research pipeline, `planner.trade_contracts` (backend/strata/data/planner.py:664-722): strikes around the underlying price AT
  A SIGNAL, kept for that signal's session and the sessions the position can be held, plus `widen` when a selection hit the edge.
  A signal at 13:15 therefore adds strikes to the index of its own session, and a 10:00 entry of another backtest on that session
  sees them as listed. That is a dependence of the 10:00 listed set on a later minute of the same session.
- What it can change after the E1 fix: only whether an earlier moment is TRADED or SKIPPED, never which contract or at what price.
  A listed row is a contract the provider listed for that date (list_contracts as of the session), and the engine still takes it
  only if it had its own recent print by the entry. Without the extra row the moment is a STRIKE_NOT_STORED skip (hole or beyond
  the band); with it, a correct trade. The bias: moments on sessions that later moved towards a strike are more often tradable.
  Before the E1 fix it could also change the strike traded (the nearest listed strike across a hole).
- Not corrected tonight (data layer, not mine): the index has no column saying which request (bulk band, or a signal at time T)
  first asked for a row, so the engine cannot treat a row as listed only from T. See PATCHES FOR OTHERS.

## E4 (low): a dollar trailing stop after an exit stage armed by the stage's realised cash

Reproduced on the live code: yes (r13_before.out: "exit trailing_stop at 12:00, pnl 130.00", "peak P&L 200.00 gave back 70.00 >=
trail 60.00").
Root cause: rules.py compared the whole position's peak P&L (with the stage's cash) with activate x units left.
Change: rules.py `check_exits`, dollars mode: after a stage has closed units, the peak is the best profit of ONE unit open
(`open_pnl / units`, the quantity the dollar target and stop already use; tracked in pos.meta["trail_peak_unit"] only for a strategy
that has stages, so records without stages are unchanged), armed at `activate` and fired on a give-back of `trail`, both a unit.
Without a stage the old whole-position comparison is kept exactly. Percent mode unchanged.
Test: test_v13_fix3_engine_trailing_after_stage.py (synthetic, hand quotes): the reviewer's case (no unit reaches 80: expiration,
-100.00); a unit that reaches +90 after the stage and gives back 35 is stopped at 13:00 (+210.00); without a stage unchanged (-400.00,
and +220.00 trailing stop at 13:00), with no new key in meta. On the old code the first two fail.
Reviewer's script re-run (r13_after.out): "exit expiration at 16:00, pnl -100.00"; control unchanged.
Effect on stored results: engine-configuration results combining exits.stages with a dollar trailing stop. In the sandbox library
none of the 169 engine-configuration runs in app.db has that combination (fixes/w3fxengine/runs.json). Plans have no stages.

## E5 (suspected, now reproduced): a roll's re-entry depended on the order of the strategies

Reproduced: yes, on the old code, by test_v13_fix3_engine_roll_order.py (synthetic): account 210; "roller" rolls a long call on a 40%
loss at 11:00 into the 98 call (100 dollars), "put" sells its put at 11:00 for 250. Roller listed first: re-entry rejected
(insufficient buying power; the put had not been sold); put first: re-entry made.
Root cause: `_roll` opened the new position inside the exit pass.
Change: rules.py `_roll` closes in the exit pass and, for a strategy run by phases (base RuleStrategy, `phases()` not None), queues
the position; `entry_phase` reopens the queue first (`_reopen_roll`, the old code moved unchanged), after every strategy's exits of
that minute and before new entries. A subclass that runs on_snapshot its own way keeps the immediate re-entry. The queue lives on
the strategy and is emptied in the same minute (entry_phase always follows exit_phase in the engine's tick); engine state() does not
serialise it.
Test: both orders give the same three trades (put time_exit, roller roll at 100, roller re-entry 98 at 11:00). Old code: the
roller-first order fails.
Effect on stored results: engine-configuration runs with rolls (several strategies, or one strategy with several positions where a
later position's exit frees room at the same minute). None in the sandbox library's 169 engine runs has a roll enabled. Plans have
no rolls (plan/backtest.py sets roll disabled, stages [], trailing disabled).

## Tests run (never the whole suite)

`cd backend && .venv/bin/python -m pytest -p no:warnings -o addopts="" -q ...`
- tests/test_v11_backtest.py tests/test_v12_plan_execution.py tests/test_v11_plan_audit.py tests/test_v12_plan_audit.py
  tests/test_v13_fix_a_*.py tests/test_v13_perf_*.py tests/test_v13_fix3_engine_*.py: 282 passed, 2 failed (tests_run2.out). The
  2 failures are the two test_v12_plan_audit.py tests described under E2; with the patch below that file passes 27/27.
  tests/test_v13_perf_identity.py passes.
- tests/test_v5_engine.py test_v7_engine.py test_engine_hand.py test_v12_engine_exits.py test_v13_lab_execution.py
  test_margin_execution.py test_v12_fill.py test_v13_fix2_engine_print_age_settlement.py: 156 passed (tests_run3.out).

## NOT done

- The usual spacing is the MEDIAN gap of the ladder (the reviewer's rule, and the rule the range check has used since 7.1.0). On
  ladders that mix half-dollar and dollar strikes it can refuse a strike that is in fact the listed one: IWM 2024-03-01 0DTE puts are
  listed 197-200 by 0.50, then 201, 202, 202.5, 203, 204, 205 ... 207.5 (median 0.50), so at IWM 204.43 the 204 put is refused
  (0.43 > 0.25) although the pattern ($1 plus $2.50 multiples above 200) suggests 204.5 does not exist. The result is a skip labelled
  "never downloaded", not a wrong trade. A local alternative (a hole only where the gap is wider than both the median and the
  smaller neighbouring gap) accepts that IWM case but would again accept the reviewer's "fixed 688 -> 690" on SPY 2026-11-20 ($5
  rungs 685/690/695). I did not switch rules tonight: the lead should choose; whichever rule is chosen must be changed in both
  `selection._in_hole/_gap_between` and `audit._ladder_hole`.
- The non-listed selective path of `select_contracts` (listed is None: no index for the session, or exact_strike_offsets off) still
  takes the nearest strike that has printed (`all_k`) for atm and accepts either neighbour for percent; that is the documented
  pre-7.1.0 rule over printed strikes, not changed.
- `listed_not_traded` (when no option of the session traded in the last five minutes) returns None for a hole, as it already did for
  a target beyond the band, so such a moment keeps the older "no option trade printed" reason instead of STRIKE_NOT_STORED.
- E3 not corrected (data layer); no real-data measurement of how many index rows came from signal-time requests.
- E1 not scanned in engine-configuration results; the 21-result list is from the sandbox snapshot of the library.
- The harness covered E1+E2 (newtree was taken before the E4/E5 edits); E4/E5 touch only stages, dollar trailing stops and rolls,
  which no plan has.

## PATCHES FOR OTHERS

1. backend/tests/test_v12_plan_audit.py (owner: whoever owns the V12 audit tests). Reason: E2, the scan now treats the close of a
   leg's last session as its settlement. Exact diff (fixes/w3fxengine/test_v12_plan_audit.patch; verified: 27 passed):

   old (lines 366-371):
   ```
       last_minute = Store(holes={(FRI, FRI, 640.0, "C"): set(range(840, 959))})  # only the bar 15:59 to 16:00: case b at the close
       c = _check(_run(A1_PLAN, [t], last_minute), "exits")
       assert not c["ok"] and "the stored bars make it delayed" in c["examples"][0], c
       # and that delayed exit at the close, from the bar ending at the close, passes
       ok = _rec(last_minute, legs=WEEK, T=(FRI, 900), fill=(FRI, 960), kind="delayed")
       assert _run(A1_PLAN, [ok], last_minute)["ok"]
   ```
   new:
   ```
       last_minute = Store(holes={(FRI, FRI, 640.0, "C"): set(range(840, 959))})  # only the bar 15:59 to 16:00, which ends AT the close
       # of the leg's last session: reaching that close is the leg's settlement (ruling R1, amendment A1; V13 fix 3, review E2), never a
       # delayed sale from the bar that ends at the close
       assert _run(A1_PLAN, [t], last_minute)["ok"]
       bad = _rec(last_minute, legs=WEEK, T=(FRI, 900), fill=(FRI, 960), kind="delayed")
       c = _check(_run(A1_PLAN, [bad], last_minute), "exits")
       assert not c["ok"] and "recorded as delayed, but the stored bars make it settlement" in c["examples"][0], c
   ```
   old (lines 598-600):
   ```
           with monkeypatch.context() as mp:  # without the R1 check the forgery passes every check: R1 is what catches it
               mp.setattr(A, "_close_of_expiration", lambda *a, **k: [])
               assert _run(plan, [forged], st, m)["ok"]
   ```
   new:
   ```
           with monkeypatch.context() as mp:  # without the R1 check the scan of the stored bars still rejects it: reaching the close of
               # the leg's last session is its settlement there too (V13 fix 3, review E2), so two independent rules catch the forgery
               mp.setattr(A, "_close_of_expiration", lambda *a, **k: [])
               c = _check(_run(plan, [forged], st, m), "exits")
               assert not c["ok"] and "recorded as on_time, but the stored bars make it settlement" in c["examples"][0], c
   ```

2. backend/strata/config.py (lead). Reason: E1, E4 and E5 change trades. The installed app runs from this working tree, so results
   may already be stored under the uncommitted 7.2.1 without them. Suggest ENGINE_VERSION = "7.2.2" with a comment line:
   `# 7.2.2: V13 fix 3 (review E1-E5): a strike in a hole of the listed ladder (the money, a percent target or a fixed strike more than half the usual spacing from every listed strike, or a count of strikes across a wider gap) is not stored, no trade; a dollar trailing stop after an exit stage is armed by the profit of one unit open; a roll reopens after every strategy's exits; the audit settles a waiting exit that reaches the close of a leg's last session.`
   If 7.2.1 has never been stored anywhere, adding that sentence to the 7.2.1 comment instead is enough.

3. backend/strata/plan/affected.py (lead), in FIXES after the 7.2.1 entries (use the version chosen in 2):
   ```
       Fix("engine-review-E1", "7.2.2", ("backtest",), lambda rec: None if _strike_types(rec) & {"atm", "percent_otm", "fixed", "from_leg"} else False,
           "A strike that lies in a hole of the stored strike ladder (at the money, a percent out of the money, a fixed strike, or a count "
           "of strikes across the hole) is now not stored and no trade; before, the nearest stored strike was taken however far away it "
           "was (SPY 2025-03-31, 2025-04-10, 2025-12-04, 2026-03-19, 2026-11-20)."),
       Fix("engine-review-E2", "7.2.2", ("backtest",), lambda rec: None if rec.get("status") == "withheld" else False,
           "A waiting exit that reached the close of a leg's last session is a settlement for the audit too; such a run was withheld "
           "although its trades were right, so running it again can confirm it."),
   ```
   The 21 pre-7.1.0 results listed under E1 should be marked by id (each holds one 2025-03-31 09:35 trade at 550 that should not exist).

4. Data layer (owner of backend/strata/data/providers/sources.py and data/planner.py), for E3: record with each index row why it was
   requested (the bulk band of the previous close and open, or a signal at time T on that session, or a later-session hold), e.g. a
   column `requested_for_ts` (null for the bulk band and for sessions after the signal's); the engine would then count a row as
   listed for an entry at t on its session only when `requested_for_ts` is null or <= t.
