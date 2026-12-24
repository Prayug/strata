# V14 status (checkpoint, kept short)

**Window:** ends Thursday 2026-12-24 13:00 Pacific. Final checks start 12:00, done by 12:40. Check the clock first.
**Where:** branch `v14` in `~/Coding/strata`, from V13 `bd0d948`. Local commits only: no push, no PR. Last update: 00:25.

**This is not the Mac V13 ran on** (that was an Apple M5; this is an M1, 8 GB). There is no `data/`, no installed Strata.app, no lab record and no
futures sample here, so nothing can be checked against the owner's records. All checks use an invented market made by a script.

**Rules in force:** no data providers, no paid calls, no keychain, no push; holdouts untouched. Never edit `backend/strata/lab/`.

| Part | State |
|---|---|
| New frame, Ask, Library, results, trades, comparison, Futures, Account rules, Lab, Settings; one look for the older tools | done, in `v14` |
| Practice (hidden sessions) | pages and first half of the server in `v14`; review and account answer on branch `v14-practice`, to be merged |
| Saved results: identity, staleness, CSV, engine 7.3.0 | branch `worktree-agent-a53a5da9eff2ec163`, to be merged first |
| Options, futures, offline + Mac app, assistant + conversation page | branches `v14-options`, `v14-futures`, `v14-offline`, `v14-assistant`, to be reviewed and merged in this order |
| Speed | patches ready (`v14_speed_*.patch`, measured 2.5 to 7 times faster, 38 plan shapes identical); apply after `v14-options` |
| Unit tests of the pages (76), tests of words, moves, what-if (44) | done |
| README owner guide, developer map, link test | done; `docs/V14_REPORT.md` still to be written |

**Last full suites:** V13 untouched: backend 4,926 passed, 1 failed (a date-dependent test), browser 164 passed. V14: only the parts touched, not yet the whole.

**Next:** merge the branches with their tests; apply the speed patches; clean unused code and switch on `noUnusedLocals`; walk journeys A to H; full suites
on one revision from noon; build and test the candidate app; report.

**To resume:** `git log --oneline -20`, `git worktree list`, then the table above. Work left behind by helpers is only on their branches.
