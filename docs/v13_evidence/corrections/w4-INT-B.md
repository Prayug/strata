# w4 INT-B: second integration pass (the files RS-results held, plus P8 and the dispatch refusal)

Integration engineer INT-B, 2026-12-11 06:03-06:21 PST. Git read-only (status only). Real data folder and port 8765 untouched. Sandbox:
scratchpad/sandbox/intb (mk_sandbox.sh intb --with-library). One server started by me (127.0.0.1:8861, sandbox intb,
STRATA_FRONTEND_DIST=scratchpad/dist/intb built with `pnpm exec vite build --outDir`), stopped at 06:16. No `pnpm build`, nothing written
into frontend/dist. Still locked and untouched: engine/**, plan/backtest.py, plan/audit.py, plan/prices.py, plan/worker.py.

Each patch was checked against the code as it is now (the OLD text matched exactly once) before it was applied.

| # | asked by | file | fate |
|---|---|---|---|
| 1 | PENDING 1 (w2-M P2) | backend/strata/mcp_server.py | APPLIED as written: the uv install advice; `code_check()` before self-test/serving, exit 4 with desktop.CODE_CHANGED. Checked: STRATA_ENGINE_CODE is not stripped by seal_environment (_SECRET does not match it). tests/test_v11_plan_cli.py's install-advice assert (only runs without `mcp`) now expects "uv pip install" and "[mcp,ml]" (macos-app-5, deliberate). |
| 2 | PENDING 2a/2b (FX-stats 9) | backend/strata/plan/affected.py | APPLIED: statistics-5 sentence; entries statistics-review-S1-S3, -S4 (`_any_or_not`, shared where and group wheres), -S8 (`_small_counts_10` on a shared `_min_expected`: smallest expected count of the 2x2 test against the other sessions). Also corrected statistics-6 (`_small_counts`): it now also fires on an expected count under 5 (the 7.2.0 rule), not only min(k, n-k) < 5 (found on 09541381a8ba: k 9 of 22 against 6,727 of 8,520 has expected 4.63, so the exact test already applied in 7.2.0). |
| 3 | PENDING 2c (INT-A) | affected.py `notices` | DECIDED: plan backtests carry no benchmark (plan/backtest.py sets "benchmark": None), so no plan-record entry. Older runs do: 124 of the 152 snapshot result.json carry metrics.benchmark_return, all engines < 7.2.1. `notices()` now says "Its buy-and-hold figure (X%) starts from the first session's close ...; engine 7.2.1 starts it from the close before the first session. The stored figures are not changed." |
| 4 | brief (tonight's other corrections) | affected.py | DECIDED per report: w2-ED settlement/print-age/VIX = the existing three 7.2.1 entries. FX-stats S2/S5 = read-time (comparisons), nothing stored. FX-futures: futures records were tested against nothing but the version sentence; now kind "future" entries: futures-F1 (decided from plan: daily_loss_limit and overnight), futures-F2-F3 (may: level_break / first_passage plans), futures-F4-F12 (may, every futures record of an older engine). FX-account (Monte Carlo calendar rule, overnight spans, 0/100% interval) and FX-lab (BH program-wide, own family p): their outputs are not plan-store records (account runs are calculated on request; the lab has its own registry and `reclassify`), so no FIXES entry; nothing to hang them on in affected.py. |
| 5 | PENDING 4a (U0 1) | backend/strata/plan/library.py `_study_card` | APPLIED: `value_kind` from ms[0] (insight.study_measures carries it). |
| 6 | PENDING 4b (INT E, U3 2, U5 2) | library.py `_base_view` | APPLIED: `asset_class` in base; a futures record returns base + FT.library_view (no KeyError 'entry_date'). lib_api `_futures_view` unchanged and still merges. |
| 7 | PENDING 5 (FX-stats 3) | backend/strata/plan/result.py | APPLIED: `method` beside the three p-values (z / fisher_exact / welch). |
| 8 | PENDING 6 (FX-stats 4) | backend/strata/plan/toolkit.py compare_results | APPLIED all three parts (+ `method: "welch"` on the of_means difference, for consistency with result.py). Reviewer script review/statistics/compare_studies.py on sandbox intb: difference {'percentage_points': -0.7356, 'p_value': None, 'method': 'z', 'p_value_withheld': 'the outcome spans 10 sessions, so neighbouring sessions share most of it and they are not independent draws'}. |
| 9 | w2-RS T1 | tests/test_v13_fix_e_toolkit.py | APPLIED (2 asserts, comments name saved-results / w2-RS): failure patched on `create`; kept question "older engine". |
| 10 | w2-RS T2 | tests/test_v12_library.py | ALREADY (INT-A item 51). |
| 11 | w2-RS T3 | tests/test_v11_posteval_withheld.py | ALREADY (INT-A item 4, as `SHOWN += ("stale", "stale_next")`). |
| 12 | w2-RS T4 | tests/test_v12_tools.py | APPLIED as written (run_again stores a new record beside the old, which stays byte-identical); docstring sentence dropped. |
| 13 | (found) | tests/test_v13_rs_results.py | UPDATED: `test_reasons_come_from_...` pinned "only the version sentence" for a 7.1.0 record with trades; with the engine at 7.2.1 (w2-ED patch 1 / RS C1, deliberate) the 7.2.1 entry recompute-backtests-2 applies as "May be affected" to any record with trades. The assert now expects it when current >= 7.2.1, with a comment. |
| 14 | w2-RS F1 | backend/strata/futures/tools.py | APPLIED: `run()` id = plan_id(node, series fingerprint + "|engine " + ENGINE_VERSION + "|code <fp>"), record carries code_fingerprint; `store_record` uses `create()` and returns the stored record when the id exists (never written over). (The toolkit's own `_run_futures` already did this; tools.run is used by tests and direct callers.) |
| 15 | w2-RS U1 | frontend | Mostly ALREADY (U0: StaleNote under the answer, withheld StaleNote by INT-A, entry marker, RunNotices; run-again button when can_rerun). ADDED: `asked_again` on the result page (Result.tsx AskedAgainNote, api.ts `AskedAgain`), and StaleNote on futures result pages (FuturesResult did not read `stale`). Fixed ui.tsx staleWords saying "not recorded" twice for an unrecorded engine. Seen on sandbox: /r/6655b60daa86 "The same question was asked again once ... 11 Dec 2026, 06:09, Claude Code, through the MCP server: “INT-B proof a, second”"; /r/9c86c59aa60b "This result may be out of date. The engine is now 7.2.1. No engine version was recorded ...". No console errors. |
| 16 | w2-RS W1 | plan/worker.py | PENDING (locked). |
| 17 | w2-M P8 | backend/strata/api/launch.py | APPLIED: `_code()` = "|code <plan/toolkit.code_fingerprint()>" ("" outside a checkout) added to the backtest key, the study key, and (hashed) the research key. Same principle and same fingerprint as plan results. Cost: every calculation-source edit misses every legacy cache once (in a dev tree). |
| 18 | brief 4 (INT-A item 10) | backend/strata/ai/toolagent.py | APPLIED: `_bad_call` refuses a tool that exists but was not offered in words ("The tool 'lab' is not offered to this assistant: <why>. Nothing was run. The tools are: ..."), never passing it to the toolkit; `NOT_OFFERED = ("run_backtests", "lab")` with WHY_NOT_OFFERED. Note: dispatch already refused unoffered names, but as "There is no tool called ..." (untrue for an existing tool). The lab point is dropped from this assistant's instructions by `_without_points_about`. |
| 19 | PENDING 3 (R2 3) | plan/backtest.py `_headline` | STILL PENDING (locked); moved to the top of PENDING_LOCKED.md. OLD text still present (grep 06:20). |

New tests: backend/tests/test_v13_int_b.py (10, SYNTHETIC data): dispatch refusal; tool server exit 4 with the sentence and nothing stored;
compare_results withholds p for shared sessions and for a 5-session outcome; futures create-never-replace; legacy key `_code()`; S8 from the
expected count; S4 any/not; futures records get only futures entries; legacy buy-and-hold notice.

## Proofs (sandbox intb, scripts and outputs in scratchpad/intb/)
- (a) proof_ab.py, same process: first run_backtest of 43c08969200c's plan -> 6655b60daa86 calculated in 3.353 s; second -> 6655b60daa86 reused in
  0.054 s, record + head sha256 unchanged (3d052e3ffe4183a4 / fab69d40e4d4b068), .asked.jsonl written. Fresh process (st.py): reused, 0.91 s
  process wall including start-up, `shasum` of record and head unchanged.
- (b) same script, `strata.config.ENGINE_VERSION = real + "-pretend"` (in-process, no env, config.py untouched): new id 6780c34659c8 (1.18 s),
  old record 6655b60daa86 unchanged, source 43c08969200c unchanged. (The pretend record carries "7.2.1-pretend", parsed as 7.2.1, so stale null.)
- (c) proof_ce.py: 41 records, 82 files hashed before and after: unchanged; stale present on 41/41. Reason counts: 39 no engine recorded, 33
  open-ended with 4 sessions since 2026-12-04, 28 exit kinds not recorded, 28 may ATM, 28 may print age, 17 may part-stored, 4 may
  not-evaluable, 2 engine 7.1.0, 1 statistics-5, 1 statistics-6, 1 S1-S3, 1 S8. By hand:
  9c86c59aa60b (709 trades, 0 with exit_kind, all time_exit, leg strike atm, a "no option data" skip, tested to 2026-12-04, open period):
  reasons = unrecorded, exit kinds, may ATM, may part-stored, may print age, 4 sessions since: all true; no settlement / overlap (true).
  43c08969200c (1 position, ATM, 36 trades on 36 days, same-day exits, no part-stored skip): unrecorded, exit kinds, may ATM, may print age,
  4 sessions since: true; no backtest-engine-1 / statistics-2 (true).
  09541381a8ba (study, 7.1.0, horizon 6, 1 not-evaluable session, 9 of 22 vs 6,727 of 8,520, min expected 4.63, last session 2026-12-10 = last
  stored): engine 7.1.0, may not-evaluable, statistics-5, statistics-6, S1-S3, S8: true; no "sessions since" (true).
- (d) `STRATA_ENGINE_CODE=0123456789abcdef python -m strata.mcp_server --data-dir <sandbox>`: exit 4, stderr "Strata's files changed after its
  engine started, ... Nothing was calculated. Restart Strata (Strata menu, Restart Strata) to use the current code." With the disk fingerprint
  (dc71819f4f4da3ad): --self-test exit 0, {"ok": true}.
- (e) proof_ce.py: get_result stale == /api/lib/results/<id> stale 41/41; list_research (total 43) same stale 41/41; /api/lib/entries same 41/41.

## Tests (cwd backend/, `-o addopts=""`, POLARS_MAX_THREADS=2, one process)
The brief's list (test_v11_toolkit, test_v12_tools, test_v12_library, test_v12_lib_api, test_v12_plan_execution, test_v12_ask_api,
test_v12_compare, test_v11_posteval_withheld, test_v11_mcp, test_v13_rs_*, test_v13_int_*, test_v13_fix_e_*, test_v13_fix3_stats_*,
test_v13_mac_app, test_v121_*, test_v13_futures_*) plus test_v11_plan_cli, test_v11_toolagent, test_v13_fix_d_*, test_v12_insight,
test_v13_account_tools: **966 passed in 121.79s** (after the last change). First run had 1 failure (item 13), fixed as above.
`pnpm typecheck`: clean (after the last frontend edit).

## NOT done
- plan/backtest.py zero-cost headline (PENDING 3) and W1 worker affinity: locked files.
- No affected.py entries for FX-account and FX-lab corrections (not plan-store records; see item 4); R2's 5-of-19 study changes still have no entry
  (RS's note: no decidable test).
- statistics-5 and S1-S3 are both said of a pre-7.2.0 multi-session study (both true; somewhat repetitive).
- compare_results' general `note` still says "a p-value here treats them as independent samples" even when the p-value is withheld.
- Cards (/card) still carry no `stale`; conversation/investigation cards show no staleness.
- Frontend e2e specs and vitest not run; the whole backend suite not run (rules).
