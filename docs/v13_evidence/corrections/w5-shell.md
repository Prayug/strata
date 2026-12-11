# w5 shell (second pass): result-page frame, Change and run again, subtitle, lineage, one navigation frame

Engineer "shell", second pass, 2026-12-11 06:43-07:0x PST (by `date`). Git read-only. Real data folder and port 8765 untouched.
Sandbox: scratchpad/sandbox/shell-w5 (mk_sandbox.sh shell-w5 --with-library). Servers started by me: 127.0.0.1:8875 (twice; both stopped by 07:00) with
STRATA_FRONTEND_DIST=scratchpad/dist/shell-w5 (built with `pnpm exec vite build --outDir ... --emptyOutDir`). Nothing built into
frontend/dist. Scripts, screenshots: scratchpad/w5shell/. The frontend has no unit runner; the plan-field logic is tested by a scratch
node script (scratchpad/w5shell/test_fields.mjs, run on a tsc transpile of resultActions.ts) and on the page by drive.mjs.

## Patches applied (from the first pass's PATCHES FOR OTHERS, addressed to my files)
- w4-futures PATCH 1, `resultActions.ts` withSymbol (r1 #206: NQ -> ES refused "NQZ2026 holds NQ prices"): applied as written (old text
  matched). `changesBetween` now says "futures series: chosen again for the new symbol" instead of "other parts edited by hand".
- w4-backtestpage B (main.tsx errorElement + catch-all): already in the tree from my first pass; checked, nothing to do.
- w4-shell PATCH 1 (claude_code.py offline wording): already applied by its owner (lines 263, 1044 read the new text).

## Fixed

1. **SPECIFIC 1 / B6 "Change and run again" edited only the symbol and the dates.**
   Root cause: RunAgain had controls for symbol and period only; everything else needed the JSON. Change: `resultActions.ts` gains
   `planFields(plan)` (each number of the stored plan the page understands: entry and exit times with their zone, after_minutes,
   sessions_later, profit_target / stop_loss percent|multiple|dollars, underlying_up/down, futures stop/targets/max_minutes, each leg's
   strike rule (atm points/strikes, delta, percent_otm, fixed, premium, from_leg = a spread's width), quantity, expiration days/weeks,
   shares, entry.max_open, size value, account capital (and futures daily_loss_limit, max_contracts), costs (commission, slippage % and
   $), and a study's thresholds (`value`/`percent`/`points`/`low`/`high` in conditions, `minutes` after an anchor, clock times)),
   `getAt`/`setAt` (immutable path set), and `changesBetween` names each changed field ("exit time (Los Angeles time): 12:30 -> 13:00")
   and compares everything else separately. RunAgain.tsx shows the fields grouped (When, Exits, Legs, Costs and size, Conditions),
   each with its present value, changed in place ("was 12:30" beside a changed one; a half-typed number is kept as typed and the plan
   keeps its last value, said so); the plan sent is the stored plan with only those values replaced (setAt). Everything not shown is
   listed under "Kept as it was (N parts of the plan this page does not change)", sent exactly as stored, still editable in the JSON.
   Test: scratchpad/w5shell/test_fields.mjs, 11 checks on four real stored plans of the sandbox (a backtest, a multi-position backtest,
   a study, a grouped study): fields present with stored values; setAt changes only that path; one change gives one named line and no
   "edited by hand"; a study threshold (-5) is a field; futures symbol change drops the series. It fails without the fix (planFields,
   setAt do not exist). Seen on the page: /r/062080530bb0 -> Change and run again shows the fields (runagain.png); see item 3 for the run.
2. **SPECIFIC 2: `subtitle`** (seen with server data, see below). api.ts: `subtitle?: string` on Entry, ResultView, Card and CompareView items. Shown (only when non-empty)
   under the question on a result page (`result-subtitle`, also on futures results), in every EntryRow (home, library, investigation:
   `entry-subtitle`) and under a card's title (`card-subtitle`). NOT seen with data: the server does not send `subtitle` yet (grep of
   plan/library.py, plan/insight.py: absent at 06:5x); it renders nothing until the "assistant" engineer adds it. Comparison legends are
   in Compare.tsx (not mine): PATCH 1.
3. **SPECIFIC 3: an older record links to its rerun and the rerun to its source.**
   Root cause: the page's rerun went through run_study/run_backtest, which never set `origin.run_again_from` (only the toolkit's
   run_again after a price fetch did), so the library's lineage (neighbours.run_again_from / run_again_as, already computed) was empty.
   Change: `backend/strata/api/plan_api.py` POST /api/plan/run accepts `run_again_from` (a 12-hex result id, anything else ignored); for a
   study or an options backtest it runs through the toolkit's `_run(..., again=source)` (as run_again does: always calculates, stored
   beside, never over; the source record is not changed); futures plans and toolkits without the hook run the ordinary way. The page
   sends `run_again_from: v.id`. Result.tsx shows a `Lineage` line at the top under the question ("This was run again: <link> (date)",
   "Run again from <link>"), besides the existing rows under "Where did this come from?".
   Test: backend/tests/test_v13_fix4_api_rerun_lineage.py (2 tests, synthetic store): the changed plan's view names its source, the
   source's view lists the rerun, the source's plan is unchanged; a non-id value is ignored. Fails without the fix (shown: the
   first test fails with the route's new branch disabled). Page: see the run-again drive result below.
   Note: it calls the toolkit's private `_run`/`_safely`/`_answer` (guarded by getattr). PATCH 2 proposes a public hook.
4. **SPECIFIC 4 / #342, #343, #345, #348: two navigation layouts.** Root cause: Shell.tsx drew a top bar on the research pages and a
   sidebar + status bar on the older tools. Change: one top bar on every page: Ask, Library, Discover, Futures, Account rules (one click
   each, `nav-discover`/`nav-futures`/`nav-account`), Tools (menu with every tool by group, g-key shown, `nav-<group>` testids now inside
   the menu, the Simple/Advanced `mode-toggle` in its footer), Data, Settings; right side: running jobs, "no market data stored" when
   none, "engine not reachable" when /api/health fails, notifications, ⌘K. The older tools render in a plain `main` (their own styles,
   not the research pages'), the research pages in the same scroll area as before. Sidebar, collapse and status bar are gone (the
   footer's engine version and demo-symbol line are on Data/Status). Seen at 900 px: /results, /settings under the same bar; Tools menu
   (frame_tools.png); clicking Futures, Account rules, Discover from /results reached /futures, /account, /discover; no console errors.

## What was seen on the sandbox page (drive.mjs, scratchpad/w5shell/s1-s4.json)
- s1: /r/062080530bb0 (a 706-trade options backtest) -> Change and run again: fields shown; "Exit time" set to 13:00 and slippage to 3
  by their labels; Check passed ("It would calculate"); Run started. The run did not finish within the drive's 240 s (the backtest
  itself is slow, an engine matter; nothing came back to the page and no error) so the new page was not reached in that drive.
- Same route proven with a study instead: POST /api/plan/run {plan of 09541381a8ba with the threshold -5 -> -4, run_again_from} ->
  3f7da3210256 in 2.6 s. s3: /r/09541381a8ba now says under its question "This was run again: <link> (11 Dec 2026, 06:57)"
  (lineage_old.png) and the link opens /r/3f7da3210256, which says "Run again from ...". No console errors.
- Subtitle: the "assistant" engineer's `subtitle` arrived while I worked (plan/library.py "subtitles" section). Seen: result page
  "the close is at least 5% below the previous close" under the question (lineage_old.png); library rows (library_sub.png) "the close
  is at least 4% below the previous close" between title and headline.
- s2: frame at 900 px on /results, /settings, Tools menu; Futures / Account rules / Discover each reached in one click from /results.

5. **#107, #109 (serious): the knowledge base repeated one finding about six times with two grades.** Root cause: each run of a
   notebook records its findings again (memory.record dedupes per run only), and GET /api/findings listed every row. The two grades
   are two different analyses of the same configuration (plain comparison, p 0.107: "not supported"; against matched sessions:
   "suggestive"), each card already printing its reasons. Change: `backend/strata/api/v5_api.py` /api/findings lists a finding recorded
   again (same session, fingerprint, statement, grade and reasons) once, its newest record, with `repeats` (how many times recorded);
   records that differ in grade or reasons stay apart. Nothing is deleted from the database. Test:
   backend/tests/test_v13_fix4_api_findings.py (fails without the change: shown). Seen on the sandbox (server restarted on the fix):
   9 cards -> 6: [(10 suggestive 1), (8 not supported 1), (7 suggestive 2), (5 not supported 1), (4 suggestive 3), (1 suggestive 1)].
   The "stops at 2020-02-18" part of #109: the stored findings' own period (made by V7 acceptance runs, 2026-11-25); not changed.

## Rejected / judged not mine
- #104 (encyclopedia headline): pages/research/Encyclopedia.tsx and its server text are not in my files. Not done.
- #146 (blocker, futures daily studies): futures page, not mine.

## NOT done
- Compare legends' subtitle: PATCH 1. Card subtitle not looked at on a page (investigation cards).
- The options-backtest rerun from the page was not seen to its end (slow run; see above); the study route was.
- Futures reruns are not linked (the futures run path has no `again`): PATCH 2.
- Settings Simple mode showing every option (#347 first half), #111, #118/#142/#179: not attempted.
- The Section title still says "What if it were another symbol or period?" (e2e pins it; wording left).

## Tests run
- backend: tests/test_v13_fix4_api_findings.py tests/test_v13_fix4_api_rerun_lineage.py tests/test_v11_plan_api.py
  tests/test_v13_fix4_api_shell.py: 9 passed; tests/test_v5_graph.py (also reads findings): 32 passed. Both new tests fail without
  their fix (shown). `python -c "import strata.api.app"`: ok.
- scratch: node test_fields.mjs: 11 checks passed. `pnpm typecheck`: 0 errors after my last edit.

## Browser tests affected (frontend/e2e)
- zz_v13_shell.spec.ts:60-71 "the three V13 pages are in the Tools menu ...": the Main nav now has 9 items (Ask, Library, Discover,
  Futures, Account rules, Tools, Data, Settings + the links) not 5; at /futures aria-current is on the Futures link, not on `all-tools`.
  The Workflows sidebar is still absent (that assertion holds everywhere now).
- v5.spec.ts:29-39: `nav-explore`/`nav-build`/`nav-validate` and `mode-toggle` are inside the Tools menu now: open `all-tools` first.
- Any spec that reads the footer ("engine x.y.z", "no running jobs", "made-up demo prices", "⌘K commands"): footer removed.
- zz_v13_result.spec.ts:52-55,110,115 (run again): still expected to pass ("Nothing yet", "Period: ...", "Other parts of the plan edited
  by hand" when `measure` is deleted, since its non-number parts differ); a deleted measure ALSO lists its threshold fields as
  "... -> (none)" lines now. New testids: run-again-fields, run-again-field[data-path], run-again-kept(-open), result-subtitle,
  entry-subtitle, card-subtitle, result-lineage, lineage-newer, lineage-source, frame, nav-discover, nav-futures, nav-account.
- A new spec worth adding: change the exit time on a backtest's page, Check, Run; the new page shows "Run again from" and the old
  one "This was run again".

## PATCHES FOR OTHERS

### PATCH 1: frontend/src/pages/v12/Compare.tsx (owner: backtestpage) — subtitle in comparison legends (SPECIFIC 2)
OLD (line ~235):
```
            <li key={it.id}><Name s={byId.get(it.id)!} /> <Link to={`/r/${it.id}`} className="v12-action">{it.label}</Link></li>
```
NEW:
```
            <li key={it.id}><Name s={byId.get(it.id)!} /> <Link to={`/r/${it.id}`} className="v12-action">{it.label}</Link>
              {it.subtitle && <span className="v12r-subtitle" style={{ display: "block" }} data-testid="compare-subtitle">{it.subtitle}</span>}</li>
```
and in the strategy toggles' title (line ~136) append `${bv.items.find((i) => i.id === s.id)?.subtitle ? `\n${bv.items.find((i) => i.id === s.id)!.subtitle}` : ""}`.
Needs the server to put `subtitle` on each compare item (assistant engineer, plan/compare.py or library.py `compare_view`).

### PATCH 2: backend/strata/plan/toolkit.py (owner: assistant/tools13) — a public hook for "changed from" runs, futures included
Add to Toolkit (after `run_again`):
```
    def run_changed(self, plan: Any, question: str | None, source: str) -> dict:
        """Run a plan changed from the stored result `source` on its page: like run_study / run_backtest, but the new result names
        `source` in its origin (`run_again_from`) so that each one's page links to the other. Always calculates, stored beside."""
        def go():
            node = self.parse(plan)
            if _futures_node(node):
                return self._run_futures(node, question, _uses_of(plan))   # (needs an `again` parameter passed to _store to link)
            kind = "backtest" if isinstance(node, S.Backtest) else "study"
            return self._run(node, kind, question, _uses_of(plan), again=source if RESULT_ID.match(source or "") else None)
        out = self._safely(go)
        return self._answer(out["record"]) if "record" in out else out
```
and give `_run_futures` an `again: str | None = None` passed on to `self._store(..., again=again, ...)`. plan_api.`_run_from` can then
call `kit.run_changed(plan, question, source)` (I will switch to it if it exists: replace the body of `_run_from` after the guard).

### PATCH 4 (optional): frontend/src/pages/explore/Findings.tsx — say how often a finding was recorded
After the reasons list (line ~89) add:
`{f.repeats > 1 && <div className="mt-1 text-[11px] text-faint">Recorded {f.repeats} times by this notebook; shown once.</div>}`

### PATCH 3 (for the "assistant" engineer): `subtitle` on cards and compare items
Library entries and result views carry it (seen). The page also reads it on cards (/api/lib/results/{id}/card, group cards) and compare
items, if you add it there.
