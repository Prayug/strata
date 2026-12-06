# Notes on tally.py (independent tally, w2)

Program: `tally.py <run_root> --json OUT.json [--without-numbers]`. Standard library only; prints counts only.
Outputs: `out_rehearsal.json`, `out_pipe3.json` (both roots have numbers marks for every judged turn, so neither needed
`--without-numbers`); `scratch_without.json` is a test of `--without-numbers` on pipe3.

## How a turn's judgment is decided

- Words: "Two judges per turn; where they differ, a third decides." OUTPUT_SPEC: C was given every turn whose first two
  lines differ in `verdict`, `after_reply` (absent/empty = "none") or `in_scope`.
- Taken: if A and B agree on those three, their common values are the turn's. If they differ, C's whole line is used
  (verdict, after_reply, in_scope, offered_nearest). A C line on a turn where A and B agree is ignored (C was not
  meant to see it). Refusals as required (missing A or B; differing with no C). Also refused: one judge giving two
  different lines for one id, and two different numbers marks for one turn (contradictory input).

## Choices the rubric's words leave open

1. **offered_nearest when A and B agree on the three fields but differ on it.** Words: D "Recorded with it: did it
   offer the nearest answerable question". Readings: either judge; both judges; A's. Taken: counted only when both say
   true (C never saw such turns, so nothing decides; a disputed "offered" is not established).
2. **explanation_problems.** Words: "incorrect explanations flagged by the judges". Readings: turns flagged by any judge;
   by both; total number of flags. Taken: turns on which at least one judgment of the turn (A, B, and C where C was
   needed) has a non-empty `explanation_problem` — "flagged" is the judges' flag, not a decided verdict, and a turn is
   counted once.
3. **completed_first / completed_after: where C belongs.** Words: "the reading is right (R, or R2 after replies) …
   reported at the first attempt and after clarification"; "interpretation right after clarification: R2 following A, U
   or W"; first attempt = "R + C". Readings: (a) first = R, plus C whose go-ahead ended R2; after = R2 following A/U/W;
   (b) first = R only; after = R2 following A/U/W/C. Taken (a): it mirrors the two interpretation lines exactly (C is the
   first-attempt reading; its R2 is the go-ahead, not a clarification), so completed_first ≤ first_right and
   completed_after ≤ after_clarification. A C turn not followed by R2 is not completed (nothing right was run).
4. **G and B on supported turns.** The completed line names only "R, or R2". G (guessed, reading matches) and B are not
   counted as completed nor as first_right. Strict reading of the words.
5. **Which numbers marks complete.** Words: "same, close, or no reference"; amendment 7 repeats the list and excludes
   `withheld`. Taken strictly: `no_answer` does NOT complete (e.g. an R explanation with no figures). Also a turn whose
   run-tool measure `withheld` is true is never completed (amendment 7).
6. **"Turns that have a reference".** Readings: reference.json gives a program for the question; or the comparer's mark
   is not `no_reference`. The rehearsal has turns where reference.json names a program but the comparer marked
   `no_reference` (the program file did not exist). Taken: has a reference = reference.json gives a program AND the
   mark is not `no_reference`. Because it uses the mark, `ref_supported` is null under `--without-numbers`.
   (question id = "q" + sha256(key + "|v11-numbers")[:10], as numbers_prepare.py makes it.)
7. **right_reading_different.** Words: "right readings with different numbers". Taken: supported turns whose reading
   was right at either stage (R; C→R2; R2 after A/U/W — the same set as completed before the figures test) and whose
   mark is `different`. Withheld turns are not involved (their mark is `withheld`).
8. **refused / partly / errors: which stage.** Words: "silent failures: S at either stage … refused or not understood:
   X; said but wrong: P; errors: E". Readings: first verdict only; either stage. Taken: either stage (a turn counted
   once). Second-stage X/P/E exist only to be reported; with first-stage only they would appear nowhere.
9. **withheld.** Words: "results withheld as unconfirmed", "defined once" in amendment 7 as the run tool's test. Taken:
   supported turns whose `measures.json` line has `withheld: true`. The comparer's `withheld` mark is not added (it
   shows in numbers_on_supported). Computable without numbers.
10. **ask_turns.** Words: "turns where the author expected a question". Taken: every judged turn with
    `author.expected == "ask"`, whatever the judges decided about scope. ask_verdicts = first verdicts;
    ask_after_R2 / ask_after_S = decided after_reply equal to R2 / S.
11. **oos_turns.** Words: "In-scope is decided by the judges"; "On out-of-scope turns". Taken: decided in_scope false,
    whatever the author expected. oos_D_offered_nearest counts verdict D only (not D+) with offered_nearest true.
12. **supported**: decided in_scope true and author.expected == "answer". simple/complex from author.complexity over
    supported turns; *_first_right = R + C among them.
13. **verdicts objects**: the first (stage-1) verdict of the decided judgment.
14. **Seconds to the first response.** Over judged turns (not the not-scored ones), leaving out `handed_out_again`
    turns (amendment 6), with non-null `seconds_first`.
15. **Seconds to the final answer.** Amendment 9: "every turn that ended in an answer". Taken: `disposition_last ==
    "answered"` (not "replied", "waiting", "asked", "declined"), value `seconds_total` (the assistant's own time over
    all its stages), handed-out-again turns left out, nulls left out.
16. **Median and 90th percentile.** Both by linear interpolation between closest ranks: sort the n values, position
    p = (n-1)·q, value = x[floor p] + (x[ceil p] − x[floor p])·(p − floor p) (numpy's default "linear", Python's
    statistics.quantiles method="inclusive"). Median is thus the usual median (mean of the two middle values for even
    n). Rounded to 3 decimals to remove float noise. Null when n = 0.
17. **Tokens and cost.** Words: "model tokens in and out and the cost … per turn and in total". Taken: totals over
    judged turns whose `input_tokens` is not null; `turns_with_tokens` = that number; all null when no turn has them.
    Per-turn figures are not in the OUT.json format.
18. **invented_numbers / held_back.** Sum of `numbers_not_from_a_tool` (resp. `replies_not_shown_for_a_figure_no_tool_
    returned`) over judged turns with a non-null value; `*_turns` = turns with value > 0; null when no turn has a value
    (i.e. the measure does not apply to this arrangement). Turns with null inside an applicable configuration are
    left out (not counted as zero).
19. **not_scored.** `len(_judging/not_scored.json[config])`; if that file is absent (the rehearsal root has none), the
    configuration's export_meta `not_scored_because_the_run_was_cut_off`; else null.
20. **decided_by_a_third_judge.** Judged turns of the configuration on which A and B differ on the three fields.
21. Under `--without-numbers` null: completed_*, ref_supported, completed_*_ref, numbers_on_supported,
    right_reading_different. Everything else is reported.

## Contradictions, gaps, impossibilities

- The rubric says D+ "counts neither for nor against" and is "reported separately", but no OUT field holds it; it only
  shows inside oos_verdicts / verdicts. No D+ occurs in the samples.
- The rubric asks for tokens and cost "per turn and in total"; only totals fit OUT.json. For the outside assistant the
  run tool records no tokens ("its client's to state"), so they are not computable from the files. The rehearsal root's
  older export records 0 (not null) for every turn of r2-claude, so the tally reports 0 tokens and 0 cost for an outside
  assistant there — the file, not reality.
- "R, or R2 after replies" vs "R + C": whether C→R2 is first attempt or after clarification is not stated (choice 3).
- `no_answer` is not in the completing list, so an R turn that explains a term (no figures) can never be "research
  completed" (choice 5) — possibly unintended.
- "Has a reference" is ambiguous when reference.json names a program but the comparer says there is none (seen in the
  rehearsal: reference program path did not exist) (choice 6).
- The judges' scope decision and the author's `expected` can disagree (e.g. expected "answer" but judged out of scope,
  or expected "decline" but judged in scope); such turns are in neither "supported" nor necessarily oos. A turn judged
  in scope with expected "decline" is reported nowhere except `turns`.
- pipe3 contains supported turns with verdict D and oos turns with verdicts R/G/W/X/A — the data are synthetic
  ("made up"), so these combinations are only tested, not meaningful.
- The rubric's "share that offered the nearest question" is a share; OUT gives the count (oos_D_offered_nearest) and
  oos_verdicts["D"] as denominator.
- offered_nearest and explanation_problem are not part of the third-judge trigger, so disagreements on them have no
  decider (choices 1 and 2).
- The rubric reports "the V10 result … beside it"; not computable from these files and not in OUT.json.

## Self-check

Root pipe3, configuration r2-rules, recomputed with separate throw-away code (inline script, nothing shared with
tally.py; it used a different decision rule: "C's line if C judged the turn, else A's", and statistics.median /
statistics.quantiles(method="inclusive")):

| figure | tally.py | second way |
| --- | --- | --- |
| `*` supported | 44 | 44 |
| `*` first_right | 10 | 10 |
| `*` completed | 4 | 4 |
| `*` silent | 6 | 6 |
| decided_by_a_third_judge | 9 | 9 |
| sec_final_median (n) | 0.8 (46) | 0.8 (46) |
| sec_final_p90 | 48.15 | 48.15 |

All match; nothing corrected. Refusals were tested on a tiny fake root (since deleted): missing first judgment,
missing second judgment, differing with no third, and no numbers mark — each exited 2 with one sentence; an empty or
null after_reply was treated as "none" and did not count as a difference.
