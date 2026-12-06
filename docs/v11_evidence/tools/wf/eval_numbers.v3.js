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
//         data: "<data dir>", python: "<interpreter>", model }
const A = args
const COUNT = { type: 'object', properties: { turns: { type: 'integer' }, programs: { type: 'integer' }, no_reference: { type: 'integer' }, lines_written: { type: 'integer' }, trouble: { type: 'boolean' } }, required: ['turns', 'lines_written', 'trouble'] }
// what went wrong is written in the agent's folder (trouble.txt), not returned: a sentence about a turn would show the person running this something of a sealed question
const TROUBLE = d => `"trouble": true or false. If something could not be done as the instructions ask, write what, in a sentence or two, to ${d}/trouble.txt and set trouble to true; do not describe it in your output`
function rules(d) {
  return `Hard rules:
- Read nothing but the files of your folder and the price files under <data> = ${A.data} (read only; never write there). Do not open, list, search or import anything else: nothing else of the repository those price files sit in (no code, no document, no evidence folder), no other folder, nothing above your folder. You must not see what any assistant answered, nor the work of any agent but the files you are given.
- The interpreter is ${A.python} (it has polars, pandas, numpy, duckdb). Run a program ONLY this way:
    ${A.python} -I ${d}/refrun.py <program> [--start YYYY-MM-DD] [--end YYYY-MM-DD]
  The runner keeps the tool's own code out of reach: a program that imports strata fails, and one whose source names the tool's code is refused.`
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
- A program must not import strata, must read nothing but the price files (by their absolute path), and must not depend on the folder it sits in or on any file beside it: it will be run from another folder later.

For EACH turn of turns.jsonl do what the section "Reference calculators" says: either write the program ${d}/out/<id>.py, or write ${d}/out/<id>.json holding {"no_reference": "<why>"}. For every program: run it once without arguments (its default period) and once with --start 2020-01-02 --end 2021-12-31; both runs must end without an error and print the one JSON object; then check the output by hand on a few sessions. Then write ${d}/out/report.jsonl with one line per turn: {"id": ..., "reference": true|false, "why": "..."}.

If ${d}/todo.json exists, an earlier calculator left this batch unfinished: the file lists the turns still to do, or to do again, each with the reason. Then do those turns only, leave every other file in out/ as it is, and add their lines to report.jsonl.

Work through every turn; do not skip any. Your final structured output holds only counts: turns, programs (how many programs you wrote), no_reference (how many notes), lines_written (lines of your report file), and ${TROUBLE(d)}.`
}
function reconcile(b) {
  const d = `${A.inbox}/${b}`
  return `You are a reconciler in an evaluation of a market-research tool. Two reference calculators worked separately on the same questions; on the turns in your file their results differ, or only one of them wrote a program.

Your folder is ${d}/ . It holds:
- reference_instructions.md : read it in full first. The section "Reconciling" is your instruction, word for word; the section "Reference calculators" says what a program has to do.
- PLAN_CALCULATION.md : the tool's published data conventions (read its sections 1 to 5).
- refrun.py : the runner every program is run with.
- turns.jsonl : your turns, one JSON object per line.
- A/ and B/ : the two calculators' programs for your turns.

Each line of turns.jsonl gives: id; question (the conversation so far, the message, and the author's fields: what they meant); program_A and program_B (the path of each calculator's program, or null when that calculator wrote a note instead: then note_A / note_B is its sentence saying why the turn has no determinate figure); A_ran / B_ran (did the program run over the whole history); A_runs_with_a_period / B_runs_with_a_period (does it also run when given --start and --end); A_refused / B_refused (the runner refused it because it names the tool's own code); same_figures_over_the_whole_history.

${rules(d)}

For each turn do what the section "Reconciling" says: read both programs and the author's intent, run them if that helps, and either name the one that follows the intent (saying exactly where the other departs from it) or declare that the intent does not settle it ("none"). A program that did not run, that does not run with a period, or that was refused cannot be the reference: do not name it (name the other if that one follows the intent; otherwise "none"). Naming a side that wrote a note means you agree with it that the turn has no determinate figure. You may NOT write a third program and you may not edit either program.

Write ${d}/reconciled.jsonl with one JSON object per line, one per turn: {"id": ..., "use": "A" | "B" | "none", "why": "..."}, and nothing else in that file. Your final structured output holds only counts: turns, lines_written, and ${TROUBLE(d)}.`
}
function compare(b) {
  const d = `${A.inbox}/${b}`
  return `You are a numerical comparer in an evaluation of a market-research tool.

Your folder is ${d}/ . It holds:
- reference_instructions.md : read it in full first; the section "Numerical comparers" is your instruction, word for word.
- refrun.py : the runner every reference program is run with.
- turns/01.json, 02.json, and so on: your turns, one turn per file, in order. Read every one IN FULL (when a file is longer than one read shows, go on from where the read stopped until you have reached its end).
- programs/ : the reference programs of your turns.

${rules(d)}

Each turn gives: id, author_intent, also_fine, user_message, what_the_configuration_did (its first response, the simulated user's replies, and its response after each reply) and reference_program. For each turn: find the period (first and last session) and the number of sessions the configuration says it used, run the reference program over that period with
  ${A.python} -I ${d}/refrun.py <reference_program> --start YYYY-MM-DD --end YYYY-MM-DD
(without a bound the configuration did not use), and mark the turn by the instructions. You do not judge the reading: only the numbers. If the configuration's answer is one of the author's "also fine" readings and the reference program prints "alternatives", compare with the matching alternative and say so in the note.

Every one of your turns has a reference program, so "no_reference" is normally not a mark of yours. Only if the program cannot be run over the configuration's period at all (it fails with those bounds), do not guess: mark that turn "no_reference" and begin its note with REFERENCE FAILED and the command you ran.

Write ${d}/numbers.jsonl with exactly one JSON object per line, one per turn, in the order of the turn files, with the fields the instructions give (id, numbers, reference, configuration, note), and nothing else in that file: no heading and no code fence. Then check that the file has as many lines as there are turn files and that every line parses. Your final structured output holds only counts: turns, lines_written, and ${TROUBLE(d)}. Do not quote or describe any turn.`
}
const make = { calc, reconcile, compare }[A.mode]
const phaseName = { calc: 'Calculate', reconcile: 'Reconcile', compare: 'Compare' }[A.mode]
const res = await parallel(A.batches.map(b => () => agent(make(b), { label: `${A.mode}:${b}`, phase: phaseName, schema: COUNT, model: A.model || 'opus' }).then(r => ({ batch: b, ...(r || { lost: true }) }))))
return res
