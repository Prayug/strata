# w2-PERF-engine: faster options backtests, no figure changed

## Outcome

A single 0DTE backtest over 713 sessions (the profile's workload, through the toolkit, n=3 each) went from a median of
**14.1 s to 10.6 s** on the first call. A related or identical call in the same process went from 13.4-13.8 s to 8.8-8.9 s.
Engine time inside the job went from 10.8 s to 7.5 s. run_backtests of 20 related configurations on 2 workers went from
**119.8 s to 91.1 s** (n=1). The output is unchanged. On a frozen copy of the code taken before any change, 22 plans over the
full stored history matched exactly: every trade with all its fields, every figure, the equity curve, entries and skips, and the
audit's checks and verdict. The targets are **not met**. One backtest still takes 10.6 s against the 3-5 s target, and 100
configurations would take about 7.6 min against 30-60 s (20 took 91 s; scaled linearly, not run). What would close the gap is
item 1 (skip minutes or vectorise marking for time-only exits) or 4b (one pass over several strategies). Neither was done; see
NOT done.

## What changed (all in files I own; no ENGINE_VERSION change, since the output does not change)

- backend/strata/engine/market.py
  - `_expand_trade_core` (new) holds expand_trade_bars' calculation and returns numpy arrays. `expand_trade_bars` builds its data
    frame from them, so other callers (data/planner.py) are unchanged.
  - `DayChain.from_trade_arrays` (new) builds a session's trade-bar chain straight from those arrays. Before, the engine built a
    Polars data frame and DayChain.__init__ converted it back to arrays. Every array is identical in values and dtype. The
    snapshot index is computed from the time-sorted column, not with np.unique.
  - `DayChain._ss/_se`: snapshot bounds stored as Python lists. `find` and `snapshot_at` call `.searchsorted` on the array
    directly instead of the np.searchsorted wrapper.
  - `UnderlyingSeries.day_index`: memo per date, tied to the identity of the `days` array.
  - `UnderlyingSeries.last_bar`: method call instead of the wrapper.
  - `UnderlyingSeries.price_at`: keeps the last answer. Key: (t, d) plus the identity of the `c` and `o` arrays, which `rescale`
    replaces.
- backend/strata/engine/engine.py
  - `_trade_chain` uses the array path unless `STRATA_ENGINE_PLAIN_LOOP=1` (read in `Backtester.__init__` as `self.plain`). A
    file with a missing `right` also takes the plain path, because the frame compares a missing value differently.
  - `fill_price`: the `slippage_percent_first` branch no longer calls `ex.model_copy(...)` at every mark. The same arithmetic is
    done inline, including the `+ side * 0.0` step.
  - `_mark_leg`: for a `DayChain`, a row's greeks are worked out once and read from the stored columns, without five
    `_LazyGreek` objects per leg per minute. This is the same check `_LazyGreek.__getitem__` makes.
  - `_update_position_values`: `-int(np.sign(qty))` is replaced by an int comparison.
  - `margin_check`: keeps a covered position's requirement while its contracts and quantities stay the same (see the cache keys
    below).
  - The account equity is computed once per minute instead of twice.
- backend/strata/engine/margin.py: `spot_independent(legs, shares, model)` (new). It repeats `requirement`'s own branch tests
  and tells whether the result can depend on the spot or on the premiums.
- backend/strata/engine/rules.py: `check_exits` writes the "P&L ..." words of a target or stop only when one is hit (new helper
  `_said`). Before, they were formatted at every minute.
- backend/strata/engine/conditions.py: `eval_leaf` for `entry_times` and `plan_moments` returns `(False, "")` when called lazily
  and not hit. Only the lazy pre-pass of `evaluate` passes `lazy=True`, and it throws the text away.
- backend/tests/test_v13_perf_identity.py (new, 13 tests, SYNTHETIC store built with tests/fix_a_fixture.py):
  - 7 plan backtests run with the fast paths and again with STRATA_ENGINE_PLAIN_LOOP=1. They must be identical trade for trade
    and record for record, with the real audit. The plans: time exit; target+stop; credit spread to expiration with a dollar stop;
    naked short put (Reg-T path); two entries with premium sizing and after_minutes; next-session hold with one position open;
    straddle with underlying exits. The test also checks that the fast path was taken.
  - The chain built from arrays equals the chain built from the frame, attribute by attribute (dtype and values, the lazily
    computed greeks too).
  - The inline fill price equals the old `model_copy` version (3 fill models x 3,000 random prices x 3 sides, sign of zero
    included).
  - A requirement that `spot_independent` marks as not depending on the spot does not change with the spot (NaN included) or
    with the premiums (4,000 random structures, of which more than 500 were covered).
  - The day_index memo equals the search.
  - Mutation check: with every row in the second half of a chain priced 1 cent higher (a pytest plugin in $S/perf/mut/), 3 of
    the 7 plan tests fail. The other 4 plans had already closed their positions by then.

Not changed: plan/backtest.py, plan/audit.py, plan/prices.py, plan/worker.py, bench*.py.

## How identity was proved

- Reference tree: `rsync` of backend/strata to $S/perf/ref/strata at 05:18, before any edit.
- Harness: $S/perf/diff.py.
  - "work" is the reference tree with ONLY my owned files overlaid from the repository ($S/perf/mine). Other engineers changed
    toolkit, lab, futures and api files during the night, and a difference must come from my change alone.
  - Each tree runs in its own processes on the sandbox $S/sandbox/perf. Two processes at a time, in-process
    `strata.plan.backtest.run`, which is the function the worker calls.
  - The whole record is compared as JSON (floats exactly). The comparison covers `_trades` (every field: fills, timestamps,
    mfe/mae, explain texts), figures, `_raw.equity`, `_raw.moments`, entries/skips, coverage, notes, `check` (every audit check
    with its counts and examples) and status. Only fields named runtime/seconds/created/elapsed/timing are left out.
- Plans (22, full stored history unless the plan says otherwise):
  - r1-r12 from findings/recompute-backtests/plans.json: calls, puts, the straddle, the QQQ call spread, held-to-expiration
    calls, premium-sized entries twice a day, the QQQ put credit spread with PT/SL, the IWM single day and full history, and a
    June close exit.
  - The profile's two workloads: 09:35 and 10:00 -> 15:30.
  - x_underlying: underlying up/down exits.
  - x_credit_dollars: QQQ 20-delta put spread with PT multiple and a dollar stop.
  - x_alternatives: two groups, max_open 1, PT.
  - x_account: risk_percent sizing, no reinvest, daily loss limit, three entry times, VWAP condition.
  - x_same_minute: the fix-A case, exit and next entry at 15:00 with one position allowed and two groups.
  - x_weekly: sold 25-delta puts, nearest weekly, PT, hold to expiration, overlapping.
  - x_after_minutes: IWM, three entries, SL, after_minutes, premium sizing.
  - x_straddle_close.
- Results (logs in $S/perf/):
  - After the item-5 changes: cmp1.log, **22/22 IDENTICAL**.
  - After the array chain build: cmp2.log, **22/22 IDENTICAL**.
  - Final code: cmp3.log, **22/22 IDENTICAL**.
  - Plain path (STRATA_ENGINE_PLAIN_LOOP=1) on prof_0935, r3, r9, x_account, x_same_minute, x_weekly: cmp_plain.log, **6/6
    IDENTICAL** to the reference.
  - Statuses: all 22 confirmed. Trade counts from 1 to 1,432.
- $S/perf/chain_eq.py: 78 real sessions (SPY, QQQ, IWM, every ~25th stored session, the whole chain), each built both ways. Every
  attribute was identical, including the greeks computed lazily on sampled rows. Run before and after the last market.py edit.
- Trailing stops: the plan language has no trailing exit, so no plan could exercise one. The engine code for trailing stops was
  not changed.

## Tests run (only files that concern the change; never the whole suite)

`cd backend && .venv/bin/python -m pytest -p no:warnings -o addopts="" -q ...`:
- test_v13_perf_identity, test_engine_hand, test_margin_execution, test_v12_fill, test_v5_market, test_v12_engine_exits,
  test_v13_fix2_engine_print_age_settlement, test_v13_fix2_engine_vix_benchmark: **126 passed**.
- test_v5_engine, test_v7_engine, test_v11_posteval_engine, test_v4_execution_data, test_v12_plan_execution, all 10
  test_v13_fix_a_*: **124 passed**.
- test_v11_backtest, test_v7_performance, test_v11_toolkit_backtest, test_v13_lab_execution: **154 passed**.

## Before / after (measure.py, same machine, same settings, minutes apart)

- Command: `PYTHONPATH=<tree> PERF_OUT=raw_w2_<ref|mine>.json PERF_N_BACKTEST=3 PERF_N_BACKTEST_POOL=2 PERF_N_BATCH5=1
  PERF_N_BATCH20=1 measure.py backtests batches`.
- The reference tree ran 05:31-05:38; mine (the overlay with the final code) ran 05:41-05:46.
- PYTHONPATH selects the tree: measure.py runs its children as a script, so its own folder comes first on sys.path, and spawned
  workers inherit sys.path. The profile's raw.json was not touched.
- Raw files: $S/perf/raw_w2_ref.json and raw_w2_mine.json. Table: `python3 $S/perf/w2_table.py`.

| measurement | before | after | after/before |
|---|---|---|---|
| 0DTE ATM call 09:35->15:30, 713 sessions, inline, first call | 14.12 s (13.27-14.70, n=3) | 10.60 s (10.06-10.74, n=3) | 0.75 |
| same, related call (entry 10:00) | 13.76 s (12.68-14.31) | 8.82 s (8.20-10.03) | 0.64 |
| same, identical call | 13.35 s (11.86-16.17) | 8.94 s (8.58-9.27) | 0.67 |
| inside the job, first call (engine / audit / entry moments) | 10.76 / 1.83 / 0.58 s | 7.47 / 1.52 / 0.58 s | engine 0.69 |
| through a worker, first call | 16.16 s (15.89-16.43, n=2) | 10.61 s (10.35-10.86, n=2) | 0.66 |
| through a worker, related / identical | 13.39 / 14.22 s | 8.68 / 9.07 s | 0.65 / 0.64 |
| run_backtests of 5 related configurations, 2 workers | 42.31 s (n=1) | 30.71 s (n=1) | 0.73 |
| run_backtests of 20 related configurations, 2 workers | 119.85 s (n=1) | 91.14 s (n=1) | 0.76 |
| peak RSS, inline process (3 backtests) | 1078 MB (1019-1118) | 1137 MB (1101-1149) | ranges overlap; not investigated |
| peak RSS, worker | 1047 MB (985-1108) | 1018 MB (933-1102) | |
| peak RSS, one batch worker (5 / 20) | 1097 / 1167 MB | 936 / 1078 MB | |

**Noise.**
- The machine was shared throughout. The 1-minute load average was 3.9-5.8 during the reference block and 4.4-5.5 during mine
  (per child: ref 3.88, 4.34, 4.47, 5.41, 5.76; mine 4.87, 4.74, 4.38, 4.80, 5.26). Batches ran at 5.8 -> 8.7 (ref) and 5.5 -> 7.7
  (mine).
- The spread within a set: up to 4.3 s for the reference identical call (11.9-16.2), 1.8 s for mine.
- The batch numbers are single runs.
- My own harness and tests also used the CPU at times. A short 12 s pytest run overlapped the reference block.
- Harness timings, one run each, 2 processes at a time (out/*_times.jsonl, not a measurement): ref 0.7-39.3 s per plan, final
  0.5-27.2 s. For example prof_0935 took 13.9 -> 9.4 s and x_same_minute 39.3 -> 27.2 s.
- Last cProfile of prof_0935 (prof_work2_prof_0935_*.txt): engine 13.7 s under the profiler, against 23.2 s for the reference
  (prof_ref_prof_0935_*.txt).

## Caches and how each is keyed

There is no cache that outlives one calculation. Each memo below lives inside one object of one run, so a change of data, code or
plan cannot reach it:
- `UnderlyingSeries` day index: key = the date. It is tied to the identity of the series' `days` array (rebuilt if the array is
  replaced) and lives with the series object, which one Backtester builds from the store.
- `UnderlyingSeries.price_at`: one entry. Key = (t, d) and the identities of the `c` and `o` price arrays (`rescale` replaces
  both). No array of the series is ever written in place (grep).
- `Backtester._req_memo`: key = position id -> (tuple of (is_call, strike, qty, multiplier) of the open option legs, stock
  quantity, margin model). It is stored only when `spot_independent` says the requirement cannot depend on the spot or the
  premiums, and it is dropped otherwise. It lives in the Backtester, not on the position, so `state()` (which serialises
  vars(position)) is unchanged.
- `DayChain._ss/_se`: derived from the chain's own snap_start/snap_end at construction.

## Effect on stored results

None. The harness found zero differences on 22 plans. ENGINE_VERSION is unchanged on purpose: per the profile's item 1, a pure
speed-up must not change it. No stored result needs to be recalculated.

## NOT done / not verified

- **Item 1 (skip minutes for time-only exits): not done.** I looked at what it would take. The plan layer already skips
  sessions with no entry moment (`sessions=`). Inside a session, a time-exit position is still marked at every minute for mfe/mae,
  the stale and missing counts and flags, the intraday equity and the account peaks. Skipping only the minutes with nothing open
  saves loop overhead alone: nothing for the profile's 09:35->15:30 plan, and about 1 s for 09:35->10:35 plans. The real gain
  needs marking vectorised over the held contract's rows, with every side effect reproduced. I did not judge that safe to land
  tonight. STRATA_ENGINE_PLAIN_LOOP=1 exists and currently switches off the array chain build only. The always-on micro changes
  (index lookups, fill price, margin memo, lazy words) are held equal to the replaced formulas by direct tests instead.
- **Item 3a (prepared chains cached per worker): not done.** Measured with $S/perf/chain_mem.py: a SPY same-day chain is 4.6
  MB per session (max 5.8), so 3.3 GB for the 728 sessions of one symbol. The bars it is built from are 0.78 MB per session,
  0.57 GB. A worker limit of 4 GB with several workers cannot hold that. A smaller LRU, run over sessions in order, hits nothing
  on the next configuration.
- **Item 3b (strike band): not done.** Delta and premium selection and the selection diagnostics read strikes far from the
  money, so I could not show it identical.
- **Item 4a (related plans to one worker): not done.** The scheduling lives in plan/toolkit.py (not mine), and without item 3a
  there is nothing for it to share.
- **Item 6 (audit reads): not done.**
  - Measured on 60 SPY sessions with $S/perf/rd_bench.py: the full read is 1.37 ms, one expiration 0.98 ms. The per-row
    timezone conversion is not the cost: 0.7 µs a row, and only the held contract's rows are converted. A whole-frame Polars
    conversion would cost more.
  - The premium-exit scan and the missing-price paths call `frame(d)` to test whether the session has data, so they would read
    the whole file anyway.
  - The audit is still ~1.5 s per backtest.
- Not run: `strata bench` (its synthetic quote-chain workloads go through the changed find/snapshot/margin code; the test files
  above cover them, but the bench itself was not run); the frontend; any API/MCP route. The toolkit path ran only through
  measure.py, with the reference toolkit in the overlay.
- The harness compares plan records. The engine's intraday equity frame and paths (`record_paths`) are not part of a plan
  record, so they were not compared directly. Plan backtests run with record_paths=False. The new test compares whole plan
  records only.
- Peak RSS inline: medians 1078 -> 1137 MB with overlapping ranges, n=3. Not investigated.
- What is left in the profile (prof_work2_prof_0935_tottime.txt):
  - The two Parquet reads per session (engine and audit, about 2 s of the 10.6 s).
  - The per-minute Python of mark/exits/entry/margin, spread over many functions.
  - `_fill_row`: every minute, the open leg's greeks are computed by the scalar kernels although a plan backtest reads them only
    at some moments. Making them lazy needs LegState properties, which would change `state()`.

## PATCHES FOR OTHERS

None required. Every change is in backend/strata/engine/** and the new test file.

Also not done: adding the profile's real 0DTE backtest as a `real_` workload in strata/bench*.py. The profile recommends it,
those files are mine, and I did not get to it.
