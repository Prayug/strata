## V10's audit discrepancies, one by one

The brief asked for two things here: "Investigate every discrepancy in the V10 independent audit." and "If independent
calculations disagree, withhold the result as unconfirmed rather than presenting it as reliable." This section lists the
turns on which V10's outside recalculation did not agree with Strata, says what V11 changed for each, and names the test
that holds the change. Five of the test files named in this part (`test_v10_heldout.py`, `test_v11_audit_answers.py`, `test_v11_audit_levels.py`, `test_v11_audit_sizing.py` and `test_v11_audit_leftovers.py`) were run on the final
code on 2026-12-06, in the last run of the whole suite (81 tests, all pass, none skipped: the ones that need the real history found it). The sixth, `test_v11_v10_audit_plans.py`, is described under "The audited calculations on the new path".
<!-- sources: docs/v11_evidence/post_evaluation/final_suite_by_file.md (test_v10_heldout.py 7, test_v11_audit_answers.py 15, test_v11_audit_levels.py 23, test_v11_audit_sizing.py 9 and test_v11_audit_leftovers.py 27 tests, each passed; made from the developer's record of the run, which is not in the repository) -->

**The counts.** The audit record holds 26 answered price-history turns: 13 agree, 12 differ and 1 could not be checked.
The 12 include the boundary difference on "trades below the previous session's low"; there is no thirteenth difference
beside it. The V10 report's counts do not add up in one place and can be read wrongly in two. Its opening paragraph names five
kinds of difference that sum to 11 (it leaves out the undisclosed second level on casey/ch-18#1). It says that of the
12 differences "10 were on answers the check did not cover and 1 on an answer it had flagged", and then that the
dropped condition was in an answer it did not cover; the record shows 11 not covered and 1 flagged, which that sentence
says only if the dropped condition is counted beside the ten. Its list of what V10 does not do says the audit's wrong
answers "were all among the unverified ones"; that holds only because V10 counted the 2 answers whose check showed a
disagreement among its 35 unverified ones: alex/ah-27#1 was checked, and carried Strata's own "differs" line. (A note
of corrections at the end of `docs/V10_REPORT.md` says the same.)
<!-- sources: docs/v10_evidence/heldout_run/A/audit_report.jsonl:1-26 ("agrees" field); docs/v10_evidence/heldout_run/A/audit_sample.jsonl:1-26 ("strata_independent_check.status"); docs/V10_REPORT.md:24-28; docs/V10_REPORT.md:177-193; docs/V10_REPORT.md:577-578 -->

### The twelve differences, and the one that could not be checked

| turn | question, in a few words | Strata answered | the recalculation found | V10's cause |
| --- | --- | --- | --- | --- |
| alex/ah-18#1 | SPY's move from 14:30 to the close | "the outcome happened on 0 of 2,719 days (0.0%)" | +0.003% on average, higher on 52.3% | a movement answered as "0 of N" |
| riley/rh-01#1 | IWM open to close, since 2000 | 0 of 6,665 days | -0.010% on average, higher on 51.1% | "0 of N" |
| alex/ah-15#1 | SPY open to close, since 2016 | 0 of 2,742 days | +0.019% on average, higher on 54.2% | "0 of N" |
| riley/rh-04#1 | SPY open to close | 0 of 8,515 days | +0.006% on average, higher on 52.4% | "0 of N" |
| jordan/jh-21#2 | SPY open to close after a gap down | 0 of 3,698 days | +0.014% on average, higher on 53.2% | "0 of N" |
| jordan/jh-21#6 | QQQ open to close after a gap down | 0 of 3,056 days | +0.020% on average, higher on 53.1% | "0 of N" |
| sam/sh-02#1 | SPY closes above its open when below the open at 12:00 | 1,487 of 2,741 (54.3%) | 321 of 1,254 (25.6%) | the condition in the reading was not applied |
| morgan/mh-18#1 | SPY over 5 sessions after a 2% fall | +0.85% (median +0.78%, higher on 60.1%) | +0.62% or +0.79% by the two readings of the sentence | the measurement is not the one described |
| jordan/jh-16#1 | SPY over 10 sessions after a 2% fall with the VIX above 35 | +1.72% (median +3.08%, higher on 67.0%) | +1.23% or +1.68% | the measurement is not the one described |
| alex/ah-24#1 | IWM after 4 or more down sessions: "the next session closes above its own open" | 53.3% (any day 54.6%) | 51.3% (any day 51.1%); 53.3% is the close five sessions later against that open | a figure under the wrong label |
| casey/ch-18#1 | QQQ touches +1% from the open | 1,202 of 6,973 (19.4%), 780 with the order unknown | 2,137 of 6,973 (30.6%) as described; Strata's counts match "+1% before -0.5%", and 19.4% is of the 6,193 decided days | an undisclosed second level |
| alex/ah-27#1 | SPY trades below the previous session's low | 3,881 of 8,515 (45.6%); Strata's own check found 3,870 and said so | 3,824 (44.9%) strictly below | a boundary difference |
| morgan/mh-09#1 (not checked) | a comparison of two studies | "Both happened equally often (0.0%): 289 days with Changed review, start, 289 days with previous" | nothing to recalculate from | could not be checked |
<!-- sources: docs/v10_evidence/heldout_run/A/audit_report.jsonl:2,5,7,8,10,11,12,16,18,19,20,23,24; docs/v10_evidence/heldout_run/A/audit_sample.jsonl (same keys); docs/V10_REPORT.md:180-188 -->

### What V11 did about each

Strata V11 has two ways to answer. The older one is the conversation path of `strata.ai` (built-in readers, the study and
relation engines, `strata.research.verify` as the second calculation). The new one is the tool path: a plan written
against `strata.plan.schema`, calculated twice by `strata.plan.study` and by a second, separately written
session-by-session interpreter, and compared by `strata.plan.agree`. Four kinds of difference (10 of the 12 turns) were
fixed in the old path after the V10 run, with tests in `test_v10_heldout.py`. Of the V11 audit test files,
`test_v11_audit_answers.py` returns to one of them, to extend the "0 of N" fix to comparisons and sweeps.
<!-- sources: backend/strata/plan/result.py:1-9; backend/strata/plan/result.py:20-21; backend/strata/plan/agree.py:1-10; docs/V10_REPORT.md:201-212; backend/tests/test_v10_heldout.py:16-58; backend/tests/test_v11_audit_answers.py:1-7 -->

| difference | root cause | what changed | test that pins it |
| --- | --- | --- | --- |
| "0 of N" (6 turns) | a movement study answered through the frequency wording, after an older reader's restatement | Old path, after V10: a study with no target is worded as a movement and an older reader's empty study is not run. V11 extends this to comparisons and sweeps of studies with no target (the mh-09 pattern). Tool path: a movement is a `statistics` measure, stated as an average with median and range; a frequency sentence states its own outcome. | `test_v10_heldout.py::test_an_older_readers_empty_study_is_not_a_reading`; `test_v11_audit_answers.py::test_two_studies_without_a_target_are_compared_by_how_the_price_moved`, `::test_sweep_and_compare_text_do_not_print_a_frequency_of_nothing` |
| condition not applied (sh-02) | the handoff to the study engine dropped a condition the reader held | Old path, after V10: such a question runs on the relation engine, or Strata says the condition cannot be combined. The four `test_v11_audit_*.py` files hold no test for this difference. Tool path: the reading shown is rendered from the same plan both calculations receive, and each condition's true, false and unknown counts are reported and compared. | `test_v10_heldout.py::test_a_condition_the_study_engine_cannot_express_is_never_left_out` |
| "N sessions later" (mh-18, jh-16) | measured from the next open, not from the close the reading named | Old path, after V10: from the close of the day the condition was met. The four `test_v11_audit_*.py` files hold no test for this difference. Tool path: a value "day k" is defined as the same value looked at from session i + k. | `test_v10_heldout.py::test_n_sessions_later_is_measured_from_the_close_of_the_day_the_condition_was_met` |
| wrong label (ah-24) | the five-session horizon applied to a second variant labelled "the next session" | Old path, after V10: one reading of the outcome, labelled with the horizon. Tool path: each extra measure is run as a plan of its own and labelled from its own rendering. | `test_v10_heldout.py::test_n_sessions_later_is_measured_from_the_close_of_the_day_the_condition_was_met` (its ah-24 part) |
| second level (ch-18) | a stop of -0.5% applied and not said; undecided days left out of the share without a word | Old path, V11: the headline names both levels and gives target first, stop first, neither and order unknown, each over all 6,973 days; then 19.4% of the 6,193 decidable days with bounds of 17.2% to 28.4%; the "days it did not" tile becomes "stop first or neither level". Tool path: a race states its four counts on one denominator; a frequency leaves undetermined outcomes out of `n` and says so in a note. | `test_v11_audit_answers.py::test_a_study_with_a_stop_names_both_levels_and_counts_on_one_denominator`, `::test_the_days_it_did_not_happen_are_not_counted_with_the_undecided_ones` |
| boundary (ah-27) | three causes: `<=` where the reading said "below"; the previous low from another price feed than the session's own; ties decided by single-precision daily prices | V11: one definition for every calculation. A session's high and low come from its whole one-minute bars, else the daily record; the previous session's by the same rule; above and below are strict; every price is rounded to 4 decimals when loaded. The study engine, `Reference.frequency`, `profile.relation_frequency` and `Reference.relation` must find the same sessions. On the real store the test expects 3,831 of 8,515 in all four. | `test_v11_audit_levels.py::test_every_calculation_finds_the_same_sessions`, `::test_previous_level_is_the_previous_sessions_own`, `::test_the_wording_does_not_pick_the_count`, `::test_rounding_is_numpy_round_everywhere`, `::test_real_spy_counts_agree` (skipped when the real data is absent) |
| the flagged disagreement itself (ah-27) | V10 kept the engine's 3,881 in the headline as the answer, under a "Disagreement" line that gave the check's 3,870 | Old path, V11: neither figure is the answer; equal counts on different sessions are a disagreement. | `test_v11_audit_answers.py::test_a_disagreement_withholds_the_answer`, `::test_equal_counts_on_different_sessions_are_a_disagreement`, `::test_the_agent_withholds_a_result_whose_check_disagrees` |
| not checkable (mh-09) | two studies without a target compared as frequencies, with internal version labels in the headline | Old path, V11: compared by how the price moved, each side named by its reading and period; a study with a target and one without "measure different things". | `test_v11_audit_answers.py::test_two_studies_without_a_target_are_compared_by_how_the_price_moved`, `::test_a_study_with_a_target_and_one_without_measure_different_things` |
<!-- sources: backend/tests/test_v10_heldout.py::test_an_older_readers_empty_study_is_not_a_reading; backend/tests/test_v10_heldout.py::test_a_condition_the_study_engine_cannot_express_is_never_left_out; backend/tests/test_v10_heldout.py::test_n_sessions_later_is_measured_from_the_close_of_the_day_the_condition_was_met; backend/tests/test_v11_audit_answers.py:1-7; backend/tests/test_v11_audit_answers.py::test_a_study_with_a_stop_names_both_levels_and_counts_on_one_denominator; backend/tests/test_v11_audit_answers.py::test_the_days_it_did_not_happen_are_not_counted_with_the_undecided_ones; backend/tests/test_v11_audit_answers.py::test_two_studies_without_a_target_are_compared_by_how_the_price_moved; backend/tests/test_v11_audit_answers.py::test_a_disagreement_withholds_the_answer; backend/tests/test_v11_audit_levels.py:1-10; backend/tests/test_v11_audit_levels.py::test_real_spy_counts_agree; backend/strata/plan/result.py:145-175; backend/strata/plan/result.py:271-273; backend/strata/plan/result.py:306-320; backend/strata/plan/result.py:348; backend/strata/ai/answer.py:101; docs/V10_REPORT.md:395; backend/strata/plan/result.py:339-349; backend/strata/plan/agree.py:135-150; docs/PLAN_CALCULATION.md:75-78; docs/PLAN_CALCULATION.md:117; docs/PLAN_CALCULATION.md:140 -->

The tool path's frequency keeps one habit of the V10 answer on casey/ch-18#1: a session whose outcome cannot be
determined is in neither `k` nor `n`. The difference is that the result says how many such sessions there are.
<!-- sources: docs/PLAN_CALCULATION.md:139-140; backend/strata/plan/result.py:271-273 -->

Two items V10 left open were not audit differences and were also addressed. "List those days" while another reading
waits, or after a different question, no longer lists another question's days. "Risk 1.5% of the account" is no longer
sized to the stop when a premium stop is added: the basis is a kept field, set only by the user's words and said wherever
the size is said (`test_v11_audit_sizing.py`). Another file, `test_v11_audit_leftovers.py`, covers defects found when the audit was verified again: the
VIX of a holiday row used as the previous session's, a condition without an operator or a number read by the second calculation as if one had been given, and answer sentences
that misstate a maximum loss, a risk budget, what a percentage is of, or a reliability verdict.
<!-- sources: docs/V10_REPORT.md:219-222; backend/tests/test_v11_audit_answers.py::test_a_list_request_while_a_reading_waits_keeps_it_waiting; backend/tests/test_v11_audit_sizing.py:1-7; backend/tests/test_v11_audit_sizing.py::test_riley_keeps_the_maximum_loss_when_a_premium_stop_is_added; backend/tests/test_v11_audit_leftovers.py:1-5; backend/tests/test_v11_audit_leftovers.py::test_the_engine_reads_the_vix_of_the_instruments_previous_session; backend/tests/test_v11_audit_leftovers.py::test_the_reference_refuses_a_condition_without_an_operator_or_a_number -->

### The audited calculations on the new path

After the evaluation, each of the 26 audited calculations was written as V11 research plans by a fresh agent (57 plans in
all, every one a study), run on the stored history, and set beside the auditor's own figures. Every difference was then
checked by a second agent with a program of its own that does not import Strata and reproduces both sides. All 57 plans
came back `confirmed`: the two calculators agree on each.

| result on the plan path | answers | what it means |
| --- | --- | --- |
| same | 11 | every figure the auditor reports that a plan can reach is identical |
| differs by a stated convention | 14 | a few sessions differ; the cause is a rule that `docs/PLAN_CALCULATION.md` states |
| no auditor figure | 1 | morgan/mh-09#1: the auditor recalculated nothing, so there is nothing to compare |
| a calculator's defect | 0 | |

The 14 differences have four causes:

| convention | answers | example |
| --- | --- | --- |
| **Ties.** The daily record is stored in single precision, so a close of 435.69 is held as 435.690002. The auditor compared the stored values as they are; the plan path rounds every stored price to 4 decimals and compares at 6, so two prices equal to the cent are a tie. | 8: alex/ah-15#1, ah-18#1, ah-24#1; jordan/jh-21#2, jh-21#6; riley/rh-01#1, rh-04#1; sam/sh-02#1 | sam/sh-02#1: 319 of 1,254 on the plan path, 321 for the auditor; the two sessions are 2019-06-14 and 2023-04-21 |
| **Which high and low.** The auditor took a session's high and low from the daily record. On a session with whole one-minute bars the plan path takes them from the bars together with the close, for the session and the one before alike. | 3: alex/ah-27#1, morgan/mh-01#1, sam/sh-21#1 | alex/ah-27#1: 3,831 of 8,515 against 3,824; 13 sessions differ, all after 2016 |
| **The close is an observation.** In a window that runs to the close, the plan path counts the daily record's close as one more traded price in the last minute; the auditor used the bars only. | 2: alex/ah-08#1, morgan/mh-12#1 | morgan/mh-12#1: 879 sessions against 880; the one session is 2017-10-20, where the close (257.11) was above the last bar's high (257.09) |
| **Early closes and half-hour boundaries.** A clock time after 13:00 has no value on an early close, so a comparison across all thirteen half hours leaves the 22 early closes out; and a later half hour starts at the close of the bar before it. | 1: casey/ch-03#1 | 574 of 2,719 against the auditor's 579 of 2,741; both are 21.1% |

On the eight "ties" answers the plan path's figure is the one that follows from the prices as quoted: on the sessions
that differ, the two prices being compared are the same to the cent, and the auditor's "higher" or "lower" came from
what a number stored in single precision holds beyond the cent (its fifth to seventh decimal place). On the other six the two sides made different, defensible choices, and Strata's is
written down. The plan language cannot ask for everything the auditor calculated on any of the six: not for the daily
record's high or low on a session that has minute bars (three answers), not for a bar's open at a minute other than
09:30 (two, and it moves a figure on one of them), and not for the last time a low was reached, which the auditor gave
as an alternative on the sixth (33.6% and 13.4%, where the first time gives the auditor and the plan alike 33.8% and
13.2%). That is a limit, stated under "What V11 does not do".

Five "same" answers have side figures in the auditor's note that no plan reaches: a label-shuffling test across
weekdays (alex/ah-03#1), a bootstrap interval where Strata gives a t interval (jordan/jh-16#1, morgan/mh-18#1), and a
figure from the daily record on sessions that have minute bars (casey/ch-07#1: 58 of 217; riley/rh-22#6: 1,167).

The 26 answers, their plans and what each gave are a permanent test (`backend/tests/test_v11_v10_audit_plans.py`, data in
`backend/tests/data/v10_audit_plans.jsonl`): 59 tests without data, and 57 that re-run every plan on the stored history
(`STRATA_REGRESSION=studies`; all pass on the final code). The agents' full findings are in
`docs/v11_evidence/results/after_tally/v10_audit_on_plan_path.json`. This comparison is no part of what the evaluation
measured: it was made after the tally, on questions seen in V10.
<!-- sources: docs/v11_evidence/results/after_tally/v10_audit_on_plan_path.json (counts, causes, every turn's comparison and both agents' findings); backend/tests/test_v11_v10_audit_plans.py; backend/tests/data/v10_audit_plans.jsonl; docs/PLAN_CALCULATION.md sections 1 to 3 -->

### When two calculations disagree now

On the tool path every study is calculated twice and compared field by field and session by session, with a final pass
over every field of both results. If anything differs, the result's `status` is `withheld`. The headline begins
"Withheld: two independent calculations of this plan do not agree, so no figure is given", then says in how many places
they differ and where the first difference lies, in words and without a value of either calculation. The figures of
both calculations are kept in the stored record (`first_calculation`, `second_calculation`) and are handed over only as
unconfirmed values: under the key `unconfirmed` of a tool result and under the technical details of an answer, with a
note that the disagreement is a defect to report, not a result. A plan with several measures is withheld whole if one
measure is. An assistant connected over MCP is told to say the result is withheld and why and to report none of its
figures; the model inside the application is not given them at all. (As evaluated, the two calculations' figures stood
side by side in the tool result itself; see "Changed after the evaluation".) The tools that build on a
result (listing its sessions, a chart, a comparison, using its sessions as a condition) refuse a withheld one with an
error of kind `unconfirmed`. The command line exits with code 2.
<!-- sources: backend/strata/plan/agree.py:153-187; backend/strata/plan/result.py:322-325; backend/strata/plan/result.py:354-360; backend/strata/plan/toolkit.py:622-626; backend/strata/plan/toolkit.py:523-524; backend/strata/plan/toolkit.py:673-675; backend/strata/plan/toolkit.py:762-763; backend/strata/plan/toolkit.py:852-853; backend/strata/plan/__main__.py:11; backend/strata/plan/__main__.py:124; backend/tests/test_v11_toolkit.py::test_when_the_two_calculations_disagree_nothing_is_presented_as_the_answer -->

On the old path, when `strata.research.verify` returns `differs`, `answer.withhold` replaces the headline with
"Unconfirmed: two independent calculations disagree, so neither figure is given as the answer", gives both counts as
numbers labelled "(unconfirmed)", and removes the comparison with any day, the intervals, the chart and the follow-ups.
The agent applies it to the answers taken directly from stored bars (time of day, breakdowns by weekday or month,
relations and events) and to answers checked at the end of a turn. Where the check of an old-path answer finds no second calculation that covers it,
the answer is still shown, with the line "Not independently verified"; an answer for which no check is made (a comparison of runs or a sweep, among others) is shown with no such line; withholding applies only where
a check exists.
<!-- sources: backend/strata/ai/answer.py:96-136; backend/strata/ai/agent_v8.py:684-714; backend/strata/ai/agent_v8.py:1189-1191; docs/V10_REPORT.md:390-396; backend/strata/research/verify.py:28 (the check's own level, "Not verified"); frontend/src/pages/v8/Answer.tsx:31 (the line the page shows for it) and :195 (the line is drawn only for an answer that holds a check); backend/strata/ai/agent_v8.py:1151-1154 and 1172-1188 (a comparison and a sweep are given no check) -->

What this does not do: both tool-path calculations are given the same plan, so agreement shows that the arithmetic and
the data handling agree. It does not show that the plan says what the user meant.
<!-- sources: backend/strata/plan/agree.py:8-9 -->
