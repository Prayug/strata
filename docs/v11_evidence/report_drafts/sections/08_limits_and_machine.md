## What V11 does not do, and what changes on your machine

### What V11 does not do

**The stored history limits what can be tested.** Of what this machine holds, a plan can use daily and one-minute bars of SPY, QQQ and IWM;
one-minute option trade bars for all three from 2024-01-18 to 2026-11-27 (718 sessions with stored trades, strikes
within about 3% of the previous close); end-of-day option quotes for SPY only, from 2020-01-02 to 2025-12-12; the VIX
daily; and synthetic demonstration instruments. (The store also holds option data from two other sources, `optionsdx`
and `yahoo_options`, which a plan's backtest does not read.) Of the 775,697 rows of the index of stored option trades
(one for each contract fetched on a session, with or without trades), 773,046 are for expirations 0 to 7 days out: SPY 333,171 of 335,734, QQQ all 303,809, IWM 136,066 of
136,154. The other 2,651 are few and scattered (2,563 of SPY's, on 142 sessions, and 88 of IWM's, on 7; the index lists 719 sessions for each instrument, one more than the 718 that hold a trade). The 7 days are a rule of the
research plan, not of the engine, and the plan counts them to the day a leg's expiration names (so many days or sessions on, a weekday, a date), not to the contract its `pick` then takes when nothing expires on that day. Left to choose its prices, a plan uses the one-minute trades only when, for every leg, that day can be at most 7 days after the entry. Otherwise the end-of-day quotes are chosen for it; they are stored for SPY only and price only entries and exits at the close, so a plan with an entry or exit during the day is then refused, with the ways out named, and a plan on QQQ or IWM is then refused as well. A plan that asks
for the one-minute trades by name is refused on this ground when, for a leg whose expiration is given in days, in sessions or as a weekday, that day is always more than 7 days after the entry. A leg given as an exact date, or one for which that day is more than 7 days out on some entries only, is not refused on this ground; such a plan runs on the one-minute trades, where a leg that far from expiring seldom has a stored row (the figures above). Two examples that were run: asked for by name, a leg of 10 days with the pick `at_most` is refused; left to choose, a leg of 5 days with the pick `at_least` is priced on the one-minute trades. The engine of the older path has no such bound and takes the stored expiration a strategy asks for, when there is one.
<!-- sources: docs/v11_evidence/results/after_tally/stored_option_contracts.md:9-17 (rows by days to expiration; the end-of-day quotes); the index files data/market/datasets/alpaca/{SPY,QQQ,IWM}/options/trade/1m/v1/index.parquet read on 2026-12-06 (719 dates each, 2024-01-18 to 2026-11-27, 718 with a traded row; 2024-02-02 has none); the folders alpaca/{SPY,QQQ,IWM}, yahoo/{SPY,QQQ,IWM,VIX}, yahoo_options/{SPY,QQQ}, optionsdx/SPY, github_eod/SPY, cboe/VIX and synthetic/{DEMO,DEMOVIX,DEMOX} seen with ls; whose rule the 7 days are: backend/strata/plan/prices.py (INTRADAY_MAX_DAYS, price_mode), backend/strata/plan/validate.py:972 (on end-of-day quotes a plan whose entries and exit are not all at the close is refused) and :1034-1045 (`prices` "intraday": refused when the fewest days a leg can be from its entry, `_least_days` at :1087-1096, is more than 7; that is None for an exact date; neither it nor backend/strata/plan/prices.py reads `pick`, and the two examples in the text were tried on 2026-12-06), backend/strata/plan/backtest.py:117-134 (the refusal where the chosen kind of price is not stored for the instrument; `check_plan` gives it too, through `Toolkit._scope` at backend/strata/plan/toolkit.py:497: tried on 2026-12-06 with a plan on QQQ and one on IWM, each with a leg 10 days out, entered at the close and closed at the next close), backend/strata/engine/selection.py (_choose_expiration) and backend/strata/engine/models.py (dte); the sessions that hold the longer rows, and the width of the strike band as the application's collector measures it (median reach 3.08% SPY, 3.09% QQQ, 3.22% IWM): docs/v11_evidence/results/after_tally/stored_option_contracts_added.md -->

What follows for the user of a research plan left to choose its prices: an option position whose every leg names an expiration day that can be at most 7 days after its entry (counted as above) is tested on the
intraday trade prices, at the times the plan says, on SPY, QQQ or IWM. A position with a leg that names a later day, even on some entries only, is tested on recorded prices only through the
end-of-day quotes, so only on SPY and only within their dates, and then every entry and exit is at the close or the
position is held to expiration (a plan that asks for an estimate runs on theoretical prices instead, which are not
recorded ones); an exit on the underlying's move is not possible there. Fills at the bid, the ask or
the midpoint are not tested at all during the day, because only traded prices are stored intraday. On intraday prices
an entry at or before 09:30 is refused ("at the open" is written as 09:31, the first recorded prices), and an option
whose strike is outside the strikes stored for that day has no price.
<!-- sources: backend/strata/plan/guide.py:303-307; backend/strata/plan/guide.py:269; docs/PLAN_BACKTEST.md:94-95; docs/PLAN_BACKTEST.md:458-470; docs/PLAN_BACKTEST.md:289-290; which instruments have which prices: from the developer (fact 1) -->

**What is declined.** The guide tells the model to decline, and never to replace with something close: any other ticker,
index, future or crypto; a condition on another instrument (the VIX excepted); indicators such as RSI, MACD or Bollinger
bands; premarket and after-hours prices and the VIX during the day; event calendars (Fed days, CPI, earnings) unless the
user lists the dates; results shown in another time zone; live prices, forecasts and advice; an exit "when 21 days are
left". A plan's backtest does not model displayed size, partial fills, early assignment, delivery of shares or margin
calls (the plan path switches off what the engine has of them).
<!-- sources: backend/strata/plan/guide.py:106-113; backend/strata/plan/guide.py:317-319; docs/PLAN_BACKTEST.md:458-470 -->

**A result is withheld whole when a position could not be closed when the plan says.** If a leg has no stored price on
the session its exit falls on, the exit is filled on a later session, the audit's late-exit check fails, and no figure
is given. When that is the only check that failed, the headline says how many trades could not be closed (or, when
every exit checked failed, says that and no number), and the first note says this is a limit of the recorded prices.
Nothing is guessed.
<!-- sources: docs/PLAN_BACKTEST.md:289-292; docs/PLAN_BACKTEST.md:408-411; backend/strata/plan/result.py (the headline of a backtest withheld on late_exits alone); backend/strata/plan/backtest.py (the first note, given when late_exits is the only failed check) -->

This is not rare. The collector stores, for each session, a band of strikes around that session's price, so a
contract entered on one session can have no row on a later one. Counted over the contracts first stored 1 to 7 days
before they expire: on 19.6% (SPY), 26.3% (QQQ) and 24.5% (IWM) of the later sessions up to expiration the contract
has no row at all, and the share grows with every session held. A position held for several sessions with a leg away
from the money therefore often cannot be closed on the session the plan names. In the evaluation this withheld three
results of `tools-claude` (`harper/hp-11#1`, `quinn/qn-22#1` and `blake/bk-17#1`; in the last, each of the 129 late exits has a leg with no stored row on the session the exit was due (on 2 of them the defect described next applied as well), and its one missed target comes from that defect alone). Storing prices for the contracts of
positions that are open would remove most of it; that is a change to the collector, not made in V11.
<!-- sources: docs/v11_evidence/results/after_tally/stored_option_contracts.md:19-41; docs/v11_evidence/eval/scoring_log.md:1169-1172; docs/v11_evidence/results/after_tally/bk17_exits.txt and bk17_band.txt (blake/bk-17#1: each of the 129 late exits has a leg with no row in the index on the session the exit was decided on, 127 of them decided on sessions stored whole and 2 on sessions held only in part; the missed target on 2024-02-26) -->

**Sessions the provider holds only in part blind a position that is already open.** Seven option sessions are
stored in part or, in the case of 2024-02-02, with no trade at all (the store's own record of sessions marks all seven as partial), the same seven for SPY, QQQ and IWM, all between January and March 2024 (01-22, 01-23, 01-24, 01-29, 02-02, 02-26, 03-15).
The engine takes no entry on such a session, which is the documented rule, and it also reads no option prices there for positions
that are open: a target or a stop that would have been reached there is not acted on, and an exit by the clock that falls there is carried out
only on a later session. This is a defect of the engine, older than V11, and it was left in place. On a research plan the audit of
the trades reads the stored bars itself, sees the late exit, and the result is withheld, as it was for
`devon/dv-08#1` (one trade of 109, $4.12 of -$9,379.61). On the older path nothing catches it. Its full re-pricing covers only one long call or put bought and
sold by the clock on the same day; any other backtest that has trades gets a lesser check (its entry prices are found again in the raw option files and each trade's result is added up again). When that check passes, the answer is shown as "Partly verified", with words saying that exits before expiration were not derived again; when it finds a difference, the answer is withheld; a backtest with no trades, or one of which no fill can be read again, is shown as "Not independently verified". A plan with no position open across one of those sessions
is not affected: the same plan started on 2024-01-25 runs and is confirmed.
<!-- sources: docs/v11_evidence/results/after_tally/withheld_results.json (devon/dv-08#1: cause, the seven sessions, re-run from 2024-01-25 confirmed); docs/v11_evidence/eval/scoring_log.md:1176-1180; the older path's check: backend/strata/research/verify.py:207-229 (covered only: one long call or put, dte 0, entry and exit by the clock; otherwise not_covered), backend/strata/ai/agent_v8.py:1172-1183 (a backtest that is not covered and has trades gets the check of its fills), backend/strata/research/verify.py:367-447 (that check: "partly" with its sentence, "differs", or not covered when there are no trades or no fill could be read again), backend/strata/ai/agent_v8.py:1190 (a check that differs withholds the answer) and frontend/src/pages/v8/Answer.tsx:31 (the line shown) -->

**What a plan or a result cannot ask for.** A backtest result holds no percentiles of its trades' results, no share
of trades at the maximum loss and no result by month, and a plan cannot ask for them; an assistant that follows its
instructions will not tally the trade list by hand (two turns of the evaluation, `devon/dv-16#1` and
`quinn/qn-12#1`). A price-history plan cannot take a session's high or low from the daily record when one-minute
bars exist, cannot take a bar's open at a minute other than 09:30, takes the first time a high or low was reached and
cannot ask for the last, and has no test that shuffles labels between two groups. A backtest that states no account size runs on $100,000, and entries are skipped when buying power runs out
(on `quinn/qn-03#1` 1,027 entries from July 2024; the reply said so). An interval that a result shows to two decimals
can come out one digit different if a reader rounds the shown figure again.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1239-1246 (dv-16#1, qn-12#1, qn-03#1); docs/v11_evidence/results/after_tally/v10_audit_on_plan_path.json (what the plan language cannot ask for; the double rounding) -->

**A small local model may not write a valid plan.** After four plans in one turn that cannot be used as written, the
research agent stops and tells the user that this is a limit of the model, not a statement about what can be
calculated, and suggests asking again in other words or choosing a more capable model under Settings. A decline that
comes after such plans, with nothing run, says that it may be the model's own difficulty. The local models present are
qwen3:8b, granite3.3:8b, gemma3:12b, gemma3:4b, qwen3:4b and qwen2.5vl:7b; no model was downloaded for V11. No hosted model key is configured and
no paid model call was made in V11, so the in-app agent with a hosted model has not been evaluated, and nothing stands
in for it. In the evaluation qwen3:8b, given the tools, returned no usable reply on 43 of the 161 supported turns
and read 10 of them correctly at the first attempt.
<!-- sources: backend/strata/ai/toolagent.py:40; backend/strata/ai/toolagent.py:767-772; backend/strata/ai/toolagent.py:1019-1020; backend/strata/ai/toolagent.py:1127-1131; models and hosted-model facts: from the developer (facts 2 and 4) -->
<!-- sources (the evaluation's figures): docs/v11_evidence/results/tables.md (tools-local: E 43, right at the first attempt 10 of 161) -->

**Nothing here places a trade or reads a brokerage account.** The MCP server and the plan command line have no order,
account or trading code behind any tool, and no network. In the application, every request to a data provider is a GET,
and the requests to Alpaca go through two functions (the one that fetches data and the one that tests what a key can
reach) that refuse the paths that place, change or list orders and positions or move money. The
application's Alpaca key is used for market data and for the read-only option contract listing, which is also how it
finds which host, paper or live, accepts the key.
<!-- sources: docs/MCP.md:108-109; docs/MCP.md:146-147; backend/strata/data/providers/sources.py:70-88 (http_get); backend/strata/data/providers/access.py:76-84 (probe); backend/strata/data/providers/base.py:63, vendors.py:45, 141, databento.py:86, sources.py:512 (the requests that do not go through http_get or probe: each a GET, with no such check; the other requests of sources.py and bench.py go through http_get); backend/strata/data/providers/sources.py:1108-1121 -->

**Who reads a message is a setting, and its default follows the model.** Every page that sends a message sends it to a
research session through one route, and the setting `ai.engine` decides there who reads it. Its default, `auto`, gives
the message to the tool-using agent when the model chosen under Settings can use tools, otherwise to the built-in rules,
the path before V11; `rules` and `tools` force one or the other. No page calls the preview route `/api/ai/interpret`,
which still uses the built-in rules directly. One consequence follows from the evaluation. A small local model that can
use tools (qwen3:8b is one) gets the agent under `auto`, and with that model the agent read fewer requests correctly
than the built-in rules (6.2% against 11.8% of the supported turns at the first attempt) while answering a different
question without saying so less often (8.7% against 20.5%). Which of the two a user without a capable model should get
by default is a product decision that V11 leaves open; the setting is under Settings.
<!-- sources: backend/strata/api/app.py:700-704 (the one route); backend/strata/ai/agent.py:2123-2129 (the decision); backend/strata/ai/toolagent.py:94-102; backend/strata/ai/toolchat.py:54-67 (a local model can use tools when its server says so); backend/strata/api/settings.py:72-75; backend/strata/api/app.py:754-759; grep "/api/ai/" frontend/src (no page calls interpret); docs/v11_evidence/results/tables.md (6.2%, 11.8%, 8.7%, 20.5%) -->

**Known limits that were kept.** Whether a clock time said in another zone is one New York time is decided by the static
check on one sample year (2025), while the reading that is shown works over every day from 2016 to 2030. The two can
differ for a zone whose own rules changed in another year (the code names Brazil 2019, Mexico 2022 and Kazakhstan
2024). When a target or a stop decides an exit on the session the position ends, and the position is finished by that
session's settlement, the audit counts the exit "not checkable", because the prices at the decision are not in the
record; it is never counted as passed. This is the documented policy.
<!-- sources: backend/strata/plan/validate.py:23; backend/strata/plan/render.py:137-140; backend/strata/plan/audit.py:842-862; docs/PLAN_BACKTEST.md:293-302; docs/PLAN_BACKTEST.md:399; from the developer (fact 8) -->

### Tests

The V11 test files, from their module docstrings. The last twelve were added after the evaluation:

| file | what it covers |
|---|---|
| `test_v11_agree.py` | the comparison of the two calculations: every field of a real result is changed in turn and each change must be reported |
| `test_v11_audit_answers.py` | answer defects traced by the V10 audit (stops, listing days, comparisons without a target, disagreeing recalculations) |
| `test_v11_audit_leftovers.py` | the remaining V10 audit defects, each answer sentence first reproduced with the re-verification's inputs |
| `test_v11_audit_levels.py` | one definition of "below the previous session's low" in every calculation |
| `test_v11_audit_sizing.py` | a risk size is no longer switched to the stop's loss without the user's words |
| `test_v11_backtest.py` | a backtest plan compiled, read back, run and accounted for on a hand-written store |
| `test_v11_edges.py` | every edge rule of PLAN_CALCULATION.md, worked by hand, on both study calculators |
| `test_v11_fuzz.py` | the two study calculators agree on seeded random plans over a store made for trouble |
| `test_v11_guide.py` | every guide example is accepted and renders, the guide names only schema fields and values, and it stays short |
| `test_v11_heldout_tool.py` | the parts of the evaluation run tool whose mistakes would change a measurement |
| `test_v11_mcp.py` | the MCP server as a child process, driven by the SDK's own client |
| `test_v11_plan_api.py` | the plan routes and the research agent end to end over HTTP with a scripted model |
| `test_v11_plan_audit.py` | the independent backtest audit: one change at a time, each caught |
| `test_v11_plan_cli.py` | checking and running a plan from the command line |
| `test_v11_recheck.py` | the second study calculation against hand-worked answers |
| `test_v11_regression.py` | the permanent regression set (below) |
| `test_v11_render.py` | the plain-English reading: complete, exact, plain |
| `test_v11_schema.py` | schema rules no other file pins |
| `test_v11_study.py` | the first study calculation against hand-worked answers |
| `test_v11_toolagent.py` | the agent's own rules: confirmation, the number check, limits, memory |
| `test_v11_toolkit.py` | the toolkit's contract: refusals with place and remedy; nothing a caller sends names a file, reaches a credential or escapes the results folder |
| `test_v11_toolkit_backtest.py` | the toolkit on backtests; a withheld backtest's trades are never handed over as a result |
| `test_v11_validate.py` | each static check: a plan that breaks it and the nearest that does not |
| `test_v11_worker.py` | time, memory, concurrency and a credential-free environment for a calculation |
| `test_v11_spend.py` | the spending limit for hosted models: a used-up limit refuses before the provider is called, a local model is never refused, a hosted model without a usable price is costed high, usage older than 30 days does not count, no stored limit or price lets a call through by not being a usable number, and a stored table of prices that cannot be read refuses every hosted call |
| `test_v11_v10_audit_plans.py` | the 26 answers V10's auditor recalculated, written as 57 plans and set beside the auditor's figures |
| `test_v11_posteval_engine.py` | a clock exit, a days-to-expiration exit and a maximum hold at exactly the session's close are a sale at the close |
| `test_v11_posteval_reference.py` | the independent re-pricing prices an exit at exactly the close as it prices one after it |
| `test_v11_posteval_close.py` | the older path's check re-prices "sell at the close" at the time that was run, the engine and the re-pricing then agree, and the check's text counts the exits that were valued at the close and not re-priced from a print |
| `test_v11_posteval_plan.py` | an exit "at the close, N sessions later" is made at that session's own close, and the read-back rejects another clock |
| `test_v11_posteval_withheld.py` | a withheld result names what failed and holds no value of either calculation outside the one place for unconfirmed values: the headline, the answer, every tool's reply and error, and what the model inside the application is given |
| `test_v11_posteval_exit_basis.py` | the engine's record of how a leg's exit was priced, and what the execution log and the trade rows say of it, also for a result stored without that record |
| `test_v11_posteval_capped_study.py` | the answer of an older-path study with more qualifying sessions than its stored list keeps; the range of a share at its ends |
| `test_v11_posteval_capped_readers.py` | every other reader of such a study, and the calendar's reading of a leg stored by older code |
| `test_v11_posteval_tail.py` | the older path's answer to "how much is explained by volatility?", read in both directions, and the grade the review of a study gives it |
| `test_v11_entrypoint.py` | the image's start-up script, run with stand-in programs: nothing is prepared or printed before a tool command, and the forms it recognises |
<!-- sources: the module docstrings of the 36 files backend/tests/test_v11_*.py (ls); the twelve added after the evaluation: docs/v11_evidence/post_evaluation/changed_files.md -->

**What was run, on the code as it is now.** After the last change to the code (06:11 on 2026-12-06) the whole backend
suite gave 3,127 passed and 272 skipped, in under four minutes. The skips are 259 tests that need the stored market
history and are run at their own level (201 in `test_v11_regression.py`, 57 in `test_v11_v10_audit_plans.py`, 1 in
`test_v11_posteval_plan.py`), 12 tests of live providers, which are opt-in (`STRATA_LIVE=1`), and 1 of `test_v8.py`,
whose development sets need the real history in the test's data folder. On the stored history: the 122 studies of the
regression set, the 57 plans of V10's audited answers and one check that every backtest plan of the regression set
still compiles and reads back, 180 passed (79 backtests are skipped at that level); then every plan of the regression
set that has a recorded result, 201 passed in about a quarter of an hour, each with the status and the reading
recorded for it before the evaluation, and the headline too for the 200 whose recorded result is not withheld. The interface builds, and the browser tests gave 55
passed. The same backend tests were also run against the tree as it was evaluated: 363 of them fail there and none on
the code as it is now, and every one of the 363 is a test that was added or changed after the evaluation. Passing
tests show that what the tests state holds. They do not show that nothing is wrong: the section "Changed after the
evaluation" says what seven reviews of the tested code still found.
<!-- sources: docs/v11_evidence/eval/scoring_log.md (the last entry: the runs of 06:14 to 06:28 on 2026-12-06 and their figures); docs/v11_evidence/post_evaluation/tests_on_frozen_code.md (3,127 / 0 / 272 now; of the same 3,399 tests 2,760 passed, 363 failed and 276 were skipped on the tree as evaluated, where the run's log gives 2,761 passed because it counts the one test added for that run; 301 failures in the twelve new files and 62 in older files, each marked added or changed after the evaluation); backend/tests/test_v11_regression.py:95-106 (what the history level compares); backend/tests/test_live.py (the opt-in mark) -->

**Kept away from your data and your keychain.** `tests/conftest.py` sets the secret store to a file, switches downloads
off, and gives the whole run a throw-away data folder whenever none is set or the one set is the repository's `data/`.
Before every test it sets the file store again and replaces the command runner, so a call to `security` or `secret-tool`
fails the test instead of reaching the operating system's credential store. `tests/test_data_folder_guard.py` holds the
rule: the default folder is not `data/`, preparing the database in a test that names no folder does not change `data/app.db`, a test that removes the
switch does not send the next one to the keychain, and the keychain commands are refused.
<!-- sources: backend/tests/conftest.py:8-28; backend/tests/conftest.py:31-48; backend/tests/test_data_folder_guard.py::test_the_default_data_folder_of_a_test_is_a_throw_away_one; ::test_recording_a_model_call_does_not_reach_the_real_database; ::test_a_test_that_damages_the_environment_does_not_send_the_next_one_to_the_keychain_2; ::test_the_operating_systems_credential_store_cannot_be_reached_from_a_test -->

**The permanent regression set.** `tests/data/v10_regression.jsonl` holds V10's 234 held-out turns, 162 of which V10
failed in scope, each with its author's intent, V10's verdict, and, where the V11 regression run answered it correctly,
the plan it ran. These questions have been seen, so passing them is not evidence of improvement; they are a floor.
Three levels: `pytest tests/test_v11_regression.py` checks, with no data, that every plan is still valid and still
reads back, but for the 5 that build on an earlier result; `STRATA_REGRESSION=studies pytest tests/test_v11_regression.py -k history` re-runs the studies on the stored
history; `STRATA_REGRESSION=all` adds the backtests (about a quarter of an hour in the last run on this machine, which ran
beside the other final test runs; an earlier run took about half an hour). The two history levels open the repository's
`data/market` for reading (or the data folder that `STRATA_REGRESSION_DATA` names) and write their results to a temporary
folder; where that history is absent they skip with "the stored market history is not here".
<!-- sources: backend/tests/test_v11_regression.py (the three levels, the data folder, the skip); the times: the logs of the runs of every plan on the stored history, given in the scoring log's last entry (the last run 867.84 s, 06:14:17 to 06:28:45 on 2026-12-06, while the other final runs were going; the run after the repairs 1,726.22 s, 02:38:44 to 03:07:31) -->

### What changes on your machine

| what | where | bound |
|---|---|---|
| plan results | `plan_results/` in the data folder (`data/plan_results/` by default; the MCP server and the command line take `--results-dir`) | one JSON file per result and a small `.head.json` beside it, named by a 12-character id the tools make; never a path from the caller. The id is a hash of the plan and of the state of the stored datasets it can read, so the same plan on unchanged data replaces its own file. Nothing deletes old results. Since a change made after the evaluation the folder is also bounded in size: when it already holds 2,048 MB (`--results-mb`, or the limit `results_mb`) a new study or backtest is refused with a `limit` error that says so, and nothing is removed for the user |
| the market store | `data/market/` | read only to every calculation; nothing is written by a study or a backtest, and the MCP server refuses to start on a folder that is not an existing store |
| saved research | `data/app.db` | opened read only by the tools |
<!-- sources: backend/strata/plan/toolkit.py:11-14; backend/strata/plan/toolkit.py:190-213; backend/strata/plan/toolkit.py:287-288; backend/strata/plan/toolkit.py:323-340; backend/strata/plan/result.py:87-89; backend/strata/mcp_server.py:57; backend/strata/mcp_server.py:87; docs/MCP.md:59-60; docs/MCP.md:104-106; backend/strata/plan/toolkit.py (`Limits.results_mb`, `Toolkit._room_for_a_result`), backend/strata/mcp_server.py (`--results-mb`), backend/tests/test_v11_toolkit.py; on this machine data/plan_results does not exist (ls, 2026-12-06) -->

**No MCP client is configured for you.** The repository ships no `.mcp.json`. `docs/MCP.md` gives the command for Claude
Code and the JSON block for Claude Desktop and other clients; a project-scoped `.mcp.json` is listed by Claude Code as
"Pending approval" until you approve it once in an interactive session, while a server added with `claude mcp add`
needs no such approval. The `mcp` package is an optional dependency, and `--self-test` checks the server before
anything is connected.
<!-- sources: docs/MCP.md:18-53; ls -a of the repository root and backend/ (no .mcp.json) -->

**Five incidents during V11.** In one full-suite run a pre-existing test wrote a fake `OPENAI_API_KEY` into the real
macOS Keychain (service "strata-research"). It was verified to be exactly the test's fake value and removed; the real
Alpaca entries were not touched. The tests now force the file store and a throw-away data folder (above). Separately,
604 of the 1,041 rows of the table `llm_usage` in `data/app.db` were written over time by provider tests (fake models,
zero or tiny token counts). They were left in place. Third, after the evaluation an agent correcting the MCP
server ran its self-test without naming a results folder, as its task had told it to, and the self-test's one study
was written to `data/plan_results/`, a folder that had not existed. The two files were checked to be that study and
removed with the folder; the self-test and every probe are now run with `--results-dir` or a throw-away data folder.
Fourth, two working copies of the repository made in the session's scratch folder for comparing changes had taken
the `.env` file with them; both copies of the file were deleted unread. Fifth, a backup archive of the tree, made at
23:31 on 2026-12-05 inside `docs/v11_evidence/_work_backup/` before the first change after the evaluation, held the
same file. It was found at 00:57 on 2026-12-06 by listing the archive's names; the archive was rewritten without the
file, which was never extracted or read. Nothing under `docs/v11_evidence/` had been committed or staged, that folder
of backups is now ignored by git and is removed with the report's working files, and none of the three copies left
the machine.
<!-- from the developer (fact 5, and the session of 2026-12-05 and 2026-12-06 for the third, fourth and fifth; the fifth: tar -tzf of the archive before and after, 1,038 and 1,037 entries; git ls-files docs/v11_evidence: none); the cause of the first is described in backend/tests/conftest.py:16-20 and :33-36, and backend/strata/plan/worker.py:27-28 -->

### What the work took

From the brief to a count taken at 11:57 on 2026-12-06, after the report's facts had been checked and the corrections
checked again, the developer's own conversation and 1,443 agents made 29,399 model replies. They read 3.87 billion
tokens from cache, wrote 127 million to it, took in 59 thousand that were not cached and produced 28.6 million.
**Nothing was billed by the token**: the session ran on the user's Claude plan, and no paid API call was made by the
application or by the developer. For comparison only, at the list prices of the API reference bundled with the client
the same tokens would come to about $2,400: about $1,420 for the 23,696 replies of Claude Opus 5.5 (the agents) and
about $980 for the 5,692 replies of Claude Fable 5.2 (the developer's conversation and the 23 agents of the first
three runs). Each reply's record states how long what it wrote to the cache is kept, which sets the price of writing
it: an hour for the developer's conversation, 5 minutes for the agents. The 116 agents of the `tools-claude` run are
in these counts, and that run is costed on its own under the evaluation's results. The developer's last replies, which
put this count into the report, appended the scoring log's last entry and handed the report over, came after the count
and are not in it.

The token figures given elsewhere in this report and in the scoring log for single runs of agents ("subagent tokens")
are another, much smaller measure: the size of each agent's conversation at its end, summed over the agents, as the
desktop application reports it when a run ends. It says how much the agents had read, not what the models processed.
<!-- sources: docs/v11_evidence/post_evaluation/session_tokens.md (the first table: 29,399 replies, 58,956 in not cached, 127,342,558 written to cache, 3,874,390,977 read from cache, 28,626,542 out, 1,443 agents; the table by model: 23,696 and 5,692 replies; the table at list price: $1,418.39, $977.09 and $2,395.48; the prices and where they were read; the last part: what the application's figure measures, checked on nine runs); docs/v11_evidence/results/after_tally/tools_claude_tokens.md (59 + 57 agents) -->

### Docker

The image builds the interface, installs the backend with its `ml` and `mcp` extras, and runs `strata serve` on port
8000; its entry script first prepares the database and, unless `STRATA_SKIP_FETCH=1`, downloads free daily and intraday
history. The compose file publishes the port on this computer only by default (`127.0.0.1:8000`, changed with
`STRATA_PUBLISH`). `strata mcp` is the same program as `python -m strata.mcp_server`, so the image holds the server.

As evaluated, `docs/MCP.md` did not say how to start the server from the image, and the entry script did its
preparation, and printed, before every command. Both were changed after the evaluation: `docs/MCP.md` gives the
`docker run` command, and for the four tool commands the entry script does nothing before the program starts. **None
of this was tried in a container.** The script was exercised with stand-in programs only; the image was not built and
no MCP client was connected to a container, because Docker was not running on this machine and starting it is the
user's choice. `docs/MCP.md` says so under the command, and gives the self-test to run in the container first.
<!-- sources: Dockerfile:1-29; scripts/docker-entrypoint.sh:1-37; docker-compose.yml:5-20; docs/MCP.md ("### In Docker (not tested)"); backend/strata/cli.py:465-471; docs/v11_evidence/post_evaluation/changes.diff (scripts/docker-entrypoint.sh, docs/MCP.md) -->

On this machine Docker's credential helper hangs, and a build needs a temporary `DOCKER_CONFIG`. That is the machine,
not the project.
<!-- from the developer (fact 7) -->
