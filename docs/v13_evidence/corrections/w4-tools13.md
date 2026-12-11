# w4-tools13: futures, account and lab tools (fix round 4, users r1)

Files edited: backend/strata/futures/tools.py, backend/strata/futures/guide.py, backend/strata/account/tools.py,
backend/strata/lab/tools.py, backend/tests/test_v13_int_tools.py (two pinned wordings), new backend/tests/test_v13_fix4_tools13_users.py.
Not edited: lab/guide.py (nothing in it was wrong). Git untouched. Real data folder untouched.
Sandbox: <scratch>/sandbox/tools13-w4 (mk_sandbox --with-library). I loaded the CNBC sample with
`strata futures import-scout scratchpad/futures_raw`, then imported the mac-novice's own daily file users_r1/mac-novice/ES=F.csv twice:
as `--kind provider_continuous --res 1d` (stored as import/ES.c 1d) and as `--contract ESZ2026 --res 1d`.
Replay inputs and outputs: scratchpad/w4t/.

## Items

### Triage check 6 / A8a, ALL_ISSUES #36 (blocker): a study that asks for the user's import quietly used the CNBC sample
- Reproduced before any change: check_plan and run_study with `"series": {"provider": "import"}` on ES at 5 minutes came back
  `valid: true` and confirmed (result 26abba9d9361). The reading said "contract ESZ2026 from CNBC", and the stored plan's series
  had been rewritten to `{"id": "ESZ2026", "provider": "cnbc"}`.
- Root cause: `futures/store.py:choose` used `series.provider` only when `series.id` was given too. `plan.with_series` then wrote
  the automatic pick into the plan, so the request was lost before any tool could see it.
- Root fix: made in store.py by its owner while I was working (line 310 now raises "no 5-minute bars (or finer) of ES from provider
  'import' are stored ..."). That file is not mine.
- My change (a second guard, in my files): `series_refusal()` and `_asked_series()` in futures/tools.py. `check_plan` and `run`
  compare the plan as written, before parse rewrites it, with what the chooser would read. If they differ, the plan is refused.
  The refusal says what is stored under that provider, says that daily bars cannot be used, and says no other dataset is used in
  their place. The futures guide now says a plan that names a provider or id reads that series or is refused, and must never be
  rerun on the built-in sample without the user's consent.
- Seen fixed: st.py run_study on the same plan returns `{"error": {"kind": "invalid_plan", ... "no 5-minute bars (or finer) of ES
  from provider 'import' are stored; stored from other providers: ESZ2026 (1m), ESZ2026 (5m); daily bars are refused by futures
  plans ..."}}`. Nothing was run. Every brief still names its dataset in `series` {provider, id, res} and in `reading`.
- Test: test_a_plan_naming_a_provider_that_holds_only_daily_bars_is_refused_and_never_run_on_another_dataset. This test also
  passes on the store fix alone, so it pins the behaviour.

### Triage check 7 / A8b: the futures page promised "whole-day studies on the daily series"
- The sentence is already gone: grep finds no "whole-day studies" in strata/ or frontend/src. web.py:149 now lists "studies or
  backtests on the daily series" under what the data cannot do, and Futures.tsx:33 says daily bars are refused. The page's
  engineer removed it. I did not make the tools run daily studies, because each one would need a second, independent
  calculation, and that does not fit in this round. No patch is needed.

### ALL_ISSUES #50, #72 (serious, annoying): the assistant could not tell the user's import from the built-in ES.c
- Root cause: `series_lines` wrote daily series as "ES.c 1997-09-09 to 2026-12-10; ES.c 2026-09-30 to 2026-12-09", with no
  provider and no count.
- Change: `_daily_line` adds the provider, the number of dates and "(the user's own import)".
- Seen fixed: describe_data now prints "... cnbc ES.c 1997-09-09 to 2026-12-10, 7328 dates; import ES.c 2026-09-30 to 2026-12-09,
  51 dates (the user's own import); ...".
- Test: test_daily_series_lines_name_their_provider_so_an_import_is_told_apart.

### A16 (part), ALL_ISSUES #40, #46, #49, #82: the assistant sent desktop users to `strata futures import` in Terminal
- Root cause: the text the model reads said so. That was NOT_STORED_NEEDS in describe_data's futures `data`, and the futures
  guide's "it needs a file import of bars".
- Change: both now name the import form at the bottom of the Futures page, ask for intraday bars (1 to 60 minutes), and say a
  daily file can be stored but not studied.
- Seen fixed: describe_data `data[2]` = "... it needs the user's own file of intraday bars (1 to 60 minutes), imported with the
  import form at the bottom of the Futures page. A file of daily bars can be imported but studies and backtests cannot use it."
- Test: test_the_way_to_import_is_the_futures_page_form_not_a_terminal_command. test_v13_int_tools now checks for the new wording.
- Left: one terminal mention remains, in futures/plan.py's refusal message (patch below).

### ALL_ISSUES #45, #48, #63 (serious): "how many days closed higher" was answered only with percentages
- Root cause: a sessions study's brief carried only `up_days_percent` and `dates`. The rows behind it were not counted.
- Change: `_session_counts()` adds `counts` per window ({dates, closed_higher, closed_lower, unchanged}) to the brief of a
  confirmed sessions study. They are counted from its rows, which both calculations agreed on row for row, with the same rule as
  the percentage (a change above zero).
- Seen fixed: get_result 26abba9d9361 returns `counts: {"rth": {"dates": 64, "closed_higher": 33, "closed_lower": 30, "unchanged": 1}}`,
  and up_days_percent is 51.5625 = 33/64.
- Test: test_a_sessions_study_brief_gives_counts_of_days_that_agree_with_its_percentage.

### ALL_ISSUES #52 (serious): the pass-rate answer did not say that the passes came from one short stretch
- Root cause: account_pass_rate returned the totals only. The per-start outcomes (`starts_by_day`) were left out for size, so the
  model could not see the years.
- Change: the tool asks pass_rate for `per_start`, which uses the same rows as the counts. It summarises them as
  `by_start_year` {year: passed/failed/censored}, adds `passing_starts` {count, first, last, note}, and drops the long per-day list.
- Seen fixed: on stored result 15ffe88f28b2 ("Strategy A (follow first 5-min candle)", $50k, $3k target, $2k EOD trailing):
  by_start_year 2024 55/174/0, 2025 7/240/0, 2026 117/94/19. These add up to the conservative 179 passed, 508 failed, 19 censored.
- Test: test_pass_rate_says_by_start_year_where_its_passes_came_from.

### Brief (b) / A12: lab findings_list reported recorded rows as trials_program; the lab gave links that did not work
- Root cause: `findings_list` used `registry.count()` (rows) where `registry.trials()` (distinct spec hashes) was meant. The lab
  tool also gave no page link, so the assistant wrote `/r/<lab id>`, which says there is no saved result.
- Change: `trials_program` = `registry.trials()`, and `rows_program` = `registry.count()` beside it, as in lab_api.summary().
  Each finding in findings_list and in finding_brief now has `page: /discover?finding=<id>` (that route exists in
  Discover.tsx and FindingView.tsx).
- Test: test_lab_findings_count_distinct_configurations_as_trials_with_rows_beside_and_give_page_links. On a synthetic lab, the
  centre is evaluated on development and on validation, so rows > trials.
- The sandbox lab is empty, so the tool replay prints {total 0, trials_program 0, rows_program 0}.

### ALL_ISSUES #79, #66 (futures part): refusals quoted the checker's field messages
- Change: the futures guide now says to give a refusal in plain trading words, with an example about choosing the side from the
  first candle, and never to quote the checker's field messages. This is guidance only; it does not force the model.

## Brief (c): tool descriptions
- I added 0 bytes to tool descriptions. ACCOUNT_TOOLS and LAB_TOOLS are unchanged; the futures tool descriptions are in
  toolkit.py, which is not mine.
- The tool list from `st.py --instructions` still contains all four required statements: "short sample of index futures",
  "priced from the minis' bars", "No firm's rules are built in." and "holdout is not available to you". I did not repeat the
  byte measurement through a real MCP client because nothing I changed is in the tool list.
- The futures guide went from 796 to 834 words (the limit is 1,500). It is loaded on demand and is not part of the tool list.

## Judged not a defect in my files (one line each)
- #78: account_pass_rate already returns `trading_days_to_fail` (median 73, minimum 7 on the replay above). The answer left it out.
- #42: the futures plan language has no candle-colour direction. That is a missing capability, not a wrong tool; the guide now
  tells the model to say so plainly.
- #58: a running trial count across ordinary backtests is a feature request (lab_api/toolkit), not a tool defect.
- #61: the lab refuses a post-2021 baseline without spending validation. The protocol is designed that way, and it protects the
  holdout.
- #39, #51, #69 ("process failed and printed a traceback"): this is the harness. st.py has no main guard, so spawned workers rerun
  its top level (w2-INT-tools.md says so). It is not the product.
- #62 (an interval for each side) and A17: these are in the study engine and the result page, not in the tools.

## NOT done
- A10: account_simulate / compare_results saving a result with a URL. This needs a store and a page route, outside my files.
- A6: the page and the tool count differently. The tool uses the conservative run. The page's year table (Outcome.tsx) is the
  page engineer's.
- The tools do not run daily futures studies (see check 7).
- I added the new tests after the fixes and did not run them against the old code. Five of the six check keys that did not exist
  before (counts, by_start_year, rows_program/page, the provider in the daily line, the Futures page wording), so they fail on the
  old code by construction. The provider test also passes on the store fix alone.

## Tests run
- tests/test_v13_fix4_tools13_users.py: 6 passed.
- tests/test_v13_int_tools.py, test_v13_futures_plan_tools.py, test_v13_account_tools.py and the new file together: 40 passed.
  After the last guide edit, int_tools + futures_plan_tools + new file: 33 passed.
- tests/test_v13_lab_app_api.py: 2 failed, both expected. They pin the old shape and the defect. Patch below.
- tests/test_v13_fix3_lab_merge.py: passed.
- `python -c "import strata.api.app"`: ok.

## PATCHES FOR OTHERS

1. backend/tests/test_v13_lab_app_api.py (owner of lab_api tests). Reason: findings_list now reports trials as distinct
   configurations, with rows beside them. The old assertion pinned rows as trials.
   - line 38 old: `    assert c.get("/api/lab/findings").json() == {"findings": [], "total": 0, "trials_program": 0}`
     new:          `    assert c.get("/api/lab/findings").json() == {"findings": [], "total": 0, "trials_program": 0, "rows_program": 0}`
   - line 50 old: `    assert out["total"] == 2 and out["trials_program"] == lab.registry.count()`
     new:          `    assert out["total"] == 2 and out["trials_program"] == lab.registry.trials() and out["rows_program"] == lab.registry.count()`

2. backend/strata/futures/plan.py line 157-158 (futures engineer). Reason: the refusal sends app users to a terminal (A16, #40/#46/#49/#82).
   - old: `"or import bars with \`strata futures import\`")]`
   - new: `"or import intraday bars with the import form at the bottom of the Futures page")]`
