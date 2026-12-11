# Review: options engine and plan backtest (commit 45f7cd7), key `engine`

Frozen code: `<scratch>/code_w1` (e526ec0). Real data only through the sandbox
`<scratch>/sandbox/review-engine`. Scripts and their outputs are in this folder
(`r*.py`, `r*.out`). "Synthetic" means a hand-built store, not market data. Nothing in either repository was edited.

## Findings

### E1 (high, reproduced on real data): a hole in the stored strike ladder is filled with a strike far from the one asked for, and the result is confirmed

Where: `backend/strata/engine/selection.py:138-141` (`_listed_choice`, at the money, engine 7.1.0) and `:182-185`
(`_listed_nearest`, percent out of the money and fixed strikes, new in 45f7cd7). Both test only that the target lies between the
lowest and the highest stored strike, then take the nearest stored strike however far away it is. The audit shares the rule, so it
confirms the trade.

The stored ladders are not contiguous. `r2b_index_holes.py`: 101 of 1,456 SPY 0DTE (session, right) ladders miss a whole-dollar
strike inside their band (a second download band, or $5 wing strikes beyond the $1 band). Examples: 2025-04-10 calls 490-496 then
524-566; 2026-11-20 puts 685, 690, 695 then $1 steps; 2025-12-04 calls ...700 then 705; 2026-03-19 ...650 then 655...

Reproduced (`r11_atm_hole_real.py`, `r3b_listed_hole_real.py`, real SPY data, real audit, every result `confirmed`, no note):

| plan | session, time | underlying | strike traded | right answer |
|---|---|---|---|---|
| buy the at-the-money call | 2025-04-10 13:15 | 514.61 | 524 (9.39 away), P&L -107 | no trade: the strike is not stored |
| same | 2025-04-10 12:15, 12:45, 14:15 | 516.27, 517.86, 520.93 | 524 | no trade |
| buy the at-the-money put | 2026-11-20 14:15 | 697.90 | 700 (2.10 away), +273 | no trade |
| call 0.5% out of the money | 2025-04-10 13:15 | 514.61 (target 517.18) | 524 | no trade |
| put, fixed strike 652 | 2026-03-19 | | 650 | no trade (652 is not stored) |
| put, fixed strike 653 | 2026-03-19 | | 655 | no trade |
| call, fixed strike 702 | 2025-12-04 | | 700 | no trade |
| put, fixed strike 688 | 2026-11-20 | | 690 (+86, +72, +80 at three times) | no trade |

On the same session (2025-04-10) the put side, whose ladder starts at 524, correctly skips the six entries below it with the
store-gap reason; the call side trades only because of the stray 490-496 strikes. Synthetic confirmation with hand prices:
`r3_listed_hole.py` (index 500-510 and 515; fixed 512 buys the 510 call, fixed 513 the 515 call, both confirmed by the real audit).

For fixed strikes this is a regression of 45f7cd7: before, `select_contracts` refused a fixed strike with no stored strike within
half a spacing (`selection.py:352-357`, still used when `listed` is None). For at the money it has been there since 7.1.0.
The same hole distorts offsets counted in strikes (`_listed_choice` counts positions in `lk`, `selection.py:158-162`).
`r14_offset_over_hole_real.py`, SPY 2026-11-20, stored puts 685, 690, 695, 700, then $1 steps: "sell the put 16 strikes below the
money" sold the 685 put with SPY at 712.63 (28 dollars below, not 16) and the 690 put with SPY at 713.83 (24 below); confirmed.

How wide: `r10_holes_vs_spot.py`: the underlying spent at least one minute more than half a spacing inside a hole on 5 SPY
(session, right) ladders (2025-03-31: 19 minutes, 2025-04-10: 165 minutes, 2026-11-20: 35 and 92 minutes). The QQQ (11) and IWM (6)
counts of that script include ladders with half-dollar strikes, where a 1.00 gap may be the true listing: not established.

Correction: in both functions find the stored strikes either side of the target, `lo = max(lk <= want)`, `hi = min(lk >= want)`.
With `step` the usual spacing, refuse (reason with the words "stored strike range", so the record says STRIKE_NOT_STORED and counts
it in `coverage.entries_strike_not_stored`) when `hi - lo > step + 1e-9` and the target is more than `step / 2` from both. A fixed
strike must be in `lk` exactly (or within half a spacing, as before). An offset in strikes must be refused when a gap wider than
`step` lies between the base and the target. The audit's own strike rule must make the same test independently, with a test on a
ladder with a hole (at the money, percent, fixed, +N strikes).

Stored results: any plan backtest (7.1.0 and later) that traded while the underlying or the target was in a hole has trades at the
wrong strike. On SPY the sessions are few (2025-03-31, 2025-04-10, 2026-11-20 found), but 2025-04-10 alone moved an at-the-money
call day by thousands of dollars. After the fix those entries become skips; trade counts and every figure of such runs change.

### E2 (medium, reproduced on real data): the audit withholds a correct run when a waiting exit reaches the closing minute of the expiration with fresh prints

Where: `backend/strata/plan/audit.py:1430` (`for m in range(max(m_start, 570), close_m + 1)`), against `_close_of_expiration`
(`:1557`, ruling R1) and the engine.

`r5_raw_recompute.py`, `r5b_withheld_why.py`, `r5c_raw_0106.py`: SPY 0DTE call spread (sell at the money, buy +3 strikes), entry
10:00, exit 15:59, 2024-10-28 to 2025-03-14. 94 trades, status `withheld`, one failed check: exits, 1 of 94. On 2025-01-06 the
601 call's last print before 15:59 ended 15:52 (420 s old), so the exit waited; both legs printed in the 15:59 bar. The engine
settled the position at the 16:00 close (both calls worthless, the close was 595.40), as R1 says. The audit's scan includes the
closing minute itself and expects a "delayed" exit at 16:00 priced from the 15:59 bars. The same plan's 2025-01-24 and 2025-02-07
trades (wing without a print in the last minute) pass. The whole result, whose 94 trades agree with the raw Parquet, shows no figure.

Correction: on a session that is the last session of a live leg, end the rule-b scan at `close_m - 1` (the close of a leg's last
session is its settlement, never a fill from the last bar); or decide the opposite and make the engine sell at that minute. One of
the two must change; R1 favours the audit changing. Regression test: a synthetic two-leg 0DTE position, exit 15:59, one leg silent
from 15:52 to 15:58, both printing in the 15:59 bar: status confirmed, kind settlement.

Stored results: none change in figures; runs of this shape stored as withheld would be confirmed when asked again.

### E3 (low, suspected, reproduced only on a synthetic store): the "listed" strikes are the whole session's index, so a contract known only from a later print changes an earlier entry

Where: `backend/strata/engine/engine.py:1212-1241` (`_listed_strikes`: every index row of the session, no time).
`r12_perturb.py` (synthetic): adding a 505.5 call whose only print is at 15:00 turns the 10:00 at-the-money trade (505 call, +50)
into a skip "the chosen contract had not traded". Whether the real index ever holds a row that exists only because of a print later
in the session I could not establish: it holds 21,221 `empty` rows for SPY (contracts requested that never traded), which argues
that the list is the request, not the prints. Not reproduced on real data. To settle it: state in the data layer how the index
rows of a session are chosen and assert that the choice uses nothing from that session.

### E4 (low, reproduced on a synthetic store): a trailing stop in dollars after an exit stage is armed by the stage's own cash

Where: `backend/strata/engine/rules.py:188-193`. 45f7cd7 made the dollar target and stop compare the profit of the units still open;
the trailing stop still compares the whole position's peak P&L (with the stage's realised cash) against `activate * units left`.

`r13_trailing_after_stage.py` (synthetic, hand quotes, engine-configuration path): 4 calls bought at 1.00; at 11:00 (1.50) the stage
sells 2 (+100); trailing stop activate 80 a unit, trail 30 a unit; at 12:00 the calls are at 1.15. Printed: `trailing_stop at 12:00,
pnl 130.00`, "peak P&L 200.00 gave back 70.00 >= trail 60.00". Right: no trailing stop (no unit ever gained 80; the best was +50);
the same quotes without the stage never arm it (control: expiration, -400).

Correction: in dollars mode keep a peak of the open units' profit per unit (`open_pnl / pos.units`, as the commit computes for the
target), arm at `activate` and exit on a give-back of `trail`, both per unit open; add the hand case as a test.
Stored results: engine-configuration results that combine `exits.stages` with a dollar trailing stop (exit time, reason and P&L of
trades after a stage). Plans have no stages. I did not count the stored engine results that combine the two.

### E5 (low, suspected, not reproduced: read only): a roll's re-entry still depends on strategy order

`backend/strata/engine/rules.py:406-418` (`_roll`, called from `check_exits`): a roll opens its new position during the exit pass,
before the exits of later strategies, so under an account-wide position or capital limit its re-entry still depends on the order of
the strategies, which the two-pass tick was meant to remove. Engine-configuration runs with rolls and several strategies only.

## Attacked and found sound

- Two-pass tick, one engine strategy (`r7_two_pass.py`, real SPY Sep-Oct 2025): five plans with an exit and an entry at the same
  minute (after 60 minutes with hourly entries; 1DTE in and out at 15:00; with a daily loss limit; with capital 700) give identical
  trades with `phases` and with `on_snapshot` whole. Not run: several strategies mixed with a strategy without phases.
- `recost` / `cost_grid` against new runs (`r1_recost_vs_rerun.py`, `r8_recost_more.py`): long call with a time exit, long call to
  expiration on capital 3,000, a 3-unit put credit spread to expiration, a 2-unit far call with cheap prints, at 0/0, 0.70/3%,
  1.00/5%/$0.02 and 0/0/$0.05: every trade equal to the new run's, in both directions; slippage and commission columns equal.
  A 3-entries-a-day plan on capital 2,500 is refused (29.7% of the account in use). I found no way past the 25% guard.
- Raw Parquet recomputation (`r5_raw_recompute.py`): 94 trades from 2024-10-28 to 2025-03-14 (daylight-saving change both ways,
  early closes 2024-11-29 and 2024-12-24): entry print, exit print and P&L equal on all 94; every entry and exit at 12:30 / 12:55
  New York time. The spread plan's five differences in that output are my script charging a commission on settled legs, not the engine.
- Early closes (`r4_dump.py`, `r9_drawdown_and_early.py`): `session_bounds` gives 13:00 on five early-close dates; the store holds
  no option bar at or after the close or before the open on the 7 early-close sessions of SPY, QQQ, IWM; an exit_at_close 0DTE on
  2024-11-29 is settled at 13:00 against 602.55.
- Audit by price mode (`r6_eod_tamper.py`): on an end-of-day run (62 trades) an entry price x1.5 or an exit price x0.5, with cash
  and P&L kept consistent, fails the `prices` check; legs relabelled `trade_print` fail entries and exits 62 of 62. On a modeled run
  the same errors fail maximum_loss / costs_conformance; there is no stored price to compare a modeled fill with (stated by the check).
- Largest fall (`r9_drawdown_and_early.py`): `figures`, `insight.series`, `compare.view` (account basis and entry-date basis) and
  hand cases (two losses 150, one loss 100, first-day loss 454) all start from the starting capital and equal a naive loop.
- Look-ahead in prices (`r12_perturb.py`, synthetic): a bar starting at the entry minute, a bar starting at the exit minute, and
  changed later prints leave the trade unchanged (505 call, 3.50 in, 4.00 out, +50).

## Not attacked by running

Dollar target and stop after a stage beyond the engineers' two tests (read: `open_pnl` is the entry cash times units left over original
units plus the open value, which is right for one entry lot), the 20,000 skip-signal cap, the dividend disclosure block, the Holm adjustment in `compare.view`.
