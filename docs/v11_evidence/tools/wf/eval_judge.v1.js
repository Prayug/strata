export const meta = {
  name: 'strata-v11-eval-judge',
  description: 'Blind judging of evaluation turns: each batch of packets is judged by a fresh agent that sees the product brief, the rubric and the judge instructions, never the code or which configuration produced a turn',
  phases: [
    { title: 'Judge', detail: 'one fresh judge per blinded batch; verdicts written as JSON lines' },
  ],
}
// args: { judging: "<run_root>/_judging", docs: "<folder with product_brief.md, judging_rubric.md, judge_instructions.md>", batches: ["batch_A01", ...], model }
const A = args
const SCHEMA = { type: 'object', properties: { judged: { type: 'integer' }, lines_written: { type: 'integer' }, trouble: { type: 'string' } }, required: ['judged', 'lines_written'] }
function prompt(b) {
  const out = `${A.judging}/verdicts_${b.replace('batch_', '')}.jsonl`
  return `You are a judge in an evaluation. You have no knowledge of how the thing being judged was built, and you must not look for any: read ONLY the four files named below (with the Read tool, each in full) and write ONE file. Do not open, list or search anything else, and run no command except to write your output file.

1. ${A.docs}/product_brief.md   (what the assistant is expected to answer: the definition of in scope)
2. ${A.docs}/judging_rubric.md  (the verdicts)
3. ${A.docs}/judge_instructions.md  (your instructions, word for word: follow them exactly)
4. ${A.judging}/${b}.jsonl  (the turns to judge: one JSON object per line; if the file is long, read it in parts until you have read every line)

Judge every turn of file 4 by the instructions in file 3. Take the time to compare, for each turn, the author's intent, what the user was shown or told, and the technical record of what was computed.

Write your verdicts to ${out}: exactly one JSON object per line, one line per turn, in the order of the file, with exactly the fields the instructions give, and nothing else in that file. Use the Write tool, or a heredoc. Then check that the file has as many lines as the batch has turns and that every line parses as JSON.

Your final structured output holds only counts: judged (turns judged), lines_written (lines in your file), and "trouble" (one short sentence if a file could not be read; empty otherwise). Do not quote or describe any turn.`
}
const res = await parallel(A.batches.map(b => () => agent(prompt(b), { label: `judge:${b}`, phase: 'Judge', schema: SCHEMA, model: A.model || 'opus' }).then(r => ({ batch: b, ...(r || { lost: true }) }))))
return res
