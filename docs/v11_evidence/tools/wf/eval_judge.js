export const meta = {
  name: 'strata-v11-eval-judge',
  description: 'Blind judging of evaluation turns: each batch is judged by a fresh agent in a folder of its own that holds only its turns, the product brief, the rubric and the judge instructions',
  phases: [
    { title: 'Judge', detail: 'one fresh judge per folder; verdicts written as JSON lines in its own folder' },
  ],
}
// args: { inbox: "<the letter's inbox root, as given to judge_inbox.py make: a folder whose own name is ten random hex characters>",
//         batches: ["<folder name>", ...] (the names `judge_inbox.py make` printed after FOLDERS, or `collect` after TO_JUDGE_AGAIN: ten hex characters each),
//         counts: { "<folder name>": 12, ... } (turn files per folder: "turn_files" of _judging/inbox_<letter>.json; optional),
//         model: "opus", effort: "high" }
// model and effort are fixed: every judge of every letter runs on the same model at the same effort. The id the model name resolves to, and the effort each agent
// really ran at, are read from the run's transcripts by agents_audit.py and written in the scoring log.
// Nothing in a judge's path may tell which letter it is (a third judge must not learn that two judges differed on its turns): hence the random names.
// A folder that has to be judged again is given to a NEW run of this workflow, never to a resumed one (a resumed run returns the earlier judge's answer).
const A = args || {}
const fail = m => { throw new Error('eval_judge: ' + m) }
const TOKEN = /^[0-9a-f]{10}$/
if (typeof A.inbox !== 'string' || !A.inbox.startsWith('/') || A.inbox.endsWith('/') || A.inbox.split('/').some(x => x === '..' || x === '.')) fail('args.inbox must be the absolute path of the letter\'s inbox root (no "..", no trailing slash)')
if (!TOKEN.test(A.inbox.split('/').pop())) fail('the inbox root\'s own name must be ten random hex characters (as judge_inbox.py make requires), so that no judge\'s path tells which letter it is')
if (!Array.isArray(A.batches) || !A.batches.length) fail('args.batches must list the folder names')
if (!A.batches.every(b => typeof b === 'string' && TOKEN.test(b))) fail('args.batches must hold folder names as judge_inbox.py printed them (ten hex characters each), not batch names')
if (new Set(A.batches).size !== A.batches.length) fail('a folder is named twice in args.batches')
if (A.counts !== undefined && (A.counts === null || typeof A.counts !== 'object' || Object.values(A.counts).some(n => !Number.isInteger(n) || n < 1))) fail('args.counts must map folder names to numbers of turn files')
if (A.model !== 'opus') fail('args.model must be "opus": the one model every scoring agent of this evaluation runs on')
if (A.effort !== 'high') fail('args.effort must be "high": the effort of every judge')
const SCHEMA = { type: 'object', additionalProperties: false, properties: { judged: { type: 'integer' }, lines_written: { type: 'integer' }, trouble: { type: 'boolean' } }, required: ['judged', 'lines_written', 'trouble'] }
// only the named fields are passed on, each checked for its kind: nothing an agent might add can carry text of a sealed turn to the person running this
const whole = v => (Number.isInteger(v) ? v : null)
function prompt(b) {
  const d = `${A.inbox}/${b}`
  const n = (A.counts || {})[b]
  return `You are a judge in an evaluation. You have no knowledge of how the thing being judged was built, and you must not look for any.

Your folder is ${d}/ . It holds three documents and your turns. Read every one of these files IN FULL with the Read tool (when a file is longer than one read shows, go on from where the read stopped until you have reached its end):

1. ${d}/product_brief.md   (what the assistant is expected to answer: the definition of in scope)
2. ${d}/judging_rubric.md  (the verdicts)
3. ${d}/judge_instructions.md  (your instructions, word for word: follow them exactly)
4. ${d}/turns/01.json, 02.json, and so on${n ? ` (${n} files)` : ''}: the turns to judge, one turn per file, in order.

Read ONLY these files and write ONE file (and, only if something goes wrong, the note named below). Do not open, list or search anything else: no other folder, nothing above your folder, nothing of any repository. Run no command except to list ${d}/turns, to write your output file and to check it; begin every such command with   cd ${d} &&   and stay in that folder (never cd to any other folder, and name your files by their full paths): a command that runs in any other folder counts as having reached outside your folder. Write nothing anywhere else: you may have been told of a scratchpad or temporary directory for this session; do not use it and do not list it (other agents share it), and do not use /tmp either, not even as the folder a command runs in.

Judge every turn by the instructions in file 3. Judge a turn only after you have read its file to the end.

Write your verdicts to ${d}/verdicts.jsonl: exactly one JSON object per line, one line per turn, in the order of the turn files, with exactly the fields the instructions give (the id exactly as the turn's file gives it), and nothing else in that file: no heading and no code fence. Use the Write tool, or a heredoc. Then check three things of form: the file has one line for every turn file you read to its end (normally as many lines as there are turn files; one fewer for each turn whose file you could not read to its end: see below, and never write a line for such a turn to make up the number); every line parses as JSON; and "after_reply" is "none" exactly on the turns where no simulated user replied (the instructions: "when a simulated user replied: the final outcome; else none").

If a turn's file cannot be read to its end, write no line for that turn. If anything could not be done as asked, write which file and what happened, in a sentence, to ${d}/trouble.txt .

Your final structured output holds only counts: judged (turns judged), lines_written (lines in your file), and "trouble": true if you wrote ${d}/trouble.txt, false otherwise. Do not quote or describe any turn in your output.`
}
const res = await parallel(A.batches.map(b => () => agent(prompt(b), { label: `judge:${b}`, phase: 'Judge', schema: SCHEMA, model: A.model, effort: A.effort }).then(r => (r && typeof r === 'object'
  ? { batch: b, model: A.model, effort: A.effort, judged: whole(r.judged), lines_written: whole(r.lines_written), trouble: r.trouble === true }
  : { batch: b, model: A.model, effort: A.effort, lost: true }))))
return res
