# w9respages: result pages and the Library, last fix pass (11 Dec, 10:11 to 10:24 PST)

Files edited: frontend/src/pages/v12/{Library,ui,Result,BacktestView,RunAgain}.tsx, resultActions.ts, library.css (one added
rule), format.ts (14 lines ADDED at the end, nothing existing changed), new browser spec frontend/e2e/zz_w9_respages.spec.ts.
Sandbox: copy of final-verify at sandbox/w9respages, served on 8867 with a scratch build (dist/w9respages); server stopped.
Builds only into scratch folders (dist/w9respages, dist/w9respages-head = commit 67c9ca1, dist/w9respages-cand = Candles trial).

## 1. C-C words and Library filter for `stale.level === "data"`; C-D "not out of date" filter
- Real: format.ts `staleLevelOf` knows only "affected"/"older", so "data" fell back to "May be out of date" on the Library row,
  the result page's note and the filter (no "may change (new data)" choice).
- Change: new exports at the end of format.ts: `staleLevel3`, `STALE_LINE3`, `staleLine3` (adds "data": "May change: sessions were
  stored after it was made"). ui.tsx StaleNote: "This result may change: sessions were stored after it was made." for "data";
  ui.tsx EntryRow and Library.tsx row/filter use the three levels; filter label "may change (new data)"; library.css colours
  "data" like "affected" (both say the figures would change).
- C-D: the filter's "no" (= not out of date) was already "entry carries no `stale`"; once the server sends `stale` on run entries
  (w9results), those runs leave "no". Pinned by a test (below). The server side was not there yet when I worked (git diff showed no
  "data" level in toolkit.py), so the page codes against the contract.
- Test: zz_w9_respages "a result whose only reason is sessions stored after it says so..." and "the Library says 'may change (new
  data)' and its 'not out of date' filter lists no entry that carries stale". Both FAIL on the build of 67c9ca1, pass now.

## 2. C-E line when the stored record is shown instead of a new calculation
- Change: resultActions.runPlan returns `reused` (true only when the server says so); RunAgain opens the record with
  `{state: {reused, id}}`; Result.tsx (Lineage) then says: "This exact question was already answered on <the record's date>: this
  is that stored result, opened instead of calculating and saving it again." A record opened by its address has no such state and
  says nothing (a reload of the same history entry keeps the line, which is still true then). Same id as the current page: the
  existing "Same calculation, nothing changed" line stays.
- Test: zz_w9_respages "a run answered by an identical stored record opens it and says the question was already answered (C-E)"
  (stand-in /api/plan/run answering reused: true). FAILS on 67c9ca1, passes now. Not seen against the real route (w9results' side
  was not in the tree).

## 3. A result run again shows both records' main figures (results-shell D7)
- Real: /r/f482a0fc0c81 said only "Run again from Strategy A, gross ...".
- Change: Result.tsx `BothFigures` under "Run again from": fetches the earlier record (/api/lib/results/<id>) and prints, from the
  two records as the server gives them, a backtest's trades and profit after costs (costs.net, else figures.net_pnl, as the
  headline figure does) and a study's sessions selected and its answer figure; when the earlier record carries `stale`, a pointer
  to its "What changed". Nothing is computed. Shown only when both are confirmed and of the same kind.
- Seen on the sandbox (/r/f482a0fc0c81): "The earlier result: 706 trades, +$5,988.00 after costs. This one: 709 trades,
  +$5,868.00 after costs. Why they can differ is under “What changed” on the earlier result."
- Test: zz_w9_respages "a result run again shows its main figures beside the earlier record's" (synthetic earlier record). FAILS
  on 67c9ca1, passes now.

## 4. Older backtests: "Every trade was closed on time" vs "do not record how each one was closed" (stored D)
- Real (/r/12c8f11b3093, /r/83c019ee8086): rows "Planned closing time, on time", lede "Every trade was closed on time".
- Root: insight.exit_kind() falls back to "on_time" when a pre-7.1.0 trade records nothing; the server's exit_words then say "on
  time". The page now tells such a record by the server's own reason (plan/affected.py "v12-exit-kinds": "Its trades do not record
  how each one was closed") or an engine older than 7.1.0 (the existing agesRecorded rule).
- Change (BacktestView.tsx): for such a record an "on_time" row reads "<the server's rule words>; how it was carried out was not
  recorded" (e.g. "Planned closing time; how it was carried out was not recorded"); the table's lede and "How were the trades
  closed?" say "Each trade's planned closing time is shown; how each exit was carried out (on time, from an earlier trade, at
  settlement) was not recorded by the engine that made this result."; that section's count says "33 at the planned closing time
  of their rule and 3 later than planned"; the filter button reads "At the planned time". Kinds the record does carry (later than
  planned, settlement) are unchanged.
- Seen on the sandbox: /r/12c8f11b3093 and /r/83c019ee8086 show the new words, no "Every trade was closed on time"; /r/f482a0fc0c81
  (engine 7.2.x) unchanged ("682 on time and 27 from an earlier trade").
- Test: zz_w9_respages "an older backtest that did not record how its trades were closed does not call them on time". FAILS on
  67c9ca1, passes now. The existing zz_w6_frontend / zz_w4 row-word tests (new records) still pass unchanged.
- Root fix on the server (not my file, not done): insight.exit_words could say the same for a trade without `exit_kind`.

## 5. Session chart note clipped / price tag over axis tick (results-shell D9)
- Note clipped: REAL, reproduced on /r/763d2ccf9ab8, session 4 Jan 2016: "35 price = close of the 09:34 bar" (screenshot
  w9rp/sess_before_crop.png). Root: charts/Candles.tsx leaves about 70 px each side of the plot for labels; this label is ~230 px
  wide and centred on the 09:34 bar. Candles.tsx is imported by TradeSheet, SessionSheet, Compare and v13/futures (not only my
  pages), so I did not edit it: patch below. Verified in a scratch copy of the tree with the patch applied
  (dist/w9respages-cand): the whole label "09:35 price = close of the 09:34 bar" shows (w9rp/sess_after.png).
- Price tag "$477.29" over the "$477.00" tick: NOT done (lightweight-charts draws a price line's axis label over the tick labels;
  in Candles.tsx too; no safe fix in the time).

## 6. "Where did the money go?" to the cent (results-shell D10)
- Real: money() writes totals of $10,000 or more without cents: "made the loss $11,014" beside the headline's -$11,013.72.
- Change (BacktestView MoneySection): the sentence and the waterfall values use moneyTrade/moneySigned(.., true): two decimals.
- Seen on /r/83c019ee8086: "slippage ($7,117.32) and commissions ($988.40) made the loss $11,013.72"; waterfall "After costs
  -$11,013.72".
- Test: zz_w9_respages "Where did the money go? gives the server's figures to the cent". FAILS on 67c9ca1, passes now.

## Stored results affected
None: every change is wording on the pages; no figure, trade or count of a stored result changes. No affected.py entry.

## Tests run
- New spec zz_w9_respages.spec.ts: 6 tests; on the build of commit 67c9ca1 all 6 FAIL at their assertions; on the fixed build all
  6 pass.
- Specs touching my pages, fixed build, 2 workers: zz_w6_frontend, zz_w4_result_pages, zz_w5_result_pages, zz_v13_result,
  zz_w8_marks, zz_v12, zz_w9_respages: 45 passed, 0 failed.
- Earlier run including zz_v13_shell: its palette test failed waiting for the ⌘K placeholder "Search research, runs and strategies,
  or jump to a page…" (w9shell is changing the palette: not my files); zz_v13_result:47 failed once under load and passed alone and
  in the final run. zz_v13_shell's stale tests (entry-stale, stale-note) passed.
- pnpm typecheck: exit 0. backend `import strata.api.app`: ok. (eslint is not installed as a command here.)

## NOT done
- Price tags printed over axis ticks (Candles.tsx, shared; see 5).
- ResultCard.tsx (cards in conversations) still shows "May be out of date" for level "data": patch below.
- The server's exit_words for a pre-7.1.0 trade still say "on time" (the trade's drawer uses the server's `exit.note`; not checked).

## PATCHES FOR OTHERS
1. frontend/src/pages/v12/charts/Candles.tsx (shared chart; owner of the chart / lead). Verified in a scratch copy (see 5).
   old:
```
    const plotW = Math.max(200, (el.current?.clientWidth ?? 700) - 80);
    const pad = Math.max(3, Math.ceil((70 * rows.length) / Math.max(60, plotW - 140)));   // about 70px each side
```
   new:
```
    const plotW = Math.max(200, (el.current?.clientWidth ?? 700) - 80);
    // room each side for half the widest label (about 6.5 px a character, at least 70 px): a note on the first minutes
    // ("09:35 price = close of the 09:34 bar", about 230 px wide) was cut off at the plot's left edge (final walk, results-shell D9)
    const half = Math.min(plotW / 4, Math.max(70, ...markers.filter((m) => Number.isFinite(m.t)).map((m) => 3.25 * m.label.length + 8)));
    const pad = Math.max(3, Math.ceil((half * rows.length) / Math.max(60, plotW - 2 * half)));
```
2. frontend/src/pages/v12/ResultCard.tsx (C-C on the conversation cards).
   old: `import { isSimulatedSymbol, staleLevelOf, staleLine } from "./format";`
   new: `import { isSimulatedSymbol, staleLevel3, staleLine3 } from "./format";`
   old:
```
        <p className={`card-stale ${staleLevelOf(raw) ?? "unknown"}`} data-testid="card-stale" data-level={staleLevelOf(raw) ?? ""}>
          {staleLine(raw)}.{" "}
```
   new:
```
        <p className={`card-stale ${staleLevel3(raw) ?? "unknown"}`} data-testid="card-stale" data-level={staleLevel3(raw) ?? ""}>
          {staleLine3(raw)}.{" "}
```
   (library.css already colours `.card-stale.data`.)

## Browser tests affected
- New: frontend/e2e/zz_w9_respages.spec.ts (6 tests; synthetic fields via page.route over the seeded XYZ results).
- No existing spec needed a change: none pinned the words changed (old records' exit words, the cost sentence's rounding, the
  "data" level are not in any other spec).
