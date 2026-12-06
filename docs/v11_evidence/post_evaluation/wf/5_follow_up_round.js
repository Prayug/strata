export const meta = {
  name: 'v11-follow-up-round',
  description: 'Four agents with disjoint file ownership correct what the re-check of the second round found; a fresh agent per group then re-runs every finding on the result',
  phases: [
    { title: 'Correct', detail: 'one agent per group of files', model: 'opus' },
    { title: 'Verify', detail: 'each group re-checked by a fresh agent that did not write the correction', model: 'opus' },
  ],
}

const S = '<scratch>'
const R2 = S + '/v11/posteval/round2'
const W = S + '/v11/posteval/round3'
const PRE = W + '/pre'
const REPO = '<repository>'
const DATA = S + '/v11/posteval/data'

const where = (key) => `WHERE THINGS ARE
- Repository: ${REPO}. Its last commit is the previous version (V10); the whole of V11 is uncommitted work. Do not commit, stash, reset, restore, checkout or otherwise change anything with git (git diff, git show, git log to read are fine).
- The tree as it was just before this round of corrections, read only: ${PRE} (backend/strata, backend/tests, frontend/src, frontend/e2e, scripts, docs, README.md). Use it for before-and-after comparisons.
- The code exactly as it was evaluated ("frozen"), read only: ${S}/v11/frozen_tree/backend/strata
- What this round answers: the re-check of the previous round of corrections. Each finding's full text and reproduction are in ${R2}/results/verify__<group>.json (groups: handover, answer, read_back, older_study, limits, close_check, engine_record) under the keys "findings" and "tests_that_do_not_fail_without_their_correction". The re-checkers' programs are in ${R2}/<group>_verify/ and the previous round's own reports in ${R2}/results/fix__<group>.json. Read them; to run a program, copy it into your own scratch folder first.
- Stored market history for calculations, read only: the data folder ${DATA} (it holds a link to the market store: SPY and a few other symbols, daily and one-minute bars; recorded option trades for SPY from 2024-01-18 to 2026-11-27).
- Your own scratch folder, the only place outside the repository files you are allowed to change where you may write: ${W}/${key}/ (create it).

HOW TO RUN THINGS
- Python: ${REPO}/backend/.venv/bin/python (3.12; polars, numpy, duckdb, scipy, pytest installed; pandas is NOT; install nothing, download nothing, use no network).
- The current code on the stored history:
  ( cd ${REPO}/backend && STRATA_NO_DOTENV=1 STRATA_INSTANCE_GUARD=0 STRATA_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 NUMBA_CACHE_DIR=${W}/${key}/numba STRATA_DATA_DIR=${DATA} ./.venv/bin/python -B ${W}/${key}/your_program.py )
- The tree before this round, or the frozen code: the same environment variables, but  cd ${PRE}/backend  (or ${S}/v11/frozen_tree/backend), add PYTHONPATH=. and call the interpreter by its full path. Print strata.__file__ to be sure which copy ran.
- ALWAYS set NUMBA_CACHE_DIR to a folder inside your scratch folder, as above, in every command that imports strata (tests included): otherwise the compiler's cache files are written into the source tree that ran.
- A research plan:  ... -B -m strata.plan --results-dir <a folder inside your scratch folder> run <plan.json>  (exit status 2 means withheld). ALWAYS pass --results-dir.
- Tests: ( cd ${REPO}/backend && STRATA_INSTANCE_GUARD=0 PYTHONDONTWRITEBYTECODE=1 NUMBA_CACHE_DIR=${W}/${key}/numba ./.venv/bin/python -B -m pytest -p no:warnings -q -o addopts="" -p no:cacheprovider tests/<file> )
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

After the application's evaluation ended, corrections were made and reviewed in several rounds. In the last round seven agents corrected thirty findings and seven fresh agents re-checked them: nearly every finding was gone, and the re-check found a smaller number of new points, most of them in the corrections themselves. This is the LAST correction round and it answers that re-check. Keep every change as small as its point needs: a change that goes beyond its point creates new things to check, and nobody corrects after you.

Other agents are correcting other files of the same repository at the same time as you. Stay strictly inside the files you own. If your work seems to need a change in a file you do not own, do not make it: write it in needs_from_others.

THE FILES YOU OWN (edit these and no others)
${owned}

${where(key)}
MORE RULES FOR YOU
- Edit only the files you own; create no other file in the repository except a new test file your task names.
- Say in docs_need what the documents (README.md, docs/*.md) must now say or stop saying; the developer writes them.
- Add no regular expression or keyword matching that reads a user's request.
- A correction of wording, of a label or of what is handed over must not change any figure of a confirmed result. If you find that a figure must change and your task does not say so, stop and report it.
- Every sentence you write or change must be true in every case it can be shown in. Before you finish, try each one on: none, one and all; a record stored by older code; an empty result; theoretical (modelled) prices; a trade of two legs.
- Write comments and messages in plain English in the style of the surrounding code. Where the surrounding code marks a change made after the evaluation ("V11, after the evaluation"), mark yours the same way.
- To show that a test fails without your correction, copy backend/strata and backend/tests into your scratch folder, undo the correction in the copy, and run the test there with PYTHONPATH=. (check strata.__file__ to be sure which copy ran).

WHAT DONE LOOKS LIKE
- Each point given to you is corrected, or you say plainly in not_corrected why it was not.
- Each correction has a test that fails without it, and you say how you checked that it fails.
- The test files named in your task pass, and you give the exact commands and their last lines.
- You return the structured report. Do not claim more than you did: an independent agent will reproduce every point again on your result and look for what your change broke.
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
    open_questions: { type: 'array', items: { type: 'string' } },
    forbidden_files_opened: { type: 'array', items: { type: 'string' } },
    files_written_outside: { type: 'array', items: { type: 'string' }, description: 'anything written outside your owned files and your scratch folder; empty if none' },
  },
  required: ['corrected', 'not_corrected', 'files_changed', 'tests_run', 'before_and_after', 'docs_need', 'needs_from_others', 'open_questions', 'forbidden_files_opened', 'files_written_outside'],
}

const RULE = `THE RULE ABOUT A WITHHELD RESULT
A withheld result is not an answer. Everything a user or an AI client is shown of it must be either (1) free of values that the run or either calculation produced, or (2) inside ONE clearly labelled place for unconfirmed values (the key \`unconfirmed\` of a tool result, which starts with \`what_this_is\`; the TECHNICAL DETAILS block of the command line; the technical details of an answer). "Values" are counts of sessions or of trades, rates, averages, dollar figures, and the dates and prices of trades. They include the number of trades of a withheld backtest. What may be said freely: that the result is withheld, the names of the checks that failed, how many items failed a check and what share of those checked that is (never the checked count; "all of those checked failed" with no number when every one failed), and what the two calculations differ in, in plain words. The model inside the application is not given what is under \`unconfirmed\` at all: strata.ai.toolagent.for_the_model replaces it by one fixed sentence without a digit.
`

const EXIT_BASIS = `THE VALUES OF A LEG'S exit_basis (decided by the developer; use exactly these names and meanings)
- null: the exit price is the price the run used at the exit time (a recorded trade price on recorded prices; a theoretical price on theoretical prices).
- "expiration_value": the WHOLE leg was closed at its expiration, at the contract's value there. Not a trade.
- "partly_expiration_value": part of the leg was closed earlier at the prices the run used, the rest at its expiration at the contract's value there. The exit price is the average over the contracts.
- "assignment_value": the WHOLE leg was closed by early assignment, at its intrinsic value against the session's close. Not a trade.
- "partly_assignment_value" (NEW in this round): part of the leg was closed earlier at the prices the run used, the rest by early assignment at its intrinsic value. The exit price is the average over the contracts.
`

// ----------------------------------------------------------------------------- G1: plan side
const OWN_1 = `- backend/strata/plan/toolkit.py
- backend/strata/plan/backtest.py : ONLY the method sentences (METHOD, METHOD_MOMENTS and one more you add), where run() stores them, and in read_back the cutting of long messages
- backend/strata/ai/toolagent.py : ONLY NOT_FOR_THE_MODEL, for_the_model and its call sites, _prices_audited and the function that builds the label of a confirmed backtest from it, and (point 11) the place where an answer is given its links to a table of trades or sessions
- backend/strata/api/v8_api.py : ONLY _plan_explore, and only if point 11 needs it
- frontend/src/pages/v8/Explore.tsx, frontend/src/pages/v8/Answer.tsx, frontend/src/pages/v8/data.ts : ONLY what point 11 needs
- backend/tests/test_v11_posteval_withheld.py, backend/tests/test_v11_toolkit_backtest.py, backend/tests/test_v11_toolkit.py, backend/tests/test_v11_toolagent.py, backend/tests/test_v11_backtest.py, backend/tests/test_v11_plan_api.py, backend/tests/test_v11_mcp.py`

const TASK_1 = `YOUR TASK: twelve small points in what the toolkit hands over of a result, in what the in-application agent's model is told, in the label of a confirmed backtest, in the read-back's messages, and in one page. Ids in brackets name the re-check's findings (files verify__handover.json, verify__answer.json, verify__read_back.json).

${RULE}
1. [handover HV-6, answer A1] On a WITHHELD backtest, get_trade answers an existing trade number in the withheld shape and a missing one with a top-level not_found error, so a client that tries numbers learns the number of trades (a withheld value) outside \`unconfirmed\`. Correct: for a withheld backtest a missing number is answered in the SAME withheld shape as an existing one (top level: result_id, status, warning, trade_number; \`unconfirmed\`: what_this_is first, then "trade": null), never with an error. The model inside the application then receives the same reply for every number. Check get_trades the same way (an offset past the end, every \`which\`): nothing at the top level of either trade tool may differ with the withheld record's own values. A confirmed backtest keeps its present replies and errors exactly.
2. [HV-5] TRADES_WITHHELD says "an independent check of its trades failed" also for a backtest withheld because its two calculations of the entry moments disagree; that one was never run and has no trades. Choose the warning by the failed check: for that record say that the two calculations of its entry moments disagree, so nothing was run and it has no trades. No digit in either warning.
3. [HV-4] A backtest with status "empty" (no session met the entry conditions: nothing is compiled, read back, run or audited) is stored and handed over with METHOD, which says the engine configuration was read back and every trade was checked. Give it a method sentence of its own with no digit, for example "The entry moments were worked out twice by two independently written programs and compared; no session met the entry conditions, so nothing was run." Store it in run(), and have toolkit._method_of choose it for a record stored by older code too (recognise such a record by what it holds, not by a version). Then read what the in-application agent's label says of an empty backtest: if it claims the configuration was read back or that trades were audited, give an empty backtest a true label. The beginning of the label of a backtest WITH trades ("The entry moments were calculated twice ... every trade was audited against the plan by separately written code") is asserted by browser tests and must stay exactly as it is.
4. [HV-1] The run_backtest description and the docstring of _coverage_of say the listed expirations are read "for the sample otherwise". On theoretical prices no stored expiration is read on any trade (the re-checker's cov.py modeled_otm7: expirations_checked 0 of 84). Say: read for every trade on recorded intraday prices, for the sample on end-of-day prices, and for none on theoretical prices (an exact date is checked on every trade). Put the corrected sentence in docs_need.
5. [HV-2, HV-3] Tests that are missing: (a) check.coverage on a record whose "strikes" check has checked 0 while "prices" has checked N (a delta strike on recorded intraday prices), and on one whose "expirations" count differs from the prices count, so that handing over the prices count in their place fails; (b) the message of get_trade on a backtest that has no trades ("it has no trades").
6. [A2] NOT_FOR_THE_MODEL ends "The user can open its values under the technical details of the answer." It replaces \`unconfirmed\` in the replies of get_trades and get_trade too, and no page shows the list of trades of a plan result, so the model can pass on something untrue. Reword the last sentence so that it is true for every tool and for a study as well as a backtest. Find out first what the technical details of a withheld answer really hold (toolagent._withheld_technical). A wording that would be true if they hold the failed checks and the unconfirmed figures and no list of trades: "The application shows the user the checks that failed and the unconfirmed figures under the technical details of the answer; it shows no list of trades." No digit.
7. [A3] _prices_audited says "the strikes could not be checked" when strikes_checked is 0. The audit counts a trade only when it checked EVERY leg, so in a trade of a delta leg plus a leg set in points from it, one leg's strike was checked on every trade and the sentence is untrue. Say instead "on no trade was the strike of every leg checked". For expirations_checked 0 say "the listed expirations were not checked on any trade". Leave the other wordings of the label as they are.
8. [re-check of the answer group, tests list] The call of for_the_model in _run_pending's trace note does nothing (the summary reads only status, headline and reading, none of them under \`unconfirmed\`) and no test notices its removal. Either remove it, or keep it and add a test in which it matters. Say which and why.
9. [read_back V2] _cut shortens only the "cannot be read" message; the message that writes out what the engine's own exit conditions read is not limited, so a very long flat expression gives a message of megabytes. Pass every text of that message through the same cut, and test it with a long flat expression (bounded length, and it must return quickly).
10. [read_back V1] The previous round extended the full-precision number format (_num) to the strike, costs, slippage, capital and size messages of read_back, and no test holds that. Add an assertion per kind of message that is cheap to reach (for example execution.commission_per_contract raised by 1e-8 must be written with every digit).
11. [the previous round's handover report, needs_from_others] /api/v8/explore now answers 400 with a sentence for a withheld result ("This result is withheld as unconfirmed: ..."). Find out what the pages that call it (frontend/src/pages/v8/data.ts useObservations, used by Explore.tsx and Answer.tsx) show when the route answers 400: the user must read that sentence, not an empty table, a spinner that never ends or a generic failure. And find out whether a WITHHELD answer still offers a link or button that opens a table of its trades or sessions: it must not (the route refuses it). Correct what is wrong in the smallest way; if nothing is wrong, say exactly what you saw and change nothing. You cannot run the browser tests; \`pnpm exec tsc --noEmit -p .\` must pass. If you add an assertion to an existing browser test, say so in open_questions (the developer runs them).
12. The toolkit's words about a leg's exit_basis (the comment near _trade_full and the sentence in the get_trade / get_trades description) must name five values, exactly as below, and be true on theoretical prices too (the present text says an earlier part was sold "at recorded prices"). Another agent is adding the fifth value to the engine in this same round; you only describe it.

${EXIT_BASIS}
TESTS: the seven test files you own must pass. Run them all at the end and give the last line of each.`

// ----------------------------------------------------------------------------- G2: spending limit and close-check tests
const OWN_2 = `- backend/strata/ai/llm.py : ONLY price, cost_usd, spent_usd and what status() reports of spending
- frontend/src/pages/Settings.tsx : ONLY the sentence about models without a usable price in SpendUsed
- frontend/e2e/zz_v11_settings.spec.ts : only if that sentence changes
- backend/tests/test_v11_spend.py
- backend/tests/test_v11_posteval_close.py : tests only. You do NOT own backend/strata/research/verify.py: read it, do not change it`

const TASK_2 = `YOUR TASK: four small points. Ids name the re-check's findings (files verify__limits.json and verify__close_check.json).

1. [limits L2-1] llm.price(): an entry of the setting llm.prices that cannot be used (NaN, infinite, negative, the wrong shape) is now dropped without notice and the model is costed at its listed price. Before the previous round an infinite entry made the guard refuse every hosted call. A price the user stored on purpose must not be set aside quietly, and such a model must never be costed BELOW what it would cost without the entry. Correct: for a model whose stored entry cannot be used, return, element by element, the larger of its listed price (when it is listed) and UNKNOWN_PRICE, with known = False, so that spent_usd names the model in unpriced_models and the Settings page says so. A model with NO entry is unchanged (its listed price, known). Then make the sentence the Settings page shows for unpriced_models true for both kinds of model in that list (one with no listed price; one whose stored price cannot be used), for example "... without a usable price ...". Everything the previous round established must still hold: no value any setting can hold may make the amount spent non-finite or negative, let the guard pass when the limit is used up, or make the page disagree with the guard.
2. [limits L2-2] No test holds the length check of an entry in price(). Add [4], [4, 20, 1] and {"in": 4, "out": 20} to the unusable entries the tests try: each must be treated as unusable and never raise.
3. [close_check V1] In verify._closed_at_the_close, the clause that counts an exit priced exactly at the close (the re-pricing's exit_minute equals the exit time, at or after the close) has no test: with it removed all tests pass, and a result stored by older code (legs without exit_basis) at a 16:00 or "close" exit would again be said to have been re-priced from prints. Add the case: legs without exit_basis, per-trade records with exit_minute 960 and settled False, exit time "close" and 16:00; assert the text that says every exit was at the close.
4. [close_check V2] "A trade counts when either side says so" is not tested when the two records disagree. Add a stand-in case where the engine's leg has exit_basis null while the re-pricing's record says settled (and the reverse), and assert the count K in the text.

For points 3 and 4, show in a copy that each new test fails when the clause is removed, when "any" is changed to "all", and when the engine's record alone decides. If a new test shows that verify.py itself is wrong, do not change verify.py: report it in needs_from_others with the failing case.

TESTS: backend/tests/test_v11_spend.py and backend/tests/test_v11_posteval_close.py must pass. No paid call of any kind: replace the transport as the existing tests do.`

// ----------------------------------------------------------------------------- G3: the engine's record of a leg closed in parts
const OWN_3 = `- backend/strata/engine/engine.py : ONLY the early-assignment code's record of a leg (its exit price, its exit_basis) and the comments that describe exit_basis
- backend/strata/research/performance.py : ONLY exit_basis() and fills()
- frontend/src/pages/lab/CalendarView.tsx, frontend/src/pages/lab/Report.tsx, frontend/src/pages/lab/Performance.tsx, frontend/src/lib/types.ts : ONLY the words and types for exit_basis
- backend/tests/test_v11_posteval_exit_basis.py, backend/tests/test_v11_posteval_engine.py
You do NOT own backend/strata/research/views.py or backend/strata/api/research_api.py (another agent is editing them now).`

const TASK_3 = `YOUR TASK: the engine's record of a leg that was closed in parts. Ids name the re-check's findings (file verify__engine_record.json; the re-checker's programs drive.sh, eng_run.py, legview2.py, fills_check.py are in ${R2}/engine_record_verify/).

YOU MUST NOT OPEN backend/strata/research/reference_options.py, backend/strata/plan/audit.py, backend/strata/plan/recheck.py or backend/strata/plan/study.py: they are the independently written checks of the engine, and whoever corrects the engine must not have read them. You may CALL them through their callers (for example strata.research.verify.backtest).

${EXIT_BASIS}
1. [engine_record N1] A short leg partly bought back by an exit stage and then assigned early: early_assignment sets the leg's exit_price to the intrinsic value and adds the assigned contracts to closed_qty without averaging over the contracts closed earlier, so the leg's exit_price and the leg's own pnl count EVERY contract at the assignment value (the re-checker's trade: 2 contracts, entry 7.82, one bought back by the stage, exit_price 2.68, leg pnl 1028.0, while the trade's pnl, which comes from the cash, is 472.07). The leg is also labelled "assignment_value", which says the whole leg was assigned. The developer's decision: correct the leg's figure and the label together. In early_assignment, average the exit price over the contracts closed, exactly as the expiration code already does for a leg partly sold earlier, and record exit_basis "partly_assignment_value" when part of the leg was closed before the assignment; a leg assigned whole stays as it is. This is the one figure change of this task. NOTHING at the level of the trade may change (pnl, cash, every figure of the result), and no leg other than one partly closed earlier and then assigned early may change in any field. Show both on the stored history, before and after, for: the re-checker's staged short put (drive.sh cur earyputstaged as it wrote it), a plain early assignment, a staged leg held to expiration, a same-day call sold at 13:00 and at 16:00. For the staged-and-assigned trades, show by hand from the stage's own record and the intrinsic value that the new leg figures are right. Run the older path's check on that result before and after (strata.research.verify.backtest, called, not read) and report its status both times: it must not get worse. The engine's version number (ENGINE_VERSION) stays as it is.
2. [N1, the readers] performance.exit_basis() and fills(), the calendar (CalendarView.tsx), the trade table (Report.tsx) and the execution log (Performance.tsx) must say of a "partly_assignment_value" leg what is true of it, in the words of the list above. For a result stored by older code (no exit_basis key) a leg partly closed earlier and then assigned keeps its old exit_price, which IS the intrinsic value: exit_basis() must go on reading such a stored leg as "assignment_value" (true of its exit price); do not infer the new value for stored records. Say in the docstring that the leg-level profit of such a stored leg counts every contract at the assignment value.
3. [N2] On theoretical (modelled) prices the execution log's note and the comments say an earlier part was "sold earlier at recorded prices". Say "closed earlier at the prices the run used" (true for recorded and theoretical prices, for a long leg sold and a short leg bought back) in the note, in the docstring of exit_basis() and in the engine's comments.
4. [N4] The "partial_exit" clause of exit_basis()'s reading of older records has no test: add one (a stored trade flagged partial_exit whose remainder was closed at expiration).
5. Find out, by reading backend/strata/plan/backtest.py (you may read it, not edit it), whether a research plan can produce an exit in stages or a partial exit at all, and whether it can produce an early assignment. Report the answer in open_questions with the lines that show it: the developer needs it to describe what a plan result can hold.

TESTS: backend/tests/test_v11_posteval_exit_basis.py, backend/tests/test_v11_posteval_engine.py and backend/tests/test_v7_performance.py must pass; \`pnpm exec tsc --noEmit -p .\` must pass.`

// ----------------------------------------------------------------------------- G4: every reader of a capped study
const OWN_4 = `- backend/strata/research/study.py : ONLY the compact list of every qualifying session that the result stores when its list of sessions is capped (the key all_qualifying_sessions). No change to any calculation
- backend/strata/research/stats.py, backend/strata/research/reasoning.py, backend/strata/research/challenge.py, backend/strata/ai/answer.py
- backend/strata/research/views.py : ONLY run_calendar, observations and compare where they read a study's sessions. NOT the rows of trades (another agent's)
- backend/strata/api/research_api.py : ONLY the day explanation's lookup of a qualifying session, and in run_day the one field named in point 6
- backend/strata/ai/agent.py, backend/strata/research/memory.py, backend/strata/ai/agent_v5.py, backend/strata/ai/research.py : ONLY the lines that read a study's capped list of sessions as if it were every qualifying session
- backend/tests/test_v11_posteval_capped_study.py, backend/tests/test_v11_audit_leftovers.py, and one new file backend/tests/test_v11_posteval_capped_readers.py
You do NOT own backend/strata/research/performance.py (another agent is editing it now); you may call it.`

const TASK_4 = `YOUR TASK: every reader of a study whose list of sessions is capped. Background: on the older path (strata.research.study) a study keeps at most 4,000 of its qualifying sessions in "sessions" (the most recent). The previous round made the result store a compact list of EVERY qualifying session (all_qualifying_sessions, read through stats.qualifying_sessions) and corrected the answer and several readers. The re-check (file verify__older_study.json; its programs in ${R2}/older_study_verify/; the previous agent's report fix__older_study.json with its needs_from_others) found what is left.

1. [older_study OS1] A capped result stored BEFORE that correction has no compact list. For it study_robustness tests only the listed sessions against the other sessions of their period, and the headline now says so, but the verdict below it still says "over the whole period" (the mixed verdict) and "consistent across years and in later data" (the supported verdict), although nothing was tested over the whole period. When the result is such a stored one, word both verdicts for the most recent N listed sessions.
2. [OS2] challenge.py, same kind of stored result: the sample finding and the clustering finding give counts of the LISTED sessions (known outcomes, weeks, the count of independent observations) beside the whole study's count as if they were of all its sessions, in the titles and in the first sentences. State the listed counts as counts of the listed sessions, in titles and sentences.
3. [OS3] For a freshly run capped study the volatility-band table (reasoning.volatility_explained, and the challenge's regime finding) still differs from the uncapped run of the same study: the level of the volatility index on the previous session (vix_prev) is kept only in the listed rows, and the fallback to the feature store has no value for a few older sessions. Keep vix_prev in the compact list (study.py; stats.qualifying_sessions then gives it) so that the table is the same as the uncapped run's. A compact list stored without it keeps the present fallback; then say in the answer's limits that sessions with no stored volatility value are left out of the bands.
4. [re-check, tests list] These corrections of the previous round are held by no test (each can be undone with all tests passing). Add a test for each, in the new file, that fails when it is undone: reasoning.options_vs_underlying reading stats.qualifying_sessions; its capped limit line; the capped limit lines of threshold_difference (the branch without overlap), volatility_explained and subperiod; for a capped result stored before the correction: study_robustness's in-sample and later-data blocks starting where the list starts, the "Holds in later data" wording, the "Direction, not just a wider range" wording, the headline's variant when there is no p-value, and the baseline figures taken from the stored statistics; and reasoning.cost_survival reading every qualifying session (the present test's synthetic data rounds the difference away: use data on which it shows).
5. [the previous round's needs_from_others] Readers that still take the capped list for every qualifying session. Correct each so that what it shows of a capped study is true: backend/strata/research/views.py run_calendar (older qualifying sessions are shown as "Did not qualify" and counted as not qualifying), observations (count says 4,000 under "Sessions that met the condition": give the listed count AND the total, and say only the most recent are listed) and compare (the curve and the observations are labelled as of the qualifying sessions); backend/strata/api/research_api.py, the day explanation (a qualifying day older than the list is told "The condition did not hold on this session."); backend/strata/ai/agent.py near lines 1897 and 1929-1930; backend/strata/research/memory.py near 343-344; backend/strata/ai/agent_v5.py near 366 and 394; backend/strata/ai/research.py near 379. Where a reader needs a field that only the listed rows hold (the minute of the target, for example), it must say that its figure covers the listed sessions. Read each reader first: if one is already true for a capped study, say so and leave it.
6. [engine_record N3, the calendar half] backend/strata/api/research_api.py run_day copies a leg's exit_basis with l.get("exit_basis"), so for a result stored by older code (no such key) the calendar shows a value at expiration or an assignment as a "trade print". Use strata.research.performance.exit_basis(l, t) for that one field (the function exists; it reads older records). Add a test in your new file with a stored trade without the key.

WHAT MUST NOT CHANGE: no calculation. A study with 4,000 qualifying sessions or fewer must give byte for byte the same stored result and the same texts as before this round (show it on two real studies on the stored history, one of them an options study if the older path has one within reach). The figures of a freshly run capped study must be those of the uncapped run.

TESTS: backend/tests/test_v11_posteval_capped_study.py, backend/tests/test_v11_posteval_capped_readers.py, backend/tests/test_v11_audit_leftovers.py must pass, and so must every existing test file that covers a file you changed (find them with grep; name each and give its last line).`

// ----------------------------------------------------------------------------- verification
const FINDINGS = {
  type: 'object',
  properties: {
    rechecked: { type: 'array', items: { type: 'object', properties: {
      id: { type: 'string', description: 'the point, e.g. "plan_side 1 (HV-6, A1)"' },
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

const verifier = (g, report) => `You are an independent reviewer of corrections made to an application called Strata, a historical market research engine (Python backend in backend/strata, React pages in frontend/src). It runs studies and option backtests on stored market history, checks each result with independently written code, and WITHHOLDS a result when the checks disagree: no figure of a withheld result may be given as an answer.

A re-check of an earlier round of corrections found a list of points; an agent has just corrected them in what is the last correction round. You did not write the corrections. Your job is to find out whether each point is really gone and what the corrections broke or left untrue. Assume nothing the correcting agent says: run it.

YOU CHANGE NOTHING in the repository: no file of ${REPO} may be created, edited or deleted by you. Write only inside your own folder ${W}/${g.key}_verify/ (create it). To try a change, copy backend/strata and backend/tests there and work on the copy.

${where(g.key + '_verify')}
THE GROUP YOU CHECK: ${g.title}
The files the correcting agent was allowed to change:
${g.owned}

THE TASK THE CORRECTING AGENT WAS GIVEN (its numbered points are what you re-check)
<<<
${g.task}
>>>

THE CORRECTING AGENT'S REPORT (not evidence: check it)
<<<
${JSON.stringify(report, null, 1).slice(0, 60000)}
>>>

WHAT TO DO
1. See exactly what changed: compare the files above between ${PRE} and ${REPO} (diff -u). Read every changed line. Say if any file outside the allowed ones differs from ${PRE} in a way this agent's task explains (other agents were changing other files at the same time: name only what belongs to this task).
2. For EACH numbered point of the task: run its reproduction again on the current code (the earlier re-checkers' programs are in ${R2}/<group>_verify/; copy what you need into your folder and adapt it) and say whether it is gone, quoting what you saw. "Gone" means the user-visible or client-visible defect cannot be produced any more, not that a test was added.
3. Attack the corrections. Look for: a value of a withheld result reaching an unlabelled place; a statement in a new or changed sentence that is not true in some case (none, one, all; a record written by older code; an empty result; theoretical prices; a two-leg trade); behaviour or figures of a CONFIRMED result that changed although the task did not say so (compare with ${PRE} on real stored history); a fail-open; anything written outside the allowed files. ${g.attack || ''}
4. Check the tests: for each correction, undo it in a copy (backend/strata and backend/tests copied into your folder, PYTHONPATH=. , check strata.__file__) and see that a test fails. Name every correction whose removal leaves all tests passing.
5. Run the group's test files on the current code and give the last line of each.

Report only what you reproduced. For each finding give the exact command and the output that shows it, say whether it was introduced by this round or was there before it, and give the smallest correction. Do not report style. If you opened a forbidden file or wrote outside your folder, say so.
`

const GROUPS = {
  plan_side: { key: 'plan_side', title: 'what the toolkit hands over of a withheld, an empty and a confirmed backtest; what the in-application agent\'s model is told; the label of a confirmed backtest; the read-back\'s messages; the page\'s table route', owned: OWN_1, task: TASK_1,
    attack: 'Here in particular: over a real MCP connection (the handover re-checker\'s mcp_all.py and probe_n.py in ' + R2 + '/handover_verify show how; always --data-dir and --results-dir in your folder) call every tool on a backtest withheld on a check of its trades, on one withheld on its entry moments, on an empty one and on a confirmed one: outside `unconfirmed` no reply or error may differ with the record\'s own values (try trade numbers and offsets around the end). With a scripted model (the answer re-checker\'s leak.py in ' + R2 + '/answer_verify): the model must receive the same message for an existing and a missing trade number. Check the label and the method sentence for: a delta leg alone; a delta leg plus a leg in points from it; end-of-day prices with more trades than the sample; theoretical prices with an exact and with a nearest expiration pick; an empty backtest; a record stored by older code. Feed read_back long flat expressions. For the page (point 11) you cannot run a browser: read the code path from the route\'s 400 to what is rendered and say exactly what the user would read.' },
  limits_close: { key: 'limits_close', title: 'the price of a hosted model whose stored price cannot be used; tests of the older path\'s count of exits at the close', owned: OWN_2, task: TASK_2,
    attack: 'Here in particular: no paid call may be made by you; replace the transport as tests/test_v11_spend.py does. For a listed and for an unlisted model try every value an entry of llm.prices can hold (numbers and strings: NaN, inf, -inf, negative, 1e999, empty, lists of the wrong length, a dict, null) and say for each what price() returns, what the guard does at a limit that is used up and at one that is not, and what the Settings page would say; a stored entry must never make a model cost less than without it unless it is a usable price the user chose. For the close-check tests, mutate verify.py in a copy (drop the clause, any to all, the engine alone decides, the re-pricing alone decides) and see which new test fails.' },
  engine: { key: 'engine', title: 'the engine\'s record of a leg closed in parts (a leg partly closed by a stage and then assigned early), the execution log and the pages that show it', owned: OWN_3, task: TASK_3,
    attack: 'Here in particular: you must NOT open backend/strata/research/reference_options.py, backend/strata/plan/audit.py, plan/recheck.py or plan/study.py. Run the engine on the stored history on ' + PRE + ' and on the current tree (the earlier re-checker\'s drive.sh and eng_run.py in ' + R2 + '/engine_record_verify) for: the staged short put that is assigned early, a plain early assignment, a staged leg held to expiration on recorded and on theoretical prices, a same-day call sold at 13:00, 15:59 and 16:00, a spread held to expiration. Every figure at the level of the trade and of the result must be identical; at the level of the leg only exit_price, pnl and exit_basis of legs partly closed earlier and then assigned early may differ, and for three such trades work the new leg figures out by hand from the stage\'s own record and the intrinsic value. Check that after the correction the legs\' own profits of such a trade are consistent with the trade\'s profit in the same way as for a trade without a stage (say how you compared). Run fills() and exit_basis() on those trades as stored and with exit_basis removed. Call strata.research.verify.backtest on the staged-and-assigned result on both trees and compare what it says.' },
  older_study: { key: 'older_study', title: 'every reader of a study whose list of sessions is capped; the calendar\'s reading of a leg stored by older code', owned: OWN_4, task: TASK_4,
    attack: 'Here in particular: run real SPY studies with more than 4,000 qualifying sessions (the earlier programs big_study.py, readers.py, answers.py in ' + R2 + '/older_study_verify) and with fewer, on ' + PRE + ' and on the current tree. A study under the cap must give byte for byte the same stored result and the same texts. Every figure every reader shows of a freshly run capped study must equal the uncapped run\'s (max_sessions_out raised). A capped result stored by ' + PRE + ' or by the tree before it must be read with sentences that are true of it: go through each reader named in the task and quote what it now says. Undo each correction named in point 4 in a copy and see its new test fail.' },
}

phase('Correct')
const TASKS = { plan_side: [OWN_1, TASK_1], limits_close: [OWN_2, TASK_2], engine: [OWN_3, TASK_3], older_study: [OWN_4, TASK_4] }
const KEYS = Object.keys(TASKS)
const reports = await parallel(KEYS.map((k) => () =>
  agent(common(k, TASKS[k][0]) + '\n' + TASKS[k][1], { label: 'fix:' + k, phase: 'Correct', schema: REPORT, model: 'opus' })))
const fixed = {}
KEYS.forEach((k, i) => { fixed[k] = reports[i] })
log('corrections finished: ' + KEYS.map((k) => k + (fixed[k] ? '' : ' (no report)')).join(', '))

phase('Verify')
const checked = await parallel(KEYS.map((k) => () =>
  agent(verifier(GROUPS[k], fixed[k]), { label: 'verify:' + k, phase: 'Verify', schema: FINDINGS, model: 'opus' })
    .then((v) => ({ group: k, verdict: v }))))
return { fixed, checked }
