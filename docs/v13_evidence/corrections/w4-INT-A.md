# w4 INT-A: ledger of every requested patch from waves 2 and 3, and its fate

Integration engineer INT-A, 2026-12-11 05:47-06:05 PST. Locked (not touched): RS-results files (plan/toolkit.py, plan/result.py,
plan/library.py, plan/affected.py, api/lib_api.py, api/results.py, api/app.py, mcp_server.py, tests/test_v11_toolkit.py,
tests/test_v13_rs_*) and PERF-engine files (engine/**, plan/backtest.py, plan/audit.py, plan/prices.py, plan/worker.py, bench*.py,
tests/test_v13_perf_*). Locked patches are copied exactly into PENDING_LOCKED.md. Git untouched; real data folder and 8765 untouched.

Fates: APPLIED (checked against the code as it is now, then applied), ALREADY (someone applied it), REJECTED (reason), PENDING
(locked file -> PENDING_LOCKED.md), LEAD (an orchestration step or a decision, not a code patch).

| # | asked by | file | patch | fate |
|---|---|---|---|---|
| 1 | w2-ED 1 | backend/strata/config.py | ENGINE_VERSION 7.2.0 -> 7.2.1 | APPLIED, with a history comment. plan/affected.py already held three "7.2.1" Fix entries waiting for it (settlement in cents, print age, VIX age); settlement/print-age/benchmark/statistics results changed. Every stored result of an older engine now reads "may be out of date" (that is the staleness contract). |
| 2 | w2-ED 2 | backend/strata/analytics/metrics.py | benchmark_return and series_payload base = close before the first session | APPLIED as a shared `_bench_base` (engine.py stores `benchmark_prev_close`; falls back to the first close for older frames). |
| 3 | w2-ED 3 | backend/strata/plan/insight.py | older_trade age wording (bar-end age, trade up to 60 s older) | APPLIED; tests/test_v12_insight.py's pinned sentence updated with a comment naming recompute-backtests-2. |
| 4 | w2-ED 4 | tests/test_v11_posteval_withheld.py | 3 failures | APPLIED as a test update: the withheld brief now carries `stale`/`stale_next` (V13 staleness contract, no figures); added to the allowed keys with a comment. |
| 5 | w2-INT A | backend/strata/plan/__main__.py | guide topics futures/account; futures_backtest -> run_backtest; print `sample` | APPLIED (`python -m strata.plan guide futures` prints the futures guide). |
| 6 | w2-INT B, w2-U3 3 | tests/test_v13_futures_data_store.py | 2 tests that fetched from CNBC | APPLIED, product side kept: providers.py refuses every CNBC fetch/ingest (CNBC_NOT_FETCHED). The offline test now expects the terms refusal; the parse test keeps its parse/contract asserts and pins that fetch AND ingest refuse with STRATA_OFFLINE unset while socket.connect is patched to fail (no connection attempted). Renamed `..._but_cnbc_is_never_fetched`. |
| 7 | w2-INT C | backend/strata/api/account_api.py `_example_paths` | trades through `AT._path_of` (futures adapter) | APPLIED; seen working on /account for a futures backtest (66 starts) and an options backtest. |
| 8 | w2-INT D, w2-U5 1 | backend/strata/api/plan_api.py | futures_backtest -> run_backtest | APPLIED (dedup); POST /api/plan/run of a futures_backtest stored e69f53bd224b (confirmed) in my sandbox. |
| 9 | w2-INT E, w2-U3 2, w2-U5 2 | plan/library.py (+insight) | futures record view / asset_class in `_base_view` | PENDING (library.py locked); lib_api's `_futures_view` workaround already makes /r/<futures id> work (seen). |
| 10 | w2-INT F | backend/strata/ai/toolagent.py | NOT_OFFERED += "lab" | REJECTED for tonight (optional, a design choice): removing it from the offered list does not stop a model that names it (only RUNS are intercepted), so it would not give the protection asked for; a dispatch-level refusal is the real fix. Left for the owner. |
| 11 | w2-INT G | backend/strata/futures/web.py (run.py) | short-history threshold 60 -> 250 | APPLIED to web.py by importing run.SHORT_HISTORY_DATES (run.py was already 250 from FX-futures F7). |
| 12 | w2-INT H | docs/FUTURES.md line 10, docs/FUTURES_DESIGN.md class CnbcFutures | CNBC collected once, never fetched | APPLIED; FUTURES.md line 12/33 already said 2026-09-10 (ALREADY). |
| 13 | w2-M P1 | backend/strata/api/jobs.py `_worker` | refuse when code on disk is not the server's | APPLIED (code_check is `same` when no fingerprint is set, so tests and hand-started workers are unaffected; test_v13_fix_d_jobs passes). Behaviour of the refusal itself not run. |
| 14 | w2-M P2 | backend/strata/mcp_server.py | mcp install advice + code_check refusal | PENDING (locked). |
| 15 | w2-M P3 | backend/strata/ai/claude_code.py write_mcp_config | pass STRATA_ENGINE_CODE in the server's env | APPLIED. |
| 16 | w2-M P4 | backend/strata/ai/claude_code.py status() | not ready without mcp | APPLIED (mcp is installed in the venv, so nothing changes here; test_v12_claude_code, test_v121_claude pass). |
| 17 | w2-M P5 | scripts/setup.sh | --allow-existing, extras mcp,ml | APPLIED (extras exist in pyproject; not run). |
| 18 | w2-M P6 | README | Check for Updates paragraph | NOT APPLIED (optional; no time). |
| 19 | w2-M P7 | backend/strata/cli.py | `serve` refuses a missing named data folder | APPLIED; test_v121_server.py 46 passed after it. |
| 20 | w2-M P8 | backend/strata/api/launch.py | code fingerprint in cache keys | LEAD (a trade-off: every code change misses every cache once). Not applied. |
| 21 | w2-R2 1 | frontend/src/pages/v12/StudyView.tsx | 3+ groups spread sentence | APPLIED (their patch file applied cleanly with `patch`). |
| 22 | w2-R2 2 | frontend/src/pages/v12/BacktestView.tsx | break-even under "Where did the money go?" | APPLIED; seen on /r/43c08969200c (gross run): the break-even sentence follows the no-costs lede. |
| 23 | w2-R2 3 | backend/strata/plan/backtest.py `_headline` | zero-cost headline | PENDING (locked, PERF-engine). |
| 24 | w2-R2 4 | docs/PLAN_CALCULATION.md section 2 + table rows | holes | APPLIED. |
| 25 | w2-U0 1 | plan/library.py `_study_card` | value_kind on card histograms | PENDING (locked). |
| 26 | w2-U0 2 | api/app.py candles | UTC midnight | ALREADY (calendar.timegm). |
| 27 | w2-U0 3 | frontend/src/pages/v12/Result.tsx | StaleNote in the withheld block | APPLIED. |
| 28 | w2-U2 1 | orchestrator | write lab calendars after copying the record | LEAD. |
| 29 | w2-U2 2 | tests/test_v13_lab_registry.py | 3 failures | ALREADY (FX-lab updated them; 23 pass). |
| 30 | w2-U3 1 | api/app.py | include futures router | ALREADY. |
| 31 | w2-U4 1 | frontend/src/components/Shell.tsx | nav entry for /account | ALREADY ("Account rules", key c). |
| 32 | w2-U4 2 | BacktestView.tsx | link to /account?result=id | ALREADY (data-testid bt-account-rules); /account?result=<id> preselects the backtest (seen). |
| 33 | w2-U5 3 | FuturesResult.tsx | no page of its own | ALREADY (it renders inside Result's Page). |
| 34 | w3-FX-account 1 | backend/strata/futures/tools.py account_path | carry entry_trade_date | APPLIED. |
| 35 | w3-FX-account 2 | /account page (frontend/src/pages/v13/account/*), account/passrate.py | show the new fields | APPLIED: passrate `path.trades_spanning_days` (new field, from Path.spanning_days); Outcome.tsx says the one-sided bound when `resamples == 0` (seen: "It is not a point: every resolved start failed ...") and a limits line for spanning trades. Monte Carlo `history.sessions_*` not shown separately (the assumptions list already says what was drawn). |
| 36 | w3-FX-futures P1-P8 | tests/test_v13_futures_engine_cases.py, tests/test_v13_futures_studies_families.py | conventions corrected by F2, F3, F4, F8 | APPLIED exactly as written (each comment names the finding); both files pass. |
| 37 | w3-FX-futures P9 | backend/strata/futures/types.py | LEFT_OUT += path_incomplete | APPLIED. |
| 38 | w3-FX-futures P10 | frontend/src/pages/v13/futures/StudyPage.tsx | withheld driftless baseline text | APPLIED. |
| 39 | w3-FX-lab 1 | backend/strata/api/lab_api.py `can_spend` | offer the holdout only when validation passed | APPLIED, written to mirror investigate's own refusal (d["development"]["id"], validation_passed, holdout_spent); test_v13_lab_app_api passes. |
| 40 | w3-FX-lab 2 | orchestrator | merge + reclassify team registries | LEAD. |
| 41 | w3-FX-stats 1 | tests/test_v13_fix_b_study_significance.py | interval method wording (S3) | APPLIED. |
| 42 | w3-FX-stats 2 | tests/test_v13_fix_c1_baseline.py | any with an unknown part (S4) | APPLIED (renamed as given). |
| 43 | w3-FX-stats 3 | plan/result.py | `method` beside p_value (S8) | PENDING (locked). |
| 44 | w3-FX-stats 4 | plan/toolkit.py compare_results | study p-value withheld; pair fields (S5) | PENDING (locked). |
| 45 | w3-FX-stats 5 | StudyView.tsx | chance gate from insight; range too narrow | APPLIED. |
| 46 | w3-FX-stats 6 | frontend/src/pages/v12/api.ts Pair | nullable interval/t/p, lag/method/withheld | APPLIED. |
| 47 | w3-FX-stats 7 | frontend/src/pages/results/RunDetail.tsx, components/research/BacktestReport.tsx | "no s.e.: trades overlap" | APPLIED (not seen in a browser: no legacy run in my sandbox exercised it). |
| 48 | w3-FX-stats 8 | docs/PLAN_CALCULATION.md section 6 | evaluable/selected rule | APPLIED. |
| 49 | w3-FX-stats 9 | plan/affected.py | sentences and 7.2.1 entries | PENDING (locked). |
| 50 | INT-A (found) | frontend/src/pages/v12/ui.tsx staleWords | the engine sentence was said twice on every stale result ("It was calculated by engine 7.1.0; the engine is now 7.2.1. It was calculated by engine 7.1.0; the current engine is 7.2.1.") | APPLIED: the server reason that restates the versions is dropped when the page already says them (seen fixed on /r/09541381a8ba). |
| 51 | INT-A (found) | tests/test_v12_library.py | withheld view digits test failed on `stale` | APPLIED as a test update: `stale` (engine versions, sessions stored since; no result figure) added to the allowed keys with a comment. |
| 52 | INT-A (found) | tests/test_v13_fix_e_toolkit.py (2), tests/test_v12_tools.py (1) | fail on toolkit.py's in-progress state | PENDING (listed in PENDING_LOCKED.md section 7; not changed). |

## Tests (cwd backend/, one file at a time unless noted)
- All 83 tests/test_v13_*.py except rs_/perf_, file by file: 82 files pass; test_v13_fix_e_toolkit.py fails 2 (toolkit.py in progress, listed).
- Older files named by the reports or touching what I changed: test_v11_plan_api, test_v121_claude, test_v121_desktop, test_v12_ask_api,
  test_v12_claude_code, test_v12_fill, test_v11_toolagent, test_v12_insight, test_v11_posteval_withheld, test_v121_server (46),
  test_v11_mcp, test_data_research_opt, test_v12_compare: pass. test_v12_library: passes after item 51. test_v12_tools: 1 failure
  (run_again id differs on unchanged data; toolkit.py, locked; FX-stats saw it before my changes).
- `python -c "import strata.api.app"`: imports. `pnpm typecheck`: clean (run after the last frontend edit).
- Not run: frontend e2e specs (zz_v13_*), vitest, the whole backend suite (rules).

## Pages seen (sandbox inta-pages with library, server on 8850 with STRATA_FRONTEND_DIST=scratchpad/dist/inta, stopped after)
/, /futures (after loading the sample through POST /api/futures/sample/load confirm=true: 47 datasets), /r/e69f53bd224b (futures
backtest), /r/3ebbc4f86afa (futures study), /r/43c08969200c (gross options backtest), /r/09541381a8ba (study, outcome over 6
sessions), /account?result=<both> with Run it, /discover (no lab record in the sandbox: its empty state). No console errors, no
failed requests. Screenshots: scratchpad/shots/inta/*.png.
