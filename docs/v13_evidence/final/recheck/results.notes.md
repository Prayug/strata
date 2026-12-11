# Recheck: result pages and the Library after the last pass (fb9a3c5), server :8850, sandbox final-check
Start 10:48 PT, end ~10:58 PT.

## (1) Why a result is out of date: all 48 stored results (/api/lib/entries limit 500, total 368)
- My reading of plan_results/<id>.json: 7 records engine 7.2.4 (unmarked), 2 engine 7.1.0 (affected), 39 no engine_version.
- Last stored session (own read of market/datasets/yahoo/{SPY,QQQ,IWM}/.../1d/daily.parquet and 1m 2026.parquet): 2026-12-10 for all three.
- "data" (3): 227b22a85533, 1cc5435f8541, 848575d1b2e7: plan.period {} (no end), sessions.last 2026-12-04, not_evaluable 0 -> 4 sessions
  (12-07..12-10) stored after: TRUE. No correction of the unevaluable kind applies (ne=0). They also carry "no engine version" (older);
  the one-line notice names only new sessions; the older engine is in "What changed". Acceptable.
- "older" (6): 72f8c2c20b1d 19b9db96a485 78b98717c752 3ecdcc276758 bca850192365 7b07d0407d03: period end fixed 2026-12-04, ne 0: TRUE.
- "affected" studies: 6af032d47cd7 (ne 2), 09541381a8ba (ne 1), 9728d814db29 / 48f1880a8146 (ne 5775): the unevaluable correction applies: TRUE.
- 28 backtests "affected": no exit_kind in their _trades (own read of 12c8f11b3093, 86c630f46065): TRUE.
- 7 current (7.2.4) unmarked: tested end 2026-12-10 (backtests) / sessions.last 2026-12-10 (studies) = last stored session: TRUE.
- Each result page's notice (Playwright over all 48 /r/<id>) starts with the sentence of its level: 48/48 match the Library mark.

## (2) Older runs: 45 pages (/results/<id>): 30 marked (all backtests: only backtest runs are marked; 147 = all marked), 15 unmarked (8 study, 7 backtest)
- 30/30 marked show a notice; 15/15 unmarked show none.
- Words differ: row "May change: a correction made since applies to it"; page "This run may be out of date. <notice>" (RunDetail.tsx:170). Introduced by
  the last pass (C-D gave run entries level "affected"; the page sentence was not changed).
- Truth of notices (own computation): 9f3845ecbf6d drawdown from capital -0.36% (-$360) TRUE; dc071462f6fd -1.353% TRUE;
  9c2d34a895ca buy-and-hold 51.59% from 2024-01-18 close to 2026-11-23 close = 0.51586 TRUE (from the close before: 52.93%).
- 102 study runs (engines down to 1.0.0) carry no mark at all, while a result with no engine version is marked "earlier engine". Awkward, not false.

## (3) Library filters (page vs API)
- any 368; "no" 180 (0 marks); "may change (a correction applies)" 179 = 147 runs + 28 bt + 4 studies; "earlier engine" 6; "may change (new data)" 3. All equal to API.
- Grouping: 30babe0c4459 (2% question) filed in ce1090fb14db3 titled "...at least 1%..." with its parent chain: per contract. r86c630f46065 holds 3 page results from
  86c630f46065, which itself sits in the time group t9728d814db29.

## (4) Same question again
- Study: /r/6af032d47cd7, Change and run again, -1 -> -2, Check, Run: opened /r/30babe0c4459 with "This exact question was already answered on 11 Dec 2026, 10:40: ...";
  no new json in plan_results (49 before/after). 30babe0c4459 created 18:40:15Z = 10:40 PT: TRUE.
- Backtest: /r/923a6edf7263 commission 0.65 -> 1: new /r/9944ffd314f8 (9.3 s), reading "commission $1.00 a contract". Same again: opened 9944ffd314f8 in 0.9 s with
  "already answered on 11 Dec 2026, 10:54"; only 9944ffd314f8.asked.jsonl added, no new result json.
- Earlier-code identical plan: 30babe0c4459 (same plan as dc7c39b971eb, other code_fingerprint) says "Run again from How often ... at least 1% ... (changed: ... -1 → -2) (11 Dec 2026, 09:46)":
  the "(changed ...)" is the PARENT's own title; between parent and this result nothing changed. Nothing on the page says it was calculated again because the code changed.
  Its heading is "(no question was recorded)" (record question "").

## (5) Run again from
- f482a0fc0c81 vs 86c630f46065: "706 trades, +$5,988.00 ... 709 trades, +$5,868.00": own sums of _trades pnl 5988.0 / 5868.0, counts 706/709 TRUE.
- 9944ffd314f8 vs 923a6edf7263: "709, +$4,946.30 ... 709, +$4,450.00" TRUE (headline of 923a; own sum 4450.0, commissions 1418.0 = 709x2x$1).
- Study 30babe0c4459 vs dc7c39b971eb: 342 / 57.3% (196/342) both TRUE.
- Older backtests 86c630f46065, a056957201e7, 12c8f11b3093: rows "Planned closing time; how it was carried out was not recorded"; 12c8f11b3093 has 3 rows
  "later than planned" (exit 15:31/15:42/15:39 vs plan 15:30 in stored _trades: true). Newer f482a0fc0c81, 9944ffd314f8, 923a6edf7263: "Planned closing time, on time".
- Costs 9944ffd314f8: "$5,868.00 ... commissions $1,418.00 ... $4,450.00" TRUE; breakeven $4.14 = 5868/1418 TRUE. Sentence repeats "Before costs the trades made $5,868.00" and
  "Before any cost these trades made $5,868.00" (cosmetic). 86c630f46065 breakeven $4.24 = 5988/1412 TRUE.
- Chance sentence 30babe0c4459: headline "3.9 points higher than the 53.4% on the 8,181 sessions" and "a difference of 3.9 points or more": own 196/342=57.31, (4563-196)/(8523-342)=53.38 -> 3.93: same, TRUE.
- 12c8f11b3093 Total +$774.00: own sum 774.0 TRUE.
- Title of 9944ffd314f8: "Strategy A, gross (no commission, no slippage) (changed: ... 0 → 0.65) (changed: ... 0.65 → 1)" with $1.00 commission: the title says "no commission". Pre-existing mechanism (changedQuestion appends).

## Not reached
- Session chart note clipping (trade sheet did not open in my attempt). (6) first-walk "fine" items not re-walked except what is above.

## Session chart (late addition, 10:57)
- /r/9944ffd314f8, trade 1 (19 Jan 2024) sheet: the note "One-minute candles of the session, New York time, with the entry and the exit at the underlying's price." is whole, not clipped.
  In the chart the entry tag "in 09:35 $477.285" (3 decimals; axis marker and text say 477.29) sits over the lowest axis label "$477.00", which is cut. Cosmetic. Screenshot sheet_9944ffd314f8.png.
