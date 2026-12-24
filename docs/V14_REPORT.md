# Version 14: report

The short version is the message this report is linked from. This page holds what it rests on: what changed, which figures were wrong, how each number was
checked, how fast it is, and what is still open. To carry on with the work, read [V14_STATUS.md](V14_STATUS.md).

Contents: [Where it was made](#where-it-was-made-and-what-that-means) · [What changed](#what-changed) ·
[Wrong answers found](#wrong-answers-found-and-corrected) · [Which old results to run again](#which-old-results-to-run-again) ·
[How the figures were checked](#how-the-figures-were-checked) · [Speed](#speed) · [Practice](#practice-hidden-sessions) ·
[The independent reviews](#the-independent-reviews) · [What became of V13's open points](#what-became-of-v13s-open-points) ·
[Open, unverified, blocked](#open-unverified-blocked) · [Your choices](#your-choices) · [Incidents](#incidents) · [Tests](#tests) ·
[The application](#the-application-and-the-way-back)

## Where it was made and what that means

V14 was made on a different Mac (Apple M1, 8 GB) from the one V13 was measured on (Apple M5). There was no market data, no installed application, no lab
record and no futures sample here, and Claude Code is not signed in on it. Every check ran on an invented market with answers known in advance.
**Nothing here has been compared with your own results**, and **no question was answered by the real Claude**. The page *Check the numbers* makes the first
of these one click on the Mac that holds your data.

To run Strata here at all, the packages the project already names were installed at the start from the public Python and npm package sites, into `backend/.venv` and
`frontend/node_modules` (neither is in Git). Strata 14 on this Mac runs on the first of the two: keep that folder. No package was added to the project.

## What changed

- **One way in.** The first page is *Ask*: a box to type in, what the stored data can answer, four ready questions that need no assistant, and the last
  investigation. Six places in the sidebar, each named by its task; every older tool is still there under *All tools*, and every old address still opens.
- **One page per answer.** A conclusion in a sentence, the count behind it, the comparison on the same scale, then the days or trades with a chart that
  shows the actual entry, exit, costs and the reason in words. Trades can be left out, costs raised and results compared without leaving it.
- **Comparison.** Names say what differs. Days all of them could trade are kept apart from each one's own history, and pairs are judged on
  paired days with a range. Two questions of "how often", SPY against QQQ for example, are held against each other on the days both counted.
- **Plain questions without an assistant.** The ready questions, and futures questions such as "always short NQ at 9:30, 40 point target, 20 point stop", are
  read by Strata itself. What it does not fully understand it does not guess at: your words stay in the box and it says who could answer.
- **Futures, Account rules, Lab findings, Settings, Data** follow the same rules, inputs and words. Wrong futures inputs are refused before anything runs.
- **Practice a hidden session** (new): [below](#practice-hidden-sessions).
- **Check the numbers** (new, `/check`): calculates your earlier answers again with this version and lists what came out differently, day by day. It also asks 17
  questions whose answers are known from V13 and says whether they came out as they should.
- **Follow it forward** (new, on a result): freezes an answer with its costs, what it must beat and when it is judged, and judges it only on days that come
  after, the first ones asked for, in the order of the days. A day that had to be left out is named. An idea can fail there, and says so.
- **The lab takes questions again.** The merged record of 11 December stays closed and is never written. New research goes into a record of its own
  beside it, and everything the lab's rules count is counted over both.
- **For the next version:** the pages are organised by what they do (`frontend/src/app`), one editor changes plans, one page shows results, one place says
  what is running. [DEVELOPER.md](DEVELOPER.md) says where to change what. The [README](../README.md) begins with a one-screen guide.

The way to an answer, counted in both versions on the same invented market, without an assistant:

| Task | Strata 13 | Strata 14 |
|---|---|---|
| The opening-candle question, from the first page | typed; no figure, because the two calculations disagreed | 1 press |
| The same on QQQ, from that answer | 4 presses | 3 |
| The two held against each other on the days both counted | not possible | 1 more |
| The worst trade of a saved test, with its chart | 3 presses | 2 |
| Five variants of a rule, tested and compared | only through an assistant | 1 press |
| A saved test against account rules | 2 presses | 2 |

## Wrong answers found and corrected

Each was reproduced first, then corrected in the engine and in the separate check independently, then pinned by a test. "Also in V13" means that your earlier
results can hold it.

| What it did | Since |
|---|---|
| On modeled prices, "10% out of the money", "strike 160" and "+40 strikes" all bought the last strike of the made-up price list, and both calculations confirmed it | V13 |
| An option asked for at a later moment of a day could be chosen at an earlier one: what was only knowable afterwards decided the trade | V13 |
| Prices no order could have had (a spread sold for more than its width) were accepted as entries, and risk sizing divided by almost nothing | V13 |
| A target or stop reached in a minute without a share price was noticed and then not carried out | V13 |
| A futures question asked again after finer bars were stored handed back the old answer as current; so did a question on two instruments after the other one's bars changed | V13 |
| Joined futures history without a table of changes booked the difference between two contracts as overnight profit | V13 |
| Finer futures bars that belong to another price level (another contract month) could fill a stop, and hourly bars that begin at 09:30 were read as beginning on the hour | V13 |
| A question to the older notebook about NQ or ES was answered with QQQ or SPY | V13 |
| Prices that were never adjusted for a split: the split itself counted as a move of the market, in backtests and in questions that look from one day to the next | V13 |
| An open spread was valued from trades of different minutes; one crossed quote of an end-of-day record withheld the whole test; modeled prices were called recorded ones | V13 |
| Import: times written as Unix seconds or with a zone were put on the form's clock; two-digit years became the year 26; day and month were exchanged; another instrument's prices were stored under the chosen name | V13 |
| The 95% range of an outcome that spans several days was too narrow | V13 |
| Two groups of a question were set against each other although one needs minute prices and the other reached back over all daily prices: "3.0 points" on 8,520 days against 2,747, 1.0 on the same days. The chance given for a difference took the days in both groups for separate ones | V13 |
| Files of 2-, 3-, 10-, 20- or 120-minute bars were stored as one-minute bars; now they are refused | V13 |
| Forward tests of the older tools sold delivered shares a day too early: −$1,063 where the backtest of the same days says −$503 | V13 |
| Account rules: under an intraday trailing drawdown a futures account was called failed where nobody can know it (did the best price of the stop's own minute come before the stop?). Of 67 starts of one example, 29 are now "cannot be told" | V13 |
| Market behaviour called an overnight gap "fully retraced" once the price had moved the gap's least size: 64% where 45% came back to the previous close | V13 |
| Account rules: an answer could stand beside settings it was not calculated for; a rule set could be saved over another without a word | V13 |
| A sentence of the assistant that turned an answer round ("more than 50%" for 48.6%, a loss as a gain) was marked as found in the results | V13 |
| A result titled "no commission" after it was run at $1 a contract | V13 |
| Results of end-of-day prices were not marked when those prices were corrected later | V13 |
| The lab's sealed final years opened a second time for a rule that made the same trades under another name | V13 |
| A backup made while something was being stored could not be opened again: 10 of 54 were whole, now 29 of 29 | V13 |
| Offline mode let ten pages reach their providers | V13 |
| A question typed while the assistant's state was unknown went to the older notebook | V13 |

Defects that V14 itself had brought in and that the reviews found are repaired and not listed here; [The independent reviews](#the-independent-reviews) says
how many. The exact list, with the rule by which each is recognised in a stored result, is `backend/strata/plan/affected.py`.

## Which old results to run again

You do not have to work it out. Open **Library**, then **Check the numbers**, and press the first button. It runs again those that a correction or changed
prices can have altered, leaves the old records as they are, and shows the difference in days and dollars. Until then every older result says on its
own page why it may have changed, or that no known mistake reaches it.

Bring in again: futures files whose times were Unix numbers, carried a zone, had two-digit years, or were written day first; and any price file whose bars were
2, 3, 10, 20 or 120 minutes long. The stored bars cannot show it.
Look once at the commission and payout of each saved account rule set: V13 took a decimal comma ("0,70") for $70.

## How the figures were checked

- **Strata 13 against Strata 14 on the same invented market:** all 17 questions with known answers give the same counts and the same dollars. One range is wider and
  one chance figure is now exact, both on purpose. Five of eight further futures questions are identical; three now leave out, by name, days that cannot count: those whose bars end early, and those
  already beyond the level when the watch begins.
- **Two calculations of everything**, written separately: 4,000 random futures runs and 1,500 studies agree; 60,000 random option positions; 1,975 option trades
  against plain arithmetic written only for the check: none differ.
- **By hand:** a futures file of five made-up days, 1,955 bars, was worked out on paper first. Every figure of eleven questions on it matches and is a
  permanent test.
- **Account rules:** 81,990 random accounts against a simulator written by the reviewer; 2 differ, both where two trades share a minute, and are explained.
- **The fast calculation** gives the same complete records as the slow one for 38 of 38 kinds of plan, and 21 deliberate mistakes in it are all noticed.
- **Saved results:** 2,660 questions asked again on 75 invented markets that keep changing: no wrong one was handed back as current.
- **Comparison pages:** 248,852 figures recomputed separately, none different.
- **Typed futures questions:** 80,000 generated ones, none read as something else. What is not fully understood is refused and the text kept.
- **Splits:** 468 plans around made-up splits, none wrong; 72 questions on adjusted and on unadjusted prices give the same answer or are refused.

## Speed

Both versions on this Mac (M1, 8 GB, two calculations at once), on the same invented prices, with the same plans and settings, one after the other. Medians, and in
brackets how often it was run with the shortest and the longest. The load average was 2.4 to 4.8, most of it the work itself. Compare the columns, not the
seconds: your M5 is faster and holds more days. Every single run is in [v14_evidence](v14_evidence/README.md).

| Work | Strata 13 | Strata 14 | |
|---|---|---|---|
| One options test, the first after a start, 713 trading days | 11.1 s (3: 10.6 to 11.6) | 5.4 s (3: 5.3 to 5.5) | 2.0 times as fast |
| The next one, with another entry time | 8.9 s (3: 8.8 to 9.1) | 1.8 s (3: 1.8 to 1.8) | 5.0 |
| The same two on 280 days | 4.9 s and 3.4 s (3 each) | 2.7 s and 0.7 s (3 each) | 1.8 and 4.8 |
| Ten related tests, 280 days | 22.6 s (3: 22.3 to 22.8) | 7.5 s (3: 7.4 to 7.6) | 3.0 |
| Ten that differ only in their costs, 280 days | 21.0 s (1) | 7.1 s (1) | 2.9 |
| The five-way comparison A to E, tested and compared, 483 days | 12.4 s (3: 12.4 to 12.7) | 5.9 s (3: 5.8 to 5.9) | 2.1 |
| 100 related tests, 280 days | about 211 s, reckoned from 20 that took 42.2 s | 46 s (1) | about 4.6 |
| 100 related tests, 713 days | not run | 116 s (1) | |
| The same test asked for again | 0.03 to 0.07 s | 0.04 to 0.08 s | no gain, there was none to have |
| Memory of one calculation | 546 to 790 MB | 690 to 1,064 MB | a quarter to a third more |

V13's report gives 7.5 s for a first options test, 6 s for a later one and 453 s for 100 related ones, on your Mac and your data. The same factors would make that about
4 s, 1.2 s and 100 s; that is a reckoning, not a measurement. With 16 GB or more, Strata 14 calculates up to four at once.

In the pages, Strata 14 in Chrome on this Mac, a library of 61 entries:

| What you wait for | Median | Longest | Goal |
|---|---|---|---|
| The first page after a start of the engine | 2.4 s (5) | 3.4 s | 3 s |
| A saved answer | 0.07 s (28) | 0.73 s | 0.3 s |
| The next trade with its chart | 0.04 s (25) | 0.05 s | 0.2 s |
| A question of history over another period | 0.4 s (6) | 1.0 s | 1 s |
| An options test over another period, up to 483 days | 0.9 s (5) | 1.2 s | 5 s |
| *Stop* is acknowledged; nothing runs any more | 0.006 s; 0.1 s (2) | 0.006 s; 0.2 s | 0.5 s |

**Goals missed on this Mac:** the first options test on 713 days (5.4 s, goal 5), 100 related tests on 713 days (116 s, goal 30 to 60), and the first page in one start of
five (3.4 s, goal 3). The slowest
saved answers (0.7 s, 3 of 28) came when the test went on to the next one while a futures page was still working out its comparison of long and short; apart from
that none of 56 took longer than 0.17 s. *Stop* itself appears about a second after a calculation begins; what takes less is finished first. **Not measured:** the time a real Claude takes, since it is not signed in here.

Where the time went: for every day and every variation V13 built the whole option chain, a row for every contract at every minute, of which a test reads the few that
it trades. V14 keeps a day's recorded prices once, shares them between the variations of a run and makes a row only when it is read
(`backend/strata/engine/tape.py`). A switch brings the old way back, and both give the same records. No check was left out to get here.

## Practice (hidden sessions)

*Practice* in the sidebar, or from *Futures*. NQ by the minute, one decision a session: long, short or skip, with a 20-point stop, a 40-point target,
costs and a flat time, all editable before the start. The page says how many unseen dates there are. The draw and its seed are stored before the first decision.

- **No peeking.** Until you commit, the page receives bars up to that minute and nothing else: no date, no later bar, no range of the day, no scale that
  gives one away. Changing every later bar leaves the messages identical byte for byte. The decision is on disk before its outcome is opened, and there is
  no undo. A set can be closed and resumed.
- **Three answers after a set.** Whether your directions beat always long, always short and every possible coin flip under the same rules on the same
  days, after costs. Whether skipping helped, apart from that. Whether it would have survived your account rules, which is answered only for dates
  that follow each other without a gap. After five or ten decisions it says that this proves nothing yet.
- **Checked:** 1,240 trades, every combination of flips of 12 sets and 360 account answers against separate loops, none different. A browser test plays five
  decisions, closes Strata midway, goes on, and opens the set again from the Library.
- **Limits:** the price level can hint at the month, and the dates are in a readable file on your Mac for whoever looks. One decision a session; no orders.

## The independent reviews

Five rounds. Each reader got the finished code, the instruction to prove an answer wrong, and no account of what had been built or tested. The readers
were helper sessions of the same model, not people, and none of them had written what it read.

| Round | What was read | Findings | Already in V13 | Brought in by V14 |
|---|---|---|---|---|
| 1 | Everything, once the core was built | 98 | 40 | 57 (1 not placed) |
| 2 | The repaired version: futures and practice, saved results, options and comparison, the whole walk through the app | 67 | about 30 | about 35 |
| 3 | The newest 1,300 lines | 15 | 1 or 2 | the rest |
| 4 | The finished version: its figures, and the whole walk once more | 24 | about 11 | about 13 |
| 5 | The repairs of round 4 | 6 | 2 | 4 |

Every finding was reproduced before it was repaired, and the consequential ones have a test. Those left open are in the section after the next. Each round still found
something that could have misled you, so expect that a sixth would too; the consequences got milder.

## What became of V13's open points

| Point (V13 report section 13, audit section 5) | Now |
|---|---|
| A strike asked for later counted as listed earlier (E3) | Corrected: the moment each contract was first asked for is stored. Contracts stored before V14 have no such moment; a result says how many of its entries rest on one |
| Listed strikes refused on mixed ladders, IWM 1 March 2024 (E2-8) | Better: near the price every whole dollar of SPY, QQQ and IWM counts as listed, and a half-dollar ladder is trusted where it shows itself. A strike that cannot be known is still refused, never replaced |
| "Never downloaded" said of a stored strike (E2-9) | Corrected: not stored, not traded yet at the entry, and traded only later are told apart |
| Range of outcomes over several days too narrow (E2-7) | Corrected |
| Late stops, triggers that never fill (A2) | The model is unchanged. The record says when the level was reached, when it was carried out, and when it never was |
| Exits beyond a spread's width (A13) | Your choice, unchanged: marked in the trade and counted with their dollars, not capped |
| Slippage of cheap options below a cent (A14) | Your choice, unchanged: said on the result |
| Dividends on shares | Still not paid. The result says how much was left out, beside its profit |
| Years before the minute record mixed in (data-time-7) | Unchanged, said on the result |
| One off-market print, IWM 2 April 2018 (data-time-9) | Open |
| Smallest p-values of resampled tests (statistics-10) | Open: read them as "small", not by their digits |
| Futures: finer bars, fair comparison, junk rows, merging from the command line, half days (F2, F3, F10, A8, S2-3) | Finer bars settle the order inside a bar in backtests, not yet in the target-or-stop study, and the page says which. Comparisons have the same horizon and days. Import shows every doubtful row first and never changes stored bars unasked. Dates that end early are left out by name, not taken from a holiday calendar |
| Futures form without dates, costs, targets | Corrected: every setting, from the form and from a result |
| Account and comparison answers without a page of their own | They have an address that brings back exactly the same view; the answers are calculated again, not stored |
| Downloads of trades and days | Done, with the plan and the data they rest on, and safe to open in a spreadsheet |
| Offline mode with ten ways out | Corrected: one gate before every request. It stays a start-up switch |
| Which record the lab works on | Solved: an own record beside the closed one, counted together |
| Findings not found by the names in the report | Corrected: "QQQ noise band" and "relative volume pair" find them |
| First turn interrupted, very long answers of the tools (ai-bridge-13, -14) | Repaired against a stand-in; the real program was not available |
| Old test rows in the usage table; buying futures history; spending a holdout; what quitting does to collection | Untouched: yours to decide |

## Open, unverified, blocked

**Not verified here, because this Mac cannot:**

- *Your own figures.* The 1,385 of 2,720 days, the 706 trades, the 66 NQ entries with 17 up first, and the −$7,747 were not run again: the data is on the other
  Mac. **Check the numbers** asks exactly these there.
- *The real Claude.* Claude Code is not signed in here and signing in is yours to do. Everything around it was tested against a stand-in that answers like it:
  slow starts, lost connections, stopped turns, wrong plans. No answer of the real one was read, and no time for one was measured.
- *Your installed application, a real joined futures history, export files of a broker or data vendor, a network disk, pulling out an external disk.*

**Known gaps:**

- Finer futures bars settle the order inside a bar in backtests, not yet in the target-or-stop study.
- Dividends are not paid to share positions; what was left out is said. A position held across a split is withheld, and so is a question that looks across one whose
  stored prices were never adjusted, such as prices brought in from a file.
- Where a trading day is missing from the stored prices, the day before it is still measured to the next stored day. The result now names the missing days.
- Account rules with a daily limit that stops the day: where several trades of one day each ended inside a bar, the order of their prices can matter in more ways than
  are tried. 3 of 19,954 invented accounts were still called decided although another end was possible.
- One off-market IWM price (2 April 2018) is still in the stored data.
- The check of the assistant's sentences leaves about one right sentence in eight as "not checked". It informs you; it never changes an answer.
- The draft of an unsent question belongs to the window's address: if Strata has to start on another port, the draft stays behind.
- An idea on futures cannot be followed forward yet.

## Your choices

Defaults were kept wherever a choice is economic. Those worth knowing:

- An exit priced beyond a spread's width is marked, not capped. A stop waits for a trade in every leg.
- A 95% range is given only from 10 trades or trading days on, and "too few to tell this from luck" is said below 30.
- A followed idea is judged on the first days asked for, in the order of the days, however late you look.
- The maximum number of trading days of a rule set counts days with a trade. Without a profit target, reaching it counts as a failure.
- "The last three years" is stored as two dates, so that the same question gives the same answer tomorrow.
- A position held across a share split is withheld, not converted.
- Strata 14 works on the same library as Strata 13, after one copy of your research. Offline mode is a line in `.env`, not a switch.

## Incidents

Two rules of the brief were broken by helpers, both on 23 and 24 December, both noticed, repaired and now blocked by the tests:

1. **Network.** A test meant to prove that old code leaks ran a real `pip install` in the project's Python environment. It asked the public Python package index
   for package names and versions. No key, no data and no file of the project was sent. Strata's own entry in that environment was rewritten and put back
   within a minute and a half.
2. **The Claude program was started** by a test, at most 37 times, with `--version` and `auth status` only. No question was asked and no allowance used.

## Tests

Run on 24 December on copies of the finished code that nothing else touched: the engine on `245260b`, the pages on `76fe219`. Between the two only pages, tests and
documents changed. What each kind of test is worth is said beside it; the reason of every skipped one is in [v14_evidence](v14_evidence/README.md).

| What was run | What it is | Result |
|---|---|---|
| Strata 14, engine and data | direct calls, offline | 7,760 passed, none failed, 298 skipped: they need your stored history (285), a live provider (12) or Linux (1) |
| Strata 14, pages | clicks in Chrome on the real pages and engine, invented market, a stand-in for Claude | 227 of 227 passed |
| Strata 14, page logic | small tests without a browser | 197 passed |
| Strata 14, the Mac application | test copies opened and quit by macOS itself | 69 of 70 passed. The last expected the wrong program name for this Mac's Python, and fails here in Strata 13 too; the test is corrected and passes |
| Strata 13, untouched, for comparison | the same, on this Mac | engine 4,926 passed, 1 failed (it fails only from 22 to 28 December; corrected); pages 164 passed |
| Strata 13 on a library Strata 14 had worked in | both, one after the other | earlier results unchanged, new ones open, calculates on |
| Questions answered by the real Claude | | none: it is not signed in on this Mac |

## The application and the way back

`release/Strata 14.app` in the project folder is a complete application: it carries its own code and pages. From `~/Coding/strata` it uses only the
Python environment, the `.env` file and the data folder, and it never changes the first two.

- **First opening:** before it opens a library that Strata 13 used, it copies your research (not the prices) to `~/Library/Application Support/Strata 14/Backups/`.
- **The library is shared** with Strata 13. No table or column is changed, only new files are added, and Strata 13 still opens it. Run one of the two
  at a time: the second one says that the other is open.
- **Back to Strata 13:** quit Strata 14, open the old application. **Removing it:** put it in the Trash.
- **On the Mac with your data:** send the application over by AirDrop and drag it from Downloads to Applications. macOS stops it the first time, because it is not
  signed by a registered developer: double-click it, press *Done*, then System Settings, *Privacy & Security*, near the bottom *Open Anyway*. (Before macOS 15:
  Control-click it, then *Open*.) If the project folder is somewhere else, it asks for it. This step could not be tried here.
- **Tried, on test copies:** first start without data, a library of Strata 13, a second copy already open, a port taken, the engine killed, the Mac's sleep, a full
  disk, a missing data folder, an interrupted update, quitting while something runs.
- **Tried, on the finished file itself** (made from `e26c19e`), opened as the Finder opens it, with copies of libraries: the first start on this Mac, 3.7 s to an empty library; the
  five-minute test and a practice set on the invented market, every figure as expected, no connection to the outside; a library made by Strata 13, whose research it
  copied first and whose five affected answers *Check the numbers* calculated again in 6.6 s, all unchanged; quitting, about a second, with nothing left running. The pages were
  clicked in Chrome against its engine; choosing the folder in its own menu was tried on a test copy only.
