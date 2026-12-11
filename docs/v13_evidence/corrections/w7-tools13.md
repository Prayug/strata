# w7 tools13: review2 findings R2-6, R2-8, R2-9 (2026-12-11, 08:04-08:12)

Files edited: backend/strata/lab/tools.py, backend/strata/lab/guide.py, backend/strata/account/tools.py, backend/strata/futures/tools.py.
New test: backend/tests/test_v13_fix7_tools13_review2.py (11 tests, all SYNTHETIC data).
users_r2 has no LEAD.md; TRIAGE.md does not exist; nothing in w6-e2e.md or the engine2/surface reviews names my files.

## R2-6: the assistant saw the figures of a holdout the user had spent. REAL.
- Reproduced: review2/results/lab_holdout.py (scratch data folder) printed before the fix `holdout: {'id': 'e3', 'trades': 40, 'mean_bp': -7.25, ...}`
  and row `holdout_mean_bp: -7.25`.
- Root cause: lab/tools.py ASSISTANT_ROW kept `holdout_mean_bp`; finding_brief returned `holdout` figures; two more carriers I found while
  fixing: the `reviewer_assessment` text ("Holdout (evaluated once): -7.25 bp, interval [...]", investigate._assessment) and the class
  reason "N trades in the holdout (fewer than M)" (leaderboard.classify).
- Change (lead's rule: the holdout stays unseen by the assistant): `holdout_mean_bp` removed from ASSISTANT_ROW; finding_brief gives
  `holdout`: None (not evaluated) or the words "evaluated once; its figures are shown to the user only, never to the assistant",
  keeps `holdout_status`, rewrites the assessment's holdout sentence and the holdout trade count in a reason without figures. The class
  stays (it is the protocol's verdict; note: a "Rejected" class after a spent holdout still tells the assistant the holdout disagreed).
  The Discover page keeps every figure (lab_api.listing untouched; a test pins it). lab_finding/lab_findings tool descriptions and the
  lab guide's "WHAT TO TELL THE USER" say the holdout's figures are never given to the model (the guide said "the holdout has not been
  seen", false after a spend).
- Tests: test_the_assistant_gets_no_figure_of_a_holdout_the_user_spent, test_a_holdout_trade_count_in_a_class_reason_is_not_given_to_the_assistant
  (both FAIL on the HEAD versions of the three source files, run in a cp -Rc copy), test_the_discover_page_still_shows_the_user_the_holdout_figures
  (passes both: guards the page).
- Seen fixed: lab_holdout.py now prints `lab finding -> holdout: evaluated once; its figures are shown to the user only...` and row
  `holdout_mean_bp: None`.

## R2-8: the Account page address rounded the size. REAL.
- Reproduced: account_page(..., 1.2345678) gave `size=1.23457`, 0.3333333 -> `0.333333`, 2.5e6 -> `2.5e+06` (HEAD copy, test output).
- Root cause: `&size={size:g}` (6 significant digits, exponent form).
- Change: `_exact(size)`: the shortest decimal that reads back as the same float (`repr`), written without exponent through Decimal,
  trailing ".0" dropped. The page reads it with Number() (Account.tsx:68), which takes these forms.
- Test: test_the_account_address_carries_the_size_exactly_as_computed (6 cases; 5 FAIL on HEAD, the 1.0 case passes both).
- Seen fixed: the reviewer's part (2) loop prints 1, 0.3333333, 1.2345678, 2500000.

## R2-9: futures store_record returned a stored record of any status. REAL (test-only path, as the reviewer said).
- Root cause: store_record returned `rs.load(id)` whenever the id was taken, withheld or other code included.
- Change: store_record(rec, results, node=None, key="", store=None) now hands the record to `Toolkit._store` (the production path of
  `_run_futures`), so the reuse rule is the toolkit's one rule (and follows it when the assistant engineer changes `_reusable` for R2-1);
  `run()` passes its node, key and store, so a withheld stored record leads to the plan's next id, as in production. Without a plan
  (node None) and a non-reusable stored record, it is refused (ToolError) instead of handing back the wrong record.
- Tests: test_a_withheld_stored_futures_record_is_never_returned_for_a_new_calculation (withheld first run, then a confirmed run is stored
  under another id, a third ask reuses the confirmed one) and test_a_futures_record_of_other_code_is_not_returned_by_store_record: both FAIL on HEAD.

## Tests run
- New file on HEAD sources (copy): 9 failed, 2 passed. With the fix: 11 passed.
- Related files (account_tools, futures_plan_tools, int_tools, fix4_tools13_users, fix4_tools13_w5, fix3_lab_protocol, fix6_reporting,
  futures_api, int_b, lab_app_api, lab_app_investigation, lab_registry, fix7_tools13_review2): 150 passed, 1 failed: test_v13_int_b.py::
  test_a_futures_record_is_created_never_written_over_and_the_stored_one_is_returned, because its record names no code fingerprint, so by
  the toolkit's rule it may not be reused. With the patch below applied in a scratch copy: test_v13_int_b.py 10 passed.
- `import strata.api.app`: ok.

## Stored results affected
None: no figure, trade or count of a stored result changes (R2-6 changes what the assistant is told, R2-8 an address, R2-9 a test-only
store path). No affected.py entry.

## NOT done
- The class of a finding whose holdout was spent still reflects the holdout's verdict to the assistant (by design: it is the result).
- R2-6's other option (record in the registry that holdout figures were visible when an investigation began) not done: with the
  figures hidden it is not needed.

## PATCHES FOR OTHERS
1. tests/test_v13_int_b.py (not mine; needed now: it fails with the R2-9 fix). Verified in a copy.
   OLD:
```
    rec = {"result_id": "0123456789ab", "kind": "backtest", "asset_class": "future", "status": "confirmed", "question": "first", "symbol": "NQ"}
    got = FT.store_record(dict(rec), tmp_path)
```
   NEW:
```
    # the record names the code that calculated it: store_record follows the toolkit's reuse rule (V13 fix7, review2 R2-9), and a
    # record of other code is never handed back for this one
    rec = {"result_id": "0123456789ab", "kind": "backtest", "asset_class": "future", "status": "confirmed", "question": "first", "symbol": "NQ",
           "code_fingerprint": T.code_fingerprint()}
    got = FT.store_record(dict(rec), tmp_path)
```
2. backend/strata/plan/toolkit.py ("assistant" engineer), the `lab` tool description, so its words match the code exactly (optional; the
   current words are now true for figures):
   OLD: `every configuration counted; the holdout is not available to you). `
   NEW: `every configuration counted; the holdout's figures are never given to you: only the user spends it, on the findings page). `

## Browser tests affected
None (no page changed; the Account page already reads `size` with Number()).
