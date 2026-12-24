# V14 status (checkpoint, kept short)

**Window:** ends Thursday 2026-12-24 13:00 Pacific. Final checks start 12:00, done by 12:40. Check the clock first.
**Where:** branch `v14` in `~/Coding/strata`, from V13 `bd0d948`. Local commits only: no push, no PR. Last update: 03:55.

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
| Check the numbers; the lab takes questions again beside its closed record | done |
| Independent review of the merged change: 98 findings | seven branches repair them (`v14-options2`, `-futures2`, `-saved2`, `-compare`, `-practice3`, `-offline3`, `-assistant2`), due 05:30, then read and merged one at a time |
| Mac application: `macos/build.sh --candidate` makes a `Strata 14.app` that leaves the installed one alone | code merged; the candidate itself is still to be built and tried |
| `docs/V14_REPORT.md` | still to be written |

**Last full suites:** V13 untouched: backend 4,926 passed, 1 failed (a date-dependent test), browser 164 passed. V14 at 02:41: backend 6,329 passed,
2 failed (repaired since). The browser tests of replaced pages are rewritten; the whole browser suite has not run since.

**Next:** merge the seven branches; a second, smaller review of what changed since; whole suites from a frozen copy; speed again on a quiet Mac; walk
journeys A to H; from noon the full suites on one revision, the candidate app, the report.

**To resume:** `git log --oneline -20`, `git worktree list`, `git branch --no-merged v14`, then the table above.
