export const meta = {
  name: 'strata-v11-eval-numbers',
  description: 'Numerical correctness: independent reference calculators (two per question, never Strata code), reconcilers where they differ, and comparers that run the reference over the period a configuration used; each agent works in a folder of its own',
  phases: [
    { title: 'Calculate', detail: 'two separate calculators per question write a short program from the raw price files' },
    { title: 'Reconcile', detail: 'where the two programs differ, a reconciler reads both and the intent' },
    { title: 'Compare', detail: 'a comparer runs the reference over the period each configuration used and marks the figures' },
  ],
}
// args: { mode: 'calc' | 'reconcile' | 'compare', inbox: "<the folder numbers_inbox.py made for this role (and side)>", batches: ["A01", ...] | ["reconcile_01", ...] | ["cmp_01", ...],
//         data: "<the folder that HOLDS market/datasets>", python: "<interpreter>", model: "opus", effort: "medium" (calculators) | "high" (reconcilers, comparers) }
// model and effort are fixed by role: every agent on "opus"; calculators at "medium", reconcilers and comparers at "high". The id the model name resolves to, and the
// effort each agent really ran at, are read from the run's transcripts by agents_audit.py and written in the scoring log.
// A batch that has to be done again is given to a NEW run of this workflow, never to a resumed one (a resumed run returns the earlier agent's answer).
const A = args || {}
const fail = m => { throw new Error('eval_numbers: ' + m) }
if (!['calc', 'reconcile', 'compare'].includes(A.mode)) fail('args.mode must be calc, reconcile or compare')
for (const k of ['inbox', 'data', 'python']) if (typeof A[k] !== 'string' || !A[k].startsWith('/') || A[k].split('/').some(x => x === '..' || x === '.')) fail(`args.${k} must be an absolute path (no "..")`)
if (A.inbox.endsWith('/')) fail('args.inbox must not end with a slash')
if (/\/market(\/datasets)?\/?$/.test(A.data)) fail('args.data is the folder that HOLDS market/datasets, not that folder itself')
// the agents are told they may read and list everything under <data>: it must be the data folder and nothing wider, and neither hold nor lie inside the inbox or the interpreter
if (A.data.split('/').pop() !== 'data') fail('args.data must be the data folder itself: a folder whose own name is "data" (the one that holds market/datasets), nothing above it')
const under = (p, q) => p === q || p.startsWith(q + '/')
if (under(A.inbox, A.data) || under(A.data, A.inbox) || under(A.python, A.data)) fail('args.data must not hold, nor lie inside, the inbox or the interpreter')
if (!Array.isArray(A.batches) || !A.batches.length) fail('args.batches must list the batch folders')
if (new Set(A.batches).size !== A.batches.length) fail('a batch is named twice in args.batches')
const NAME = { calc: /^[AB]\d{2,4}$/, reconcile: /^reconcile_\d{2,4}$/, compare: /^cmp_\d{2,4}$/ }[A.mode]
if (!A.batches.every(b => typeof b === 'string' && NAME.test(b))) fail(`args.batches must hold batch folder names of mode ${A.mode} (like ${{ calc: 'A01', reconcile: 'reconcile_01', compare: 'cmp_01' }[A.mode]})`)
if (A.mode === 'calc' && new Set(A.batches.map(b => b[0])).size !== 1) fail('one run of calculators works for one side only: every batch must begin with the same letter')
if (A.model !== 'opus') fail('args.model must be "opus": the one model every scoring agent of this evaluation runs on')
const EFFORT = { calc: 'medium', reconcile: 'high', compare: 'high' }[A.mode]
if (A.effort !== EFFORT) fail(`args.effort must be "${EFFORT}" for mode ${A.mode}`)
// only the named fields are passed on, each checked for its kind: nothing an agent might add can carry text of a sealed turn to the person running this
const whole = v => (Number.isInteger(v) ? v : null)
// each role returns its own counts only: a comparer's or a reconciler's count of a mark or of a decision is a figure of the scoring and is never returned
const FIELDS = { calc: ['turns', 'programs', 'no_reference', 'lines_written'], reconcile: ['turns', 'lines_written'], compare: ['turns', 'lines_written'] }[A.mode]
const COUNT = { type: 'object', additionalProperties: false, properties: { ...Object.fromEntries(FIELDS.map(k => [k, { type: 'integer' }])), trouble: { type: 'boolean' } }, required: ['turns', 'lines_written', 'trouble'] }
// what went wrong is written in the agent's folder (trouble.txt), not returned: a sentence about a turn would show the person running this something of a sealed question
const TROUBLE = d => `"trouble": true or false. If something could not be done as the instructions ask, write what, in a sentence or two, to ${d}/trouble.txt and set trouble to true; do not describe it in your output. Do not quote or describe any turn or question in your output`
function rules(d, working = 'a draft, a check, an output you want to look at') {
  return `Hard rules:
- Read nothing but the files of your folder and the price files under <data> = ${A.data} (read only; never write there; you may list the folders under it to find a file). Do not open, list, search or import anything else: no other folder, nothing above your folder, nothing above or beside <data>. You must not see what any assistant answered, nor the work of any agent but the files you are given.
- The interpreter is ${A.python} . It has polars, numpy and duckdb. It does NOT have pandas, although the instructions name pandas too: do not use pandas. Run a program ONLY this way:
    ${A.python} -I ${d}/refrun.py <program> [--start YYYY-MM-DD] [--end YYYY-MM-DD]
  The runner keeps the tool's own code out of reach: a program that imports strata fails, and one whose source names the tool's code is refused.
- Write nothing outside your folder. You may have been told of a scratchpad or temporary directory for this session: do NOT use it and do not list it (other agents share it), and do not use /tmp either, not even as the folder a command runs in. A working file of yours (${working}) goes in ${d}/work/ (make that folder first) and nowhere else.
- Every shell command you run begins with   cd ${d}/work &&   and stays in that folder: never cd to any other folder (not to /tmp, not to the folder of the price files, not to a folder above yours), and name the price files, the interpreter and the files of your folder by their full paths. This holds for every command, also a line of code given to the interpreter on the command line. A command that runs in any other folder counts as having reached outside your folder.`
}
function calc(b) {
  const d = `${A.inbox}/${b}`
  return `You are a reference calculator in an evaluation of a market-research tool.

Your folder is ${d}/ . It holds:
- reference_instructions.md : your instructions, word for word. Read it in full first; the section "Reference calculators" is yours.
- PLAN_CALCULATION.md : the tool's published data conventions. Read its sections 1 to 5, as the instructions say.
- turns.jsonl : your turns, one JSON object per line (id, conversation_so_far, user_message, author).
- refrun.py : the runner every program is run with.
- out/ : where you write.

${rules(d)}
- A program must not import strata, must read nothing but the price files (by their absolute path), and must not depend on the folder it sits in or on any file beside it: it will be run from another folder later (run from ${d}/work, as every command of yours is, it already runs from a folder other than the one it sits in: go to no other folder to try that).

For EACH turn of turns.jsonl do what the section "Reference calculators" says: either write the program ${d}/out/<id>.py, or write ${d}/out/<id>.json holding {"no_reference": "<why>"}. For every program: run it once without arguments (its default period) and once with --start 2020-01-02 --end 2021-12-31; both runs must end without an error and print the one JSON object, and with the period given the "period" it prints must lie inside those bounds; then check the output by hand on a few sessions. Then write ${d}/out/report.jsonl with one line per turn: {"id": ..., "reference": true|false, "why": "..."}.

If ${d}/todo.json exists, an earlier calculator left this batch unfinished: the file lists the turns still to do, or to do again. Then do those turns only: write each one's program or note afresh, without reading what was written for that turn before (first delete, unread, any ${d}/out/<id>.py or ${d}/out/<id>.json of that turn that is still there, and the folder ${d}/work if there is one; open no folder named _set_aside), leave every other file in out/ as it is, and add their lines to report.jsonl.

Work through every turn; do not skip any. Your final structured output holds only counts: turns, programs (how many programs you wrote), no_reference (how many notes), lines_written (lines of your report file), and ${TROUBLE(d)}.`
}
function reconcile(b) {
  const d = `${A.inbox}/${b}`
  return `You are a reconciler in an evaluation of a market-research tool. Two reference calculators worked separately on the same questions; on the turns in your file their results differ (over the whole history, or only when both are run with --start 2020-01-02 --end 2021-12-31), or only one of them wrote a program.

Your folder is ${d}/ . It holds:
- reference_instructions.md : read it in full first. The section "Reconciling" is your instruction, word for word; the section "Reference calculators" says what a program has to do.
- PLAN_CALCULATION.md : the tool's published data conventions (read its sections 1 to 5).
- refrun.py : the runner every program is run with.
- turns.jsonl : your turns, one JSON object per line.
- A/ and B/ : the two calculators' programs for your turns.

Each line of turns.jsonl gives: id; question (the conversation so far, the message, and the author's fields: what they meant); program_A and program_B (the path of each calculator's program, or null when that calculator wrote a note instead: then note_A / note_B is its sentence saying why the turn has no determinate figure); A_ran / B_ran (did the program run over the whole history); A_runs_with_a_period / B_runs_with_a_period (does it also run, and keep to the period, when given --start and --end); A_refused / B_refused (the runner refused it because it names the tool's own code); A_state / B_state (the same in one word or phrase); same_figures_over_the_whole_history; same_figures_over_the_test_period (do the two runs with --start 2020-01-02 --end 2021-12-31 agree; null when one of them did not run); A_sha256 / B_sha256 (a fingerprint of each side's file, kept with your decision: it holds for these two files only).

${rules(d, 'a note of yours, an output of the two programs you want to look at; never a program of your own')}

For each turn do what the section "Reconciling" says: read both programs and the author's intent, run them if that helps, and either name the one that follows the intent (saying exactly where the other departs from it) or declare that the intent does not settle it ("none"). A program that did not run, that does not run with a period, or that was refused cannot be the reference: do not name it (name the other if that one follows the intent; otherwise "none"). Naming a side that wrote a note means you agree with it that the turn has no determinate figure. You may NOT write a third program and you may not edit either program.

When the two programs agree over the whole history and differ only over the test period, run both with --start 2020-01-02 --end 2021-12-31 to see why. Either one of them breaks when it is given a period (over the test period it prints no figure, or something that is not a number where it printed a number over the whole history) while the other gives the figures the question asks for: then name the other, if it follows the intent, and say where the first breaks. Or they treat --start and --end differently: the instructions say what a program does with them (it "applies them as the period of the sessions studied"); name the program that does that, and say where the other departs from it. If both give no number at the same place only because that figure cannot be worked out from the sessions of the period (too few of them meet the conditions), neither has departed from the intent: name either and say so. "none" if the intent, that sentence and the conventions do not settle it.

One case the section does not name: the intent is clear, and NEITHER program follows it (both are wrong). Then say "none" and begin "why" with the words BOTH WRONG, followed by where each departs from the intent. Such a turn is given once more to two fresh calculators. Use these words for that case only, not when the intent does not settle it.

Write ${d}/reconciled.jsonl with one JSON object per line, one per turn: {"id": ..., "use": "A" | "B" | "none", "why": "..."}, and nothing else in that file. Your final structured output holds only counts: turns, lines_written, and ${TROUBLE(d)}.`
}
function compare(b) {
  const d = `${A.inbox}/${b}`
  return `You are a numerical comparer in an evaluation of a market-research tool.

Your folder is ${d}/ . It holds:
- reference_instructions.md : read it in full first; the section "Numerical comparers" is your instruction, word for word.
- refrun.py : the runner every reference program is run with.
- turns/01.json, 02.json, and so on: your turns, one turn per file, in order. Read every one IN FULL (when a file is longer than one read shows, go on from where the read stopped until you have reached its end).
- programs/ : the reference programs of your turns. Do not edit them.

${rules(d, 'a draft, a note, an output you want to look at')}

Each turn gives: id, author_intent, also_fine, user_message, what_the_configuration_did (its first response, the simulated user's replies, and its response after each reply) and reference_program. For each turn: find the period (first and last session) and the number of sessions the configuration says it used in its final answer (if the final answer states more than one period, take the one its main figure is for and say so in the note), run the reference program over that period with
  ${A.python} -I ${d}/refrun.py <reference_program> --start YYYY-MM-DD --end YYYY-MM-DD
(without a bound the configuration did not use), and mark the turn by the instructions. You do not judge the reading: only the numbers. A turn that was answered in words alone is yours to mark too: mark it "no_answer" yourself when the words hold no figure.

The author's "also fine" readings. If the configuration's answer is one of them and the reference program prints "alternatives", compare with the matching alternative and begin the note with ALTERNATIVE: and the alternative's name. If the configuration's answer is one of them and the program prints no figures for that reading, mark by the program's main figures and begin the note with ALSO-FINE READING NOT IN THE REFERENCE.

Every one of your turns has a reference program, so "no_reference" is normally not a mark of yours. Only if the program cannot be run over the configuration's period at all (it ends with an error with those bounds, it prints no JSON object, or the period it prints lies outside the bounds you gave), do not guess: mark that turn "no_reference" and begin its note with exactly
  REFERENCE FAILED --start YYYY-MM-DD --end YYYY-MM-DD
(the bounds you ran it with, as the configuration states them, also when its start is after its end; leave out a bound you did not give; no colon or other mark after the word FAILED, each bound written --start or --end with two plain hyphens, and each date as YYYY-MM-DD), then say what happened in plain words. In that explanation write no date at all (the bounds stand before it: say "the first bound", "that day" or "a month earlier" if you must), and no number right after the word start or end, however the word is written (--start, -end, month-end). The run is repeated with those bounds when your file is collected, and a note in any other form sends your whole file back.

Write ${d}/numbers.jsonl with exactly one JSON object per line, one per turn, in the order of the turn files, with the fields the instructions give (id, numbers, reference, configuration, note), and nothing else in that file: no heading and no code fence. Then check that the file has as many lines as there are turn files and that every line parses. Your final structured output holds only counts: turns, lines_written, and ${TROUBLE(d)}.`
}
const make = { calc, reconcile, compare }[A.mode]
const phaseName = { calc: 'Calculate', reconcile: 'Reconcile', compare: 'Compare' }[A.mode]
const res = await parallel(A.batches.map(b => () => agent(make(b), { label: `${A.mode}:${b}`, phase: phaseName, schema: COUNT, model: A.model, effort: A.effort }).then(r => (r && typeof r === 'object'
  ? { batch: b, model: A.model, effort: A.effort, ...Object.fromEntries(FIELDS.map(k => [k, whole(r[k])])), trouble: r.trouble === true }
  : { batch: b, model: A.model, effort: A.effort, lost: true }))))
return res
