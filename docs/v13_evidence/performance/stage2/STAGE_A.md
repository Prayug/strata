# Stage A: minutes in which nothing can happen are not evaluated rule by rule

Patch: `<scratch>/perf2/stage_A.patch` (first written 07:12 PST, 11 Dec 2026; written again
07:47 against the newer base: the same lines, only the header names differ).
Files: `backend/strata/engine/engine.py` (changed), `backend/tests/test_v13_perf2_identity.py` (new, SYNTHETIC store).
Base: the live backend as it was at 07:30:07 PST (`perf2/ref3`). Proven copy: `perf2/A3` (= ref3 + this patch, byte for byte).
The engine version is not changed by this patch (the live tree itself went from 7.2.1 to 7.2.3 while I worked, see "Live drift").

## What it does

`Backtester.run` decides once, before the first session, from the configuration alone (`Backtester._quiet_shape`), whether a minute can
be known to be QUIET: a minute at which no entry rule can fire and no exit rule can act. At a quiet minute the loop does not call
the strategies' exit and entry phases. It still does everything else the plain loop does at that minute:

- every open position is marked at that minute (`mark_all`: prices, stale flags, diagnostics, mfe/mae, rec_peak/rec_trough);
- the position's best profit is kept (`peak_pnl`, the one thing `RuleStrategy.check_exits` does for a clock-only strategy when no
  rule holds; `price_cross` is cleared as it does);
- the account's equity is recorded at that minute, and the highest equity, buying power and position count of the day are kept;
- the margin requirement is worked out, except when it is provably the one of the minute before: nothing was opened, closed or
  changed since, and every open position's requirement is in `margin_check`'s own memo (requirements that do not depend on
  prices). The first quiet minute after any other minute always works it out.

One thing is postponed, not skipped: a leg's implied volatility and greeks of a quiet minute are read at the next minute that is not
quiet (or at the end of the session), from the same row (`_read_later`). A row's values depend on nothing but the row. The chain's
`greeks_computed` flag is set at the minute the plain loop would have set it. With `record_paths` (which reads greeks every minute)
nothing is postponed.

## The whitelist, in words

A minute is quiet only if ALL of this holds; otherwise it takes the existing body of the loop, unchanged.

Decided before the run (else no minute of the run is quiet):
- `STRATA_ENGINE_PLAIN_LOOP` is not 1; the account is not liquidated on a margin call; the run does not continue another run's saved
  state; it is not a signals-only run;
- every strategy is a `RuleStrategy` itself (no subclass), not explained at every tick, with no hedge, no sequence, no adds, no systems;
- every strategy's entry rule is exactly one enabled, not negated AND group holding exactly one enabled, not negated `plan_moments`
  condition whose moments are a dict of lists: what `strata.plan.backtest.compile` writes for every research plan.

At the minute:
- no strategy has an order working (`pending`), none has rolls due, and the minute is not one of that session's entry moments of
  any strategy;
- for every open position (one opened at this very minute is not looked at by the plain loop either): its strategy's exits are a
  clock time (`time_exit`) and/or a holding time in minutes (`max_hold.minutes`), or nothing (held to expiration), and nothing else:
  no target, stop, trailing stop, DTE exit, underlying exit, greek exit, roll, stage, leg rule, custom expression, holding time in
  days; the position has no exit waiting; the clock time (or the session's close, if earlier) is not reached and this is not the
  session's last tick; the holding time is not reached.

So a plan with a target or a stop is quiet only while it has no position open; a plan whose exit is a custom expression
(close-anchored, sessions later, underlying level) likewise.

## Proof (all run by me; nothing is claimed that was not run)

Everything below was run three times, once on each base the live tree forced on me (06:17, 06:50, 07:30). The counts given are those
of the last base (ref3, 07:30) unless said otherwise.

1. 32 real plans on the sandbox (`sandbox/perf2`, SPY/QQQ/IWM history), each in its own process, the whole stored record compared
   (every trade, skip, equity point, audit field): `perf2/diff2.py` (the earlier diff.py pointed at perf2), 22 plans of the earlier
   set + 10 added for this change (y_pt_sl target+stop intraday; y_sl_only; y_multi_time four entries a day; y_hold_multi held
   several days across an expiration; y_spread_time and y_spread_exp a vertical spread; y_premium_pct premium sizing on the account
   path; y_after_only holding time only; y_weekly_time; y_late_exit).
   **ref3 against A3: 32/32 IDENTICAL** (`perf2/cmp_A3.log`; 30 confirmed, 2 withheld (y_hold_multi, y_weekly_time), the same on both
   sides; 1 to 2,845 trades). Earlier bases: 06:50, 32/32 (`cmp_A2.log`); 06:17, 32/32 (`cmp_stageA.log`).
   19 of the 32 have quiet minutes while a position is open; 13 must NOT (a price or per-minute exit rule: r3 r4 r8 r9 x_underlying
   x_credit_dollars x_alternatives x_same_minute x_weekly x_after_minutes y_pt_sl y_sl_only y_weekly_time) and are quiet only while
   flat (`perf2/shapes.py`). No research plan compiles to a shape the run refuses outright; those shapes are covered by the tests below.
2. `tests/test_v13_perf2_identity.py`, SYNTHETIC store, seed 20261211: 46 plans (40 drawn + 6 fixed shapes), each run with and without
   `STRATA_ENGINE_PLAIN_LOOP=1`; compared: the plan record, and inside the engine every trade, unresolved position, day, the account at
   every minute, diagnostics, events, every field of every position and leg (iv, greeks, stale marks, and the fields engine 7.2.3
   added), cash, peak equity, the day's highest buying power and position count; every fifth with the real audit. Also: the whitelist
   itself (shapes that must refuse), coverage (at least 36 plans traded, 10 held through quiet minutes, 8 never quiet while held), a
   clock exit later than an early close. In A3: **49 passed, 2 skipped** (the 2 belong to stage B).
   Deliberately broken (in a throwaway copy, removed afterwards; `perf2/mutations_B3.log`, run on ref3 + stage B at 07:41 to 07:46):
   9 ways of breaking this stage, **9 of 9 caught**: best profit not kept (24 tests fail), exit minute taken as quiet (10), margin never
   worked out in a quiet minute (4), greeks dropped at session end (6), greeks dropped before a minute that is not quiet (2), an entry
   moment taken as quiet (46), holding time a minute late (8), peak equity not kept (21), last tick quiet for a clock exit (1).
3. The engine's own tests in A3: `tests/test_v13_perf2_identity.py tests/test_v13_perf_identity.py tests/test_v13_fix*_engine_*.py`
   (11 files: fix2 to fix6) `tests/test_v12_plan_execution.py tests/test_v12_plan_audit.py tests/test_v12_engine_exits.py
   tests/test_v11_backtest.py tests/test_v11_plan_audit.py tests/test_v7_*.py` (13 files): **589 passed, 3 skipped, 0 failed**
   (`perf2/tests_A3.log`). The same list without the new file in ref3 untouched: 540 passed, 1 skipped.
   `tests/test_v12_plan_backtest*.py` of the brief does not exist (no file of that name); test_v12_plan_execution.py and
   test_v11_backtest.py were run instead. test_v12_plan_audit.py passes whole: the pending patch for its two tests is in the live tree.
4. `STRATA_ENGINE_PLAIN_LOOP=1`: in ref3 + stage B, 8 of the 32 plans, 8/8 identical to ref3 (`perf2/cmp_B3_plain.log`; the same on
   the 06:50 base); in the test every plan's plain run counts 0 quiet minutes.

## Timings (perf/measure.py's children through `perf2/timing.py`, trees in rotation, fresh process each; shared machine)

Measured on the 06:50 base (ref2 against ref2 + stage A). One backtest, 0DTE at-the-money SPY call 09:35 to 15:30, 712 trades, n=3
each, load (1 min) 5.1 to 8.5:

| call | before | stage A |
|---|---|---|
| first, in process | 10.78 s (10.10, 10.78, 11.00) | 9.50 s (8.68, 10.01, 9.50) |
| related plan, in process | 9.07 s (8.45, 9.07, 9.94) | 7.43 s (7.23, 8.33, 7.43) |
| first, worker process | 11.85 s (10.59, 11.85, 12.05) | 9.54 s (9.09, 10.69, 9.54) |
| related, worker process | 9.88 s (8.81, 10.29, 9.88) | 7.73 s (7.59, 8.22, 7.73) |
| identical request | 0.06 s | 0.06 s |
| engine inside the job (median, first) | 7.53 s | 6.16 s |

20 related configurations (measure.py's batch: 5 entry times x 2 strikes x exits with and without target+stop), 2 workers, n=3,
load 9 to 17: before 98.6 s (98.6, 97.9, 134.3), stage A 94.0 s (94.0, 92.9, 113.9). Half of these plans have a target and a stop
and are quiet only while flat, so the batch gains little from this stage alone.

On the 07:30 base (ref3 against A3), n=3, loads 4 to 13 (table in STAGE_B.md): first in process 10.77 -> 11.89 s (rounds: 12.66 ->
14.38 at load 10 to 12; 10.61 -> 8.67 at load 5; 10.77 -> 11.89 at load 6 to 7), related 9.66 -> 7.84 s, first in a worker 11.00 ->
10.39 s, related in a worker 9.96 -> 8.07 s. A tree's own runs differ by up to 40% between rounds there, more than this stage saves:
three of the six "first" comparisons and one of the six "related" ones show stage A slower (rounds one and three, load 6 to 13); in
round two (load 4 to 6) it is faster in all four (first 10.61 -> 8.67 and 10.44 -> 8.72, related 8.58 -> 7.38 and 8.61 -> 6.99).

Targets: one backtest in 3 to 5 s NOT met by this stage alone (7.2 to 10.7 s). See STAGE_B.md.

## What could still go wrong

- The quiet minute repeats by hand what `RuleStrategy.check_exits` does when no rule holds (`peak_pnl` at recorded prices,
  `price_cross` cleared). An engineer who adds a per-minute side effect to `check_exits`, `check_entry` or the loop body for the
  whitelisted shape must add it to the quiet branch too, or narrow `_quiet_shape`. The differential test fails when they differ
  (it failed for every such mutation tried), but only for effects the synthetic plans reach.
- This happened once while I worked: engine 7.2.3 (live, 06:45) moved `peak_pnl` to recorded prices. The first version of the quiet
  branch used the old formula; the rebased one uses `trigger_pnl`, and the proof was run again on the rebased code.
- Proven for plans from `strata.plan.backtest.compile`. A hand-built configuration that fits the whitelist takes the quiet path too;
  the engine tests (v7, v11, v12) pass, but their configurations mostly have other entry rules and take the plain loop.
- A future exit rule not named in `_quiet_shape`'s list would be treated as "clock only" unless added to the list. The list names
  the exit rules `RuleStrategy.check_exits` reads as of the 07:30 base.

## Live drift (the brief's check before writing the patch)

- First copy 06:17. At 06:49 the live engine had changed (engine.py, rules.py, portfolio.py, expr.py, hires.py, selection.py,
  plan/backtest.py, plan/audit.py: engine 7.2.3, targets and stops on recorded prices). Second copy 06:50:36 (`perf2/ref2`); my engine
  change merged onto it (three-way, no conflict), the quiet branch's `peak_pnl` changed to the new formula; all proof run again.
- At 07:29 the live tree had changed again (rules.py 07:18, selection.py 07:18, market.py 07:23, audit.py 07:23, config.py). Third copy
  07:30:07 (`perf2/ref3`). `engine.py` was still the 06:50 file, so this stage's patch is unchanged; the 32 plans, the test file, the
  mutations and the engine's tests were run again on the third copy (the counts above).
- At 07:47, when the patch was written: `engine.py`, `market.py`, `rules.py`, `portfolio.py`, `selection.py`, `conditions.py`,
  `margin.py`, `plan/backtest.py`, `plan/audit.py`, `data/store.py` in the live tree were the 07:30 files (cmp), and the patch applied
  to copies of the live files gave exactly the proven files.

## Apply and re-check

    cd <repo>/backend && patch -p1 --dry-run < <scratch>/perf2/stage_A.patch
    cd <repo>/backend && patch -p1 < <scratch>/perf2/stage_A.patch
    cd <repo>/backend && STRATA_DATA_DIR=<scratch>/sandbox/perf2 STRATA_NO_DOTENV=1 STRATA_OFFLINE=1 \
      STRATA_SECRET_STORE=file .venv/bin/python -m pytest -p no:cacheprovider -q tests/test_v13_perf2_identity.py tests/test_v13_perf_identity.py

Apply stage_A.patch OR stage_B.patch, never both: stage B's patch already holds stage A.
