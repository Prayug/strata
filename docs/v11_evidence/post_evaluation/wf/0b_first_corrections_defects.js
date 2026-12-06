export const meta = {
  name: 'strata-v11-defects-found-by-the-evaluation',
  description: 'Correct five defects found by the sealed evaluation and the checks after it (a clock exit equal to the session close; the independent re-pricing at the same boundary; a close-anchored exit on early-close sessions in the plan compiler; a study interval worded as dollars; a withheld result whose headline misleads and quotes unconfirmed values): one isolated implementer per side, an adversarial review, a repair. Two chains of tasks on disjoint files run side by side',
  phases: [
    { title: 'Implement', detail: 'one defect at a time; the two sides of an independent check are never read by the same implementer' },
    { title: 'Review', detail: 'a skeptic diffs against the snapshot, reruns the tests and the real-data reproduction' },
    { title: 'Repair', detail: 'a fresh agent, under the same isolation as the implementer, fixes what the review confirmed' },
  ],
}
// args: { repo, python, snapshot, inputs, only: [key...] (optional), model }
const A = args
const R = A.repo
const IN = A.inputs
const COMMON = `The repository is ${R} (a Python backend under backend/, interpreter ${A.python}). A copy of the tree as it was before this round of changes is in ${A.snapshot} (same relative paths), so  diff -ru ${A.snapshot}/<path> ${R}/<path>  shows exactly what this round changed.

Background you need: Strata is a historical market-research application. An evaluation of it has just been run and scored on FROZEN code. This round corrects defects that the evaluation exposed. Every change will be listed in the report as "changed after the evaluation, not evaluated", so each must be the smallest change that is correct, with a test that would fail without it.

Strata checks its results by independence: a result is given as an answer only when separately written code agrees with it (a backtest by the engine against an independent re-pricing or an independent audit of the trades; a study by two calculators). That only means something if the two sides are never written by looking at each other. So each task below names files you MUST NOT OPEN. This is the most important rule of the round: do not read them, grep them, import-and-inspect them, or read tests or comments that quote them at length. You may RUN the application's own commands that call them.

Hard rules (every one matters):
- Never open, list, search or print ${R}/docs/v11_evidence or anything below it.
- Never open backend/strata/plan/study.py or backend/strata/plan/recheck.py (the two independent study calculators).
- Never write to, move or delete anything under ${R}/data (the user's real data and database). When you run the real stored history, set STRATA_DATA_DIR=${IN}/data (a throw-away folder whose "market" entry points at the stored history: read it, never write through it) and write your own scratch files only under your task's work folder named below. Tests use their own throw-away folders (backend/tests/conftest.py arranges that); keep it so.
- No git commit, no git stash, no branch, no push, no git checkout of files. No new dependency, no download.
- Do not start a long-lived server.
- Touch only the files your task names (and the new test file it names). If you believe another file must change, say so in your report instead of changing it.
- No mocked success: a test must exercise the real code path. Never change an existing test's expected figures to make it pass without understanding why they changed; if an existing expectation changes because of the correction, say exactly which, the old and new value, and why the new one is right.
- Never tune code toward a figure quoted in this brief. The figures quoted are an independent estimate for you to compare with afterwards; if yours differs, report both and explain, do not adjust.
- Plain, exact wording in everything a user reads.
- Another agent is correcting a different defect in OTHER files of this repository at the same time (one chain of tasks changes backend/strata/engine/, then backend/strata/plan/backtest.py, then backend/strata/plan/result.py, backend/strata/ai/toolagent.py and two frontend files; the other chain changes backend/strata/research/reference_options.py, then backend/strata/ai/answer.py and backend/strata/research/stats.py). If a test fails in a way that lies in a file you did not change, wait a minute and run it once more before you conclude anything, and never touch a file outside your own list. Say in your report if this happened.
- Browser tests, where a task names them: cd ${R}/frontend && pnpm build && PW_CHANNEL=chrome E2E_PORT=8816 pnpm exec playwright test <spec files> --reporter=list   (PW_CHANNEL=chrome is required: never download a browser).

How to run things:
- backend tests:   cd ${R}/backend && STRATA_INSTANCE_GUARD=0 ${A.python} -m pytest -p no:warnings -q -o addopts="" <files or -k expr>
- a plan on the real stored history (new toolkit):   cd ${R}/backend && STRATA_NO_DOTENV=1 STRATA_INSTANCE_GUARD=0 STRATA_OFFLINE=1 STRATA_DATA_DIR=${IN}/data ${A.python} -B -m strata.plan --results-dir <your work folder>/results run <plan.json>      (also: check <plan.json>, show <result id>, guide, schema)
- python against the real stored history:   cd ${R}/backend && STRATA_NO_DOTENV=1 STRATA_INSTANCE_GUARD=0 STRATA_OFFLINE=1 STRATA_DATA_DIR=${IN}/data ${A.python} -B <your script>`

const IMPL_SCHEMA = { type: 'object', properties: {
  key: { type: 'string' }, done: { type: 'boolean' },
  files_changed: { type: 'array', items: { type: 'string' } },
  what_changed: { type: 'string' },
  rule_now_implemented: { type: 'string' },
  real_data_before_and_after: { type: 'string' },
  existing_expectations_changed: { type: 'array', items: { type: 'string' } },
  tests_run: { type: 'array', items: { type: 'object', properties: { command: { type: 'string' }, result: { type: 'string' } }, required: ['command', 'result'] } },
  decisions: { type: 'array', items: { type: 'string' } },
  forbidden_files_opened: { type: 'array', items: { type: 'string' } },
  not_done_or_unverified: { type: 'array', items: { type: 'string' } },
}, required: ['key', 'done', 'files_changed', 'what_changed', 'rule_now_implemented', 'real_data_before_and_after', 'tests_run', 'forbidden_files_opened', 'not_done_or_unverified'] }
const REVIEW_SCHEMA = { type: 'object', properties: {
  key: { type: 'string' },
  findings: { type: 'array', items: { type: 'object', properties: {
    severity: { type: 'string', enum: ['wrong', 'untrue_wording', 'untested', 'out_of_scope_change', 'nit'] },
    file: { type: 'string' }, line: { type: 'integer' }, what: { type: 'string' }, how_i_know: { type: 'string' }, suggested_fix: { type: 'string' } },
    required: ['severity', 'file', 'what', 'how_i_know'] } },
  tests_i_ran: { type: 'array', items: { type: 'object', properties: { command: { type: 'string' }, result: { type: 'string' } }, required: ['command', 'result'] } },
  real_data_check: { type: 'string' },
  verdict: { type: 'string', enum: ['sound', 'needs_repair'] },
}, required: ['key', 'findings', 'real_data_check', 'verdict'] }

const TASKS = [
  { key: 'engine-clock-exit-at-the-close', work: `${IN}/work_engine`,
    forbidden: 'backend/strata/research/reference_options.py, backend/strata/research/verify.py, backend/strata/plan/audit.py (the independent checks of the engine), and the two study calculators',
    text: `TASK (the backtest engine): a clock exit whose time EQUALS the session's close is not carried out.

What was observed on the frozen code. A stored configuration (${IN}/configs/clock_exit_1300.json: SPY, buy one same-day at-the-money call at 10:00 New York, time exit at 13:00, 2024-01-18 to 2026-11-27, pricing mode "trades") gives 711 trades and a net of -1,221.2555. On the 7 sessions that close early at 13:00 (2024-07-03, 2024-11-29, 2024-12-24, 2025-07-03, 2025-11-28, 2025-12-24, 2026-11-27) the trade's exit_reason is "exercised": the time exit does fire at minute 780, but nothing is sold, the call expires, is exercised into 100 shares, and the shares are sold at the next session's open (for example 2025-11-28: a call bought for $147.00 ends at -$381.23, a loss larger than the premium, which a bought call cannot have). With the exit at 14:00 instead, the same 7 sessions are sold at the 13:00 close, as an earlier correction (V9: "a clock exit after a 13:00 close never fired... the exit fires at the close") intended.

Where two investigators located it (verify it yourself before changing anything): backend/strata/engine/rules.py, RuleStrategy.check_exits: the flag pos.meta["exit_at_close"] is set only when the exit time is LATER than the session's close minute, not when it is equal; backend/strata/engine/engine.py, Backtester.close_position then finds no leg it may trade at the closing instant and returns as if it had closed the position.

Wanted: a clock exit whose time is equal to the session's close behaves exactly as one whose time is later than the close already does (a sale at the session's close; never an exercise into shares). Check the same boundary on a regular session (an exit at 16:00 on a session that closes at 16:00) and for the other exits in check_exits that compare a time with the close (the days-to-expiration exit, the maximum hold): where the same boundary is wrong, correct it the same way; where it is already right, leave it and say so. Change nothing else about pricing.

Reproduce first, then correct, then show the difference: a short script of your own under ${IN}/work_engine that loads the stored configuration (BacktestConfig.model_validate from strata.engine.models after removing the "_research" key and setting pricing.mode to "trades"; Backtester(config, None, None).run() from strata.engine.engine) and prints, for the 7 early-close sessions, exit_reason, exit time and P&L, plus the total over all trades. Report those before and after in real_data_before_and_after. (An independent estimate of the corrected total is about -384.30; compare, do not tune.) The 704 other trades must be unchanged to the cent: show that.

Tests: a NEW file backend/tests/test_v11_posteval_engine.py, with the suite's own synthetic-data fixtures (read how backend/tests build a small store of option bars with an early close; grep the tests for "early" and "13:00"), that fails on the uncorrected code: a time exit equal to an early close ends as a sale at the close with no share position, and the same for a 16:00 exit on a regular session if you found that boundary wrong.

Files you may change: backend/strata/engine/rules.py, backend/strata/engine/engine.py, the new test file.
Run when done: the new test file; every backend test file whose name contains "engine", "v9", "half", "calendar" or "regress" (list them with ls and run them); backend/tests/test_v11_toolkit_backtest.py; and report the counts.` },

  { key: 'reference-exit-at-the-close', work: `${IN}/work_reference`,
    forbidden: 'everything under backend/strata/engine/, backend/strata/plan/backtest.py and backend/strata/plan/audit.py (the engine and the other checks: the re-pricing must stay independent of them), and the two study calculators',
    text: `TASK (the independent re-pricing of option backtests): an exit at exactly the session's close is priced by another rule than an exit after the close.

What this file is: backend/strata/research/reference_options.py is Strata's INDEPENDENT re-pricing of a simple option backtest. backend/strata/research/verify.py compares its trades with the engine's, and a result is given as an answer only when they agree. You are correcting the re-pricing by ITS OWN stated rules; you must not look at how the engine does it.

What was observed on the frozen code (two investigators; verify it yourself in this file before changing anything): in the function that prices one trade (_one), an exit whose time is LATER than the session's close (for example 14:00 on a session that closes at 13:00) is priced at the close by the close rule (a contract that expires that session: its intrinsic value against the underlying's last minute of the session). An exit whose time is EXACTLY the session's close (13:00 on a 13:00 close) is instead priced at the last option print before the close, like an exit in the middle of a session. So the same sale "at the close" is priced in two ways depending on whether the clock time is equal to or after the close. On the stored history, for a same-day SPY call bought at 10:00 and sold at 13:00, the 7 early-close sessions (2024-07-03, 2024-11-29, 2024-12-24, 2025-07-03, 2025-11-28, 2025-12-24, 2026-11-27) are the trades concerned.

Wanted: an exit whose time is equal to the session's close is priced exactly as this file already prices an exit later than the close. Check the same boundary on a regular session (16:00 on a 16:00 close). Nothing else changes: an exit before the close keeps the last-print rule. If the file's docstring or comments state the rule, make them state this one.

Reproduce first, then correct, then show the difference: a short script of your own under ${IN}/work_reference that calls this module's own entry point for a whole backtest (read the module to find it and its arguments; the configuration ${IN}/configs/clock_exit_1300.json describes the trade: SPY, one same-day at-the-money call bought at 10:00 New York, sold at 13:00, one contract, 2024-01-18 to 2026-11-27) and prints the 7 early-close trades and the total, for exit times 13:00 and 14:00, before and after. After the correction the 7 trades at 13:00 must equal the 7 trades at 14:00 (the same sale at the same close), and every trade on a regular session must be unchanged to the cent: show both. (Before: the total at 13:00 was -518.30 over 711 trades and the 7 early-close trades summed to +1,214.90; an independent estimate of the 7 after the correction is +1,348.90. Compare, do not tune.)

Tests: a NEW file backend/tests/test_v11_posteval_reference.py using the suite's own synthetic-data fixtures (grep backend/tests for reference_options to see how existing tests feed it), failing on the uncorrected code: an exit equal to an early close is priced as an exit after it.

Files you may change: backend/strata/research/reference_options.py, the new test file.
Run when done: the new test file and every backend test file that imports reference_options or strata.research.verify (grep for them; run them all); report the counts.` },

  { key: 'plan-close-exit', work: `${IN}/work_plan`,
    forbidden: 'backend/strata/plan/audit.py (the independent audit of a backtest\'s trades: the compiler must follow the plan\'s documented meaning, not what the audit expects), backend/strata/research/reference_options.py, and the two study calculators',
    text: `TASK (the plan compiler, backend/strata/plan/backtest.py).

An exit "at the close, N sessions later" slips to the next session when the Nth session closes early.
What was observed on the frozen code: the plan ${IN}/plans/close_exit_21_sessions_later.json (SPY: every Monday at the close buy a put 5% out of the money about 60 days out; sell at the close 21 sessions later; end-of-day quotes) runs 274 trades and is WITHHELD: its audit check "exits" fails for 1 trade, entered 2024-06-03, whose 21st session is 2024-07-03, a session that closes at 13:00: "its time rule fired on 2024-07-05 09:30, after the plan's 2024-07-03 13:00". The quote at the 13:00 close exists in the stored data. Where two investigators located it (verify it yourself): _exit_clock turns the anchor "close" into the fixed clock minute 960 (16:00), and _exits compiles "N sessions later at the close" into an engine expression of the form  position.sessions_held > N or (position.sessions_held >= N and time >= 960) . On a session that ends at minute 780, "time >= 960" never holds, so the exit happens through "sessions_held > N" at the next session's first tick. The read-back of the compiled configuration in the same file (the part that compares the engine configuration with the plan, around the place where 960 appears again) assumes the same fixed minute.
docs/PLAN_BACKTEST.md says: "close" is the session's close, 13:00 on an early close. The entry side already honours that.
Wanted: every close-anchored exit clock (at the close, and any "minutes before the close" form if the plan language has one: read docs/PLAN_BACKTEST.md and the schema) is measured from the ACTUAL close of the session it falls on, in the compiled expression and in the read-back, on the day of entry and N sessions later alike. Use what the engine's expression language already offers for this (read backend/strata/engine/rules.py and the expression evaluator for a name such as the minutes to the close or the session's close minute; you may read everything under backend/strata/engine/). Do not change what a plan means on a regular session: results of plans whose exits never fall on an early close must be identical.
Show it on the real history: run the plan before (or take the observed figures above) and after. After the correction it should pass its checks ("confirmed") with 274 trades; an independent estimate of the net is about -66,113.89 against -66,115.83 before (one trade changes). Compare, do not tune; if it is still withheld, report exactly which check and why, and do not weaken any check.

(The wording of a withheld result's headline is another task's: do not change it.)

Tests: a NEW file backend/tests/test_v11_posteval_plan.py: (a) a compiled close-anchored exit N sessions later closes ON an early-close Nth session at that session's close (use the suite's synthetic fixtures for plan backtests: read backend/tests/test_v11_toolkit_backtest.py for how; the test must fail on the uncorrected code); (b) the read-back accepts the corrected configuration and still rejects a configuration whose exit clock differs from the plan's.

Files you may change: backend/strata/plan/backtest.py, the new test file, and docs/PLAN_BACKTEST.md or docs/PLAN_CALCULATION.md only where a sentence would otherwise be untrue.
Run when done: the new test file, backend/tests/test_v11_toolkit_backtest.py, test_v11_toolkit.py, test_v11_toolagent.py, test_v11_plan_api.py, test_v11_plan_cli.py, test_v11_mcp.py, and any other backend test file that mentions "Withheld:" (grep); report the counts.` },

  { key: 'withheld-shows-no-unconfirmed-value', work: `${IN}/work_withheld`,
    forbidden: 'backend/strata/plan/audit.py (the independent audit of a backtest\'s trades), backend/strata/research/reference_options.py, and the two study calculators',
    text: `TASK (what a user is shown of a WITHHELD result): two faults in the same place.

Background. A result whose independent checks do not agree is stored with status "withheld". The application then says, in the answer: "No figure is shown for this result." The stored record keeps everything for inspection: for a study, both calculations (first_calculation, second_calculation) and the list of differences; for a backtest, check.checks (a list; each check has name, ok, checked, failed, detail, examples) and unconfirmed_figures. An AI client that reads the record through the MCP server is told to report none of its figures. Run ${IN}/plans/open_across_partial_sessions.json on the real history to see a real withheld backtest record (it is withheld by 2 checks, late_exits with checked 57 and failed 1, and missed_exits with checked 108 and failed 1; that it is withheld is right and is not part of this task).

Fault A: the headline of a withheld backtest can read as if more had failed than did. For that record the headline reads: "Withheld: 2 checks of this backtest failed, so no figure is given. The first: late_exits (19 of 57 time exits filled after the plan's time (a leg had no recorded price at that minute) but within the session; a time exit later than the session's close fails, ...)." The "19 of 57" is the check's own descriptive text about exits that were late but still on the right session, which PASS; the failure was 1 of 57. In the evaluation an assistant reading this headline told its user the wrong thing. Where: the place in run() of backend/strata/plan/backtest.py that builds the withheld headline from the first failed check and quotes that check's "detail".

Fault B: the headline, and the lines the in-application agent writes under it, quote values that the withheld result computed. Two browser tests written today show it (frontend/e2e/zz_v11_states.spec.ts, tests "1c" and "1d", both marked test.fail with a comment that describes the defect; their helper is backend/tests/e2e_v11_states.py, which makes a withheld record through the application's own code by changing one input of a check):
 - backtest: when the check "the audit's figures equal the record's" fails, the headline and the agent's "Check failed: ..." line (backend/strata/ai/toolagent.py, _withheld_happened) quote the check's detail, on screen: "net_pnl: 30.200000000000024 against 31.2". So an answer that says "No figure is shown for this result" shows the withheld net result, unrounded, under an internal field name.
 - study: backend/strata/plan/result.py (_first_difference, used for the withheld headline near "Withheld: two independent calculations of this plan do not agree") appends "<first> against <second>" to the headline, on screen: "selected: the two calculations pick different sessions: 73 against 72". When the difference lies in a measure, the two values are the two candidate answers themselves (backend/strata/plan/agree.py records such differences; you may read agree.py).

Wanted, one rule for both kinds: what a user is shown of a withheld result in the answer (the record's "headline", and every sentence backend/strata/ai/toolagent.py writes about a withheld result: read its check texts near the strings "Withheld:", _withheld_happened, and whatever else builds the answer and the figures of a withheld result) says:
 - that the result is withheld and no figure is given;
 - for a backtest: how many checks failed, and for each failed check (all of them, or the first three and "and N more") its NAME and its own counts from the record, in words that cannot be read as anything else, for example "late_exits: 1 of 57 checked failed";
 - for a study: WHAT the two calculations differ in, in plain words (the field or measure the difference already names: the sessions selected, a condition's counts, a measure), and how many differences there are;
 - where the detail is: the result's technical details in the application, the record's check (backtest) or differences (study) for an AI client.
It contains NO value that either side computed for the result: no "X against Y", no text of a check's "detail", no text of a check's "examples", no figure from unconfirmed_figures, no session or trade count of one side. Internal field names such as net_pnl never appear in it. The counts "failed" and "checked" of a check are counts about the check and are wanted.
The values stay where they are in the stored record: do not remove, rename or reword any other field of the record (the technical view, the command line and AI clients read them).
Two headlines in backend/strata/plan/backtest.py to read and judge by the same rule: (1) the special one used when every failure is a missing stored price ("... could not be closed on the session the plan closes them on, because an option of the position has no stored price at all on that session"): its count of trades that could not be closed is a fact about the stored prices, not a figure of the result; keep it as it is. (2) the one used when the two calculations of the entry moments disagree ("... so nothing was run. They differ in ..."): if it quotes either side's values, apply the rule.
Keep the opening word "Withheld: " and the forms "N check(s) of this backtest failed, so no figure is given" and "two independent calculations of this plan do not agree, so no figure is given", because other code and tests read them: grep backend/strata, backend/tests, frontend/src and frontend/e2e for the words used and keep every reader working. backend/strata/ai/heldout_v11.py and backend/strata/ai/reference_report.py read check.status and check.text: do not change those two files; say in your report if the text they read changes.

Frontend: frontend/src/pages/v8/Answer.tsx and frontend/src/pages/v8/PlanCard.tsx render the answer of a withheld result (an alert that says "No figure is shown for this result."). Read how. If the answer prints a check's detail or examples, or either calculation's values, outside the technical details block, stop it. The technical details block may keep showing the checks in full, since that is where they belong; make sure a line there says plainly that these are the unconfirmed values of a withheld result and not an answer.

Tests:
 - a NEW file backend/tests/test_v11_posteval_withheld.py, each test failing on the uncorrected code: (a) a withheld backtest record with a late_exits check of checked 57 and failed 1 whose detail begins "19 of 57 time exits ..." gets a headline that names "1 of 57" as failed and holds neither "19 of 57" nor any other text of a check's detail or examples; (b) a backtest withheld because the audit's figures differ: neither the headline nor anything toolagent writes for the answer holds the unconfirmed net result (search for it in full, to 2 decimals and to 1 decimal) or the word net_pnl, while the stored record still holds unconfirmed_figures and the check's detail unchanged; (c) a withheld study: the headline says what differs and holds neither calculation's value, while the record still holds both calculations and the differences with their values. Read backend/tests/test_v11_toolkit.py (the test about two calculations that disagree), backend/tests/test_v11_toolkit_backtest.py and backend/tests/e2e_v11_states.py for how a withheld record is produced by the application's own code on the suite's synthetic data; no mocked record written by hand where the real code can make it.
 - the browser tests 1c and 1d in frontend/e2e/zz_v11_states.spec.ts must pass as ordinary tests after your change: remove their test.fail markers and their defect comments, and do not weaken their assertions. If the technical details block lies inside the element they search, you may narrow those assertions to leave out exactly that block, and must then add an assertion that the block carries the line saying its values are unconfirmed.
 - existing tests that assert the old headline text: change the expected text only as far as the new wording requires, and list each with old and new text in existing_expectations_changed.

Files you may change: backend/strata/plan/result.py, backend/strata/plan/backtest.py (the withheld headlines only), backend/strata/ai/toolagent.py, frontend/src/pages/v8/Answer.tsx, frontend/src/pages/v8/PlanCard.tsx, frontend/e2e/zz_v11_states.spec.ts, backend/tests/e2e_v11_states.py, the new test file, existing backend test files only for the expected headline text, and docs/MCP.md, docs/PLAN_BACKTEST.md or docs/PLAN_CALCULATION.md only where a sentence would otherwise be untrue.
Run when done: the new test file; backend/tests/test_v11_toolkit.py, test_v11_toolkit_backtest.py, test_v11_backtest.py, test_v11_toolagent.py, test_v11_plan_api.py, test_v11_plan_cli.py, test_v11_mcp.py, test_v11_agree.py, test_v11_heldout_tool.py and any other backend test file that mentions "Withheld" (grep); then the frontend build and the browser tests zz_v11_states.spec.ts, zz_v11.spec.ts and v8.spec.ts. Report the counts. In real_data_before_and_after give the headline of ${IN}/plans/open_across_partial_sessions.json before and after.` },

  { key: 'study-wording-older-answers', work: `${IN}/work_wording`,
    forbidden: 'the two study calculators (backend/strata/plan/study.py, backend/strata/plan/recheck.py)',
    text: `TASK (the older answer path's wording for a study): a share is printed as dollars, and a test is named that is not the one whose figure is shown. Wording only: no figure may change.

What was observed on the frozen code (two investigators; verify it yourself):
1. backend/strata/ai/answer.py, function reliability(): when the level is "none" and the 95% interval excludes zero, it writes a headline of the form "Taken alone the average result is above zero (likely between +$0.51 and +$0.59 per trade ...". That branch was written for a BACKTEST, whose interval is of the mean profit per trade in dollars. For a STUDY (the robustness record's kind is "study"; see backend/strata/research/stats.py study_robustness), the interval is the Wilson interval of a SHARE of sessions, between 0 and 1: here 330 of 599 sessions, 0.5109 to 0.5903. So a share of 51.1% to 59.0% was shown as "+$0.51 and +$0.59 per trade" and called an average result above zero; and since a share's interval is above zero whenever there is one hit, the sentence appears on nearly every study at that level. The study's own verdict against its baseline (for example "not distinguishable from the baseline") is not used. Other fixed words in the same function are backtest words when the record is a study ("trades", "average result", a label such as "Enough trades").
2. backend/strata/research/stats.py, study_block() / study_robustness(): the p-value reported is the LARGER of two (sessions treated as independent; whole weeks resampled). The detail text always says "with whole weeks resampled", also when the figure shown is the independent one, and the note "(treating sessions as independent would give ...)" is then left out because the two shown numbers would be equal.

Wanted:
1. reliability() words a study as a study: the share and its interval in percent of sessions, the comparison with the baseline rate from the record, the study's own verdict; no dollar sign, no "per trade", no "average result" for a study. Read how the function's output is used (its keys, who renders them: grep backend/strata and frontend/src) and keep keys and levels as they are; change only the words chosen when the record's kind is "study". Backtest wording must be byte-for-byte unchanged.
2. The detail names the test whose p-value is shown, and gives the other one alongside when they differ: never "with whole weeks resampled" beside a figure that came from the other test.
No number computed anywhere may change: assert that in your tests by comparing the numeric fields before and after on the same inputs.

Tests: add to the existing test file that covers reliability()/study robustness if there is one (grep backend/tests for "reliability(" and "study_robustness"), otherwise a NEW file backend/tests/test_v11_posteval_wording.py: a study record at level "none" whose interval excludes zero is worded in percent with no "$" and no "per trade"; a backtest record gives exactly the old sentence; the detail names the right test in both orders of the two p-values.

Files you may change: backend/strata/ai/answer.py, backend/strata/research/stats.py, one test file as described. If the frontend renders one of these sentences from its own fixed text, do not change the frontend: report it.
Run when done: your test file; every backend test file that mentions "reliability" or "study_robustness" or "robustness"; backend tests whose name contains "answer", "v8", "v9" or "v10" (list and run them; if that is very slow, say which you ran); report the counts and any existing assertion on wording that had to change, with old and new text.` },
]

const todo = TASKS.filter(t => !A.only || A.only.includes(t.key))
const out = []
const CHAINS = [['engine-clock-exit-at-the-close', 'plan-close-exit', 'withheld-shows-no-unconfirmed-value'], ['reference-exit-at-the-close', 'study-wording-older-answers']]
const runTask = async (t) => {
  const ISO = `YOUR ISOLATION for this task: you MUST NOT OPEN ${t.forbidden}. Your scratch folder: ${t.work} (write nothing temporary anywhere else).`
  const impl = await agent(`You are correcting one defect in a market-research application called Strata. The defect was exposed by an evaluation that has already been run and scored.

${COMMON}

${ISO}

${t.text}

Work in this order: read the code involved and confirm the defect is where it is said to be (if it is not, say so and stop); reproduce it; make the smallest correct change; run the tests named; read your own diff against the snapshot once more and remove anything that is not needed. Report truthfully: tests_run holds the commands you actually ran and what they printed at the end (counts); rule_now_implemented states in one or two plain sentences the rule the code now follows at this boundary; forbidden_files_opened must list any file of your isolation list you opened, even by accident (an empty list if none); not_done_or_unverified holds everything you did not do or could not check.
Your structured output: key ("${t.key}"), done, files_changed, what_changed, rule_now_implemented, real_data_before_and_after, existing_expectations_changed, tests_run, decisions, forbidden_files_opened, not_done_or_unverified.`,
    { label: `implement:${t.key}`, phase: 'Implement', schema: IMPL_SCHEMA, model: A.model })
  log(`${t.key}: implemented=${impl && impl.done}; files ${impl ? impl.files_changed.length : 0}; forbidden opened ${impl ? impl.forbidden_files_opened.length : '?'}`)
  if (!impl) { out.push({ key: t.key, impl: null }); return }

  const review = await agent(`You are reviewing one correction made to a market-research application called Strata after its evaluation was run. Your job is to find what is wrong with it: behaviour that is incorrect at the boundary or changed away from it, a test that would pass even if the code were broken, a figure that changed where none should, a sentence shown to a user that is untrue, a change outside the task. Assume there is a defect until you have looked for it properly.

${COMMON}

As the reviewer you MAY read every file of the repository except docs/v11_evidence and the two study calculators. But the repair, if one is needed, will be made by an agent under the implementer's isolation (it may not open: ${t.forbidden}). So write each finding by the stated rule and the observed behaviour (inputs, outputs, dates, figures), and NEVER quote, paraphrase or describe code from the files on that isolation list.

The task that was given:

${t.text}

What the implementer reported:

${JSON.stringify(impl, null, 1)}

Do this: diff every changed file against the snapshot and read every changed line in its context; run the tests named in the task yourself; for each new test, establish that it fails on the uncorrected code (copy the snapshot's version of the changed source files into a scratch copy of the package under ${t.work}/review and run the new test against it with PYTHONPATH, never by editing the repository); rerun the real-data reproduction yourself and compare trade by trade with the implementer's before and after (state in real_data_check exactly what you ran and got); check that nothing changed on sessions or records the task says must be unchanged; read every new or changed sentence a user can see against what the code does.
Your structured output: key ("${t.key}"), findings, tests_i_ran, real_data_check, verdict.`,
    { label: `review:${t.key}`, phase: 'Review', schema: REVIEW_SCHEMA, model: A.model })
  let repair = null
  const real = review ? review.findings.filter(f => f.severity !== 'nit') : []
  if (review && real.length) {
    repair = await agent(`A correction was made to a market-research application called Strata after its evaluation was run, and a reviewer found problems with it. Repair exactly those problems (verify each one first: if a finding is mistaken, say so and leave the code), then run the tests and the real-data reproduction again.

${COMMON}

${ISO}

The task that was given:

${t.text}

The implementer's report:

${JSON.stringify(impl, null, 1)}

The reviewer's findings:

${JSON.stringify(review.findings, null, 1)}

Your structured output: key ("${t.key}"), done, files_changed (the files YOU changed), what_changed (finding by finding: repaired how, or why it is mistaken), rule_now_implemented, real_data_before_and_after, existing_expectations_changed, tests_run, decisions, forbidden_files_opened, not_done_or_unverified.`,
      { label: `repair:${t.key}`, phase: 'Repair', schema: IMPL_SCHEMA, model: A.model })
  }
  log(`${t.key}: review ${review ? review.verdict : 'missing'} (${real.length} findings to repair)${repair ? '; repaired=' + repair.done : ''}`)
  out.push({ key: t.key, impl, review, repair })
}
await parallel(CHAINS.map(chain => async () => {
  for (const key of chain) {
    const t = todo.find(x => x.key === key)
    if (t) await runTask(t)
  }
}))
const named = CHAINS.flat()
for (const t of todo) if (!named.includes(t.key)) await runTask(t)
return out
