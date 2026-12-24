# V13 audit: what was wrong, what was corrected, and which stored results to trust

Written 2026-12-11 from the auditors' and engineers' reports and from the code as it stood at about 06:20 PST (engine
`ENGINE_VERSION = "7.2.1"`). Every statement below is taken from a report or read in the code. Where a report says something
was corrected and the code does not show it, this document says so. Section 6 lists what was still open when this was written.

Completed at about 07:25 PST (engine `ENGINE_VERSION = "7.2.3"`) with what happened after: the corrections that came from ten
simulated users and from an independent recalculation of their answers (section 4.13, and 2.17-2.18 for stored results), and an
updated section 6. The report to the owner is docs/V13_REPORT.md.

Completed again at about 09:20 PST (engine `ENGINE_VERSION = "7.2.4"`) with the second adversarial review (21 findings, section
4.14), what eleven held-out simulated users found on the build of 07:31 (43 items, section 4.15), the corrections made for both
by 09:06 (the page integrator's report, fixes/w8-frontend.md, included), and an updated section 6. Sources: the review's own files (docs/v13_evidence/audit/review2/), the users' triage and the
lead's decisions (docs/v13_evidence/users/round2/), the engineers' accounts w7a-*, w7c-*, w7-{studypage,comparepage,backtestpage,
shell,library,lab}, w8-backend and w8-frontend (docs/v13_evidence/corrections/), and the code.

Brought up to date at about 11:00 PST (engine still 7.2.4) with the final walk: four verifiers on the final build and a copy of the
owner's data (45 defects), the last fix pass of five engineers (commits fa08cc7, be2ce72, cf67739, fb9a3c5), and three corrections
of the same hour: the figures check and a date written day first (67c9ca1), the page-load wait (a7151d8) and the Library warm-up
(be2ce72), all in section 4.16. Sources: final_walk/*/notes.md and final_walk/LEAD.md (docs/v13_evidence/final/walk/), the accounts
fixes/w7-w9*.md, w9-integrate.md, w9-libwarm.md and w9-pageload.md (docs/v13_evidence/corrections/), and the commits.

Brought up to date at about 11:25 PST with the independent re-check of the last pass (three new verifiers, 10:48-11:01, 22
defects of which 17 new) and the corrections of commit 78ef996, in section 4.17, and the futures form of commit 3de2765 (W-6, now
in part). Sources: docs/v13_evidence/final/recheck/ (_result.json and the three notes), fixes/w11-recheck-fixes.md and
fixes/w10-futures-form.md, and the commits.

## 1. In short

Three passes examined the repository, and five later sources added to them (293 defects in all; 257 corrected, 36 of them in part;
35 not corrected; 1 judged designed behaviour):

| pass | what it examined | defects found | corrected | not corrected |
|---|---|---|---|---|
| First audit | the options backtest engine, the statistics and what results claim, the study engine, the stored data and time handling, the API, database and security, and the assistant bridge, all on sandbox copies of the stored data | 82 (13 high, 29 medium, 40 low) | 75 | 6, plus 1 judged to be designed behaviour |
| Second audit | the Mac application, the pages, the saved results, and an independent recalculation of 26 studies and 9 options backtests (about 7,800 trades) from the raw files with code that does not import Strata | 22 (3 high) | 22 (two of them in part) | 0 |
| Adversarial review | the code written during V13 (futures, research laboratory, account simulator) and, again, the options engine and the statistics | 40 (11 high) | 37 (six of them in part) | 3 |
| After this document (section 4.13) | what ten simulated users found on a sandbox copy of the application (350 issues, users/TRIAGE.md in docs/v13_evidence) and an independent recalculation of 32 of their answers from the raw files | 22 (8 high) | 20 (three of them in part) | 2 |
| Second review (section 4.14) | the night's code as committed at cb69adb: the options engine and its audit, the result store and its reuse, the pages and the API surface | 21 (4 high, 8 medium, 9 low) | 18 (two of them in part) | 3 |
| Held-out users (section 4.15) | eleven new simulated users on the build of 07:31 (engine 7.2.3), on a sandbox copy | 43 items (3 blockers) | 38 (14 of them in part) | 5 |
| Final walk (section 4.16) | four verifiers on the final build's pages, on a copy of the owner's data; two real assistant turns | 46 (3 serious, 2 of them new in V13) | 35 (eight of them in part) | 11 |
| Re-check (section 4.17) | three new verifiers on the pages the last fix pass changed (tree fb9a3c5), on a copy of the owner's data; 403 figures compared | 17 new (22 reported, 5 already in 4.16) | 12 (one of them in part) | 5 |
| total | | 293 | 257 | 35, plus 1 designed |

A further defect in the research harness, found during the final adjudication of the research programme, is corrected too
(section 4, research harness table, last row; it is outside the 144 of the first three passes and the 293 in all).

The three things to know first:

1. **Which stored results may hold wrong figures.** Options backtests with several positions where an entry was skipped as
   "a position was already open"; backtests with percent-out-of-the-money or fixed strikes; any options backtest that entered
   while the money (or its target strike) fell in a gap of the stored strike ladder (on the snapshot of your library: 21 stored
   backtests each hold exactly one such trade, SPY 2025-03-31 09:35); backtests whose trades overlap (their chance figures);
   studies whose outcome reads several sessions ahead (their range and chance figures); studies with conditions that could not
   be checked on some sessions; studies with small counts; and, among the older engine runs, 50 of 152 whose maximum drawdown
   leaves out the fall from the starting capital. The differences measured on real data are small for most results
   (section 2 gives every measurement); the chance figures of overlapping trades and multi-session outcomes are the ones that
   were wrong by a wide margin.
2. **How the application marks them now.** Every stored plan result carries `stale` when it is read: the engine that
   calculated it, the current engine, one plain sentence per correction that applies to it (or "May be affected: ..." when the
   record cannot decide it), and whether it can be run again. The library shows a quiet "out of date" on the row; the result
   page shows a sentence and "Run it again". Older engine runs (results/<run id>) carry `notices`. All of this is worked out
   when a record is read (backend/strata/plan/affected.py).
3. **No stored result was rewritten.** Records keep the figures they were stored with. Running a plan again stores a new
   record beside the old one, under a new id, because the engine version, the data's version and (in a checkout of the code,
   which is how the installed app runs) a fingerprint of the calculation code are now part of a result's identity.

## 2. What may be wrong in results stored before V13

Each entry below is a correction that can change a figure of a stored result. The quoted sentence is the exact text
backend/strata/plan/affected.py adds to `stale.reasons` (prefixed "May be affected: " when the record cannot decide it).
`stale` is applied only to records calculated by an engine older than the version that carries the correction (or with no
engine version recorded; 39 of the 41 plan results in the snapshot of your library have none, so every correction is checked
against them). "Run again" means the "Run it again" button, or `python -m strata.plan run` (section 7); it always calculates
anew and stores a new record.

Ordered by how much it matters.

### 2.1 Chance figures of backtests whose trades overlap (statistics-2, verification-claims-6; engine 7.2.0)
- Wrong: a backtest's p-value, t-statistic and 95% range of the average trade treated trades as independent. On a rule with no
  edge, 17-59% of histories were called unlikely to be chance when holds overlapped, and 15% with two entries a session
  (5% is right). After the correction the auditor's stored records read t -0.72 / p 0.47 and t -1.85 / p 0.07.
- Affected: plan backtests whose trades share a session or where one is entered before the previous one is closed.
- Shown as: "Its trades overlap or share a session, and its chance figures (p-value, t-statistic, range of the average) treat
  them as independent; they are now worked out on per-session sums, which gives a wider range."
- The result page also recomputes this when a stored record is read (insight says the trades overlap). Run again: yes.
- Measured on your library snapshot: every stored backtest has overlap lag 0 (they hold 706, 709 or 36 trades), so no
  comparison of stored backtests changes under the related review correction S2.

### 2.2 Ranges and chance figures of studies whose outcome reads several sessions (statistics-3, then review S1, S3; 7.2.0 and 7.2.1)
- Wrong: a study whose outcome is measured several sessions ahead was given an independent-session Wilson range and a z-test:
  29-56% false positives at a nominal 5%. The review then found the rule still missed rolling windows, a calendar period's final
  close, streaks and open-to-next-close: on real SPY "the month's final close above this close" read 1,608/2,785 = 57.7%,
  range [55.89, 59.56], p 0.00016; corrected it reads range [53.58, 61.89] and no p-value. On synthetic nulls the old range
  missed 46-53% of the time; corrected 4-6%. The block range itself missed 8-14% instead of 5% (S3); blocks are now three times
  the outcome's window, and no range is given below 12 blocks.
- Affected: studies whose measure spans 2 or more sessions.
- Shown as (7.2.0 entry `statistics-3` in the table): "Its outcome spans several sessions, so neighbouring sessions
  share part of it; its range now comes from whole calendar blocks taken as independent draws (or is not given) and it gets no
  z-test (the stored range is too narrow)." and (7.2.1): "Its outcome reads several sessions (a rolling window, a calendar
  period's final close, a streak, or an open to a later close count now), so neighbouring sessions share it; its range now comes
  from blocks three times the outcome's window (or is not given) and it gets no z-test."
- Stored records also get the caveat and lose the chance sentence when read. Run again: yes.
- Measured on your library snapshot: no stored study changes horizon (all 15 studies have outcomes of 0, 1 or 5-6 sessions);
  the ones of 5-6 sessions are flagged.

### 2.3 A gap in the stored strike ladder filled with a far strike (review E1; corrected after 7.2.1, see section 6)
- Wrong: at-the-money, percent and fixed strikes took the nearest listed strike however far, across a gap in the stored ladder,
  and the audit used the same rule so it agreed. Examples on real data: SPY 2025-04-10 an at-the-money call traded the 524 call
  with SPY at 514.61; 2026-11-20 an at-the-money put traded the 700 with SPY at 697.90.
- Measured: on 22 plans over the whole stored history, 16 identical and 6 differ, all still confirmed. SPY at-the-money call
  09:35: net -9,557.10 becomes -9,627.74; with a stop and target -9,418.39 becomes -9,340.62; a 12:00 entry -9,990.51 becomes
  -9,790.31. On the snapshot of your library 21 of 28 stored plan backtests hold exactly one such trade each (SPY 2025-03-31
  09:35, SPY 548.69, listed 547 and 550, traded 550; that trade's P&L ranges from -364.08 to +535.00): 055ff3d704f6,
  062080530bb0, 12c6f24bce80, 155f0c393fc0, 15ffe88f28b2, 28188161f50b, 42581c8b3156, 4d18f752f148, 573f04b44c79,
  71be377dbe2a, 830f87c2f082, 83c019ee8086, 86c630f46065, 8a011e379612, 9c86c59aa60b, a056957201e7, b6af98490e41,
  c4b95a2c9fb5, c4d0a176e914, d43d1b2d6296, e9e6204d25ad. The other 7 hold none.
- Shown as (engine 7.2.2, added after this section was first written): affected.py decides it from the record and the store's
  listed ladder, and marks exactly the 21 records above, each with a sentence that names the trade: "It holds 1 trade taken inside
  a gap of the stored strikes ...: trade 289 (SPY 2025-03-31 09:35, leg call: the money (548.69) lies between the stored strikes
  547 and 550, each more than half their usual spacing (1) away; it traded 550) ...". A plan that counts strikes across a gap
  (strikes / from_leg) is "may be affected" only. (Before 7.2.2 no sentence named the gap.)
- Run again: yes; the trade becomes a skip with the reason "a nearer strike may exist that is not stored" (STRIKE_IN_GAP).

### 2.4 Maximum drawdown of the older engine runs (statistics-1; engine 7.2.0)
- Wrong: the engine's maximum drawdown started its running peak at the first equity point, not at the starting capital: 50 of
  152 stored runs understate it, and 28 say 0% for an account that only lost.
- Affected: older engine runs (results/<run id>/result.json); also Calmar and the longest drawdown.
- Shown as a notice on the run page, worked out from the stored equity curve: "Its maximum drawdown (<stored>) leaves out the
  fall from the starting capital (<capital>); counted from the starting capital, as engine 7.2.0 does, its stored equity curve
  gives <corrected>% (largest fall <dollars>). The stored figures are not changed." It appears on 50 of 152 runs, the count the
  auditor found.
- Run again: yes.

### 2.5 Sessions on which a condition could not be checked (study-engine-1; 7.2.0; and review S4, 7.2.1)
- Wrong: the baseline and the denominator included sessions where one condition was false and another unknown; under `any`, a
  session true on one arm with the other unknown was counted while one false on the checkable arm was dropped (real SPY 90.5%
  against 79.7%).
- Affected: studies with `not_evaluable` sessions; studies selecting through `any` or `not`. The auditor's scan found none of
  the 13 saved studies affected by the first.
- Shown as: "A session on which a condition could not be checked is now in neither the count nor the baseline; this result has
  such sessions, so its baseline and comparison can differ." and "A session chosen through one part of an any (or not) while
  another part could not be checked is now not evaluable, so its count, baseline and comparison can differ."
- Run again: yes.

### 2.6 Order of strategies at one minute (backtest-engine-1; 7.2.0)
- Wrong: an entry at the minute another group's position exits was taken or skipped depending on the order of the strategies;
  the same plan dropped every Monday or every Friday entry depending on that order.
- Affected: plan backtests with several positions that had a moment skipped as "a position was already open"; engine-configuration
  runs with several strategies and account-wide limits. None of the 28 library backtests is affected.
- Shown as: "At one minute every position's exits now come before any position's entries; a plan with several positions could
  have had an entry skipped as \"a position was already open\"."
- Run again: yes. (The same ordering problem for a roll's re-entry, review E5, is corrected too; no stored run has rolls.)

### 2.7 Percent-out-of-the-money and fixed strikes (backtest-engine-3; 7.2.0)
- Wrong: when the strike asked for had not traded, a neighbouring strike that had was used.
- Affected: plan backtests on trade bars with percent_otm or fixed strikes. None in the library.
- Shown as: "A percent-out-of-the-money or fixed strike is now the listed strike nearest it, or no trade; before, a traded
  neighbouring strike could be used."
- Run again: yes.

### 2.8 End-of-day and modeled backtests always withheld (verification-claims-2; 7.2.0)
- Wrong: the audit demanded trade-print times that quote and model legs never carry, so every such backtest was withheld.
- Affected: withheld end-of-day or modeled backtests. None in the library.
- Shown as: "An end-of-day or modeled backtest is now audited against its own kind of price; before, it was always withheld, so
  running it again can confirm it."
- Run again: yes; it can become confirmed.

### 2.9 Small counts given the normal approximation (statistics-4 at 7.2.0, review S8 at 7.2.1)
- Wrong: a qualifying group of any size got a pooled z-test: 1 of 1 session read "fewer than 1 time in 100" (exact p 0.03).
  At an expected count of exactly 5 the z-test was still used and was about 3x too small.
- Affected: frequency studies with small counts. Stored study 09541381a8ba loses its chance sentence when read.
- Shown as (7.2.0 entry `statistics-4` in the table): "Its counts are small, and a small expected count now gets the exact test
  instead of the normal approximation." and (7.2.1): "A smallest expected count under 10 now gets the exact test instead of the
  normal approximation."
- Run again: yes.

### 2.10 Settlement against float32 closes (recompute-backtests-1; 7.2.1)
- Wrong: stored official closes carry float32 noise (687.01001) and were used unrounded at settlement: a $0.01 settlement on IWM
  2025-07-01 was paid as worthless, and the same trade made a one-day result withheld and a three-year result confirmed.
- Measured: the independent recalculation's plan 7 net was -9,990.4829 against a sum of trades of -9,990.51; corrected -9,990.51.
  Plan 10 now settles at 0.01 and is confirmed (it was withheld).
- Affected: backtests with trades settled at expiration.
- Shown as: "A position settled at expiration is now settled against the official close in cents (before, a rounded stored close
  moved the result by fractions of a cent per settled trade)."
- Run again: yes.

### 2.11 Age of a recorded price (recompute-backtests-2; 7.2.1)
- Wrong: the five-minute limit was measured from the bar's end, so a trade 301-360 s old was accepted and called "5 minutes old"
  (or "0 s").
- Measured: plan 6 (QQQ debit spread): 8 of 703 exits move from "older trade" to "delayed", net -9,572.12 becomes -9,645.31,
  still confirmed. The recalculation found one such exit each in plans 2 and 5; those were not re-run.
- Affected: any backtest with trades (the record cannot say which prices were near the limit).
- Shown as: "May be affected: the age of a recorded price is now measured from the start of its bar, which can change which
  prices count as recent."
- Run again: yes.

### 2.12 VIX of any age (data-time-2; 7.2.1) and the VIX after a market holiday (data-time-8)
- Wrong: the collector never refreshed the VIX (the record stopped on 2026-11-27) and the engine used that old close as the
  current VIX. The legacy study's VIX regime took the VIX file's previous row, which on 35 sessions was a day the stock market
  was closed.
- Affected: studies and backtests whose plan mentions the VIX. No stored plan result has a VIX condition; legacy studies'
  regime buckets change on sessions after a holiday when run again.
- Shown as: "A VIX value is no longer taken from a VIX record of any age: a session after the last stored VIX day now has no value."
- Run again: yes.

### 2.13 Buy-and-hold figure of the older engine runs (statistics-12; 7.2.0 and 7.2.1)
- Wrong: CAGR counted one session too few (corrected in 7.2.0), and the benchmark's return left out the first session the
  strategy's return includes (corrected in 7.2.1).
- Affected: older engine runs with a benchmark figure; CAGR, Calmar and exposure-adjusted return change slightly, most for short tests.
- Shown as a notice: "Its buy-and-hold figure (<x>%) starts from the first session's close, so it leaves out that session's move;
  engine 7.2.1 starts it from the close before the first session. The stored figures are not changed."
- Run again: yes.

### 2.14 Futures (review F1-F12; 7.2.1; the futures engine is new in V13)
- Wrong, among others: the daily loss limit counted a carried trade's whole result since entry, not the trade date's loss (F1);
  `level_break` let the break bar's own low decide "reversal first" (F2); the driftless baseline of `first_passage` was wrong with
  a horizon and its headline named the wrong denominator (F3).
- Shown as: "Its daily loss limit now counts a trade carried overnight against the trade date it is in, so trades and figures can
  differ."; "A level break whose break bar cannot say which level came first is now undecided (with a range), and a driftless
  baseline is given only when nearly every path reached a level; its headline counts the decided entries."; and for every futures
  record "May be affected: trades and paths cut by the end of the stored bars, the favourable excursion after a stop, sessions
  grouped by the exchange's clock, risk per contract (slippage counted once) and short-history notes were corrected."
- Run again: yes.

### 2.15 Corrections that can change a figure but have no entry in affected.py
The engineer who wrote affected.py says its table leaves out the data-layer, API, bridge and hole corrections. Those that can
change a figure:
- **A data hole inside a whole session** (recompute-studies-1): `touches`/race counted a hole as "did not happen" and "price at
  a time" inside a hole gave a stale price ($102.92 from a bar 35 minutes old). Measured: of 19 study plans in a sandbox library,
  5 change; two QQQ group studies move one session in one group (55.02% to 55.01%, 53.27% to 53.25%); the other 3 were the
  auditor's own reproductions. Not marked.
- **Study fields corrected in 7.2.0 with no stale entry**: daily volume rows that cannot be right (study-engine-2; IWM's share of
  the day's volume by 10:00 went from 115.20% to 12.73%), trading day of the month counted from stored rows (study-engine-4; SPY
  month-ends 408 to 407), zone "GMT" read as London time (study-engine-5), Yahoo minute volumes (study-engine-6). No saved plan
  in the snapshot uses these, but they are not checked against your real library.
- **Legacy events** (data-time-3): the events table held only the demo generator's simulated schedule and was applied to SPY,
  QQQ and IWM (SPY event days 62; now 0). Legacy results only; not marked.
- **Front-month implied volatility on 13:00 closes** (data-time-10): the stored iv.parquet keeps its old values on the 11 shortened
  sessions until it is derived again (e.g. 2024-12-24 0.0255 becomes 0.0637).
- **Dollar targets and stops after a staged exit** (backtest-engine-4; 0 of 152 stored runs) and **a dollar trailing stop after a
  stage** (review E4; none of 169 engine runs in the sandbox library): engine-configuration runs only.

### 2.16 Measured as harmless on stored results
- Second audit, saved results: re-running 30 stored plans with the period pinned to what each covered, 13/13 studies and 17/17
  backtests reproduced exactly (same trades to 1e-6, same net P&L); differences with the open period were wholly 4 sessions of
  new data. (That run predates the ladder-gap correction of 2.3.)
- Study-engine-1 (2.5): none of the 13 saved studies affected. Backtest-engine-1, -3 and verification-claims-2: none of the 28
  library backtests. Statistics-6 (optimizer): no stored optimization affected. Statistics-13: all stored runs used a zero rate.
  Statistics-7: computed when read; 3 stored Research Lab studies now pass the years check.
- The speed work on the engine (25-35% faster): 22 of 22 plans identical over the full history, every trade field and figure.

### 2.17 Targets and stops checked on prices after slippage (users-r1-A1; engine 7.2.3)
- Wrong: a backtest's targets and stops (percent, multiple, dollars, trailing, stages, thresholds on the position's profit: 19
  conditions) were measured on the values after slippage, from the entry after slippage, so stops fired early and targets late. A
  short put spread entered at 0.08 credit (recorded 0.09/0.01) read -100% at 10:04 when the recorded spread was -25%.
- Measured: the user's plan ae700de28a4e: net -3,790.20 becomes -4,314.20 (trade 2 now closes at the 10:29 target, not the 10:04
  stop); 3b9f44c8130f: -17.33 becomes +234.56. On 32 plans plus 5 at zero slippage: the 23 without a price exit and the 5 at zero
  slippage are identical in every trade; 9 change, all still confirmed (fixes/w5-ENG-exits.md, copied to docs/v13_evidence/corrections).
- Affected: plan backtests with profit_target or stop_loss and non-zero slippage. On a copy of your library: 0 of 28 (all exit by time).
- Shown as (entry `users-r1-A1`): "It has a profit target and a stop and slippage of ... Before engine 7.2.3 targets and stops were
  checked on the prices after slippage, measured from the entry after slippage, so stops fired early and targets late ... They are
  now checked on the recorded prices, with slippage charged on the fills only. Running it again gives the corrected result; its trades
  and every figure can change."
- Run again: yes.

### 2.18 A withheld end-of-day or modeled backtest with partial sessions (users-r1-A15; engine 7.2.2)
- Wrong: the audit expected an intraday partial-session flag on end-of-day and modeled plans, so a six-year end-of-day backtest was
  withheld because 3 of 71 trades lacked it. Run again it is confirmed: 71 trades, $7,335.41 after $735.59 of costs.
- Shown as (entry `users-r1-A15`): a withheld end-of-day or modeled record "may be affected ... running it again can confirm it".
- Run again: yes; it can become confirmed.

### 2.19 Position size by the loss at the stop left the slippage out (review2-E2-1; engine 7.2.4)
- Wrong: from 7.2.3 the stop fired at its level on recorded prices while the sizing still took the percentage of the premium after
  slippage, leaving out the slippage of the entry and of the closing fills; for a credit position more slippage bought more units. A
  $600 budget bought 75, 100 and 300 units at 0, 1 and 3 cents a share (it lost $1,200 at $0.01); it now buys 75, 50 and 30.
- Measured: the engineer's harness of 39 plans: 38 identical; the one plan sized by the stop with slippage went from 215 to 286 trades
  and from -$87,070.10 to -$90,189.98, confirmed both times (fixes/w7a-eng.md).
- Affected: plan backtests whose size is risk-based on the stop with slippage above zero, made before 7.2.4.
- Shown as (entry `review2-E2-1`): "It is sized by the loss at the stop and has slippage: its position sizes were too large (the loss
  at the stop left the slippage out); every dollar figure changes."
- Run again: yes.

### 2.20 Other marks added after 07:25
- `users-r1-A2` (7.2.3, "may be"): a backtest with a trade closed by a price rule and no record of when its level was reached: "Before
  engine 7.2.3 a target or stop was held while a leg had no fresh trade, and the record does not say when its level was reached." No
  figure is known to be wrong; the timing words of such records are now "carried out HH:MM (whether its level was reached earlier is not
  recorded before engine 7.2.3)" (R2-3).
- `v13-fix6-not-stored-kind` (7.2.3, "may be"): how some skipped entries are counted (section 6, item 2); no trade or figure changes.
- R2-4: staleness now counts the sessions of the source the record was tested on, so end-of-day and modeled backtests are no longer
  marked for intraday option sessions.
- `stale.level`: every mark is now "affected" (a named correction may change the result) or "older" (made by an earlier engine, no
  named correction applies); on the held-out users' sandbox, 134 "older" and 35 "affected" (fixes/w8-backend.md).

## 3. What the independent recalculation found

An auditor recalculated 26 study plans and 9 options backtests from the raw Parquet files of a sandbox copy of your market
store, with code written before each plan ran and without importing Strata. Full tables:
docs/v13_evidence/recalculation/studies/COMPARISON.md and docs/v13_evidence/recalculation/backtests/COMPARISON.md.

**Studies (SPY 2016-01-04 to 2026-12-10, 2,751 sessions).** Every list of qualifying sessions, every count and every statistic
(mean, median, standard deviation, percentiles, t-interval, t) agreed once three explained causes were removed:
- float32 noise in the reference's own reading of the daily record (Strata rounds to 4 decimals, as documented): e.g. 6 gap-up
  "fills" where the low equals the previous close, 2020-06-22 at 0.899999 against 0.900001;
- the truncated session SPY 2019-08-12 (bars stop at 15:31), which Strata leaves out of minute measures and says so;
- documented definitions: the 09:30 bar's open, bar-based highs and lows, `prev_high` from bars, 4-decimal rounding of levels.
Weekday statistics agreed to 1e-15. Disagreements that were real: one, a data hole inside a whole session counted as "did not
happen" (recompute-studies-1, corrected, 2.15). "QQQ outperforms SPY on the same day" cannot be expressed (one symbol per study).

**Backtests (SPY/QQQ 2024-2026, about 7,800 trades).** After three errors in the reference itself (strikes outside the stored
band; a float comparison at $0.01), every trade agreed on day, expiration, strike, entry and exit minute, fills, units, P&L and
exit reason, and every net, cost, win/loss count and drawdown agreed to the cent, except one 3-cent gap:

| plan | trades | net (both) | verdict |
|---|---|---|---|
| SPY 0DTE ATM call 09:35-10:35 | 720 | -9,557.10 | agree |
| QQQ 0DTE ATM put 09:35-10:35 | 719 | -10,351.92 | agree |
| SPY call, stop 25%, target 50% | 720 | -9,418.39 | agree |
| SPY 1-session call 15:00 to next 10:00 | 707 | -6,111.52 | agree after the reference's 5 out-of-band days removed; drawdown is on daily equity (documented) |
| SPY 0DTE straddle 10:00-15:00 | 712 | -13,470.14 | agree |
| QQQ 0DTE call debit spread | 703 | -9,572.12 | agree |
| SPY 0DTE call 12:00 held to expiration | 720 | -9,990.48 | 3-cent gap: float32 closes at settlement (recompute-backtests-1, corrected) |
| SPY 0DTE put, two entries, premium sizing | 1,432 | -44,752.09 | agree after one reference error |
| QQQ 0DTE put credit spread | 704 | -4,782.96 | agree |

What the disagreements turned out to be: three low-severity defects (float32 closes at settlement; print age measured from the
bar's end; the plan guide saying a "time: close" exit sells at the last price while an expiring option is settled), all
corrected. No look-ahead in contract choice was found. Note: these figures predate the ladder-gap correction (2.3), which later
changed the first, third and seventh plans by one trade each.

One contradiction between reports: the recalculation says the listed strike band comes only from the previous close. The engine
review (E3) established from the data-layer code that the research pipeline also asks for strikes around the price at a signal,
so a later signal on the same session can add listed strikes an earlier entry then sees. After the ladder-gap correction this can
only decide whether an earlier moment is traded or skipped, never which contract or at what price. Not corrected (section 5).

## 4. The inventory

Columns: id (as in the source report), severity, what was wrong, root cause, correction, the test that pins it (backend/tests/
unless it names frontend/e2e), effect on stored results ("none", or "see 2.x"). The first-audit statistics tests
(test_v13_fix_b_*) name the behaviour, not the finding id.

### 4.1 Options engine and execution (18)

| id | sev | what was wrong | root cause | correction | test | stored |
|---|---|---|---|---|---|---|
| backtest-engine-1 | high | an entry at another group's exit minute taken or skipped by strategy order | each strategy ran exits and entries together, in list order | every strategy's exits before any entries at each tick (`Strategy.phases`) | test_v13_fix_a_same_minute_exit_entry.py | see 2.6 |
| backtest-engine-2 | medium | shares held in a position never paid the dividend | no dividend cash flow in Position/Account | NOT corrected: the amount is stated (`dividends_left_out`, note, PLAN_BACKTEST.md section 8) | test_v13_fix_a_dividends_left_out.py | covered-call figures understated by the stated amount (section 5) |
| backtest-engine-3 | medium | percent/fixed strike filled with a neighbouring traded strike | fallback to any recently printed neighbour | listed strike nearest the target, or skip (`_listed_nearest`) | test_v13_fix_a_listed_strike_percent_fixed.py | see 2.7 |
| backtest-engine-4 | low | dollar target/stop after a stage compared whole-position P&L with units still open | mismatched quantities | compared with the P&L of the units still open | test_v13_fix_a_dollar_stop_after_stage.py | see 2.15 (0 of 152) |
| backtest-engine-5 | low | option bar stamped at/after the close used as the close price, age 0 s | bar end moved to the close | such bars dropped | test_v13_fix_a_bar_after_close.py | none (no stored bar like that) |
| backtest-engine-6 | low | beyond 20,000 skip signals, wrong skip reason | capped list | overflow counted; plan runs keep every signal; a lost one fails the accounting check | test_v13_fix_a_skip_signal_cap.py | none |
| verification-claims-2 | high | every end-of-day/modeled backtest withheld | audit demanded print times on every price mode | print times demanded only on intraday runs | test_v13_fix_a_audit_price_modes.py | see 2.8 |
| verification-claims-3 | high | entry on a strike never downloaded skipped as "no strike near enough", coverage said complete | one skip reason for two causes | own reason STRIKE_NOT_STORED, counted in coverage, note and headline | test_v13_fix_a_strike_not_downloaded.py | none (wording of new runs) |
| verification-claims-5 | medium | a plan closing at expiration's close told none of its exits was as planned | settlement counted as a deviation | counted only when not settled as planned | test_v13_fix_a_exit_note_at_expiration.py | none (false note gone on new runs) |
| verification-claims-9 | low | method sentence claimed every trade was checked | wording | reworded: what is checked on every trade and what on a sample | test_v13_fix_a_method_sentence.py | none (stored records show the new sentence) |
| recompute-backtests-1 | low | float32 closes used unrounded at settlement | no rounding to the cent | closes and settlement value rounded to the cent, in engine and audit separately | test_v13_fix2_engine_print_age_settlement.py | see 2.10 |
| recompute-backtests-2 | low | trades 301-360 s old accepted as recent | age measured from bar end | measured from bar start; note gives the age as a range | test_v13_fix2_engine_print_age_settlement.py, test_v13_rs_results.py | see 2.11 |
| recompute-backtests-3 | low | guide said "time: close" sells at the last price; an expiring option is settled | guide wording | guide and tool texts corrected | none found naming it (wording, reported in the tools integration report) | none |
| E1 | high | gap in the strike ladder filled with a far strike, confirmed by the audit | nearest listed strike taken however far; audit shared the rule | a listed strike must be within half the ladder's median spacing, else STRIKE_NOT_STORED; audit checks it on every trade, written separately | test_v13_fix3_engine_ladder_hole.py | see 2.3 |
| E2 | medium | audit withheld a correct run when a waiting exit reached expiration's closing minute | audit scanned the close minute on a leg's last session | scan ends one minute before that close; settlement branch applies | test_v13_fix3_engine_settle_at_close.py (and test_v12_plan_audit.py updated) | none (withheld results of this shape confirm when run again) |
| E3 | low | listed strikes of a session can include strikes asked for at a later signal | index rows have no "asked for at" time | NOT corrected (data layer) | none | section 5 |
| E4 | low | dollar trailing stop after a stage armed by the stage's realised cash | whole-position peak compared with per-unit thresholds | peak of one open unit after a stage | test_v13_fix3_engine_trailing_after_stage.py | see 2.15 (none stored) |
| E5 | low | a roll's re-entry depended on strategy order | re-entry opened inside the exit pass | re-entry queued to the entry phase | test_v13_fix3_engine_roll_order.py | none (no stored run has rolls) |

### 4.2 Studies and statistics (35)

| id | sev | what was wrong | root cause | correction | test | stored |
|---|---|---|---|---|---|---|
| statistics-1 | high | engine max drawdown left out the fall from the starting capital | running peak started at the first equity point | peak starts at the starting capital | test_v13_fix_b_metrics.py | see 2.4 |
| statistics-2 | high | backtest chance figures treat overlapping trades as independent | plain t-test over trades | per-session sums with a Hansen-Hodrick error; none under 12 stretches | test_v13_fix_b_trade_significance.py | see 2.1 |
| statistics-3 | high | study range and test wrong for outcomes several sessions ahead | independent-session Wilson and z-test | block range, no z-test | test_v13_fix_b_study_significance.py | see 2.2 |
| statistics-4 | medium | chance statement for a group of any size | pooled z-test at tiny counts | Fisher's exact test under 5 expected; sentence gated on group size | test_v13_fix_b_study_significance.py | see 2.9 |
| statistics-5 | medium | comparison of up to 12 backtests tested every pair uncorrected | no multiplicity correction | Holm-adjusted p-values and verdicts | test_v13_fix_b_compare.py | none (computed when read) |
| statistics-6 | medium | optimizer ranked a no-loss or no-drawdown configuration last | missing objective treated as worst | documented cap of 1000 with a note | test_v13_fix_b_optimizer.py | none stored |
| statistics-7 | medium | Lab "consistent across years" counted only years above baseline | one-sided count | years counted on the side of the whole-period difference | test_v13_fix_b_research_years.py | computed when read (3 studies now pass) |
| statistics-8 | medium | matched comparison said "changes sign" when the difference was zero | verdict on sign alone | "reverses" only when the interval excludes zero on the other side | test_v13_fix_b_matching.py | none |
| statistics-9 | low | most different category tested as if named in advance | no selection correction | max-statistic permutation (18% to 7% of random groups) | test_v13_fix_b_contrast.py | none |
| statistics-10 | low | resampled p-value's tail rule gives p far below what resampling supports | t-approximation below the floor | NOT corrected: deliberate and pinned (test_v4_stats.py:92) | none | section 5 |
| statistics-11 | low | 95% range of the average trade unsound for short-premium payoffs | normal interval on a skewed sample | "tail" caution, no chance sentence for such samples | test_v13_fix_b_trade_significance.py | none (wording) |
| statistics-12 | low | CAGR one session short; benchmark leaves out the first session | off-by-one; no previous close kept | CAGR over sessions/252 (7.2.0); daily rows keep the benchmark's previous close and metrics start from it (7.2.1) | test_v13_fix_b_metrics.py, test_v13_fix2_engine_vix_benchmark.py | see 2.13 |
| statistics-13 | low | rolling and Monte Carlo Sharpe left out the risk-free rate | rate not passed | rate subtracted | test_v13_fix_b_metrics.py | none (all stored at rate 0) |
| statistics-14 | low | signal-timed Lab study tested against a longer-window baseline | mismatched windows | no baseline test for signal-timed studies | test_v13_fix_b_research_years.py | none (0 stored) |
| verification-claims-1 | high | cost grid and recost wrong when the account limits trades | recost ignored buying power | refused for such runs; unaffordable cells left empty | test_v13_fix_b_compare.py | none (fewer recalculated cells) |
| verification-claims-4 | medium | two cost totals on quote-priced trades | two slippage sources | one slippage function for every display | test_v13_fix_b_compare.py | none (stored backtests are trade-priced) |
| verification-claims-6 | medium | chance notes overstate significance with several entries a day | same as statistics-2 | same as statistics-2 | test_v13_fix_b_trade_significance.py | see 2.1 |
| verification-claims-7 | low | comparison's drawdown not the result's own when held overnight | drawdown by entry date | full scope uses the record's own drawdown | test_v13_fix_b_compare.py | none (computed when read) |
| verification-claims-8 | low | paired test at two commissions gave t = -2.7e15 | float noise as a standard error | constant difference called fixed, no t or p | test_v13_fix_b_compare.py | none |
| verification-claims-10 | low | "without its worst three" of a 2-3 trade backtest: $0.00 | no minimum | clause only above 3 trades | test_v13_fix_b_compare.py | none |
| study-engine-1 | high | baseline and denominator include sessions with an unknown condition | known-ness not checked through all/any/not | evaluable only if selected or every condition known, in both calculations | test_v13_fix_c1_baseline.py | see 2.5 |
| study-engine-2 | medium | impossible daily volume rows used (115% by 10:00 on IWM) | no plausibility check | volume below 1/20 of the local median has no value | test_v13_fix_c1_volume.py | see 2.15 |
| study-engine-3 | low | ex-dividend gaps include the dividend, unidentified | prices unadjusted | convention sentence and count of ex-dividend sessions | test_v13_fix_c1_disclosures.py | none (notes only) |
| study-engine-4 | medium | trading day of month counted stored rows | rows, not the exchange calendar | exchange calendar | test_v13_fix_c1_calendar.py | see 2.15 |
| study-engine-5 | low | zone "GMT" read as London | alias table | GMT is UTC | test_v13_fix_c1_zone.py | see 2.15 (none saved) |
| study-engine-6 | low | Yahoo minute volumes several times real | no cross-check | vwap and window volume have no value when bars exceed 1.5x the daily volume | test_v13_fix_c1_volume.py | none on today's store |
| recompute-studies-1 | low | a data hole counted as "did not happen" | holes not treated as unknown | 3+ missing minutes inside a whole session are unknown, in both calculations (in part: highest/lowest/vwap over a partly overlapping hole unchanged) | test_v13_r2_study_holes.py | see 2.15 |
| S1 | high | overlap rule missed rolling, period-close, streak and open-to-next-close outcomes | horizon read only `day`/`ending_day` | horizon walks the whole plan (`_reach`) | test_v13_fix3_stats_overlap.py | see 2.2 |
| S2 | high | paired comparison of overlapping backtests called no-difference pairs significant in 38-54% | per-entry differences treated as independent | Hansen-Hodrick on shared sessions; none under 12 stretches | test_v13_fix3_stats_pairs.py | none (computed when read) |
| S3 | medium | block "95% range" missed 8-14% | blocks as long as the window; too few blocks | blocks three times the window; none under 12 blocks | test_v13_fix3_stats_overlap.py | see 2.2 |
| S4 | medium | ANY with an unknown arm biased count and baseline | asymmetric rule | such sessions not evaluable, in both calculations | test_v13_fix3_stats_any.py | see 2.5 |
| S5 | medium | compare_results gave a p-value run_study withholds | no withholding in compare | withheld for multi-session outcomes and shared sessions (applied in toolkit.py, found in the code) | test_v13_int_b.py | none |
| S6 | low | expectancy ± s.e. still the independent one | not switched with the t-stat | per-session standard error | test_v13_fix3_stats_pairs.py | none |
| S7 | low | optimizer cap scored before the minimum-trades filter | order of checks (suspected) | cap needs min_trades | test_v13_fix3_stats_pairs.py | none |
| S8 | low | z-test used at expected count 5; `method` dropped | threshold 5 | exact test under 10; `method` kept beside p (found in result.py) | test_v13_fix3_stats_overlap.py | see 2.9 |

### 4.3 Data and time (15)

| id | sev | what was wrong | root cause | correction | test | stored |
|---|---|---|---|---|---|---|
| data-time-1 | high | a stored result replaced by different figures under the same id after a data change | fingerprint from file times; uncommitted writes unseen | content-based dataset version; engine version (and code fingerprint) in the identity | test_v13_fix_c2_fingerprint.py, test_v13_fix_e_toolkit.py | none (old records stay; re-runs get new ids) |
| data-time-2 | medium | VIX never refreshed; engine used an old close | collector skipped it; engine took any row | collector refreshes from Cboe; engine uses a VIX dated on/after the previous session (7.2.1) | test_v13_fix_c2_collector_vix.py, test_v13_fix2_engine_vix_benchmark.py | see 2.12 |
| data-time-3 | medium | demo generator's simulated events applied to SPY/QQQ/IWM | no source filter | synthetic rows dropped unless every instrument is a sandbox one | test_v13_fix_c2_events.py | see 2.15 (legacy) |
| data-time-4 | medium | extended-hours import made the after-hours price the close | no session filter | regular-session bars only; daily record only from fully spanned sessions | test_v13_fix_c2_import.py | none (no imported data stored) |
| data-time-5 | medium | a second quote file replaced the first, session marked complete | overwrite | merged by (ts, expiration, strike, right); status from the session window | test_v13_fix_c2_import.py | none |
| data-time-6 | medium | micro/nanosecond stamps read as milliseconds | fixed unit | unit by magnitude; out-of-range files refused before writing | test_v13_fix_c2_import.py | none |
| data-time-7 | medium | open/high/low from two records with different contents (49.8% or 52.4%) | minute and daily records differ | NOT corrected: disclosure sentence only | test_v13_fix_c1_disclosures.py | section 5 |
| data-time-8 | low | legacy VIX regime took a row from a closed-market day | previous row, not previous session | looked up by the instrument's previous session | test_v13_fix_b_research_vix.py | see 2.12 (legacy) |
| data-time-9 | low | one off-market print sets IWM's 2018-04-02 high (158.78 vs 152.07) | no bar-audit check | NOT corrected | none | section 5 |
| data-time-10 | low | front IV wrong on 13:00 closes | expiry assumed at 16:00 | time to the session's actual close | test_v13_fix_c2_iv_halfdays.py | see 2.15 |
| data-time-11 | low | writes changed data without marking it; corporate actions in no fingerprint | missing DIRTY marks | marked; corporate-actions hash in the version | test_v13_fix_c2_fingerprint.py | none (QQQ legacy cache recomputed once) |
| data-time-12 | low | same-second rewrite never versioned | whole-second mtime | nanosecond mtime and size | test_v13_fix_c2_fingerprint.py | none |
| data-time-13 | low | a fragment from the first-ranked provider shadowed a complete session | rank before coverage | highest-ranked provider whose bars span the session | test_v13_fix_c2_provider_precedence.py | none (identical on the sandbox clone) |
| data-time-14 | low | clean-up left minute rows, removed day files still indexed | partial clean-up | rows and index removed together | test_v13_fix_c2_cleanup.py | none (clean-up off) |
| data-time-15 | low | ex-dividend sessions counted as gaps | dividends not consulted | convention sentence and count note | test_v13_fix_c1_disclosures.py | none (notes only) |

### 4.4 Result store and library (4)

| id | sev | what was wrong | root cause | correction | test | stored |
|---|---|---|---|---|---|---|
| saved-results-1 | high | running a stored plan again replaced the stored result in place | same id, save overwrote | create-only save (os.link); identical request answered from the stored record and noted in `<id>.asked.jsonl`; run again stores beside | test_v13_rs_results.py | none |
| saved-results-2 | medium | no staleness mark (39 of 41 had no engine version) | none existed | `stale` and `notices` (plan/affected.py) | test_v13_rs_results.py, test_v13_int_b.py | this is the marking (section 2) |
| saved-results-3 | low | list_research read only the 500 newest | cap | reads every result, newest first | test_v13_rs_results.py | none |
| saved-results-4 | low | two writers of one id shared a temporary file | fixed temp name | create-only save; own temp file | test_v13_rs_results.py, test_v13_fix_e_toolkit.py | none |

### 4.5 Assistant bridge and tools (15)

| id | sev | what was wrong | root cause | correction | test | stored |
|---|---|---|---|---|---|---|
| ai-bridge-1 | high | withheld values counted as "checked" | one pool for confirmed and unconfirmed values | separate withheld pool; the page warns | test_v13_fix_e_figures.py | none (old turns' checks unchanged) |
| ai-bridge-2 | high | figures check passed wrong figures (71% of invented percentages) | signs and kinds ignored | signs and kinds kept; invented passes 70.6% to 12.5%; wording "occur in the calculated results" | test_v13_fix_e_figures.py | none |
| ai-bridge-3 | medium | exception in `_finish` left a turn running for ever | unguarded | try/except/finally | test_v13_fix_e_bridge.py | none |
| ai-bridge-4 | medium | another local page could choose the program Strata runs | path accepted from any page | path must come from Strata's page and be an executable named claude | test_v13_fix_d_local_origins.py | none |
| ai-bridge-5 | medium | two runs of one plan collided on a temporary file | shared temp name | own temp file and atomic replace | test_v13_fix_e_toolkit.py | none |
| ai-bridge-6 | medium | a backtest with no trades shown as "Withheld" | non-confirmed treated as withheld | card, library list and conversation show "No trades"; the result page /r/<id> too since users-r1-A11 (4.13) | test_v13_fix_e_library.py, test_v13_fix4_assistant_w5.py | none (display) |
| ai-bridge-7 | medium | other failures reported as usage limit or not signed in | broad word match | only the program's own statements | test_v13_fix_e_bridge.py | none |
| ai-bridge-8 | low | program that does not exit after its answer could not be stopped | no watcher | ended 10 s after the answer; Stop ends it | test_v13_fix_e_bridge.py | none |
| ai-bridge-9 | low | Stop during sign-in check waited up to 15 s | blocking call | check in a thread; Stop acted on at once | test_v13_fix_e_bridge.py | none |
| ai-bridge-10 | low | follow-up with a derived figure thrown away while tools pending | designed rule | NOT a defect: designed and pinned (test_v12_claude_code.py) | none | none |
| ai-bridge-11 | low | non-string `group` raised a Python error | no type check | refused in words | test_v13_fix_e_toolkit.py | none |
| ai-bridge-12 | low | run_backtests of 13-24 promised a comparison it lacked | wording | promise only when a comparison exists | test_v13_fix_b_batch_next.py | none |
| ai-bridge-13 | medium | suspected: an early-ended first turn leaves the conversation unable to continue | unverified | NOT corrected: suspected only | none | section 5 |
| ai-bridge-14 | low | suspected: largest tool results exceed Claude Code's per-call limit | unverified | NOT corrected: suspected only | none | section 5 |
| ai-bridge-15 | low | remembered process numbers signalled without checking | no identity check | signalled only if the start time is unchanged | test_v13_fix_e_bridge.py | none |

### 4.6 API, database and security (16)

| id | sev | what was wrong | root cause | correction | test | stored |
|---|---|---|---|---|---|---|
| api-db-security-1 | high | header `X-Forwarded-For: testclient` switched off the local-only guard | test client recognised by name; proxy headers trusted | recognised by scope (`testserver`); uvicorn proxy_headers off | test_v13_fix_d_forwarded_peer.py | none |
| api-db-security-2 | high | `DELETE /api/runs/%2e%2e` removed the data folder | run id used as a folder name | ids must match [0-9A-Za-z_-]{1,64}; delete only directly inside results/ | test_v13_fix_d_run_ids.py | none |
| api-db-security-3 | medium | restore replaced the database under a running server | no lock check | refused while a server or the collector holds the folder | test_v13_fix_d_restore.py | none |
| api-db-security-4 | medium | restore kept no copy of what it replaced | overwrite | replaced files moved to before-restore-<stamp>/ | test_v13_fix_d_restore.py | none |
| api-db-security-5 | medium | a worker outlived a killed server; record ended done with error text | no parent watch | worker watches its server; done clears the error | test_v13_fix_d_jobs.py | none (3 stored rows not rewritten) |
| api-db-security-6 | medium | one exception ended the reader or scheduler thread | uncaught | loops catch, log and go on | test_v13_fix_d_jobs.py | none |
| api-db-security-7 | medium | own lease after a reboot treated as another machine's | no boot identity | hashed machine id; earlier boot's lease taken at once | test_v13_fix_d_lease_reboot.py | none |
| api-db-security-8 | low | any localhost page could change data; localhost:5173 could read all | loose CORS and origin check | 5173 removed; Origin must equal Host or a listed origin | test_v13_fix_d_local_origins.py | none |
| api-db-security-9 | low | daily candles a day early ahead of UTC | local midnight | UTC midnight | test_v13_fix_d_daily_candles.py | none (display) |
| api-db-security-10 | low | a run whose files are gone returned as cached | no file check | reused only if its files exist | test_v13_fix_d_cache_files.py | none |
| api-db-security-11 | low | backup of a folder in use stopped with a traceback | vanished file | skipped and named; partial backups removed | test_v13_fix_d_restore.py | none |
| api-db-security-12 | low | a key saved in Settings reported set but unused by older providers | env-only lookup | settings first, then the old field | test_v13_fix_d_vendor_keys.py | none |
| api-db-security-13 | low | bare 500 on bad configuration | uncaught validation | 422/404 with the reason | test_v13_fix_d_bad_input.py | none |
| api-db-security-14 | low | uploads kept for ever, no size limit | none | limit (413); removed when refused or done | test_v13_fix_d_bad_input.py | none |
| api-db-security-15 | low | intraday route dropped the last equity point | thinning | evenly spaced, last point kept | test_v13_fix_d_bad_input.py | none (route output) |
| api-db-security-16 | low | job error stored with traceback, no credential scrub | redact not applied | passes through settings.redact | test_v13_fix_d_jobs.py | none |

### 4.7 Mac application (7)

| id | sev | what was wrong | root cause | correction | test | stored |
|---|---|---|---|---|---|---|
| macos-app-1 | high | workers and tool servers run the code on disk, labelled with the engine's old version | the app runs the live working tree | code fingerprint recorded at start; banner with Restart; workers and the tool server refuse when the code changed (applied in jobs.py and mcp_server.py, found in the code) | test_v13_mac_app.py, test_v13_int_b.py | none |
| macos-app-2 | high | a failed install step moved the copy forward and hid it | no put-back | copy put back (`git reset --keep`); failed step shown; Update offered again | test_v121_desktop.py | none |
| macos-app-3 | medium | failed Rebuild swap left no window and no word | quit before swap | earlier build reopened with a note | test_v13_mac_app.py | none |
| macos-app-4 | medium | missing data volume: traceback, or a silent empty folder | no check | refused with a "connect the disk" sentence; `strata serve` refuses too | test_v13_mac_app.py, test_v121_server.py | none |
| macos-app-5 | medium | documented setup left no mcp package | setup omitted the extra | "Install the Research Tools" button; status not ready without mcp; setup.sh installs the extras (not run) | test_v13_mac_app.py | none |
| macos-app-6 | low | stale .git/index.lock made every Update fail silently | no check | removed if older than 10 s and unheld; else the reason is said | test_v13_mac_app.py | none |
| macos-app-7 | low | failed interface build never retried | failure remembered for ever | retried when Node/pnpm change; "Try Building Again" | test_v13_mac_app.py | none |

### 4.8 Pages (7)

No automated test names these findings; the engineer checked each on real sandbox results and with the type check, and the
page tests frontend/e2e/zz_v13_shell.spec.ts and zz_v13_result.spec.ts were run on that build.

| id | sev | what was wrong | root cause | correction | test | stored |
|---|---|---|---|---|---|---|
| frontend-1 | medium | time-of-day histogram drawn in raw minutes | value_kind ignored | one formatter per unit; cards get value_kind (library.py, found in the code) | none naming it | none (display) |
| frontend-2 | low | exit time of multi-session trades clipped | 50 px column | wider column when any trade closes later | none naming it | none |
| frontend-3 | low | a trade's P&L attributed to its entry day | keyed by entry | keyed by exit day | none naming it | none |
| frontend-4 | low | max drawdown could vanish from the page | substring match | whole-figure match | none naming it | none |
| frontend-5 | low | daily candles a day early east of UTC | naive datetime + toISOString | UTC midnight on server and page | none naming it (server side: test_v13_fix_d_daily_candles.py) | none |
| frontend-6 | low | "1 min 60 s" | remainder rounded separately | total rounded first | none naming it | none |
| frontend-7 | low | compare chart spaced by count | no time scale | time-scaled axis | none naming it | none |

### 4.9 Futures (12)

All in test_v13_fix3_futures_review.py (each section names its finding).

| id | sev | what was wrong | root cause | correction | stored |
|---|---|---|---|---|---|
| F1 | high | daily loss limit counted a carried trade's whole result | trade date of exit only | counted against the trade date it is in | see 2.14 |
| F2 | high | break bar's own low could decide "reversal first" | intrabar order unknown | undecided with a range (in part: finer bars not used) | see 2.14 |
| F3 | high | driftless baseline wrong with a horizon; wrong denominator | baseline formula | withheld above 2% undecided; headline counts decided entries (in part: no horizon-correct baseline) | see 2.14 |
| F4 | medium | trade cut by end of data labelled as a normal exit | no end-of-data kind | labelled and left out (in part: store.load_plan unchanged) | see 2.14 |
| F5 | medium | mfe counted prices after the stop | bar high used whole | trade mfe corrected (in part: the exit bar's mark high unchanged) | see 2.14 |
| F6 | medium | time profile grouped by New York clock | fixed zone | the window's zone | see 2.14 |
| F7 | medium | 67-date result had no short-history note or interval | none | note below 250 dates; interval | see 2.14 |
| F8 | low | slippage counted twice in risk per contract | double count | once | see 2.14 |
| F9 | low | gross minus costs not net | slippage in both | said in words | none |
| F10 | low | one contract with two 50% targets leaves at the first | integer split | NOT corrected: a note, no refusal | section 5 |
| F11 | low | headline called mean highest excursion "mean rise" | wording | corrected | none |
| F12 | low | optimistic account path paired trades by id | id pairing | reproduced and corrected | none |

### 4.10 Research harness (11 + 1)

Tests: test_v13_fix3_lab_protocol.py (H1, H2, H4, H5, M2, M5, L3, L4, L5) and test_v13_fix3_lab_merge.py (H3).

| id | sev | what was wrong | root cause | correction | stored |
|---|---|---|---|---|---|
| H1 | high | one strategy's holdout could be evaluated many times | "spent" read only from an access log that an `aborted()` call or a shortened file undoes; a spelling variant became a new candidate | a holdout with recorded figures stays spent; a configuration with identical development trades is refused as a candidate; refused while the logs fail their head check | none (no figure changes) |
| H2 | high | holdout accepted a non-significant validation | gate on class name | `validation_passed` (mean > 0 on >= 50 trades, BH p < 0.05, >= 2 positive years) | classes can change |
| H3 | high | BH and "program-wide" counts per registry (nine registries) | one Registry object | merge and reclassify across registries (run by the final adjudication: 10 registries merged, 18,944 distinct configurations) | classes changed on reclassify (docs/v13_evidence/lab/RESEARCH_REPORT.md section 7) |
| H4 | high | every family member inherited the best one's p | `spa_p` of the best used for all | per-column adjusted p | classes can change |
| H5 | high | "survived" on two validation and two holdout trades | no minimum | minimums: validation 50, holdout 30; no bootstrap p under 20 | classes can change |
| M1 | medium | options plans cannot be classified from the registry | per-session vector with zeros | NOT corrected (teams still writing rows) | section 5 |
| M2 | medium | verify() missed an edited last line or vector change | no head record | `.head` file and vector hashes | none |
| M5 | medium | validation figures returned mid-investigation; new families after | no gate | new families refused after a candidate (in part: figures still returned) | none |
| L3 | low | losing configuration called stable; one neighbour enough | rule | needs own mean > 0 and >= 2 neighbours | `stability.stable` can change |
| L4 | low | candidate ids collided across families | no check | refused | none |
| L5 | low | no deflated Sharpe | missing | stored per finding | adds a figure |
| custom-signal check (final adjudication) | high in effect | every custom signal that traded before 2022 refused as "reads the future" on validation; aborted six candidates | cut-history rerun compared with the masked, filtered entries | compared with the same signal on the whole history before mask and filters | test_v13_fix4_lab_custom_validation.py; the 6 aborted validations are kept in the record |

### 4.11 Account simulator (4)

| id | sev | what was wrong | root cause | correction | test | stored |
|---|---|---|---|---|---|---|
| M3 | medium | Monte Carlo left out days without trades | only trading days resampled | every weekday drawn under a calendar rule | test_v13_fix3_account_calendar.py | none |
| M4 | medium | overnight position under 24 h counted on its exit day and called decided | only exit date known | entry trade date carried; such results not decided | test_v13_fix3_account_overnight.py | none |
| L1 | low | pass-rate interval zero-width at 0%/100% | bootstrap degenerate | one-sided 95% bound | test_v13_fix3_account_interval.py | none |
| L2 | low | iid refusal ignored dependence in result size | measured signs only | |P&L| autocorrelation and Ljung-Box added | test_v13_fix3_account_interval.py | none |

### 4.13 After this document was written: the simulated users and the recalculation (22)

Ids: `users-r1-<rank>` is the ranked item of the users' triage (docs/v13_evidence/users/TRIAGE.md); `verify-r1-*` is a finding of
the independent recalculation (docs/v13_evidence/users/verification/VERIFICATION.md); `R2-3` came from the studies engineer's
pending list. Engineers' accounts: fixes/w4-*.md, w5-*.md (copied to docs/v13_evidence/corrections). Every test file
named here exists (checked with ls); test files are in backend/tests/ unless they name frontend/e2e.

| id | sev | what was wrong | root cause | correction | test | stored |
|---|---|---|---|---|---|---|
| users-r1-A1 | high | targets and stops fired on prices after slippage (a spread at 0.08 recorded credit read -100% when recorded -25%) | trigger P&L and basis from the slipped entry and close values; the audit used the same basis | 19 price conditions on recorded prices before slippage against the entry at recorded prices; slippage on fills only; audit corrected in its own code; trades carry `trigger_basis` "recorded" (engine 7.2.3) | test_v13_fix5_engine_recorded_triggers.py, test_v13_fix5_engine_exits_audit.py | see 2.17 |
| users-r1-A2 | high | a stop delayed by a leg with no recent trade read "at the planned time" and was counted nowhere (reached 13:43, carried out 13:54 at -500% against a -200% stop) | the minute the rule ran was recorded as the decision | each such exit records `price_exit` (minute reached on the legs' last known prices, minute carried out, leg waited for, loss beyond the level), kind "delayed", `figures.late_price_exits`; fills unchanged (in part: the execution model is the owner's decision; a condition met and never carried out records nothing; the audit recomputes the first minute only for sampled intraday targets and stops) | test_v13_fix5_engine_recorded_triggers.py, test_v13_fix5_engine_exits_audit.py | none (no trade changes; older records lack the fields) |
| users-r1-A3 | medium | a stopped trade read "Closed at the planned time"; the trade table showed price freshness, not the reason | the timing sentence was written for every on-time exit | the note names the rule that closed it; trade rows carry `exit_reason`, `exit_rule` | test_v13_fix4_assistant_r1.py | none (display) |
| users-r1-A4 | medium | "Price in/out" of a spread added the legs (0.08/0.02 credit spread shown 0.10) | library `_unit_price` multiplied the side by a ratio already signed | `abs(ratio)` (now -0.06) | test_v13_fix4_assistant_r1.py | none (display) |
| users-r1-A5 | high | /results/b164f14ef208 crashed into a developer error; unknown addresses showed the router's error screen | the page assumed every finished run has a result; no error element | result boundary, a not-found page, an error element on the root route | frontend/e2e/zz_w4_result_pages.spec.ts | none |
| users-r1-A6 | high | the account page's headline, strip and table disagreed (3 against 1 passes); absurd sizes and limits were accepted | counts and per-start rows computed twice | one computation (`pass_rate(..., per_start=True)`) feeds all three; every field validated (422 with a sentence), cap $1e9 | test_v13_fix4_account_inputs.py | none |
| verify-r1-passrate | high | the 5-contract pass rate 21.62% lay above its own bounds 20.28%-20.42% | the rate counted only the starts both readings agree on (49 dropped, nearly all failures) | rate over every start less those still running (145 of 715 = 20.28%); bounds contain it by construction; `decided_subset` is counts only, marked not the rate | test_v13_fix4_account_denominator.py | none (no pass-rate record is stored; answers given earlier in a conversation were too high) |
| users-r1-A7 | medium | the futures cost table and trade popup counted slippage twice | gross is at fill prices, which already hold the slippage | `figures.before_costs` and each trade's `before_costs` = gross + slippage; the page says the prices are fills | test_v13_fix4_futures_page.py | none (display) |
| users-r1-A8 | high | a futures plan naming a provider was answered from another (the user's import silently replaced by the sample); the page promised daily studies; the import accepted junk; an imported continuous file took the provider's id | `store.choose` honoured the provider only with a series id | a plan naming a provider reads only it or is refused in words; the page says daily bars are refused; warnings on future-dated or negative-volume rows (in part: such rows can still be stored); imports get their own id (`ES.c.import`) | test_v13_futures_data_store.py, test_v13_fix4_futures_page.py, test_v13_fix4_tools13_users.py | not marked (a futures result that named a provider may have read another one's bars) |
| users-r1-A15 | medium | a six-year end-of-day backtest withheld because 3 of 71 trades lacked a partial-session flag | the audit read the intraday record's partial sessions for every plan | partial sessions only when the audit's prices are intraday (7.2.2) | test_v13_fix4_engine_ladder_words.py | see 2.18 |
| users-r1-A11 | medium | a run with no trades shown as withheld on /r/<id> next to "Confirmed: ..." (the rest of ai-bridge-6) | status "empty" failed `insight.confirmed` | `insight.no_result`; the view is confirmed with `empty: true` and the skip reasons; an empty run with a failed check stays withheld | test_v13_fix4_assistant_w5.py | none (display) |
| verify-r1-flat_at | low | a futures record made before review F4 calls a close forced by the end of the data `flat_at` | old records keep their words | the page and the tools show it as `end_of_data` with `exit_reason_stored` and a note; tool answers carry `closed_by_end_of_data`; stored figures unchanged | test_v13_fix4_futures_sides_and_times.py, test_v13_fix4_tools13_w5.py | none (display) |
| users-r1-A12 | medium | Discover counts contradicted each other, a pair row showed one leg's figures, `trials_program` counted rows, the assistant's lab links did not open | counts as written by each source; leg rows | the record's true counts (168 families, 18,944 configurations, 20,230 rows, 24 candidates, 0 holdouts); pair rows marked "figures shown are one leg"; working links | test_v13_fix4_lab_record.py, test_v13_fix4_tools13_users.py | none |
| lab-api-heatmap | high | a finding's page answered HTTP 500 for 130 of 190 findings, both Exploratory ones among them | the heat map normalised a spec whose custom signal is not registered in the server | heat map optional (117 of 130 now get a map) | test_v13_lab_app_api.py | none |
| users-r1-A13 | low | sibling results had identical titles; a random-direction run read as an edge | no plan-derived label | a subtitle from the plan; a random run's headline starts "Random direction (seed N), a baseline, not a rule" | test_v13_fix4_assistant_w5.py | none |
| users-r1-B6 | low | "Change and run again" changed only the symbol and dates; the account size was fixed | the form held two fields | every number of the plan is a field; the two results are linked | test_v13_fix4_api_rerun_lineage.py | none |
| users-r1-A9 | medium | a grouped study's page showed a pooled interval unlabelled; group intervals and tests appeared only in chat | the view had no groups | per-group table; the method is named (`interval_basis`, `difference.method`) | test_v13_fix4_assistant_r1.py, frontend/e2e/zz_v13_studypage.spec.ts, frontend/e2e/zz_v13_studypage_w5.spec.ts | none (display) |
| users-r1-A16 | medium | the assistant described pages it cannot see, used internal words, sent app users to the terminal | instructions | instructions: no claims about pages, plain words, a count beside each share, the result id per figure, the page instead of a command | test_v13_fix4_assistant_r1.py | none |
| users-r1-A10 | medium | figures in an answer had no page to open | tools gave no address | every answer carries `page`; account answers link the Account page with the same rules and size (in part: compare and account answers are not saved as results with a page of their own) | test_v13_fix4_tools13_w5.py | none |
| R2-3 | low | a backtest with no costs read "after $0.00 of costs" with no warning | headline wording | the headline says no costs were charged | test_v11_backtest.py (updated) | none (wording of new runs) |
| users-r1-A14 | medium | the default "realistic" 3% slippage is less than one cent a share on cheap options | cost model | NOT corrected (the default is the owner's decision); `figures.fill_slippage_per_share` and a "careful about" line in cents | test_v13_fix5_engine_exits_audit.py | section 5 |
| users-r1-B5 | high | the investor's worst peak-to-trough fall and recovery time cannot be asked | no drawdown-from-record-high measure in the study language | NOT built: the assistant refuses plainly and names the nearest measure (fall from the one-year high) | test_v13_fix4_assistant_r1.py | section 5 |

### 4.14 The second adversarial review (21)

Three reviewers read the code as committed at cb69adb (engine 7.2.3) on a frozen copy, each with scripts that reproduce what they
found (docs/v13_evidence/audit/review2/). Ids: `E2-*` engine and audit, `R2-*` result store and reuse, `S2-*` pages and API surface.
19 were reproduced, 2 suspected (S2-3, R2-9). Corrections from fixes/w7a-*.md; tests in backend/tests/ unless they name frontend/e2e.

| id | sev | what was wrong | correction | test | stored |
|---|---|---|---|---|---|
| E2-1 | high | sizing by the loss at the stop used the premium after slippage while the stop fired on recorded prices: for a credit position, more slippage bought more units ($600 of budget lost $1,200 at $0.01 a share) | the loss per unit at the stop = the stop's level at recorded prices + the entry and exit slippage at the stop; the audit uses the same formula and refuses the old size (engine 7.2.4). A $600 budget now buys 75/50/30 units at 0/1/3 cents (was 75/100/300) | test_v13_fix7_engine_sizing_at_stop.py | marked: review2-E2-1 (a backtest sized by the loss at the stop with slippage, engine before 7.2.4: "every dollar figure changes") |
| E2-2 | medium | a late price exit was recorded with the minute a different rule was met (a target met while a leg waited, recorded as a stop reached then) | the first minute each rule was met is kept per rule (7.2.4); the audit uses the same definition | test_v13_fix7_engine_late_exits.py | not marked (no affected.py entry: the words of 7.2.3 records can name the wrong minute) |
| E2-3 | medium | the audit's recomputation of a late exit's minute left the position's shares out | shares included | test_v13_fix7_engine_audit_late_exit.py | none (audit only) |
| E2-4 | medium | a stop met on the legs' last known prices that was never carried out (another rule or settlement ended the trade) left no trace | recorded as `price_exit_unfilled` and counted in `late_price_exits.never_carried_out*` (7.2.4); a record made before 7.2.4 has none of these keys (absent means not recorded, never zero); the finding and the trade words say it. Found on the way: an expiring leg valued at settlement had been clearing the met stop | test_v13_fix7_engine_late_exits.py, test_v13_fix7_words_exits.py | none (older records lack the fields) |
| E2-5 | medium | a stop on the far leg after the near leg expired: the engine said settlement, the audit said on time, and the result was withheld (older defect) | one stated rule, engine and audit the same, written in docs/PLAN_BACKTEST.md; the reviewer's three withheld plans are now confirmed | test_v13_fix7_engine_exit_kind.py | not marked (no entry: such withheld runs can now confirm) |
| E2-6 | low | `waited_for` named only the legs stale at the first minute of the wait | every leg stale at any minute of the wait (with E2-2) | test_v13_fix7_engine_late_exits.py | none |
| E2-7 | low | the block range of a 5-session outcome misses about 7 times in 100, not 5 | NOT changed: measured; blocks of four times the window do not bring it to 5% | (calibration in fixes/w7a-words.md) | section 5 |
| E2-8 | low | the ladder-hole rule: measured cost on real 0DTE ladders (false refusals), and a ladder sparse everywhere is not seen as a hole | NOT changed tonight: the owner's decision (lead's ruling) | none | section 5 |
| E2-9 | medium | "never downloaded" is said of a strike that is stored and trades later that session | NOT corrected: not reached (words and counts only) | none | section 5 |
| R2-1 | high | a record calculated before a mid-run data write was filed under the new data's identity and reused for it | the run is repeated (at most twice more) until the data identity is the same before and after; otherwise the record is marked `data_changed_during_run`, stored under an id of its own, said in words and never reused | test_v13_fix7_assistant_identity.py | none |
| R2-2 | high | a result's code fingerprint could name code that did not calculate it (worked out lazily; pool workers never checked) | fixed when the process starts and handed to the workers; each worker refuses a job when its code is not the server's (in part: the in-process runner used by tests and three API toolkits has no per-job check, and a file saved during a job and imported later in that job is not caught) | test_v13_fix7_assistant_identity.py | none |
| R2-3 | medium | records from engines before 7.2.3 worded every stop and target "on time", fired at the fill minute | "carried out HH:MM (whether its level was reached earlier is not recorded before engine 7.2.3)"; affected.py entry users-r1-A2 (7.2.3, "may be") | test_v13_fix7_words_exits.py | marked "may be affected" (users-r1-A2) |
| R2-4 | medium | staleness counted intraday option sessions for end-of-day and modeled backtests, accusing records that are fine | the sessions of the source the record was tested on | test_v13_fix7_engine_affected.py | fewer false marks |
| R2-5 | low | an older futures trade cut by an evening end of data stayed `flat_at` | the due time of flat_at is the first such clock time at or after the entry | test_v13_fix7_futures_cut_and_import.py | none (display) |
| R2-6 | low | the assistant received the figures of spent holdouts while its lab tool said the holdout was not available to it | holdout figures withheld from the assistant (holdout_status kept) | test_v13_fix7_tools13_review2.py | none |
| R2-7 | low | `run_again_from` accepted any 12-hex id, so a record could link to a missing or unrelated record | must name a stored plan record of the same kind, else the run is stored without the link and says so | test_v13_fix7_assistant_identity.py | none |
| R2-8 | low | the Account page address rounded the size to 6 significant digits | the size exactly as computed | test_v13_fix7_tools13_review2.py | none |
| R2-9 | low | futures `store_record` returned a stored record of any status without engine or code checks (a path used only by tests) | follows the toolkit's reuse rule | test_v13_fix7_tools13_review2.py, test_v13_int_b.py | none |
| S2-1 | high | saving or deleting a rule set wiped every saved rule set when rule_sets.json could not be read | an unreadable file is never overwritten: saving and deleting refuse and name the file; the list says it cannot be read | test_v13_fix7_account_rulesets.py, frontend/e2e/zz_v13_account.spec.ts | none |
| S2-2 | medium | the Account page ran size 1 when the Size box was not a number, and wrote the text into the address | nothing runs and the box says why; the address carries only a size read as a number | frontend/e2e/zz_v13_account.spec.ts | none |
| S2-3 | low | the futures import merged into an existing stored dataset without saying so | the preview says a dataset of that id is stored and how many bars would be replaced; replacing needs an explicit confirmation (in part: the command line `strata futures import` still merges without asking, documented) | test_v13_fix7_futures_cut_and_import.py | none |

### 4.15 The held-out users (43 items)

Eleven new simulated users (swing trader, thesis student, premium seller, ES scalper, risk manager, Discover skeptic, a trader
writing in a second language, funded-account trader, keyboard user, returning user, strategy comparer) used the build of 07:31
(engine 7.2.3) on a sandbox copy (docs/v13_evidence/users/round2/TRIAGE.md). Ids `users-r2-<id>` are the triage's. The triage's
summary: the arithmetic held every time a user checked it by hand; several labels and framings around those numbers were wrong.
The lead accepted what is listed under an engineer in users/round2/LEAD.md and sent the rest to the owner ("Not tonight").
Corrections: fixes/w7c-*.md (server), w7-{studypage,comparepage,backtestpage,shell,library,lab}.md (pages, checked on sandbox
builds by their engineers; no browser test covered them when this was written), w8-backend.md (every agreed field checked through a
real server on a copy of the users' sandbox), w8-frontend.md (the page patches applied, and the blocker pages read in Chrome on a copy
of the users' sandbox at 09:06: A1, A2, A3, A5, A11, A12, A13, A15 and B1 as corrected, no console errors). "In part" is counted as corrected.

| id | group | what was wrong | outcome | test |
|---|---|---|---|---|
| A1 | blocker | values in basis points or dollars printed with "%" (100 times off) and their differences called "percentage points" | corrected in part: `value_kind`/`unit_label`; a stored record is restated when read, nothing rewritten (1d81bf227a57 reads "average +14.79 $ per $10,000", b3b3a8886d45 "-0.40 bp"); the Library list's heads too. Not done: chart_data and get_rows give such a measure the unit "" (no "%"), not "bp" | test_v13_fix7_studyback_units.py, test_v13_fix8_backend_heads.py |
| A2 | blocker | a $50,000 futures account went to -$1,147 with no warning; the default $50,000 unlabelled | corrected in part: `account.wiped_out` (5d035b108081: "wiped out on 10 Dec 2026 ... $50,000 to -$1,147", 106.2%), trades after zero marked, default balance and "margin is not modelled" said. Not done: get_trades does not mark the trades after the wipe-out | test_v13_fix7_futures2_account.py |
| A3 | blocker | the tool returned figures no page showed (the assistant quoted them); three different year cutoffs (5, 20, 30 sessions) | corrected: one cutoff, 20 sessions, everywhere (the short view's 30 too); the page shows each measure's spread block and the server's sentence | test_v13_fix7_words2_r2.py, test_v13_fix8_backend_heads.py |
| A4 | serious | account pages headlined a pass rate for an account with no profit target, and 100% on 12 trades | corrected in part: answer kind "survival" (no pass rate, no interval), a warning under 30 trades. Not done: time counted in exchange trading days rather than traded days | test_v13_fix7_account2_survival.py |
| A5 | serious | the comparison hid the one session that differed and said "no session made a difference" | corrected: `uncommon` and its sentence (155f0c393fc0 against ecba5283709e: 1 session, 31 Mar 2025, $535.00) | test_v13_fix7_assistant2_r2.py |
| A6 | serious | two figures for one account moment (-$239.51, -$222.76); drawdown basis unstated | corrected: both figures are right (different starts, checked by hand on the 713 trades); each value is listed with its starts and its basis is said; the backtest page's drawdown tile gives its peak and trough dates, worked out when the record is read | test_v13_fix7_account2_survival.py, test_v13_fix8_frontend_views.py |
| A7 | serious | a simulated-market result carried an "observed quotes" badge | corrected (result page and Library card) | none (page; sandbox build) |
| A8 | serious | old results said "on time" for exits whose timing was never recorded | corrected: the same defect as R2-3 (4.14) | test_v13_fix7_words_exits.py |
| A9 | serious | two results each claimed to be the other's re-run; re-run provenance wrong | corrected in part: only an earlier identical run can be "the same plan as X" (10 mutual claims became 5, none mutual); who ran it is recorded. Not done: a re-run's title (built on the page) | test_v13_fix7_assistant2_r2.py |
| A10 | serious | a setting picked from twelve run together read "neighbouring settings were not run" | corrected: `batch` with the comparison's address | test_v13_fix7_assistant2_r2.py |
| A11 | serious | the comparison chart could not draw strategies 9-12 even with others switched off | corrected (colours follow the switched-on strategies; the toggles are in the address) | none (page) |
| A12 | serious | the session panel showed the wrong day and unlabelled values | corrected in part (labels, "Next in list", official close). Not done: every later day the measure reads | none (page) |
| A13 | serious | spread exits priced past the spread's width or the position's maximum loss; credits cut off or misnamed | corrected in part: flagged in the trade's words and counted with its dollars (1e1507d6e0e5: 4 of 672 trades, $200.65 past the maximum loss); cells and debit wording fixed; no fill changed. Capping or tick rounding: the owner's decision | test_v13_fix7_words2_r2.py |
| A14 | serious | opening-range futures study: wrong counts and labels | corrected in part ("128 side-days (64 trade dates)", "66 trades x 2 conventions"). Not done: an exchange early-close calendar; "start after the breakout bar" is in the owner's backlog | test_v13_fix7_futures2_words.py |
| A15 | serious | Discover findings described with the wrong rule; chart dated "31 Dec 1969" | corrected (rule from the registered configuration, a pair's own figures, session dates) | test_v13_fix7_lab_r2.py |
| A16 | serious | the user's refused investigation showed as "not concluded yet" | corrected (refused, with its reason; the box disabled and says why) | test_v13_fix7_lab_r2.py |
| A17 | annoying | sentence-level errors ("from 57.1% in 2008 to 57.1% in 2008", a year printed "2,020", differences not from the shown figures) | corrected on the server (the subject's own baseline, rounded differences, a single-year sentence). Older stored texts still print "2,020" | test_v13_fix7_words2_r2.py |
| A18 | annoying | titles did not say what the page computed | NOT corrected (not reached) | none |
| B1 | annoying | an engine-changelog paragraph on every older card (10 of 11 users) | corrected: `stale.level` ("affected" or "older"), one line on cards, in the Library (with an "Out of date" filter) and on the result page, the reasons behind "What changed" (read in Chrome by W8-frontend) | test_v13_fix7_assistant2_r2.py |
| B2 | annoying | statistics jargon in the largest sentence; long chat answers | corrected (plain lead sentence; short answers at most three sentences) | test_v13_fix7_words2_r2.py |
| B3 | annoying | session and trade lists hid values, no sort | corrected in part (a column per measure, sort, a total row). CSV download: owner's backlog | none (page) |
| B4 | serious | focus not held in the day sheet and the command palette; Library missing from the palette | corrected (focus trap, skip link, Library and "g l") | none (page) |
| B5 | annoying | numbers asked for existed but the tool did not return them | corrected (left-out dates with reasons; dollar value of each futures distance) | test_v13_fix7_studyback_not_evaluable.py, test_v13_fix7_futures2_words.py |
| B6 | annoying | "Change and run again" used programmer labels | corrected in part | none (page) |
| B7 | annoying | year charts left out labels the text names | corrected: the shared bar chart rotates its labels above 12 bars and never hides one (applied by W8-frontend; its report does not say it looked at a year chart) | none |
| B8 | annoying | the Futures page for a futures trader | corrected in part (wording). The overnight session: owner's backlog | none |
| B9 | annoying | own work hard to find in the Library | corrected (filters by symbol, kind and maker; provenance in words) | none (page) |
| B10 | cosmetic | an unexplained bell | corrected (says what it counts) | none (page) |
| C1 | annoying | Discover took about 4 s on a quiet server | corrected: summary and findings cached by the registry's modification time (repeat 0.002 s). A finding page measured 14.6 s cold before the cache, on a busy machine; W8-frontend did not reproduce it (1.55 s for the request on a fresh server, 2.56 s for the page in Chrome; every one of the 177 findings opens in at most 4.1 s) | test_v13_fix7_lab_r2.py |
| C2 | annoying | long batches had no progress and no cancel | corrected in part: a running-job row with Cancel for /api/jobs. The assistant's batches and /api/plan/run are not listed there | none (page) |
| C3 | annoying | the Data page showed "market 0 B" while loading | corrected (skeleton) | none (page) |
| D1 | polish | tables cut off (pair matrix, credit column, coverage) | corrected in part | none (page) |
| D2 | polish | futures labels | corrected | test_v13_fix7_futures2_words.py |
| D3 | polish | rounding differed between page and server (71.2%) | corrected (rounded once, like the server) | none (page) |
| D4 | polish | "MCP server", a raw folder path and "JSON" in places a beginner meets first | NOT corrected (not in the files of the engineer assigned; the futures page still shows a folder path) | none |
| D5 | polish | account page details | corrected in part (the form names fields it has no box for) | none |
| D6 | polish | the unassigned-session sentence of the backtest page | NOT corrected (page text; not reached) | none |
| D7 | polish | a withheld backtest's credit/debit sentence | corrected (patch applied by W8-backend) | none |
| D8 | polish | "Add or remove" did not return to the comparison | corrected | none (page) |
| D9 | polish | futures details | NOT corrected (not reached) | none |
| D10 | polish | one p-value everywhere on Discover; class order explained | corrected in part | test_v13_fix7_lab_r2.py |
| D11 | polish | "-0.00%" and chart labels on the study page | corrected | none (page) |
| D12 | polish | regression and joint tests, a walk-forward page, an entry filter on credit, more than four measures | NOT corrected: owner's backlog | none |

"none (page)" means the engineer checked it on a sandbox build of the pages and no automated test pins it; the final browser run is
in docs/V13_REPORT.md section 14.

### 4.16 The final walk and the last fix pass (46)

**The walk.** From 09:43 to about 10:05 four verifiers went through the final build's pages on a copy of the owner's data folder
with the night's additions (notes: final_walk/{stored,discover,futures-account,results-shell}/notes.md, copied to
docs/v13_evidence/final/walk/). What it confirmed, each count from the notes file named:
- **Every Library entry opens** (final_walk/stored/notes.md): all 361 entries, opened one by one in Chrome by a script (269 older
  runs, 48 notebooks, 28 backtests, 13 studies, 3 conversations): no failed request, no console error, no error page. Every
  "could not" or "not found" on them is true of what is stored.
- **Figures recomputed and equal.** The total comes from the verifiers' own structured answers, not from their notes
  (docs/v13_evidence/final/walk/_result.json, "figures"): 141 compared, namely 6 on stored results, 117 on Discover, 4 on
  futures and account rules, 14 on result pages; 140 equal, and one printed two ways on the same page (stored-F: 2.4 points in
  the headline and 2.3 in the chance sentence, from the same stored 2.31). The verifiers also counted 44 defects there (7, 17, 8
  and 12); this section lists 45 (see below). What the notes themselves say:
  - Discover (final_walk/discover/notes.md): 90 of 90 figures of five findings equal to the verifier's own reading of the lab's
    registry file; 9 of 9 yearly bars of the QQQ noise band; the page's headline counts (168 families, 18,944 configurations, 24
    candidates, 177 findings from 190 files, 20,230 evaluations, the class counts) identical to the verifier's count; the pair table
    equal (no count given).
  - Account rules (final_walk/futures-account/notes.md): the pass rate of backtest a056957201e7 worked out again from its 706
    trades: 130 passed, 557 failed, 19 still open, 18.9% at size 1, and the same by year; at size 5 both bounds (143/559/4 and
    144/558/4, 20.4% and 20.5%). The NQ study (66 days, 17 up first, 45 down first, 4 in the same bar) was recomputed from the raw
    bars, but no page could show it (W-6 below), so there was nothing to compare with.
  - Result pages (final_walk/results-shell/notes.md): the total row of a 706-trade backtest (-$11,013.72) equals the sum of its 706
    trades; commissions $988.40 = 706 x 2 x $0.70 and $921.70 = 709 x 2 x $0.65; a rerun's change from $5,988.00 to $5,868.00 is
    exactly the one trade that left (-$352) and the four new sessions (-$472).
- **No stored file changed** while the verifiers worked: the sha256 of every stored plan result was the same before and after; the
  12 new files were the 6 results a verifier made through the pages (results-shell notes).

**What it found.** 45 defects (stored A-F, discover D1-D17, results-shell D1-D12 are the verifiers' own numbers; W-1 to W-10 are the
futures-account notes' unnumbered items, in the order of LEAD.md, then the two LEAD.md does not list). Two were serious and new in
V13: **discover-D1**, a finding's "Run it again" that answered "Method Not Allowed" and was shown as a failed reproduction, and
**discover-D2**, options findings whose dollars were labelled as basis points. A third, **results-shell-D1**, was labelled serious by
its verifier and is older than V13: in offline mode the Data page's check sent four requests to the data provider. The rest are wrong
words, units and controls. The lead gave five engineers the items in LEAD.md, with five contracts between their files (C-A to C-E),
and set some aside ("Not tonight"). Their accounts are fixes/w7-w9lab.md, w7-w9discover.md, w7-w9results.md, w7-w9respages.md and
w7-w9shell.md; an integrator applied the page patches they left for each other and ran the whole browser suite (fixes/w9-integrate.md:
157 passed, 0 failed, 0 skipped). **No correction below changes a figure, a trade or a count of a stored result**; every account says
so, and no plan/affected.py entry was added. What does change in what the owner sees: three results' out-of-date line (stored-B), 147
older runs now marked in the Library (stored-A), and the place of two options rows in the Discover list, now marked "reversed in
validation" because their validation figures are read at last (cand-E1-qqq-0dte-follow, cand-E1-spy-0dte-follow; fixes/w7-w9lab.md).

Tests are in backend/tests/ unless they name frontend/e2e; a quoted name is a browser test's title (shortened). "fails before" means
the account says the test was run on the code before the correction and failed; the w9shell browser tests were not run on an older
build (their account: they fail there because the element they look for did not exist).

| id | where | what was wrong | age | outcome | test |
|---|---|---|---|---|---|
| stored-A | Library, "Out of date: no" | lists all 269 older runs; 147 of them say "This run may be out of date" on their own page | V13 | corrected (w7-w9results 3, w7-w9respages 1): such a run carries `stale` in the Library (147 of 269) | test_v13_fix9_results_library.py (fails before); zz_w9_respages "the Library says 'may change (new data)'..." |
| stored-B | /r/227b22a85533, /r/848575d1b2e7, /r/1cc5435f8541 | "a correction made since applies to it" when the only reasons are no engine version and "4 sessions were stored after its last one" | V13 | corrected (w7-w9results 2, w7-w9respages 1): a level "data", worded "This result may change: sessions were stored after it was made."; Library filter "may change (new data)" | test_v13_fix9_results_rerun_and_stale.py `test_stale_level_is_data_...` (fails before); zz_w9_respages "a result whose only reason is sessions stored after it..." |
| stored-C | /results/<id> of discovery, graph, experiment, optimization runs | "This run is marked finished, but no result is stored for it" while a result is stored | V13 (before V13 the page failed) | in part (w7-w9shell 1): the page says what the run is and where it is drawn, never that nothing is stored; the palette opens such a run on its own page (for optimization and ML runs only since 4.17, shell-R2). Left: graph and experiment results are not sent with the run (the app.py patch was not applied); seven runs of deleted notebooks no page reaches ("Not tonight") | zz_w4_result_pages "a finished run of a kind this page does not draw..." |
| stored-D | older backtests, e.g. /r/12c8f11b3093 | "What changed" says the trades do not record how each was closed; the same page says "Every trade was closed on time" | not stated | in part (w7-w9respages 4): the page says the planned closing time and that how the exit was carried out was not recorded. Left: the server's own exit words for such a trade still say "on time" (the trade's sheet not checked) | zz_w9_respages "an older backtest that did not record how its trades were closed..." (fails before) |
| stored-E | an old conversation, /c/... | "18% of this plan's seven-day allowance used; resets 1:00 PM" from 10 Dec, in the present tense | older (V12) | corrected (w7-w9shell 10): "At the time of this answer (...)" for a turn not of today | none (seen on a sandbox page) |
| stored-F | /r/6af032d47cd7 | "2.4 points higher than the 53.2%" and "a difference of 2.3 points or more" for one gap | not stated | corrected (w7-w9results 5; patch to StudyView.tsx applied by the integrator): the sentence uses the figures as shown | none |
| discover-D1 | a finding's "Run it again" | "Not everything reproduced; see below. A2-timeofday/e0001711: Method Not Allowed"; the record is read-only, yet the page said "Each rerun is recorded in the registry" | V13, **serious** | corrected (w7-w9lab 1): the route takes an id with "/"; on a read-only record the rerun is refused before anything runs and the button is disabled with the reason; a failed request reads "could not be run again", never "not reproduced" | test_v13_fix9_lab_units.py (3 tests, fail before); zz_v13_fix9_lab_finding "a refused validation says so..." |
| discover-D2 | options findings, e.g. cand-E2-spy-ironfly-6 | dollars labelled bp: "+7.24 to +38.06 bp", "ended at +5475 bp" (the record: $5,475.05, $30.42 a trade); "Net per trade, after costs" blank | V13, **serious** | corrected (w7-w9lab 2, w7-w9discover 2): figures from the record's own backtest, in dollars ("+$30.42 per trade ... it ended at +$5,475.05"); drift and doubled-cost sentences only where the record has those figures | test_v13_fix9_lab_units.py `test_an_options_split_is_in_dollars_...` (fails before); zz_v13_fix9_lab_finding "an options finding is shown in dollars..." |
| discover-D3 | Discover list | validated options candidates listed "not validated" | V13 | corrected (w7-w9discover 2): each row in its own unit, from the server | zz_v13_discover "each row prints its figures in the unit the server gives..." (fails before); test_v13_fix9_lab_units.py `test_every_list_row_carries_its_unit_...` |
| discover-D4 | Discover | read-only said only at the question box after 177 rows, in jargon, under an invitation to ask | V13 | in part (w7-w9discover 1, w7-w9lab 8; in part since 4.17, discover-R7): said at the top in plain words with what the owner can do (quit Strata, move the lab folder aside); no invitation while the box is disabled. Left: a finding's own page still gives the reason in the lab's words | zz_v13_discover "a record that can only be read says so at the top..." (fails before); `test_the_summary_says_what_the_owner_can_do_...` |
| discover-D5 | docs/V13_REPORT.md | names "SPY/QQQ relative-volume pair" and "QQQ noise band", which no row carries | V13 | not corrected on the page (no engineer's item: the page still lists findings under their hypotheses' own words); the report now gives the two findings' addresses instead of those names (docs/V13_REPORT.md section 12) | none |
| discover-D6 | three candidates (cand-B2-spy-vwapband-touch, cand-C-spy-prevret-custom, cand-F-iwm-logit-1000) | a validation attempted and refused reads "It was not taken to validation" | V13 | corrected (w7-w9lab 3): "Its validation was attempted and refused ...", with the record's reason | `test_a_validation_that_was_attempted_and_refused_is_said_with_its_reason` (fails before) |
| discover-D7 | Discover list and findings | the teams' internal notes ("OFFICER JUDGMENT", "H2", file paths) shown unexplained | V13 (record text) | in part (w7-w9discover 5): a line that these are the teams' notes as written and a key to ten terms; the record is not rewritten. Left: "deflated Sharpe/DSR", "spend_holdout", "check_custom" not defined; long and repeated notes unchanged | zz_v13_discover "the teams' notes are shown as written..." (fails before) |
| discover-D8 | "What would change it" | "More trades on development (at least 100)" on a finding with 1,050 | V13 | corrected (w7-w9lab 4): only lines the record's figures make true | none (seen on a sandbox page) |
| discover-D9 | Back from a finding | class filter, search and place in the list lost | V13 | corrected (w7-w9discover 4): kept in the address, place restored | zz_v13_discover "Back from a finding keeps..." (fails before) |
| discover-D10 | noise band rule | "between 09:31 and 15:30" while the signal starts at 10:00 | V13 | corrected (w7-w9lab 5): the signal's registered setting | none (seen on a sandbox page) |
| discover-D11 | noise band | "validation could not be evaluated because of a harness defect" beside a recorded validation | not stated | not corrected: the record's own text ("Not tonight") | none |
| discover-D12 | fam-A1-breakouts-A1-vol-break | "Rejected ... OFFICER JUDGMENT: ... (the rules give Inconclusive)" | not stated | not corrected: the record's own text ("Not tonight") | none |
| discover-D13 | Discover list | never says "simulated"; "bp" undefined | V13 | corrected (w7-w9discover 3): one line at the top | zz_v13_discover "each row prints its figures..." (fails before) |
| discover-D14 | options split table, 1100x700 | Validation column cut off | not stated | corrected (w7-w9lab 7) | none (measured on a sandbox page) |
| discover-D15 | a merged repeat opened by its own address | does not say it is listed as one row with another; "also recorded as" ids not links | not stated | corrected (w7-w9lab 6) | zz_v13_fix9_lab_finding "an options finding is shown in dollars..." (checks the link) |
| discover-D16 | pair rule | leg ids without the team prefix | not stated | not corrected (not in LEAD.md) | none |
| discover-D17 | finding headings | whole hypothesis in display type, lower-case starts | not stated | not corrected ("Not tonight") | none |
| results-shell-D1 | Data, "Re-check without a key" | in offline mode, 4 requests to the data provider | older (V6), **serious** | corrected (w7-w9shell 5): in offline mode nothing is requested; the page says "Not checked: Strata was started in offline mode ..." | test_v13_fix9_shell_offline_access.py (3, fail before); frontend/e2e/v6.spec.ts (updated) |
| results-shell-D2 | "Change and run again" | the same question asked again recalculated (7.3 s) and stored a copy (f33b51e694ad, 923a6edf7263) | V13 | corrected (w7-w9results 1, w7-w9respages 2): the stored record is returned (`reused: true`) and the page says the question was already answered and when | `test_the_same_changed_question_asked_again_from_a_page_returns_the_stored_record_and_stores_no_copy` (fails before); zz_w9_respages "a run answered by an identical stored record..." |
| results-shell-D3 | Library groups | unrelated page results filed as "Part of Strategy A, gross ..." | V13 | corrected (w7-w9results 4): grouped with the result they were run again from | `test_results_made_from_a_page_are_grouped_...` (fails before) |
| results-shell-D4 | Tools menu | opens on "Simple" with its tooltip; first Escape does not close it | V13 | corrected (w7-w9shell 3) | zz_v13_shell "the Tools menu opens on its first item..." |
| results-shell-D5 | Cmd+K | does not find a saved result by a word of its title | older | corrected (w7-w9shell 4): a Library group in the palette | zz_v13_shell "the palette finds a saved result by a word of its title..." |
| results-shell-D6 | running-job row | after Cancel the row vanishes without a word; its progress lags the page (56% against 63%) | V13 | in part (w7-w9shell 6): "Cancelled: <name>, at N% done." for 6 s. Left: the lag; no browser test | none (seen on a sandbox) |
| results-shell-D7 | a result run again | nothing says its figures differ (706 to 709 trades, $5,988.00 to $5,868.00) | not stated | corrected (w7-w9respages 3): both records' main figures side by side | zz_w9_respages "a result run again shows its main figures..." (fails before) |
| results-shell-D8 | out-of-date line | does not name the correction (only under "What changed") | not stated | not corrected ("Not tonight") | none |
| results-shell-D9 | session and trade charts | note clipped ("35 price = close of the 09:34 bar"); "$477.29" over the "$477.00" tick | not stated | in part: the note (Candles.tsx patch, applied by the integrator). Left: the price tag over the tick | none |
| results-shell-D10 | "Where did the money go?" | "$11,014" beside "-$11,013.72"; price cells "$21.631" beside "$13.6188" | not stated | in part (w7-w9respages 6): the sentence to the cent. Left: the price cells | zz_w9_respages "Where did the money go?..." (fails before) |
| results-shell-D11 | a cancelled run's page | red box "Run cancelled: cancelled" | older | corrected (w7-w9shell 11): a calm line, how far it got, nothing stored | zz_w4_result_pages "a cancelled run says so calmly..." |
| results-shell-D12 | a changed result | keeps the old question as its title | not stated | not corrected ("Not tonight") | none |
| W-1 | /account after a rule is edited | the source still names the example | V13 | corrected (w7-w9shell 2): "started from the example ..., then changed" | zz_v13_account "rules changed from an example say they started from it..." |
| W-2 | /account, no profit target | footer: "a past pass rate promises no future payout" | V13 | corrected (w7-w9shell 7) | zz_v13_account survival test (an assertion added) |
| W-3 | /account | "the middle half took 33.3 to 72.8 trading days" | V13 | corrected (w7-w9shell 8): whole days | none |
| W-4 | home page | "NQ, ES, RTY and YM futures" while MYM is stored | V13 | corrected (w7-w9shell 9): the list of what is stored | none |
| W-5 | /futures, "Load the sample" | "47 datasets written (47 new)" for 50 files, no word on the other three | V13 | corrected (w7-w9shell 12; page patch applied by the integrator): three files merged into YMZ2026, named | test_v13_fix9_shell_futures_sample.py (3, fail before) |
| W-6 | /futures | no page form starts a futures study or backtest | V13 | in part (commit 3de2765, fixes/w10-futures-form.md; was "Not tonight"): "Run a study now" runs three ready plans, each checked by the engine first. Left: no form for the whole plan language, no period or cost fields, one target; "Change and run again" on a futures result does not offer the target, the stop or the time | zz_v13_fix10_futures_form (the switched-off state only) |
| W-7 | /account | the 95% interval of an 18.9% pass rate starts at 0.0% ("0.0% to 44.9%") | V13 | not corrected ("Not tonight") | none |
| W-8 | /compare | "traded 670 sessions that not all the others did" | not stated | not corrected ("Not tonight") | none |
| W-9 | /futures in an offline copy | offers questions that open the assistant, which is switched off | not stated | not corrected (not in LEAD.md) | none |
| W-10 | /compare | a card's label is the question cut short | not stated | not corrected (not in LEAD.md) | none |

Of the 45: 27 corrected, 6 in part, 12 not when this was written. With the figures check below, this section counts 46 defects: 28
corrected, 6 in part, 12 not; since then W-6 and discover-D4 are in part (see "Since this section was written"), so 27, 8 and 11. "Not stated" in the age column means the notes do not say.

**Three more corrections of this hour.**
- **The figures check and a date written day first** (counted: 1 defect, corrected). Two real assistant turns on the final build at
  09:47 gave figures equal to the hand-verified ones, but the assistant's figures check reported the "10" of "10 December 2026" as a
  figure no tool returned. Commit 67c9ca1: a rule `_DAY_MONTH` in backend/strata/ai/claude_code.py removes a day (1-31) followed by
  a month name before figures are looked for; test_v13_fix9_figures_dates.py, 16 tests (the lead recorded that they fail without
  the rule). A number that is not a day before a month name is still looked for (`test_a_number_that_is_not_a_day_is_still_looked_for`).
  No stored result is affected.
- **A page opened by its address waited 0.3 s** (not counted as a defect: a speed correction). React 19 holds a lazily loaded
  route's fallback for 300 ms, so the page was drawn about 0.3 s after its file arrived. Commit a7151d8 (frontend/src/main.tsx,
  index.css; fixes/w9-pageload.md): the first page is drawn as soon as its file is in. By the page's own clock (median of 5,
  files cached), content at 323-383 ms before and 53-108 ms after on nine pages, layout shift 0.000 on all 90 loads after; the whole
  browser suite on a copy, 140 passed, 0 failed, 0 skipped. What it does not do: only the first page of a start is changed
  (navigation inside the app is as before); a page still asks for its data after its file arrives; the earlier "about 0.82 s" was
  mostly the measuring tool's 500 ms polling step, and the scripts that measured it were not changed. No browser test pins it.
- **The first Library listing after a start** (not counted as a defect: a speed correction; in commit be2ce72). The first listing
  works out every result's out-of-date state (0.854-0.868 s in the medians below). Now a warm-up does that work once, in the background, after the first
  health answer (fixes/w9-libwarm.md). Measured on a copy of the owner's library (median of 5): a listing asked 1 s after the health
  answer took 0.868 s before and 0.011 s after; **asked at the very instant the engine first answers, it gains nothing** (0.854 s
  before, 0.866 s after): the warm-up can only start then, and the listing waits for it rather than doing the work twice. 190 of 190
  answers byte-identical with and without it. A stop in the first 0.4 s after that answer takes 0.36-0.38 s instead of 0.19-0.21 s. Switched off with
  `STRATA_LIBRARY_WARM=0`. Test: test_v13_fix9_library_warm.py, 11 tests. The Mac application's start-and-stop test was run
  again because start and stop changed: 57 of 57 scenarios passed (10:34-10:49).

**Two older tests brought up to date.** The last full backend run (10:25-10:33) gave 4,950 passed, 273 skipped, 2 failed:
test_v13_fix4_api_shell.py `test_without_a_key_the_provider_box_says_optional_and_not_blocked` and test_v6_security.py
`test_every_v6_route_refuses_another_machine_without_the_token`. Both describe a copy of Strata that may reach its data providers,
while the suite runs in offline mode, and since results-shell-D1 an offline copy answers "offline" on the data-access report. Each
test now sets the mode it describes (a comment says why); its assertions are unchanged, and the offline answer is pinned separately
by test_v13_fix9_shell_offline_access.py. The three files: 25 passed (run again for this section). The product was not changed for
them. This is not a weakening: nothing the tests asserted was removed, and the case they no longer cover has its own test.

**Not done** (from the five accounts, fixes/w9-integrate.md and LEAD.md):
- No browser test for "What would change it" (D8), the custom signal's window (D10), the "Cancelled" line (results-shell-D6) or the
  past-tense usage line (stored-E): seen on sandbox pages only. The w9shell browser tests were not run on an older build.
- An options finding still shows the record's `execution_assumptions` (share-rule fills, costs in bp) as written; the assistant's lab
  tools were not looked at for options units.
- The results engineer's warm listing cost: without the Library warm-up, marking older runs (stored-A) costs about 180 ms more on the
  first cold listing; with it, 8 to 11 ms more. A result reused from a page keeps its own link; the repeat is noted beside it.
- The page line of results-shell-D2 was tested with a stand-in answer, not seen against the real route by its engineer.
- The server's exit words for a trade made before engine 7.1.0 still say "on time" (stored-D).
- The price tag over the axis tick (results-shell-D9); the minus sign of dollar figures is a hyphen beside bp figures' "−".
- backend/strata/api/app.py: graph and experiment results are not sent with the run (patch in fixes/w7-w9shell.md, untested, not
  applied).
- The integrator did not reproduce the build server's own browser (chromium) or its retry.
- The page-load change: no prefetch of a page's data; the measuring scripts still poll on a 500 ms step. The Library warm-up: no
  disk cache; the strike-ladder build (0.28 s) and the double reading of each record remain.
- LEAD.md "Not tonight": a page form for futures studies and backtests (W-6; in part since, commit 3de2765); the out-of-date line naming the correction
  (results-shell-D8); a changed result's title (results-shell-D12); the records' own stale texts (failure modes, leg ids, "Rejected
  for a reason that gives Inconclusive": discover-D11, D12); the 95% interval starting at 0.0% (W-7); seven experiment and graph
  results of deleted notebooks no page reaches (before V13); Compare's wording of sessions not shared (W-8); the finding headings
  (discover-D17).

**Since this section was written.** W-6 is corrected in part by commit 3de2765 (fixes/w10-futures-form.md): the Futures page's
"Run a study now" runs three ready plans (how often a contract went up one distance before down another from a time of day; the
range by session; one simulated trade a day with a stop, a target and a closing time), each checked by the engine before it runs. In
a browser on a copy of the owner's data the first plan as it stands gave 66 entries, 62 decided, 17 target first, 45 stop first, 4
both in one bar, the figures recomputed by hand earlier in the night. In part because: it is three ready plans, not a form for the
whole plan language; there are no period or cost fields; one target; its browser test (zz_v13_fix10_futures_form) covers only the
switched-off state, because the test data holds no futures bars; "Change and run again" on a futures result does not yet offer the
target, the stop or the time. discover-D4 is now counted in part: the independent re-check (4.17, discover-R7) found that a finding's
own page still gives the read-only reason in the lab's words; only the top of the list got plain words. With both, this section
counts 27 corrected, 8 in part, 11 not.

### 4.17 The independent re-check of the last pass (17)

**The re-check.** From 10:48 to 11:01 three new verifiers went through the pages the last fix pass changed, on the pushed tree
fb9a3c5, served by that code over a fresh copy of the owner's data, and compared what the pages say with their own reading of the
stored files (structured answers: docs/v13_evidence/final/recheck/_result.json; notes: docs/v13_evidence/final/recheck/
{discover,results,shell}.notes.md). Figures: 403 compared (Discover 285, result pages 66, shell and data pages 52), 399 equal. The 4
that differ are Discover list rows 0.1 bp off the registry because a figure was rounded twice (e.g. "+5.0 bp" for the registry's
4.9472, sent as 4.95). They reported 22 defects (discover 9, results 6, shell 7), numbered here discover-R1 to R9, results-R1 to R6 and
shell-R1 to R7 in the order of the file. Five of them are defects this audit already holds (the verifier's notes say so for
discover-R7 and R8); they are listed as "seen again" and not counted a second time. That leaves 17 new defects.

**The corrections.** One engineer corrected ten items on the pages from 11:04 to 11:16 (frontend only; commit 78ef996;
fixes/w11-recheck-fixes.md). The whole browser suite on a copy of the committed tree: 164 passed, 0 failed, 0 skipped (the 157 of
before, the futures form's 1, six new); the type check is clean. No file of the engine or the server changed after fb9a3c5, on which
the full backend suite (4,952 passed, 273 skipped, 0 failed) and the Mac application's start-and-stop test (57 of 57) had run. The
new browser tests were not run on the code before the correction. **These corrections were not re-checked by a third party when this was written; they were at noon (4.18).** No
correction changes a figure, a trade or a count of a stored result.

Serious, annoying, cosmetic and the origin are the verifiers' own labels ("last pass" = introduced by the last fix pass of 4.16).

| id | where | what was wrong | how serious | origin | outcome | test |
|---|---|---|---|---|---|---|
| discover-R1 | Discover, the key to the terms | BH defined as a correction for every configuration tried in the program | annoying | last pass | corrected (w11 A): a correction of each candidate's validation p-value for the candidates evaluated on validation | zz_v13_discover "the key defines BH and the placebo as the lab computes them..." |
| discover-R2 | Discover, the key to the terms | the placebo defined as trades entered at random times | annoying | last pass | corrected (w11 A): the real trades, same times of day and direction, moved to sessions drawn at random | same test |
| discover-R3 | every options finding | states the share rules' costs and fills as its own | annoying | there before | corrected (w11 D): says the record carries the share rules' standard text, which does not describe an options plan | zz_v13_fix9_lab_finding "an options finding does not present the share rules' fills and costs as its own..." |
| discover-R4 | Discover, the protocol paragraph | "fewer than 100 development trades is Inconclusive", contradicted by 9 rows Rejected by a reviewer's judgment | annoying | there before | corrected (w11 B): the sentence names the random-entry test and a reviewer's judgment | zz_v13_discover (the key test; the sentence is visible) |
| discover-R5 | cand-E1-qqq-0dte-follow, "What could be wrong" | shows the SPY candidate's failure modes | annoying | honest but awkward | not corrected: the content of the research record, which Strata does not rewrite | none |
| discover-R6 | Discover list rows | 4 figures 0.1 bp off: rounded to two decimals by the server, then to one by the page | cosmetic | unknown | corrected (w11 C): every bp figure of a row prints the server's two decimals | zz_v13_discover (asserts "+4.95 bp", no "+5.0 bp") |
| discover-R7 | a finding's "Does it reproduce?" | the rerun refusal in the lab's words | cosmetic | there before | seen again: = discover-D4 (4.16), now counted in part there; not corrected | none |
| discover-R8 | cand-D-relvol-pair, the rule | names evaluations e0007056 and e0007057, the table D-intermarket/e0006563 | cosmetic | there before | seen again: = discover-D16 (4.16); not corrected | none |
| discover-R9 | Discover rows against finding tables | dollars with a hyphen ("-$20.65") beside "−$20.65" and bp with "−" | cosmetic | there before | not corrected (noted in 4.16's "Not done", without a row); left to the owner | none |
| results-R1 | an older run's page against its Library row | "This run may be out of date." against "May change: a correction made since applies to it" | annoying | last pass | corrected (w11 E): the page prints the Library's words, then the notices | zz_w4_result_pages "a run filled on trade prints..." (a synthetic notice added) |
| results-R2 | /r/30babe0c4459 | "Run again from" prints the parent's own "(changed: -1 → -2)", read as this run's change; nothing says the same plan was calculated again; heading "(no question was recorded)" | serious | unknown | in part (w11 J): when the plans are identical the line adds "Nothing was changed: the plan is the same as that result's, and it was calculated again", and names both engine versions when they differ. Left: the parent's title is printed with its "(changed ...)"; a difference of code alone is not named; the empty heading | zz_w9_respages "a result run again from an identical plan says that nothing was changed..." |
| results-R3 | /r/9944ffd314f8 | the title says "no commission" for a run at $1.00 a contract | annoying | there before | seen again: = results-shell-D12 (4.16); not corrected | none |
| results-R4 | /r/9944ffd314f8, "Where did the money go?" | the before-costs profit given twice in one paragraph | cosmetic | unknown | not corrected; left to the owner | none |
| results-R5 | a trade's session chart | the entry tag covers the lowest axis label, with three decimals | cosmetic | unknown | seen again: = results-shell-D9 (4.16, in part); not corrected | none |
| results-R6 | Library, older study runs | 102 study runs of old engines carry no mark, while results with no recorded engine are marked "earlier engine" | cosmetic | honest but awkward | not corrected: an older run is marked only when a correction's notice applies to it; left to the owner | none |
| shell-R1 | /results/ab5231ac3aa7 (a fills check) | sends the reader to a page that does not show the check, and names the wrong tab | serious | last pass | corrected (w11 F): names the notebook and its Execution tab, or says no page draws it and that the raw record holds its summary | zz_w4_result_pages "a fills check names the notebook tab that draws it, or says that no page draws it..." |
| shell-R2 | Cmd+K | cannot find optimization or ML runs, so stored-C's "the palette opens such a run on its own page" could not happen for them | serious | there before | corrected (w11 H): the palette asks for optimization and ML runs too | zz_v13_shell "the palette asks for optimization and ML runs too..." |
| shell-R3 | Data (Get free data, Sources, Collectors) and Settings, in an offline copy | buttons still reach the data providers (code read, not pressed) | serious | there before | not corrected (see section 5) | none |
| shell-R4 | Data, Readiness, expired-contract history, after an offline re-check | the panel shows the earlier check's 4 requests and "401" findings as this check's | annoying | last pass | corrected (w11 I): the earlier findings only under "The last check made while online, on <date>, found:" | v6.spec.ts "offline, an earlier online check's findings are shown only under a line that says so..." |
| shell-R5 | an experiment's or a graph's page | does not say its result is stored; the result is not sent with the run | annoying | honest but awkward | seen again: = stored-C (4.16, in part: the app.py patch not applied); not corrected | none |
| shell-R6 | /results/bd7f0d89bc0f | an interrupted run's heading prints its last progress message as the error | cosmetic | there before | corrected (w11 G): the error, then "Where it stopped: ..." | a zz_w4_result_pages test (the account: "same w4 test") |
| shell-R7 | Data, Readiness, "Re-check without a key", offline | the button still offers a re-check and speaks of requests | cosmetic | honest but awkward | corrected (w11 I): switched off, reads "Nothing is sent while offline" | v6.spec.ts data readiness test (updated) |

Of the 17 new: 11 corrected, 1 in part (results-R2), 5 not (discover-R5, discover-R9, results-R4, results-R6, shell-R3). Seen
again, not counted: discover-R7, discover-R8, results-R3, results-R5, shell-R5.

**What it teaches.** The last fix pass (five engineers in thirteen minutes; 52 files changed with its integration) passed its own tests and the whole browser suite
and still introduced five defects of its own (discover-R1, R2, results-R1, shell-R1, shell-R4), none in a calculated result (shell-R4 showed an
earlier check's count of requests as the current one's); only an independent re-check found them. The re-check's own corrections were re-checked at noon (4.18): eight of ten held as written.

### 4.18 A last check of 4.17's corrections and of the futures form (3 new, counted apart)

**The check.** From 11:54 to 12:02 two more verifiers worked on their own copies of the owner's data with the final build
(structured answers and notes: docs/v13_evidence/final/recheck2/). One read the ten corrected places of 4.17 against the stored
records and the laboratory's documents (110 statements and figures compared, 108 held). The other ran the three plans of the
Futures page's "Run a study now" through the page and recomputed their results from the stored one-minute bars with code that does
not import Strata: 90 of 90 figures equal (first passage; four sessions with all 261 rows; all 66 trades of the backtest, net
-$7,747; a changed plan). Not reached: the "Load the sample" button itself, the pricing of a time exit (no trade reached 16:00),
the bootstrap intervals.

| id | where | what | serious? | outcome | test |
|---|---|---|---|---|---|
| shell-R1 again | /results/<a fills check> | the corrected page said "no notebook is recorded for the backtest it checks" and "No page draws it"; a notebook did run that backtest (its messages record the run) and draws the check under its Execution tab; the page looks only in the backtest's config, which names no notebook on any of the 14 checked backtests | serious | shell-R1 is now corrected IN PART: the sentence claims only what the page knows ("This page cannot say which notebook that is: the backtest's own record does not name one"); the page still does not find the notebook | zz_w4_result_pages.spec.ts (the fills-check test, changed) |
| results-R2 again | /r/30babe0c4459 | as in 4.17 (in part); the verifier adds that the two records' code fingerprints differ, which the page does not say | annoying | unchanged: in part | none |
| last-F1 | /futures, "Run a study now" | an entry time at which no bar exists (17:30 New York, inside the daily halt), or later than the plan's own end, is accepted by the engine's check and run; the stored result is empty and says no date qualified | annoying | not corrected (the engine's plan check passes it) | none |
| last-F2 | /futures, "Run a study now" | the introduction said "as the first sentence of this page says" of the sample's source and delay; that sentence does not say it | cosmetic | corrected: the reference is removed | none |
| last-F3 | /futures, no bars stored | the switched-off block shows NQ in its contract box | cosmetic | not corrected | none |

**Counting.** These came after the totals of sections 1 and 4.12 were counted and are NOT in them: 3 new defects (last-F1 to F3: 1
corrected, 2 not). shell-R1, counted as corrected in 4.17, is corrected in part. With them the night's count would read 296 found,
258 corrected (37 of them in part), 37 not, 1 judged designed behaviour. The two sentences changed at 12:05 were checked by the
type check and the whole browser suite (164 passed, 0 failed) and by nobody independent.

### 4.12 Row counts

| source | rows | corrected | corrected in part (counted as corrected) | not corrected | designed |
|---|---|---|---|---|---|
| first audit | 82 (4.1: 10, 4.2: 26, 4.3: 15, 4.5: 15, 4.6: 16) | 75 | (ai-bridge-6 until users-r1-A11) | 6: backtest-engine-2, statistics-10, data-time-7, data-time-9, ai-bridge-13, ai-bridge-14 | 1: ai-bridge-10 |
| second audit | 22 (4.1: 3, 4.2: 1, 4.4: 4, 4.7: 7, 4.8: 7) | 22 | recompute-studies-1, macos-app-5 | 0 | 0 |
| review | 40 (4.1: 5, 4.2: 8, 4.9: 12, 4.10: 11, 4.11: 4) | 37 | F2, F3, F4, F5, M5, L3 | 3: E3, F10, M1 | 0 |
| after this document (4.13) | 22 | 20 | users-r1-A2, users-r1-A8, users-r1-A10 | 2: users-r1-A14, users-r1-B5 | 0 |
| second review (4.14) | 21 | 18 | R2-2, S2-3 | 3: E2-7, E2-8, E2-9 | 0 |
| held-out users (4.15) | 43 | 38 | A1, A2, A4, A9, A12, A13, A14, B3, B6, B8, C2, D1, D5, D10 | 5: A18, D4, D6, D9, D12 | 0 |
| final walk (4.16) | 46 (45 of the walk, 1 figures check) | 35 | stored-C, stored-D, discover-D4, discover-D7, results-shell-D6, D9, D10, W-6 | 11: discover-D5, D11, D12, D16, D17, results-shell-D8, D12, W-7 to W-10 | 0 |
| re-check (4.17) | 17 (22 reported; discover-R7, R8, results-R3, R5, shell-R5 are 4.16 rows seen again) | 12 | results-R2 | 5: discover-R5, discover-R9, results-R4, results-R6, shell-R3 | 0 |
| total | 293 | 257 | | 35 | 1 |

Every finding of the eight sources is placed exactly once; the five re-check findings that repeat a 4.16 row are counted there only. The page-load wait and the Library warm-up of 4.16 are speed
corrections and are not counted; the two older tests brought up to date in 4.16 are not defects. One defect was found twice: users-r2-A8 is review 2's R2-3 (corrected
once, counted in both sources). The two regressions of older tests found during the night (section 6, item 2) are not counted: they
were made and corrected tonight. ai-bridge-6, corrected in part when this document was first written, is now
corrected in full (users-r1-A11); its row stays in the first audit's count. The research harness's custom-signal row (4.10, last row)
is outside these counts. The commit message of the first round of corrections (45f7cd7) says "76 corrected"; that count
includes ai-bridge-10, which its engineer judged designed behaviour.

## 5. Not corrected, and why

> What version 14 did with each of these: [What became of V13's open points](V14_REPORT.md#what-became-of-v13s-open-points).

| id | reason given | what to know when using the feature |
|---|---|---|
| backtest-engine-2 | too large to finish safely: paying dividends needs a cash flow in positions and account, a trade field, the audit's independent P&L check and the replay | positions holding shares (covered calls) are understated by the amount the record now states in `dividends_left_out` |
| statistics-10 | deliberate and pinned by tests/test_v4_stats.py:92; the proper fix touches 4-5 callers and the Holm corrections | very small resampled p-values on clustered data are not supported by the resampling; read them as "small", not as their digits |
| data-time-7 | disclosure only; answering on minute sessions only would restructure every pre-2016 gap or range study (owner's decision) | a study reading open/high/low over years before and after the minute record mixes two records; the result says so |
| data-time-9 | the fix belongs in the bar audit, not in the study engine; dropping bars by a threshold was tried and reverted | IWM 2018-04-02's session high is 158.78 from one off-market print |
| ai-bridge-13, ai-bridge-14 | suspected only; reproducing needs the real Claude Code program | if a conversation cannot continue after an early first turn, start a new one; very large get_trades pages may be cut by Claude Code |
| ai-bridge-10 | designed rule, pinned by a test | while the tools are starting, a follow-up that states a figure it worked out is not shown |
| E3 | data layer; the index records no "asked for at" time | an entry can be traded rather than skipped because a later signal on the same session asked for that strike; never a different contract or price |
| E1 rule choice | the half-median-spacing rule can refuse a strike that is the listed one on ladders mixing $0.50 and $1 rungs (IWM 2024-03-01: the 204 put refused at 204.43); a local rule would accept it but again accept SPY "fixed 688 -> 690"; left to the owner | such moments are skipped as "strike not stored", not traded wrongly; one IWM plan changed by this |
| F10 | a note, not a refusal | one contract with two 50% targets leaves entirely at the first |
| M1 | correcting it changes what options rows are written while a team was still writing them | options findings in the laboratory keep the class they were written with |
| users-r1-A14 | the cost model's default is the owner's decision (proposed: the larger of 3% and $0.01 a share) | each result reports its average slippage per option share in cents and warns when it is under a cent |
| users-r1-B5 | the study language has no running all-history maximum or recovery time; building one tonight was decided against | the assistant refuses and names the nearest measure (the fall from the one-year high) |
| E2-7 | measured, not changed: blocks of four times the window do not bring the miss rate to 5% | the 95% range of a multi-session outcome shorter than 10 sessions misses about 7 times in 100 instead of 5 (5-session outcome); read it as slightly too narrow |
| E2-8 | the ladder-hole rule is the owner's decision (lead's ruling) | false refusals on real 0DTE ladders, and a ladder that is sparse everywhere is not seen as a hole |
| E2-9 | not reached | "never downloaded" can be said of a strike that is stored and trades later that session; words and counts only, never a trade |
| users-r2-A18, D4, D6, D9 | not reached tonight | titles that do not say what was computed; a folder path and technical words on the futures page; two page sentences; futures details |
| users-r2-D12 and the "Not tonight" list | owner's backlog (docs/v13_evidence/users/round2/LEAD.md): A13's cap at the width and tick rounding (a change of the fill model), A14's "start after the breakout bar", B3's CSV download, D12, the overnight futures session of B8 | as stated |
| Partial corrections | R2-2 (no per-job code check in the in-process runner), S2-3 (the command line still merges), the fourteen held-out users' items marked "in part" in 4.15, F2 (no finer bars), F3 (no horizon-correct baseline), F4 (store.load_plan), F5 (mark high), M5 (validation figures still returned), L3 (page regions vs stability), recompute-studies-1 (window measures over a partly overlapping hole), users-r1-A2 (execution model unchanged; a condition met and never carried out records nothing), users-r1-A8 (junk rows can still be stored), users-r1-A10 (compare and account answers have no page of their own) | as stated in the inventory |
| discover-D5 (4.16) | no engineer's item: the names are the report's, not the page's | the two findings the report recommends are listed as cand-D-relvol-pair and cand-A2-qqq-noise-band; searching the report's names does not find the first |
| discover-D11, D12, D17, results-shell-D8, D12, W-7, W-8 (4.16) | "Not tonight" (final_walk/LEAD.md), left to the owner | the records' own stale texts are shown as written; the out-of-date line does not name the correction (it is under "What changed"); a changed result keeps the old question as its title (seen again as results-R3: "no commission" in the title of a run at $1.00 a contract); an 18.9% pass rate's interval can start at 0.0%; Compare's sentence on sessions not shared is awkward; finding headings are the whole hypothesis |
| discover-D16, W-9, W-10 (4.16) | not in LEAD.md, not reached | a pair rule names its legs' evaluations without the team prefix; an offline copy's Futures page offers questions the switched-off assistant cannot answer; a Compare card label is the question cut short |
| Partial corrections of 4.16 | W-6 (three ready futures plans on the Futures page; other futures studies and backtests start only from the assistant; no period or cost fields; one target), discover-D4 (a finding's own page gives the read-only reason in the lab's words), stored-C (graph and experiment results not sent with the run: the app.py patch in fixes/w7-w9shell.md is untested and not applied), stored-D (the server's exit words for trades before engine 7.1.0), discover-D7 (three terms undefined), results-shell-D6 (the job list's progress lag), D9 (a price tag over an axis tick), D10 (price cells with three and four decimals) | as stated in 4.16 |
| shell-R3 (4.17) | not corrected on purpose: offline mode is a start-up switch which the Mac application does not offer (tests and hand-started copies use it; the assistant's tool process and the calculation workers set it for themselves). The verifier proposed one guard in the two shared request functions; it was neither made nor tried, because the test suite sets offline mode for itself and reaches the providers through stand-in transports (backend/tests/conftest.py), so that guard needs those tests changed first, or a guard at each of the ten entry points instead; docs/V13_REPORT.md section 13, item 15, leaves it to the owner | in an offline copy, Get free data, Sources (ingest, Live check), Collectors and Settings buttons can still send requests to the data providers (found by reading the code; not pressed); only the Data page's check is held back |
| discover-R5 (4.17) | the content of the research record, which Strata does not rewrite | the QQQ follow candidate's "What could be wrong" names the SPY candidate's failure modes |
| discover-R9, results-R4, results-R6 (4.17) | cosmetic, left to the owner | dollar figures with a hyphen beside "−"; the costs paragraph gives the before-costs profit twice; 102 older study runs carry no out-of-date mark while results with no recorded engine are marked "earlier engine" |
| Partial correction of 4.17 | results-R2: the parent's "(changed ...)" is still printed in "Run again from"; a difference of code alone is not named; the heading "(no question was recorded)" | as stated in 4.17 |
| Account M4 | cautious, not wrong: a failure that could only have moved to the entry day is reported as not decided | some starts read "not decided" where only the day is unknown |

## 6. Open when this was written, and what became of it

First written at about 06:20 with eight open items; brought up to date at about 07:25 from the later engineers' accounts
(fixes/w4-*.md, w5-*.md) and the code, and again at about 09:20 (fixes/w6-*, w7*, w8-backend.md). At about 11:00 nothing listed
here was closed by the final walk's hour; what it left open is in section 5 and the "Not done" of section 4.16. At about 11:20:
the last fix pass (five engineers in thirteen minutes; 52 files changed with its integration) passed its own tests and the whole browser suite and still introduced
five defects of its own, none in a calculated result, which only an independent re-check found (4.17); the re-check's corrections were
themselves re-checked at noon (4.18): eight of ten held as written, one had put a new wrong sentence in the place of the old.

Closed since:
1. **Ladder-gap correction (E1) in the version and the stale table**: ENGINE_VERSION 7.2.2 with a history line; an affected.py
   entry decided from the record and the store marks exactly the 21 records of 2.3 (82 stored files hashed before and after:
   unchanged); the skip reason says "a nearer strike may exist that is not stored". Test: test_v13_fix4_engine_ladder_words.py.
2. **Engine corrections E1-E5**: report docs/v13_evidence/corrections/w3-FX-engine.md; code and tests in place; the
   test_v12_plan_audit.py update for E2 is applied. E3 stays open (section 5).
3. **The zero-cost headline** (docs/v13_evidence/corrections/PENDING_LOCKED.md item 3): applied (R2-3 in 4.13; test_v11_backtest.py).
4. **The second integration ledger** exists (fixes/w4-INT-B.md): its proofs passed (an identical request reused, 3.35 s to 0.054 s,
   record bytes unchanged; a pretend engine change gives a new id and leaves the old record untouched; 41 of 41 records carry a
   true `stale`; the tool server refuses on a different code fingerprint, exit 4). Test: test_v13_int_b.py.
5. **Merging and reclassifying the laboratory's registries**: done by the final adjudication (H3 row; docs/v13_evidence/lab/).
6. **ai-bridge-6 on the result page**: corrected (users-r1-A11; test_v13_fix4_assistant_w5.py).
7. **Engine version**: 7.2.3 (targets and stops on recorded prices, late exits reported: 2.17, 4.13), then 7.2.4 at about 08:24
   (the second review: sizing by the loss at the stop counts slippage, a late exit keeps each rule's own first minute and names
   every leg it waited for, a stop met and never carried out is recorded: 4.14). plan/affected.py marks, for 7.2.3, users-r1-A1
   (a target or stop with slippage: "running it again gives the corrected result"), users-r1-A2 ("may be": a price exit with no
   record of when its level was reached) and v13-fix6-not-stored-kind (how skipped entries are counted; no figure changes); for
   7.2.4, review2-E2-1 (sized by the loss at the stop with slippage: "every dollar figure changes").

Still open at 07:25 (items 1, 2, 3 and 6 are closed since, and each says so; 4, 5 and 7 are still open; 8 was added at 09:20):
1. **Browser tests failing on CI for commit e526ec0 (run 48787714061)**, both pinned to behaviour corrected on purpose:
   - e2e/zz_v11_states: its helper backend/tests/e2e_v11_states.py works out a result id with the formula from before the
     engine version (and data/code identity) became part of every id, and relies on a stored record being written over, which
     no longer happens.
   - e2e/zz_v121: it sets the Claude Code program path to a file that does not exist to imitate a missing program; the server
     now refuses any path that is not an executable file called claude (ai-bridge-4).
   (The earlier CI failure, run 48659254685 at 3789fa7, was corrected in commit 6411a65 and went green.) A browser-test engineer
   was to correct both specs after the last engine change.
   Closed: both specs were corrected in commit 06badb3 (the helper takes the result id from the toolkit; the test uses a real
   executable called claude in a temporary folder), no product file edited. The browser-test engineer's full run the build server's
   way, on a copy of the 07:48 tree with Chrome: 132 passed, 0 failed, 0 skipped (fixes/w6-e2e.md). The build server then passed on
   06badb3 (run 48820534100). Not run that time: the build server's own downloaded chromium. The final browser run after the last fix
   passes is in docs/V13_REPORT.md section 14.
2. **A regression in an older engine test**, found at 07:10: tests/test_v7_expansion.py (a percent out-of-the-money strike beyond
   the band) expects the skip reason `contract_not_stored` and gets `no_recent_trade`; five such failures (4 in test_v7_expansion,
   1 in test_v7_experiment). The build server was green at e526ec0, so a change of this night caused it. An engineer was assigned
   at 07:12 (fixes/w6-ENG-regress.md).
   Closed at 07:31 (fixes/w6-ENG-regress.md): 9 failures, 2 causes. (a) The five test_v7_* failures: wave 2's correction of a price's
   age (measured from the start of its bar) made every fixture print stale at the order's last minute, and contract selection said
   "all N candidates filtered" before checking the stored strike band. Now the band is checked first
   (`selection._beyond_band_when_all_filtered`), both refusal branches share one rule, three readiness-word expectations in
   test_v7_expansion.py were updated with comments, and test_v13_fix6_engine_refusal_kind.py pins 42 refusal texts; plan/affected.py
   marks it as v13-fix6-not-stored-kind (7.2.3: how skipped entries are counted, no trade or figure changes). (b) Four
   test_v4_research failures: wave 2 rounded every official close to the cent, which also moved closes that are not cent prices
   (the fractional prices before 2001). Now a close is snapped to the cent only when it lies within float noise of one
   (`market.cent_close`; the audit applies the same rule in its own code); test_v13_fix6_engine_cent_close.py. The engineer's
   harness: 37 plans identical before and after. Review 2 later found `cent_close` identical to the audit's copy on all 31,509
   stored official closes of SPY, QQQ, IWM and VIX.
3. **Labels in plan/affected.py** (closed at 07:31): the two 7.2.0 study entries were keyed `statistics-5` and `statistics-6` although
   the corrections they describe are the first audit's statistics-3 (multi-session outcomes) and statistics-4 (small counts). The
   keys now read `statistics-3` and `statistics-4`; the sentences shown to you were right throughout and are unchanged.
4. **What the stale table cannot say**: no entry for the corrections listed in 2.15 (data holes, data layer, API, bridge), for the 5
   of 19 sandbox study plans the data-hole correction changed (no decidable test), for futures, account and laboratory corrections
   (not plan-store records), or for a count of strikes across a gap ("may be affected" only). Corrections of data inside a closed
   period are not seen (the data mark covers a whole symbol). Cards (/card) carry no `stale`.
5. **compare_results' general note** still says "a p-value here treats them as independent samples" even when the p-value is withheld.
6. **Exit fields on the pages**: the trigger basis, late exits and slippage per share were being wired into the library, the
   insight and the backtest page when this was written (fixes/w6-FIELDS.md), with the recost rule for 7.2.3 records (a backtest
   whose every trade was checked on recorded prices can be recalculated at other costs).
   Closed at 07:28 (fixes/w6-backend.md, w6-frontend.md): trade rows carry `exit_words` and `exit_late`; the view carries the
   trigger basis, `late_price_exits` and the slippage per share; "what to be careful about" gains late price exits, slippage under a
   tick (in cents, with the break-even) and the trigger basis; the pages show the exit words, the trigger basis and the slippage per
   share under the costs. Recost rule: a backtest whose every trade has trigger_basis "recorded" can be recalculated at other costs
   (plan/compare.py `recostable`). Tests: test_v13_fix6_reporting.py, test_v12_library.py, test_v13_r2_break_even.py (updated),
   frontend/e2e/zz_w6_frontend.spec.ts (5 of 5). Not done: "cents a contract beside the percent" on the page; futures candles in
   points not seen (no bars in that sandbox).
8. **Since 07:42** (sections 4.14, 4.15): the second review and the held-out users' round; what was not corrected is in section 5.
   The table that marks older results still has no entry for E2-2 (the words of 7.2.3 records can name the wrong minute) or E2-5
   (withheld runs that can now confirm).
7. **Not applied by choice or by time**: a README paragraph on Check for Updates; removing "lab" from the assistant's offered list
   (rejected: a dispatch-level refusal is the real fix).

## 7. How to check any of this yourself

From the repository's backend folder (never point these at your real data folder; tests use their own temporary folders):

```
cd backend
.venv/bin/python -m pytest -p no:warnings -q tests/test_v13_fix_*.py        # first audit (fix_a..fix_e)
.venv/bin/python -m pytest -p no:warnings -q tests/test_v13_fix2_*.py tests/test_v13_rs_*.py tests/test_v13_r2_*.py \
    tests/test_v13_mac_app.py tests/test_v13_perf_*.py tests/test_v13_int_*.py   # second audit and integration
.venv/bin/python -m pytest -p no:warnings -q tests/test_v13_fix3_*.py tests/test_v13_fix4_*.py   # review, research harness, users round
.venv/bin/python -m pytest -p no:warnings -q tests/test_v13_fix5_*.py   # targets and stops on recorded prices, late exits
```

(The project's rule is to run these files rather than the whole suite, which held 4,209 passing tests at commit 45f7cd7 and 4,723
passing, 273 skipped at commit 06badb3; later counts in docs/V13_REPORT.md section 14.) The second review's and the held-out users'
corrections: `tests/test_v13_fix7_*.py tests/test_v13_fix8_*.py`; the final walk's and this last hour's: `tests/test_v13_fix9_*.py`.

To see what a stored result says about itself: open it in the library (the row says "out of date"; the page says why and offers
"Run it again"), or ask the assistant for `get_result`, which carries `stale`.

To run a stored plan again from the command line (it stores a new record; the old one stays):

```
cd backend
.venv/bin/python -c "import json,sys; print(json.dumps(json.load(open(sys.argv[1]))['plan']))" ../data/plan_results/<id>.json \
  | .venv/bin/python -m strata.plan run -
.venv/bin/python -m strata.plan show <new id>
```

Measured comparisons: docs/v13_evidence (see its README.md) holds futures_data_sources.md, lab/ (RESEARCH_REPORT.md,
LEADERBOARD.json), the recalculation tables (recalculation/), the ladder-hole scan of section 2.3
(corrections/w3fxengine_ladder_hole_scan/), the auditors' and reviewers' findings and reproductions (audit/), the engineers'
accounts (corrections/), the statistics calibrations (statistics/), the speed measurements (performance/, and performance/stage2/
for the change of 31281de), the simulated users' rounds (users/, users/round2/), the second review (audit/review2/) and the live
test of the assistant (bridge/).
