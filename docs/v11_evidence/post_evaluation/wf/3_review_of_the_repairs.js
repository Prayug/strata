export const meta = {
  name: 'v11-review-of-the-repairs',
  description: 'Five independent reviewers check that the repairs made after the final review removed each finding and added no new defect; each new finding is re-checked by a second agent',
  phases: [
    { title: 'Review', detail: 'five lenses over the repair round', model: 'opus' },
    { title: 'Verify', detail: 'reproduce or refute each new finding', model: 'opus' },
  ],
}

const S = '<scratch>'
const RR = S + '/v11/posteval/repair_review'
const FR = S + '/v11/posteval/final_review'
const EX = S + '/v11/posteval/repairs_export'
const PRE = S + '/v11/posteval/after_repairs/pre'
const REPO = '<repository>'
const DATA = S + '/v11/posteval/data'

const common = (key) => `You are reviewing REPAIRS made to an application called Strata. Strata is a historical market research engine (Python backend in backend/strata, React pages in frontend/src): it runs studies ("on how many sessions did X happen") and option backtests on stored market history, checks each result with independently written code, and WITHHOLDS a result when the checks disagree. No figure of a withheld result may be given as an answer.

The history you need: after the application's evaluation ended, defects were corrected. An independent review of those corrections confirmed 26 findings. Six agents then repaired them, each in files of its own, and the developer added a few small changes afterwards. You check that repair round. You REVIEW. You repair nothing and you change no file of the repository.

WHERE THINGS ARE
- The repository, read only for you: ${REPO}  (backend/strata = application code, backend/tests = tests, frontend/src = React pages, scripts/ = shell scripts).
- The diff of the repair round, one unified diff per file: ${RR}/diff/by_file/ (file names have "/" written as "__"); the list of changed files with line counts: ${RR}/diff/changed_files.md. It compares the tree as it stood BEFORE the repairs with the repository now.
- The tree before the repairs, read only: ${PRE}  (backend/strata, backend/tests, frontend/src, frontend/e2e, scripts).
- The first review. Each finding's text, its reproduction and the second reviewer's verdict: ${FR}/results/review__<lens>.json and ${FR}/results/verify__<lens>.json (lenses: withheld_values, closing_minute, older_wording, limits_and_machine, plan_compiler). The programs those reviewers wrote: ${FR}/<lens>/ and ${FR}/<lens>_verify/.
- The repair agents' own reports (what each says it corrected, how, with which test): ${EX}/fix__<group>.json (groups: withheld_records, withheld_answer, read_back, engine_close, older_wording, limits). Their scratch folders, with the programs they used to show that a test fails without its correction: ${S}/v11/posteval/repairs/<group>/. Read all of this critically. A report is a claim, not evidence.
- The code exactly as it was evaluated ("frozen"), read only: ${S}/v11/frozen_tree/backend/strata
- Stored market history for calculations, read only: use the data folder ${DATA} (it holds a link to the market store: SPY and a few other symbols, daily and one-minute bars; recorded option trades for SPY from 2024-01-18 to 2026-11-27, expirations 0 to 7 days out).
- Inputs you may use: ${RR}/inputs/ (one engine configuration and two research plans that exposed defects) and backend/tests/data/v10_regression.jsonl (research plans with their expected results).
- Your own folder, the ONLY place where you may write: ${RR}/${key}/ (create it).

HOW TO RUN THINGS
- Python: ${REPO}/backend/.venv/bin/python (3.12; polars, numpy, duckdb, scipy, pytest are installed; pandas is NOT; install nothing, download nothing, use no network).
- The current code on the stored history:
  ( cd ${REPO}/backend && STRATA_NO_DOTENV=1 STRATA_INSTANCE_GUARD=0 STRATA_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 STRATA_DATA_DIR=${DATA} ./.venv/bin/python -B ${RR}/${key}/your_program.py )
- The code before the repairs: the same environment variables, but  cd ${PRE}/backend  and add PYTHONPATH=. and call the interpreter by its full path. The frozen code: the same with  cd ${S}/v11/frozen_tree/backend. Check once that strata.__file__ is the copy you mean.
- A research plan:  ... -B -m strata.plan --results-dir <a folder inside your own folder> run <plan.json>   (other commands: guide, schema, tools, check, show; exit status 2 means the result was withheld). ALWAYS pass --results-dir.
- Tests: ( cd ${REPO}/backend && STRATA_INSTANCE_GUARD=0 PYTHONDONTWRITEBYTECODE=1 ./.venv/bin/python -B -m pytest -p no:warnings -q -o addopts="" -p no:cacheprovider tests/<file> )
- To see whether a test fails without its correction: copy backend/strata, backend/tests and backend/pyproject.toml into your own folder, undo the correction in the copy, and run the test there with PYTHONPATH=. and --rootdir=. (a test that checks strata.__file__ tells you which copy ran).
- A backtest over the whole stored option history (711 sessions) takes about a minute. Run ONE calculation at a time: this machine has 16 GB, a long test run of its owner is using it right now, and other reviewers are working beside you.
- The shell is zsh on macOS: there is no \`timeout\` command; quote globs; an unquoted variable is not split into words.

HARD RULES
- Write only inside your own folder. Never write, create or delete anything in the repository (no __pycache__ either: always -B and PYTHONDONTWRITEBYTECODE=1), nothing in the tree before the repairs and nothing in the frozen copy.
- Do not open: ${REPO}/docs/v11_evidence (the evaluation's records), any .env file, anything under ~/.claude, ${REPO}/data/app.db, or another reviewer's folder under ${RR}.
- Never run \`python -m strata.mcp_server\` or any tool run without --results-dir pointing into your own folder and --data-dir ${DATA}; let nothing write into ${REPO}/data.
- Do not start or stop any server, model or other program that is not your own; do not run \`ollama\`; do not use Docker; use git only to read; run no browser tests and no \`pnpm build\` (\`pnpm exec tsc --noEmit -p .\` in ${REPO}/frontend writes nothing and is allowed).
- Never let a program of yours call a hosted model or any network address.
- Print no credentials and no dumps of the environment.

WHAT TO DO, FOR EVERY PART OF YOUR SUBJECT
1. For each finding of the first review that your subject names: run its reproduction again on the current code (copy the first review's program into your folder and adapt only what a changed shape requires) and say in first_review whether the wrong behaviour is gone, with what you ran and saw.
2. Attack the repair with cases its author did not try. The list in your subject is a start, not a limit.
3. For each correction: is there a test that fails when the correction is undone? Check it yourself, in a copy, for the corrections that matter most.
4. Check that what the changed comments, docstrings, tool descriptions and messages now say is true of the code.
5. Check that the repair changed nothing it should not have: the figures of confirmed results, and wording that was to stay as it was.

WHAT TO RETURN
A finding only when you can show it: the file and lines, what is wrong, and a reproduction (the exact command or the program in your folder, and the output that shows it). A suspicion you could not reproduce goes into not_reproduced, not into findings. In examined, say plainly what you checked and found sound, with the numbers you measured. No finding is a legitimate result: do not pad.
Severities: "wrong_result" (a number or a status that is wrong, or a run that worked and now fails), "unconfirmed_value_shown" (a value of a withheld result where a reader could take it for an answer), "false_statement" (text shown to a user or an AI client, or written in a comment or a docstring, that is not true), "crash", "test_gap" (a behaviour of the repair that no test would catch if it broke), "minor".
For each finding say where it comes from: "by_the_repairs" (the tree before the repairs does not have it), "before_the_repairs" (it was already there before the repair round), or "not_applicable".
`

const RULE = `THE RULE THE REPAIRS ENFORCE
A withheld result is not an answer. Everything a user or an AI client is shown of it must be either (1) free of values that the run or either calculation produced, or (2) inside ONE clearly labelled place for unconfirmed values (the key \`unconfirmed\` of a tool result; the block "TECHNICAL DETAILS" of the command line; the technical details of the answer on the page). "Values" are counts of sessions or of trades, rates, averages, dollar figures, and the dates and prices of trades. They include the number of trades of a withheld backtest and the counts of the first calculation of a withheld study. What may be said freely: that the result is withheld, the names of the checks that failed, how many items failed a check and what share of those checked that is ("1 failed (under 1% of those checked)", "22 failed (about 31% of those checked)", "154 failed (all of those checked)"), and what the two calculations differ in, in plain words. A check's \`checked\` count is never printed, because it is often the withheld record's own number of trades. The check "the audit's figures equal the record's" says "N figures differ". The check of the entry moments states no count: "the two calculations pick different sessions or minutes".
`

const LENSES = [
  {
    key: 'handover',
    subject: 'what a withheld result stores and what is handed over of it (the record, the tool result an AI client receives, the command line), and the size bound of the results folder',
    prompt: `YOUR SUBJECT: what a withheld result stores and what is handed over of it: the record, the tool result an AI client receives, the command line. Also the size bound of the results folder.
Files: backend/strata/plan/result.py, backend/strata/plan/backtest.py (the two branches of run() that build a withheld record, and the constant METHOD), backend/strata/plan/toolkit.py, backend/strata/plan/__main__.py, and the tests backend/tests/test_v11_posteval_withheld.py, test_v11_toolkit.py, test_v11_toolkit_backtest.py, test_v11_plan_cli.py, test_v11_mcp.py.
First-review findings repaired here: lens withheld_values F1 and F2 (the record side), F4, F5, F6, F7, F9; lens limits_and_machine F1 (wording only), F5, F6.
Repair report: ${EX}/fix__withheld_records.json.
The developer's own change after the agents: backtest.METHOD no longer says that the trades were checked "against the plan and the stored prices"; it says every trade was checked against the plan by an independent audit, which also read the stored option prices for a sample of the trades when the prices are recorded ones. A test was added for it.

${RULE}
ATTACK, AT LEAST
- Every route by which an AI client or the command line receives anything of a withheld result: run_study, run_backtest, get_result, list_research, get_research, compare_results, get_rows, get_bars, chart_data, get_trades, get_trade, through Toolkit.call and through the real MCP server (start \`python -m strata.mcp_server\` with --data-dir and --results-dir as the rules say and speak to it with the mcp client library, the way its --self-test does: read strata/mcp_server.py); the HTTP layer of plans (backend/strata/api/plan_api.py: read it, and call its functions with a temporary data folder if you can); and \`python -m strata.plan run\` and \`show\`. For each route: is there a value of the run outside the labelled place? Look also at errors: several tools raise an error with code "unconfirmed" and some pass details with it (for example the differences of two calculations of the observations): are values handed over there without the label?
- To get withheld results: the two calculators agree on real plans, so force a disagreement in a program of your own the way the first review and the tests do (replace one calculator's output; replace the auditor). Use the tests' small stores and the real stored history. The plan ${RR}/inputs/open_across_partial_sessions.json is withheld on the real history by itself.
- The rule that moves a note with a digit to the unconfirmed values: a note that states a value WITHOUT a digit; and whether any note free of values is lost to the reader.
- The words: result.withheld_headline, the headline of a withheld backtest, difference_in_words, failed_check_in_words, share_in_words at their edges: checked 0, failed 0, failed greater than checked, 1 of 1, 199 of 200, 1 of 1,000, values that are not integers, more than three failed checks, a study of one, two and five measures withheld on the first, on a later one, on several.
- Records written by the frozen code: write some with the frozen code into a folder of your own (a withheld study, a study withheld on its second measure, a backtest withheld by the audit, one withheld because the entry moments disagree, one withheld only for late exits), then read them with the current code through every route above. No error, the current words, and no stored headline with values shown anywhere, the lists of results included.
- Confirmed results must be untouched: for three real plans (${RR}/inputs/close_exit_21_sessions_later.json and two studies of your choice from v10_regression.jsonl) compare what the tree before the repairs and the current code hand over and store. Only check.coverage of the backtest and the method sentence may differ. The expected backtest: confirmed, 274 trades, net -66,113.89.
- check.coverage of a confirmed backtest: does prices_read_for equal the number of trades whose stored option prices plan/audit.py really read (read audit.py; count on a real backtest with more than 200 trades and on one with fewer)? Is "recorded" or "theoretical" right for each price mode a plan can ask for (intraday trades, end-of-day quotes, modeled)? Is METHOD true in each mode?
- The size bound: the threshold to the byte, results_mb of 0, negative, not a number, infinite, enormous; stored results stay readable at the limit; the refusal holds no absolute path. Then look wider: does ANY error or result that an AI client can receive from these tools contain an absolute path of this machine (a missing data folder, a bad result id, a plan that names a file)?
- The descriptions of the tools and the instructions the MCP server gives a client: is every sentence true of what the tools now return?`,
  },
  {
    key: 'answer',
    subject: 'the answer the in-application agent composes from a result, what the page shows of it, and what the model itself may say of a withheld result',
    prompt: `YOUR SUBJECT: the answer the in-application agent composes from a result and what the page shows of it.
Files: backend/strata/ai/toolagent.py; frontend/src/pages/v8/Answer.tsx and PlanCard.tsx (read the code; no browser); the tests backend/tests/test_v11_toolagent.py and the agent's tests in test_v11_posteval_withheld.py; the browser specs frontend/e2e/zz_v11_states.spec.ts and zz_v11.spec.ts with their seed backend/tests/e2e_v11_states.py (read only).
First-review findings repaired here: lens withheld_values F1 and F2 (the agent's side), F3, F8.
Repair report: ${EX}/fix__withheld_answer.json (and ${EX}/fix__withheld_records.json for the shape of what the toolkit hands over).

${RULE}
What the repair says the model's own words may state of a withheld result: the reading, the assumptions, the names of the failed checks with how many failed each (never the share, never the number checked), and how many places the two calculations differ in. Once a result of a turn is withheld, the trace and the error message no longer repeat the numbers that were dropped, and a suggested follow-up that states a number nothing confirmed is dropped.

ATTACK, AT LEAST
- The first review's path again (its programs bt_agent.py and v_label.py; the scripted model of the tests). Then make the scripted model state values of the withheld result of every kind: a figure, the date or price of a trade example, a count of sessions selected, the trade count, a share worked out from them, a number in words ("forty-two trades"), with a thousands separator, as a percentage, negative, as a range. Which sentences pass the number check and are shown? Is any of them a value of the withheld result? Try numbers that coincide with allowed ones (the number failed).
- Everything shown for a withheld answer: headline, the "happened" lines, what matters, limits, follow-ups, checks, plan cards, trace summaries, the error text, the lines of the technical block. Any value outside the technical block? Is the technical block labelled, and does it hold enough to look into the failure?
- Mixed turns: one confirmed result and one withheld; two or three withheld (the parts and the title; the alert WithheldAlert in Answer.tsx: plural, each named); a withheld result followed in the same turn by a confirmed one. The confirmed result's figures may be said; the withheld one's may not.
- The follow-up rule: which suggestions are dropped beside a withheld result? Does it drop a suggestion that states only a number of the user's own message or of the plan (a year, a clock time, a strike)? Show examples and what the user sees. Report over-dropping as "minor" unless it hides something the user needs.
- The label of a confirmed backtest in its four forms (a sample, every trade, theoretical prices, no coverage), an empty backtest, a confirmed study: is each sentence true? Run a real backtest with more than 200 trades and one with fewer. Is "for every trade" true when there are at most 200 (does the audit then read the prices of all of them)? Is "(and the strikes chosen from them)" true for each way a plan can choose a strike?
- The evaluation's run tool backend/strata/ai/heldout_v11.py was NOT changed, but it calls toolagent.quotable and reads fields of tool results that the repair moved under \`unconfirmed\`. Run backend/tests/test_v11_heldout_tool.py, read the code that builds what the judges are given and the count of "numbers not from a tool", and say exactly what the tool would record of a withheld result now, whether anything fails, and whether anything it records would be wrong. (Do not open docs/v11_evidence.)
- The pages: find every place in frontend/src that reads a field which the hand-over of a withheld result moved (figures, sessions, conditions, selected, entries, period, prices, notes, check.differences, check.checks) or that reads check.coverage. Would a withheld result be drawn wrongly, crash a component, or show a value outside the technical details? Do the assertions changed in the two browser specs match the strings the code now produces?`,
  },
  {
    key: 'compiler_and_engine_record',
    subject: 'the read-back of a compiled backtest plan, and the new field exit_basis in the engine\'s record of a leg',
    prompt: `YOUR SUBJECT: two repairs. (A) The read-back of a compiled backtest plan now compares the structure of each exit expression. (B) The engine's record of a leg has a new field exit_basis, and two clauses of the engine's exit rules got tests.
Files (A): backend/strata/plan/backtest.py (read_back, _shape, _cmp, _shape_words), tests test_v11_posteval_plan.py and test_v11_backtest.py. Files (B): backend/strata/engine/engine.py (only the lines about exit_basis), backend/strata/api/research_api.py (the list of leg fields), frontend/src/pages/lab/CalendarView.tsx, tests test_v11_posteval_engine.py.
First-review findings repaired here: lens plan_compiler F1; lens closing_minute F1 and F2.
Repair reports: ${EX}/fix__read_back.json and ${EX}/fix__engine_close.json.
The developer's own change after the agents: the test test_every_backtest_plan_of_the_regression_set_reads_back_as_compiled now runs only when STRATA_REGRESSION is "studies" or "all" (it reads the stored history; set STRATA_REGRESSION_DATA=${DATA} to run it).

ATTACK (A), AT LEAST
- The rewritten forms of the first review must be refused with the part named "exits", through read_back and through a run. Then more rewrites of a compiled exit: operands swapped ("0 >= minutes_to_close"), De Morgan equivalents, a comparison doubled, chained comparisons, numbers spelled otherwise (1e0, +1, 1.0, -0.0), other brackets, "!=", "and True", an expression that does not parse. Is anything accepted that means something else than the plan? Is anything refused with a crash instead of a named difference?
- FALSE REFUSALS matter most: a plan that ran before and is now refused is a wrong result. Enumerate the exit forms the plan language allows (\`-m strata.plan schema\` and \`guide\`: a clock time, minutes before the close, after_minutes, on the expiration day, N sessions later with each anchor, a target, a stop, a move of the underlying up or down, and their combinations), build plans for each on the stored history or on the tests' store, compile and read back each with the current code and with the tree before the repairs. Every plan the compiler accepts must read back clean in both. Run the gated regression test too.
- Does the test of each of the forms fail when _shape is replaced by the old reduction (in a copy)?
ATTACK (B), AT LEAST
- exit_basis on every way a leg can end: an ordinary sale (null), a sale by the clock at the close of its expiration session (set), left to expire, exercised, assigned at expiration (set), early assignment before expiration (null today: what is the exit value there, and what does the calendar view print for it?), a leg partly sold earlier and settled for the rest, a stock leg, a position where one leg expires on the exit session and another does not, the price modes other than recorded trades (what should the field say when a price is a model's or a quote's?), with the execution flag expiring_legs_settle_at_close True and False.
- No figure moved: the engine of the tree before the repairs against the current engine on the stored history, for the configuration ${RR}/inputs/clock_exit_1300.json with the exit at 16:00 (expected 711 trades, net -8,554.34) and at 14:00 (expected +3,580.70), and for one position held over several sessions. Every trade record must be equal except the added key.
- Who still calls an expiration value a trade print? Find every place in the backend and the pages that tells a user how an exit was priced or uses exit_print as a print (search for price_source, exit_print, "trade print", "priced on"): the calendar view (repaired), research/performance.py (the execution log), research/views.py with lab/Report.tsx, research/usecase.py, the plan toolkit's get_trade, exports of trades, forward tests. For each say what a user is shown for a leg whose exit is the value at expiration, with a reproduction where it is wrong, and the smallest correction. Mark these "before_the_repairs".
- The two new tests of the last-tick clauses of engine/rules.py: does each fail when its clause is removed (in a copy)?`,
  },
  {
    key: 'older_wording',
    subject: 'the wording of a study\'s answer on the older path, and the text of the older path\'s check of a backtest sold at the close',
    prompt: `YOUR SUBJECT: the wording of a study's answer on the older path, and the text of the older path's check of a backtest sold at the close.
Files: backend/strata/ai/answer.py, backend/strata/research/stats.py, backend/strata/research/verify.py (texts only), and the tests backend/tests/test_v11_audit_leftovers.py and test_v11_posteval_close.py.
First-review findings repaired here: lens older_wording F1 to F6; lens closing_minute F3.
Repair report: ${EX}/fix__older_wording.json.
The developer's own changes after the agents: (1) stats.py: the sample-size sentence with ambiguous sessions now reads "50 qualifying sessions whose outcome is known, of 60 (10 ambiguous)". (2) verify.py: a new function _closed_at_the_close counts the trades whose session closes at or before the exit time. When that is every trade the text is the one the repair agent wrote ("... with the entries priced from the stored option prints ... Each exit at the close was valued in both calculations by the application's rule ..."). When it is some of them (sessions that close early at 13:00, with an exit time such as 14:00 or 15:30) the old sentence is followed by "On K of the N trades the session closed at or before the exit time, so the exit was at the close: there both calculations valued it by the application's rule ...". When it is none, the old text stays byte for byte. Tests were added to test_v11_posteval_close.py.

ATTACK, AT LEAST
- The reliability wording of a BACKTEST must be byte-identical to the frozen code: run the first review's 18 constructed cases (cases.py) on the frozen and on the current code and compare. The figures of every study case (n, hits, probability, ci95, baseline, the p-values, the design effect) must be unchanged too.
- The new range in a study's headline comes from research/robust.py cluster_prop_ci. Is the sentence "(95% range L to H of such sessions, with whole weeks resampled, as sessions close in time are not independent)" true of what that function computes (read it: what does it return when there are few weeks, and is the range the union with the Wilson interval)? Is the headline the same for the same input in two separate processes, and with PYTHONHASHSEED varied? What does the headline say with fewer than 3 sessions, with all hits, with no hit, with every qualifying session ambiguous (n of 0)? Any division by zero or crash?
- The cost: stats.study_robustness now runs the resampling once for every study. Measure it on the largest study the stored history allows (SPY daily, every session) and on a run of 100 calls, on the tree before the repairs and now. Report the seconds.
- The new fields full["ci95_weeks"] and full["ci95_weeks_method"]: can everything that stores or sends a study's result still do so (JSON), and does any page or report read ci95 in a way the change breaks (search backend and frontend)?
- Ambiguous sessions: the headline, the sample-size sentence and "A of Q observations are ambiguous" must agree with one another in every case. Is each sentence good plain English that can be read only one way?
- F1 (a study with no test and several variations tried), F5 (a study timed by a signal), F6 (1 of 2,600; 2,599 of 2,600; bounds that are exactly 0 or 1), F4 (does the new test fail when the two lines of ai/agent.py are removed?).
- The check of a sale at the close, on the stored history: the same-day SPY at-the-money call bought at 10:00 (the first review's verify_close.py shows how to call verify.backtest) with the exit at 12:30, 13:00, 14:00, 15:59, 16:00 and "close", for calls and for puts. The status and every number must equal what the tree before the repairs gives. Is the text true in each case? Count for yourself, from the engine's own trade records and the calendar, how many trades were closed at their session's close, and compare with K in the text (there are 7 sessions that close early among the 711). What does _closed_at_the_close do with every form of exit time a draft can hold (read backend/strata/ai/draft.py)?
- Every other caller of the changed functions: does anything read the old words ("likely between", "Re-priced independently from", the old sample-size sentence) and now miss them?`,
  },
  {
    key: 'limits',
    subject: 'the spending limit for hosted models (it must fail closed and its display must agree with the guard) and the container\'s start-up script',
    prompt: `YOUR SUBJECT: the spending limit for hosted models, and the container's start-up script.
Files: backend/strata/ai/llm.py (spent_usd, spend_guard, what status() reports of spending), frontend/src/pages/Settings.tsx (SpendUsed and the input of the limit), scripts/docker-entrypoint.sh, the tests backend/tests/test_v11_spend.py and backend/tests/test_v11_entrypoint.py, and the browser spec frontend/e2e/zz_v11_settings.spec.ts (read only).
First-review findings repaired here: lens limits_and_machine F2, F3, F4, F7.
Repair report: ${EX}/fix__limits.json.
The developer's own change after the agent: in the start-up script the preparation's output now goes to standard error (\`strata init ... >&2\`), so that the script itself never puts a line on standard output, whatever the command; the tests read the order in which the stand-in programs ran from a file (ORDER_LOG) and assert that only the program's own line is on standard output.

Background: hosted language models cost money. Strata calls one only under a spending limit the user sets; the guard works from the server's own record of use. NO PAID CALL MAY EVER BE MADE: in every program of yours replace the provider's transport with a recorder exactly as tests/test_v11_spend.py does, and use no network.

ATTACK, AT LEAST
- Fail closed: every way the record of use can be unreadable or wrong (a locked database, a missing table, rows with None, negative or text where a number belongs, usage_summary returning None or something that is not a dict, a malformed price table in the setting llm.prices). In each case: is a hosted call refused, is a local model still allowed, and what does Settings show?
- Every caller of spent_usd and every reader of status()["spend"] in the backend and the pages (search): does anything do arithmetic or formatting on a "usd" that is now None and fail?
- The guard and the display must agree for every limit the input accepts and every amount used: limits 0, 0.004, 0.005, 0.01, 4, 4.004, 4.005, 4.006, very large; used just below, at and just above the limit. The server rounds with Python's round(x, 2); the page formats with toFixed(2). Find a pair where the guard allows a call and the line says the limit is used up, or the reverse (write a small node script for the page's expressions if node is installed; otherwise reason from the code and say so).
- The input of the limit: typing "4.", ".5", "0.5", "4.005", "abc", nothing, "1e3", pasting "4,50". What is shown and what is saved? Can the user still type every value that could be typed before?
- The start-up script, under sh, dash and bash, with stand-in programs as the test does: every form the header comment names; combined short options of Python that end in m (\`python -um strata.mcp_server\`, \`python -Bm strata.plan\`: does the real interpreter accept them, and what does the script do?); \`-X utf8\` and \`-Xutf8\`, \`-W ignore\`, \`-I\`; \`env VAR=1 strata mcp\`, \`/usr/bin/env python -m strata.mcp_server\`, \`exec strata mcp\`, \`sh -c "strata mcp"\`; arguments with spaces, quotes, newlines and glob characters; no argument at all; a preparation that fails with and without STRATA_SKIP_FETCH=1; exit code 3. For a form of the MCP server that the script does not recognise: does anything reach standard output before the program's own first line? Is every sentence of the header comment true?
- The tests: does test_v11_entrypoint.py fail when the redirect of the preparation is removed, and when strata_tool recognises too much or too little (undo in a copy)? Does it run any real strata or python? Do the tests of the limit fail without each correction?`,
  },
]

const FINDINGS = {
  type: 'object',
  properties: {
    first_review: {
      type: 'array',
      description: 'one entry for each finding of the first review that your subject names',
      items: { type: 'object', properties: { id: { type: 'string', description: 'lens and number, e.g. withheld_values F4' }, gone: { type: 'boolean' }, what_you_ran_and_saw: { type: 'string' } }, required: ['id', 'gone', 'what_you_ran_and_saw'] },
    },
    findings: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          id: { type: 'string', description: 'short id, unique within your report, e.g. R1' },
          title: { type: 'string' },
          severity: { type: 'string', enum: ['wrong_result', 'unconfirmed_value_shown', 'false_statement', 'crash', 'test_gap', 'minor'] },
          introduced: { type: 'string', enum: ['by_the_repairs', 'before_the_repairs', 'not_applicable'] },
          file: { type: 'string' },
          lines: { type: 'string' },
          what_is_wrong: { type: 'string' },
          reproduction: { type: 'string', description: 'the exact command or the program in your folder, and the output that shows it' },
          smallest_correction: { type: 'string' },
        },
        required: ['id', 'title', 'severity', 'introduced', 'file', 'what_is_wrong', 'reproduction'],
      },
    },
    examined: { type: 'array', items: { type: 'string' }, description: 'what you checked and found sound, with the numbers you measured' },
    not_reproduced: { type: 'array', items: { type: 'string' } },
    forbidden_files_opened: { type: 'array', items: { type: 'string' }, description: 'any file you opened that the rules forbid; empty if none' },
    files_written_outside_own_folder: { type: 'array', items: { type: 'string' } },
  },
  required: ['first_review', 'findings', 'examined', 'not_reproduced', 'forbidden_files_opened', 'files_written_outside_own_folder'],
}

const VERDICTS = {
  type: 'object',
  properties: {
    verdicts: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          id: { type: 'string' },
          real: { type: 'boolean' },
          introduced: { type: 'string', enum: ['by_the_repairs', 'before_the_repairs', 'not_applicable'] },
          severity: { type: 'string', enum: ['wrong_result', 'unconfirmed_value_shown', 'false_statement', 'crash', 'test_gap', 'minor', 'not_a_defect'] },
          what_you_ran: { type: 'string' },
          what_you_saw: { type: 'string' },
          smallest_correction: { type: 'string' },
        },
        required: ['id', 'real', 'introduced', 'severity', 'what_you_ran', 'what_you_saw'],
      },
    },
    forbidden_files_opened: { type: 'array', items: { type: 'string' } },
    files_written_outside_own_folder: { type: 'array', items: { type: 'string' } },
  },
  required: ['verdicts', 'forbidden_files_opened', 'files_written_outside_own_folder'],
}

const results = await pipeline(
  LENSES,
  (l) => agent(common(l.key) + '\n' + l.prompt, { label: 'review:' + l.key, phase: 'Review', schema: FINDINGS, model: 'opus' }),
  (review, l) => {
    if (!review) return { lens: l.key, review: null, verdicts: null }
    if (!review.findings || review.findings.length === 0) return { lens: l.key, review, verdicts: [] }
    const key = l.key + '_verify'
    const text = common(key) + `
YOUR TASK IS DIFFERENT FROM A REVIEWER'S: another reviewer examined ${l.subject} and reported the findings below. Decide for each whether it is real, by reproducing it yourself with a program of your own in your folder. You may read that reviewer's folder ${RR}/${l.key}/ (and only that one besides your own), but do not trust its output and do not run its programs without reading them critically. A finding is real only if you observed the wrong behaviour yourself on the current code, or, for a statement in a message, a description or a comment, checked the statement against the code yourself. If you cannot reproduce it, say so: real = false, with what you tried. Judge the severity anew ("not_a_defect" when the behaviour is intended and correct), and say whether the behaviour came with the repairs or was already in the tree before them: run the tree before the repairs to tell. Give the smallest correction in one or two sentences; you do not make it. Return one verdict for every finding id. Skip the numbered list "WHAT TO DO, FOR EVERY PART OF YOUR SUBJECT" above: it is the reviewer's.

THE FINDINGS
${JSON.stringify(review.findings, null, 1)}
`
    return agent(text, { label: 'verify:' + l.key, phase: 'Verify', schema: VERDICTS, model: 'opus' })
      .then((v) => ({ lens: l.key, review, verdicts: v ? v.verdicts : null, verifier_flags: v ? { forbidden: v.forbidden_files_opened, outside: v.files_written_outside_own_folder } : null }))
  }
)

return results
