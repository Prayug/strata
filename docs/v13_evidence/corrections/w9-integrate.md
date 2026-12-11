# w9 integrator: the last pass's patches for others, and the whole browser suite

2026-12-11 10:25-10:34 PST (by `date`). Nothing under backend/ edited, created or deleted (the backend suite was running). Git read-only.
Never built into frontend/dist (its index.html is still 08:59). Real data folder and port 8765 untouched.

## Part 1: patches applied (all six, exactly as written; every old text was there)
1. frontend/src/pages/v12/StudyView.tsx (fixes/w7-w9results.md, finding 5): the chance sentence on the sessions left out now uses
   `shownDiff(f.percent, ago.other_percent)` (the figures as shown, one rounding), never the server's stored `difference_points`, so it
   says the same gap as the headline; comment updated. APPLIED.
2. frontend/src/pages/v12/charts/Candles.tsx (fixes/w7-w9respages.md, 1): the room each side of the plot is half the widest marker label
   (3.25 px a character + 8, at least 70 px, at most a quarter of the plot) instead of a fixed 70 px, so the session chart's note
   "09:35 price = close of the 09:34 bar" is not clipped. Checked: with no finite marker it falls back to 70 (Math.max(70) of an empty
   spread), and plotW - 2*half >= plotW/2 > 0. APPLIED.
3. frontend/src/pages/v12/ResultCard.tsx (fixes/w7-w9respages.md, 2): the conversation card uses staleLevel3/staleLine3 (C-C: level
   "data" for a result whose only cause is new sessions). Both exist in format.ts. APPLIED.
4. frontend/src/pages/v13/futures/api.ts (fixes/w7-w9shell.md, 1): `files_note?: string | null` in the sample-load answer type. APPLIED.
5. frontend/src/pages/v13/Futures.tsx (fixes/w7-w9shell.md, 2): SampleDone prints `files_note` after the datasets sentence. APPLIED.
6. backend/strata/api/app.py (fixes/w7-w9shell.md, 3): NOT applied, as the brief says (not tonight; and backend is frozen this run).

Type check: `cd frontend && pnpm typecheck` clean (tsc printed nothing, exit 0). The e2e specs through tsc with
$S/tsconfig.e2e-w6.json: clean, before and after the spec change.

## Part 2: the whole browser suite
Script: <scratch>/e2e-w9-final.sh <name> = w8's e2e-w8-snap.sh with its own names, one change:
the scratch build is made FROM THE COPY (vite build --outDir $S/dist/w9f-<name>, the tree's src/index.html/public/vite.config.ts), so the
pages served are exactly the copied src. Tree $S/e2e-w9f-tree-<name>, log $S/e2e-w9f-<name>.log, artefacts $S/e2e-w9f-results-<name>/,
E2E_DIST=$S/dist/w9f-<name>, E2E_PORT 8873, PW_CHANNEL=chrome, STRATA_NO_DOTENV=1, repository venv python, one worker, no retries.

- run1 (snapshot 10:26:24, after part 1): 157 tests: 152 passed, 1 failed, 4 did not run (v6.spec.ts is serial: the 4 after the failure
  were not reached), 0 skipped, EXIT 1. Log <scratch>/e2e-w9f-run1.log
- run2 (fresh snapshot 10:30:10, after the spec update): **157 passed, 0 failed, 0 skipped**, 3.1 min, EXIT 0.
  Log <scratch>/e2e-w9f-run2.log
  No file under frontend/src or frontend/e2e is newer than run2's snapshot.

## The one failure: class (a), spec pinned behaviour changed on purpose
e2e/v6.spec.ts:97 "data readiness is counted from the stored files, and a blocked provider says exactly what it needs":
expected alpaca-access data-status "blocked", got "offline". Cause: w9shell finding 5 (LEAD.md, "Offline mode ... no request leaves the
machine; the page says it was not checked because Strata was started offline"): backend/strata/api/v6_api.py now sets status "offline"
and `offline: true` when STRATA_OFFLINE is set and the report is not verified, with OFFLINE_SUMMARY first; playwright.config.ts starts
the e2e server with STRATA_OFFLINE=1, so this is what the page must now show. The page as captured (error-context.md): "Alpaca: offline",
"Not checked: Strata was started in offline mode, ...", "Optional, not set up: no Alpaca key is stored. ...", the 4 steps, the link to
/settings#alpaca. w9shell did not run v6.spec.ts (its report lists zz_v13_shell, zz_w4_result_pages, v5, zz_v13_account, zz_v12).
Updated, with a comment naming the correction: data-status "offline"; heading "Alpaca: offline"; the offline sentence; the "Optional, not
set up: no Alpaca key is stored" line (the w6-frontend words, now in the summary); enter-key data-stored "no"; API: status "offline",
offline true, key_stored false. Kept unchanged: verified false, the 4 steps, the never-logged sentence, the link, no secret in the JSON,
and everything after it. Nothing weakened: the assertions are stricter than before.

## Product faults
None found. The six patches broke no test (the specs that cover them: zz_w9_respages, zz_v13_studypage, zz_w8_marks C-3 cards,
futures specs, all passed).

## Files changed by me
frontend/src/pages/v12/StudyView.tsx, frontend/src/pages/v12/charts/Candles.tsx, frontend/src/pages/v12/ResultCard.tsx,
frontend/src/pages/v13/futures/api.ts, frontend/src/pages/v13/Futures.tsx (the patches); frontend/e2e/v6.spec.ts (the spec);
scratch: $S/e2e-w9-final.sh. Nothing under backend/.

## Left running
Nothing: `lsof -iTCP:8871-8879 -sTCP:LISTEN` empty after run2; no `strata.cli serve --port 887x` or `playwright test` process left.

## Not done
- app.py patch 3 (graph/experiment results with the run): not applied, as instructed.
- CI's own browser (chromium headless shell) and CI's retry not reproduced, as in w8.
- `python -c "import strata.api.app"` not run by me: no backend file touched.
