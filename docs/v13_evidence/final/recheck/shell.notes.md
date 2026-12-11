# Recheck: shell, run pages, account, data, futures (port 8850, final-check copy) 10:48-11:01 PST

## (1) Run pages /results/<id> (runs.mjs, runs_out.txt, run_*.png)
Kinds in app.db: backtest (done/cancelled/error), challenge (done/error), collector, discovery, experiment, graph, hires, hypothesis, ml, nl_eval, optimization, portfolio, stress, study, alpaca_access.
- Cancelled fcfa8db68605: "This run was cancelled before it finished, at 64%. Nothing was stored: no trades and no figures." db progress 0.6444; results/<id> absent (also for 4c71244e2eaf, 5d2f612269a5, a3116517005a). TRUE.
- Error bd7f0d89bc0f: "Run error: session 2021-12-27 (501/1496)" then "interrupted: server restarted while the job was running". The first line is the progress message (runs.message), not the error. Awkward, pre-existing (RunDetail.tsx:53).
- Discovery 92a0d89346ab: "its result is stored" - API sends result dict, discovery.json stored. TRUE. Optimization 3301e2916e27: "its result is stored ... drawn on its own page" -> /optimize/3301e2916e27. TRUE.
- ML 272d39f5cf89 -> /ml/272d39f5cf89. Graph/hypothesis/stress/challenge -> notebooks /ask/<sid>, sessions exist in sessions table.
- DEFECT (new in fb9a3c5): hires ab5231ac3aa7 / 618e99802154: "It is shown with the backtest it checks, in the notebook that ran that backtest (its Performance tab)." Link -> /results/3e6abeb525b5, which draws ResultView with no fills check (ExecutionCheck is only in pages/lab/Report.tsx, tab "execution", label "Execution", not "Performance"/"Tear sheet"). The target backtest's config has no session, so no notebook is known. The hires.json/hires_resting.json are stored under results/3e6abeb525b5.
- Experiment f9691004bf67: experiment.json + experiment_trades.json stored; GET /api/runs/<id> result = null; page: "No page draws this kind of run by its own address. The raw stored record below holds the run's settings and summary." Not false, but the stored result is not mentioned and not reachable; the shell engineer's item (send graph and experiment results with the run) did not land (graph 677d129a07df result also null).
- Portfolio 6a799d495ad7 drawn in full on /results (SIMULATED, synthetic=1 in db). Study 458173dd6180, backtest 36bee31938cd drawn.

## (2) Offline
- Server env: STRATA_OFFLINE=1. Pressed Data > Readiness > "Re-check without a key". New run 3ee62facd6e7 summary: status offline, requests 0. GOOD.
- DEFECT (new): GET /api/data/access/alpaca after the press: status "offline" but requests = 4 (the 401 answers with ms 281/79/291/78 of run 43368ffa8f23 at 17:52 UTC, before the fix), summary = offline sentence + "BLOCKED: ... every Alpaca endpoint answers 401" + "The addresses ... are accepted by the servers (they answer 401, not 404)". Page: "Alpaca: offline  tested 59m ago", same lines, "Show the sanitized diagnostics (4 requests)". v6_api.py:36-42 prepends the offline sentence to the saved old report.
- Toast in offline mode (code Readiness.tsx:72): "Access test started: read-only requests, nothing is downloaded or bought" - not seen, code shows it is unconditional.
- UNGUARDED (code read, NOT pressed): no STRATA_OFFLINE check on the path of
  /api/data/quickstart (Data, Get free data: yahoo + cboe, no key needed) tasks.py:209 -> sources.quickstart;
  /api/data/marketplace/check (Data, Sources "Live check": yahoo, cboe, yahoo_options, github_eod, dolthub need no key) tasks.py:184 -> bench.benchmark_source;
  /api/data/sources/ingest tasks.py:200; /api/data/ingest tasks.py:231; /api/collector/run (Collector "Run now") tasks.py:133;
  /api/data/alpaca/validate tasks.py:136; /api/data/access/databento (key-guarded only); /api/data/alpaca/test research_api.py:445 (key-guarded only);
  /api/settings/llm/test, /api/ai/evaluation?llm=true. sources.http_get (sources.py:82) has no offline check; only access.py, fill.py, planner.py, pipeline.py, futures/providers.py check it.

## (3) Palette and menus (palette.mjs, palette2.mjs)
- Words "reverse", "candle", "gross", "accuracy", "slippage" each list saved results under Library. "zzqxv": "Nothing here contains every word typed..." GOOD.
- DEFECT (claimed fixed, still wrong): "Optimise", "grid", "logistic", "entry price", "ML: SPY" find neither the optimization run 3301e2916e27 ("Optimise DEMOX 0DTE iron fly (quiet open) (grid, sharpe)") nor the ML run 272d39f5cf89. The palette's runs come from GET /api/runs/search?limit=300 -> research_api.py:431 kind "backtest,study,discovery,portfolio" (276 rows: 172 backtest, 102 study, 1 discovery, 1 portfolio). runPage in Shell.tsx:455 can never receive an optimization or ml run.
- Tools menu: opens with focus on "What the lab tried"; one Escape closes it, focus back on the Tools button. GOOD.
- "g" then "l" from /account (focus on body) -> /library. GOOD. (On / the ask textarea has focus, so g l types into it: expected.)

## (4) Account (acct.mjs, src.mjs, mywalk.py)
- a056957201e7 size 1, $50k, target $3k, EOD trailing $2k, $1k daily stop: page 130 passed / 557 failed / 19 open, 687, 18.9%; 18.4%/21.1%; years 27/202/0, 7/240/0, 96/115/19; open first 6 Nov 2026 last 4 Dec 2026; failed: median 61, middle half 38 to 84, quickest 7, slowest 136; pass: median 51, 33 to 73, 1, 104. My code (mywalk.py, inclusive quartiles) gives every one of these. EQUAL. (Exclusive quartiles would give 84.5 for the failed upper quartile.)
- No target: "survived to the end of the data 115 times and failed 591 times (591 by the drawdown limit) ... no pass rate is given"; years 229/0, 247/0, 115/115; 63, 38-86, 7, 136. EQUAL to mine. No pass-rate sentence; "No interval is given".
- Source: example -> "(source: Strata example ...)"; target edited to 2500 -> "(source: started from the example "Example: 50K evaluation, end-of-day trailing", then changed)"; restored to 3000 -> example source again. GOOD.
- Note: the example now loads Minimum trading days = 5 and no daily loss limit (form readback).

## (5) Futures/home
- Copy already loaded at 10:39 (by another party), so "Load the sample" and the before-load home list could not be seen.
- 50 files under imports/futures_sample; 47 datasets stored (42 cnbc + 4 coinbase + 1 bitstamp); /futures says "47 series". EQUAL. Home: "a short recent sample of NQ, ES, RTY, YM and MYM futures" = stored futures roots. EQUAL.

## (6) Pages by address (timing.mjs, timing2.txt, delay.mjs)
Median of 5 (page's performance.now() when text after the nav first shows): / 115, /library 156, backtest 122, study 142, /discover 115, /futures 92, /account 114 ms. Layout-shift entries: one per load, value 0. Discover shows "Counting what the lab has recorded..." then the figures (no empty flash). With the page chunk delayed 2 s, "Loading" appears at 55-71 ms on all six.

## Not reached
Earlier-day conversation usage line; futures load before/after on this copy; size 5 account figures; (7) list of first-walk fine items beyond what is above.
