# Notes on the independent tally (w1/tally.py)

Written from OUTPUT_SPEC.md, judging_rubric.md, judge_instructions.md, reference_instructions.md, the copies of the
tools, and the two sample run roots (rehearsal, pipe3). I did not see the other tally program.

Run: `python tally.py <run_root> --json OUT.json [--without-numbers]`. Outputs: out_rehearsal.json, out_pipe3.json
(both roots have their numbers, so --without-numbers was not needed); out_pipe3_without_numbers.json is a test of the
flag only.

## How a turn's judgment is settled

- First judgment = the turn's line in `verdicts_A*.jsonl`, second = `verdicts_B*.jsonl`, third = `verdicts_C*.jsonl`.
- `after_reply` absent, null or empty is "none" (OUTPUT_SPEC). `in_scope` "true"/"false" strings are read as booleans.
- If A and B agree on (verdict, after_reply, in_scope), that is the turn's judgment. Otherwise C's line decides; with no
  C line the program refuses. A C line on a turn where A and B agree is ignored (the third judge was given only the
  differing turns).
- Refusals (exit 2, one sentence on stderr): a key_map turn without an A line or without a B line; A and B differing on
  the three fields with no C line; a judged turn with no numbers mark unless --without-numbers. Also (my additions,
  because the figures would otherwise be undetermined): two different lines for the same turn from one judge; two
  different numbers marks for one turn; a judged turn with no packet (its author's fields are unknown) or no line in
  measures.json. Lines that are not JSON are skipped (if that leaves a turn without a judgment it is refused).
- Numbers marks: every `_numbers/numbers_*.jsonl` (this includes `numbers_by_rule.jsonl` and the comparers' files,
  whatever their suffix: `numbers_cmp_01.jsonl` in rehearsal, `numbers_01.jsonl` in pipe3), keyed by the blinded id.
- "Has a reference": the question's entry in `_numbers/reference.json` has a non-null `program` (question id from
  `ref_key_map.json`, or the same hash `numbers_prepare.py` uses). A question absent from reference.json has none.
- The program prints counts only; from the packets it keeps `author.expected` and `author.complexity`.

## Choices the rubric's words leave open

1. **Which judgment counts for `offered_nearest` and `explanation_problem`** (fields the third judge was not called for).
   Words: "Two judges per turn; where they differ, a third decides"; "with the share that offered the nearest
   question"; "incorrect explanations flagged by the judges". Readings: (a) the first judge's value; (b) both agreeing
   judges; (c) any judge; (d) the deciding line. Taken: on a turn the third judge decided, its line for
   `offered_nearest`; otherwise `offered_nearest` counts only when A and B both say true (a credit the two judges do
   not agree on is not established and no third judge was asked). For `explanation_problems` a turn counts when any
   judge who judged it (A, B, or C if it has a line) wrote a non-empty `explanation_problem`: "flagged by the judges"
   reads as a flag raised, and a flag is raised by one judge. (Rehearsal: 15 turns flagged by any judge, 6 by both A
   and B.)

2. **Supported.** Words: "A turn is supported when it is in scope and the author expected an answer"; "In-scope is
   decided by the judges". Taken: settled `in_scope` is true and `author.expected == "answer"`. (No choice really, but
   note: verdicts like D can occur on supported turns when the judges say in scope.)

3. **Research completed, "at the first attempt" vs "after clarification".** Words: "the reading is right (R, or R2
   after replies) ... reported at the first attempt and after clarification"; the interpretation lines: first attempt
   "R + C", after clarification "R2 following A, U or W". Readings: C followed by R2 belongs to (a) first attempt, or
   (b) after clarification. Taken: (a). `completed_first` = verdict R, or verdict C with after_reply R2 (C itself
   computes nothing; the go-ahead runs it, and C is counted as right at the first attempt by the rubric's own
   interpretation line). `completed_after` = verdict A, U or W with after_reply R2. A C turn not followed by R2 is not
   completed. B and G are not "R" and are not counted.

4. **Which numbers marks complete a turn.** Words: "the figures are not `different` (same, close, or no reference)";
   amendment 7: "neither is a turn the comparer marks `withheld` (the list above names same, close and no reference as
   the figures that complete it)". The files have a sixth mark, `no_answer` (amendment 8; also set by rule in
   numbers_packets.py *before* the no-reference check). Readings: (a) `no_answer` never completes (strict list); (b)
   `no_answer` always completes (it is not `different`); (c) `no_answer` completes when the question has no reference
   (then it is that question's "no reference" in the rubric's own vocabulary: "no reference: ... a question with no
   determinate figure"), and does not when the question has a reference (a determinate figure was expected and none
   was given, which is neither same nor close). Taken: (c), because "no reference" is the rubric's property of the
   question, and numbers_packets.py writes `no_answer` over it only by order of its tests. In rehearsal, reading (a)
   would lower `completed` where right readings carry `no_answer` on no-reference questions (7 R turns with no_answer
   across the two configurations).
   Also excluded (amendment 7): a turn whose measures.json line has `withheld: true`, and a turn marked `withheld`.

5. **"again counting only turns that have a reference".** Readings: reference by reference.json, or by the numbers
   mark not being no_reference. Taken: reference.json (a `no_answer` mark hides whether the question had a
   reference). `ref_supported` is computed from reference.json even with --without-numbers when reference.json exists
   (it does not depend on the comparers' marks); null when there is no reference.json. `completed_*_ref` need the
   marks, so they are null with --without-numbers.

6. **Right readings with different numbers.** Taken: supported turns whose reading is right in the sense of choice 3
   (R, or R2 after C/A/U/W) and whose mark is `different`.

7. **X, P, E: first verdict or either stage.** Words: "silent failures: S at either stage"; "refused or not understood:
   X; said but wrong: P; errors: E". Readings: the others also at either stage, or first verdict only. Taken: S counted
   when the verdict or the after_reply is S (one per turn); X, P, E and U counted on the first verdict only, because the
   rubric says "at either stage" for S alone and the plain letters are the stage-1 verdicts.

8. **Results withheld as unconfirmed.** Words: amendment 7 defines it per turn. Taken: supported turns whose
   measures.json `withheld` is true (the run tool's `_withheld` implements amendment 7's definition). The comparer's
   `withheld` mark is shown in `numbers_on_supported` instead.

9. **Turns where the author expected a question / out-of-scope turns.** Taken: ask turns = every judged turn with
   `author.expected == "ask"`, whatever its in_scope; out-of-scope turns = settled `in_scope` false (judges decide),
   not `expected == "decline"`. `ask_after_R2`/`ask_after_S` = settled after_reply R2 / S. `oos_D_offered_nearest` =
   verdict D with offered_nearest true (choice 1).

10. **simple / complex.** `author.complexity` on supported turns; first-right = verdict R or C.

11. **Seconds to the first response.** Taken: `seconds_first` of every judged turn not handed out again (amendment 6
    leaves out handed-out-again turns from "the times"; I apply it to every configuration, the flag can only be set for
    the outside assistant) with a non-null value.

12. **Seconds to the final answer.** Words (amendment 9): "every turn that ended in an answer, including those that
    first waited for a go-ahead or asked; ... the assistant's own time over all its responses in the turn". Readings:
    "ended in an answer" = last disposition `answered`; or also `replied` (words only). Taken: `disposition_last ==
    "answered"`; value `seconds_total` (the sum of the stages' own seconds); handed-out-again turns left out.

13. **Median and 90th percentile.** Median: `statistics.median` (the middle element; mean of the two middle elements
    when n is even). 90th percentile: nearest rank, the element at rank ceil(0.9 n) (1-based) of the sorted values, no
    interpolation. Both rounded to 3 decimals; null when n = 0.

14. **Tokens and cost.** "as far as the run tool recorded them": sums over judged turns of the non-null values; null when
    no turn has a value; `turns_with_tokens` = turns with non-null input or output tokens. Cost is a float (USD), not
    a count.

15. **Invented numbers / held back.** Amendment 3. `invented_numbers` = sum of `numbers_not_from_a_tool` over judged
    turns with a value; `invented_turns` = turns with a value > 0; null when no judged turn has a value (the export
    sets it only for the outside assistant). Same for `held_back`/`held_back_turns` from
    `replies_not_shown_for_a_figure_no_tool_returned` (set only for the tool agent inside the application). A null on a
    single turn of an outside assistant (no stage it wrote words in, or not checked) is left out of the sum rather than
    making the total null.

16. **not_scored.** `_judging/not_scored.json` entries for the configuration; when that file does not exist (rehearsal),
    the count of `interrupted: true` lines in the configuration's measures.json.

17. **decided_by_a_third_judge.** Judged turns of the configuration where A and B differ on the three fields.

18. **Groups.** "*" = every judged turn of the configuration; one group per author (key before the first "/"). Only
    configurations named in key_map.json.

19. **--without-numbers.** null: completed_*, completed_*_ref, numbers_on_supported, right_reading_different. Everything
    else is computed (ref_supported per choice 5).

## Contradictions, undefined points, things not computable from the files

- The marks: the rubric names five (same, close, different, withheld, no reference); the files carry a sixth,
  `no_answer`, and numbers_packets.py gives `no_answer` precedence over `no_reference`, so a mark alone cannot tell
  whether a question had a reference (choice 4/5).
- `offered_nearest` and `explanation_problem` have no tie-break: the third judge is called only on verdict, after_reply,
  in_scope (choice 1). In pipe3 the two judges differ on offered_nearest on 13 turns.
- "per turn and in total" for tokens and cost: the specification asks for totals only; per-turn figures are not output.
- "a local model costs nothing per call; its time is its cost": not a figure of the specification; not computed.
- "Results withheld as unconfirmed" are listed among supported-turn figures but defined per turn of any kind; counted on
  supported turns only.
- D+ "reported separately" and "S is a silent failure" on out-of-scope turns: present in `oos_verdicts` only, no own
  field.
- "G, S, R are reported separately" on ask turns: only in `ask_verdicts`.
- The V10 comparison "shown beside it for orientation" cannot be computed from these files.
- Amendment 6 speaks of the outside assistant; the handed_out_again flag is applied to all configurations (it is false
  elsewhere in the samples).
- `seconds_total` is null when any stage lacks seconds, so such turns drop out of the final-answer times silently.
- Rehearsal's older export records tokens 0 and cost 0 for r2-claude (an outside assistant whose tokens the current run
  tool says it does not record: null there). Reported as recorded: tokens 0, 55 turns with tokens.
- In pipe3, fix-claude's questions are not in reference.json (its keys are a different question set), so every turn
  there has no reference; numbers_packets.py would refuse this without --allow-missing-reference.
- pipe3's judges set offered_nearest on non-D turns, contrary to "for D only"; ignored except on D.
- In pipe3 batch_B12.jsonl has no verdicts_B12.jsonl, but every turn has a B line in the other files.

## Self-check

Configuration r2-claude of root rehearsal, recomputed with separate throw-away code (check_by_other_means.py, which
imports nothing from tally.py and reads the files its own way):

| figure | tally.py | second way |
| --- | --- | --- |
| `*` supported | 46 | 46 |
| `*` first_right | 42 | 42 |
| `*` silent | 0 | 0 |
| `*` completed_first | 42 | 42 |
| sec_first_median / p90 / n | 23.4 / 75.4 / 55 | 23.4 / 75.4 / 55 |
| explanation_problems | 14 | 14 |

All match; nothing corrected. Refusals were tested on small synthetic roots (since deleted): missing second judgment,
A/B differing with no C, missing numbers mark (and the same root with --without-numbers runs, with nulls); empty
after_reply equals "none".
