## What answers a question now

V9 and V10 tried to read English with Strata's own code: rules, and then a model reader checked against the rules. V11
stops doing that for new work. A language model reads the request and writes a research plan, which is one JSON object
of typed parts. Strata's tools check the plan, read it back in plain English, calculate it and verify the calculation.
The model decides what the user meant; the tools decide nothing about the user's words. What a plan cannot say is
refused, never approximated.
<!-- sources: backend/strata/plan/toolkit.py:1-15; backend/strata/plan/schema.py:1-6; backend/strata/ai/toolagent.py:1-5 -->

The earlier readers are kept. Inside the application the setting `ai.engine` chooses who reads a message: "tools" (the
V11 agent), "rules" (the earlier path), or "auto", the default, which takes the tools when a model that can call tools is
set up and the rules otherwise. A rewrite of one part of a plan the V11 agent showed always goes to the V11 agent. When
the rules are chosen, the message goes down the earlier path, which still holds the V9 model reader and the built-in
readers. That path is not V10's code byte for byte: its files were changed to hand a message to the V11 agent when the
setting says so, to withhold an answer whose second calculation disagrees, to repair defects that V10's audit had
found or that V10's report had left open and, after the evaluation, defects that the evaluation and the reviews found. No reader for a new kind of question
was added (the counts are under "What was not grown"). A plan the V11 agent
showed and the user then answered with a plain yes is still run exactly as shown after a switch to the rules.
<!-- sources: backend/strata/ai/toolagent.py:93-102; backend/strata/api/settings.py:72-75; backend/strata/ai/agent.py:2120-2134; backend/strata/ai/agent.py:998-1006 -->
<!-- sources for "not byte for byte": git diff HEAD --numstat -- backend/strata/ai (agent.py, agent_v8.py, converse.py, draft.py, explain.py, intent.py, nl_rules.py, research.py changed); docs/v11_evidence/report_drafts/sections/01b_parser_growth.md -->

### The toolkit

There are 14 research tools. An outside assistant connected through the local MCP server is given these 14 and nothing
else: the server serves exactly this list. The model inside the application is given the same 14 and five tools of the
application's own (below). Every tool takes plain JSON and returns plain JSON; over MCP the guide of `plan_guide` is
sent as plain text. A failure is returned, not raised, as an `error` with a `kind` and a `message`, and where they apply
the `problems` (each a place in the plan and what is wrong there) and a `hint`; `check_plan` returns a refused plan as
`valid` false with the same message, problems and hint. A call to a name that is not a tool, or with an argument the
tool does not define, is refused. No tool interprets English. Three of them accept the user's request as an optional
`question`: `check_plan` ignores it, and the two run tools store it with the result. `list_research` takes a `search`
text, matched as one phrase, case ignored, against each item written as JSON, as it is listed (its field names, reference, kind, date, whole title and
summary, and for a stored result its status; a withheld result is listed with a fixed summary and not its stored headline; any character outside ASCII (an accented letter, a dash, a typographic apostrophe) is
escaped in that text, so a search that holds one finds nothing, and a quotation mark inside a title or summary is escaped too, so a quoted phrase is not found as written). No tool takes a file, a folder, a URL or a command, and none can place an order.
<!-- sources: backend/strata/plan/toolkit.py:932-962 (list_research: the search text is looked for in json.dumps of each listed item; WITHHELD_SUMMARY); backend/strata/plan/toolkit.py:8-14; backend/strata/plan/toolkit.py:63-69; backend/strata/plan/toolkit.py:297-320; backend/strata/plan/toolkit.py:1107-1160; backend/strata/plan/toolkit.py:595-605; backend/strata/plan/toolkit.py:645; backend/strata/plan/toolkit.py:875-904; backend/strata/mcp_server.py:95; backend/strata/mcp_server.py:98-126; backend/strata/ai/toolagent.py:943-944; backend/tests/test_v11_toolkit.py::test_no_tool_takes_a_file_a_folder_a_url_or_a_command; backend/tests/test_v11_toolkit.py::test_calls_that_are_not_tools_or_carry_unknown_arguments_are_refused -->

| tool | what it does | what it returns | calculates |
| --- | --- | --- | --- |
| `describe_data` | says what is stored, read from the store | each instrument's first and last dates of daily bars, one-minute bars and option prices; what is not stored; the limits | no |
| `plan_guide` | gives the guide for "study", "backtest" or "all" | the guide text; the backtest guide names the stored option prices, written from the store | no |
| `check_plan` | validates a plan without running it | `valid`, and either the reading, parts, assumptions and conventions, or the problems | no |
| `run_study` | runs a study plan with two independent calculations | `result_id`, `reading`, `headline`, `figures`, condition counts, notes; `withheld` if the two disagree | yes, twice |
| `run_backtest` | runs a backtest plan on recorded option prices (on theoretical ones when the plan asks for an estimate), with every trade audited | `result_id`, `reading`, `headline`, `figures`, the period tested, entries taken and skipped; `withheld` if a check fails | yes |
| `compare_results` | sets 2 to 6 stored results of one kind side by side | their figures, a difference with a significance test where one applies, every part other than the assumptions in which the plans differ | only the test, on stored figures |
| `get_rows` | lists the sessions behind a study result | one row per session with the observed values, at most 500 a call | yes: the observations are worked out by both calculations and withheld if they disagree |
| `get_bars` | shows one session of one instrument | the session's open, high, low, close, previous close, and its bars at a chosen step | yes: the session's figures come from both calculations; the bars are read from the store and grouped into steps once |
| `chart_data` | the one chart that shows a stored result best | bars, a histogram, lines or a table, ready to draw | only simple arithmetic on stored figures: the bins and counts of a histogram, differences of stored counts, a share as a percentage, a backtest's running profit (the stored equity less the starting capital) |
| `get_result` | a stored result again | its plan, reading and figures | no |
| `list_research` | what has been researched here | stored results, saved strategies, finished runs and findings, read only | no |
| `get_research` | one item of that list in full | the item, by its `ref` | no |
| `get_trades` | the trades of a backtest | one row per trade; of a withheld backtest the rows come only under `unconfirmed`, with a warning that they are not a result | no |
| `get_trade` | one trade in full | every leg's fills, cash, costs, reasons, and the independent recalculation of its profit or loss; of a withheld backtest, only under `unconfirmed` | no |
<!-- sources: backend/strata/plan/toolkit.py:1252-1300 (_chart_of, _bars_of) and backend/strata/plan/backtest.py:1456-1464 (chart): what chart_data works out; backend/strata/plan/toolkit.py:1107-1160; backend/strata/plan/toolkit.py:346-437; backend/strata/plan/toolkit.py:595-707; backend/strata/plan/toolkit.py:736-864; backend/strata/plan/toolkit.py:875-990 -->

Inside the application the model also has five tools of the application's own: `ask_user`, `propose_plan`,
`run_waiting_plan`, `decline` and `finish`. They are not served over MCP.
<!-- sources: backend/strata/ai/toolagent.py:3-4; backend/strata/ai/toolagent.py:118-140; backend/strata/mcp_server.py:115 -->

### The plan

A plan has one of two kinds. A **study** is a question about what the price did: `symbol` (SPY, QQQ or IWM; the store's instrument of generated
demonstration data, DEMO, is accepted too, and `describe_data` marks it as not market history), `period`
(dates, or `{"last": {"years": 5}}`, which the tools turn into dates before checking), `where` (conditions that must all
hold), `measure` (up to four on the same sessions), and either `split_by` (weekday, month, quarter, year, or buckets of a
value) or `groups` (two or more labelled sets of sessions side by side), and `assumptions`. A **backtest** is an options
position opened and closed by fixed rules on recorded option prices (or, when the user asks for an estimate, on
theoretical prices: `"prices": "modeled"`): `symbol`, `period`, `legs` (every option written out, each with an id,
side, right, quantity, strike and expiration) or two to four alternative `positions`, optional `shares`,
`entry` (times or a `trigger`, conditions, `max_open`), `exits` (target, stop, a move of the underlying, and exactly one
of a time, minutes after entry, or holding to expiration), `size`, `account`, `costs`, `prices` and `assumptions`.
<!-- sources: backend/strata/plan/schema.py:567-611; backend/strata/plan/schema.py:719-946; backend/strata/plan/toolkit.py:466-500; backend/strata/plan/guide.py:15-27; backend/strata/plan/guide.py:225-239; docs/PLAN_BACKTEST.md:12-27 -->

The parts compose. A value is one of 17 types (a session figure, a price at a moment, a window's high or low, VWAP, a
change, a level, arithmetic, the VIX, a time of day, a streak, a rolling statistic, a calendar fact and others). A
condition is one of 11 types, and `all`, `any`, `not` and `on_day` take other conditions inside them. A measure is one of
seven: frequency, statistics, time distribution, path, race, rows and count. Three examples from the guide:

- "spy gap up >.5%, how often does it fill same day": `where` compares `gap_percent` `>` 0.5, and the measure is a
  `frequency` whose outcome is that the price `touches` `prev_close` `at_or_below` between the open and the close.
- "After three down closes in a row": a `compare` whose left side is a `streak` of the condition "the day's change is
  below 0", ending on the session, `>=` 3; the measure is `statistics` of the `change` from the close to the close five
  sessions later.
- "When SPY closes below its 200-day average": the right side of a `compare` is a `rolling` mean of the close over 200
  sessions.
<!-- sources: backend/strata/plan/schema.py:328-331; backend/strata/plan/schema.py:447; backend/strata/plan/schema.py:523; backend/strata/plan/guide.py:124-133; backend/strata/plan/guide.py:191-195 -->

Every object of the plan forbids fields it does not define. A field the language does not have is refused as "not a
field here", with the fields that object does have, and either the nearest field name or the message that the plan has
no place for it and that the user must be told that part cannot be calculated, instead of it being left out. A type the
language deliberately lacks (RSI, MACD, an exponential average, implied volatility as a series, event calendars) is
refused with "cannot be calculated here", and the remedy for a simple moving average. A refused plan is not run and
leaves no result. For a backtest the check also applies the compiler's own refusals and its checks against the stored
data, so a reading is not shown for a plan the compiler refuses before it has looked for entries. One refusal comes
only from the run, because it depends on what the run finds: more than 10,000 sessions that meet the entry conditions.
<!-- sources: backend/strata/plan/schema.py:42-43; backend/strata/plan/toolkit.py:97-101; backend/strata/plan/toolkit.py:148-153; backend/strata/plan/toolkit.py:164-166; backend/strata/plan/toolkit.py:598-609 (the check applies backtest.refusals and the scope); backend/strata/plan/toolkit.py:547-575; backend/strata/plan/backtest.py:385-410; backend/strata/plan/backtest.py:240-243 (the refusal of more than 10,000 entry sessions, raised in the run); backend/tests/test_v11_toolkit.py::test_a_plan_that_cannot_be_calculated_is_refused_with_the_place_and_the_remedy -->

### The reading

Every valid plan is read back in English by `render.py`, by fixed rules, from the plan and the first and last stored
dates of its instrument, and nothing else. No language model writes or edits this text; the only words in it that a
model chose are the labels the plan itself gives (of groups, columns, positions and lists of dates), which are quoted
or set in brackets as written. A test changes each field of every plan in a corpus in turn and, wherever the change
alters the calculation, requires the reading to change (a long list of dates is said by its count and its first and
last date, so a date inside it is not tried); another requires the reading, outside those labels, to contain no name
written with an underscore, no braces and no `null`, `true`, `false` or `None`.
<!-- sources: backend/strata/plan/render.py:1-10; backend/strata/plan/toolkit.py:578-593; backend/tests/test_v11_render.py::test_every_field_is_said; backend/tests/test_v11_render.py::test_the_reading_is_plain -->

For a valid plan `check_plan` returns, with `valid` and the plan's kind, four things. `reading` is the whole sentence.
`parts` is the same reading cut into pieces, with each of the plan's assumptions as a piece of its own, each
with the `path` in the plan it comes from, a `role` (instrument, period, condition, measure, split, group, assumption, or for a backtest
leg, position, entry, exit, size, account, costs, prices) and its `text`, so that one piece can be pointed at and changed.
`assumptions` are the plan's own list of what the request left open and how it was filled in, written by whoever wrote
the plan and shown as written. `conventions` are the standing definitions this plan needs, and no others: what a session
is, that a time of day needs one-minute bars, how "at or above" is decided, which VIX value is used, how fills and stops
work. The tool tells the model to compare the reading with the request word for word: every condition, time, number and
unit the user gave must be in it, and nothing else. The run tools return the same reading, dates included, and the
application shows it, with the parts, on a plan that waits for the go-ahead.
<!-- sources: backend/strata/plan/toolkit.py:591-605; backend/strata/plan/toolkit.py:640; backend/strata/plan/render.py:932-956; backend/strata/plan/render.py:1262-1286; backend/strata/plan/schema.py:577; backend/strata/ai/toolagent.py:1215-1222 -->

A clock time said in another zone is read with every New York time it stands for: by season for a zone whose clocks
never change, "in the weeks when the two zones' clocks differ" only where that is all it lasts in every year from 2016
to 2030, and "depending on the date" otherwise; a New York time that falls outside the regular session in part of the
year is said to be outside.
<!-- sources: backend/strata/plan/render.py:140-190; backend/tests/test_v11_render.py::test_a_time_in_a_zone_whose_clocks_never_change_is_read_by_season_not_by_weeks; backend/tests/test_v11_render.py::test_a_zone_is_read_by_weeks_only_when_the_other_time_lasts_weeks; backend/tests/test_v11_render.py::test_a_new_york_time_outside_the_session_is_said_to_be_outside -->

### The manual route

A plan does not need the application's model. Any outside assistant can be given the guide and asked for a plan. The
command line takes it: `python -m strata.plan check PLAN.json` validates it and prints the reading, and `run` checks,
runs, verifies and prints the result (`-` reads standard input). It exits 0 when done, 1 when the plan is refused or
cannot be read, 2 when the result is withheld and 3 when the calculation could not be run. `guide`, `schema` and
`tools` print the guide, the JSON Schema and the tool definitions without touching data; the guide printed this way
names no dates of the stored option prices and points to `describe_data` for them (its fixed text still gives the
years in which the daily and the one-minute bars begin). In the application, an Import sheet in a notebook takes
pasted JSON, checks it, and adds it as a waiting plan that runs only on the user's go-ahead; the same check and run are
also plain HTTP routes (`/api/plan/check`, `/api/plan/run`). Every way in calls the same toolkit code, so a pasted plan is
validated and calculated exactly as one the agent wrote (the command line allows a calculation twice the time the
application does: 120 seconds for a study and 480 for a backtest, against 60 and 240).
<!-- sources: backend/strata/plan/__main__.py:1-14; backend/strata/plan/__main__.py:83-124; backend/strata/plan/guide.py:456-460; backend/strata/api/plan_api.py:1-5; backend/strata/api/plan_api.py:76-106; backend/strata/ai/toolagent.py:922-938; frontend/src/pages/v8/PlanCard.tsx:218-257; docs/MCP.md:1-12; backend/tests/test_v11_plan_cli.py::test_guide_schema_and_tools_need_no_data; backend/tests/test_v11_plan_cli.py::test_a_plan_from_a_file_is_checked_run_verified_and_kept; backend/tests/test_v11_plan_cli.py::test_a_refused_plan_exits_1_with_the_reason_and_runs_nothing; backend/tests/test_v11_plan_api.py::test_tools_guide_and_check; backend/tests/test_v11_plan_api.py::test_run_and_results -->
