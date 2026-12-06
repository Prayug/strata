export const meta = {
  name: 'v11-second-repair-round',
  description: 'Agents with disjoint file ownership correct what the review of the repairs confirmed; a fresh agent per group then re-runs every finding on the result',
  phases: [
    { title: 'Correct', detail: 'one agent per group of files', model: 'opus' },
    { title: 'Verify', detail: 'each group re-checked by a fresh agent that did not write the correction', model: 'opus' },
  ],
}

const S = '<scratch>'
const RR = S + '/v11/posteval/repair_review'
const W = S + '/v11/posteval/round2'
const PRE = W + '/pre'
const REPO = '<repository>'
const DATA = S + '/v11/posteval/data'

const where = (key) => `WHERE THINGS ARE
- Repository: ${REPO}. Its last commit is the previous version (V10); the whole of V11 is uncommitted work. Do not commit, stash, reset, restore, checkout or otherwise change anything with git (git diff, git show, git log to read are fine).
- The tree as it was just before this round of corrections, read only: ${PRE} (backend/strata, backend/tests, frontend/src, frontend/e2e, scripts, docs, README.md). Use it for before-and-after comparisons.
- The code exactly as it was evaluated ("frozen"), read only: ${S}/v11/frozen_tree/backend/strata
- The review this round answers. Each finding's full text, its reproduction and the second reviewer's verdict are in ${RR}/results/review__<lens>.json and ${RR}/results/verify__<lens>.json (lenses: handover, answer, compiler_and_engine_record, older_wording, limits). The reviewers' programs are in ${RR}/<lens>/ and ${RR}/<lens>_verify/. Read them; to run one, copy it into your own scratch folder first.
- Stored market history for calculations, read only: the data folder ${DATA} (it holds a link to the market store: SPY and a few other symbols, daily and one-minute bars; recorded option trades for SPY from 2024-01-18 to 2026-11-27).
- Your own scratch folder, the only place outside the repository files you are allowed to change where you may write: ${W}/${key}/ (create it).

HOW TO RUN THINGS
- Python: ${REPO}/backend/.venv/bin/python (3.12; polars, numpy, duckdb, scipy, pytest installed; pandas is NOT; install nothing, download nothing, use no network).
- The current code on the stored history:
  ( cd ${REPO}/backend && STRATA_NO_DOTENV=1 STRATA_INSTANCE_GUARD=0 STRATA_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 STRATA_DATA_DIR=${DATA} ./.venv/bin/python -B ${W}/${key}/your_program.py )
- The tree before this round, or the frozen code: the same environment variables, but  cd ${PRE}/backend  (or ${S}/v11/frozen_tree/backend), add PYTHONPATH=. and call the interpreter by its full path. Print strata.__file__ to be sure which copy ran.
- A research plan:  ... -B -m strata.plan --results-dir <a folder inside your scratch folder> run <plan.json>  (exit status 2 means withheld). ALWAYS pass --results-dir.
- Tests: ( cd ${REPO}/backend && STRATA_INSTANCE_GUARD=0 PYTHONDONTWRITEBYTECODE=1 ./.venv/bin/python -B -m pytest -p no:warnings -q -o addopts="" -p no:cacheprovider tests/<file> )
- Do NOT run the whole test suite, \`pnpm build\` or any browser test: the developer runs them after everyone has finished. For TypeScript you may run  ( cd ${REPO}/frontend && pnpm exec tsc --noEmit -p . )  which writes nothing.
- One calculation at a time: this machine has 16 GB and other programs of its owner are running. The shell is zsh on macOS: there is no \`timeout\` command; quote globs.

HARD RULES FOR EVERYONE
- Never leave a __pycache__ (always -B and PYTHONDONTWRITEBYTECODE=1).
- Do not open: ${REPO}/docs/v11_evidence, any .env file, anything under ~/.claude, ${REPO}/data/app.db, or another agent's scratch folder under ${W}.
- Never run \`python -m strata.mcp_server\` or any tool run without --results-dir inside your scratch folder and --data-dir ${DATA}; let nothing write into ${REPO}/data.
- Do not start or stop any server, model or program that is not your own; do not run \`ollama\`; no Docker; no network; no paid call of any kind.
- Do not edit any document (docs/*.md, README.md).
`

const common = (key, owned) => `You are correcting defects in an application called Strata. Strata is a historical market research engine (Python backend in backend/strata, React pages in frontend/src): it runs studies ("on how many sessions did X happen") and option backtests on stored market history, checks each result with independently written code, and WITHHOLDS a result when the checks disagree. No figure of a withheld result may be given as an answer.

After the application's evaluation ended, corrections were made, reviewed, repaired, and the repairs were reviewed again by independent reviewers. This is the round that answers that second review: every finding given to you below was reproduced by one reviewer and confirmed by a second.

Other agents are correcting other files of the same repository at the same time as you. Stay strictly inside the files you own. If your work seems to need a change in a file you do not own, do not make it: write it in needs_from_others.

THE FILES YOU OWN (edit these and no others)
${owned}

${where(key)}
MORE RULES FOR YOU
- Edit only the files you own; create no other file in the repository except a new test file your task names.
- Say in docs_need what the documents (README.md, docs/*.md) must now say or stop saying; the developer writes them.
- Add no regular expression or keyword matching that reads a user's request.
- A correction of wording, of a label or of what is handed over must not change any figure of a confirmed result. If you find that a figure must change, stop and report it.
- Write comments and messages in plain English in the style of the surrounding code. Where the surrounding code marks a change made after the evaluation ("V11, after the evaluation"), mark yours the same way.
- To show that a test fails without your correction, copy backend/strata and backend/tests into your scratch folder, undo the correction in the copy, and run the test there with PYTHONPATH=. (check strata.__file__ to be sure which copy ran).

WHAT DONE LOOKS LIKE
- Each finding given to you is corrected, or you say plainly in not_corrected why it was not.
- Each correction has a test that fails without it, and you say how you checked that it fails.
- The test files named in your task pass, and you give the exact commands and their last lines.
- You return the structured report. Do not claim more than you did: an independent agent will reproduce every finding again on your result and look for what your change broke.
`

const REPORT = {
  type: 'object',
  properties: {
    corrected: { type: 'array', items: { type: 'object', properties: {
      finding: { type: 'string' }, what_changed: { type: 'string' }, files: { type: 'array', items: { type: 'string' } },
      test: { type: 'string', description: 'the test(s) that hold this correction' },
      fails_without_it: { type: 'string', description: 'how you checked that the test fails without the correction, and what it printed' },
    }, required: ['finding', 'what_changed', 'files', 'test', 'fails_without_it'] } },
    not_corrected: { type: 'array', items: { type: 'object', properties: { finding: { type: 'string' }, why: { type: 'string' } }, required: ['finding', 'why'] } },
    files_changed: { type: 'array', items: { type: 'string' } },
    tests_run: { type: 'array', items: { type: 'object', properties: { command: { type: 'string' }, last_lines: { type: 'string' } }, required: ['command', 'last_lines'] } },
    before_and_after: { type: 'array', items: { type: 'string' }, description: 'for each behaviour you changed: what the code said or did before and what it says or does now, quoted exactly' },
    docs_need: { type: 'array', items: { type: 'string' }, description: 'sentences the documents (README, docs/*.md) must now say or stop saying' },
    needs_from_others: { type: 'array', items: { type: 'string' } },
    shape: { type: 'string', description: 'only if your task asks for it: an exact description, with small JSON examples, of the data you now hand to the next agent' },
    open_questions: { type: 'array', items: { type: 'string' } },
    forbidden_files_opened: { type: 'array', items: { type: 'string' } },
    files_written_outside: { type: 'array', items: { type: 'string' }, description: 'anything written outside your owned files and your scratch folder; empty if none' },
  },
  required: ['corrected', 'not_corrected', 'files_changed', 'tests_run', 'before_and_after', 'docs_need', 'needs_from_others', 'open_questions', 'forbidden_files_opened', 'files_written_outside'],
}

const RULE = `THE RULE YOU ARE ENFORCING
A withheld result is not an answer. Everything a user or an AI client is shown of it must be either (1) free of values that the run or either calculation produced, or (2) inside ONE clearly labelled place for unconfirmed values (the key \`unconfirmed\` of a tool result, which starts with \`what_this_is\`; the TECHNICAL DETAILS block of the command line; the technical details of an answer). "Values" are counts of sessions or of trades, rates, averages, dollar figures, and the dates and prices of trades. They include the number of trades of a withheld backtest and the counts of the first calculation of a withheld study. What may be said freely: that the result is withheld, the names of the checks that failed, how many items failed a check and what share of those checked that is, and what the two calculations differ in, in plain words.

THE WORDING OF A FAILED CHECK (as decided in the last round, with ONE change marked NEW)
- Never print a check's \`checked\` count: it is often the withheld record's own number of trades.
- Say how many failed and, when \`checked\` is a positive number, the share in words: "1 failed (under 1% of those checked)", "22 failed (about 31% of those checked)". Under 1% is "under 1%"; a share that would round to 100% while something passed is "over 99%".
- NEW: when EVERY item checked failed (failed equals checked), the number failed IS the checked count, so it is not printed either: say "all of those checked failed", with no number. This applies wherever a failed check is put into words (a tool result's check.failed[].in_words, the headline, the command line, the answer, the single-check headline about late exits).
- The check named "the audit's figures equal the record's" stays as it is: "N figures differ" / "1 figure differs".
- The check of the entry moments ("the two calculations of the entry moments agree") states NO count: say "the two calculations pick different sessions or minutes".
`

// ----------------------------------------------------------------------------- G1: what is handed over
const OWN_1 = `- backend/strata/plan/toolkit.py
- backend/strata/plan/result.py
- backend/strata/plan/__main__.py
- backend/strata/plan/backtest.py : ONLY the METHOD text, the branch of run() that stores a backtest withheld because the entry moments disagree, and wording of withheld headlines. No change to compile(), read_back() or anything that decides a trade (another agent edits read_back after you).
- backend/strata/api/v8_api.py : ONLY _plan_explore (the page's list of the rows or trades behind a plan result)
- tests: backend/tests/test_v11_posteval_withheld.py, test_v11_toolkit.py, test_v11_toolkit_backtest.py, test_v11_mcp.py, test_v11_backtest.py, test_v11_study.py, test_v11_plan_api.py (only where an assertion must follow your change, plus the new tests)
You must not edit: backend/strata/plan/study.py, plan/recheck.py, plan/audit.py, plan/schema.py, plan/validate.py, backend/strata/ai/*, backend/strata/engine/*, backend/strata/research/*, backend/strata/mcp_server.py, frontend/*. Do not open plan/recheck.py at all. You may READ plan/audit.py (to learn what its checks count), not edit it.`

const TASK_1 = `YOUR TASK: what the toolkit hands over of a result (to an AI client over MCP, to the in-application agent, and on the command line).

${RULE}
Findings to correct: lens handover R1 to R6, and the toolkit's part of lens answer R1 and R2. Read each with the second reviewer's verdict.

WHAT IS REQUIRED
1. handover R1. get_trade on a withheld backtest must not state the backtest's count of trades in its "no trade number N" error (today: "its trades are numbered 1 to 109", and "1 to 0" when nothing was run). And make the two trade tools follow the one rule: of a WITHHELD backtest, get_trades and get_trade keep at their top level only what holds no value (result_id, status, warning, what was asked: which, sort, offset, limit) and hand the trades, the total and every other value over under the key \`unconfirmed\`, which starts with \`what_this_is\` exactly as run_backtest/get_result do. Of a confirmed backtest nothing changes. Update the tool descriptions and WITHHELD_SAID / WITHHELD_NEXT so that what they say is true.
2. handover R2. The "unconfirmed" errors of get_rows and get_bars pass both calculations' values in error.problems. No value of either calculation may be in an error outside a key named \`unconfirmed\` that starts with \`what_this_is\`; the message and any places-in-words stay. Choose the simplest form that keeps the rule (an \`unconfirmed\` key in the error body, or the places in words only) and say which in \`shape\`.
3. handover R3 and answer R1 (the toolkit's part). What is said of the audit's coverage must be true. (a) The description of run_backtest says every trade's expirations are audited; on end-of-day and theoretical prices the stored expirations are read only for the sample. Correct the sentence. (b) check.coverage (toolkit._coverage_of) now carries only how many trades the stored prices were read for. Add, from the record's own checks, how many trades the strikes were checked on and how many trades the listed expirations were checked on (keys \`strikes_checked\` and \`expirations_checked\`). First establish by running a one-leg plan and a two-leg plan what unit each check's \`checked\` counts (trades, or legs): if it is not trades, do NOT call it trades: name the key and its unit truthfully and say so in \`shape\`. A delta strike on recorded intraday prices is not checked at all (checked 0), and a strike given in points from another leg is checked on every trade without reading prices: both must come out right. For theoretical prices keep what is there.
4. handover R4. A backtest withheld because the two calculations of the entry moments disagree returns before anything is compiled or run, yet its check.method says the configuration was read back and every trade audited. Store for that branch a method sentence of its own that states only what was done, for example: "The entry moments were worked out twice by two independently written programs and compared; they disagree, so nothing further was run." It is shown with a withheld result, so it must hold no digit.
5. handover R5. Records stored before METHOD was reworded are still handed over with the old sentence ("... checked by an independent audit against the plan and the stored prices"), which is not true of a backtest with more trades than the audit's sample. When a backtest record is handed over (the brief, the withheld brief, and what the command line prints for run and show), give the method sentence of the current code for that kind of record (the entry-moments one for a record withheld on its entry moments, the general one otherwise) instead of the stored text. The stored record itself is not rewritten. A study's method is left as stored unless you find it untrue.
6. handover R6. Add the missing assertions: when only a later measure of a study is withheld, the withheld note is the first note of the record and of the tool result.
7. The page's own route to the rows and trades behind a plan result, backend/strata/api/v8_api.py _plan_explore, reads get_trades and get_rows through the toolkit and shows them as a table titled "Every trade". Find out what it does today for a WITHHELD backtest and a withheld study (run it on a withheld record), and make it follow the rule: of a withheld result it shows no table of trades or rows as if they were results. The simplest true behaviour is a refusal whose message says that the result is withheld and that its values are under the answer's technical details. Add the case to backend/tests/test_v11_plan_api.py, which you own too (backend/tests/test_v11_toolagent.py also touches this route, but the next agent has that file: do not edit it).
8. The engine's record of a leg has a key exit_basis that get_trade passes on (toolkit._trade_full, with a comment above it, and the description of get_trade if it names the key). Another agent is, at the same time as you, giving that key three values instead of one: "expiration_value" (the whole leg was closed at its expiration, at the contract's value there, not at a trade), "partly_expiration_value" (part of the leg was sold earlier at recorded prices and the rest closed at its expiration: the exit price is the average of the two) and "assignment_value" (closed by early assignment at its intrinsic value against the session's close, not at a trade); null otherwise. Make the comment and whatever the tool descriptions say of exit_basis state exactly that. Do not touch the engine.
9. answer R2 (the wording part): apply the NEW line of the wording rule above in result.failed_check_in_words and in every other place of your files where a count is printed together with "all of those checked" (the headline about late exits included). Tell the next agent in \`shape\` exactly what check.failed[] entries and unconfirmed.checks[] entries now hold for such a check.

CONSTRAINTS
- Nothing about a confirmed result changes except check.coverage's new keys and the method sentence.
- A record written by older code (the frozen code, or the tree before this round) must still be served under the rule: build a few with those trees (the handover reviewer's gen_records.py shows how) and read them with the current code.
- Every new or changed sentence that is shown with a withheld result holds no digit.

TESTS
Each point needs a test that fails without it. Run: tests/test_v11_posteval_withheld.py tests/test_v11_toolkit.py tests/test_v11_toolkit_backtest.py tests/test_v11_mcp.py tests/test_v11_backtest.py tests/test_v11_study.py tests/test_v11_cli.py (if it exists) and any other test file that asserts the sentences you change (search backend/tests for them). Then run a backtest plan that is withheld on the stored history (the handover reviewer's folder holds the plan files it used; its mcp_probe.py calls one of them real_open_across) with --results-dir in your scratch folder, and quote what run_backtest, get_trades and get_trade now return for it.

Return \`shape\`: for a withheld backtest and a withheld study, the exact keys of the tool results (run_*, get_result, get_trades, get_trade), of an "unconfirmed" error, and of check.coverage, each with a small JSON example. The next agent writes the in-application answer from it.
`

// ----------------------------------------------------------------------------- G2: the in-application agent
const OWN_2 = `- backend/strata/ai/toolagent.py
- backend/strata/ai/heldout_v11.py : ONLY _technical and the two other places that build the same block of a plan from a tool call's result (what is recorded of a withheld result). This file is the tool that ran the evaluation: change nothing else in it.
- tests: backend/tests/test_v11_toolagent.py, test_v11_heldout_tool.py, test_v11_posteval_withheld.py (the agent-side tests in it; another agent has just finished with this file: keep its tests)
- frontend/src/pages/v8/Answer.tsx and frontend/src/pages/v8/PlanCards.tsx : only if a text you change is rendered there; frontend/e2e/zz_v11.spec.ts and zz_v11_states.spec.ts : assertions only, where a wording you change is asserted (you cannot run them)
You must not edit: backend/strata/plan/*, backend/strata/engine/*, backend/strata/research/*, backend/strata/ai/answer.py, ai/llm.py, backend/strata/mcp_server.py. Do not open plan/recheck.py.`

const TASK_2 = (a) => `YOUR TASK: the in-application research agent (backend/strata/ai/toolagent.py): what its model is given of a withheld result, what its own words may say next to one, and the label of a confirmed backtest. Plus one function of the evaluation's run tool.

${RULE}
Findings to correct: lens answer R1 to R7. Read each with the second reviewer's verdict (${RR}/results/review__answer.json and verify__answer.json; programs in ${RR}/answer/ and ${RR}/answer_verify/).

THE AGENT BEFORE YOU has just changed what the toolkit hands over. Its description of the new shapes:
<<<
${(a && a.shape) || '(no shape was returned: read backend/strata/plan/toolkit.py, functions _brief, _withheld_brief, _coverage_of, tool_get_trades, tool_get_trade, and class ToolError)'}
>>>
Its other notes for you: ${JSON.stringify((a && a.needs_from_others) || [])}

THE DECISION (made by the developer; implement it, do not replace it with another design)
The findings R2, R3, R4, R5 and R7 are all one weakness: the model inside the application is GIVEN the unconfirmed values of a withheld result (the tool result's \`unconfirmed\` block, and the trades of a withheld backtest), and a check of the numbers in its words then tries to stop it from repeating them. A check of numbers cannot catch every way of repeating a value (a count of twelve or less, a number written as a word, a claim with no number at all such as "the strategy lost money"). So:

D1. The model inside the application is no longer given those values. Add one function (for example for_the_model(r)) through which every tool result passes before it becomes the content of a tool message, and before an excerpt of it is kept with the trace (returned_excerpt): of a result or of a tool error it removes everything under a key \`unconfirmed\` and puts in its place one short sentence without a digit saying that the values of a result that failed its checks are not given to the assistant, that the result is withheld and must be reported as withheld, and that the user can open the values under the answer's technical details. Everything else of the result goes through unchanged (the reading, the parts, the failed checks by name and in words, the notes, \`next\`). The answer the application itself composes is NOT affected: it reads the record through its own call (the technical details the user can open must still show the unconfirmed values, said to be unconfirmed). Check every path by which a value of a withheld result could still reach the model or an unlabelled place of the answer: the result of run_study / run_backtest / run_waiting_plan / get_result / get_trades / get_trade / get_rows / chart_data / compare_results / list_research / get_research, errors, what the turn remembers for later turns (the notebook's memory of earlier plans and results), the trace entries (summary, arguments, returned), and progress messages. Report each path you checked and what you found.
D2. With D1 in place, the rule added in the last round that drops a follow-up suggestion next to a withheld result whenever it states any number nothing confirmed (finding R7: "Run it for 2023", "Try entering at 10:30 instead" were dropped) is removed: a suggestion's text is treated next to a withheld result as it is everywhere else. Keep the check of a suggestion's \`why\` as it is.
D3. Finding R2: _about_the_check must follow the NEW line of the wording rule: for a check that every checked item failed it gives the check's name with no number. (The toolkit's in_words for such a check no longer states a number either.)
D4. Finding R4: the trace line of a decline is written before the call from the model's raw reason and is never replaced, so the trace shows the sentences the number check then drops, right above the note that says they are not repeated. Write the decline's trace line from the text that survived the check (or with no reason at all), in every turn, withheld or not. Look for the same pattern in the other entries written before a call.
D5. Findings R3 and R5 (a count of twelve or less, a number written as a word, a question, its options, a plan's uncertain reasons): with D1 the model has no withheld value to put there. Do NOT add a stricter number check for turns with a withheld result. Instead make sure of D1, and add tests that show, with a scripted model, that after a withheld run the content of every tool message the model received in the turn (and the stored trace) holds none of the withheld record's values: take the values from the stored record itself (its trade count, its net result, its winners, a trade's date and price) and search the tool messages for them.
D6. Finding R1: the label of a confirmed backtest must say of the strikes and of the expirations what the audit did. From check.coverage as the toolkit now hands it over (see the shape above): say for how many of the trades the stored option prices were read; say of the strikes on how many trades they were checked, and when on none, that the strikes could not be checked and why if the coverage says why; say the same of the listed expirations when they were not checked on every trade. Keep the sentence short; when everything was read and checked for every trade it should stay close to what it is now ("... were read for every trade."). The beginning of the label ("The entry moments were calculated twice ... every trade was audited against the plan by separately written code") is asserted by browser tests: keep it.
D7. Finding R6: backend/strata/ai/heldout_v11.py records, for the judges of an evaluation, what was computed for each plan (_technical, and the two places that build the same block from a call's result). Since the last round a withheld result's period, entries, prices and figures are under \`unconfirmed\`, so the tool now records them as null, which reads as "nothing was tested", while still listing the first trades with no warning. Record instead, for a withheld result: that it is withheld, the check that failed (as handed over), and its values under one key named \`unconfirmed\` with the toolkit's own \`what_this_is\` sentence (the period tested, the entries, the prices, the figures, and the first trades, with get_trades' warning). A confirmed result is recorded exactly as before: show it with a before-and-after comparison of _technical's output on a confirmed study and a confirmed backtest (byte for byte). The function _grounding in that file counts numbers "not from a tool"; do not change it, but say in open_questions what it now counts for a withheld result.

CONSTRAINTS
- The number check for results that are NOT withheld is unchanged (the small-count exemption stays as it is).
- Nothing about what is shown of a confirmed result changes except the end of the label (D6).
- The evaluation's measured behaviour is history: you are not trying to reproduce it, only to leave the tool correct for a future run.

TESTS
Each point needs a test that fails without it. Run: tests/test_v11_toolagent.py tests/test_v11_heldout_tool.py tests/test_v11_posteval_withheld.py tests/test_v11_agent_api.py (if it exists) and any other test file that asserts the sentences you change (search backend/tests and frontend/e2e for them). Run the answer reviewer's attack programs (copied into your folder) and say for each case what the model was given and what was shown. Type-check the pages with tsc --noEmit if you touch one.
`

// ----------------------------------------------------------------------------- G3: the older path's study with a capped list
const OWN_3 = `- backend/strata/research/study.py : ONLY what the returned result stores about its qualifying sessions (an added key). No change to any calculation, to res["stats"], or to the capped "sessions" list.
- backend/strata/research/stats.py
- backend/strata/ai/answer.py
- backend/strata/research/robust.py : ONLY the bounds cluster_prop_ci returns
- other readers of a study result's "sessions" list on the older path (backend/strata/research/reasoning.py, challenge.py, graph.py, report.py, pipeline.py, backend/strata/api/tasks.py): ONLY where one of them presents a figure computed from the capped list as a figure of the whole study, and only the smallest change that makes the statement true
- NOT backend/strata/research/views.py and NOT backend/strata/api/research_api.py: another agent is editing those two files right now. If one of them presents a capped figure as a figure of the whole study, describe it exactly in needs_from_others (file, lines, what it says, what it should say) and the developer makes the change after both of you have finished.
- tests: backend/tests/test_v11_audit_leftovers.py, a new file backend/tests/test_v11_posteval_capped_study.py
You must not edit: backend/strata/research/verify.py, research/views.py, research/performance.py, research/forward.py, backend/strata/api/research_api.py (other agents have them), research/reference.py, research/reference_options.py, backend/strata/plan/*, backend/strata/engine/*, backend/strata/ai/toolagent.py, frontend/*.`

const TASK_3 = `YOUR TASK: the answer of a study on the older path (the path used when no tool-capable model is active: strata.research.study runs it, strata.research.stats judges it, strata.ai.answer words it).

Findings to correct: lens older_wording R1, R3, R4 (R2 belongs to another agent). Read each with the second reviewer's verdict (${RR}/results/review__older_wording.json and verify__older_wording.json; programs in ${RR}/older_wording/ and ${RR}/older_wording_verify/).

WHAT IS REQUIRED
1. R1, a wrong result. research/study.py returns "sessions": rows[-max_out:] (the last 4,000 qualifying sessions by default) and "sessions_truncated". stats.study_block counts the answer's n, hits, ambiguous sessions, weeks and the week-resampled test and range from that list. So for a study with more than 4,000 qualifying sessions the headline ("The outcome happened on 1,605 of 3,620 qualifying sessions ... 44.3% (95% range ...)"), the Sample size line and everything else computed in study_block describe only the most recent 4,000 sessions while being presented as the whole study, and contradict the check right below them, which uses res["stats"] (all 8,409). A loose condition over SPY's whole history reaches this easily.
   Correct it at the source: have the study store, compactly, what study_block needs of EVERY qualifying session (as "baseline_sessions" already does for the baseline: the dates, one letter per outcome, the end returns), and have study_block and study_robustness use that when the list is capped, so that every figure of the answer is of the whole study. The capped "sessions" list itself stays as it is (the pages show it as a table). Decide whether the compact list is stored always or only when the list is capped by what keeps a study with 4,000 qualifying sessions or fewer byte-for-byte unchanged in its stored result apart from keys you add, and say which you chose.
   A result stored before this correction has no such list: for a capped result without it, the answer must not present the capped figures as the whole study. Take the counts that res["stats"] holds for the whole study where they exist, and say plainly in the headline and in the Sample size line that the remaining figures cover only the most recent N qualifying sessions and that running the study again gives them for all.
   Then look at every other reader of res["sessions"] on the older path (the files named under the files you own, and views.py and api/research_api.py, which you may read but not edit). For each, say in your report whether it presents a figure from the capped list as a figure of the whole study. Correct those that do, with the smallest change; list those you leave and why.
2. R3. The week-resampled range now shows a bound of exactly 0.0% or 100.0% when a hit or a miss was observed ("1 of 50 ..., 2.0% (95% range 0.0% to 10.5% ...)"), a range that includes a rate the data rules out. When at least one hit was observed the lower bound must not be below the Wilson interval's lower bound, and when at least one miss was observed the upper bound must not be above the Wilson interval's upper bound. Keep the interval otherwise as it is (the union that makes it no narrower than Wilson's elsewhere), keep it deterministic, and say what the reproduction cases print now.
3. R4. "(1 more were ambiguous: ...)" must be "1 more was ambiguous". The Sample size line "59 qualifying sessions whose outcome is known, of 60 (1 ambiguous) in 51 separate weeks" reads as 60 sessions in 51 weeks, but the weeks are counted over the 59: write it so that it cannot be misread, for example "59 of the 60 qualifying sessions have a known outcome (1 ambiguous); those 59 fall in 51 separate weeks".

CONSTRAINTS
- No calculation of the study changes: res["stats"] and every existing key of a study's result are identical before and after for the same question (compare the stored JSON of at least three real SPY studies, one of them with more than 4,000 qualifying sessions, between ${PRE} and the current tree; only added keys may differ).
- For a study with 4,000 qualifying sessions or fewer the answer's text is identical before and after except where R3 or R4 changes it: show it on real studies.
- The wording of a backtest's answer is untouched.

TESTS
Each point needs a test that fails without it. Run: tests/test_v11_audit_leftovers.py tests/test_v11_posteval_capped_study.py tests/test_v11_audit_answers.py and every test file that asserts wording of answer.py or stats.py that you change (search backend/tests for the sentences). Run the reviewer's big_study.py (copied) on the current code and quote the headline, the Sample size line and the Order check for the capped study, before and after.
`

// ----------------------------------------------------------------------------- G4: limits
const OWN_4 = `- backend/strata/ai/llm.py : only price, cost_usd, spend_limit, spent_usd, spend_guard and what status() reports of spending
- backend/strata/api/settings.py : only if you choose to refuse an invalid value of llm.spend_limit_usd or llm.prices where it is saved
- frontend/src/pages/Settings.tsx : only SpendUsed and the spending limit's input
- frontend/e2e/zz_v11_settings.spec.ts (you cannot run it: write it so that it is right by reading)
- scripts/docker-entrypoint.sh
- tests: backend/tests/test_v11_spend.py, backend/tests/test_v11_entrypoint.py
You must not edit backend/strata/plan/*, backend/strata/mcp_server.py, ai/toolagent.py or frontend/src/lib/types.ts.`

const TASK_4 = `YOUR TASK: the spending limit for hosted models must fail closed for every value a setting can hold, its display must agree with the guard, and the container's start-up script must recognise the forms it says it recognises.

Findings to correct: lens limits R1 to R6. Read each with the second reviewer's verdict (${RR}/results/review__limits.json and verify__limits.json; programs in ${RR}/limits/ and ${RR}/limits_verify/).

Background: hosted language models cost money. Strata calls one only under a spending limit the user sets in Settings; llm.spend_guard enforces it from the server's own record of usage before every hosted request. No paid call may ever be made by you or by a test: every test replaces the provider's transport with a recorder, as tests/test_v11_spend.py does, so that nothing leaves the machine. PUT /api/settings stores llm.spend_limit_usd and llm.prices without validating them.

WHAT IS REQUIRED
1. R1. A price in llm.prices that is not a finite number of zero or more (NaN, infinity, a negative number, given as numbers or as strings) must never lower or disable the limit. Today NaN makes the amount spent NaN, "NaN >= limit" is false, and every hosted call goes through, while Settings says hosted models are not called. Make it fail closed in depth: (a) such a custom price is not used (the model is then priced as it would be without the entry: the built-in price, or the high-side price of a model without a known price, and it is named among the models without a known price if that is what it becomes); (b) spent_usd treats a total that is not finite or is negative as unreadable (usd None with its error text); (c) spend_guard refuses when the amount is None, not finite or negative. Then the sentence Settings shows for usd null is true again; check the comment above it.
2. R2. A limit that is not a finite number (inf, 1e999, NaN, given as a number or a string) must count as no limit set: spend_limit() returns 0, the guard refuses with its "no spending limit is set" message, and Settings says the same. Also decide and say what a negative limit is (today max(0, ...) makes it none).
3. R5. frontend/e2e/zz_v11_settings.spec.ts types the original limit back into the field and expects the saved value to equal it; the field now keeps two decimals, so an original of 4.005 saved through the API fails the spec. Restore the original only through the API (request.put), or compare with the value as the field cuts it.
4. R6. The limit's input silently drops every character that is not a digit or a point, so a pasted "4,50" becomes a limit of 450 dollars and "1e3" becomes 13. An input that holds anything other than digits and at most one point (after trimming spaces and one leading "$") must leave the field and the setting as they were, not be reinterpreted; typing a third decimal is still simply not taken. Say what the field does for "4,50", "1e3", "$4.50", " 4.5 ", "4.005", ".5", "" and "abc".
5. R4. scripts/docker-entrypoint.sh does not recognise Python's combined short options that end in m ("python -Bm strata.plan", "python -um strata.mcp_server", "python -Bmstrata.plan"), nor the long option that takes a value ("python --check-hash-based-pycs never -m strata.mcp_server"): the tool is then prepared first (a download for a tool that uses no network), and with STRATA_SKIP_FETCH=1 and a failing preparation it never starts. Recognise them correctly: in a group of short options the first of c, m, W, X decides (c: the rest is code, not a tool; W or X: the rest of the group, or the next word, is its value; m: the rest of the group, or the next word, is the module). Keep everything that is recognised or refused now exactly as it is. The script must stay POSIX sh (it is run by sh, dash and bash in the tests).
6. R3. Add the forms no test holds today: ('python','-W','ignore','-m','strata.mcp_server') as a tool; ('python','--','-m','strata.plan'), ('python','-cimport sys','-m','strata.plan') and ('node','-m','strata.plan') as not a tool; and the forms of point 5 with their look-alikes that must NOT be recognised ('python','-Bc','m','-m','strata.plan' is code "m"; 'python','-Wm','strata.plan' has W's value "m" and then a script). Check your tests by breaking the script in a copy (the reviewer's mutate.py shows how) and say which mutations each new form catches.
7. Docker is not available and must not be used: say in your report that the script was exercised with stand-in programs only.

TESTS
Each point needs a test that fails without it. Run: tests/test_v11_spend.py tests/test_v11_entrypoint.py tests/test_v6_security.py and any test that asserts the spending texts. Type-check the page with tsc --noEmit. Give docs_need the exact list of forms the script recognises and of those it does not.
`

// ----------------------------------------------------------------------------- G5: the older path's check at the close
const OWN_5 = `- backend/strata/research/verify.py : ONLY _closed_at_the_close and the texts that backtest() returns
- tests: backend/tests/test_v11_posteval_close.py
You must not edit anything else. You may READ backend/strata/research/reference_options.py and backend/strata/engine/engine.py to learn what each records of an exit; do not edit them.`

const TASK_5 = `YOUR TASK: the text of the older path's check of a same-day option trade must say truthfully which exits were re-priced from option prints.

Finding to correct: lens older_wording R2. Read it with the second reviewer's verdict (${RR}/results/review__older_wording.json and verify__older_wording.json; programs close_runs.py, count_close.py, ref_1105.py in ${RR}/older_wording/ and the verifier's folder).

Background: strata.research.verify.backtest re-prices a single long call or put independently (strata.research.reference_options) and compares it trade by trade with the engine's trades. When an exit falls at the session's close, neither calculation reads an option print for it: both value the contract by the application's rule (its intrinsic value against the underlying's last price). The text of the check says so. It counts those exits from the calendar alone (_closed_at_the_close: the exit time is at or after the session's close). But an exit can also land at the close on a full session when the contract has no recorded price from the exit time on: on 2026-11-05 the 754 call has no print at 15:59, both calculations exit at 16:00 at the rule's value, and the text still says "Re-priced independently from the stored option prints: all 711 trades ..." and "On 7 of the 711 trades ..." where 8 exits were valued by the rule.

WHAT IS REQUIRED
1. Count the exits valued by the rule from what the two calculations themselves record: the engine's legs carry "exit_basis": "expiration_value" for such an exit (records written since this correction of the engine; older stored results have no such key; another agent is adding, at the same time as you, the value "partly_expiration_value" for a leg that was partly sold earlier and "assignment_value" for an early assignment: count "expiration_value" and "partly_expiration_value", and do not rely on the engine file being unchanged while you work), and the re-pricing's per-trade record shows it too (read reference_options.py to see exactly which fields: do not guess from names). A trade counts when either side says so; the calendar test stays as the fallback for a record that carries neither.
2. Reword the two texts for the case where some but not all exits were at the close, so that no sentence claims that all trades were re-priced from prints. Suggested: "Re-priced independently from the stored option prints, except the exits of K of the N trades: all N trades and the TOTAL are the same. On those K trades the exit was at the session's close (the session closed at or before the exit time, or the contract had no recorded price from the exit time to the close): there both calculations valued it by the application's rule (...), not from an option print, and their agreement on those exits checks the arithmetic and not that rule." Keep the text of the case with no such exit byte for byte, and the text of the case where every exit is at the close as it is. The "differs" texts need the same care.
3. The statuses and every number of the check stay as they are.

TESTS
Each point needs a test that fails without it (the existing test file drives verify.backtest with stand-ins and with a small hand-written store; add a trade whose leg carries exit_basis on a full session, and one known only from the re-pricing's record). Run tests/test_v11_posteval_close.py and tests/test_v11_posteval_engine.py. Then run the real case (the reviewer's close_runs.py, copied) at 15:59 and at 16:00 for calls and puts and quote the texts.
`

// ----------------------------------------------------------------------------- G6: the read-back of a compiled plan
const OWN_6 = `- backend/strata/plan/backtest.py : ONLY read_back and the helpers that serve it (_shape, _cmp, _shape_words). Another agent has just finished editing other parts of this file (the method sentence and the withheld branches): do not touch them, and do not touch compile().
- tests: backend/tests/test_v11_backtest.py (the read-back tests only), backend/tests/test_v11_posteval_plan.py
You must not edit anything else. Do not open plan/recheck.py or plan/audit.py.`

const TASK_6 = `YOUR TASK: three small defects in the read-back of a compiled backtest plan (strata.plan.backtest.read_back compares the engine configuration that compile() wrote with the plan, and a difference withholds the result).

Findings to correct: lens compiler_and_engine_record R5, R6, R7. Read each with the second reviewer's verdict (${RR}/results/review__compiler_and_engine_record.json and verify__compiler_and_engine_record.json; programs attack_a.py, attack_a2.py in ${RR}/compiler_and_engine_record/).

WHAT IS REQUIRED
1. R5. An exit expression with about a thousand nested "not" makes _shape recurse past the limit and read_back raises RecursionError, where it must report a difference under "exits". read_back must never raise on a configuration it cannot read: an expression it cannot read is a difference ("an engine exit expression cannot be read"), whatever the reason. Make the walk safe for deep nesting or catch the failure, and say which.
2. R6. The message of a read-back difference writes numbers with six significant digits, so two values that differ in the seventh digit are shown as the same text for the engine and the plan. Write the numbers so that two different values never read the same (repr, or 17 significant digits).
3. R7. A comment in tests/test_v11_backtest.py says that the same comparison joined to another "is a different exit", above a case that joins the comparison to itself. Make the comment true (any form other than the compiler's own is refused, also one that means the same), and add the case that joins the comparison to a DIFFERENT one.
4. The read-back must still accept every plan the compiler writes: run  STRATA_REGRESSION=studies STRATA_REGRESSION_DATA=${DATA}  with tests/test_v11_posteval_plan.py -k reads_back_as_compiled  (it compiles the backtest plans of the regression set on the stored history and reads each back) and give its last line.

TESTS
Each point needs a test that fails without it. Run: tests/test_v11_backtest.py tests/test_v11_posteval_plan.py, and the gated test of point 4.
`

// ----------------------------------------------------------------------------- G7: the engine's record of how a leg was closed
const OWN_7 = `- backend/strata/engine/engine.py : ONLY the recording of exit_basis (in _close_leg, settle_expiring, the early-assignment code and trade_record) and the comments that describe it. No change to any price, quantity, timing, exit decision or figure.
- backend/strata/research/performance.py : only fills() and what it reports of a leg's exit
- backend/strata/research/views.py : only the trade rows' "price_source" / what the rows say of the exit
- backend/strata/research/forward.py : only what it copies of a leg into a forward record, and only under the condition in point 4 below
- backend/strata/api/research_api.py : only the list of leg fields it passes on
- frontend/src/pages/lab/CalendarView.tsx, frontend/src/pages/lab/Report.tsx, frontend/src/pages/lab/Performance.tsx, frontend/src/pages/validate/Forward.tsx : only the texts that say what an exit was priced on; frontend/src/lib/types.ts : only the type of a leg, if it needs the key
- tests: backend/tests/test_v11_posteval_engine.py, a new file backend/tests/test_v11_posteval_exit_basis.py
You must not edit anything else, in particular not engine/rules.py, not backend/strata/plan/*, not backend/strata/research/verify.py. You must NOT OPEN: backend/strata/research/reference_options.py, backend/strata/plan/audit.py, backend/strata/plan/recheck.py, backend/strata/plan/study.py (they are the independent checks of the engine and must stay independent of whoever edits it).`

const TASK_7 = `YOUR TASK: the engine's record of how a leg was closed (the key exit_basis of a leg, added after the evaluation) must be true in every case, and the older pages that show an exit must use it.

Background: when an option leg is closed at the closing instant of its expiration session, the engine values it at the contract's intrinsic value against the underlying's last price, not at a recorded option trade. Since the last round the leg's record carries "exit_basis": "expiration_value" for that, and the calendar view says "(value at expiration, not a trade)". The review found cases where the label is untrue or unused.

Findings to correct: lens compiler_and_engine_record R1, R2, R3, R4. Read each with the second reviewer's verdict (${RR}/results/review__compiler_and_engine_record.json and verify__compiler_and_engine_record.json; programs eng_run.py, legview.py, fills_log.py in ${RR}/compiler_and_engine_record/).

THE VALUES OF exit_basis (decided by the developer; other agents are writing the same three names into the tool descriptions and the check of the older path right now, so use exactly these)
- null: the exit price is a recorded price (a trade print, a quote or a theoretical price, as price_source says).
- "expiration_value": the WHOLE leg was closed at its expiration, at the contract's value there. Not a trade.
- "partly_expiration_value": part of the leg was sold earlier at recorded prices and the rest was closed at its expiration; the leg's exit price is the average of the two.
- "assignment_value": the leg was closed by early assignment at its intrinsic value against the session's close. Not a trade.

WHAT IS REQUIRED
1. R1. A leg partly sold by an exit stage and then closed at its expiration gets "expiration_value" today, and the calendar calls its averaged price "value at expiration, not a trade". Record "partly_expiration_value" for it, and have the calendar say what it is (for example "average of an earlier sale and the value at expiration"). Correct the comments that describe the key in engine.py. (The comment in backend/strata/plan/toolkit.py belongs to another agent, who has been told the three values.)
2. R4. An early-assigned leg is closed at its intrinsic value, and the calendar shows the last recorded mark beside it as "trade print". Record "assignment_value", and have the calendar say "(intrinsic value at assignment, not a trade)".
3. R2. The execution log (research/performance.py fills(), shown by lab/Performance.tsx) treats a clock sale at the expiration close as a fill priced from a stored print, compares its intrinsic value with the last stored bar and reports "stored bar differs" (695 of 711 exits in the reviewer's run), under a text that says a mismatch means the stored data has changed since the run. A leg whose exit_basis says its exit was not a recorded price must be reported as what it is (as the branch for settled legs already does: not priced from a print, not counted as checked or as matching, counted with the settlements), and a partly sold leg must not be reported as a mismatch for the part that was a value. A result stored by older code has no exit_basis: say what the log does for it and whether that is still true.
4. R3. The run's trade table says "priced on: trade print" for a trade whose exit is the value at expiration (research/views.py builds the row from legs[0].price_source; lab/Report.tsx renders it), and the forward-test table does the same (research/forward.py copies price_source and exit_print without exit_basis; validate/Forward.tsx renders it). Carry exit_basis into the rows and say it ("trade print; exit at the value at expiration"). For forward.py there is a condition: a forward test seals each session's record, and a sealed record must stay verifiable. Read how a session is sealed and verified (tests/test_v7_forward.py). Add the key to the legs of forward records ONLY if a session sealed before your change still verifies after it and nothing about how a seal is computed for old sessions changes; otherwise leave forward.py alone and say so in not_corrected with the reason.
5. Nothing but the label changes. Show it as the last round did: run the engine on the stored history for several configurations (a same-day call sold at 13:00, 15:59 and 16:00; one with an exit stage that sells half; a short put with early assignment; a spread held to expiration) on ${PRE} and on the current tree, and compare every trade: every existing field must be identical; only exit_basis may differ, and only in the cases above. Give the counts.

TESTS
Each point needs a test that fails without it (a staged leg, an early assignment, the execution log's rows for a clock sale at the close, the trade rows). Run: tests/test_v11_posteval_engine.py tests/test_v11_posteval_exit_basis.py tests/test_v7_forward.py and every test file that asserts fills(), the trade rows or the texts you change (search backend/tests and frontend/e2e). Type-check the pages with tsc --noEmit. Say in docs_need what the documents must say of exit_basis.
`

// ----------------------------------------------------------------------------- the verifiers
const FINDINGS = {
  type: 'object',
  properties: {
    rechecked: { type: 'array', items: { type: 'object', properties: {
      id: { type: 'string', description: 'the finding of the review, e.g. "handover R1"' },
      gone: { type: 'boolean' },
      what_you_ran_and_saw: { type: 'string' },
    }, required: ['id', 'gone', 'what_you_ran_and_saw'] } },
    findings: { type: 'array', items: { type: 'object', properties: {
      id: { type: 'string' }, title: { type: 'string' },
      severity: { type: 'string', enum: ['wrong_result', 'unconfirmed_value_shown', 'false_statement', 'fails_open', 'broken_behaviour', 'test_gap', 'minor'] },
      introduced: { type: 'string', enum: ['by_this_round', 'before_this_round'] },
      file: { type: 'string' }, lines: { type: 'string' },
      what_is_wrong: { type: 'string' }, reproduction: { type: 'string', description: 'the exact command and the output that shows it' },
      smallest_correction: { type: 'string' },
    }, required: ['id', 'title', 'severity', 'introduced', 'file', 'what_is_wrong', 'reproduction', 'smallest_correction'] } },
    tests_that_do_not_fail_without_their_correction: { type: 'array', items: { type: 'string' } },
    report_claims_not_true: { type: 'array', items: { type: 'string' }, description: 'statements of the correcting agent\'s report that you found untrue' },
    examined: { type: 'array', items: { type: 'string' } },
    forbidden_files_opened: { type: 'array', items: { type: 'string' } },
    files_written_outside_own_folder: { type: 'array', items: { type: 'string' } },
  },
  required: ['rechecked', 'findings', 'tests_that_do_not_fail_without_their_correction', 'report_claims_not_true', 'examined', 'forbidden_files_opened', 'files_written_outside_own_folder'],
}

const verifier = (g, reports) => `You are an independent reviewer of corrections made to an application called Strata, a historical market research engine (Python backend in backend/strata, React pages in frontend/src). It runs studies and option backtests on stored market history, checks each result with independently written code, and WITHHOLDS a result when the checks disagree: no figure of a withheld result may be given as an answer.

A review found defects; a second reviewer confirmed each; an agent has just corrected them. You did not write the corrections. Your job is to find out whether each defect is really gone and what the corrections broke or left untrue. Assume nothing the correcting agent says: run it.

YOU CHANGE NOTHING in the repository: no file of ${REPO} may be created, edited or deleted by you. Write only inside your own folder ${W}/${g.key}_verify/ (create it). To try a change, copy backend/strata and backend/tests there and work on the copy.

${where(g.key + '_verify')}
THE GROUP YOU CHECK: ${g.title}
The findings that were to be corrected: ${g.findings}
The files the correcting agent was allowed to change:
${g.owned}

THE CORRECTING AGENT'S REPORT (not evidence: check it)
<<<
${JSON.stringify(reports, null, 1).slice(0, 60000)}
>>>
${g.rule || ''}
WHAT TO DO
1. See exactly what changed: compare the files above between ${PRE} and ${REPO} (diff -u). Read every changed line.
2. For EACH finding listed above: run its reproduction again on the current code (the reviewers' programs are in ${RR}/<lens>/ and ${RR}/<lens>_verify/; copy what you need into your folder and adapt it if the hand-over changed shape) and say whether the defect is gone, quoting what you saw. "Gone" means the user-visible or client-visible defect cannot be produced any more, not that a test was added.
3. Attack the corrections. Look for: a value of a withheld result still reaching an unlabelled place by another path; a statement in a new or changed sentence that is not true in some case (try the cases at the edges: none, one, all, a record written by older code, an empty result, theoretical prices, a two-leg trade); behaviour of a CONFIRMED result that changed although it should not have (compare with ${PRE} on real stored history); a fail-open; anything written outside the allowed files. ${g.attack || ''}
4. Check the tests: for each correction, undo it in a copy (backend/strata and backend/tests copied into your folder, PYTHONPATH=. , check strata.__file__) and see that a test fails. Name every correction whose removal leaves all tests passing.
5. Run the group's test files on the current code and give the last line.

Report only what you reproduced. For each finding give the exact command and the output that shows it. Do not report style. If you opened a forbidden file or wrote outside your folder, say so.
`

const GROUPS = {
  handover: { key: 'handover', title: 'what the toolkit hands over of a result (MCP, the in-application agent, the command line)', findings: 'lens handover R1, R2, R3, R4, R5, R6; the toolkit\'s part of lens answer R1 (check.coverage) and R2 (the wording when every checked item failed)', owned: OWN_1, rule: '\n' + RULE,
    attack: 'Here in particular: every tool of the toolkit called on a withheld study and on a withheld backtest over a real MCP connection (the handover reviewer\'s mcp_probe.py shows how; always --data-dir and --results-dir in your folder): search each result and each error outside `unconfirmed` for the record\'s own values. Check that check.coverage is true for a one-leg and a two-leg backtest, for a delta strike, on intraday, end-of-day and theoretical prices.' },
  answer: { key: 'answer', title: 'the in-application research agent: what its model is given of a withheld result, its own words, the label of a confirmed backtest; one function of the evaluation\'s run tool', findings: 'lens answer R1, R2, R3, R4, R5, R6, R7', owned: OWN_2, rule: '\n' + RULE + '\nThe developer\'s decision for this group: the model inside the application is no longer GIVEN the unconfirmed values of a withheld result (they are removed from every tool message and from the excerpts kept with the trace), so the stricter number check for suggestions was removed again, and no stricter check was added for questions or small counts. Judge R3, R5 and R7 by that: the question is whether any value of a withheld record can still reach the model or an unlabelled place of the answer, not whether a scripted model that invents a number is stopped.\n',
    attack: 'Here in particular: with a scripted model (no network; the answer reviewer\'s attack_agent.py and the verifier\'s agent_cases.py show how), after a withheld backtest and after a withheld study, dump every tool message the model received in the turn and in the NEXT turn of the same notebook, the stored trace and the stored answer, and search them for the stored record\'s values (trade count, net result, winners, a trade\'s date and prices, the first calculation\'s counts). Check that the technical details the user can open still show the unconfirmed values, labelled. Check the label of a confirmed backtest against the audit\'s own checks for a delta strike, a strike in points from another leg, end-of-day prices with more trades than the sample, and theoretical prices. Check that heldout_v11._technical gives byte-identical output for confirmed results before and after.' },
  older_study: { key: 'older_study', title: 'the older path\'s study answer when the list of sessions is capped; the week-resampled range; two sentences', findings: 'lens older_wording R1, R3, R4', owned: OWN_3,
    attack: 'Here in particular: run real SPY studies with more than 4,000 qualifying sessions (the reviewer\'s big_study.py) and with fewer, on ' + PRE + ' and on the current tree: every figure of the capped study\'s answer must now be of the whole study and agree with res["stats"]; a study under the cap must give the same stored result (apart from added keys) and the same text apart from R3/R4. Read a capped result stored by the tree before this round with the current code: its answer must say what its figures cover. Check the other readers of the capped list that the agent says it left. Check the range for 0, 1, n-1 and n hits.' },
  limits: { key: 'limits', title: 'the spending limit for hosted models (fail closed for every stored value), its display and input, and the container\'s start-up script', findings: 'lens limits R1, R2, R3, R4, R5, R6', owned: OWN_4,
    attack: 'Here in particular: no paid call may be made by you; replace the transport as tests/test_v11_spend.py does. Try every value a setting can hold for llm.spend_limit_usd and llm.prices (numbers and strings: NaN, inf, -inf, negative, 1e999, empty, a list of the wrong length, a dict) and say for each what the guard does and what Settings would show. Run the start-up script with stand-in programs under sh, dash and bash for every form in its header comment and for look-alikes; break the script in a copy to see the new tests fail. Docker must not be used.' },
  read_back: { key: 'read_back', title: 'the read-back of a compiled backtest plan: it must never raise, its message must show two different numbers as different, and one test comment', findings: 'lens compiler_and_engine_record R5, R6, R7', owned: OWN_6,
    attack: 'Here in particular: feed read_back configurations it cannot read (deep nesting of every operator, very long expressions, numbers at the edges of float precision, non-string values where an expression is expected) and see that it reports a difference and never raises; check that every plan of the regression set still compiles and reads back (STRATA_REGRESSION=studies STRATA_REGRESSION_DATA=' + DATA + ' with tests/test_v11_posteval_plan.py -k reads_back_as_compiled); check that the other agent\'s parts of backtest.py (the method sentence, the withheld branches) were not touched by this agent: compare with the handover agent\'s report.' },
  engine_record: { key: 'engine_record', title: 'the engine\'s record of how a leg was closed (exit_basis), the execution log, the trade rows and the forward records that show it', findings: 'lens compiler_and_engine_record R1, R2, R3, R4', owned: OWN_7,
    attack: 'Here in particular: you must NOT open backend/strata/research/reference_options.py, backend/strata/plan/audit.py, plan/recheck.py or plan/study.py. Run the engine on the stored history on ' + PRE + ' and on the current tree for a same-day call sold at 13:00, 15:59 and 16:00, a position with an exit stage that sells half, a short put with early assignment, a spread held to expiration and a position on theoretical prices: every existing field of every trade must be identical, and exit_basis must be true of each leg (check it against the leg\'s own exit time, exit reason, stage exits and prices). Run fills() on those trades and on the same trades with exit_basis removed (a result stored by older code): no exit valued by the rule may be reported as a stored-bar mismatch. If forward.py was changed: a forward session sealed by the tree before this round must still verify.' },
  close_check: { key: 'close_check', title: 'the older path\'s check of a same-day option trade: which exits it says were re-priced from prints', findings: 'lens older_wording R2', owned: OWN_5,
    attack: 'Here in particular: run the real case at 12:30, 13:00, 15:30, 15:59 and 16:00 for calls and puts (the reviewer\'s close_runs.py) and compare the count in the text with the engine\'s legs (exit_basis) and with the re-pricing\'s own per-trade record; read a result stored by older code (no exit_basis) through the check.' },
}

phase('Correct')
const chain = agent(common('handover', OWN_1) + '\n' + TASK_1, { label: 'fix:handover', phase: 'Correct', schema: REPORT, model: 'opus' })
  .then((a) => parallel([
    () => agent(common('answer', OWN_2) + '\n' + TASK_2(a), { label: 'fix:answer', phase: 'Correct', schema: REPORT, model: 'opus' }),
    () => agent(common('read_back', OWN_6) + '\n' + TASK_6, { label: 'fix:read_back', phase: 'Correct', schema: REPORT, model: 'opus' }),
  ]).then((rest) => ({ handover: a, answer: rest[0], read_back: rest[1] })))
const others = parallel([
  () => agent(common('older_study', OWN_3) + '\n' + TASK_3, { label: 'fix:older_study', phase: 'Correct', schema: REPORT, model: 'opus' }),
  () => agent(common('limits', OWN_4) + '\n' + TASK_4, { label: 'fix:limits', phase: 'Correct', schema: REPORT, model: 'opus' }),
  () => agent(common('close_check', OWN_5) + '\n' + TASK_5, { label: 'fix:close_check', phase: 'Correct', schema: REPORT, model: 'opus' }),
  () => agent(common('engine_record', OWN_7) + '\n' + TASK_7, { label: 'fix:engine_record', phase: 'Correct', schema: REPORT, model: 'opus' }),
])
const [c, o] = await Promise.all([chain, others])
const fixed = { handover: c.handover, answer: c.answer, read_back: c.read_back, older_study: o[0], limits: o[1], close_check: o[2], engine_record: o[3] }
log('corrections finished: ' + Object.keys(fixed).map((k) => k + (fixed[k] ? '' : ' (no report)')).join(', '))

phase('Verify')
const checked = await parallel(Object.keys(GROUPS).map((k) => () =>
  agent(verifier(GROUPS[k], k === 'answer' ? { answer: fixed.answer, handover_shape: fixed.handover && fixed.handover.shape } : fixed[k]),
    { label: 'verify:' + k, phase: 'Verify', schema: FINDINGS, model: 'opus' }).then((v) => ({ group: k, verdict: v }))))
return { fixed, checked }
