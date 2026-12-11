# w8 browser tests (e2e): the whole suite on the tree as it is now, two specs brought up to date, four specs added

Engineer "e2e" (w8), 2026-12-11 09:05-09:17 PST (by `date`). Git read-only. Real data folder, port 8765 and the installed app untouched.
Nothing built into frontend/dist: scratch build `pnpm exec vite build --outDir $S/dist/e2e-w8 --emptyOutDir` (09:06; no frontend/src file is
newer than it, checked before the final run). Servers: only Playwright's own web servers on 127.0.0.1:8871 and :8872 (throw-away seeded
folders under the OS temp folder, made by playwright.config.ts). All stopped: `lsof -i :8871 -i :8872` empty, no `strata.cli serve --port 887x` left.

## How it was run
As w6 did (CI's recipe on a COPY of the tree): `$S/e2e-w8-snap.sh <name> [specs]` = w6's e2e-w6-snap2.sh with the tree in
`$S/e2e-w8-tree-<name>`, logs `$S/e2e-w8-<name>.log`, artefacts `$S/e2e-w8-results-<name>/`, E2E_DIST=$S/dist/e2e-w8, PW_CHANNEL=chrome,
STRATA_NO_DOTENV=1, the repository's venv python. One worker, no retries (CI=true would retry once).

## Counts
- run1, whole suite, snapshot 09:06 (136 tests): 134 passed, 2 failed, 0 skipped, EXIT 1. Log $S/e2e-w8-run1.log.
- new (zz_w8_marks.spec.ts alone, :8872): 4 passed.
- two (zz_v13_studypage + zz_w4_result_pages after the updates, :8872): 11 passed, EXIT 0.
- FINAL, whole suite, fresh snapshot 09:12 (140 tests): **140 passed, 0 failed, 0 skipped**, 4.1 min, EXIT 0.
  Log: <scratch>/e2e-w8-final.log

## The two failures of run1: both specs out of date (corrected on purpose); updated, each with a comment naming the correction
1. zz_v13_studypage.spec.ts:169 "a session with no one-minute bars shows its daily record": expected "Open $41.00, ... close $42.00" / "from
   the previous close of $40.00"; the page now says "Daily record: open $41.00, high $42.50, low $39.50, official close $42.00: +5.00% (+$2.00)
   from the previous official close of $40.00." (round r2 A12/D11, w7-studypage: the line names its kind of price and the change is official
   close against previous official close). The assertions now read those words; the fixture's figures are unchanged.
2. zz_w4_result_pages.spec.ts:81 "the price columns explain their sign": the fixture row's exit_price 0.1 on a sold put spread is, by the
   server's convention, money received, so the page rightly reads "credit $0.10" (round r2 A13, w7-backtestpage). Fixture corrected to a
   buy-back, exit_price -0.1 (money paid, a debit); the assertions ("credit $0.06" x1, "debit $0.10" x1, /not their sum/) are unchanged.
Predicted but not failing: zz_v13_studypage :132 (statistics-figures once per measure) passed as it is; zz_v12 comparison toggle, zz_v13_shell
:109-:113, zz_v13_result :52/:118 passed, as the w7/w8 reports said.

## Specs added: frontend/e2e/zz_w8_marks.spec.ts (4 tests, all pass)
- C-1 (users r2 A1): a SYNTHETIC study view whose one statistics measure has value_kind "number", unit_label "bp": statistics-figures shows
  "-0.40 bp", "-1.75 bp to 0.95 bp", "21.50 bp", "-135.23 bp", "192.49 bp"; none of those values with "%"; every "%" left on the result page is
  a share of sessions (50.1%, 48.9%, 1.0%) or "95%" (the range's name).
- C-3 (users r2 B1), two tests: a real seeded result shown as the one card of a stand-in conversation (/c/<id>, /api/ask routed), its card
  given stale.level "older" -> exactly one card-stale, data-level "older", "Made with an earlier engine; no known correction applies", the
  reason behind card-stale-why, and neither "May be out of date" nor "May change..." on the card; level "affected" -> the one line "May change:
  a correction made since applies to it", not the others.
- C-5 (users r2 A2): a SYNTHETIC futures backtest (ES, three made-up trades, headline composed as futures/web.py composes it: wiped_words
  first) at /r/<id>: futures-result-lead says "The account was wiped out on 4 Dec 2026" and the figure sentence after it; futures-wiped-out and
  "102.3% of the starting account" in the account basis; no page error. This tests what the page does with the server's headline; the
  server's composition is covered by backend/tests/test_v13_fix7_futures2_account.py (not run by me).
- A4 (account without a profit target -> survival, no pass rate): NOT added, already covered against the real server by
  zz_v13_account.spec.ts "an account with no profit target is answered as survival, with no pass rate anywhere on the page" (w7c-account);
  it passed in run1 and in the final run.

## Product faults found
None. Both failures were specs behind corrections made on purpose. Nothing in frontend/src or backend/strata edited.

## Other checks
- `cd frontend && pnpm typecheck`: clean (no output from tsc). All of frontend/e2e/*.ts through tsc with $S/tsconfig.e2e-w6.json: clean.
- `cd backend && .venv/bin/python -c "import strata.api.app"`: import ok.

## Files edited (mine by the brief)
frontend/e2e/zz_v13_studypage.spec.ts, frontend/e2e/zz_w4_result_pages.spec.ts, frontend/e2e/zz_w8_marks.spec.ts (new).
playwright.config.ts and backend/tests/e2e_*.py unchanged.

## Not done / not run
- Not run with CI's own browser (Playwright's chromium headless shell is not installed; that is a download): PW_CHANNEL=chrome.
- CI's retry (CI=true) not reproduced; locally every failure counts at once.
- w7-shell's proposed specs (a)-(h) (skip link, palette focus, g l, dialog focus trap, narrow nav, data sizes loading, jobs row, mode toggle)
  not added (not in my brief's list). v5.spec.ts:28-31's comment still describes the Tools-menu closing bug that w7-shell says is fixed; the
  helper is harmless and the test passes; comment left as it is.
- The zz_v13_*, zz_w4/w5/w6/w8 spec files are untracked (git `??`): CI runs them only once they are committed.
- Backend tests not run (none of mine changed; rule 4).
