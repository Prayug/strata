# w7-futures: last fix pass, futures (R2-5, S2-3)

Read: AGENT_RULES.md, review2/LEAD.md (key "futures": R2-5, S2-3), results/REVIEW.md R2-5, surface/REVIEW.md (S2-3 is the
"suspected, not reproduced" futures import merge). users_r2/LEAD.md does not exist, so there was nothing binding from it.

## R2-5: an older record's trade cut by an evening end of data kept "flat_at". REAL, FIXED
- Reproduced: `review2/results/fut_cut.py` printed `(b) ... -> set() (expected {2})` before the fix.
- Root cause: `web._cut_by_data_end` worked out the flat_at due time as the flat clock on the calendar day of the LAST EXIT in the
  plan's zone. For a trade entered 18:05 New York with flat 09:30, bars ending 23:30 the same evening gave a due time of 09:30 that
  morning, before the end, so the trade was not renamed end_of_data and the older-record notice was missing.
- Change (backend/strata/futures/web.py, new `_flat_due`): the due time is taken the way the engine takes it (engine.time_exit:
  the first trade date from the entry's whose flat bar is at or after the entry bar). With the record's `trade_date` (the engine
  writes the trade date of the exit bar, which for a flat_at exit is the date whose flat moment closed it; it also knows weekends and
  holidays): `sessions.resolve(flat_at, trade_date)`. Without it: the first weekday trade date from `trade_date_of(entry)` whose
  flat moment is at least one bar after the entry. Without either time: the old calendar-day rule (an existing test relies on it).
  This refines the lead's "first such clock time at or after the entry" by one bar, to match the engine exactly.
- Test: tests/test_v13_fix7_futures_cut_and_import.py (3 R2-5 tests: the evening case with and without trade_date; the next-morning
  case still marked and a trade closed at 09:30 not marked; a Friday 10:00 entry with bars ending Sunday 20:00 is due Monday 09:30,
  not Sunday). Against HEAD's web.py in a scratch copy (cp -Rc, PYTHONPATH set to it): the evening and Friday tests FAILED; the
  next-morning test passes on both (a guard).
- Seen fixed: fut_cut.py now prints `(b) ... -> {2} (expected {2})`, (a) still `{1}`.
- Docs: docs/FUTURES_DESIGN.md rule 9 says how older records are renamed and which flat time is used.

## S2-3: an import into a stored dataset id merged without a word. REAL, FIXED
- Reasoned from the code (the reviewer did not run it): `preview_import` imported into a throwaway store and reported the file
  alone; `commit_import` called `import_file` on the real store, whose `write_bars` merges (last copy of a time wins) and replaces
  the descriptor (source_file etc.). Shown real by the new test: a second NQZ2026 file covering the first one's days replaced all of
  its bars; under HEAD the preview carried no `existing` key and the commit stored without asking.
- Change:
  - web.py `preview_import`: reads the file's stored rows from the scratch store, then `_already_stored(dataset, incoming)` returns
    null or {dataset, series_id, res, stored_bars, replaced_bars (stored times the file also has), added_bars, first, last,
    source_file}. The preview answer gains `dataset` and `existing`; the token's meta file gains `dataset` and `file_bars`.
  - web.py `commit_import(token, replace=False)`: if a dataset of that id is stored now (also one stored after the preview) and
    `replace` is not true: 409 "Nothing was stored. NQZ2026 (5m) is already stored from an earlier import: N bars, last from the file
    X; storing this file would replace the stored bars at every time the file also has, ... Read the file again to see how many, then
    confirm ...". A preview token from before this change (no `dataset` in its meta) is refused with 409 "read the file again".
    After a merge the answer carries `merged`: {stored_before, bars_now, added_bars, replaced_bars, previous_source_file}.
  - api/futures_api.py: `Commit.replace: bool = False`, passed through.
  - Page (frontend/src/pages/v13/futures/ImportForm.tsx, api.ts): when the preview has `existing`, a paragraph says the series is
    already stored (bars, last file), how many stored bars would be replaced and how many added, that the series would then be
    described as coming from this file, and how to keep both; a checkbox "Replace those stored bars with this file's"; the store button
    is disabled until it is ticked and is labelled "Store these bars into the stored series". The done line after a merge says
    replaced/added/bars now/held before (the old line "Stored N bars ... from your file" would have shown the merged total as the
    file's).
  - docs/FUTURES.md: a paragraph on merging and the confirmation; the CLI `strata futures import` still merges without asking (an
    explicit command) and the doc says so.
- Tests (same file, 3 S2-3 tests): first import has existing null and stores without confirmation (merged null); a second file of
  NQZ2026 reports stored/replaced/added exactly, is refused 409 with nothing changed, then stored with replace and the merged counts
  equal the preview's; a dataset stored after the preview blocks the earlier token's commit. All three FAILED against HEAD's
  web.py/futures_api.py in the scratch copy (KeyError 'existing').
- Browser: e2e/zz_v13_futures.spec.ts gains "a second file of a stored contract month says what it would replace and stores only
  after the user agrees" (SYNTHETIC 1-minute NQH2027 bars: 60 stored, second file 30 replaced + 30 added, button disabled until the
  box, done line "now holds 90 bars (it held 60)"). Ran the spec on a scratch build (vite build --outDir
  $S/dist/w7-futures; E2E_DIST, E2E_PORT=8861, PW_CHANNEL=chrome): 3 passed. Not run against the old page (it has no
  futures-import-existing element, so the new test cannot pass there; not seen failing).

## Tests run
- backend: tests/test_v13_fix7_futures_cut_and_import.py + test_v13_futures_api.py + test_v13_fix4_futures_sides_and_times.py +
  test_v13_fix4_futures_page.py + test_v13_fix3_futures_review.py + test_v13_fix6_futures_empty_page.py + test_v13_futures_plan_tools.py:
  75 passed. New file against HEAD code: 5 failed, 1 passed (the guard).
- `.venv/bin/python -c "import strata.api.app"`: ok. `pnpm typecheck`: clean.
- e2e zz_v13_futures.spec.ts: 3 passed (server on 8861 was Playwright's own and is stopped).

## Stored results affected
None. R2-5 changes only how a stored record is shown (the page and the assistant's view rename a cut last exit end_of_data and add
the older-record notice); no stored figure, trade or count changes, records are never rewritten. S2-3 changes the import path, not
results. No plan/affected.py entry needed.

## NOT done
- The CLI `strata futures import` (futures/providers.py) still merges without asking; documented, not changed.
- A holiday without bars is not known to the no-trade_date fallback of `_flat_due` (real records carry trade_date, which is exact).
- The new browser test was not seen failing on the old page.

## PATCHES FOR OTHERS
None. (futures/tools.py calls `_cut_by_data_end` and gets the fix without a change.)

## Browser tests affected
frontend/e2e/zz_v13_futures.spec.ts (one test added; the two existing ones unchanged and passing).
