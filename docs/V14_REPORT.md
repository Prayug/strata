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
  after. An idea can fail there, and says so.
- **The lab takes questions again.** The merged record of 11 December stays closed and is never written. New research goes into a record of its own
  beside it, and everything the lab's rules count is counted over both.
- **For the next version:** the pages are organised by what they do (`frontend/src/app`), one editor changes plans, one page shows results, one place says
  what is running. [DEVELOPER.md](DEVELOPER.md) says where to change what. The [README](../README.md) begins with a one-screen guide.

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
| Import: times written as Unix seconds or with a zone were put on the form's clock; two-digit years became the year 26; another instrument's prices were stored under the chosen name | V13 |
| The 95% range of an outcome that spans several days was too narrow | V13 |
| Account rules: an answer could stand beside settings it was not calculated for; a rule set could be saved over another without a word | V13 |
| A sentence of the assistant that turned an answer round ("more than 50%" for 48.6%, a loss as a gain) was marked as found in the results | V13 |
| A result titled "no commission" after it was run at $1 a contract | V13 |
| Offline mode let ten pages reach their providers | V13 |
| A question typed while the assistant's state was unknown went to the older notebook | V13 |

Defects that V14 itself had brought in and that the reviews found are repaired and not listed here; [The independent reviews](#the-independent-reviews) says
how many. The exact list, with the rule by which each is recognised in a stored result, is `backend/strata/plan/affected.py`.

## Which old results to run again

You do not have to work it out. Open **Library**, then **Check the numbers**, and press the first button. It runs again those that a correction or changed
prices can have altered, leaves the old records as they are, and shows the difference in days and dollars. Until then every older result says on its
own page why it may have changed, or that no known mistake reaches it.

Bring in again: futures files whose times were Unix numbers, carried a zone, had two-digit years, or were written day first. The stored bars cannot show it.
Look once at the commission and payout of each saved account rule set: V13 took a decimal comma ("0,70") for $70.

## How the figures were checked

- **Strata 13 against Strata 14 on the same invented market:** all 17 questions with known answers give the same counts and the same dollars. One range is wider on
  purpose. Six of eight further futures questions are identical; two now leave out, by name, the days whose bars end early.
- **Two calculations of everything**, written separately: 4,000 random futures runs and 1,500 studies agree; 60,000 random option positions; 1,975 option trades
  against plain arithmetic written only for the check: none differ.
- **By hand:** a futures file of five made-up days, 1,955 bars, was worked out on paper first. Every figure of eleven questions on it matches and is a
  permanent test.
- **Account rules:** 81,990 random accounts against a simulator written by the reviewer; 2 differ, both where two trades share a minute, and are explained.
- **The fast calculation** gives the same complete records as the slow one for 38 kinds of plan (‹identity›), and 21 deliberate mistakes in it are all noticed.
- **Saved results:** 2,660 questions asked again on 75 invented markets that keep changing: no wrong one was handed back as current.
- **Comparison pages:** 248,852 figures recomputed separately, none different.

## Speed

‹speed table›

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

‹reviews›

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

‹open›

## Your choices

Defaults were kept wherever a choice is economic. Those worth knowing:

- An exit priced beyond a spread's width is marked, not capped. A stop waits for a trade in every leg.
- A range is given only from 10 trading days with a trade (futures) and 15 days at all.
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

‹tests›

## The application and the way back

‹app›
