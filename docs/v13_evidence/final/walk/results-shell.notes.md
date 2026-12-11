# V13 final verify: result pages, running again, the shell
Verifier: results-shell. Server http://127.0.0.1:8850, data folder sandbox/final-verify (copy). Started 09:42:59 PST, stopped about 10:03 PST.
All scripts, outputs and screenshots are in this folder (p1_bt.mjs, p2.mjs, p3.mjs, p3lib.mjs, p4.mjs, p4b.mjs, p5*.mjs, p6*.mjs, p7.mjs, p8.mjs; *.out; *.png).

## What I changed on the shared copy (through the page, as a user)
- 6 new results: f482a0fc0c81 (backtest re-run of 86c630f46065), 763d2ccf9ab8 (study re-run of 9728d814db29), 106db660ef04 + dc7c39b971eb (study 6af032d47cd7 with -1 -> -2, twice), f33b51e694ad + 923a6edf7263 (backtest f482a0fc0c81 with commission 0 -> 0.65, twice).
- 4 builder backtests started and cancelled (old runs DB): 4c71244e2eaf, 5d2f612269a5, a3116517005a, fcfa8db68605.
- Opened the bell: the 19 unread notes are now marked read.
- Pressed Data > Readiness > "Re-check without a key" once (job 43368ffa8f23): it made 4 real requests to Alpaca (see defect D1).
- No stored record changed: sha256 of every plan_results/*.json before (sha_before.txt) and after (sha_after.txt) identical for all old files; 12 new files = my 6 results.

## (1) Out-of-date backtest, run again
- /r/86c630f46065 "Strategy A, gross (no commission, no slippage)". File plan_results/86c630f46065.json sha256 84b233fa5ec71ce6c665ac087647adf35ab8d51578bcc9f335d0d5c9da2bf62c, unchanged after the re-run.
- Note shown: "This result may change: a correction made since applies to it. Running it again ... saves the new result beside this one, which is kept as it is. Run it again". Which correction is only behind "What changed" (collapsed): engine not recorded (7.0.3 or earlier); "At the money" now counted over listed strikes; partly-stored sessions now priced; price age measured from bar start; "It holds 1 trade taken inside a gap of the stored strikes ... trade 289 (SPY 2025-03-31 ...) Its trades and every figure would change"; skipped-entry relabel; "4 sessions were stored after its last one (2026-12-04)".
- "Run it again" scrolls to and opens "Change and run again"; Check 823 ms; Run 8.8 s; new address /r/f482a0fc0c81; page says "Run again from Strategy A, gross (no commission, no slippage) (7 Dec 2026, 13:03)"; old page now says "This was run again: ... (made on this website, 11 Dec 2026, 09:43)".
- Figures old -> new: 706 -> 709 trades; $5,988.00 -> $5,868.00; to 4 Dec 2026 -> to 10 Dec 2026; 2025 247 trades +$4,748 -> 246 +$5,100; 2026 230 +$4,449 -> 234 +$3,977; median -$77 both; max drawdown -$4,798 both; break-even commission $4.24 -> $4.14.
- My reconciliation from the two trade lists: only in old = 2025-03-31 (-$352, the gap trade); only in new = 2026-12-07..10 (+182, -33, -316, -305 = -$472). 5,988 + 352 - 472 = 5,868. Exactly what the old "What changed" predicted.
- The new page does not say how it differs from the one it was run from (no old/new figure line). It does list "1 session was skipped because the strike ... falls in a gap ... It was 31 Mar 2025." (honest but awkward).

## (1b) Out-of-date study, run again
- /r/9728d814db29 sha256 bdc2eb8c9b6ea3634426cfc81968075953bec379a152596ff5dc8fa3999cc2aa, unchanged.
- "What changed": a session where a condition could not be checked is now in neither count nor baseline; "4 sessions were stored after its last one (2026-12-04)".
- Check 112 ms, Run 357 ms -> /r/763d2ccf9ab8 "Run again from ... (7 Dec 2026, 12:37)".
- Old -> new: All sessions 2,720 (1,385, 50.9%) -> 2,724 (1,388, 51.0%); -0.1..0: 827 -> 828; 0..0.1: 839 -> 840; 0.25..0.5: 88 -> 90; others equal. Difference = the 4 new sessions; the condition correction changed nothing visible. New page does not say so.

## (2) Change and run again
- Study 6af032d47cd7, "Condition 1, right side: value (compared with <=)" -1 -> -2. "What changes" lists "-1 -> -2"; reading "previous session closes at least 2% below"; new page title "How often does SPY close green after being down at least 1% the previous day? (changed: condition 1, right side: value (compared with <=): -1 -> -2)"; result 57.3%, 196 of 342. Run 365 ms. Same change again: 322 ms but a NEW address (106db660ef04 then dc7c39b971eb), files identical apart from id/created/seconds/origin.seq.
- Backtest f482a0fc0c81, commission 0 -> 0.65. Reading "Costs: $0.65 commission per contract each time it is bought or sold"; page subtitle "commission $0.65 a contract"; commissions $921.70 = 709 x 2 x 0.65. Run 7.07 s. Same change again: 7.33 s, recalculated, NEW address (f33b51e694ad then 923a6edf7263). Library shows the two identical entries one under the other.

## (3) Cancel from the running-job row
- Visual builder, profit target 50 -> 46, Run backtest -> /results/5d2f612269a5; row "working on 1 job 0:02 Cancel..." appeared 2.3 s after the click (3 s poll).
- List: "SPY 30DTE put credit spread running, 56% done · 0:05 · session 2023-10-09 (696/1243)" while the page behind said 63%.
- Cancel click -> "Cancelling…" at 44 ms -> row gone at 150 ms. Server job status "cancelled", finished in the same second. Page: red box "Run cancelled: cancelled".
- Same from the Library page (job fcfa8db68605): row gone 547 ms after the click, nothing on screen says it was cancelled.
- No new Library entry after either cancel (entries compared before/after).

## (4) Trade list of a large backtest (/r/83c019ee8086, Strategy D 3% slippage, $0.70, 706 trades)
- First trade row visible 868 ms after navigation.
- Totals row "All 706 trades, the result's own total -$11,013.72" = sum of the 706 rows from the API (-11,013.72). The 29 rows drawn on screen sum to +$145.76 = API rows 1..29.
- Costs: before -$2,908.00, slippage -$7,117.32, commissions -$988.40 (= 706 x 2 x 0.70), after "-$11,014" (rounded; headline -$11,013.72).
- Trade 1 sheet: 125 ms to open; arithmetic checked (353.00 - 20.25 - 1.40 = 331.35). Session chart of SPY one-minute candles with in/out marks.
- Keyboard: ArrowRight to next trade loaded: 32–66 ms (15 presses); 10 quick presses land on trade 36 in 635 ms and the list row is highlighted. Escape closes, focus back on the row.
- Late exits: filter "Later than planned" = 3 of 706 (7 Apr 2025 15:31, 5 Nov 2026 15:42, 19 Nov 2026 15:39); total row then says "every trade of the result, not only the rows shown". Sheet: "No trade had been recorded in the five minutes before, so it waited and closed 1 minute later, at 15:31".
- Exits never carried out: none of the owner's 28 backtests has one (checked every trade list), not reached.

## (5) Shell
- Tab order (1480 and 1100): Skip to the page, STRATA, Ask, Library, Discover, Futures, Account rules, Tools, Data, Settings, bell, ⌘K, then the page. Skip link visible on focus; Enter puts focus on #main; next Tab = Library search.
- Cmd+K opens in 24–31 ms, focus in the input; Tab stays inside; Escape closes and gives focus back (input or ⌘K button). "Library" -> Pages: Library, Enter goes to /library, focus on h1 "Research". "g" then "l" -> /library; "g d" -> /data.
- Cmd+K cannot find Library results by title words: "reverse" only research sessions; "Strategy D" only pages/strategies; "Common sessions" -> "Nothing here contains every word typed. Saved research is in the Library; ...".
- Tools menu: opens with focus on "Simple" and its tooltip; first Escape leaves the menu open; second Escape closes it, focus back on Tools.
- Bell: list "What happened while you were away"; Escape returns focus to the bell.
- Data: "Loading" at 150 ms, "measuring the space used…" at 400 ms, sizes at 900 ms ("market 2.4 GB · results 242.6 MB · download cache 49.1 KB"). No failure; but nowhere says the copy is offline; Collector shows "Status On, next cycle Fri 01:20 PM". "Re-check without a key" contacted Alpaca (D1).
- Settings: loads, no errors. Status: "The assistant is switched off in this copy of Strata: it was started in offline mode ..." (the only place offline is said).
- 1100x700: top bar fits on one line, Tools menu fits, result page no horizontal overflow, trade table all columns.
- Console errors: none on any page except the deliberate /r/000000000000 (two 404s, page says "There is no saved result with the id 000000000000. Open the research library"). Failed requests: only aborted /api/lib/stream and job streams on navigation (normal), and that 404.

## Defects (detail in the structured result)
D1 serious, already before V13: in this offline copy, Data > Readiness > "Re-check without a key" made 4 real requests to data.alpaca.markets / paper-api.alpaca.markets (401 nginx, 281/79/291/78 ms; GET /api/data/access/alpaca). strata/data/providers/access.py and api/tasks.py "alpaca_access" never read STRATA_OFFLINE (route from V6, b9960a1).
D2 annoying, V13: same question asked again from "Change and run again" recalculates (backtest 7.3 s) and stores a duplicate at a new address (f33b51e694ad / 923a6edf7263; 106db660ef04 / dc7c39b971eb). backend/strata/api/plan_api.py _run_from "always calculates"; RunAgain.tsx comment assumes the same id.
D3 annoying, V13: unrelated page re-runs are filed in one group titled after the first one: study dc7c39b971eb says "Part of Strategy A, gross (no commission, no slippage)"; Library group "Strategy A, gross (no commission, no slippage) 6 results" holds two SPY studies.
D4 annoying, V13: Tools menu opens with focus on "Simple" (tooltip shown); first Escape does not close it.
D5 annoying, before V13: ⌘K does not search Library results; Tools menu says "⌘K searches everything".
D6 cosmetic, V13: cancelling from the job row: the row just disappears; on the Library nothing says the job stopped. Job list progress lags the page (56% vs 63%).
D7 honest-but-awkward: new result after "Run it again" does not state how its figures differ from the old one.
D8 honest-but-awkward: the visible stale line does not name the correction ("a correction made since applies to it"); the name is under "What changed".
D9 cosmetic, unknown: session chart note label clipped "35 price = close of the 09:34 bar" (study 763d2ccf9ab8, 4 Jan 2016); trade chart price tag "$477.29" printed over the "$477.00" tick.
D10 cosmetic, unknown: rounding: costs section "made the loss $11,014" / "-$11,014" vs headline and total row "-$11,013.72"; price cells "$21.631" next to "$13.6188".
D11 cosmetic, before V13: /results/5d2f612269a5 after cancel shows a red error box "Run cancelled: cancelled" (line from 0107f71, 24 Nov).
D12 honest-but-awkward: changed result keeps the old question as its title: "Strategy A, gross (no commission, no slippage) (changed: commission per contract ($): 0 → 0.65)" for a result with commission.
