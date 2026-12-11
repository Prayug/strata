# w5-ENG-exits: targets and stops on recorded prices (A1), late price exits reported (A2), engine 7.2.3

Engineer w5-ENG-exits, 2026-12-11 06:39-07:10 PST (by `date`). Git read-only. Real data folder and port 8765 untouched; no server
started. Sandbox (mine): <scratch>/sandbox/exits (`mk_sandbox.sh exits --with-library`).
sandbox/users only READ (plans read from its records; its market store never opened). "Old code" = the frozen copy
<scratch>/exits/before (rsync taken after step 0). Scripts and outputs:
<scratch>/exits/ (diff_exits.py, user_case.py, check_affected*.py, out/). Full diff of my source
changes: <scratch>/exits/out/w5_exits.diff.

Files changed (all in my brief): backend/strata/engine/{portfolio,engine,rules,expr,hires}.py, backend/strata/plan/{backtest,audit,affected}.py,
backend/strata/config.py, docs/PLAN_BACKTEST.md, tests/test_v13_fix3_engine_ladder_hole.py and tests/test_v11_backtest.py (step 0 patches),
tests/test_v13_fix4_engine_ladder_words.py (version pin). New: tests/test_v13_fix5_engine_recorded_triggers.py (21 tests),
tests/test_v13_fix5_engine_exits_audit.py (10 tests). All fixtures SYNTHETIC (hand-chosen quotes / hand-written records).

## Step 0
Applied w4-eng's two test patches exactly (fix3 ladder-hole: STRIKE_IN_GAP; v11_backtest: zero-cost and one-moment headlines):
`139 passed` for those two files. Then the rsync freeze to exits/before.

## 1. A1: every price-based exit on recorded prices

"Recorded price" = the fill model's price on the recorded bid/ask BEFORE any slippage (`engine.recorded_price`): the print on trade-print
data (bid = ask = print), the ask when buying / bid when selling under "conservative" (the plan's model), the mid under "midpoint".
Slippage of every kind (per share, percent, multi-leg, auction, expiration-day, trade-print) is now charged on fills only.

### The conditions that read a slipped value (all changed consistently)
| # | condition (file: function) | compared until 7.2.2 | compares from 7.2.3 |
|---|---|---|---|
| 1 | percent / multiple target (rules.py `check_exits`, now `_price_rules`) | (entry_cash after slippage + exit_cash + close_value after slippage) / abs(entry_cash after slippage) | `Position.trigger_pnl` = entry_rec_cash + exit_cash + exit_slip + rec_close_value, over `trigger_basis` = abs(entry_rec_cash) |
| 2 | percent / multiple stop | same | same |
| 3 | dollar target / stop (whole or open units after a stage, `_open_pnl`) | entry_cash share + close_value (slipped) | entry_rec_cash share + rec_close_value |
| 4 | stop tightened by a stage (`stop_pct_after_stage`) | pct of slipped basis | pct of recorded basis |
| 5 | breakeven stop after a stage (pnl <= 0) | slipped pnl | recorded pnl |
| 6 | trailing stop, percent (peak_pnl, activate/trail x basis) | slipped pnl and basis | recorded |
| 7 | trailing stop, dollars a unit (last night's E4 logic, trail_peak_unit) | slipped open_pnl | recorded open_pnl |
| 8 | exit stages `profit_pct` (`_check_stages`, stage_exits.pnl_pct_then) | slipped pct | recorded pct |
| 9 | roll triggers loss_pct / profit_pct | slipped pct | recorded pct |
| 10 | intrabar-ambiguity flag (levels and pnl) | slipped | recorded (flag only) |
| 11 | leg rules stop_pct / target_pct | current close-side quote vs the leg's entry FILL | vs `entry_rec_price` (entry_mid with trigger_price "mid") |
| 12 | conditions.py `position_pnl_pct` (via `Context.position_pnl_pct`) | gross_pnl / basis, slipped | trigger_pnl / trigger_basis |
| 13 | expr.py `position.pnl_pct`, `position.pnl` | slipped | recorded |
| 14 | expr.py `group.pnl`, `group.pnl_pct` | slipped (closed lots entry_cash + exit_cash) | recorded |
| 15 | expr.py `entry.premium` | abs(entry_cash) slipped | recorded |
| 16 | expr.py `position.max_gain_pct` / `max_loss_pct` | mfe/mae (marks, slipped entry, after commissions) / slipped basis | rec_peak / rec_trough (mids against entry mids, no costs) / trigger_basis |
| 17 | engine.py `open_position` cash_side (the side a multiple presumes) | per-unit cash after slippage | per-unit cash at recorded prices |
| 18 | hires.py resting orders `_targets` (tick replay) | from the entry fill | from the entry print |
| 19 | `trigger_price: "mid"` | mark_value vs slipped entry_cash | mids vs entry at mids (`entry_mid_cash`) |
Unchanged on purpose (account level, after costs): daily loss limit (rules.py `_units`, `pnl_close`), sizing by the loss at the stop
(`risk_basis` "stop": abs(slipped cash) x stop%), buying power / margin, equity, `close_value` (liquidation), min_credit / max_debit
entry filters (plans never set them), mfe/mae in the record. Not prices of the position: greek stops, underlying exits.

### Changes by file and function
- engine/portfolio.py: LegState `entry_rec_price`, `lk_bid/lk_ask/lk_ts`; Position `entry_rec_cash`, `entry_mid_cash`, `exit_slip`,
  `rec_close_value`, `rec_peak/rec_trough`, `opt_fill_slip/opt_fill_shares`, `price_cross`, `price_exit`; methods `trigger_entry_cash`,
  `trigger_basis`, `trigger_pnl` (fallback to entry_cash for a position restored from an older state).
- engine/engine.py: new `recorded_price`; `position_pnl_pct`; `_mark_leg` keeps the last price known at the minute (only `quote_ts <= t`);
  `_update_position_values` adds `rec_close_value`; `mark_all` rec_peak/trough; `open_position` (entry at recorded prices and mids, option
  fill slippage, cash_side at recorded prices); `_close_leg`, `hedge_trade`, `liquidate_stock` add each fill's slippage to `exit_slip`;
  `_price_exit` + `trade_record` fields `trigger_basis` ("recorded"), `entry_rec_cash`, `trigger_premium`, `fill_slippage`, `fill_shares`,
  `price_exit`, leg `entry_rec_price`.
- engine/rules.py: `check_exits` split into `_open_pnl`, `_price_rules` (commit flag: a look for the record moves no peak),
  `_note_cross`, `_record_price_exit`; leg rules from `entry_rec_price`; `PRICE_EXITS`, `_leg_words`.
- engine/expr.py, engine/hires.py: rows 13-16, 18 above.

### The audit (plan/audit.py, its own code, no engine import)
What it checked before, precisely: (a) `_exit_new`/`_exits`: at a target or stop exit, the level had been reached, with the basis from
`entry_cash` (after slippage), a STOP judged on the loss at the exit FILLS, a TARGET on the gain at exit prints from the entry FILL, tolerance
one cent plus a unit's commissions; (b) `_missed` (200 sampled trades): no minute before the decision passed a level, a stop counted only when
the loss at prints (from the entry FILL) was past it by more than that tolerance, a target only when the gain after slippage was. So the
stop's timing was checked from one side, on the slipped basis: an early stop on slipped prices passed both. A late exit's first-crossing
minute was never checked. Now, for records with `trigger_basis` "recorded" (older records keep their own rule, unguessed):
- `_trigger`, `_rec_in`, `_rec_out`, `_unit_gain_rec`, `_met`: premium and gain from the record's own recorded prices (print; ask/bid by
  side on quotes; mid on a model), no tolerance beyond float noise. `_exit_new` and `_exits`: the level must be reached at the recorded
  exit prices. `_missed`: strict, on recorded prices from the recorded entry; with (a) this pins the decision minute as the FIRST minute
  the condition held on recorded prices (every leg with a print <= 300 s old), for the sample.
- new `_price_exit_timing` (every trade: record consistency; sample on intraday: recomputed from the bars): the condition minute holds on
  the legs' last known prices (`_Data.last_price`, prints before that minute only), the legs without a recent print then equal
  `waited_for`, the minute before did not meet it, `exit_requested_ts` = the condition minute, same session.

## 2. A2: a price exit that waited for a leg (reporting only; fills unchanged)
While a leg is stale the price rules are still not carried out. `_note_cross` evaluates them on each stale leg's last price of THAT
session recorded at or before the minute (a leg not yet traded that session leaves it open); the first such minute is kept and cleared as
soon as the condition is not met; a wait never reaches back into an earlier session. When the rule then fires with every leg fresh, the
trade records `price_exit` {reason, condition_ts, decided_ts, carried_out_ts, late_seconds, late, waited_for (legs stale at the condition
minute), level_pnl, pnl_carried_out, beyond_level_dollars (stops)}, `exit_requested_ts` = condition_ts (so `exit_kind` is "delayed", counted
by the existing exit-kind note and "How the exits were made"), and the reason text: "stop reached at 13:43 on the legs' last known prices,
carried out 11 minutes later: the 575 put had not traded; when carried out: P&L -170.00 (-459.5% of premium) <= stop -200%".
Result statistics (plan/backtest.py, next to `figures.exit_kinds`): `figures.late_price_exits` {recorded, price_exits, count, stops,
median_wait_minutes, longest_wait_minutes, loss_beyond_stop_dollars, example{trade, entry_date, reason, waited_for}}.

## 3. Consequences
- (a) config.py ENGINE_VERSION "7.2.3", history entry (A1 rule, A2 reporting, new record fields). tests/test_v13_fix4_engine_ladder_words.py
  pinned "7.2.2": updated (a 7.2.2 record without a price exit gets only the version sentence; a 7.2.3 record is not stale).
- (b) plan/affected.py `users-r1-A1` (7.2.3, `_price_exit_slipped`): a backtest with profit_target or stop_loss and slippage_percent or
  slippage_dollars > 0; None when costs are missing. Sentence (example): "It has a profit target and a stop and slippage of $0.01 a share on
  every fill. Before engine 7.2.3 targets and stops were checked on the prices after slippage, measured from the entry after slippage, so
  stops fired early and targets late (...0.08 that moved to 0.10 count as down 100% instead of 25%). They are now checked on the recorded
  prices, with slippage charged on the fills only. Running it again gives the corrected result; its trades and every figure can change."
  Checked on my sandbox library (check_affected.py): `28 stored plan backtests, 0 marked; 82 files hashed before and after: unchanged`.
  By hand: all 28 have only a time exit (e.g. 055ff3d704f6, 16f2e8603f8b with 1% slippage, 28188161f50b with 3%: exits {"time": 12:30 PT},
  no target, no stop), so 0 is right. Read-only on sandbox/users (store not opened): `97 stored plan backtests, 9 marked; 273 files hashed
  before and after: unchanged`; by hand: ae700de28a4e (target 50% + stop multiple 2, $0.01) marked; 3b9f44c8130f (stop 200%, 3%) marked;
  dda4aac22757 (target 50% + stop 50%, slippage 0 and $0) not marked.
- (c) recostable: decided in plan/compare.py `recostable` (not mine; used by breakeven.py, library.py, compare views). It refuses every plan
  with a target or stop. From 7.2.3 those trades no longer depend on costs, so a record whose every trade has `trigger_basis` "recorded" can
  be recosted when everything else holds: contracts sizing, no underlying exits, no daily loss limit, trade-print legs only, no shares,
  no exercise/assignment, no stages, account use within the limit. That is the owner's 0DTE target/stop plans re-run on 7.2.3. Records
  made before 7.2.3 stay not recostable. Patch below.
- (d) docs/PLAN_BACKTEST.md section 7: both rules, the example tables now in recorded prices, the side check at recorded prices.
- (e) `figures.fill_slippage_per_share` (dollars per option share filled, entry and exit fills, settlements excluded; from each trade's
  `fill_slippage` / `fill_shares`). ae700de28a4e on 7.2.3: 0.01; 3b9f44c8130f: 0.004745.

## Proofs (real output)

(i) The user's cases, plan read from sandbox/users, run on sandbox/exits (user_case.py; out/case_*.txt):
```
[before] ae700de28a4e status=confirmed trades=687 net=-3790.20 commissions=1786.2 slippage=2748.0  exits {"profit target": 373, "stop loss": 314}
   trade 2 2024-01-26T10:00 -> 10:04 stop_loss pnl=-8.6 entry_cash=6.0 exit_cash=-12.0 kind=older_trade
      legs: sell 484P in print 0.09 fill 0.08 out print 0.11 fill 0.12; buy 479P in print 0.01 fill 0.02 out print 0.01 fill 0.0
      why: ['P&L -6.00 (-100.0% of premium) <= stop -100%']
[after]  ae700de28a4e status=confirmed trades=687 net=-4314.20 commissions=1786.2 slippage=2748.0  exits {"profit target": 487, "stop loss": 200}
   trade 2 2024-01-26T10:00 -> 10:29 profit_target pnl=-1.6 entry_cash=6.0 exit_cash=-5.0 kind=on_time
      legs: sell 484P in print 0.09 fill 0.08 out print 0.05 fill 0.06; buy 479P in print 0.01 fill 0.02 out print 0.02 fill 0.01
      why: ['P&L +5.00 (+62.5% of premium) >= target 50%']
   late_price_exits count 2 of 687 (targets), median 4.5 min, longest 7.0; fill_slippage_per_share 0.01
```
(No longer stopped at 10:04: recorded 0.08 credit, 10:04 is -25%. The net is lower, not higher: a 50% target on 8 cents is 4 cents, which
one cent a fill on four fills eats; that is what this plan does at these costs.)
```
[before] 3b9f44c8130f confirmed trades=622 net=-17.33   exits {"expiration": 462, "stop loss": 160}
   trade 164 2024-11-19T10:00 -> 13:54 stop_loss pnl=-183.52 kind=on_time  why: ['P&L -177.92 (-499.9% of premium) <= stop -200%']
[after]  3b9f44c8130f confirmed trades=622 net=234.56   exits {"expiration": 477, "stop loss": 145}
   trade 164 2024-11-19T10:00 -> 13:54 stop_loss pnl=-183.52 kind=delayed
      why: ["stop reached at 13:43 on the legs' last known prices, carried out 11 minutes later: the 575 put had not traded; when carried
            out: P&L -170.00 (-459.5% of premium) <= stop -200%"]
      price_exit: condition 13:43, decided 13:54, waited_for ["575 put"], level_pnl -74.0, pnl_carried_out -170.0, beyond_level_dollars 96.0
   late_price_exits {"price_exits": 148, "count": 10, "stops": 10, "median_wait_minutes": 2.5, "longest_wait_minutes": 82.0,
                     "loss_beyond_stop_dollars": 378.0}; exit_kinds delayed 8 (+2 settled after the decision); all 22 audit checks ok
```
(ii) Synthetic regression tests: tests/test_v13_fix5_engine_recorded_triggers.py, 21 tests (percent stop as multiple of credit, the same
exits at slippage 0 / 0.01 / 0.03 and at percent, multi-leg and print surcharges, percent target, dollar stop, dollar target, percent and
dollar trailing stops, an exit stage, a leg stop, three custom exits on the profit, fill slippage per share, five A2 cases incl. the
no-look-ahead test: other prints after 11:00 leave condition_ts and waited_for unchanged). New code: `21 passed`. On exits/before:
`20 failed, 1 passed` (the one passing is the zero-slippage parametrisation, as it should; the A1 cases fail on their behaviour, e.g.
`('stop_loss', '10:04') == ('stop_loss', '11:00')`, `'time_exit' == 'profit_target'`, `[] == [('half', 2)]`; the A2 cases on the missing
field). tests/test_v13_fix5_engine_exits_audit.py, 10 tests (audit helpers on the user's trade, record checks of price_exit, late statistics,
slippage per share, affected entry): `10 passed`.

(iii) Differential harness: diff_exits.py runs the 32 plans of perf2/diff2.py (imported read-only) old against new on sandbox/exits
(out/compare.txt). All 32 have slippage (default 3%), so I added 5 price-exit plans at zero slippage (z_*). Results:
- The 23 plans WITHOUT a price exit: identical in every old field (0 trades changed); the only differences are the added figures
  (`fill_slippage_per_share`, `late_price_exits`, `trigger_basis`) and the audit's own check descriptions (exits; for x_underlying also the
  missed-exits sentence). Status identical (y_hold_multi and y_weekly_time are withheld on the OLD code too).
- The 5 price-exit plans at ZERO slippage: 0 trades changed, nets identical (z_y_pt_sl -2476.6, z_y_sl_only 2421.1, z_x_credit_dollars
  -1659.0, z_x_alternatives -5336.3, z_r3 -2759.7). Besides added fields and check texts, the only change is A2 reporting in
  z_x_credit_dollars: 2 targets that waited one minute (trades 19, 355) now kind "delayed", exit_requested_ts one minute earlier, reason
  "target reached at 12:08 ... carried out 1 minute later: the 430 put had not traded"; exit_kinds on_time 595 -> 593, delayed 0 -> 2.
- The 9 plans that change (price exit and slippage), trades changed and net before -> after, status before -> after:
  r3 437, -9340.62 -> -10102.07; r8 784, -44752.09 -> -44513.47; r9 574, -4783.93 -> -6240.26; x_credit_dollars 514, -4955.22 -> -4429.24;
  x_alternatives 167, -11667.22 -> -13292.94; x_weekly 86, 29875.95 -> 27592.44; x_after_minutes trade count 1370 -> 1386 (max 2 open:
  other exit minutes free other entries), -99499.35 -> -99509.30; y_pt_sl 486, -7852.53 -> -9548.09; y_sl_only 367, -4402.04 -> -4177.00.
  Every one confirmed -> confirmed by the corrected audit.
(iv) Tests (never the whole suite): test_v11_backtest, test_v12_plan_audit, test_v12_plan_execution, test_v12_engine_exits and every
test_v13_fix*_engine_* (with the two new files): `305 passed`. test_v13_perf_identity + test_v7_*: `5 failed, 136 passed`; the 5
(4 test_v7_expansion, 1 test_v7_experiment) fail identically on exits/before (pre-existing, w4-eng saw the 4). `.venv/bin/python -c
"import strata.api.app"`: `import ok` after the last edit.

## FOR THE OWNER (not built, no plan option)
Today a price exit waits until every leg has a recorded trade at most five minutes old; the record now says how late (3b9f44c8130f: 10 late
stops, median 2.5 min, longest 82 min, $378 beyond the stop levels at recorded prices). Two other execution models:
1. Value a leg with no recent trade at its last price of the session, for the trigger AND the fill. Exits come at the condition minute
   (13:43, not 13:54, in trade 164); the late stops lose about the "beyond" figure less, late targets fill earlier. It assumes the stale
   leg could have been traded at its last print, which is a price nobody traded at that minute (a 0DTE wing that last printed 0.01 an hour
   ago may be 0.05 offered). Needs an age cap and probably a penalty (a tick worse); it breaks the rule "never an invented price".
2. Close the legs that have a recent trade (the short leg) at the condition minute and leave the wing to settle or to close when it trades.
   Removes the risk at the minute the stop is met; the wing's last value is lost when it expires worthless (often $1-$4 a unit) and is a
   free gain when it ends in the money. It assumes legging out is acceptable (broker, margin: a long wing alone is fine) and changes the
   record (legs closed at different times and reasons, one commission fewer when the wing expires).
Both change only the late exits (10 of 622 and 2 of 687 trades in the two user results). Also (lead, rank 14): the proposed default
slippage, the larger of 3% and $0.01 a share, is the owner's to decide; `figures.fill_slippage_per_share` shows today's figure.

## NOT done
- A condition met on last known prices and NEVER carried out (the leg did not trade again; the position settled) records nothing new;
  the 2 "settled after the decision" in 3b9f are late exits carried out by settlement, not this case.
- The audit recomputes a late exit's condition minute for targets and stops on intraday prices only (late trailing stops, end-of-day:
  skipped with words); a late price exit outside the sample is skipped under exits ("fill came after its decision"), not failed.
- Non-plan configurations: min_credit / max_debit and sizing by the stop still use the fill after slippage (account/entry filters).
- docs/V13_AUDIT.md not touched (not in my brief).

## PATCHES FOR OTHERS
1. backend/strata/plan/compare.py `recostable` (owner: compare). Reason: 7.2.3 targets and stops do not depend on costs.
   old:
   ```
       if has:
           # name what the plan has: "a profit target or a stop" on a plan with no target read as false (users_r1 A18)
           return False, f"The plan closes positions at {' and '.join(has)}, and other fill prices would change when {'those are' if len(has) > 1 else 'it is'} reached."
   ```
   new:
   ```
       # engine 7.2.3 checks targets and stops on recorded prices (each trade's `trigger_basis` "recorded"): other costs cannot move them.
       # A record made before it checked them on prices after slippage, so other costs would change when they are reached
       if has and not (_trades(record) and all(t.get("trigger_basis") == "recorded" for t in _trades(record))):
           return False, (f"The plan closes positions at {' and '.join(has)}, and this result was made before targets and stops were checked on "
                          f"recorded prices (engine 7.2.3): other fill prices would change when {'those are' if len(has) > 1 else 'it is'} "
                          "reached. Run it again to recalculate its costs.")
   ```
   and in the success sentence replace `closed by time or at expiration,` with
   `closed by time, at expiration{', or at a target or stop checked on the recorded prices, which other costs do not move' if has else ''},`.
   Tests that pin "target/stop is never recostable" need the 7.2.3 case added.
2. backend/strata/plan/insight.py (owner: assistant), "What to be careful about", after the "exits" finding:
   ```
       lp = fig.get("late_price_exits") if isinstance(fig.get("late_price_exits"), dict) else None
       if lp and lp.get("count"):
           ex = lp.get("example") or {}
           text = (f"{lp['count']:,} of the {lp['price_exits']:,} targets and stops were carried out later than the minute their level was "
                   f"reached on the legs' last known prices, because a leg had not traded in the five minutes before (median wait "
                   f"{lp['median_wait_minutes']:g} min, longest {lp['longest_wait_minutes']:g} min"
                   + (f"; for example the trade entered {ex.get('entry_date')}, waiting for the {' and '.join(ex.get('waited_for') or [])}" if ex else "") + ")."
                   + (f" The {lp['stops']:,} late stop{'s' if lp['stops'] != 1 else ''} lost {money(lp['loss_beyond_stop_dollars'])} more than "
                      "their stop levels (at recorded prices)." if lp.get("stops") else ""))
           out.append(_finding("late_price_exits", "caution", "Targets and stops carried out late", text, lp))
   ```
   Field names: `figures.late_price_exits.{recorded, price_exits, count, stops, median_wait_minutes, longest_wait_minutes,
   loss_beyond_stop_dollars, example.{trade, entry_date, reason, waited_for}}`. `recorded` False = record made before 7.2.3: say nothing.
3. insight.py `sub_tick_slippage`: prefer the engine's figure `record["figures"]["fill_slippage_per_share"]` (dollars a share, entry and
   exit fills, settlements excluded) when it is not None; keep `slippage_per_share(trades)` for older records.
4. insight.py `exit_detail`, kind "delayed": when `trade["price_exit"]` is a dict with `late` true, the note should be
   f"The {'stop' if r == 'stop_loss' else 'target' if r == 'profit_target' else 'trailing stop'} was reached at {asked_at} on the legs' last
   known prices; the {' and '.join(pe['waited_for'])} had not traded in the five minutes before, so it was carried out {_span(delay)} later,
   at {filled_short}, the first minute every leg had a recent trade." (asked_at is already the condition minute: exit_requested_ts).
5. Trade view / page (owner: backtestpage): trade fields `price_exit` (above), `trigger_basis`, `entry_rec_cash` (premium of the whole
   position at recorded prices, +credit), `trigger_premium` (what a percent rule is measured against, dollars), `fill_slippage`,
   `fill_shares`, leg `entry_rec_price`. The result page line the lead asked for, shown when `figures.trigger_basis` == "recorded":
   "Targets and stops are checked on recorded prices; slippage is charged on the fills." For a record without it (older), nothing.
6. The engineer with the private engine copy: carry the engine lines below.

## Engine lines changed (for the faster copy; full unified diff: out/w5_exits.diff)
- engine/portfolio.py: LegState fields after `exit_age` (entry_rec_price, lk_bid, lk_ask, lk_ts); Position fields after `unresolved`
  (entry_rec_cash ... price_exit); methods after `gross_pnl` (trigger_entry_cash, trigger_basis, trigger_pnl).
- engine/engine.py (old -> new line numbers from `diff`): new `recorded_price` (after fill_price, 58-71); `position_pnl_pct` (436);
  `_mark_leg` lk update after `l.quote_ts = ...` (682-683); `_update_position_values` (706-727: rv and rec_close_value); `mark_all`
  rec_peak/trough (741-743); `open_position` rec_cash/mid_cash/opt_slip (794, 804-805, 829-833, 842-843), cash_side at recorded prices
  (856-862), Position(...) kwargs (876-877); `_close_leg` rec_flow and opt_fill_* (913, 925-928, 959: exit_slip); `hedge_trade` (1118);
  `liquidate_stock` (1471); `_price_exit` (2105-2121); trade_record leg `entry_rec_price` (2134) and the trade fields (2200-2205).
- engine/rules.py: `check_exits` price block replaced by `_open_pnl`, `_price_rules`, `_has_price_rules`, `_note_cross`,
  `_record_price_exit` + the new head of `check_exits`; `_record_price_exit` called before `explain` is built when the chosen reason is
  in PRICE_EXITS; leg rules from `entry_rec_price`; import `recorded_price`; `PRICE_EXITS`, `_leg_words` at module level.
- engine/expr.py: group pnl/pnl_pct, entry.premium, position.pnl, max_gain_pct/max_loss_pct. engine/hires.py: `_resting_exit` entry_px.
