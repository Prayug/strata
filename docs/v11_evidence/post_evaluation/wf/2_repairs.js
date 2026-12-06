export const meta = {
  name: 'v11-repairs-after-final-review',
  description: 'Six agents with disjoint file ownership correct the defects the final review confirmed in the post-evaluation changes',
  phases: [
    { title: 'Records', detail: 'what a withheld result stores and hands over', model: 'opus' },
    { title: 'Answer and read-back', detail: 'the agent answer and page; the plan read-back', model: 'opus' },
    { title: 'Other areas', detail: 'engine record label, older-path wording, limits', model: 'opus' },
  ],
}

const S = '<scratch>'
const R = S + '/v11/posteval/final_review'
const W = S + '/v11/posteval/repairs'
const REPO = '<repository>'
const DATA = S + '/v11/posteval/data'

const common = (key, owned) => `You are correcting defects in an application called Strata. They were found by an independent review of changes that had been made after the application's evaluation ended, and each was confirmed by a second reviewer. Strata is a historical market research engine (Python backend in backend/strata, React pages in frontend/src): it runs studies ("on how many sessions did X happen") and option backtests on stored market history, checks each result with independently written code, and WITHHOLDS a result when the checks disagree. No figure of a withheld result may be given as an answer.

Other agents are correcting other files of the same repository at the same time as you. Stay strictly inside the files you own. If your work seems to need a change in a file you do not own, do not make it: write it in needs_from_others.

THE FILES YOU OWN (edit these and no others)
${owned}

WHERE THINGS ARE
- Repository: ${REPO}. Its last commit is the previous version (V10); the whole of V11 is uncommitted work. Do not commit, stash, reset, restore, checkout or otherwise change anything with git (git diff, git show, git log to read are fine).
- The code exactly as it was evaluated ("frozen"), read only: ${S}/v11/frozen_tree/backend/strata
- The review. Each finding's full text, its reproduction and the second reviewer's verdict are in ${R}/results/review__<lens>.json and ${R}/results/verify__<lens>.json (lenses: withheld_values, closing_minute, older_wording, limits_and_machine, plan_compiler). The reviewers' reproduction programs are in ${R}/<lens>/ and ${R}/<lens>_verify/. Read them; to run one, copy it into your own scratch folder first.
- Stored market history for calculations, read only: use the data folder ${DATA} (it holds a link to the market store: SPY and a few other symbols, daily and one-minute bars; recorded option trades for SPY from 2024-01-18 to 2026-11-27).
- Your own scratch folder, the only place outside your owned files where you may write: ${W}/${key}/ (create it).

HOW TO RUN THINGS
- Python: ${REPO}/backend/.venv/bin/python (3.12; polars, numpy, duckdb, scipy, pytest installed; pandas is NOT; install nothing, download nothing, use no network).
- The current code on the stored history:
  ( cd ${REPO}/backend && STRATA_NO_DOTENV=1 STRATA_INSTANCE_GUARD=0 STRATA_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 STRATA_DATA_DIR=${DATA} ./.venv/bin/python -B ${W}/${key}/your_program.py )
- The frozen code: the same environment variables, but  cd ${S}/v11/frozen_tree/backend  and add PYTHONPATH=. and call the interpreter by its full path.
- A research plan:  ... -B -m strata.plan --results-dir <a folder inside your scratch folder> run <plan.json>  (exit status 2 means withheld). ALWAYS pass --results-dir.
- Tests: ( cd ${REPO}/backend && STRATA_INSTANCE_GUARD=0 PYTHONDONTWRITEBYTECODE=1 ./.venv/bin/python -B -m pytest -p no:warnings -q -o addopts="" -p no:cacheprovider tests/<file> )
- Run only the test files named in your task and those you add or touch. Do NOT run the whole test suite, and do not run \`pnpm build\` or any browser test: other agents are editing other files right now, and the developer runs the whole suite, the build and the browser tests after all of you have finished. For TypeScript you may run  ( cd ${REPO}/frontend && pnpm exec tsc --noEmit -p . )  which writes nothing.
- To show that a test fails without your correction, copy backend/strata and backend/tests into your scratch folder, undo the correction in the copy, and run the test there with PYTHONPATH=. (a test that checks strata.__file__ helps you be sure which copy ran).
- One calculation at a time: this machine has 16 GB and other programs of its owner are running. The shell is zsh on macOS: there is no \`timeout\` command; quote globs.

HARD RULES
- Edit only the files you own; create no other file in the repository except a new test file your task names. Never leave a __pycache__ (always -B and PYTHONDONTWRITEBYTECODE=1).
- Do not open: ${REPO}/docs/v11_evidence, any .env file, anything under ~/.claude, ${REPO}/data/app.db, or another agent's scratch folder under ${W}.
- Never run \`python -m strata.mcp_server\` or any tool run without --results-dir inside your scratch folder and --data-dir ${DATA}; let nothing write into ${REPO}/data.
- Do not start or stop any server, model or program that is not your own; do not run \`ollama\`; no Docker; no network.
- Do not edit any document (docs/*.md, README.md): say in docs_need what the documents must now say, and the developer writes it.
- Add no regular expression or keyword matching that reads a user's request.
- A correction of wording, of a label or of what is handed over must not change any figure of a confirmed result. If you find that a figure must change, stop and report it.
- Write comments and messages in plain English in the style of the surrounding code. Where the surrounding code marks a change made after the evaluation (for example "V11, after the evaluation"), mark yours the same way.

WHAT DONE LOOKS LIKE
- Each finding given to you is corrected, or you say plainly in not_corrected why it was not.
- Each correction has a test that fails without it, and you say how you checked that it fails.
- The test files named in your task pass, and you give the exact commands and their last lines.
- You return the structured report. Do not claim more than you did: an independent reviewer will reproduce every finding again on your result.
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
    docs_need: { type: 'array', items: { type: 'string' }, description: 'sentences the documents (README, docs/*.md, tool descriptions you do not own) must now say or stop saying' },
    needs_from_others: { type: 'array', items: { type: 'string' } },
    shape: { type: 'string', description: 'only if your task asks for it: an exact description, with small JSON examples, of the data you now hand to the next agent' },
    open_questions: { type: 'array', items: { type: 'string' } },
    forbidden_files_opened: { type: 'array', items: { type: 'string' } },
    files_written_outside: { type: 'array', items: { type: 'string' }, description: 'anything written outside your owned files and your scratch folder; empty if none' },
  },
  required: ['corrected', 'not_corrected', 'files_changed', 'tests_run', 'before_and_after', 'docs_need', 'needs_from_others', 'open_questions', 'forbidden_files_opened', 'files_written_outside'],
}

const RULE = `THE RULE YOU ARE ENFORCING
A withheld result is not an answer. Everything a user or an AI client is shown of it must be either (1) free of values that the run or either calculation produced, or (2) inside ONE clearly labelled place for unconfirmed values. "Values" are counts of sessions or of trades, rates, averages, dollar figures, and the dates and prices of trades. They include the number of trades of a withheld backtest and the counts of the first calculation of a withheld study. What may be said freely: that the result is withheld, the names of the checks that failed, how many items failed a check and what share of those checked that is, and what the two calculations differ in, in plain words.

THE WORDING OF A FAILED CHECK (decided; use it everywhere a failed check is put into words)
- Never print a check's \`checked\` count: it is often the withheld record's own number of trades.
- Say how many failed and, when \`checked\` is a positive number, the share in words: "1 failed (under 1% of those checked)", "22 failed (about 31% of those checked)", "154 failed (all of those checked)". Under 1% is "under 1%"; a share that would round to 100% while something passed is "over 99%".
- The check named "the audit's figures equal the record's" stays as it is: "N figures differ" / "1 figure differs".
- The check of the entry moments ("the two calculations of the entry moments agree") states NO count: its \`failed\` is a number of differences, not of moments, and its \`checked\` is the first calculation's own disputed count. Say "the two calculations pick different sessions or minutes".
`

const OWN_1A = `- backend/strata/plan/result.py
- backend/strata/plan/backtest.py : ONLY the code that builds the record of a WITHHELD backtest (the branch where the two calculations of the entry moments disagree, and the branch after the audit where the status is "withheld": headline, notes, figures). Do not touch compilation (_exits, read_back, _triples, compile) or anything that makes or changes a trade: another agent will edit read_back in this file after you have finished.
- backend/strata/plan/toolkit.py
- backend/strata/plan/__main__.py
- backend/strata/api/plan_api.py : only if what it returns for a withheld result must follow the toolkit
- tests: backend/tests/test_v11_posteval_withheld.py (tests of records, headlines, the tool results and the command line; the next agent adds the agent's tests to the same file after you), test_v11_toolkit.py, test_v11_toolkit_backtest.py, test_v11_plan_cli.py, test_v11_mcp.py; and test_v11_backtest.py, test_v11_plan_api.py, test_v11_study.py only where an assertion states wording or a shape that you changed.
You may READ any file of backend/strata except those the hard rules forbid. You must not edit plan/study.py, plan/recheck.py, plan/audit.py, ai/toolagent.py, ai/heldout_v11.py or anything in frontend/.`

const TASK_1A = `YOUR TASK: what a withheld result stores, and what is handed over of it (the record, the tool result an AI client receives, the command line).

Findings to correct. From the lens withheld_values: F1 and F2 (the record side: the words and the stored check), F4, F5, F6, F7, F9. From the lens limits_and_machine: F5, F6 and the wording part of F1. Read each in the JSON files, with the second reviewer's verdict, before you start.

${RULE}
WHAT IS REQUIRED
1. result.failed_check_in_words follows the wording above. Everything that puts a failed check into words goes through it.
2. backtest.py, the withheld branches only:
   (a) the headline when only late_exits failed must not say "of the N trades" (N is the withheld record's trade count): say how many trades could not be closed and the share of those checked, in the form above;
   (b) the headline when the entry moments disagree must say where the first difference lies through result.difference_in_words (no machine path, no value), and the check stored for that case must not carry counts that are then read as "N of M checked";
   (c) a note of a withheld backtest that holds a value of the run (any digit) is not a note of the answer: keep it in the record with the unconfirmed values (see 4), not in \`notes\`.
3. result.py, run_study: a study with several measures that is withheld on a later measure must carry that measure's differences where the headline says they are (F4). The top-level \`check\` of the record must say agree false and hold the differences of every withheld measure, each saying which measure it belongs to, and differences_total must be true.
4. toolkit._brief is what run_study, run_backtest and get_result return, and what the MCP server serves to an AI client. For a withheld result its top level may hold only what is free of values: result_id, kind, status, the reading, parts, assumptions and conventions (they come from the plan), the headline, \`check\` reduced to {method, agree: false, and the reasons free of values: for a study the places that differ in plain words, for a backtest each failed check's name with failed_check_in_words}, and \`next\`. Everything else goes under ONE key named \`unconfirmed\`: a study's sessions, conditions with their counts, selected, not_evaluable, the figures of both calculations, the differences with their values; a backtest's entries and period counts, its unconfirmed figures, its value-bearing notes, the failed checks' details and examples. The first field of \`unconfirmed\` is \`what_this_is\`: "Values of a result that failed its checks. They are not an answer: do not report them as one. They are here only to look into the failure." The last sentence of the headline must name that place truthfully for both readers (the page calls it the technical details; an AI client finds it under \`unconfirmed\` in the result). The record stored on disk may keep its structure; if you change it, records stored before your change must still be read.
   Update the descriptions of the tools (run_study, run_backtest, get_result, get_trades, and the guide text if it speaks of a withheld result) so that they say exactly this, and say that stored option prices are read for a sample of at most 200 trades wherever a description says that every trade is audited against prices.
5. F9: a withheld record written by older code holds a headline with values. Whenever a withheld record is served, build its headline from its check with the current functions, never from the stored text. Records written by the frozen code must be served without error (the reviewer's old_records.py shows how to make one).
6. __main__._lines (python -m strata.plan run / show): for a withheld result print WITHHELD, the headline and the reasons free of values; then, under one line that says the following are unconfirmed values and not an answer, the rest. The "verification:" line must come from the status: never "agreed" for a withheld result.
7. A confirmed backtest: the next agent has to say truthfully what was checked. Add to \`check\` in the brief of a confirmed or empty backtest a small object \`coverage\`: {"trades": N, "prices_read_for": K, "prices": "recorded" or "theoretical"}, taken from the record's own checks (the audit reads stored option prices for a sample of at most 200 trades spread over the period; with theoretical prices it reads none). Read plan/audit.py to learn what its record means, but do not edit it.
8. toolkit._room_for_a_result (limits_and_machine F5, F6, F1): the refusal must not contain the absolute path of the results folder, because an AI client reads it: name it as "the results folder (--results-dir; by default plan_results in the data folder)". The number of bytes in the message must be the real threshold: compare against an integer number of bytes and state that integer. Say what MB means (1 MB = 1,048,576 bytes) or write MiB. Correct the docstring of mb_text so that it is true. The comment or docstring of the bound must say that it is checked when a run starts, so runs already in progress still store their results. Add no locking.
9. get_trades hands over the legs of trades with \`price_source\`. Another agent is adding a field \`exit_basis\` to the engine's leg records (null normally; "expiration_value" when the exit price is the contract's value at its expiration and not a recorded trade). Pass it through beside price_source with .get, so that records without it still work.

TESTS
Add or change tests so that each numbered point above has one that fails without it. Among them: the two cases of the review that leaked a disputed count (a backtest whose entry moments disagree; a backtest withheld with the audit's figures differing on the number of trades) checked on the headline, on the brief returned by the toolkit and on what the command line prints; a study withheld on its second measure; a record written by the frozen code; the refusal message of the size bound (no absolute path, the true threshold at the byte). Run: tests/test_v11_posteval_withheld.py tests/test_v11_toolkit.py tests/test_v11_toolkit_backtest.py tests/test_v11_plan_cli.py tests/test_v11_mcp.py tests/test_v11_backtest.py tests/test_v11_plan_api.py tests/test_v11_study.py tests/test_v11_heldout_tool.py tests/test_v11_regression.py tests/test_v11_v10_audit_plans.py. tests/test_v11_toolagent.py will probably fail after your change, because the agent still reads the old shape: that is the next agent's work. Say exactly which of its tests fail and why, and change nothing in ai/toolagent.py.

IN YOUR REPORT, the field \`shape\` is required: describe exactly, with one small JSON example each, the brief of (i) a withheld study, (ii) a withheld backtest whose audit failed, (iii) a backtest withheld because the entry moments disagree, (iv) a confirmed backtest with its coverage. The next agent builds the answer and the page from your description alone.
`

const OWN_1B = `- backend/strata/ai/toolagent.py
- frontend/src/pages/v8/Answer.tsx, frontend/src/pages/v8/PlanCard.tsx, frontend/src/lib/types.ts (types only)
- tests: backend/tests/test_v11_toolagent.py, backend/tests/test_v11_posteval_withheld.py (add the agent's tests; do not weaken the record tests the previous agent wrote), backend/tests/e2e_v11_states.py, frontend/e2e/zz_v11_states.spec.ts, frontend/e2e/zz_v11.spec.ts (assertions only where wording changed)
You may READ any file of backend/strata and frontend/src except those the hard rules forbid. You must not edit anything in backend/strata/plan/, ai/heldout_v11.py, or any other page.`

const TASK_1B = (a) => `YOUR TASK: the answer the in-application agent composes from a result, and what the page shows of it.

The agent before you changed what the toolkit hands over of a withheld result, and added a \`coverage\` object to the check of a confirmed backtest. Its description of the new shape:
-----
${a && a.shape ? a.shape : '(the previous agent returned no description: read backend/strata/plan/toolkit.py _brief and backend/strata/plan/result.py yourself)'}
-----
What it said the agent's code still needs: ${JSON.stringify((a && a.needs_from_others) || [])}
Its before-and-after notes: ${JSON.stringify((a && a.before_and_after) || []).slice(0, 6000)}

Findings to correct, from the lens withheld_values: F1 and F2 (the agent's side: _withheld_happened and sayable), F3, F8. Read each in the JSON files, with the second reviewer's verdict.

${RULE}
WHAT IS REQUIRED
1. toolagent reads the new brief: _withheld_happened, _withheld_technical, sayable, the answer's \`unconfirmed\` field and anything else that read the fields that moved. Nothing of \`unconfirmed\` may appear in the answer's headline, its "happened" lines, its limits or the model's own words; it is shown only in the technical block that is already labelled as unconfirmed values.
2. F1 and F2: for a withheld result, sayable (what the model's own words may state) allows only: the kind, the status, the reading, the assumptions, the warning, \`next\`, the names of the failed checks with each one's number failed (not the share, never \`checked\`), and the number of places that differ. The two sentences of the review must be dropped by the number check and must not be shown: "The backtest made 42 trades." for a backtest withheld with 42 trades, and "The first calculation found 42 entry moments." when the entry moments disagree. Test both through the same path the review used.
3. F3: the label of a confirmed backtest must be true. Build its sentence from check.coverage: for example "The entry moments were calculated twice and agree, the engine's settings read back as the plan, and every trade was audited against the plan by separately written code; stored option prices were read for 200 of the 704 trades." When prices were read for every trade say so; when the prices are theoretical say that they were not checked against recorded prices. The title stays "All checks passed". Check that the label of an empty backtest and of a confirmed study are still true as worded.
4. F8: when more than one result of an answer is withheld, _answer_check keeps \`parts\` (one for each result, with its name) even if their texts are the same, and the alert on the page (WithheldAlert in Answer.tsx) names each one and uses the plural.
5. Answer.tsx and PlanCard.tsx: the technical block "The unconfirmed values" shows what is under \`unconfirmed\`; no value of a withheld result appears anywhere else on the page. Type-check with tsc --noEmit.
6. The browser spec files and their seed (backend/tests/e2e_v11_states.py, frontend/e2e/zz_v11_states.spec.ts, zz_v11.spec.ts): change only assertions whose wording you changed, exactly. You cannot run them; list every assertion you changed with its old and new text, so the developer can run the specs.

TESTS
Run: tests/test_v11_toolagent.py tests/test_v11_posteval_withheld.py tests/test_v11_plan_api.py tests/test_v11_heldout_tool.py (the evaluation's run tool uses toolagent.quotable: it must still work; do not edit ai/heldout_v11.py, and say so if it needs a change). Each correction needs a test that fails without it.
`

const OWN_5 = `- backend/strata/plan/backtest.py : ONLY read_back, _triples and helpers that serve read_back. Another agent has just finished editing the withheld-record branches of this file: do not touch them, and do not touch _exits or anything that compiles a plan or makes a trade.
- tests: backend/tests/test_v11_posteval_plan.py, backend/tests/test_v11_backtest.py (add tests; change an existing assertion only if your stricter check legitimately changes its text)
You may READ any file of backend/strata except those the hard rules forbid. You must not edit plan/audit.py, plan/study.py, plan/recheck.py or engine/*.`

const TASK_5 = `YOUR TASK: the read-back of a compiled backtest plan must compare the structure of an exit expression, not only its comparisons.

Finding to correct: lens plan_compiler, F1 (read it with the second reviewer's verdict; the reproduction programs are readback.py, mutrun.py and, in the verifier's folder, rb.py and e2e.py).

Background: a research plan is compiled into an engine configuration. read_back turns the compiled configuration back into conditions and compares them with the plan, so that no condition of the plan is dropped or altered by compilation. Today it reduces each exit expression to a SET of (name, operator, number) triples, which loses the and/or structure and loses \`not\`. For a plan that exits at the close one session later it therefore accepts, among others, "position.sessions_held >= 1 or (position.sessions_held > 1 and minutes_to_close <= 0)" (which exits at the open of that session), a version with "not" in front of the clock comparison, a flat "or" of the three comparisons, and "(...) and minutes_to_close <= 0". The compiler never writes such a form, and the independent audit withholds the result when one is forced in, so no wrong figure reaches anyone; but the read-back does not keep the promise its docstring and its check text make.

WHAT IS REQUIRED
1. read_back compares each expression the compiler writes for an exit (and any other compiled expression it reduces to triples: look at every use of _triples) by its parsed structure with the expression the compiler would write for the plan: the same boolean structure, the same comparisons in the same places, no \`not\` unless the compiler writes one. A harmless difference of spelling (spaces, "-0" for "0", redundant brackets) may still be accepted; a different structure may not.
2. Every configuration the compiler itself produces must still be accepted. Show it on: every plan of tests/data/v10_regression.jsonl that is a backtest (compile and read back; no run is needed), the plans in ${R}/inputs/, and the plans the reviewer used.
3. The four rewritten forms of the finding are rejected with the part named ("exits"), in the current code path that a run takes (B.run calls read_back on the compiled configuration).
4. The text of the check that reports the read-back stays true of what it now compares.

TESTS
Tests that fail without the correction for each of the four forms, and a test that every backtest plan of the regression file still reads back. Run: tests/test_v11_posteval_plan.py tests/test_v11_backtest.py tests/test_v11_regression.py tests/test_v11_v10_audit_plans.py tests/test_v11_toolkit_backtest.py tests/test_v11_plan_cli.py. Then run two real plans on the stored history to see the status unchanged: ${R}/inputs/close_exit_21_sessions_later.json (expected: confirmed, 274 trades, net -66,113.89) and ${R}/inputs/open_across_partial_sessions.json (expected: withheld).
`

const OWN_2 = `- backend/strata/engine/engine.py : ONLY trade_record and the minimum needed to know, when the record of a leg is written, that its exit value is the contract's value at its expiration instant. No change to any price, any exit decision or any figure.
- backend/strata/engine/models.py : only if a field on the leg object is needed for that
- backend/strata/api/research_api.py : only the list of leg fields that is handed to the pages
- frontend/src/pages/lab/CalendarView.tsx, frontend/src/pages/lab/Report.tsx (the label of the field)
- tests: backend/tests/test_v11_posteval_engine.py (add tests)
You must NOT open backend/strata/research/reference_options.py, backend/strata/plan/audit.py, backend/strata/plan/recheck.py or backend/strata/plan/study.py: they are checks written independently of the engine and must stay independent of your reasoning. You must not edit engine/rules.py (if your new tests show a defect there, report it), backend/strata/plan/*, or frontend/src/lib/types.ts.`

const TASK_2 = `YOUR TASK: the engine's record of a leg that is closed at its expiration must not call a computed value a trade print; and two clauses added after the evaluation need tests.

Findings to correct: lens closing_minute, F1 and F2 (read them with the second reviewer's verdicts; reproduction programs lasttick2.py, mutate.sh, lastprint.py, and close_exit.py in the verifier's folder).

Background: after the evaluation engine/rules.py was corrected so that an exit by the clock (the time exit, the days-to-expiration exit, the maximum hold) at or after the session's close is carried out at the close; an expiring contract is valued there at its intrinsic value against the underlying's price (engine._mark_leg). That correction is not yours to change.

WHAT IS REQUIRED
1. F1: tests for the two clauses of rules.py that only matter when the session's last tick comes before the closing minute: a days-to-expiration exit set for a time after an early close, and a maximum hold that ends at or after the close, each on a store whose last underlying bar of the session is missing, with the execution flag expiring_legs_settle_at_close False. Each test asserts a sale and not an exercise, and must fail when its clause is removed (show it on a copy in your scratch folder).
2. F2: when a leg is closed at its expiration instant (settled, exercised, expired, or sold by a clock exit at the close of its expiration session), its exit value is the contract's value by rule and not a recorded trade, yet the record stores it as exit_print with price_source "trade_print" and the lab's calendar view prints "(trade print 1.45)". Many parts of the application read price_source, exit_print and exit_price, among them the independent checks, so NONE of the existing fields or numbers may change. Add one field to every option leg of a trade record: \`exit_basis\`, null normally and "expiration_value" when the exit value is the contract's value at its expiration and not a recorded trade or quote. Hand it to the pages (research_api.py lists the leg fields), and make the calendar view say for such a leg "(value at expiration, not a trade)" where it now says "(trade print X)"; the entry side is unchanged. If Report.tsx shows the leg's source for the exit, label it the same way.
3. Show that nothing else moved: on the stored history, a same-day SPY at-the-money call, one contract, bought at 10:00 with a time exit at 16:00 from 2024-01-18 to 2026-11-27 (the configuration in ${R}/inputs/clock_exit_1300.json with the exit time changed) must still give 711 trades and a net result of -8,554.34, and every trade record must be equal to the one the code gave before your change in every key except the added one. Do the same comparison for an exit at 14:00 (expected +3,580.70) and for a position that expires and is exercised or left to expire on some sessions (for instance a one-day call held to expiration). Keep the comparison program in your scratch folder and give its output.

TESTS
Engine tests of the new field on: an ordinary sale before the close (null), a sale by the clock at the close of the expiration session (set), a leg left to expire (set), a leg exercised (set), a leg that does not expire on the exit session and is sold at the close (null: that one is sold at a recorded price). Run: tests/test_v11_posteval_engine.py tests/test_v11_posteval_close.py tests/test_v11_posteval_reference.py tests/test_v11_backtest.py tests/test_engine.py (if it exists; otherwise the engine test files you find with ls tests | grep -i engine), and any test file that compares whole trade records with stored expectations (search the tests for exit_print and price_source). If an existing test compares whole leg records with a stored fixture and now fails only because of the added key, do not edit the fixture: report it in open_questions.
`

const OWN_3 = `- backend/strata/ai/answer.py
- backend/strata/research/stats.py
- backend/strata/ai/agent.py : only _robustness, if a change there is needed for a test
- backend/strata/research/verify.py : ONLY the texts it returns (no change to what is compared or to the exit time it asks for)
- tests: backend/tests/test_v11_audit_leftovers.py, backend/tests/test_v11_posteval_close.py, and any older test whose assertion states wording that you change (name each one you touch)
You may CALL but not edit backend/strata/research/robust.py. You must not edit engine/*, research/reference_options.py, plan/*, ai/toolagent.py.`

const TASK_3 = `YOUR TASK: the wording of a study's answer on the older path, and the text of the older path's check of a sale at the close.

Findings to correct: lens older_wording, F1 to F6; lens closing_minute, F3. Read each with the second reviewer's verdict (reproduction programs: cases.py, edges.py, real_study.py, signal_base.py; v_synth.py, v_real.py and v_agent.py in the verifier's folder).

WHAT IS REQUIRED
1. older_wording F1: a study that has no test against the baseline must not be given the limits that speak of "the p-value in the details" or of a significance test that "is adjusted": add them only when a p-value exists.
2. older_wording F2: the headline says "(likely between L% and H% of such sessions)" and gives the 95% Wilson interval, which treats sessions as independent draws; the same answer's test resamples whole weeks because sessions of one week are not independent, and on a real study the week-clustered interval is clearly wider (29.1% to 39.8% against 31.0% to 38.1%). The range in the headline must not understate the uncertainty in silence. If research/robust.py already has a week-clustered interval of a share that is deterministic for the same input (a fixed seed) and is covered by tests, use it for the headline and say in plain words what it is; where it cannot be computed (too few weeks), give the Wilson interval and say that it treats sessions as independent. If no such deterministic function exists, do not write a new calculation: keep the Wilson interval and say in the sentence that it is a 95% range that treats sessions as independent, which makes it narrower than the truth when sessions of one week move together. Say in your report which of the two you did and why.
3. older_wording F3: when some qualifying sessions are ambiguous (target and stop inside one bar), "K of N qualifying sessions" is false, because N leaves them out while the same answer counts them. Say "K of the N qualifying sessions whose outcome is known" and give the number left out, or use the true number of qualifying sessions. The two counts in one answer must not contradict each other.
4. older_wording F4: a test that calls the agent's own code (Agent._robustness or the function that builds its text) on a study with no test, and asserts that the sentence appears once. It must fail when the two lines that remove the repeated verdict are deleted.
5. older_wording F5: for a study timed by a signal the p-value is computed against all sessions, the qualifying ones included, and the text says "against all other sessions". Make the text say what is computed. Do not change the calculation.
6. older_wording F6: a share that is neither zero nor all must not be printed as 0.0% or 100.0% ("1 of 2,600 qualifying sessions, 0.0%"): print "under 0.1%" and "over 99.9%" in those cases, for the share and for the bounds of the range.
7. closing_minute F3: research/verify.py asks the independent re-pricing for the exit that was run; for an exit "at the close" that is 16:00, where both the engine and the re-pricing value an expiring contract by the application's rule (its intrinsic value against the underlying's last price) and not from an option print. The text for agreement then says "Re-priced independently from the stored option prints: all 711 trades and the -$8,554.34 total are the same." That is not true of the exits. For an exit at the close the text must say what was re-priced from prints (the entries) and what was not (the exits: valued at the close by the application's rule in both calculations, so their agreement checks the arithmetic and not the rule). Keep the status values and every number; change only the words, and only for an exit at the close. Check also the text for a disagreement at the close.
8. The wording for a BACKTEST's reliability line must stay byte-identical: run the reviewer's 18 constructed cases (cases.py) before and after your change and compare.

TESTS
Each point needs a test that fails without it. Run: tests/test_v11_audit_leftovers.py tests/test_v11_posteval_close.py tests/test_v11_audit_answers.py and every test file that asserts wording of answer.py, stats.py or verify.py (search the tests for the sentences you change: "likely between", "against all other sessions", "Re-priced independently", "qualifying sessions"). Then run verify.backtest on the stored history for the same-day SPY call sold at the close (the reviewer's verify_close.py shows how) and quote the new text.
`

const OWN_4 = `- backend/strata/ai/llm.py : only spent_usd, spend_guard and what status() reports of spending
- backend/strata/api/settings.py : only if what it returns of spending must change
- frontend/src/pages/Settings.tsx : only SpendUsed and the spending limit's input
- scripts/docker-entrypoint.sh
- tests: backend/tests/test_v11_spend.py, a new file backend/tests/test_v11_entrypoint.py, frontend/e2e/zz_v11_settings.spec.ts (assertions only where wording changed; you cannot run it)
You must not edit backend/strata/plan/*, backend/strata/mcp_server.py, ai/toolagent.py or frontend/src/lib/types.ts.`

const TASK_4 = `YOUR TASK: the spending limit must fail closed, its display must not contradict the guard, and the container's start-up script needs a test.

Findings to correct: lens limits_and_machine, F2, F3, F4, F7. Read each with the second reviewer's verdict (reproduction programs: test_spend_failopen.py, spendused_text.mjs, entry/run_cases.sh; f3_spend.py, f4_spendused.mjs and entry/run.sh in the verifier's folder).

Background: hosted language models cost money. Strata calls one only under a spending limit the user sets in Settings; the limit is enforced by llm.spend_guard from the server's own record of usage. No paid call may ever be made by you or by a test: every test replaces the provider's transport with a recorder, as tests/test_v11_spend.py does, so that nothing leaves the machine.

WHAT IS REQUIRED
1. F3: when the record of usage cannot be read (the database is locked, or any other error), spent_usd returns 0 today and the guard lets a hosted call through. It must fail closed: the amount is unknown, the guard refuses a hosted call and says that the amount spent could not be read, and Settings says that the amount could not be read where it now says "About $0.00 of $4.00 used". A local model is still never refused. Nothing else about the limit changes (the default, the 30 days, the cost of a model without a price).
2. F4: a limit that is not a whole number of cents gives text that contradicts the guard ("Just under $0.00 of $0.00 used" for a limit of 0.004 while calls are allowed; "About $4.00 of $4.00 used" with calls still allowed for 4.005). Make the line agree with the guard for every limit the input accepts: round the limit to cents where it is entered and saved, or derive the line from the same formatted figures. If you round on the server, the guard and the display must use the same value.
3. F2 and F7: scripts/docker-entrypoint.sh must skip all preparation and print nothing before the program starts for the research tools however the command is spelled: "strata mcp", "strata plan", a full path to strata, "python -m strata.mcp_server", "python -m strata.plan", "python -mstrata.mcp_server", and it must NOT skip preparation for another command merely because one of its arguments contains " -m strata.plan ". "sh -c ..." and "python -m strata.cli mcp" may stay as they are if handling them is not simple: then say so in docs_need, so the document names exactly the forms that work. Add backend/tests/test_v11_entrypoint.py: it runs the script under sh with stand-in programs named strata and python first on PATH, and asserts for each form what reaches standard output before the program's own line, that preparation still runs for "strata serve", that messages go to standard error, and the exit codes for a failed preparation with and without STRATA_SKIP_FETCH=1. Skip the test where sh is not available. The script must stay valid for sh, dash and bash (sh -n, bash -n).
4. Docker is not available and must not be used: say in your report that the script was exercised with stand-in programs only.

TESTS
Run: tests/test_v11_spend.py tests/test_v11_entrypoint.py tests/test_v6_security.py (it reads the compose file and the scripts) and any test that asserts the spending texts. Type-check the page with tsc --noEmit.
`

phase('Records')
const g1 = agent(common('withheld_records', OWN_1A) + '\n' + TASK_1A, { label: 'fix:withheld_records', phase: 'Records', schema: REPORT, model: 'opus' })
  .then((a) => parallel([
    () => agent(common('withheld_answer', OWN_1B) + '\n' + TASK_1B(a), { label: 'fix:withheld_answer', phase: 'Answer and read-back', schema: REPORT, model: 'opus' }),
    () => agent(common('read_back', OWN_5) + '\n' + TASK_5, { label: 'fix:read_back', phase: 'Answer and read-back', schema: REPORT, model: 'opus' }),
  ]).then((rest) => ({ withheld_records: a, withheld_answer: rest[0], read_back: rest[1] })))

const others = parallel([
  () => agent(common('engine_close', OWN_2) + '\n' + TASK_2, { label: 'fix:engine_close', phase: 'Other areas', schema: REPORT, model: 'opus' }),
  () => agent(common('older_wording', OWN_3) + '\n' + TASK_3, { label: 'fix:older_wording', phase: 'Other areas', schema: REPORT, model: 'opus' }),
  () => agent(common('limits', OWN_4) + '\n' + TASK_4, { label: 'fix:limits', phase: 'Other areas', schema: REPORT, model: 'opus' }),
])

const [a, b] = await Promise.all([g1, others])
return { ...a, engine_close: b[0], older_wording: b[1], limits: b[2] }
