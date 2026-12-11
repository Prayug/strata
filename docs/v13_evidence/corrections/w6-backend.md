# w6-backend: last integration pass, backend outside the engine (07:06-07:24 PST by `date`)

Git read-only; real data folder and :8765 untouched; no server started. Sandbox (mine, for the MCP size measure only):
<scratch>/sandbox/w6backend. Real records read READ-ONLY, in memory (never written):
sandbox/users/plan_results/{66d3ee1795c0,832c03aa5ba2,2a5e419bd784}.json and the engine engineer's 7.2.3 run
exits/out/case_after_3b9f44c8130f.json. Field names for the pages: fixes/w6-FIELDS.md (written 07:15, final 07:22).

Files changed: backend/strata/plan/{insight,library,toolkit,compare,guide}.py, backend/strata/futures/{tools,web,guide}.py,
backend/strata/lab/tools.py, backend/strata/api/lab_api.py, backend/strata/ai/claude_code.py, docs/FUTURES.md, docs/LAB.md;
tests/test_v13_fix6_reporting.py (new, 12 tests), tests/test_v12_library.py (1 assertion: cards carry `subtitle`),
tests/test_v13_r2_break_even.py (1 assertion + 1 new test).

## Patches (PATCHES FOR OTHERS of every w5-*.md, and of w4-*.md where still open), checked against the files as they are now
Applied:
- w5-ENG-exits 1 (plan/compare.py `recostable`): applied with one change: the success sentence keeps "closed by time or at expiration"
  for plans without a target/stop (the patch's text would have turned it into "closed by time, at expiration,"). A 7.2.3 record whose
  every trade has trigger_basis "recorded" is recostable. test_v13_r2_break_even pinned "profit target or a stop", wording that the
  A18 change had already replaced before my edit (the reason said "at a stop": the test failed on the tree as it was, read from the
  code); updated to the current reason, and a test of the 7.2.3 case added.
- w5-ENG-exits 2, 3, 4 (insight.py): done with the exact field names (late_price_exits.*, fill_slippage_per_share, price_exit.*),
  written as functions `late_exits_finding`, `slippage_charged`/`sub_tick_slippage(trades, record, break_even_percent)`, `late_exit`,
  and the "delayed" branch of `exit_detail`. Differences from the patch text: a late exit that ended in a settlement is said as such
  (see item 1); the exits finding counts late targets/stops apart.
- w5-futures 1 (futures/guide.py line 39, side "both" and the sessions range): applied (old text matched).
- w5-tools13 1 (plan/guide.py account topic): applied in shorter words (the old text had already been changed to "Lead with
  account_pass_rate's `answer`"): now "Lead with account_pass_rate's `headline.say_first` ...; never quote `decided_subset` as the
  pass rate. Give the tool's `page` as the link to the Account rules page." Both keys checked in account/tools.py.
- w5-tools13 2 (lab_api short_title): lab_api.short_title now calls strata.lab.tools.short_title (one copy), keeping the page's 200.
- w5-assistant 2 (an empty futures record shown as withheld): futures/tools.py `empty_lead`; brief gets `empty` + `answer`;
  library_view and web.result_page get `empty` + `empty_lead` (status stays "empty"). The page change is a patch below.
- w5-studypage 2 (histogram with an edge at 0): applied as written (test_v12_insight passes with it).
- w5-studypage 3 (session_rows `groups`): applied, guarded against a measure index past `more`.
- w5-shell PATCH 3 (subtitle on cards and compare items): result_card, group_cards (`cards[id].subtitle`), compare_view items.
- w5-backtestpage R4 (random-direction lead): options plans have no random direction (schema has none); for futures, the library
  view now adds the baseline words to an older record's headline as web.result_page does.
Already done (nothing to apply): w5-backtestpage R3 (`exit_reasons` with label), w5-studypage 1 (groups/difference on MeasureView),
w5-studypage 4 and w4-studypage 3 (result.py footer: written another way, by stats.OVERLAP_SPAN), w4-studypage 2 (bars `day`),
w4-backtestpage C and D, w4-account 3, w4-futures 2 (MYM has its own bars), w4-assistant 1-3, w4-shell 1, w4-tools13 1 and 2,
w4-lab (short_title), w5-account 3 (none needed).
Superseded: w5-lab 2 (lab/tools.py sort key): the assistant's list now IS the page's list (item 2), which is stronger.
Not mine / passed on: w5-account 1-2, w5-assistant 1 and 3, w5-backtestpage R1, R2, R5, w5-lab 1, w5-shell 1 and 4,
w5-futures 3 (frontend or docs/PLAN_BACKTEST.md), w4-assistant 6 (orchestrator's st.py).
Not done: w5-shell PATCH 2 (a public `Toolkit.run_changed` hook, futures reruns linked): optional; plan_api keeps using the private
hook through getattr, futures reruns stay unlinked.

## Items
1. Engine 7.2.3 fields (w5-ENG-exits.md appeared at 07:09; names taken from it):
   - each trade row (library `trade_row`, also the trade view's `row`) carries `exit_words` (rule first, then how: "stop, reached 13:43,
     carried out 11 minutes later: the 575 put had not traded"; "profit target, on time") and `exit_late` (reached_time,
     carried_out_time, minutes_later, waited_for, beyond_level_dollars, settled, words). The trade view's `exit` has `late_price_exit`,
     label "carried out late" and the note "The stop was reached at 13:43 on the legs' last known prices; the 575 put had not traded in
     the five minutes before, so it was carried out 11 minutes later, at 13:54, the first minute every leg had a recent trade. It was
     carried out $96.00 beyond the stop's level (at recorded prices)."
   - "what to be careful about": `late_price_exits` ("10 of the 148 targets and stops were carried out later ... median wait 2.5
     minutes, longest 82 minutes; the longest was the trade entered 1 Aug 2024, waiting for the 565 call. The 10 late stops lost $378.00
     more than their stop levels"), `slippage_under_a_tick` from the engine's figure with cents and the break-even ("$0.005 a share
     ($0.47 a contract of 100 shares) ... (0.47 of a cent a share) ... about 3.5% of each price"), `trigger_basis` ("Targets and stops
     are checked on recorded prices; slippage is charged on the fills. So the same plan at other costs has the same exits").
     The exits finding counts late targets/stops apart; a late stop carried out by a settlement stays with the settled ones and its
     row says "stop, reached 15:59; the 536 put did not trade again, so it was settled at expiration". (Seen on the 7.2.3 record: my
     first version printed "-2 were made later than planned"; corrected and pinned by a test.)
   - view `backtest.trigger_basis`, `trigger_basis_words`, `late_price_exits`, `slippage_per_share` {dollars, cents, dollars_a_contract, basis}.
   - assistant: get_trades rows carry `exit_words` (+ `exit_late` when late) and the column legend says what `exit_late` means and never
     to call it on time; get_trade's `how_it_was_closed` is exit_detail (same note); get_result carries `trigger_basis` (words) and the
     findings above in `analysis`. RESEARCH_PROMPT (ai/claude_code.py): a target or stop carried out after its level was reached is
     never described as made at the planned time; say when it was reached and when it was carried out.
   Seen on the engineer's real 7.2.3 record of 3b9f44c8130f (in memory): every sentence quoted above.
2. Lab list: `lab_findings` (lab/tools.py `assistant_list`) returns lab_api.listing's rows, order and counts (trials = registry's
   distinct configurations, duplicates merged, reversed after every other), each row trimmed to 20 fields, 30 rows. Test: a reversed
   finding with the higher development mean comes after the one that kept its sign, ids and counts equal to the page's.
3. Futures end of data: futures/tools.py `cut_by_data_end` (web.py's rule, one copy) feeds the brief (counts it under end_of_data,
   adds END_OF_DATA_NOTICE to notes, lists it in closed_by_end_of_data), get_trades/get_trade (exit_reason end_of_data,
   exit_reason_stored, `notice`) and the library view (notice in notes). The page already had it (w5-futures). Never written back.
   Seen on 66d3ee1795c0 (users sandbox, in memory): cut {315}; exits stop 201, target 113, end_of_data 1; notice present; trade 315
   end_of_data / stored flat_at. 832c03aa5ba2 (made after the fix): nothing marked, as it should be.
4. Sizes before the first question, measured as perf/measure.py child_mcp does (real MCP client, stdio, sandbox w6backend;
   script w6backend/sizes.py): 19 tools, tool list 21,634 B (budget 24 KB), MCP instructions 4,782 B (budget 5 KB). The in-app
   assistant's RESEARCH_PROMPT: 2,668 B (2,538 B at HEAD; +130 B from item 1). w2 measured 21,434 B / 4,314 B.

## Tests (cwd backend/, `-o addopts=""`)
- tests/test_v13_fix6_reporting.py: 12 passed (synthetic records). Not run against the old code (the assertions read fields and
  functions that did not exist before).
- Required set + touched: test_v11_toolkit, test_v12_tools, test_v12_library, test_v12_insight, test_v12_lib_api, test_v11_mcp,
  test_v11_posteval_withheld, every test_v13_fix4_*, test_v13_int_*, plus test_v11_guide, test_v12_claude_code, test_v13_fix3_futures_review,
  test_v13_fix3_lab_merge, test_v13_fix3_lab_protocol, test_v13_futures_api, test_v13_futures_plan_tools, test_v13_futures_engine_cases,
  test_v13_lab_app_api, test_v13_lab_app_investigation, test_v13_lab_page_routes, test_v13_fix5_engine_exits_audit, test_v12_compare,
  test_v13_r2_break_even, test_v13_fix_b_compare, in one run after the last code edit: 738 passed, 0 failed (105.98 s).
- First run (before the last fixes): 4 failed, 683 passed: two pins of mine corrected (card `subtitle`; slippage wording kept its
  pinned phrase), two test_v11_mcp tests with "Connection closed" while the machine was loaded: test_v11_mcp alone 9 passed.
- `.venv/bin/python -c "import strata.api.app; import strata.mcp_server"`: import-ok after the last edit.

## NOT done
- w5-shell PATCH 2 (public run_changed hook; futures reruns linked).
- A late price exit whose condition was met and never carried out (the engine records nothing new: w5-ENG-exits "NOT done").
- docs/PLAN_BACKTEST.md (not mine): the new view fields are listed for its owner below.
- No browser test run (no frontend edit).

## PATCHES FOR OTHERS
1. frontend (owner of v13 futures pages), so an empty futures result is not called withheld (users r1 #211, #212):
   frontend/src/pages/v13/futures/api.ts, in the FResult type next to `unconfirmed_note?: string;` add `empty?: boolean; empty_lead?: string;`
   frontend/src/pages/v13/FuturesResult.tsx: old `{confirmed ? r.headline : \`This result is withheld: ...\`}` (the whole ternary in
   the h1) new `{confirmed ? r.headline : r.empty ? r.empty_lead : \`This result is withheld: ...\`}` (rest unchanged; the body's
   CalculatedSection still shows what was calculated).
2. frontend (backtestpage): print `row.exit_words` as each trade's exit (the w6 spec already uses it); print `backtest.trigger_basis_words`
   when not null; beside the slippage assumption in percent print `backtest.slippage_per_share` (e.g. "charged $0.47 a contract on
   average"); the drawer's `exit.note` already says the late exit. Findings `late_price_exits` and `trigger_basis` are ordinary
   findings (id, tone, title, text). Types: ResultView.backtest {trigger_basis, trigger_basis_words, late_price_exits,
   slippage_per_share}; TradeRow {exit_words, exit_late}; TradeView.exit.late_price_exit; Card.subtitle; CompareView items' subtitle.
3. docs/PLAN_BACKTEST.md (owner eng): where ResultView / TradeRow are described, add the fields of fixes/w6-FIELDS.md and of
   w5-assistant (subtitle, empty, exit_reasons with label).

## Browser tests affected
- Trade drawer label "carried out late" and row `exit_words` exist only on 7.2.3 records with a late exit; frontend/e2e/zz_w6_frontend.spec.ts
  (the other engineer's) uses exactly these names. No spec pins "later than planned", "Slippage smaller" or card JSON (grep of e2e).
- Library cards, group cards and compare items now carry `subtitle` (shown only where a page reads it).
