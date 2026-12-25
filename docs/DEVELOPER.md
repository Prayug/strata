# Developer map

Where each thing lives, how to change the common ones, how to trace a wrong number, and why some things are the way they are.
Every path here is checked by `backend/tests/test_v14_docs.py`, so a file that moves makes that test fail.

## The way of a question

1. **A plan.** Everything that is calculated is a small JSON object: `backend/strata/plan/schema.py` for shares and options,
   `backend/strata/futures/types.py` for futures. A ready question (`backend/strata/plan/starters.py`), a form
   (`frontend/src/app/futures/forms.ts`), a changed result (`frontend/src/app/plan/edit.ts`) and Claude Code
   (`backend/strata/mcp_server.py`) all end in one.
2. **One door.** `backend/strata/plan/toolkit.py` reads the plan, refuses what cannot be answered, looks for the same calculation among the
   stored results, and otherwise hands it to a worker process (`backend/strata/plan/worker.py`, `backend/strata/plan/jobs.py`). What is running is
   told to every page through `backend/strata/plan/work.py`.
3. **Two calculations.** The first one gives the figures, the second one is written separately and must agree, or the result is
   stored as *withheld*:

   | Kind | First | Second | What compares them |
   |---|---|---|---|
   | study | `backend/strata/plan/study.py` | `backend/strata/plan/recheck.py` | `backend/strata/plan/agree.py` |
   | options backtest | `backend/strata/plan/backtest.py` on `backend/strata/engine/` | `backend/strata/plan/audit.py` | the same |
   | futures study | `backend/strata/futures/studies.py` | `backend/strata/futures/studies_ref.py` | `backend/strata/futures/run.py` |
   | futures backtest | `backend/strata/futures/engine.py` | `backend/strata/futures/engine_ref.py` | the same |
   | account answer | `backend/strata/account/simulate.py` | the reference in its tests | `backend/tests/test_v14_account.py` |

4. **A record** is written once into `<data>/plan_results` and never changed. Its id holds the plan, the version of the data and a
   fingerprint of the code. `backend/strata/plan/library.py` reads records for the pages, `backend/strata/plan/affected.py` says which later
   corrections can change them.
5. **Words.** Titles and conclusions come from the plan and the figures, never from the question:
   `backend/strata/plan/words.py`, `backend/strata/futures/words.py`, `backend/strata/api/lab_words.py`.

## The pages

`frontend/src/main.tsx` holds the routes, `frontend/src/app/nav.ts` the sidebar. New code goes into `frontend/src/app/<capability>`, never into a folder
named after a version; `frontend/src/pages` holds the specialist tools and older parts still in use.

| Page | Folder | Server |
|---|---|---|
| Ask | `frontend/src/app/Home.tsx`, `frontend/src/app/AskBox.tsx`, `frontend/src/app/who.ts` | `backend/strata/api/ask_api.py`, `backend/strata/api/plan_api.py` |
| a result, a trade, a day | `frontend/src/app/result` | `backend/strata/api/lib_api.py` |
| Compare | `frontend/src/app/compare` | `backend/strata/plan/sidebyside.py` (backtests), `together.py` (questions of how often) |
| Check the numbers: earlier answers and known ones, calculated again | `frontend/src/app/recheck` | `backend/strata/plan/checkup.py`, `drift.py` (what differs between two results of one plan), `known_answers.json` |
| Follow an answer forward: frozen today, judged only on later days | `frontend/src/app/follow` | `backend/strata/plan/follow.py`; its record is that of the forward tests, `backend/strata/research/forward.py` (append-only, chained) |
| Library | `frontend/src/app/library` | `backend/strata/plan/library.py` |
| Futures | `frontend/src/app/futures` | `backend/strata/api/futures_api.py`, `backend/strata/futures/web.py` |
| Practice | `frontend/src/app/practice` | `backend/strata/api/practice_api.py`, `backend/strata/practice` |
| Account rules | `frontend/src/app/account` | `backend/strata/api/account_api.py`, `backend/strata/account` |
| Lab findings | `frontend/src/app/lab` | `backend/strata/api/lab_api.py`, `backend/strata/lab`; `backend/strata/own_lab.py` (your own record beside a closed one) |
| Settings | `frontend/src/app/settings` | `backend/strata/api/settings.py` |
| Data | `frontend/src/app/data` | `backend/strata/data` (`rows.py`: how the rows and dates of a file are read; nothing is stored before the page has shown them) |

One place for each of these: numbers, dates and clocks as text `frontend/src/pages/v12/format.ts`; chart colours `frontend/src/pages/v12/theme.ts`; what is
chosen on a page and kept in its address `frontend/src/app/choice.ts`; where Strata reopens `frontend/src/app/place.ts`; colours, type and spacing
`frontend/src/app/app.css`; buttons, fields and notes `frontend/src/app/controls.css`; one session's chart `frontend/src/app/charts/DayChart.tsx`; a number
as it is typed `frontend/src/lib/typed.ts`; how old a result is, in words `frontend/src/app/stale.ts`; what a page says when a plan is refused
`backend/strata/api/refusals.py` (the assistant's tools keep their own words); writing a record so that two programs cannot both do it
`backend/strata/core/place.py`; a full disk `backend/strata/core/disk.py`.

## Common changes, step by step

**Add or change a figure of a backtest.** Work it out in `figures()` of `backend/strata/plan/backtest.py`. Work it out again, by other means, in
`backend/strata/plan/audit.py` (its `_summary` and the checks beside it). Say it in `backend/strata/plan/insight.py`; show it in
`frontend/src/app/result/BacktestBody.tsx`. If stored results would now read differently, see *Correct a calculation*.

**Add a field to a plan.** In this order, because each step is what notices a mistake in the one before:
1. `backend/strata/plan/schema.py`: the field, with a default that means what plans without it meant. Old records are read with it.
2. `backend/strata/plan/validate.py`: what is refused, in a sentence that says what to do; `backend/strata/api/refusals.py`: the same for a page.
3. `backend/strata/plan/render.py`: how it is read back in English. A field that is not read back does not exist for the person asking.
4. The first calculation, then the second (table above), without sharing code between them.
5. `backend/strata/plan/guide.py`, so that Claude Code knows it; `docs/MCP.md` if a tool changes.
6. `frontend/src/app/plan/edit.ts`: one entry gives it a box in *Change and run again*, its words in "what changed" and a unit test.

**Correct a calculation.** Raise `ENGINE_VERSION` in `backend/strata/config.py` and write one line of its history there. Add an entry to `FIXES` in
`backend/strata/plan/affected.py` that decides from a stored record whether the correction can change it: *yes*, *no*, or *cannot be told*. Old records
keep their figures and get that sentence. Never rewrite them.

**Add a page.** A folder in `frontend/src/app`, a lazy route in `frontend/src/main.tsx`, a line in `frontend/src/app/nav.ts`. Keep what is chosen in the address (`choice.ts`), so
that Back, a link and reopening all work without more code.

## A result looks wrong, or two disagree

1. **Which code and which data?** At the foot of the result, *How it was calculated* shows the engine, the code's fingerprint, the data's version and
   what changed since its parent. Two results with the same plan and different ids differ in one of these.
2. **Withheld?** The page names the first place where the calculations differ. The record's `check.differences` holds all of them
   (`backend/.venv/bin/python -m strata.plan show ID` prints it). A difference is a defect in one of the two: find out which from the stored bars, not by
   changing one until they agree.
3. **One trade.** Open it: the page gives each leg's recorded trade, its age, the slippage and the reason for the exit. The same bars:
   `backend/.venv/bin/strata --help` lists the commands that print them. Compare by hand with the recorded price nearest before the moment.
4. **A study's day.** `GET /api/lib/results/{id}/moves` gives what the price did on each day beside what was counted.
5. **Faster than it should be?** The same plan on the same data and code is answered from its record. "Run it again" on a changed file makes a new one.

## Rules that keep the numbers honest

- **The two calculations share no code** beyond the plan, the calendar and the stored bars. A helper used by both can be wrong in both. The one
  exception is `backend/strata/core/ladder.py`, which says whether a strike is missing from the store: that is a fact about the stored bars, and
  two copies of it had judged one day differently. Each calculation still chooses its strike by itself, and `backend/tests/test_v15_ladder.py` holds the rule
  to ladders worked out by hand, and to what a made-up exchange really lists after downloads and questions put together at random: where both
  calculations ask one rule, the check of the one by the other cannot find an error of the rule.
- **Nothing in `backend/strata/lab` is edited in passing**: every evaluation it stores carries a hash over all its files, and one changed comment makes all of
  them look like the work of other code. Words for its pages live in `backend/strata/api/lab_words.py`.
- **A file that cannot change a figure** is named in `NOT_CALCULATION` in `backend/strata/plan/worker.py`. Every other file of the calculation packages changes the
  fingerprint, and a running server then refuses to calculate until it is restarted.
- **What is not known is said**: a price that was not recorded, a bar that holds both levels, a strike not listed at that moment. It is refused or counted
  apart, never filled in.
- **A holdout is spent once**, by a person, from its page. No test, script or assistant may do it.

## Tests

| Command | What it covers | Time |
|---|---|---|
| `cd frontend && pnpm unit` | formats, plan edits, addresses, clocks, lists, the reveal of a practice day | 3 s |
| `cd frontend && pnpm typecheck` | types | 5 s |
| `cd backend && .venv/bin/python -m pytest` | all of the server and both calculations, without a network | about 10 min |
| `cd frontend && pnpm build && pnpm e2e` | the built pages in a browser against a small store with known answers | about 10 min |
| `python3 macos/lifecycle_test.py` | the Mac application on a test copy (needs a screen) | about 10 min |

While working on one thing run its own file: `backend/tests/test_v14_words.py` for titles, `backend/tests/test_v14_sidebyside.py` for comparisons, and so on. A test
that never failed proves nothing: before trusting a new one, put the mistake back and see it noticed.

## Decisions

| Decision | Why |
|---|---|
| A plan, not a question, names a result | a run changed from no commission to $1 kept the title "no commission" |
| A question is never passed to another assistant on its own | when the chosen one could not be reached, a question went to the older notebook and looked answered; now the page keeps the text and asks |
| Studies compare rules on the days they disagreed | two rules judged on the same days are not two samples |
| A day a rule sat out counts as $0; a day it could not trade is left out | choosing not to trade is part of a strategy, a missing price is not |
| Practice sends only the bars up to the decision | a later bar that reaches the page can be seen in a tool, a scale or a tooltip |
| No new library for unit tests | Vite and Node were already there; `frontend/unit.mjs` is 40 lines |
| The older tools share one look and were not rewritten | they are used seldom, and their calculations are covered by their own tests |
