# V14 status (checkpoint, kept short)

**Window:** ends Thursday 2026-12-24 13:00 Pacific. Final checks start 12:00, done by 12:40. Check the clock first.
**Where:** branch `v14` in `~/Coding/strata`, from V13 `bd0d948`. Local commits only: no push, no PR. Last update: 12:15, everything below is finished.

**This is not the Mac V13 ran on** (that was an Apple M5; this is an M1, 8 GB). There is no `data/`, no installed Strata.app, no lab record and no
futures sample here, and Claude Code is not signed in, so nothing can be checked against the owner's records and no real Claude question can be asked.
All checks use an invented market made by a script. The page *Check the numbers* does the comparison with one click where the data is.

**Rules in force:** no data providers, no paid calls, no keychain, no push; holdouts untouched. Never edit `backend/strata/lab/`: the lab stamps its evaluations with a hash of
that folder (one line was changed on the first evening, so that its runs are not listed among the application's).

| Part | State |
|---|---|
| New frame, Ask, Library, results, trades, comparison, Futures, Account rules, Lab findings, Settings, Data; one look for the older tools | done |
| Practice (hidden sessions), start to review | done |
| Corrections: saved results, options, futures, offline, assistant (engine 7.3.0) | done |
| Speed (1.8 to 5 times faster on the same work, table in the report) | done; 38 of 38 plan shapes give the same output with and without it on the final code |
| Check the numbers; the lab takes questions again beside its closed record; follow an answer forward | done |
| Three independent reviews: 98, 67 and 15 findings | all repaired and merged; what became of them is in the report |
| Fourth reading, by two readers on `1ec32b5`: 24 findings, 10 of them small | all repaired, `bdda392` to `c2223d4` |
| Fifth reading: one reader on the repairs of the fourth (`c2223d4`): 6 findings, 1 of them small | all repaired, `e913cc9` and the commit after it |
| A made-up market to try everything on (`scripts/made_up_market.py`, `docs/MAC_APP.md`) | done |
| Mac application: `macos/build.sh --candidate` makes a `Strata 14.app` that leaves the installed one alone | done: `release/Strata 14.app` (not in git, made from `e26c19e` at 12:08), beside a folder `Made-up market`, a note and two pictures; opened and tried on copies of libraries |
| `docs/V14_REPORT.md` | done |

**Last full suites:** V13 untouched: backend 4,926 passed, 1 failed (a date-dependent test), browser 164 passed. V14 `9091fec` (08:10 to 08:24): the whole
backend suite, one failure, a real one (the saved state of an open position), repaired in `1ec32b5`. V14 `1ec32b5` (08:27): the whole browser suite, 223 of 224;
the last one expected words that had been improved, corrected in `67ec4b1`.

V14 `c2223d4` (09:56): the whole backend suite, 7 of 8,036 failed; all seven expected words or figures corrected on purpose the same morning, corrected in `e913cc9`.
V14 `245260b` (10:35 to 10:50): the whole backend suite, 7,760 passed, none failed, 298 skipped (they need the owner's data or live providers).
V14 `7e38cc1` (10:30): the whole browser suite, 219 of 226; one test read a page before its charts were drawn and stopped its file, corrected in `529915f`, 14 of 14 since.

V14 `24c3870` (11:10) and `d89030d` (11:44): the whole browser suite, 226 of 226 each; `76fe219` (12:02), the last change of a page: 227 of 227. Mac application, 70 scenarios: 69 passed, the last one's expectation corrected in `a024e09`
(it fails in V13 too on this Mac). Page logic 197 of 197. The fast calculation against the slow one: 38 of 38 plan shapes the same.

**Next, only on the Mac with the data:** open Strata 14 there, *Library*, *Check the numbers*, first button; then the 17 known questions on the same page. With a signed-in
Claude Code: the questions A to H of the brief through the real assistant, which was never possible here. After that the open points of the report.

**To resume:** `git log --oneline -20`, `git worktree list`, `git branch --no-merged v14`, then the table above.
