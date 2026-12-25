# Strata

Strata answers questions about past markets, on your own Mac: how often something happened, what a strategy would have made
after costs, and whether an account would have survived it. Every figure is calculated twice from stored market records and is
withheld when the two calculations disagree. Strata places no orders, connects to no broker and predicts nothing.

## Using the Mac app

Open **Strata** from Spotlight, the Dock or the Finder. It starts its own engine, opens where you left off, and stops what it
started when you quit.

| In the sidebar | What it is for |
|---|---|
| **Ask** | Type a question, or pick a ready one and change its numbers. The ready ones, and plain futures questions such as "always short NQ at 9:30, 40 point target, 20 point stop", need no assistant |
| **Library** | Everything calculated before: studies, backtests, conversations, practice sets |
| **Futures** | Which level came first, how the sessions differ, breakouts, and one trade a day on index futures |
| **Practice** | Decide on a hidden past session, watch it unfold, then see whether your picks beat a coin flip |
| **Account rules** | Would these trades have survived a balance, a profit target and a drawdown limit |
| **Lab findings** | Ideas the research laboratory tried, how each one ended and why |
| **All tools** | The specialist pages: strategy builder, option chain, optimiser, replay and the rest |

**Reading an answer.** The first sentence says what happened, with its count and what it is out of. The second compares it with
doing something simple, such as always guessing up. A line underneath says when chance alone would often give the same. Click any
day or trade to see its chart. **Change and run again** runs the same thing with one number different and says what changed;
**Compare with** puts several side by side; **Check against account rules** takes a backtest to that page. **Follow it forward** freezes
the idea today and judges it only on trading days that have not happened yet (*Forward tests* in *All tools* shows where each one stands).

**When something is missing.** A page says what is not there and has the button for it. **Data** shows what is stored and gets more
(some of it free). On a Mac without prices you can first open an invented market and try everything on it ([how](docs/MAC_APP.md#a-made-up-market-to-try-strata-out)).
**Futures** can load a sample of one quarter with one click. **Settings** says which assistant answers and what
each one costs. A result marked *out of date* is kept as it was; the note says why, and **Run it again** makes a new one beside it. **Check
the numbers** (in *All tools*, or from the Library) does that for all of them at once and names the days and trades that came out differently.

**Your things.** Results, conversations and practice sets are files in the data folder named at the bottom of Settings. One copy of
Strata uses a data folder at a time; a second one waits and says which copy has it. More about the application, its updates and
going back to an earlier one: [docs/MAC_APP.md](docs/MAC_APP.md).

## Working on the code

Python 3.12, Node 20 or later and `pnpm`.

```bash
scripts/setup.sh       # once: Python packages, interface packages, database, free market data (a few MB)
scripts/dev.sh         # engine on :8765, interface on :5199
```

**Where to change something, and how to trace a wrong number: [docs/DEVELOPER.md](docs/DEVELOPER.md).** Read it first: it names the
one place for each thing and the tests that notice a mistake there.

| Document | What it holds |
|---|---|
| [docs/DEVELOPER.md](docs/DEVELOPER.md) | the map of the code, common changes step by step, decisions and their reasons |
| [docs/PLAN_CALCULATION.md](docs/PLAN_CALCULATION.md), [docs/PLAN_BACKTEST.md](docs/PLAN_BACKTEST.md) | how a study and an options backtest are calculated and checked |
| [docs/FUTURES.md](docs/FUTURES.md), [docs/ACCOUNT.md](docs/ACCOUNT.md), [docs/PRACTICE.md](docs/PRACTICE.md), [docs/LAB.md](docs/LAB.md) | futures, account rules, practice sessions, the research laboratory |
| [docs/MCP.md](docs/MCP.md) | the research tools Claude Code is given |
| [docs/MAC_APP.md](docs/MAC_APP.md) | the Mac application |
| [docs/REFERENCE.md](docs/REFERENCE.md) | the specialist tools, the rule language, the engine's assumptions, commands, tests, known limits |
| [docs/V14_REPORT.md](docs/V14_REPORT.md) | version 14: what changed, what was measured, what is open |
| [docs/V15_KNOWN_ANSWERS.md](docs/V15_KNOWN_ANSWERS.md) | version 15: the 17 questions of *Check the numbers* worked out again, and the five answers that moved |
| [docs/HISTORY.md](docs/HISTORY.md) | what versions 3 to 13 changed, as written then |

## Sections that moved

This page used to hold them; links to them still land here.

- <a id="contents"></a><a id="quick-start"></a>[Quick start](docs/REFERENCE.md#quick-start) · <a id="first-five-minutes"></a>[First five minutes](docs/HISTORY.md#first-five-minutes) · <a id="four-research-modes"></a>[Four research modes](docs/REFERENCE.md#four-research-modes) · <a id="ai-strategy-lab"></a>[AI Strategy Lab](docs/REFERENCE.md#ai-strategy-lab) · <a id="market-data"></a>[Market data](docs/REFERENCE.md#market-data) · <a id="rules-and-the-expression-language"></a>[Rules and the expression language](docs/REFERENCE.md#rules-and-the-expression-language)
- <a id="engine-assumptions-read-this"></a>[Engine assumptions](docs/REFERENCE.md#engine-assumptions-read-this) · <a id="optimisation--overfitting-controls"></a>[Optimisation and overfitting controls](docs/REFERENCE.md#optimisation--overfitting-controls) · <a id="rest-api-cli--python-strategies"></a>[REST API, CLI and Python strategies](docs/REFERENCE.md#rest-api-cli--python-strategies) · <a id="testing--validation"></a>[Testing and validation](docs/REFERENCE.md#testing--validation) · <a id="project-layout"></a>[Project layout](docs/REFERENCE.md#project-layout) · <a id="known-limitations"></a>[Known limitations](docs/REFERENCE.md#known-limitations)
- <a id="what-v13-changes"></a>[What V13 changed](docs/HISTORY.md#what-v13-changes) · <a id="what-v121-changes"></a>[V12.1](docs/HISTORY.md#what-v121-changes) · <a id="what-v12-changes"></a>[V12](docs/HISTORY.md#what-v12-changes) · <a id="what-v11-changes"></a>[V11](docs/HISTORY.md#what-v11-changes) · <a id="what-v10-changes"></a>[V10](docs/HISTORY.md#what-v10-changes) · <a id="what-v9-adds"></a>[V9](docs/HISTORY.md#what-v9-adds) · <a id="what-v8-adds"></a>[V8](docs/HISTORY.md#what-v8-adds) · <a id="what-v7-adds"></a>[V7](docs/HISTORY.md#what-v7-adds) · <a id="what-v6-adds"></a>[V6](docs/HISTORY.md#what-v6-adds) · <a id="what-v5-adds"></a>[V5](docs/HISTORY.md#what-v5-adds) · <a id="what-v4-adds"></a>[V4](docs/HISTORY.md#what-v4-adds) · <a id="what-v3-adds"></a>[V3](docs/HISTORY.md#what-v3-adds)
- <a id="where-the-data-stands"></a>[Where the data stands](docs/HISTORY.md#where-the-data-stands) · <a id="what-is-still-out-of-reach"></a>[What is still out of reach](docs/HISTORY.md#what-is-still-out-of-reach) · <a id="unattended-collection"></a>[Unattended collection](docs/HISTORY.md#unattended-collection)
