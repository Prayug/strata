# The last run of the whole backend test suite, by test file

The run was made on 2026-12-06 after the last change to the code or its tests (06:11:51), with
`PYTHONDONTWRITEBYTECODE=1 STRATA_INSTANCE_GUARD=0 .venv/bin/python -B -m pytest -p no:warnings -q -o addopts= -p no:cacheprovider -rs --junitxml=<record>` from `backend/`.
This table was made from that run's record by `scripts/suite_by_file.py`. The record itself (a junit file of about
half a megabyte that holds the developer's folder names) is not in the repository, so the table cannot be made again
from the repository; the run can be repeated. The tests the run skipped need the stored history or are opt-in. Those of
`test_v11_regression.py`, `test_v11_v10_audit_plans.py` and `test_v11_posteval_plan.py` were run separately against the
stored history (scoring log, last entry, point 8); the one of `test_v8.py` was not.

The run began at 2026-12-06T06:14:17.835248-08:00 (as its record says) and took 226.044 seconds.
The record's own totals: tests 3399, failures 0, errors 0, skipped 272.

| test file | tests | passed | skipped | failed | errors |
| --- | --- | --- | --- | --- | --- |
| `test_bench_gate.py` | 5 | 5 | 0 | 0 | 0 |
| `test_core.py` | 16 | 16 | 0 | 0 | 0 |
| `test_data_folder_guard.py` | 5 | 5 | 0 | 0 | 0 |
| `test_data_research_opt.py` | 9 | 9 | 0 | 0 | 0 |
| `test_engine_hand.py` | 21 | 21 | 0 | 0 | 0 |
| `test_finalize_once.py` | 2 | 2 | 0 | 0 | 0 |
| `test_live.py` | 12 | 0 | 12 | 0 | 0 |
| `test_lookahead_repro.py` | 6 | 6 | 0 | 0 | 0 |
| `test_margin_execution.py` | 9 | 9 | 0 | 0 | 0 |
| `test_reproducibility.py` | 4 | 4 | 0 | 0 | 0 |
| `test_v10.py` | 35 | 35 | 0 | 0 | 0 |
| `test_v10_heldout.py` | 7 | 7 | 0 | 0 | 0 |
| `test_v11_agree.py` | 15 | 15 | 0 | 0 | 0 |
| `test_v11_audit_answers.py` | 15 | 15 | 0 | 0 | 0 |
| `test_v11_audit_leftovers.py` | 27 | 27 | 0 | 0 | 0 |
| `test_v11_audit_levels.py` | 23 | 23 | 0 | 0 | 0 |
| `test_v11_audit_sizing.py` | 9 | 9 | 0 | 0 | 0 |
| `test_v11_backtest.py` | 105 | 105 | 0 | 0 | 0 |
| `test_v11_edges.py` | 367 | 367 | 0 | 0 | 0 |
| `test_v11_entrypoint.py` | 130 | 130 | 0 | 0 | 0 |
| `test_v11_fuzz.py` | 9 | 9 | 0 | 0 | 0 |
| `test_v11_guide.py` | 112 | 112 | 0 | 0 | 0 |
| `test_v11_heldout_tool.py` | 37 | 37 | 0 | 0 | 0 |
| `test_v11_mcp.py` | 9 | 9 | 0 | 0 | 0 |
| `test_v11_plan_api.py` | 5 | 5 | 0 | 0 | 0 |
| `test_v11_plan_audit.py` | 44 | 44 | 0 | 0 | 0 |
| `test_v11_plan_cli.py` | 6 | 6 | 0 | 0 | 0 |
| `test_v11_posteval_capped_readers.py` | 17 | 17 | 0 | 0 | 0 |
| `test_v11_posteval_capped_study.py` | 8 | 8 | 0 | 0 | 0 |
| `test_v11_posteval_close.py` | 12 | 12 | 0 | 0 | 0 |
| `test_v11_posteval_engine.py` | 17 | 17 | 0 | 0 | 0 |
| `test_v11_posteval_exit_basis.py` | 17 | 17 | 0 | 0 | 0 |
| `test_v11_posteval_plan.py` | 18 | 17 | 1 | 0 | 0 |
| `test_v11_posteval_reference.py` | 5 | 5 | 0 | 0 | 0 |
| `test_v11_posteval_tail.py` | 10 | 10 | 0 | 0 | 0 |
| `test_v11_posteval_withheld.py` | 30 | 30 | 0 | 0 | 0 |
| `test_v11_recheck.py` | 52 | 52 | 0 | 0 | 0 |
| `test_v11_regression.py` | 404 | 203 | 201 | 0 | 0 |
| `test_v11_render.py` | 604 | 604 | 0 | 0 | 0 |
| `test_v11_schema.py` | 3 | 3 | 0 | 0 | 0 |
| `test_v11_spend.py` | 77 | 77 | 0 | 0 | 0 |
| `test_v11_study.py` | 57 | 57 | 0 | 0 | 0 |
| `test_v11_toolagent.py` | 100 | 100 | 0 | 0 | 0 |
| `test_v11_toolkit.py` | 42 | 42 | 0 | 0 | 0 |
| `test_v11_toolkit_backtest.py` | 13 | 13 | 0 | 0 | 0 |
| `test_v11_v10_audit_plans.py` | 116 | 59 | 57 | 0 | 0 |
| `test_v11_validate.py` | 168 | 168 | 0 | 0 | 0 |
| `test_v11_worker.py` | 7 | 7 | 0 | 0 | 0 |
| `test_v2_research.py` | 56 | 56 | 0 | 0 | 0 |
| `test_v3_agent.py` | 25 | 25 | 0 | 0 | 0 |
| `test_v3_data.py` | 21 | 21 | 0 | 0 | 0 |
| `test_v3_stateful.py` | 37 | 37 | 0 | 0 | 0 |
| `test_v3_trades.py` | 9 | 9 | 0 | 0 | 0 |
| `test_v4_execution_data.py` | 23 | 23 | 0 | 0 | 0 |
| `test_v4_research.py` | 24 | 24 | 0 | 0 | 0 |
| `test_v4_stats.py` | 15 | 15 | 0 | 0 | 0 |
| `test_v5_engine.py` | 19 | 19 | 0 | 0 | 0 |
| `test_v5_forward_ml.py` | 7 | 7 | 0 | 0 | 0 |
| `test_v5_graph.py` | 32 | 32 | 0 | 0 | 0 |
| `test_v5_ide.py` | 11 | 11 | 0 | 0 | 0 |
| `test_v5_market.py` | 11 | 11 | 0 | 0 | 0 |
| `test_v6_access.py` | 10 | 10 | 0 | 0 | 0 |
| `test_v6_alpaca.py` | 13 | 13 | 0 | 0 | 0 |
| `test_v6_audit.py` | 12 | 12 | 0 | 0 | 0 |
| `test_v6_bars.py` | 5 | 5 | 0 | 0 | 0 |
| `test_v6_budget.py` | 7 | 7 | 0 | 0 | 0 |
| `test_v6_forward.py` | 10 | 10 | 0 | 0 | 0 |
| `test_v6_import.py` | 4 | 4 | 0 | 0 | 0 |
| `test_v6_instance.py` | 11 | 11 | 0 | 0 | 0 |
| `test_v6_ml.py` | 6 | 6 | 0 | 0 | 0 |
| `test_v6_nl_eval.py` | 9 | 9 | 0 | 0 | 0 |
| `test_v6_readiness.py` | 3 | 3 | 0 | 0 | 0 |
| `test_v6_security.py` | 21 | 21 | 0 | 0 | 0 |
| `test_v6_usecase.py` | 4 | 4 | 0 | 0 | 0 |
| `test_v7_collector.py` | 8 | 8 | 0 | 0 | 0 |
| `test_v7_engine.py` | 11 | 11 | 0 | 0 | 0 |
| `test_v7_expansion.py` | 12 | 12 | 0 | 0 | 0 |
| `test_v7_experiment.py` | 12 | 12 | 0 | 0 | 0 |
| `test_v7_forward.py` | 8 | 8 | 0 | 0 | 0 |
| `test_v7_hires.py` | 13 | 13 | 0 | 0 | 0 |
| `test_v7_performance.py` | 7 | 7 | 0 | 0 | 0 |
| `test_v7_planner.py` | 13 | 13 | 0 | 0 | 0 |
| `test_v7_questions.py` | 10 | 10 | 0 | 0 | 0 |
| `test_v7_quotes.py` | 10 | 10 | 0 | 0 | 0 |
| `test_v7_readers.py` | 12 | 12 | 0 | 0 | 0 |
| `test_v7_readiness.py` | 6 | 6 | 0 | 0 | 0 |
| `test_v7_replay.py` | 6 | 6 | 0 | 0 | 0 |
| `test_v8.py` | 24 | 23 | 1 | 0 | 0 |
| `test_v9.py` | 19 | 19 | 0 | 0 | 0 |
| `test_v9_output.py` | 2 | 2 | 0 | 0 | 0 |
| **all 90 files** | 3399 | 3127 | 272 | 0 | 0 |
