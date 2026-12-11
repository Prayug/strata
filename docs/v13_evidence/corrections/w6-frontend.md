# w6-frontend: last integration pass, everything under frontend/src (07:06-07:28 PST)

Files changed by me: frontend/src/pages/v12/{Result.tsx, BacktestView.tsx, TradeSheet.tsx, ui.tsx, api.ts, Compare.tsx, v12.css,
charts/Candles.tsx, charts/TimeSeries.tsx}; frontend/src/pages/v8/Answer.tsx; frontend/src/pages/v13/{FuturesResult.tsx,
futures/common.tsx, futures/DaySheet.tsx, futures/api.ts}; frontend/src/pages/explore/Findings.tsx; frontend/src/pages/data/Readiness.tsx;
new frontend/e2e/zz_w6_frontend.spec.ts. No backend file edited. Never built into frontend/dist (scratch build: $S/dist/front-w6).

## Patches (PATCHES FOR OTHERS of every w5-*.md and the open ones of w4-*.md), checked against the files as they are now
Applied:
- w5-backtestpage R1 (Result.tsx: remove the "Not confirmed" raw-JSON box): applied (old text matched); header comment updated.
- w5-backtestpage R2 (ui.tsx Sheet: focus the scrolling body, #333): applied (falls back to the dialog if the body is missing).
- w5-backtestpage R5 / w4-futures 3 / w5-futures 3 (Candles `priceFormat`): written (the patch had no text): prop `priceFormat`
  (default dollars) used by the axis, price lines, tip and table; futures DaySheet passes `level` (points, "29,477.25").
- w5-lab 1 (/r/<lab id> -> its /discover page, $S/w5_Result.patch): applied as written (old text matched).
- w5-assistant 1 (BacktestView: `view.empty` shows no figures): applied, plus `empty?` on ResultView; the empty view shows the stale
  note, "What was skipped?" and the cautions; no figures, costs, account chart or trade table; the trades are not requested (they 409).
- w5-shell PATCH 1 (Compare legend + toggle title subtitle): applied (helper `subOf`).
- w5-shell PATCH 4 (Findings.tsx "Recorded N times"): applied (the server sends `repeats`).
- w4-shell PATCH 2 (Readiness.tsx Alpaca box neutral when no key): applied (old text matched; `key_stored` is sent by v6/v7 api).
- w6-backend PATCHES 1 and 2 (futures `empty`/`empty_lead`; exit_words, trigger_basis_words, slippage_per_share, types): applied with
  the names of w6-FIELDS.md (FResult gets `empty`, `empty_lead`).
Already done: w5-account 1 (Entry.subtitle in v12/api.ts, also on ResultView/Card/compare items); w4-account 2 (BacktestView link
reads /account?backtest= with the prop-firm wording); w4-assistant 4 (rows carry exit_rule; superseded by exit_words now).
Not mine (e2e of older specs, for the browser-test engineer): w5-account 2 and w4-account 1 (zz_v13_account.spec.ts); the `.fixme`
removals in zz_w5_result_pages.spec.ts asked by R1/R2 (both behaviours now pass in my own spec).
Rejected: none. w4-assistant 5 (StudyView footer prints interval_basis): the backend says the footer is now written another way
(stats.OVERLAP_SPAN, w6-backend "already done"); not touched.

## Items fixed
1. Honesty: Result.tsx no longer draws a withheld result's `unconfirmed` (spec). The older answer view (pages/v8/Answer.tsx, used by the
   lab notebook) printed "The unconfirmed values" lines under Technical details and, for a non-plan answer whose two calculations
   disagree, its figures, charts, story and a figure-bearing headline under "treat the numbers below as unconfirmed": all removed; such an
   answer now says "no figure of this answer is shown" and its headline is replaced when it holds a digit. Futures withheld page: the
   "What exactly was calculated" notes holding a figure and the "(N trades compared, N differences)" are left out. Checked on the sandbox:
   /r/4437cc4c85e9 (withheld backtest) prints no figure; home and library cards say "Not confirmed: ... no figures are shown" only.
   Empty run: /r/6997bf7d3490 shows the lead, "What was skipped?" (16 entry moments, the reason) and the caution; no $0.00 anywhere.
2. Engine 7.2.3 fields (w6-FIELDS.md names): the trade table's "How it was closed" prints the row's `exit_words` (capitalised; the page's
   own wording only for an older server); the drawer prints `exit.note` (the server's late-exit sentence, including the amount beyond the
   stop) and adds nothing; under "Where did the money go?" the page prints `backtest.trigger_basis_words` as given and "Slippage charged on
   the fills averaged $0.0047 a share (0.47 cents), $0.47 a contract." from `slippage_per_share` (seen on 3b9f44c8130f, basis legs). The
   careful-about list shows the server's findings as they come; only the `trigger_basis` finding is left out when the costs section
   already prints the same sentence (the page's existing no-repeat rule, as for `costs`/`break_even`).
3. Shared charts/tables: stray "16 Oct" on the time axis (#324, #328): day labels are dropped when the view spans more than ~120 days
   (TimeSeries, and BacktestView's own EquityChart, which had its own chart: that is where the label was). Seen fixed on /r/3b9f44c8130f
   (screenshots shots/eq-3b9.png before, shots/eq4-3b9.png after). Candles: points format (above); #314: when two marks are closer than a
   label's width the arrows say "in"/"out" and the full labels are written once under the chart (`candles-marks`); #280: the minute table
   marks the entry and exit minutes (a "Mark" column), opens scrolled to the first, and every scrolling table box is focusable
   (role region, aria-label) so PageUp/PageDown work. #333: drawer body focused; PageDown scrolled it 904 px on the sandbox.
4. /r/<lab id> redirect: /r/cand-D-relvol-pair -> /discover?finding=cand-D-relvol-pair on the sandbox (spec too). Subtitles in compare.

## Tests
- `pnpm typecheck`: clean after the last edit. `import strata.api.app`: ok.
- frontend/e2e/zz_w6_frontend.spec.ts (new, 5 tests, synthetic route-served fields): 5 passed on the final scratch build
  (E2E_DIST=$S/dist/front-w6, E2E_PORT=8862, PW_CHANNEL=chrome). I did NOT run them against the code before my changes.
- Related run (same build): zz_v12.spec.ts 7 passed; zz_w5_result_pages.spec.ts 6 passed, 2 skipped (its fixmes), 2 FAILED: both
  expect "Stop, " in rows whose `exit_reason` a stand-in route rewrites; the server now also sends `exit_words` (the real "Planned
  closing time, on time"), which the page shows. See browser tests affected.
- Page tour (scratch build + sandbox $S/sandbox/front-w6 with library, lab registry and futures parquet; tour.mjs, 1440 and 900 px, 21
  addresses each): no page error, no horizontal overflow anywhere. Console errors: /r/2a5e419bd784 500 (backend bug below); /r/<lab id>
  logs the expected 404 of the first lookup before it redirects.

## NOT done
- The futures empty page could not be seen: GET /api/futures/results/2a5e419bd784 answers 500 (patch below). The page code is in.
- Futures candles in points not seen drawn: the sandbox's futures bars are not imported ("NQZ2026 is not stored at 1-minute bars"),
  so the day chart showed only its sentence. Typecheck only.
- #314 not seen on a real crowded trade (fefd04af4946 is not in my sandbox); logic only, and a 3b9f trade drew normal labels.
- `.fixme` removal / wording updates in older specs (browser-test engineer).
- The slippage assumption "in cents a contract beside the percent" (lead rank 14) on the plan/costs line: only the charged average is
  printed (under the costs); the plan's percent line was not found on the backtest page in the time.
Merely unpolished (seen on the tour): compare chart end labels truncated at 900 px ("Common sessions: Stra"); a withheld record's
subtitle reads "... · no legs"; exit_words "Expiration, settled at expiration" repeats itself (server text); the empty run says "16
sessions met the conditions" for 16 entry moments; source line "Claude Code, through the MCP server ... engine 7.2.0" (#325).

## PATCHES FOR OTHERS
1. backend/strata/futures/web.py `result_page` (w6-backend), runtime NameError, every empty futures result answers 500:
   old `    from strata.plan.insight import no_result`
   new `    from strata.plan.insight import no_result\n    from strata.futures import tools`
   (line ~447, just before `if no_result(rec):`; `tools` is imported only inside other functions of the module). Seen at 07:24 on
   /api/futures/results/2a5e419bd784: "NameError: name 'tools' is not defined" at web.py line 452.

## Browser tests affected
- frontend/e2e/zz_w5_result_pages.spec.ts: (a) tests at lines 54 and 78 fail: in `withReasons` set `exit_words` with the stand-in reason,
  e.g. `exit_words: reasonOf(i) === "stop_loss" ? "stop, on time" : "profit target, on time"`; (b) remove `.fixme` from "the trade drawer
  scrolls with the keyboard" and "a withheld backtest shows none of its unconfirmed values" (both behaviours pass in zz_w6_frontend).
- Any spec counting tabbable elements or keyboard focus order on pages with tables: scrolling table boxes are now focusable (tabIndex 0).
- Specs reading the v8 answer's "withheld-technical" / "The unconfirmed values" (grep found none in e2e) or a differs answer's figures.
- zz_v13_futures.spec.ts (DaySheet now passes priceFormat; candle tables gain a "Mark" column when marks exist), zz_v12.spec.ts trade
  inspector (passed), v6.spec.ts:112 expects "BLOCKED, no credentials" (now "optional, not set up" when no key is stored).
- New: frontend/e2e/zz_w6_frontend.spec.ts.
