# w6 browser tests (e2e): CI's two failures, the whole suite on a scratch build, specs updated to the corrected behaviour

Engineer "e2e", 2026-12-11 07:28-08:1x PST (by `date`). Git read-only. Real data folder and port 8765 untouched. Nothing built into
frontend/dist: the build is `pnpm exec vite build --outDir $S/dist/e2e-w6 --emptyOutDir` (07:28; no frontend/src file is newer).
Servers started by me: the Playwright web servers on 127.0.0.1:8851 and :8852 (throw-away seeded data folders under the OS temp
folder, made by playwright.config.ts), all stopped (run2's orphaned server, pid 86874, stopped by hand).

## How the suite was run (CI's recipe)
.github/workflows/ci.yml, job e2e: `pnpm e2e` in frontend/ with STRATA_PYTHON set, the built dist, `playwright install chromium`.
playwright.config.ts seeds the throw-away store (`python -m tests.e2e_seed <dir>`), then `strata.cli serve` with STRATA_OFFLINE=1,
STRATA_SECRET_STORE=file, STRATA_MAX_WORKERS=2, STRATA_SCRIPTED_LLM. Here the same, plus: E2E_DIST=$S/dist/e2e-w6, E2E_PORT,
STRATA_NO_DOTENV=1, PW_CHANNEL=chrome (the downloaded headless shell 1255 is not installed here: run1 failed at browser launch for
every test). CI sets CI=true, so it retries a failed test once; locally no retry (failures show at once).

IMPORTANT, why the suite runs on a SNAPSHOT of the tree: run2 (on the working tree) failed every calculating test with "Strata's files
changed after its engine started ... Nothing was calculated" (strata/desktop.py CODE_CHANGED): other engineers were still saving files
under backend/strata (plan/affected.py 07:30:27, futures/web.py 07:27:53, engine/market.py + plan/audit.py 07:23:43, config.py
07:33:57) after the e2e server had started, and the server refuses to calculate with code it did not load. So
`$S/e2e-w6-snap2.sh <name> [specs]` copies backend/ (no .venv) and frontend/{e2e,src,playwright.config.ts,package.json,
tsconfig.json} to `$S/e2e-w6-tree-<name>` (an empty .git folder: the toolkit's code fingerprint is on, as in a CI checkout;
node_modules a link), and runs Playwright there with the repository's venv python (cwd first on sys.path, so the copy's strata is
imported). Logs: $S/e2e-w6-<name>.log; failure artefacts: $S/e2e-w6-results-<name>/.

## Counts
- CI, last push (from the brief): 2 failed, 59 passed.
- run3, whole suite, snapshot 07:32 (131 tests; it already held the two CI fixes and the first round of spec updates):
  108 passed, 10 failed, 13 did not run (serial files after a failure). Failures: v5.spec.ts:26, v6.spec.ts:97,
  zz_v11_states.spec.ts:135 (1c), zz_v121.spec.ts:510, zz_v13_account.spec.ts:44 and :54, zz_v13_futures.spec.ts:17,
  zz_v13_result.spec.ts:47, zz_v13_shell.spec.ts:40, zz_w4_result_pages.spec.ts:81.
- run4 (v5, v6, zz_v13_shell, zz_v13_account; 07:37 snapshot): 14 passed, 1 failed (v5:26), 5 did not run.
- run5 (v5, zz_v11_states, zz_v121; 07:41): 23 passed, 1 failed ((1c)), 4 did not run.
- run6, whole suite, snapshot 07:43 (132 tests: one account test added): 127 passed, 1 failed (zz_v11_states (1c): at the technical
  level `content-answer` is not drawn, so `not.toContainText` on it failed "element not found"), 4 did not run (the rest of that serial
  file). Fixed: the technical-level checks read the withheld answer's own article (`answer`, last), not the page (the notebook's
  first, confirmed run of the same plan shows that same net result above it).
- run7 (zz_v11_states alone, 07:48 snapshot): 7 passed.
- run8, whole suite, snapshot 07:48, every change below: 132 passed, 0 failed, 0 skipped, 0 did not run (5.7 min), EXIT 0.
  Log: $S/e2e-w6-run8.log.

## The two CI failures
1. zz_v11_states.spec.ts (1a): backend/tests/e2e_v11_states.py worked the id out with the formula from before the engine version and
   code fingerprint were part of every id, and relied on a record being written over (records are create-only now, and an identical
   request is answered from the stored record). Changed: the ids come from the toolkit's own functions (`Toolkit._identity` +
   `toolkit._nth_id`); the notebook's record is the LAST stored id of that sequence (found in run3: in (1c)/(1d) the same plan runs a
   second time, the first id is held by the withheld record (1a)/(1b) left, which is not reused, so the notebook's run took the second
   id; taking the first id made `finish` name a result the notebook never ran); that record (and its .head / .asked files) is removed
   from the seeded throw-away folder (the helper still refuses any other folder), and the plan is run again with
   STRATA_NO_RESULT_CACHE=1 and the one failing check, so the toolkit stores the withheld record under the same id. The helper stops
   with a sentence if the id it gets back differs (the data or the code changed meanwhile). Nothing is written by hand.
2. zz_v121.spec.ts beforeAll: the server now takes claude_code.path only for an executable file called claude (app.py
   _check_claude_code_setting, V13 ai-bridge-4). The spec makes a harmless executable `claude` (`#!/bin/sh\nexit 1`) in
   <e2e data dir>/claude-program-gone/, sets it as the path and removes it at once ("the configured program has gone"; helper
   `setGoneProgram`). NO_PROGRAM followed through: line ~254 (the Settings field shows the stored path), ~486 (stored path unchanged);
   the test at ~455 now saves an "other" path that is itself an executable called claude (made in the test, removed in finally), and
   its finally puts the gone program back through `setGoneProgram` (a PUT of a missing path is refused now).

## Other failures, root cause and change (each spec change has a comment naming the correction)
- v5.spec.ts:26 (corrected on purpose, w5-shell #342-#348): the groups `nav-explore/build/validate` and `mode-toggle` moved from the
  removed sidebar into the Tools menu. The test opens the menu; it first waits for the lab's question box to take the focus (it
  autofocuses on mount, and the Radix popover closes when the focus leaves it: run3 saw the menu close after Advanced, run4 saw the
  Advanced button detached while the menu re-closed) and reopens the menu whenever it has closed. Seen, not changed: on /lab the Tools
  menu can close by itself when the lab page re-renders under it (a small product nuisance, not a wrong answer).
- zz_v13_shell.spec.ts:61 (w5-shell): the top bar now has eight items (Ask, Library, Discover, Futures, Account rules, Tools, Data,
  Settings) and at /futures aria-current is on the Futures link, not on Tools.
- zz_v13_shell.spec.ts:40 (w4-shell, r1 triage B4): the futures starting point is shown only when the futures sample is stored, and a
  "long run" line was added: the test reads /api/futures/overview and expects 5 lines/2 page links (CI's fixture store, no futures)
  or 6/3, the third question the calendar-year one.
- v6.spec.ts:97 (w6-frontend): with no key stored the Alpaca heading is "Alpaca: optional, not set up", not "BLOCKED, no credentials".
- zz_v13_account.spec.ts:44, :54 (w4-account wording): "Correct the fields named here"; "Saved as “E2E rules”. Next time, pick it
  under “Start from”." Added w5-account's proposed test of ?backtest=&rules=&size= links (passed in run4).
- zz_v11_states.spec.ts (1c), (1d) (w6-frontend item 1, round r1 triage rank 10): the v8 answer no longer prints a withheld result's
  unconfirmed values under Technical details (there is no withheld-technical / -note any more). The tests now check that at the
  technical level the check's method is shown, withheld-technical is absent, and the hidden values are not in the withheld answer's
  article (`answer`, last) at that level either.
- zz_v13_result.spec.ts:47 (w5-shell lineage): a result run again from the page names its source under "Where did this come from?" in a
  `<dd data-testid="run-again-from">` (Result.tsx:347), the same testid as the date field of the form (RunAgain.tsx:178), so the
  locator was ambiguous. The date field is now looked for inside `run-again-body`, and the test checks the provenance row is there.
- zz_v13_futures.spec.ts:17 (w4-futures): a file described as one contract month must name the month (importers.py:93), and the form's
  default is one contract month, so the file was refused for the month before its columns were read. The test types NQZ2026; the
  refusal is then the missing close column, as the test means.
- zz_w4_result_pages.spec.ts:81 and zz_w5_result_pages.spec.ts:54, :78 (engine 7.2.3, w6-backend/w6-frontend): rows carry the
  server's `exit_words`, which the table prints in place of its own wording. w4: the stand-in drops exit_words, so the page's own
  wording (for a row without them) is what is tested; w5: the stand-in reason is put into exit_words ("stop, on time" /
  "profit target, on time"). zz_w5's two test.fixme ("the trade drawer scrolls with the keyboard", "a withheld backtest shows none of
  its unconfirmed values") are now plain tests (the patches they waited for are applied); both passed in run3.
- zz_v121.spec.ts:510 (test harness race, not a product defect): `changed()` fetched the real /api/desktop and read its body while
  `page.reload()` disposed the response: "apiResponse.json: Response has been disposed" failed the test. The handler now returns
  quietly when the response is gone.

## Product files edited
None. (No defect found in the product that a test exposed; the one nuisance seen, the Tools menu closing on /lab, is reported above.)

## Files edited (all mine by the brief)
backend/tests/e2e_v11_states.py; frontend/e2e/{zz_v121,zz_v11_states,v5,v6,zz_v13_shell,zz_v13_account,zz_v13_result,
zz_v13_futures,zz_w4_result_pages,zz_w5_result_pages}.spec.ts. playwright.config.ts unchanged.

## Other checks
- `pnpm typecheck` (src): clean. All of frontend/e2e/*.ts through tsc with a scratch tsconfig ($S/tsconfig.e2e-w6.json): clean.
- The frontend has no unit-test script (package.json: dev, build, typecheck, preview, e2e); nothing else to run.
- `cd backend && .venv/bin/python -c "import strata.api.app"`: import ok.

## Not done / not run
- The zz_v13_*, zz_w4/w5/w6 specs are untracked files (git status `??`): CI runs them only once they are committed with the rest.
- Not run with CI's own browser (Playwright's chromium headless shell 1255 is not installed here; installing it is a download). No change
  of mine depends on the channel (no channel-specific API, no user agent check).
- CI's retry (CI=true, retries 1) not reproduced: locally every failure counted at once.
- The specs ran on snapshots of the tree (above); a file saved after 07:48 is not in run8.
