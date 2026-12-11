# w4 shell: first page, shell, library frame, Data, Settings, result-page frame (fix round 4)

Engineer "shell", 2026-12-11 06:22-06:35 PST (by `date`). Git read-only. Real data folder and port 8765 untouched.
Sandbox: scratchpad/sandbox/shell-w4 (mk_sandbox.sh shell-w4 --with-library). One server started by me on 127.0.0.1:8871
(STRATA_FRONTEND_DIST=scratchpad/dist/shell-w4, built with `pnpm exec vite build --outDir ... --emptyOutDir`), stopped at 06:34.
Nothing was built into frontend/dist. Drive scripts and screenshots: scratchpad/w4shell/ (s1-s6.json, *.png).
Note: the sandbox now holds one more result (5ce140f7e19d), made by the stale-rerun check below.

The frontend has no unit-test runner (only Playwright e2e, which is not mine), so frontend fixes were proven by driving the
sandbox page before and after; the backend change has a test that fails without it (proven by swapping the old sentence in).

## Fixed (triage rank / ALL_ISSUES numbers)

1. **A5 (part) / #137, #253: unknown address showed the router's developer screen.**
   Root cause: no `errorElement` on the root route and no catch-all route. Change: `frontend/src/components/NotFound.tsx` (new:
   NotFound, PageError), `main.tsx` root `errorElement: <PageError />` and child `{ path: "*", element: <NotFound /> }`.
   Seen: /tools before "Unexpected Application Error! 404 Not Found ... Hey developer"; after "There is no page here. Strata has no
   page at /tools. Nothing was changed." with links, inside the frame, no console error. A page that throws (e.g. #181's RunDetail
   on a run without a result) now shows "This page could not be shown. It stopped with: <message>" instead of the raw screen.
   The RunDetail fix itself (show the run's error) is being done by whoever holds pages/results (RunDetail.tsx and an untracked
   ResultBoundary.tsx were already modified by someone else); I did not touch it.
2. **B4 / #102, #108: home said only "minute by minute since 2016".** Root cause: a hard-coded sentence. Change: Home.tsx
   `storedHistory()` builds it from GET /api/data/coverage. Seen: "Questions are answered from stored history: daily prices of
   SPY since 1993, QQQ since 1999 and IWM since 2000, minute by minute since 2016 and real option trades since 2024."
3. **B4 / #114, #121: futures promised on a copy with none.** The intro adds the futures sample only when /api/futures/overview
   says loaded; the "Test a futures strategy" example row is hidden when not loaded; the note links the Futures page. Seen on the
   sandbox (no futures): no futures in the intro, no NQ row, "No futures are stored in this data folder yet: the Futures page loads
   a short sample."
4. **B4 / #103, #108: no long-horizon example.** Added "Look at the long run: How often did SPY finish a calendar year higher than
   it began?" (the investor persona's similar calendar-year question was answered as a study, so the plan language covers it).
5. **#338, #340 (home part): 0DTE example without the no-bid/ask fact.** Home note, shown only when option trades are stored and
   stored option quotes are end-of-day only (`intradayWithoutQuotes`, from coverage): "Intraday option prices are recorded trades,
   with no bid and ask, so the spread a 0DTE fill would have paid is not known: a backtest charges the slippage it is given
   instead." The result-page part (next to costs) belongs to the backtest page: not done by me.
6. **B1 / #106, #129, #135, #140, #171, #173, #178, #180, #251: the doubled engine sentence and the engine paragraph.**
   The doubling was already gone in the working tree (ui.tsx staleWords filters the server's version sentence); verified on the
   sandbox: home and library rows say it once. Remaining part of B1 done: `StaleNote` (ui.tsx) now leads with one plain sentence
   ("This result may be out of date. It was calculated by an older version of Strata, so its figures may differ now." or, when the
   engine is current, "What it was calculated from has changed since, ..."), then run again, then every server reason in its own
   words under a "What changed" disclosure. Nothing was removed; it is one click away. Seen at 900 and 1440 on /r/9c86c59aa60b.
   "out of date :" stray space: the visible marker is "out of date" with the reasons in a title and sr-only text; the space came from
   text extraction of the sr-only span, not from the page.
7. **(found) "Run it again" on a stale result opened a section whose Run button stayed disabled with nothing changed.**
   Root cause: RunAgain required at least one change (written when an unchanged rerun reused and overwrote the same id). Ids now
   include engine version and code (INT-B proof b), so an older record's unchanged plan gets a new id beside it. Change: RunAgain
   allows Run with no change when `stale.can_rerun`. Seen: /r/6af032d47cd7 (7.1.0) -> Run it again -> Check -> Run -> /r/5ce140f7e19d
   (7.2.2, stale null); the old record still reads engine 7.1.0.
8. **#260: "Run it" grey with no visible reason.** RunAgain shows a line under the buttons saying what makes Run possible.
9. **#128: Recent research blank in full-page shots; End key gave a black screen.** Root cause: the quiet frame's scroll area had
   no `position`, so absolutely placed elements in pages (the sr-only "out of date" text) were placed on the window, making the
   document 2,061 px tall inside a 900 px frame; End scrolled the window, moving the top bar and page away. Change: Shell.tsx scroll
   area `relative` (data-testid page-scroll). Seen: End now scrolls the list with the top bar in place (home_end.png).
10. **#120: ⌘K did not filter ("my file" kept everything).** Root cause: cmdk's fuzzy score keeps any item whose letters occur in
   order. Change: `paletteMatch` (every typed word must appear) and an empty state that says where to look. Seen: "my file" ->
   "Nothing here contains every word typed. Saved research is in the Library; futures sessions and imported files are on the
   Futures page." The four identical session titles are four distinct sessions with the same question: not deduplicated.
11. **#117, #127, #138 (part): Simple mode still listed every tool in the top bar's Tools menu.** The quiet Tools menu now hides
   `adv` items in Simple mode (as the tool rail already did) and says "Not sure which one? Type the question into Ask instead";
   the sidebar's item list is unchanged (Strategy IDE, Visual builder, Forward validation, Experiment registry are not `adv`).
12. **#176: lone tick box on Library rows.** Only confirmed backtests are comparable; the count line now says "The tick box in front
   of a backtest selects it: tick two or more to compare them." when any is listed.
13. **#339: "3 simulated sandbox symbols".** Footer now names them ("made-up demo prices: DEMO, DEMOVIX, DEMOX") with a tooltip
   saying they hold generated prices and are used only when a question names them.
14. **#341, #344 (server part): red "BLOCKED: no Alpaca key ... nothing about this account can be established".**
   `backend/strata/api/v6_api.py` `NO_ALPACA_KEY` = "Optional, not set up: no Alpaca key is stored. Everything already stored on this
   computer works without one; a key is needed only to download more history from Alpaca." status stays "blocked" for the pages.
   Test: backend/tests/test_v13_fix4_api_shell.py (fails with the old sentence: shown). The red box and label are in
   pages/data/Readiness.tsx (not mine): PATCH 2.
15. **#346, #349, B3: Data header showed the folder path and truncated the title to "D..." at 900 px.** The path moved to the
   header's tooltip ("Data folder on this computer: ..."). DataPage.tsx.
16. **#350 (part):** the key field placeholder reads "not set in this copy" when a key was saved in another copy's store.
17. Stray `frontend/src/pages/v12/BacktestView.tsx.orig` deleted (untracked; typecheck passes without it).

## Stale and notice contract (U1), checked on the library snapshot
- Library and home rows: "out of date" marker with the server's reasons (title + sr-only), once. OK.
- Result page: StaleNote with the server's reasons (now under "What changed"), "Run it again" when can_rerun, which now works
  unchanged (item 7). OK.
- asked_again: AskedAgainNote exists (INT-B saw it on intb); no record in this snapshot has entries, so seen only as absent.
- Gap (not mine): a rerun under a new id is not linked from the old record ("asked again" counts only same-id reuse), so the old
  page does not say a newer result exists. Needs lineage in plan/toolkit.py or plan/library.py.
- Run notices: RunNotices on legacy run pages exists (pages/results, not mine); no `notices` key on /api/lib/results records.

## Judged not a defect (one line each)
- #106/#173 (first launch full of someone else's research): the harness copied a library snapshot into the "fresh" copy; a real
  first launch has an empty library and the home page says "Nothing has been researched yet".
- #113, #132, #170, #172, #177 (file-like names "8b_es_risk"): those are the names their author gave the records in the snapshot;
  the page shows the stored name truthfully.
- #347 (Save looks lit): it is disabled until something changes (verified); only its 40% amber looks active (cosmetic, left).
- #350 test usage rows / `strata eval-nl`: rows come from tests writing to the real app.db (triage note), not the page.

## NOT done
- Offline wording (#105, #110, #112, #130, #131, #134, #136): the text is in backend/strata/ai/claude_code.py (not mine): PATCH 1.
- #342, #343, #345, #348 (two navigation layouts): one top bar everywhere is a redesign of Shell; not attempted in this round.
- #111 (Backtests list mostly studies): pages/results/Results.tsx is being edited by someone else.
- #118, #142, #179 ("1 result" on the research page): triage H5 says partly harness; not investigated.
- A13 / #199, #293, #301 (sibling results with identical titles): needs a plan-derived label from the server (library/plan).
- B6 (Change and run again edits only symbol and dates): not attempted.
- Settings Simple mode showing every option (#347 first half): not attempted.

## Tests run
- backend (cwd backend/, POLARS_MAX_THREADS=2): tests/test_v13_fix4_api_shell.py tests/test_v6_security.py tests/test_v6_access.py:
  32 passed in 6.07 s. The new test fails with the old sentence swapped in (shown).
- `python -c "import strata.api.app"`: ok. `pnpm typecheck`: 0 errors (after my last edit).

## e2e specs my changes affect (for the browser-test engineer)
- e2e/zz_v13_shell.spec.ts "the first page says what Strata can do": rows are now 5 without futures stored / 6 with; the list adds
  "long run" and hides "futures strategy" when no futures are stored; `can-question` nth(2) is now the calendar-year question, not
  NQ; can-page count is 2 without futures. The stale-note test still holds (text starts "This result may be out of date."; the
  synthetic reason is inside the "What changed" disclosure, present in textContent).
- e2e/v6.spec.ts:112 expects "BLOCKED, no credentials" (only if PATCH 2 is applied).
- Any spec counting the Tools menu's non-research links in Simple mode (advanced items now hidden there).
- Any spec reading the Data page header for the folder path (now in its title attribute).

## PATCHES FOR OTHERS

### PATCH 1: backend/strata/ai/claude_code.py (offline notice in words a beginner can act on; r1 #105 and 6 more)
Two places. OLD (line ~263-264):
```
            cc["problem"] = "Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code, which needs the internet."
            cc["what_to_do"] = "Start Strata without STRATA_OFFLINE to ask Claude Code."
```
NEW:
```
            cc["problem"] = "The assistant is switched off in this copy of Strata: it was started in offline mode, so typed questions are not answered."
            cc["what_to_do"] = ("The Library, Data, Futures, Account rules and the lab's findings still work. Starting Strata the usual way (from the "
                                "Strata app, not in offline mode) turns the assistant back on.")
```
OLD (line ~1043-1044):
```
                "message": "Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code, which needs the internet.",
                "what_to_do": "Start Strata without STRATA_OFFLINE to ask Claude Code."}, []
```
NEW:
```
                "message": "The assistant is switched off in this copy of Strata: it was started in offline mode, so this question was not answered.",
                "what_to_do": "Starting Strata the usual way (from the Strata app, not in offline mode) turns the assistant back on."}, []
```
No backend test or e2e spec pins the old text (grep for "does not start Claude Code" / "without STRATA_OFFLINE": none).

### PATCH 2: frontend/src/pages/data/Readiness.tsx (Alpaca box: optional, not an alarm; r1 #341, #344, triage B3)
OLD:
```
  const tone = r.verified ? "border-up/40 bg-up/[0.05]" : blocked ? "border-down/45 bg-down/[0.06]" : "border-warn/40 bg-warn/[0.06]";
```
NEW:
```
  // no key is the normal state for someone who studies stored prices: neutral, not red (the key is optional)
  const tone = r.verified ? "border-up/40 bg-up/[0.05]" : blocked && !r.key_stored ? "border-line bg-bg-1" : blocked ? "border-down/45 bg-down/[0.06]" : "border-warn/40 bg-warn/[0.06]";
```
OLD:
```
          {r.verified ? <Check className="size-4 text-up" strokeWidth={3} /> : <ShieldAlert className={cn("size-4", blocked ? "text-down" : "text-warn")} />}
          <span className="text-[14.5px] font-medium">Alpaca: {r.verified ? "verified from this installation" : blocked ? "BLOCKED, no credentials" : r.status === "not_run" ? "not tested yet" : String(r.status || "").replace(/_/g, " ")}</span>
```
NEW:
```
          {r.verified ? <Check className="size-4 text-up" strokeWidth={3} /> : <ShieldAlert className={cn("size-4", blocked && !r.key_stored ? "text-muted" : blocked ? "text-down" : "text-warn")} />}
          <span className="text-[14.5px] font-medium">Alpaca: {r.verified ? "verified from this installation" : blocked && !r.key_stored ? "optional, not set up" : blocked ? "blocked" : r.status === "not_run" ? "not tested yet" : String(r.status || "").replace(/_/g, " ")}</span>
```
Affects e2e/v6.spec.ts:112 (expects "BLOCKED, no credentials").
