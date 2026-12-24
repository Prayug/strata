# V14 status (checkpoint, kept short)

**Window:** ends Thursday 2026-12-24 13:00 Pacific. Final checks start 12:00, done by 12:40. Check the clock first.
**Where:** branch `v14` in `~/Coding/strata`, from V13 `bd0d948`. Local commits only: no push, no PR. Last update: 08:00.

**This is not the Mac V13 ran on** (that was an Apple M5; this is an M1, 8 GB). There is no `data/`, no installed Strata.app, no lab record and no
futures sample here, and Claude Code is not signed in, so nothing can be checked against the owner's records and no real Claude question can be asked.
All checks use an invented market made by a script. The page *Check the numbers* does the comparison with one click where the data is.

**Rules in force:** no data providers, no paid calls, no keychain, no push; holdouts untouched. Never edit `backend/strata/lab/`.

| Part | State |
|---|---|
| New frame, Ask, Library, results, trades, comparison, Futures, Account rules, Lab findings, Settings, Data; one look for the older tools | done |
| Practice (hidden sessions), start to review | done |
| Corrections: saved results, options, futures, offline, assistant (engine 7.3.0) | merged and read |
| Speed (2.5 to 7 times faster on the same work) | merged; 38 plan shapes give the same output with and without it |
| Check the numbers; the lab takes questions again beside its closed record; follow an answer forward | done |
| First independent review: 98 findings | all seven repair branches merged by 05:17; what became of each is in the report |
| Second, smaller review of what changed since (four reviewers) | 67 findings. Repaired until 08:15 on `v14-futures3`, `v14-saved3`, `v14-numbers3`, `v14-journeys3`, each by the one who found them; to be read, tested and merged in that order |
| Third review, of the newest 1,300 lines | 15 findings; 13 repaired on `v14`. Open until the numbers branch is in: an account "wiped out" once a day is left out of the figures (`plan/compare.py as_compared`), and the picker that reads only the newest 80 results (`compare/Picker.tsx`) |
| A made-up market to try everything on (`scripts/made_up_market.py`, `docs/MAC_APP.md`) | done; the application was opened on it in a rehearsal |
| Mac application: `macos/build.sh --candidate` makes a `Strata 14.app` that leaves the installed one alone | rehearsed: builds, valid signature, both kinds of Mac; starts cold, tries out the made-up market, and keeps to itself beside a running Strata 13 (`macos/lifecycle_test.py`) |
| `docs/V14_REPORT.md` | being written |

**Last full suites:** V13 untouched: backend 4,926 passed, 1 failed (a date-dependent test), browser 164 passed. V14 at 02:41: backend 6,329 passed,
2 failed (repaired). V14 at 04:25: browser 197 of 209 passed, 6 failed (outdated tests, repaired), 6 did not run. The whole backend suite on `63d8d45`
(05:34, frozen copy): one failure, an outdated test, repaired in `185f3d5`. The whole browser suite on `2162a75` (06:28, frozen copy): 211 of 220 passed,
one failed (a test that did not wait; repaired and run again with the 8 behind it: 13 of 13).

**Next:** repairs from the second review; whole suites from a frozen copy; the lifecycle tests of the Mac application; speed again on a quiet Mac;
journeys A to H; from noon the full suites on one revision, the candidate application, the report.

**To resume:** `git log --oneline -20`, `git worktree list`, `git branch --no-merged v14`, then the table above.
