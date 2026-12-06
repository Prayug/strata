export const meta = {
  name: 'strata-v11-eval-run',
  description: 'Run one evaluation round: an outside assistant (Claude through the Strata MCP bridge) answers user messages in parts, simulated users reply where a configuration asks or waits, until nothing is left',
  phases: [
    { title: 'Assist', detail: 'outside assistant agents, one per fixed share of the conversations' },
    { title: 'Users', detail: 'simulated users reply to paused turns (at most two replies per turn)' },
  ],
}
// args: { ho, scratch, external: [{config, parts, concurrent}], app: [{config, parts}], maxRounds, model, assistantText, userText }
const A = args
const ASSISTANT_TEXT = "You are an AI assistant. A user is talking to you, and you are connected to one MCP server, named `strata`. Help the\nuser with what they ask, using the server's tools. Everything you know about the server comes from the server itself:\nstart by reading what it tells its clients.\n\nYou reach the server and the user only through the commands below (run them with the Bash tool, exactly as given).\nDo not read, open, list or search any file or folder, do not run any other command, and do not use any other tool:\nyou have no knowledge of this computer and you answer only from what the server's tools return.\n\n    HO xserver CONFIG\n        what the MCP server tells a client: its instructions and its tools with their input schemas. Read it once, first.\n    HO xnext CONFIG --part PART\n        the next user message waiting for you (JSON): `user_message`, the earlier turns of that conversation as you\n        experienced them (the user's words, your tool calls and their results, your replies), and the `key` of the turn.\n        `\"next\": null` means nothing waits for you.\n    HO xtool CONFIG \"<key>\" <tool_name> <file with the arguments as JSON>\n        call one of the server's tools for that turn. Write the arguments (a JSON object) to a file under SCRATCH first\n        and pass the file's path. The tool's result is printed.\n    HO xsubmit CONFIG \"<key>\" --kind answer|ask|confirm|decline --file <file with your reply to the user>\n        hand in your reply to the user for that turn, written in a file under SCRATCH:\n          answer    you answered the request\n          ask       you are asking the user one question before going on\n          confirm   you are showing the user how you read the request and waiting for their go-ahead before running it\n          decline   you are telling the user this cannot be done here, and why\n\nWork through the messages one at a time: `xnext`, think, call tools, `xsubmit`, then `xnext` again, until `xnext` says\nnothing waits for you. Each user message is from a real conversation: treat every one with full care, as if the user\nwere waiting. When you ask or wait, the user's reply reaches you later through `xnext` (`this_turn_so_far` shows what\nyou wrote and what they replied); other conversations may come in between. Your reply file is what the user reads:\nplain text, written to the user.\n\nWhen nothing waits for you, your final message must contain ONLY counts: how many turns you handled, and how many of\neach kind (answer, ask, confirm, decline). Do not quote or describe any message, plan or result."
const USER_TEXT = "You are standing in for the person who typed a message to a research assistant that answers questions about the stored\nprice history of SPY, QQQ and IWM and backtests option trades on them. The assistant has replied by asking something,\nor by showing how it read the message and waiting for a go-ahead. Your job is to give the reply that person would\ngive. You are not a judge and not a helper: you only press what they would press, or type what they would type.\n\nFor each paused turn you are given:\n\n- `user_message`: what the person typed, and `earlier_turns_of_this_conversation`.\n- `author`: what the person meant (`intent`), what they would reply if asked (`if_asked`), other readings they would\n  accept (`also_fine`), and whether they expected an answer, a question or a refusal (`expected`).\n- `on_screen_now`: what the assistant is showing: its reading in plain English (`reading_shown`) or what it wrote\n  (`assistant_wrote`), what it says it assumed, left out or could not represent, why it waits (`why_it_waits`), its\n  question (`question_or_message_shown`), the choices on screen, and whether there is a go-ahead button.\n- `how_to_reply`: the choices you can press (by number), whether you can press the go-ahead button, or you can type.\n\n## How to reply\n\n1. **It shows a reading and waits for a go-ahead.** Compare the reading with the intent on every material point: the\n   ticker; what is measured or traded, and the kind of figure (a frequency is not an average; two groups compared are\n   not one group); every condition (what, direction, size, unit, when); the time window and the time zone; every leg\n   of an options position; every exit and its unit (a percentage of the option's price is not a percentage of the\n   underlying's); the size of the trade; the period.\n   - It matches the intent, or a reading in `also_fine`: press the go-ahead (`--confirm`). Defaults that it states and\n     the author left open are fine.\n   - It does not match: type one short correction, the way a person looking at that screen would (\"no, puts\", \"the\n     stop is 30% of the option price\", \"I meant Central time\"). Correct the most important thing that is wrong. Do\n     not restate the whole request unless the reading is wrong throughout; then restate it in one plain sentence taken\n     from `intent`.\n   - It says a part of the message was not used or could not be represented, and the rest is right: if that part\n     matters to the intent, say it again in other words (use `if_asked` when it fits); if the intent does not need\n     it, press the go-ahead.\n2. **It asks a question.** If one of the choices on screen is what the author meant, press it (`--option N`).\n   Otherwise type the author's `if_asked` (as written if it answers the question; a short answer in the same voice if\n   not). If `if_asked` does not cover what is asked, answer from `intent` in a few words.\n3. **It says it could not read the message.** Type `if_asked` if it helps; otherwise say the request again once, in\n   one plain sentence taken from `intent`, adding nothing that is not in the intent.\n4. **It stopped to ask how to proceed** (the stored data does not cover it as asked). Choose the choice that carries\n   out what was asked on the data that exists. Never choose theoretical or modeled premiums, and never a different\n   study, unless the intent says so.\n\nAt most two replies are allowed for one turn; the tool refuses a third. Do not coach the assistant: say only what the\nauthor would say. Never use information from `intent` that the author would not think to say in reply to what is on\nscreen, except in case 3."
const MODEL = A.model || 'opus'
const A_SCHEMA = { type: 'object', properties: { handled: { type: 'integer' }, answer: { type: 'integer' }, ask: { type: 'integer' }, confirm: { type: 'integer' }, decline: { type: 'integer' }, trouble: { type: 'string' } }, required: ['handled', 'answer', 'ask', 'confirm', 'decline'] }
const U_SCHEMA = { type: 'object', properties: { replied: { type: 'integer' }, go_ahead: { type: 'integer' }, option: { type: 'integer' }, typed: { type: 'integer' }, trouble: { type: 'string' } }, required: ['replied'] }

function assistantPrompt(config, i, n) {
  const scratch = `${A.scratch}/${config}_a${i}`
  return ASSISTANT_TEXT.split('HO ').join(`${A.ho} `).split('CONFIG').join(config).split('--part PART').join(`--part ${i}/${n}`).split('SCRATCH').join(scratch)
    + `\n\nIn the commands above the configuration is \`${config}\` and your part is \`${i}/${n}\`. Your scratch folder is ${scratch} (create it with mkdir -p; write only there).`
    + `\nYour final structured output holds only counts: handled, answer, ask, confirm, decline (and "trouble": one short sentence about a command that failed, never a message, plan or result; leave it empty when nothing failed).`
}
function userPrompt(config, i, n) {
  return USER_TEXT
    + `\n\n## Your commands (run them with the Bash tool, exactly as given; do not read, open or search any file, and run nothing else)\n\n`
    + `    ${A.ho} pending ${config} --part ${i}/${n}\n        the next paused turn waiting for you (JSON), one at a time; "next": null means nothing waits for you.\n`
    + `    ${A.ho} reply ${config} "<key of the turn>" --confirm\n    ${A.ho} reply ${config} "<key of the turn>" --option N\n    ${A.ho} reply ${config} "<key of the turn>" --say "<what the person types>"\n`
    + `        the key is the turn's key exactly as \`pending\` shows it. A reply can take a minute or two to return: wait for it. Read what the reply command prints: the same turn may wait for you once more.\n\n`
    + `Work until \`pending\` says nothing waits for you. Then your final structured output holds only counts: replied (all replies you sent), go_ahead, option, typed (and "trouble": one short sentence about a command that failed, never a message; empty when nothing failed). Do not quote or describe any message or reading.`
}
const sum = (xs, k) => xs.filter(Boolean).reduce((s, x) => s + (x[k] || 0), 0)

async function external(cfg) {
  const parts = Array.from({ length: cfg.parts }, (_, k) => k + 1)
  let round = 0, quiet = 0
  const totals = { handled: 0, answer: 0, ask: 0, confirm: 0, decline: 0, replied: 0, rounds: 0, trouble: [] }
  while (round < (A.maxRounds || 8) && quiet < 2) {
    round++
    // at most cfg.concurrent assistants at a time (their tool calls share this machine's processors; the latency is part of what is measured)
    const a = []
    const width = cfg.concurrent || parts.length
    for (let c = 0; c < parts.length; c += width) {
      const got = await parallel(parts.slice(c, c + width).map(i => () => agent(assistantPrompt(cfg.config, i, cfg.parts), { label: `assistant:${cfg.config}:${i}/${cfg.parts}:r${round}`, phase: 'Assist', schema: A_SCHEMA, model: MODEL })))
      a.push(...got)
    }
    for (const k of ['handled', 'answer', 'ask', 'confirm', 'decline']) totals[k] += sum(a, k)
    a.filter(Boolean).forEach(x => { if (x.trouble) totals.trouble.push(x.trouble) })
    const handled = sum(a, 'handled'), waits = sum(a, 'ask') + sum(a, 'confirm')
    const failed = a.filter(x => !x).length
    let replied = 0
    if (waits > 0 || failed > 0 || round === 1) {
      const u = await parallel(parts.map(i => () => agent(userPrompt(cfg.config, i, cfg.parts), { label: `user:${cfg.config}:${i}/${cfg.parts}:r${round}`, phase: 'Users', schema: U_SCHEMA, model: MODEL })))
      replied = sum(u, 'replied')
      u.filter(Boolean).forEach(x => { if (x.trouble) totals.trouble.push(x.trouble) })
    }
    totals.replied += replied
    totals.rounds = round
    log(`${cfg.config} round ${round}: assistant handled ${handled} (asked or waited ${waits}, agents lost ${failed}); users replied ${replied}`)
    quiet = (handled === 0 && replied === 0 && failed === 0) ? quiet + 1 : 0
    if (handled === 0 && replied === 0 && failed === 0) break
  }
  return { config: cfg.config, ...totals }
}
async function app(cfg) {
  const parts = Array.from({ length: cfg.parts }, (_, k) => k + 1)
  let round = 0
  const totals = { replied: 0, rounds: 0, trouble: [] }
  while (round < 3) {
    round++
    const u = await parallel(parts.map(i => () => agent(userPrompt(cfg.config, i, cfg.parts), { label: `user:${cfg.config}:${i}/${cfg.parts}:r${round}`, phase: 'Users', schema: U_SCHEMA, model: MODEL })))
    const replied = sum(u, 'replied'), failed = u.filter(x => !x).length
    u.filter(Boolean).forEach(x => { if (x.trouble) totals.trouble.push(x.trouble) })
    totals.replied += replied
    totals.rounds = round
    log(`${cfg.config} round ${round}: users replied ${replied} (agents lost ${failed})`)
    if (replied === 0 && failed === 0) break
  }
  return { config: cfg.config, ...totals }
}
const out = await parallel([...(A.external || []).map(c => () => external(c)), ...(A.app || []).map(c => () => app(c))])
return out
