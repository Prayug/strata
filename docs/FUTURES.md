# Strata Futures: asking questions of NQ, ES, RTY and YM

Strata answers futures questions with two kinds of plan: `futures_study` (what the price did along paths and sessions) and
`futures_backtest` (a rule tested as simulated trades with stops, targets, size and costs). You ask in words in the
Conversation page; Claude writes the plan, Strata calculates it twice (a fast calculation and an independent plain-loop
reference) and gives figures only when the two agree. The language is in `plan_guide` topic `futures`
(`backend/strata/futures/guide.py`); the design is `docs/FUTURES_DESIGN.md`.

## What data there is, and what it can and cannot answer
- Intraday bars of the current dated contracts from CNBC (research use, delay unknown): NQZ2026, ESZ2026, RTYZ2026, YMZ2026,
  MYMZ2026 at 1, 5, 10, 30 and 60 minutes. A plan uses a dated contract from the date it became the front month
  (2026-09-10), so **every intraday answer below rests on 67 trade dates, 2026-09-10 to 2026-12-11**: one contract, one quarter,
  one market regime. That is what happened then, not what usually happens.
- CNBC daily continuous series (NQ.c from 2005 and the others) and BTC spot (Coinbase 5-minute from 2026-09-02). Daily bars are
  refused by every futures plan, because a daily bar cannot place a moment, a window or a stop inside a trade date.
- Micros (MNQ, MES, M2K) have no bars of their own: they are priced from the mini's bars with the micro's multiplier, and the
  reading says so.
- Multi-year intraday history is not stored. Import your own files with `strata futures import` (see `importers.import_file`).
- Every result's `notes` say this (the series, the dates, "Short history" under 60 trade dates, "Only N trades" under 30).

## Sessions
Times are in their own zone; a trade date runs 18:00 New York the evening before to 17:00. `asia` 09:00-15:00 Tokyo (the evening
before in New York), `london` 08:00-13:00 London, `ny_morning` 09:30-12:00, `ny_afternoon` 12:00-16:00, `rth` 09:30-16:00,
`eth` 18:00-17:00, or your own window. Daylight saving is handled per zone. A window is used only on dates it is complete;
the others are counted in `left_out`.

## Demonstration on the stored bars (run 2026-12-11)
Run in an isolated copy of the data (sandbox `futures-f4`), through `strata.futures.tools.run`, which checks the plan, runs
it, and stores the result in the plan result store so that it appears in the library. All results are confirmed: the
two calculations agreed. Backtests use 1 tick of slippage and $2.25 a contract a side (Strata's assumption; set your own).
Every one of them is a simulation on recorded 5-minute (or 1-minute) bars of NQZ2026 or ESZ2026 from CNBC, 2026-09-10 to 2026-12-11.

1. **Random NQ entries at 06:30 Pacific, 20-point stop, 40-point target** (seed 1, closed at 16:00 New York; result `cfa217793b02`).
   "66 trades, net $-8,952 after $882 of costs, 22.7% winners, average $-136 a trade (with the 5 ambiguous bars taken the other
   way: net $-2,927)." 1 entry skipped (no bar); 18 bars that reached both levels were settled with 1-minute bars. Average holding
   time 5 minutes: at the 09:30 New York open a 20-point stop is narrow.
2. **1:1 against 1:2 in the London session** (one random entry every 60 minutes, stop 20, closed 09:30 New York).
   1:1 (`34d0ef853ed4`): "333 trades, net $-2,478 after $3,998 of costs, 49.8% winners, average $-7 a trade."
   1:2 (`66d3ee1795c0`): "315 trades, net $8,042 after $4,002 of costs, 36.2% winners, average $26 a trade."
   Costs are about half the 1:1 result's size. With random sides this is a control, not a strategy, and one quarter is short.
3. **Share of NQ entries reaching +50 before -25** (every 30 minutes in London, both sides, until 16:00; `706def326abb`).
   "Target first on 34.6% of 1338 entries (95% interval 32.6 to 36.0), against 33.3% for a driftless path, over 67 trade dates."
   Long 32.8%, short 36.4%; 4 entries had both levels in one bar (bounds 34.5% to 34.8%). The interval includes 33.3%.
4. **Asia high taken: how often it reverses** (to the Asia low before 50 more points, watched 15:00 Tokyo to 16:00 New York; `db2e6d807f69`).
   "Broken on 64.1% of 64 trade dates; of the breaks, reversal first 17.1% (95% interval 5.4 to 26.8) and continuation first 82.9%."
   That is 7 reversals in 41 breaks; 3 dates left out (Asia window incomplete).
5. **New York open against Asia open** (`d1990869e9eb`): mean rise from the window's open / mean fall, in points:
   Asia 122.1 / 152.6 (67 dates), London 112.3 / 114.8 (66), New York morning 179.5 / 200.7 (66), New York afternoon 112.0 / 161.0 (64).
   The New York morning has the largest favourable excursion from its open (interval for its mean rise 137.2 to 216.4).
6. **How long NQ takes to move 20, 50, 100 points** (1-minute bars, from each hour of regular hours, either way; `dbe017d6fffe`):
   20 points: reached on 100% of 456 entries, median 2 minutes; 50: 95.8%, median 12 minutes (19 censored at the session end);
   100: 76.3%, median 30 minutes among those reached (108 censored). The median of the reached understates the typical time when many are censored.
7. **Both sides of the opening range** (09:30, 30 minutes, until 16:00; `7f6ec0572604`):
   "Both sides of the opening range were passed on 29.7% of 64 trade dates (95% interval 21.9 to 37.5)." The high was passed first on 58.7%.
8. **NQ against ES at the same dollar risk** (09:30 New York, random side seed 1 (the same draws for both), stop 0.1%, target 0.2%,
   $1,000 risk a trade): NQ (`f64d3cf9f423`) 1 contract a trade, $593 mean risk: "66 trades, net $-12,797 after $882 of costs, 22.7% winners";
   ES (`b557c438a149`) 2 contracts a trade, $819 mean risk: "66 trades, net $-15,594 after $3,494 of costs, 24.2% winners".
   Whole contracts make the dollars risked differ (NQ's single contract uses about $593 of the $1,000); ES pays four times NQ's costs here.
9. **NQ and BTC** (5-minute bars, regular hours, from 2026-09-10; BTC spot from Coinbase; `581ad8d8420d`):
   "Correlation of bar-to-bar changes 0.525 (95% interval 0.451 to 0.623) over 5079 aligned bars; beta 0.322" (NQ moves 0.32% for
   1% of BTC). 69 BTC bars without an NQ bar were left out, never filled; lags of 1 to 3 bars show correlations near 0.

Refusals the tools gave, in words: a daily plan ("daily bars cannot place a moment, a window or a stop inside a trade date"),
09:30 on 60-minute bars ("not on the 60-minute bar grid"), a bar size not stored (it lists what is stored), a relationship whose
other instrument has no bars. An MNQ plan ran on NQ bars and said "priced from NQ bars".

## Limits, plainly
- Three months of one contract: none of these figures is evidence about other years. Intervals are block bootstraps over trade
  dates and say nothing about regimes that are not in the data.
- CNBC's bars are delayed by an unknown amount and may be revised; the source is fragile.
- Fills are bar-based: no order book, queue, partial fills or market impact. A bar holding both stop and target is counted as the
  stop, with the other order shown beside it, unless finer bars settle it.
- Not built: indicators (VWAP, moving averages), combined conditions, margin, options on futures.
