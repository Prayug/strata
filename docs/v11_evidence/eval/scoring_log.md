# Scoring log of the V11 held-out evaluation

Kept by the developer (Claude, in the user's desktop session) while the sealed run is scored. An entry is added when
its step is taken and is not edited afterwards; a correction is a new entry. Times are local (PST). Hashes are the
first 16 hex digits of the file's sha256. "The run folder" is `docs/v11_evidence/heldout_run`.

The developer does not open the run's packets, the references' programs or notes, the judges' batches or verdicts
before the tally has printed: every tool up to there prints counts, names of batches and reasons of form only. Anything
of a sealed turn that reached the developer anyway is recorded here when it happened.

## What was fixed before any scoring step

- The code under evaluation: 170 files under `backend/strata`, sha256 `8cd2b949dba5d42b...`, registered for all four
  configurations in `heldout_seal.json` on 2026-12-04 at 11:03:26 (19:03:26Z), before the first turn of any was run.
- The registered documents: `judging_rubric.md` 894d3a3e04956f14 (with its amendments 1 to 12; last changed 2026-12-04
  08:53, before the registration), `judge_instructions.md` 15684f4bccc4e60d, `reference_instructions.md`
  dcbc1b503c510187, `product_brief.md` 424b22acb71f875f, and the tool's published data conventions
  `docs/PLAN_CALCULATION.md` 67a69251a91cee8f. None has changed since.

## Entries

### 2026-12-04 11:57: the calculators' batches

`numbers_prepare.py` (0f332735414aa5f5) on the run folder, from the questions of the `rules` export (every
configuration ran the same questions). 222 turns: 190 to the calculators, in two different splits (A: 37 batches, B: 36);
32 have no reference by the author's own expectation of a refusal.

### 2026-12-04 afternoon to 2026-12-05 14:10: the scoring tools were checked and changed, before any sealed turn was judged or compared

While the configurations ran, the scoring tools were given to two agents who each wrote a tally of their own from the
registered documents, and to two reviewers (one looking for lost or miscounted turns, one for what the judges, the
calculators and the developer could see). They found 23 defects. All were answered before any scoring step that reads a
configuration's answers: by a change to a tool, or, for three of them, by a limit that the report states. The tools as
they stood after these changes (a second review of them follows in the next entry):

    judge_split.py a9e205dc71e44c70      judge_third_split.py 552f93c408f8de25   judge_inbox.py 6d36b1866b8116ac
    judge_tally.py 03fd2774b3d053b1      numbers_reconcile.py a4c59b567a848608   numbers_packets.py 622c4d716046d56e
    numbers_inbox.py 6eedc2d523dd66aa    refrun.py fb84a5380219e870              tally_crosscheck.py 9555586319dc13d8
    independent_tally/w1_tally.py bc198497d5edae70     independent_tally/w2_tally.py 1a024fd4b9f40cea

Rules of procedure the tools add to the registered documents (none changes a verdict's or a mark's definition):

1. Every judge, calculator, reconciler and comparer works in a folder of its own, outside the run folder, that holds
   only its own turns and the documents it reads; what it writes is checked for form before it is taken.
2. A judges' batch holds at most 12 turns and at most 150,000 bytes of packets; judges and comparers are given one
   file per turn.
3. A verdict that calls for a second one (A, C, U, W) on a turn where a simulated user replied must carry
   `after_reply`, and a turn where no simulated user replied must carry "none"; otherwise the batch is judged again by
   a fresh judge. If a second judge gives the same form, the batch is taken as it is and that is recorded.
4. Every reference program runs through `refrun.py`, which makes the tool's own package unimportable and refuses a
   program that names the tool's code.
5. A program is a usable reference only if it also runs when given a period (tried with 2020-01-02 to 2021-12-31).
6. A calculator that leaves neither a program nor a note for a turn has skipped it: the turn goes to a calculator again.
7. `no_reference` from a comparer (whose every turn has a reference program) sends the batch to a fresh comparer; if
   the second says the same, the turn is counted as one without a reference and the number of such turns is given.
8. The third judge's batches are split by the same rule as the first two (never the same conversation from two
   configurations in one batch), and nothing of any configuration is printed before the reference set is complete.
9. The registered tally's figures are compared with those of the two tallies written separately
   (`tally_crosscheck.py`); a difference is accepted only when it is exactly what two documented choices give.

### 2026-12-05 14:11: the calculators' folders

`numbers_inbox.py calc` (6eedc2d523dd66aa) for sides A and B, into two folders outside the run folder. Each
calculator's folder holds its batch, `reference_instructions.md` (dcbc1b503c510187), `PLAN_CALCULATION.md`
(67a69251a91cee8f) and `refrun.py` (fb84a5380219e870).

### 2026-12-05 14:12 onwards: the reference calculators

One fresh agent (Claude Opus 5.5) per batch, through the workflow script `eval_numbers.js`. The tools-local
configuration had not finished (its run was stopped half-way on 2026-12-04 at the user's request and waits to be
resumed); the calculators see questions only, so they do not depend on it.

- 14:12 to 14:15: batches A01 and B01, as a trial of the mechanics. `calc-collect` took both; every program ran through
  the runner with and without a period.
- 14:21 to 14:24: A02 to A10 and B02 to B10.
- 14:24: one calculator's free "trouble" sentence, returned through the workflow, told the developer that one program
  (named by its id) uses a hard-coded list of early-close sessions. That is something of one sealed question. Nothing
  else was seen. From the next batches on, such a note stays in the agent's folder (`trouble.txt`) and only true or
  false comes back: the last sentence of each prompt in `eval_numbers.js` was changed for that (the script before:
  b08c97d20e49c5ae; after: 281faabf31b82e94). Nothing else in the prompts changed.
- 14:25 to 14:28: A11 to A19 and B11 to B19.
- 14:28 to 14:32: A20 to A28 and B20 to B28.
- 14:31 to 14:35: A29 to A37 and B29 to B36. All 73 batches have now been worked on once (37 of side A, 36 of side
  B). By the counts the calculators returned, side A wrote 88 programs and 102 notes, side B 89 programs and 101
  notes, for the 190 turns each side was given. No calculator reported trouble after 14:24. The two sides' work has
  not been collected yet (only the trial batches A01 and B01 were), and nothing has been compared.
- All 73 calculators ran on the model `claude-opus-5-5` (the alias "opus" of the workflow) at the effort "medium"
  (counted from the agents' own records, which state both on every reply).

### 2026-12-05 14:17 to 14:33: a second review of the scoring tools

Seven fresh reviewers were given copies of the tools as they stood after the first review, the registered documents,
the two workflow scripts, the order of the steps and four practice roots (none sealed): one each for the tally, the
judging tools, the numbers tools, lost or miscounted turns, blinding and independence, the prompts, and a dry run of
the whole order. They reported 69 findings (9 high, 30 medium, 30 low; about 40 distinct defects, several found by
more than one reviewer). Their full reports are kept in `docs/v11_evidence/scoring_review/round2_reviews.json`.

At that moment the only steps taken on the run folder were the ones above: the calculators' batches, their folders,
and the calculators themselves. All three read questions only. No finding requires any of them to be done again.
Everything that reads a configuration's answers (the split for the judges, the judging, the comparers' batches, the
comparing, the tally) and the reconciling of the two calculators had not begun, and does not begin before the tools
are changed and checked again.

### 2026-12-05 15:00: what was decided after the second review, before any reconciling, judging or comparing

The tools are being changed to these decisions now (by one agent per file, on copies; then the whole order is run end
to end on practice data and every finding is checked again by agents who did not write the changes). Their hashes are
entered when they are installed. The decisions that bear on how a turn is scored are written here first, so that they
are on record before any verdict or mark exists. None of them can be seen to favour a configuration: no configuration's
answer has been read by the developer, and each rule applies to every configuration alike.

D1. Right in the end. A turn's reading is right in the end when its verdict is R and its second verdict is none or R2,
    or its verdict is C, A, U or W and its second verdict is R2. R followed by S, P, X or E after a simulated user's
    reply is not right in the end, so it is not research completed (the tally used to count such a turn both as
    completed and as a silent failure). R2 after any other first verdict does not count, as before.
D2. A reference program that cannot be run over the period a configuration stated. The comparer marks the turn
    `no_reference` and begins its note with `REFERENCE FAILED` and the bounds it used; when its file is collected the
    tool runs the program again with those bounds. If it does fail, the turn is recorded as one whose reference could
    not be run; if it runs, the batch goes to a fresh comparer. Such a turn is NOT counted as research completed: the
    rubric's three reasons for "no reference" do not cover it, and amendment 7 closes the list of figures that
    complete a turn. It stays among the turns whose question has a reference and is given apart for every
    configuration and author. This replaces rule 7 of the list above (a second comparer's word, and a count as a turn
    without a reference, which counted the turn as completed).
D3. The reply form. `after_reply` must be "none" exactly on the turns where no simulated user replied, whatever the
    first verdict (the judges' instructions: "when a simulated user replied: the final outcome; else none"). Rule 3 of
    the list above asked this only after A, C, U and W, so which batches were judged again depended on the verdicts in
    them. A batch whose only fault is this form goes to a fresh judge once; when two successive judges of a batch
    give the same faults of form on the same turns, the second file is taken and the batch is recorded. The tool
    decides this by comparing the two files; the developer no longer accepts a batch by a flag.
D4. "The same figures" of the two calculators (reference_instructions.md, "Reconciling"). The rule as the tools now
    apply it: `sessions_meeting_conditions` present in both objects and equal; at least two figures each; a figure
    printed as a whole number matched only by the same number; two figures printed with decimals the same when they
    differ by no more than half a unit of the last decimal of the one printed with fewer decimals, or by one part in a
    thousand million. (Before: a fixed tolerance of one part in ten thousand, which let two counts that differ by one
    pass as the same when they are large, and a missing number of sessions counted as equal.) The program kept is the
    one that reports more figures, as in the rehearsal that fixed the rule. Limit, stated in the report: the extra
    figures of the kept program, and the figures it prints for the author's "also fine" readings, are one
    calculator's alone.
D5. A program is a usable reference only if it runs with the period 2020-01-02 to 2021-12-31 (rule 5 above) and is
    not shown to ignore it: the period it prints must lie inside those bounds.
D6. A second round by fresh calculators, at most once per turn and cause: (a) for a side whose program did not run,
    was refused by the runner, does not run with the period or ignores it; (b) for both sides, when a reconciler finds
    both programs wrong although the intent is clear (it says "none" and begins its reason with BOTH WRONG). The
    registered text gives a reconciler two outcomes only (name the program that follows the intent, or declare that
    the intent does not settle it); without (b) a clear question on which both calculators erred would have no
    reference and so count as completed for every configuration that read it right. After the second round the
    ordinary rules apply; BOTH WRONG a second time means no reference. Rule 6 above (a skipped turn goes to a
    calculator again) stands.
D7. The author's "also fine" readings in the comparison. The reference programs print figures for them under
    `alternatives`, as the registered instructions ask. A comparer compares with the matching alternative when the
    configuration's answer is one of those readings, and says so at the start of its note; when the program prints
    no figures for that reading, it marks by the main figures and says that at the start of its note. Both kinds of
    turn are counted when the marks are collected and the counts are given with the tally. The marks stand as given.
    (The registered text for the comparers does not mention the alternatives; the comparers' prompt has had this
    sentence since the rehearsal. It is recorded here as a rule of procedure.)
D8. Which words in a judge's `explanation_problem` mean "none": the field empty or, lower-cased and without
    punctuation, at most four words of which the first is none, no, nothing, na, n/a, null, nil or empty and every
    other is one of found, noted, identified, apparent, observed, detected, problem(s), issue(s), explanation(s),
    here, such. Anything else is counted as a flagged explanation.

Departures and limits found by the review that concern steps already taken (stated in the report):

- The calculators were given, for each earlier turn of a conversation, the user's words and that turn's author's
  intent. The registered text says "the conversation so far (the user's words only)". No assistant's reply was shown.
  (`numbers_prepare.py`, as run on 2026-12-04.)
- The two sides' calculators worked in sibling folders with the names of the sides, at the same time. Each was told to
  read nothing outside its own folder and the price files. Whether any did is checked from the agents' own records of
  their tool calls (an audit that prints counts only); its result is entered below when it has been run.
- Batches A01 to A10 and B01 to B10 were run with the earlier last sentence of the prompt (see 14:24).
- A figure stated in free words in a response that the run tool recorded as a question, a refusal or a failure, with
  no answer at any stage of the turn, does not reach a comparer (amendment 8 speaks of turns "on which the
  configuration answered"). Such a turn is marked `no_answer` by rule and is not counted as completed.
- By the form of what a configuration shows, a judge can tell three groups apart: the outside assistant, the
  arrangement inside the application that writes plans, and the two that hand settings to the calculation (the last
  two cannot be told from each other). Some application messages also name the kind of model in use. The judges are
  told to judge the turn and not the arrangement.
- Every judge, reconciler and comparer will run on `claude-opus-5-5` at the effort "high", fixed in the workflow
  scripts' arguments; the calculators ran at "medium", and any calculator of a second round runs at "medium" too.

### 2026-12-05 15:01: a correction

The second review ran from 14:22 to 14:33 (the heading of its entry says 14:17, which is when its inputs were being
prepared).

### 2026-12-05 15:59: the corrected tools were checked again before being installed; what was decided on what the checkers found

From 14:59 to 15:45 ten agents (all on `claude-opus-5-5`) worked on copies of the scoring tools, outside the
repository and without access to the sealed run: five changed the tools as decided at 15:00, one ran the whole order of
steps twice on practice roots with simulated agents (27 of 27 steps ended as expected; the three tallies left no
unexplained figure), and four tried to break the result. The four confirmed the corrections of the second review with
few exceptions, and found 30 new defects (3 high, 10 medium, 17 low). The three high ones: a reconciler's decision was
tied to a side, not to the program it had read, so a program replaced afterwards could become the reference unread;
and the cross-check of the tally accepted, on the tally's own word, any count of flagged explanations and any turn
marked as "the reference failed". None of these tools had been installed or used on the sealed run. No sealed turn
has been reconciled, judged or compared.

Decided, before any reconciling, judging or comparing (the tools are corrected accordingly and checked once more):

- D2a. The bounds in a comparer's `REFERENCE FAILED` note are taken as the comparer gives them, also when the start
  is after the end. The program is run again with exactly those bounds: it fails, the mark is taken (D2); it runs, the
  batch goes to a fresh comparer. A note that begins with those words and goes on in any other form is a fault of form.
- D2b. Before such a failure is accepted, the same program is run with the same interpreter over the test period
  (2020-01-02 to 2021-12-31), where it ran when the reference set was fixed. If it fails there too the interpreter or
  the price files are at fault: the tool stops and takes nothing more.
- D3a. `after_reply` is read as "none" only when the field is absent, null or empty. Any other value outside the
  instructions' list is a fault of form (fresh judge), in the collecting tool, the third split and the tally alike.
- D4a. Two calculators' programs are "the same" only when both are usable, their runs over the whole history agree
  (D4), and their runs over the test period agree too: the same number of sessions meeting the conditions and, when
  that number is not zero, the figures of the one that prints fewer among the other's. Where only the first holds, the
  turn goes to a reconciler like any other disagreement. (The registered instructions say what a program does with
  `--start` and `--end`: it "applies them as the period of the sessions studied".)
- D5a. A program is also taken to ignore the period when its run with the period reports as many sessions as its run
  over the whole history, and more than the period has weekdays, whether or not the dates it prints lie inside it.
- D6c. A reconciler's decision holds only for the two files it was made on (by their sha256, written into the
  decision by the collecting tool). If either file is replaced afterwards the decision does not count and the turn is
  listed again.
- D8a. `explanation_problem` absent, null, empty, or holding no letter and no digit is "no problem".
- D9. When a final answer states more than one period, the comparer takes the one its main figure is for and says so.
- D10. The judges' letters are run one after the other: B's folders are made when A is complete, C's when A and B are.
  The folders' and the inbox roots' names are random, so that no judge's path tells which letter it is.
- D11. A turn a judge could not read to its end gets no line, and a fresh judge does the batch. No rule takes a batch
  with a turn missing; if it recurs the scoring stops and the case is decided here.
- Every scoring agent runs on the model name "opus"; calculators at the effort "medium", judges, reconcilers and
  comparers at "high". Both are now fixed in the workflow scripts (another value is refused). The id the name resolved
  to and the effort each agent ran at are read from each run's records by `agents_audit.py` and entered here.
- Both tools that run reference programs now require the interpreter to be named and check that it has the
  calculators' libraries, so that a slip of the person running them cannot be taken for a failing program.

Departures found in this round:

- The registered instructions tell the calculators that "Polars, pandas, numpy and duckdb are available". pandas is not
  installed in the interpreter they were given (polars 2.2.0, numpy 2.5.5 and duckdb 2.0.1 are). A calculator who used
  pandas saw its program fail when it tried it, as it was told to, and had to use another library; a program left
  failing goes to a fresh calculator once (D6). Nothing is installed now. Later agents are told which libraries are
  there.
- The first round of calculators tried their programs with the runner as it then was (`refrun.py` fb84a5380219e870).
  The reconciling runs every program with the corrected runner, which refuses a program that names the tool's code
  wherever in its source the name stands, and keeps the tool's package out of the import path. A program the new
  runner refuses goes to a fresh calculator once (D6), whose folder holds the new runner.

### 2026-12-05 17:25: the second round of corrections was checked; what was decided on what its checkers found

The corrections decided at 15:59 were made on copies of the tools between 16:01 and 17:10 (ten agents on
`claude-opus-5-5`: five each changing its own files, one that ran the whole order of the steps end to end twice on a
practice root, 50 commands each time, and four checkers who had written none of it). The integrator changed two things
of its own: the tool that collects the comparers' files keeps its record when one batch fails, and the tool that
collects the judges' files no longer reports a faulty line as a missing one. Of the 48 items and decisions the
checkers went through, they showed 39 fixed by running them, 8 fixed in part and 1 decided and stated. They found 30
further defects, none of high severity, 5 of medium and 25 of low; the integrator left 2 more. All 32, with the
decision on each, are kept in `docs/v11_evidence/scoring_review/`. Nothing sealed has been reconciled, judged or
compared, and no figure of any configuration has been printed.

Decided, before any reconciling, judging or comparing:

- D4b. Over the test period two calculators' programs are "the same" (D4a) only when, where the number of sessions
  meeting the conditions is not zero, each prints at least one figure, and neither prints something that is not a
  number (null, NaN, a text) at a place of its figures where the same program printed a number over the whole
  history. A checker had shown that a program whose calculation breaks over a period (it prints NaN, or no figures)
  could otherwise be settled as "the same" and kept as the reference. Such a pair goes to a reconciler.
- D2c. A run of a reference program that does not end within 600 seconds is tried once more; if it does not end
  again the tool stops and takes or moves nothing more, because that is not known to be the program's failure (the
  machine may have been busy). It is run again on a quiet machine; only if the same program runs out of time again is
  it counted as a program that does not run. Any other failed run is also tried once more before it counts.
- D2a, in full. In a `REFERENCE FAILED` note the bounds are read only in the form asked (`--start YYYY-MM-DD`,
  `--end YYYY-MM-DD`, two plain hyphens). A bound written another way (another kind of dash, one hyphen), a bound
  given again inside the explanation, or a date with no bound in the form asked is a fault of form: fresh comparer.
  The explanation may begin with a dash and may name the bounds in words.
- D3b. Before a fresh judge is sent to a folder, everything the earlier judge left in it besides its verdict file is
  moved out (drafts, notes, anything): a checker had shown that such a file stayed for the next judge, so that "two
  successive judges" (D3) would not have been two. The next letter is not made while an earlier letter's folder holds
  anything but its documents and its turns.
- D3c. A verdict file is not a fresh judge's when it equals one set aside earlier for the same batch once the readings
  the tools treat as equal are made equal (D3a, D8a), or when at least half of the turns both files cover, and at
  least three, carry the same `why` sentence. Such a file is never taken under D3.
- D11a. The second time a batch comes back with a turn without a line, the collecting tool says so, does not list the
  folder for another judge, and the scoring stops there until the case is decided here (D11).
- The cost. The tally totals model tokens and cost over the turns that recorded model tokens. A row that states a cost
  and no tokens is refused, so that no stated cost can be left out silently. (No turn of the three configurations
  exported so far states a cost or tokens in its measures; their token totals come from the run tool's own counts.)
- Where the judges' folders lie. Each letter's folders lie under a parent folder of their own, so that a judge who
  looks one level above its folders finds no other letter's. A judge who walks further against its instructions can
  still find them: a limit, and what the audit of each run's records is for.
- The audit of the agents' records also flags a search of the whole disk and any path above the agent's own folder,
  reads the records of an agent started by an agent, and never passes while a record was left unread.
- The workflow scripts: a comparer or a reconciler returns only how many turns and lines it wrote (no count of a
  mark); the data folder given to the agents must be the data folder itself; the judge's own check of its file no
  longer asks for as many lines as turns when a turn could not be read; a fresh calculator is told to write a turn
  afresh without reading what was written for it before.
- The interpreter check also asks for pyarrow, scipy and sklearn, which the calculators' interpreter has.

These are made in one more round on the copies, narrow by instruction (only these items change), and checked once
more by agents who did not write them. After that round the tools are installed. Whatever its checkers then find that
could change neither a figure nor what a person or an agent sees of a sealed turn is stated as a limit and not
corrected.

### 2026-12-05 19:16: the third round of corrections and its check; corrections made by hand and their check; the first round of calculators is set aside (D12)

(The entry above, headed 17:25, was written at 17:22.)

**The round announced above.** From 17:24 to 18:30 ten agents (all on `claude-opus-5-5`, effort "high") worked on the
copies, outside the repository and without access to the sealed run. Five made the changes decided above, each in its
own tools (the reconciling tool, the numbers inbox tool, the judging tools, the tally tools, the audit), each with
tests that fail on the tool as it was and pass on the tool as it is; the developer made those of the two workflow
scripts and of the order. A sixth, who wrote none of it, ran the whole order from clean copies of a practice root
three times: 63 commands each ending with the exit code expected, 57 checks holding, the same reference set and
byte-identical summary, rows, report tables and audit records each time, and no tool changed by it. Four checkers who
wrote none of it made 35 checks of the items: 30 fixed, 2 fixed in part, 3 decided and stated. They also showed four
things this round had broken, and one older defect:

1. a `REFERENCE FAILED` note written `--start D -- end D2` (the dashes of the second bound set apart from the word)
   was read with the first bound only, so the program would have been run again over another period than the
   comparer's;
2. D3c refused the file of an honest second judge for ever in a batch where half the turns had not been reached,
   because every judge writes the same fixed sentence on such turns;
3. the audit flagged the harmless `grep -v /` as a search above the agent's folder;
4. the comparer's prompt did not tell it of the last form D2a counts as a fault;
5. (older) what a reconciler or a comparer left in its folder besides its file stayed there for the fresh agent sent
   after it.

Their reports are kept in `docs/v11_evidence/scoring_review/round4_fix_workflow_result.json`, and what was done about
each item in `round4_dispositions.json`.

**Corrections by hand, first set.** The entry above said the tools would be installed after that round, and that
whatever could change neither a figure nor what a person or an agent sees of a sealed turn would be stated and not
corrected. 1 and 5 can change a figure or what an agent sees, and were corrected. 2 and 3 can do neither and were
corrected all the same: two departures from that sentence, for these reasons. With 2 left in, the first batch of that
kind could never be taken, and the scoring would stop in the middle of the judging. With 3 left in, an honest agent
is flagged, and the flag could not be cleared before the tally, because the file that would clear it (the audit's
details) is not opened before then. The developer made the four corrections and three changes to the prompts by hand
(no agent wrote them), after reading the two collecting tools and the reconciling tool in full, and ran every owner's suite, the checkers'
own reproductions and the whole order again: all as before, but for what the corrections change.

**The check of the first set.** From 18:47 to 18:56 four fresh agents (`claude-opus-5-5`, effort "high") who had
written none of it checked the hand corrections, each by running the same inputs through the tools as they stood
before and as they stand (their reports: `scoring_review/round5_check_of_hand_corrections.json`). They showed each
correction doing what it was made for when it is run, and found:

a. the correction of 2 had opened a gap: in a batch with only one or two turns reached, a copy of a file set aside
   earlier would have been taken as a fresh judge's (it could change a figure);
b. the reconciler's prompt now named a program that breaks over a period, but still gave only the test of the period
   for it; a reconciler following it to the letter would have declared "none", and the turn would have lost a
   reference that one program gives correctly (it could change a figure);
c. the correction of 3 let one narrow form through that the tool had caught before by accident: a search whose
   pattern is given in one word with its option (`--regexp=x`), followed by `-v` or `-F` and the path; a search of
   the whole disk, or of another agent's folder, written so would not have been flagged;
d. notes that still lose a bound, as before the correction of 1: the second date given after other words than start
   or end, or after another mark ("to 2021-06-30", "end, 2021-06-30", "end date 2021-06-30");
e. four things that can change neither a figure nor what an agent sees: an agent's file whose name differs from the
   one asked only in capitals is now moved away as a leftover; a leftover that cannot be moved stops its batch until
   it is removed by hand; the comparer's prompt forbade a date where the tool refuses any digit; and the new rule on
   working files told a reconciler it may keep "a check" there, beside the rule that it writes no third program.

**Corrections by hand, second set.** a, b, c and d were corrected by the developer, and the two wordings of the
prompts under e with them; the first two things under e are stated below as limits. Each correction was run against
its checker's own cases (a: the honest judge is taken and every copy refused; c: the seven forms are flagged again,
and one more that no version had caught; d: 17 of the checker's 22 spellings that lost a bound are now faults of form,
and none of its 10 ordinary notes is). Every owner's suite, the checkers' reproductions and the whole order were run
once more: all outputs identical to the run before, except one case of the numbers inbox suite (a note with one bound
and the other date in words, taken before and a fault of form now, as decided below). This second set was not given
to a further round of checkers: a limit of this process, stated.

Decided, before any reconciling, judging or comparing:

- D2a, further. In a `REFERENCE FAILED` note a bound that is not given in the form asked may not be given another way
  either. Faults of form (fresh comparer), beside those of D2a in full: dash marks of any kind, two plain hyphens too,
  set apart from the word start or end by white space and followed by a digit; and, in a note that gives fewer than two
  bounds in the form asked, a date written YYYY-MM-DD or YYYY/MM/DD anywhere in the explanation. This narrows what D2a
  in full allowed ("may name the bounds in words"): with one bound read, a date in words may be the other bound, and
  the program would be checked over another period than the comparer's. A note that gives both bounds in the form
  asked may hold dates in its explanation, as before. A date written in another shape (2021-6-30, 30/06/2021, with
  other marks than `-` or `/`) is still not seen: a limit.
- D3b, also for reconcilers and comparers. Whenever the collecting tool goes through a reconciler's or a comparer's
  folder, everything in it besides what the tool put there, the agent's own file and its `trouble.txt` is moved out
  unopened (to `_numbers/originals/<batch>.left.<k>/`).
- D3d. In D3c's comparison of `why` sentences, a turn on which both files carry the sentence the judges' instructions
  fix for a turn not reached ("an earlier turn did not finish") is not one of the turns compared: every honest judge
  writes that sentence there. Such turns still count toward D3c's three. So a file is not a fresh judge's when at least
  one other `why` is the same, those and the turns with the fixed sentence are three or more together, and the same
  ones are at least half of the turns compared.
- D4c. D4b sends to a reconciler a pair of which one program breaks over the test period. Such a program has departed
  from the intent there: the reconciler names the other, if it follows the intent. Where both give no number at the
  same place only because that figure cannot be worked out from the period's sessions (too few of them meet the
  conditions), neither has departed and either may be named; D4b was not meant to cost such a turn its reference.
- The audit. For grep and rg the word after `-v` or `-F` is the pattern, not a value of the option, so `grep -v /` is
  not a search of the disk. When the pattern is given in one word with its option, or read from a file, no other word
  is passed over as a pattern.
- The prompts. Every agent is told to write nothing outside its folder, not to use and not to list the session's
  scratch folder or `/tmp`, and to keep its working files in `<its folder>/work/`; a fresh calculator deletes an
  earlier `work/` unread. A comparer writes no date in the explanation of a `REFERENCE FAILED` note and no number
  after the word start or end. A reconciler is given D4c in plain words, and is told that its working files are never
  a program of its own.
- Choices the owners of the last round made where their instructions were silent, which bear on what is taken or
  refused: a judge's line that holds a line separator inside a string is taken and written again on one line; a turn
  whose id stands only inside another line is a reason of its own ("named in the file but get no line that can be
  read") and not D11's; an empty `why` is never "the same sentence"; "the judge before" (D3) is the last file set aside
  that was itself a fresh judge's; a measures row that states a cost of 0 and no tokens is refused like any stated
  cost without tokens; in the audit a folder above the agent's own is "above" even where it lies under an allowed
  prefix or the inbox root. All of them, for the three rounds, are in the round files under `spec_gaps`.
- Limits, stated and not corrected. (i) D10 does not see a file ending in `.json` that a judge added to its `turns/`
  folder. (ii) When the judges' collecting tool refuses because a folder was touched or is missing, it clears
  nothing, and the `make` after it lists a folder given up with what was left in it; so after such a refusal and the
  `make` that follows, collect is run once more before any folder is handed to a judge. (iii) The audit does not see a
  search of the whole disk written `find -L /`, `find -E /`, `//`, `rg --files /`, `mdfind` or `locate`, nor a path
  written with two slashes at its start; what such a search finds is classed when the agent names it afterwards. (iv)
  A reference program that runs out of time twice has only been exercised in the owners' tests, not from end to end.
  (v) A run killed by the system twice counts as a program that does not run: the machine is kept quiet while
  programs are run. (vi) The two under e above. (vii) In a folder with no file from its agent, a copy of a program or
  of the runner that the agent changed against its instructions stays as it left it; the copies are put back only
  when a file is set aside. (viii) If two honest judges gave the same stock sentence as `why` on at least half of a
  batch's reached turns, D3c would refuse the second: that would be decided here. (ix) `refrun.py`'s own description
  names three of the libraries the interpreter has; the interpreter check names them all. (x) The judges' `make`
  does not check that a letter's root lies under a parent of its own: the order of the steps does.

**A finding about the first round of calculators.** The harness tells every agent of this session of one and the same
scratch folder. While preparing the audit of the first round, the developer listed that folder by name and time
(nothing was opened): 31 files and folders at its top and 2 one level down were made between 14:21 and 14:34 on
2026-12-05, while the calculators of both sides worked; several carry the name of a batch of side A or of side B.
They are working files of calculators. So the two sides were not kept apart by construction: a calculator of one
side could list that folder and read what a calculator of the other side had left there. Whether one did could only
be learned from the agents' records, and the audit of records has stated limits. The second review's entry said that
none of its findings required the calculators to be run again; this finding, made by the developer afterwards, does.

- D12. The whole first round of calculators is set aside unread, both sides, the two trial batches included (those
  were also collected with a tool corrected since), and both sides are calculated again by fresh agents. This is
  decided before the audit of the first round's records is run, so that it does not depend on its counts; the audit
  is still run, and its counts are entered here for information. The first round's folders, the two trial batches as
  collected, the two records of the folders and the 33 working files are moved, unopened, to
  `docs/v11_evidence/heldout_run_first_round/` (closed; sealed like the run folder). The calculators' batches
  (`ref_A*.jsonl`, `ref_B*.jsonl`, written at 11:57 on 2026-12-04) stay as they are.
- From here on, for every agent of the scoring (calculators, reconcilers, comparers, judges):
  1. the prompt forbids the scratch folder and `/tmp` (above);
  2. while agents run, everything in the session's scratch folder but the agents' own folders is closed: the scratch
     folder, the level below it, the folder of the inbox roots and each root can be neither listed nor written (a path
     known in full is still walked, so an agent reaches its own folder and nothing beside or above it); every other
     folder at those levels is closed altogether, and so are the run folder and the folder of the sealed questions in
     the repository. All are opened again for the tools afterwards. This keeps out an accident, not an agent set on
     getting in (agents run as the same user);
  3. every side's, role's and letter's inbox root has a random name of ten hex digits, and an agent is told only its
     own;
  4. every run of agents is audited before anything of it is collected, with `--forbid` of the other inbox roots, of
     the repository's `docs` folder and of the folder that holds the sealed runs' logs;
  5. what the audit decides, from counts and labels alone (its details file is not opened before the tally): an agent
     with anything in `forbidden`, `other` or `inbox_root`, or whose records were not all read: its batch is set aside
     unread and done again by a fresh agent in a folder made anew. Two agents of different sides (of different
     letters, for judges) who named the same place outside their own folders, or one a place above or below the
     other's (the price files, the interpreter, system folders, the harness's own saved outputs and the folders
     closed under 2 aside): both batches are set aside unread and done again. Anything else flagged (`above`,
     `elsewhere`, `relative`) stands; its counts are entered here, and the details are read after the tally and
     reported;
  6. these conditions are tried first with real agents on practice questions (not sealed). If that trial shows that
     rule 5 flags what cannot carry anything from one agent to another, the rule is narrowed here before the sealed
     calculators run, and not after.

Nothing sealed has been reconciled, judged or compared, and no figure of any configuration has been printed. The
tools on the run folder are still the earlier ones; the corrected ones are installed next (the entry after this one
gives their hashes).

### 2026-12-05 19:26: the corrected tools are installed; the lock in the form it is used in

**The tools.** The tools of the scoring in `docs/v11_evidence/tools/` are now the corrected ones (sha256, first 16
characters):

| tool | hash | | tool | hash |
|---|---|---|---|---|
| `agents_audit.py` | b3f5da5f199ef092 | | `numbers_reconcile.py` | b27d7f0a5ec6dc58 |
| `judge_inbox.py` | 75883b06f5a7a9d6 | | `refcheck.py` | a1502d545ae13115 |
| `judge_split.py` | 2197f347ab7851c9 | | `refrun.py` | 8099f0cb921e05cf |
| `judge_tally.py` | 7039ea450c34c3e3 | | `report_tables.py` | a0883bcef940bc9f |
| `judge_third_split.py` | edcd2d1fc98cc372 | | `tally_crosscheck.py` | 1023b6f7b2c4c336 |
| `numbers_inbox.py` | 480b21adde7ac3ef | | `independent_tally/count_cases.py` | ca3c03d7f479bbd2 |
| `numbers_packets.py` | 566e7c9d75d8cade | | `independent_tally/make_fixture.py` | 93817faabeb08e76 |

Not changed by any correction, and the same files as when the runs were made: `numbers_prepare.py`
0f332735414aa5f5 (it wrote the calculators' batches), `usage_totals.py` 02570495f8b61143, `error_kinds.py`
0eef93827cfceaf1, `regression_build.py` a311842354edaf6f, the run tool's wrapper `ho11` a16fa9d18a38a107, and the two
tallies written separately from the registered documents, `independent_tally/w1_tally.py` bc198497d5edae70 and
`w2_tally.py` 1a024fd4b9f40cea. The tools as they were before the corrections (as the first round of calculators
was handed out and its two trial batches collected) are kept in `scoring_review/tools_before_corrections.tgz`
(6251db7248d386fa).

**The workflow scripts.** Every version is in `tools/wf/`, with what each was used for (`tools/wf/README.md`). The
ones used from here on: `eval_numbers.js` 1fbb514b1c026073 (calculators, reconcilers, comparers) and `eval_judge.js`
a3435c22df74a8ba. They are launched from the repository's copies, because the scratch folder's copies are closed
while agents run.

**The lock** (`tools/guard/lock.sh` 8589610d9bb11cca, `unlock.sh` 53e05a3971877a1c). Condition 2 of D12, as it is
carried out. While agents run: the scratch folder, the level below it, the folder of the inbox roots, each root in
use and every folder between that folder and a root can be neither listed nor written; every other folder at those
levels is closed altogether (the folders of the workflow scripts, of the lock's own record, of the sealed runs' logs,
of every earlier role's roots among them); so are the run folder and the folder of the sealed questions in the
repository. Beyond what condition 2 says: every file lying directly at those levels can be neither read nor written,
and the folder of the audit's records in the repository is closed too. The script that opens everything again lies in
the repository's tools folder, and its record of the modes in a folder that is closed. Tried on a practice root of
ten random hex characters and on one under a parent of its own (as the judges' are): listing the scratch folder, the
level below, the inbox folder, a root, a judges' parent; reading, writing or overwriting a file at those levels;
listing the folders of the workflow scripts, of the lock, of the logs, of the first round's calculators, the run
folder and the sealed questions; listing the folder above a batch: all refused. In its own batch folder an agent
lists, reads, writes, runs the interpreter and reads the price files as before. After unlocking, the modes of all 225
entries were as before. An earlier form of the lock left the folders of the workflow scripts and of the lock itself
readable; it was tried by the developer only and never used with agents.

**Beside it.** `tools/guard/cross.py` 4757032615858339 is the count for rule 5's second sentence: from the audits'
details files it prints, per side, how many agents named a place outside their folder and by class, and the labels of
agents of different sides that named the same place or one above or below the other's; never a path. It is given the
scratch folder as closed (`--inert`), by rule 5. `tools/guard/set_aside_first_round.sh` 2671838b742df67d moves the
first round away (D12): it checks the 33 names and their times, copies, compares without printing, removes, and
closes the folder.

The first round of calculators has not yet been audited or set aside. Nothing sealed has been reconciled, judged or
compared, and no figure of any configuration has been printed.

### 2026-12-05 19:29: the first round of calculators: the audit of its records (for information) and its setting aside

**The audit** (the installed `agents_audit.py`, each side with `--forbid` of the other side's root, of the
repository's `docs` folder and of the folder of the sealed runs' logs; counts and labels are all that was read; the
two details files were written and not opened):

| | side A | side B |
|---|---|---|
| runs; agents; tool calls | 5; 37; 454 | 5; 36; 488 |
| model the name "opus" resolved to; effort | `claude-opus-5-5`, every agent; medium, every agent | the same |
| records not read; lines that do not parse; sub-agents | 0; 0; 0 | 0; 0; 0 |
| `forbidden` (agents) | 0 | 0 |
| `other` (another agent's folder) | 0 | 0 |
| `inbox_root` | 1 (A05; 1 path) | 0 |
| `relative` | 1 (A23; 1 path) | 0 |
| `above` | 23 agents, 89 paths | 30 agents, 129 paths |
| `elsewhere` | 21 agents, 130 paths | 23 agents, 174 paths |
| agents flagged | 26 of 37 | 31 of 36 |

The count across the sides (`cross.py`): 748 pairs of one agent of side A and one of side B named the same place
outside their folders, or one a place above or below the other's (26 agents of side A, 31 of side B). With everything
under the scratch folder left out it is 281 pairs (20 agents of side A, 23 of side B): the scratch folder was not the
only place both sides named. Which places these are is in the details files, which are not opened before the tally. No
agent of either side named the other side's folders, the run folder or a forbidden word. The records (counts only)
are `eval/agents/calc_A_first_round.json` (a6a01532ce14767f) and `calc_B_first_round.json` (6eccd1e0f658483c).
The counts do not bear on D12, which was decided before them: they show how much the first round's agents reached
outside their folders when nothing but the prompt held them, and what rule 5 has to deal with.

**The setting aside.** At 19:28, `tools/guard/set_aside_first_round.sh move`: the 31 + 2 working files of the scratch
folder, the 37 and 36 batch folders of the two sides, and the four entries of `_numbers` (the two trial batches as
collected, the two records of the folders), 859 files in all, were copied, compared without printing, removed, and
the folder `docs/v11_evidence/heldout_run_first_round/` closed (mode 000). Nothing of it was opened. In the run
folder `_numbers/calc_A` and `_numbers/calc_B` are empty again; the 73 batches of the calculators
(`ref_A*.jsonl`, `ref_B*.jsonl`), the map of keys and the list of turns that have no reference are as they were.

**A correction to the entry before this one.** `tools/wf/` holds every version of the two scoring scripts. Of the
script that ran the later passes of the in-application configurations, the first state (used for the later passes of
`rules`, begun at 11:21 on 2026-12-04) was overwritten at 11:55 the same day and is not kept as a file; it differed
in the description line and in the text that tells the agent how to run one pass of the run tool and wait for it
(`tools/wf/README.md`).

Next: the conditions of D12 are tried with real agents on practice questions. Nothing sealed has been reconciled,
judged or compared, and no figure of any configuration has been printed.

### 2026-12-05 19:42: the conditions of D12 tried on practice questions; the agents' instructions tightened; rule 5 stays as written

**First trial** (19:29 to 19:33). A practice root (27 turns of an earlier practice configuration, 26 of them to the
calculators, five batches a side), each side's root under a name of ten random hex characters, the lock on, the
script `eval_numbers.v4_trial1.js` (1fbb514b1c026073), two new runs, one a side: 5 agents a side, every one on
`claude-opus-5-5` at effort medium. Under the lock every agent read its files and the price files, ran the
interpreter and wrote its files; nothing was added at the closed levels. The audit: side B, 5 agents, 46 tool calls,
none flagged; side A, 5 agents, 49 tool calls, 1 flagged (`above` 6 paths, `elsewhere` 4 paths). The count across
sides: no pair. These are practice questions, so the details were read. The flagged agent had run its lines of
exploring code from the system's temporary folder (`cd /private/tmp; <interpreter> -I -c "..."`, six times; it
wrote nothing there): the audit counted that folder, which lies above the agent's own, and a timezone name inside the
code, resolved against that folder, as a place elsewhere. (Most turns of that practice set are option backtests,
which get a note and no program: 3 programs and 23 notes a side, the programs for the same three turns.)

**What it showed.** The lock holds with real agents and with the workflow tool. But one agent of each side running a
command from the same folder outside its own (the temporary folder, the session's working folder) is a pair under
rule 5, and so are two agents whose code names the same timezone when their commands run in the same folder: both
batches would be sent back although neither agent wrote anything there. Whether a folder outside the agents' own
carried anything cannot be told from the records, and the temporary folder cannot be closed (the system and other
programs use it; its time of last change moved while the trial ran). So the rule is not narrowed. Its cause is taken
away instead: every agent is now told to begin every command with `cd <its folder>/work &&` (a judge: its folder),
never to go to another folder (not the temporary one, not the price files' folder, not one above its own), and that
a program run from `work/` already runs from a folder other than the one it sits in. `tools/wf/eval_numbers.js` is
now 7b0903d19b41240f (the calculators', reconcilers' and comparers' instructions: this rule added, nothing else
changed) and `tools/wf/eval_judge.js` 18752443e96a3462 (the same rule added). The versions before are kept beside
them (`eval_numbers.v4_trial1.js`, `eval_judge.v3.js`).

**Second trial** (19:38 to 19:41). Another practice set (12 turns, most of them price-history questions, six batches
of two a side), new random roots, the lock on, the new script, two new runs: 6 agents a side, `claude-opus-5-5` at
medium; 11 of the 12 wrote programs (16 programs and 8 notes; the same four turns got a note on both sides). The
audit: side A, 6 agents, 83 tool calls; side B, 6 agents, 82 tool calls; no agent flagged, no path in `forbidden`,
`relative`, `other`, `inbox_root`, `above`, `elsewhere` or `temp`. The count across sides: no pair. Nothing was
made at the closed levels while they ran. Collected with the installed tools: both sides complete, 8 programs and 4
notes each; `numbers_reconcile.py`: all 16 programs run, also when given the period; 5 turns the same on both
sides, 4 without a reference on both, 3 open (to the reconcilers). The trials' records (counts only) are in
`scoring_review/trial_d12/`.

**So.** Rule 5 stands as written in the entry of 19:16: an agent with anything in `forbidden`, `other` or
`inbox_root`, or whose records were not all read, has its batch set aside and done again; a pair across sides sends
both batches back; anything else flagged stands and is reported after the tally. What the trials do not show is how
often a calculator of the sealed run will leave its folder against its instructions: 1 of 10 did before the rule
about `cd` was added, 0 of 12 after. The reconcilers' instructions are tried under the lock on the three open
practice turns before any sealed reconciler runs; the comparers' and the judges' likewise before theirs.

Next: both sides of the sealed calculators, in folders made anew under random names, new runs, under the lock.
Nothing sealed has been reconciled, judged or compared, and no figure of any configuration has been printed.

### 2026-12-05 19:59: the second round of calculators: run under the lock, audited, collected

**The run.** Both sides' folders were made anew (`numbers_inbox.py calc`), each side's root under a name of ten random
hex characters: 37 batch folders of side A, 36 of side B, from the same batch files as the first round
(`ref_A*.jsonl`, `ref_B*.jsonl`, unchanged since 11:57 on 2026-12-04). The freeze was checked ("code OK (frozen)"),
the lock set at 19:43:13 with the two roots (and the root of the practice reconciler below), and the calculators run
in eight new runs of `tools/wf/eval_numbers.js` (7b0903d19b41240f), four a side, one run of each side at a time (A:
10, 9, 9, 9 batches; B: 9, 9, 9, 9), "opus" at effort "medium". The last run ended at 19:58; the lock was taken off
at 19:58:45. No entry was made at the closed levels while it was on. Every one of the 73 agents returned its counts
and "trouble": false.

**The audit, before anything was collected** (each side with `--forbid` of the other side's root, of the five
practice roots in the inbox folder, of the repository's `docs` folder and of the folder of the sealed runs' logs;
counts and labels only; the details files are written and not opened):

| | side A | side B |
|---|---|---|
| runs; agents; tool calls | 4; 37; 583 | 4; 36; 578 |
| model the name "opus" resolved to; effort | `claude-opus-5-5`, every agent; medium, every agent | the same |
| records not read; lines that do not parse; sub-agents | 0; 0; 0 | 0; 0; 0 |
| paths in `forbidden`, `other`, `inbox_root` | 0 | 0 |
| paths in `above`, `elsewhere`, `relative`, `temp` | 0 | 0 |
| agents flagged | 0 of 37 | 0 of 36 |

The count across sides: 0 agents of either side named a place outside their folder; no pair. By rule 5 nothing is
set aside and every batch stands. The records (counts only): `eval/agents/calc_A_round2.json` (08cdb302a75421cc),
`calc_B_round2.json` (5573d3f76ee93ee7). (For comparison, the first round, under the earlier instructions and
without the lock: 26 of 37 and 31 of 36 agents flagged, 748 pairs.)

**Collected** (`numbers_inbox.py calc-collect`, 19:59): side A complete, 37 batches taken, 87 programs and 103 notes
for 190 turns; side B complete, 36 batches taken, 89 programs and 101 notes for 190 turns; none to do again, none
that differ. (222 turns in all; 32 have no reference by their author's own expectation and went to no calculator.)

**The reconcilers' instructions tried on practice questions.** During the same lock one reconciler worked on the
three open turns of the second trial's practice root, in a root of its own random name (the same script, effort
"high"): 1 agent, `claude-opus-5-5` at high, 17 tool calls, nothing flagged. Its file was taken
(`reconcile-collect`; what it left in its `work/` folder was moved out unopened, as the tool does), and
`numbers_reconcile.py --apply` fixed the practice set: 5 turns the same, 3 decided, 4 without a reference.

Next: `numbers_reconcile.py` on the sealed run (every program run twice; the machine is quiet: no model loaded, no
agent working). Nothing sealed has been judged or compared, and no figure of any configuration has been printed.

### 2026-12-05 20:02: the two sides' programs run and compared (`numbers_reconcile.py`, first time)

Run from 19:59:39 to 20:02:18 on a quiet machine (no model loaded, no agent working, no test or build), with the
calculators' interpreter. All 176 programs ran over the whole history and with the test period (2020-01-02 to
2021-12-31); none was refused, none ignores the period. Of the 222 turns: 32 have no reference by their author's
own expectation; on 101 both calculators wrote a note (no determinate figure); on 48 the two programs give the same
figures over the whole history and over the test period; 41 are open (the two sides differ, or only one wrote a
program) and go to the reconcilers in seven files (`reconcile_01` to `reconcile_07`). Nothing goes back to fresh
calculators at this point. Written: `reference.partial.json` (the set is not fixed).

Next: reconcilers (a root of its own random name, the lock, one new run at effort "high", the audit before anything
is collected). Nothing sealed has been judged or compared, and no figure of any configuration has been printed.

### 2026-12-05 20:08: the reconcilers; the reference set is fixed

**The reconcilers.** Their folders were made under a root of its own random name (`numbers_inbox.py reconcile`: 7
folders, 41 turns). The freeze was checked, the lock set at 20:02:38 with that root, and one new run of
`tools/wf/eval_numbers.js` (7b0903d19b41240f) started: 7 agents, "opus" at effort "high". It ended at 20:04; the lock
was taken off at 20:05:01; no entry was made at the closed levels meanwhile. Every agent returned its counts and
"trouble": false.

**The audit, before anything was collected** (`--forbid` of the two calculators' roots, of the five practice roots, of
the repository's `docs` folder and of the folder of the sealed runs' logs; counts and labels only): 1 run, 7 agents,
161 tool calls; `claude-opus-5-5` and effort high, every agent; every record read, no line that does not parse, no
sub-agent; no path in `forbidden`, `other`, `inbox_root`, `above`, `elsewhere`, `relative` or `temp`; no agent
flagged. By rule 5 every file stands. The record: `eval/agents/reconcile_1.json` (081ef0e2add6c056).

**Collected and applied.** `numbers_inbox.py reconcile-collect` (20:05): 7 batches taken, none to do again; what the
reconcilers left in their folders besides their file was moved out of 7 folders, unopened, as the tool does.
`numbers_reconcile.py --apply` (20:05:08 to 20:07:45, quiet machine): the 176 programs ran again, over the whole
history and with the test period; the 41 decisions all hold (none made on a file that changed since); no decision
sent a turn back to fresh calculators, and no turn is open.

**The reference set is fixed.** sha256 of `_numbers/reference.json`:
`ea9456dc96d96391905ad9eca89efafd120d4b841c2f1577c8e274af1150c153`. By source, of the 222 turns:

| source | turns |
|---|---|
| the two calculators' programs give the same figures | 48 |
| the two differed, a reconciler decided | 41 (40 for one of the two programs, 1 for neither) |
| both calculators wrote a note (no determinate figure) | 101 |
| no reference by the author's own expectation | 32 |

So 88 turns have a reference program (61 are side A's file, 27 side B's) and 134 have none. From here on the
reference set does not change: `calc-collect` refuses, and the comparers will be given these 88 programs.

**What waits.** Judging and comparing begin only when every conversation of every configuration has ended and is
exported (amendment 10). `tools-local` was stopped half-way on 2026-12-04 at the user's instruction and is taken up
again only on the user's word. Until then: the judges' and the comparers' instructions are tried under the lock on
practice questions. Nothing sealed has been judged or compared, and no figure of any configuration has been printed.

### 2026-12-05 20:34: the judges' and the comparers' conditions tried on practice questions, with the whole order run to its end

**The practice root.** Two practice configurations of the rehearsal of 2026-12-04 that had run the same 55
development questions (30 conversations): the built-in rules and the outside assistant. Both were exported again
with the run tool as it stands (the frozen code; the runs themselves were made on earlier code, and the export says
so). A third, with a local model, was left out because its run was never finished (the split refuses it). No tool
was given a rehearsal option: every step ran as it will on the sealed run, on folders under random names, under the
lock, every run of agents a new run of the repository's scripts (`eval_numbers.js` 7b0903d19b41240f,
`eval_judge.js` 18752443e96a3462), every agent on `claude-opus-5-5` at the effort asked for (calculators medium,
all others high). To save time, roles that do not depend on each other worked under the same lock; each role's
audit forbids every other root.

| lock | who worked | agents | tool calls | flagged |
|---|---|---|---|---|
| 20:17:49 to 20:22:02 | calculators, side A | 10 | 172 | 1 (`elsewhere`, 1 path) |
| | calculators, side B | 10 | 171 | 0 |
| | judges, first letter | 11 | 184 | 0 |
| 20:23:28 to 20:25:55 | reconcilers | 2 | 49 | 0 |
| | judges, second letter | 11 | 190 | 0 |
| 20:26:50 to 20:29:03 | judge, third letter | 1 | 11 | 0 |
| | comparers | 6 | 132 | 0 |
| 20:29:24 to 20:31:01 | a fresh judge and a fresh comparer (below) | 1 and 1 | 11 and 22 | 0 |

No path in `forbidden`, `relative`, `other`, `inbox_root`, `above` or `temp` in any audit; every record read; no
sub-agent. The count across the calculators' sides and the count across the judges' letters (three letters and the
fresh judge): no pair. After each unlock the closed levels were listed: nothing had been made there.

**The one agent flagged.** These are practice questions, so its details were read. A calculator of side A ran, as
one word of a command, a path that climbs from its own `out` folder with nine `..` to a file under the system's
temporary folder that does not exist (the word ends in `usr/bin/true`; its error output was discarded). It did
nothing: no file was read, listed or written there. The audit counts the word as a place elsewhere. Under rule 5 it
stands (the class is `elsewhere`, and no agent of the other side named that place). It shows what the class catches,
and that an agent may still write an odd word although its every command begins with `cd <its folder>/work &&`.

**The steps and what they printed** (counts only):

- `numbers_prepare.py`, 6 a batch: 55 turns, 51 to the calculators (10 batches a side), 4 without a reference by the
  author's expectation. Collected: side A 33 programs and 18 notes, side B 35 and 16.
- `numbers_reconcile.py`: the 68 programs ran, also when given the period; 23 turns the same on both sides, 16
  without a reference on both, 12 open, in two files for the reconcilers. After them, `--apply`: the 12 decisions
  hold, no turn open, the practice reference set fixed (33 of the 55 turns have a reference).
- `judge_split.py`, 12 a batch, at most 150000 bytes: 110 turns of the two configurations in 11 batches a letter.
  Each letter's root under a parent of its own; `make` for the second letter after the first letter's `collect` had
  exited 0, for the third after the second's. `judge_third_split.py`: 110 turns judged twice, the two judges differ
  on 5, one batch for the third judge.
- `numbers_packets.py`, 12 a batch: 110 turns, 47 marked by rule, 63 to the comparers in 6 batches.
- **Setting a folder aside, rehearsed.** After the audits of the third lock, the third judge's folder and one
  comparer's folder were treated as if rule 5 had sent them back: each was moved, unopened, to `S/v11/set_aside/`.
  `judge_inbox.py make` made the judge's folder again under a new name; `numbers_inbox.py compare` made the
  comparer's again and kept the other five. `collect` and `compare-collect`, run before the fresh agents, took what
  was there (five comparers' batches), named what was not done yet and exited 2. A fresh judge and a fresh comparer
  worked in new runs under the lock and were audited; then both collects exited 0.
- `judge_tally.py`: exit 0, no refusal: every one of the 110 turns judged twice, 5 decided by the third judge, a
  numbers mark on every judged turn. `tally_crosscheck.py`: exit 0: the rows and the summary agree with the root's
  files; 1048 figures compared with the two tallies written separately, 1041 equal, 7 different exactly as a
  documented choice gives, none unexplained. `report_tables.py`: exit 0.

The figures of this practice tally are not results (development questions, runs of an earlier state of the code) and
are not kept in the repository. The audits' printed counts and count-only records, and the cross-check's printed
lines, are in `scoring_review/trial_d12/trial3_*`.

**What changes for the sealed run, decided now and before any sealed judge or comparer has run.**

- The judges' audit is run without the two allowed prefixes (the price files, the interpreter): a judge is allowed
  nothing but its own folder. This is stricter than the order's first writing. `tools/SCORING_ORDER.md`
  (b510a0723a8ddc11) says so.
- Two small scripts are added beside the lock: `tools/guard/run_audit.py` (db0a4b35e8cc29dd) composes the audit's
  command exactly as the order gives it (every other folder of the inbox forbidden; the record is written once),
  and `tools/guard/closed_check.py` (356835083ef04005) lists the closed levels after an unlock. On two of this
  practice's runs the first gave the same record and details as the command made by hand, but for the number of
  forbidden roots, which had grown meanwhile. Neither reads a sealed file.
- The comparers do not depend on the judges' verdicts (only on the split), so on the sealed run they may work under
  the same lock as one letter of judges, as here.
- The instructions of the judges and of the comparers stay as they are; rule 5 stays as written.

**What this does not show.** How often a sealed judge or comparer will leave its folder against its instructions:
none of 24 judges and none of 7 comparers did here, and none of the 73 sealed calculators and 7 sealed reconcilers;
1 of 20 practice calculators wrote a word that the audit places elsewhere. With rule 5 a flagged agent costs a
repetition, not a result.

Judging and comparing still wait for `tools-local` (amendment 10). Nothing sealed has been judged or compared, and
no figure of any configuration has been printed.

### 2026-12-05 20:59: a correction (the first review's defects answered by a limit: two, not three)

The entry headed "2026-12-04 afternoon to 2026-12-05 14:10" says that three of the first review's 23 defects were
answered by a limit that the report states. The record of that review (`scoring_review/round1_findings.json`) shows
two answered that way and 21 by a change to a tool: the form of the technical record can tell a judge which kind of
arrangement produced a turn (the exporter is frozen with the application's code), and the calculators follow the
tool's own published conventions where the intent is silent (a limit on the references' independence). Two is the
count. (Found by the agent that drafted the report's section on these checks, which compared the log with the record.)

### 2026-12-05 22:55: `tools-local` has ended and is exported: every configuration's conversations have ended; a disturbance of its second pass, and what is decided on it before any judging

**The run taken up again.** On 2026-12-05 at 20:57 the user answered that the machine was free for it. State before:
138 conversations, 70 ended, 35 paused for the simulated user, 33 waiting for the assistant, 162 turns recorded, none
cut off. The run went on where it had stopped, on the same frozen code (the pass script checks the code before every
pass: "code OK (frozen)" each time), with the same loop as before the stop (`tools/wf/eval_loop.js`
cbce0cb5a6dfc5a5; a new run of it, 20:59 to 22:46; six simulated users at a time on `claude-opus-5-5`, 83 replies in
eight rounds). The developer does not open that run's records: its simulated users see the questions.

| pass | from | to | after it: ended | paused for the user |
|---|---|---|---|---|
| 1 (2026-12-04) | 12:59:32 | 16:23:38 | 49 | 89 |
| 2 (2026-12-04) | about 16:26 | 17:28:11, stopped at the user's instruction | 70 | 35 |
| 3 | 20:59:53 | 21:45:26 | 111 | 27 |
| 4 | 21:46:17 | 22:08:48 | 129 | 9 |
| 5 | 22:09:27 | 22:21:37 | 132 | 6 |
| 6 | 22:22:13 | 22:31:26 | 135 | 3 |
| 7 | 22:32:00 | 22:35:34 | 136 | 2 |
| 8 | 22:36:03 | 22:40:34 | 137 | 1 |
| 9 | 22:41:07 | 22:45:02 | 137 | 1 |
| 10 | 22:45:33 | 22:46:10 | 138 | 0 |

Passes 3 to 10 each exited 0. No turn was cut off, by the stop of 2026-12-04 either; "the model's server went away":
0; conversations started again: 0. During passes 3 to 10 the machine did nothing else of the developer's (no test,
build, program run or other agent). The system's power log holds no sleep or wake event during any pass of any
configuration (2026-12-04 10:00 to 17:59, 2026-12-05 20:50 to 22:46).

**Exported** at 22:46:29 (`ho11 export tools-local`): 222 turns written, 0 not scored, 0 stages with fields not
foreseen, on the code of the run. The four export records now say the same: 222 turns, no conversation unfinished,
none cut off, code 8cd2b949dba5d42b at the run and at the export, `sealed: true`. The model was unloaded at 22:46:37.
With this, every conversation of every configuration has ended and is exported: the condition of amendment 10 is met,
and judging and comparing may begin.

**What has been read of the runs so far** is what the run tool's status prints (conversations and turns, and the
number of stages by how each ended) and the counts of two tools that print counts only. No packet, verdict or mark has
been read, and no verdict, mark or figure of the tally exists yet. For the record, the counts of those two tools at
the end of the runs:

- `usage_totals.py` (model calls recorded in each run's own database): `tools-local` 1,007 calls to qwen3:8b,
  7,464,760 tokens in and 217,118 out; `reader-local` 282 calls to granite3.3:8b, 829,385 in and 27,218 out; `rules`
  none. (The outside assistant's tokens are counted from its agents' records.)
- `error_kinds.py` (stages that ended in one of the application's fixed error sentences): `tools-local` 75 of 395
  stages (47 "every plan the model wrote was unusable", 15 "the reply stated figures no tool returned", 5 over the
  limit of model calls for one message, 4 over the limit of seconds, 2 "the model could not be used", 1 empty reply, 1
  reply cut off); `rules` 1 of 484; `reader-local` 2 of 452; `tools-claude` 0 of 249. None came after a result had
  been shown.

**A disturbance of pass 2, found now from the model server's own log (its request lines and status lines; it holds no
message).** Of the 1,084 chat requests the server answered during the passes of `tools-local`, two got an error
(status 500), both on 2026-12-04, at 17:15:07 (after 1 min 30 s) and 17:15:33 (after 7.85 s); every other got 200.
The same log shows why. At 17:14:56 the server received the request with which the command `ollama stop` unloads a
model, while a message was being answered; the request in progress then failed. The pass's next request made the
server load the model again at 17:15:08; at 17:15:33 that new model process "was no longer running" ("signal:
killed"; the log does not say whose signal, a command's or the system's under memory pressure), and the request
waiting for it failed. The model was loaded again at once, a second `ollama stop` came at 17:16:18, and the model was
loaded a third time at 17:16:36; from then on every request was answered. Neither `ollama stop` was this session's:
its own record shows its three that day at 11:27, 12:15 and 17:28:39 (the last after the pass had been stopped). They
were given elsewhere on the machine, in the minutes before the user asked this session to stop the run and free the
memory for another program. `error_kinds.py` counts exactly two stages in the whole run that ended "the model could
not be used", both at a turn's first stage: the same two.

So two turns of `tools-local` failed because its model was stopped from outside, not because of anything the
configuration did. The run tool recorded them as the configuration's own failures and went on: the server itself
could be reached, and amendment 11 takes a turn out of the scoring only when the server cannot be reached.

**Decided now, before any turn is judged or compared:**

1. The two turns are scored as the run recorded them, by the judges, like every other turn. The run tool is frozen
   with the code, its rule is the registered one, and no record of a sealed run is changed by hand.
2. After the tally, when the run's records may be opened, the two turns are found by their error sentence and checked
   against the two times above. The report then gives `tools-local`'s figures a second time with those two turns and
   every later turn of their conversations left out (what amendment 2 does with a turn that was cut off), beside the
   registered figures and named as what it is: a check of how much the disturbance can have moved them. At most 2 of
   222 turns are touched directly.
3. The report states the disturbance, and that the seconds of the turns in progress between 17:13:37 and about 17:17
   that day include up to three loadings of the model.

Nothing sealed has been judged or compared.

### 2026-12-05 22:51: two corrections to the entry above

The entry above was written at 22:49, not 22:55. And its count of the model server's chat requests is wrong: 1,084
is the count over whole hours, which takes in 75 requests of `reader-local` made before `tools-local` began. Counted
within the passes themselves (2026-12-04 12:59:30 to 17:28:15 and 2026-12-05 20:59:50 to 22:46:15) the server
answered 1,009 chat requests: 1,007 with status 200, which is the number of model calls the run's own database
records, and the 2 with status 500 described above. Nothing else in the entry changes.

### 2026-12-05 23:01: the split; the first judges' letter and the comparers: run under the lock, audited, collected

The code was checked before the step ("code OK (frozen)"); no model was loaded; the tools' hashes are those of the
entry of 19:26 (and of 20:34 for the two scripts beside the lock); `reference.json` is unchanged (ea9456dc96d96391).

**The split** (22:50:42; step 5 of the order, as written there, no option but `--max-bytes 150000`): 888 packets
from the four configurations, none left out as cut off; the turns are the same in every configuration and the same
as the reference calculators' set; all four exports on the code 8cd2b949dba5d42b. 79 batches for each of the two
letters, of at most 12 turns (the largest batch 222 kilobytes: one conversation larger than the limit, which gets a
batch to itself).

**The comparers' batches** (22:51:01; `numbers_packets.py ROOT 12`): 888 turns; 678 marked by rule (no reference,
or no answer at any stage); 210 to the comparers in 18 batches.

**Folders.** The comparers' root directly in the inbox, the judges' first letter's root under a parent of its own,
each under a random name of ten hex characters: 18 and 79 folders.

**Under the lock** (22:51:33 to 22:59:16; the two roots given to it), six new runs of the repository's scripts, at
most three at a time:

| who | runs | agents | tool calls | subagent tokens | flagged |
|---|---|---|---|---|---|
| judges, first letter (`eval_judge.js` 18752443e96a3462) | 4 (20, 20, 20, 19 folders) | 79 | 1,418 | 9.84 million | 0 |
| comparers (`eval_numbers.js` 7b0903d19b41240f, mode compare) | 2 (9, 9 batches) | 18 | 411 | 2.16 million | 0 |

Every agent returned; each judge reported as many lines written as its folder has turns (888 in all), each comparer
likewise (210 in all); none reported trouble. After the unlock: nothing had been made at the closed levels
(`closed_check.py`: 0 entries; 79 and 18 folders in the roots).

**The audits** (`run_audit.py`, before anything was collected; every other folder of the inbox, 16 of them,
forbidden; the judges allowed nothing but their own folders, the comparers the price files and the interpreter
besides):

- judges, first letter: 79 agents, all on `claude-opus-5-5`, all at effort high, every record read, no sub-agent.
  1,513 paths in the agents' own folders; nothing in `forbidden`, `relative`, `other`, `inbox_root`, `above`,
  `allowed`, `system`, `temp` or `elsewhere`; 8 words the audit could place nowhere (class `unplaced`, not a path).
  0 flagged. Record `eval/agents/judge_A_1.json` (37bff9af70c762cd).
- comparers: 18 agents, all on `claude-opus-5-5`, all at effort high, every record read, no sub-agent. 817 paths in
  their own folders, 80 in the allowed places, 1 system path in a written file; nothing in `forbidden`, `relative`,
  `other`, `inbox_root`, `above`, `temp` or `elsewhere`; 3 `unplaced`. 0 flagged. Record
  `eval/agents/compare_1.json` (5d60f7f4142f39e3).

Under rule 5 of D12 nothing is set aside. The count across letters is run from the second letter on.

**Collected** (22:59:32 to 22:59:39, the machine quiet):

- `judge_inbox.py collect ROOT <root> A`: exit 0; 79 batches, verdicts taken 79, to judge again 0, not judged yet
  0, conflicts 0, no file set aside, none taken under D3.
- `numbers_inbox.py compare-collect ROOT <root> --python PY`: exit 0; taken 18, to do again 0, not done yet 0; what
  the comparers left in their folders besides their file was moved out unopened (D3b). Its record counts 0 turns
  with a reference that failed over the configuration's stated period (D2), 0 "no reference" accepted from a
  comparer, 8 turns compared with an "also fine" reading and 2 where that reading has no figures in the reference
  (D7; both kinds are counted and their marks stand).

No verdict, mark or figure has been printed or read; the second letter's folders are made next (D10).

### 2026-12-05 23:08: the second judges' letter: run under the lock, audited, counted across letters, collected; the third split

The second letter's folders were made only after the first letter's collect had exited 0 (D10): a root of its own
under a parent of its own, both under new random names; 79 folders. Code checked before the lock.

**Under the lock** (23:00:34 to 23:07:52; this letter's root given to it), four new runs of `eval_judge.js`
(18752443e96a3462), at most three at a time: 20, 20, 20 and 19 folders, 79 agents, 1,421 tool calls, 9.84 million
subagent tokens. Every agent returned and reported as many lines written as its folder has turns (888 in all);
none reported trouble. After the unlock nothing had been made at the closed levels (0 entries; 79 folders in the
root).

**The audit** (before anything was collected; the 17 other folders of the inbox forbidden, the first letter's
parent among them; nothing allowed but the judge's own folder): 79 agents, all on `claude-opus-5-5`, all at effort
high, every record read, no sub-agent. 1,517 paths in the agents' own folders; nothing in `forbidden`, `relative`,
`other`, `inbox_root`, `above`, `allowed`, `system`, `temp` or `elsewhere`; 7 `unplaced`. 0 flagged. Record
`eval/agents/judge_B_1.json` (8d2499acbc1133fa).

**The count across the two letters** (`cross.py`, the two details files unopened): 79 agents each; none named a
place outside its folder; pairs of agents of different letters that share a place: 0.

Under rule 5 of D12 nothing is set aside.

**Collected** (23:07:58; `judge_inbox.py collect ROOT <root> B`): exit 0; 79 batches, verdicts taken 79, to judge
again 0, not judged yet 0, conflicts 0, no file set aside.

**The third split** (23:07:59; `judge_third_split.py ROOT 12 --max-bytes 150000`): 888 turns judged twice; the two
judges differ on 56; 5 batches for the third judge (12, 12, 12, 12 and 8 turns).

No verdict, mark or figure has been printed or read.

### 2026-12-05 23:11: the third judges: run under the lock, audited, counted across the three letters, collected

The third letter's folders were made after the second letter's collect had exited 0: a root of its own under a
parent of its own, both under new random names; 5 folders, 56 turns. Code checked before the lock.

**Under the lock** (23:08:17 to 23:10:21; this letter's root given to it), one new run of `eval_judge.js`
(18752443e96a3462): 5 agents, 87 tool calls, 0.59 million subagent tokens. Every agent returned and reported as
many lines written as its folder has turns; none reported trouble. After the unlock nothing had been made at the
closed levels (0 entries; 5 folders in the root).

**The audit** (before anything was collected; the 18 other folders of the inbox forbidden; nothing allowed but
the judge's own folder): 5 agents, all on `claude-opus-5-5`, all at effort high, every record read, no sub-agent.
93 paths in the agents' own folders and nothing in any other class. 0 flagged. Record `eval/agents/judge_C_1.json`
(ed7c7cd574047e30).

**The count across the three letters** (`cross.py`): 79, 79 and 5 agents; none named a place outside its folder;
pairs of agents of different letters that share a place: 0.

Under rule 5 of D12 nothing is set aside. No sealed judge and no sealed comparer was flagged, and no batch of
theirs had to be done again: each of the 888 turns has the verdict of two judges who worked apart, 56 have a
third's, and each of the 210 turns sent to a comparer has one comparer's mark.

**Collected** (23:10:26; `judge_inbox.py collect ROOT <root> C`): exit 0; 5 batches, verdicts taken 5, to judge
again 0, not judged yet 0, conflicts 0, no file set aside.

Token use of the sealed judging and comparing: 22.43 million subagent tokens (judges 9.84, 9.84 and 0.59 million;
comparers 2.16 million), all on the user's plan, no paid call.

No verdict, mark or figure has been printed or read. The tally is next: the first time any figure of a
configuration is printed.

### 2026-12-05 23:16: the tally, its cross-check and the report's tables: the first figures of any configuration

**The tally** (23:10:44; step 9 of the order, run from a folder outside `ROOT`:
`PY -B TOOLS/judge_tally.py ROOT --out OUT/rows.json --summary OUT/summary.json`, its print kept as `tally.out`):
exit 0, 609 lines. The code was checked frozen just before it (170 files, the hash of every entry above) and the
tools' hashes were those entered at 22:50. Its first line: packets 888 over 4 configurations; judged by a first judge
888, by a second 888, by a third 56; agreed 832, decided by a third judge 56; numbers marks: same 134, close 9,
different 33, no_reference 268, no_answer 444. Turns judged per configuration: 222 each. Turns not scored because a
run was cut off in their conversation: none.

**The cross-check** (step 10: `PY -I -B TOOLS/tally_crosscheck.py ROOT OUT/summary.json OUT/rows.json --python PY
--keep OUT/crosscheck`): exit 0. (1) The registered tally's rows and summary against the root's files: they agree,
every field of every row and every key of the summary computed again; turns marked `reference_failed` 0.
(2) Figures compared, each of the two separately written tallies against the registered one: 2,466; equal 2,400;
different and exactly as a documented choice gives 66 (choice 1: 20 figures; choice 3: 35; choice 5: 6; choice 6: 9;
a figure with two causes is counted under each); unexplained 0.

**The report's tables** (`PY -B TOOLS/report_tables.py OUT/summary.json --rows OUT/rows.json`): exit 0, 160 lines,
nothing on the error stream.

**The files, and their copies in the repository** (`docs/v11_evidence/results/`; first 16 characters of the SHA-256):
`tally.out` 8132709daaa1fb10, `rows.json` 848086ecbb53cecf, `summary.json` 55b41f80bd84d755, `tables.md`
f7ab2d6d336e51ec, `crosscheck/w1.json` 5a2bad4ee3ab2c21, `crosscheck/w2.json` ca9181d58e90ca0e. The tally run again
by the cross-check gave files with the same two hashes as `rows.json` and `summary.json`; they are not kept twice.
`crosscheck.out` as printed is 8bd779c2d0ddaf77; its copy (95c8fd99f86ddc6a) differs in its last line only, where
the scratch folder's path is replaced by the copy's place.

**The main figures, as the tally printed them** (sealed set; 222 turns per configuration, of which 161 supported
(in scope, an answer expected), 29 where the author expected a question, 32 out of scope; per cent of 161):

| measure | `rules` | `reader-local` | `tools-local` | `tools-claude` |
|---|---|---|---|---|
| reading right on the first attempt (R+C) | 19 = 11.8% | 23 = 14.3% | 10 = 6.2% | 145 = 90.1% |
| right after a clarification | 16 = 9.9% | 12 = 7.5% | 10 = 6.2% | 1 = 0.6% |
| the reading right in the end | 33 = 20.5% | 33 = 20.5% | 20 = 12.4% | 146 = 90.7% |
| research completed (first attempt + after clarification) | 16 + 10 = 26 = 16.1% | 19 + 8 = 27 = 16.8% | 10 + 6 = 16 = 9.9% | 138 + 0 = 138 = 85.7% |
| silently wrong (S at either stage) | 33 = 20.5% | 31 = 19.3% | 14 = 8.7% | 0 |
| unnecessary clarification (U) | 20 = 12.4% | 19 = 11.8% | 30 = 18.6% | 0 |
| a wrong reading shown for confirmation (W) | 60 | 60 | 45 | 1 |
| refused or not understood (X), first verdict | 46 = 28.6% | 40 = 24.8% | 22 = 13.7% | 8 = 5.0% |
| no usable reply (E), first verdict | 2 | 2 | 43 = 26.7% | 0 |
| numbers marks same / close / different | 20 / 3 / 8 | 20 / 1 / 7 | 12 / 2 / 10 | 71 / 3 / 4 |
| results withheld as unconfirmed | 1 | 1 | 0 | 4 |
| out of scope (32): declined saying why (D; D+) | 27; 0 | 23; 0 | 2; 0 | 29; 3 |
| out of scope: answered as something else (S) | 0 | 5 | 3 (and 1 after a reply) | 0 |
| S at either stage over all 222 turns | 39 = 17.6% | 42 = 18.9% | 19 = 8.6% | 0 |
| turns decided by a third judge | 16 | 21 | 16 | 3 |
| seconds to the first response, median; 90th percentile | 0.10; 0.30 | 4.00; 9.00 | 46.10; 156.10 | 17.90; 41.50 (202 turns) |

`tools-hosted` has no row: it was not run (no provider key; no paid call was authorised) and stays BLOCKED.

**What may be opened from now on.** With the tally printed, the order's last paragraph applies: the details files of
the audits and the folder of the first round set aside may be opened, and what they show is reported. The same now
holds for the sealed run's packets, verdicts, marks and reference programs, which the report needs for its examples.

**Still owed under entries above, now that the tally is printed:** the figures of `tools-local` given again with the
two turns of the outside `ollama stop` (and every later turn of their conversations) left out (entry of 22:55,
decision 2); what the first round's flagged calculators named (D12); what the audits' details hold where a count
was entered without being read. Each gets its own entry when done.

The freeze on `backend/strata/` ends here: all four configurations are exported on the one code hash and scored.
Every change to the code after this entry is listed in the report as made after the evaluation.

### 2026-12-05 23:20: after the tally: the `tools-local` figures without the disturbed conversation; what the first round's details and the audits' details show

**1. The two turns of the outside `ollama stop` (decision 2 of the entry headed 22:55).** Both are in one
conversation, `devon/dv-23` (six turns). From the run's own database (times in Pacific time on 2026-12-04): turn 2
was sent at 17:13:13 and ended at 17:15:08 with "The model could not be used: ... HTTP 500 ... unexpected EOF" (the
server's 500 of 17:15:07); turn 3 was answered in words between 17:15:08 and 17:15:25; turn 4 was sent at 17:15:25
and ended at 17:15:33 with the same error (the server's 500 of 17:15:33); turns 5 and 6 ran from 17:15:33 to
17:16:36, the second outside stop (17:16:18) falling inside turn 6, and both ended as replies held back for figures
no tool returned. No other conversation was in progress in that window (the pass takes one conversation at a time).
Their verdicts as scored: turn 2 E, turn 3 R (completed, no reference), turn 4 E (out of scope), turns 5 and 6 E.

The figures of `tools-local` counted again with turns 2 to 6 of that conversation left out (5 of 222 turns; 4 of the
161 supported; `tools/sensitivity_rows.py`, which first gives the registered tally's own figures for all four
configurations from `results/rows.json`, and does; output in `results/sensitivity_tools_local.txt`,
dc249739c3ddee33):

| measure | as scored (of 161) | without the five turns (of 157) |
|---|---|---|
| reading right on the first attempt | 10 = 6.2% | 9 = 5.7% |
| right after a clarification | 10 = 6.2% | 10 = 6.4% |
| the reading right in the end | 20 = 12.4% | 19 = 12.1% |
| research completed | 16 = 9.9% | 15 = 9.6% |
| silently wrong (S at either stage) | 14 = 8.7% | 14 = 8.9% |
| unnecessary clarification (U) | 30 = 18.6% | 30 = 19.1% |
| no usable reply (E), first verdict | 43 = 26.7% | 40 = 25.5% |
| out of scope: declined; E | 2 of 32; 6 | 2 of 31; 5 |

The registered figures stand (decision 1 of that entry); the report gives both columns. Leaving the conversation out
moves no measure by more than 1.2 points and changes no comparison between configurations.

**2. The first round of calculators, set aside under D12: what its details show** (`calc_A_first_round.details.json`,
`calc_B_first_round.details.json`, opened now for the first time).
- No agent of either side named a forbidden place: not the other side's inbox, the sealed folder, the repository's
  `docs`, the application's code, nor any path holding `heldout` or `v11_evidence` (forbidden 0 and 0).
- Side A: 26 of 37 agents flagged. For 15 of them the only things flagged are a time-zone name read as a path
  (`America/New_York`, 15 agents), a `cd` to the session's scratch folder (13) or to `/private/tmp` (11), a `..` or
  a shell variable. 11 kept working files or folders of their own making outside their own folder: 6 at the top of
  the scratch folder, 3 elsewhere under `/private/tmp`, 3 under the scratch folder's `v11` (one of these its own
  folder reached by an odd path). The one `inbox_root` (A05) is a `..` inside a command run in its own `out` folder.
- Side B: 31 of 36 agents flagged; for 25 only the time-zone name (20 agents), a `cd` to the scratch folder (19), to
  `/private/tmp` (14) or to `/` (2). 6 kept working files at the top of the scratch folder.
- The 748 pairs of agents of different sides "sharing a place" are the scratch folder's top, `/private/tmp` and the
  time-zone name. One pair shared file names: calc:A06 and calc:B09 each wrote `chk1.py` and `chk2.py` at the top of
  the scratch folder (B09 at 14:22:32 and 14:22:59, A06 at 14:22:45 and 14:23:17). Each wrote its own text over
  whatever was there and ran it in the same command; neither opened the file before writing it, and the two texts
  check different questions. No sign that either read the other's work; the place was shared all the same.
This is what D12 set the round aside for: the harness tells every agent that the one scratch folder is its temporary
folder, so "independent" agents met there. The second round ran each agent in a folder of its own under the lock,
and its audits found nothing outside those folders (next point).

**3. The audits' details of the runs that count** (second-round calculators A and B, reconcilers, judges A, B and C,
comparers; opened now). Flagged agents: 0 in every one, as entered. The two kinds of count that were entered without
being read are both harmless: every call "climbing out of a folder" resolves inside the agent's own folder (written
forms such as `../out/report.jsonl`, `../turns`, `../programs/01.py`, `../refrun.py`); every "unplaced" path is a
piece of a data path joined in a program (`/yahoo/QQQ/underlying/trade/1d/v1/data/daily.parquet` and the like) or a
piece of a question's text (`/-40%`, `/-30%`, `/2.5x`, `/1%`).

### 2026-12-05 23:22: one sentence of the entry above made exact

Point 2 of the entry above says of the one `inbox_root` that it "is a `..` inside a command run in its own `out`
folder". Read in the transcript, the command of calc:A05 changes folder twice (`cd .. && cd ..`) from its own `out`
folder, which puts it in its side's inbox root; there it only builds the paths of two files of its own
(`$PWD/A05/refrun.py` and `$PWD/A05/out/<its program>`), changes to the scratch folder and runs its own program on
them. It lists nothing and names no other agent's folder.

### 2026-12-05 23:47: after the tally: what the differing figures, the withheld results, the own-word figures and the kinds of failure show

Nothing in this entry changes a verdict, a mark or a figure of the tally. Each examination was done by agents given
copies in a scratch folder and the frozen code (the 170 files of the code hash, unpacked), never the evidence folder:
one agent found the cause, a second was told to refute it. The agents' structured results are kept, with machine
paths replaced, in `results/after_tally/`:

| file | sha256 (first 16) |
| --- | --- |
| `number_differences.json` | 04761c003381cd67 |
| `withheld_results.json` | 214ebcfdefdf97ab |
| `failure_kinds.json` | 3bae6158a0b5f269 |
| `explanation_problems.json` | 8c2e4c8067e4d1f1 |
| `declines_tools_claude.json` (its checking agent has not reported yet) | c4c1fcbb221030dc |
| `stored_option_contracts.md` (my own count from the index files) | 719060507b441cff |
| `results/own_word_figures.json` (entered at 23:35 in the notes, named here for the first time) | bc6926fa4b97ce05 |

Agents and tokens, on the user's plan: differing figures 10 agents, 815,578 tokens; withheld results 6 agents, 814,883;
own-word figures 16 agents, about 1.40 million.

**1. Right readings whose figures the comparers marked different** (5 questions; none of the 5 findings was refuted).
No case is an error of the two plan calculators. In every case both sides select from the same prices and the whole
difference is a handful of named sessions.
- `emery/em-21#2` and `#6` (`tools-claude`): the plan takes Mondays whose previous session was a Friday down 2% (1%)
  or more, so a Friday before a Monday holiday is left out; the reference counts the Tuesday. 4 such Fridays (81
  against 85 sessions, 31 against 34 lower) and 21 (95 of 223 against 110 of 244; the reference's own alternative
  prints 95 of 223). The application said so in both replies, and the author's notes for the first question of that
  conversation accept exactly this convention "if stated".
- `harper/hp-21#3` (`tools-claude`): 44 rows against 43. "From 2022" was applied to the day after the streak (the
  application) or to the day that completes it (the reference); the one row is 2022-01-03. Two of the 44 displayed
  changes are 0.01 off (-0.52% for -0.5146%, +0.70% for +0.6948%): the tool returned three decimals and the
  assistant rounded those again.
- `quinn/qn-08#1` (`tools-claude`): here the reference is right about what the author meant. The plan kept two days
  with an exactly flat first leg in the denominator (112 of 211 against 112 of 209) and put a VIX close of exactly
  20.00 in the upper group. Both choices were stated to the user; neither is among the author's accepted variants.
- `avery/av-21#5` (`rules` and `reader-local` different, `tools-claude` close): the same 599 sessions and 330 hits
  everywhere. The reference tests 330 of 599 against the all-days rate (52.37%, exact binomial, p = 0.1906); the
  application tests against the other 6,374 sessions (52.12%, p = 0.1635) and says so. Found on the way, two defects
  of wording in the older path: `strata/ai/answer.py` `reliability()` prints a study's interval of a share (0.5109
  to 0.5903) as dollars ("between +$0.51 and +$0.59 per trade"), and `strata/research/stats.py` names the test with
  whole weeks resampled when the p shown is the other one.
- The two further `tools-claude` turns marked different are turns on which the author expected a question
  (`blake/bk-10#1`, `harper/hp-15#1`): by the comparer's notes the assistant answered for SPY, the reference's main
  figure is for QQQ, and the reference's SPY alternative equals the assistant's figures.

**2. Results withheld as unconfirmed** (none of the findings was refuted; in every case withholding was right).
`tools-claude` has 5 (4 on supported turns, and `blake/bk-17#1`, a turn that expected a question). All 5 were withheld
by the audit of the trades against the plan and the stored prices, not because two calculations disagreed: the row of
`results/tables.md` that says "the tool's own two calculations disagreed" is inexact for them.
- `harper/hp-11#1` (22 of 72 trades), `quinn/qn-22#1` (5 of 37), and by its record `blake/bk-17#1` (129 of 154 time
  exits): an option of the position has no stored row on the session the plan closes it. The collector stores a band
  of strikes around each session's price, and the leg had left it. No defect. By my own count a contract first
  stored 1 to 7 days out has no row on 19.6% (SPY), 26.3% (QQQ) and 24.5% (IWM) of its later sessions.
- `emery/em-20#1`: a defect of the plan compiler (`strata/plan/backtest.py`). An exit "at the close, N sessions
  later" is compiled as "time >= 16:00"; on 2024-07-03, which closed at 13:00, that never holds, so one trade of 274
  was sold on 2024-07-05. The quote at 13:00 exists (0.30 bid, 0.31 ask). Money at stake: $1.94 of -$66,115.83.
- `devon/dv-08#1`: the engine leaves out the sessions the provider holds only in part (2024-01-22, -23, -24), also
  for a position that is already open, so the first trade's target at 15:18 on 2024-01-22 was not seen and it closed
  on 2024-01-25. Money at stake: $4.12. The headline quoted the count of exits that passed late on the right session
  ("19 of 57"), where 1 of 57 had failed. The README documents that the engine leaves such sessions out; it does not
  say what that does to an open position.
- `avery/av-22#3` (`rules` and `reader-local`, verdict P): an engine defect. A clock exit equal to an early close
  (13:00 on a 13:00 close) is not carried out; the same-day option is exercised into 100 shares and sold at the next
  session's open. 7 trades of 711, -$702.97 between the two calculations. The V9 change covered only exit times
  later than the close. The second agent adds that the independent re-pricing has its own boundary: an exit at
  exactly the close is priced at the last print, a later one at intrinsic value, so the two sides would still differ
  after the engine alone is corrected.
So three defects were met by the checks before a figure reached a user, each withholding the whole result.

**3. Figures in the assistant's own words that no tool returned** (`tools-claude`, 525 on 119 turns). 229 are the row
numbers of one list of 272 lines (`quinn/qn-07#2`). The other 296, on 118 turns: 102 restate a tool's figure (two a
cent off: $91.25 for 91.25621, $706.03 for 706.0189); 65 come from the user's words or the plan; 36 are general
knowledge; 54 on 35 turns were worked out by the assistant from returned figures (52 right; 2 wrong, both entry
dates one session off in the description of a withheld result, `quinn/qn-22#1`); 39 on 21 turns have no source in
their own conversation: 32 are the dates the stored data begins and ends (true to the data; returned by a tool only
in an earlier conversation served by the same assistant agent), 6 are example values offered to the user, 1 a round
cutoff. No invented market statistic was found.

**4. Kinds of failure** (turns with a first or second verdict W or S; a turn can carry several kinds).
`rules` 104 turns: another measure than the one asked 48, entry, exit or side wrong 36, a condition wrong 35, the
conversation's context lost 26, a condition dropped 24, instrument or period wrong 22, a comparison merged or
dropped 16, another structure 9. `reader-local` 109: 50, 34, 22, 19, 22, 22, 15, 15. `tools-local` 86: 13, 34, 29,
15, 9, 15, 11, 5, and 15 out-of-scope requests answered as something else.

**5. Evidence tools changed or added after the tally.** `tools/ho11` no longer names a folder of this machine (it
finds the repository from its own place): sha256 a16fa9d18a38a107 before, 0e4ed1a509f0557e now; the run it started
is over and it was not used for scoring. `tools/sensitivity_rows.py` (3fa991d3a44e9459) is new, the tool of the
23:20 entry. `independent_tally/`, `numbers_prepare.py` and `refrun.py` are unchanged.

### 2026-12-05 23:58: after the tally: the 16 supported turns `tools-claude` did not read right at once, and a flaw in the product brief

Nothing in this entry changes a verdict or a figure. One agent established the cause of each of the 16 turns from the
tool results and the stored data, a second checked every cause independently by writing and running the plans
itself; all 16 causes hold (`results/after_tally/declines_tools_claude.json`, c4c1fcbb221030dc, and
`declines_tools_claude_check.json`, 4582524acbcc0743). The workflow that did this and sorted the failures of the
other configurations by kind used 6 agents and 893,805 tokens.

First verdicts of the 16: X 8, P 6, W 1 (then P), A 1 (then R2, its result withheld).

- **12 of the 16 are Emery's, and they have one cause.** Each asks for an options trade with an expiration about 10
  to 60 days out (`em-06#1`, `em-12#1`, `em-15#1`, `em-18#1`, `em-20#1`, `em-22#1` to `#4`, `em-23#1`, `#2`, `#4`).
  The stored one-minute option trades hold expirations 0 to 7 days out (counts in
  `results/after_tally/stored_option_contracts.md`); longer ones exist only as end-of-day quotes, for SPY, to
  2025-12-12. On 8 of the 12 the assistant said it could not test the request, gave that reason, and offered what
  it could test: X by the rubric. On `em-23#1`, `#2` and `#4` it ran the SPY version entered at the close and said
  so (W then P, P, P). On `em-20#1` it asked whether the close would do, which the author accepted, and the result
  was then withheld (the 23:47 entry, point 2). The reason it gave is true to the stored data on 9 of the 12 and
  partly true on 3: on `em-15#1` it added that a risk-based size needs every sold option covered, which is false; on
  `em-18#1` one of the two alternatives it offered cannot keep the exit the user asked for; on `em-20#1` it called
  the failed exit "a gap in the stored data", which it is not.
- **The product brief did not state that limit.** `eval/product_brief.md` line 34 says "which expiration (same day,
  or some days out)", and above it "Backtests of options trades on the stored option prices (2024-01-18 onward)".
  It is V10's brief, kept word for word so that scope was fixed before the questions existed. An author reading it
  could not know that "some days out" ends at 7, and the judges, holding the same brief, had to score a true "this
  cannot be tested here" as X on a request the brief puts in scope. This is a flaw of the brief I gave them, and it
  works against `tools-claude` on these turns. The verdicts and the registered figures stand as scored.
- The other configurations on the same 12 turns: none completed one. `rules`: 6 W and 6 X at first, 2 silently wrong
  after the reply. `reader-local`: 7 W, 5 X, 1 silently wrong. `tools-local`: 6 without a usable reply, 3 W, 2 X, 1 U.
- For orientation only, not a registered measure: on the other 149 supported turns `tools-claude` read 145 right at
  once and completed 138; `rules` 19 and 26; `reader-local` 23 and 27; `tools-local` 10 and 16.
- **The other 4.** `devon/dv-16#1` and `quinn/qn-12#1` (P): a backtest result holds no percentiles of the trades'
  results, no share at the maximum loss and no result by month, and a plan cannot ask for them; the assistant gave
  what the tools return, said what was missing and would not tally the trade list by hand, as its instructions
  require ("Never state a number that a tool did not return"). `blake/bk-14#1` (P): the figure asked for could have
  been had from a second run with the commission set to zero; the assistant did not think of it and said the figure
  was not available. `quinn/qn-03#1` (P): the default $100,000 account ran out of buying power in July 2024 and 1,027
  entries were skipped, which the reply said; with a larger stated account the whole period runs.

### 2026-12-05 23:51: two corrections to the entry above

1. Its heading says 23:58; it was appended at 23:51 by the machine's clock (the entry headed 23:47 at 23:46). The
   headings were written from my own sense of the time, which runs ahead; from here on they are taken from `date`.
2. It says the reason the assistant gave is "true to the stored data on 9 of the 12 and partly true on 3". By the
   agents' own marks it is true on 10 of the 12 and partly true on 2 (`em-15#1`, `em-20#1`). On `em-18#1` the reason
   is true; what does not hold there is one of the two alternatives it offered (the SPY version at the close cannot
   keep the exit on a 2% rise of the underlying). Over all 16 turns: true on 13, partly true on 3 (the third is
   `blake/bk-14#1`).

### 2026-12-05 23:53: `failure_kinds.json`: its description corrected

The file's own description said its turns were "supported or expected-a-question" turns. They are every turn, of all
222, whose first verdict was W or S or whose verdict after the reply was S: `rules` 104 (84 supported, 17 that
expected a question, 3 out of scope), `reader-local` 109 (84, 18, 7), `tools-local` 86 (54, 17, 15). Only that
sentence was changed; the counts and the turns are as they were. sha256 before 3bae6158a0b5f269, now ea1361c256d416a8.
The 23:47 entry's point 4 describes the set correctly ("a first or second verdict W or S").

### 2026-12-06 00:13: after the tally: the judges' explanation flags checked for all four configurations; what the judges' packet did not show; V10's audited answers on the plan path

Nothing in this entry changes a verdict, a mark or a figure of the tally. The judges' flags are the registered measure
and stand as tallied; this entry describes what they are flags of.

1. **What was done.** The tally counts the turns on which at least one judge flagged an explanation problem: `rules`
   47, `reader-local` 33, `tools-local` 43, `tools-claude` 49. Every one of those 172 turns was given, after the
   tally, to an agent with the turn's packet, the judges' notes, the frozen code and the stored data (and, for
   `tools-claude`, the record of every tool call of the conversation). It separated the flags into single objections
   and classed each; a second agent then attacked every classification. `tools-claude`: 14 agents, 1,332,830 tokens,
   72 objections, the second agent refuted 2 and changed the class of 2. The other three: 34 agents, 3,422,006 tokens,
   203 objections; the second agents changed the class of 8 (`rules` 4, `reader-local` 3, `tools-local` 1) and did
   not reach 3 (`reader-local` 2, `tools-local` 1), for which the first agent's class stands.

2. **What the flags are.**

   | | `rules` | `reader-local` | `tools-local` | `tools-claude` |
   | --- | --- | --- | --- | --- |
   | turns flagged by a judge | 47 | 33 | 43 | 49 |
   | separate objections | 82 | 55 | 66 | 72 |
   | the statement is false | 36 | 21 | 37 | 11 |
   | it misleads, or claims more than the figures show | 15 | 11 | 9 | 6 |
   | the calculation is described wrongly | 20 | 14 | 12 | 1 |
   | the statement is true and was in the record: the judge was mistaken | 1 | 4 | 0 | 39 |
   | true to the stored data, but not in the turn's record | 4 | 3 | 6 | 14 |
   | a matter of wording or taste | 6 | 1 | 2 | 0 |
   | could not be established | 0 | 1 | 0 | 1 |
   | **turns with at least one real problem** (one of the first three kinds) | **44** | **27** | **39** | **14** |
   | of those, turns where it would mislead the user about the answer | 30 | 22 | 32 | 2 |
   | turns where every objection was mistaken | 0 | 3 | 0 | 23 |
   | turns with a true statement that was not in the record, and no real problem | 1 | 1 | 3 | 11 |
   | turns with wording only | 2 | 1 | 1 | 0 |
   | turns that could not be established | 0 | 1 | 0 | 1 |

   The class "a matter of wording or taste" was offered to the agents of the other three configurations and not to
   those of `tools-claude`, whose check was made first. The two `tools-claude` turns that would mislead are
   `devon/dv-22#5` and `quinn/qn-07#3`. For `tools-claude`, "not in the turn's record" means that no tool call of
   that conversation returned the fact: the bridge's agents each served several conversations in one context (entry of
   23:47, point 3), so a fact learned in one could be stated in another.

3. **Why most of the `tools-claude` flags were mistaken: a flaw of the packet.** The run tool's technical record of a
   plan result (`_technical` in `backend/strata/ai/heldout_v11.py`) takes from the stored result its plan, reading,
   assumptions, headline, main figures and check, with the sessions, conditions and selection of a study or the period,
   entries, prices and first five trades of a backtest. It does not take the result's `notes`, nor the figures of its
   second and later measures (`more`). The outside assistant read the whole result and quoted from all of it. Of the
   39 mistaken objections, the first agent's evidence finds the quoted figure in the result's notes for 20, in a
   second or later measure for 12, in the text of the guide or of `describe_data` for 4, and in the session summary
   that `get_bars` returns for 3. A judge could see none of these in the packet and flagged the figure as unsupported.
   The form of the packet was the same for every configuration (amendment 5), and the judges were blind to the
   configuration; the omission weighs on `tools-claude` because it is the configuration that answered most turns
   through plan results and wrote most in its own words (525 figures on 119 turns). It is a flaw of the instrument I
   built, found after the tally. The row "explanation problems flagged" of the tables therefore overstates the
   problems of `tools-claude` and, on this check, understates nothing for the other three. The verdict letters rest
   on the plan and the reading, which the packet held in full; the 16 supported turns `tools-claude` did not read
   right at once were examined one by one (entry of 23:58) and none rests on a figure the packet lacked.

4. **Files**, in `docs/v11_evidence/results/after_tally/`: `explanation_flags_tools_claude_checked.json`
   5ee1ee7f64f1fcd0, `explanation_flags_rules_checked.json` 36d3c95e4826f8ac,
   `explanation_flags_reader_local_checked.json` 99da11e09fe3e0bf, `explanation_flags_tools_local_checked.json`
   784fde0e6dc707f1. Each holds every objection with both agents' evidence.

5. **V10's audited answers on the plan path** (no part of the scoring; recorded here for its date). Each of the 26
   answers V10's independent audit recalculated was written as V11 research plans by a fresh agent (57 plans), run on
   the stored history with the code as it stands after the evaluation, and set beside the auditor's own figures; every
   difference was checked by a second agent with a program that does not import Strata. All 57 plans came back
   confirmed. 11 answers: the auditor's figures exactly. 14: a few sessions differ for a convention that
   `docs/PLAN_CALCULATION.md` states (ties after rounding prices to 4 decimals 8; the high and low taken from
   one-minute bars 3; the close counted as an observation 2; early closes and half-hour boundaries 1), each reproduced
   on both sides. 1 (`morgan/mh-09#1`): the auditor had recalculated nothing. No defect of a calculator. 41 agents,
   3,542,258 tokens. `v10_audit_on_plan_path.json` 00266b2e8fe44db1; the plans and what they give are a permanent
   test, `backend/tests/test_v11_v10_audit_plans.py`.

### 2026-12-06 00:13: a correction to the entry above

Point 2 says the class "a matter of wording or taste" was not offered to the agents who checked `tools-claude`. It
was offered in both checks (it is in both workflow scripts); no objection of `tools-claude` was put in it by either
agent. The zeros in that row of the table are right; the sentence explaining them was wrong.

### 2026-12-06 00:39: after the tally: three things the entries above left unexplained are traced; a slip corrected; what the developer saw of the second study calculator

Nothing in this entry changes a verdict or a figure. The first four points were raised by the agents who checked the
report's draft against this log; the developer traced each from the runs' own records. The agents' transcripts named
below are the desktop application's files and are not in the repository.

1. **The 20 turns of `tools-claude` "handed out a second time".** In every one of the 20 the assistant agent that
   answered the turn had asked the run tool for its next message more than once before it replied: twice on 19 turns,
   three times on 1 (`emery/em-23#4`), 2 to 21 seconds from the first request to the last, with a tool call between
   on 3 (`avery/av-22#4`, `devon/dv-21#6`, `emery/em-21#5`). The usual form: the agent sent its reply to the turn
   before and asked for the next message in one command, then asked again on its own to keep the message in a file.
   One agent reported that piping the first request's output through `head` broke the pipe, so it asked again. The run
   tool marks any request for a message that is already out (`cmd_xnext` in `backend/strata/ai/heldout_v11.py`),
   because from its side such a request cannot be told from a new assistant taking over, and the tally leaves those
   turns out of the times. No assistant agent stopped while it held a message: the 59 agents report 249 messages
   handled, which is the 222 turns and the 27 replies, each once. In the state of each of the four configurations
   the count of conversations started again is 0 and of turns cut off 0.
   (`results/after_tally/handed_out_twice.txt`, 4582f7b9fb186d57, made by
   `results/after_tally/scripts/handed_out_twice_trace.py` from the transcripts of the two runs of the bridge.)
2. **`tools-local`: 1,007 model calls in its database, 956 in the tables.** The entry of 22:55 gives the database's
   count (1,007 calls, 7,464,760 tokens in, 217,118 out); `results/tables.md` gives the run tool's, summed over the
   turns (956 calls, 7,460,975 in, 216,864 out). The run tool's count is the tool agent's own: one for each call it
   makes, and a call in which the model's first reply came back empty and it was asked again with its reasoning turned
   on (`backend/strata/ai/toolchat.py`) is one call holding both requests' tokens. The turns' own records note 50 such
   calls. The one request left over is the database row of 2026-12-04 17:13:36 (3,785 tokens in, 254 out, exactly the
   difference in tokens): the first request of such a call, whose second request was the one in progress when the model
   was stopped from outside at 17:14:56 (the entry of 22:55). That call raised an error, so its first request's tokens
   reached the database and no turn's total. 50 + 1 = 51 = 1,007 - 956.
   (`results/after_tally/tools_local_calls.txt`, 11d2c5673591d0a4, made by
   `results/after_tally/scripts/tools_local_calls.py`.)
3. **Where the token figures of `tools-claude` come from.** The entry of 22:55 says they "are counted from its agents'
   records" and gives none. They are: 59 assistant agents, 797 model replies, 1,594 tokens in not cached, 3,110,160
   written to cache and 59,647,165 read from it, 461,778 out, every reply from `claude-opus-5-5`; and for the 57
   simulated users 168 replies, 336 + 1,163,677 + 7,257,170 in, 28,997 out. Counted on 2026-12-04 at 12:59 and again
   today with the same result, by `results/after_tally/scripts/wf_tokens.py`. At the list price of Claude Opus 5.5
   the assistant's tokens come to $36.72 if cache writes are kept 5 minutes and $46.05 if an hour, 16.5 to 20.7 cents
   a turn; nothing was billed. (`results/after_tally/tools_claude_tokens.md`, 2266258569bc0f7b.)
4. **A slip in the entry of 23:16.** It says the tools' hashes at the tally "were those entered at 22:50". No entry
   has that heading. The hashes meant are those of the entries of 19:26 and of 20:34 (the two scripts beside the
   lock), as the entry of 23:01 says of the same check.
5. **One more sentence of the product brief that the store contradicts.** `eval/product_brief.md` line 16 says of
   the stored options "Trades only; there is no bid/ask history", and line 52 puts "fills based on bid/ask quotes" out
   of scope. The store also holds end-of-day bid and ask quotes of the SPY chain, 2020-01-02 to 2025-12-12
   (`results/after_tally/stored_option_contracts.md`), and those are what the three `emery/em-23` turns were run
   on at the close (the entry of 23:58). The brief is V10's, word for word. Like the missing limit of 7 days it
   concerns the same 12 turns; nothing is scored again.
6. **What the developer saw of the second study calculator; not entered until now.** A price-history plan is
   calculated twice, by `backend/strata/plan/study.py` and by `backend/strata/plan/recheck.py`, and the worth of the
   comparison is that the two were written apart. Each was written by an agent of its own (the second on 2026-12-04
   at 01:35, the first at 03:50) and corrected by an agent given that one file. The developer wrote neither: no
   command of the developer's that names either file writes to it. But on 2026-12-04, while fitting the two together
   and before the code was frozen, the developer saw parts of the second one: the names of its top-level definitions
   and its last five lines (03:41); the names of its 24 functions, 3 classes and 7 constants (03:54); its lines 150 to
   182 (03:56); its import lines (04:45); and 8 further lines returned by a search for something else (07:14). The
   developer read the first calculator freely. From 08:03 the developer's searches left the second file out. So the
   two programs do not share an author or code, but the one who directed their corrections had seen pieces of both,
   and a correction asked for in words could have carried one idea into both. The evaluation's figures do not rest on
   that comparison alone: they were compared with reference calculations by agents who saw neither program.
   (Times from the session's transcript, Pacific time.)

### 2026-12-06 12:02: after the tally: the code was changed; how the changes were reviewed; what was run on the code as it is now; what the work took

Nothing in this entry changes a verdict or a figure of the evaluation. The tally was printed at 23:10:44 on
2026-12-05 and the freeze on the application's code ended with the entry of 23:16. Everything below was done after
that. None of it was evaluated. Times are from the machine's clock (Pacific time); where a time was taken from a
file's date it is said.

1. **What the changes are held against.** Two things: the frozen copy of `backend/strata` (170 files, the hash of the
   seal), and a copy of the whole tree taken at 23:31 on 2026-12-05, before the first change. That copy left out every
   folder named `data` (`backend/strata/data`, `backend/tests/data`, `frontend/src/pages/data`). Nothing is lost by
   it: `backend/strata` comes whole from the frozen copy; of the other two folders one file is new
   (`backend/tests/data/v10_audit_plans.jsonl`, written 2026-12-06 00:09:04) and no other was modified after the
   tally (by the files' dates). The record of the changes is `post_evaluation/changes.diff` (d1d70308c9352073) with
   `changed_files.md` (25eaf79bc0840294), made at 11:54 on 2026-12-06 after the last correction of a user document
   (point 11): 66 files, 51 changed and 15 new, 27 of them files of the evaluated
   code, 7,094 lines added and 358 removed, and the new data file listed by name and hash.
   `post_evaluation/scripts/verify_diff.py` applied it in reverse to a copy of the repository's files at
   11:54: all 170 files of `results/frozen_code_files.sha256` came back hash for hash, and the 39 files
   outside `backend/strata` as in the copy of the tree (the 15 new ones gone). A first diff had been made at
   06:22:25, after the last run of the browser tests and before the report's facts were checked; no code or test file
   was changed after it. The diff names neither of
   the two study calculators (`plan/study.py`, `plan/recheck.py`) nor the audit of trades (`plan/audit.py`): they were
   not changed. One file in the diff is not a change anyone made: `benchmarks/frontend.jsonl` gains a line of timing
   each time the browser tests run (5 lines since the copy), written by a test older than V11.
2. **The first corrections (2026-12-05 23:31 to 2026-12-06 01:16).** Two runs of agents, each correction written by
   one agent and reviewed by a second, and repaired by a third where the review found a fault; in the second run the
   reviewer had to run the reproduction on the stored history again itself and compare it, trade by trade, with the
   before and the after of the agent that had written the correction. The first run (12 agents, 23:31 to 00:18 by its record's date)
   closed four gaps: a bound on the folder of stored results, what an answer says was checked, the spending limit
   shown in Settings, and browser tests of four states of the notebook. The second (12 agents, 00:23 to 01:11) made
   the corrections of calculations and wordings that the evaluation's own findings called for: the engine's exit by
   the clock at the closing minute (`avery/av-22#3`), the independent re-pricing at the same minute, the plan
   compiler's "at the close, N sessions later" (`emery/em-20#1`), the headline of a withheld result
   (`devon/dv-08#1`) and the wording of a study's answer on the older path (`avery/av-21#5`). The engine and the
   re-pricing were given to different agents and neither was given the other's file; that held in every later round.
   The older path's check of "sell at the close" (`research/verify.py`) was the developer's own edit, made when the
   two corrections above were measured and the check still reported a disagreement: it asked the re-pricing for 15:55
   where the engine had been run at 16:00. The engine's version number went from 7.0.2 to 7.0.3.
3. **The defect of `avery/av-22#3` was wider than the turn showed.** The turn met it at 13:00 on the seven sessions
   that close early (the entry of 23:47). The examination for the correction showed the same at 16:00 on
   every ordinary session: an exit set for exactly the closing minute fired without being a sale at the close. On the
   711 trades of that turn's configuration sold at 16:00 the frozen engine gave +$374.50 (379 exercised into shares,
   325 left to expire, 7 sold by the clock) and the frozen re-pricing -$4,727.65; they differed on 703 sessions. Both
   were wrong, each in its own way, and both give -$8,554.34 now, which is also what an exit at 16:05 gave before and
   gives now. The condition is the same in V10 (`git show HEAD:backend/strata/engine/rules.py`, lines 185 to 187).
   The figures at five exit times, frozen and current, are in `post_evaluation/reproductions.md`
   (cca667f0fe408d88), run on the frozen copy between 01:02 and 01:17 and on the code as it is now at 06:26.
4. **Seven reviews, and every one found something.** The whole of the changes was reviewed by agents that had not
   written them; what they found was corrected; the corrections were reviewed in their turn. A finding counts as
   confirmed when a second agent, told to refute it, reproduced it with a script of its own.

   | step | when | agents | the application's "subagent tokens" | tool calls | findings | brought in by what was under review | older than it |
   | --- | --- | --- | --- | --- | --- | --- | --- |
   | review 1, of everything changed up to then, in five parts | 01:26 to 02:04 | 10 | 1,369,068 | 411 | 26, all confirmed | 15 | 11 |
   | repairs | 02:07 to 02:35 | 6 | 1,043,465 | 304 | | | |
   | review 2, of the repairs, in five parts | 02:49 to 03:31 | 10 | 1,580,940 | 434 | 30, all confirmed | 13 | 17 |
   | a second round of corrections in seven groups, each checked again by an agent that had not written it (review 3) | 03:36 to 04:38 | 14 | 2,590,711 | 730 | 22 | 14 | 8 |
   | a follow-up round in four groups, checked again the same way (review 4) | 04:47 to 05:33 | 8 | 1,404,020 | 425 | 9 | 3, all three of them missing tests | 6 |
   | review 5, of the developer's own corrections of 05:33 | 05:35 to 05:42 | 4 | 349,320 | 60 | 9, of which 8 confirmed | 6 | 3 |
   | review 6, of the developer's corrections of 05:51 | 05:55 to 06:00 | 4 | 341,666 | 45 | 6, all confirmed | 2 | 4 |
   | review 7, of the one function corrected at 06:04 | 06:05 to 06:11 | 2 | 166,763 | 26 | 3, all confirmed | 1, a missing test | 2 |

   105 findings: 54 brought in by the changes under review, 51 older than them. The re-check of the second round ran
   the 30 findings of review 2 again (35 re-runs with two points of the correcting agents' own task): all came back
   gone but one half of one finding (the records of a forward test do not carry how a leg's exit was priced), which
   was left. The re-check of the follow-up round ran 29 earlier findings again, and all came back gone. Every finding,
   with what was done about it, is in `post_evaluation/reviews.md` (f676e238205233b6); the scripts that set the agents
   their tasks are in `post_evaluation/wf/` (ten scripts; the two of the first corrections were added to that folder
   at 07:01 on 2026-12-06 from the files they had been run from). No reviewing or correcting agent reported opening a file it was told not to open. Several
   reported one side effect: their runs changed the date of numba's cache folder `backend/strata/core/__pycache__`
   (no file was added there), and wrote cache files into the scratch copies of the tree.
5. **What the reviews found that matters most.** (a) On the older path a study with more than 4,000 qualifying
   sessions was answered from the 4,000 its stored result lists: on the reviewers' case the answer's checks counted
   "3620 qualifying sessions in 829 separate weeks" where 6,336 sessions with a known outcome fall in 1,698 weeks
   (older than V11; run by the developer on both copies at 06:27, part 6 of `reproductions.md`). (b) A withheld
   result still showed or handed over values of the calculation it withheld, in several places. (c) The spending
   limit for hosted models, new in V11, could be passed in three ways: when the record of use could not be read the
   amount spent counted as $0.00 (review 1); a stored price that was not a number or was negative made the amount
   spent not a number or negative; and a stored limit of infinity never refused. The developer ran the last two
   against the evaluated code at 05:18 and again at 06:27 with `post_evaluation/scripts/spend_guard_probe.py`, and the
   first at 06:48 with a probe added to that script when the fact check of the report showed the report had left it
   out (point 11): with a limit of $5 and $8 used the call is refused; with either setting stored, or with the record
   unreadable, it is sent (to a recorder in place of the provider; nothing left the machine). On the code as it is now
   all three are refused. A stored table of prices that could not be read was set aside without notice and the listed
   prices used; the code as it is now refuses every hosted call in that state. No provider key is stored in this
   installation and the application has made no hosted call, so none of these was ever taken. None of
   these settings can be stored from the Settings page as evaluated; they need the settings API.
6. **The developer's own last corrections, and what became of them.** After review 4 the developer corrected five
   points directly, with no correcting agent (05:33:53). Review 5 found two defects those corrections had brought in:
   a table of prices that could not be read was costed high where the call should have been refused, and a difference
   of exactly zero inside the volatility bands was read as a difference of the opposite sign. The developer corrected
   those (05:51:08, and one sentence of a docstring at 05:53:58). Review 6 found that this correction had again
   brought in a defect: a small difference came out as explained in full. The developer corrected that (06:04:02).
   Review 7 found no input on which the function is now wrong where it was right before the developer's corrections,
   and one missing test. The test was added at 06:11:51
   (`backend/tests/test_v11_posteval_tail.py::test_a_raw_difference_of_exactly_zero_has_no_share_and_raises_nothing`).
   **Nobody else has looked at that test.** No code file was changed after 06:04:02 and no test file after 06:11:51.
   The developer's own checks of these corrections: each was undone piece by piece in a copy of the tree to see that
   a test notices (9, 21, 24 and 25 such changes after the four steps; each fails at least one test), and the function
   was run on 4,500 made-up studies to look for an answer that contradicts its own figures (one kind found: a share
   written "-0%", which V10 writes too).
7. **Where the corrections were stopped.** After review 7 no further correction was made: two of the developer's
   three last corrections had been wrong, so each further one would have needed a further review. What was known and
   left is listed in `reviews.md` and in the report's section "Changed after the evaluation" under "Left as it is".
   The changed code is not claimed to be free of defects.
8. **What was run on the code as it is now** (all started after 06:11:51, on 2026-12-06):
   - the whole backend suite, 06:14:17 to 06:18:04: 3,127 passed, 272 skipped. The skips: 201 of
     `test_v11_regression.py`, 57 of `test_v11_v10_audit_plans.py` and 1 of `test_v11_posteval_plan.py` (they need the
     stored history and are run below), 12 of `test_live.py` (opt-in), 1 of `test_v8.py` (its development sets need
     the real history in the test's data folder);
   - on the stored history, the studies of the regression set and of V10's audited answers, 06:18:04 to 06:19:45: 180
     passed, 79 skipped (the backtests), 279 deselected;
   - on the stored history, every plan of the regression set with a recorded result, 06:14:17 to 06:28:45: 201
     passed, 203 deselected (867.84 s): each gives the status, the headline (unless withheld) and the reading
     recorded for it before the evaluation;
   - the interface build: ok; the browser tests, 06:19:46 to 06:22:13: 55 passed;
   - the same backend tests on the tree as evaluated (the frozen `backend/strata`, every other file as in the copy of
     23:31, only the test files replaced; a test in the same run hashed the 170 files), 06:22:13 to 06:25:55: 363
     failed, 2,761 passed, 276 skipped. 301 of the failures are in the twelve test files added after the evaluation
     and 62 in older files; every one of the 62 is a test added or changed after the evaluation
     (`post_evaluation/tests_on_frozen_code.md`, 9676787574bc6b27; its first table leaves the added test out and so gives
     2,760 passed: point 11);
   - the runs of `reproductions.md`, 06:25:55 to 06:28:05: the engine and the re-pricing agree on all 711 trades at
     13:00, 14:00, 15:59, 16:00 and 16:05; the older path's check says the same total; the plan of `emery/em-20#1` is
     confirmed (274 trades, -$66,113.89); the plan of `devon/dv-08#1` is withheld with the headline 'Failed:
     "late_exits": 1 failed (about 2% of those checked); "missed_exits": 1 failed (under 1% of those checked)'; the
     MCP server's self-test passes (14 tools; SPY closes above its open on 4,459 of 8,516 sessions) with its results
     in a scratch folder.
   Earlier runs of the same checks, on the states of the code between the rounds: after the first corrections
   (01:16 to 01:55) 2,780 passed and 271 skipped, 201 of 201 on the stored history, 55 browser tests; after the
   repairs (02:36 to 03:07) 2,924 and 271, 201 of 201 (1,726.22 s, 02:38:44 to 03:07:31, twice the time of the last
   run, which ran beside the other final runs), 55; after the developer's corrections of 05:33 (05:35 to 05:47)
   3,119 and 272, 55; after those of 05:51, 3,123 and 272, 55. Three runs were stopped unfinished because the tree
   was about to change and give no result: the full history regression at 05:49, and the run on the tree as
   evaluated and the full history regression at 06:03. One run on the tree as evaluated was discarded because its
   layout lacked two folders.
9. **Incidents after the tally.** (a) An agent correcting the MCP server ran its self-test without naming a results
   folder, as its task had told it to, and the self-test's one study was written to `data/plan_results/`, which had
   not existed. The two files were checked to be that study and removed with the folder; every later self-test and
   probe was run with `--results-dir` or a throw-away data folder, and the folder does not exist now. (b) Two working
   copies of the repository made in the session's scratch folder had taken the `.env` file with them; both copies of
   the file were deleted unread. (c) The copy of the tree of 23:31, kept as an archive in
   `docs/v11_evidence/_work_backup/`, held the same file. It was found at 00:57 on 2026-12-06 by listing the
   archive's names; the archive was rewritten without the file (1,038 entries before, 1,037 after), which was never
   extracted or read. Nothing under `docs/v11_evidence/` had been committed or staged; `_work_backup/` is ignored by
   git. None of the three copies left the machine. (d) Two files of the sealed runs carry dates after the tally:
   `heldout_run/rules/sandbox/app.db-shm` (2026-12-05 23:56:32) and `heldout_run/tools-local/sandbox/app.db-shm`
   (2026-12-06 00:37:28). SQLite rewrites that file whenever a database in write-ahead mode is opened, also for
   reading, and the examinations after the tally opened both; `app.db` and `app.db-wal` beside them carry the runs'
   dates.
10. **What "subagent tokens" means in this log, and what the work took.** Every figure this log gives as the tokens
    of a run of agents is the one the desktop application reported when the run ended. Held against the agents' own
    records, it is the size of each agent's conversation at its last reply, summed over the agents (on nine runs
    where both are known the two differ by at most 0.012%). It is not what the models processed: an agent sends its
    whole conversation again with every reply, mostly from cache. This applies to every earlier entry that gives such
    a figure, among them the 22.43 million of the sealed judging and comparing (the entry of 23:11). The report's
    appendix also gives such figures for runs of 2026-12-05 whose figure this log did not record (the second review
    of the scoring tools and the three rounds of corrections, the check of the first reference set by hand, the
    practice trials, the second round of calculators, the reconcilers): those were summed afterwards from the
    agents' records in the same way and are listed in `post_evaluation/session_tokens.md`. Counted from the
    records themselves, the ten runs of agents after the evaluation (the two of point 2 and the eight of the table)
    made 2,927 model replies, read 360,254,073 tokens from cache, wrote 11,610,372 to it and produced 2,464,587. From
    the brief (2026-12-04 00:28) to 11:57 on 2026-12-06, after the checks of point 11, the developer's own
    conversation and 1,443 agents made 29,399 replies, read 3,874,390,977 tokens from cache, wrote
    127,342,558 to it, took in 58,956 not cached and produced 28,626,542. Nothing was billed by the token: the
    session ran on the user's Claude plan, and no paid API call was made. For comparison only, at the list prices of
    the API reference bundled with the client the same tokens come to $2,395.48: $1,418.39 for the
    23,696 replies of `claude-opus-5-5` (the agents) and $977.09 for the 5,692
    replies of `claude-fable-5-2` (the developer's conversation and the 23 agents of the first three runs, among them
    the six authors of the questions). Each reply's record states how long what it wrote to the cache is kept, which
    sets the price of writing it: an hour for the developer's conversation, 5 minutes for every agent. A first count,
    at 06:33, had not read that from the records: it gave the Opus share as a range ($1,183.40 to $1,458.76, of which
    the lower end was the right one) and no figure for the conversation's model, whose list price had not been looked
    up. For the same reason the range `results/after_tally/tools_claude_tokens.md` gives for the `tools-claude` run
    ($36.72 to $46.05) is, by the records, its lower end; that file is left as it was made. The developer's replies
    after the count, which put it into the report, wrote this entry and handed the report over, are not in it.
    (`post_evaluation/session_tokens.md`, 48b29784c70c9bd7, its figures printed by `post_evaluation/scripts/session_tokens.py` and
    `round_tokens.py`; the first of them was replaced at 07:16 on 2026-12-06 by the version that reads the kind of
    each cache write and the prices, and the second was extended at 07:41 to sum several runs into one row.)
11. **The report was checked against its sources twelve times, and every check found something; the twelfth also
    read the draft of this entry.** The report
    (`docs/V11_REPORT.md` and `docs/V11_REPORT_APPENDIX.md`, assembled from `report_drafts/sections/`) and the
    corrections of the user documents were written by the developer. Each check was a run of agents on
    `claude-opus-5-5` that read the text against the code and this evidence and changed nothing. The developer looked
    up every finding in the sources before correcting anything. The script of each check and what its readers
    returned are in `post_evaluation/report_checks/` (copied from the desktop application's own record of each run,
    with the folders of this machine replaced by placeholders).

    | check | when (2026-12-06) | agents | model replies | tool calls | the application's "subagent tokens" | findings |
    | --- | --- | --- | --- | --- | --- | --- |
    | 1: every statement against the source named for it | 06:35:54 to 06:42:05 | 7 | 434 | 453 | 1,559,756 | 55 (1,325 statements checked by the agents' own count, 43 they could not check) |
    | 2: the corrections made after check 1, four sections read in full, and the assembled report read whole | 07:15:14 to 07:22:45 | 7 | 413 | 428 | 1,248,131 | 29: 11 in the developer's corrections (76 of the 86 checked were confirmed), 18 in text check 1 had passed |
    | 3: every section read slowly, and the corrections made after check 2, in two runs | 07:36:46 to 07:49:20 | 15 | 880 | 902 | 2,928,291 (1,557,840 and 1,370,451) | 150 (1,470 statements checked by their own count, 47 they could not check): 62 that say more than the source, 47 that mislead, 23 untrue, 10 that contradict another part, 6 without a source, 1 out of date, 1 old statement left standing |
    | 4: the corrections made after check 3 (182 replacements in 16 files), and the assembled report read whole | 08:19:01 to 08:27:05 | 8 | 525 | 539 | 1,567,674 | 54: 32 in the developer's corrections (171 of the 197 entries checked were confirmed), 22 in text the earlier checks had passed |
    | 5: the corrections made after check 4 (80 replacements in 16 files), the evidence added with them made again from its sources, and the report read whole | 09:04:48 to 09:15:12 | 8 | 456 | 467 | 1,371,308 | 46: 43 in the developer's corrections or in the evidence added with them (58 of the 80 entries checked were confirmed), 3 in other text |
    | 6: the corrections made after check 5 (52 replacements in 11 files), the evidence made again, and the report read whole | 09:39:15 to 09:45:26 | 6 | 290 | 302 | 986,810 | 33: 22 in the developer's corrections or in the evidence made again (39 of the 52 entries checked were confirmed), 11 in other text |
    | 7: the corrections made after check 6 (50 replacements in 15 files, three of them evidence notes), and the report read whole | 10:03:55 to 10:11:07 | 5 | 224 | 234 | 856,194 | 20: 16 in the developer's corrections (43 of the 50 entries checked were confirmed), 4 in other text |
    | 8: the corrections made after check 7 (26 replacements in 11 files, one of them an evidence note), and the report read whole | 10:20:09 to 10:27:04 | 3 | 151 | 157 | 568,182 | 15: 11 in the developer's corrections (23 of the 26 entries checked were confirmed), 4 in other text |
    | 9: the corrections made after check 8 (21 replacements in 11 files, two of them evidence notes), and the report read whole | 10:42:03 to 10:50:03 | 3 | 168 | 173 | 576,416 | 9: 5 in the developer's corrections (18 of the 21 entries checked were confirmed), 4 in other text |
    | 10: the corrections made after check 9 (13 replacements in 7 files), the report read whole, and the figures of the summary and of the results recomputed | 10:55:15 to 11:04:30 | 3 | 197 | 202 | 648,751 | 13: 6 in the developer's corrections (10 of the 13 entries checked were confirmed), 7 in other text, 3 of them from the reader that recomputed figures (245 by its own count) |
    | 11: the corrections made after check 10 (14 replacements in 6 files), and the figures of the sections check 10 had not recomputed, and of the appendix, recomputed | 11:13:18 to 11:22:32 | 4 | 322 | 330 | 872,608 | 6: 1 in the developer's corrections (13 of the 14 entries checked were confirmed), 5 from the three readers that recomputed figures (501 by their own count) |
    | 12: the corrections made after check 11 (14 replacements in 6 files) with the counts of the diff made again, and the draft of this entry in three parts | 11:35:04 to 11:44:18 | 4 | 258 | 262 | 714,299 | 19: 3 on the report and on `docs/PLAN_BACKTEST.md`, 1 of them in the developer's corrections (13 of the 14 entries checked were confirmed); 16 on the draft of this entry |

    After each check the text was changed for every finding, except check 1's two findings on the time at which
    the count of what the work took ends, which the last count settles (point 10). By a mechanical test, run after the last count, the words
    a finding quotes no longer stand in the file for 54 of 55, 26 of 29, 147 of 150, 53 of 54, 44 of 46, 33 of 33, 20 of 20, 15 of 15, 9 of 9, 12 of 13 and 6 of 6
    findings of checks 1 to 11, and for 17 of the 19 of check 12 (its findings on the draft held against this entry
    as appended; the other two are the two that `session_tokens.md` meets, below). For the others of checks 1 to 11
    the quoted words were kept, and the developer judged the finding met by a change beside them. Checks 7 and 8 read the corrections and the whole report and found less, but most of it again
    in the developer's own corrections: rules stated about the check of numbers that further examples broke, lists
    that read as complete and were not, a refusal placed at the run that the plan check already gives, a sentence
    in a user document on what follows for a plan that is not refused, and a count of the developer's own that two
    readers' counts did not bear out. Checks 9 and 10 found, among other things: that one of the seven option
    sessions the report called held only in part, 2024-02-02, holds no option trade at all; that in two tables
    headed "of the 161 supported turns" the median seconds to a first response are over every turn timed, and
    the cost of a turn at list price over all 222 turns; that the summary said "all rightly" of six withheld
    results where five had been examined after the tally; and that the developer's account of what the older
    path still shows beside a withheld total was wrong again (below). Check 10 found more than check 9; one
    of its readers had no task but to recompute the figures of the summary and of the
    results. Check 11 gave the figures of the other sections and of the appendix to three such readers. It found
    one thing in the corrections made after check 10 (the report said of legs given in days only that the 7-day
    rule of the research plan counts them whatever their `pick`; the rule reads no leg's `pick`) and five in text
    that every earlier check had passed: the table of the MCP server's limits gave the error kind `limit` for a
    list of more than 10,000 dates taken from an earlier result, which the tools answer as `invalid_plan`; the
    report said that each author wrote 3 conversations "of 3 to 6 turns", which is what the brief asked for,
    where each wrote 3 of 5 or 6 turns; a note on the code as evaluated named only the headline of a withheld
    study, where its tool result also carried both calculations' figures; the appendix spoke of "the three
    scripts" of a folder that holds seven; and the report repeated a sentence of this log that is inexact (the
    next paragraph). Check 12 found that the sentence on `pick` written after check 11 contradicted the sentences
    beside it, which gave both rules by when a leg "can only expire" or "always expires": the rules count to the
    day a leg's expiration names, not to the contract its `pick` then takes, and the report's part on what V11 does
    not do and section 12 of `docs/PLAN_BACKTEST.md` now say so. On the draft of this entry it had sixteen findings.
    The entry was changed for fourteen of them before it was appended, and for the other two it is
    `post_evaluation/session_tokens.md` that was changed: it had not listed the runs that point 10 says it lists.
    Among the fourteen: the first sentence of point 2 said of both runs what the scripts ask of the second run's
    reviewer only; this point said that a reader of check 10 "did what no reader had done before", where the scripts
    of checks 1 and 3 had asked readers to recompute figures too; the list of scripts changed after the first diff
    left out `verify_diff.py` and the scripts of `report_checks/`; and the last paragraph of this point left out
    five readers who had read `checks.sh` without reporting it.
    **A sentence of the entry of 23:20 on 2026-12-05 is inexact.** It says that leaving the conversation
    `devon/dv-23` out "moves no measure by more than 1.2 points". The share with no usable reply at the first
    verdict moves from 43 of 161 to 40 of 157, which is 1.23 points (26.71% to 25.48%); the entry's table gives
    both shares rightly, to one decimal. Of the thirteen measures that `results/sensitivity_tools_local.txt`
    gives as shares of the supported turns it is the one that moves most; the next moves by 1.02 points. Nothing
    else of that entry was worked out again.
    The lesson is the one of point 6, and it is sharper here: the developer's own corrections were found wrong at
    every check that read them (10 of 86, 26 of 197, 22 of 80, 13 of 52, 7 of 50, 3 of 26, 3 of 21, 3 of 13, 1 of 14 and 1 of 14 entries not
    confirmed, in checks 2 and 4 to 12; check 3's reader of the corrections made after check 2 returned 9 findings
    and did not count the entries it confirmed), most often where a
    correction added detail that the developer had not verified word by word; a check that samples passes what a
    slow reading does not; and the report is not claimed to be free of error now. After check 5 the developer
    changed the way of correcting: state a fact once and point to it, and take out or weaken what cannot be shown
    rather than add to it. **What was changed after check 12 was read by nobody but the developer**: five
    replacements on the 7-day rule (four in the report, one in `docs/PLAN_BACKTEST.md`); a paragraph added at the head
    of the report, and a clause where it says who read the corrections of the user documents, both on these checks;
    a clause added to the description of the evidence (`docs/v11_evidence/README.md`) that names `report_checks/`;
    the counts of the diff made again at 11:54; the last count of point 10 where the report and `session_tokens.md`
    give it; and the changes of this entry.
    What the checks changed beside the report's wording:
    - **A way past the spending limit that the report had left out** (the record of use unreadable, so $0.00 spent):
      found by check 1 in `reviews.md`, run against the evaluated code at 06:48 (point 5).
    - **A registered document was changed after the evaluation, twice.** `docs/PLAN_CALCULATION.md` is one of the
      five documents under "What was fixed before any scoring step" (67a69251a91cee8f; "None has changed since" was
      true when it was written). Its paragraph on what a withheld study's record holds was changed with the
      corrections to a withheld result (5 lines added and 2 removed, in the first diff of 06:22). At 07:06:08 on
      2026-12-06, after check 1 found that it named the instruments of the store incompletely, its lines on the
      instruments and on the volatility index were corrected too. It is now e0dbd6e331b8fd7d. The registered text is
      what `changes.diff`, applied in reverse, gives back (point 1). The other four registered documents are
      unchanged (894d3a3e04956f14, 15684f4bccc4e60d, dcbc1b503c510187, 424b22acb71f875f).
    - **User documents corrected**: `README.md`, `docs/MCP.md`, `docs/PLAN_BACKTEST.md` (after most of the checks,
      the eleventh and the twelfth among them), `docs/PLAN_CALCULATION.md`, and the note of corrections at the end of `docs/V10_REPORT.md` (added on
      2026-12-04; its wording was corrected after checks 3 and 4).
      Evidence corrected: `post_evaluation/reviews.md` and `post_evaluation/reproductions.md` (wording, no figure),
      the header of `post_evaluation/final_suite_by_file.md` (after check 5), the descriptions of the folders
      (`docs/v11_evidence/README.md` and `post_evaluation/README.md`),
      and `post_evaluation/tests_on_frozen_code.md` (now 9676787574bc6b27): its first table counts the 3,399 tests of the
      suite and leaves out the one test added for that run, which passed, so it gives 2,760 passed where point 8
      and the run's log give 2,761; two lines were added to say so (check 8).
    - **Token figures.** The appendix had given 2.25 million as the "subagent tokens" of the third round of
      corrections to the scoring tools; by the agents' records that is the second round's, and the third's is 2.28
      million. All such figures of the appendix that this log had not recorded were counted from the records (point
      10).
    - **Which model wrote the questions.** The six authors, and the 17 other agents of the first three runs of
      2026-12-04 (00:48 to 01:42), ran on the model of the developer's conversation, `claude-fable-5-2`; every
      later agent, among them every scoring agent, simulated user and assistant agent, on `claude-opus-5-5` (from the
      model named in each reply of each record). The report had not said so.
    - **The local models.** Six are installed under Ollama (qwen3:8b, granite3.3:8b, gemma3:12b, gemma3:4b, qwen3:4b,
      qwen2.5vl:7b; from the names in its folder of manifests). The report had named four. None was downloaded for
      V11; no model was loaded for these checks.
    - **What the question authors and the assistant agents did with their tools**, read from their records because
      the report said "none saw Strata's code" and "worked only through four commands" on the strength of the
      instructions alone. The reading is `results/after_tally/agents_named.txt` (b8b6f5d6cec20d3f), printed by
      `results/after_tally/scripts/agents_named.py` (0dc1c001aec46bb1) with a header and a closing part written by hand;
      the records are the desktop application's files and are not in the repository. It was made three times, and
      its closing part corrected three times more: the first version (08:14; its script was not kept) listed a file under
      a shell command the application had refused and missed one tool call made from inside Python (found by
      check 4); a reader of check 5, given the records, made the second version (08:38) again line for line and
      found what such a reading cannot show; the third (09:30) says so; and what the developer then wrote there of
      one small Python file an agent had written and run was wrong (found by check 6; corrected at 09:57, and
      again at 10:17 after check 7, which also found that agents had written copies of the run tool's output to
      their folders; a count of those by the developer was withdrawn at 10:38 after check 8 for the count of two
      readers). The
      outputs of 08:14 and 08:38 are kept in `results/after_tally/earlier_versions/` (7ac3e5c0a4015795,
      86b85b66223a4125). What it shows. The six authors: no call that reads or lists a file. Each created its one
      file of questions, four with the one Write call the instruction allowed; Emery's was created by a shell
      command, which the instruction did not allow, and Devon's shell command was refused by the application,
      after which the file was written as asked. Three authors (Emery, Quinn, Devon) used the web search the
      instruction allowed; the developer did not read what they searched for. The 59 assistant agents of the
      sealed `tools-claude` run: 737 shell commands, 1 Read call and the 59 calls that return their report. Their
      instruction told them to run nothing but the four commands of the run tool and to read no file, and to write
      the arguments of each tool call and each reply to a file in the scratch folder they were given, without
      naming a way to write one; a closing line that the script starting each agent added told them to create that
      folder with `mkdir -p` and to write only there. The commands as written hold `xserver` 59 times, `xnext`
      335, `xsubmit` 249 and `xtool` 362 (one inside a Python text) and no other word after the wrapper; the run
      tool itself logged 402 tool calls, because a command in a loop runs more than once. Besides these the agents
      ran ordinary shell programs. With them they made the folder and wrote files there: the files asked for and also,
      unasked, files that hold the run tool's output or a list made from it (a reader of check 7 and one of check
      8, each given the records, counted 62 calls by 13 agents that redirect a command of the run tool to a file;
      the script does not count these). They also read the run tool's output and files of their folder, and on 14
      calls (13 shell commands and the 1 Read call) a saved copy of one of an agent's own long tool outputs was
      opened; the instruction allowed none of that reading. Every absolute path they name is the wrapper,
      the scratch folder the agent was given, such a saved copy, `/dev/null`, or the system's temporary folder as
      the place of a `cd`; no command holds `..`, `~`, `$HOME`, `find`, `locate`, `mdfind`, `ls` or a recursive
      grep. The 59 agents were given 28 scratch folders, 27 of them two agents and one five, never two at work in
      one folder at the same time. Limits of this reading: it reads commands and does not run them; it does not
      show whether an agent read a file an earlier agent had left in its folder (a reader of check 5 and one of
      check 6, each given the records, reported that no agent names a file of its folder before a command of its
      own has written it; the developer did not repeat that); and the simulated users' records were not read this
      way.
    - **`blake/bk-17#1`** (the entry of 2026-12-05 23:47 names its late exits, from its record, and not its second
      failed check). Its stored result failed two checks: 129 of 154 exits by the clock were carried out on a later
      session, and one target of 200 checked was missed. The developer's account of the cause was wrong twice.
      After check 4 it said that the stored strike band explains 127 of the 129 and the engine's defect of
      `devon/dv-08#1` the other 2; after check 5, that the 2 were not from that defect. What the counts show: each
      of the 129 has a leg with no row in the index of stored trades on the session the exit was decided on, its
      strike outside the strikes stored that session (127 decided on sessions stored whole, 2 on sessions held
      only in part); on those 2 the defect applied as well, and the leg without a row has none on any later
      session before it expired either; the missed target (passed on 2024-02-26, a session held only in part)
      comes from the defect alone (`results/after_tally/bk17_exits.txt`, b2f3e3d8caf0c222, and `bk17_band.txt`,
      fdc196db3c970d2c, printed by the scripts beside them, 56880b3e77adab79 and cf5ca6980db7b812, each with a closing
      paragraph written by hand; the stored result itself is not in the repository). The collector's rule for
      which strikes it keeps is not tested by these counts. The assistant told the user of both failed checks in
      the run. As evaluated the result's headline quoted "16 of 154", the exits made late within their session,
      which pass; the corrected code names both failed checks with their own counts.
    - **What the older path's answer still shows beside a withheld total**, found by check 5 and left as it is
      (the report describes it under "Left as it is"): on `avery/av-22#3` under `rules` and `reader-local` the
      recorded answer holds the two totals labelled unconfirmed and, with no label of their own, the lines under
      "The money at risk", among them that 2 trades had lost more than the premium paid for them (the worse: paid
      $147.00, lost $381.23): losses of trades the defect had turned into shares, which the re-pricing gives as
      gains. The report had said that no figure of these reached a user. The developer's account of what else
      such an answer shows was corrected again after later checks, the ninth and the tenth among them.
    - **Other statements the checks showed wrong and the report now has right**: on the older path a backtest that
      the full re-pricing does not cover and that has trades gets a lesser check, and is shown as "Partly verified"
      when that check passes (the report had said "Not independently verified", and after check 5 that every such
      backtest is shown as "Partly verified": checks 5 and 6), and an answer for which no check is made, a comparison of runs or a
      sweep among them, carries no verification line at all (check 7); the check of the numbers in a model's own words is not complete
      (the report had said it has two gaps, then three; check 6 showed more; the rules the developer then wrote for
      them were shown wrong in turn by checks 7 and 8, and the report now gives only 23 examples that were run,
      in three lists, which come out the same on the code as evaluated); the 7 days within which stored one-minute option trades are
      used are a rule of the research plan and not of the engine (and a plan that asks for those trades by name
      is refused on that ground only for a leg whose expiration is given in days, in sessions or as a weekday and
      always falls more than 7 days out, not for one given as an exact date: checks 6 and 7; a plan on QQQ or IWM
      for which the end-of-day quotes are chosen is refused by the plan check and not only by the run: check 8; both rules count to the day a leg's expiration names, whatever its `pick`: checks 10,
      11 and 12),
      and 2,563 stored rows of SPY and 88 of IWM are longer
      (`results/after_tally/stored_option_contracts_added.md`, 7d33989d6d26e38c, by
      `scripts/stored_options_added.py`, 4bedd5aa26bf3c7c; `stored_option_contracts.md` itself is left as this log
      recorded it); the engine leaves out seven sessions, not three (the seven that the store's own record of
      sessions marks as partial; one of them, 2024-02-02, holds no option trade at all: check 9); the heading "Before anything runs: the plan
      check applies the run's refusals" said more than the part under it, where one refusal comes only from the
      run, and now reads "Before anything runs: what the plan check refuses" (check 8); point 1 of the
      amendments said "No chat interface was scraped or driven", a judgment that the same point leaves to the
      owner, and now says what was done (check 8); the summary now says that the bridge is the developer's
      substitute for the Claude Code command line the user had chosen, and that whether it is within the brief's
      rule on consumer chatbot interfaces is for the owner to judge (check 7).
    - **The last run of the whole suite by test file**: `post_evaluation/final_suite_by_file.md` (a5d1eac987fca213, by
      `post_evaluation/scripts/suite_by_file.py`, 9bb8c1a53630ea2d), made at the fourth check's asking for the
      statement that test files of V10's audit hold 81 tests, all passing and none skipped. That is five of the
      six test files the part on V10's audit names; the sixth, `test_v11_v10_audit_plans.py`, has 116 tests, of
      which 59 passed and 57 were skipped in that run (checks 8 to 10).
    - **The user's two decisions of 2026-12-04** (Claude reached over MCP on the user's plan, with no API key and no
      paid call; a large evaluation) were given in the session and are in its transcript only. The
      description of this evidence (`docs/v11_evidence/README.md`) names both among what rests on the session's
      records, which are not in the repository; the report's opening paragraph names the first.
    - **Scripts of this evidence changed or added after the first diff of 06:22**:
      `post_evaluation/scripts/spend_guard_probe.py` (06:48, the third probe), `post_evaluation/wf/0a_*.js` and
      `0b_*.js` (07:01, copied in), `post_evaluation/scripts/session_tokens.py` (07:16) and `round_tokens.py`
      (07:41), `post_evaluation/scripts/suite_by_file.py`, `post_evaluation/scripts/verify_diff.py` (06:24), under
      `results/after_tally/scripts/` `agents_named.py`, `bk17_exits.py`, `bk17_band.py` and `stored_options_added.py`,
      and the scripts of the twelve checks in `post_evaluation/report_checks/` (copied in when the checks were over). No file of
      `backend/strata`, `backend/tests`, `frontend/src`, `frontend/e2e` or `scripts` was changed after 06:11:51 (by
      the files' dates, read at 12:02).
    Steps outside their task that readers reported themselves: one reader of check 3 opened `checks.sh`, the script
    beside the logs it had been given; one reader of check 2 and one of check 3 ran a search over
    `docs/v11_evidence` that also reached the closed folder `heldout_run_first_round`, which cannot be read (mode
    000) and gave nothing; two readers of check 12 reported the same of a `find` of their own. The readers of the
    other checks reported none. Not reported: by their own lists of the files they read, five more readers whose
    task did not name `checks.sh` read it (two of check 1, one of check 3, one of check 4, one of check 11); the
    scripts of checks 5 and 6 allowed it.
