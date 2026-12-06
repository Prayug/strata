export const meta = {
  name: 'strata-v11-post-evaluation-fixes',
  description: 'Small fixes made after the sealed evaluation (wording of the check line, a size limit for the results folder, spending shown in Settings, browser tests of states not covered): implement one at a time, review each adversarially, repair what the review confirms',
  phases: [
    { title: 'Implement', detail: 'one change at a time (they share the build and the test server)' },
    { title: 'Review', detail: 'a skeptic reads the diff against the pre-change snapshot and tries to break it' },
    { title: 'Repair', detail: 'a fresh agent fixes what the review confirmed' },
  ],
}
// args: { repo, python, snapshot: "<folder holding a copy of the tree before these changes>", only: [key...] (optional), model }
const A = args
const R = A.repo
const COMMON = `The repository is ${R} (a Python backend under backend/, interpreter ${A.python}; a React + TypeScript frontend under frontend/, pnpm). A copy of the tree as it was before this round of changes is in ${A.snapshot} (same relative paths), so  diff -ru ${A.snapshot}/<path> ${R}/<path>  shows exactly what this round changed.

Hard rules (every one matters):
- Never open, list, search or print ${R}/docs/v11_evidence or anything below it: it holds a sealed evaluation that is being scored.
- Do not open backend/strata/plan/study.py or backend/strata/plan/recheck.py: they are the two independent calculators and are not part of this work.
- Never write to, move or delete anything under ${R}/data (the user's real data and database). Tests use their own throw-away folders (backend/tests/conftest.py arranges that); keep it so.
- No git commit, no git stash, no branch, no push, no git checkout of files. No new dependency, no download (in particular do not let Playwright download a browser: always set PW_CHANNEL=chrome).
- Do not start a long-lived dev server. The browser tests start their own throw-away server.
- Touch only the files your task names (and new test files it names). If you believe another file must change, say so in your report instead of changing it.
- No mocked success: a test must exercise the real code. If something cannot be tested here, say so plainly.
- Plain, exact wording in everything a user reads: say what was checked and how, never more than that.

How to run things:
- backend tests:   cd ${R}/backend && STRATA_INSTANCE_GUARD=0 ${A.python} -m pytest -p no:warnings -q -o addopts="" <files or -k expr>
- type-check and build the frontend:   cd ${R}/frontend && pnpm build
- browser tests (after pnpm build):    cd ${R}/frontend && PW_CHANNEL=chrome E2E_PORT=<your port> pnpm exec playwright test <spec file name> --reporter=list
  (one file: e2e/zz_v11.spec.ts drives the V11 research agent with a scripted test provider; read its header to see how.)`

const IMPL_SCHEMA = { type: 'object', properties: {
  key: { type: 'string' }, done: { type: 'boolean' },
  files_changed: { type: 'array', items: { type: 'string' } },
  what_changed: { type: 'string' },
  tests_run: { type: 'array', items: { type: 'object', properties: { command: { type: 'string' }, result: { type: 'string' } }, required: ['command', 'result'] } },
  decisions: { type: 'array', items: { type: 'string' } },
  not_done_or_unverified: { type: 'array', items: { type: 'string' } },
}, required: ['key', 'done', 'files_changed', 'what_changed', 'tests_run', 'not_done_or_unverified'] }
const REVIEW_SCHEMA = { type: 'object', properties: {
  key: { type: 'string' },
  findings: { type: 'array', items: { type: 'object', properties: {
    severity: { type: 'string', enum: ['wrong', 'untrue_wording', 'untested', 'out_of_scope_change', 'nit'] },
    file: { type: 'string' }, line: { type: 'integer' }, what: { type: 'string' }, how_i_know: { type: 'string' }, suggested_fix: { type: 'string' } },
    required: ['severity', 'file', 'what', 'how_i_know'] } },
  tests_i_ran: { type: 'array', items: { type: 'object', properties: { command: { type: 'string' }, result: { type: 'string' } }, required: ['command', 'result'] } },
  verdict: { type: 'string', enum: ['sound', 'needs_repair'] },
}, required: ['key', 'findings', 'verdict'] }

const TASKS = [
  { key: 'results-limit', port: 8811, text: `TASK: a size limit for the folder of plan results.

Today: backend/strata/plan/toolkit.py, class ResultStore, keeps two files per result (<id>.json, about 2 MB with the raw lists, and <id>.head.json) in ONE folder (<data>/plan_results, or the server's --results-dir). Nothing bounds that folder, and nothing ever deletes from it. An AI client that runs plans in a loop can therefore fill the disk. That is the gap.

Wanted:
1. Before a tool calculates anything whose result would be stored (every Toolkit tool that ends in ResultStore.save: find them all), if the folder already holds at least the limit (the sum of the sizes of its *.json files; a missing folder holds nothing), refuse WITHOUT running the calculation: a ToolError of the kind this file already uses for limits (read how the other limits are reported and keep to that form), whose message gives the size held, the limit, and what to do: delete results that are no longer needed from that folder (Strata never deletes a result by itself) or start with a larger limit. Results already stored must stay readable through every tool at and above the limit. NOTHING is ever deleted by this change.
2. The limit lives with the other limits (the Limits object in toolkit.py; see how the MCP server and the application build theirs: backend/strata/mcp_server.py, backend/strata/api/plan_api.py, backend/strata/ai/toolagent.py). Default 2048 MB. The MCP server takes it as --results-mb (document it in the module docstring's usage lines and limits table, and in the argument parser); the application takes it the same way it takes its other plan limits (keep to the existing mechanism; do not invent a Settings control).
3. Wherever the tools tell a model the limits (describe_data returns a dictionary of limits near "plan_size"), name this one too, in the same style.
4. The top docstring of backend/strata/mcp_server.py says "one file per result": it is two small files per result (the result and a short entry for listings). Correct it, and say there that nothing deletes old results and that the folder has a size limit.
5. docs/MCP.md has a table of limits with a "Results" row: bring it in line (the limit, the flag, what happens at the limit).
6. Tests, real ones: in backend/tests/test_v11_toolkit.py (at the limit a run is refused before the runner is called, with the message's figures; under the limit it runs; the short listing files count toward the size; a missing folder counts as empty; stored results stay readable at the limit) and one in backend/tests/test_v11_mcp.py through the real server if that file's existing fixtures make it cheap (a tiny --results-mb and one stored result), otherwise say why not.

Files you may change: backend/strata/plan/toolkit.py, backend/strata/mcp_server.py, backend/strata/api/plan_api.py and backend/strata/ai/toolagent.py (only where the limit is passed), docs/MCP.md, backend/tests/test_v11_toolkit.py, backend/tests/test_v11_mcp.py.
Run when done: the test files test_v11_toolkit.py, test_v11_toolkit_backtest.py, test_v11_mcp.py, test_v11_plan_api.py, test_v11_toolagent.py, test_v11_worker.py, test_v11_plan_cli.py; and  cd ${R}/backend && ${A.python} -m strata.mcp_server --self-test .` },

  { key: 'check-wording', port: 8812, text: `TASK: the line that says how a result was verified must be true for the kind of result.

Today: backend/strata/ai/toolagent.py, function _check(rec), writes the same sentences for every plan result: confirmed -> "Calculated twice by independently written code; the two calculations agree."; withheld -> "Withheld: two independent calculations of this plan do not agree, so no figure is given as the answer." That is true of a STUDY (backend/strata/plan/result.py: METHOD and the check record {"method","agree","differences",...}). It is NOT true of a BACKTEST (backend/strata/plan/backtest.py: METHOD, and the check record {"method","agree","checks":[{name, ok, checked, failed, detail, examples}]}): there only the entry moments are calculated twice; the compiled engine settings are read back and compared with the plan; the trades are checked by an independent audit against the plan and the stored prices. A backtest can be withheld because a check of the trades failed while the two calculations of the entry moments agreed. The frontend repeats the same fixed sentences: frontend/src/pages/v8/Answer.tsx (the alert shown when a.check.status === "differs": its title "The independent check disagrees with this answer" and the sentence "treat the numbers below as unconfirmed" although a withheld plan result sends no numbers at all) and frontend/src/pages/v8/PlanCard.tsx (function Verified: "The two calculations do not agree, so no figure is given as the answer." and "The two calculations agree").

Wanted:
1. _check(rec) writes, from the record itself, what was actually checked. Keep its present keys (status, level, method, text) and their meaning, and add a short "title" (a few words, shown as the label). A study: as today. A backtest confirmed: say the three things that were done (entry moments calculated twice and equal; the compiled settings read back as the plan; every trade passed the audit against the plan and the stored prices) and nothing more. A backtest withheld: say that it is withheld, how many of its checks failed and NAME the failed check or checks (the record's own names, the first one or two, "and N more" beyond that), so that no figure is given as the answer. Never say "two calculations do not agree" unless that is the check that failed. (_withheld_happened in the same file already writes its lines by kind and reads the failed checks from the record: keep _check consistent with it, and verify on a real withheld backtest record, made in a test, that the names of the failed checks it reads are really in the record that arrives.)
2. Find every other place on the way from a plan result to the user where such a sentence is produced for a result that can be a backtest (grep backend/strata/ai/toolagent.py, backend/strata/ai/toolchat.py, backend/strata/api/plan_api.py and frontend/src/pages/v8/ for "two calculations", "calculated twice", "independent calculation", "independent check", "independently"): make each one true for both kinds, preferably by showing the server's title and text instead of a fixed sentence. Leave the records written by backend/strata/plan/ as they are (their METHOD texts are accurate); do not change strata/plan/result.py or backtest.py.
3. Answer.tsx: the alert's title and body must fit a withheld plan result (no figure is shown) as well as the older kinds of answer that do show numbers with a disagreeing check (a.kind other than "plan": keep their behaviour and wording). Do not say "the numbers below" when no number is shown.
4. Answer.tsx shows a.numbers.slice(0, 5) while the agent sends up to MAX_NUMBERS = 6 (toolagent.py): show every number that was sent for a plan answer (do not change what older kinds of answer show unless they also send six).
5. Tests: unit tests of _check in backend/tests/test_v11_toolagent.py for a study record and a backtest record (confirmed; withheld because the entry moments disagree; withheld because a trade check failed with the moments agreeing), asserting the sentences are the true ones; update any existing test or browser test that asserts the old sentences (grep backend/tests and frontend/e2e). If frontend/e2e/zz_v11.spec.ts asserts on the verified line, keep that assertion meaningful.

Files you may change: backend/strata/ai/toolagent.py, backend/strata/ai/toolchat.py, backend/strata/api/plan_api.py, frontend/src/pages/v8/Answer.tsx, frontend/src/pages/v8/PlanCard.tsx (and another file under frontend/src/pages/v8/ only if the same fixed sentence is in it), backend/tests/test_v11_toolagent.py, backend/tests/test_v11_plan_api.py, frontend/e2e/zz_v11.spec.ts.
Run when done: backend tests test_v11_toolagent.py test_v11_plan_api.py test_v11_toolkit_backtest.py; pnpm build; the browser tests e2e/zz_v11.spec.ts and e2e/v8.spec.ts with E2E_PORT=8812.` },

  { key: 'spending-shown', port: 8813, text: `TASK: Settings shows what has been spent against the hosted-model spending limit; and the limit's refusal is tested when it is used up.

Today: backend/strata/ai/llm.py has spend_limit(), spent_usd() (estimated US dollars over the last 30 days from the recorded token counts and a price table; unknown hosted models are costed on the high side and listed as unpriced_models) and spend_guard() (refuses a hosted call when no limit is set, or when the limit is used up). Some status function there already returns out["spend"] = spent_usd() (about line 563): find which endpoint serves it. frontend/src/pages/Settings.tsx has the field "Hosted-model spending limit (US$ per 30 days)" (data-testid="spend-limit") and a panel "Model usage (last 30 days)", but nowhere says how much of the limit is used. The only test of the guard is for "no limit set" (backend/tests/test_v11_toolagent.py::test_a_hosted_model_with_no_spending_limit_gives_the_error_message).

Wanted:
1. Under the limit field, one plain line from the server's own figures: about $X of $Y used in the last 30 days (estimated from the token counts the providers reported); when no limit is set: that hosted models are not called; when unpriced models are in the figure: say that N model(s) without a known price are costed on the high side. data-testid="spend-used". No new endpoint if an existing one already carries the figures; if none does, add the figure to the existing usage endpoint the page already calls (backend/strata/api/: find "/api/settings/llm/usage") rather than adding a route.
2. A new backend test file backend/tests/test_v11_spend.py: (a) with a limit set and recorded hosted usage at or above it, the guard refuses with the "used up" message and the provider is NOT called: assert it at the guard and through the research agent the way the existing no-limit test does (read that test and its fixtures; the usage rows go into the test's own throw-away database through the application's own function for recording usage, never into the real one); (b) usage under the limit lets the call through; (c) a local provider is never refused, limit or not; (d) a hosted model missing from the price table is costed at the unknown price and named in unpriced_models; (e) usage older than 30 days does not count. Note backend/tests/conftest.py sets a default limit of 1000 for the older tests: set the value your test needs explicitly.
3. A browser test in a NEW file frontend/e2e/zz_v11_settings.spec.ts: the line is shown, and it follows the limit after saving (set the limit back to what it was at the end; do not select a hosted provider).

Files you may change: frontend/src/pages/Settings.tsx, the one backend file that serves the usage figures if it needs the extra field, the new files backend/tests/test_v11_spend.py and frontend/e2e/zz_v11_settings.spec.ts. Do not change backend/strata/ai/llm.py's guard or prices.
Run when done: the new backend test file, test_v11_toolagent.py, test_v6_security.py; pnpm build; the new browser test and e2e/v6.spec.ts with E2E_PORT=8813.` },

  { key: 'browser-states', port: 8814, text: `TASK: browser tests for four states of the V11 research agent's interface that no browser test covers yet. Tests only: change no application code. If a test reveals a defect, do not fix it: keep the failing test, mark it test.fail() with a comment that names the defect exactly, and report it.

Read frontend/e2e/zz_v11.spec.ts first (how the scripted test provider is given its script, how the agent is switched on and off, the data-testids) and frontend/src/pages/v8/ (Answer.tsx, PlanCard.tsx, and the notebook page that renders an agent turn) and backend/strata/ai/toolagent.py for what the agent sends in each state.

The states, each in a NEW file frontend/e2e/zz_v11_states.spec.ts:
1. A WITHHELD result: the interface must say it is withheld and why, show no figure as the answer, and still show the plan. Produce it honestly: the scripted provider's finish step may name the id of a stored result, so write a result record with status "withheld" (and its short listing file) into <E2E_DATA_DIR>/plan_results/ in the test's own set-up, in exactly the form backend/strata/plan/toolkit.py ResultStore.save writes (make the record by running a real plan through the toolkit in a small Python helper invoked from the test, then setting what a failed check sets: read backend/strata/plan/result.py and backtest.py to see exactly which fields a withheld record carries; do not invent fields). One withheld study and one withheld backtest if the fixture store has what a backtest needs (backend/tests/e2e_seed.py); if it does not, a study alone, and say so.
2. An ERROR turn: the scripted provider fails (see how the scripted provider can be made to fail, or a script with no matching turn), and the notebook shows the error text plainly, with no answer card and no figure.
3. DISCARD: a proposed plan that is waiting for a go-ahead is discarded with its Discard control; it is not run (no result appears), and the notebook says so.
4. REVIEW MODE: with the setting "ai.exec_mode": "review", a question the agent would answer directly first waits with its plan shown; Run then runs it. Set the setting back afterwards.
Each test asserts on what a user reads (text and data-testids), not on internals. Restore every setting you change in afterAll, as zz_v11.spec.ts does.

Files you may change: the new file frontend/e2e/zz_v11_states.spec.ts and, if you need one, a small helper backend/tests/e2e_v11_states.py.
Run when done: pnpm build (if frontend/dist is older than the sources), then the new spec and e2e/zz_v11.spec.ts with E2E_PORT=8814.` },
]

const todo = TASKS.filter(t => !A.only || A.only.includes(t.key))
const out = []
for (const t of todo) {
  phase('Implement')
  const impl = await agent(`You are making one small, careful change to a market-research application called Strata, after its evaluation has been run. It will be listed in the report as "changed after the evaluation, not evaluated", so it must be small, exact and tested.

${COMMON}

${t.text}

Work in this order: read the code involved; make the change; run the tests named; read your own diff against the snapshot once more and remove anything that is not needed. Report truthfully: tests_run holds the commands you actually ran and what they printed at the end (counts); not_done_or_unverified holds everything you did not do or could not check.
Your structured output: key ("${t.key}"), done, files_changed, what_changed, tests_run, decisions, not_done_or_unverified.`,
    { label: `implement:${t.key}`, phase: 'Implement', schema: IMPL_SCHEMA, model: A.model })
  log(`${t.key}: implemented=${impl && impl.done}; files ${impl ? impl.files_changed.length : 0}`)
  if (!impl) { out.push({ key: t.key, impl: null }); continue }

  phase('Review')
  const review = await agent(`You are reviewing one small change made to a market-research application called Strata after its evaluation was run. Your job is to find what is wrong with it: a behaviour that is incorrect, a sentence shown to a user that claims more than the code does, a test that would pass even if the code were broken, a change outside the task. Assume there is a defect until you have looked for it properly. You change NO file under ${R}: you only read, diff and run tests (you may write scratch files under ${A.snapshot}/../review_scratch).

${COMMON}

The task that was given:

${t.text}

What the implementer reported:

${JSON.stringify(impl, null, 1)}

Do this: diff every changed file against the snapshot and read every changed line in its context; run the tests named in the task yourself; for each new test, ask what defect it would catch and check by reasoning (or by a scratch copy of the code, never by editing the repository) that it would fail if the behaviour were wrong; read every new or changed sentence a user can see and check it against what the code actually does. Report only findings you have verified, each with how you know. Severity: wrong | untrue_wording | untested | out_of_scope_change | nit. Verdict: sound, or needs_repair when there is at least one finding that is not a nit.
Your structured output: key ("${t.key}"), findings, tests_i_ran, verdict.`,
    { label: `review:${t.key}`, phase: 'Review', schema: REVIEW_SCHEMA, model: A.model })
  let repair = null
  const real = review ? review.findings.filter(f => f.severity !== 'nit') : []
  if (review && real.length) {
    phase('Repair')
    repair = await agent(`A small change was made to a market-research application called Strata after its evaluation was run, and a reviewer found problems with it. Repair exactly those problems (verify each one first: if a finding is mistaken, say so and leave the code), then run the tests again.

${COMMON}

The task that was given:

${t.text}

The implementer's report:

${JSON.stringify(impl, null, 1)}

The reviewer's findings:

${JSON.stringify(review.findings, null, 1)}

Your structured output: key ("${t.key}"), done, files_changed (the files YOU changed), what_changed (finding by finding: repaired how, or why it is mistaken), tests_run, decisions, not_done_or_unverified.`,
      { label: `repair:${t.key}`, phase: 'Repair', schema: IMPL_SCHEMA, model: A.model })
  }
  log(`${t.key}: review ${review ? review.verdict : 'missing'} (${real.length} findings to repair)${repair ? '; repaired=' + repair.done : ''}`)
  out.push({ key: t.key, impl, review, repair })
}
return out
