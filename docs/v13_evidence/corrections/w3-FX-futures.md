# w3 FX-futures: corrections to strata.futures from review key "review:futures" (F1..F12)

Engineer key FX-futures. Live repository, sandbox `<scratch>/sandbox/fx3-futures` (scout files loaded
with `providers.ingest_scout_files`). Scripts and outputs: `<scratch>/fx3fut/` (the reviewer's scripts
copied there, pointed at the live code and my sandbox). All bars in tests are SYNTHETIC and labelled so.
Files changed: backend/strata/futures/engine.py, engine_ref.py, studies.py, studies_ref.py, run.py, tools.py (account_path only),
docs/FUTURES.md, docs/FUTURES_DESIGN.md; new backend/tests/test_v13_fix3_futures_review.py (19 tests; run against the frozen code code_w1:
16 fail, the 3 controls pass there and here: same-day loss limit, a short date inside the data, baseline when all decided).
w2-INT-tools.md existed at 05:25 when I first needed run.py; tools.py had the INT engineer's edits, I changed only account_path.

Every half of a doubled calculation was corrected separately from the written rule (written into FUTURES_DESIGN.md first, one sentence
each), not copied: the engines agree on all synthetic and real plans run (engine_agree tests pass; 788 real trades below).

## Per finding

### F1 (high) daily loss limit with a carried trade - FIXED
- Reproduced on live code: `fx3fut/synth_dll.py` closed the carried trade `daily_loss_limit` at -534.50 (day 2 lost only $120).
- Root cause: both halves added a carried trade's whole running result since entry (engine `tot += close_series`, `+= pnl`; reference
  `running(p, c)`, `day_closed += pnl`).
- Change: rule 10 now says each trade counts its running result minus its running result at the close of the last bar before the
  trade date's first bar (0 if opened that date). engine.py subtracts `close_series[a-1-i0]`; engine_ref.py keeps `p.day_base`, set at
  each trade date's first bar from `running(p, previous close)`, used in the open total and in `day_closed`.
- Tests: carried profit hides a 600 loss (now cut at 14:40Z, -14.50), the reviewer's carried loss (now end_of_data -214.50), same-day
  control (-214.50, -194.50 unchanged).
- Reviewer repro after: synth_dll.py -> end_of_data, -214.50. Real (`fx3fut/dll_real.py`, ES limit $1,000): on 2026-10-07 the two carried
  trades are now cut when that date's loss reached $1,029.50 (514.75 each), not $3,754.50. Third calculation extended to this rule
  (`fx3fut/dll_third.py`, raw Parquet, no strata.futures import): 50 of 50 trades equal, 42 cut by the limit in both, net -12,025.00 both.
- Stored results that change: every backtest with `account.daily_loss_limit` and `exits.overnight: true` (same-day plans unchanged).

### F2 (high) level_break break bar - FIXED (finer-bar settlement not done)
- Reproduced: reviewer's synthetic gave `reversal, 5 min`; real NQ 5m: reversal 27 / continuation 11 / both 3.
- Root cause: both halves raced from the break bar itself, whose low (high) can precede the break.
- Change (design section 6): a break bar that opened beyond the level races as before; otherwise if its other extreme reaches the
  reversal level -> new outcome `undecided_in_break_bar`; else if it reaches the continuation level -> continuation in that bar; else the
  race starts at the next bar. New figure `undecided_in_break_bar`; the `_low`/`_high` bounds count it as either outcome; point
  percents stay of the decided (continuation + reversal). run.py headline gives the decided count and, when breaks could not be ordered, the range.
- Test: 4 dates (undecided / continuation in bar / reversal next bar / gap then reversal), bounds 25-50% and 50-75% by hand.
- Reviewer repro after: synthetic -> `undecided_in_break_bar` (the reviewer's own suggested rule gives this; "continuation" needs finer
  bars). Real 5m: continuation 11, reversal 5, undecided 25 of 41: "reversal first 31.2% ... of the 16 decided; 25 of 41 breaks could not
  be ordered ... between 12.2% and 73.2%". 1m: 15 / 10 / 1 both / 15 undecided, 24.4% to 63.4%. The reviewer's raw 1m count (18 of 39
  decided reversal, 46%) lies inside both ranges. The old 71.1% headline is gone.
- Stored results that change: every level_break result whose break bars opened inside the level and reached the reversal level (most with
  `reversal_to` distance or midpoint). The docs demo (opposite_extreme, 50 points) is unchanged: no break bar reached the Asia low.

### F3 (high) first_passage driftless baseline and headline denominator - FIXED (horizon-correct baseline not computed)
- Reproduced: "Target first on 16.1% of 669 entries ... against 33.3% for a driftless path" with 495 neither.
- Root cause: stop/(stop+target) holds only when every path is decided; headline named all entries as the denominator.
- Change: baseline (both studies halves, and level_break's driftless_continuation_percent) is given only when at most 2% of paths
  reached neither level, else null with the reason in `words` (rule in design section 6). The figure `break_even_percent` stays (it is the
  break-even target share). Headline: "Target first on X% of the D entries decided by one level first (N entries, K reached neither[, B both])",
  then the baseline or "no driftless baseline: ... and Y% were not".
- Tests: baseline withheld with 1 of 4 neither, given when all decided, headline text with the reviewer's counts.
- Reviewer repro after: "Target first on 16.1% of the 174 entries decided by one level first (95% interval 7.5 to 22.5) (667 entries,
  493 reached neither); no driftless baseline: ... 73.9% were not" (667: 2 paths of the unfinished last date now path_incomplete, F4).
- Stored results that change: headline and baseline of every first_passage / level_break result with more than 2% undecided; figures unchanged.

### F4 (medium) trades and study paths cut by the end of the stored bars - FIXED in engine and studies; store.load_plan not changed
- Reproduced: plan C last trade 2026-12-11 12:00Z closed 12:05Z `flat_at` +226.50.
- Root cause: time exits are chosen by bar position only; at the data's last bar `end_of_data` lost the tie to the plan's exits.
- Change (rule 9): a time exit (max_minutes, flat_at, session_end) on the frame's last bar whose moment is more than one bar after that
  bar's end is `end_of_data` (engine.time_exit keeps each candidate's moment; engine_ref checks at i == n-1 with its own clock). Studies
  (design section 6): an entry path holding the frame's last bar whose horizon end (at most 17:00 New York) is more than a bar after it
  is left out `path_incomplete`. Early closes inside the data are unchanged (the market closed).
- Tests: flat 15:00 / max 120 / session end on a date whose bars stop at 09:50 -> end_of_data; the same short date followed by another
  date keeps flat_at; a first_passage path on the stopped last date -> left_out {"path_incomplete": 1}.
- After: plan C last trade `end_of_data` with the end_of_data note. Studies third calculation extended (`fx3fut/study_third.py`): first
  passage 1,320 of 1,320 rows equal, 9 left out path_incomplete in both; opening range 64 of 64 equal.
- Stored results that change: the last trade(s) of backtests that trade the last stored date (reason only, pnl unchanged); study results
  with entries on the last stored date (entries drop). Docs demo item 3: 1338 -> 1320 entries, 66 dates.

### F5 (medium) mfe counted prices after the stop - FIXED for `mfe`; marks unchanged
- Reproduced via reviewer's mfe_check (22 of 51 stopped trades above the 1m bound, $6,070.50 excess) on old outputs.
- Change (rule 12): `mfe` = max(0, highs of bars before the exit bar, the exit bar's high when the last exit was at that bar's close
  (time exits, loss limit), final pnl); new `mfe_upper` = the old figure. Both engines; `mfe_upper` added to the compared money fields.
- Test: stop in a bar that also traded 130: mfe 12.75, mfe_upper 590.50 by hand.
- After: `fx3fut/mfe_check.py`: 0 of 51 above the 1-minute bound, excess $0.
- Stored results that change: `mfe` of trades exited by a stop or target inside a bar; pnl unchanged.

### F6 (medium) time_profile grouped by New York clock - FIXED
- Change (both halves): grouped by the bucket's position in the window; bucket `start` = its clock in the window's zone ("09:00
  Asia/Tokyo"), `start_new_york` = the New York clocks it had; rows get `start_window_zone`; ties ranked by bucket.
- Test: London window either side of the 2026-10-25/11-01 gap: 2 buckets "04:00 / 05:00", not 4.
- After (`fx3fut/profile_check.py`): Asia 6 buckets for 6 hours, London 5 for 5, nothing mixed.
- Stored results that change: every time_profile whose window is not New York time and whose period crosses a clock change (labels everywhere).

### F7 (medium) no short-history note or interval on backtests - FIXED
- Change (run.py): SHORT_HISTORY_DATES 250 ("under about a year"); backtests get `intervals.net_pnl` and `.average_trade` (moving-block
  bootstrap over trade dates, blocks 5, 1,000 draws, seed 0, from the equity rows; none under 10 dates), the net interval in the headline,
  a note when it includes zero, and a note for random-direction plans.
- Tests: headline/short-history note; bootstrap straddles zero for +100/-100 dates and is absent under 10 dates.
- After: profile_check: short-history note present at 67 dates. Plan C: "net $6,015 (95% interval $-1,766 to $11,610)".
- Stored results that change: notes and headline of every futures result under 250 dates; backtest records gain `intervals`.

### F8 (low) risk per contract counted slippage twice - FIXED
- Change (rule 5, both halves): risk = stop x multiplier + slippage_ticks x tick value + 2 x commission.
- Test: risk 209.50 = loss at the stop, r = -1.0; $419 -> 2 contracts.
- After: synth_dll.py: risk 209.5, r -1.0, 2 contracts. Real plan C (MNQ, risk $300) now takes more contracts on some trades: net
  5,848.00 -> 6,015.20; the third calculation (rule updated there) agrees 201 of 201.
- Stored results that change: every risk-sized backtest (contracts can rise by one), `risk` and `r` of every trade with a stop.

### F9 (low) gross - costs != net - FIXED in words
- Change: headline "after $C of commission and $S of slippage (inside the fill prices)"; new figure `gross_pnl_before_slippage`
  (= net + total_costs). `gross_pnl` kept, documented as after slippage.
- Stored results that change: backtest headlines; new figure.

### F10 (low) one contract with two half targets - NOTE added (no refusal)
- run.py note "N trades had too few contracts for the K targets ...". Test with the reviewer's case.

### F11 (low) sessions headline - FIXED
- "on average the high was 179.5 points above the open and the low 200.7 below; mean change -11.8 points".

### F12 (low, suspected) optimistic account path paired by id - REPRODUCED and FIXED
- Built a failing case: conservative stop trips a $200 limit and skips the 09:35 entry; optimistic takes it. Old account_path(optimistic)
  returned 1 trade. run.py now stores optimistic trades that differ in entry/exit/size/pnl plus `_optimistic_ids` (the optimistic run's
  order); tools.account_path rebuilds the optimistic list from them (old records fall back to the old pairing).
- Stored results that change: optimistic account paths of backtests with a loss limit or risk_percent where the runs diverge.

## Third calculation (reviewer's, extended)
`fx3fut/third.py` (risk rule updated to F8): A 66/66, B 456/456, C 201/201, D 65/65 trades equal; nets -8,952.00, -42,474.00,
6,015.20, -14,255.00. New `fx3fut/dll_third.py` covers the corrected loss limit (above). `fx3fut/study_third.py` extended to path_incomplete.

## Docs demonstration re-run (`fx3fut/demo.py`, output `fx3fut/demo_out_fixed.json`)
Figures that changed and were updated in docs/FUTURES.md: every backtest headline (interval, commission and slippage named apart),
item 3 (1320 entries, 66 dates, interval 32.6 to 35.9, long 32.5%, short 36.4%->36.7%), item 4 wording, item 5 (high/low wording and mean
changes -26.7, -5.6, -11.8, -32.4), item 8 mean risk $593 -> $588 and $819 -> $794; the Short-history threshold; a corrections section.
Unchanged: nets and trade counts of items 1, 2, 8; items 6, 7, 9.

## Tests run
- test_v13_fix3_futures_review.py: 19 passed. All test_v13_futures_*.py + mine: 140 passed, 11 failed:
  9 pin the old conventions (F2, F3, F4, F8) -> exact patches P1-P8 below, verified: patched copies of the two files, 64 passed on the live code;
  2 in test_v13_futures_data_store.py (offline / CNBC parsing) fail because providers.py was changed by another engineer (`CnbcFutures`
  has no `http`); they pass on the frozen code; not mine.
- test_v13_int_tools.py, test_v13_fix3_account_overnight.py, test_v13_account_tools.py: 27 passed.

## NOT done
- F2: undecided break bars are not settled with stored finer bars (studies take no finer frame); they are carried in the bounds.
- F3: no horizon-correct driftless baseline (reflection series or sign-flipped resample); it is withheld above 2% undecided instead.
- F4: store.load_plan does not drop or mark an unfinished last trade date (store.py not mine); the quality report still calls it "short".
  `horizon.minutes` longer than the trade date is still cut at the trade date's end without a note.
- F5: the exit bar's mark `high` (used by the account simulator) is still an upper bound for contracts that left at a stop/target in that
  bar (conservative for a trailing drawdown); only the trade-level `mfe` is corrected.
- F7: no "one contract" wording beyond the short-history note; the average-trade interval is computed but not in the headline.
- F10: a note, not a refusal.
- Reviewer's smaller remarks (front_to on 12-10/12-11, Thanksgiving trade date, target fill at a better open) untouched.

## PATCHES FOR OTHERS
### P1. backend/tests/test_v13_futures_engine_cases.py
Reason: F8: risk per contract counts the stop fill's slippage once
OLD:
```
@pytest.mark.parametrize("spec,risk,expected", [(NQ, 1000, 4), (MNQ, 1000, 45), (NQ, 214.5, 1)])
def test_dollar_risk_sizing_mini_and_micro(spec, risk, expected):
    # one contract at a 10-point stop: NQ 10*20 + 2*5 + 2*2.25 = 214.50; MNQ 10*2 + 2*0.5 + 2*0.60 = 22.20
```
NEW:
```
@pytest.mark.parametrize("spec,risk,expected", [(NQ, 1000, 4), (MNQ, 1000, 46), (NQ, 209.5, 1)])
def test_dollar_risk_sizing_mini_and_micro(spec, risk, expected):
    # one contract at a 10-point stop (rule 5 corrected, review F8: one stop fill's slippage): NQ 10*20 + 5 + 2*2.25 = 209.50;
    # MNQ 10*2 + 0.5 + 2*0.60 = 21.70 -> floor(1000 / 21.70) = 46
```

### P2. backend/tests/test_v13_futures_engine_cases.py
Reason: F8
OLD:
```
    per = 10 * spec.multiplier + 2 * spec.tick_value + 2 * spec.commission_per_side
```
NEW:
```
    per = 10 * spec.multiplier + spec.tick_value + 2 * spec.commission_per_side
```

### P3. backend/tests/test_v13_futures_engine_cases.py
Reason: F4: a session end hours after the last stored bar is end_of_data; session_end is tested on a date that is not the data's last
OLD:
```
    t = only_trade(confirmed(f, plan()))
    assert t["exit_reason"] == "session_end" and t["exit_price"] == 101.75
```
NEW:
```
    assert only_trade(confirmed(f, plan()))["exit_reason"] == "end_of_data"  # the bars stop at 09:45, long before 17:00 (review F4)
    f2 = bars([(100, 101, 99, 100), (100, 101, 99, 101), (101, 102, 100, 102)], day2=[(102, 102, 102, 102)])
    t = only_trade(confirmed(f2, plan(weekdays=["tue"])))
    assert t["exit_reason"] == "session_end" and t["exit_price"] == 101.75
```

### P4. backend/tests/test_v13_futures_engine_cases.py
Reason: F8
OLD:
```
    assert fg["average_r"] == pytest.approx((395.5 / 214.5 - 209.5 / 214.5) / 2)
```
NEW:
```
    assert fg["average_r"] == pytest.approx((395.5 / 209.5 - 209.5 / 209.5) / 2)  # risk 209.50 a contract (rule 5, review F8)
```

### P5. backend/tests/test_v13_futures_engine_cases.py
Reason: F4: the session_end it expects needs a date that is not the end of the data
OLD:
```
    f = bars([(100, 106, 99, 105), (105, 106, 104, 105), (105, 106, 104, 105)])
    t = only_trade(confirmed(f, plan(exits={"stop": 10}, adds=[{"after": 5, "when": "favourable", "contracts": 1}])))
```
NEW:
```
    f = bars([(100, 106, 99, 105), (105, 106, 104, 105), (105, 106, 104, 105)], day2=[(105, 105, 105, 105)])  # not the data's last date (F4)
    t = only_trade(confirmed(f, plan(exits={"stop": 10}, adds=[{"after": 5, "when": "favourable", "contracts": 1}], weekdays=["tue"])))
```

### P6. backend/tests/test_v13_futures_studies_families.py
Reason: F3: the driftless baseline is withheld when more than 2% of the entries reach neither level
OLD:
```
    assert r["baseline"]["break_even_percent"] == pytest.approx(100 * 5 / 15)
    assert [x["outcome"] for x in r["rows"]] == ["target", "stop", "both_in_one_bar", "neither"]
```
NEW:
```
    assert f["break_even_percent"] == pytest.approx(100 * 5 / 15)
    assert r["baseline"]["break_even_percent"] is None  # 1 of 4 reached neither (25% > 2%): no driftless baseline (review F3)
    assert [x["outcome"] for x in r["rows"]] == ["target", "stop", "both_in_one_bar", "neither"]
```

### P7. backend/tests/test_v13_futures_studies_families.py
Reason: F2: a break bar that opens below the level cannot decide with its low (undecided_in_break_bar); one that opens beyond it keeps both_in_one_bar
OLD:
```
    day4 = _asia_then_watch(9, asia, [(100, 165, 85, 100), 100, 100, 100])                          # broken and both levels in one bar
```
NEW:
```
    day4 = _asia_then_watch(9, asia, [(111, 165, 85, 100), 100, 100, 100])                          # opens beyond 110 (the break at its open), then both levels in one bar
```

### P8. backend/tests/test_v13_futures_studies_families.py
Reason: F4: without a horizon the path runs to the session's close and the two stored bars stop long before it (path_incomplete)
OLD:
```
    p = lambda direction: plan({"type": "time_to_move", "entries": {"type": "at_time", "at": "09:30"}, "moves": [20], "direction": direction})
```
NEW:
```
    p = lambda direction: plan({"type": "time_to_move", "entries": {"type": "at_time", "at": "09:30"}, "moves": [20], "direction": direction,
                                "horizon": {"minutes": 10}})  # the two bars are the whole horizon (without one the path is incomplete, review F4)
```

### P9. backend/strata/futures/types.py
Reason: F4: studies now leave out paths the stored bars do not finish as `path_incomplete` (nothing enforces LEFT_OUT today; this keeps the list true).
OLD:
```
LEFT_OUT = ("no_bars", "window_missing", "window_incomplete", "windows_overlap", "holiday", "spans_roll", "not_enough_history", "not_aligned", "no_bar",
            "distance_unavailable")
```
NEW:
```
LEFT_OUT = ("no_bars", "window_missing", "window_incomplete", "windows_overlap", "holiday", "spans_roll", "not_enough_history", "not_aligned", "no_bar",
            "distance_unavailable", "path_incomplete")
```

### P10. frontend/src/pages/v13/futures/StudyPage.tsx
Reason: F3: a withheld driftless baseline (value null, words 'not given: ...') is not 'no baseline applies'; show why it is withheld.
OLD:
```
        : "No baseline applies to this measure. Each interval comes from resampling whole blocks of trade dates."}>
```
NEW:
```
        : r.baseline?.words ? `No baseline is given: ${r.baseline.words.replace(/^not given: /, "")}. Each interval comes from resampling whole blocks of trade dates.`
        : "No baseline applies to this measure. Each interval comes from resampling whole blocks of trade dates."}>
```
