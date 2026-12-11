# Adversarial review: strata.futures (frozen copy code_w1, commit e526ec0)

Reviewer key: futures. Everything below ran against the frozen copy, in sandbox `sandbox/review-futures` (scout files loaded with
`providers.ingest_scout_files`, 47 datasets). Scripts and their outputs are in this folder. Bars labelled SYNTHETIC are invented.
Paths are relative to the repository unless absolute.

## Summary

The core arithmetic of the engine is right under its own conventions: my own third calculation from the raw Parquet files (no
`strata.futures` import) reproduces four real backtests trade for trade (A 66, B 456, C 201, D 65 = 788 trades;
entry price, exit price, exit time, contracts and dollars all equal), and two studies row for row. No look-ahead was found.
What is wrong is at the edges, and both halves share each error, so every agreement check passes:
the daily loss limit, the level-break study, the first-passage baseline and headline, trades cut by the end of the data,
MFE in the exit bar, the time profile across a clock change, and what a 67-date result says about itself.

## Findings (most serious first)

### F1 (high, reproduced) The daily loss limit counts a carried trade's whole result since its ENTRY, not the trade date's loss
- Where: `backend/strata/futures/engine.py:552-561` (`tot[...] += cs` uses `close_series` from the entry; `tot[...] += r["pnl"]` the whole
  result), the same reading in `engine_ref.py`. Design rule 10 says "the trade date's realised result plus the open result".
- SYNTHETIC (`synth_dll.py`): long 1 NQ at 100.25 on day 1, day 1 ends at 80 (open result -407.25, limit 500 not reached). Day 2 the
  price goes 80 -> 74: that date's loss is 6 points = $120. The engine closes the trade "daily_loss_limit" at -534.50. Right: no
  limit event on day 2 (the trade then ran to 90).
- REAL (`dll_real.py`, ES 5m, long at 12:00, overnight, limit $1,000): on trade date 2026-10-07 trades 14 and 15 started the date at
  +3,285.25 and -589.75 and were cut at +1,408.00 and -2,467.00: the two lost $3,754.50 during that date before a "$1,000 daily loss
  limit" acted, because the earlier days' open profit hid it. So the limit trips too late after carried gains and too early after
  carried losses.
- Same-day case is right (`synth_dll_sameday.py`: hand-computed -214.50 and -194.50, skips as expected).
- Fix: for a trade carried into trade date d take `base = close_series[a - 1 - t.i0]` (its running result at the last bar before
  the date's first bar) and add `cs - base`; for a carried trade that exits inside the date add `pnl - base` after its exit bar.
  Same change in `engine_ref.py`. Add a regression test with a carried trade.
- Stored results changed: every backtest with `account.daily_loss_limit` and `exits.overnight: true`. Same-day plans unchanged.

### F2 (high, reproduced) level_break lets the break bar's own low, which can come before the break, decide "reversal first"
- Where: `backend/strata/futures/studies.py:540,543` (`C.race(b, w1, cont, rev)` starts at the break bar b itself), same in
  `studies_ref.py:597,599`; design section 6 fixes "from that bar".
- SYNTHETIC (`studies_check.py`): level 100.00; the next bar runs 90 -> 100.25 straight through the level, the bar after goes to 110
  and price never returns to 95. Study: `outcome: reversal, minutes 5`. Right: continuation.
- REAL (NQ, Asia high, watch 15:00 Tokyo to 16:00 New York, continuation 20, reversal 20 back through the level):
  5-minute bars: reversal 27, continuation 11, both 3 -> headline "reversal first 71.1%"; 22 of the 27 reversals were "decided" in
  the break bar itself. Same question on 1-minute bars through the same study: 25 / 15 / 1 (62.5%); 8 of 41 dates change outcome.
  My own count from raw 1-minute bars with the break bar's low not allowed to decide (`lb_truth.py`): reversal 18, continuation 21,
  both 2. So the honest answer is between 46% and 62%, and the 5-minute headline of 71% is an artefact of the bar size.
- Fix: in the break bar only what is known can be decided: if the bar opens beyond the level (a gap) race from it as now; else
  if its high reaches the continuation level and its low does not reach the reversal level -> continuation; if its low reaches
  the reversal level -> a new outcome `undecided_in_break_bar` carried in the `_low`/`_high` bounds (or settled with stored finer
  bars); the reversal race starts at b + 1. Say in the notes how many breaks were undecided.
- Stored results changed: every level_break result (most with `reversal_to` "distance" or "midpoint"; "opposite_extreme" less).

### F3 (high, reproduced) first_passage: the "driftless" baseline is wrong with a horizon, and the headline names the wrong denominator
- Where: `backend/strata/futures/studies.py:325,339-341` (`break_even_percent = stop/(stop+target)`), `backend/strata/futures/run.py:167-168`
  ("Target first on X% of N entries": X is target/(target+stop), N is every entry).
- REAL (`studies_check.py`, NQ 5m, London every 30 minutes, long, target 150, stop 75, horizon 60 minutes): headline
  "Target first on 16.1% of 669 entries (95% interval 7.5 to 22.5), against 33.3% for a driftless path". Figures: target 28, stop 146,
  neither 495. 28 of 669 is 4.2%; 16.1% is of the 174 decided.
- The 33.3% holds only when every path is decided. SYNTHETIC driftless walk, same levels, 60 steps (`study_third.py`): with 72% to 79%
  undecided, 6.0% to 9.4% of the decided paths reach the target first. So the real 16.1% is ABOVE a driftless path with that
  horizon, and the headline says the opposite.
- Fix: headline "Target first on X% of the D entries that reached either level (N entries, K reached neither)". Baseline: give
  stop/(stop+target) only when `neither_percent` is small (under about 2%); otherwise compute it for the horizon (the reflection
  series for a driftless Brownian path with the sample's own bar volatility, or a sign-flipped resample of the same bars) or give
  none and say why. The same for level_break's `driftless_continuation_percent`.
- Stored results changed: headline and baseline of every first_passage result with a horizon; figures unchanged.

### F4 (medium, reproduced) A trade cut by the end of the stored bars is labelled flat_at / max_minutes / session_end, and the unfinished last session is used as a normal date
- Where: `backend/strata/futures/engine.py:346-351` (flat bar = last bar ending at or before the moment, even when the data simply stops),
  `:353-371` (`_TIME_EXITS` order puts `end_of_data` last, so it is named only when nothing else is a candidate).
- REAL (plan C, `run_plans.py`): the last stored trade date 2026-12-11 has 157 of 276 bars (data fetched at 12:03 UTC). The trade
  entered 12:00Z is closed 12:05Z with reason `flat_at` (the flat time is 09:30 New York = 14:30Z), +$226.50, no `end_of_data`
  note. The session table calls that date "short" like an early close.
- Studies: 29 first-passage paths end before their horizon because bars stop (two early closes and the last date); they are
  counted as ordinary outcomes (`study_third.py`). `horizon.minutes` is also cut at the trade date's end without a word (an
  excursion asked over 3,000 minutes returned a 15-minute path on SYNTHETIC bars, `rolls_sessions.py`).
- Fix: at load (`store.load_plan`) drop, or mark, a last trade date whose last bar ends before 17:00 New York and that is the
  frame's end; in `time_exit`, when the chosen bar is the frame's last bar and its end is more than one bar before the moment,
  name it `end_of_data` (put it before the others for that case) and keep the note. In studies leave such paths out as
  `path_incomplete` or count them apart.
- Stored results changed: the last one to three trades of any plan that trades the last stored date.

### F5 (medium, reproduced) `mfe` (and the exit bar's mark `high`) counts favourable prices reached after the stop
- Where: `backend/strata/futures/engine.py:282-295`, `:594`. `T.Trade.mfe` says "the most favourable running result while open".
- REAL (`mfe_check.py`, plan A, 51 stopped trades): on 22 the reported MFE is above what the raw 1-minute bars allow up to and
  including the minute of the stop. Trade 1: reported $480.50, at most $92.75. Trade 12: $650.50 against $52.75. Sum of the
  excess: $6,070.50.
- Consequence: an account rule that follows unrealised peaks (trailing drawdown) sees peaks that did not happen while the trade
  was open, and any "how far did losers go my way first" statistic is too high.
- Fix: with stored finer bars compute the exit bar's `high` from the finer bars up to the fill; without them give two numbers:
  `mfe` from the bars before the exit bar and the fill itself, and `mfe_upper` as now. Say which one a rule used.
- Stored results changed: `mfe`, marks of the exit bar; not pnl.

### F6 (medium, reproduced) time_profile groups by New York clock while the window is in another zone
- Where: `backend/strata/futures/studies.py:652` (`start` = New York clock) and `:658-660` (grouped by `start`).
- REAL (`profile_check.py`, NQ 5m, 60-minute buckets): the 6-hour Asia window gives 7 buckets; "20:00" mixes hour 0 of the session
  (before 2026-11-01) with hour 1 (after), and so on for four more; "19:00" has 30 dates and "01:00" 37. London: 6 buckets for 5 hours.
  Mean range and the next-bucket correlation are then averages over two different hours.
- Fix: group by the bucket's index in the window and label it with the window's own zone ("09:00 Tokyo"), New York clock as a range.
- Stored results changed: every time_profile whose window is not in New York time and whose period crosses a clock change.

### F7 (medium, reproduced) A 67-date result carries no short-history note and no interval
- Where: `backend/strata/futures/run.py:15,204` (`SHORT_HISTORY_DATES = 60`), `:215` ("Only N trades" under 30), no interval for backtests.
- REAL (`profile_check.py`, `boot.py`): all four backtests on 67 trade dates (one of them unfinished, two early closes) have no
  "Short history" note; with period from 2026-10-01 (52 dates) the note appears. Plan C's headline is "201 trades, net $5,848";
  a moving-block bootstrap over its trade dates (blocks of 5, 2,000 draws) gives -2,349 to 11,641. Plan D: -14,255, interval
  -36,838 to 11,362. Neither headline nor notes say the sign is not established.
- Fix: say the number of trade dates and "one quarter, one contract" on every result under about 250 dates; give backtests the same
  moving-block interval studies have (net and average trade) and put it in the headline; a random-direction plan should say that
  another seed gives another result.
- Stored results changed: notes and headline only.

### F8 (low, reproduced) Risk per contract counts one tick of slippage twice
- Where: `backend/strata/futures/engine.py:475,512` (and design rule 5): `stop*mult + 2*slip*tick value + 2*comm`, while the stop is placed
  from the already slipped entry, so a full stop loses `stop*mult + 1 tick + 2*comm`.
- SYNTHETIC (`synth_dll.py`): `risk` 214.50, realised loss at the stop 209.50, `r` -0.977; with `risk_dollars: 419` two contracts
  fit (2 x 209.50) and the engine takes 1. REAL plan A trade 1: risk 414.50, loss 409.50.
- Fix: one tick, or place the stop from the bar's open. Conservative as it stands; `average_r` is slightly too small in size.

### F9 (low, reproduced) gross_pnl is after slippage and total_costs includes slippage: gross - costs is not net
- Where: `backend/strata/futures/engine.py:694`, `backend/strata/futures/run.py:153`. Plan A: gross -8,655, costs 882, net -8,952
  (= gross - commission 297). A reader subtracting gets -9,537.
- Fix: report gross before slippage, or name it "gross after slippage" and say "after $297 commission and $585 slippage (inside the prices)".

### F10 (low, reproduced) One contract with two 50% targets leaves entirely at the first target
- Where: `backend/strata/futures/engine.py:173-174`. SYNTHETIC: fills `[entry, ('target', 110.25, 1)]`, second target never used; the
  reading still says two targets. Fix: a note (or a refusal) when a fraction of the entry size is under one contract.

### F11 (low, reproduced) Sessions headline: "mean rise from the open 179.5 points" is the mean highest excursion, the mean change is -11.8
- Where: `backend/strata/futures/run.py:189`. Fix the words: "on average the high was 179.5 points above the open and the low 200.7 below;
  mean change -11.8".

### F12 (low, suspected, not reproduced) `tools.account_path(..., "optimistic")` pairs trades by id
- Where: `backend/strata/futures/tools.py:204-210`, `run.py:134`. With a daily loss limit or `risk_percent` the optimistic run can
  have a different list of trades, so ids need not match. Not built into a failing case for lack of time.

### Smaller remarks (not counted as defects)
- The frame keeps NQZ2026 on 2026-12-10 and 12-11 although `front_to` is 2026-12-09 by the same rule that sets `front_from`.
- Thanksgiving (2026-11-26, bars to 13:00 New York) is its own trade date; CME dates that session to the next trade date.
- Within a continuous session a target is filled at a bar's open when the open is beyond it: a limit order would fill at its price.

## Attacked and found sound
- Third calculation (`third.py`, raw Parquet, own trade dates and clock arithmetic): A NQ 5m 06:30 Pacific random 20/40 with
  1-minute resolution of ambiguous bars: 66 of 66 trades equal, net -8,952.00 both. B NQ 1m every 60 min RTH, 2 contracts, stop 15,
  target 60, trail 20 after 10, 45 minutes: 456 of 456, -42,474.00. C MNQ priced from NQ bars, risk $300, percent stop and target,
  break-even +2 ticks, flat 09:30, London window across both clock changes: 201 of 201, 5,848.00. D ES overnight from the 18:00
  open incl. Sunday opens and weekends, 4,000 minutes: 65 of 65, -14,255.00.
- Studies from raw bars (`study_third.py`): opening range 64 of 64 rows equal (29.6875%), first passage 1,338 of 1,338 rows equal.
- Look-ahead (`perturb.py`): bars after a mid-sample cut changed by x1.03 + 7.25; trades closed before the cut, entries, stops and
  skips before the cut identical for on_break (ATR stop, target, trail), on_move fade (daily ATR stop, break-even, adverse add,
  daily loss limit) and risk-percent sizing; rows before the cut identical for session_conditional (sigma), level_break (ATR),
  time_to_move, time_profile.
- Entries fill at the next bar's open, moving stops act from the next bar, a gap through a stop fills at the open less a tick.
- Rolls (SYNTHETIC, `rolls_sessions.py`): a +50 roll gap is not in any result: flat 25.50, reopen 25.50 then 145.50 on the new contract.
- Sessions on the real frame: trade date starts 18:00 New York (22:00Z, 23:00Z after 2026-11-01); London window 07:00Z then 08:00Z
  from 2026-10-26; no bars in the 17:00 to 18:00 break; 62 of 67 dates have 276 bars.
- Micro multiplier, tick value and commission (C), tick rounding, zero trades, one losing trade, same-day daily loss limit by hand.

## Not attacked
`providers.py` and `importers.py` parsing, `quality.py`, the volume roll rule, located rolls on a provider-rolled series (no real
intraday data has a roll), `relationship`, `session_conditional` figures, the result store.
