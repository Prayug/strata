# w5-assistant: fix round 4, second pass (assistant's instructions, guide, library/insight views, tool answers)

Engineer w5-assistant, 2026-12-11 06:43-07:08 PST. Git read-only. Real data folder and port 8765 untouched. Sandbox
scratchpad/sandbox/assistant-w5 (mk_sandbox.sh --with-library); a read-only COPY of the users-r1 library in scratchpad/w5asst/lib
(only plan_results copied; nothing written to sandbox/users). One server of mine, :8873 (uvicorn, sandbox + scratch build
scratchpad/dist/assistant-w5), stopped. Scratch scripts: scratchpad/w5asst_view.py, scratchpad/w5asst/.

Files changed: backend/strata/plan/{library,insight,toolkit,guide,result}.py, backend/strata/ai/claude_code.py;
tests/test_v13_fix4_assistant_r1.py (3 asserts reworded to the new texts), tests/test_v12_library.py (1 allowed key),
tests/test_v12_insight.py (3 pinned sentences); new tests/test_v13_fix4_assistant_w5.py (12 tests, SYNTHETIC records).

## SPECIFIC items

1a. **`subtitle` on every library entry and result view.** Was: none (ALL 199: the 15:55 and 15:30 pages had identical titles; 240:
   20 identical ES results, no seed shown). Change (library.py): `subtitles()` reads the `parts` of every stored record (kept per file by
   size+mtime; whole map recomputed only when a record file changes: 0.25 s for 41 records, 0.72 s for 136, then 0 s), picks the sibling
   (`_sibling`: same kind, symbol and asset class, the most plan parts with identical text, at least half of this plan's parts; a plan
   that differs preferred to an identical re-run; then nearest in time) and `subtitle_between` writes what THIS plan does that the
   sibling's does not, " · "-joined, at most 4 phrases + "and N more": "exit 15:30", "slippage 1 cent a share", "5 contracts",
   "commission $0.65 a contract", "no stop", "every session (no condition)", "random direction (seed 5): a baseline, not a rule" (a
   futures coin-flip plan always says this first), else the first clause of the plan part's own words; "" without a sibling; "the same
   plan as <id>, run again" when nothing differs. Futures records (parts keyed "part") are included. Entries from the old runs table
   carry "". Seen on the users-r1 copy: 54923080e316 "exit 15:30"; 0f9ab7145a29 "random direction (seed 5): a baseline, not a rule";
   ae700de28a4e "stop out when buying it back costs twice the credit received"; 95c1862bad42 "no stop". Tests: sibling choice and
   phrasing, seed phrase.
1b. **`exit_reasons` on the backtest view**: `backtest.exit_reasons = [{reason, label, count}]`, most frequent first, the stored
   `exit_reason` of each trade counted as it is (labels: time_exit "planned closing time", stop_loss "stop", profit_target "profit
   target", trailing_stop, underlying_target/stop, dte_exit, max_hold, settlement reasons...; an unknown code is shown with spaces).
   Trade rows keep `exit_reason` and `exit_rule` (first pass). The page (BacktestView.tsx:405) already reads `exit_reasons`. Test.
   Note: every one of the 15,102 stored trades in the sandbox library has exit_reason "time_exit" (none of those plans has a stop).
2. **compare_results `page`**: "/compare?ids=a,b,..." for backtests (Compare.tsx reads `ids` from the query, 2 to 12, as compare_results
   allows); a study comparison has no comparison page, so `page` is null and `pages` lists each "/r/<id>". run_study / run_backtest /
   run_backtests answers and get_result now carry `page` "/r/<id>" (not on a withheld brief: it gives no figure to quote and its shape
   is pinned). Instructions point 5: "Every figure you quote must be on a page you link: a result's `page`, or compare_results' `page`
   for a comparison." (ALL 53, 190, 202, 207, 213: figures quoted that no page shows.) Instructions 4,782 B (< 5 KB; tool list
   unchanged). Replay: st.py compare_results 573f04b44c79 + 8a011e379612 -> "page": "/compare?ids=573f04b44c79,8a011e379612".
3. **A no-trade run is not withheld (ALL 297; 211/212 for options records).** Root cause: status "empty" (every check passed, no
   trade) failed `insight.confirmed`, so `_base_view`, `insight.answer` and `insight.backtest` took the withheld branch. Change:
   `insight.no_result(rec)` (status "empty" and no failed check); the view goes through the confirmed path with `status: "confirmed"`
   and `empty: true`; the answer reads "The rule made no trade from 19 Nov 2024 to 19 Nov 2024: all 16 entry moments were skipped:
   16 because the chosen contract had not traded in the five minutes before the entry." (`skipped_words`, from entries.skipped); the
   findings hold one "No trade was made" with the same reasons; an empty study answers with its headline. `confirmed()` itself is
   unchanged (compare, breakeven and recost still refuse an empty run). Seen: /r/6997bf7d3490 on :8873 (scratch build) shows that lead
   and "What to be careful about: No trade was made ..." instead of "withheld" (screenshot scratchpad/w5asst/empty_page.png). Tests:
   the empty view, and an empty run with a failed check stays withheld.
4. **Investor question (record high, recovery)**: kept the first pass's honest refusal (a running all-history maximum and a recovery
   episode would be a new value in schema, study.py and recheck.py, written twice, plus render/validate: not safe in this window beside
   the engine engineer). Change: the guide now gives the nearest page's address, /encyclopedia/drawdown-recovery (it exists, "Market
   behaviour"; it too uses the one-year high), so the answer can link it under the new rule. Counts beside shares: instructions point 5.

## Patches of the first pass applied (old text checked against the file)
- shell PATCH 1 (ai/claude_code.py, both places): offline notice in words a beginner can act on. Test (source text).
- studypage 1 (insight.py): each MeasureView has `groups` [{label, figure}] and `difference` (stored). Seen: 848575d1b2e7 two groups
  with intervals [52.33, 57.55] / [50.4, 55.76], p 0.328. Test.
- studypage 2 (library.bars): `day` {open, high, low, close} from the daily record; a pre-minute session no longer 404s when only the
  daily bar exists. Seen: SPY 2008-10-10 -> 0 bars, previous close 90.7, day {86.76, 93.94, 83.58, 88.5}. Test (synthetic store).
- studypage 3 (result.notes): an outcome spanning 2+ sessions says "The 95% ranges come from whole blocks of sessions ...; no p-value
  is given where neighbouring sessions share the outcome" instead of the independence sentence (#209). New records only. Test.
- studypage 4: `difference.test` named in the view from the stored `method`: "two-proportion z-test (two-sided)", "Fisher's exact test
  (two-sided)", "Welch's t-test (two-sided)" (all three checked two-sided in stats.py); null when no p-value is given. Test.
- studypage 5 (#195): "A second measure on the same sessions, how often the close is above the price 5 minutes after the open, came to
  54.0% (1,470 of 2,720): 3.1 points higher." (48f1880a8146 replayed). test_v12_insight updated.
- backtestpage C = 1b above; backtestpage D: EXIT_LABELS on_time "at the planned time" -> "on time" (a stopped trade on time is not
  "at the planned time"; A3). test_v12_insight updated.
- account 3 (guide account topic): "Lead with account_pass_rate's `answer` sentence ...; `decided_subset` counts only the starts both
  readings agree on" (field name corrected from the patch's `decided`: the output's key is decided_subset).

## Other items fixed
- Lead's decision, rank 14 / ALL 41: a backtest whose slippage averaged more than 0 and under one cent a share gets the finding
  "Slippage smaller than a tick": "The slippage charged averaged $0.004 a share ($0.40 a contract of 100 shares), less than the one-cent
  tick these options trade in; real fills are usually worse; see the break-even cost." (page "What to be careful about" and the
  assistant's `analysis` both read insight.backtest). Seen on fefd04af4946 (users-r1 copy): $0.004. Default unchanged. Test.

## Judged not mine / rejected
- ALL 211/212 (futures ES studies 2a5e419bd784, bc9d1c0c483c, status "empty"): a futures record's view is FT.library_view (tools13);
  `_base_view` returns it before my change. Patch note below.
- ALL 201/224 headline of a coin-flip run: the headline is written by futures code (tools13); the subtitle now says it is a baseline.
- ALL 43, 52: answer choices on futures/account results (tools13 / account).

## NOT done
- A recorded drawdown-from-record-high measure and recovery time (item 4): refused honestly, as above.
- docs: no PLAN_*.md of mine describes ResultView fields (PLAN_BACKTEST.md does; not mine): fields listed below for its owner.
- ALL 194/204/217/237 (headline does not answer the question asked), 214, 227: not reached. ALL 185 (weekday bars without counts)
  is the page's: the server's by_weekday / by_year rows already carry k and n (insight.split_by_date).
- Each new test was written to fail on the old code by construction (missing function/key or old text); I did not re-run them on a
  reverted copy.

## Tests (cwd backend/, -o addopts="", POLARS_MAX_THREADS=2)
- tests/test_v13_fix4_assistant_w5.py: 12 passed.
- Final related run, 29 files (w5, fix4_r1, v12_library, v12_insight, v11_toolkit, v12_tools, v12_compare, v11_mcp, v13_rs_results,
  fix_e_{library,toolkit,figures}, v12_lib_api, v11_posteval_withheld, v13_int_b, v11_toolagent, v11_guide, v13_account_tools,
  v12_plan_execution, v12_ask_api, fix3_stats_{overlap,any,pairs}, v13_int_tools, v11_heldout_tool, v11_plan_cli, v11_study,
  v12_claude_code, fix_b_study_significance): 773 passed. (Earlier, under load, test_v11_plan_cli's lease test failed once and passed
  alone and in the final run: timing.) `python -c "import strata.api.app"`: ok.

## New fields (for the page engineers)
- every library entry and ResultView: `subtitle` (string, "" when no sibling).
- ResultView: `empty` (true for a confirmed run in which nothing qualified; then status is "confirmed", answer.lead says why).
- ResultView.backtest: `exit_reasons` [{reason, label, count}].
- MeasureView: `groups` [{label, figure}] | null, `difference` {between, difference_points | difference_of_means, p_value,
  p_value_withheld?, method, test} | null.
- /api/lib/bars: `day` {open, high, low, close} | null.
- tool answers: `page` ("/r/<id>"; compare_results "/compare?ids=..." or null with `pages`).

## PATCHES FOR OTHERS
1. backtestpage, frontend/src/pages/v12/BacktestView.tsx, BacktestBody: a view with `empty: true` still has `backtest.figures` of an
   empty run, so TopFigures prints "$0.00 largest fall from a peak (max drawdown), 0.0% of the account" (seen on /r/6997bf7d3490). Suggest:
   `if ((view as any).empty) return <div data-testid="backtest-view"><StaleNote stale={view.stale} /><CarefulSection bt={bt} /><SkippedSection bt={bt} /></div>;`
   right after the `if (!bt)` line. Also add `empty?: boolean; subtitle?: string` to ResultView in api.ts and show `subtitle` under the
   title on the result page and library rows.
2. tools13, strata/futures/tools.py `library_view` (and its brief): a futures record with status "empty" (2a5e419bd784: "On 0 qualifying
   dates ... n/a") is shown as withheld/unconfirmed (ALL 211/212). Use `strata.plan.insight.no_result(rec)` to show it as a confirmed
   answer of "no qualifying date", with the reason in the lead rather than in the assumptions.
3. owner of docs/PLAN_BACKTEST.md: list the new view fields above (subtitle, empty, exit_reasons) where ResultView is described.

## Browser tests affected
- zz_w4_result_pages.spec.ts, zz_w5_result_pages.spec.ts: route-served views; `exit_reasons` items now also carry `label`; the on_time
  label is now "on time". No assertion of theirs I found pins the old server text.
- zz_v13_studypage.spec.ts, zz_v13_studypage_w5.spec.ts: the server now sends `groups`/`difference`(+`test`) and `day` for real.
- None of the specs pins the offline notice or "A second measure on the same sessions came to" (grep).
