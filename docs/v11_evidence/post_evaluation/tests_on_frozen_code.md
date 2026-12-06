# The tests of the code as it is now, run against the code that was evaluated

A test that holds a correction should fail on the code before the correction. The whole test suite as it is now was
therefore also run against the tree as it was evaluated: the frozen copy of `backend/strata` (the 170 files of
`../results/frozen_code_files.sha256`), and every other file as in the copy of the tree taken at 23:31 on 2026-12-05,
before the first change. Only the test files were replaced by the ones of now; the evidence folders under `docs/` are
the repository's. One added test, run with the others, hashed the 170 files of the code under test against that list.
It passed. The first table below counts the suite's 3,399 tests and leaves that one out, so the run's own log ends with
2,761 passed.

| | passed | failed | could not run | skipped |
| --- | --- | --- | --- | --- |
| the code as it is now | 3,127 | 0 | 0 | 272 |
| the tree as evaluated | 2,760 | 363 | 0 | 276 |

"Could not run" is a test whose set-up failed or whose file could not be read on that code, for example because it
imports something that was added after the evaluation.

## The test files added after the evaluation

| file | tests | of them, on the tree as evaluated: failed | could not run | passed | skipped |
| --- | --- | --- | --- | --- | --- |
| `test_v11_entrypoint.py` | 130 | 129 | 0 | 1 | 0 |
| `test_v11_posteval_capped_readers.py` | 17 | 17 | 0 | 0 | 0 |
| `test_v11_posteval_capped_study.py` | 8 | 8 | 0 | 0 | 0 |
| `test_v11_posteval_close.py` | 12 | 12 | 0 | 0 | 0 |
| `test_v11_posteval_engine.py` | 17 | 16 | 0 | 1 | 0 |
| `test_v11_posteval_exit_basis.py` | 17 | 16 | 0 | 1 | 0 |
| `test_v11_posteval_plan.py` | 18 | 11 | 0 | 6 | 1 |
| `test_v11_posteval_reference.py` | 5 | 2 | 0 | 3 | 0 |
| `test_v11_posteval_tail.py` | 10 | 7 | 0 | 3 | 0 |
| `test_v11_posteval_withheld.py` | 30 | 30 | 0 | 0 | 0 |
| `test_v11_spend.py` | 77 | 53 | 0 | 24 | 0 |
| `test_v11_v10_audit_plans.py` | 116 | 0 | 0 | 59 | 57 |
| all 12 | 457 | 301 | 0 | 98 | 58 |

A test of these files that passes on the tree as evaluated holds something the corrections must not change (a case next to
the corrected one, or behaviour that was already right), or is a test of something the frozen code already did.

## Tests in files that existed at the evaluation and fail or cannot run on the tree as evaluated

| file | test | on the tree as evaluated | the test was | on the code as it is now |
| --- | --- | --- | --- | --- |
| `test_v11_audit_leftovers.py` | `test_a_share_that_is_neither_none_nor_all_is_not_shown_as_0_or_100_percent` | failed | added after the evaluation | passed |
| `test_v11_audit_leftovers.py` | `test_a_signal_timed_study_names_the_sessions_its_p_value_is_measured_against` | failed | added after the evaluation | passed |
| `test_v11_audit_leftovers.py` | `test_a_study_is_worded_in_percent_of_sessions_not_dollars_per_trade` | failed | added after the evaluation | passed |
| `test_v11_audit_leftovers.py` | `test_a_study_range_is_the_week_clustered_interval_and_says_so` | failed | added after the evaluation | passed |
| `test_v11_audit_leftovers.py` | `test_a_study_with_ambiguous_sessions_does_not_give_two_counts_of_qualifying_sessions` | failed | added after the evaluation | passed |
| `test_v11_audit_leftovers.py` | `test_a_study_with_no_test_is_not_told_about_its_p_value_or_an_adjusted_test` | failed | added after the evaluation | passed |
| `test_v11_audit_leftovers.py` | `test_one_ambiguous_session_is_said_in_the_singular` | failed | added after the evaluation | passed |
| `test_v11_audit_leftovers.py` | `test_the_robustness_message_says_a_study_verdict_that_is_the_headline_once` | failed | added after the evaluation | passed |
| `test_v11_audit_leftovers.py` | `test_the_study_detail_names_the_test_whose_p_value_is_shown` | failed | added after the evaluation | passed |
| `test_v11_backtest.py` | `test_a_long_flat_exit_expression_gives_a_short_message_quickly` | failed | added after the evaluation | passed |
| `test_v11_backtest.py` | `test_an_exit_with_no_recent_price_waits_until_the_close_of_its_session_and_no_longer` | failed | changed after the evaluation | passed |
| `test_v11_backtest.py` | `test_every_kind_of_read_back_message_writes_every_digit[account.capital-<lambda>-starts with 100000.00001;]` | failed | added after the evaluation | passed |
| `test_v11_backtest.py` | `test_every_kind_of_read_back_message_writes_every_digit[costs.commission_per_contract-<lambda>-charges 0.70000001 + 0]` | failed | added after the evaluation | passed |
| `test_v11_backtest.py` | `test_every_kind_of_read_back_message_writes_every_digit[costs.slippage_dollars-<lambda>-adds $0.01000001 a share]` | failed | added after the evaluation | passed |
| `test_v11_backtest.py` | `test_every_kind_of_read_back_message_writes_every_digit[costs.slippage_percent-<lambda>-makes fills 3.0000001%]` | failed | added after the evaluation | passed |
| `test_v11_backtest.py` | `test_every_kind_of_read_back_message_writes_every_digit[legs[0].strike-<lambda>-by delta 0.30000001 (]` | failed | added after the evaluation | passed |
| `test_v11_backtest.py` | `test_every_kind_of_read_back_message_writes_every_digit[size.value-<lambda>-sizes by $1000.0000001;]` | failed | added after the evaluation | passed |
| `test_v11_backtest.py` | `test_the_read_back_catches_a_corrupted_configuration[underlying exit joined to itself-<lambda>-exits]` | failed | changed after the evaluation | passed |
| `test_v11_backtest.py` | `test_the_read_back_catches_a_corrupted_configuration[underlying exit negated-<lambda>-exits]` | failed | changed after the evaluation | passed |
| `test_v11_backtest.py` | `test_the_read_back_reports_an_exit_too_deeply_nested_to_read_and_does_not_crash[1000]` | failed | added after the evaluation | passed |
| `test_v11_backtest.py` | `test_the_read_back_reports_an_exit_too_deeply_nested_to_read_and_does_not_crash[3000]` | failed | added after the evaluation | passed |
| `test_v11_backtest.py` | `test_the_read_back_reports_an_exit_too_deeply_nested_to_read_and_does_not_crash[60]` | failed | added after the evaluation | passed |
| `test_v11_backtest.py` | `test_the_read_back_writes_every_digit_of_a_number_that_differs_in_the_seventh` | failed | added after the evaluation | passed |
| `test_v11_heldout_tool.py` | `test_the_technical_record_of_a_withheld_result_says_it_is_withheld_and_keeps_its_values_under_unconfirmed` | failed | added after the evaluation | passed |
| `test_v11_heldout_tool.py` | `test_the_technical_record_of_a_withheld_study_keeps_its_counts_under_unconfirmed` | failed | added after the evaluation | passed |
| `test_v11_mcp.py` | `test_at_the_size_limit_of_the_results_folder_a_run_is_refused_and_stored_results_stay_readable` | failed | added after the evaluation | passed |
| `test_v11_mcp.py` | `test_the_results_limit_must_be_a_finite_number_above_0[-1]` | failed | added after the evaluation | passed |
| `test_v11_mcp.py` | `test_the_results_limit_must_be_a_finite_number_above_0[0]` | failed | added after the evaluation | passed |
| `test_v11_mcp.py` | `test_the_results_limit_must_be_a_finite_number_above_0[inf]` | failed | added after the evaluation | passed |
| `test_v11_mcp.py` | `test_the_results_limit_must_be_a_finite_number_above_0[nan]` | failed | added after the evaluation | passed |
| `test_v11_plan_api.py` | `test_explore_shows_no_table_of_a_withheld_result` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_a_backtest_answer_and_two_results_in_one_message` | failed | changed after the evaluation | passed |
| `test_v11_toolagent.py` | `test_a_check_that_every_item_failed_is_named_with_no_number_in_what_the_model_may_say` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_a_direct_answer_is_built_from_the_result_record` | failed | changed after the evaluation | passed |
| `test_v11_toolagent.py` | `test_a_real_withheld_backtest_hands_over_the_names_of_its_failed_checks` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_a_withheld_answer_does_not_repeat_a_dropped_number_in_the_trace_and_reads_a_suggestion_as_everywhere_else` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_a_withheld_result_gives_no_figure` | failed | changed after the evaluation | passed |
| `test_v11_toolagent.py` | `test_a_withheld_result_next_to_a_shown_one_keeps_both_checks_and_matching_names` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_an_answer_on_several_results_gives_each_its_own_check` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_an_answer_resting_on_several_withheld_results_names_each_even_when_their_checks_say_the_same` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_the_check_line_of_a_backtest_says_what_was_checked_and_names_what_failed` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_the_check_line_of_a_study_says_it_was_calculated_twice` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_the_label_of_a_confirmed_backtest_says_what_the_audit_did_of_the_strikes_and_the_expirations` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_the_line_of_a_decline_in_the_trace_holds_only_the_words_the_number_check_kept` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_the_line_of_a_finish_names_the_results_the_answer_rests_on` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_the_lines_of_a_withheld_result_read_the_hand_over_and_its_values_are_only_in_the_technical_details` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_the_model_reads_no_unconfirmed_value_of_a_withheld_study_in_any_tool_message` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_two_withheld_studies_in_one_answer_each_have_their_own_part` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_what_the_model_is_given_of_a_result_holds_nothing_under_unconfirmed` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_what_the_model_may_say_of_a_withheld_backtest_is_each_failed_checks_name_and_number_failed` | failed | added after the evaluation | passed |
| `test_v11_toolagent.py` | `test_what_the_model_may_say_of_a_withheld_study_is_how_many_places_differ` | failed | added after the evaluation | passed |
| `test_v11_toolkit.py` | `test_a_missing_folder_of_results_holds_nothing` | failed | added after the evaluation | passed |
| `test_v11_toolkit.py` | `test_an_infinite_limit_never_refuses_and_large_limits_read_plainly` | failed | added after the evaluation | passed |
| `test_v11_toolkit.py` | `test_at_the_size_limit_a_backtest_is_refused_before_it_runs` | failed | added after the evaluation | passed |
| `test_v11_toolkit.py` | `test_at_the_size_limit_nothing_is_calculated_and_stored_results_stay_readable` | failed | added after the evaluation | passed |
| `test_v11_toolkit.py` | `test_the_refusal_names_the_flag_only_for_the_mcp_server` | failed | added after the evaluation | passed |
| `test_v11_toolkit.py` | `test_the_short_listing_files_count_toward_the_size` | failed | added after the evaluation | passed |
| `test_v11_toolkit.py` | `test_the_size_limit_is_told_to_the_model` | failed | added after the evaluation | passed |
| `test_v11_toolkit.py` | `test_under_the_size_limit_a_plan_runs` | failed | added after the evaluation | passed |
| `test_v11_toolkit.py` | `test_when_the_two_calculations_disagree_nothing_is_presented_as_the_answer` | failed | changed after the evaluation | passed |
| `test_v11_toolkit_backtest.py` | `test_a_backtest_with_no_entry_moment_says_it_has_no_trades_and_that_nothing_was_run` | failed | added after the evaluation | passed |
| `test_v11_toolkit_backtest.py` | `test_the_trades_of_a_withheld_backtest_are_never_handed_over_as_a_result` | failed | changed after the evaluation | passed |

## On the code as it is now

No test fails.
