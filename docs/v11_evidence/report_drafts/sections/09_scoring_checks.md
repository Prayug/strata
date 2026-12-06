## How the scoring was checked

The four configurations (`rules`, `reader-local`, `tools-local`, `tools-claude`) answer the same sealed questions.
Agents and small programs then score what they did. This section says how that scoring machinery was checked and
guarded before it touched sealed answers, what was decided, what happened when it was used, and what it does not
cover. The record is the scoring log,
`docs/v11_evidence/eval/scoring_log.md`. Its entries are not edited; a correction is a new entry, and where one changes
an earlier one, the later one is given here.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1-9; docs/v11_evidence/tools/SCORING_ORDER.md:26 -->

Some terms. A turn is one message a user typed and what the configuration did with it. Two reference calculators work out, apart, each
question whose author did not expect a refusal (190 of the 222 turns; the other 32 go to no calculator). They work from
the price files, the reference instructions and the tool's published data conventions, which they follow where the
author's intent is silent, and write a program (a reference program) or a note that no determinate
figure exists. They are side A and side B; each side gets the turns in a different split into batches. Where the sides
differ, a reconciler decides which program, if either, follows the author's intent. A comparer sets a configuration's figures
beside the reference program's and gives a mark. Two judges give every turn a verdict, in two different splits (the
letters A and B); a third (letter C) decides where they differ. Each agent works in a folder of its own; the folders of
one side, role or letter lie under one parent folder, its inbox root (a root). The tally turns verdicts and marks into
figures.
<!-- sources: docs/v11_evidence/eval/judge_instructions.md:38-46; docs/v11_evidence/eval/scoring_log.md:24-26, 43-58, 141-146, 650; docs/v11_evidence/tools/SCORING_ORDER.md:20, 44-47, 108-163; docs/v11_evidence/tools/judge_split.py:1-12; docs/v11_evidence/tools/agents_audit.py:32-35; docs/v11_evidence/tools/independent_tally/README.md:3-4 -->

Where this appendix gives the tokens of a run of agents as one number ("subagent tokens", or tokens beside a count of
agents), it is the figure the desktop application reports when the run ends: the size of each agent's conversation at
its last reply, summed over the agents. For the runs of the scoring tools' reviews, the trials and the reference set,
whose reports the log did not record, it is that same sum made afterwards from the agents' own records. It is not what
the models processed, which is many times more and mostly read from cache. The report gives the whole under "What the work took",
and `docs/v11_evidence/post_evaluation/session_tokens.md` shows the two measures side by side and lists those
runs.
<!-- sources: docs/v11_evidence/post_evaluation/session_tokens.md (the last part, and the table of the runs whose tokens the appendix gives) -->

When a configuration asked a question or waited for a go-ahead, a simulated user replied, at most twice. A packet is
what a judge is given of one turn: the conversation so far, the message, what its author meant, what the configuration
showed and what its technical record says was computed. A judge's verdict is a letter of the rubric: R right, C
confirmed right (a complex request, the right reading shown and a go-ahead awaited), A a needed question, U a question
not needed, W a wrong reading shown for confirmation, P partly done and said so, S silently wrong, X refused or not
understood, E no usable reply, and a few more. `after_reply` gives the outcome after the simulated user's replies (R2
when it then ended on the right reading), or "none". A turn counts as research completed when its reading is right in
the end, its numbers mark is same, close or no reference, and the result was not withheld. The test period is
2020-01-02 to 2021-12-31: every reference program is also run over it. The order is the written list of the scoring's
steps with their exact commands (`docs/v11_evidence/tools/SCORING_ORDER.md`). The audit is a program
(`agents_audit.py`) that reads every agent's record of its tool calls and classes every path the agent named by where
it points; it prints counts and labels.
<!-- sources: docs/v11_evidence/eval/judge_instructions.md:38-46, 75-76, 84-91, 118-119; docs/v11_evidence/eval/judging_rubric.md:59-70; docs/v11_evidence/tools/judge_tally.py:27-29; docs/v11_evidence/tools/numbers_reconcile.py:26-28; docs/v11_evidence/tools/SCORING_ORDER.md:1-9; docs/v11_evidence/tools/agents_audit.py:1-7; docs/v11_evidence/eval/scoring_log.md:442-449 -->

Every scoring agent (calculators, reconcilers, comparers, judges, and the reviewers, fixers and checkers of the tools)
is a Claude Opus 5.5 subagent started from the developer's session by the desktop app's workflow tool. A run is one
launch of a workflow script. The harness keeps a record of every tool call of every agent; the audit reads those records.
<!-- from the developer -->

### Why it was checked, and what "before" means

The tools decide which turns are counted, and how. The first reviewers looked for turns lost or miscounted, and for what
the judges, the calculators and the developer could see. The developer opens no packet, reference program, note,
batch or verdict of the run before the tally has printed; every tool up to then prints counts, batch names and reasons
of form only.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:7-9, 30-33 -->

Anything of a sealed turn that reaches the developer all the same is entered in the log when it happens. One such
thing is entered. At 14:24 on 2026-12-05, a first-round calculator's free "trouble" sentence came back through the
workflow and told the developer that one program, named by its id, uses a hard-coded list of early-close sessions.
That is something of one sealed question. Nothing else was seen. From the next batches on, such a note stays in the
agent's folder (`trouble.txt`) and only true or false comes back; the last sentence of the prompt was changed for that
and nothing else. No calculator reported trouble after 14:24. That round was later set aside unread (D12, below).
<!-- sources: docs/v11_evidence/eval/scoring_log.md:7-9, 24-26, 63-65, 76-80, 85, 142-146, 632-634, 684, 783-785; docs/v11_evidence/tools/wf/README.md:13-14 -->

Fixed first: the code under evaluation (170 files, sha256 `8cd2b949dba5d42b...`), registered for all four
configurations on 2026-12-04 at 11:03:26, before any turn was run; the registered documents (rubric with amendments 1
to 12, judges' instructions, reference instructions, product brief, the tool's data conventions), hashed; the first
four are unchanged since, and the data conventions (`docs/PLAN_CALCULATION.md`, registered as 67a69251a91cee8f) were
changed twice after the evaluation: with the corrections to a withheld result (the paragraph on what a withheld study's record holds), and again when this report's
facts were checked (which instruments the document names); both changes are in
`docs/v11_evidence/post_evaluation/changes.diff`, which gives the registered text back when applied in reverse. The scoring log's first entry is the calculators' batches, written at 11:57 on 2026-12-04 (222 turns, 190 to the calculators, 32 with no reference
because the author expected a refusal).
<!-- sources: docs/v11_evidence/eval/scoring_log.md:11-18, 22-26; shasum -a 256 of the five documents (2026-12-06); docs/v11_evidence/post_evaluation/changed_files.md (docs/PLAN_CALCULATION.md) -->

While the second review ran (14:22 to 14:33), the only steps taken on the run were the calculators' batches, their
folders and the first round of calculators, which was at work from 14:12 to 14:35. All three read questions only. From 17:25 to 22:55 the entries that record a step say
that nothing sealed has been judged or compared and that no figure of any configuration has been printed; those up to
19:42 also say that nothing has been reconciled, and those of 23:01 to 23:11 that no verdict, mark or figure has been
printed or read. The reference set was fixed at 20:08 on 2026-12-05. The split for the judges was made at 22:50 that
evening, once the last configuration had ended; the judges and the comparers began at 22:51, and the tally was
printed at 23:10 (below).
<!-- sources: docs/v11_evidence/eval/scoring_log.md:73-83, 98-102, 182-183, 194-195, 250-251, 454-456, 509-510, 553-554, 601, 642-643, 655-656, 678-694, 776-777, 865, 880, 929, 959, 989, 994 -->

### The reviews and corrections of the scoring tools

| step | when (2026-12-05 unless given) | who | found | answered by |
|---|---|---|---|---|
| first review | 2026-12-04 afternoon to 2026-12-05 14:10 | two agents who each wrote a tally; two reviewers | 23 defects (4 high, 14 medium, 5 low) | 21 by a change to a tool, two by a stated limit (the log's entry on that review said three; its entry of 2026-12-05 20:59 corrects the count) |
| second review | 14:22 to 14:33 | seven fresh reviewers, on copies and practice roots | 69 findings (9 high, 30 medium, 30 low), about 40 distinct | the decisions D1 to D8 (listed below under "The decisions that bear on scoring"); first round of corrections |
| first round of corrections | 14:59 to 15:45 | five fixers; one ran the whole order twice (27 of 27 steps as expected); four checkers | 30 new defects (3 high, 10 medium, 17 low) | decisions of 15:59; second round |
| second round | 16:01 to 17:10 | five owners; one ran the order twice; four checkers | of 48 items, 39 fixed when run, 8 in part, 1 stated; 30 further defects (5 medium, 25 low) and 2 left by the one who ran the order | decisions of 17:25; third round |
| third round | 17:24 to 18:30 | five owners (tests that fail before and pass after); one ran the order three times (63 commands, 57 checks, identical each time); four checkers | of 35 checks, 30 fixed, 2 in part, 3 stated; four things the round broke and one older defect | first set by hand |
| first set by hand | 18:31 to 18:45 | the developer | | four corrections, three prompt changes |
| its check | 18:47 to 18:56 | four fresh agents | two gaps that could change a figure, a search form the audit missed, notes that still lost a bound, four things that change neither a figure nor what an agent sees | second set by hand |
| second set by hand | 19:02 to 19:10 | the developer | | not given to further checkers |
<!-- sources: docs/v11_evidence/eval/scoring_log.md:28-39, 90-96, 182-183, 185-195, 241-251, 296-360; docs/v11_evidence/scoring_review/round1_findings.json (severity); docs/v11_evidence/scoring_review/round4_dispositions.json (after_the_round_by_hand) -->
<!-- settled: docs/v11_evidence/eval/scoring_log.md:779-786 (two: blinding-2, blinding-11) -->

The second review and the three rounds of corrections worked on copies of the tools. The entries of the first and
third rounds add that this was outside the repository and without access to the sealed run. The three high defects of the first round of corrections were these: a reconciler's decision was tied to a side, not
to the program it had read, so a program replaced afterwards could become the reference unread (answered by D6c); and
the cross-check of the tally accepted, on the tally's own word, any count of flagged explanations and any turn marked
"the reference failed". None of these tools had yet been used on the sealed run. In the second round the agent who ran
the order also changed two things that no decision named: the tool that collects the comparers' files keeps its record
when one batch fails, and the tool that collects the judges' files no longer reports a faulty line as a missing one.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:92-93, 187-195, 214-216, 243-247, 300-301 -->

**The two tallies written separately.** Two agents each wrote a tally from the registered documents and a list of
figure names, without sight of the registered tally (`judge_tally.py`) or of each other. A third wrote a generator of
made-up runs holding every combination the rubric names. The three were compared figure by figure on two such runs
(about 5,900 figures each) and two small practice runs; where they differed, the registered tally was corrected or the
rubric left a choice, which each program's notes record. `tally_crosscheck.py` repeats this on any run: it rebuilds
every row and summary key from the run's own files, then accepts a difference only when it is exactly what one of ten
documented choices gives. It runs after the sealed tally, and the report's tables are used only when it exits 0. The two
programs predate the second review's decisions, so D1, D2 and D8 with D8a are among those choices.
<!-- sources: docs/v11_evidence/tools/independent_tally/README.md:3-37; docs/v11_evidence/tools/tally_crosscheck.py:1-8, 41-82; docs/v11_evidence/tools/SCORING_ORDER.md:166-169 -->

The first review also added nine rules of procedure (own folders, batch size, reply form, the runner, the test period,
skipped turns, a comparer's "no reference", the third split, the cross-check). None changes a verdict's or a mark's
definition. D2 later replaced rule 7, and D3 changed rule 3.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:41-59, 116-129 -->

**The corrections by hand.** The third round broke four things: a `REFERENCE FAILED` note (what a comparer writes, with
the bounds it used, when the reference program cannot be run over the period a configuration stated) with spaced dashes was read
with one bound; D3c refused an honest second judge where half the turns had not been reached; the audit flagged the
harmless `grep -v /`; the comparer's prompt missed one fault of form. An older defect remained: what a reconciler or
comparer left in its folder stayed for the next agent. The log had said that what could change neither a figure nor
what a person or an agent sees of a sealed turn would be stated, not corrected. The second and third items are of that
kind and were corrected all the same, as two recorded departures: the first would stop the judging midway, the second would leave an honest agent
flagged until after the tally. The developer wrote the first set itself, after reading the collecting and reconciling
tools in full, and reran every suite and the whole order.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:291-294, 300-331 -->

Four fresh agents checked that set by running the same inputs through the tools before and after it. On what they
found the developer made a second set and ran each correction against its checker's own cases, then every suite and the
whole order: all outputs as before, but one test case that a decision of 19:16 changes on purpose. On the checkers'
cases: an honest second judge is taken and every copy of a set-aside file refused; the seven search forms are flagged
again, and one more that no version had caught; of the checker's 22 spellings of a note that lost a bound, 17 are now
faults of form and five are not; none of its 10 ordinary notes is. The second set was not given to further checkers;
the log states this as a limit.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:333-360, 353-357; docs/v11_evidence/scoring_review/round4_dispositions.json (second_set.checked_by_agents) -->

**Installed.** The corrected tools went in at 19:26 on 2026-12-05. The log gives the first 16 characters of the sha256
of the 14 corrected tools (12 changed and two new: `agents_audit.py`, and `refcheck.py`, which holds what the scoring tools share when they run a reference program, among it the rule by which two calculators' figures count as the same) and of the unchanged ones, among them the two separate tallies (`w1_tally.py` bc198497d5edae70,
`w2_tally.py` 1a024fd4b9f40cea). The tools as they were before are kept in
`docs/v11_evidence/scoring_review/tools_before_corrections.tgz` (6251db7248d386fa); every version of the two scoring
workflow scripts is in `docs/v11_evidence/tools/wf/`; every round's findings and decisions are in
`docs/v11_evidence/scoring_review/`.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:458-484, 547-551; docs/v11_evidence/tools/wf/README.md:1-22 -->

Subagent tokens, counted from the agents' own records in the way the application counts them: the second review 1.20
million, the three rounds of corrections 2.21, 2.25 and 2.28 million, the check of the first set by hand 0.61 million.
Those of the first review are not stated.
<!-- sources: docs/v11_evidence/post_evaluation/session_tokens.md (the table of the runs whose tokens the appendix gives) -->

### The decisions that bear on scoring

Each was entered before any verdict or mark existed, when no configuration's answer had been read, and applies to every
configuration alike.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:106-111, 197, 253, 362 -->

| decision | what it decides |
|---|---|
| D1 | Right in the end: R then none or R2, or C, A, U, W then R2. R then S, P, X or E is not completed. |
| D2 | A reference that fails over the configuration's stated period, verified by the tool: counted apart, not completed, still a turn with a reference. If it runs, a fresh comparer. |
| D2a | Bounds taken as given. Final form: only `--start YYYY-MM-DD` and `--end YYYY-MM-DD` are read; a bound written with another kind of dash or with one hyphen, or with its dashes set apart from the word, a bound given again in the explanation, and, in a note with fewer than two bounds, a date written YYYY-MM-DD or YYYY/MM/DD anywhere in it, are faults of form. A date written in another shape (2021-6-30, 30/06/2021) is still not seen: a stated limit. |
| D2b | Before a failure is accepted, the program must still run over the test period; if not, the tool stops. |
| D2c | A run over 600 seconds is tried again, then stops the tool; it is repeated on a quiet machine, and only if it runs out of time again does the program count as not running. Any other failed run is tried once more. |
| D3 | `after_reply` is "none" exactly where no simulated user replied. A file with only that fault goes to a fresh judge once; the same faults twice, the second file is taken. The tool decides this by comparing the two files; the developer no longer accepts a batch by a flag. |
| D3a | `after_reply` is "none" only when absent, null or empty. |
| D3b | Before a fresh judge is sent, what the earlier one left besides its verdict file is moved out. Since 19:16, whenever a reconciler's or comparer's folder is collected, what it left besides its own file and `trouble.txt` is moved out unopened. |
| D3c | A file is not a fresh judge's when it equals a set-aside one, or when the same `why` stands on at least half, and at least three, of the turns both files cover. |
| D3d | Turns on which both files carry the fixed sentence for a turn not reached are left out of that comparison but count toward its three; at least one other `why` must be the same. |
| D4 | "The same figures": equal session counts, at least two figures, whole numbers exact, decimals to their printed rounding. The program with more figures is kept. |
| D4a | They must agree over the test period too, or a reconciler decides. |
| D4b | Over the test period, where sessions meet the conditions, each prints a figure, and none prints a non-number where it printed a number over the whole history. |
| D4c | A program that breaks over the period has left the intent; where neither can give a figure, either may be named. |
| D5 | A reference runs with the period 2020-01-02 to 2021-12-31 and does not ignore it. |
| D5a | It ignores it when it reports as many sessions with the period as without, and more than the period's weekdays. |
| D6 | One second round by fresh calculators per turn and cause: a program that failed, was refused, does not run with the period or ignores it, or a reconciler's BOTH WRONG (both programs wrong although the intent is clear). BOTH WRONG again: no reference. |
| D6c | A reconciler's decision holds only for the two files (by sha256) it was made on. |
| D7 | An answer that follows an author's "also fine" reading is compared with that reading's figures, and the comparer says so. Where the program prints no figures for that reading, the comparer marks by the main figures and says so. Both kinds of turn are counted and the marks stand. The registered text for the comparers does not mention these readings; this is a rule of procedure. |
| D8 | In `explanation_problem`, at most four words, the first a word for "none" and the others from a short list (found, noted, problem, issue, here and a few more), are not a flag. |
| D8a | A field absent, null, empty, or with no letter and no digit, is no problem. |
| D9 | With more than one period in an answer, the comparer takes the main figure's and says so. |
| D10 | Judges' letters run one after the other; folders and roots have random names. |
| D11 | A turn a judge could not read gets no line; a fresh judge does the batch. |
| D11a | The second time, the tool stops and the case is decided in the log. |
| D12 | The first round of calculators is set aside unread and redone under the conditions below. |
| entry of 22:55 (the disturbed turns of `tools-local`) | The two turns that failed when the model stopped during the run (the first by an `ollama stop` from outside the session; of the second the server's log does not say whose signal killed the model) are scored as the run recorded them. After the tally, the figures of `tools-local` are given a second time with those turns and every later turn of their conversation left out, beside the registered figures, as a check. The report states the disturbance and that the seconds of the turns then in progress include up to three loadings of the model. |
<!-- sources: docs/v11_evidence/eval/scoring_log.md:112-159, 199-222, 255-276, 364-383, 423-452, 853-863; docs/v11_evidence/tools/judge_inbox.py:71-80, 110 -->

Also recorded: model "opus" for every agent, effort "medium" for calculators and "high" for the rest, fixed in the
scripts; the interpreter must be named and its libraries checked; a cost stated without tokens is refused; each judges'
letter has a parent folder of its own. The audit flags a search of the whole disk and any path above the agent's own
folder in the forms it knows (a stated limit names what it does not see: a search written `find -L /`, `find -E /`,
`//`, `rg --files /`, `mdfind` or `locate`, and a path that begins with two slashes), reads the records of an agent
started by an agent, and never passes while a record was left unread; for grep
and rg the word after `-v` or `-F` is a pattern, not a path. A comparer or a reconciler returns to the developer only how many turns and
lines it wrote and whether it met trouble (true or false), no count of a mark. A fresh calculator is told to write a turn afresh without reading what was written
for it before, and deletes an earlier `work/` folder unread.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:223-227, 277-289, 384-391, 402-404; docs/v11_evidence/tools/wf/eval_numbers.js:37-39, 119 -->

Where their instructions were silent, the owners of the last round of corrections made choices that bear on what is
taken or refused. A judge's line that holds a line separator inside a string is taken and written again on one line.
A turn whose id stands only inside another line is a fault of its own, not D11's. An empty `why` is never "the same
sentence" under D3c. "The judge before" in D3 is the last file set aside that was itself a fresh judge's. A measures
row that states a cost of 0 and no tokens is refused like any stated cost without tokens. In the audit, a folder above
the agent's own is "above" even where it lies under an allowed place or the root. The choices of all three rounds are
listed under `spec_gaps` in the round files of `docs/v11_evidence/scoring_review/`.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:392-398 -->

### The shared scratch folder (D12)

The harness tells every agent of the session of one and the same scratch folder. Preparing the audit of the first round
of calculators, the developer listed it by name and time, opening nothing: 33 working files and folders made between
14:21 and 14:34, while both sides worked, several named after a batch of side A or B. So the two sides, meant to work
apart, were not kept apart by construction. The second review had said no finding required the calculators to run
again; this finding does.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:414-421 -->

D12 set the whole first round aside unread, both sides and the two trial batches A01 and B01 included (those had also
been collected with a tool corrected since), and had both sides calculated again by fresh agents. The calculators'
batch files, written at 11:57 on 2026-12-04, stayed as they were. It was decided before
the first round's audit ran, so it does not rest on its counts. That audit, for information: side A 37 agents, 454 tool
calls, 26 flagged; side B 36 agents, 488 tool calls, 31 flagged; none named a forbidden word or another agent's folder;
one named an inbox root. 748 pairs of agents of the two sides named the same place, or one above or below the other's
(281 leaving the scratch folder out). The 859 files were moved unopened to a closed folder.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:423-429, 512-545, 605-607 -->

Since then every scoring agent works under these conditions:

1. Its prompt forbids the scratch folder and the system's temporary folder.
2. The lock (`docs/v11_evidence/tools/guard/lock.sh`): while agents run, the scratch folder, the level below it, the
   folder of the roots, each root and every folder between that folder and a root can be neither listed nor written; a
   full path still reaches the agent's own folder. Every other folder and file at those levels, the run folder, the
   sealed questions and the audit's records are closed altogether. `unlock.sh` restores the modes; `closed_check.py`
   (added after the third practice trial; for the locks before it the log records that nothing was made at the closed
   levels) checks that nothing was made meanwhile. The lock was tried before use on practice roots: every listing,
   read and write at the closed levels was refused, an agent's own folder worked as before, and after unlocking the
   modes of all 225 entries were as before. An earlier form of the lock left the folders of the workflow scripts and
   of the lock itself readable; the developer alone tried it, and it was never used with agents.
3. Every root has a random name of ten hex digits; an agent is told only its own.
4. The audit (`agents_audit.py`; since the third practice trial its command is composed by `run_audit.py`) reads every
   run's records before anything is collected and classes every path an agent named, with other roots, the
   repository's `docs` and the sealed logs forbidden. It prints counts and labels; on the sealed runs its details file stays unopened
   until the tally (on practice questions the details were read).
5. The count across sides or letters (`cross.py`) counts agents of different sides or letters that named the same place,
   or one above or below the other's. It never prints a path.

Rule 5 of D12, as the log words it: "an agent with anything in `forbidden`, `other` or `inbox_root`, or whose records
were not all read: its batch is set aside unread and done again by a fresh agent in a folder made anew. Two agents of
different sides (of different letters, for judges) who named the same place outside their own folders, or one a place
above or below the other's (the price files, the interpreter, system folders, the harness's own saved outputs and the
folders closed under 2 aside): both batches are set aside unread and done again. Anything else flagged (`above`,
`elsewhere`, `relative`) stands; its counts are entered here, and the details are read after the tally and reported".
D12 also required these conditions to be tried first with real agents on practice questions. If the trial showed that
rule 5 flags what cannot carry anything from one agent to another, the rule was to be narrowed before the sealed
calculators ran, and not after. It was not narrowed (below).
<!-- sources: docs/v11_evidence/eval/scoring_log.md:430-452, 493-500, 593-595, 486-507, 562, 588, 611, 663, 719-721, 762-766; docs/v11_evidence/tools/SCORING_ORDER.md:77-78; docs/v11_evidence/tools/guard/lock.sh:1-18; docs/v11_evidence/tools/guard/run_audit.py:1-17; docs/v11_evidence/tools/guard/cross.py:1-23; docs/v11_evidence/tools/guard/closed_check.py:1-9 -->

### Practice trials of the conditions

Trials 1 and 2 ran before the sealed calculators, and the practice reconciler before the sealed reconcilers. Trial 3
ran after the reference set was fixed and before any sealed judge or comparer.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:558, 583, 608-611, 636-640, 658-662, 696-710, 757 -->

| trial | agents | what it showed | changed after it |
|---|---|---|---|
| 1 (19:29) | 5 calculators a side | The lock held. One agent ran code from the system's temporary folder, writing nothing, and was flagged. No pair. | Such a folder cannot be closed, so rule 5 was kept and its cause removed: every agent is now told to begin every command with `cd <its folder>/work &&` (a judge: `cd <its folder> &&`). |
| 2 (19:38) | 6 a side | No agent flagged, no pair; collected with the installed tools. | Nothing. |
| practice reconciler (19:43 to 19:58) | 1 | Nothing flagged. | Nothing. |
| 3 (20:17 to 20:31) | 20 calculators, 2 reconcilers, 24 judges, 7 comparers | The whole order ran to its end, every agent under the lock. One calculator flagged `elsewhere` for a word naming a missing file. Setting folders aside was rehearsed. The cross-check compared 1048 figures: 1041 equal, 7 as documented, none unexplained. | The judges' audit allows only the judge's own folder. `run_audit.py` and `closed_check.py` added. Comparers may share a lock with one letter of judges. |
<!-- sources: docs/v11_evidence/eval/scoring_log.md:556-598, 608-611, 636-640, 696-769; docs/v11_evidence/tools/SCORING_ORDER.md:6-8; docs/v11_evidence/scoring_review/trial_d12/trial1_audit_A.txt; docs/v11_evidence/scoring_review/trial_d12/trial2_audit_A.txt; docs/v11_evidence/scoring_review/trial_d12/trial3_crosscheck.txt -->

Trial 3 used two practice configurations of the rehearsal of 2026-12-04 (55 development questions), exported again
with the run tool as it stands; the runs themselves were made on earlier code, and the export says so. A third, with a
local model, was left out because its run never finished. No tool was given a rehearsal option. To save time, roles
that do not depend on each other worked under the same lock; each role's audit forbade every other root.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:698-706 -->

The practice tally's figures are not results and are not kept. The sealed calculators' and reconcilers' audits were run
by hand with the command `run_audit.py` now composes. On two runs of trial 3, `run_audit.py` gave the same record and
details as the command made by hand, but for the number of forbidden roots, which had grown meanwhile. Subagent tokens: trials 1 and 2 about 1.76 million, the
reconciler tried on the second trial's practice questions about 0.10 million, trial 3 about 5.86 million.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:753-755, 762-766; docs/v11_evidence/tools/SCORING_ORDER.md:77-78; docs/v11_evidence/post_evaluation/session_tokens.md (the table of the runs whose tokens the appendix gives) -->

### The reference set

**Second round of calculators** (19:43 to 19:58): folders made anew under random roots, the lock on, eight new runs, 73
agents at "medium". Audit before collecting: 37 agents and 583 tool calls for side A, 36 and 578 for side B, all on
`claude-opus-5-5`, every record read, none flagged, no pair. Collected: side A 87 programs and 103 notes, side B 89 and
101. Subagent tokens: about 6.52 million over the 8 runs.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:603-634; docs/v11_evidence/post_evaluation/session_tokens.md (the table of the runs whose tokens the appendix gives) -->

**The two sides compared** (19:59 to 20:02, quiet machine): all 176 programs ran over the whole history and the test
period, none refused or ignoring it. 48 turns were the same, 101 had notes on both sides, 41 were open.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:645-653 -->

**Reconcilers** (20:02 to 20:05): 7 agents at "high", 161 tool calls, none flagged. All 41 decisions held; none sent a
turn back. Subagent tokens: 0.855 million.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:658-676; docs/v11_evidence/post_evaluation/session_tokens.md (the table of the runs whose tokens the appendix gives) -->

**The fixed set.** sha256 of the run folder's `_numbers/reference.json`:
`ea9456dc96d96391905ad9eca89efafd120d4b841c2f1577c8e274af1150c153`.

| source | turns |
|---|---|
| the two programs give the same figures | 48 |
| a reconciler decided | 41 (40 for one program, 1 for neither) |
| both calculators wrote a note | 101 |
| no reference by the author's expectation | 32 |

88 turns have a reference program (61 from side A, 27 from side B); 134 have none. The set no longer changes.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:678-689 -->

### Limits

These are the limits of the scoring tools and of how they were used, as the log states them. Three names recur: `make`
and `collect` are the tools' two commands for handing work to agents (`make` writes each batch into a folder of its
own; `collect` takes the agents' files back and checks them); `refrun.py` runs a reference program with Strata's own
code out of its reach; and a D with a number is one of the decisions listed above.
<!-- sources: docs/v11_evidence/tools/judge_inbox.py:1-12; docs/v11_evidence/tools/refrun.py:1-7 -->

- The lock keeps out an accident, not an agent set on getting in: agents run as the same user. <!-- sources: docs/v11_evidence/eval/scoring_log.md:436; docs/v11_evidence/tools/guard/lock.sh:16-18 -->
- The system's temporary folder cannot be closed; the records cannot tell whether an outside folder carried anything. <!-- sources: docs/v11_evidence/eval/scoring_log.md:573-576 -->
- A judge who walks further up against its instructions can find the other letters' roots, holding the same turns. The audit is what finds it. <!-- sources: docs/v11_evidence/eval/scoring_log.md:280-282; docs/v11_evidence/tools/judge_inbox.py:21-24 -->
- The folders above a root are part of a judge's path; a third judge's batches may be smaller; the rubric tells every judge a third decides disagreements. <!-- sources: docs/v11_evidence/tools/judge_inbox.py:16-19 -->
- By form a judge can tell three groups apart: the outside assistant, the plan-writing arrangement, and the two that hand settings to the calculation. Some application messages show that the turn came from an application with a selectable model (the model's name itself is replaced). <!-- sources: docs/v11_evidence/eval/scoring_log.md:173-176; docs/v11_evidence/tools/judge_split.py:38-48 -->
- Calculators follow the tool's published conventions where intent is silent, so a wrong convention cannot show as "different". <!-- sources: docs/v11_evidence/scoring_review/round1_findings.json (blinding-11) -->
- A kept program's extra figures, and its figures for "also fine" readings, are one calculator's alone. <!-- sources: docs/v11_evidence/eval/scoring_log.md:136-138 -->
- Calculators saw earlier turns' author intent; the registered text says the user's words only. <!-- sources: docs/v11_evidence/eval/scoring_log.md:163-165, 429, 607 -->
- A figure given in words in a response recorded as a question, refusal or failure reaches no comparer; the turn is `no_answer`. <!-- sources: docs/v11_evidence/eval/scoring_log.md:170-172 -->
- The registered instructions list pandas, which the calculators' interpreter lacks; later agents are told what is there. <!-- sources: docs/v11_evidence/eval/scoring_log.md:231-235 -->
- Calculators run at effort "medium", other scoring agents at "high". <!-- sources: docs/v11_evidence/eval/scoring_log.md:177-178 -->
- The first round's departures (sibling folders, an earlier prompt sentence, an earlier runner) concern a round set aside. <!-- sources: docs/v11_evidence/eval/scoring_log.md:166-169, 236-239 -->
- A date in another shape (2021-6-30, 30/06/2021) in a one-bound `REFERENCE FAILED` note is not seen. Of a checker's 22 spellings of a note that lost a bound, five are still not faults of form. <!-- sources: docs/v11_evidence/eval/scoring_log.md:355-357, 370-371 -->
- D10 does not see a `.json` file a judge added to `turns/`. <!-- sources: docs/v11_evidence/eval/scoring_log.md:399-400 -->
- After a refused collect and the `make` that follows, collect must run once more before folders are handed out. <!-- sources: docs/v11_evidence/eval/scoring_log.md:400-402 -->
- The audit does not see a whole-disk search written `find -L /`, `find -E /`, `//`, `rg --files /`, `mdfind` or `locate`, nor a path starting with two slashes; what such a search finds is classed only when the agent names it afterwards. <!-- sources: docs/v11_evidence/eval/scoring_log.md:402-404 -->
- A program out of time twice was exercised only in the owners' tests. <!-- sources: docs/v11_evidence/eval/scoring_log.md:404-405 -->
- A run killed by the system twice counts as not running; the machine is kept quiet while programs are run. <!-- sources: docs/v11_evidence/eval/scoring_log.md:406-407 -->
- A file named as asked but for capitals is moved away as a leftover; a leftover that cannot be moved stops its batch until removed by hand. <!-- sources: docs/v11_evidence/eval/scoring_log.md:348-354, 407 -->
- In a folder with no file from its agent, a program or runner copy the agent changed stays changed. <!-- sources: docs/v11_evidence/eval/scoring_log.md:407-409 -->
- Two honest judges with the same stock `why` on at least half of a batch's reached turns (and on at least three) would make D3c refuse the second; the log would decide. <!-- sources: docs/v11_evidence/eval/scoring_log.md:271-273, 377-379, 409-410 -->
- `refrun.py`'s description names three of the interpreter's libraries, not all. <!-- sources: docs/v11_evidence/eval/scoring_log.md:410-411 -->
- The judges' `make` does not check that a root has a parent of its own; the order does. <!-- sources: docs/v11_evidence/eval/scoring_log.md:411-412 -->
- `refrun.py` is not a sandbox: a program that starts another interpreter could import the tool there. <!-- sources: docs/v11_evidence/tools/refrun.py:24-26 -->
- A program that finds its folder by a relative path or `__file__` is not caught when collected; it fails when reconciled. <!-- sources: docs/v11_evidence/tools/numbers_inbox.py:62-63 -->
- Where the harness writes a sub-agent's record is unknown from practice; one written elsewhere is seen only as started and not read, and the audit then does not pass. <!-- sources: docs/v11_evidence/tools/agents_audit.py:23-25; docs/v11_evidence/eval/scoring_log.md:283-284 -->
- The cross-check skips a row field it does not know, and checks the tally's notes for being unchanged, not right. <!-- sources: docs/v11_evidence/tools/tally_crosscheck.py:16, 31-33 -->
- The two separate tallies are not maintained, and figures added to the registered tally after the second review are not compared with them. <!-- sources: docs/v11_evidence/tools/independent_tally/README.md:25-41 -->
- No turn of the three configurations exported by 17:25 states a cost or tokens in its measures; their token totals come from the run tool's own counts. <!-- sources: docs/v11_evidence/eval/scoring_log.md:277-279 -->
- The second set of corrections by hand was not checked by further agents. <!-- sources: docs/v11_evidence/eval/scoring_log.md:359-360 -->
- Flags that stand (`above`, `elsewhere`, `relative`) are examined only after the tally. In the runs that count no agent was flagged; the counts entered there without being read were read after the tally (entry of 23:20): every path that climbs out of a folder resolves inside the agent's own folder, and every unplaced word is a piece of a data path joined in a program or of a question's text. <!-- sources: docs/v11_evidence/eval/scoring_log.md:446-449, 1105-1110 -->
- Not kept: the practice tally's figures, and the first state of the script that ran the later passes of `rules`. <!-- sources: docs/v11_evidence/eval/scoring_log.md:547-551, 753-755 -->
- The trials do not show how often a sealed agent will leave its folder: 1 of 10 practice calculators before the `cd` rule, 0 of 12 after; in trial 3, 1 of 20 calculators and no judge or comparer. Under rule 5 a flagged agent costs a repetition, not a result. On the sealed run none of the 181 judges and comparers was flagged (below). <!-- sources: docs/v11_evidence/eval/scoring_log.md:595-597, 771-774, 979-981; 181 is the sum of 79, 79, 5 and 18 agents at lines 897-898, 937, 967 -->
- Something of one sealed question reached the developer, through a calculator's free sentence at 14:24 (above). <!-- sources: docs/v11_evidence/eval/scoring_log.md:76-80 -->
- A comparer, like a judge, can tell the kind of arrangement from what the configuration showed; blinded ids and batches that never hold the same question from two configurations keep it from setting two arrangements' figures side by side. <!-- sources: docs/v11_evidence/tools/numbers_packets.py:11-14 -->
- The test of keeping to the period catches a program that prints a period outside the bounds, or reports as many sessions as over the whole history when the period cannot hold that many. A program that does neither is taken as keeping to it; two such programs that treat the period differently are told apart only by comparing their runs over the test period (D4a). <!-- sources: docs/v11_evidence/tools/numbers_reconcile.py:111-114 -->
- A program is tried from the calculators' folder and run by the comparers from the folder of reference programs; one that reads a file beside it, against the calculators' instructions, can behave differently there. When a calculator left both a program and a note for a turn, the program is the side's file. <!-- sources: docs/v11_evidence/tools/numbers_reconcile.py:114-117 -->
- The audit searches what an agent wrote (a program's text, an edit) for absolute paths and forbidden words only: a relative path in a program the agent writes is resolved where the program runs, which the audit does not know. <!-- sources: docs/v11_evidence/tools/agents_audit.py:83-86 -->
- The cross-check can exit 1 on a correct tally in two known cases: a third judge's line on a turn where the first two agree, and a turn a judge gave twice. The first cannot arise when the third split is made as the order says. If either arises, the exit is decided in the log. <!-- sources: docs/v11_evidence/tools/tally_crosscheck.py:81-89 -->
- A turn the run tool marked as cut off (its conversation stopped because the run was stopped) goes to no judge; it is listed apart and counted apart in the tally. <!-- sources: docs/v11_evidence/tools/judge_split.py:8-10; docs/v11_evidence/eval/judge_instructions.md:20-21 -->
- The judges' packet showed of a plan result its plan, reading, assumptions, headline, main figures and check, with some of its details, but not the result's notes nor the figures of its second and later measures. The outside assistant (`tools-claude`) read the whole result and quoted from all of it, so judges flagged true figures as unsupported: 39 of the 72 objections against it were mistaken, 32 of them about a figure in the result's notes (20) or in a second or later measure (12). The other 7 quoted the guide or `describe_data` (4) or the session summary that `get_bars` returns (3), none of which the packet showed either. The row "explanation problems flagged" of the tables therefore overstates the problems of `tools-claude`; on this check it understates nothing for the other three. The verdict letters rest on the plan and the reading, which the packet held in full. <!-- sources: docs/v11_evidence/eval/scoring_log.md:1285-1289, 1306-1320 -->
- The product brief, kept word for word from V10, puts options trades "same day, or some days out" in scope and does not say that nearly all the stored one-minute option trades lie within seven days of expiration, nor that a research plan left to choose its prices uses them only when every leg can only expire within seven days of the entry. An author could not know it. The judges, holding the same brief, had to score a true "this cannot be tested here" as X on a request the brief puts in scope. This works against `tools-claude` on 12 of Emery's turns; the verdicts and the registered figures stand as scored. <!-- sources: docs/v11_evidence/eval/scoring_log.md:1219-1235 -->
- The outside assistant's agents each served several conversations in one context, so a fact a tool returned in one conversation could be stated in another. 32 figures with no source in their own conversation are of this kind: the dates the stored data begins and ends. <!-- sources: docs/v11_evidence/eval/scoring_log.md:1192-1195, 1302-1304 -->
- Two turns of `tools-local` failed because its model was stopped from outside the developer's session, and they are scored as the configuration's own failures. The server's log does not say whose signal ended the reloaded model. The seconds of the turns in progress then include up to three loadings of the model. <!-- sources: docs/v11_evidence/eval/scoring_log.md:835-863 -->
- The tables' row "results withheld as unconfirmed (the tool's own two calculations disagreed)" is inexact for `tools-claude`: its withheld results were withheld by the audit of the trades against the plan and the stored prices. <!-- sources: docs/v11_evidence/eval/scoring_log.md:1165-1168; docs/v11_evidence/results/tables.md:50 -->
- Some examinations after the tally had no second agent: the kinds of failure (one agent per configuration), the kinds of explanation problems in `explanation_problems.json` (one agent), the count of stored option contracts and the reading of the audits' details (the developer's own). The figures in the outside assistant's own words were classed by one agent, and only the doubtful ones checked again by a second. In the check of the explanation flags the second agents did not reach 3 objections (`reader-local` 2, `tools-local` 1); the first agent's class stands for them. <!-- sources: docs/v11_evidence/eval/scoring_log.md:1085-1118, 1134, 1277-1278; docs/v11_evidence/results/after_tally/failure_kinds.json (what); docs/v11_evidence/results/after_tally/explanation_problems.json (what); docs/v11_evidence/results/own_word_figures.json (what) -->
- The model use of `tools-local` is counted twice and the counts differ: the run's own database records 1,007 model calls, 7,464,760 tokens in and 217,118 out; the tables, as "recorded by the run tool", give 956 calls, 7,460,975 in and 216,864 out. The log's entry of 2026-12-06 00:39 explains the difference (below): 50 are the second request of a call that was asked again after an empty first reply, and 1 is a request whose call failed when the model was stopped from outside. <!-- sources: docs/v11_evidence/eval/scoring_log.md:826-828, 869-873, 1363-1373; docs/v11_evidence/results/tables.md:102-104 -->
- Three defects of the application's code were found after the tally, each met by a check before its total was given as the answer (what the user was shown instead is described under "What the evaluation found"): an exit "at the close" that never holds on an early-close session, sessions held only in part left out also for an open position, and a clock exit equal to an early close not carried out. The first and the third were corrected after the evaluation, and the corrections were not evaluated; the second was left in place (see "Changed after the evaluation"). <!-- sources: docs/v11_evidence/eval/scoring_log.md:1173-1187; docs/v11_evidence/post_evaluation/reproductions.md (parts 1, 3 and 4) -->
- The comparers (step 8 of the order) worked under the same lock as the first judges' letter, before the second letter and the third split (steps 6 and 7). This was decided at 20:34, before any sealed judge or comparer ran, because the comparers depend only on the split. <!-- sources: docs/v11_evidence/eval/scoring_log.md:767-768, 886-898, 931-957; docs/v11_evidence/tools/SCORING_ORDER.md:137-156 -->
- The headings of four entries give a time later than the one at which they were written (17:25 written at 17:22, 22:55 at 22:49, 23:47 at 23:46, 23:58 at 23:51): they were taken from the developer's own sense of the time. (A fifth, 14:17, is the time its step's inputs were prepared; the step ran from 14:22 to 14:33.) From the correction of 23:51 on, headings are taken from the machine's clock. <!-- sources: docs/v11_evidence/eval/scoring_log.md:180-183, 298, 867-869, 1250-1251 -->

### The last configuration, and a disturbance of its second pass

A pass is one round of the run tool over every conversation still open. `tools-local` had been stopped during its
second pass, on 2026-12-04 at 17:28, at the user's instruction. On 2026-12-05 at 20:57 the user said the machine was
free, and the run went on where it had stopped. At that point 70 of its 138 conversations had ended, 35 were paused
for the simulated user and 33 waited for the assistant. Passes 3 to 10 ran from 20:59:53 to 22:46:10, on the same
frozen code, which the pass script checked before every pass. Each exited 0. No turn was cut off and no conversation
was started again. Meanwhile the machine did nothing else of the developer's. The system's power log holds no sleep or
wake event during any pass of any configuration. Six simulated users at a time gave 83 replies in eight rounds. The
developer does not open that run's records, because its simulated users see the questions.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:790-813 -->

The run was exported at 22:46:29: 222 turns, none left unscored. The four export records then agreed: 222 turns, no
conversation unfinished, none cut off, the same code hash at the run and at the export. Every conversation of every
configuration had ended, which is the condition amendment 10 sets for judging and comparing.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:815-819 -->

The model server's own log holds request and status lines, and no message. Read at the end of the run, it showed a
disturbance of pass 2. Within the passes of `tools-local` the server answered 1,009 chat requests: 1,007 with status
200 (success), the number of model calls the run's own database records, and 2 with status 500 (a server error). Both
errors came on 2026-12-04, at 17:15:07 and 17:15:33. At 17:14:56 the server had received an `ollama stop`, the command
that unloads a model, while a message was being answered. The model was loaded again at 17:15:08, and at 17:15:33 that new process
was killed; the log does not say whether a command or the system, short of memory, sent the signal. The model was loaded again at once, a second `ollama
stop` came at 17:16:18, and the model was loaded a third time at 17:16:36; from then on every request was answered. Neither stop came from the
developer's session: its record shows its own stops that day at 11:27, 12:15 and 17:28:39. They were given elsewhere on the
machine, in the minutes before the user asked for the run to be stopped to free memory. The run tool recorded the two
turns as the configuration's own failures, because amendment 11 takes a turn out only when the server cannot be
reached.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:835-851, 867-873 -->

Decided in the entry headed 22:55, before any turn was judged or compared:

1. The two turns are scored as the run recorded them. The run tool is frozen with the code, and no record of a sealed
   run is changed by hand.
2. After the tally, the figures of `tools-local` are given a second time with those turns and every later turn of their
   conversation left out, beside the registered figures, as a check of how far the disturbance can have moved them.
3. The report states the disturbance, and that the seconds of the turns in progress between 17:13:37 and about 17:17
   include up to three loadings of the model.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:853-865 -->

After the tally (entry of 23:20) both turns were found in one conversation of six turns, `devon/dv-23`. Turns 2 and 4
ended with the server's two errors. Turn 3 was answered in words between them. Turns 5 and 6 followed, from 17:15:33
to 17:16:36; the second stop fell inside turn 6. Both ended as replies held back for figures no tool returned. No
other conversation was in progress then: the pass takes one conversation at a time. As scored, turn 2 is E, turn 3 R,
turn 4 E (out of scope), turns 5 and 6 E. Turns 2 to 6 were left out (5 of 222 turns, 4 of the 161 supported) by
`tools/sensitivity_rows.py`. That program first reproduces the registered figures of all four configurations from
`results/rows.json`, and it does reproduce them. Output: `docs/v11_evidence/results/sensitivity_tools_local.txt`.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1057-1069; docs/v11_evidence/results/sensitivity_tools_local.txt:1-3 -->

| `tools-local` | as scored (of 161) | without turns 2 to 6 of `devon/dv-23` (of 157) |
|---|---|---|
| reading right on the first attempt | 10 = 6.2% | 9 = 5.7% |
| the reading right in the end | 20 = 12.4% | 19 = 12.1% |
| research completed | 16 = 9.9% | 15 = 9.6% |
| silently wrong (S at either stage) | 14 = 8.7% | 14 = 8.9% |
| no usable reply (E), first verdict | 43 = 26.7% | 40 = 25.5% |
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1071-1080; docs/v11_evidence/results/sensitivity_tools_local.txt:7-19 -->

The measure of the supported turns that moves most is the last of the table (by 1.23 points; the log's entry says that
none moves by more than 1.2), and no comparison between configurations changes. The registered figures
stand; the report gives both columns.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1082-1083; docs/v11_evidence/results/sensitivity_tools_local.txt:8-20 (the thirteen measures given as shares of the supported turns, recomputed from their counts on 2026-12-06) -->

### Judging and comparing

The split (22:50:42, step 5 of the order) gave 888 packets, 222 from each configuration, none left out as cut off. Each
of the two judges' letters got 79 batches of at most 12 turns. One conversation larger than the 150,000-byte limit has
a batch to itself. The comparers' tool (22:51:01) marked 678 turns by rule, because they have no reference or no
answer at any stage, and sent 210 to the comparers in 18 batches. Every root had a new random name.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:880-890 -->

| who | under the lock | runs | agents | tool calls | subagent tokens | flagged |
|---|---|---|---|---|---|---|
| judges, letter A | 22:51:33 to 22:59:16 | 4 | 79 | 1,418 | 9.84 million | 0 |
| comparers | the same lock | 2 | 18 | 411 | 2.16 million | 0 |
| judges, letter B | 23:00:34 to 23:07:52 | 4 | 79 | 1,421 | 9.84 million | 0 |
| judges, letter C (third) | 23:08:17 to 23:10:21 | 1 | 5 | 87 | 0.59 million | 0 |
<!-- sources: docs/v11_evidence/eval/scoring_log.md:892-898, 936-938, 966-967 -->

So 11 runs and 181 agents, one agent to a batch, 22.43 million subagent tokens in all. Every agent ran on
`claude-opus-5-5` at effort high, and every record was read. No audit found a path in a flagged class. Besides their
own folders, the judges named only words the audit could place nowhere (8, 7 and 0 by letter), and the comparers the
allowed places, 1 system path and 3 such words. Read after the tally, these words are pieces of data paths joined in a
program, or of a question's text. The count across the three letters found no pair of judges that
shared a place. After each unlock nothing had been made at the closed levels. Under rule 5 nothing was set aside and
no batch was done again. Each of the four collects is recorded once, with exit 0. The comparers' collect recorded no
reference that failed over a configuration's period and no "no reference" accepted from a comparer. It recorded 8 turns
compared with an "also fine" reading, and 2 turns where the configuration took such a reading and the reference prints
no figures for it; those 2 were marked by the reference's main figures (D7). Both kinds are counted and their marks
stand.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:900-927, 939-954, 968-988, 1105-1110; docs/v11_evidence/results/tables.md:158; runs, agents: sums of the table -->

The two judges differed on 56 of the 888 turns; the third split gave them to the third judges in 5 batches, and a
third judge decided each. By configuration the third judge decided 16 turns of `rules`, 21 of `reader-local`, 16 of
`tools-local` and 3 of `tools-claude`. The tally then counted 832 turns agreed and 56 decided by a third judge.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:956-957, 979-981, 997-998; docs/v11_evidence/results/tables.md:109 -->

The comparers worked under the same lock as letter A, before letter B and the third split, although the order lists
them after both (step 8 after steps 6 and 7). This was decided at 20:34, after the third practice trial and before any
sealed judge or comparer ran, because the comparers depend only on the split.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:767-768, 892-898; docs/v11_evidence/tools/SCORING_ORDER.md:137-156 -->

### The tally and its cross-check

The tally (step 9) ran at 23:10:44 on 2026-12-05, from a folder outside the sealed run, after a check that the code
was still frozen. It exited 0 and printed 609 lines. The log records one run of it. Its opening lines, after the
hash of the reference set: 888 packets over 4 configurations, each judged by a first and a second judge, 56 by a
third; 832 agreed; numbers marks same 134, close 9, different 33, no reference 268, no answer 444. Every
configuration has 222 turns judged, and no turn was left out because a run was cut off.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:994-1000; docs/v11_evidence/results/tally.out:1-4 -->

The cross-check (step 10) exited 0. It first computed every field of every row and every key of the summary again
from the run's own files: they agree, and no turn is marked "the reference failed". It then set each of the two
separately written tallies beside the registered one: 2,466 figures compared, 2,400 equal, 66 different exactly as a
documented choice gives (choices 1, 3, 5 and 6; a figure with two causes is counted under each), none unexplained.
Only then did `report_tables.py` give the report's tables (exit 0, 160 lines).
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1002-1010; docs/v11_evidence/tools/SCORING_ORDER.md:166-169 -->

The files are copied to `docs/v11_evidence/results/`. First 16 characters of their sha256: `tally.out`
8132709daaa1fb10, `rows.json` 848086ecbb53cecf, `summary.json` 55b41f80bd84d755, `tables.md` f7ab2d6d336e51ec,
`crosscheck/w1.json` 5a2bad4ee3ab2c21, `crosscheck/w2.json` ca9181d58e90ca0e. The tally the cross-check ran again gave
the same two hashes for the rows and the summary. The copy of `crosscheck.out` differs from the printed file in its
last line only, where a scratch path is replaced. The configurations' results are in
`docs/v11_evidence/results/tables.md`.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1012-1017 -->

### What was examined after the tally

With the tally printed, the order allows the audits' details and the first round set aside to be opened. The entry of
23:16 extends this, on the developer's own word, to the sealed run's packets, verdicts, marks and reference programs,
which the report needs for its examples. The entries of 23:47 and 00:13 say that nothing they record changes a
verdict, a mark or a figure of the tally; the entry of 23:58 says it changes no verdict or figure. Except where said,
one agent established each finding and a second was told to refute it or checked it. The agents of the 23:47 entry
worked on copies in a scratch folder and on the frozen code, never the evidence folder; the later entries do not say
where their agents worked. Files are in `docs/v11_evidence/results/after_tally/` unless another place is given.
<!-- sources: docs/v11_evidence/tools/SCORING_ORDER.md:171-172; docs/v11_evidence/eval/scoring_log.md:1043-1045, 1122-1125, 1211-1215, 1268-1278 -->

**`tools-local` without the disturbed conversation.** Given above (`results/sensitivity_tools_local.txt`).
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1066-1083 -->

**The details of the audits.** Read by the developer, with no second agent. In the first round set aside, no agent
named a forbidden place. 26 of 37 agents of side A and 31 of 36 of side B were flagged; for most (15 of the 26 and 25 of the 31), the only things
flagged were a time-zone name read as a path, a `cd` to the scratch folder, to the system's temporary folder or to
`/`, a `..` or a shell variable. 11
agents of side A and 6 of side B kept working files outside their own folders, mostly in the shared scratch folder.
One pair of different sides (A06 and B09) wrote files of the same names there within a minute, with no sign that
either read the other's work; the place was shared all the same. The one agent flagged `inbox_root` (A05) was first
described as running a `..` inside its own `out` folder. The entry of 23:22 makes that exact: read in the transcript,
it changed folder twice, into its side's inbox root, built there the paths of two files of its own and ran its own
program on them; it listed nothing and named no other agent's folder. In the runs that count, every count entered
without being read proved harmless. No file under `after_tally/` holds this; it is in the entries of 23:20 and 23:22.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1085-1118 -->

**Right readings whose figures were marked different** (`number_differences.json`; 10 agents, 815,578 tokens). Five
questions. None of the five findings was refuted. No case is an error of the two plan calculators. In every case both
sides select from the same prices, and the log names the sessions or the convention that make the difference. On one (`quinn/qn-08#1`) the reference is right about
what the author meant. Two defects of wording in the older answer path were found on the way.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1137-1163 -->

**Results withheld as unconfirmed** (`withheld_results.json`; 6 agents, 814,883 tokens). None of the findings was
refuted, and withholding was right in every case. Three defects of the code were met by the checks before their totals were given as answers (what the user was shown instead is described
under "What the evaluation found"): in the plan compiler, an exit "at the close" that never holds on an early-close session; in the
engine, sessions held only in part left out also for an open position; and in the engine, a clock exit equal to an
early close not carried out. On the second of these the result's headline also quoted the wrong count ("19 of 57"
exits, where 1 of 57 had failed). The first and the third were corrected after the evaluation, and the corrections were
not evaluated; the second was left in place, and the wording of a withheld result's headline was changed (see "Changed
after the evaluation").
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1165-1187; docs/v11_evidence/post_evaluation/reproductions.md (parts 1, 3 and 4) -->

**Figures in the outside assistant's own words** (`docs/v11_evidence/results/own_word_figures.json`, outside
`after_tally/`; 16 agents, about 1.40 million tokens). 525 figures on 119 turns of `tools-claude` that no tool
returned. 229 are the row numbers of one list. Of the other 296: 102 restate a tool's figure, 65 come from the user or
the plan, 36 are general knowledge, 54 were worked out from returned figures (2 wrong), 39 have no source in their own
conversation. No invented market statistic was found. Each figure was classed by one agent; by the file's own
description only the doubtful ones were checked again by a second.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1135, 1137-1138, 1189-1196; docs/v11_evidence/results/own_word_figures.json (what) -->

**Kinds of failure** (`failure_kinds.json`; one agent per configuration). Every turn of `rules` (104),
`reader-local` (109) and `tools-local` (86) with a first verdict W or S, or S after the reply, sorted by kind. The
file's description was corrected at 23:53; its counts and turns were not changed.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1198-1202, 1258-1264; docs/v11_evidence/results/after_tally/failure_kinds.json (what) -->

**The 16 supported turns `tools-claude` did not read right at once** (`declines_tools_claude.json`,
`declines_tools_claude_check.json`, `stored_option_contracts.md`; 6 agents and 893,805 tokens, with the kinds of
failure). The second agent checked every cause by writing and running the plans itself; all 16 hold. 12 are Emery's
requests for options trades about 10 to 60 days out, while a research plan left to choose its prices uses the stored one-minute
trades only when every leg can only expire within 7 days of the entry (nearly all stored rows lie there; the longer ones are 2,563 of SPY's rows and 88 of IWM's);
beyond that its only recorded prices are end-of-day quotes, for SPY, to 2025-12-12. The reason the assistant gave is true on 13 of the 16 turns and partly true on 3 (as corrected at 23:51).
This found the flaw of the product brief given under Limits. None of the other configurations completed any of the
12.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1211-1236, 1252-1256; whose rule the 7 days are and how many stored rows are longer: backend/strata/plan/prices.py (price_mode), backend/strata/plan/validate.py, docs/v11_evidence/results/after_tally/stored_option_contracts_added.md -->

**The judges' explanation flags** (four files `explanation_flags_<configuration>_checked.json`; 48 agents, 4,754,836
tokens; and `explanation_problems.json`, the flags sorted by kind by one agent). Each of the 172 flagged turns was split
into single objections, each classed by one agent and attacked by a second. Turns with at least one real problem
(false, misleading, or the calculation described wrongly): `rules` 44 of 47, `reader-local` 27 of 33, `tools-local`
39 of 43, `tools-claude` 14 of 49. Of `tools-claude`'s 72 objections the second agent refuted 2 classifications and
changed the class of 2; of the other three configurations' 203 the second agents changed the class of 8 and did not
reach 3. Of `tools-claude`'s 72 objections, 39 were
the judge's mistake, because the packet lacked what the assistant quoted (under Limits). The entry of 00:13 first said
that the class "a matter of wording or taste" was not offered to the agents who checked `tools-claude`; its correction
of the same time says it was offered in both checks and none of that configuration's objections was put in it.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1271-1301, 1306-1325, 1338-1342; 48 agents and 4,754,836 tokens are the sums of lines 1275-1277 -->

**V10's audited answers on the plan path** (`v10_audit_on_plan_path.json`; 41 agents, 3,542,258 tokens). No part of
the scoring. The 26 answers V10's audit recalculated were written as 57 V11 plans and run with the code as it stands
after the evaluation, not the frozen code; a second agent checked every
difference with a program that does not import Strata. All 57 came back confirmed: 11 answers give the auditor's
figures exactly, 14 differ by a few sessions for a documented convention, and on 1 the auditor had recalculated nothing.
The plans and what they give are kept as a permanent test, `backend/tests/test_v11_v10_audit_plans.py`.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1327-1336; docs/v11_evidence/results/after_tally/v10_audit_on_plan_path.json (counts) -->

**Three things the log had left unexplained, a slip, and two things it had not said** (entry of 2026-12-06 00:39; traced by the
developer from the runs' own records, with no second agent).

- *The 20 turns of `tools-claude` "handed out a second time".* In every one the assistant agent that answered the turn
  had asked the run tool for its next message more than once before it replied: twice on 19, three times on 1, 2 to
  21 seconds from the first request to the last. The run tool marks any request for a message already out, because it
  cannot tell such a request from a new assistant taking over. No agent stopped while it held a message (the 59 agents report 249 messages handled, the 222 turns and the 27
  replies, each once), and in no configuration was a conversation started again or a turn cut off (the state of each
  configuration says so; the traces of the 20 turns are in `handed_out_twice.txt`).
- *`tools-local`'s 1,007 model calls in its database against 956 in the tables.* 50 are the second request of a call in
  which the model's first reply came back empty and it was asked again; the tool agent counts such a call once, with
  both requests' tokens. The 1 left over is the first request of such a call at 17:13:36 on 2026-12-04, whose second
  request failed when the model was stopped from outside; its 3,785 tokens in and 254 out are exactly the difference
  between the two token totals (`tools_local_calls.txt`).
- *The token figures of `tools-claude`.* Counted from the transcripts of its 59 assistant agents: 797 replies, all from
  `claude-opus-5-5`; 62,758,919 tokens in, of which 59,647,165 read from cache; 461,778 out. At list price $36.72 to
  $46.05; nothing was billed (`tools_claude_tokens.md`). The transcripts are not in the repository.
- *A slip.* The entry of 23:16 says the tools' hashes "were those entered at 22:50"; no entry has that heading, and
  the hashes meant are those of the entries of 19:26 and 20:34.
- *The product brief on quotes.* It says of the stored options "Trades only; there is no bid/ask history" and puts
  fills based on quotes out of scope; the store also holds end-of-day quotes of the SPY chain (2020-01-02 to
  2025-12-12), which three of Emery's turns were run on. Nothing is scored again.
- *What the developer saw of the second study calculator.* Not part of the scoring; entered here because no earlier
  entry had it. Each of the two calculators was written by an agent of its own and corrected by an agent given only that
  file, and the developer wrote neither, but on 2026-12-04 the developer saw the names of the second one's 24 functions,
  3 classes and 7 constants, its lines 150 to 182,
  its import lines, its last five lines and 8 lines returned by a search for something else. The developer read the first calculator freely and
  directed the corrections of both, so a correction asked for in words could have carried one idea into both. The evaluation's figures do not rest on that comparison
  alone: they were compared with reference calculations by agents who saw neither program.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1344-1402 (what the developer saw of the calculators: 1393-1402); docs/v11_evidence/results/after_tally/handed_out_twice.txt, tools_local_calls.txt, tools_claude_tokens.md; docs/v11_evidence/heldout_run/<configuration>/export_meta.json (no conversation started again, no turn cut off) -->

### State at the end

Every step of `docs/v11_evidence/tools/SCORING_ORDER.md` has been taken: the reference set (steps 1 to 4), the split,
the three judges' letters and the comparers (steps 5 to 8), the tally on 2026-12-05 at 23:10 local time and its
cross-check (steps 9 and 10), and, after it, the reading of the audits' details and of the first round set aside. The
three things the entry of 23:16 left owed were done in the entry of 23:20. After 23:16 the log was appended to by
entries of 23:20, 23:22, 23:47, 23:58, 23:51, 23:53, and on 2026-12-06 two of 00:13 and one of 00:39. Each describes or corrects a
description. None changes a verdict, a mark or a figure of the tally: the figures of `tools-local` without one
conversation are given beside the registered ones, which stand. After the tally the description sentence of
`failure_kinds.json` was corrected, the run tool `ho11` was changed so that it no longer names a folder of the machine
(its run was over, and it was not used for scoring), `sensitivity_rows.py` was added, and so were the three scripts in
`results/after_tally/scripts/` with which the entry of 00:39 was traced (that folder holds four more, added on 2026-12-06
while this report was checked; the log's last entry names them). The log's last entry, made on 2026-12-06
when the work ended, is of another kind: it records what was changed in the code and the documents after the tally,
how those changes were reviewed, what was run on the final code, how the report was checked, and what the work took.
It too changes no verdict, mark or figure of the tally. The freeze on the
application's code ended with the entry of 23:16: all four configurations were exported on the one code hash and
scored, and every later change to the code is to be listed in the report as made after the evaluation. `tools-hosted`
was not run (no provider key, and no paid call was authorised) and stays BLOCKED.
<!-- sources: docs/v11_evidence/tools/SCORING_ORDER.md:103-172; docs/v11_evidence/eval/scoring_log.md:994, 1041-1053, 1055-1083, 1112-1118, 1122, 1204-1207, 1211, 1248-1264, 1268-1269, 1338-1342, 1344-1348, and the log's last entry (after line 1402) -->
