### What was not grown

The brief's first instruction was to stop expanding the custom language parser. Measured against the last commit before
V11 (each file of that commit compared with the copy that was evaluated), eight of the files that read English in V9 and
V10 were changed (the other readers of that path, among them `agent_v5.py`, `nl_graph.py`, `nl_experiment.py`,
`nl_stateful.py`, `planner_form.py`, `model_reader.py` and `semantics.py`, were not), as follows: `agent.py` +40/-12,
`agent_v8.py` +70/-6, `converse.py` +8/-1, `draft.py` +64/-8, `explain.py` +12/-3, `intent.py` +10/-1, `nl_rules.py`
+3/-1, `research.py` +18/-3: 225 lines added and 35 removed in all. Most of those changes repair defects that
V10's independent audit found or that V10's report had left open (the section on the audit lists both kinds). The
others belong to V11 itself: `agent.py` hands a message to the new agent when the setting says so and lets only one
request at a time, for a notebook, turn a finished run into a result, and `agent_v8.py` withholds an answer whose second calculation
disagrees. Nine uses of regular expressions were added on that path, seven of them for the two defects left open: five in `draft.py` (two patterns and three searches in one function) that decide what "risk" is measured
at, so that a size is no longer moved to the stop without the user's words; two for "list those days", one in
`agent_v8.py` that reads how many days are asked for and one in `research.py` that replaces a looser expression that
was there; and two clean-ups of text in `answer.py`, where an answer is worded. No reader for a new kind of question
was written. `answer.py`, which words an answer and now withholds one
whose second calculation disagrees, gained 374 lines and lost 52.

These are counts of the code as it was evaluated. The corrections made after the evaluation touched two of the eight
files, `agent.py` and `research.py`, and also `answer.py` and one reader that had not been changed until then, `agent_v5.py`: against the same commit the code
as it is now (`git diff HEAD --numstat`) shows +57/-15 for `agent.py`, +20/-4 for `research.py`, +439/-57 for
`answer.py` and +18/-5 for `agent_v5.py`. They add no regular expression to any of the four.

The rest of V11 decides nothing from the words of a request. Most of it is new files: the plan and its tools (`strata/plan/`, 17 files), the agent
that drives a model through them (`ai/toolagent.py`, `ai/toolchat.py`), the plan routes (`api/plan_api.py`), the MCP
server (`mcp_server.py`) and the evaluation run tool (`ai/heldout_v11.py`): about 14,600 lines as evaluated, 15,392
with the changes made after the evaluation. The rest is changes to files that were there: as evaluated, 19 besides the
eight readers and `answer.py` (five files of the engine, seven of the older research modules, three of the API,
`ai/llm.py`, `ai/evalset_v9.py`, `cli.py` and `config.py`), which makes 28 changed files of the 148 of the last commit,
with 1,214 lines added and 178 removed; none of the 19 gained a regular expression. With the corrections made after
the evaluation, 38 files are changed, with 1,902 lines added and 277 removed. The agent's eleven
patterns find numbers, dates and clock times in the MODEL's reply, to check each against what the tools returned or
the user wrote; in the user's message they only collect the numbers, dates and times it states, so that the model may
repeat them (two further uses split a reply into sentences and test a note for a digit). None of them decides what a
request asks. Whether the user agreed to a waiting plan, which of two readings was meant, and what a follow-up refers
to are decided by the model, through a tool call, and checked by the tools as a plan. (One exception, described with
the routing: after a switch of the setting to the rules, the older path's test for a plain yes runs a plan of the
agent that still waits, exactly as shown.)
<!-- sources: what the changes are for: the added lines of the same comparisons (ai/agent.py: the hand-over to strata.ai.toolagent in post(), the lock around finalize; ai/agent_v8.py: ANS.withhold; the comments "V11 (audit, ...)" on the repairs); the agent's patterns and where they are applied: backend/strata/ai/toolagent.py:184-201 (eleven compiled patterns), :871 (the user's words added to what may be said), :1440 and :1562 (the two further uses); the exception: backend/strata/ai/agent.py (post(): a waiting plan of the tool agent and intent.go_ahead); the evaluated counts: each file at the last commit (git show HEAD:backend/strata/ai/<file>) compared with the frozen copy of the same file by git diff --no-index --numstat (225 added and 35 removed over the eight files; answer.py +374/-52); the nine uses: the added lines of those comparisons that call re.compile, re.search, re.finditer or re.sub (draft.py 5, agent_v8.py 1, research.py 1 added and 1 removed, answer.py 2; none in the other files); the changed files that were there: every file of git ls-tree -r HEAD backend/strata compared with the frozen copy the same way (28 of 148 differ: +1,214/-178), and git diff HEAD --numstat -- backend/strata for the code as it is now (38 files, +1,902/-277); the counts now: git diff HEAD --numstat -- backend/strata/ai; the size of the new files: wc -l over backend/strata/plan/*.py (17 files), ai/toolagent.py, ai/toolchat.py, api/plan_api.py, mcp_server.py and ai/heldout_v11.py (14,569 lines in the frozen copy, 15,392 now); no pattern added after the evaluation: docs/v11_evidence/post_evaluation/changes.diff (ai/agent.py, ai/research.py, ai/answer.py) -->
