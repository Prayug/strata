export const meta = {
  name: 'v11-final-review-of-post-evaluation-changes',
  description: 'Five independent reviewers try to break the changes made after the evaluation; each finding is then re-checked by a second agent that must reproduce it',
  phases: [
    { title: 'Review', detail: 'five lenses over the post-evaluation diff', model: 'opus' },
    { title: 'Verify', detail: 'reproduce or refute each finding', model: 'opus' },
  ],
}

const S = '<scratch>'
const R = S + '/v11/posteval/final_review'
const REPO = '<repository>'

const common = (key) => `You are reviewing changes that were made to an application called Strata AFTER its evaluation ended. Strata is a historical market research engine (Python backend, React pages): it runs studies ("on how many sessions did X happen") and option backtests on stored market history, checks each result with independently written code, and withholds a result when the checks disagree. You REVIEW. You do not repair anything. You change no file of the repository.

WHERE THINGS ARE
- The repository, read only for you: ${REPO}  (backend/strata = application code, backend/tests = tests, frontend/src = React pages, docs/ = documents).
- The record of what was changed after the evaluation, one unified diff per file: ${R}/diff/by_file/ (file names have "/" written as "__"); the list of all changed files with line counts: ${R}/diff/changed_files.md
- The code exactly as it was evaluated ("frozen"), read only: ${S}/v11/frozen_tree/backend/strata
- Stored market history for calculations, read only: use the data folder ${S}/v11/posteval/data (it holds a link to the market store: SPY and a few other symbols, daily and one-minute bars; recorded option trades for SPY from 2024-01-18 to 2026-11-27, expirations 0 to 7 days out).
- Inputs you may use: ${R}/inputs/ (one engine configuration and two research plans that exposed defects) and ${R}/tools/ (two small programs the developer used to compare the engine with the independent re-pricing; read them to see how the functions are called, then write your own programs).
- Your own folder, the ONLY place where you may write: ${R}/${key}/ (create it).

HOW TO RUN THINGS
- Python: ${REPO}/backend/.venv/bin/python (3.12; polars, numpy, duckdb, scipy, pytest are installed; pandas is NOT; install nothing, download nothing, use no network).
- The current code on the stored history:
  ( cd ${REPO}/backend && STRATA_NO_DOTENV=1 STRATA_INSTANCE_GUARD=0 STRATA_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 STRATA_DATA_DIR=${S}/v11/posteval/data ./.venv/bin/python -B ${R}/${key}/your_program.py )
- The frozen code: the same environment variables, but  cd ${S}/v11/frozen_tree/backend  and add PYTHONPATH=. and call the interpreter by its full path. Check once that strata.__file__ is the copy you mean.
- A research plan (the V11 path):  ... -B -m strata.plan --results-dir <a folder inside your own folder> run <plan.json>   (other commands: guide, schema, tools, check, show; exit status 2 means the result was withheld). ALWAYS pass --results-dir.
- Tests: ( cd ${REPO}/backend && STRATA_INSTANCE_GUARD=0 PYTHONDONTWRITEBYTECODE=1 ./.venv/bin/python -B -m pytest -p no:warnings -q -o addopts="" -p no:cacheprovider tests/<file> )
- A backtest over the whole stored option history (711 sessions) takes about a minute. Run ONE calculation at a time: this machine has 16 GB and other programs of its owner are running.
- The shell is zsh on macOS: there is no \`timeout\` command; quote globs; an unquoted variable is not split into words.

HARD RULES
- Write only inside your own folder. Never write, create or delete anything in the repository (no __pycache__ either: always -B and PYTHONDONTWRITEBYTECODE=1), and nothing in the frozen copy.
- Do not open: ${REPO}/docs/v11_evidence (the evaluation's records), any .env file, anything under ~/.claude, ${REPO}/data/app.db, or another reviewer's folder under ${R}.
- Never run \`python -m strata.mcp_server\` or any tool run without --results-dir pointing into your own folder and --data-dir ${S}/v11/posteval/data; let nothing write into ${REPO}/data.
- Do not start or stop any server, model or other program that is not your own; do not run \`ollama\`; do not use Docker; use git only to read (git diff, git show, git log); run no browser tests.
- Print no credentials and no dumps of the environment.

WHAT TO RETURN
A finding only when you can show it: the file and lines, what is wrong, and a reproduction (the exact command or the program in your folder, and the output that shows it). A suspicion you could not reproduce goes into not_reproduced, not into findings. In examined, say plainly what you checked and found sound, with the numbers you measured. No finding is a legitimate result: do not pad.
Severities: "wrong_result" (a number or a status that is wrong), "unconfirmed_value_shown" (a value of a withheld result presented where a reader could take it for an answer), "false_statement" (text shown to a user, or written in a document or a comment, that is not true), "crash", "test_gap" (a behaviour the change introduces that no test would catch if it broke), "minor".
For each finding say whether the behaviour was introduced by the changes or was already in the frozen code (run the frozen code to tell).
`

const LENSES = [
  {
    key: 'closing_minute',
    subject: 'the corrections at the session\'s closing minute',
    prompt: `YOUR SUBJECT: the corrections at the session's closing minute.
Files: backend/strata/engine/rules.py, backend/strata/engine/engine.py (a comment only), backend/strata/research/reference_options.py, backend/strata/research/verify.py, backend/strata/config.py (ENGINE_VERSION 7.0.2 -> 7.0.3), and the tests backend/tests/test_v11_posteval_engine.py, test_v11_posteval_reference.py, test_v11_posteval_close.py.

What is claimed:
(1) Before, an exit by the clock (the time exit, the days-to-expiration exit, the maximum hold) set for exactly the minute the session closes was not carried out as a sale: an expiring option was exercised or left to expire. Now an exit at or after the session's close is carried out at the close; an expiring contract is valued there at its intrinsic value against the underlying's last price.
(2) The independent re-pricing (strata.research.reference_options.option_backtest) settles an expiring contract at the close when the exit is at or after the closing minute (before: only after it).
(3) strata.research.verify.backtest re-prices an exit "at the close" at 16:00, the time strata.ai.draft compiles it to (before: 15:55).
(4) After the corrections the engine and the re-pricing agree trade for trade for a same-day SPY at-the-money call, one contract, bought at 10:00 and sold at 13:00, 14:00, 15:59, 16:00 or 16:05, over 711 sessions (2024-01-18 to 2026-11-27). The developer measured net results of -384.30, +3,580.70, -2,718.65, -8,554.34 and -8,554.34 on the current code, and on the frozen code: engine -1,221.26 / re-pricing -518.30 at 13:00, engine +374.50 / re-pricing -4,727.65 at 16:00, and agreement at the other three times.
(5) The version bump makes stored results of the older pages be calculated again when they are asked for, and makes a running forward test record the change of engine; nothing stored is deleted, hidden or mislabelled.

Try to break these. In particular, positions the developer did NOT measure:
- puts;
- contracts that do NOT expire on the exit session (1 to 7 days to expiration) with a time exit at 16:00, or at 13:00 on an early close: at what price does the engine now sell, is it a recorded price or something invented, was it the same on the frozen code, and does the re-pricing agree?
- multi-leg positions through the engine (a vertical spread, a straddle) with a time exit at the close;
- the days-to-expiration exit and the maximum hold at the close;
- the ExecutionConfig flag expiring_legs_settle_at_close both True (the plan path sets it) and False (the older path's default);
- the early-close sessions 2024-07-03, 2024-11-29, 2024-12-24, 2025-07-03, 2025-11-28, 2025-12-24, 2026-11-27.
Does any exit that was right on the frozen code give a different result now? Compare frozen and current trade by trade for exit times that are NOT at the close: they must be identical. Is "16:00" in verify.py right on an early close (the engine sells at 13:00 there; what does the re-pricing do with "16:00" on such a day)? Are the statements in the changed comments true of the code? What else reads ENGINE_VERSION (grep the backend and the frontend), and does the bump delete, hide or mislabel anything a user has stored (saved research, forward tests, cached results)? Reason from the code and from tests with temporary stores; do not open the user's database.`,
  },
  {
    key: 'withheld_values',
    subject: 'a withheld result must show no unconfirmed value where it can be taken for an answer',
    prompt: `YOUR SUBJECT: a withheld result must show no unconfirmed value where it can be taken for an answer.
Files: backend/strata/plan/result.py (difference_in_words, failed_check_in_words, the headline of a withheld study), backend/strata/plan/backtest.py (the headline of a withheld backtest), backend/strata/ai/toolagent.py (_check, _answer_check, _withheld_happened, sayable, the answer's "unconfirmed" field, the limits of a withheld answer), frontend/src/pages/v8/Answer.tsx and PlanCard.tsx (read the code; no browser), and the tests backend/tests/test_v11_posteval_withheld.py, test_v11_toolagent.py, backend/tests/e2e_v11_states.py, frontend/e2e/zz_v11_states.spec.ts.

Background: a study is calculated twice by independently written code (plan/study.py and plan/recheck.py); a backtest's trades are audited by independently written checks (plan/audit.py). When they disagree the result's status is "withheld" and no figure may be given as an answer.
What is claimed: the headline of a withheld result names each failed check with how many of how many failed, or says in plain words where the two calculations differ, and holds no value of either side; what the model's own words may state about a withheld result (toolagent.sayable) excludes its values; notes shown under a withheld answer carry no digit of it; the values stay in the stored record under check.checks / check.differences, and the page shows them only inside the technical details, under a line that says they are unconfirmed and not an answer.

Try to break this. Build withheld records of every kind you can by monkeypatching in programs of your own (see how tests/test_v11_posteval_withheld.py does it): a study whose two calculations differ in each place result.py knows (the counts, a rate, a group, a condition, an average, a distribution...) and in a place it does not know; a backtest failing each audit check (exits, late_exits, missed_exits, entries, "the audit's figures equal the record's"), the case where the entry moments disagree, and the late_exits-only headline, which the diff left unchanged: is IT free of values? Then search every text a user or an AI client would read: the record's headline, its answer and notes/limits, what \`python -m strata.plan ... show\` prints, the tool result an MCP client receives (strata/mcp_server.py and strata/plan/toolkit.py), the answer the in-app tool agent composes (toolagent), and the React components. Is any number of either calculation (a count, a rate, a dollar figure, the date or price of a trade) presented outside the labelled technical block? Is every count in the new headline true (for instance "N of M checked failed" when a check has no "checked" value, or checked is 0; and the check named "the audit's figures equal the record's")? Are the plain-word places right for every path difference_in_words can receive? Does anything crash on a malformed or older stored record (missing keys, a record written by the frozen code)? Check the opposite error too: does a CONFIRMED result lose anything it should show, and is the label of what was checked right for each kind of result?`,
  },
  {
    key: 'plan_compiler',
    subject: 'the plan compiler\'s exit "at the close" and its read-back',
    prompt: `YOUR SUBJECT: the plan compiler's exit "at the close" and its read-back.
Files: backend/strata/plan/backtest.py (the functions _exits and read_back, and what they call), docs/PLAN_BACKTEST.md, and the tests backend/tests/test_v11_posteval_plan.py, backend/tests/test_v11_v10_audit_plans.py (with tests/data/v10_audit_plans.jsonl), backend/tests/test_v11_regression.py.

Background: a research plan (a typed JSON document; see \`-m strata.plan schema\` and \`guide\`) is compiled into an engine configuration. read_back turns the compiled configuration back into conditions and compares them with the plan, so that no condition of the plan is silently dropped by compilation. After the run, plan/audit.py checks the trades independently. Before the change, an exit "at the close, N sessions later" was compiled as the clock time 16:00, so on a session that closes at 13:00 it slipped to the next session (the audit caught it and the result was withheld). Now it is compiled as "minutes_to_close <= 0" (in general, minutes_to_close <= -x.time.minutes for an exit anchored on the close N sessions later) and read back the same way; an exit at the close of the SAME session (minutes == 0, not sessions_later) is still read back as ("time", ">=", 960). Separately, the engine itself was changed (engine/rules.py) so that a clock exit at or after the session's close is carried out at the close.

Try to break this. Cover:
- exits anchored on the close with 0 minutes, with minutes before the close, and after it if the schema allows that;
- exits anchored on the open or on a clock time, on the same session and N sessions later;
- "N sessions later" landing ON an early-close session and on the session AFTER one (early closes: 2024-07-03, 2024-11-29, 2024-12-24, 2025-07-03, 2025-11-28, 2025-12-24, 2026-11-27);
- the same-session exit at the close on an early-close session: is the position sold at 13:00, at what price, and is the result confirmed? Compare frozen and current;
- a position whose option expires before the exit session.
For each: does the compiled configuration do what the plan says (run it on the stored history and look at the exit times and prices of the trades), does read_back accept exactly the right compilation and reject a wrong one (change the compiled configuration by hand in a program of your own and see), and is the result confirmed by the audit when it is right and withheld when it is not? Compare frozen and current on plans that do NOT involve the close: they must give identical records (headline, trades, figures). Use ${R}/inputs/close_exit_21_sessions_later.json as a starting point. The developer measured for it: frozen withheld (the check "exits" failed on 1 of 274 trades), current confirmed, 274 trades, net -66,113.89. Also check that what docs/PLAN_BACKTEST.md now says about exits at the close, about a withheld result and about sessions the provider holds only in part (its section 12) is true of the code.`,
  },
  {
    key: 'older_wording',
    subject: 'the wording of a study\'s answer on the older path, and the label of what was checked',
    prompt: `YOUR SUBJECT: the wording of a study's answer on the older path, and the label of what was checked.
Files: backend/strata/ai/answer.py, backend/strata/research/stats.py, backend/strata/ai/agent.py (2 lines), backend/strata/ai/toolagent.py (_check and _answer_check only: the label and the sentence that say how a result was checked), and the tests backend/tests/test_v11_audit_leftovers.py, test_v11_toolagent.py.

Background: the older path's answer carries a reliability line. Before the change it was written for backtests only: for a study it printed the confidence interval of a share (for example 51.1% to 59.0%) as dollars per trade ("between +$0.51 and +$0.59 per trade"), and it named the test that resamples whole weeks beside a p-value that had come from the other test.
What is claimed now: a study's line says "The outcome happened on K of N qualifying sessions, P% (likely between L% and H% of such sessions), against a baseline rate of B% of M sessions."; a p-value names the test it came from and gives the other test's beside it; a study that has nothing to test against says so and gives no verdict; the wording for a backtest is unchanged. On the V11 path: the label of a confirmed study is "The two calculations agree", that of a backtest "All checks passed" or "The entry moments agree", and an answer that rests on several results gives each result its own.

Check every sentence the changed code can produce against the numbers it is given. Is each one true of its inputs on every branch: zero qualifying sessions, K = 0, K = N, no baseline, a baseline of zero sessions, one test only, both tests, neither, a missing interval, negative values, rounding at the edges (99.96%, 0.04%)? Is the interval described correctly for what stats.py actually computes (which interval, at what level; is "likely between" a fair plain rendering of it)? Does each p-value carry the name of the test that produced it: follow the values from where stats.py computes them to where answer.py prints them. Is the wording for a backtest byte-identical to the frozen code for the same inputs (run both on the same inputs and compare the strings)? Is the study branch reached for every study and never for a backtest? Call the functions directly with constructed inputs from programs in your folder, on the current and on the frozen code.`,
  },
  {
    key: 'limits_and_machine',
    subject: 'the limits and the machine-facing parts changed after the evaluation',
    prompt: `YOUR SUBJECT: the limits and the machine-facing parts that were changed after the evaluation.
Files: backend/strata/plan/toolkit.py (Limits.results_mb, ResultStore.size, _room_for_a_result), backend/strata/mcp_server.py (--results-mb), scripts/docker-entrypoint.sh, frontend/src/pages/Settings.tsx (SpendUsed; read the code, no browser) with the API route it calls, docs/MCP.md, and the tests backend/tests/test_v11_toolkit.py, test_v11_mcp.py, test_v11_spend.py.

Background: Strata exposes its research tools to AI clients through a local MCP server (python -m strata.mcp_server). The requirements it must keep: the tools are read-only with respect to brokerage accounts; filesystem access is restricted to the results folder; execution time, memory, query scope and concurrent jobs are bounded; no provider credential ever reaches an AI client; there is no live trading. After the evaluation: a bound on the size of the results folder was added (run_study and run_backtest are refused before anything is calculated once the folder holds --results-mb megabytes, default 2,048; nothing is deleted; stored results stay readable); the container's start-up script was changed so that for the tool commands nothing is printed to standard output before the program starts (one line on standard output before the first MCP message breaks a connection); and Settings shows the hosted-model spending used against the user's limit.

Try to break these.
- The bound: can a run still be made when the folder is over the bound (two concurrent jobs, a result much larger than the room that is left, symbolic links inside the folder, a results folder that does not exist yet, --results-mb 0, negative or not a number; megabytes against mebibytes in the code and in the message)? What does size() cost with thousands of stored results, and is it paid on every call? Is the text of the refusal true? Did the change weaken any other limit, or let a tool read or write outside the results folder?
- Run the MCP self-test (\`-m strata.mcp_server --self-test --data-dir ${S}/v11/posteval/data --results-dir <a new folder inside your own folder>\`), never without those two options. Then exercise the bound through a real MCP client connection if you can (the mcp package is installed; tests/test_v11_mcp.py shows how a client is connected) with a tiny --results-mb.
- The start-up script: Docker is not available. Read it as shell (sh -n and bash -n), then exercise it inside your own folder with stub commands first on PATH, to show which commands print nothing to standard output before exec, and that every other command still does its preparation. Look for quoting errors, \`set -e\` traps, and what exec does to signals. Do not build or run a container.
- The spending display: is the amount shown the server's own record; what happens with no limit set, a limit of 0, an amount over the limit, an API error?
- Check that every statement docs/MCP.md makes about these three things is true, including the commands it gives (run those that can be run here, with the data and results folders redirected as above), and that it says plainly that the container was not tried.`,
  },
]

const FINDINGS = {
  type: 'object',
  properties: {
    findings: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          id: { type: 'string', description: 'short id, unique within your report, e.g. F1' },
          title: { type: 'string' },
          severity: { type: 'string', enum: ['wrong_result', 'unconfirmed_value_shown', 'false_statement', 'crash', 'test_gap', 'minor'] },
          introduced: { type: 'string', enum: ['by_the_changes', 'older', 'not_applicable'] },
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
  required: ['findings', 'examined', 'not_reproduced', 'forbidden_files_opened', 'files_written_outside_own_folder'],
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
          introduced: { type: 'string', enum: ['by_the_changes', 'older', 'not_applicable'] },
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
YOUR TASK IS DIFFERENT FROM A REVIEWER'S: another reviewer examined ${l.subject} and reported the findings below. Decide for each whether it is real, by reproducing it yourself with a program of your own in your folder. You may read that reviewer's folder ${R}/${l.key}/ (and only that one besides your own), but do not trust its output and do not run its programs without reading them critically. A finding is real only if you observed the wrong behaviour yourself on the current code, or, for a statement in a document, a message or a comment, checked the statement against the code yourself. If you cannot reproduce it, say so: real = false, with what you tried. Judge the severity anew ("not_a_defect" when the behaviour is intended and correct), and say whether the behaviour was introduced by the changes after the evaluation or was already in the frozen code: run the frozen code to tell. Give the smallest correction in one or two sentences; you do not make it. Return one verdict for every finding id.

THE FINDINGS
${JSON.stringify(review.findings, null, 1)}
`
    return agent(text, { label: 'verify:' + l.key, phase: 'Verify', schema: VERDICTS, model: 'opus' })
      .then((v) => ({ lens: l.key, review, verdicts: v ? v.verdicts : null, verifier_flags: v ? { forbidden: v.forbidden_files_opened, outside: v.files_written_outside_own_folder } : null }))
  }
)

return results
