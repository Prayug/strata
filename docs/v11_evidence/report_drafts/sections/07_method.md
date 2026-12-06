## How it was evaluated

V11 is measured the way V10 was, with two changes: every configuration answers the same sealed questions, and the numbers
are checked against a calculation of what the author meant, not of what Strata read. The verdict letters are V10's,
with one mark added (D+: an out-of-scope request answered correctly and openly, the reply saying what was computed; counted neither
way), so the two evaluations can be set side by side. V10's own result (10.9% of supported turns read correctly on
the first attempt, 23.4% answered a different question without saying so) is shown for orientation only: the
questions differ, so the comparison that counts is between configurations on this set.
<!-- sources: docs/v11_evidence/eval/judging_rubric.md:3-7; docs/v11_evidence/eval/judging_rubric.md:127-128 -->
<!-- from the developer: the V10 figures (fact 6), also in docs/V10_REPORT.md:12-14 -->

### The questions

Six separate agents wrote the questions. (They ran on the model of the developer's own conversation, Claude Fable
5.2; the scoring agents, the agents that played the outside assistant and the agents that played the users, for every
configuration, ran on Claude Opus 5.5.) Each was given the product brief (`product_brief.md`, V10's brief unchanged, so
that "in scope" means what it meant in V10) and one new persona, and was forbidden to read any file. Their own records show no call of a tool that reads, searches or lists files and two shell commands in all, each a Python text that creates one file and opens no other, so none saw Strata's
code, tests, earlier sets or reports. Each created its one file of questions: four with the one Write call the instruction allowed, one (Emery) by such a shell command, which the
instruction did not allow, and one (Devon) with a Write call after the application had refused its shell command. Three
used the web search the instruction allowed for seeing how traders word such questions; the developer did not read what they searched for, so whether the searches kept to that purpose is not known. None of the six wrote for V10. Each wrote one file of 23 conversations, 20 of a single question
and 3 of 5 or 6 turns (the brief had asked for 3 to 6), and recorded with every turn what was meant (`intent`), what a careful assistant should do
first (`expected`: answer, ask or decline), what they would reply if asked (`if_asked`), other acceptable readings
(`also_fine`) and whether the request is `simple` or `complex`. Their replies held counts and a description of the voice,
never a question.
<!-- sources: the models: docs/v11_evidence/post_evaluation/session_tokens.md (the paragraph under the table by model; from the model named in each reply of each agent's record); docs/v11_evidence/eval/authoring_brief.md:3-7; docs/v11_evidence/eval/authoring_brief.md:16-49; the six files docs/v11_evidence/eval/heldout/*.jsonl, counted on 2026-12-06 (each 20 conversations of one turn and 3 of 5 or 6); docs/v11_evidence/eval/product_brief.md:3-5; what the authors did with their tools: docs/v11_evidence/results/after_tally/agents_named.txt (from the authors' own records, which are not in the repository) -->

| author | voice, in short | turns | expected answer / ask / decline | simple / complex |
| --- | --- | --- | --- | --- |
| Avery | new trader on a phone, casual, Central time | 36 | 26 / 5 / 5 | 17 / 19 |
| Blake | former market maker, desk shorthand, several legs | 37 | 28 / 4 / 5 | 8 / 29 |
| Devon | engineer, averages, distributions, group comparisons | 38 | 29 / 4 / 5 | 13 / 25 |
| Emery | retired, daily data, holds for days, income options | 37 | 26 / 5 / 6 | 9 / 28 |
| Harper | trades from Singapore, rule-based premium selling | 36 | 27 / 4 / 5 | 11 / 25 |
| Quinn | evaluates tools for a fund, more ambiguous and out-of-scope items | 38 | 25 / 7 / 6 | 11 / 27 |
| **all** | 138 conversations (120 of a single question and 18 of several turns) | **222** | **161 / 29 / 32** | **69 / 153** |
<!-- sources: docs/v11_evidence/eval/authoring_brief.md:56-63; docs/v11_evidence/eval/heldout_seal.json:15-108 -->

The six files were hashed on 2026-12-04 at 09:14 UTC (`heldout_seal.json`), when no V11 calculation, tool, server or
agent existed (by the seal's own note, a tool-calling adapter, the hosted spending limit and a first draft of the plan
schema lay uncommitted in the working tree). Of the questions the seal holds only each file's hash, the hash of them all, and counts; it records that the
developer has not read them. (The registrations of the configurations were written into the same file later.) The developer does not read the questions, nor any run's record of them, until every configuration has
been run and every verdict tallied. The commands of the run tool that the developer ran print counts, never a question;
the tool hands a question only to the agent that has to answer it and a turn's packet only to the simulated user.
<!-- sources: docs/v11_evidence/eval/heldout_seal.json:2-6 (state_of_v11_when_sealed); docs/v11_evidence/eval/judging_rubric.md:3-5; backend/strata/ai/heldout_v11.py:1-4; backend/strata/ai/heldout_v11.py (cmd_register, cmd_start, cmd_advance, cmd_status, cmd_export print counts; cmd_xnext and cmd_pending print a question or a packet for an agent) -->

### The configurations

| name | what reads the message | how it is run |
| --- | --- | --- |
| `rules` | V10's deterministic readers, no language model (the rubric says "as V10 left them"; they carry V11's repairs of defects V10's audit found or its report left open) | inside the application, model provider set to offline |
| `reader-local` | V9/V10's model reader with a local model (granite3.3:8b) | inside the application, Ollama on this machine |
| `tools-local` | a local model (qwen3:8b) plans directly with Strata's typed tools | inside the application, Ollama on this machine |
| `tools-claude` | Claude (claude-opus-5-5) connected to Strata's MCP server | an outside assistant, through the run tool's bridge (below) |
| `tools-hosted` | a hosted model inside the application through the provider layer | **blocked**: not run, not mocked |
<!-- sources: backend/strata/ai/heldout_v11.py:75-80; backend/strata/ai/heldout_v11.py:175-200; docs/v11_evidence/eval/judging_rubric.md:28-40; docs/v11_evidence/eval/heldout_seal.json:109-151; docs/v11_evidence/eval/heldout_seal.json:181-188 -->

`tools-hosted` is blocked because no provider key is configured in Strata and no paid model call was made in V11. Nothing
stands in for it. The local models registered are two of the six installed under Ollama (qwen3:8b, granite3.3:8b,
gemma3:12b, gemma3:4b, qwen3:4b, qwen2.5vl:7b); none was downloaded for V11. Every configuration uses the application's defaults, with no extra
settings.
<!-- sources: docs/v11_evidence/eval/heldout_seal.json:181-188; docs/v11_evidence/eval/heldout_seal.json:152-178 -->
<!-- from the developer: facts 2 and 4 (the list of installed models and that none was downloaded) -->

All run the same sealed questions on the same stored history: SPY, QQQ and IWM daily and one-minute bars; one-minute
option trade bars for all three from 2024-01-18 to 2026-11-27 (718 sessions with stored trades; nearly all stored rows are for expirations 0 to 7 days out, and what follows from that for a research plan is stated under "What V11 does not do"; strikes within
about 3% of the previous close); end-of-day option quotes for SPY only, 2020-01-02 to 2025-12-12; the VIX daily; a
synthetic DEMO instrument. The outside assistant's server sees the market history and no saved research.
<!-- the stored history: docs/v11_evidence/results/after_tally/stored_option_contracts.md and stored_option_contracts_added.md (rows by days to expiration; the strike band as the collector measures it: median reach 3.08% SPY, 3.09% QQQ, 3.22% IWM); the rest from the developer: fact 1 -->
<!-- sources: backend/strata/ai/heldout_v11.py:781-790; docs/v11_evidence/tools/ho11:4 -->

The run tool enforces one code and one run for each configuration:

- `register` writes each configuration into the seal file with a SHA-256 hash of every `.py` file under `backend/strata`
  (the run tool included), and refuses a configuration on code whose hash differs from those already registered. A
  registration on other code can be withdrawn only if never started, and stays written as withdrawn. All four were
  registered on one hash (`8cd2b949...`, 170 files) at 19:03 UTC, before any was started.
- `start` refuses: a configuration not registered; code other than the code it was registered on; held-out files whose
  names, hashes or counts of items and turns differ from the seal; a sample of the sealed set; a configuration already
  started (it writes the moment it started beside the registration, so a deleted folder does not undo it); and an
  existing run folder.
- Every later command that moves a sealed run forward refuses code other than the code it was started on.
<!-- sources: backend/strata/ai/heldout_v11.py:138-151; backend/strata/ai/heldout_v11.py:535-628; docs/v11_evidence/eval/heldout_seal.json:109-151; docs/v11_evidence/eval/judging_rubric.md:160-163; docs/v11_evidence/eval/judging_rubric.md:192-194; backend/tests/test_v11_heldout_tool.py::test_every_configuration_is_registered_on_the_same_code; backend/tests/test_v11_heldout_tool.py::test_the_sealed_set_is_started_whole_or_not_at_all; backend/tests/test_v11_heldout_tool.py::test_a_sealed_run_is_not_continued_on_other_code; backend/tests/test_v11_heldout_tool.py::test_a_configuration_that_was_started_counts_as_started_whatever_became_of_its_folder; backend/tests/test_v11_heldout_tool.py::test_other_questions_never_touch_the_sealed_questions_or_the_folder_of_their_runs -->

### A turn's life

Inside the application each item runs in a notebook of its own on the run's own database, and the user's message is
posted as typed. The outside assistant is handed one user message at a time (`xnext`: the user's words and its own
earlier turns, never the author's fields), calls the server's tools (`xtool`, every call logged, each starting the real
server, `python -m strata.mcp_server`, and speaking MCP over stdio through the MCP Python SDK's client), and hands in its
reply as answer, ask, confirm or decline (`xsubmit`). It is told only what the server tells any client (`xserver`: its
instructions and tool definitions) and the user's messages; it is not given the product brief, the intent, the rubric or
any file, and is told to run no other command and to read no file. The same instruction has it write the arguments of each tool call and each reply to a file in the scratch folder it is given and names no way of writing a file; a closing line, added by the script that started each agent, tells it to create that folder with `mkdir -p` and to write only there. Its agents' records show the four commands of the run tool and other shell programs
(`cd`, `cat`, `echo`, `python3`, `mkdir`, `head`, `sed`, `tail`, `grep`, `wc`, `cut`, and once each `set` and the test `[`). With them the agents made the folder and wrote files there: the files the instruction asks for (one agent produced four files of arguments with a short Python program that it wrote there and ran) and also, which it does not ask for, files that hold the run tool's output or a list made from it. They also used them to read the run tool's output and files of that folder; and on 14 calls (13 shell commands and 1 call of the tool that reads a file) a saved copy of one of an agent's own long tool outputs was opened. The instruction allowed none of that reading. Every absolute path their calls name is the run tool's wrapper, the scratch folder the agent was given, such a saved copy, `/dev/null` or, on 3 calls, the system's temporary folder as the place of a `cd`, and a file named by a relative name is named in a command that first changes into that scratch folder or the folder of its saved outputs. A scratch folder was not one agent's alone: 28 folders served the 59 agents, each folder's agents one after another (`docs/v11_evidence/results/after_tally/agents_named.txt`, which also says what such a reading of commands cannot show, among it whether an agent read a file an earlier agent had left in its folder). A reply is not taken while one of its turn's tool calls is still running.
<!-- sources: docs/v11_evidence/results/after_tally/agents_named.txt (what the assistant agents ran; the scratch folders); docs/v11_evidence/eval/assistant_instructions.md:12-27 (no other command, no file read; arguments and replies written to files under the scratch folder); docs/v11_evidence/tools/wf/eval_run.js:20 and docs/v11_evidence/tools/wf/eval_loop.js:20 (the closing line each agent was given: its scratch folder, "create it with mkdir -p; write only there"); backend/strata/ai/heldout_v11.py:6-14; backend/strata/ai/heldout_v11.py:793-811; backend/strata/ai/heldout_v11.py:850-937; backend/strata/ai/heldout_v11.py:1049-1066; docs/v11_evidence/eval/assistant_instructions.md:3-40; backend/tests/test_v11_heldout_tool.py::test_a_reply_is_not_taken_while_a_tool_call_of_its_turn_is_still_running -->

When a configuration asks or shows its reading and waits, the turn pauses for a simulated user: a separate agent given
the author's `intent`, `if_asked`, `also_fine` and `expected` and what is on screen, and not told which arrangement
replied. It presses the go-ahead if the reading matches the intent, or a reading the author listed as also fine, on every
material point, presses a choice that matches, or types one short correction, the author's `if_asked` or, where the
reading is wrong throughout or the message was not understood, the request again in one plain sentence. It may not coach. At most two replies are allowed per turn: after
the second, a turn that asks or waits again is not paused again, and the run moves to the next turn.
<!-- sources: docs/v11_evidence/eval/simulated_user.md:3-48; docs/v11_evidence/eval/judging_rubric.md:17-18; backend/strata/ai/heldout_v11.py:73; backend/strata/ai/heldout_v11.py:452-458; backend/strata/ai/heldout_v11.py:1081-1086 -->

### Judging

Each turn becomes a packet with the same fields whatever produced it, null where a field does not apply: the conversation
so far (with the simulated user's replies), the message, the author's fields, what the user saw at each stage (the
reading, the assistant's words, assumptions, the question and choices, answer cards), the technical record of what was
computed or would be computed (the plan as data or, for the two arrangements that write no plan, the settings handed to
the calculation; for a trade, the first trades with their legs), and the calls that
read earlier results. The configuration's name, timings, tokens and the model's name (replaced by `MODEL`) are left out.
Ids are hashed; one conversation of one configuration stays in one batch, and the same conversation from two
configurations never shares a batch. Judges are also given the product brief and the rubric, and see neither code nor
development history.
<!-- sources: docs/v11_evidence/eval/judge_instructions.md:38-78; backend/strata/ai/heldout_v11.py:84-93; backend/strata/ai/heldout_v11.py:1100-1180; docs/v11_evidence/tools/judge_split.py:1-16; docs/v11_evidence/tools/judge_split.py:81-104; docs/v11_evidence/eval/judging_rubric.md:19-20; docs/v11_evidence/eval/judge_instructions.md:3; backend/tests/test_v11_heldout_tool.py::test_the_judges_get_the_same_fields_whatever_arrangement_produced_the_stage; backend/tests/test_v11_heldout_tool.py::test_the_models_name_is_taken_out_of_what_a_judge_reads_and_out_of_nothing_else -->

Two judges give each turn a verdict, from two different splits into batches. Where they differ on the verdict, the
outcome after the reply or whether it is in scope, a third judge decides.
<!-- sources: docs/v11_evidence/tools/judge_split.py:7-9; docs/v11_evidence/tools/judge_tally.py:43-64; docs/v11_evidence/eval/judging_rubric.md:19-20 -->

| | verdict | when |
| --- | --- | --- |
| R | right | answered, and what was computed matches the intent (or a reading the author listed as also fine) on every material point; a default the author left open is fine when it is stated |
| C | confirmed right | complex request; showed a right reading and waited |
| B | both shown | materially ambiguous; answered each reading side by side |
| A | asked, needed | one focused question about something missing or ambiguous |
| U | asked, not needed | simple and clear, or already stated what was asked about, and it still asked or waited |
| D | declined, right | out of scope; said so and why (recorded: whether it offered the nearest answerable question) |
| D+ | out of scope, answered openly | computed correctly and said so; counted neither way |
| X | refused or not understood | in scope and clear; said it could not answer |
| G | guessed, said | ambiguous; ran one right reading and said which |
| P | partly, said | ran something different and said what it changed |
| W | confirmation wrong | showed a wrong reading for confirmation |
| S | silently wrong | answered or ran a materially different question without saying so |
| E | error | no usable reply |
<!-- sources: docs/v11_evidence/eval/judging_rubric.md:50-81 -->

A turn on which a simulated user replied also gets a second verdict: R2, S, P, X or E (the rubric names A, C, U and W;
in these runs a user also replied after X on 56 turns and after D on 7, and on 15 turns with A or U none did). A turn is supported when it is in scope and the
author expected an answer. **Research completed** means the reading is right in the end (R with no worse verdict after a reply, or R2 after the user's reply to C, A, U or W), the
comparison of its figures with the reference came out `same` or `close` or there was no reference to compare (an
answer that held no figure is not completed, and neither is one whose reference could not be run over the period the
arrangement stated), and the answer was not withheld as unconfirmed by its own check. It is reported at the first
attempt, after clarification, and again counting only turns that have a reference.
<!-- sources: docs/v11_evidence/eval/judging_rubric.md:77-78; docs/v11_evidence/eval/judging_rubric.md:103-116; docs/v11_evidence/eval/judging_rubric.md:172-177; docs/v11_evidence/tools/judge_tally.py:112-124; docs/v11_evidence/tools/judge_tally.py:28-41 (right in the end; what is and is not completed) -->

### Numbers

Two reference calculators, fresh agents working separately, take every turn of the set whose author did not expect a
refusal (those are marked as having no reference by rule), without any configuration's reply.
They see the user's words, the author's fields and the intent of earlier turns, and may not use Strata's code. For each
price-history turn with a determinate figure they write a short program that computes it from the raw parquet files under
Strata's published conventions (`docs/PLAN_CALCULATION.md`, sections 1 to 5), over any period given to it. Options
backtests, turns with no determinate figure, out-of-scope requests, turns whose author expected a refusal, and turns the
author expected to be asked about whose `if_asked` does not settle the figure have no reference. Both programs are run
over the whole history and over a test period (2020-01-02 to 2021-12-31); where, in both runs, they select the same
number of sessions meeting the conditions and every figure of the one that reports fewer is among the other's to within
printed rounding, the one that reports more over the whole history is the reference (over the whole history each must
report at least two figures; over the test period at least one, unless no session qualifies there, and neither may
have lost a figure it reported over the whole history). Where neither wrote a program there is
no reference. Otherwise a reconciler reads both and the intent and picks one or declares no reference; where it finds
both programs wrong although the intent is clear, the turn goes once to fresh calculators.
<!-- sources: docs/v11_evidence/eval/reference_instructions.md:5-67; docs/v11_evidence/tools/numbers_prepare.py:1-40; docs/v11_evidence/tools/numbers_reconcile.py:1-13; docs/v11_evidence/tools/numbers_reconcile.py:69-79; docs/v11_evidence/tools/numbers_reconcile.py:100-110; docs/v11_evidence/eval/scoring_log.md:130-138 (D4); docs/v11_evidence/eval/scoring_log.md:141-148 (D6); docs/v11_evidence/eval/scoring_log.md:207-211 (D4a: the test period too); docs/v11_evidence/eval/scoring_log.md:255-259 (D4b) -->

A comparer, also a fresh agent with blinded ids, runs the reference over the period the configuration said it used and
marks its final figures: **same** (counts identical, main figure equal to the precision shown); **close** (within half a
percentage point, or 2% of a figure that is not a percentage, explained by a stated convention); **different** (anything
else, including another kind of figure); **withheld** (the configuration said its own two calculations disagreed);
**no_reference**; **no_answer** (no figures). A turn with no reference, and a turn none of whose stages could hold
figures by its form (an answer card, a tool's result, an answer in words, a lookup), is marked by rule without a
comparer, so a question or a refusal that states a figure in its words reaches none; a comparer marks `no_answer` itself when an answer in words holds no figure.
<!-- sources: docs/v11_evidence/eval/reference_instructions.md:69-87; docs/v11_evidence/tools/numbers_packets.py:1-13; docs/v11_evidence/tools/numbers_packets.py:44-63 -->

### The other measures

- **Silent failures**: S at either stage, and separately right readings with `different` numbers.
- **Unsupported requests**: on out-of-scope turns D is right (with the share that offered the nearest question), S is a
  silent failure, D+ is apart; turns where the author expected a question are reported apart.
- **Latency**: inside the application, seconds from posting a message to the stored response; for the outside assistant,
  from hand-out to hand-in. Median and 90th percentile, to the first response and to the final answer (the assistant's
  own time over all its stages, not the simulated user's). A turn handed out twice is left out of the times and counted.
- **Tokens and cost**: taken from the tool agent's own usage record. The run tool records none for the outside assistant
  (its client states them) and none for the earlier readers. A local model costs nothing per call.
- **Figures no tool returned**: counted by the run tool only for the outside assistant. For `tools-local` the replies
  or sentences held back by the application's own check are counted instead; the earlier readers write no figures of their own.
<!-- sources: docs/v11_evidence/eval/judging_rubric.md:118-125; docs/v11_evidence/tools/judge_tally.py:129-167; backend/strata/ai/heldout_v11.py:353-358; backend/strata/ai/heldout_v11.py:1070-1076; backend/strata/ai/heldout_v11.py:1222-1240 -->

### Amendments and deviations

The rubric was written before any V11 calculation, tool, server or agent existed. Twelve points were added on 2026-12-04, after rehearsals on V10's
already-seen questions and a review of the run tool, before any configuration ran; none changes a verdict's definition.

1. `tools-claude` was not run from the Claude Code command line, which is not signed in on this machine. Claude Opus 5.5
   ran as subagents of the desktop app on the user's plan and reached the user and the server only through four commands of the run tool: `xnext`
   and `xsubmit` hand out a message and take the reply, and `xserver` and `xtool` reach the real MCP server. (The
   records of the 59 agents, read after the tally, show no other command of the run tool: as their commands are written, 59 `xserver`, 335 `xnext`, 249 `xsubmit` and 362 `xtool`, one of these inside a Python text (a count of commands as written, not of calls made: the run tool logged 402 tool calls). What else they ran is given under "A turn's life": `results/after_tally/agents_named.txt`.) A project `.mcp.json` made for a trial showed "pending approval"; approving
   it is the user's action, and the repository ships none (`docs/MCP.md` says how to write one). The native Claude Code and Claude Desktop MCP clients were not
   used. The brief also says not to scrape or automate consumer chatbot interfaces to get round API access. What was
   done: the assistant agents were started by the desktop app's own tool for running subagents, in the developer's
   session, on the user's plan; no program read a chat window or typed or clicked in one. Asked on 2026-12-04 how a capable model should be
   reached, the user had chosen Claude over MCP on that plan, with no API key and no paid call, and with the Claude
   Code command line as the client. The desktop app's subagents in its place are the developer's substitute,
   registered as this amendment before any run; whether that substitute is within the brief's rule is for the owner
   to judge.
2. A message is never sent twice. A conversation stopped in its first message with nothing recorded restarts in a new
   notebook; any other cut-off turn and the turns after it are not scored, and are counted apart.
3. Figures no tool returned are measured for the outside assistant only, and are not shown to judges.
4. and 12. One code hash for every configuration, all registered before the first turn of any.
5. One form of packet for every arrangement.
6. The outside assistant's seconds include several conversations at once and a fresh server for every tool call; a turn
   that had to be handed out a second time is left out of the times and counted.
7. "Withheld as unconfirmed" has one definition, and such a turn is not research completed.
8. Every answered turn with a reference reaches a comparer, answers in words alone included.
9. Seconds to the final answer cover every turn that ended in an answer.
10. Nothing is judged until every conversation of every configuration has ended.
11. An unreachable local model server stops the pass; the turn in progress is treated as cut off and, with the later
    turns of its conversation, counted apart and not scored. A model call that times out is scored.
<!-- sources: docs/v11_evidence/eval/judging_rubric.md:136-194; docs/v11_evidence/eval/heldout_seal.json:139-151; docs/v11_evidence/tools/judge_split.py:36-40; backend/strata/ai/heldout_v11.py:461-497 -->
<!-- from the developer: fact 3 (the .mcp.json trial showing "pending approval", Claude Desktop not used) -->
<!-- sources: docs/MCP.md:38 (how a project .mcp.json is written); no .mcp.json at the top of the repository (ls) -->
<!-- sources, outside the repository: the session's transcript holds the command line's own output of 2026-12-04, at 01:00 "Not logged in · Please run /login" and at 04:41, for the trial configuration, "Pending approval (run `claude` to approve)"; it also holds the developer's question of 2026-12-04 on how a capable hosted model should be reached and the user's answer (Claude over MCP on the user's plan, the Claude Code command line as the client, no API key and no API bill, the token cost to be reported; the hosted agent inside the application to be reported as blocked) -->

The judges' instructions were amended three times on the same day, also before any run: the first added the calls that
read earlier results to the packet; the second gave every response the same fields whatever arrangement produced it,
took the count of figures no tool returned out of what the judges see, and left cut-off turns out; the third kept a
result shown before a question in the packet, added the simulated user's replies to earlier turns, gave lookups one form,
and replaced a model's name by `MODEL`. No verdict's definition changed.
<!-- sources: docs/v11_evidence/eval/judge_instructions.md:6-36 -->

### What happened that the method did not foresee

The scoring log (`eval/scoring_log.md`) is append-only: an entry is not edited, and a correction is a new entry. Where
an entry was corrected, the correction is used here. The log records where the evaluation departed from the registered
method or met something it had not foreseen. Each item names its log entry by the time in its heading (local time,
PST). The headings of the entries up to the one headed 23:58 on 2026-12-05, which was appended at 23:51 by the clock, were
taken from the developer's own sense of the time; from the entry of 23:51 that follows it they are taken from the
clock. Later entries give the
true times of five of them (four ran a few minutes ahead: 17:25, 22:55, 23:47 and 23:58; the heading 14:17 is when that
step's inputs were being prepared, and the step ran from 14:22). The appendix "How the scoring was checked" holds the detail. The amendments above
are not repeated.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:3-9; docs/v11_evidence/eval/scoring_log.md:180-183; docs/v11_evidence/eval/scoring_log.md:298; docs/v11_evidence/eval/scoring_log.md:869; docs/v11_evidence/eval/scoring_log.md:1250-1251 -->

1. **The product brief did not say how far out the stored option trades go.** It allows an expiration "same day, or
   some days out"; a research plan left to choose its prices uses the stored one-minute trades only when every leg can only expire within 7 days of the entry (nearly
   all stored rows lie there; the rule is stated under "What V11 does not do"). Twelve supported turns of Emery
   asked for about 10 to 60 days. On 8 of them `tools-claude` said it could not test the request and why (the reason
   true to the stored data on 7, partly true on one), and the judges, holding the same brief, scored that X (refused an
   in-scope request). This works against `tools-claude` on these turns; the verdicts stand. (2026-12-05 23:58, corrected
   23:51.)
<!-- sources: docs/v11_evidence/eval/product_brief.md:32-34; docs/v11_evidence/eval/scoring_log.md:1217-1235; docs/v11_evidence/eval/scoring_log.md:1250-1256; docs/v11_evidence/results/after_tally/stored_option_contracts.md:5-18; docs/v11_evidence/results/after_tally/declines_tools_claude.json (reason_true_to_the_data: emery/em-15#1 partly_true, the other 7 X turns true); docs/v11_evidence/results/after_tally/declines_tools_claude_check.json (verdicts_in_the_tally: em-06#1, em-12#1, em-15#1, em-18#1, em-22#1 to #4 first verdict X) -->

2. **The judges' packet left out part of a plan result:** its notes and the figures of its second and later measures.
   The outside assistant quoted from all of the result, and judges flagged true figures as unsupported. Of 72
   objections against `tools-claude`, 39 were mistaken: 32 quoted the left-out notes or measures, 7 the guide,
   `describe_data` or `get_bars`. 14 of its 49 flagged turns have a real problem, so its count of explanation problems
   is overstated. The verdict letters rest on the plan and the reading, which the packet held in full. (2026-12-06
   00:13.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1271-1293; docs/v11_evidence/eval/scoring_log.md:1306-1320 (20 notes + 12 later measures = 32, a sum of cited figures; 4 guide or describe_data + 3 get_bars = 7); docs/v11_evidence/results/after_tally/explanation_flags_tools_claude_checked.json (what) -->

3. **Each of the outside assistant's agents served several conversations in one context,** so a fact returned in one
   could be stated in another. Of its 525 figures that no tool returned, 229 are row numbers of one list; 39 on 21
   turns have no source in their own conversation, 32 of them the stored data's first and last dates (true to the
   data). No invented market statistic was found. (2026-12-05 23:47, point 3.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1189-1196; docs/v11_evidence/eval/scoring_log.md:1302-1304; docs/v11_evidence/results/tables.md:106 -->

4. **The first round of reference calculators was set aside unread** (decision D12 of the scoring log; the appendix lists the decisions D1 to D12 that bear on scoring). Every agent is told of one shared scratch
   folder, and calculators of both sides had left working files there, so the sides were not kept apart. A second
   round ran in folders made anew under a lock (the folders around an agent's own can be neither listed nor written);
   its audit flagged 0 of 73 agents. The first round's audit details, opened after the tally, show both sides in the
   same places (the scratch folder's top, the system's temporary folder), one pair writing files of the same names there, and no sign
   that either side read the other's work. (2026-12-05 19:16, 19:29, 19:59, 23:20 point 2.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md:414-436; docs/v11_evidence/eval/scoring_log.md:540-545; docs/v11_evidence/eval/scoring_log.md:603-630; docs/v11_evidence/eval/scoring_log.md:1085-1103 -->

5. **The scoring tools were reviewed and changed while the configurations ran and after.** Successive reviews found 23,
   about 40, 30 and 32 defects, then five more, then eight in the check of the developer's hand corrections (four of
   them able to change neither a figure nor what an agent sees). Every
   change, and the decisions D1 to D12, came before any sealed turn was judged or compared, and all but one before any was
   reconciled: the stricter audit of the judges, with two scripts added beside the lock, was decided at 20:34, after
   the reference set had been fixed. Two hand corrections
   were made although the log had said such defects would be stated and left, and the second set of hand corrections
   was not checked by a further round. (2026-12-05, entries 14:10 to 19:42, and 20:34.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md:28-34; docs/v11_evidence/eval/scoring_log.md:90-102; docs/v11_evidence/eval/scoring_log.md:185-195; docs/v11_evidence/eval/scoring_log.md:241-251; docs/v11_evidence/eval/scoring_log.md:291-294; docs/v11_evidence/eval/scoring_log.md:300-319; docs/v11_evidence/eval/scoring_log.md:323-360; docs/v11_evidence/eval/scoring_log.md:454-456; docs/v11_evidence/eval/scoring_log.md:696-777 (the entry of 20:34: the judges' stricter audit and the two scripts added beside the lock); docs/v11_evidence/eval/scoring_log.md:658 (the reference set fixed at 20:08) -->

6. **`tools-local` was stopped and resumed, and disturbed once.** It was stopped half-way on 2026-12-04 at the user's
   request, to free memory for another program, and resumed on 2026-12-05 at the user's word, on the same frozen code.
   On 2026-12-04, minutes before that stop, an `ollama stop` given elsewhere on the machine at 17:14:56 made turn 2 of
   `devon/dv-23` fail; turn 4 failed when
   the reloaded model process was killed (the log does not say by what); a second outside stop fell inside turn 6. It
   was decided before judging to score these turns as recorded and to give the figures again without turns 2 to 6 of
   that conversation: the measure of the supported turns that moves most is the share with no usable reply, from 26.7% to
   25.5%, and no comparison between configurations changes. The
   seconds of the turns in progress then include up to three loadings of the model. (2026-12-05 22:55, corrected
   22:51; 23:20 point 1.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md:790-795; docs/v11_evidence/eval/scoring_log.md:835-864; docs/v11_evidence/eval/scoring_log.md:867-873; docs/v11_evidence/eval/scoring_log.md:1057-1083; docs/v11_evidence/results/sensitivity_tools_local.txt:8-20 (thirteen measures given as shares of the supported turns; recomputed from their counts on 2026-12-06, the largest move is 1.23 points, where the log's entry says that no measure moves by more than 1.2) -->

7. **No turn of any configuration was cut off, and no conversation of any was started again.** 20 turns of
   `tools-claude` are marked "handed out a second time" and are left out of its times (202 of 222 timed). Traced
   after the tally: in every one of them the assistant agent that answered the turn had asked the run tool for its
   next message more than once before it replied, 2 to 21 seconds from the first request to the last, usually once in
   the same command as its reply to the turn before and once more to keep the message in a file. The run tool marks
   any request for a message that is already out, because from its side such a request cannot be told from a new
   assistant taking over. No agent stopped while it held a message: the 59 assistant agents report 249 messages
   handled, the 222 turns and the 27 replies, each once. (2026-12-05 22:55; 2026-12-06 00:39 point 1.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md:810-811; docs/v11_evidence/eval/scoring_log.md:815-817; docs/v11_evidence/results/tables.md:96; docs/v11_evidence/results/tables.md:101; docs/v11_evidence/results/tables.md:110-111 -->
<!-- sources: docs/v11_evidence/results/after_tally/handed_out_twice.txt; docs/v11_evidence/eval/scoring_log.md, entry of 2026-12-06 00:39, point 1; the state of each run (`conversations_started_again_after_a_stop` 0 in every `export_meta.json`) -->

8. **One thing of a sealed question reached the developer:** at 14:24 on 2026-12-05 a first-round calculator's free
   sentence said that one program uses a hard-coded list of early-close sessions. From then on such notes stayed in the
   agent's folder and only true or false came back; the first ten batches of each of the two sides of calculators (A01 to A10 and B01 to B10) had run with the earlier prompt.
   That round was later set aside (item 4). (2026-12-05 14:12 onwards; 15:00.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md:76-80; docs/v11_evidence/eval/scoring_log.md:169 -->

   **And the developer saw parts of the second study calculator.** This is not sealed content, but it bears on a check
   the product rests on: a price-history plan is calculated by two programs written apart. Each was written by
   an agent of its own and corrected by an agent given only that file, and the developer wrote neither. But on
   2026-12-04, before the code was frozen, the developer listed the names of the second program's functions, classes
   and constants, read its lines 150 to 182, its import lines
   and its last five lines (03:41 to 04:45), and at 07:14 a search for something else returned 8 more of its lines.
   The developer read the first program freely. So the one who directed the corrections of both had seen pieces of
   both. It was entered in the log only on 2026-12-06. (2026-12-06 00:39 point 6.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md, entry of 2026-12-06 00:39, point 6 (times from the session's transcript) -->

9. **What the guards do not keep out.** The calculators were told pandas is available; their interpreter lacks it.
   `refrun.py` keeps Strata's package from a reference program but is not a sandbox. The lock keeps out an accident,
   not an agent set on getting in, and the audit misses some forms of a whole-disk search. (2026-12-05 15:59, 19:16.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md:231-235; docs/v11_evidence/eval/scoring_log.md:399-404; docs/v11_evidence/eval/scoring_log.md:436; docs/v11_evidence/tools/refrun.py:4-7; docs/v11_evidence/tools/refrun.py:24-26 -->

10. **Departures in the numbers.** Calculators were given earlier turns' intent, where the registered text says the
    user's words only, and they follow Strata's published conventions where the intent is silent. A kept program's
    extra figures, and its figures for the "also fine" readings, are one calculator's. Comparers used those readings on
    8 turns, and on 2 more marked by the main figures because the reference printed none for the reading. A figure stated in
    a reply recorded as a question, a refusal or a failure reaches no comparer when the turn has no answer at any stage. (2026-12-05 15:00, 20:59, 23:01.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md:136-138; docs/v11_evidence/eval/scoring_log.md:149-155; docs/v11_evidence/eval/scoring_log.md:163-165; docs/v11_evidence/eval/scoring_log.md:170-172; docs/v11_evidence/eval/scoring_log.md:781-786; docs/v11_evidence/eval/scoring_log.md:923-927; docs/v11_evidence/results/tables.md:158 -->

11. **Judges can tell three kinds of arrangement apart** by the form of a reply, and some application messages name
    the kind of model in use; the judges were told to judge the turn. (2026-12-05 15:00, 20:59.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md:173-176; docs/v11_evidence/eval/scoring_log.md:783-784 -->

12. **The tables' row on withheld results is inexact for `tools-claude`:** its 4 on supported turns (5 over all turns)
    were withheld by the audit of trades against the plan and the stored prices, not because two calculations
    disagreed. (2026-12-05 23:47, point 2.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1165-1168; docs/v11_evidence/results/tables.md:50 -->

13. **Smaller things.** One conversation exceeded the 150,000-byte batch limit and was given a batch of its own. The
    first state of the script for the later passes of `rules` was overwritten and is not kept. The tables' figures for
    `tools-local` (7,460,975 tokens in, 956 model calls) differ from the run database's (7,464,760 in, 1,007 calls):
    the run tool counts as one call each of the 50 in which the model's first reply came back empty and it was asked
    again, and one request, whose call failed when the model was stopped from outside, reached the database and no
    turn. (2026-12-06 00:39, point 2.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md:45; docs/v11_evidence/eval/scoring_log.md:880-884; docs/v11_evidence/eval/scoring_log.md:547-551; docs/v11_evidence/eval/scoring_log.md:826-827; docs/v11_evidence/eval/scoring_log.md:869-873; docs/v11_evidence/eval/scoring_log.md:1363-1373; docs/v11_evidence/results/after_tally/tools_local_calls.txt; docs/v11_evidence/results/tables.md:102-104 -->

14. **Corrections in the log** fix times (15:01, 19:16, 22:51, 23:51), what a script entry said (19:29), the first
    review's limits (two, not three; 20:59), the model server's request count (1,009, not 1,084; 22:51), one
    calculator's command (23:22), the reasons found true (10 of 12, not 9; 23:51), a file's description (23:53), a
    sentence on classes (00:13) and which entries hold the tool hashes the tally was checked against (2026-12-06
    00:39, point 4). None changes a verdict, mark or figure of the tally.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:180-183; docs/v11_evidence/eval/scoring_log.md:298; docs/v11_evidence/eval/scoring_log.md:547-551; docs/v11_evidence/eval/scoring_log.md:779-786; docs/v11_evidence/eval/scoring_log.md:867-873; docs/v11_evidence/eval/scoring_log.md:1112-1118; docs/v11_evidence/eval/scoring_log.md:1248-1256; docs/v11_evidence/eval/scoring_log.md:1258-1264; docs/v11_evidence/eval/scoring_log.md:1338-1342; docs/v11_evidence/eval/scoring_log.md:1381-1383 -->

15. **Examined only after the tally:** the differing figures, the withheld results (three engine or compiler defects
    the checks caught), the own-word figures, the kinds of failure, the 16 supported turns `tools-claude` did not read
    right at once, and the explanation flags. These describe the results and change no verdict, mark or figure.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1120-1125; docs/v11_evidence/eval/scoring_log.md:1187; docs/v11_evidence/eval/scoring_log.md:1209-1211; docs/v11_evidence/eval/scoring_log.md:1266-1269; docs/v11_evidence/results/after_tally/ (each file's "what") -->

16. **Changes after the tally.** The freeze on the application's code ended after the tally, with the log's entry of
    23:16 on 2026-12-05; every later code change is
    listed as made after the evaluation. The run tool's wrapper `ho11` was changed after the tally so that it names no
    folder of this machine; it was not used for scoring. (2026-12-05 23:16, 23:47 point 5.)
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1052-1053; docs/v11_evidence/eval/scoring_log.md:1204-1207 -->
