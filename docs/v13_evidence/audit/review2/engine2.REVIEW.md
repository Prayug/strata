# Second review, key engine2: calculation code changed after the first review (frozen copy code_c2, commit cb69adb)

Reviewer window 07:42-07:53 PST by `date`. Nothing edited in code_c2 or the repository. Real data only through
sandbox/review2-engine2 (read only). Scripts and their outputs are in this folder
(<scratch>/review2/engine2/). Every fixture called SYNTHETIC is hand-made.

## Findings (reproduced unless marked)

### E2-1 (high) Sizing by "the loss at the stop" no longer matches the level the stop fires at: slippage inflates the position
Where: backend/strata/engine/rules.py:646-650 (`_units`, `at_stop = abs(cash) * sl.value / 100`, cash AFTER slippage);
backend/strata/plan/audit.py:2356-2363 accepts it.
Since 7.2.3 the stop fires when the loss at RECORDED prices reaches value% of the RECORDED premium; the money lost at that moment is that
plus the slippage of the entry and of the exit fills. The sizing still uses value% of the premium after slippage. For a credit position
slippage makes the premium after slippage smaller, so the risk a unit is understated and MORE units are bought the higher the slippage.
Reproduction: size_at_stop.py (SYNTHETIC: spread sold 0.09/0.01, stop 100%, risk budget $600, stop met exactly at its level at 11:00):
```
slippage 0.0:  units 75  pnl -600.00  = -1.00 x the $600 risk budget
slippage 0.01: units 100 pnl -1200.00 = -2.00 x the $600 risk budget   (right: 50 units, loss at the stop $12 a unit)
slippage 0.03: units 300 pnl -5400.00 = -9.00 x the $600 risk budget
```
Until 7.2.2 stop and sizing were both on the slipped basis: the same script on the first review's commit (size_at_stop_old.out) gives, at
$0.01, 100 units stopped at 10:04 with pnl -600.00 = -1.00 x the budget. The audit's range for the unit risk is [min, max] of the stop on
prints and on fills (+ commissions): it passes the engine's 6 and would not even contain the true 12.
Fix: `at_stop` = the stop's level at recorded prices (value% of the recorded premium `sum(-q*mult*recorded_price)`, or the dollars) plus
the slippage of the entry fills (recorded cash - cash after slippage) plus the slippage the exit fills would be charged at the stop's
prices (per-share slippage x shares; for percent slippage, percent of the buy-back value at the stop) plus commissions if the product
rule counts them; the same formula in audit `_risk_per_unit`. Stored results: every backtest with size basis "stop_loss" and slippage > 0
changes (units, hence every dollar figure). Needs an affected.py entry and an ENGINE_VERSION step.

### E2-2 (medium) A late price exit is recorded with the minute at which a DIFFERENT rule was met
Where: backend/strata/engine/rules.py:279-281 (`_note_cross` keeps one first-met minute for "any price rule") and :286-311
(`_record_price_exit` uses it for whichever rule is chosen at the carry-out).
While a leg waits, the target is met on the legs' last known prices; when the leg trades the position is at its STOP. The record then says
"stop reached at 11:00 on the legs' last known prices, carried out 21 minutes later", `condition_ts` 11:00, `exit_requested_ts` 11:00,
exit_kind "delayed", `beyond_level_dollars` 10, and the trade is counted in `late_price_exits.stops` / `loss_beyond_stop_dollars`. The
stop was never met before 11:21: it was on time.
Reproduction: a2_cases.py S1 (engine path) and a2_plan_audit.py S1 (plan path, SYNTHETIC prints): the output above, and the audit then
withholds the whole result ("the record says the stop was met at 11:00, but at the legs' last known prices then the loss was -25.00 a
unit, short of 40.00"). Found again by the random differential (plan 24: cross at 09:38 with P&L +24, a $20 target; recorded as "stop
reached at 09:38"; plan24_debug.out). The audit recomputes the minute only for its sample on intraday prices, so on a long run the false
record can also pass. Not seen on two real SPY runs (real_f1.out: 421 trades, 14 late targets, both confirmed).
Fix: keep the first-met minute per rule (`price_cross[reason] = {ts, waited_for}`; drop a reason at the first minute it is not met) and
in `_record_price_exit` use only the entry of `chosen`. Stored results: only the late-exit fields, reason words, exit_kind and
late_price_exits of such trades; no fill, no P&L.

### E2-3 (medium) The audit's recomputation of a late exit's minute leaves the shares out
Where: backend/strata/plan/audit.py:1284-1299 (`gain` in `_price_exit_timing` sums `_opt_legs(t)` only; `_unit_gain_rec` at :1226 does
include the stock leg, and so does the engine's `_note_cross`).
For a plan with `shares` and a dollar or percent target/stop the audit judges the condition minute on the options alone.
Reproduction: withheld3.py / plan24_hand.py (SYNTHETIC, plan 24 of the differential: short call, 2 long puts, 100 shares, stop $30): the
audit failed the trade with "the stop was already met at 2024-11-26 09:37 on the legs' last known prices"; by hand at 09:37 the options are
-30.00 and the shares +46.00, the position +16.00: not met. So a right record can be failed (result withheld) and a wrong one passed.
Fix: add `units * shares-per-unit * (underlying close of the bar ending at that minute - the stock leg's recorded entry price)` to `gain`
(the audit already reads the underlying's minute bars), and the stock leg to the percent basis as `_trigger` does.

### E2-4 (medium) A stop met on the legs' last known prices that is never carried out leaves no trace
Where: backend/strata/engine/rules.py:313-330 and :462-470 (`price_cross` is written to the record only when a price rule is later
chosen with every leg fresh); backend/strata/plan/backtest.py `late_price_exits`.
Reproduction: a2_plan_audit.py S2 (SYNTHETIC): the stop is met on last known prices from 11:00 to the close, the long leg never trades
again; record: exit_reason "expiration", no price_exit, `late_price_exits {"price_exits": 0, "count": 0, "stops": 0,
"loss_beyond_stop_dollars": 0}`, status confirmed. Same when a time exit takes over (a2_cases.py S2: "time 15:00 >= 15:00", no word of
the stop). The figure that is meant to tell the user how far stops were missed reports zero for the worst case.
Fix: when a position closes by another rule or by settlement while `price_cross` is set for that session, write it to the record
(`price_exit_not_carried_out {reason, condition_ts, waited_for, level_pnl, pnl_at_close}`) and count these in `late_price_exits`
(`never_carried_out`, and their dollars beyond the level). Reporting only.

### E2-5 (medium, older: present at e526ec0 too, still there) A stop on the far leg after the near leg expired: engine says "settlement", audit says "on_time", result withheld
Where: backend/strata/engine/engine.py:2087-2089 (`exit_kind`: a leg settled at its own expiration days earlier makes the whole trade
"settlement") against the audit's exits check.
Reproduction: diff_fast_plain.out plans 96 and 140, withheld3.out (SYNTHETIC diagonals: a 0DTE leg with a next-session leg, stop,
hold_to_expiration): "trade 2 (stop_loss, settlement): recorded as settlement, but the stored bars make it on_time". withheld_old.out:
the same verdict on the first review's commit. 2 of 201 valid random plans.
Fix: in `exit_kind` ignore legs that ended (settled) before T on an earlier session when a rule decided the exit of the rest; or make
the audit's rule the same. Whichever is chosen, both must say the same.

### E2-6 (low) `waited_for` and the reason sentence name only the legs stale at the first minute
Where: rules.py:281, :308-310. a2_cases.py S3 (SYNTHETIC): the 95 put is stale at 11:00, trades at 11:10; from then the wait is for the
100 put until 11:30. Record: "carried out 30 minutes later: the 95 put had not traded", waited_for ["95 put"].
Fix: collect every leg that was stale at any minute of the wait, or word it "at 11:00 the 95 put had not traded".

### E2-7 (low) block_mean_interval: the 95% range misses about 7%, not 5%, for a 5-session outcome
Where: backend/strata/plan/stats.py:316-349. calib.py (SYNTHETIC driftless walk, 1,500 draws each, sampling error +-0.6):
span 5 / 1,500 sessions 6.8%; span 5 / 400 sessions 7.2%; span 21 5.3% (6.1% with a condition); the account in w3-FX-stats.md says
5.2-6.3%. Fix: blocks of 4 x span sessions for short spans, or say "about 93%" for spans under 10; small.

### E2-8 (low, by construction; measured) The ladder-hole rule: what it costs and what it cannot see
Cost on real 0DTE ladders (ladder_rate.py, sandbox, price = the session's official close as a proxy): refused as "in a gap":
SPY 0.00% at the money, 0.27% at 0.5% out, 0.41% at 1%, 0.96% at 2%, 0.62% at 3% of 1,456 session-sides; QQQ 0.14 / 0.14 / 0.41 / 0.55 /
0.69%; IWM 0.00 / 0.21 / 0.21 / 0.07 / 0.14%. ("Beyond the stored range" is the larger loss: 9-17% at 2% out, 44-47% at 3% out.) The IWM
and some QQQ refusals come from ladders whose median spacing is 0.5 (10 IWM session-sides): a target more than 0.25 from a strike in their
$1 part is refused (IWM 2024-03-15 put 201.4 between 201 and 202).
Blind spot (hole_shapes.out, SYNTHETIC): a ladder that is sparse everywhere has a large median and nothing is a hole: all-even strikes,
want 501: taken at 500; ten $1 strikes inside twenty-four $5 strikes with 499-503 missing, want 501: taken at 500. On the real 0DTE
ladders the median is 1.0 (0.5 or 0.78 on 16 session-sides), so this does not occur there; longer expirations were not measured.
Engine and audit: same median, same half-spacing test; tolerance 1e-9 (engine) against 1e-6 (audit) can only make the engine refuse
what the audit would accept, never the reverse. No disagreement constructed.

### E2-9 (medium, older: the same at e526ec0; the new `_beyond_band_when_all_filtered` copies the rule) "Never downloaded" is said of a strike that is stored and trades later that session
Where: backend/strata/engine/selection.py:376-414 (main path) and :507-511, :562-565 (new function): for a delta or premium leg the
"stored strike range" is the strikes that have PRINTED SO FAR that session (`ch.strike[idx_all]`), not the ladder in the index.
Reproduction: band_so_far.py (SYNTHETIC: a call at a premium of 0.10 asked for at 10:00; the 505 call, 0.10, is in the index with 4 bars,
status ok, first print 10:30): `skipped: "the strike the plan asks for lies outside the strikes stored for this session (never
downloaded: it is not known whether it traded)"`, coverage `entries_strike_not_stored: 1`. It was downloaded and it traded.
band_so_far_old.out: the same on the first review's commit. No look-ahead (only prints up to the minute are read); the words and the
count are wrong, the trade decision (no trade) is not.
Fix: take the range for these words from `listed[(expiration, is_call)]` when the index has it; when the outermost printed strike lies
inside the listed ladder, refuse as no_recent_trade ("the strikes beyond X had not traded yet this session").

## What I attacked and found sound
- Fast paths against STRATA_ENGINE_PLAIN_LOOP=1: diff_fast_plain.py, 500 random plans on a SYNTHETIC store with an early close
  (2024-11-29), a holiday, contracts that stop printing mid-session, a hole in the ladder on odd sessions, 1-4 legs of every strike
  kind, two expirations, several entries, budget sizes on accounts of $300-$20,000 with a daily loss limit, shares, all early_close
  modes, costs: 201 valid plans, 573 trades, every field of every record identical (299 plans refused by the plan check, the same
  both ways). Not covered: rolls, exit stages, leg rules, several strategies (the plan language has none; the configuration path was
  not randomised).
- market.cent_close against the audit's copy (cent_real.py): identical on all 31,509 stored official closes of SPY, QQQ, IWM, VIX and
  on 800,000 synthetic values (float32 cent prices and sub-cent prices). Closes that are not cent prices after the snap are the
  fractional prices of 1993-2001 only (first examples 43.9375, 51.0625, 45.71875).
- A2 on the cases asked: condition met, unmet, met again (S4: 11:10 recorded, right); the session's last minutes (S5: 15:50 / 15:59);
  no look-ahead in the condition minute (later prints do not move it).
- session_mean_interval (overlapping sums, lag span-1): rejects 4.2-6.5% at 5% (+-0.9). k_proportions under one true rate: 4.5-5.6%
  (+-0.3-0.4), returns no test when an expected count is under 5.
- Older tests changed tonight (13 files read line by line): each new expectation follows a documented change (headline words, the
  print-age range, "on time", settlement at the close of a leg's last session, the staleness fields, run-again storing a new record).
  test_v7_expansion's three readiness strings were replaced by the all-filtered words; the words they used to pin ("nearest printed",
  "nearest with one") are pinned in test_v13_fix6_engine_refusal_kind.py, and the limit refusal in test_v11_toolkit is still asserted
  for a new plan (line 316). No weakened test found.

## Not attacked (time)
Futures and account corrections (diff read only; no third calculation run), the benchmark from the previous close, the volatility-index
staleness rule, break-even costs, any-arm unknown rule, selection._beyond_band_when_all_filtered's own branch (every candidate filtered) was read, not run: it reads only prints
whose bar ended at or before the minute; E2-9 was reproduced through the main path), the audit's `_exit_new` with no tolerance on mutated records.
