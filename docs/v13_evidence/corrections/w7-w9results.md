# w9results: the final walk's findings in library.py, plan_api.py and toolkit.py's stale level and page-run path
Engineer key w9results, 11 Dec 10:11-10:22 PST (by `date`). Tree at 67c9ca1 plus others' uncommitted work; I edited only:
backend/strata/plan/library.py, backend/strata/api/plan_api.py, backend/strata/plan/toolkit.py (with_stale_level; `_run`, `_store`,
`_reused`, `_answer`: the page-run path), two existing tests, two new test files. Sandbox: `sandbox/w9results` (clone of final-verify),
server on :8862 (started by me, stopped). Git: read only.

## 1. Contract C-E: the same question again from a page stored a copy. REAL, FIXED
- Reproduced in the notes: f33b51e694ad then 923a6edf7263 (equal but id/created/seconds/origin.seq). Root cause: `plan_api._run_from`
  called `toolkit._run(..., again=source)`, and `_run`/`_store` reused a stored identical record only when `again is None`.
- Change: `_run(..., reuse=None)` (None = the old rule: reuse unless this is a run again, so the toolkit's `run_again` after a fetch
  still always calculates); `_run_from` passes `reuse=True`. `_store` takes the same `reuse` for the id-taken case. Nothing of R2-1
  is weakened: `_stored_identical`/`_reusable` are unchanged (a `data_changed_during_run` record is never reused); R2-7's
  `_again_source` still runs first and its `not_linked` sentence is still attached. The reused record's own link is never rewritten;
  the repeat is noted beside it (`.asked.jsonl`) with `run_again_from` and now `by: "page"` (before, a repeat from a page was noted
  without `by`, so the Library's "asked again" would have called it the assistant's).
- Route answer (`/api/plan/run`, both paths): `reused: true`, `reused_note` (the toolkit's sentence) and `reused_created` (when the
  record was made; added by `_answer`). The MCP tools' `reused` string is unchanged.
- Tests (new, tests/test_v13_fix9_results_rerun_and_stale.py): `test_the_same_changed_question_asked_again_from_a_page_returns_the_stored_record_and_stores_no_copy`,
  `test_running_an_unchanged_current_result_again_from_its_page_gives_its_own_id` (RunAgain.tsx's "same id: nothing changed"),
  guards `test_the_toolkits_run_again_after_a_fetch_still_calculates_beside_the_old_record`,
  `test_a_record_made_on_data_that_changed_during_its_run_is_not_reused_by_a_page`. Against the committed toolkit.py/plan_api.py
  (scratch copy w9results_headcheck): the first two FAIL (new id 23c12ce2fab5 != dd6358531333 etc.), guards pass.
- Seen fixed on the sandbox server: the f33b plan with run_again_from f482a0fc0c81, twice: 12.9 s, new a1520f618065 (49 files), then
  0.29 s, same a1520f618065, `reused: true`, 49 files (no copy). Unchanged plan with run_again_from = its own id: same id, reused.
  (The first ask did not return f33b because my toolkit.py edit changes the code fingerprint, so older records are not reused; by
  design, R2-9.)

## 2. Contract C-C: "a correction made since applies" on three results with no correction. REAL, FIXED
- Root cause: `with_stale_level` gave "affected" when sessions were stored after an open period. Now precedence affected (a named
  correction) > "data" (sessions stored after, no correction) > "older".
- Tests: new `test_stale_level_is_data_when_only_sessions_were_stored_after_it_and_affected_wins_over_data` (FAILS on the committed
  code: 'affected' == 'data'). Two existing assertions updated to the contract, each with a comment: test_v13_fix7_assistant2_r2.py
  (`added["level"] == "data"`), test_v13_rs_results.py (`"level": "data"`).
- Seen fixed (server): 227b22a85533, 848575d1b2e7, 1cc5435f8541 -> level "data" (reasons: no engine version; 4 sessions stored after);
  6af032d47cd7 stays "affected" (named correction).

## 3. Contract C-D: older runs flagged on their page but not in the Library. REAL, FIXED
- Root cause: `_db_entries` gave run entries no `stale`. Now `_run_stale(id)`: `affected.notices` of the run's result.json (the same
  function on the same file as /api/runs/<id>), `{"engine", "current", "reasons": notices, "can_rerun": False, "level": "affected"}`
  exactly when notices is non-empty, else None; memo per file (size, mtime_ns).
- Seen fixed: sandbox: 269 runs, 147 with `stale` (the verifier's 147); compared with `load_result(id)["notices"]` for all 269:
  0 mismatches (122 runs have no result.json: no stale, as their page has no notice). /api/lib/entries?kind=run: 147 of 269.
- Cost (the lead's 50 ms bound): in process, a cold `_db_entries` 5 ms -> 186 ms (parsing 147 result.json files, 23 MB; a partial
  parse is not exact: "equity" occurs several times per file). Server measurements, each with a fresh start, with w9-libwarm's patch
  applied to scratch copies (base = committed library.py + libwarm; mine = my library.py + libwarm):
  warm-up on, first listing 4 s after start: base 12.7 / 18.0 ms, mine 20.6 / 29.1 ms (+8 to +11 ms); second listing +2 ms.
  Warm-up off (STRATA_LIBRARY_WARM=0), first listing: base 1.31 / 0.96 s, mine 1.21 / 1.10 s (noise; in process +~180 ms).
  So: within the bound once w9-libwarm is applied (its warm-up fills my memo through `_all`); WITHOUT libwarm the first cold listing
  pays about +180 ms. If the lead does not apply libwarm, drop the one line `"stale": _run_stale(str(r["id"])),` in `_db_entries`
  (the rest is then unused) and the C-D test file part.
- Tests (new, tests/test_v13_fix9_results_library.py): `test_an_older_run_whose_page_says_it_may_be_out_of_date_carries_stale_in_the_library_and_a_current_one_does_not`,
  `test_an_older_run_with_no_stored_result_has_no_stale`: both FAIL on committed library.py (KeyError 'stale').
- libwarm's patch still applies on top of my library.py (dry run and real run on a scratch copy: both hunks succeed, offset 55).

## 4. Page results grouped by the browser session. REAL, FIXED
- Root cause: `_group_all` grouped a page-made result by `origin.session` (the browser session), so unrelated page results shared
  a group titled after the first. Now a study/backtest with `origin.by == "page"` goes with the result it was run again from: up its
  chain of page results to the first; if that one was run again from a result of a conversation or assistant session, into that
  group; if from a result grouped by time (whose label says "each within 30 minutes" and "where they came from was not recorded",
  neither true of it), into a group of its own `r<that result's id>`; with no parent, alone (`r<own id>`). GROUP_ID accepts "r".
- Seen fixed (sandbox `_all`): f482a0fc0c81, f33b51e694ad, 923a6edf7263 -> r86c630f46065 "Made by you, from a page of this website:
  Strategy A, gross (no commission, no slippage)" (3); 763d2ccf9ab8 (the SPY first-candle study) -> r9728d814db29 alone; the two
  6af0 reruns -> the conversation of 6af032d47cd7. `group("r86c630f46065")` answers.
- Test: `test_results_made_from_a_page_are_grouped_with_the_result_they_were_run_again_from_not_by_the_browser_session`: FAILS on the
  committed code ('sbrowser1' == 'r000000000001').

## 5. CHECK ONLY: 6af032d47cd7 "2.4 points higher than the 53.2%" vs "a difference of 2.3 points or more"
- Both are composed when read, not stored. The headline sentence is insight.py (`_gap_words`, from the two figures as shown:
  55.6 - 53.2 = 2.4). The chance sentence is the PAGE: frontend/src/pages/v12/StudyView.tsx line ~277 uses the stored unrounded
  `difference_points` (2.3109 -> "2.3"). Not my file: patch for w9respages below (makes it the shown-figure difference, as insight).

## Stored results affected
None: no figure, trade or count of any stored result changes (levels, Library flags, grouping and reuse only). No affected.py entry.

## NOT done
- C-D without libwarm costs ~+180 ms on the first cold listing (see 3).
- A page-run reused record that was made from ANOTHER source keeps its own link (its page does not link to the result it was asked
  again from this time; the repeat is noted beside it with run_again_from). By the contract (no rewrite of a stored record).
- I did not run browser specs (no page file touched). Whole backend suite not run (the lead runs it).

## PATCHES FOR OTHERS
frontend/src/pages/v12/StudyView.tsx (w9respages), finding 5:
old:
```
  // a difference between two shown percentages is written from the figures as shown (one decimal each), so that 79.0% and
  // 40.9% never read as "38.0 points" (users r1 #304); a difference the server stored is used as stored
```
new:
```
  // a difference between two shown percentages is written from the figures as shown (one decimal each), so that 79.0% and
  // 40.9% never read as "38.0 points" (users r1 #304); the server's stored difference is not used here, so that one gap is
  // never "2.4 points" in the headline (insight._points) and "2.3 points" in this sentence (final walk, 6af032d47cd7)
```
old:
```
    const d = ok(ago.difference_points) ? ago.difference_points : shownDiff(f.percent, ago.other_percent);
```
new:
```
    const d = shownDiff(f.percent, ago.other_percent);
```

## Browser tests affected
- e2e/zz_w9_respages.spec.ts mocks `reused: true` for /api/plan/run: matches what the route now returns (plus reused_note,
  reused_created). e2e/zz_w8_marks.spec.ts mocks its own `level: "affected"`: unaffected. A spec that relied on a page-made result
  being "Part of" a session group would now see the chain group's label.

## Tests run
22 related files (test_v11_plan_api, test_v12_fill, test_v12_lib_api, test_v12_library, test_v12_shutdown, test_v13_fix4_api_rerun_lineage,
test_v13_fix4_assistant_r1, test_v13_fix4_assistant_w5, test_v13_fix4_futures_page, test_v13_fix4_futures_sides_and_times,
test_v13_fix6_reporting, test_v13_fix7_assistant2_r2, test_v13_fix7_assistant_identity, test_v13_fix7_words_exits,
test_v13_fix8_backend_heads, test_v13_fix8_frontend_views, test_v13_fix9_results_library, test_v13_fix9_results_rerun_and_stale,
test_v13_fix_e_library, test_v13_rs_results, test_v11_toolkit, test_v13_fix7_tools13_review2): 262 passed, 0 skipped. After the last
edit, 8 of them again: 72 passed. `.venv/bin/python -c "import strata.api.app"`: OK.
