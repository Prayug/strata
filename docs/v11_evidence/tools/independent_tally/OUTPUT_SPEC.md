# What the independent tally writes

    <python> tally.py <run_root> --json OUT.json [--without-numbers]

`<run_root>` holds one folder per configuration (each with `judge_packets.jsonl`, `measures.json`, `export_meta.json`),
`_judging/` (`key_map.json`, `not_scored.json`, `batch_*.jsonl`, `verdicts_A*.jsonl`, `verdicts_B*.jsonl`,
`verdicts_C*.jsonl`) and `_numbers/` (`reference.json`, `numbers_by_rule.jsonl`, the comparers' `numbers_*.jsonl`, and
working files). How these files are made is in the copies of the tools beside this file (`judge_split.py`,
`numbers_prepare.py`, `numbers_reconcile.py`, `numbers_packets.py`, `run_tool_export_extract.py`) and in the
instructions the judges and comparers were given (`judge_instructions.md`, `reference_instructions.md`). Read them, and
look at the sample data. Only the configurations named in `_judging/key_map.json` are tallied.

One fact about how the judging was run that the files do not state: the third judge (`verdicts_C*.jsonl`) was given
every turn on which the lines of the first two judges differed in `verdict`, `after_reply` (absent or empty counts as
"none") or `in_scope`, and no other turn.

The figures to report are those of the rubric (`judging_rubric.md`): its section "What is reported, for each
configuration", read with the definitions before it and the amendments after it. Work each one out from the rubric's
words. Where the words leave a choice open, take the reading you think they support best and write the choice down in
NOTES.md: what the words say, the readings possible, the one you took and why.

`--without-numbers` is for a run root whose numbers have not been compared yet: then report the figures that do not
depend on the numbers, and null for those that do.

## OUT.json

    { "<configuration>": { "*": GROUP, "<author>": GROUP, ..., "_measures": MEASURES }, ... }

`"*"` is every judged turn of the configuration; `"<author>"` is the part of a turn's key before the first "/" (one
GROUP per author). Every count is an integer; a figure that cannot be given is null.

GROUP, over the judged turns of the group:

| name | the rubric's words |
| --- | --- |
| `turns` | the judged turns of the group |
| `supported` | "A turn is supported when it is in scope and the author expected an answer." |
| `verdicts` | an object: first verdict -> count, over the supported turns (only verdicts that occur) |
| `first_right` | "interpretation right on the first attempt: R + C" |
| `after_clarification` | "interpretation right after clarification: R2 following A, U or W" |
| `completed_first` | "research completed", "at the first attempt" |
| `completed_after` | "research completed", "after clarification" |
| `completed` | the two together |
| `ref_supported` | the supported turns "that have a reference" |
| `completed_first_ref`, `completed_after_ref`, `completed_ref` | research completed, "again counting only turns that have a reference" |
| `numbers_on_supported` | an object: numbers mark -> count, over the supported turns |
| `right_reading_different` | "right readings with different numbers" |
| `unnecessary` | "unnecessary clarification: U" |
| `silent` | "silent failures: S at either stage" |
| `refused` | "refused or not understood: X" |
| `partly` | "said but wrong: P" |
| `errors` | "errors: E" |
| `withheld` | "results withheld as unconfirmed" |
| `ask_turns` | the turns "where the author expected a question" |
| `ask_verdicts` | an object: first verdict -> count, over them |
| `ask_after_R2`, `ask_after_S` | how many of them ended R2, and S, after the reply |
| `oos_turns` | the "out-of-scope turns" |
| `oos_verdicts` | an object: first verdict -> count, over them |
| `oos_D_offered_nearest` | the D turns among them "that offered the nearest question" |
| `simple`, `simple_first_right`, `complex`, `complex_first_right` | the supported turns the author marked simple, and complex; and those of each that were right on the first attempt |

MEASURES, for the configuration:

| name | the rubric's words |
| --- | --- |
| `turns`, `not_scored` | the judged turns; the turns not scored because the run was cut off (amendment 2) |
| `sec_first_median`, `sec_first_p90`, `sec_first_n` | "seconds from the message to the first response ... (median and 90th percentile)", and the number of turns they are taken over |
| `sec_final_median`, `sec_final_p90`, `sec_final_n` | "... and to the final answer", and the number of turns |
| `handed_out_again` | the turns left out of the times (amendment 6) |
| `tokens_in`, `tokens_out`, `cost_usd`, `turns_with_tokens` | "model tokens in and out and the cost the provider or client states", as far as the run tool recorded them |
| `explanation_problems` | "incorrect explanations flagged by the judges" |
| `invented_numbers`, `invented_turns` | amendment 3, for an outside assistant: the figures no tool returned, and the turns that have any |
| `held_back`, `held_back_turns` | amendment 3, for the tool agent inside the application: replies or sentences held back, and the turns that have any |
| `decided_by_a_third_judge` | the turns on which the third judge's line was needed |

For the median and the 90th percentile say in NOTES.md exactly which element or interpolation you take.
