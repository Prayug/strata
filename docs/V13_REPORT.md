# Strata V13: report to the owner

Written 2026-12-11 from the night's records: the lead's log, the engineers' reports, docs/V13_AUDIT.md and docs/v13_evidence/.
The work ran from 03:34 PST. First written at about 07:25; brought up to date at about 09:20 with what happened after: engine 7.2.4,
the second adversarial review, eleven held-out simulated users, the last fix passes, the speed change of commit 31281de and a live
test of the assistant. Completed at about 10:00 with the final checks, the installation and the last speed measurements (sections 4, 12 and 14). Every figure below names its source; "simulated" and "on recorded history" mean exactly that. Nothing
here is a forecast, and nothing in Strata can place an order.

Sections 1 to 14 follow the fourteen points of section 40 of your brief, in its order. Section 15 lists what went wrong during the night.

Where the evidence lives: docs/V13_AUDIT.md (every defect, its correction, its test, its effect on stored results) and
docs/v13_evidence/ (see its README.md: recalculation tables, audit findings, engineers' accounts, statistics calibrations, speed
measurements, the simulated users, the research record). A name like fixes/w5-ENG-exits.md is an engineer's account; those
accounts are kept in docs/v13_evidence/corrections/ (copied again at about 09:00, with every account written up to then).

## 1. What was built

Five pieces are new. Each is a simulation on recorded history and each states what it calculated.

- **Futures** (`backend/strata/futures/`, docs/FUTURES.md, docs/FUTURES_DESIGN.md): contracts NQ, ES, RTY, YM and their micros, trading
  sessions by the exchange's clock, a bar-by-bar backtest engine (stops, targets, size, ticks, commissions, daily loss limit) and
  price-path studies (which level is reached first, excursions, session ranges, time profiles). Every futures result is calculated
  twice, by a fast calculation and a separately written plain loop, and gets figures only when the two agree. Pages: /futures and a
  futures result page. Data: a small sample only (section 11).
- **Account-rule simulator** (`backend/strata/account/`, docs/ACCOUNT.md): would a backtest's trades have survived a set of account
  rules (balance, profit target, static / end-of-day / intraday trailing drawdown, daily loss limit)? One account, the historical pass
  rate over every start day, and Monte Carlo accounts; with no profit target the answer is survival ("survived to the end of the
  data: X of N"), never a pass rate. Page: /account. Assistant tools: account_simulate, account_pass_rate,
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
- **Pages and the Mac application**: one navigation frame (8 items); a home page that states what this data folder holds; "Change and run again"
  shows every number of the plan as a field; an "Ask about this" follow-up from a result page; per-group tables on grouped studies; a
  not-found page instead of the router's error screen. Strata.app: the engine and its workers refuse to calculate when the code on disk
  changed after they started (they would otherwise run half-edited code under an old version label), a failed update puts the copy
  back, a missing data disk is said in words, "Install the Research Tools" adds the MCP package. App version 13.0 (macos/build.sh).

Engine version: 7.1.0 at the start of the night, **7.2.4** now (backend/strata/config.py: its history comment lists every correction that
changes a result, 7.2.0 to 7.2.4). 7.2.3 checks targets and stops on recorded prices instead of prices after slippage, and reports a
price exit that waited for a leg with no fresh trade as late; 7.2.4 (the second review) sizes a position by the loss at the stop with
the slippage counted, keeps the first minute each rule was met, and records a stop that was met but never carried out. Stored results
these change are marked when read (backend/strata/plan/affected.py): for 7.2.3, a backtest with a target or stop and slippage
("running it again gives the corrected result"), a price exit with no record of when its level was reached ("may be affected"), and
how some skipped entries are counted (no figure changes); for 7.2.4, a backtest sized by the loss at the stop with slippage ("every
dollar figure changes").

## 2. The defects found and corrected

Six sources found 230 defects: 210 are corrected (some only in part; docs/V13_AUDIT.md section 5 names them), 19 are not, and 1 was judged designed behaviour
(docs/V13_AUDIT.md sections 1 and 4.12). The first three passes found 144 (134 corrected, 9 not, 1 designed; table below by area); then
the first simulated users and the recalculation of their answers 22 (20 corrected, 2 not; section 4.13), the second adversarial review
21 (18 corrected, 3 not; section 4.14), and eleven held-out simulated users 43 items (38 corrected, 5 not; section 4.15).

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

| later source (docs/V13_AUDIT.md) | found | not corrected |
|---|---|---|
| first simulated users and the recalculation (4.13) | 22 | 2 (the default slippage; no drawdown-from-record-high study) |
| second adversarial review (4.14) | 21 (4 high) | 3 (E2-7 a range slightly too narrow; E2-8 the ladder rule, yours; E2-9 wrong words "never downloaded") |
| held-out users (4.15) | 43 (3 blockers) | 5 (titles, a folder path on the futures page, two sentences of the backtest page, futures details, and the analysis features of D12, your backlog) |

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
- **Sizing by the loss at the stop grew with slippage** (review 2, E2-1). For a credit position, more slippage bought more units: a $600
  budget bought 75, 100 and 300 units at 0, 1 and 3 cents of slippage; now 75, 50 and 30. Engine 7.2.4; such stored backtests are marked.
- **A result could be filed under data or code that did not calculate it** (R2-1, R2-2). A data write during a run filed the record
  under the new data's identity; the code fingerprint was worked out lazily and pool workers never checked it. Now the run is repeated
  until the data is the same before and after (or the record is marked and never reused), and workers refuse a job on changed code.
- **Saving a rule set could wipe every saved rule set** when the file could not be read (S2-1). Now saving and deleting refuse and name
  the file.
- **Values in basis points or dollars were printed with "%"** (held-out users, blocker A1): "+14.79%" for an average of $14.79 per
  $10,000. Now each measure carries its unit and a stored record is restated when read ("+14.79 $ per $10,000", "-0.40 bp").
- **A $50,000 futures account went to -$1,147 with no warning** (blocker A2). The result now says when it was wiped out ("wiped out on
  10 Dec 2026"), marks the trades after it, and says that the $50,000 was the default and that margin is not modelled.

## 3. What remains broken, unverified or deliberately not done

Nothing below is hidden by the application; each item names where it shows. The list is complete as far as the reports go.

Not corrected (docs/V13_AUDIT.md section 5):
- Dividends on shares held in a position are not paid; covered-call figures are understated by the amount the record states
  (`dividends_left_out`).
- A strike asked for at a later signal on the same session can make it "listed" for an earlier entry (review E3): it can decide traded
  versus skipped, never which contract or price.
- The ladder-gap rule refuses some strikes that were listed: on ladders mixing $0.50 and $1 rungs (IWM 2024-03-01 10:10, the 204 put at
  204.43) the moment is skipped; the second review measured such false refusals on real 0DTE ladders, and a ladder sparse everywhere
  is not seen as a hole (E2-8). Left unchanged on purpose (yours to decide, section 13).
- The block range of a short multi-session outcome is slightly too narrow (E2-7): for a 5-session outcome the 95% range misses about
  7 times in 100 instead of 5. Measured, unchanged (longer blocks did not reach 5%), and said here.
- "Never downloaded" can be said of a strike that is stored and trades later that session (E2-9): words and counts only, never a trade.
- Very small resampled p-values on clustered data are not supported by the resampling (statistics-10, deliberate).
- Studies over years before and after 2016 mix the minute and the daily record for open/high/low (disclosed in the result).
- IWM's 2018-04-02 high is 158.78 from one off-market print.
- Two suspected assistant-bridge faults were not reproduced (an early-ended first turn; tool results larger than Claude Code's limit).
- Futures: one contract with two 50% targets leaves wholly at the first (a note, not a refusal).
- The laboratory cannot classify options findings from its record (M1), counts robustness rows as family members, cannot judge a
  pair strategy, and cannot prove that the last line of a registry written before tonight is unaltered.

Done in part:
- Late price exits: the record tells the truth, but the execution model is unchanged (an exit still waits until every leg has a trade
  at most five minutes old). Since 7.2.4 a condition met and never carried out is recorded; that was checked on synthetic records, not
  end to end on a real 7.2.4 record (fixes/w7a-words.md). The audit recomputes a late exit's first minute only for sampled intraday
  targets and stops. The min_credit / max_debit filters still use fills after slippage (engine-configuration runs only; plans do not
  set them). The trade filter's exit-kind counts still put old stops under "On time" (only the words were corrected).
- The table that marks older results has no entry for E2-2 (the words of a 7.2.3 record can name the wrong minute for a late exit)
  or E2-5 (withheld runs that can now be confirmed).
- Result identity (R2-2): the in-process runner (tests, and the account, laboratory and held-out toolkits inside API workers) has no
  per-job code check, and a file saved during a job and imported later in that same job is not caught.
- Futures level breaks: the break bar is undecided, but finer bars are not used to settle it; no horizon-correct driftless baseline.
- The futures import warns about junk rows but still offers to store them; the command line `strata futures import` still merges into a
  stored dataset without asking (the page now asks).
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
- Real Claude Code was tested on four turns only (section 6).

From the held-out users' round (docs/V13_AUDIT.md section 4.15; reasons in its section 5):
- Not corrected: titles that do not say what was computed (A18); a raw folder path and technical words on the futures page (D4); two
  sentences of the backtest page (D6) and futures details (D9).
- Corrected only in part: chart_data and get_rows give a scaled measure no unit at all (no "%", but no "bp" either), and older stored
  texts still print a year as "2,020"; get_trades does not mark futures trades after a wipe-out; the account simulator counts traded
  days, not exchange trading days; no exchange early-close calendar for futures; a re-run's title is built on the page and unchanged;
  the session panel does not show every later day a measure reads; the running-job row lists /api/jobs only, not the assistant's
  batches or /api/plan/run (they run in another process; it needs a design); a PUT to an existing rule set name replaces it without
  asking; the trade table prints entry prices as stored ("credit $0.231" beside "credit $0.3959").
- Not tonight, on purpose (your backlog, users/round2/LEAD.md): capping a spread's exit at its width and rounding fills to the tick (a
  change of the fill model; tonight such exits are flagged and counted, section 13); a futures study that starts after the breakout
  bar; a CSV download of session and trade lists; regression and joint tests, a walk-forward page, an entry filter on credit, more than
  four measures; the overnight futures session.
- The page integrator (fixes/w8-frontend.md, done 09:06) applied every page patch of the two passes and read the blocker pages in
  Chrome on a copy of the users' sandbox: the "%" on non-percent values, the silent wipe-out, the hidden figures, the comparison's
  hidden session, the twelve-way chart, the spread exits and the one-line out-of-date notice are gone from the pages it read, with no
  console errors. Not checked by it: the Account page through its form (only the server's answer), the twelve-way chart after a toggle
  in a screenshot, the year-chart labels in a browser. It edited no browser test; it lists the specs whose expected texts change.
- The final browser run (fixes/w8-e2e.md, 09:12-09:17): the whole suite on a copy of the final tree, 140 passed, 0 failed, 0 skipped.
  Two older tests were brought up to date, each with a comment naming the correction it follows (the daily-record line of a session
  without minute bars; a spread's exit shown as a credit or a debit), and four were added for the held-out users' blockers (a
  measure in basis points never printed with "%"; the one-line out-of-date notice at both of its levels; a futures account that was
  wiped out). That run found no fault in the product. The build server then ran the same suite on its own browser and passed
  (section 14).

The regression of five older engine tests (section 15) is corrected (docs/V13_AUDIT.md section 6, item 2).

## 4. Speed before and after

Identical requests and studies after the first meet their targets by a wide margin; the two options backtest targets are still not
met, after two speed changes. A single backtest now takes about 6 to 8 s against 3 to 5 s, and 100 configurations about 7.5 minutes
against 30 to 60 s. Before = the profile at 04:20 (docs/v13_evidence/performance/table.md, PROFILE.md, median of 7 unless noted); after
= the engineers' measurements on the same workload (fixes/w2-PERF-engine.md, fixes/w2-RS-results.md, fixes/w4-INT-B.md), then the change
of commit 31281de (docs/v13_evidence/performance/stage2/STAGE_B.md and timing_batch100.log). Timings were taken on a machine other
engineers were loading; the load is given where the source gives it.

| operation | your target | before | after | met? |
|---|---|---|---|---|
| opening Strata (engine start to first page, warm) | < 3 s | 867 ms (worst 6.00 s); 2.78 s on the first start after an update | 1.28 s (worst 1.55 s, n=5); 2.26 s (worst 2.38 s) on the first start after an update; the page then needs about 0.8 s more to show its content (below) | met; the warm median is 0.4 s slower than before (below) |
| opening saved research | < 300 ms | 124 ms inside the running page; 394 ms loading the result page directly | 133 ms inside the running page (worst 192 ms, n=5); 839-849 ms loading the result page directly | met in the page; a direct load is not, and is slower than before (below) |
| switching between trades | < 200 ms | 129 ms first trade, 33 ms next, 9 ms back | 124 ms first trade, 35 ms next, 17 ms back (n=5 and 10) | met |
| simple study, first call in a fresh process | < 1 s | 1.25-1.68 s | 0.96 s in the engine's own process (worst 0.98 s), 1.19 s through a worker (worst 1.21 s); n=5 | met in the engine's own process only |
| simple study, data already read | < 1 s | 63-68 ms | - | met |
| complex (intraday) study | < 3 s | 1.29-1.78 s first call; 180-251 ms after | - | met |
| single 0DTE options backtest, 713 sessions | 3-5 s | 14.1 s (n=3) | 10.6 s (n=3), output identical on 22 plans; after 31281de: 7.4-8.3 s the first in a fresh process, 5.7-6.1 s in a warm process (load 4-8), against 10.1-12.1 s and 8.5-10.3 s just before it | **not met** |
| 20 related configurations, 2 workers | (100 in 30-60 s) | 119.8 s (n=1) | 91.1 s (n=1); after 31281de: 83.3 s against 98.6 s just before it (n=3, load 9-17) | **not met** |
| 100 related configurations, 2 workers | 30-60 s | not measured at 04:20 | 479.5 s just before 31281de, 453.3 s after (n=1, load 8-15; all 100 confirmed both times) | **not met** |
| identical options backtest again | near instant | 10.35-12.17 s (n=2) | 0.062-0.070 s (n=2) | met |
| identical study again | near instant | 0.107-0.117 s (n=3) | 0.0185-0.0188 s (n=3) | met |
| opening a conversation (stand-in program) | immediate | 2 ms | - | met |
| cancellation acknowledged | < 500 ms | 0 ms returns; 193 ms until read as stopped | - | met |

Why the backtest is still slow: a time-exit position is still marked at every minute of every session (for excursions, stale counts and
intraday equity); the real gain needs that marking vectorised with every side effect reproduced, which the engineer did not judge safe
to land in one night. Caching prepared option chains per worker was measured and rejected: a SPY same-day chain is 4.6 MB per session,
3.3 GB for one symbol's 728 sessions (fixes/w2-PERF-engine.md).

The second speed change landed as commit 31281de (08:03; pushed at 09:17). It does two things: minutes on which no
entry or exit rule can act skip the rule phases (positions, equity and margin are still marked every minute), and a session's option
chain is built without its two sorts. The engine version did not change, because no result changes: 32 real plans compared whole, 32
of 32 identical (30 confirmed and 2 withheld on both sides); 1,165 chains compared array by array, equal; a new test file
(tests/test_v13_perf2_identity.py, 51 tests) runs every plan both ways; 12 deliberate faults were each caught; a switch
(STRATA_ENGINE_PLAIN_LOOP=1) turns the fast path off. The live engine files were the proven copy byte for byte when it landed.
Measured on one backtest (0DTE at-the-money SPY call, 712 trades, n=3, load 5.1-8.5): first in a process 10.78 s to 7.78 s, a related
plan 9.07 s to 6.01 s, the engine's own share 7.53 s to 4.45 s; the audit is unchanged at about 1.5 s. On 100 configurations the gain
is lost in the noise: 479.5 s to 453.3 s, with the engine inside the jobs 706.0 s to 582.9 s and the audit (the same code on both
sides) 208.2 s to 257.1 s, so the difference in wall time is the machine's load (STAGE_B.md says so). Not done: chains shared between
related configurations, more than 2 workers (each peaks at 0.9-1.1 GB), vectorised marking of a held position. Cancellation was not
re-measured.
The final measurements (09:35-09:38, commit eab4b7f, machine load 3.3 to 4.2; the script and the sandbox of the 04:20 profile; n=5,
backtests n=3; docs/v13_evidence/performance/raw_final.json and measure_final.log). The engine answers 0.49 s after it is started
(worst 0.70 s; 1.46 s on the first start after an update) and has served the first Library page at 1.28 s (2.26 s after an update).
A simple study, first in a fresh process: 0.96 s in the engine's own process, 1.19 s through a worker; a related one 63-76 ms; the
identical one 16 ms. An intraday study: 1.00-1.05 s first (1.23-1.28 s through a worker), 135-176 ms related, 15 ms identical. A
single 0DTE options backtest: 7.45 s first in a process (worst 8.03 s; 7.66 s in a worker), 5.88-5.93 s for a related plan, 0.062 s
for the identical one. In the page: a stored result in 133 ms, its first trade in 124 ms, the next in 35 ms, one already seen in
17 ms. The batches of 20 and 100 configurations were not measured again; their figures above stand.

These measurements showed two waits that come after the engine is up. Both are small against the backtest, and both are felt at
every start:

- **The first Library listing after a start takes about 0.8 s** (8 to 11 ms afterwards). For every stored result Strata works out
  whether a later correction applies to it, and for backtests that means reading the stored record and looking for strike-ladder
  gaps (profiled at 09:45 on 41 stored results: 0.89 s of the 1.20 s the listing took under the profiler). This is new tonight and is
  why the warm start is 0.4 s slower than at 04:20. On a copy of your library (82 stored results) the first listing took 0.86 s.
- **A full page load shows its content only after about 0.82 s**, although every file and every answer has arrived within about
  0.05 s (traced request by request at 09:40). Home and the Library behaved the same at 04:20 (0.82 s); a result opened by its
  address took 0.37 s then and takes 0.84 s now, so tonight's work added one wait to that page. Moving between pages inside the
  running application is not affected (133 ms).

An engineer was set on each at 09:45, working in a copy of the code; section 14 says what landed.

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

**The held-out round.** Eleven new simulated users who had not seen the first round (swing trader, thesis student, premium seller, ES
scalper, risk manager, Discover skeptic, a trader writing in a second language, funded-account trader, keyboard user, returning user,
strategy comparer) used the build of 07:31 (engine 7.2.3) on a sandbox copy. A separate agent read all their notes and checked the
three most serious claims on the pages (docs/v13_evidence/users/round2/TRIAGE.md): 43 items in four groups.

What they confirmed: the arithmetic held every time a user checked it by hand (costs, year sums, ledgers, trade rows, Welch p-values,
intervals; 14 re-run headlines matched the assistant's table; every comparison figure agreed). The assistant's first sentence answered
the question in every user's run, it refused to run stand-ins, and nothing was silently replaced.

What they found, and what became of it by 09:06 (docs/V13_AUDIT.md section 4.15 has each item with its test):
- Blockers, all three corrected, two of them in part. A1: values in basis points or dollars printed with "%" (now each measure carries
  its unit; chart_data and get_rows still give such a measure no unit). A2: a futures account through zero with no warning (now the
  headline says when it was wiped out; get_trades does not yet mark the trades after it). A3: the tool returned figures no page showed,
  with three different year cutoffs (now one cutoff of 20 sessions, and the page shows each measure's spread and sentence).
- Wrong or misleading statements (A4-A18): 14 of 15 corrected, 5 of them in part; A18 (titles) not reached. Among them: an account with
  no profit target now gets a survival answer, not a pass rate; the comparison names the session where two results differ; two
  results no longer each claim to be the other's re-run; exits priced past a spread's width are flagged and counted, never changed.
- What stops a beginner (B1-B10): all 10 corrected, 3 of them in part. Older results show one line ("affected" or "older") instead
  of a changelog paragraph.
- Speed (C1-C3): all three corrected, one in part (the running-job row does not list the assistant's batches). A Discover finding
  page first measured 14.6 s cold on a busy machine; the page integrator measured 2.56 s for it in Chrome on a fresh server.
- Polish (D1-D12): 8 corrected, 3 of them in part; 4 not (D4, D6, D9, and D12, which is your backlog).
What was not done is listed in section 3.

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
- **Live test of the real assistant** (07:46; docs/v13_evidence/bridge/LIVE_TEST.md): four real Claude Code turns through the
  application's own ask route, on a sandbox server running the code of commit cb69adb, the assistant restricted to Strata's tools. They
  took 17, 14, 23 and 51 seconds. Every figure was recomputed by the lead from the raw files with separate code and matched exactly: SPY
  closed higher the day after a fall of 1% or more 167 of 307 times (54.4%, under the reading Strata stated; counting only falls dated
  2016 or later gives 167 of 306); the follow-up "And the same for QQQ?" 247 of 448 (55.1%);
  NQ reached +40 points before -20 from 09:30 New York on 17 of 62 clear days (27.4%), with the sample's limits stated; an options
  backtest with a stop (235 trades, net $360.00) and two neighbouring settings equalled their result pages. One figure the assistant
  added itself ("15" = 12 + 3) was flagged by its own check as not found in the tools' output. Four turns are a spot check, not a
  measure of how often the assistant is right.
- **Checks of the second review that held** (docs/v13_evidence/audit/review2/_result.json, "sound"): the fast engine paths against
  the plain loop on 500 random synthetic plans (201 valid, 573 trades, every field identical); the cent rule for official closes
  identical to the audit's own on all 31,509 stored closes; late-exit records correct on real SPY data (421 trades, 14 late targets);
  the corrected chance figures hold 4.2-6.5% false alarms where 5% is right; two identical requests at once give one id and one file; a
  withheld record is never reused; 152 older runs: no drawdown notice wrong or missed; the new routes refuse foreign origins and
  absurd inputs; no order or broker code.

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

148 of the registry's 190 findings are Rejected and 40 Inconclusive (the Discover page lists 177 after merging repeats: 143 Rejected,
33 Inconclusive, 1 Exploratory). By team (RESEARCH_REPORT.md section 6):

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

Nothing is validated, and no convincing edge was found. Final classes over the registry's 190 findings: 2 Exploratory, 40 Inconclusive,
148 Rejected; 168 hypothesis families, 18,944 distinct configurations (20,230 registry rows), 24 distinct candidates, 0 holdouts spent
(RESEARCH_REPORT.md sections 1-2; lead's log 06:10). The Discover page merges repeats of one finding and lists 177: 1 Exploratory, 33
Inconclusive, 143 Rejected (lead's log 07:31); the two Exploratory findings of the registry are one strategy, listed once.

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

Whether the sample files were copied into `data/imports/futures_sample/` at installation is in section 14; nothing tonight loads the
sample into your market store (that is your choice on the Futures page).

What deep history would need: your own purchase (for example Databento's CME feed GLBX.MDP3; a new-user credit of $125 is advertised and
was not checked) and an import. The import path: the Futures page, "How do I add bars of my own?" (a preview with a quality check,
nothing stored until you confirm), or `strata futures import` (backend/strata/futures/importers.py `import_file`). An imported continuous
file is stored under its own id (e.g. `ES.c.import`), never over a provider's series. Free sources were tried and not circumvented:
Yahoo answered 429, Stooq showed a bot check, CME was blocked, and no free source had micro contracts.

## 12. What you can do right now

**First: quit Strata and open it again.** Strata 13.0 is installed in /Applications (section 14), but the copy that stayed open
through the night is still the earlier application, with an engine that has been running since 10 December (7.1.0), and what follows
needs the new one. The lead did not quit it for you: when you quit, Strata asks once whether it should keep collecting data while
it is closed, and it saves your answer as a setting, so the answer is yours. After reopening, http://127.0.0.1:8765/api/health should
report engine 7.2.4. If it still reports 7.1.0 (possible if you choose to keep collecting, because the engine then stays running),
choose Restart Strata in the application's menu. Until then the open window can show pages that are new in V13 and fail on them,
because the old engine does not know their requests.

- Open **Library**: rows marked "out of date" say why on their page; "Run it again" stores a new result beside the old one. Start with
  the 21 backtests holding the SPY 2025-03-31 ladder-gap trade (docs/V13_AUDIT.md section 2.3 lists their ids).
- Open **Discover** (/discover): the research record, 177 findings after merging repeats (the registry holds 190), in class order
  with their reasons, development and validation figures, and holdout status. Open "SPY/QQQ relative-volume pair" and "QQQ noise band" first.
  The night's record was copied into your data folder (data/lab) so that the page shows it. It is a record merged from several
  teams' registries and is read-only by design: the box for a question of your own is disabled there and says why. To investigate
  on a record of your own, quit Strata and move data/lab aside (for example to data/lab-night); Strata then starts an empty record,
  and the night's findings are no longer listed. Section 13, item 13, says what that choice costs.
- Open **Futures** (/futures): read what the sample can and cannot support, "Load the sample", then ask, for example: "On NQ, how often
  did price go up 40 points before down 20 after 06:30 Pacific?" or "Which session moves NQ the most?". Expect "Short history" on every
  answer.
- Open **Account rules** (/account): pick a stored backtest and a set of rules; the pass rate over every start day, with its bounds
  (with no profit target, how many starts survived to the end of the data).
  Ask: "What is the pass rate of result <id> under a $2,000 trailing drawdown and a $1,000 daily limit at 5 contracts?"
- Ask the assistant for a backtest with a target and a stop: its result now says "Targets and stops are checked on recorded prices;
  slippage is charged on the fills", and counts late exits under "What to be careful about".
- On any result page: "Change and run again" (every number of the plan is a field) and "Ask about this".

## 13. What needs your decision or authorization

Nothing below was decided for you. Each item says what each choice would change.

1. **How a stop is carried out when a leg has no fresh trade.** Three models: (a) wait until every leg has a trade at most five minutes
   old, then close at those prices: tonight's model, unchanged; since 7.2.3 the record says when the level was reached, when it was
   carried out and which leg it waited for (in one condor result: 10 of 622 trades late, median 2.5 min, longest 82 min, $378 beyond the
   stop levels at recorded prices). (b) Value the stale leg at its last price and exit at the minute the condition is met: no wait, but
   it uses a price nobody traded at that minute and needs an age cap and a penalty. (c) Close the legs that traded and leave the stale
   wing to settle: removes the risk at that minute; the wing's last value is lost when it expires worthless (often $1-$4 a unit). Each
   changes only late exits.
2. **Default option slippage.** The default is 3% of the price, which is under a cent a share on cheap options. A floor of one cent
   (the larger of 3% and $0.01 a share) would raise the cost of cheap-option strategies; keeping 3% leaves it as now. Each result shows
   its slippage per share in cents and warns when it is under a cent.
3. **The ladder-hole rule** (E2-8). It refuses some listed strikes on ladders mixing $0.50, $1 and $2.50 rungs (IWM 2024-03-01) and does
   not see a ladder that is sparse everywhere as a hole. A rule using ladder knowledge across sessions and sides would cut both errors
   but is new work; a looser local rule would accept IWM but again accept SPY "asked 688, traded 690". Tonight's rule refuses rather
   than trades a wrong strike.
4. **A spread exit priced beyond the spread's width or the maximum loss.** The legs' recorded trades were not simultaneous, so such a
   fill could not happen as one order. Tonight these exits are flagged in the trade's words and counted with their dollars (one stored
   result: 4 of 672 trades, $200.65 past the maximum loss), never changed. Capping the exit at the width, or rounding fills to the tick,
   would change the fill model and every result that holds such a trade.
5. **Buying deep futures history** (section 11): a paid purchase; nothing was bought. Without it every futures answer rests on 67 trade
   dates of one contract.
6. **Spending a laboratory holdout**: none was spent and none qualifies tonight; when one does, it is one click on the Discover page,
   once, and cannot be undone.
7. **Old test rows in your data/app.db**: table llm_usage holds 143 rows each for gemini-x, gpt-x, m and x/y, dated 2026-11-25 to
   2026-12-04, written by an earlier version's tests (checked read-only). Deleting them changes only the usage figures; they were left
   untouched.
8. **The held-out users' backlog** (docs/v13_evidence/users/round2/LEAD.md, "Not tonight"): a futures study that starts after the
   breakout bar, a CSV download of session and trade lists, regression and joint tests, a walk-forward page, an entry filter on credit,
   more than four measures, the overnight futures session; plus the items not reached (section 3).
9. **Review E3** (a strike asked for at a later signal counted as listed earlier): a data-layer change.
10. **Dividends on shares in backtests**: not paid, stated; paying them needs a cash flow through positions, the account, the audit and
    the replay.
11. **Studies spanning 2016** (data-time-7): answering open/high/low on minute sessions only would restructure every pre-2016 gap or
    range study; today the result discloses the mix.
12. **What quitting Strata does to the data collector.** Strata asks this once, the first time you quit with the collector on: keep
    collecting while it is closed (the engine stays running) or stop when you quit. The lead did not answer it, which is why your
    open copy was not restarted (section 12).
13. **Which research record Discover works on.** Tonight's merged record (in data/lab) can be read but not added to. A record of
    your own starts empty: it would not count the 18,944 configurations already tried tonight, so anything you then test after having
    read tonight's findings would be judged against too few attempts. Keeping the night's record keeps that count honest but leaves
    the question box disabled. Letting an own record sit beside a read-only reference record, with the attempts counted together, is
    new work.

## 14. Commits and the build server

Everything is pushed. The build server passed on eab4b7f, the last commit of code; the commits after it change this document, the
evidence, and whatever the last lines of this section name.

- Pushed at 05:02 (HEAD e526ec0): 6411a65 (a conversation read racing a finishing turn: the build failure you knew of, then green),
  45f7cd7 (first round of corrections, engine 7.2.0), 5fdd6e6 (account simulator), 215ff2a (research laboratory), e526ec0 (futures).
  The build server on e526ec0 (run 48787714061): backend tests, benchmarks, look-ahead and frontend build passed; browser tests failed,
  2 of 61 (zz_v11_states and zz_v121, both pinned to behaviour corrected on purpose; docs/V13_AUDIT.md section 6).
- Committed at 07:42 and 07:55, pushed at 08:03 (e526ec0..06badb3): ea907f8 (options engine corrections, engine 7.2.3), 36ac6f2 (stored
  results reused and never rewritten, staleness), 0fd8d2c (futures after the review and the users), 4b5a12e (account simulator: one
  computation, the pass rate inside its bounds), 136da7b (research laboratory), 5bb4a8b (Mac application 13.0), 5e1a638 (pages), cb69adb
  (the audit, the report and the evidence), 06badb3 (browser tests; the two build-server failures repaired).
- Before that push: the full backend suite on 06badb3 with nothing edited during the run: 4,723 passed, 273 skipped, 0 failed (466 s;
  suite_0750.log). Browser tests the build server's way on a copy of the 07:48 tree: 132 passed, 0 failed, 0 skipped
  (fixes/w6-e2e.md).
- The build server on 06badb3 (run 48820534100): passed.
- Committed at about 08:03: 31281de (options engine speed, section 4); pushed at 09:17 with the commits below.
- After 06badb3 the tree changed again: engine 7.2.4 and the second review's corrections, the held-out users' corrections and the
  integration (fixes/w7a-*, w7c-*, w7-*, w8-backend.md, w8-frontend.md). Those changes were tested file by file by their engineers
  (w8-backend: 280 and 969 tests passed, 0 failed; w8-frontend: its test files passed and the type check was clean); the full runs on that
  tree are below.
- The second review (21 findings; 4 high): docs/V13_AUDIT.md section 4.14; 18 corrected, 3 not (section 3).
- The live test of the assistant (four real turns, every figure exact): section 6.
- Committed at 09:16 and pushed at 09:17 (06badb3..eab4b7f, with 31281de): 5a70115 (options engine 7.2.4: sizing by the loss at the
  stop counts slippage; price exits recorded as they happened), 5fb3563 (futures: an account that falls through zero says so; an
  import asks before replacing stored bars), a568cf0 (account rules: a survival answer when there is no profit target; an unreadable
  rule file is never overwritten), 84dee28 (research laboratory: refused investigations say so; dates on charts; holdout figures kept
  from the assistant), d2ba157 (results: never filed under data or code that did not make them; units on measures that are not
  percents), 027254d (pages after the held-out users), 756af5a (the report, the audit and the README), eab4b7f (browser tests).
- The build server on eab4b7f (run 48834465823): passed. Its jobs: backend tests, performance benchmarks, reproducibility and
  look-ahead, frontend type check and build, browser tests (on its own Chromium, which the local runs do not use). The optional job
  that reaches live data providers is skipped by design.
- The final checks, on the final tree with nothing edited during a run: the full backend suite 4,904 passed, 273 skipped, 0 failed
  (09:07-09:15); the type check clean (09:07); the production build made at 09:19 by the application's own interface step, equal file
  for file to a fresh build of eab4b7f made beside it (0 of 149 files differ; the served folder also keeps 80 files of earlier builds
  on purpose, so that a window opened before an update can still load them); the browser suite 140 passed, 0 failed, 0 skipped
  (09:12-09:17); the Mac application's lifecycle test 57 of 57 scenarios passed (09:20-09:34: a test copy of the application built
  from the same sources, on its own ports and its own test data; among the scenarios a cold start, saved research and status, quit
  and reopen, a second copy, diagnostics that hide credentials, an update whose swap fails). The look-ahead and reproducibility tests
  (tests/test_lookahead_repro.py, tests/test_reproducibility.py) are part of the full suite and ran again as the build server's own job.
- **The installation (09:19-09:35).**
  - Backups first: the installed application copied to ~/Strata-backups/Strata-12.1-20261210.1331.app.backup (named so that macOS
    does not list a second Strata); the data folder cloned to backups/data-before-v13 inside the repository folder (11,955 files, the
    data folder's own count; the folder is not tracked by git and holds no credentials).
  - `macos/build.sh --install` built Strata 13.0 (build 20261211.0934; its source stamp 0fea31e074e50e7a equals the sources') and
    put it in /Applications. Your open copy was not quit, signalled or restarted (section 12 says why); the script said: "Strata is
    open now (process 70759). Quit it and open it again to use the new build."
  - Added to your data folder, as new folders only; nothing that existed was changed: data/imports/futures_sample/ (the 50 sample
    files, 17 MB, which "Load the sample" on the Futures page reads), data/lab/ (the night's merged research record: 2,753 files,
    266 MB, identical to the record the research report describes), data/cache/lab/006073c4ed9624c4/calendar.npz (the session dates
    for the findings' charts). Deleting those three removes everything that was added.
  - **Not verified: the first start of the installed 13.0 application on your real data folder**, because that needs the quit above.
    Verified instead: the same sources as a test application (the 57 lifecycle scenarios), and the final code as a server on a copy
    of your data folder with the additions (09:21): /api/health reports 7.2.4 and code unchanged since the start; Claude Code found
    (2.1.339), signed in, ready; the Library lists 361 entries (among the first 200: 35 marked as changed by a later correction, 6 as
    made with an earlier engine); the 41 stored studies and backtests among those 200 all opened; the research record shows 168
    families, 18,944 configurations, 24 candidates, 20 validated, 0 holdouts spent, 177 findings listed of 190 recorded; a finding
    opened with its session dates; the Futures page saw the 50 sample files.
  - To go back to the earlier application: quit Strata, move /Applications/Strata.app to the Trash, copy the backup to
    /Applications/Strata.app. The earlier application would then run the new code all the same, because Strata.app runs the code in
    this repository folder; going back to the earlier code as well means checking out the commit it was built from (6411a65).

## 15. Incidents

- **frontend/dist was rebuilt in the repository at 05:26-05:30**, against the night's own rule, by an engineer exercising the Mac
  application's interface build. Your running Strata.app (engine 7.1.0) served that mid-night build until the install. The rule was then
  written into every engineer's instructions, and it did not happen again in the reports.
- **Your running Strata.app ran on the working tree** while engineers edited it (the defect macos-app-1). Had you used it during the
  night it could have run half-edited code under the old version label. The refusal on changed code is the correction.
- **Old test rows in data/app.db** (section 13, item 7) were found while checking that nothing tonight wrote to your data: they predate
  tonight and were left untouched.
- **The message of commit 45f7cd7 says "76 defects corrected"**; the true count is 75 corrected and 1 (ai-bridge-10) judged designed
  behaviour. A commit message cannot be changed without rewriting pushed history, so this document corrects it.
- **Five older engine tests failed, and engineers called it "pre-existing".** It was not: the build server was green at e526ec0, so a
  change of this night caused it. The lead found this at 07:10 (tests/test_v7_expansion.py expected the skip reason "contract_not_stored"
  and got "no_recent_trade"). Cause: wave 2's correction of a price's age made every fixture print stale at the order's last minute, and
  contract selection said "all candidates filtered" before checking the stored strike band. Corrected by 07:31 (the band is checked
  first) with tests/test_v13_fix6_engine_refusal_kind.py (42 refusal texts pinned); it changes how some skipped entries are counted, no
  trade or figure (docs/V13_AUDIT.md section 6, item 2).
- **Official closes were rounded to the cent even when they are not cent prices.** Found by the lead through four failing older
  research tests (test_v4_research). Wave 2 had rounded every official close to the cent; that is right for float32 noise (218.00999
  becomes 218.01) but it invented prices for the fractional closes before 2001 (for example 43.9375). Now a close is snapped to the cent
  only when it lies within float noise of one; the audit applies the same rule; tests/test_v13_fix6_engine_cent_close.py. The second
  review found the two rules identical on all 31,509 stored closes. No result with intraday bars changed (since 2010 every close of the
  three symbols is a cent price).
- **A full run showed five failures that the lead caused.** At 07:33 the lead edited a comment in backend/strata/config.py while the
  full suite was running (07:31-07:40: 4,718 passed, 273 skipped, 5 failed). The application refuses to calculate on code that changed
  after it started, so the tests that start an engine failed. The same files passed on the unchanged tree, and the next full run, with
  nothing edited, was clean (4,723 passed, 273 skipped). An earlier full run at 07:20 had 15 failures on a tree engineers were editing:
  the nine of the two regressions above, one out-of-date wording assertion (updated), and five that passed alone (load and mid-edit).
- **The second speed attempt was stopped by the lead** at 08:22 once its patch had landed (31281de): it had begun re-basing onto a
  fifth snapshot of a tree other engineers were editing. Its last measurement (100 configurations) was kept (section 4).
- **Report files overwritten by a later pass reusing their names.** The held-out users' backend pass wrote its reports under the review
  pass's names (w7-assistant.md, w7-words.md, w7-futures.md, w7-account.md). The lead had copied the review-pass reports to
  w7a-*.md first; all four copies exist, w7a-futures.md included (R2-5, S2-3), although the later w7-futures.md says its earlier content
  is not kept in that file. Nothing was lost that this document relies on; the review pass's work is also in the lead's log and in the
  code.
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
- **Your open Strata was left running while the new files went in.** The interface was rebuilt for the installation at 09:19 and the
  application in /Applications was replaced at 09:34, with the earlier application still open, because quitting it was not the
  lead's to do (section 12). Until you quit and reopen it, that window is the earlier application with an engine from 10 December,
  serving the new interface's files: pages that are new in V13 can fail there, and old ones may meet answers in a shape they do not
  expect. Nothing is written wrongly by this; it ends with the restart.
