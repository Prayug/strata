# V14 status (checkpoint, kept short)

**Window:** ends Thursday 2026-12-24 13:00 Pacific. Final checks start 12:00, done by 12:40. Check the clock first.

**Where:** branch `v14` in `~/Coding/strata`, based on V13 `bd0d948` (app 13.0, engine 7.2.4). Local commits only: no push, no PR.

**This is not the Mac V13 ran on.** V13 lived on an Apple M5; this is an M1 with 8 GB. Here there was only a fresh clone: no `data/`,
no installed Strata.app, no database, no conversations, no lab record, no futures sample. Nothing here can touch the owner's records,
and nothing here can be checked against them. Any newer unpushed work on the other Mac is not in this branch.

**Rules in force:** no data providers, no paid calls, no keychain, no push; holdouts untouched. Claude only through the app's own route, and only
if the plan covers it.

**How to work:** Python `backend/.venv` (made here), frontend `corepack pnpm`. A synthetic market for tests is made by a script
(985 SPY/QQQ sessions, 483 sessions of option trades, 67 NQ/ES trade dates). It is invented data, never market history.

| what | state |
|---|---|
| V13 baseline on this Mac | running |
| investigation of the owner's listed defects | running (eight read-only helpers) |

**Next:** read the findings, rank by harm, fix wrong-answer defects first.
