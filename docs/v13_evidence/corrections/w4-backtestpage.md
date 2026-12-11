# w4-backtestpage: options backtest result pages (round r1 fixes)

Files changed (mine only): frontend/src/pages/results/{Results,RunDetail}.tsx, new frontend/src/pages/results/ResultBoundary.tsx,
frontend/src/pages/v12/{BacktestView,TradeSheet}.tsx, new test frontend/e2e/zz_w4_result_pages.spec.ts.
Sandbox: $S/sandbox/backtestpage-w4 (--with-library); scratch build $S/dist/w4-backtestpage; server on :8846 (stopped).

## 1. #181 / triage A5: put credit spread backtest crashed /results/b164f14ef208 (blocker): FIXED
- Wrong: "Unexpected Application Error! Cannot read properties of undefined (reading 'metrics')". I reproduced it on the
  sandbox with drive.mjs ($S/w4bp/s1.json): same text and stack.
- Root cause: GET /api/runs/b164f14ef208 returns status "done", message "complete", summary.outcome "needs_decision"
  (the research run stopped to ask: 0 of 1,498 sessions had intraday bid/ask quotes) and NO result. The server sends it that
  way on purpose (app.py run_get: "a research run that stopped to ask has no result by design"). RunDetail assumed every
  done backtest has `result` and read `res.metrics` on undefined.
- Change: RunDetail `hasResult(r)`; a done run without a result opens `NoResult`: says it stopped before any trade was simulated
  and has no figures, "Why it stopped:" with the server's decision.reason, the choices it offered (as information, with the
  plain note that this page cannot make the choice), the record's own error ("interrupted: server restarted ..."), a link to
  the raw record (/api/runs/<id>) and back to the list. The failed-run view also gets the raw-record link. The run list now
  tags such a row "NO RESULT: STOPPED TO ASK" and shows "—" instead of an empty " → " period.
- Second line of defence: ResultBoundary (class error boundary) wraps /results/:id (Results.tsx) and BacktestView (/r/:id
  backtests): if drawing throws, it says "This page could not show result <id>", what failed, and links the raw record
  (/api/runs/<id> or /api/lib/results/<id>) and the list/library. It shows no figure.
- Tests: e2e "a backtest that stopped to ask opens as a page that says it has no result, and why"; "the run list marks a run
  that stopped to ask ..."; "a stored record of an unexpected shape shows what failed and the raw record ...". Synthetic
  stand-in records via page.route, shaped like the stored one.
- Seen fixed: drive.mjs on the real sandbox record b164f14ef208 now shows the page with the reason and choices; no console errors.

## 2. #186 / A5: legacy page badge "OBSERVED QUOTES" on a run filled from trade prints: FIXED
- Root cause: RunDetail passed only `modeled` to PricingBadge, so every non-modeled run got "OBSERVED QUOTES"; meta.pricing is
  "trades" for 36bee31938cd. The Data quality row also said "observed historical quotes".
- Change: PriceBasisBadge in RunDetail: pricing "trades" -> "HISTORICAL OPTIONS · TRADE PRINTS (NO BID/ASK)"; data quality row
  "recorded option trades (no bid/ask)".
- Test: e2e "a run filled on trade prints is badged as such and its flags are words". Seen on sandbox /results/36bee31938cd.

## 3. #247 / A5: trade flags are code words (Trades tab of /results): FIXED
- Change: FLAG_WORDS for every flag the engine writes (grep of flags.append/add in strata/engine), unknown ones with underscores
  as spaces; the raw codes stay in the cell's title. Test: same e2e as item 2.

## 4. Triage A3 (page part) / #226 #238 #279 #289 #262: stops and targets labelled "at the planned time": FIXED on the page
- Root cause (page part): the table's column and the drawer's sentence spoke only of timing (exit_kind "on_time" -> "at the
  planned time"), which reads as "held to the planned exit" on a stopped trade; the row's exit reason was never shown.
- Change: TradeSheet: exit kind "on_time" is written "on time" (EXIT_WORDS, filter button "On time", `exitKindWords`), the drawer
  says "Closed at 10:04, on time (at the minute its exit rule chose), from ..."; `rowExitWords` puts the rule first when the row
  carries `exit_reason` ("Stop, on time", "Profit target, from an earlier trade: ...", "Planned exit time, on time"), REASON_WORDS
  for the engine's reasons. BacktestView: "How were the trades closed?" lede/buttons and the on-time note use the same words.
- The eng engineer has meanwhile added `exit_reason` to library.trade_row (working tree line 1088), so the reason now shows:
  restarted sandbox server, /r/a3284eff6108 rows read "Planned exit time, on time" (34) and "... later than planned" (2).
- Test: e2e "an on-time stop is called on time and named as the stop; ..." (seeded synthetic XYZ backtest, rows given
  exit_reason stop_loss by the route): rows contain "Stop, on time", table has no "at the planned time".

## 5. Triage A4 (page part) / #196 #216 #223 #230 #235: "Price in/out" of a spread: FIXED on the page; root cause is server
- Root cause: plan/library.py `_unit_price` multiplied the side sign by the already signed ratio (sold leg counted +). That is
  now fixed in the working tree by another engineer (`abs(float(l.get("ratio") or 1))`, line 1061); I did not edit it.
- Change (page): `netPrice` in TradeSheet: a multi-leg row's signed net is written "credit $0.06" / "debit $0.10"; a single leg
  keeps the option's own price (its value is unsigned on the server). Column headers carry a title saying what the number is
  (per share, one unit, after slippage, net of the legs, not their sum).
- Test: same e2e as item 4 (a two-leg row with entry -0.06 / exit 0.10 shows "credit $0.06" and "debit $0.10").

## Judged not a defect
- #316 / #336 (4-decimal option prices): the values are fills after percentage slippage (e.g. $0.1552); rounding to cents would
  state a price that was not used. optPrice already shows 2 decimals unless the stored value has more.

## Tests run
- `PW_CHANNEL=chrome E2E_PORT=8847 E2E_DIST=$S/dist/w4-backtestpage pnpm exec playwright test e2e/zz_w4_result_pages.spec.ts`:
  5 passed (9.5 s). Not run against a pre-fix build (no copy of the pre-session working tree); the crash itself was seen on the
  pre-fix build with the same record shape (item 1).
- `pnpm typecheck`: clean. `python -c "import strata.api.app"`: ok. No backend test touched.

## NOT done
- #183 / A2 (stop delayed by a stale wing labelled on time) and #182 / A1 (triggers on slipped prices): engine (rules.py), not mine.
- A3 rest: filter by exit reason and a count per reason in "How were the trades closed?" need the server to send reason counts
  in the backtest view (see patch C). The table shows the reason per row already.
- #252 / #277 (trade-size histogram reads as 23 losers; grey $0 bar): charts/Histogram.tsx is shared with StudyView, Compare,
  futures and account pages, so neither page engineer may edit it; not investigated for lack of time.
- #253 / A5 rest: root route errorElement and a NotFound route in main.tsx (not my file, see patch B).
- #248 (buying-power spike explained as exercise), #246 (slippage size: A14), #276, #280, #281 (audit sentence is server text),
  #314, #324, #328, #333: left.

## PATCHES FOR OTHERS
A. (already applied in the working tree by eng; listed so the orchestrator checks it has a test) backend/strata/plan/library.py
   `_unit_price`: old `* v * float(l.get("ratio") or 1)` new `* v * abs(float(l.get("ratio") or 1))`.
B. shell owner, frontend/src/main.tsx: give the root route an `errorElement` (a page that says the address or page failed, with a
   link home) and add `{ path: "*", element: S(<NotFound />) }` last among the children, so /orders and /research/zzzz no longer
   show React Router's developer page (#253). The result pages have their own ResultBoundary now.
C. eng, backtest view (plan/library.py, the function building `backtest.exit_kinds`): add `exit_reasons: [{reason, count}]`
   (counts of trade["exit_reason"]) so the page can count "373 target, 314 stop" and filter by reason (triage A3). The page
   will need a small follow-up to show it; the per-row reason is already shown.
D. eng/assistant, backend/strata/plan/insight.py line 26: old `"on_time": "at the planned time"` new `"on_time": "on time"`, so
   the tool's how_it_was_closed label and the assistant agree with the page (the page no longer shows this label for on_time).
