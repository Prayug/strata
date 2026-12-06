export const meta = {
  name: 'strata-v11-eval-judge',
  description: 'Blind judging of evaluation turns: each batch is judged by a fresh agent in a folder of its own that holds only its turns, the product brief, the rubric and the judge instructions',
  phases: [
    { title: 'Judge', detail: 'one fresh judge per blinded batch; verdicts written as JSON lines in its own folder' },
  ],
}
// args: { inbox: "<the folder judge_inbox.py made for this letter>", batches: ["A01", ...], counts: { "A01": 12, ... } (turn files per batch, optional), model }
const A = args
const SCHEMA = { type: 'object', properties: { judged: { type: 'integer' }, lines_written: { type: 'integer' }, trouble: { type: 'string' } }, required: ['judged', 'lines_written'] }
function prompt(b) {
  const d = `${A.inbox}/${b}`
  const n = (A.counts || {})[b]
  return `You are a judge in an evaluation. You have no knowledge of how the thing being judged was built, and you must not look for any.

Your folder is ${d}/ . It holds three documents and your turns. Read every one of these files IN FULL with the Read tool (when a file is longer than one read shows, go on from where the read stopped until you have reached its end):

1. ${d}/product_brief.md   (what the assistant is expected to answer: the definition of in scope)
2. ${d}/judging_rubric.md  (the verdicts)
3. ${d}/judge_instructions.md  (your instructions, word for word: follow them exactly)
4. ${d}/turns/01.json, 02.json, and so on${n ? ` (${n} files)` : ''}: the turns to judge, one turn per file, in order.

Read ONLY these files and write ONE file. Do not open, list or search anything else: no other folder, nothing above your folder, nothing of any repository. Run no command except to list ${d}/turns, to write your output file and to check it.

Judge every turn by the instructions in file 3. Take the time to compare, for each turn, the author's intent, what the user was shown or told, and the technical record of what was computed. Judge a turn only after you have read its file to the end.

Write your verdicts to ${d}/verdicts.jsonl: exactly one JSON object per line, one line per turn, in the order of the turn files, with exactly the fields the instructions give (the id exactly as the turn's file gives it), and nothing else in that file: no heading and no code fence. Use the Write tool, or a heredoc. Then check that the file has as many lines as there are turn files and that every line parses as JSON.

Your final structured output holds only counts: judged (turns judged), lines_written (lines in your file), and "trouble" (one short sentence if a file could not be read; empty otherwise). Do not quote or describe any turn.`
}
const res = await parallel(A.batches.map(b => () => agent(prompt(b), { label: `judge:${b}`, phase: 'Judge', schema: SCHEMA, model: A.model || 'opus' }).then(r => ({ batch: b, ...(r || { lost: true }) }))))
return res
