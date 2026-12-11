# w4-eng: last fix round, engine / options backtests / skips / audit

Engineer w4-eng, 2026-12-11 06:20-06:40 PST (by `date`). Git read-only. Real data folder and port 8765 untouched; no server started
(the API was driven in-process with FastAPI's TestClient on the sandbox). Sandbox: <scratch>/sandbox/eng-w4
(made with --with-library). Scripts and outputs: <scratch>/w4eng/. Backups of my files as they
were before my edits: <scratch>/w4eng_*.orig.*. "Old code" below = w4eng/oldtree: a copy of the
live backend/strata with only my five changed source files put back to those backups.

Files changed (all mine): backend/strata/engine/selection.py (wording only), backend/strata/plan/backtest.py, backend/strata/plan/audit.py,
backend/strata/plan/affected.py, backend/strata/config.py, docs/PLAN_BACKTEST.md, backend/tests/test_v12_plan_audit.py; new test
backend/tests/test_v13_fix4_engine_ladder_words.py (22 tests, SYNTHETIC fixtures; all 22 fail on the old code, all pass on the new).

## Leftover 1: the engine corrector's PATCHES FOR OTHERS

- tests/test_v12_plan_audit.py: the two tests that pinned the old reading of settlement at the close. Applied the exact patch
  fixes/w3fxengine/test_v12_plan_audit.patch (`patch -p0`, clean). Run: 27 passed.
- plan/affected.py, review E1 (a stored trade taken in a ladder hole), decided from the record itself:
  `_ladder_holes(rec, store)` takes each trade's session, expiration, right, traded strike and recorded underlying at the entry
  (`entry_spot`), the plan's strike rule of that leg (atm / percent_otm / fixed), and the ladder LISTED in the store's option-bar index
  for (session, expiration, right) (read once per store and symbol, kept 30 s, like the sessions cache). It applies the written rule
  (median spacing; a listed strike within half of it; beyond the band is another rule and is not counted). It returns a sentence that
  names the trades (first three and a count), False when none, None (may be affected) without a store or a session's ladder, or for a
  plan that counts strikes (strikes / from_leg: not judged here). `Fix` gained `uses_store`; `engine_reasons(rec, store)`,
  `stale`, `facts_of` (cache key now includes the store root) and `stale_at` pass the store; a test may return a str, said as is.
  Library and toolkit already call `stale_at(path, store, rec)` with the market store, so pages and get_result get it.
  Also the E2 entry (a withheld run may be confirmed when run again), as the corrector wrote it.
  Checked on the sandbox library (w4eng/check_e1.py): 28 stored plan backtests; marked exactly the 21 of the w3 table
  (055ff3d704f6 ... e9e6204d25ad, each "It holds 1 trade taken inside a gap of the stored strikes ...: trade 289 (SPY 2025-03-31 09:35,
  leg call: the money (548.69) lies between the stored strikes 547 and 550, each more than half their usual spacing (1) away; it traded
  550) ..."), not the other 7 (12c8f11b3093, 16f2e8603f8b, 43c08969200c, 9c6fe6a95730, a3284eff6108, b44eb810530b, ec0341b52748), none
  "may be affected"; 0.78 s for all 28; 82 files hashed before and after: unchanged.

## Leftover 2: ENGINE_VERSION 7.2.2

config.py: ENGINE_VERSION = "7.2.2". History comment: a new 7.2.2 entry (E1 hole rule with the "may exist" words, E2 audit settlement at
the close, E4 trailing stop after a stage, E5 roll order) and the 7.2.1 entry rewritten from the reports (settlement rounded to the cent,
print age from the bar's start, VIX only when dated on or after the previous session, benchmark from the close before the first session;
studies: holes of 3+ minutes make an outcome unknown, one chi-square test for 3+ groups; statistics: S1/S3 blocks three times the window
and no z-test, S4 any/unknown not evaluable, S8 exact test under 10, S2 session sums for overlapping backtests, S6 standard error,
S7 optimizer minimum). The old 7.2.1 text said "ranges from blocks of its own length", which was not what S3 shipped. The reference to
docs/V13_AUDIT.md is kept. audit.py's `_ladder_hole` docstring said "engine 7.2.1": now 7.2.2.
Pins of the current version: grep of backend/tests and frontend/e2e found none that mean "the current engine" as a literal (test_v13_int_b
monkeypatches `current` to "7.2.1" for its own case; test_v13_mac_app writes a synthetic config; the e2e STALE object is synthetic;
test_v13_rs_results reads AF.current()). Nothing changed there; test_v13_rs_results and test_v13_int_b pass. affected.py's new entries
carry "7.2.2". New test: ENGINE_VERSION == "7.2.2" and a 7.2.2 record is not stale.

## Leftover 3: the lead's ruling on the ladder-hole rule (wording only in the engine)

What was wrong: a hole was reported as "the strike ... is not stored for this session", and plan/backtest.py mapped it to
STRIKE_NOT_STORED ("lies outside the strikes stored ... (never downloaded ...)"): false twice (it lies inside the stored range, and whether
the nearer strike exists is not known). Root cause: one reason for two different situations.
Change:
- Engine, wording only. ENGINE LINES TOUCHED (for the engineer carrying them into the private engine copy): backend/strata/engine/selection.py
  `_listed_choice` (the atm hole message: return statement after `hole = _in_hole(lk, spot, step)`, plus a two-line comment above it;
  and the strikes-count message after `gap = _gap_between(lk, base_i, ti, step)`), and `_listed_nearest` (the hole message after
  `hole = _in_hole(lk, want, step)`). Nothing else in engine/. The marker phrases "lies in a gap of the stored strike range" and
  "stored strike range has a gap" are kept (rules.py's `absent` test needs "stored strike range"). New words: "..., each more than half the
  usual spacing (S) away: a nearer strike may exist that is not stored, so no other contract is taken in its place" and, for a count,
  "... wider than the usual spacing (S): strikes may exist in it that are not stored, so the count cannot be made and no other contract
  is taken in its place".
- plan/backtest.py: new reason STRIKE_IN_GAP ("the strike the plan asks for falls in a gap of the strikes stored for this session (no stored
  strike within half their usual spacing, or a count of strikes across the gap): a nearer strike may exist that is not stored, so no trade
  was taken rather than a different contract"); `plain_reason` maps the two marker phrases to it before the band test. Both reasons count
  in `coverage.entries_strike_not_stored` (STRIKE_SKIPS); the coverage words and the headline say them apart (`_strike_skip_words`: the
  band keeps "never downloaded", the gap says "may exist"); a note of its own for gap moments, which also states the known false refusal.
- plan/audit.py `_ladder_hole`: the three messages now say "is not stored (a nearer strike may exist that is not stored), so the rule takes
  no trade there rather than a different contract" (was "so no trade can be taken").
- docs/PLAN_BACKTEST.md: a skip-table row for the new reason (the old row now covers the band only); section 5 says why the rule refuses
  when in doubt, and its known false refusal (IWM 2024-03-01 10:10, 204.43, the 204 put, ladder of $0.50 / $1 / $2.50 strikes, median
  0.50) and why the neighbour-gap alternative was not taken (it accepts SPY 2026-11-20 "fixed 688" traded at 690).
Tests: test_v13_fix4_engine_ladder_words.py: the 6 hole cases x fast path and plain loop (reason STRIKE_IN_GAP, coverage count 1, coverage
words and note without "never downloaded"), the engine's own message and plain_reason (band case still STRIKE_NOT_STORED), the audit's
words. Seen fixed on real data (sandbox, st.py run_backtest, w4eng/hole.json): SPY 2025-03-31 at-the-money call at 09:35: status empty,
headline "no trade: its only entry moment was skipped, because the strike the plan asks for falls in a gap of the strikes stored ... a
nearer strike may exist that is not stored ...", and the gap note.
Side effect on tests not mine: test_v13_fix3_engine_ladder_hole.py pins STRIKE_NOT_STORED for the hole cases: 12 of its 36 fail until the
patch below is applied (verified: with the patch, 139 passed together with test_v11_backtest.py).

## Leftover 4: the zero-cost headline (plan/backtest.py `_headline`)

A run with no costs said "after $0.00 of costs". Now: "with no costs assumed (commissions and slippage would lower it; the analysis gives
the costs at which it would break even where they can be worked out)" for a net result >= 0, and "with no costs assumed (commissions and
slippage would only add to the loss)" for a loss. I did not use the pending patch's text as written: it promised a break-even figure for
every zero-cost run, but breakeven.py gives none for a run that loses before costs or cannot be re-costed. docs updated (section 10
example). Test: the three cases. test_v11_backtest.py pins the old headline: patch below.
Also from the triage polish list (D, "1 session ... are" family), in the same function: "no trade: all 1 entry moments were skipped, most
often because X (1)" now reads "no trade: its only entry moment was skipped, because X." Test added; test_v11_backtest.py pins the old
words in one place: patch below.

## Leftover 5: the benchmark from the close before the first session

Plan backtests carry no benchmark (backtest.py sets "benchmark": None) and get_result does not serve engine runs ("There is no stored
result 'd7f5b4ffb1b6'"), so "page and get_result agree" can only be checked for plan results, where neither shows one. For an engine run
(w4eng/bench_check.py, TestClient on the sandbox): old run 52cf357c4b3c (engine 3.0.1, 2026-11-16..23) stores benchmark_return -0.02386
and /api/runs/52cf357c4b3c carries the notice "Its buy-and-hold figure (-2.39%) starts from the first session's close ... engine 7.2.1
starts it from the close before the first session. The stored figures are not changed." Re-run of the same config (POST /api/backtests,
run d7f5b4ffb1b6, engine 7.2.2): benchmark_return -0.0425256, no notice; by hand from the store, SPY 2026-11-13 close 754.37 to 2026-11-23
close 722.29 = -0.0425256; the benchmark line ends at 95,747.44 = 100,000 x (1 - 0.0425256), so the figure and the line agree. The page
(RunDetail) reads that same /api/runs result; I did not open the page.

## Triage items (users_r1/TRIAGE.md) in my area

- A15 (withheld because 3 of 71 trades lack a flag): FIXED. Reproduced on the sandbox with the statistician's plan (w4eng/a15_plan.json,
  from sandbox/users 4437cc4c85e9): status withheld, exits 3 failed ("open on 2024-01-22, a session stored only in part, without the flag
  held_through_partial_session"). Root cause: audit `_Data.partial_sessions()` read the INTRADAY trade record's partial sessions for every
  plan, while the engine marks a session partial (flag, and no entry on it) only when it reads intraday trade bars (engine.py: `if
  self.trades and self._bars_fmt.get(sym)`). Change: `partial_sessions()` is empty unless the audit's prices are "intraday" (this also
  keeps the entries check from expecting "stored only in part" skips on an end-of-day plan). Re-run: confirmed, 71 trades, net $7,335.41
  after $735.59 of costs (the same figure the withheld record held unconfirmed). Test: partial sessions for intraday / end_of_day / modeled.
  affected.py entry "users-r1-A15" (7.2.2): a withheld end-of-day or modeled record "may be affected ... running it again can confirm it".
- A1 (targets and stops fire on slipped fills), A2 (a stop held up by a stale leg labelled on time): NOT DONE, see below.
- A18 audit line ("checked all 622 trades ... (prices read for 200)"): the sentence is in plan/library.py:565, not my file; not done.
- A11 ("check detail says engine 7.1.0, footer 7.2.0"), A14 (slippage default): not in my files (result/frontend; schema).

## Tests run (never the whole suite)

`cd backend && .venv/bin/python -m pytest -p no:warnings -o addopts="" -q ...`
- test_v12_plan_audit, test_v11_plan_audit, test_v12_plan_execution, test_v11_backtest, test_v13_fix_a_*, test_v13_fix3_engine_*,
  test_v13_fix4_engine_*, test_v13_rs_results, test_v13_int_b, test_v12_tools, test_v13_fix2_engine_*: 344 passed, 13 failed (w4eng/
  tests_run1.out): the 12 fix3 ladder-hole pins and test_v11_backtest's zero-cost headline (then one more there after the "only entry
  moment" change); all 14 pass with the two patches below (patched copy, w4eng/patchcheck: 139 passed for those two files).
- test_v11_regression, test_v11_posteval_plan, test_v13_perf_*, test_v12_engine_exits, test_v7_expansion, test_v13_mac_app: 301 passed,
  202 skipped, 4 failed (w4eng/tests_run2.out): the 4 test_v7_expansion failures fail identically on the old code (pre-existing, not mine).
- Final: test_v13_fix4_engine_ladder_words, test_v12_plan_audit, test_v13_rs_results, test_v13_int_b, test_v13_fix_a_strike_not_downloaded:
  75 passed. New file on the old code: 22 failed. `python -c "import strata.api.app"`: OK after the last edit.

## NOT done

- A1 (blocker): the engine's target/stop P&L is `pos.gross_pnl` = slipped entry cash + slipped close value, and `pos.basis` is the slipped
  entry (engine/rules.py check_exits, lines ~160-200). The triage's fix (trigger on recorded prices, slippage on fills only, `entry_mark_cash`
  in the record, a new default, an affected.py entry) changes every target/stop result and needs the audit's twin rule changed with it
  (audit.py `_exits`: a stop is judged on the loss at the exit FILLS, a target on the gain at recorded prices from the entry FILL, basis from
  the slipped entry_cash; `_missed_exits` likewise), plus docs. Not attempted in 45 minutes alongside the leftovers, and it collides with
  the private engine copy being made for speed. It is the first thing to do next.
- A2 (blocker): `fresh = not any(l.stale ...)` (rules.py check_exits) skips every price rule while a leg is stale, and the minute it runs is
  recorded as the decision, so the delay is invisible. Needs a recorded first-crossing minute and a late kind, both in engine and audit.
- affected.py E1 does not judge a count of strikes across a gap (strikes / from_leg); such records are "may be affected" only.
- The 21 records: marked by the staleness entry (decided from the record and the store), never rewritten; running them again is up to the user.
- The IWM false refusal stays (the lead's ruling); documented, not fixed.
- I did not open the result pages in a browser (no frontend change of mine); the benchmark page check is by its API payload.

## PATCHES FOR OTHERS

1. backend/tests/test_v13_fix3_engine_ladder_hole.py (owner: whoever owns the fix 3 engine tests). Reason: the lead's ruling gives a hole its
   own reason (STRIKE_IN_GAP). Without this patch 12 of its tests fail. Verified (w4eng/patchcheck).
   old (line 4):
   ```
   two neighbours further apart than it. Otherwise the moment is skipped as "not stored" (STRIKE_NOT_STORED), never traded at a strike
   ```
   new:
   ```
   two neighbours further apart than it. Otherwise the moment is skipped (STRIKE_IN_GAP since fix 4), never traded at a strike
   ```
   old (line 19):
   ```
   from strata.plan.backtest import STRIKE_NOT_STORED
   ```
   new:
   ```
   from strata.plan.backtest import STRIKE_IN_GAP
   ```
   old (line 76):
   ```
       assert [(s["reason"], s["count"]) for s in rec["entries"]["skipped"]] == [(STRIKE_NOT_STORED, 1)]
   ```
   new:
   ```
       # V13 fix 4 (the lead's ruling): a hole has its own reason, which says a nearer strike may exist that is not stored
       assert [(s["reason"], s["count"]) for s in rec["entries"]["skipped"]] == [(STRIKE_IN_GAP, 1)]
   ```

2. backend/tests/test_v11_backtest.py (owner: V11 backtest tests). Reason: the zero-cost headline and the single-moment headline. Without it
   2 tests fail. Verified.
   old (lines 395-396):
   ```
       assert rec["status"] == "confirmed" and rec["headline"] == ("SPY, 2024-03-25 to 2024-03-25: 1 trade, 0.0% profitable, net loss of $45.00 after $0.00 of costs "
                                                                   "(average -$45.00 a trade).")
   ```
   new:
   ```
       assert rec["status"] == "confirmed" and rec["headline"] == ("SPY, 2024-03-25 to 2024-03-25: 1 trade, 0.0% profitable, net loss of $45.00 with no costs "
                                                                   "assumed (commissions and slippage would only add to the loss) (average -$45.00 a trade).")
   ```
   old (line 583):
   ```
       assert rec["headline"].endswith("most often because the size came to less than one unit (1).")
   ```
   new:
   ```
       assert rec["headline"].endswith("its only entry moment was skipped, because the size came to less than one unit.")
   ```

3. The engineer with the private engine copy: carry the three message changes of backend/strata/engine/selection.py (`_listed_choice` twice,
   `_listed_nearest` once; listed above). They are wording only; plan/backtest.py's `plain_reason` depends on the kept marker phrases.
