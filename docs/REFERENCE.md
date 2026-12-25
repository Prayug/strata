# Reference: tools, rules, engine, tests, limits

Moved here from the README in version 14, unchanged but for this page's links. It describes the specialist tools (All tools in the sidebar), the
engine's assumptions, the commands, the tests and what is known not to work. The Mac application is described in the [README](../README.md).

- [Quick start](#quick-start)
- [Four research modes](#four-research-modes)
- [AI Strategy Lab](#ai-strategy-lab)
- [Market data](#market-data)
- [Rules and the expression language](#rules-and-the-expression-language)
- [Engine assumptions (read this)](#engine-assumptions-read-this)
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
working on Strata's own code. See [What V12.1 changes](HISTORY.md#what-v121-changes).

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
dataset version for every file. **Data → Get more** does all of this from the app.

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
    asked.parquet           when each of its contracts was first asked for
    listed.parquet          the strikes the provider's list had next to a contract, and when it was made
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
  target, and only when the store shows that no nearer one is missing: the provider's list of
  contracts had the strikes on both sides next to each other (engine 7.4.0), or it lies within half
  the ladder's spacing (7.2.2). Otherwise the moment is skipped as "a nearer strike may exist that is not
  stored". It is never filled from a far strike across a gap in the stored ladder, nor from a traded
  neighbour.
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
strata import file.csv --kind option_quotes --symbol SPY   # --dates month-first|day-first when 01/05/2026 can be both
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
cd backend && .venv/bin/python -m pytest          # about 8,400 tests, 14 to 20 min, no network; about 300 are skipped: they need the stored history, a live provider or Linux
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
  [What is still out of reach](HISTORY.md#what-is-still-out-of-reach). Alpaca is the only key-gated provider
  reached from this installation; the others' coverage is what they publish, not what was measured.
- **The reader is right about two times in five on wording it has not seen.** On V9's sealed set
  (55 answerable messages, written before V9 and scored once): 19 read correctly by the built-in
  readers, 21 with the local model consulted second, 26 with it reading first; 11 to 15 were
  answered as a different question without saying so (V7's sealed set: 16 of 34). The worst kinds:
  a question read as a different kind of question, a clock time or an option's gain read as a move
  in the stock, and plain questions taken by the older research-plan readers. Check the reading
  each answer states before relying on it ([docs/V9_REPORT.md](V9_REPORT.md#the-sealed-v9-set)).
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
