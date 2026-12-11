# w7 library: users r2, PAGES pass, key "library"

Engineer "library", 2026-12-11 08:22-08:28 PST by `date`. Git read-only. Real data folder and port 8765 untouched. Nothing built into
frontend/dist: scratch build `pnpm exec vite build --outDir $S/dist/library-w7 --emptyOutDir`; sandbox server on 127.0.0.1:8871 from a
COPY of the backend ($S/w7lib/backend, cp -Rc) with data folder $S/sandbox/library-w7 (--with-library), started and stopped by me.
Files edited: frontend/src/pages/v12/{Library,Result,ResultCard,RunAgain}.tsx, new v12/library.css, and NEW exports appended at the
end of v12/format.ts (staleLevelOf, STALE_LINE, staleLine, isSimulatedSymbol, MAKER_WORDS, makerWords). AskAbout.tsx,
resultActions.ts, api.ts: not changed. `pnpm typecheck`: passes. `.venv/bin/python -c "import strata.api.app"`: IMPORT_OK.

There is no frontend unit-test runner (package.json has only typecheck and playwright), and frontend/e2e is not mine this pass, so the
regression check is a browser script: $S/w7lib/check.mjs <port> none|affected|older (playwright, chrome channel). In "affected" and
"older" it rewrites `stale` in /api/lib/entries and /api/lib/groups/*/cards to add a SYNTHETIC `level` (stand-in for C-3; labelled so in
the script). Against the build the users saw (8842) the same checks fail (no entry-maker, entry-simulated, filter-symbol, card-stale;
the row says "out of date"; run-again says "would only give this result again"): I read those pages' code, I did not run the script
against 8842 (read-only for me). Output of the last runs on 8871: errors [] in all three modes.

## B1 page side (C-3): one line by level, sentences behind "What changed" -- REAL, FIXED (cards and Library; result page: patch)
- Root: the row said only "out of date" (no level), the /i/ short view's ResultCard said nothing although the server sends `stale` on
  every card (library.py card / group cards), and there was no filter.
- Change: format.ts `staleLine(stale)`: level "affected" -> "May change: a correction made since applies to it"; "older" -> "Made with
  an earlier engine; no known correction applies"; level absent (today) -> "May be out of date". Library row (new LibraryRow in
  Library.tsx) shows that one line; the server's sentences are in its title (hover) and in screen-reader text ("What changed: ...");
  the row is a link, so a <details> cannot sit in it; the result page has them under "What changed". ResultCard (used by /i/) shows the
  line and a <details> "What changed" with staleWords (the server's sentences, nothing dropped). "affected" is drawn in amber.
  Library filter "Out of date": no / may change / earlier engine / may be out of date, from the levels present.
- Seen: none: 41 rows "May be out of date", title holds the engine sentence; card on /i/ce1090fb14db3 "May be out of date. What
  changed", opened -> "It was calculated by engine 7.1.0; the engine is now 7.2.4. May be affected: ...". affected / older (synthetic):
  41 rows and the card carry the level's line; filter "may change" -> 41 rows, all marked; "no" -> 320 of 361.
- Result page: its stale note is ui.tsx StaleNote (shell's file, used by StudyView/BacktestView/Result): patch below.

## A9 page side -- REAL, FIXED
- On a stale result with nothing changed, RunAgain said "Nothing yet: the plan is the stored one, so running it would only give this
  result again." Now (stale, can_rerun): "Nothing in the plan is changed. This result is marked out of date, so running it as it is
  calculates it with the present engine and data, which may change its figures; the new result is saved beside this one, which stays
  as it is." (stale, cannot rerun): says it cannot be calculated again here. Not stale: unchanged ("Nothing yet: ...").
  Seen on /r/6af032d47cd7 (stale, 7.1.0).
- Re-run linked from its original with who ran it: Result.tsx Lineage now says "This was run again: <link> (made by the assistant,
  <date>)" from the run_again_as entry's `source` (data-testid lineage-newer-who). Who ran it is only as good as the server's `source`:
  a page button and the website's assistant both store via "website" today (assistant engineer's A9), so it is said "made on this
  website", never "by you". Not seen in the browser: the sandbox snapshot has no result with run_again_as (typecheck only).

## B9 -- REAL, FIXED
- Filters by symbol (values the loaded entries carry; DEMO shown as "DEMO (simulated)"), by kind (the existing toggles), by maker
  (entry.source), plus the B1 level; applied to the loaded entries (limit 500; the count line says "(among the N newest)" when the
  server has more). Count line names the filters: "Showing 7 of 361. Filtered by symbol DEMO." No field was missing.
- Provenance in plain words: row meta "made by the assistant" / "made on this website" / "made from the command line" / "an older
  notebook" / "an older run of this application" / "who made it was not recorded"; group note starts with the plain words, the
  server's note after it; result page "Where did this come from?": "Made by the assistant (Claude Code, asked from the website), 11 Dec
  2026, 01:57, engine 7.1.0."
- Titles cut mid-word: the shared row clamps .q at two lines (v12.css); library.css unclamps it on the Library only (computed
  -webkit-line-clamp "none"). Headlines stay clamped at two lines (they end with an ellipsis).
- "Made by you on the page" is not said: no served field tells a page button from the website assistant (see A9).

## A7 (Library card of a simulated run) -- REAL, FIXED
- Rows on DEMO/DEMOX (isSimulatedSymbol: /^DEMO/, as lib/store.ts usesSandbox) carry "SIMULATED market (DEMO), not history"
  (entry-simulated); ResultCard the same (card-simulated). Seen: 8 rows; symbol filter DEMO -> 7 rows, all marked.
- /results/3049a2d80a9c's "OBSERVED QUOTES" badge is pages/results (backtestpage's), not mine.

## B6 -- PARTLY
- Done: the run-again lede of a study no longer mentions "target, stop, strikes, costs, size" ("times and thresholds").
- NOT done: field labels from the reading, and hiding fields that do not apply (resultActions.ts labelOf/planFields): not reached.

## Stored results affected: none (pages only; no figure, trade or count changes).

## PATCHES FOR OTHERS
1. shell, frontend/src/pages/v12/ui.tsx (Home and /i/ rows, and the result page's stale note, by C-3 level; uses my format.ts exports):
   old: `import { KIND_WORD, when } from "./format";`
   new: `import { isSimulatedSymbol, KIND_WORD, staleLevelOf, staleLine, when } from "./format";`
   old: `        {st && <span className="st" title={staleWords(st)} data-testid="entry-stale">out of date<span className="sr-only">: {staleWords(st)}</span></span>}`
   new: `        {st && <span className="st" title={staleWords(st)} data-testid="entry-stale" data-level={staleLevelOf(e.stale) ?? ""}>{staleLine(e.stale)}<span className="sr-only">. What changed: {staleWords(st)}</span></span>}`
        `        {isSimulatedSymbol(e.symbol) && <span className="k" data-testid="entry-simulated">SIMULATED market, not history</span>}`
   old: `      This result may be out of date.{" "}`
   new: `      {staleLevelOf(stale) === "affected" ? "This result may change: a correction made since applies to it." : staleLevelOf(stale) === "older" ? "This result was made with an earlier engine; no known correction applies to it." : "This result may be out of date."}{" "}`
   (keep the rest of StaleNote: the "What changed" disclosure already holds the server's sentences.)

## Browser tests affected (for the e2e engineer; I did not edit or run frontend/e2e)
- zz_v13_shell.spec.ts:109-110: still hold (one entry-stale; its title still matches /engine 7\.1\.0; the engine is now 7\.2\.0/). Its
  visible text is now "May be out of date" (was "out of date"); no assertion reads it.
- zz_v13_shell.spec.ts:113: holds unless the ui.tsx patch above is applied with a `level` in STALE (it has none: text unchanged).
- zz_v13_result.spec.ts:52 and :118 ("Nothing yet"): hold on a result that is not stale (the seeded results are current). On a stale
  result the text is now "Nothing in the plan is changed. This result is marked out of date, ...".
- zz_v12.spec.ts:66-69 (library rows by "XYZ", question texts): hold (testid "entry" kept, titles shown whole).
- New testids worth a spec: filter-symbol, filter-maker, filter-stale, filter-clear, library-filters, entry-maker, entry-simulated,
  card-stale (+ data-level), card-stale-why, card-simulated, lineage-newer-who.
