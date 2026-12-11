# recompute-backtests: independent recalculation vs Strata (V13 audit, 2026-12-11)

Sandbox: <scratch>/sandbox/recompute-backtests (clone of the real market store).
Reference: ref.py, ref_extra.py, ref9.py in this folder (polars on the raw Parquet, no import of strata), written from the
STATED conventions (docs/PLAN_BACKTEST.md sections 3-7). Strata: run_strata.py (toolkit run_backtest + get_trades, all
trades paged). Comparison: compare.py (plans 1-6), compare78.py (7, 8), inline script for 9 (results in compare*.log).
Note: the repository was being edited by other agents during this audit (toolkit.py, backtest.py, audit.py, engine.py
changed between 04:16 and 04:33). Plans 1-6 were run at 04:16 and re-run at 04:28 (rerun/): identical trades and figures;
only the headline of plan 4 gained a sentence about strikes never downloaded.

Conventions followed by the reference: option price at minute T = close of the last 1-minute trade bar that ENDED by T
(start <= T-1), bar end at most 300 s before T; underlying at T = close of the last underlying bar ended by T; atm =
nearest strike LISTED in the session's index (any status), lower on a tie; fill = print * (1 +/- 3%); $0.70 a contract
per buy or sell, nothing on settlement; time exit waits for a recent print on every leg, a leg alive at the close of its
expiration day is settled at intrinsic against the Yahoo daily close (worthless below $0.01); targets/stops looked at once
a minute at the exit fills, only when every leg has a recent print; no entry on sessions listed in sessions.json (partial).

| # | plan | ref trades | Strata trades | common, all fields equal | ref net | Strata net | Strata drawdown | verdict |
|---|---|---|---|---|---|---|---|---|
| 1 | SPY 0DTE ATM call 09:35 -> 10:35 | 720 | 720 | 720 / 720 | -9,557.10 | -9,557.10 | 9,557.10 (= ref) | agree |
| 2 | QQQ 0DTE ATM put 09:35 -> 10:35 | 719 | 719 | 719 / 719 | -10,351.92 | -10,351.92 | 12,712.87 (= ref) | agree |
| 3 | SPY call, stop 25%, target 50%, 10:35 | 720 | 720 | 720 / 720 | -9,418.39 | -9,418.39 | 9,662.86 (= ref) | agree |
| 4 | SPY 1-session call 15:00 -> next 10:00 | 712 | 707 | 707 / 707 | -7,005.26 | -6,111.52 | 8,441.56 | ref error (5 days) + definition (drawdown) |
| 5 | SPY 0DTE straddle 10:00 -> 15:00 | 712 | 712 | 712 / 712 | -13,470.14 | -13,470.14 | 15,910.12 (= ref) | agree |
| 6 | QQQ 0DTE call debit spread +5, 10:00 -> 14:00 | 703 | 703 | 703 / 703 | -9,572.12 | -9,572.12 | 9,955.42 (= ref) | agree |
| 7 | SPY 0DTE ATM call 12:00, hold to expiration | 721 | 720 | 718 / 720 | -10,250.71 | -9,990.48 | 11,533.41 | ref error (1 day, 2 x $1) + Strata float noise (3 cents) |
| 8 | SPY 0DTE put 10:00 & 11:00, max_open 2, $500 premium size, +25%/-25%, 20 min | 1,433 | 1,432 | 1,432 / 1,432 | -44,609.09 | -44,752.09 | 45,107.81 | ref error (1 moment) |
| 9 | QQQ 0DTE put credit spread -5, 11:00, target 50%, stop 2x, hold | 704 | 704 | 704 / 704 | -4,782.96 | -4,782.96 | 5,426.53 (= ref) | agree |

Compared per trade: date traded or skipped, expiration, strike (both legs), entry minute and fill, exit date, minute and
fill, units, P&L, exit reason; per plan: commissions, slippage, winners, losers, best, worst, net, max drawdown, and that
the net figure equals the sum of the trades. Skip reasons and their dates also agree (partial sessions, contract not traded
in five minutes, second leg not listed, exit time not on an early close, credit not received).

## Disagreements and their causes

1. Plan 4, 5 days only in the reference (2025-03-10, 04-04, 04-09, 04-21, 2026-11-05). At 15:00 SPY was outside the band
   of strikes stored for the next-session expiration (e.g. 2025-04-09: price 530.93, stored strikes 481..512; 2025-03-10:
   557.30 vs lowest 558, beyond half a strike). The reference took the nearest stored strike, which is not at the money
   (512 for 530.93). Strata refuses ("outside the stored strike range", selection.py `_listed_choice`). Class: error in my
   reference. Strata correct. The band is cut from the PREVIOUS close (collector/service.py `listed_contracts`), so no
   later-in-the-day information decides which strikes exist. The current tree also names these days in the headline.
   With the 5 days removed: 707 trades, net -6,111.52, commissions 989.10, slippage 10,005.42, 271/436 = Strata exactly.
2. Plan 4 drawdown: Strata 8,441.56 vs realized-by-exit-date 8,582.82. Strata measures daily equity with the overnight
   position marked at the session's last print (minus nothing else). dd_plan4.py reproduces 8,441.56 exactly. Class: data
   definition (documented: drawdown on daily equity).
3. Plan 7, 2026-11-05: price at 12:00 outside the stored 0DTE band; same as 1. Class: reference error.
4. Plan 7, 2025-12-30 and 2026-05-04: official close stored as 687.01001 / 718.01001 (float32 noise). Intrinsic of the
   687 / 718 call is $0.01; my reference computed 687.01 - 687 = 0.00999999 in float64 and called it worthless. Strata
   paid 0.0100098. Class: reference error (my float comparison). But see finding recompute-backtests-1: the same noise
   makes Strata's net (-9,990.4829) differ from the sum of its displayed trades (-9,990.51) and from the exact value
   (-9,990.51, closes rounded to cents), and below-cent noise flips a $0.01 settlement to worthless (IWM 2025-07-01).
5. Plan 8, 2026-11-05 11:00: outside the stored band (as 1). Class: reference error.

## Points the brief asked to watch

- Contract chosen with later information: none. ATM uses the underlying bar that ended at the decision minute; the strike
  set is the index of the session, whose band comes from the previous close. All 5,000+ strikes agree.
- Fill at a price printed before the decision time presented as current: entries/exits use the last bar ended by T,
  and its age is measured from the bar END. A bar that ended exactly 300 s before T (its trade 300-359 s old) is accepted
  and described as "5 minutes old"; a bar ending at T is described as "printed 0s earlier". 8 of 703 exits in plan 6,
  1 in plan 2, 1 in plan 5. Finding recompute-backtests-2.
- Days left out that would have lost money: the only left-out days beyond the stated rules are the strike-band days,
  correctly refused and now named in the headline. The partial-session skips (7 sessions, early 2024) are stated.
- Totals vs sum of trades: equal to the cent in 8 of 9 plans; plan 7 differs by 3 cents (finding 1).
- Settlement: at the Yahoo daily close, no costs; target/stop not looked at on the closing tick of the expiration day
  (plan 9 matched only with the last look at 15:59; with a look at 16:00 the reference differs by -73.55). Documented.

## Extra probes
- plan 10 (IWM, 2025-07-01 only, ATM call 15:50, hold): Strata settles the 218 call at 0.00 (close stored 218.00999);
  its own audit says the value is 0.01 and WITHHOLDS the result. plan 11 (same plan over 2024-2026): CONFIRMED with the
  same wrong trade (#326), because the audit reads prices for only 200 of 680 trades.
- plan 12 (SPY 0DTE call 15:00, exit "time": "close"): all 20 trades settled, not sold; the plan guide tells the client
  that "time": "close" is "sold at the last recorded price" (guide.py line 292). Notes in the result do say "settled".
- MFE/MAE of two trades recomputed (mfe_check.py): Strata = (mark - entry fill) x 100 - entry commission, MFE floored at 0.
