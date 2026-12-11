# Strata V13: report to the owner

Written 2026-12-11 from the night's records: the lead's log, the engineers' reports, docs/V13_AUDIT.md and docs/v13_evidence/.
The work ran from 03:34 PST. Every figure below names its source; "simulated" and "on recorded history" mean exactly that. Nothing
here is a forecast, and nothing in Strata can place an order.

Sections 1 to 14 follow the fourteen points of section 40 of your brief, in its order. Section 15 lists what went wrong during the night.

Where the evidence lives: docs/V13_AUDIT.md (every defect, its correction, its test, its effect on stored results) and
docs/v13_evidence/ (see its README.md: recalculation tables, audit findings, engineers' accounts, statistics calibrations, speed
measurements, the simulated users, the research record). A name like fixes/w5-ENG-exits.md is an engineer's account; those
accounts are kept in docs/v13_evidence/corrections/ (the ones written after 06:45 once docs/v13_evidence/archive.py is re-run).

## 1. What was built

Five pieces are new. Each is a simulation on recorded history and each states what it calculated.

- **Futures** (`backend/strata/futures/`, docs/FUTURES.md, docs/FUTURES_DESIGN.md): contracts NQ, ES, RTY, YM and their micros, trading
  sessions by the exchange's clock, a bar-by-bar backtest engine (stops, targets, size, ticks, commissions, daily loss limit) and
  price-path studies (which level is reached first, excursions, session ranges, time profiles). Every futures result is calculated
  twice, by a fast calculation and a separately written plain loop, and gets figures only when the two agree. Pages: /futures and a
  futures result page. Data: a small sample only (section 11).
- **Account-rule simulator** (`backend/strata/account/`, docs/ACCOUNT.md): would a backtest's trades have survived a set of account
  rules (balance, profit target, static / end-of-day / intraday trailing drawdown, daily loss limit)? One account, the historical pass
  rate over every start day, and Monte Carlo accounts. Page: /account. Assistant tools: account_simulate, account_pass_rate,
  account_monte_carlo.
- **Research laboratory** (`backend/strata/lab/`, docs/LAB.md): runs strategy ideas on SPY, QQQ and IWM shares under a fixed protocol
  (development 2016-2021, validation 2022-2024, a holdout 2025-01-02 to 2026-12-10 that can be spent once), records every
  configuration tried, corrects for the number of trials and classifies each finding. Nine research teams used it tonight
  (sections 7-9). Page: /discover. Assistant tool: `lab` (no holdout action: spending a holdout is yours, from the Discover page).
- **Results that are reused and never rewritten** (`backend/strata/plan/affected.py`, `plan/toolkit.py`): the same question on the same
  data and code is answered from the stored record (an options backtest: 10-12 s became 0.06-0.07 s; source fixes/w2-RS-results.md);
  a stored record is never replaced (a new run is stored beside it under a new id, because the engine version, the data's version and
  a fingerprint of the calculation code are part of the id); every stored result says, when read, whether a later correction can
  change its figures (`stale`: one plain sentence per correction, "out of date" in the library, "Run it again" on the page).
- **The assistant's tools grew from 15 to 19** (docs/MCP.md): futures plans go through run_study / run_backtest / run_backtests, plus the
  three account tools and `lab`. Every answer carries the page address of its result.
- **Pages and the Mac application**: one navigation frame; a home page that states what this data folder holds; "Change and run again"
  shows every number of the plan as a field; an "Ask about this" follow-up from a result page; per-group tables on grouped studies; a
  not-found page instead of the router's error screen. Strata.app: the engine and its workers refuse to calculate when the code on disk
  changed after they started (they would otherwise run half-edited code under an old version label), a failed update puts the copy
  back, a missing data disk is said in words, "Install the Research Tools" adds the MCP package. App version 13.0 (macos/build.sh).

Engine version: 7.1.0 at the start of the night, 7.2.3 now (backend/strata/config.py: its history comment lists every correction that
changes a result).

## 2. The defects found and corrected

Three passes found 144 defects; 134 are corrected, 9 are not, 1 was judged designed behaviour (docs/V13_AUDIT.md section 1). After
that document was written, the simulated users and the independent recalculation found more; those corrections are rows 4.13 of
docs/V13_AUDIT.md.

| area (docs/V13_AUDIT.md section 4) | found | not corrected |
|---|---|---|
| options engine and execution | 18 | 2 (dividends on shares; a strike asked for at a later signal can count as listed earlier) |
| studies and statistics | 35 | 1 (a deliberate p-value floor rule) |
| data and time | 15 | 2 (disclosure only; one off-market IWM print) |
| result store and library | 4 | 0 |
| assistant bridge and tools | 15 | 2 suspected only, plus 1 designed |
| API, database and security | 16 | 0 |
| Mac application | 7 | 0 |
| pages | 7 | 0 |
| futures (new code) | 12 | 1 (a note instead of a refusal) |
| research harness (new code) | 11, plus 1 found later | 1 (options findings cannot be classified) |
| account simulator (new code) | 4 | 0 |

The ones that matter most:

- **A stored result was replaced in place.** Running a stored plan again overwrote its record under the same id; a data change could do
  the same. You would have seen old figures change with no trace. Now records are create-only; a new run gets a new id.
- **`DELETE /api/runs/%2e%2e` removed the whole data folder**, and a header `X-Forwarded-For: testclient` switched off the local-only
  guard. Now run ids must be plain names and the guard ignores proxy headers.
- **Chance figures of overlapping trades and multi-session outcomes were far too confident.** A backtest's p-value treated trades sharing
  a session as independent (17-59% of no-edge histories called significant); a study whose outcome reads several sessions ahead used an
  independent-session range (46-53% of ranges missed on synthetic data). Now per-session sums and block ranges three times the window:
  misses 4-6% (docs/v13_evidence/statistics).
- **A gap in the stored strike ladder was filled with a far strike, and the audit agreed.** Example: SPY 2025-03-31 09:35, SPY at
  548.69, the stored strikes 547 and 550, the engine traded 550 as "at the money". 21 of your 28 stored plan backtests hold exactly that
  one trade. Now such a moment is skipped as "a nearer strike may exist that is not stored", and those 21 records say so when read.
- **Targets and stops were checked on prices after slippage.** A short put spread entered at 0.08 credit (recorded) counted as down 100%
  when the recorded spread was down 25%, so stops fired early and targets late. Now every price-based exit is checked on recorded
  prices; slippage is charged on fills only (engine 7.2.3; fixes/w5-ENG-exits.md).
- **A stop delayed by a leg with no recent trade was reported as on time.** One condor stop was reached at 13:43 and carried out at
  13:54 (the 575 put had not traded), at -500% against a -200% stop, labelled "at the planned time". Now the record says when the level
  was reached, when it was carried out, which leg it waited for, and counts such exits.
- **The account pass rate was above its own bounds.** 21.62% counted only the starts both readings agree on, which dropped 49 starts,
  nearly all of them failures. Over the 715 starts that ended within the data it is 20.28% (145 passed, 570 failed; 2 more starts were
  still running when the data ended and are named). Now the headline is that rate and lies inside its bounds by construction.
- **Every end-of-day or modeled backtest was withheld**, and settlement used float32 closes (687.01001), so a $0.01 settlement was paid
  as worthless. Both corrected.

## 3. What remains broken, unverified or deliberately not done

Nothing below is hidden by the application; each item names where it shows. The list is complete as far as the reports go.

Not corrected (docs/V13_AUDIT.md section 5):
- Dividends on shares held in a position are not paid; covered-call figures are understated by the amount the record states
  (`dividends_left_out`).
- A strike asked for at a later signal on the same session can make it "listed" for an earlier entry (review E3): it can decide traded
  versus skipped, never which contract or price.
- The ladder-gap rule refuses some strikes that were listed: on ladders mixing $0.50 and $1 rungs (IWM 2024-03-01 10:10, the 204 put at
  204.43) the moment is skipped. A better rule needs ladder knowledge across sessions (yours to decide, section 13).
- Very small resampled p-values on clustered data are not supported by the resampling (statistics-10, deliberate).
- Studies over years before and after 2016 mix the minute and the daily record for open/high/low (disclosed in the result).
- IWM's 2018-04-02 high is 158.78 from one off-market print.
- Two suspected assistant-bridge faults were not reproduced (an early-ended first turn; tool results larger than Claude Code's limit).
- Futures: one contract with two 50% targets leaves wholly at the first (a note, not a refusal).
- The laboratory cannot classify options findings from its record (M1), counts robustness rows as family members, cannot judge a
  pair strategy, and cannot prove that the last line of a registry written before tonight is unaltered.

Done in part:
- Late price exits: the record tells the truth, but the execution model is unchanged (an exit still waits until every leg has a trade
  at most five minutes old). A condition met and never carried out (the leg never traded again) records nothing. The audit recomputes a
  late exit's first minute only for sampled intraday targets and stops. Sizing by the stop and min_credit / max_debit filters still use
  fills after slippage (engine-configuration runs only; plans do not set them).
- Futures level breaks: the break bar is undecided, but finer bars are not used to settle it; no horizon-correct driftless baseline.
- The futures import warns about junk rows but still offers to store them.
- The table that marks older results (plan/affected.py) has no entry for data-hole, data-layer, API or bridge corrections, for the 5 of
  19 sandbox study plans the data-hole correction changed, or for a count of strikes across a gap ("may be affected" only).
- Older futures records that call an end-of-data close `flat_at` are shown as end of data on the page; their stored figures are unchanged.

Targets not met: a single options backtest and 100 strategy configurations (section 4).

Not built or not checked:
- No drawdown-from-record-high or recovery-time measure for studies (the assistant refuses and names the nearest measure).
- A comparison of studies has no page of its own (a comparison of backtests has: /compare?ids=...; an account answer links to the
  Account page filled in with its question; neither is stored as a result).
- The independent recalculation did not check the 10-delta strike choice (no delta is stored), cluster-robust intervals, bootstrap
  intervals of futures nets and pass rates, or compare_results' paired p-values (docs/v13_evidence/users/verification/VERIFICATION.md, "Not verified").
- The options research teams ran on engine 7.1.0, before tonight's corrections; their figures are provisional and were not re-run.
- Pages are tested only by browser tests and by engineers driving sandbox builds; there is no frontend unit test runner.
- Nothing was tested against real Claude Code turns except where section 14 says so.

LEAD TO FILL: the final state of the regression in tests/test_v7_expansion.py (5 older engine tests, section 15) after ENG-regress, and anything W6-backend / W6-frontend / review 2 left open.

## 4. Speed before and after

Two targets are met by a wide margin (identical requests, studies after the first); the options backtest targets are not met. Before
= the profile at 04:20 (docs/v13_evidence/performance/table.md, PROFILE.md, median of 7 unless noted); after = the engineers' measurements
on the same workload (fixes/w2-PERF-engine.md, fixes/w2-RS-results.md, fixes/w4-INT-B.md).

| operation | your target | before | after | met? |
|---|---|---|---|---|
| opening Strata (engine start to first page, warm) | < 3 s | 867 ms (worst 6.00 s); 2.78 s on the first start after an update | not re-measured | met on the median, not on the worst |
| opening saved research | < 300 ms | 124 ms inside the running page; 394 ms loading the result page directly | not re-measured | met in the page, not on a direct load |
| switching between trades | < 200 ms | 129 ms first trade, 33 ms next, 9 ms back | not re-measured | met |
| simple study, first call in a fresh process | < 1 s | 1.25-1.68 s | not re-measured | not met |
| simple study, data already read | < 1 s | 63-68 ms | - | met |
| complex (intraday) study | < 3 s | 1.29-1.78 s first call; 180-251 ms after | - | met |
| single 0DTE options backtest, 713 sessions | 3-5 s | 14.1 s (n=3) | 10.6 s (n=3), output identical on 22 plans | **not met** |
| 20 related configurations, 2 workers | (100 in 30-60 s) | 119.8 s (n=1) | 91.1 s (n=1); 100 would take about 7.6 min (scaled, not run) | **not met** |
| identical options backtest again | near instant | 10.35-12.17 s (n=2) | 0.062-0.070 s (n=2) | met |
| identical study again | near instant | 0.107-0.117 s (n=3) | 0.0185-0.0188 s (n=3) | met |
| opening a conversation (stand-in program) | immediate | 2 ms | - | met |
| cancellation acknowledged | < 500 ms | 0 ms returns; 193 ms until read as stopped | - | met |

Why the backtest is still slow: a time-exit position is still marked at every minute of every session (for excursions, stale counts and
intraday equity); the real gain needs that marking vectorised with every side effect reproduced, which the engineer did not judge safe
to land in one night. Caching prepared option chains per worker was measured and rejected: a SPY same-day chain is 4.6 MB per session,
3.3 GB for one symbol's 728 sessions (fixes/w2-PERF-engine.md). A second attempt on a private copy (stages A and B: event-driven
minutes, shared chains) measured 32 of 32 plans identical and about 0.70 of the time (e.g. 10.5 s to 7.7 s), on the engine before the
7.2.3 exit correction.

LEAD TO FILL: whether the second speed attempt (PERF-2/PERF-3) landed, and the final measurement of the single backtest and the batch (perf/measure.py after numbers).

## 5. What the simulated users found and what was done

Ten simulated users (beginner, investor, statistician, options day trader, futures trader, prop trader, quant, Mac novice, impatient
user, adversary) asked three turns each on a sandbox copy of your data: 350 issues (7 blockers, 109 serious, 151 annoying, 83 cosmetic;
docs/v13_evidence/users/ALL_ISSUES.md). The triage's verdict: the assistant was honest throughout and its figures matched the pages; most faults were on
the pages and in the engine (docs/v13_evidence/users/TRIAGE.md).

The 7 blockers, and what became of each:
1. Targets and stops fired on prices after slippage: corrected (engine 7.2.3).
2. A stop delayed by a stale wing labelled "at the planned time": the reporting is corrected; the execution model is yours (section 13).
3. The put-credit-spread backtest page /results/b164f14ef208 crashed; unknown addresses showed the router's error: corrected.
4. The account page contradicted itself on starts passed: corrected (one computation feeds headline, strip and table).
5. No drawdown/recovery study for the investor: refused plainly, nearest measure named; not built.
6. The futures page promised whole-day studies the tools cannot run: corrected (the page now says daily bars are refused).
7. A study on your own imported futures file silently used the sample: corrected (a plan naming a provider reads only it, or is refused).

Also corrected from the serious list: spread prices added instead of netted ("Price in/out"); the exit reason missing from trade rows;
the futures cost table counting slippage twice; a six-year end-of-day backtest withheld because 3 of 71 trades lacked a flag (now
confirmed: 71 trades, $7,335.41); a no-trade run shown as withheld; lab counts that contradicted each other and pair rows showing one
leg; sibling results with identical titles (now a subtitle); "Change and run again" limited to symbol and dates; the out-of-date note
repeated in engine words. Not changed: the default slippage of 3% (less than a cent a share on cheap options: now stated in cents on the
result; the default is yours, section 13). Not done: storing comparison and account answers as results of their own (they are linked, not stored).

LEAD TO FILL: the held-out second round (r2, fresh personas on the final build): issues found, blockers, what was done.

## 6. What the independent recalculation found

Two recalculations from the raw Parquet files with code that does not import Strata agree with Strata, apart from two real
discrepancies, both now resolved.

- Before the corrections (second audit): 26 study plans and 9 options backtests, about 7,800 trades, agreed on every session list,
  count, statistic, trade, fill and net to the cent, except one 3-cent gap from float32 closes at settlement (corrected)
  (docs/v13_evidence/recalculation/).
- After the first round of users (docs/v13_evidence/users/verification/VERIFICATION.md, docs/v13_evidence/users/): 32 assistant answers, 27 with figures, recomputed:
  price studies (9 results) exact; futures studies (3) exact; futures backtests exact on 65 and 315 trades; 8 options backtests, 18
  trades each rebuilt from raw option bars (fills, settlement, P&L, trigger minutes) equal; account replays of 22 backtests equal; a lab
  figure (1,507 trades, -1.4378 bp) equal. Faithful 24 of 27, responsive 22 of 27.
- Real discrepancy 1: the ladder-gap trade (SPY 2025-03-31, the 550 put bought with SPY at 548.69). Gone on tonight's code: that run
  becomes 716 trades and -$7,450.25 instead of -$7,689.20.
- Real discrepancy 2: the 5-contract pass rate 21.62% lay above Strata's own bounds (20.28%-20.42%); the replay gives 145 passed, 570
  failed, 2 running = 20.28%. Corrected: the headline now reads 20.28% (fixes/w5-account.md, test_v13_fix4_account_denominator.py).
- Smaller: the assistant mislabelled one cost case (corrected itself), described a page it cannot see, and did not give day counts asked
  for (29 of 64); a futures target fill carried no slippage because the plan set none (disclosed).

## 7. The most interesting market findings

All on recorded history, development 2016-2021 unless stated; none is an edge (docs/v13_evidence/lab/RESEARCH_REPORT.md).

- QQQ "noise band" continuation (a break of a band scaled by the last 20 sessions' average open-to-close move, held to the close):
  +4.23 bp a trade on 1,050 development trades; on validation 2022-2024 +5.66 bp (CI 0.91 to 10.49), positive in all three years. It does
  not transfer (SPY +1.86 bp, IWM -0.07 bp) and depends on its best ~20 trades.
- SPY/QQQ relative-volume pair (long the stronger, short the weaker at 10:00): +4.64 bp of gross notional on 194 development pair trades;
  validation +2.20 bp (p 0.074), and +0.97 bp (p 0.18) once hedged for QQQ's higher beta.
- Minute-level lead-lag between SPY and IWM is real and tiny: next-minute correlation 0.033, about 0.19 bp, a tenth of IWM's cost.
- Rest-of-day direction is barely predictable by any model tried (out-of-fold AUC 0.509-0.523); the next hour is not (0.485-0.489).
- "After a weak day" long effects were crash rebounds: SPY after a -50 bp day made +11.3 bp on development, 76% of it from 2020, and
  -7.1 bp on validation.
- A round trip of an at-the-money 0DTE option costs 6.8-6.9% of its price (provisional, engine 7.1.0).

## 8. The ideas that failed

148 of 190 findings are Rejected and 40 Inconclusive. By team (RESEARCH_REPORT.md section 6):

- Opening-range, previous-day, compression, volume and late breakouts (A1, 14 families): no continuation even before costs; held to
  the close, 10 of 12 symbol x range cells negative before costs.
- Time of day (A2): the half-hour map's best of 139 cells has an adjusted p of 0.89; only the noise band is left.
- Daily reversion (B1): gap fades, after-weak-day longs, close location, streaks, VIX spikes: crash rebounds (above).
- Intraday reversion (B2): the VWAP-band fade (+3.39 bp, p 0.062) was carried by February-April 2020.
- Regimes (C, 72 families: 6 intraday effects x 12 pre-session regimes): nothing survived correction.
- Intermarket (D): no relative-move fade was positive after costs.
- Bought 0DTE/1DTE options by clock, moneyness, exits, morning direction (E1, provisional): every cell lost after costs.
- Option structures (E2, provisional): short-premium profits held to expiration rest on the engine's settlement model; the SPY 0DTE iron
  fly at 14:00 made +616 bp of capital at risk on validation only under that model and loses if closed at 15:59.
- Machine learning (F-ml, 9 families): candidate models were killed on development (2020 concentration; the same procedure loses at
  14:45 and 15:15).
- Ten findings the first officer had raised by judgment were lowered to Rejected under the corrected rules (development
  indistinguishable from zero or from drift).

## 9. What survived, and exactly how far

Nothing is validated. Final classes over 190 findings: 2 Exploratory, 40 Inconclusive, 148 Rejected; 168 hypothesis families, 18,944
distinct configurations (20,230 registry rows), 24 distinct candidates, 0 holdouts spent (RESEARCH_REPORT.md sections 1-2; lead's log
06:10).

- **Exploratory (2 findings, one strategy):** the SPY/QQQ relative-volume pair, as a candidate and as its family. The rules applied by
  hand give "Promising but unvalidated"; the officer lowered it because hedged for beta its validation is indistinguishable from zero,
  the volume filter mostly picks QQQ-led days (192 of 194 trades), it is negative at 4x costs on validation, its deflated Sharpe is
  about 0, and its validation repeats a skeptic's earlier look rather than a blind test.
- **The strongest validation result is still Inconclusive:** the QQQ noise band, +5.66 bp, p 0.011, 3 of 3 years. Its own family-adjusted
  development p is 0.2355 (the 0.0495 the team cited belonged to a neighbouring cell), and its validation figure was computed by a skeptic
  before it was recorded. Nothing in the stored history can lift it honestly; only new data can (a pre-registered paper test of exactly
  this rule from 2026-12-11; about 940 trades, roughly five years, to tell 4 bp from zero at 80% power).
- **The holdout is unspent** and nothing qualifies for it: the application would refuse the pair's holdout because its validation is not
  significant after correction.
- Six validations were first aborted by a harness defect (every custom signal that traded before 2022 was refused as "reads the
  future"). The defect is corrected. Four evaluations were then run once and recorded (the QQQ noise band, both legs of the SPY/QQQ
  pair, QQQ after a low close); four candidates were not run because they were already dead on development (the VWAP-band touch, the
  custom regime rule and two machine-learning models): running them would have added a trial and could not have lifted their class.

## 10. The futures engine

It works on the sample and is checked three ways; it has never seen more than one quarter of one contract.

- What it does: futures studies (`first_passage`, `excursion`, `time_to_move`, `sessions`, `level_break`, `time_profile`) and backtests
  (entries at a clock time or with sides drawn at random as a baseline, and the other entry rules of docs/FUTURES.md; stops, targets, flat time, time limit, daily loss limit, ticks of slippage,
  commissions), on 1- or 5-minute bars, trade dates 18:00-17:00 New York, sessions by their own zone with daylight saving per zone.
- How it is checked: every result is calculated twice (fast, and a plain loop written separately) and withheld if they differ; the
  adversarial review's third independent calculation matched 788 real trades exactly and found no look-ahead; the independent
  recalculation after the users' round matched an MNQ opening-range backtest on 65 of 65 trades and a London random-direction backtest on
  315 of 315 (one $5 difference on the last trade is Strata's documented tick on a time exit). The review's 12 findings: 11 corrected, 1
  left as a note.
- What it does not do: no daily-bar studies or backtests (refused); bar-based fills only (no order book, queue, partial fills or market
  impact; a bar holding both stop and target counts as the stop unless finer bars settle it); no indicators (VWAP, moving averages), no
  combined conditions, no margin, no options on futures; no rolling across contracts (one dated contract from the day it became front
  month).

## 11. Futures data

What is stored is a sample of delayed bars collected once, on 2026-12-11, from a public source (CNBC's chart service). Strata never
fetches it: the source's terms forbid automated collection, and the provider in Strata refuses every fetch.

- Intraday: NQZ2026, ESZ2026, RTYZ2026, YMZ2026 and MYMZ2026 at 1, 5, 10, 30 and 60 minutes. A plan uses a contract from the day it
  became the front month (2026-09-10), so every intraday answer rests on **67 trade dates, 2026-09-10 to 2026-12-11**: one contract, one
  quarter, one market regime. The delay is unknown and the bars may have been revised.
- Daily continuous series (NQ.c from 2005-12-14 and the others), which futures plans refuse; BTC spot from Coinbase (5-minute, from
  2026-09-02).
- Micros: MNQ is priced from NQ bars, MES from ES, M2K from RTY, with the micro's multiplier, and the reading says so. MYM has bars of its
  own.
- Every futures result under 250 trade dates carries a "Short history" note.
- Your data folder: the sample is not imported into your market store automatically. The files go to `data/imports/futures_sample/` and
  the Futures page offers "Load the sample" with its caveat; you decide.

LEAD TO FILL: whether the sample files were copied into data/imports/futures_sample/ at install, and whether the sample was loaded.

What deep history would need: your own purchase (for example Databento's CME feed GLBX.MDP3; a new-user credit of $125 is advertised and
was not checked) and an import. The import path: the Futures page, "How do I add bars of my own?" (a preview with a quality check,
nothing stored until you confirm), or `strata futures import` (backend/strata/futures/importers.py `import_file`). An imported continuous
file is stored under its own id (e.g. `ES.c.import`), never over a provider's series. Free sources were tried and not circumvented:
Yahoo answered 429, Stooq showed a bot check, CME was blocked, and no free source had micro contracts.

## 12. What you can do right now

LEAD TO FILL: confirm the installed Strata.app runs engine 7.2.3 (/api/health on port 8765) before relying on anything below.

- Open **Library**: rows marked "out of date" say why on their page; "Run it again" stores a new result beside the old one. Start with
  the 21 backtests holding the SPY 2025-03-31 ladder-gap trade (docs/V13_AUDIT.md section 2.3 lists their ids).
- Open **Discover** (/discover): the research record, 190 findings in class order with their reasons, development and validation
  figures, and holdout status. Open "SPY/QQQ relative-volume pair" and "QQQ noise band" first.
- Open **Futures** (/futures): read what the sample can and cannot support, "Load the sample", then ask, for example: "On NQ, how often
  did price go up 40 points before down 20 after 06:30 Pacific?" or "Which session moves NQ the most?". Expect "Short history" on every
  answer.
- Open **Account rules** (/account): pick a stored backtest and a set of rules; the pass rate over every start day, with its bounds.
  Ask: "What is the pass rate of result <id> under a $2,000 trailing drawdown and a $1,000 daily limit at 5 contracts?"
- Ask the assistant for a backtest with a target and a stop: its result now says "Targets and stops are checked on recorded prices;
  slippage is charged on the fills", and counts late exits under "What to be careful about".
- On any result page: "Change and run again" (every number of the plan is a field) and "Ask about this".

## 13. What needs your decision or authorization

1. **How a stop waits for a leg with no recent trade.** Today it waits until every leg has a trade at most five minutes old (in one
   condor result: 10 of 622 trades late, median 2.5 min, longest 82 min, $378 beyond the stop levels at recorded prices). Option a:
   value the stale leg at its last price (exits at the condition minute; uses a price nobody traded at that minute; needs an age cap and a
   penalty). Option b: close the legs that traded and leave the wing to settle (removes the risk at the minute; the wing's last value is
   lost when it expires worthless, often $1-$4 a unit). Both change only late exits.
2. **Default option slippage.** 3% is under a cent a share on cheap options. Proposed: the larger of 3% and $0.01 a share. Each result now
   shows its slippage per share in cents.
3. **The ladder-gap rule's false refusals** on ladders mixing $0.50, $1 and $2.50 rungs (IWM 2024-03-01). A rule using ladder knowledge
   across sessions and sides would fix it; a local rule would accept it but again accept SPY "fixed 688 -> 690".
4. **Old test rows in your data/app.db**: table llm_usage holds 143 rows each for gemini-x, gpt-x, m and x/y, dated 2026-11-25 to
   2026-12-04, written by an earlier version's tests (checked read-only). Delete them or keep them; they were left untouched.
5. **Buying deep futures history** (section 11): a paid purchase; nothing was bought.
6. **Spending a holdout**: none qualifies tonight; when one does, it is one click on the Discover page, once.
7. **Review E3** (a strike asked for at a later signal counted as listed earlier): a data-layer change.
8. **Dividends on shares in backtests**: not paid, stated; paying them needs a cash flow through positions, the account, the audit and
   the replay.
9. **Studies spanning 2016** (data-time-7): answering open/high/low on minute sessions only would restructure every pre-2016 gap or range
   study; today the result discloses the mix.

## 14. Commits and the build server

- Pushed to main (HEAD e526ec0): 6411a65 (a conversation read racing a finishing turn: the CI failure you knew of, now green on GitHub),
  45f7cd7 (first round of corrections, engine 7.2.0), 5fdd6e6 (account simulator), 215ff2a (research laboratory), e526ec0 (futures).
- The build server on e526ec0 (run 48787714061): backend tests, benchmarks, look-ahead and frontend build passed; browser tests failed,
  2 of 61 (zz_v11_states: its helper used the result-id formula from before ids carried the engine version, and relied on a record being
  overwritten; zz_v121: it set the Claude Code path to a missing file, which the server now refuses).
- When this was written about 214 paths were changed or new and not yet committed (`git status --short | wc -l`), plus the
  docs/v13_evidence folder.

LEAD TO FILL: the commits made after e526ec0 (hashes and one line each), and the build server's result on the last pushed commit.
LEAD TO FILL: final backend suite count (passed / skipped), type check, production build, browser tests (passed / failed), macOS lifecycle test, look-ahead tests.
LEAD TO FILL: the second review (review 2): findings and what was done.
LEAD TO FILL: the installation: Strata.app rebuilt and installed, engine version reported, data and research still present, Claude Code connectivity, the live-bridge test (real turns), lab record copied to data/lab.

## 15. Incidents

- **frontend/dist was rebuilt in the repository at 05:26-05:30**, against the rule, by an engineer exercising the Mac application's
  interface build. Your running Strata.app (engine 7.1.0) served that mid-night build until the install. The rule was then written into
  every engineer's instructions.
- **Your running Strata.app ran on the working tree** while engineers edited it (the defect macos-app-1). Had you used it during the
  night it could have run half-edited code under the old version label. The refusal on changed code is the correction.
- **Old test rows in data/app.db** (section 13, item 4) were found while checking that nothing tonight wrote to your data: they predate
  tonight and were left untouched.
- **The message of commit 45f7cd7 says "76 defects corrected"**; the true count is 75 corrected and 1 (ai-bridge-10) judged designed
  behaviour.
- **A regression in an older engine test was found late.** tests/test_v7_expansion.py expects a skip reason "contract_not_stored" and
  gets "no_recent_trade" (5 such failures). Engineers called it pre-existing; the build server was green at e526ec0, so it is not. An
  engineer was assigned at 07:12.
- **The audit was cut short at 04:17** to save the model allowance: 7 of 13 first-audit areas completed with verifiers; five areas were
  continued without verifiers in the second audit; the "legacy reachability" area was not continued.
- **The research protocol was breached in three ways** (RESEARCH_REPORT.md section 10): skeptics computed three validation figures before
  they were recorded (so those validations are confirmations, not blind tests); E2's iron flies were validated twice and registered after
  their validation was seen (counted once in the correction); several teams' scripts imported the live code instead of the frozen copy
  (the laboratory's code hash was identical, so their figures stand).
- **The options research ran on the engine before the night's corrections** (7.1.0); its figures are provisional.
- **The first users' round and the first build workflows were stopped at 03:57** for budget reasons and relaunched (the build tracks at
  03:59, the users' round at 05:50 on the integrated build).
- **A fix workflow was stopped right after its browser-test engineer started** (06:45), before any edit, so that the browser tests would
  run on a tree whose engine was not mid-edit.
