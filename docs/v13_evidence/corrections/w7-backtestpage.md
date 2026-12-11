# w7 backtestpage: round r2 users, PAGES pass (08:22-08:36, 2026-12-11)

Files edited (mine only): frontend/src/pages/results/RunDetail.tsx, frontend/src/pages/v12/BacktestView.tsx,
frontend/src/pages/v12/TradeSheet.tsx, new frontend/src/pages/v12/backtest.css, two new exports appended at the END of
frontend/src/pages/v12/format.ts (fixedLikeServer, pctLikeServer). No chart file touched. No backend file touched.

How checked: scratch build $S/dist/w7 (vite --outDir), sandbox server on 8857 from a COPY of the backend ($S/w7/backend)
over a clone of the users' sandbox ($S/sandbox/backtestpage-w7, app.db copied with sqlite .backup). Regression check:
$S/w7/check.mjs <port> (Playwright, sandbox-only routes). Run against 8842 (the build the users saw = before) and 8857
(after): BEFORE 6 of 7 checks FAIL (the 7th, "entry of a credit spread reads credit", is a guard that passed before too);
AFTER 7 of 7 pass. Costs tile: $S/w7/kpi.mjs: before cut=true (14px tall), after cut=false (wraps to 28px).
`pnpm typecheck`: clean. `python -c "import strata.api.app"`: ok. Browser specs NOT run (lead's instruction for this pass).

## A7: observed-quotes badge on a simulated run. REAL, FIXED
Reproduced: /results/3049a2d80a9c on 8842 shows "HISTORICAL OPTIONS · OBSERVED QUOTES" beside "SIMULATED".
Root cause: RunDetail PriceBasisBadge looked only at meta.pricing; any non-trades, non-modeled run fell to PricingBadge's
"observed quotes" branch, simulated or not. Change: PriceBasisBadge takes `synthetic` (meta.synthetic || run.synthetic) and
shows no historical badge for a simulated run (the SIMULATED badge stays); the Diagnostics "Option prices" row says
"simulated (generated, not history)" instead of "observed historical quotes". Check: "A7 ..." fails before, passes after.
Same flaw in components/research/BacktestReport.tsx (not mine): patch below. The Library card part of A7 is the library engineer's.

## A13 (page side): "Price in/out" cut off; buy-back called a credit. REAL, FIXED
Reproduced on /r/1e1507d6e0e5 (8842): every price cell overflowed (scrollWidth > clientWidth: "credit $0.3383" in 76px);
every exit read "credit $0.166 ..." although the trade bought the spread back.
Root cause 1: the price columns were 76px; a multi-leg net is up to "credit $12.3456". Change: PRICE_W 118px for both
columns, WIDE_MIN 922 (the wide grid's minimum) set on the table, NARROW = 930 (below it the two price columns are left
out as before; the trade sheet has both prices); each price cell also carries its whole text as title.
Root cause 2: netPrice read the sign of the exit net as it reads the entry's. The server's net (library._unit_price) is the
position's value signed as OPENED (bought legs +, sold legs -), so at the exit a negative value is money PAID. Verified on
a stored trade: "credit $0.7718 / debit $0.4047 -> +$31.51" = (0.7718-0.4047)*100 - 4 legs x 2 x $0.65. Change: netPrice(x,
legs, "entry"|"exit"); exit: positive = credit, negative = debit. Column title says "opening a sold spread is a credit and
buying it back a debit". Checks "no price cell is cut off" and "buy-back is a debit" fail before, pass after.
Not done here (other keys): flagging exits beyond the width / max loss (words), slippage cap and tick rounding (backlog).

## A6 (label): drawdown tile states its basis. REAL, FIXED (dates need the server)
Root cause: the tile said only "largest fall from a peak (max drawdown)". I read the engine: plan/backtest._drawdown walks
the engine's daily account = portfolio.equity() at each session's close = cash + open positions at their MARK (mid) value,
starting from the capital. (TRIAGE says "closed trades"; that is not exactly it: open positions are counted at mid.) Change:
under the tile, "Measured on the account at each day's close, a position still open at its mid price: falls during a day
are not in it." Peak/trough/recovery dates are shown ONLY when the record carries max_drawdown_peak_date,
max_drawdown_trough_date (and max_drawdown_recovered_date: a date, or null = "not back to the peak by the end"); the server
does not write them today, so the page shows the basis alone (it computes no dates itself). Server patch below.
Check "A6 drawdown tile states its basis" fails before, passes after.

## D1 (my tables): REAL where mine, FIXED
- Credit column: see A13.
- Cost tile "slip $3,…" (/results/3049a2d80a9c, RunDetail KpiStrip): Stat's sub line is `truncate` (common, not mine);
  KpiStrip now passes each sub as a block that wraps. Before cut=true, after cut=false (kpi.mjs).
- Coverage table: it is on the Data page (premium-seller 05-coverage.png), not in my files: not touched.

## B3: a total row under the trade list. REAL, FIXED
Change: TradeTotal under the list (data-testid trades-total / trades-total-net): with no choice made, "All 672 trades, the
result's own total" and the server's net after costs (bt.costs.net, else figures.net_pnl); with one position chosen, that
position's own line of the view (bt.positions trades/net_pnl). Any other choice (outcome, exit kind, rule, date) has no
server total, so the row keeps every trade's total and says "every trade of the result, not only the rows shown"; the page
sums nothing. On /r/1e1507d6e0e5: "-$7,371.32", the lead's own figure. Check "B3 ..." fails before, passes after.

## D3: round once. REAL, FIXED (page part); the start date is the server's
Reproduced on /r/f9ccaf26a786: year table "2025 ... 71.3%", server sentence "(71.2% profitable)". Root cause: 171/240 =
71.25 exactly; Python formats an exact tie to the even digit (71.2), JS toFixed takes it up (71.3). Change: format.ts
fixedLikeServer/pctLikeServer (Python's rule: exact binary value, exact tie to even; checked on 12 values incl. 71.25,
0.15, 0.25, 70.75, -0.25, 2.5/0dp, 0.125/2dp: identical to Python f"{x:.Nf}"); every percentage in BacktestView uses it.
Check "D3 ..." fails before, passes after.
"from 18 Jan 2024" (first session of the period, not the first trade) is in answer.lead, written by plan/insight.py
_answer_backtest: patch below for the words engineer. Histogram bin-edge labels: charts/Histogram.tsx is only imported by
BacktestView, but not reached tonight.

## Stored results affected
None: no figure, trade or count changes; words and layout only. No affected.py entry.

## NOT done
- D3 histogram axis labels (bin edges); A13 "credit summary / stop count by side" (server data; not in my key's list).
- Peak/trough dates on the tile wait for the server fields (patch 2).
- No browser spec run or edited (lead's instruction); the browser-test engineer has the list below.

## PATCHES FOR OTHERS
1. frontend/src/components/research/BacktestReport.tsx (shell), A7, same badge on a simulated run:
   old:
        <PricingBadge modeled={modeled} />
        <SyntheticBadge on={meta.synthetic} />
   new:
        {/* a run over simulated symbols observed no quotes: only its SIMULATED badge (round r2 A7) */}
        {!meta.synthetic && <PricingBadge modeled={modeled} />}
        <SyntheticBadge on={meta.synthetic} />

2. backend/strata/plan/backtest.py (owner of figures), A6 dates; adds keys only, changes no figure:
   (a) after `def _drawdown(...)` (ends `    return dd, ddp`), add:
def drawdown_dates(equity: list[tuple[str, float]], capital: float | None = None) -> dict:
    """The dates of the largest fall in dollars (the one _drawdown reports): the day of the peak it fell from (None when that
    peak is the starting capital, before the first day), the day of its low, and the first later day back at or above that
    peak (None when the account never got back). The result page prints them under the drawdown tile."""
    peak, peak_d, dd, best = (float(capital) if capital is not None else -math.inf), None, 0.0, None
    for d, v in equity:
        if v > peak:
            peak, peak_d = v, d
        if peak - v > dd:
            dd, best = peak - v, (peak_d, d, peak)
    if best is None:
        return {}
    p, t, level = best
    return {"max_drawdown_peak_date": p, "max_drawdown_trough_date": t,
            "max_drawdown_recovered_date": next((d for d, v in equity if d > t and v >= level), None)}
   (b) in figures():
   old:        "max_drawdown_dollars": dd, "max_drawdown_percent": ddp,
   new:        "max_drawdown_dollars": dd, "max_drawdown_percent": ddp, **drawdown_dates(equity, plan.account.capital),
   (Check that the backtest check near line 1773 and any figures-equality test tolerate the new keys.)

3. backend/strata/plan/insight.py (words), D3 "from 18 Jan 2024" when 18 Jan had no trade, in _answer_backtest:
   old:
    span = f"from {day_words(start)} to {day_words(end)}"
    if not trades:
   new:
    span = f"from {day_words(start)} to {day_words(end)}"
    if trades:
        # the first and last trade, not the period's first session: "from 18 Jan 2024" read wrong when 18 Jan was skipped (r2 D3)
        span = f"from {day_words(min(t['entry_date'] for t in trades))} to {day_words(max(t['entry_date'] for t in trades))}"
    if not trades:

## Browser tests affected (for the browser-test engineer)
- frontend/e2e/zz_w4_result_pages.spec.ts:80-101 ("the price columns explain their sign"): its fixture row has
  entry_price -0.06, exit_price 0.1 on a sold put spread and expects "debit $0.10" (line 101). By the server's convention a
  positive exit net is money received, so the page now reads "credit $0.10" and line 101 fails. Correct the fixture to a
  buy-back: line 90 `exit_price: 0.1` -> `exit_price: -0.1` with the comment "the exit net is signed as the position was
  opened, so a buy-back of a sold spread is negative and is money paid: a debit (round r2 A13)"; lines 100 ("credit $0.06"
  x1) and 101 ("debit $0.10" x1) then hold. Line 99 (title /not their sum/) still holds.
- zz_w4_result_pages.spec.ts:128-129: unaffected (synthetic false). zz_w5_result_pages.spec.ts:128 (signed amounts regex): unaffected
  (price cells carry no +/-). zz_w6_frontend.spec.ts:62-65: unaffected.
- New test ids for new specs: dd-basis (drawdown tile basis), trades-total, trades-total-net. Wide/narrow switch of the
  trade table moved from 860px to 930px of table width (no spec uses a viewport between them; specs use 1480, 1280, 375).
