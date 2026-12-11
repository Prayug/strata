# Stage B: stage A, and a session's option chain built without its two sorts

Patch: `<scratch>/perf2/stage_B.patch` (written 07:47 PST, 11 Dec 2026). CUMULATIVE: it holds
stage A. Apply it INSTEAD of stage_A.patch, to the unpatched tree.
Files: `backend/strata/engine/engine.py`, `backend/strata/engine/market.py` (changed), `backend/tests/test_v13_perf2_identity.py` (new,
SYNTHETIC store; the same file as in stage A).
Base: the live backend as it was at 07:30:07 PST (`perf2/ref3`). Proven copy: `perf2/B3` (= ref3 + this patch, byte for byte).
The engine version is not changed by this patch. Read STAGE_A.md first: this note says only what stage B adds.

(This is not the brief's item B, the shared memory-mapped arrays: see "Not done". It is the brief's item C, what the profile showed
next: unprofiled, building the 713 sessions' chains was 4.4 to 4.7 s of the 8.5 s the engine took for one backtest, more than the
minute loop.)

## What it does

On trade-bar data the engine turns a session's stored one-minute bars into the chain it reads at every tick: for each tick, each
contract's last bar that had ended by then. The existing code (`market._expand_trade_core`) did that with a sort of the bars by
(contract symbol, time), a binary search per (tick, contract) pair, and then `DayChain.from_trade_arrays` sorted all rows again by
(tick, contract number).

`market._trade_chain_arrays` (new) gives the same arrays in the order `from_trade_arrays` wants, so that neither sort is needed:
- bars are grouped by the contract's number (the key the chain is searched by), with one stable sort when the file is in time order
  (as stored files are) and a two-key sort otherwise;
- "the last bar of each contract that had ended by each tick" is a running count (bincount + cumulative sum) instead of a search;
- the underlying at a print is looked up once per bar, in the part of the underlying's bars that this session's prints can reach;
- rows come out tick by tick, contracts in ascending number within a tick: already the order of the chain, so `from_trade_arrays`
  takes them as they are (it still checks that they are sorted, and sorts if they were not).
`DayChain.from_trade_arrays` accepts a ready `is_call` column and does not copy columns that are already in order.
`_expand_trade_core`, `expand_trade_bars` and `DayChain.__init__` are untouched: they are the plain path and the reference.

## The whitelist, in words

The new build is used only when ALL of this holds; otherwise `_trade_chain_arrays` returns None and the session is built by
`_expand_trade_core`, exactly as before:
- `STRATA_ENGINE_PLAIN_LOOP` is not 1 (then the chain is built through the data frame, as it always was), and the file has no
  missing `right` (both conditions were already there);
- no bar has a missing time, contract symbol, expiration, strike or right;
- no contract has two bars at the same time (the old code keeps "the last one in its sort order": that order is not reproduced here);
- contract symbol and contract number correspond one to one in the file (two symbols for one number, or one symbol under two
  numbers, go back to the old code).
It does not depend on the plan: every plan's chains are built this way when the session's file allows it.

## Proof (counts of the last base, ref3 of 07:30, unless said otherwise)

1. 32 real plans on the sandbox, own process each, the whole record compared (as in STAGE_A.md):
   **ref3 against B3: 32/32 IDENTICAL** (`perf2/cmp_B3.log`; 30 confirmed, 2 withheld, the same on both sides).
   Earlier bases: 06:50, 32/32 (`cmp_B2.log`); 06:17, 32/32 (`cmp_stageB.log`).
   With `STRATA_ENGINE_PLAIN_LOOP=1` in B3, 8 of them (prof_0935 r3 x_after_minutes y_pt_sl y_multi_time y_spread_exp y_premium_pct
   x_weekly): 8/8 identical to ref3 (`perf2/cmp_B3_plain.log`); the same on the 06:50 base.
2. Chains compared directly, array by array (`perf2/chain_eq2.py B3 5`, real sandbox sessions of SPY, QQQ and IWM, with the tick sets
   and expiration filters plans use: whole chain, same-day only, five-minute clocks, later expirations): 1,165 chains built both ways,
   every attribute, the statistics' order and types equal; 5 empty both ways; 0 handed back. 14 made-up damaged files (nulls, duplicate
   bars, two symbols for one number, unsorted, bars outside the session): 5 handed back to the old code, 9 taken or empty, all equal.
3. `tests/test_v13_perf2_identity.py` in B3: **51 passed**. Besides the 46 plans of stage A (whose every run now goes through the new
   build on one side and the data frame on the other): the chain built three ways is equal (new, old arrays, data frame), and a file
   the new build cannot be shown to read the same is handed back.
   Deliberately broken, 12 ways in all on ref3 + stage B, **12 of 12 caught** (`perf2/mutations_B3.log`): the 9 of stage A, and for this
   stage: a bar seen one tick late (46 tests fail), the underlying at a print read one bar off (8), contracts in a tick not in key
   order (2). The mutated copy was removed; B3 and the patch hold none of them.
4. The engine's own tests in B3 (the list of STAGE_A.md, 27 files with the new one): **591 passed, 1 skipped, 0 failed**
   (`perf2/tests_B3.log`); ref3 untouched, the same list without the new file: 540 passed, 1 skipped.

## Timings (as in STAGE_A.md: measure.py's children, trees in rotation, fresh process each)

Measured on the 06:50 base (ref2, ref2 + A, ref2 + A+B). One backtest, 0DTE at-the-money SPY call 09:35 to 15:30, 712 trades, n=3
each, load (1 min) 5.1 to 8.5:

| call | before | stage A | stage A+B |
|---|---|---|---|
| first, in process | 10.78 s (10.10, 10.78, 11.00) | 9.50 s | 7.78 s (7.40, 8.27, 7.78) |
| related plan, in process | 9.07 s (8.45, 9.07, 9.94) | 7.43 s | 6.01 s (5.87, 6.10, 6.01) |
| first, worker process | 11.85 s (10.59, 11.85, 12.05) | 9.54 s | 7.74 s (7.74, 7.78, 7.64) |
| related, worker process | 9.88 s (8.81, 10.29, 9.88) | 7.73 s | 5.84 s (6.02, 5.84, 5.78) |
| identical request | 0.06 s | 0.06 s | 0.06 s |
| engine inside the job (median, first) | 7.53 s | 6.16 s | 4.45 s |
| audit inside the job (median, first) | 1.54 s | 1.61 s | 1.57 s |

20 related configurations, 2 workers, n=3 each, load 9 to 17 (other engineers' jobs; the third round ran at load 13 to 17):
before 98.6 s (98.6, 97.9, 134.3); stage A 94.0 s (94.0, 92.9, 113.9); stage A+B 83.3 s (72.2, 84.7, 83.3).
Inside the jobs, first round, summed over the 20: engine 143.6 s -> 92.4 s, audit 42.3 s -> 40.7 s. Peak memory of one worker: 0.9 to 1.1 GB
in all three trees.

On the 07:30 base (ref3, A3, B3), the same call, n=3 each, the first round at load 10 to 13, the second at 4 to 6, the third at 6 to 7
(a tree's own runs differ by up to 40% between rounds, so read the rounds, not only the medians):

| call | before (ref3) | stage A (A3) | stage A+B (B3) |
|---|---|---|---|
| first, in process | 10.77 s (12.66, 10.61, 10.77) | 11.89 s (14.38, 8.67, 11.89) | 10.28 s (11.20, 7.38, 10.28) |
| related plan, in process | 9.66 s (10.44, 8.58, 9.66) | 7.84 s (12.01, 7.38, 7.84) | 6.94 s (9.16, 5.74, 6.94) |
| first, worker process | 11.00 s (13.90, 10.44, 11.00) | 10.39 s (15.19, 8.72, 10.39) | 8.20 s (12.76, 7.76, 8.20) |
| related, worker process | 9.96 s (13.35, 8.61, 9.96) | 8.07 s (10.58, 6.99, 8.07) | 7.48 s (10.35, 5.88, 7.48) |

The quietest round (load 4 to 6) repeats the 06:50 figures: first 10.6 -> 8.7 -> 7.4 s, related 8.6 -> 7.4 -> 5.7 s.

100 related configurations: 5 entry times x 5 strikes x 4 exits (three of the four exits have a target, two also a stop), as five
calls of 20 one after the other (`run_backtests` takes at most 24 plans a call) in one pool of 2 workers, on the 07:30 base, n=1 each:
before 479.5 s (the five calls: 99.9, 91.9, 104.8, 99.5, 82.3; load 8 to 11); stage A+B 453.3 s (114.4, 98.6, 89.3, 73.5, 76.2; it ran
first, at load 8 to 15). All 100 confirmed in both. Inside the jobs, summed: engine 706.0 s -> 582.9 s; audit 208.2 s -> 257.1 s. The
audit's code is the same in both, so that difference is the machine's load, and it is as large as the gain: with n=1 at this load the
wall times say only that the batch is not slower and that 100 configurations take about 7.5 minutes with 2 workers. Three quarters of
these plans have a target or a stop and are quiet only while flat; stage A alone was not measured at 100.

## Targets, in numbers

- One options backtest in 3 to 5 s: NOT met. 5.7 to 6.1 s for a plan run in a process that is already warm ("related"), 7.4 to 8.3 s
  for the first in a fresh process, at load 4 to 8 (slower at higher load, tables above). Before: 8.5 to 10.3 s and 10.1 to 12.1 s.
- 100 configurations in 30 to 60 s: NOT met, by far (see above).
- Identical request: 0.06 s, as before (not touched).
- Cancellation under 500 ms: NOT measured by me, and not changed by these patches. A plan backtest in a worker is stopped by ending the
  worker's process (`plan/worker.py`, `Pool._drop`: terminate, then kill), which does not wait for the engine; the engine's own
  `should_cancel` is still asked once per session, and a session is now about 6 ms of engine time instead of 10.

## What could still go wrong

- A stored file of a kind I did not think of. The guard is the whitelist above (anything doubtful goes back to the old code) and
  `from_trade_arrays`' own check of the order; the direct comparison covered 1,165 real sessions and no real file was handed back.
- `contract_key` (the number) and the sort of the old code by symbol agree on what "a contract" is only when they correspond one to
  one; that is checked per file, not assumed.
- Memory: the running count is a (ticks x contracts) table of 8-byte integers per session, held while that session's chain is built
  (390 ticks x 150 contracts: 0.5 MB; x 3,000 contracts: 9 MB). The worker's peak memory did not rise in the runs above (0DTE plans).
- The live `market.py` got a new function (`cent_close`, 07:23) at the very place my function was added; the two were put one after
  the other by hand (a merge conflict of position only, no line of either changed). The patch is against the 07:30 file.

## Not done (described, not offered)

- The brief's item B, built chains shared between related configurations as memory-mapped arrays in the data folder's cache area, more
  workers, a `STRATA_MAX_WORKERS` default: not started. A built chain is about 4.6 MB a session, 3.3 GB for one symbol's 713 sessions
  per tick set and expiration filter; it needs a format, a key that covers everything the chain depends on, invalidation when the store
  changes, and a size limit, and it could not be proven in the time. After this stage the chain build is 2.7 to 2.9 s of a backtest
  (reading the parquet about 1.0 s of it, which is `data/store.py`, not my file). More workers: I was limited to 2 worker processes on
  this machine and did not measure 3 or more; one worker peaks at 0.9 to 1.1 GB.
- Vectorised marking of a held position over the quiet minutes of a session (the rest of the brief's item A): the minute loop is
  about 1.5 s of a backtest now. Not started: too much of the engine's state per minute to prove in the time.
- A chain that holds only what is read (all contracts at the entry moments, the held contracts elsewhere) would remove most of the
  remaining 1.3 s of chain arrays for the whitelisted plans. Not started.
- The audit is 1.5 s of one backtest and 2 s a job in the batch; most of it (1.4 of 2.6 s under the profiler, a plan with a target and
  a stop) is its own reading of each session's stored option bars, which must stay its own. In that profile it read 912 session files
  for 712 trading sessions, so about 200 look like second reads of sessions it had let go (FRAMES_KEPT = 8); I did not confirm that.
  Not touched: plan/audit.py was being edited in the live tree while I worked.

## Live drift

As in STAGE_A.md. For this stage in particular: the live `strata/engine/market.py` changed at 07:23 (`cent_close` added, the official
close snapped to the cent instead of rounded). The third copy (07:30:07) holds it; my function was merged onto it; the 32 plans, the
direct chain comparison, the test file, the 12 mutations and the engine's tests were all run again on that copy (the counts above).
At 07:47, when the patch was written, the ten engine, plan and store files listed in STAGE_A.md were the 07:30 files, and the patch
applied to copies of the live files gave exactly the proven files.

## Apply and re-check

    cd <repo>/backend && patch -p1 --dry-run < <scratch>/perf2/stage_B.patch
    cd <repo>/backend && patch -p1 < <scratch>/perf2/stage_B.patch
    cd <repo>/backend && STRATA_DATA_DIR=<scratch>/sandbox/perf2 STRATA_NO_DOTENV=1 STRATA_OFFLINE=1 \
      STRATA_SECRET_STORE=file .venv/bin/python -m pytest -p no:cacheprovider -q tests/test_v13_perf2_identity.py tests/test_v13_perf_identity.py

The test compares the patched engine with its own plain loop (`STRATA_ENGINE_PLAIN_LOOP=1`) on a synthetic store, so it needs no
reference copy. For the 32 real plans against an unpatched copy (copies under perf2/, sandbox data only):
`perf2/diff2.py all <unpatched copy> -j 2`, `perf2/diff2.py all <patched copy> -j 2`, `BASE=<unpatched copy> perf2/diff2.py compare <patched copy>`.
