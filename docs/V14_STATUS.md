# V14 status (checkpoint, kept short)

**Window:** ends Thursday 2026-12-24 13:00 Pacific. Final checks start 12:00, done by 12:40. Check the clock first.
**Where:** branch `v14` in `~/Coding/strata`, from V13 `bd0d948`. Local commits only: no push, no PR. Last update: 02:05.

**This is not the Mac V13 ran on** (that was an Apple M5; this is an M1, 8 GB). There is no `data/`, no installed Strata.app, no lab record and no
futures sample here, so nothing can be checked against the owner's records. All checks use an invented market made by a script.

**Rules in force:** no data providers, no paid calls, no keychain, no push; holdouts untouched. Never edit `backend/strata/lab/`.

| Part | State |
|---|---|
| New frame, Ask, Library, results, trades, comparison, Futures, Account rules, Lab findings, Settings, Data; one look for the older tools | done |
| Practice (hidden sessions), start to review | done |
| Corrections: saved results, options, futures, offline, assistant (engine 7.3.0) | all branches merged and read |
| Speed (2.5 to 7 times faster on the same work) | merged; 38 plan shapes give the same output with and without it |
| Mac application: `macos/build.sh --candidate` makes a `Strata 14.app` that leaves the installed one alone | code merged; the candidate itself is still to be built and tried |
| Unit tests of the pages (95), README owner guide, developer map, link test | done |
| `docs/V14_REPORT.md` | still to be written |

**Last full suites:** V13 untouched: backend 4,926 passed, 1 failed (a date-dependent test), browser 164 passed. V14: every part touched was run
after its merge; the whole suites on one revision are being run now.

**Next:** bring the browser tests that describe V13's pages up to date; one independent review of the merged change; walk journeys A to H; measure speed
again on the merged code; from noon the full suites on one revision, the candidate app, the report.

**To resume:** `git log --oneline -20`, `git worktree list`, then the table above. The helpers' branches (`v14-*`) are all merged.
