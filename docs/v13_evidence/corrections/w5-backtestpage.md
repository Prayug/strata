# w5-backtestpage: options backtest result pages (round r1, second pass)

Files changed (mine only): frontend/src/pages/v12/{BacktestView,TradeSheet}.tsx, frontend/src/pages/results/RunDetail.tsx,
new exports appended at the end of frontend/src/pages/v12/api.ts (`ExitReasonCount`, `BacktestViewWithReasons`) and
frontend/src/pages/v12/format.ts (`moneyAxisFor`); new browser test frontend/e2e/zz_w5_result_pages.spec.ts.
Not touched: charts/Histogram.tsx, any shared chart file, the engine, plan/*.py.
Sandbox: $S/sandbox/backtestpage-w5 (--with-library); scratch builds $S/dist/w5-backtestpage (the working tree) and
$S/dist/w5-bp-r1 (a scratch COPY of frontend/src, $S/w5bp_fe, with patches R1 and R2 below applied, to prove them);
sandbox server on :8860 (stopped at the end).

## Patches of the first pass applied
- w4-account patch 2 (BacktestView `bt-account-rules`): link now `/account?backtest=<id>` (Account.tsx reads `backtest` first, then
  `result`) and reads "Would these trades have passed a prop-firm evaluation or funded account's rules?". No spec referred to the old text.
- w4-assistant patch 4: already done by the first pass (exit_reason shown per row, net price as credit/debit). `exit_rule` per row is
  not shown in the table (the drawer's rule sentence already comes from the trade view's `exit.rule`).
- w4-futures patch 3 (charts/Candles.tsx `priceFormat`): NOT applied: Candles is shared by StudyView, TradeSheet, Compare,
  SessionSheet and futures DaySheet, so neither page engineer edits it (rule of this pass). Left to the futures/shell owner.

## 1. SPECIFIC (1) / #197 #221 #229, triage A3 rest: a count and a filter per exit reason: DONE (waits for the server field)
- Wrong: the page could say only when an exit happened (on time / later), not how many trades the target, the stop or the planned
  time closed; no filter by rule.
- Root cause: the view carried no count per reason; the page must not count rows itself.
- Change: BacktestView reads `view.backtest.exit_reasons` ([{reason, label, count}], the "assistant" engineer's field), keeps the
  entries with count > 0, and when there are two or more: "How were the trades closed?" says "By the rule that closed them:
  373 profit target · 314 stop", each a button that filters the trade list; the trade list gets a "Which rule closed the trade"
  toggle group ("Every rule", "Profit target 373", "Stop 314" ...; the count is the server's) filtering on each row's
  `exit_reason`. Labels are the server's `label` (REASON_WORDS only as fallback). Without the field: no count, no filter, nothing
  derived (the per-row reason words stay). The section's timing lede is shown only when there is a non-on-time exit, as before.
- Tests (e2e, seeded SYNTHETIC XYZ backtest, reasons and counts added by stand-in routes): "the count of trades per rule is the
  server's, and each rule filters the trade list"; "without the server's count per rule the page shows none and counts nothing itself".
- Seen: the first test fails on the first-pass build ($S/dist/w4-backtestpage: "By the rule that closed them: 6 profit target · 3
  stop" not found) and passes on mine (3 repeats, stable). The sandbox server does not send `exit_reasons` yet
  (GET /api/lib/results/a3284eff6108 -> backtest.exit_reasons None), so on real records the page shows nothing new until it does.

## 2. SPECIFIC (2): room in the drawer's exit line: DONE (no fields built)
- TradeSheet "How it was closed": the timing sentence and the rule sentence are now in one `trade-exit-block`, with a comment
  marking where the reached/carried-out minutes, the waited-for leg and the trigger basis go once their names are final.
  Test: "a trade's page keeps its exit sentences in one block ...".

## 3. SPECIFIC (3) / triage rank 10 / A11 / #231 (and the JSON part of #232, #297): withheld results print unconfirmed figures
- Every path checked: (a) /r/<id> backtest: BacktestView and its trade list/drawer are drawn ONLY for status "confirmed"
  (Result.tsx), trades are fetched only when confirmed, and BacktestView's error boundary (raw-record link) wraps only a confirmed
  view; MissingPrices shows counts of missing contract-days, never result figures. (b) /results/<id> older runs: the legacy run
  record has no withheld status (grep of api/app.py, api/results.py: none; sandbox runs table: done/error only); a run without a
  result shows no figure (w4). (c) The ONE place that prints them: frontend/src/pages/v12/Result.tsx `Withheld`, the
  "Not confirmed" disclosure with `JSON.stringify(v.unconfirmed)`. Result.tsx is not my file: patch R1 below.
- Reproduced: e2e "a withheld backtest shows none of its unconfirmed values ..." (synthetic withheld view with net_pnl 7335.41,
  p_value 0.228) FAILS on the working tree (`unconfirmed` disclosure count 1) and PASSES on the scratch copy with R1 applied.
  It is in my spec as `test.fixme`: remove `.fixme` when R1 is applied.

## 4. #264: sorting the losing trades by "After costs" did nothing visible: FIXED
- Wrong: after "Lost money", the first click on "After costs" sorted best first, i.e. the smallest loss first; and the heading was
  `<button role="columnheader">`, so it is not found or announced as a button (the persona's tool, and drive.mjs click_role
  ["button","After costs"], timed out on it: reproduced on the sandbox, /r/a3284eff6108).
- Change: the sortable headers are `<span role="columnheader" aria-sort>` holding a real `<button>`; the first click on
  "After costs" sorts worst first while only losers are shown (best first otherwise).
- Test: "sorting the losing trades by After costs puts the worst loss first, and the heading is a button": fails on the w4 build
  (button not found), passes on mine.

## 5. #335: the account chart's axis reads "$100K, $100K, $100K" for a $9 move: FIXED
- Root cause: EquityChart used moneyAxis, whose resolution above $10,000 is $100.
- Change: format.ts `moneyAxisFor(lo, hi)` (new export): whole dollars when the shown range is under $1,000 on values of $10,000 or
  more, cents under $5, moneyAxis otherwise; EquityChart passes the range of its points and the starting value.
- Test: "the account chart's axis writes ticks that can be told apart over a small range" (Node-side, imports format.ts; the chart
  is a canvas). It asserts the old formatter's "$100K" x3 too. Not seen on a real record (no sandbox backtest with so small a move found).

## 6. #263: settlement value vs the chart's 16:00 price: FIXED (a caveat, no figure)
- The trade drawer's underlying caption now says, only when a leg was settled at expiration (`exit_basis` or a settled
  exit_reason), that a settled leg is valued against the official close, which can differ by a few cents from the last one-minute
  price marked on the chart (the server already writes "its value against the official close" on the leg).
- Test: "a trade with a leg settled at expiration says the settlement uses the official close" (note present when settled, absent
  when not).

## 7. #248 (older run page): "Max BP used $58,354, 58% of equity" on a one-call strategy: FIXED
- Root cause (checked on sandbox record 36bee31938cd): diagnostics.exercises = 1; the bp_used peak is 2024-12-20, the entry day of
  the one trade with exit_reason "exercised" (held into 2024-12-23): the shares' value counted as buying power. The page said nothing.
- Change: KpiStrip takes the record's `diagnostics.exercises`; the Max BP tile's subline adds "· 1 exercise into shares" and its
  hint says buying power counts the shares' whole value while they are held, so the largest figure can come from those days. The
  page states the count only; it does not claim which day the peak was.
- Test: "the older run page says a run's largest buying power can come from an exercise into shares" (synthetic run; with 0
  exercises no note). Seen on the real sandbox record: "MAX BP USED $58,354 58% of equity · 1 exercise into shares".

## 8. #333: the trade drawer does not scroll with the keyboard: patch R2 (ui.tsx, not mine)
- Root cause: ui.tsx `Sheet` focuses the dialog element; the element that scrolls is `.v12-sheet-body` (v12.css:126), so
  PageDown/Space go nowhere. Reproduced by e2e "the trade drawer scrolls with the keyboard" (scrollTop stays 0 on the working
  tree); passes on the scratch copy with R2. In my spec as `test.fixme`: remove `.fixme` when R2 is applied.

## Judged not a page defect / rejected here
- #227 / #302 ("before costs" vs "no costs" differ on target/stop plans): the cause is rank 1 (triggers on slipped prices), which
  the engine engineer is removing; once exits are checked on recorded prices the same plan at other costs has the same exits, and
  older records are marked by affected.py. A page sentence now would describe the old engine; the trigger-basis field (name not
  final) is to be wired by a later pass.
- #200 (one big winner not pointed out), #294, #281, #326, #327: sentences the server writes (insight/audit): "assistant"/"eng".
- #201 / #224 (random direction next to the headline): the headline and lead are Result.tsx and the server's answer; the backtest
  view carries no random-direction field I could show. Patch for the assistant engineer: put it in the lead (A13).
- #318, #284, #219, #220, #249, #256, #286 are futures pages (FuturesResult / v13/futures), not mine.

## NOT done
- #252 / #277 (histogram reads as 23 losers; grey $0 bar): charts/Histogram.tsx, the study-page engineer's in this pass.
- #324 / #328 (stray "16 Oct" tick on the equity axis): charts/TimeSeries.tsx `tickMark` is shared (ResultCard, Compare, futures,
  account, discover); not investigated further, no patch.
- #280 (the price-minute table in the drawer cannot be paged): the Table/TableToggle of ui.tsx and Candles.tsx (shared).
- #314 (entry/exit labels overlap on the drawer's candles): Candles.tsx (shared).
- #276 (equity curve below the fold when asked for): layout decision, left.
- A11 rest on Result.tsx: #211 ("withheld" next to "Confirmed: ..."), #212 (the reason of an empty result hidden in the
  assumptions), #296 (engine version in the check detail vs the footer), #297 (a lookup with no trades called "a check failed"):
  Result.tsx / server, not mine.
- Specific (2) fields and the trigger-basis sentence: deliberately not built (names not final).

## Tests run
- `PW_CHANNEL=chrome E2E_PORT=8862 E2E_DIST=$S/dist/w5-backtestpage pnpm exec playwright test e2e/zz_w5_result_pages.spec.ts
  e2e/zz_w4_result_pages.spec.ts`: 10 passed, 2 skipped (the two fixme tests) before items 6 and 7 were added; items 6 and 7 then
  1 passed each. Final run (fresh build) of zz_w5 + zz_w4 + zz_v12: 19 passed, 2 skipped (the fixme tests). `--repeat-each=3` of the w5 spec: 12 passed, 6 skipped.
- `e2e/zz_v12.spec.ts` (backtest page, trade filters, drawer, missing-prices panel) on my build: 7 passed.
- Against the first-pass build $S/dist/w4-backtestpage (without my changes): the reason-count, drawer-block, sort, settlement and
  exercise tests fail (the axis test is Node-side and asserts the old formatter's defect itself);
  the two fixme tests (un-fixme'd copy) fail on the working tree's build and pass on $S/dist/w5-bp-r1 (R1 + R2 applied).
- `pnpm typecheck`: clean. `python -c "import strata.api.app"`: ok. No backend file touched, no backend test run.

## PATCHES FOR OTHERS
R1. Result.tsx owner (frontend/src/pages/v12/Result.tsx, `Withheld`), triage rank 10, honesty: never draw the unconfirmed values.
   OLD:
```
      {v.unconfirmed && (
        <div className="mt-4">
          <Disclosure label="Not confirmed" testid="unconfirmed">
            <p className="v12r-note">These values come from a calculation whose check failed. They are not results.</p>
            <pre className="v12r-json">{JSON.stringify(v.unconfirmed, null, 2)}</pre>
          </Disclosure>
        </div>
      )}
```
   NEW:
```
      {/* the unconfirmed values of a withheld result are never drawn, not even as raw JSON (round r1, triage rank 10): a figure
          on a result page is read as its answer, whatever the note above it says. The reason it is withheld is said above. */}
```
   (Disclosure stays imported: it is still used by Calculated.) Then remove `.fixme` from the withheld test in
   frontend/e2e/zz_w5_result_pages.spec.ts. Typecheck of the patched copy: clean.
R2. ui.tsx owner (frontend/src/pages/v12/ui.tsx, `Sheet`), #333: focus the element that scrolls.
   OLD `  const ref = useRef<HTMLDivElement>(null);` (inside Sheet; unique in the file)
   NEW `  const ref = useRef<HTMLDivElement>(null);\n  const body = useRef<HTMLDivElement>(null);`
   OLD `    ref.current?.focus();`
   NEW `    // the body is what scrolls: focused, PageDown, Space and the arrow keys scroll the sheet (round r1 #333)\n    body.current?.focus();`
   OLD `<div className="v12-sheet-body">{children}</div>`
   NEW `<div ref={body} className="v12-sheet-body" tabIndex={-1} style={{ outline: "none" }}>{children}</div>`
   Then remove `.fixme` from "the trade drawer scrolls with the keyboard" in zz_w5_result_pages.spec.ts.
R3. assistant (plan/library.py, backtest view): the page reads `backtest.exit_reasons` = list of {reason, label, count}: `reason`
   exactly the trade rows' `exit_reason` value (so the filter matches rows), `label` the words to show ("profit target", "stop",
   "planned exit time", ...), `count` over every trade of the result; entries with count 0 may be left out; order = the order to
   show (largest first suggested). The page shows them only when there are two or more.
R4. assistant (A13, #201/#224): a random-direction backtest's `answer.lead` should start with "Random direction (seed N), a
   baseline, not a rule"; the page draws the lead as given.
R5. futures/shell owner: w4-futures patch 3 (Candles `priceFormat`) still open; Candles.tsx is shared.

## Browser tests affected
- New: frontend/e2e/zz_w5_result_pages.spec.ts (8 tests + 2 fixme waiting for R1 and R2).
- Touched behaviour, still passing: e2e/zz_v12.spec.ts (backtest page: trade filters and drawer), e2e/zz_w4_result_pages.spec.ts.
- The sortable trade-table headers changed from `button[role=columnheader]` to `span[role=columnheader] > button`: a spec that
  clicks `getByRole("columnheader", { name: "After costs" })` still works; none of the existing specs clicks them.
