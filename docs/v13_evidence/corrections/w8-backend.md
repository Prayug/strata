# w8-backend (backend integrator, after the w7a/w7c/w7 passes)

Started 08:42, report 08:53. Edits only in backend/ (no docs change was needed). Server: my own, port 8891, on a copy of the users'
sandbox ($S/w8/sb, made with cp -Rc from sandbox/users2; nothing written to users2), started from the live tree AFTER every code
edit (restarted once after the head fix), stopped at the end.

## 1. PATCHES FOR OTHERS (11 backend reports)

| report / item | outcome |
|---|---|
| w7a-eng | none listed |
| w7a-assistant 1 (tests/test_v13_int_b.py code_fingerprint) | already there (lead) |
| w7a-assistant 2 (plan_api STATUS code_changed 409) | already there (lead) |
| w7a-assistant 3 (docs/MCP.md "Changed code" row) | already there (second assistant engineer) |
| w7a-words 1 (toolkit EXIT_KINDS legend, engine 7.2.3/7.2.4 words) | already there |
| w7a-words 2 (exit_unfilled in toolkit _trade_row and library trade row) | already there (toolkit.py:2134; library.py:1297) |
| w7a-tools13 1 (test_v13_int_b record) | already there |
| w7a-tools13 2 (lab tool description: holdout's figures) | already there |
| w7a-futures, w7a-account | none listed |
| w7c-studyback 1 (toolkit Store.load -> RS.read_units) | applied as written |
| w7c-studyback 2 (library _cached -> RS.read_units) | applied as written |
| w7c-studyback 3 (tool_get_rows `why` for not_evaluable rows) | applied as written; plus the optional description words, reworded: "not_evaluable (each row carries `why`: what could not be checked)" |
| w7c-studyback 4 (V.shown_kind for get_rows columns and both chart_data units) | applied as written (3 replacements) |
| w7c-studyback 5 (plan guide sentence on the unit field) | applied as written; the guide's word-limit test passes (test_v11_guide) |
| w7c-studyback 6 (insight _value_text/_fmt_measure -> RS.fmt_measure with the plan; and the row["value"] call) | applied as written |
| w7c-assistant 1 (plan_api: kit.made_by("page") in _run_from and plan_run; `import contextlib`) | applied as written; the "fill job's run-again" part applied in strata/data/fill.py rerun() (that is where the job calls toolkit.run_again; plan_api only starts the job): wrapped in made_by("page") with the same getattr/nullcontext guard, `import contextlib` added |
| w7c-assistant 2 (insight: "One of several settings" when origin.batch.of > 1) | applied as written |
| w7c-assistant 3 (frontend source_label) | not applied: frontend, not mine |
| w7c-words 1 (render.split: a year without a thousands separator) | applied as written |
| w7c-words 2 (backtest.py withheld branch: the D7 credit/debit sentence) | applied as written (check name verified identical to backtest.py:1702) |
| w7c-futures 1 (futures/tools.py run: P.job_payload) | applied as written |
| w7c-futures 2 (toolkit _run_futures: _fp.job_payload) | applied as written |
| w7c-futures 3 (futures brief: level_break headline, distance_dollars) | applied as written |
| w7c-futures 4 (futures brief: account block, wiped words first in headline) | applied as written |
| w7c-futures 5 (futures brief: starting balance and margin notes) | applied as written |
| w7c-futures 6 (get_trades after_wiped_out per trade) | not applied: not drafted by its author; no time |
| w7c-account (account/tools.py SURVIVAL_RULE) | applied as written (verified the head popped from pass_rate carries answer_kind) |

## 2. Contracts, end to end (server :8891 on the copy; what the page reads)

- C-1 HOLDS after one fix of mine (below).
  - GET /api/lib/results/1d81bf227a57: measures[0] value_kind "number", unit_label "$ per $10,000"; measure headline and result
    headline "average +14.79 $ per $10,000, median +3.42 $ per $10,000 (562 sessions); ... average -1.47 $ per $10,000"; the
    second measure is a frequency (value_kind null) and keeps "50.5% (284 of 562) ... The difference is 2.0 percentage points"
    (a share: correct). difference block of measure 0 has numbers only (no words with %).
  - b3b3a8886d45: three measures value_kind "number", unit_label "bp"; headline "averages -0.40 bp (median +0.17 bp; from
    -135.23 bp to +192.49 bp); it is above zero on 50.1% of them" (the 50.1% is a share). Card figure "-0.40 bp".
  - bcd2abc0063c: value_kind "number", unit_label "bp"; headline "2016-2019: average -0.40 bp, median +0.17 bp (992 sessions);
    2020-2022: average -0.46 bp, median -1.31 bp"; card short the same.
  - Library list (GET /api/lib/entries) DID NOT HOLD: the three entries' headline still read "+14.79%", "-0.40%",
    "average -0.40%, median +0.17%" (heads are read from the .head.json, which has no plan, so read_units never ran). FIXED (below);
    after the fix, the same entries read "+14.79 $ per $10,000", "-0.40 bp", "average -0.40 bp". list_research's `summary` for
    1d81bf227a57 also reads "$ per $10,000" now (it had the same cause).
- C-2 HOLDS after one fix of mine (below). daba91dbec4d: the tool's analysis[2] and the result view's insight finding "years" both
  say "over the years with at least 20 sessions (2004, ... had fewer)", numbers.min_sessions 20; answer.points[1] the same cutoff.
  The short view (card) drew a year-by-year picture at a SECOND cutoff, 30 ("years of 30 sessions or more", library.py
  CARD_MIN_GROUP): fixed to insight.YEAR_MIN_SESSIONS (daba91dbec4d's card itself draws measure bars, not years, so it shows no
  year cutoff either way).
- C-3 HOLDS. Entries: 134 "older", 35 "affected". 6af032d47cd7: level "affected" (reasons: engine 7.1.0 + "May be affected: a
  session on which a condition could not be checked ...") in the result view, the card and the tool's get_result. 31fe4370ef40:
  "older" (only "It was calculated by engine 7.2.3; the current engine is 7.2.4.") in all three.
- C-4 HOLDS. GET /api/lib/compare?ids=155f0c393fc0,ecba5283709e: uncommon [{"id":"155f0c393fc0","label":"gross","sessions":1,
  "net":535.0,"dates":["2025-03-31"]}]; uncommon_words "Outside the 708 sessions all of them traded, gross traded 1 session that not
  all the others did (on 31 Mar 2025), for $535.00. On the shared sessions they made the same, so their totals differ only by these."
  The pair verdict adds "Their totals differ only by what was traded alone: gross on 1 session the other did not trade ($535.00)."
  No text says no session made a difference. compare_results carries the same under comparison.uncommon/uncommon_words.
- C-5 HOLDS. GET /api/futures/results/5d035b108081: account.wiped_out {"date":"2026-12-10","equity":-1147.0,...}, start_is_default
  true, drawdown_percent 106.2, margin_note "Margin is not modelled: ..."; headline starts "The account was wiped out on 10 Dec
  2026: ...". The tool's get_result (after w7c-futures 3-5) gives the same account block, the same headline, and notes ending with
  "Starting balance: $50,000, Strata's default (...)" and the margin note.
- C-6 HOLDS. GET /api/lib/results/072f04881969: batch {"size":12,"stored":12,"compare":"/compare?ids=...12 ids"}; the finding is
  "One of several settings: This is one of 12 settings run together (...)"; no "Neighbouring settings were not run" (also not in the
  tool's analysis).
- Account with no profit target HOLDS. POST /api/account/pass-rate {result_id 072f04881969, rules {starting_balance 50000, drawdown
  trailing_intraday 2000}, size 1}: answer_kind "survival", answer "... survived to the end of the data 87 times and failed 626 times
  ... no pass rate is given"; no other text gives a pass rate. Tool account_pass_rate: headline.answer_kind "survival", rule =
  SURVIVAL_RULE.
- Tool views vs page: get_result and get_research for 1d81bf227a57 (scaled study) and 072f04881969 (backtest): every figure in the
  tool's headline (14 + 7 for the study's two headlines, 4 for the backtest) is found in GET /api/lib/results/<id>. list_research
  summary for 1d81bf227a57 matches after the head fix. get_rows not_evaluable on b3b3a8886d45: row 2019-08-12 has `why`
  ("condition 1 (...) has no value for ..."), the scaled column's unit is "" (was "%").

## 3. What I fixed (with tests that fail without the fix)

1. C-1 on the Library list and list_research: result.head_units(h, record_path) reads a confirmed study head whose headline holds
   "%" in the measure's unit (reads its record once, only when the head's headline equals the record's; anything unreadable is left
   as stored; files are not rewritten). Called where heads are parsed and cached: library._head and toolkit ResultStore._head (so
   the record is read once per head file per process). Cold /api/lib/entries on the users' copy (489 entries, 14 such studies):
   2.7 s once; warm 0.06 s.
   Test: tests/test_v13_fix8_backend_heads.py (3 tests; the list test fails with head_units made the identity, seen).
2. C-2 on the card: library.card_of draws a year at insight.YEAR_MIN_SESSIONS (20) and its caption says that number (was
   CARD_MIN_GROUP, 30). tests/test_v12_library.py: new test_a_card_draws_a_year_at_the_same_cutoff_the_analysis_uses (fails with
   the cutoff at 30, seen); the existing caption assertion updated from "years of 30 sessions or more" to "years of 20 sessions or
   more" with a comment (the agreed contract; the bars drawn in that test are unchanged).

## 4. Tests run (after the last edit; logs $S/w8/testsA.log, $S/w8/testsB.log; both exit 0)
- A: every tests/test_v13_fix7_*.py (18 files), tests/test_v13_fix8_backend_heads.py, test_v13_perf2_identity, test_v13_perf_identity,
  test_v12_library, test_v12_lib_api, test_v13_rs_results, test_v11_posteval_withheld: 280 passed, 0 failed, 0 skipped.
- B: test_v11_toolkit, test_v12_insight, test_v12_tools, test_v11_guide (word limit), test_v11_render, test_v11_plan_api,
  test_v12_fill, test_v13_int_b, test_v13_account_tools, test_v13_fix4_tools13_users, test_v13_fix4_tools13_w5,
  test_v13_fix3_futures_review, test_v13_fix6_reporting, test_v12_compare, test_v11_mcp: 969 passed, 0 failed, 0 skipped.
  (the run printed no summary line; counts are the progress dots, exit status 0.)
- `.venv/bin/python -c "import strata.api.app"`: ok. Server :8891 stopped.

Files I changed: strata/plan/{toolkit,library,insight,guide,render,backtest,result}.py, strata/api/plan_api.py, strata/data/fill.py,
strata/futures/tools.py, strata/account/tools.py, tests/test_v12_library.py, tests/test_v13_fix8_backend_heads.py (new).

## 5. NOT done
- w7c-futures 6 (after_wiped_out per trade in get_trades): not drafted, not done.
- chart_data `unit` and get_rows column `unit` of a scaled measure are "" (no "%", as patched), not the measure's unit_label
  ("bp", "$ per $10,000"): the chart functions have no plan in scope; threading it through is left.
- Stored `parts` and `reading` of older records keep "2,020" for a year split (ac4a524fab86's parts[6]: "below 2,020, 2,020 up to
  2,023 (2,020 included)"): render.split is fixed for new results, and the headline (said again by read_units) already says "2020";
  stored sentences are not re-rendered.
- A futures note stored earlier reads "$-109,499" (5d035b108081's bootstrap note): stored text, not changed.
- No page or e2e file touched; browser specs not run.
