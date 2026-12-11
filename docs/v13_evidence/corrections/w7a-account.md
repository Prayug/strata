# w7 account: review 2 S2-1 and S2-2 (engineer "account", 2026-12-11 08:04-08:13 PST by `date`)

Git read-only. Real data folder and port 8765 untouched. Nothing built into frontend/dist: builds went to
$S/dist/account-w7 (the fix) and $S/dist/account-w7-old (the committed account page, for the fails-without-the-fix run).
Servers I started: sandbox server :8872 on $S/sandbox/account-w7 (pid 43987, stopped), Playwright servers :8871 and :8873
(throw-away seeded folders, stopped by Playwright). Browser runs were on tree snapshots ($S/w7acc-snap.sh, a copy of
$S/e2e-w6-snap2.sh with my dist and port) so other engineers' saves could not trip CODE_CHANGED.

Files changed: backend/strata/api/account_api.py, frontend/src/pages/v13/Account.tsx, frontend/src/pages/v13/account/api.ts,
frontend/src/pages/v13/account/account.css, docs/ACCOUNT.md, frontend/e2e/zz_v13_account.spec.ts (two tests added, comment
"w7-account"), new backend/tests/test_v13_fix7_account_rulesets.py.

## S2-1 (high): an unreadable rule_sets.json was wiped by the next save. REAL.
- Reproduced: the reviewer's ruleset_repro.sh, as given, shows `_load()` returning {} on a ValueError, and save_rule_set /
  delete_rule_set then writing the whole dict. Read in the code at cb69adb: account_api.py:103-125.
- Root cause: `_load()` treated "the file is missing" and "the file exists but cannot be read" the same way (both {}), and the write
  paths trusted it. A JSON list or a non-dict entry also read as {} (a non-dict entry would have raised a 500 in the list route).
- Change: `_load()` raises a new `Unreadable(path, why)` when the file exists but is not text, not valid JSON (with line and column),
  or not rule sets by name (top level not a dict, or any entry not a dict). A missing file, or one holding only whitespace, holds no
  rule sets (nothing in it to lose). GET /rule-sets returns `saved: []` plus `unreadable: <sentence naming the full path and why>`
  (the examples are still listed). PUT and DELETE refuse with HTTP 409 "Nothing was saved/deleted: the file of your saved rule sets,
  <path>, cannot be read (<why>). Writing to it would replace it and lose the rule sets in it, so it is left as it is. Repair the
  file, or move it out of the data folder to start a new one." I chose refusing over moving the file aside: nothing is touched.
  Page: shows `unreadable` as a Problem under "Start from" (testid account-rulesets-unreadable); a 409 on save is shown without the
  "Correct the fields named here" advice (no field is wrong; testid account-save-error); a failed delete is now shown at all
  (account-delete-error; before, a delete error was silent). docs/ACCOUNT.md says it.
- Test: tests/test_v13_fix7_account_rulesets.py (8 tests: save refused + file byte-identical + no temp file left, for a trailing
  comma, a JSON list, a non-dict entry, non-UTF-8 bytes; delete refused + file unchanged; the list names the file and the line; a
  missing or empty file still starts fine; a readable file keeps every other set). FAILS WITHOUT THE FIX: run on a copy of
  backend/ with HEAD's account_api.py: 7 failed (the last, a control, passes on both). With the fix: 8 passed.
  Browser: zz_v13_account.spec.ts "an unreadable rule sets file is named, and saving into it is refused with the file left as it
  was": fails on the committed page + committed account_api.py (run old1: element not found), passes with the fix.
- Seen fixed: the reviewer's ruleset_repro.sh against my sandbox server (:8872): the PUT got 409 with the sentence above, and the file
  afterwards held the two sets and the stray comma exactly as before; GET named the file ("not valid JSON at line 2, column 139");
  DELETE "My 50K" got 409. On the page (drive.mjs) the sentence is shown under "Start from".

## S2-2 (medium): a Size that is not a number ran size 1, and the address recorded the text. REAL.
- Reproduced: the reviewer's drive_size.out (size "1,5" ran size 1 and wrote `size=1%2C5`); read in the code: Account.tsx `go`
  sent `Number.isFinite(k) ? k : 1` and wrote `String(size).trim() || "1"`; the link path sent Number("1,5") = NaN (JSON null) and
  only the server's refusal stopped it; Monte Carlo then took `ran.size` = NaN.
- Change (Account.tsx): `readSize(text)`: the trimmed box as a number, finite and above 0, else null. `go` runs nothing when it is
  null, says beside the box (testid account-size-problem, role=alert, aria-invalid on the input) "The size is not a number above
  zero, so nothing was run. Write it as a plain number with a point for decimals, for example 1.5.", and clears any earlier answer
  so none stays under a refused question. No fallback to 1. The address after a run carries `String(k)`, the number that ran.
  A link whose size is present but not a number fills the form, shows the same sentence beside the box and runs nothing; a link
  without a size still runs the backtest's own size 1 (documented default, not a fallback). The upper bound (1,000) stays the
  server's check (its 422 says so under the Run button). docs/ACCOUNT.md says it.
- Test: zz_v13_account.spec.ts "a size that is not a number runs nothing and says so; the address carries the size that ran"
  ("1,5", "", "0", "-2", "two" each run nothing, no answer, no size in the address; " 1.5 " runs, the page says "the size 1.5
  multiplies that", the address has size=1.5; a link with size=1%2C5 runs nothing, keeps "1,5" in the box, no server error).
  FAILS WITHOUT THE FIX (run old1 on the committed page: element account-size-problem not found). Passes with the fix.
- Seen fixed: $S/w7acc-shot.mjs on the sandbox server, backtest 12c8f11b3093: after "1,5" the sentence is beside the box, no answer,
  address unchanged ($S/w7acc-size-section.png); the reviewer's steps then with "1.5": answered, address `...&size=1.5`; the link
  with size=1%2C5: problem shown, box "1,5", no answer, no error. No console errors, no failed requests.

## Tests run
- backend: tests/test_v13_fix7_account_rulesets.py + every test_v13_account_*.py + test_v13_fix3/fix4_account_*.py: 122 passed.
- `.venv/bin/python -c "import strata.api.app"`: ok. `pnpm typecheck`: clean (after the last edit).
- browser (scratch build $S/dist/account-w7, snapshot, PW_CHANNEL=chrome, E2E_PORT 8871): zz_v13_account.spec.ts +
  zz_v13_shell.spec.ts: 10 passed (run3, log $S/w7acc-run3.log). run1 had my own wrong expectation ("1.50"; the page prints
  num(1.5, 2) = "1.5"), corrected in the spec before run2/run3. Fails-without-the-fix run: $S/w7acc-old1.log (2 failed).

## Stored results affected
None. Saved rule sets and the page's size input; no figure, trade or count of a stored result changes (pass rates are not stored).
No entry for plan/affected.py.

## NOT done
- The reviewer's "minor, same lines": a PUT to an existing rule set name replaces it without confirmation. Not assigned by the
  lead; unchanged.
- An unreadable file is refused, not moved aside: the user repairs or moves it themselves (the sentence says how).

## PATCHES FOR OTHERS
None.

## Browser tests affected
frontend/e2e/zz_v13_account.spec.ts: two tests added (comments "w7-account (review 2 S2-1/S2-2)"); the four existing tests unchanged
and passing. zz_v13_shell.spec.ts (navigates to /account): unchanged, passing.
