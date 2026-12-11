# Strata — options research terminal

Strata is a local research platform for options strategies. You can describe a strategy or a
market question in plain English, or build it visually; a deterministic Python engine runs it
on **real historical market data** and reports what happened, with the assumptions and data
limits stated next to every number.

> **Real data first.** A fresh install downloads free, real market history (no account
> needed). Simulated prices are never used as a default and never substituted when real data
> is missing. If a request cannot be answered with the data on disk, Strata says exactly what
> is missing instead.

---

## Contents
- [Quick start](#quick-start)
- [What V13 changes](#what-v13-changes)
- [What V12.1 changes](#what-v121-changes)
- [What V12 changes](#what-v12-changes)
- [What V11 changes](#what-v11-changes)
- [What V10 changes](#what-v10-changes)
- [What V9 adds](#what-v9-adds)
- [What V8 adds](#what-v8-adds)
- [What V7 adds](#what-v7-adds)
- [What V6 adds](#what-v6-adds)
- [What V5 adds](#what-v5-adds)
- [What V4 adds](#what-v4-adds)
- [What V3 adds](#what-v3-adds)
- [Four research modes](#four-research-modes)
- [AI Strategy Lab](#ai-strategy-lab)
- [Market data](#market-data)
- [Rules and the expression language](#rules-and-the-expression-language)
- [Engine assumptions](#engine-assumptions-read-this)
- [Optimisation & overfitting controls](#optimisation--overfitting-controls)
- [REST API, CLI & Python strategies](#rest-api-cli--python-strategies)
- [Testing & validation](#testing--validation)
- [Project layout](#project-layout)
- [Known limitations](#known-limitations)

## Quick start

Requirements: Python 3.11+ (3.12 tested), Node 20+ (22 tested), `npm` or `pnpm`. `uv` is used if present.

```bash
scripts/setup.sh     # venv + backend, frontend deps, database, free real market data (a few MB)
scripts/dev.sh       # API on :8765, UI on :5199
```
Open http://localhost:5199. API docs are at http://localhost:8765/docs.

On a Mac, after `setup.sh`, Strata can be an ordinary application instead:

```bash
macos/build.sh --install     # once: builds Strata.app from macos/ (about half a minute) and puts it in /Applications
```
From then on open **Strata** from Spotlight, the Dock or the Finder. It starts the engine by itself, waits until it
answers and shows the site in a window of its own; quitting it stops what it started. `scripts/dev.sh` is then only for
working on Strata's own code. See [What V12.1 changes](#what-v121-changes).

`setup.sh` downloads daily history since 1993 and recent intraday bars for SPY, QQQ and IWM,
plus VIX, from Yahoo Finance and Cboe. To add real option chains (free, about 350 MB for five
years of SPY):

```bash
backend/.venv/bin/strata fetch SPY --options              # end-of-day chains, last five years
backend/.venv/bin/strata fetch SPY --options --years 2015-2025
```

Docker: `docker compose up --build` serves the API and built UI on http://localhost:8000 and
runs the same free download on first start (`STRATA_SKIP_FETCH=1` to skip it). The port is
published on this computer only (`127.0.0.1`); `STRATA_PUBLISH=127.0.0.1:8010` in `.env` moves it
when 8000 is taken. **Run one copy at a time on a data folder.** A copy on the computer and a copy
in a container cannot share one database, so the second one to start goes on standby: it shows
which copy holds the folder and where to open it, saves nothing, and continues by itself about 20
seconds after the other stops. Rebuild the image after pulling a new version
(`docker compose up --build -d`): an old container keeps serving the old application.

### First five minutes
The app opens on one question box with the newest research under it; **Library** lists every stored result and
**Tools** opens the specialist pages. Their sidebar is three workflows: **Explore** (ask, patterns, knowledge base), **Build** (strategy IDE,
visual builder) and **Validate** (backtests, forward validation, experiment registry). *Simple* shows the
main path through each; *Advanced* adds the specialist tools. The calculations are the same in both.

1. Ask on the first page. A first run is offered the free download and four questions the stored data can already answer. Ask *"How often does SPY rise 1% after a 3% down day?"* The
   lab shows how it read the question, checks coverage, runs it, and opens a report: the
   frequency with its confidence interval, the baseline on all sessions, a calendar of every
   qualifying session, and the robustness checks. With Claude Code chosen to answer
   ([What V12 changes](#what-v12-changes)), the question opens a conversation instead, and the follow-ups below are
   asked there.
2. Follow up in the same notebook: *"Compare that with 2% and 4% down days"*, *"What time of
   day does it usually hit the target?"*, *"Show every qualifying historical session"*.
3. *"Test ATM 0DTE calls on those days using historical option trade prices."* The lab finds
   the qualifying sessions on underlying data first, downloads option trade bars only for those
   sessions and the contracts they could select, and reports how many signals could actually be
   executed. Then *"Compare the results with 7DTE calls"*, *"Include commissions and conservative
   slippage"*, *"Show me every skipped signal and why"*, *"Export the complete research report"*.
4. **Pin** two results and open **Compare**; click any day in the calendar to replay it with the
   option contract's own prints underneath; press `?` for the keyboard shortcuts.
5. **Market Explorer**, **Strategy Builder**, **Backtests** and **Data** remain for working
   by hand. Everything the lab runs appears there too.

## What V13 changes
V13 adds futures, an account-rule simulator and a research laboratory, makes stored results permanent and self-describing,
and corrects what two audits, two adversarial reviews, two rounds of simulated users (ten, then eleven
held-out ones), two independent recalculations, a final walk through every page on a copy of the owner's data and an independent re-check of the last fixes found wrong:
293 defects, 257 corrected (36 of them in part), 35 not, 1 judged designed behaviour. Several corrections change what an options backtest reports; the engine is now **7.2.4**
(`backend/strata/config.py`, whose history comment lists every correction that changes a result, 7.2.0 to 7.2.4). The full account is [docs/V13_REPORT.md](docs/V13_REPORT.md); every defect,
its correction, its test and its effect on stored results is in [docs/V13_AUDIT.md](docs/V13_AUDIT.md); the evidence is in
`docs/v13_evidence/` (see its README).

What you can now do:

- **Ask with tools that calculate.** The assistant has 19 tools ([docs/MCP.md](docs/MCP.md)): futures plans go through
  `run_study`, `run_backtest` and `run_backtests`; `account_simulate`, `account_pass_rate` and `account_monte_carlo` follow
  accounts under rules; `lab` runs and reads the research laboratory. Every answer carries the address of its page.
- **Results that are reused and never rewritten.** The same question on the same data and code is answered from the stored
  record (an options backtest: 10-12 s before, 0.06 s now), also when it is asked again from a page ("Change and run again",
  "Run it again"): the page opens the stored result and says the question was already answered. A stored record is never replaced: running it again stores a
  new record beside it, because the engine version, the data's version and a fingerprint of the calculation code are part
  of a result's id. When read, every result says whether a later correction can change its figures: "out of date" in the
  library, one plain sentence per correction and "Run it again" on its page (`stale`, worked out in
  `backend/strata/plan/affected.py`). Older engine runs carry `notices` (for example a maximum drawdown that left out the
  fall from the starting capital: 50 of 152 runs).
- **Futures** (/futures, [docs/FUTURES.md](docs/FUTURES.md)): studies of price paths and sessions, and backtests with stops,
  targets, ticks, commissions and a daily loss limit, on NQ, ES, RTY, YM and their micros; each result calculated twice and
  given figures only when the two agree; three ready plans (two studies and one simulated trade a day) can be run from the Futures page itself, without the assistant. The stored bars are a **sample**: delayed bars collected once on 2026-12-11 from a
  public chart service that Strata never fetches itself, 67 trade dates of the front contract (2026-09-10 to 2026-12-11).
  Micros are priced from their mini's bars. A futures account that reaches zero says when it was wiped out ("wiped out on
  10 Dec 2026 ... $50,000 to -$1,147"), marks the trades after it, and says the starting balance was the default and that
  margin is not modelled. Deep history is your own purchase, imported on the Futures page or with `strata futures import`.
- **The account-rule simulator** (/account, [docs/ACCOUNT.md](docs/ACCOUNT.md)): would a backtest's trades have survived a
  balance, a profit target, a static or trailing drawdown and a daily loss limit? One account, the pass rate over every
  start day (with its bounds), and Monte Carlo accounts. With no profit target the answer is survival ("survived to the end
  of the data: X of N"), with no pass rate and no interval. All simulations on recorded trades.
- **The Discover page and the research record** (/discover, [docs/LAB.md](docs/LAB.md)): the laboratory runs strategy ideas on
  SPY, QQQ and IWM shares under a fixed protocol (development 2016-2021, validation 2022-2024, a holdout 2025-2026 that can
  be spent once, from this page only) and records every configuration. Tonight's programme: 168 hypothesis families,
  18,944 configurations, 190 findings in the registry: 2 Exploratory, 40 Inconclusive, 148 Rejected; the Discover page
  lists 177 after merging repeats (1, 33, 143); no holdout spent. This merged record can be read but not added to: the page
  says so at the top, with what to do to ask questions of your own, and a finding's "Run it again" is disabled with the
  reason. Options findings are given in dollars per trade, not basis points. No convincing edge was found
  ([report](docs/v13_evidence/lab/RESEARCH_REPORT.md)).
- **Pages:** one navigation frame (8 items); a home page that says what this data folder holds; "Change and run again" shows
  every number of the plan as a field; "Ask about this" from a result page; per-group tables on grouped studies; each trade
  row says what closed it; a not-found page instead of a developer error. An older result shows one line by level ("affected":
  a named correction may change it; "may change (new data)": no correction applies, but sessions were stored after it;
  "older": made with an earlier engine, no named correction applies), with the reasons behind "What changed". A result run
  again shows its main figures beside the earlier one's. Started in offline mode (`STRATA_OFFLINE=1`), the Data page's
  provider check sends no request and says it was not checked.
- **Units on measures that are not percents.** A measure the plan scales (basis points, dollars per $10,000, points) is
  printed with its unit and never with "%"; a stored record is restated when read, never rewritten.
- **The Mac application** (version 13.0): the engine, its workers and the tool server refuse to calculate when the code on
  disk changed after they started, and the window offers a restart; a failed update puts the copy back and says which step
  failed; a missing data disk is said in words; "Install the Research Tools" adds the MCP package; a failed interface build
  can be tried again.

What changes in an options backtest (re-run a stored one to see it; the old record stays):

- **A strike must be listed near where it was asked for.** An at-the-money, percent or fixed strike is the listed strike
  nearest the target only when it lies within half the ladder's usual (median) spacing; otherwise the moment is skipped
  with the reason "a nearer strike may exist that is not stored". Before, a gap in the stored ladder was filled with a far
  strike and the audit agreed (SPY 2025-03-31 09:35: SPY at 548.69, the 550 traded as at the money; 21 of 28 stored plan
  backtests in a copy of the library hold that one trade and now say so). Known cost: on ladders mixing $0.50 and $1
  rungs a listed strike can be refused (IWM 2024-03-01).
- **Settlement at the close.** An option expiring that day is settled against the official close rounded to the cent (a
  float32 close of 687.01001 had paid a $0.01 settlement as worthless), and the audit no longer withholds a correct run
  whose waiting exit reached the closing minute.
- **Targets and stops on recorded prices.** Every price-based exit (target, stop, trailing stop, stages, a threshold on the
  position's profit) is checked on the recorded prices before slippage, against the entry at recorded prices; slippage
  and commissions are charged on the fills only. Before, a short spread entered at 0.08 that was down 25% could count as
  down 100% after slippage, so stops fired early and targets late. The same plan at other costs now has the same exits.
  A stored result with a target or stop and non-zero slippage is marked out of date.
- **Late exits are reported as late.** A price exit still waits until every leg has a trade at most five minutes old, but
  the trade now says when the level was reached, when it was carried out and which leg it waited for ("stop reached at
  13:43 ..., carried out 11 minutes later: the 575 put had not traded"), and the result counts such exits. Never "at the
  planned time" again for those.
- **Engine 7.2.4 (the second review).** Sizing by the loss at the stop counts the slippage of the entry and of the exit at
  the stop (before, more slippage bought a credit position more units: a $600 budget bought 75/100/300 units at 0/1/3 cents,
  now 75/50/30); a late exit keeps the first minute each rule was met and names every leg it waited for; a target or stop met
  on the legs' last known prices and never carried out is recorded and counted. A stored backtest sized by the loss at the
  stop with slippage is marked out of date.
- **Faster, with the same trades.** Minutes on which no rule can act skip the rule phases, and a session's option chain is
  built without two sorts (commit 31281de): one backtest about 7.8 s instead of 10.8 s in a fresh process, 32 of 32 real
  plans identical; `STRATA_ENGINE_PLAIN_LOOP=1` turns it off.
- Also: the age of a price is measured from the start of its bar; a skipped strike that was never downloaded has its own
  reason; a backtest with no costs says so in its headline; an end-of-day or modeled backtest is audited against its own
  kind of price instead of being always withheld; the average slippage per option share is reported in cents.

Statistics: chance figures of overlapping trades are worked out on per-session sums; studies whose outcome spans several
sessions get block ranges (three times the window) and no z-test; small counts get the exact test; comparisons of up to
12 backtests are Holm-adjusted. On synthetic data where nothing is there, the old ranges missed 46-53% of the time, the
new ones 4-6%.

Not done, and stated where it applies: dividends on shares held in a position are not paid (the amount is stated);
the single options backtest still takes about 6-8 s against a 3-5 s target, and 100 configurations about 7.5 minutes on two
workers against 30-60 s; the options research ran on the engine before tonight's corrections and is provisional. The full
list is section 3 of [docs/V13_REPORT.md](docs/V13_REPORT.md); decisions left to you are its section 13. 
## What V12.1 changes
V12.1 adds no research feature and changes no calculation. It makes Strata open like any other Mac application: no
terminal, no commands, no server to start by hand. What was checked, and what was not, is listed at the end of this
section.

- **Strata.app** (`macos/`, built and installed by `macos/build.sh --install`). A small native application: about 3,300
  lines of Swift on AppKit and the system's own web view, with no framework and nothing downloaded. The engine and the
  interface are the ones in this folder, unchanged, and so are the data folder, the database, the stored keys and the
  Claude sign-in. The application itself keeps a log, a note of the engine it started, its window's size and zoom, the
  folder chosen with Locate, and the small preferences the pages keep for themselves (the last view chosen, for one),
  which its window holds apart from any browser's; it keeps no research data. Opened
  from Spotlight, the Dock or the Finder, it looks for an engine that already serves this copy's data folder and uses
  it; if there is none it starts one (`strata serve` on 127.0.0.1, port 8765, or the first free one of 8865 to 8874 when
  another program holds 8765), waits until it answers, and shows the site in a window of its own. No terminal window
  opens. While the engine starts, and when it cannot start, the window says so in words, with Try Again, View Logs,
  Copy Diagnostics, Quit and (when Strata's folder was moved) Locate; a blank page is never shown. A wait that lasts a
  minute gets View Logs, Copy Diagnostics and Quit next to its spinner. An engine that has been starting for three
  minutes is still waited for, and the window then offers Start Again as well. These waits count the time the Mac is
  awake, not the time it sleeps. After a restart or an update the window shows the page it showed before.
  Opening the application again while it runs brings the first one forward; opening it again while it is still closing
  starts Strata again. Closing the window leaves Strata running; Quit ends it.
- **One engine on a data folder.** A server now takes a lock in its data folder when it starts
  (`strata/core/single.py`) and a second `strata serve` on the same folder says which process holds it and ends (exit
  code 4) instead of starting. The application never starts an engine while one holds the folder: an engine started
  from a terminal (`scripts/dev.sh`) is used as it is, and the application neither stops nor restarts it; when that
  engine stops, the application starts its own a few seconds later. An answer on a port is believed only when the
  process it names is this user's and is the one listening there; that holds for the application's own engine too, so
  a program that takes the port first and answers in the engine's name is not shown. What the application signals is only the process it
  started itself (recognised by its id and its start time), the process group that one leads, and the processes found
  under it. An engine that ended by itself is started again, at most three times in five minutes; after that the window
  says so and waits for Try Again. Its own engine found alive but silent is waited for, for three minutes; after 45
  seconds the window offers Start Again, which stops it and starts a new one. A terminal's server that was started
  before the interface was built has no pages to show, and the window says how to go on.
- **Started without a shell.** A program opened from the Finder gets no shell profile: its PATH is the system's four
  folders, so `~/.local/bin/claude`, Homebrew and Node are not on it. The application gives what it starts the user's
  identity, the locale, the temporary folder and the shell's name, a PATH that adds `~/.local/bin`, Homebrew's folders,
  pnpm's, Volta's and the newest nvm Node, and Strata's own switches; the git commands of Check for Updates also get
  the SSH agent's socket. Nothing else of its own environment is passed on. Strata looks for Claude Code on that PATH and then in
  the usual places, so the program is found however Strata was started; "Claude Code program" under Settings names it
  by hand when it lives somewhere else. For the same reason a setting that exists only in a shell profile (an
  `export STRATA_DATA_DIR=…` or a key exported there) does not reach an engine the application starts. What the
  engine reads by itself, this folder's `.env` and the Keychain, it reads however it is started. The Data page names
  the data folder in use.
- **Claude Code without set-up.** The V12 integration is unchanged, apart from what is new here and one fault in it
  that was corrected after the first push (see *After the first push* below). The choice "Answer with Claude Code" is
  a stored setting, so it is made once; each question starts the program with Strata's tool server named on its
  command line, so no MCP command is typed and no environment variable is set. New in V12.1: when the program reports
  that it is not signed in, the page says so and offers **Sign in to Claude**, which opens Claude Code's own sign-in
  (`claude auth login`) in a Terminal window. That sign-in is the one place a terminal window appears, and only on that
  button: signing in is a conversation between Claude Code and the browser, and Strata does not see what is entered.
  The message for a plan's usage limit is V12's and unchanged: the page says that the limit is reached, gives the time
  the program names for the reset, and asks again only when its owner does. Nothing is retried in the background and
  no limit is worked around.
- **The Strata menu.** Open Strata, Restart Strata, Check Connection Status…, Check Historical Data Status…, View
  Diagnostic Logs…, Check for Updates…, Settings… and Quit Strata. The two status items open the new **Status** page
  (`/status`): the engine and who started it, Claude Code, which market-data keys are stored (never the keys), the last
  check of the Alpaca account's data access, the collector, what the stored data holds, and what happens when Strata is
  closed. *View Diagnostic Logs* shows the application's log and the engine's, with stored keys, anything shaped like a
  key or a token, e-mail addresses and query strings removed and the home folder and the user's name written as `~`
  and `(user)`; *Copy Diagnostics* puts the same text on the clipboard. When the full report cannot be produced (the
  Python side does not run), a short form is shown and copied instead and says so: it is cleaned by shape only, so read
  it before passing it on. The log files themselves (`~/Library/Logs/Strata/`) are not cleaned.
- **Check for Updates** compares four things: this copy with the branch it follows on GitHub (a `git fetch`; no file
  changes), the running engine with the code on disk, the built interface with its sources, and the application with
  its own sources. *Update* is offered only when it is safe by every test: on the main branch, following the repository
  the application was built from, strictly behind it, with no edited file. It stops the engine, fast-forwards, installs
  what changed, builds the interface and starts Strata again; it never merges and never overwrites an edited file. Two
  updates of one copy cannot run at once, and an application opened while an update runs (one started in a terminal,
  say) waits for it before it starts anything. *Rebuild the Application* builds the application again and swaps it in
  after it has closed.
- **Closing, and collecting data while Strata is closed.** The collector runs inside the engine, once after each market
  close, so it works only while the engine runs. By default Quit stops the engine: nothing runs in the background and
  nothing is collected until Strata is opened again. The Status page offers the other choice, *Keep collecting after I
  quit Strata*: Quit then closes the window and leaves the engine running, and the next opening finds it again. With
  the collector switched on and no choice made yet, the first Quit asks. Either way the engine ends at logout or a
  restart of the Mac, nothing starts it again by itself, and nothing is collected while the Mac sleeps. *Quit and Stop
  Background Collection* appears in the menu while the engine would stay. Quit asks before it ends an answer or a
  calculation that is still running.
- **Sleep, crashes and leftovers.** After the Mac wakes the application looks at the engine again. If the application
  is killed, the engine it started keeps running and is found again at the next opening. Before a new engine is
  started, the processes that a killed one left in its process group are ended when they run the same Python the
  engine ran: nothing older than that engine, no other program, and nothing at all from a note made before the Mac was
  last started (process numbers are given out anew after that). An engine that was killed before it first answered had
  not had its program noted yet; of its group, what is called Python is ended. An engine that is being stopped is asked
  first and given 20 seconds at Quit, 25 at a restart or an update and 8 when the Mac logs out (up to a minute and a
  half while it is still starting, unless its owner asked for another one or the Mac is logging out); then it and
  everything under it is ended by force.

**What was checked, and how.** No evaluation campaign, and one real question.

- *The application's life, scenario by scenario* (`macos/lifecycle_test.py`; it needs a Mac, builds test copies of the
  application under another name, and is not part of CI). 54 scenarios, all passing. 11 use the real engine on a
  throw-away data folder: a cold start, the saved research and the Status page, quit and reopen, a second copy, the
  engine killed, the application killed, an engine started in a terminal used and left alone, collecting while closed,
  a port taken by another program, Claude Code found without a shell, the diagnostics with planted credentials. 41 use
  a stand-in engine for what a real one does not do on request: deaf to a stop, slow to start, ending again and again,
  a stranger answering in its name, an update through a stand-in helper, the wake after sleep, the leftovers of a
  dead engine, a page asked for while the engine comes back, Quit while a load is being tried again, a page whose own
  process is ended, a page that answers a menu item only after Restart or Quit has begun, Back or Reload chosen before
  a busy page has answered or while a page is still on its way. One is for a folder that was moved and one for the
  build script. Every copy is opened the way the Finder opens one, with none of a shell's environment. For the last
  three of those and for the folder that was moved, thirteen faults were put into the window's code one at a time (among
  them: a page's process ending handled only while Strata runs, Back offered without a page, an earlier item's late
  answer acted on after a later one, Back undone by a late answer, Reload during a load left to the web view, the
  first copy's page kept after Locate), and a scenario failed for each.
- *The installed application.* `macos/build.sh --install` put Strata.app (under 2 MB) in /Applications; its signature
  verifies and Spotlight's index lists it as the one application named Strata. An earlier build of the same day,
  opened with an empty environment while a server started in a terminal was running, showed that server's pages in
  about a second, stayed one process at a second opening and, when it closed, left the server as it was.
- *The installed application on its own.* With the terminal's server stopped (on the owner's word), the final build was
  opened with an empty environment and started the engine itself on the real data folder: the engine answered after
  1.1 seconds and the page was shown 1.9 seconds after opening. The engine was the application's child, in a process
  group of its own. A second opening left one application and one engine. Asked to quit, the application stopped its
  engine within a second and the port was free; opened again, it started a new one. Looked at in a browser pointed at
  that engine: the Status page said that the Mac application had started it, Claude Code was signed in and both
  Alpaca keys were stored; the library listed 357 entries and a saved backtest opened with its figures. The
  collector's cycle for that day, which had come due while nothing was running, ran in that engine a minute after the
  application was opened and finished (the owner's own collector on the owner's settings, not a test).
- *The owner's research in the window* (a test copy of the application on the real data folder, joined to the engine
  that was running): the library listed all 356 stored entries, a saved backtest opened with its figures, and the
  Status page named the engine, Claude Code and its sign-in, the two stored Alpaca keys and the last data-access check.
- *A question through Claude Code*, asked twice. From an engine the application started itself, with the Finder's
  environment and a throw-away data folder, the program was found, was signed in and answered in 5.5 seconds. On the
  real data, "which symbols do I have stored daily prices for" was answered in 7.2 seconds, and every date in the
  answer agreed with the store's own coverage listing. The plan's usage read 18% before and after. The real question
  stored the choice "Answer with Claude Code" and added one conversation to the library.
- *Keys without `.env`*: an engine started by the application reported both Alpaca keys as stored, read from the
  Keychain.
- *Check for Updates* on this copy: the real comparison with GitHub ran (a fetch; no file changed) and found the copy
  level with GitHub's. *Update* itself was exercised only against stand-in repositories (the backend's tests) and
  through a stand-in helper (the application's scenarios): there was nothing to fetch from GitHub.
- *The ordinary suites*: 3,715 backend tests pass (273 opt-in ones are skipped), the type check and the build are
  clean, and the 81 browser tests pass in Chrome, 15 of them new.
- *After the first push*: GitHub's backend job failed once, in one test of V12's bridge to Claude Code: an ordinary
  turn was read as stopped. The job's log says no more than that. The cause given here was found by reading the code
  and reproduced on this Mac, and no other way to that result was found in the code. It does not depend on Linux, and
  it is not new in this version: the reader's two functions, and the steps by which a turn that ends without an error
  is stored and marked finished, are as the first V12 commit left them. The reader of a conversation read the stored
  turns first and looked afterwards at whether a turn was still being answered. A turn that was stored and marked
  finished between the two was written over as "The server restarted while this was being answered", and its answer
  was lost; or it was shown as running in a conversation that said it was not. With the code as pushed and no
  arrangement, 5 of 200 ordinary turns read in a tight loop came out wrong here (4 written over, 1 shown as running);
  with the correction, none of 300. What a conversation shows, and whether it says it is running, now rest on one look
  taken before the turns are read, and the reader writes a row that says "running" as stopped by a restart only when
  it is not the turn of this process's run for that conversation (the server's own stop writes a turn that it cuts
  off so, as before). A narrower case of the same kind, found by reading, is closed with it: a turn that could not be
  stored when it finished, and was then stored by the server's stop while a reader held its row, was written over in
  the same way. Tests arrange each order: the row written over, the narrower case, a stale "running" row shown, and a
  copy taken just before the turn finished. The pushed code was put back in three pieces, one at a time: each time
  the tests for that piece failed (the first two orders share a piece) and the others passed.

**Not checked, and known limits.**
- The keystrokes themselves (Command-Space, the name, Return), a double click in the Finder and a place in the Dock
  need the owner's hands and were not performed; the application was opened the way they open it.
- The installed application has no test channel: its pages were looked at in test copies built from the same sources
  and, for its own engine on the real data folder, in a browser pointed at that engine; its own window was not looked
  at beyond its log saying that the page was shown. No question was asked through that engine on the real data: the
  one real question went through the server that was then running in a terminal.
- Not exercised for real: the Mac sleeping (the application was sent the wake notification instead), logout, a restart
  of the Mac, the system's own dialogs, the Terminal window of the sign-in, an expired sign-in and a plan limit that
  is reached (the last two are shown from the program's recorded words).
- Built and tried on Apple silicon and macOS 26.5 only; the declared minimum, macOS 13, was not tried. The application
  is signed ad hoc and is not notarised: it is built on the Mac that runs it and is tied to this folder (Locate points
  it at another), so a copy carried to another Mac will not open there.
- Nothing starts the engine again after a logout or a restart of the Mac until Strata is opened.
- The window keeps the pages' small preferences apart from a browser's, so a view chosen in the browser is not the
  window's.
- The cleaning of the diagnostics also removes what merely looks like a key: ids shaped like UUIDs and commit ids.
- The engine's new code was not run on Linux here. The lock, the check for a process that has ended and was not
  collected, and the reading of a worker's processes from /proc are covered by tests that CI runs on Linux.
- A server started by an older copy of Strata, one without the lock, is recognised by its lease and its start time; a
  start time inside the hour that repeats when daylight saving ends can be read an hour off.
- One of the window's rare paths has no scenario of its own: the page's own process ending in the very instant in which
  the window is being emptied for a new load. What the window does then is the same few lines that the scenario for a
  page whose process is ended runs outside that instant.
- Three things were found by reading the code, were not measured, and are left as they are. When an engine that had
  been silent for half a minute answers again in the very moment Restart is chosen, the window can take it for running
  while it is being stopped, and a page item of the menu chosen then asks that engine for its page. A page item chosen
  between two tries of a page that fails to load makes the six tries run out sooner. And in the bridge to Claude Code,
  the first event of a turn and most of the steps that finish it are not guarded (the check of its figures and the
  marking of its steps before the write; the error event, the printed line, the final copy of the turn and its "done"
  event after it): if one of them raised an unexpected error, the turn would never be marked finished, and its
  conversation would stay busy (and count against the limit of answers at once) until Strata is restarted.

## What V12 changes
V12 adds no new kind of calculation. It makes the research V11's tools already do usable from the website: a question
typed in the browser is answered by Claude Code through Strata's own tools, every stored result opens as a page that can
be explored, and backtests are compared side by side. It also corrects how a backtest closes positions, and every trade
now says how its exit was really made. There is no evaluation campaign behind V12 and no report: what was checked, and
what was not, is listed at the end of this section.

- **Ask on the website, answered by Claude Code** (`strata/ai/claude_code.py`, `/api/ask`, the first page and `/c/<id>`).
  With the Claude Code program installed and signed in on this computer, press "Answer with Claude Code" on the first
  page once. A question is then handed to `claude -p`, the program's documented non-interactive mode, with Strata's local
  MCP server as its only tools, in an empty folder of its own. Strata never reads, stores or forwards a sign-in: the
  program uses its own, exactly as it does in a terminal, and each answer counts against your Claude plan like any other
  use of Claude Code (the page shows the plan's own usage figure when the program reports one). Nothing is billed by
  Strata and no API key is involved. The page shows the answer first, then the steps taken, how many of a batch of
  backtests have finished, the results stored so far, and a Stop button that ends the program and its tool server (an
  answer that was already complete when Stop was pressed stays an answer). Under an answer the page says how many of its
  figures were found in calculated results and names any that were not. An answer that made more than four results
  lists them as one table, each backtest under the name it was given, and offers the comparison they form: fifteen
  backtests that are five rules at three cost settings open as the five rules at one setting, because the comparison
  page recalculates other costs itself. A follow-up continues the same conversation. If the website's own process
  disappears while an answer is being written, the tool server notices within a few seconds and ends the Claude Code
  program, so an answer nobody can read any more stops using the plan. Without Claude Code the first page works as
  before. A request that changes something is refused when a page of another website sent it.
- **A research library** (`/library`, `/i/<id>`, `strata/plan/library.py`). Every stored result appears on its own, within
  about a second of being stored: those the website made, those Claude Code made over MCP from a terminal and plans run
  from the command line are read from the results folder, the older notebooks and runs from the application's database.
  Nothing is run again and no second format exists: the pages read the records the tools already write. The results of
  one conversation, or of one session of the tool server, form an investigation; results without that record are
  grouped by time. A result links to what it was built on and to what used it; search finds a result by its words or
  id.
- **Result pages** (`/r/<id>`). The answer first, then what supports it. A study: the figure with its sample size, the
  comparison with the baseline, year by year and by weekday, the spread of a value, and the list of sessions behind the
  figure, each opening that session's price chart. A backtest: net and gross profit, the account at the start and the
  end, commissions and slippage, win rate, the largest losses, the account curve, drawdown, the spread of trade
  results, months and years, and every trade. A trade opens with the underlying's chart, the option's chart, the
  entry and exit marked on both, the position, why it was opened, and how it was closed.
- **Comparisons** (`/compare?ids=...`, `strata/plan/compare.py`). Account curves over one another, the figures side by
  side, months, the spread of trades, and the effect of other commission and slippage settings without running anything
  again. Strategies are switched on and off. The sessions every strategy traded are kept apart from each strategy's own
  full history, and whether one strategy did better than another is answered by a paired test over the sessions both
  traded, never by one strategy's own test. The sessions that made the difference are listed, and each opens that
  session's one-minute chart with both strategies' entries and exits marked. Where two strategies had the same result
  on every session they share, the page says that their lines lie on one another.
- **What to be careful about, in plain English** (`strata/plan/insight.py`). For a backtest, each where it applies:
  whether the profit survives its costs, what is left without the best trade and without the best three, how much of
  the profit the best 1%, 5% and 10% of trades made, each year, the size of the sample, what the market itself did over
  the period, how often chance alone would give such an average, how the exits were made when some were not on time,
  and that the result is for one setting of the rule. A study gets the same for its sample, its baseline and its years.
  No finding calls a profitable backtest an edge.
- **Several backtests at once** (`run_backtests`, `compare_results`). Before, each backtest of a comparison was its own
  tool call, and every slippage setting ran the strategy again. Now distinct plans run side by side (three at a time
  on a computer with 16 GB), and other commission and slippage settings are recalculated from the stored trades when
  costs cannot change which trades are taken or when they are closed.
- **How a position is closed** (engine 7.1.0, [docs/PLAN_BACKTEST.md](docs/PLAN_BACKTEST.md)). Every trade records one of
  five things: closed at the planned time at a trade of that minute; closed at the price of an older trade (at the
  planned time from a trade up to five minutes old, or at the session's close from the last trades of that session);
  closed later than planned, at newly recorded trades; settled at expiration; or no exit price (such a position is left
  out of every figure and counted). A delayed exit is never shown as on time. A contract is never sold at an old print
  on its own expiration day: an exit that was still waiting there ends in the settlement. An at-the-money strike is the
  nearest *listed* strike. Settlement uses the underlying's official close. Sessions that closed early follow a policy
  the plan names (`early_close`). Expirations are no longer limited to seven days: which expirations the recorded
  trades hold is read from the store, and a plan is priced from them wherever they are stored. A session on which the
  expiration the plan asks for is not stored, or had not traded by the entry time, gives no trade: the nearest other
  expiration is never traded in its place (a 10-day plan is not run on 7-day contracts), and a check after the run
  confirms every leg's expiration. A plan that trades only at the close is priced from the end-of-day quotes instead
  when the trades of its expirations are stored on fewer than half of its period's sessions and the quotes cover more
  of them. The tools an assistant is given list every trade with its kind of exit.
- **Missing prices are named, never filled in.** A backtest whose trades were held through a contract and session that
  was never downloaded is withheld, with the count. Its page offers to fetch exactly those from the data provider and
  run the plan again (`strata fill-result <id>` does the same); nothing is downloaded until asked, and no theoretical
  price or other contract is put in its place. The new result is a new record that names the one it was run again
  from, and each page leads to the other. When the prices are stored but the plan was not run again (the run failed, or
  they arrived another way), the page offers to run it again. One fetch runs for a result at a time, and a fetch that
  is stopped keeps, and says, what it had stored by then.

**What was checked, and how.** No evaluation campaign: the owner's own three questions, asked once each through the
website on a copy of the data folder, answered by the Claude Code program installed on this computer (it reported the
model claude-opus-5-5), with the pages driven in Chrome by `frontend/e2e-real/` (an opt-in test that never runs in CI and
refuses the application's own data folder).

- *The first-candle question*: answered on the page in 22 seconds (26 in the owner's terminal). 1,386 of 2,721 sessions
  (50.9%); always guessing "up" was right on 53.9%.
- *The options backtest*, asked as a follow-up in the same conversation: 37 seconds (42 in the terminal). 707 trades,
  a loss of $2,190.80 after $8,360.80 of costs.
- *The five strategies at three slippage settings*: 2 minutes 15 seconds (7 minutes 13 in the terminal, where each
  backtest was a call of its own). One tool call ran the 15 backtests; the page counted them as they finished and
  listed each result as it was stored; the answer's 61 figures were all found in calculated results.
- *Against the owner's saved calculations.* The 16 backtests of those two answers were compared trade by trade with the
  ones the owner's terminal session had stored before the execution corrections: on every session the saved runs covered
  (706, 709 or 36 of them, by strategy) each trade is the same contract with the same result to the cent. The only
  difference is the session of 7 December 2026, stored since. What the corrections changed in these results is what each
  trade says about its exit: of strategy A's 707 exits, 680 were made at a trade of the planned minute and 27 at a trade
  one to five minutes old; the every-day strategies have one to three exits each that were made later than planned and
  are now labelled so.
- *Stop* ended a running answer and left no tool server behind.
- *A follow-up that needed no new calculation*, asked in the same conversation after an interrupted answer, was
  answered in 5 seconds from the earlier results; its 7 figures were all found in them.
- *Missing prices*: two backtests withheld for 7 and 13 missing contract-days had exactly those fetched from Alpaca (6
  and 9 requests) into the copy and were run again from their pages. The first gave a result (247 trades) that names the
  result it was run again from. (For these two fetches the test's server read the provider's key from the operating
  system's credential store, where the application keeps it: an opt-in switch of the test.) The second stayed withheld: the independent check disagreed with the engine about one
  trade, an exit that waited on the contract's expiration day. The two had read the rule differently; it is now written
  down (the contract is settled, not sold at an old print), the check follows it, and the plan run again is confirmed
  (63 trades).
- *The pages*, on those real results: the backtest page's charts, its filters by outcome, by kind of exit and by month,
  a trade opened with both price charts and the next one; the comparison with a strategy switched off and on, both
  scopes, other costs recalculated, the sessions behind a difference and one of them opened; the conversation at 1,280
  and 800 pixels with nothing running off the side.
- *The ordinary suites*: 3,464 backend tests pass (273 opt-in ones are skipped), the type check and the build are clean,
  and the 62 browser tests pass in Chrome.

**Not checked, and known limits.**
- Answers through the website use the Claude plan's allowance like any other use of Claude Code; a comparison of
  fifteen backtests uses far more than one question.
- The older tool pages (Settings, Data and the specialist tools) keep their earlier layout.
- Not looked at in a browser on real results: a study that measures a value instead of how often, a position of
  several legs, and a position with no exit price.
- A position whose legs expire on different days, with an exit still waiting at the close of the earlier leg's last
  session while the later leg did not trade at all that session: the engine settles the one and carries the other to
  the next session, the independent check does not follow that case yet, and such a result is withheld.
- "auto" chooses between recorded trades and end-of-day quotes from the sessions of the plan's period, whatever its
  entry conditions; a plan that enters on few sessions can name its prices itself.
- A plan run again on unchanged data is the same result under the same id, so the record keeps only the latest
  conversation and batch name it was run in. (Since V13 the stored record is no longer replaced: an identical request is
  answered from it and noted in `<id>.asked.jsonl`.)
- A fetch of missing prices that is ended by force in the middle of a download was not exercised.
- Whether a result depends on its parameter choices is said as a caution; testing nearby settings means asking for
  those backtests.
- The opt-in comparison of studies with figures recorded for an earlier state of the market store
  (`STRATA_REGRESSION=studies`) fails where the store has grown since; it was not re-recorded.

## What V11 changes
V11 stops trying to read English with Strata's own code. A language model reads the request and writes a **research
plan** (one typed JSON object); Strata's tools check the plan, read it back in plain English, calculate it, check the
calculation independently and say how far the result was verified. The same tools are served to outside AI assistants by
a local MCP server. The full record, with the evaluation on sealed questions, is [docs/V11_REPORT.md](docs/V11_REPORT.md).

**What the evaluation found.** Six new authors wrote 138 conversations (222 turns) against V10's product brief, sealed
before any V11 code read one, and four arrangements answered all of them on one frozen copy of the code. On the 161
turns that ask for something Strata supports:

| | read correctly at the first attempt | research completed | answered a different question without saying so |
|---|---|---|---|
| V10's built-in rules | 11.8% | 16.1% | 20.5% |
| V10's local reader (granite3.3:8b) | 14.3% | 16.8% | 19.3% |
| the V11 tools driven by a small local model (qwen3:8b) | 6.2% | 9.9% | 8.7% |
| the V11 tools over MCP driven by Claude Opus 5.5 | 90.1% | 85.7% | 0 |

So the architecture works when the model is capable, and it does **not** work with the small local model, which read
fewer requests correctly than V10's rules. The hosted model *inside* the application was not evaluated: no provider key
is configured and no paid call was authorised, so that test is blocked and nothing stands in for it. The Claude figure
comes from Claude driving the MCP server's tools from outside the application, on the developer's plan (nothing billed;
about 17 to 21 cents a turn at list price). Everything changed after the evaluation is listed in the report and has
not been measured.

- **One representation, from the request to the number** (`strata/plan/`). A plan is a *study* (what the price did:
  conditions, a measure, an optional split or two or more groups kept apart) or a *backtest* (an options position opened
  and closed by fixed rules on recorded option prices). Every object refuses fields it does not define, so a part the
  language cannot say is refused with its place in the plan, never dropped. Every valid plan is read back in English by
  fixed rules, from the plan alone; no model writes that sentence.
- **Fourteen typed tools, and no tool that reads English** (`strata/plan/toolkit.py`): what is stored, the guide to
  writing a plan, check a plan, run a study, run a backtest, compare results, the sessions behind a figure, one
  session's bars, chart data, stored results, saved research, a backtest's trades. Plain JSON in and out; a failure
  names the place in the plan and the remedy.
- **Checked between the plan and the answer.** A study is calculated twice, by two independently written programs, and
  compared session by session. A backtest's entry moments are calculated twice, its compiled engine settings are read
  back and compared with the plan, and every trade is audited against the plan by separately written code, which reads
  the recorded option prices for a sample of up to 200 trades. A result whose checks disagree is **withheld**: no
  figure is given as the answer. ([docs/PLAN_CALCULATION.md](docs/PLAN_CALCULATION.md),
  [docs/PLAN_BACKTEST.md](docs/PLAN_BACKTEST.md))
- **A local MCP server** (`python -m strata.mcp_server`, [docs/MCP.md](docs/MCP.md)): the fourteen tools over standard
  input and output for Claude Code, Claude Desktop or any MCP client. It reads the market store, writes only its own
  folder of results, holds no provider credential, makes no network request, has no order or account code behind any
  tool, and runs each calculation in a worker with a time limit and a memory limit.
- **A research agent in the notebook** (`strata/ai/toolagent.py`): the chosen model drives the same tools. It asks one
  question when a request can mean two calculations, shows a plan and waits when it is unsure or when you changed a
  part, declines what cannot be calculated, and never states a number a tool did not return (a reply that does is not
  shown). Local models through Ollama cost nothing; a hosted model is called only under a spending limit you set, which
  defaults to none. The limit is counted in whole cents, and when the server's record of what was spent cannot be
  read, no hosted model is called. A stored limit that is not a finite number above zero counts as no limit, and a
  stored price that cannot be used never makes a model cheaper: the model is costed on the high side and Settings
  names it once a use of it is on record in the last 30 days. If a table of prices is stored and cannot be read at all, the amount spent cannot be worked out, and no
  hosted model is called until that setting is corrected or removed.
- **A plan can be written anywhere.** `python -m strata.plan guide | check | run` on the command line, "Import a plan"
  in the notebook, or `/api/plan/check` and `/api/plan/run`: every way in is validated and run by the same toolkit.
- **The earlier readers are kept, and were not grown.** With no model that can call tools, a message is read by the
  built-in rules as in V10 (Settings: `ai.engine`). No reader for a new kind of question was written. The files that
  read English changed to hand a message to the new agent, to withhold an answer whose second calculation disagrees, and
  to repair defects: those V10's audit found or its report left open and, after this evaluation, those the evaluation
  and the reviews of the corrections found.
- **V10's audit discrepancies were traced one by one**, and an answer whose second calculation disagrees is now withheld
  instead of shown.

## What V10 changes
V10 adds no feature. It set out to make Strata read what was typed and stop instead of answering a different question,
and measured how far it got on questions the developer had not written or seen. The full record, with the evaluation by
separate agents, is [docs/V10_REPORT.md](docs/V10_REPORT.md).

**It did not reach its targets.** On 147 held-out conversations (234 turns) written by separate agents and judged by
separate agents, 10.9% of supported turns were read correctly on the first attempt (target 90%), 18.3% counting one
clarification, and 23.4% ended with a different question answered without saying so (target under 2%). On the sets the
developer had seen the same readers score 302 of 338. An independent recalculation of 26 answers differed on 12. What
went wrong, what was fixed afterwards (unmeasured), and what this says about the approach are in the report. Read the
points below as what V10 does when it reads a message correctly, not as a claim that it usually does.

- **One typed description of the request, and one gate** (`strata/ai/intent.py`, `Agent.interpret`). Every time,
  percentage (with what it is a percentage of), dollar amount, count, expiration, delta, strike, weekday, ticker and year
  in the message must be held by the reading as the same kind of thing. "Out by 1245 PST" cannot become a 1,245% target:
  a clock held as a percentage stops the run. Where the words leave one way to place something it is placed and said;
  otherwise the reading is shown with what is wrong, or one question is asked whose answers are complete messages.
- **A simple question is answered at once; a complex one shows its reading first.** Two conditions, a second step, a
  set clock time, several exits, a sizing rule or several legs make a reading complex: it is shown as one sentence and
  waits for "Yes, run it" (Settings can turn this off). The ticker, each condition and the period of the sentence can be
  clicked and changed in place.
- **What the stored data cannot answer is declined, with the reason and the nearest request it can answer**: event
  calendars (Fed, CPI, earnings, expiration weeks), technical indicators other than VWAP, fills at the bid and ask,
  forecasts and advice, option tests before 2024-01-18.
- **More of how traders ask is read**: one price against a level with a time window ("opens above yesterday's high and
  trades back under it before the close"), gap fills, streaks, returns several sessions later, weekday comparisons as a
  share of days, the widest hour by range, times in four time zones, and many more wordings of exits, sizes and spreads.
- **Every answer says how far it was verified**: fully (a second calculation in SQL found the same sessions and
  figures; now also for relation, time-of-day, weekday and event questions), partly (for any options backtest: every
  entry price re-read from the raw option files and every total re-added), or not at all. A disagreement is shown in
  red above the answer.
- **Local models were measured, not assumed to help.** As a proposer of a checked rewrite when the built-in reader
  stops, five local models gave 53 accepted suggestions on 41 development turns, 14 of them right. The feature ships
  off. No hosted model was called.
- **A reply in your own words answers what is waiting.** "Yes", "looks right, go ahead" and "no, not what I meant" run
  or drop a waiting reading; "the first one" picks a choice; "40%" answers "what should the stop be?". "No, same trade as
  before, plus a stop" sets a misread trade aside and changes the trade before it. A research plan with several steps is
  shown as one sentence and waits like any other reading with several parts.
- **Found by using it, and by rehearsing the evaluation on development questions**: an empty page for fourteen seconds,
  a five-minute run that came back with a question, a spread shown as "calls", "put a stop on it" read as buying a put,
  "at 10:30, 20 delta" run as a comparison of two deltas, "noon pt" ignored as an exit time. All fixed; see the report.

Three defaults change: a time without a zone is New York time (was Pacific) unless you choose your zone in Settings; a
request with several parts waits for a go-ahead; an options test with no period runs on the stored option history.

## What V9 adds
V9 improves what exists rather than adding another workspace: the question reader, the checking of every answer, the
conversation, position sizing and the charts. The full record, with what was measured and what was not, is
[docs/V9_REPORT.md](docs/V9_REPORT.md).

- **A language model can read every message, and every part of its reading is checked** (`strata/ai/model_reader.py`).
  One reader for every provider (a hosted model or a local Ollama model) returns Strata's question language as JSON
  under a schema; each part quotes the message, numbers and clock times are re-read from the quoted words by the
  deterministic readers (the model's own numbers are never used), anything in the message no part holds is a clause
  not placed, and when the built-in reader reads the same sentence completely and differently, the user is asked.
  `llm.mode`: `rules` (built-in readers only), `model_first`, `rules_first`, or `auto` (rules first with a local model,
  model first with a hosted one). V6's tool-loop planner and V7's form planner are no longer on the request path.
  **Measured once on a set written before V9, it is far from the target:** 21 of 55 answerable messages read correctly
  with the local model (qwen3:8b) consulted second, 26 with it reading first, 19 without it, against a target of 90%;
  a fifth to a quarter were answered as a different question without saying so. Hosted models were not measured.
- **Every answer is recalculated independently** (`strata/research/reference.py`, `reference_options.py`, `verify.py`):
  a second calculation in DuckDB SQL on the stored files, written apart from the engines, checks each frequency,
  movement and agreement count, and re-prices simple option backtests trade by trade from the raw prints. The answer
  says "Recalculated independently ... the same 357 of 687 sessions" or names the sessions that differ. It found four
  calculation and definition errors, now fixed (see the report).
- **Position sizing in a trader's terms**: spend $500 a trade, buy one contract, risk $300 or 2% of the account (risk is
  the loss at the stop when there is one, the premium otherwise), start with $10,000, reinvest, stop for the day after
  losing $200; typed or set in the strategy sentence, run on the existing engine, and answered with the premium paid,
  the most each trade could lose, the loss the stop allowed and what was actually lost, kept apart.
- **A conversation about the result**: "what would you investigate next?" (suggestions from the result itself), "is
  there anything interesting about the losing trades?" (the group against the rest of the same result, with a
  permutation test and the number of things compared), questions about rows selected in the explore sheet, and a
  question that cannot be answered says why and offers the closest one that can, as a button, without running it.
- **Charts that answer the question**: the rest of the session after up and after down first candles, the spread of
  trade results, the question before and after a change, and a comparison table for a selected group.

## What V8 adds
V8 changes how Strata is used, not what it computes. The first screen is a question box; the answer comes first, in
plain words, with one picture chosen by the kind of question, and every number opens the days or trades behind it. The
full record is [docs/V8_REPORT.md](docs/V8_REPORT.md).

- **A question reader that accounts for every clause** (`strata/ai/semantics.py`): slang, typos and number words are
  normalised; instruments, conditions, outcomes, time anchors and clock times are tagged as composable pieces; a word
  that no piece claims stops the run with "I understood part of this ... but not ...". The older readers still read
  what it cannot, and what they drop is listed before anything runs.
- **One investigation per conversation** (`converse.py`, `agent_v8.py`): "use 15 min", "nah do qqq", "only when
  yesterday was red", "what if I bought calls instead?", "compare both", "undo". Each change is said in one line.
- **Answers first** (`answer.py`): headline, what happened, why it matters, what it cannot tell you, a few numbers,
  then Explore (the observations, with filters, selection and replay) and Technical details (intervals, tests, the full
  report). Statistics are worded correctly (a p-value is never "the chance it works"); baselines are measured, not 50%.
- **Strategies as editable sentences**, with changes said before they run; **explanations from the run's own trades**
  ("explain this like I'm new to options", "why did the option lose value if SPY went up?"), with illustrations marked
  as such; **data limits in plain words** (`/api/v8/scope/{symbol}`).

**Measured on sentences nobody tuned on** (sealed set, scored once): 37 of 52 questions read correctly, 4 asked back,
11 read wrongly without saying so; conversation context kept 16 of 16. A set written after the fixes that followed:
19 of 28 correct, 7 asked, 2 silent. No independent usability tester was available. Interface: `/` and `/ask/:id`;
the V7 workspace is at `/lab`.

## What V7 adds
V7 adds no architecture. V6 ended with real history on disk, now 89.1 million one-minute option trade bars for SPY,
QQQ and IWM (718 sessions each, 2024-01-18 to 2026-11-25). V7 is about working on it: asking in sentences,
seeing what the data can and cannot price, checking fills, and saying plainly what was not measured. The full
record, with every figure and the acceptance runs, is [docs/V7_REPORT.md](docs/V7_REPORT.md).

**What was measured, and what is still blocked**

| | Status on 2026-11-26 |
| --- | --- |
| Strategies and comparisons from sentences, on the stored history | run through the application for all three symbols (the report's acceptance section) |
| Sentences nobody tuned the readers on | **about one in two read correctly.** On 34 sealed sentences the built-in readers got 16 right and answered a different question without saying so on 9; with a small local model cross-checking, 2 or 3 |
| Execution on individual trades | measured on Alpaca's trade tape: the first print after each decision moves results a few percent either way |
| Historical bid/ask | **BLOCKED: no Databento key.** The adapter and its cost check exist and have never run against the live service |
| Hosted language models | **BLOCKED: no key.** Only two local models (Ollama) were measured |
| An edge | none found. No tested configuration is distinguishable from zero once the number tried is counted |

**The desk.** The lab is one screen: a command line, the reading of the sentence as a ticket (what was said,
what was assumed, what could not be represented, and any open question with one-click answers), the stages on
one line, a workbench (overview, tear sheet, trades, replay, fills, execution check, statistics) and the log.

**From one sentence**
- *"Buy ATM SPY 0DTE calls at the open after a 1% down day, exit at 3:55 PM Eastern or when SPY has risen 1%"*
  compiles to a strategy whose rule can be read as an expression. New in the language: minutes held after the
  fill, several entries a session, partial exits, another symbol's own levels (`QQQ.opening_range_high(30)`),
  exact expiration dates. A clause inside an exit statement is an exit and is never also an entry condition.
- *"Compare entry times from 9:30 to 11:00 in 15-minute increments, prior-day declines from 0.5% to 3%, 0DTE versus
  1DTE, and several profit targets"* is one bounded grid (252 configurations; more than 300 is refused whole, never
  trimmed). It is read as a map: every cell with its trades, coverage, earlier and later halves, the most stable
  region beside the highest cell, and the best cell's p-value after counting the cells.
- *"How often does SPY's first 9:30 candle predict its overall day?"* is two directions and how often they agree:
  the whole session (which contains the candle) and the rest of it (which is all that was still unknown).
- *"no I meant 6:30a, PST"* is a correction: a value on its own replaces the one thing it can replace, and when
  it could replace two, nothing is changed and both are named.

**What a run can be held to**
- **Readiness per signal.** A session with some option data is not a session the strategy can trade. Each signal
  is taken through the engine's own checks (expiration stored, contract stored, a print inside the entry window,
  the exit covered); what is missing is fetched for those sessions only, and a leg is filled with the contract it
  asked for or not at all.
- **Every fill against its stored bar.** The Fills tab and its CSV list each fill with the print it used and the
  bar that print came from, read back from the store.
- **The first print after the decision.** `Execution` (or `strata hires`) fills the same decisions on Alpaca's
  individual trades, with latency, trade conditions, size and two exit policies. A print is still not a quote.
- **Replay on stored observations.** The underlying's stored candles and one contract's stored trade bars, the
  trade over them, a cursor through both, and "only what was known". A minute without a print has no bar.
- **The tear sheet** puts first what decides whether the rest means anything: trades taken, what could be
  priced, net after costs, the interval on the average and its p-value after the search, drawdown, concentration,
  worse fills, and the same position without the signal. It also checks the account's own net result against the
  sum of its trades and says so when they differ.
- **Forward validation is incremental.** The account is stored after every sealed session and an evaluation runs
  only the sessions since; a revision of stored data produces a reconciliation record and changes nothing sealed.

**Data.** The collector continues a downloaded archive with the same contracts (verified from an empty
directory: bar for bar identical to the archive) and collects sessions it missed. The stored strike range follows a
gap at the open and nothing later. Historical bid/ask needs a Databento key: `Data > Readiness > Historical bid
and ask` runs the free checks, asks Databento for the price of a small sample, and downloads it only under a
budget you type.

**A local model.** With Ollama selected in Settings, a small model reads the request through a form of typed
fields (it writes no expression and has no field for a price or a result), and its reading is compared with the
built-in one: a difference is asked before anything runs. Nothing leaves the machine.

```bash
backend/.venv/bin/strata bench --dataset       # each workload in a fresh process on the stored history
backend/.venv/bin/strata hires <run id>        # the same decisions on individual trades
backend/.venv/bin/strata access databento      # free checks, then the price of a sample (exit 2 = no key)
```

On the stored history a full-period single-leg backtest (718 sessions) takes about 9 seconds, 100 configurations
36 seconds, a replay session 0.15 seconds (`benchmarks/dataset_latest.json`; the report has the table and what
was changed to get there).

## What V6 adds
V6 adds no data framework. It answers one question, on real observations: **can the strategy this
project started from be backtested, and if not, what exactly is in the way?** Then it fixes what an
audit of the forward record, the engine, the statistics and the reader found.

> *Buy ATM SPY 0DTE calls at 6:30 AM Pacific, targeting a 1% increase in SPY, only on days when SPY
> fell at least 3% the previous trading day.*

### Where the data stands
The software could always run this strategy. What was missing was **observed intraday option
prices for the sessions it trades on**. On 2026-11-25 a free Alpaca paper key was connected, the
access test was run with it, and the history it serves was downloaded and checked. Counted from the
files on the development machine afterwards (`Data > Readiness`, `strata usecase`,
`strata bars-audit SPY`, `strata options-audit SPY`):

| Stored for SPY | Sessions | Period | Good for |
| --- | --- | --- | --- |
| Daily bars (Yahoo) | 8,515 | 1993-01-29 to 2026-11-25 | the signal (which days qualify) |
| 1-minute bars, consolidated tape (Alpaca) | 2,741 (2,740 whole) | 2016-01-04 to 2026-11-25 | intraday entries and exits of the underlying |
| End-of-day option chains, bid/ask | 1,495 | 2020-01-02 to 2025-12-12 | positions entered and exited at the close; whether a 0DTE contract was listed. **Never** an intraday fill |
| 1-minute option **trade bars** (Alpaca) | 718 (711 whole, 7 the provider holds only in part) | 2024-01-18 to 2026-11-25 | intraday option backtests on observed trades. No bid/ask |
| Intraday option bid/ask | 0 whole, 1 partial | 2020-03-06 09:30 to 12:00 (a vendor's public sample) | one session, priced by the reference simulator only |

The option set is 43.4 million bars over 331,147 contract-sessions (629 MB): every contract within
3% of the previous close expiring within 7 days, calls and puts, on every session, plus the
contracts the original strategy could select around the opening price on its own sessions.

QQQ and IWM were downloaded afterwards with the same two commands and checked the same way:

| Symbol | 1-minute bars | Option trade bars, 2024-01-18 to 2026-11-25 | Against Alpaca's individual trades | Baseline (ATM 0DTE call 10:00 to 15:30, every session) |
| --- | --- | --- | --- | --- |
| QQQ | 2,741 sessions since 2016-01-04 | 718 sessions (711 whole); 34.4 million bars over 300,586 contract-sessions; 506 MB | 24 contract-sessions, 36,488 trades: 4,113 of 4,113 bars identical | 702 sessions traded, -$5,194.16, 251 winners |
| IWM | 2,741 sessions (2,740 whole) since 2016-01-04 | 718 sessions (711 whole); 10.5 million bars over 134,700 contract-sessions; 154 MB. A same-day expiration is listed on 693 of them | 24 contract-sessions, 33,186 trades: 3,939 of 3,940 bars identical | 683 sessions traded, -$2,171.84, 236 winners |

The same seven early sessions are incomplete for all three symbols, so the holes are in the
provider's feed, not in one symbol. 2019-08-12 stops at 15:29 for SPY and IWM and is whole for QQQ.

**What the key returns (measured).** `strata access alpaca`, about 140 read-only requests:
- 100 of 100 expired contract-sessions on ten dates (2024-02-14 to 2026-11-18) returned one-minute
  trade bars, every expiration found through the listing endpoint; individual trades are served too.
- **Option history starts on 2024-01-18**: every session from 2024-01-02 was asked and none before
  it returned a bar. 2024-02-02 returns nothing at all.
- Stock minute bars come from the consolidated tape (`sip`), 390 of 390 minutes; **they start on
  2016-01-04**, and the session before returns nothing.
- No OPRA agreement on the account (real-time OPRA quotes answer 403); history does not need one.
  There is no historical option bid/ask on any Alpaca plan.

**The original strategy on those observations.** The rule fires on **105 sessions** since 1993
(plain arithmetic on daily closes and the engine's own scan give the same 105; the sentence and a
hand-written configuration compile to the same strategy). Of those 105:

| | Sessions |
| --- | --- |
| Priced by the engine on stored observations | **5** (Alpaca trade bars) |
| Priced by the independent reference only (a partly observed session) | 1 (2020-03-06, bid/ask sample, +$150.70) |
| No contract expiring that day was listed (known from stored end-of-day chains) | 10 |
| No intraday option prices stored | 89 |

| Session | Fall the day before | Entry | Exit | Net, one contract | Worst to best print |
| --- | --- | --- | --- | --- | --- |
| 2025-04-04 | -4.93% | 09:31, 525 call at 4.54 | 15:55 at 0.01 (time) | -$454.30 | -$498.30 to -$418.30 |
| 2025-04-07 | -5.85% | 09:31, 488 call at 7.64 | 09:57 at 9.82 (SPY +1%) | +$216.70 | +$105.70 to +$234.70 |
| 2025-04-11 | -4.38% | 09:31, 524 call at 6.22 | 12:33 at 7.25 (SPY +1%) | +$101.70 | +$25.70 to +$112.70 |
| 2026-11-06 | -4.41% | 09:31, 736 call at 3.65 | 15:55 at 0.27 (time) | -$339.30 | -$347.30 to -$272.30 |
| 2026-11-23 | -3.64% | 09:31, 722 call at 4.97 | 15:55 at 0.81 (time) | -$417.30 | -$574.30 to -$373.30 |

Total **-$892.50**, 2 winners of 5; between -$1,288.50 and -$716.50 if every fill had been the worst
or the best price the contract traded at in the minute the fill came from (trade bars carry no bid
or ask, so that range is the only observed measure of how far a real fill could have been from the
print used). The engine and the reference simulator agree on all five. These are **all** the
sessions the rule produced in the 34 months for which any free intraday option history exists.
Five trades are five observations: nothing about the strategy's profitability is established, and
the app says so wherever a number from them is shown.

| Variant | Rule fired (since 2024-01-18) | Priced | Net | Worst to best print | Winners |
| --- | --- | --- | --- | --- | --- |
| after a fall of 1% or more | 1,079 (75) | 75 | +$2,384.50 | -$962.50 to +$4,268.50 | 38 of 75 |
| after a fall of 2% or more | 342 (16) | 16 | -$81.80 | -$919.80 to +$429.20 | 8 of 16 |
| after a fall of 4% or more | 49 (4) | 4 | -$475.20 | -$714.20 to -$343.20 | 2 of 4 |
| baseline: an ATM 0DTE call at 10:00, out at 15:30, every session | 718 | 707 | -$376.14 | | 269 of 707 |

At 1% the sign of the result depends on which print of the entry minute is assumed. A rule that
fires often can now be tested on 711 sessions (the baseline runs in 100 seconds); the original
rule cannot, because it fired five times.

### What is still out of reach
Of the 105 sessions, 10 had no such contract and **57 fall before 2010**, which no source compared
here reaches at any price (SPY had no weekly expirations then, so a same-day contract existed only
on monthly expiration days). **38 could be reached by data at all**; 5 are stored
(`POST /api/data/budget`, or ask *"Estimate what it would cost to acquire the missing observations"*).

| Budget | What it buys | Sessions reached | Evidence |
| --- | --- | --- | --- |
| stored now | Alpaca trade bars | **5** | measured |
| $0 | Databento's $125 new-account credit: 1-minute bid/ask from 2013-04, about $0.02 of it for 351 contract-sessions | up to 27 | the provider's description; never run from here |
| $25 | OptionsDX 30-minute bid/ask chains for the eight years that hold signals (2010-2011, 2015-2016, 2018-2020, 2022), $24 | up to 38 | storefront prices; the importer was verified on the vendor's sample |
| $50, $100, $200 | nothing more for this strategy | up to 38 | |

A session is counted when it lies inside a source's history; whether the contract was listed or
traded that day is established only for 26 of the 105. A 30-minute snapshot sees an exit at the next
snapshot, not when it happens. Even all 38 would be a small sample.

**University of Washington** (pages read 2026-11-25): WRDS is managed by the Foster School. Faculty
and PhD students ask the Foster data research consultant for an account; undergraduate and master's
students are told to ask their instructor. **OptionMetrics is not in the list of WRDS datasets
Foster publishes**, and OptionMetrics is end-of-day in any case, so it could not price this strategy.
TAQ is on the list and would supply minute bars of the underlying, which are now stored from 2016
anyway. Bloomberg is terminal-only in the Foster Business Library with export limits. UW's
guidelines allow saving data for a single assignment and forbid systematic downloading and use with
AI tools, so the only route is a file you export yourself and import (`Data > Bulk import`). Strata
never logs in to any of it.

### Checked against the source
| What | How | Result |
| --- | --- | --- |
| Option trade bars | 32 stored contract-sessions (2024-02-22 to 2026-11-13, quiet and busy contracts) fetched again as 141,605 **individual trades** and rebuilt into minute bars by separate code (`strata options-audit SPY --verify 32`) | 5,558 of 5,559 bars identical in open, high, low and close (99.98%); 95.16% also in volume; no bar without a trade, no traded minute without a bar |
| Underlying minute bars | the exchange calendar, the daily record, and Yahoo's minute bars where both exist (`strata bars-audit SPY`) | 2,712 sessions of 390 bars, the 21 early closes of 210, the four halted sessions of March 2020 short by the halt; last bar within 0.05% of the official close on 2,697 of 2,740; all 8,190 bars of the 21 shared sessions match Yahoo's, every close within 0.02% |
| Every priced trade | the engine against a reference simulator that shares no code with it | 100 of 100 trades across the four thresholds agree on contract, times, prices, fees and P&L |
| The underlying study | the 35 qualifying sessions since 2016 recomputed from minute bars | the daily and the minute record agree on all 35 (19 reached +1% from the open) |
| Alpaca against Yahoo, the same contracts and minutes | 481 contract-sessions on 2026-11-23 and 11-24, 73,317 common minutes | the minute's close is identical on 54.9%; 65.6% of Yahoo's bars hold one price (25.7% of Alpaca's); Yahoo has the 09:30 bar for 42 contracts, Alpaca for 388; daily volume within 3% |

Yahoo's option bars are therefore closer to samples of the last price than to trade bars, and
Alpaca's are read first where both exist. The trade reported earlier for 2026-11-23 from Yahoo's
bars (721 call, 09:32 at 5.50, -$360.30) is superseded by the one above; both are in the report.

### What running it against the live service found
None of this was visible while the key-gated code had only run against recorded doubles. Each has
a regression test.

| Found | Effect | Now |
| --- | --- | --- |
| A key saved in an old container (the V2 build, still on port 8000) never reached the database: the container and the app shared one data folder, and SQLite's write-ahead log is not coordinated across a container boundary | a committed write was dropped a minute later | **One machine at a time** opens a data folder (`strata/core/instance.py`): a lease with a heartbeat. The other copy goes on standby, says on the whole page who holds the folder and where to open it, and continues by itself about 20 seconds after that copy stops. Taking the lease is a claim that a live holder refuses |
| The route that serves the interface returned **any readable file** for a path with encoded `..` | whoever could reach the port could read the database or a key file | only files inside the build directory are served; an unknown `/api` path is a 404 |
| Inside Docker the computer's own browser arrives from the container network and was refused as remote | the container build could not be used at all since V3 | the compose file publishes the port on `127.0.0.1` only and declares it (`STRATA_LOOPBACK_PUBLISHED`); the Host name must still be local |
| A running copy remembered "no key" for its whole life; the app on the computer and a container read different credential stores | "I saved it and it says not set" | an absence is remembered for 3 seconds; the native app also reads the protected file a container writes; *where* a key was stored (never the key) is recorded, so a container says "saved in the macOS Keychain, enter it here as well" instead of "not set" |
| Alpaca lists `multiplier: "0"` for every contract that expired on or before 2024-04-26 (5,584 of 76,080 definitions) | those trades were multiplied by zero, then the margin code divided by it | the contract size and deliverable are read instead; the engine refuses a non-positive multiplier and says so |
| Alpaca holds seven early sessions only in part (2024-01-22, -23, -24, -29, 02-02, 02-26, 03-15) | an entry would slide to the first print the provider happens to have | recorded as partial with the times; coverage, readiness and the engine leave them out |
| The rule that removes Yahoo's running-total volume flagged 32 real block prints on the consolidated tape (SPY, 2018-09-21 10:43: 18.7 million shares, 17.7% of the day) | real volume dropped from VWAP on expiration Fridays | applied only to feeds that produce the artefact |
| On 70 of 2,741 sessions the daily high or low lies outside every regular-session minute bar, 65 of them at about the previous close | the audit said prints were missing | a daily bar counts late and reference-priced trade reports; the finding says so, and a session with intraday bars takes its range from them |
| A band around the previous close misses the at-the-money strike after a gap open (2026-11-23: close 689.81, open 724.33) | the bulk download alone could not price that session | `strata usecase --acquire` and the lab fetch the contracts around the price at the signal |
| The engine expanded every session's option data even when nothing traded | 98 seconds to price 5 sessions in the lab | a session's chain is built on first use; all 100 use-case trades are identical before and after |

### What the audit found and fixed
An independent reference simulator (`strata/audit/reference.py`, sharing no code with the engine)
and property-based tests (cash + marked positions = equity, fees, exits never exceed open quantity,
no look-ahead) found these. Each has a regression test.

| Found | Effect before the fix |
| --- | --- |
| The official close was rejected when it was more than 1% from the last intraday bar | "fell 4%" did not fire on a day it should have (SPY 2025-04-09: hourly bars end 542.84, official close 548.62), and expiration settled on the wrong price |
| A position with a small net delta was treated as having no direction | an underlying target never fired; a stop fired either way |
| Short shares had an unbounded margin requirement | a hedged long call or short put was margin-called at entry |
| Hedge shares stayed open after the options expired | phantom stock exposure and P&L |
| The hedge record left out its closing trade and deliveries | cash did not equal the recorded flows |
| A staged exit followed by expiration overwrote the leg's exit price | wrong per-leg P&L |
| The last daily row still counted closed positions | wrong open-position count |
| Yahoo 1-minute bars carry the day's running volume in 5 to 9 bars a session | raw minute volume summed to 289% of the daily volume; those bars now get no weight in VWAP or volume rules |

**Forward validation** used the last *stored* session as the activation date, so a stale dataset
back-dated an experiment and a later backfill could slip in-sample days into the forward record.
Activation is now an immutable UTC instant from the clock; the first session that counts comes from
the exchange calendar (activation during market hours starts with the next session); every decision,
fill, exit, open position and missing-data event is appended to a hash-chained ledger that the
database refuses to update or delete; data that changes after a session was sealed is recorded as a
revision, never applied; open positions are read back from the ledger after a restart.

**ML research** scored every candidate on the reserved test period, so the best-looking one could be
picked from it. Candidates are now compared on purged cross-validation only; the selected
configuration is frozen; the test period is scored for that one model, on request, pinned to what
was frozen (the step is refused if the model, features or rows changed); and every scoring is
recorded in a table that cannot be edited. A second configuration scored on the same period makes
both "tested repeatedly", never "confirmed". A failed leakage check is its own verdict.

**Reading requests.** One intent schema and one sequence for every request: understand, validate
against the sentence, check the data, plan, execute, explain, follow up. Every size and clock time
in a sentence must have a place in the interpretation or the part is named as unread. Measured with
`strata eval-nl` on 150 written requests:

| Set | Cases | Correct | Silently wrong |
| --- | --- | --- | --- |
| Development (the reader was fixed against these) | 110 | 60.9% before, 99.1% after | 25.5% before, 0% after |
| Held-out, **first run** (written afterwards; the honest estimate) | 40 | **75.0%** | **20.0%** |
| Held-out, after fixing what it exposed | 40 | 92.5% | 2.5% |

The built-in reader was evaluated. No language model is configured on the development machine, so
the model-backed path is **not run** (`strata eval-nl --llm` says so rather than scoring zero).

**Security and reliability.** The research SQL console checked a list of forbidden words that a
comment or a quoted path walked around: it could read any file on the computer (the stored API keys
among them), write files and request web addresses. It now runs one read-only statement, as the
database's own parser sees it, on a connection whose file access is confined to the market store by
the engine, with network access and extensions off and the configuration locked (its views had also
pointed at a folder layout abandoned in V3, so it returned nothing; they work again). Also: ZIP and
gzip bombs and member counts are bounded before extraction; provider and symbol names cannot be
paths; remote callers can import only from `<data>/imports`; the local-model address must be a
loopback or private host; store writes are atomic and locked across processes, so the application
and a collector container sharing one data directory no longer lose each other's sessions; the
collector's one-cycle-at-a-time claim is atomic; `strata backup` / `strata restore` copy the
database with SQLite's online backup, hash every file, exclude credentials and refuse a damaged
backup.

**Interface.** Coverage comes before profitability everywhere: the plan, the result card, the
report, comparisons and the forward page lead with "N of M qualifying sessions could be priced",
large, with what the rest are missing. The notebook shows the seven stages of the current piece of
research and each opens its surface; a result hands the same configuration to the IDE, the visual
builder, forward validation and the registry. `Data > Readiness` shows the five kinds of research
per symbol and year, the provider access state and steps, the original question's coverage and the
bar audit.

### Acceptance: software, data access, research
Run on 2026-11-25 against the running application over HTTP (as the browser does), with the Alpaca
key connected and its history stored. The runs carry the engine label 6.0.0: the number was raised
to 6.0.1 afterwards for the changes listed above, with no change to the engine in between.

| | Status |
| --- | --- |
| **Software verified** | 482 backend tests (12 opt-in live ones skip), 24 browser tests, `strata validate` 14 of 14 on freshly downloaded real observations, `strata bench --check` without regression |
| **Data access verified** | **Alpaca** with a paper key: stock minute bars since 2016-01-04, option trade bars and individual trades since 2024-01-18, expired contracts included. Yahoo daily, intraday and option bars; Cboe VIX; the end-of-day option archive; the OptionsDX importer on the vendor's public 5-minute sample. **BLOCKED:** Massive and Databento (need a key each), ThetaData and ORATS (a subscription), the language-model path (a model key or a local Ollama) |
| **Research verified** | The underlying study on 105 sessions, its 35 sessions since 2016 confirmed on minute bars. The option strategy on **5 of 105** sessions by the engine (6 with the reference), every trade recomputed independently. Nothing about its profitability is established: no free history holds more of its sessions |

| Prompt | What the application answered |
| --- | --- |
| How often does SPY rise 1% from the open after a 3% down day? | 68 of 105 sessions (64.8%, 95% interval 55.3% to 73.2%) against 17.2% of all 8,513 sessions |
| Test buying ATM SPY 0DTE calls on those days. | Before running: 5 of 105 can be priced; 89 have no stored option prices, 10 had no such contract, 1 is partly observed. Result: 5 trades, -$892.50, 2 winners. "With so few trades the averages say very little about what to expect." |
| Run the same strategy after 1% and 2% declines. | Coverage first: 75 of 1,079 and 16 of 342 qualifying sessions priced; +$2,384.50 over 75 trades and -$81.80 over 16, "a description of what happened, not evidence" |
| Compare 0DTE, 1DTE, and 7DTE calls. | 5 of 105 priced for each; from -$892.50 (0DTE) to -$469.50 (7DTE); every variant flagged as fewer than 30 observations |
| Enter at 6:30 AM Pacific and exit at 12:45 PM Pacific or after a 1% underlying move. | New version; entry at the first print after 09:30 ET, exit 15:45 ET; 5 trades, -$604.50 |
| Show every actual option fill and its source. | Five fills, each an observed trade print from `alpaca/SPY/options/trade/1m/v1`; no bid or ask existed and none is shown |
| Show exactly which historical sessions could not be tested. | All 100, each with its reason: 89 no intraday option prices stored, 10 no contract listed, 1 partly observed |
| Estimate what it would cost to acquire the missing observations. | The budget table above, with the 57 pre-2010 sessions named as unreachable and Alpaca named as the one route that was measured |

New commands: `strata access alpaca`, `strata download SOURCE DATASET SYMBOLS` (resumable),
`strata usecase [--acquire]`, `strata bars-audit [SYMBOLS]`, `strata options-audit [SYMBOL] [--verify N]`,
`strata eval-nl [--llm]`, `strata backup DEST`, `strata restore SRC [--verify]`.

To repeat the downloads: `strata download alpaca bars_1m SPY` (51 seconds for eleven years) and
`strata download alpaca option_trades SPY --band 3 --max-dte 7` (40 minutes, 6,190 requests inside
the free limit of 200 a minute; what is stored is skipped), then `strata usecase --acquire`.

## What V5 adds
V5 removes practical limits rather than adding surface: research is no longer confined to seven
templates, a strategy can be read and edited as text, what has been tested is tracked across
every notebook, and the sources of historical options data are laid out with what was actually
verified. Nothing from V2-V4 was rebuilt.

| Area | What it does |
| --- | --- |
| **Research graphs** | A question becomes a typed, validated graph of seventeen primitives (data, feature, filter, combine, event, sequence, forward return, target/stop, conditional probability, matched comparison, distribution, correlation, regression, sweep, robustness, validation, options backtest). The language model, when one is configured, may only propose a graph; the same validator checks it and the deterministic engines run it. No generated code is executed. A step whose input is only known after the outcome starts is refused before anything runs. |
| **A reader that composes** | Conditions are read as subject x time span x predicate, so "the morning session sold off, QQQ outperformed SPY and VIX rose overnight" needs no template. Vague sizes ("large") are resolved from the symbol's own history and stated as assumptions; words that were not understood are listed, never dropped. The same reader now serves strategy descriptions, so a strategy can use any condition a question can. |
| **Matched comparisons** | The plain comparison next to three adjusted ones (stratification, nearest neighbours with a caliper, regression adjustment with week-clustered errors) and a balance table. The verdict is "persists", "mixed", "not distinguishable", "reverses" or "not estimable": when the methods disagree it says so. It is association on matched sessions, not causation, and it uses only values known at the decision time. |
| **Pattern explorer** | Pick an event (fourteen built in, or a custom rule): every occurrence, the fan of price paths after it, forward returns at six horizons with Holm-adjusted tests, regimes, and the years it clusters in. Each look is recorded in the registry. It describes the underlying only; a strategy goes through a tested finding. |
| **Analyst memory and knowledge base** | Every finished analysis leaves findings with an evidence grade (confirmed, holds but not independent, supported, suggestive, holds on seen data, not confirmed, not supported, insufficient) and the reasons for it. Follow-ups work on what is stored: "apply the same idea to QQQ", "which of our findings still hold after 2020?", "combine the opening-range condition with the volatility filter", "which of these results are actually independent?". With nothing stored it says so. |
| **Experiment registry** | One record across all notebooks and tools: fingerprints, exact repeats, closely related configurations (same symbol, overlapping inputs and outcome), phases (exploration, development, validation, confirmation, forward), and every held-back final period with who else evaluated those dates. A final period examined by related work elsewhere is never called an independent confirmation, and option positions priced on it before the pattern was scored there count as a look. |
| **Strategy IDE** | The strategy as text (defaults left out, exact round trip), with syntax colours, completion and inline documentation for the rule language, error markers on the line they belong to, an outline, a form for the selected part with how often a rule was true historically, and a debugger that replays the entry rule on a real session tick by tick with watches and a breakpoint. "Replace this fixed stop with an ATR-based stop" is applied to the selected section only; the changed lines are marked, and an instruction that cannot be expressed changes nothing and says so. |
| **More of a strategy can be expressed** | Independent entry systems (each may carry its own legs, so calls after a decline and puts after a rally), staged exits with partial closes and a tightened stop, ATR targets and stops, trailing thresholds on the underlying, sizing by expression or by ATR risk, portfolio-level conditions (`portfolio.open_positions`, `portfolio.day_pnl_pct`, ...), a delta hedge in shares, and saved signals (`signal("name")`). Each has a regression test with hand-computed numbers. |
| **Execution fidelity** | More stress cases (best achievable, impatient, auction windows, expiration-day spreads, early or never assigned) and an execution-quality score built from price evidence, coverage, freshness, liquidity, spread and exits. It never reads the P&L, and a component that cannot be measured is left out and named. |
| **ML research (optional)** | Logistic, ridge, lasso, tree, forest and gradient-boosted models scored out of sample with purged, embargoed chronological folds and a final test set at the end of history (since V6 that set is scored once, on request, for the frozen model only). Reported against the base rate (Brier and log-loss skill), with calibration, a time-shifted placebo, permutation importance and a leakage probe that scrambles the future. Random splits are not offered. The only bridge to a strategy is a saved walk-forward signal, priced by the ordinary backtester. `pip install -e "backend[ml]"`. |
| **Forward validation** | Freeze a finished backtest or study: the configuration is stored with a hash and its activation instant (V5 used the last stored session as the date, which V6 replaced with the clock and a sealed ledger: see above). Only later sessions count; fewer than ten forward observations are reported as a record, not a verdict. A change is a new version with its own date. Paper only: there is no order entry anywhere in Strata. |
| **Provider marketplace** | Data -> Sources lists twenty-one sources of historical options data with advertised coverage, resolution, price and limits next to what this installation verified with a real request, coverage for SPY, QQQ, IWM and SPX, and a cost estimate for only the observations one strategy needs. Alpaca has a guided connection (credentials, entitlements, an expired contract, its trade bars, a small backtest). |
| **Collector** | Survives restarts (a cut-off cycle is detected by its heartbeat and resumed), retries failed sessions with growing delays, probes its sources first, checks what it stored, recovers a gap while the source still serves it, and leaves a note in the app. It states what is recoverable after a miss and what is not. |
| **Three workflows** | Explore, Build and Validate, with a simple and an advanced level, onboarding that says what the stored data can already answer, and an in-app notification list. |

### A real session, start to finish
These nine requests were typed into the running application on 2026-11-25, in one notebook, on
downloaded market history (SPY daily bars 1993-2026, QQQ, IWM, VIX, and SPY end-of-day option
quotes 2020-2025). The numbers are what it answered.

| Request | What came back |
| --- | --- |
| *Does SPY tend to recover after large down days, even after controlling for volatility?* | An 11-step graph. "Large" was taken as a fall of 2.25% or more (the largest 5% of declines) and said so. The next close was higher on 116 of 197 such sessions (58.9%) against 53.2% of 6,614 others, p 0.11: within chance. Against sessions matched on realised volatility and the VIX the difference is +12.2 points (95% interval +3.9 to +19.9). Graded **suggestive**. Not a candidate after correction, so the final test period (2020-02-19 onward) was left untouched. |
| *Compare that behavior with QQQ and IWM.* | Each symbol's own down days, on the one period all three have and that stops before the held-back sessions (2000-05-30 to 2020-02-18): SPY 56.4% of 163 against 54.0%, QQQ 54.5% of 347 against 54.0%, IWM 53.2% of 252 against 53.1%. None distinguishable after correction. |
| *Show the distribution of price paths following those events.* | 197 paths with percentile bands: median next-session return +0.32%, middle half -1.00% to +1.46% (other sessions: median +0.06%). |
| *Find which historical conditions are associated with a recovery.* | Eleven values scanned among the 197 sessions. No term is distinguishable from zero after correcting for the number scanned. |
| *Build a strategy from the strongest supported finding.* | It answered that no finding is graded "supported"; the strongest is "suggestive". It drafted ten option structures so the idea can be tested, priced none, and pointed out that option prices are stored only for dates inside the held-back period. |
| *Backtest that strategy using observed historical options prices.* | Ten structures on observed end-of-day bid/ask quotes; 52 of the 252 qualifying sessions have option prices and the rest are listed as not testable. At-the-money call, 7 days: 52 trades, net +$56, 44% winners. The put control: -$2,639. Iron condor: -$2,454. The price pattern does not carry over into option profit. |
| *Challenge the results with worse execution assumptions.* | With no costs the signal shows +$798; as simulated +$56: spread and fees take 93%. The result is zero when every fill is 0.1% worse, and -$762 at 1% worse. Execution-quality score 89 of 100, which grades the evidence behind the fills, not the result. |
| *Check whether I've already tested similar configurations on this holdout.* | The exact configuration: 5 times in this notebook and in 2 others. Ten closely related ones. The final period is "already seen" (ten option positions were priced on it), and 60 configurations in 5 other notebooks touched those dates, so a result on it would not be an independent confirmation. |
| *Start a frozen forward-validation experiment.* | The strategy the execution challenge was run on was frozen with its hash; activation 2026-11-25; no forward session exists yet, and it says so. |

### Historical options data: what is advertised and what was verified
Provider pages were read on 2026-11-25 and are linked from each card in the app. "Verified"
means a real request from this installation returned the data.

| Source | Cost | Advertised | Verified here |
| --- | --- | --- | --- |
| End-of-day option archive (public mirror, MIT) | free | SPY, QQQ, IWM end-of-day chains with bid/ask, greeks, 2008-2025 | **verified** |
| Yahoo Finance option bars | free | 1-minute bars for contracts still listed or just expired | **verified** (an expired contract returned nothing). Compared with Alpaca's trade bars they behave like samples of the last price, not trade bars: see [Checked against the source](#checked-against-the-source) |
| DoltHub options | free | recent end-of-day chains, about three expirations per date | **verified** |
| Cboe | free | VIX and index history; delayed chain snapshots | **verified** (index history) |
| Alpha Vantage | $49.99 a month | end-of-day chains from 2008 | parser verified on the demo symbol only; SPY, QQQ, IWM need a paid key |
| Alpaca | free key | 1-minute option trade bars from February 2024, expired contracts included; no historical bid/ask on any plan (the $99 plan adds the live OPRA feed) | **verified** with a paper key on 2026-11-25: 100 of 100 expired contract-sessions returned trade bars; the history starts on 2024-01-18, not February; seven early sessions are incomplete at the provider; stock minute bars start on 2016-01-04 |
| Massive (formerly Polygon) | free key; paid tiers | per-contract minute aggregates, 2 to 20+ years by tier | **unverified**: no credentials |
| Databento OPRA | pay per use, $125 credit | trades, 1-minute bars and 1-minute bid/ask from 2013-04 | **unverified**: no credentials |
| ThetaData | from $40 a month | 1-minute quotes from 2020 (Value), earlier on higher tiers | **unverified**: needs their terminal |
| ORATS | subscription or one-time | 1-minute data from 2020-08 | **unverified** |
| OptionsDX | $0 to $50 per symbol-year | bid/ask snapshots of whole chains, SPY 2010-2023 and QQQ 2012-2023 | importer **verified on the vendor's public 5-minute sample** (one partial session, 2020-03-06); no purchased file has been imported |
| Cboe DataShop, historicaloptiondata.com, FirstRate, WRDS OptionMetrics, algoseek sample | paid or institutional | files | import only; layouts tested on files written with the documented columns |
| EODHD, Tradier, IBKR, marketdata.app, QuantConnect | varies | - | not integrated (each card says why) |

SPX index options have no free source; they enter through imported files. Strata never calls a
paid service by itself: a paid source shows a quoted cost and stops there.

### Unattended collection
Free sources drop intraday data quickly, so the archive has to be built as time passes. Nothing
is collected while the machine is asleep or off, or while neither the app nor the collector is
running. To collect without the app, on any small always-on machine:

```bash
docker compose --profile collector up -d collector     # collects after each close, restarts with the machine
docker compose ps                                      # "healthy" while the daemon reports every minute
backend/.venv/bin/strata collect --daemon              # the same without Docker (systemd, tmux, launchd)
backend/.venv/bin/strata collect --once                # from cron
```
A machine with one shared core and 1 GB of memory is enough; a cycle for three symbols is a few
hundred requests and tens of megabytes a week. What a missed session costs:

| Data | Can it be fetched later? |
| --- | --- |
| Daily bars | always |
| 60-minute bars | for about two years |
| 5-minute bars | for about two months |
| 1-minute bars | for about a month (a free Alpaca key reaches back to 2016-01-04: `strata download alpaca bars_1m SPY`) |
| Option trade bars (Yahoo) | only while the contract is listed, and about a day after it expires. After that it is gone from this source and is recorded as missing, never filled in |

The application and the collector may share one data directory (V6): every store write is atomic and
takes a lock across processes, and only one collection cycle can claim the database at a time. On
macOS a native process and a Docker container do not see each other's file locks, so run both the
same way. This is how intraday 0DTE history accumulates for free: each close that the collector is
running for adds that session's option prints, and no close it was not running for can be recovered
from this source. `strata backup DEST` copies the database and the data with their hashes.

## What V4 adds
V4 turns Strata from a tool that answers a question into one that helps decide whether an edge
is real. Nothing from V3 was rebuilt; these sit on top of it.

| Area | What it does |
| --- | --- |
| **Hypothesis Lab** | A broad question ("Investigate whether SPY tends to reverse following large down days") becomes a bounded plan stated before anything runs: hypothesis, null, baseline, data needed, every configuration (at most 60), primary measure, minimum sample, and training / validation / final-test periods. All configurations are reported, including the ones that show nothing. |
| **Research ledger** | Every configuration ever evaluated in a notebook is recorded, shown or not. Significance is corrected for all of them. The final test period has a status (untouched, used once, already seen, contaminated); tuning after its results were shown contaminates it and a new holdout is required. |
| **Dependence-aware statistics** | Calendar-cluster and block bootstraps, a circular-shift permutation test, Newey-West errors, paired comparisons on identical sessions, Holm / Benjamini-Hochberg / Benjamini-Yekutieli corrections, purged and embargoed cross-validation, uniqueness weights for overlapping holds, regime tables. Thin samples can never be graded above "insufficient". |
| **Adversarial reviewer** | "Challenge this strategy" examines sixteen ways a result can mislead and runs the experiments that settle them: prices after the decision are scrambled to detect look-ahead, each parameter is nudged, the same position is run without the entry condition, and execution is stressed. |
| **Execution uncertainty** | The same configuration re-simulated under a ladder of worse assumptions (slippage, order delay, price age, minimum volume, participation, partial and missed fills, multi-leg legging, bid/ask instead of prints). Where only prints exist the spread is reported as unknown, never invented. |
| **Adaptive contract discovery** | Selections that land on the edge of the downloaded strike band are detected, the band is widened for those sessions and the run repeated. Regression tests require a selective download to choose the same contracts as the complete chain. |
| **Data** | A background collector that archives intraday bars and option trade prints while free sources still serve them; streaming imports of CSV / ZIP / Parquet in ten vendor layouts; live verification of what each source actually delivers. |
| **Research surfaces** | A node canvas of each notebook (branch from any result), a sensitivity explorer (two-assumption heatmaps with thin and stable cells marked), and an encyclopedia of twelve market-behaviour studies computed on your stored data. |
| **Quantitative reasoning** | Questions about a result are answered by deterministic tools: sub-periods, whether two thresholds really differ, cost survival, concentration, how much volatility explains, which assumptions matter most, why options differ from the underlying. |
| **Benchmarks** | `strata bench` times realistic workloads on a reproducible fixture, records every run with its commit, and fails CI on a regression. |

### The workflow, on real data
Run in the browser on the stored SPY history (8,514 sessions, 1993-2026); the numbers are what
the engine computed on 2026-11-25.

1. *"Investigate whether SPY tends to reverse following large down days."*
2. A plan of **36 configurations** (bound 60): six decline thresholds x five outcomes, plus a
   split by volatility. Training 1993-2013, validation 2013-2020, final test 2020-02-18 onward.
3. Daily SPY and VIX history is already stored; nothing needed downloading.
4. All 36 are evaluated and listed. Five are distinguishable from the baseline after correction;
   four of those also agree with the validation period and become candidates.
5. The four that survive are all the same outcome: *1% up before 1% down during the next
   session* after declines of 1% to 2.5% (for example 38.2% of 186 training sessions against
   17.5% on all sessions). The plain reversal rows did **not** survive: after a 3% decline the
   next session closed above its open on 61.8% of 68 sessions against 51.3%, which is within
   what chance produces once 36 tries and clustering are allowed for.
6. Taking the 2% version further gives the full study: 104 of 342 sessions (37.8%) against
   14.9%. The reviewer's verdict on it: about **70% of that difference is explained by when
   these sessions occur** (93% of them have the volatility index at 20 or more, against 34% of
   other sessions); within the same volatility band the difference is +7 points.
7. Option structures on the close-entry form, priced on stored end-of-day bid/ask quotes: 66 of
   the 342 qualifying sessions have quotes (2020-2025). At-the-money 7DTE call +$1,126
   (+$17 per trade, 43.9% winners); the put on the same sessions -$4,877; straddle -$3,751;
   iron condor -$2,799; debit spread -$1,236.
8. Challenging the best of them: **three serious problems.** Only 19% of signals could be
   priced; without its three best trades the result is -$2,860; it reaches zero when every fill
   is 1.1% worse, less than a typical option spread. With whole weeks resampled the average
   trade's p-value against zero is 0.74.
9. Chronological validation is built into steps 2-5 (the final period was scored once and is
   marked "used once"), and the selection itself is cross-validated with purging and an embargo.
10. Every step is a node on the canvas and a section of the exportable report.

The honest summary of that session: a real pattern in how far SPY moves after a decline, mostly
a volatility effect, and no evidence of a profitable option position.

### Statistics that allow for dependence
Large moves cluster, so sessions that qualify together are not independent draws. Each claim
therefore carries two numbers: the usual one and one from resampling whole calendar weeks
(extended to blocks of weeks when neighbouring weeks are correlated). The wider interval and the
larger p-value are the ones used. On simulated data where hits arrive in runs, the independence
interval covered the true value 62% of the time and the cluster interval 93%; a true null was
called significant 14.5% of the time by the ordinary test and 7.5% by the cluster test. Those
calibration checks are part of the test suite.

The ledger counts distinct configurations, so re-running the same one is free and running a
plan of 36 costs 36. A plan's own drill-down ("Investigate further") is the same configuration
and does not contaminate the final period; a new threshold tested afterwards does. Option
positions priced on an already-selected condition are counted as trials but do not re-tune the
condition.

### Look-ahead
V4 found and closed one hole in V3's rule language: `close(0)`, `session_high(0)` and negative
counts such as `return_pct(-1)` addressed a session that had not finished. Counts below one are
now rejected when a rule is validated and again when it is evaluated. The reviewer's
future-scramble test alters every price after the decision instant and requires the rule to
give the same answer; a regression test re-opens the hole on purpose and checks the test
catches it.

### Data sources: what was actually verified
`strata providers` (and Data -> Sources) makes a few small read-only requests per source.
Measured from this installation on 2026-11-25:

| Source | Live check | Measured |
| --- | --- | --- |
| Yahoo Finance (prices) | verified | daily from 1993-01-29; 60-minute bars from 2023-12-28; 5-minute from 2026-09-01; 1-minute for the last 7 sessions per request; 0% of expected bars missing |
| Cboe (VIX) | verified | 9,323 daily rows from 1990-01-02 |
| Yahoo Finance option trades | verified | 8,754 one-minute trade bars for 12 at-the-money contracts; a contract that expired weeks ago returned nothing, so history must be collected while it is served |
| End-of-day option archive | verified | SPY chains listed for 2008-2025 |
| DoltHub options | verified | latest chain date 2026-11-24, 214 SPY rows |
| **Alpaca** | unverified when V4 was written; **verified in V6** | a paper key was connected on 2026-11-25: see [Where the data stands](#where-the-data-stands) |

The paid adapters and the cloud language-model providers are likewise unverified against live
endpoints. Other legitimate sources (Cboe DataShop, OptionsDX, historicaloptiondata.com, Massive
flat files, Databento, ThetaData, Stooq, FirstRate / Kibot) are listed in the app with their
cost and how to use them; they enter through the bulk importer, never through an automatic call.

### The collector
Off by default. When switched on (Data -> Collector) it runs after each close, or on demand, or
from cron with `strata collect --once`. It refreshes the watch list's bars and downloads option
trade bars for 0, 1, 3, 7, 14 and 30 DTE contracts around the previous close, nearest the money
first, within a request budget and rate limit. It only issues GET requests for market data: the
HTTP helper of its data sources refuses any trading path, and a test asks that helper for a trading address and requires
the refusal.
A session it did not reach while the data was still served is recorded as missed, not filled in.
One real cycle from this machine: 246 requests in 69 seconds stored 14,797 trade bars for SPY
and QQQ; 24 contract-sessions failed and were left for the next cycle.

### Benchmarks
`strata bench` on the fixture (simulated on purpose, so it is reproducible offline):

| Workload | Time |
| --- | --- |
| Generate and store 61 sessions of intraday bars and option chains, two symbols | 1.71 s |
| Load cached bars, build the price series, read one chain | 0.009 s |
| One backtest, 60 sessions of 30-minute chains | 0.27 s |
| Sweep of 12 backtests | 2.91 s |
| Feature table for 16 years of sessions | 0.025 s |
| Hypothesis plan, 36 configurations with cluster tests | 0.74 s |
| One configuration, session-by-session engine | 0.121 s |
| The same configuration, vectorised | 0.0001 s (about 1,200x) |
| Three backtests in three processes | 0.87 s |

Peak memory 544 MB. The vectorised feature engine is the optimisation the profile called for:
discovery and maps no longer re-walk every session per configuration, and a test requires it to
match the session engine exactly. Runs are appended to `benchmarks/history.jsonl`;
`strata bench --check` compares against `benchmarks/baseline.json` after normalising by a
calibration loop. The browser suite records how long the sensitivity map takes to render.

## What V3 adds

| Area | Change |
|---|---|
| Data ingestion | Alpaca requests follow `next_page_token` to the last page, de-duplicate, validate every record and resume. A session is marked complete only when its request was read to the end; a partial session is stored as partial and never used as if complete. |
| Point-in-time contracts | Contracts are discovered as of the session being traded: active **and** since-expired definitions, expirations on or after that session, strikes around the price at the signal. Original OCC identifiers, expirations, multipliers and adjusted (non-standard) contracts are preserved. |
| Selective acquisition | Two stages: signals are found on cheap underlying data, then option data is fetched only for the qualifying sessions and the contracts those signals could select. Unusually large requests show size, time and cost ($0.00 for free sources) and wait for approval. |
| Trade-priced backtests | A fourth mode executes on observed option **trade prints** (free: Alpaca since 2024-01-18, verified against its individual trades; Yahoo's bars for the last weeks). A print is used only while it is recent; otherwise the order is deferred, then rejected. No spread is invented, and trade bars are never read as quotes. |
| Coverage | Session-level and contract-level coverage are reported separately from results: requested vs. usable sessions, qualifying vs. executable signals, and every skipped signal with its reason. A stated period that cannot be covered stops and asks instead of silently shrinking. |
| Storage | `provider / symbol / data type / observation / resolution / version`, per-file provenance, append-only manifests. Older data directories are migrated automatically (`strata migrate --dry-run` shows the plan). |
| Research agent | Multi-step investigations, variant comparisons, exploratory discovery with an untouched final test period, out-of-sample and robustness checks, all computed by the deterministic engine. |
| Stateful rules | Ordered event sequences ("drops 0.5%, then recovers half"), scale-ins tied to the first entry, cross-symbol conditions, per-position state and entry-dependent exits are first-class engine constructs, not approximations. |
| Reports | Overview, Calendar, Trades/Sessions, Statistics, Robustness, Methodology and Raw data; every headline number opens its observations; exports to HTML, Markdown, JSON and CSV. |
| Interface | A new research workspace: composer with quick/review modes, live pipeline stages, inline editable interpretation with a real-day preview, calendar and synchronized replay, pinned comparisons, searchable notebooks and runs, keyboard navigation. |
| Reliability and security | Structured outputs and strict tool schemas, retries with backoff, timeouts, cancellation, token usage, model discovery, an explicit fallback policy. Credentials live in the OS keychain (or a 0600 file), never in the database, logs, exports or prompts. Non-local requests need a token. |
| Validation | `strata validate` proves the chain on real observations from an empty directory; opt-in live tests per provider; browser end-to-end tests; CI. |

## Four research modes

Every result is labelled with the mode that produced it, on every screen and in every export.

| Mode | When it is used | What the numbers are |
|---|---|---|
| **Options backtest on bid/ask quotes** | Observed option quotes cover the request. | Fills at stored bid/ask. |
| **Options backtest on trade prints** | Intraday option trades are stored or can be fetched free. | Fills at the price of the most recent observed trade, only while it is at most `max_trade_age_seconds` old (default 300). There is no bid/ask in this data and none is created; an optional percentage slippage is applied and disclosed. Reports show the share of signals executed, print ages, stale marks and cost sensitivity. |
| **Market study** | The question is about the underlying, or you choose it. | How the underlying behaved: frequency with a Wilson 95% interval, baseline on all sessions, MFE/MAE, time to target, by year and regime. Never presented as option P&L. |
| **Modeled options backtest** | Only when you opt in. | Real underlying prices with theoretical premiums. Labelled *theoretical* everywhere; never chosen automatically and never mixed with observed prices. |

`auto` (the default for option strategies) picks whichever kind of *observed* price covers more of
the qualifying sessions and says why. If neither covers them, the run stops with choices:
connect a free Alpaca account, accept the covered subset, switch to the market study, or opt in
to modeled premiums. Missing data is never read as "the condition was not met".

## AI Strategy Lab

```
your words ─► interpreter ─► Draft ─► questions / confirmation ─► research pipeline
              (rules or LLM)  (structured, validated)              │
                                                                   ▼
   1 Interpreting strategy      2 Checking historical coverage     3 Identifying qualifying sessions
   4 Downloading missing data   5 Validating contracts             6 Running simulation
   7 Generating research report ─► report · calendar · replay · comparison · exports
```

- **The interpreter only fills in a `Draft`.** The deterministic engine calculates every
  statistic. The model can choose from a fixed list of tools with strict argument schemas; it
  cannot run code or SQL, and any number it writes that is not in the stored result is discarded.
- **Works with no API key.** The built-in interpreter reads entries, exits, clock times,
  previous-day moves, gaps, VWAP, opening ranges, streaks, expirations in plain words
  ("expiring in 7 days", "a month out"), dated periods, ordered sequences, scale-ins,
  cross-symbol conditions, costs, comparisons and follow-ups. A complex request is never handed
  silently to a weaker interpreter: the notebook shows who read each request, and the fallback
  policy is a setting.
- **Quick research or review first.** Quick mode runs immediately and lists every assumption.
  Review mode shows the interpretation and waits. Either way an ambiguous detail is asked once,
  in context: *"You said target 1%. Do you mean a 1% move in SPY or a 1% gain on the option?"*
- **Unsupported parts are named.** If part of a request cannot be represented, the exact words
  are quoted, nothing is substituted, and nothing runs until you confirm or rephrase.
- **Editable interpretation.** Plain English beside the structured configuration, inline
  controls for every field, and *Check it on a real day*: each rule evaluated tick by tick on an
  actual stored session before anything runs.
- **Stateful rules.** *"Wait until SPY drops 0.5% from the open, then buy calls when it recovers
  half of that decline"* becomes two ordered stages (`from_open_pct <= -0.5`, then
  `price >= low_since("drop") + 0.5 * (open - low_since("drop"))`). Sequences are evaluated only
  on 5-minute or finer bars; coarser sessions are excluded and reported.
- **Investigations and discovery.** *"Find out whether SPY tends to reverse after large down
  days"* runs a planned set of variants with p-values adjusted for the number of comparisons.
  *"Investigate mean reversion after unusually large SPY declines"* explores a parameter grid on
  the first 60% of history, validates on the next 20%, and looks at the final 20% once, only
  for candidates. Every configuration tested is kept, including the ones that showed nothing.
- **Reports.** Overview, Calendar, Trades, Statistics, Robustness, Methodology and Raw data.
  Headline numbers open the observations behind them; the calendar colours sessions by outcome
  (qualified, traded, skipped, missing data) and replays a day with the traded contract's own
  prints under the underlying chart.
- **Comparison workspace.** Pin results to compare them on one time axis. Differences in
  pricing basis, period, costs and symbol are listed above the numbers, a shared window can be
  re-run in one click, and theoretical results are never shown beside observed ones without a
  prominent warning.
- **Credentials.** Stored in the macOS Keychain, the Linux Secret Service, or an owner-only
  file; never in the database, logs, exports or model prompts. The browser sees only the last
  four characters.

## Market data

### Free sources (implemented and tested against the live services)

| Source | Account | What it provides | Licence |
|---|---|---|---|
| Yahoo Finance | none | Daily bars for the full listing history with dividends and splits; intraday bars: 60-minute (~2 years), 5-minute (~60 days), 1-minute (~30 days, rolling) | Yahoo terms (personal research) |
| Cboe | none | Official daily VIX history since 1990 | Cboe published data |
| EOD options archive | none | Full end-of-day chains for SPY and IWM 2008–2025 and QQQ 2011–2025: bid/ask, sizes, volume, open interest, IV, Greeks | MIT (P. Dubach dataset mirror) |
| DoltHub `post-no-preference/options` | none | End-of-day chains since 2019 for about 2,000 symbols (four expirations, ~27 strikes; no volume/OI) | CC BY-SA 4.0 |
| Yahoo option trades | none | 1-minute option **trade** bars for contracts still listed or expired within about a day (rolling window: capture 0DTE history as it happens) | Yahoo terms (personal research) |
| Alpaca | free key | 1-minute stock bars from the consolidated tape since 2016-01-04; 1-minute option **trade** bars since 2024-01-18, including expired contracts (no historical option quotes on any plan). Both measured with a paper key | Alpaca data agreement |

Ingestion estimates size before large downloads, resumes, retries with backoff, skips what is
already stored, rejects crossed or negative quotes, nulls implausible vendor IV/Greeks so they
are recomputed from the observed quotes, and records provider, resolution, licence and a
dataset version for every file. **Data → Get free data** does all of this from the UI.

**What free data cannot do:** no free source offers *intraday option bid/ask quotes*. Intraday
and 0DTE option backtests therefore run on **trade prints** (see the modes above), with the
limits that implies, or on a paid quote feed (ThetaData, Databento, Polygon/Massive adapters are
included and are never called automatically) or your own files. **Settings → Connect a free
Alpaca account** walks through the three steps and tests both APIs.

### Storage
```
market/datasets/<provider>/<SYMBOL>/<underlying|options>/<trade|quote|index>/<resolution>/v<N>/
    dataset.json            provider, licence, adjustment, limitations
    data/…                  daily.parquet · <YYYY>.parquet · <YYYY>/<date>.parquet
    sessions.json           per-session status: complete | partial (never used as complete)
    index.parquet           option trade bars: one row per fully fetched (session, contract)
    contracts.parquet       contract definitions as the provider gave them
    provenance.json         per-file source request and fetch time
    manifests/<seq>-<hash>.json · HEAD     append-only content versions
market/reference/events · corporate_actions
```
Datasets from different providers are never merged, so symbol-level metadata cannot leak from
one provider's observations to another's, and a trade bar cannot be read as a quote. The
content version of every dataset a run read is part of its cache key.

### Developer sandbox
`strata sandbox` (or **Data → Developer sandbox**) generates clearly labelled **SIMULATED**
symbols (`DEMO`, `DEMOX`, `DEMOVIX`) for testing the software without market data. They are
never a default, never substituted for missing data, and a backtest only reads them when the
strategy names one and `allow_synthetic` is set.

## Rules and the expression language

The visual builder, Market Explorer and the AI Lab share one rule registry. Besides the
form-based conditions (times, weekdays, indicators, VIX, IV rank, events…), any rule can be an
expression:

```
previous_session.return_pct <= -3
underlying.price >= entry.underlying_price * 1.01
consecutive_bearish_candles("5m") >= 3
crosses_above(price, vwap)
return_pct("SPY", sessions=5) < -4
first_touch(previous_high, previous_low) == 1
gap_pct <= -0.5 and price > opening_range_high(15)
```

Available: session and previous-session prices and returns, gaps and gap fill, VWAP and distance
from it, opening range, previous week/month highs and lows, rolling highs/lows, retracements,
first-touch ordering, time above/below a level, consecutive days and candles on any timeframe,
crossovers, RSI/SMA/EMA/ATR/MACD/Bollinger, realised volatility and its percentile, volume
ratios, cross-symbol returns and relative strength, VIX, IV rank, events, and position fields
for exits. The reference is searchable in the UI (the book icon next to any rule).

Expressions are parsed into an AST and interpreted against a whitelist of syntax, names,
fields and functions. They are never `eval`'d; imports, attribute access, subscripts, lambdas
and unknown names are rejected when the rule is saved.

**Stateful rules (V3).** An entry can be an ordered *sequence* of named stages; each stage is
looked for only after the one before it has happened, and later stages (and exits) can read
what earlier ones recorded:

```
sequence:  drop     from_open_pct <= -0.5
           recover  price >= low_since("drop") + 0.5 * (open - low_since("drop"))
add:       price <= entry.underlying_price * (1 - 0.005)        # scale in, tied to the first lot
exit:      price >= vwap                                         # closes every lot of the position
also:      QQQ.high <= QQQ.prev_high        occurred("breakout")        minutes_since("drop") <= 30
           stage_price("drop")   high_since("rally")   ref("level")   position.adds   group.pnl_pct
```
A stage cannot complete on the tick that armed it, sequences reset every session, and a
sequence is only evaluated on 5-minute or finer bars.

**Missing inputs are tri-state.** If a rule cannot be evaluated (no VIX that day, no intraday
bars for an intraday rule), the session is *excluded and reported with the reason*. It is never
counted as "condition false".

## Engine assumptions (read this)

- **Separate clocks.** Rules are evaluated on the underlying's bars: at the open, every
  `signal_interval_minutes`, at the close, and at any explicit clock time the session's bars
  can observe. Orders fill at the first *fresh* option quote at or after signal time plus
  `latency_seconds`, within `max_fill_delay_minutes`; otherwise the order expires and is
  reported. Signal time and fill time are recorded separately on every trade.
- **No look-ahead.** A bar is visible only once it has ended. Daily indicators use completed
  sessions. Quotes time-stamped after the decision are rejected. The test suite perturbs all
  data after a cut point and checks earlier decisions are bit-identical, and injects three
  deliberate look-ahead bugs that must be caught.
- **Fills.** Conservative by default (buy at the ask, sell at the bid), midpoint, or custom,
  plus configurable slippage, commissions and fees. Option data made of trade prints is flagged
  and filled at the last trade with an explicit, separately configured slippage; no spread is
  invented.
- **Listed strikes.** An at-the-money, percent or fixed strike is the listed strike nearest the
  target, and only when it lies within half the ladder's median spacing (engine 7.2.2); otherwise
  the moment is skipped as "a nearer strike may exist that is not stored". It is never filled from
  a far strike across a gap in the stored ladder, nor from a traded neighbour.
- **Exact expirations.** `0DTE` means the contract expiring that day. If none is listed the
  trade is skipped and reported; it never rolls to a later expiry. Other targets can be nearest,
  exact, at-least or at-most.
- **Exits.** Time and underlying-based rules are evaluated on the underlying clock; premium-based
  rules need a fresh quote. Since engine 7.2.3 a premium-based rule (target, stop, trailing stop, a
  threshold on the position's profit) is checked on the recorded prices before slippage, against the
  entry at recorded prices; slippage and commissions are charged on the fills only. An exit requested
  without a fresh quote is deferred to the next one and recorded with both timestamps; a price exit
  that waited for a leg also records the minute its level was reached on the legs' last known prices
  and the leg it waited for. Since engine 7.2.4 a target or stop met on the legs' last known
  prices that is never carried out (another rule or settlement ends the trade first) is recorded
  and counted, and sizing by the loss at the stop counts the slippage of the entry and of the exit
  at the stop. If a loss-side and a profit-side rule fire together, the loss is
  recorded and the trade is flagged.
- **An exit at the close.** A clock exit at or after the session's close (16:00, or 13:00 on an
  early close) is carried out at the close. A contract that expires that day is then sold at its
  intrinsic value against the underlying's last price, which is the engine's rule and not a traded
  price: for a same-day at-the-money SPY call bought at 10:00 over the stored sessions from
  2024-01-18 to 2026-11-27 (711 trades), it was within 5 cents of the contract's last print on 394
  of them and up to $2.74 away. "Sell at the close" and "sell at 15:59" are different
  instructions. A research plan's backtest does not sell such a contract: it settles it at its
  expiration against the official close (see `docs/PLAN_BACKTEST.md`). (Until V11 an exit set for
  exactly the closing minute was not carried out; see the V11 report.)
- **How a leg's exit was priced.** Each leg of a trade records `exit_basis`. It is empty when the
  exit price is the price the run used at the exit time (a recorded print or quote, or a
  theoretical price when the run uses those). `expiration_value`: the whole leg was closed at its
  expiration, at the contract's value there, which is not a trade. `assignment_value`: the whole
  leg was closed by early assignment, at its intrinsic value. `partly_expiration_value` and
  `partly_assignment_value`: part of the leg was closed earlier, and the exit price is the
  average over the contracts. The calendar, the trade table and the execution log say which, and
  the log does not compare a value set by rule with a stored bar. A result stored before this
  record existed is read from the leg's exit reason and time. Forward-test records do not carry
  it.
- **Missing data is never filled with model prices** in historical mode. Stale quotes are
  rejected for entries; missing quotes defer exits; contracts at expiration settle at intrinsic.
- **Settlement.** Cash-settled index options settle at the close (or the open for AM-settled
  monthlies). Physically settled options such as SPY are, since engine 7.1.0, closed at their
  intrinsic value against the official close (the position is flagged `settled_at_intrinsic`).
  Delivering the stock and selling it at the next open with stock slippage is the explicit
  setting `physical_settlement: close_next_open`. Short American options can be assigned early.
- **Splits.** Vendor split-adjusted price history is re-expressed in as-traded terms so it lines
  up with as-traded option strikes; open contracts are adjusted on the split date.
- **Margin.** Strategy-based Reg-T or cash. Margin deficits liquidate positions.
- **Calendar.** NYSE holidays, early closes and DST via `zoneinfo`. Storage is UTC; rules use
  New York time.
- **Reproducibility.** A run is keyed by the configuration, every dataset version it reads, the
  event calendar, the engine version and (in a checkout of the code, as the Mac application runs)
  a fingerprint of the calculation code. Identical requests return the stored result. Since V13 a
  research plan's stored result is never replaced: a run on other data or code is stored beside it
  under a new id, and the older one says, when read, which later corrections can change it.

## Optimisation & overfitting controls
- **Search.** Grid (seeded subsample if it exceeds the budget), random, or Bayesian (GP with a
  Matérn-5/2 kernel and EI acquisition, in parallel batches). Each configuration is a full
  backtest in its own worker process.
- **Ranking.** Configurations are ranked on in-sample data only. A minimum trade count governs
  eligibility.
- **Diagnostics reported with every study:**
  - Deflated Sharpe ratio, using the trial count including previous studies of the same saved
    strategy.
  - Probability of backtest overfitting (CSCV).
  - Neighbourhood stability.
  - Optimum-at-range-edge warnings.
  - Leverage warnings.
  - Hold-out degradation and IS/OOS rank correlation.
  - Walk-forward efficiency, with a stitched out-of-sample equity curve.
- **Monte Carlo.** Trade bootstrap (i.i.d.) and moving-block bootstrap of daily returns, which
  preserves serial dependence.

## REST API, CLI & Python strategies

FastAPI serves OpenAPI docs at `/docs`. Long-running work returns a run id; progress streams
over server-sent events at `GET /api/jobs/{id}/stream`.

| Endpoint | Purpose |
|---|---|
| `/api/ai/sessions` · `…/{id}/messages` · `…/answer` · `…/confirm` · `…/decide` · `…/edit` · `…/restore` · `…/pin` · `…/finalize` · `POST /api/ai/interpret` · `POST /api/ai/preview` · `GET /api/ai/search` | Research notebooks: interpret, ask, confirm, decide on coverage, edit, version, preview on a real day, search |
| `GET /api/runs/{id}/pipeline` · `…/calendar` · `…/observations` · `…/robustness` · `…/report?format=json|md|html` · `…/export?what=…` · `…/day?day=` | Stage progress, calendar, the observations behind each statistic, reports and exports, one-day replay |
| `GET /api/compare?ids=` · `POST /api/compare/rerun` · `GET /api/runs/search` | Comparison workspace and run search |
| `GET /api/data/datasets` · `POST /api/data/alpaca/test` · `GET /api/settings/llm/models` · `…/llm/usage` | Datasets with provenance, guided Alpaca check, model discovery, token usage |
| `POST /api/study/run` · `GET /api/study/session` | Event studies and session replay |
| `POST /api/backtests` · `GET /api/runs/{id}` · `GET /api/backtests/{id}/trades[.csv]` | Option backtests, results, trades |
| `GET /api/data/coverage` · `/api/data/sources` · `POST /api/data/sources/plan` · `…/ingest` · `POST /api/data/quickstart` · `GET /api/data/verify/{sym}` | Coverage matrix, free sources, size estimates, downloads, cross-checks |
| `GET/PUT /api/settings` · `POST /api/settings/llm/test` | Settings (keys are write-only) |
| `POST /api/expr/validate` · `GET /api/meta` · `GET /api/templates` | Expression validation, registries, presets |
| `POST /api/optimizations` · `POST /api/portfolios` · `POST /api/research/run` · `/api/strategies` | Optimisation, portfolios, option-quote research, saved strategies |

```bash
strata init [--fetch]            # database (+ free real data)
strata fetch [SYMBOLS…] [--options] [--years 2020-2025] [--no-intraday]
strata serve --port 8765
strata backtest config.json --save
strata import file.csv --kind option_quotes --symbol SPY
strata ingest polygon SPY 2024-01-02 2024-03-28      # paid providers: only when you run it
strata sandbox                   # SIMULATED developer symbols
strata validate [--keep]         # prove the whole chain on real observations (see below)
strata bulk-import PATH [--inspect]   # a file, ZIP or folder in a vendor layout, streamed
strata collect [--once|--daemon|--status]   # the market-data collector (read-only)
strata providers [yahoo cboe ...]     # live check of what each source actually delivers
strata bench [--check] [--real]       # time the research workloads and record the result
strata migrate [--dry-run]       # move an older data directory to the current layout
strata access alpaca [--json]    # what this account's key actually returns (exit 2 = blocked on credentials)
strata download alpaca bars_1m SPY                      # 1-minute bars since 2016; resumable (exit 2 = no key)
strata download alpaca option_trades SPY --band 3       # option trade bars: strikes within 3% of the previous close, <= 7 days out
strata usecase [--symbol SPY] [--acquire]               # the original 0DTE question on stored observations; --acquire first
                                                        # fetches the contracts its sessions need around the price at the signal
strata bars-audit [SYMBOLS]      # missing minutes, early closes, DST, volume artefacts, mixed feeds, two feeds against each other
strata options-audit [SYMBOL] [--verify N]              # stored option bars: sessions absent, empty or partial at the provider;
                                                        # --verify refetches N contract-sessions as individual trades and rebuilds the bars
strata eval-nl [--llm]           # interpretation accuracy on 150 written requests
strata backup DEST [--no-market] # database (online backup) + data, hashed; credentials excluded
strata restore SRC [--verify]    # refuses a backup that does not verify
```

Code strategies subclass `strata.sdk.Strategy` and use the same point-in-time context, execution,
margin and settlement models as the visual builder:
```python
from strata.sdk import Strategy, LegSpec, StrikeSel

class MyStrategy(Strategy):
    name, symbol = "RSI put spread", "SPY"
    def on_snapshot(self, ctx):
        for pos in ctx.positions():
            if ctx.position_pnl_pct(pos) >= 50:
                ctx.close(pos, "profit_target")
        if ctx.minute == 630 and not ctx.positions() and ctx.indicator("SPY", "rsi", {"period": 14}, "5m") > 50:
            sel, why, _ = ctx.select([LegSpec(id="sp", side="sell", right="P", dte=0, strike=StrikeSel(method="delta", value=0.15)),
                                      LegSpec(id="lp", side="buy", right="P", dte=0, strike=StrikeSel(method="leg_offset", value=-5, ref_leg="sp"))])
            if sel:
                ctx.open(sel, units=1)
```
Run it with `strata backtest examples/python_strategy.py --save`. The result appears in the UI
alongside builder runs. JSON `BacktestConfig` files work the same way.

## Testing & validation
```bash
cd backend && .venv/bin/python -m pytest          # about 5,000 tests (4,723 passed, 273 skipped at 06badb3), ~8 min, no network
cd backend && .venv/bin/strata validate           # fourteen steps on real observations, ~15 seconds
cd backend && .venv/bin/strata bench --check      # performance against the recorded baseline
cd backend && STRATA_LIVE=1 .venv/bin/python -m pytest tests/test_live.py -rs   # opt-in, per provider
cd frontend && pnpm build && pnpm e2e             # browser tests (PW_CHANNEL=chrome uses your Chrome)
cd frontend && STRATA_REAL_DATA=/a/copy/of/data PW_CHANNEL=chrome pnpm exec playwright test -c e2e-real/real.config.ts
                                                  # opt-in, by hand: the website asks your own Claude Code (uses your plan)
```
The unit suite runs with downloads off and never touches the OS keychain. On top of the V2
coverage it adds regression tests for truncated and paginated responses, partial sessions,
missing contracts, point-in-time contract discovery (future prices cannot change which
contracts are selected), trade-print execution (stale prints, deferred and rejected orders, no
invented spread), ordered sequences and scale-ins, sequences on coarse bars, plain-language
expirations and periods, the clarifying-question and confirmation flows, coverage decisions,
investigation and discovery statistics, provider retries, cancellation and usage tracking,
credential storage, and reproducibility of every kind of run.

V4 adds: calibration of the dependence-aware intervals and tests on simulated clustered data;
purged cross-validation and overlapping holding periods; every session feature against the
rule-language expression it is tied to, and vectorised outcomes against the session engine; an
independent plain-Python recomputation of a study; rejection of zero and negative look-backs and
the future-scramble test (including a deliberately leaky rule it must catch); plan bounds,
reporting of every configuration, and noise producing no confirmation; ledger counting, holdout
contamination and the requirement for a new holdout; execution assumptions (slippage, delay,
volume, participation, partial and missed fills, legging); selective versus complete-chain
contract selection for six strike methods and adaptive widening; contract adjustments and
constructed identifiers; streaming imports from a ZIP in bounded memory and out-of-order
sessions; collector persistence, resumption, request budget, missed sessions and the read-only
guarantee; and provider verification with and without credentials. `strata validate` gained
three steps: a plan checked against the session engine and against plain arithmetic on real SPY
history, the future-scramble test on real data, and live source verification. The browser suite
gained six tests covering the plan flow, the reviewer, the canvas, the sensitivity map, the
encyclopedia and the data panels.

V6 adds 115 tests in thirteen files: the forward ledger (activation from the clock, the stale-dataset
scenario, backfills, tampering, restarts), the reference simulator against the engine with
property-based cases, the bar audit, the budget arithmetic, the access classifier against a
recorded double (credentials redacted, trading paths refused), the OptionsDX layout, the ML test-set
record (a real relationship, pure noise, a feature that knows the answer, and the pinned final
test), readiness and the data check, the interpretation evaluation, and the security cases
(traversal, archive bombs, malformed files, code in a rule, the SQL console, SSRF, a misbehaving
model, credential exposure, two processes writing one dataset, backup and restore, the interface
route, a container published on loopback). Two more files came from running Alpaca for real:
`test_v6_alpaca.py` (a session the provider holds only in part, the zero multiplier, volume on the
consolidated tape, bars rebuilt from trades, two providers compared, paging and the rate limit, the
download command) and `test_v6_instance.py` (the lease: a live copy on another kernel keeps the
database closed, liveness is the counter moving and not the clock, a wrong claim is refused, a
frozen holder yields, two real processes, standby in the web application, credentials on both
sides of a container boundary). The browser suite gained six tests: coverage before profitability,
data readiness and the provider's state, the forward ledger, the two-step ML study, the standby
page, and a key stored where this copy cannot read it.

V7 adds 128 tests in thirteen files (`tests/test_v7_*.py`): per-signal readiness and on-demand expansion without
substitution (partial sessions, missing expirations and strikes, gaps, stale prints, multi-day positions, a strike
the first fetch did not reach, a contract dated on a day the market was closed); the collector on a provider that keeps expired contracts; the Databento adapter
and its cost arithmetic against a recorded transport; execution on individual prints (latency, conditions, size,
leg timing, which of target and stop came first); experiments (expansion by arithmetic, the bound, shared signal
scans, stability, the earlier/later split); the engine additions and their equality with the previous engine; the
form planner for local models and the cross-check; exit clauses and the other reader fixes; the replay, the tear
sheet and the fills ledger; incremental forward validation against a continuous run; and the questions typed into
the running application that it had answered wrongly. The sealed sentences of `strata/ai/evalset_v7.py` are held by
hash: a test fails if one is edited. The browser suite gained four tests (28 in all): the desk, a grid from one
sentence, replay and collector, and the first-candle question with its correction.

**`strata validate`** starts from an empty data directory and uses free, keyless sources only:

| # | Step | Result on this build |
|---|---|---|
| 1 | The data directory starts empty | no datasets, runs or credentials |
| 2 | Download a small actual SPY dataset | 8,514 daily bars since 1993 and 7,800 one-minute bars (0.8 MB) |
| 3 | Verify the stored candles | 6,570 closes compared with an independent source, 99.97% within 0.1%; 20 minute sessions agree with their daily bar |
| 4 | Download legitimate option observations | 2,609 one-minute trade bars for 18 contracts, only for the sessions and strikes the strategy needs |
| 5 | Run a hand-written strategy | 3 trades, every fill an observed trade print |
| 6 | Run the same strategy written as a sentence | read by the built-in interpreter, 3 trades |
| 7 | Both produce identical results | same contracts, times, prices, commissions and P&L; configurations equal in every setting that affects behaviour |
| 8 | Premiums match the source records | 6 fill prices recomputed from stored bars without the engine and matched against freshly downloaded contract histories |
| 9 | Interrupted downloads are never marked complete | connection cut after 2 requests: 2 of 6 contracts recorded, 4 reported failed; the resume fetched only the missing 4, no duplicates |
| 10 | No simulated data anywhere | every dataset has a licence and manifest; every run priced on observed trade prints |

The figures in steps 2 to 9 depend on the day it is run. A step that cannot reach a provider
fails; it is never skipped.

**Live tests** (`STRATA_LIVE=1`): Yahoo bars, Cboe VIX, the independent price archive, Yahoo
option trades and the validation command need only network access. Alpaca and each language
model run when their key is in the environment and otherwise report themselves as skipped.

**Browser tests** drive the built app in a real browser against a small seeded fixture store
with known answers: asking a question and opening the observations behind a number, the
calendar and day replay, trade-priced follow-ups, skipped signals, exports, review mode with a
clarifying question and the real-day preview, an unsupported clause, pinned comparison, and
write-only credentials.

**CI** (`.github/workflows/ci.yml`): backend tests, reproducibility and look-ahead tests,
frontend type check and build, browser tests; the live job runs weekly and on request.

Acceptance prompts, run through the browser on real SPY history for this build:

| Prompt | Outcome |
|---|---|
| How often does SPY rise 1% after a 3% down day? | market study: 68 of 105 sessions since 1993 (64.8%, interval 55.3% to 73.2%) against 17.3% on all sessions |
| Compare that with 2% and 4% down days. | three variants on one chart with intervals and baseline; warns about picking the best of several |
| What time of day does SPY usually hit the target? | answered from the sessions that have intraday bars, stating how few those are |
| Show every qualifying historical session. | the 105 sessions, sortable, each replayable |
| Test ATM 0DTE calls on those days using historical option trade prices. | 1 of 105 qualifying sessions has free option prints; that trade is shown and the other 104 are listed as not testable, not as losses |
| Compare the results with 7DTE calls. | new version, before/after, same exit kept and disclosed |
| Include commissions and conservative slippage. | new version with the cost assumptions listed |
| Show me every skipped signal and why it was skipped. | 104 signals, each with its reason |
| Test whether the results hold up out of sample. | split run; reports that only one side has option data, so there is nothing to compare |
| Export the complete research report. | HTML, Markdown, JSON and CSV |

## Project layout
```
backend/strata/
  ai/          draft (schema, compiler), nl_rules + nl_stateful (built-in interpreter), research
               (investigations, follow-ups), llm (providers), explain (grounded text), agent,
               nl_graph (the composing reader), agent_v5 (graph, memory and registry follow-ups),
               V6: intent (one schema and seven stages for every request), evalset (150 written
               requests with their expected readings)
               V7: nl_experiment (a grid from one sentence), planner_form (the form a small local
               model fills in), evalset_v7 + eval_v7 (development sentences and the sealed ones,
               compared by where the rule fires on stored sessions)
  core/        calendar, Black-Scholes / American pricing, causal indicators
               V6: instance (one machine at a time opens a data folder: the lease, standby, the claim protocol)
               V12.1: single (one server at a time on a data folder of this computer: the lock a second one stops at)
  data/        store (datasets, manifests), migrate, catalog, planner (requirements, coverage,
               selective and adaptive acquisition), importers, bulk (streaming imports),
               providers/ (free sources, paid adapters, bench = live verification, market =
               the provider marketplace, cost estimates and V6 budget table, access = what an
               account's key actually returns), V6: readiness (the five capabilities and the
               data check before a run), quality (volume artefacts)
               V7: providers/databento (OPRA bid/ask sampled each minute: free checks, a priced
               sample, a budget), planner.signal_readiness (the engine's own checks per signal)
  engine/      models, market (point-in-time data, trade-print chains), expr (rule language),
               sequence (ordered stages), scan (signals only), rules, selection, execution,
               margin, portfolio, engine (event loop)
               V7: hires (the same decisions on individual trades)
  research/    pipeline (the seven stages), study, stats, discovery, explain_day, views
               (calendar, observations, comparison), report (HTML / Markdown / CSV)
               V4: robust (dependence-aware statistics), ledger (trials and holdouts), features
               (vectorised session features), hypothesis (plans, option structures), sensitivity,
               encyclopedia, reasoning, challenge (adversarial review), execution (stress ladder)
               V5: graph (typed research graphs), evidence (the one comparison every analysis
               uses), matching (matched comparisons), patterns (event explorer), registry
               (cross-notebook trials and holdouts), memory (findings), ml (optional), forward
               (frozen experiments), signals (saved signal lists)
               V6: usecase (the original question on stored observations)
               V7: experiment (bounded grids, shared signal scans, stability), performance (the
               tear sheet, the fills ledger, the baseline), replay (stored bars, levels, a trade
               over them), obscompare (quotes against trade prints)
  audit/       V6: reference (an independent simulator that shares no code with the engine),
               bars (missing minutes, early closes, DST, volume artefacts, mixed feeds, two feeds against
               each other), options (stored option bars against the calendar, against the provider's
               individual trades, and one provider against another)
  collector/   the background market-data collector
  backup.py    V6: `strata backup` / `strata restore`
  bench.py     the `strata bench` command; V7: bench_real.py (`strata bench --dataset`, on the stored history)
  analytics/ · optimize/ · portfolio/
  api/         FastAPI app, research_api, v4_api, v5_api, v6_api, v7_api, ide (strategy IDE: compact form, section
               edits, debugger), launch (jobs + caching), settings (credential stores), notify, db
               V12.1: desktop_api (GET /api/desktop: who started this engine, what closing Strata does, what is running)
  desktop.py   V12.1: what the Mac application asks the Python side (`python -m strata.desktop where | interface |
               diagnostics | updates | update | stamp`), each answered as one line of JSON
  validate.py  the `strata validate` command
  plan/        V11-V12: the research plan (schema, study and backtest calculators, the audit, toolkit = the assistant's
               tools, library); V13: affected (which later corrections can change a stored result: `stale`, `notices`)
  futures/     V13: contracts, sessions, store and importers, the bar-by-bar engine and a separately written reference,
               price-path studies, plans and tools (docs/FUTURES.md, FUTURES_DESIGN.md)
  account/     V13: account rules, one account, the pass rate over every start, Monte Carlo (docs/ACCOUNT.md)
  lab/         V13: the research laboratory: protocol, registry, strategies, statistics, leaderboard, merge and
               reclassify, investigations (docs/LAB.md); api/lab_api, futures_api, account_api serve their pages
backend/tests/ unit suite, test_live.py (opt-in), test_reproducibility.py, e2e_seed.py
frontend/src/  pages/lab (research workspace, Canvas, Research and Graph views), pages/explore
               (Patterns, Findings, MlLab), pages/build (Ide, CodeEditor), pages/validate (Forward,
               Registry), pages/research (Sensitivity, Encyclopedia), pages/data (Collector,
               Marketplace, bulk import, Readiness), pages/builder, pages/results …
               pages/lab/Coverage.tsx: the coverage block, stage rail, data check, fills, budget
               V7 pages/lab: Ticket (the reading under the command line), Experiment (the grid),
               Performance (tear sheet, fills, execution check), ReplayView
               V13 pages/v13: Discover (the research record), Futures and its result page, Account
benchmarks/    baseline.json, history.jsonl (backend), frontend.jsonl (browser render times),
               dataset_latest.json + dataset_history.jsonl (the stored history, V7)
docs/          V7_REPORT.md and v7_evidence/ (what was measured, file by file); V13_REPORT.md, V13_AUDIT.md and
               v13_evidence/ (V13: the report, every defect and its correction, the evidence)
frontend/e2e/  browser tests            .github/workflows/ci.yml
macos/         V12.1: the Mac application. Sources/ (Swift: Engine = finding, starting, watching and stopping the
               engine; Proc = processes; App, Window, Panels = menus, the window, logs and updates; Scrub = cleaning
               what is copied), icon/ (the icon is drawn by a program), build.sh (build, install, swap),
               TestSupport/ + lifecycle_test.py (the application's own tests; a Mac with a screen, not part of CI)
scripts/       setup.sh · dev.sh · init_db.sh · docker-entrypoint.sh
```

## Known limitations
- **The strategy this project started from can be run on 5 of its 105 qualifying sessions**, the ones
  since 2024-01-18, where intraday option trade prices are stored. Five trades say nothing about
  it. Everything earlier waits on intraday option prices no free source holds: see
  [What is still out of reach](#what-is-still-out-of-reach). Alpaca is the only key-gated provider
  reached from this installation; the others' coverage is what they publish, not what was measured.
- **The reader is right about two times in five on wording it has not seen.** On V9's sealed set
  (55 answerable messages, written before V9 and scored once): 19 read correctly by the built-in
  readers, 21 with the local model consulted second, 26 with it reading first; 11 to 15 were
  answered as a different question without saying so (V7's sealed set: 16 of 34). The worst kinds:
  a question read as a different kind of question, a clock time or an option's gain read as a move
  in the stock, and plain questions taken by the older research-plan readers. Check the reading
  each answer states before relying on it ([docs/V9_REPORT.md](docs/V9_REPORT.md#the-sealed-v9-set)).
- **No figure includes the bid/ask spread.** Every option result is on trade prints. The quote
  comparison is built and blocked on a Databento key; what was measured instead is the first
  individual print after each decision.
- **A grid does not fetch what it is missing.** Each cell reports the signals the stored data could
  not price. Run the single strategy to fetch them, then the grid again.
- **Far expirations are thin.** A 30- or 90-day leg often has no print near the entry or the exit;
  runs report those sessions as not priced. Deep in-the-money weeklies rarely print at all.
- **The reference simulator is a second opinion, not a second engine.** It covers option
  positions on one underlying with the exit rules in its docstring. Agreement with it is evidence
  for those cases only.
- **One copy at a time on a data folder.** A process on the computer and one in a container do not
  see each other's file locks or SQLite's shared memory, so they cannot share a database. The lease
  in `<data>/instance.json` enforces it for every copy that knows about it (version 6 on): the
  second copy stands by. A container built from an older version does not know the lease and must
  be rebuilt or stopped. The application and the collector may run together when both are native
  or both in Docker.
- **Free intraday option history is shallow.** Yahoo serves option trade bars only for contracts
  still listed or expired within about a day, and its bars behave like samples of the last price;
  Alpaca's free plan reaches back to 2024-01-18 on trade bars, with seven early sessions incomplete
  at the provider. Before that, intraday option backtests need a paid provider or imported files.
  A request that reaches further back is told so. A rule that fires a few times a year (the
  original 3% rule: five sessions since 2024) cannot be tested on this history however complete it is.
- **The stored option set is a band, not the whole chain.** The bulk download holds contracts
  within 3% of the previous close expiring within 7 days. After a gap open the at-the-money strike
  can lie outside it; the lab and `strata usecase --acquire` fetch the contracts around the price
  at the signal for the sessions a strategy needs, and a contract that is not stored is reported
  as not stored, never priced another way.
- **Trade prints are not quotes.** A trade-priced backtest cannot know the spread that was
  available. It refuses stale prints and reports executability, but it is still an
  approximation of what could have been filled.
- **Not exercised against live endpoints here:** the paid-provider adapters (Massive, Databento,
  ThetaData, ORATS) and the language-model providers (mocked transport plus opt-in live tests).
  Alpaca and the macOS Keychain were exercised for real on 2026-11-25, for SPY, QQQ and IWM.
- **Two free sources disagree about option minutes.** Where Alpaca and Yahoo hold the same contract
  and minute, the close differs on 45% of them. Alpaca's bars reproduce from its own trade records
  and are used first; no third source was available to settle which is closer to the tape.
- **Language models.** Cancellation is checked between requests, not in the middle of one.
  Gemini uses JSON mode without a schema. No hosted model has been measured on V7's tools (no
  key). A small local model fails the full planner; it is given a form of typed fields instead
  and used as a second reader, which costs several seconds a request and asks about some
  readings that were right (5 or 6 of 34).
- **The reader composes, but it is still a reader.** Questions are built from subjects, time
  spans and predicates it knows; a phrase outside them is reported as not understood, and the
  graph can be written directly or proposed by a configured language model. The seven Hypothesis
  Lab families remain as shortcuts.
- **The one worked example found no edge.** The session above is a faithful record: the pattern
  is "suggestive" at best and does not survive option costs. V5 was built to say that plainly.
- **Forward validation needs time.** An experiment frozen today has no forward evidence until
  sessions exist after it. With Alpaca as the source a session missed by the collector is
  collected later (expired contracts stay available); with Yahoo it usually cannot be.
- **Staged exits, ATR exits and hedges are simulated at the engine's tick**, on the bars and
  option prices stored. On end-of-day option data only close-to-close behaviour can be priced.
- **The ML page predicts the underlying's outcome.** It is not an option-profit model, and on the
  default study it reports no out-of-sample skill.
- **The option stage is only as wide as the option data.** End-of-day quotes (2020-2025 for SPY)
  can price entries at the close; entries at the open or intraday need trade prints, which
  exist only where they were collected. Coverage is stated per signal and reviewed as a bias.
- **SPX options** have no free source here and no strike grid configured; SPX is supported
  through imported files.
- **The volatility control is coarse.** Four fixed bands of the volatility index's previous close.
- **Bootstrap intervals are approximations.** They are calibrated in tests at realistic sample
  sizes and still under-cover when dependence is extreme or weeks are few.
- **The registry knows what Strata ran, not what you read elsewhere.** A new notebook's final
  period on dates other notebooks already evaluated is reported as not independent, but the
  registry cannot know what was learned outside the application.
- **The collector needs a machine that is awake** to collect. With Alpaca as its source the next
  cycle picks up every session since the last stored one; with Yahoo a laptop that sleeps through
  the close misses that session for good, and the collector says so.
- **Free intraday underlying history from Yahoo is short** (about a month of 1-minute bars). It is
  not short in Strata once Alpaca is used: a free Alpaca key reaches back to 2016-01-04 for
  1-minute stock bars (Market data above), and the data folder V13 was built against stores
  one-minute bars of SPY, QQQ and IWM from 2016. Sessions without fine enough bars are excluded
  and counted, not treated as "no signal".
- **Modeled premiums** ignore real skew dynamics, liquidity and event pricing. They are estimates.
- **The built-in interpreter** understands common phrasings, not arbitrary English. When it
  cannot read part of a request it quotes that part rather than guessing.
- **Margin** is strategy-based Reg-T, not portfolio margin. Special dividends and mergers are
  not modelled. Ordinary dividends on shares held in a position are not paid either; the amount
  left out is stated on the result (`dividends_left_out`).
- **A price exit waits for every leg.** A target or stop is carried out only at a minute when every
  leg has a trade at most five minutes old; on thin wings that can be much later than the level was
  reached (one condor result: 10 of 622 trades late, longest 82 minutes). The result says how late.
- **Futures history is a sample**: 67 trade dates of one front contract (2026-09-10 to 2026-12-11),
  delayed bars collected once. Every futures figure describes that quarter only. Longer history
  needs your own purchase and an import.
- **The ladder-gap rule can refuse a listed strike** on ladders mixing $0.50, $1 and $2.50 rungs (the
  moment is skipped, never traded on another strike).
- **Scale.** Application state uses SQLite; single user.
