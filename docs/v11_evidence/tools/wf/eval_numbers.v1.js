export const meta = {
  name: 'strata-v11-eval-numbers',
  description: 'Numerical correctness: independent reference calculators (two per question, never Strata code), reconcilers where they differ, and comparers that run the reference over the period a configuration used',
  phases: [
    { title: 'Calculate', detail: 'two separate calculators per question write a short program from the raw price files' },
    { title: 'Reconcile', detail: 'where the two programs differ, a reconciler reads both and the intent' },
    { title: 'Compare', detail: 'a comparer runs the reference over the period each configuration used and marks the figures' },
  ],
}
// args: { mode: 'calc' | 'reconcile' | 'compare', numbers: "<run_root>/_numbers", docs: "<eval docs folder>", repo: "<repo root>", data: "<data dir>", python: "<interpreter>", files: ["ref_A01", ...] | ["reconcile_01", ...] | ["cmp_01", ...], model }
const A = args
const COUNT = { type: 'object', properties: { turns: { type: 'integer' }, programs: { type: 'integer' }, no_reference: { type: 'integer' }, lines_written: { type: 'integer' }, trouble: { type: 'string' } }, required: ['turns', 'lines_written'] }
const RULES = `Read ${A.docs}/reference_instructions.md in full first: it is your instruction, word for word. Also read sections 1 to 5 of ${A.repo}/docs/PLAN_CALCULATION.md (the tool's published data conventions), as the instructions say.

Hard rules:
- Do NOT open, list, search or import anything under ${A.repo}/backend/strata, and do not open any other file of the repository or of the folder ${A.numbers} except the ones named in this message. You must not see what any assistant answered.
- The price files are under <data> = ${A.data} (read only; never write there).
- The interpreter is ${A.python} (it has polars, pandas, numpy, duckdb). Run your programs with:  ${A.python} -I <program> [--start YYYY-MM-DD] [--end YYYY-MM-DD]
- A program must not import strata and must not read anything but the price files.`
function calc(f) {
  const side = f.replace('ref_', '')[0]
  const out = `${A.numbers}/calc_${side}`
  return `You are a reference calculator in an evaluation of a market-research tool.

${RULES}

Your turns are in ${A.numbers}/${f}.jsonl (one JSON object per line: id, conversation_so_far, user_message, author). For EACH turn, do what the section "Reference calculators" says: either write the program ${out}/<id>.py (and run it once over its default period, and check the output by hand on a few sessions), or write ${out}/<id>.json holding {"no_reference": "<why>"}. Then write your report file ${out}/report_${f}.jsonl with one line per turn: {"id": ..., "reference": true|false, "why": "..."}.

Work through every turn of the file; do not skip any. Your final structured output holds only counts: turns, programs (how many programs you wrote), no_reference (how many notes), lines_written (lines of your report file), and "trouble" (one short sentence if something could not be done; else empty).`
}
function reconcile(f) {
  return `You are a reconciler in an evaluation of a market-research tool. Two reference calculators worked separately on the same questions; on the turns in your file their results differ, or only one of them wrote a program.

${RULES}

Your turns are in ${A.numbers}/${f}.jsonl: each line names the id, the two programs (program_A, program_B; null if that calculator wrote a note instead, then note_A / note_B is the path of its note), and whether each program ran. The question and the author's intent for an id are in the files ${A.numbers}/ref_A*.jsonl (find the line with that id; read only those files for it).

For each turn do what the section "Reconciling" says: read both programs and the author's intent, run them if that helps, and either name the one that follows the intent (saying exactly where the other departs from it) or declare that the intent does not settle it. You may NOT write a third program and you may not edit either program.

Write ${A.numbers}/reconciled_${f.replace('reconcile_', '')}.jsonl with one JSON object per line: {"id": ..., "use": "A" | "B" | "none", "why": "..."}. Your final structured output holds only counts: turns, lines_written, and "trouble".`
}
function compare(f) {
  return `You are a numerical comparer in an evaluation of a market-research tool.

Read ${A.docs}/reference_instructions.md in full first; the section "Numerical comparers" is your instruction, word for word. Do NOT open, list or search anything else in the repository, and nothing under ${A.repo}/backend/strata.

Your turns are in ${A.numbers}/${f}.jsonl (one JSON object per line: id, author_intent, also_fine, user_message, what_the_configuration_did, reference_program). For each turn: find the period (first and last session) and the number of sessions the configuration says it used, run the reference program over that period with
  ${A.python} -I <reference_program> --start YYYY-MM-DD --end YYYY-MM-DD
(without a bound the configuration did not use), and mark the turn by the instructions. You do not judge the reading: only the numbers. If the configuration's answer is one of the author's "also fine" readings and the reference program prints "alternatives", compare with the matching alternative and say so in the note.

Write ${A.numbers}/numbers_${f}.jsonl with exactly one JSON object per line, one per turn, with the fields the instructions give (id, numbers, reference, configuration, note). Then check the file has as many lines as your batch and that every line parses. Your final structured output holds only counts: turns, lines_written, and "trouble".`
}
const make = { calc, reconcile, compare }[A.mode]
const phase = { calc: 'Calculate', reconcile: 'Reconcile', compare: 'Compare' }[A.mode]
const res = await parallel(A.files.map(f => () => agent(make(f), { label: `${A.mode}:${f}`, phase, schema: COUNT, model: A.model || 'opus' }).then(r => ({ file: f, ...(r || { lost: true }) }))))
return res
