# w2 U3: futures pages (/futures and FuturesResult)

## Files (all mine; nothing else edited; git untouched)
- backend/strata/futures/web.py (new): overview (instruments, sessions, stored series with quality findings in words and
  front-month trade-date counts, sample state, what the data can and cannot support), load_sample (needs confirm=true, goes
  through providers.ingest_scout_files, additive), preview_import / commit_import (preview reads into a throwaway MarketStore in
  a temp dir, so the user's store is untouched; the file waits in <data>/imports/pending/<token>.* and is committed exactly as
  previewed; pending files older than a day are removed), result_page (one stored futures record for its page: trades with entry
  and exit in exchange time (Chicago for CME/CBOT) and New York time, points, ticks, dollars, costs, MFE/MAE, trades grouped by
  entry session and weekday, rolls, bounds, equity; study: figures, intervals, baseline, left-out counts and examples, rows up
  to 5,000), bars (the candles of one trade date of the result's own series, through tools.bars).
- backend/strata/api/futures_api.py (filled): GET /api/futures/overview, POST /api/futures/sample/load {confirm},
  POST /api/futures/import/preview (multipart), POST /api/futures/import/commit {token}, GET /api/futures/results/{rid},
  GET /api/futures/results/{rid}/bars?date=YYYY-MM-DD[&minutes=].
- frontend/src/pages/v13/Futures.tsx, FuturesResult.tsx (default exports; FuturesResult takes `view`, uses view.id, falls back
  to the route's :id; it renders inside Result.tsx's <Page>).
- frontend/src/pages/v13/futures/: api.ts (hooks, keys "v13-futures"), ClockStrip.tsx, ImportForm.tsx, DaySheet.tsx,
  BacktestPage.tsx, StudyPage.tsx, common.tsx, futures.css (only layout the V12 classes lack; colours are the v8 variables).
- backend/tests/test_v13_futures_api.py (new, 11 tests, synthetic bars labelled SYNTHETIC, temp data dir).
- frontend/e2e/zz_v13_futures.spec.ts (new, 2 tests) — NOT RUN (see below).

## What I ran and what it printed
- `pytest -q tests/test_v13_futures_api.py`: 11 passed (last run after the final edit).
- `pytest -q tests/test_v13_futures_plan_tools.py tests/test_v13_futures_data_store.py`: 2 FAILED in test_v13_futures_data_store.py
  (test_providers_make_no_request_when_offline: OFFLINE regex; test_cnbc_answer_is_parsed...: 'CnbcFutures' has no attribute
  'http'). Those come from providers.py, which another engineer is changing right now (git shows it modified); I did not touch it.
- `pnpm typecheck`: clean (last run after removing the dev harness).
- Sandbox u3-futures-pages (with library). /futures screenshot BEFORE loading: lead "No futures bars are stored yet ... a sample
  collected on 11 December 2026 is waiting". I copied the scout parquet files into <sandbox>/imports/futures_sample and loaded
  them THROUGH THE ROUTE: without confirm -> 400 "Nothing was loaded: loading the sample needs an explicit confirmation";
  with confirm -> {"datasets_written":47,"new":47,"updated":0} in 0.5 s.
- Ran f4/demo.py plans (copy at scratchpad/u3/demo.py, sandbox assert changed) through strata.futures.tools.run: all confirmed:
  cfa217793b02 (NQ random 06:30 PT: 66 trades, net -$8,952; optimistic -$2,927), 66d3ee1795c0, 706def326abb (first passage
  34.6%), db2e6d807f69, d1990869e9eb (sessions), dbe017d6fffe, 7f6ec0572604, b557c438a149 (ES). Same figures as F4's report.
- Screenshots looked at and fixed (scratchpad/u3/): v12_result.png (reference), futures_before.png, futures_after.png, bt.png
  (backtest page), bt_sheet.png (trade 1 opened: candles of 10 Sep 2026 with entry, exit, stop, target), study_fp.png (first
  passage), study_sessions.png, import_preview.png (a CSV of the raw RTY 5m scout file, Chicago times: preview shows 23,378 bars,
  179 trade dates, busiest NY hour 15:00, 22% back-month bars, 62 break bars, 112 outside-week bars; NOT committed).
  Fixes made after looking: prose kept to the reading column; duplicate NY times removed on the clock strip; series table ordered
  intraday contracts first; study prices showed 1 decimal (29,767.3 for 29,767.25) -> 2 decimals; intervals now written in words
  under the chart (the chart alone hid them); "low/high" lede only when such columns exist; source line in the day sheet quieter.
- Because /api/lib/results/{id} still fails for futures (below), I viewed FuturesResult through a temporary dev-only harness page
  under src/pages/v13/futures/devharness/ on the vite dev server; it is DELETED.
- Engine servers 8824 and vite 8825 are stopped.

## Effect on stored results
None. No stored result is changed; the real data folder was never touched. In the sandbox: 47 futures datasets added, 8 futures
results stored, one pending import file (sandbox only).

## NOT done / not verified
- /r/:id does NOT show a futures result yet: GET /api/lib/results/<futures id> answers 500 (KeyError 'entry_date' in
  strata/plan/insight.py via library._base_view, which treats a futures record as an options backtest). FuturesResult itself works
  (seen through the harness). Needs the lib hook (patch 2).
- The futures router is NOT included in strata/api/app.py, so /futures in the real app shows the error sentence (patch 1). For my
  sandbox I used scratchpad/u3/serve.py, which includes the router ahead of the page fallback.
- e2e spec not run: it needs the router in app.py and a build (pnpm build is forbidden; a scratch build + E2E_DIST would still hit
  the missing router).
- In the vite dev setup a browser POST is refused by cross_site_guard (Origin localhost:8825 != Host); I ran the engine with
  STRATA_CORS_ORIGINS=http://localhost:8825 to check the import flow in the browser. In the app (same origin) this does not arise.
  "Load the sample" was exercised by POST with curl, and the confirm step in the browser was not clicked through.
- The example questions open a conversation only when Claude Code is chosen and ready; otherwise they say so. Not exercised
  (no assistant in the sandbox).
- by_session groups trades by the named session their ENTRY falls in (Asia, London, NY morning, NY afternoon, else "outside");
  this is my regrouping of stored trades, not an engine figure. Sums are pinned by a test.
- "About 63 front-month sessions" in the sample sentence is the brief's wording; the loaded data counts 67 trade dates from
  2026-09-10 for NQZ2026/ESZ2026 (the page's other numbers come from the store).

## PATCHES FOR OTHERS
1. backend/strata/api/app.py (owner of app.py): include the futures router before `mount_frontend` (after the desktop router):
   old: `app.include_router(desktop_router)  # V12.1: what the Mac application and the Status page ask`
   new: same line, then
   ```
   from strata.api.futures_api import router as futures_router  # noqa: E402

   app.include_router(futures_router)  # V13: the futures pages (/futures and a futures result)
   ```
   Reason: the brief said it is included; it is not (grep finds no futures_api in app.py), so every /api/futures route 404s.
2. backend/strata/plan/library.py (library hook owner), in `_base_view`, right after `base = {...}`:
   ```
   if rec.get("asset_class") == "future":
       from strata.futures import tools as FT
       return {**base, **FT.library_view(rec)}
   ```
   Reason: result_view of a futures record raises KeyError 'entry_date' (insight.py) -> 500, so Result.tsx never reaches
   FuturesResult. FuturesResult needs only `id` and `asset_class: "future"` from the view; it reads the rest from
   /api/futures/results/{id}. Cards and entries of futures results may need the same branch.
3. backend/tests/test_v13_futures_data_store.py / strata/futures/providers.py (whoever is changing providers.py): two tests now
   fail (offline regex; CnbcFutures.http missing).
