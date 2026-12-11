# w5-tools13: futures, account and lab tools (fix round 5, second pass, users r1)

Files edited: backend/strata/account/tools.py, backend/strata/futures/tools.py, backend/strata/futures/guide.py, backend/strata/lab/tools.py,
backend/tests/test_v13_futures_plan_tools.py (one pinned wording), new backend/tests/test_v13_fix4_tools13_w5.py (7 tests).
Not edited: lab/guide.py (nothing wrong found). Git untouched. Real data folder untouched. No server started, no build.
Sandbox: <scratch>/sandbox/tools13-w5 (mk_sandbox --with-library). I loaded the CNBC sample with
`strata futures import-scout scratchpad/futures_raw`. I copied the prop-trader's stored result e4f697257a4f (two files) from the r1
sandbox `sandbox/users/plan_results` into mine. I only read that sandbox. Replays: scratchpad/w5t13/ (pr2.out, sim.out, bt.out, gr.out).
The tools were driven with scratchpad/w4asst/st.py, the copy with a main guard. The unguarded scratchpad/st.py fails on run_backtest:
a spawned worker reruns its top level. That is the harness, not the product.

## Patches from the first pass applied (old text checked against the file first)
- w4-futures #2, futures/guide.py line 9: the line said micros are priced from the minis' bars. It now says MNQ, MES and M2K are, and
  MYM has its own bars. Checked: the sandbox store holds cnbc/MYMZ2026 1m/5m/60m.
- w4-lab (optional), lab/tools.py findings_list: the title was cut at 160 characters, mid-word. Now `short_title()` in lab/tools.py
  cuts at a word and adds an ellipsis. It is a copy of lab_api.short_title; on the same input both give the same result (checked).
- The w4-assistant patches addressed "tools13" are for providers.py, run.py and plan.py, which are not my files. run.py's text is
  already changed (the replay notes say "imported with the import form on the Futures page").

## Items

### SPECIFIC (1): account_simulate and account_pass_rate return `page`
- Wrong: the tools gave no address, so the assistant could not send the user to the Account page for the answer it gave
  (#3, #225, #239 tool side).
- Change: `account_page(result_id, rules, size)` returns `/account?backtest=<id>&rules=<compact JSON, URL-encoded>&size=<k:g>`. Both tools
  return it as `page` when a stored backtest is named. A trade path given inline gets no page.
  Checked against frontend/src/pages/v13/Account.tsx: it reads `backtest`, `rules` (JSON.parse) and `size`, under those names.
- Seen: the account_simulate and account_pass_rate replays on e4f697257a4f return
  `/account?backtest=e4f697257a4f&rules=%7B%22starting_balance%22%3A50000...&size=1`.
- Test: test_account_tools_give_the_address_that_reopens_the_account_page_on_the_same_question. It parses the query back to the same
  rules and size.

### SPECIFIC (2), ALL_ISSUES #9 (verifier: 21.62% quoted above its own bounds)
- Wrong: the tool's answer contained `decided` with a `pass_rate_percent`: 144/(144+522) = 21.62%. That subset drops the 49 starts the
  two readings end differently (nearly all failures), so the rate lay above the bounds (20.28% to 20.42%).
- Root cause: the calculation belongs to passrate.py. Its owner has now changed it: a headline (published as `headline`, renamed to
  `pass_rate` while I worked), and `decided` with counts only. My part is what the tool hands the model.
- Change (account/tools.py):
  - `headline` comes first after `input`. It is pass_rate's own headline, taken under either name, and it starts with `say_first`
    (pass_rate's `answer` sentence).
  - The headline gives: denominator = every start less the still-running starts, which are named; bounds = the stricter and the
    kinder rate; the range if every running start had failed or passed.
  - `rule`: lead with say_first. Never quote a rate computed on part of the starts as the pass rate; if one is mentioned, say which
    starts it leaves out.
  - `decided` is renamed `decided_subset`, with what_this_is: "NOT the pass rate ... it leaves out N starts ... Use `headline`". Any
    subset rate is renamed `subset_pass_rate_percent`. The answer's references to key names are rewritten to the tool's names.
  - A fallback `_headline()` builds the same headline if pass_rate gives none.
- Seen fixed, replay on e4f697257a4f with the prop-trader's rules ($50k, $3k target, $2k EOD trailing locked at start, $1k daily
  stop-for-day, 5 days): say_first "... passed 145 times, failed 570 times and was still running ... 2 times (started 2026-12-09,
  2026-12-10): 145 of the 715 starts that ended within the data passed, 20.28%; the two readings put the rate between 20.28% and
  20.42% ...". This equals the verifier's replay (145/570/2 = 20.28%). The tool output no longer has a top-level `decided`, and no
  21.62 anywhere.
  (That stored result was made by engine 7.2.0. The verifier's tonight's-code figures, 20.45/20.73, come from a re-run I did not repeat.)
- Tests:
  - test_the_pass_rate_answer_leads_with_the_rate_over_every_start_and_never_offers_the_decided_subset_as_the_rate: on a SYNTHETIC
    trailing-intraday path, 17 of 60 starts decided, stricter 24.56% and kinder 100%. Headline counts = stricter counts; headline rate
    inside the bounds; no `decided` or `pass_rate` key.
  - test_the_tools_own_headline_divides_by_every_start_less_the_named_open_ones_when_pass_rate_gives_none: the fallback, on the
    145/570/2 shape.

### SPECIFIC (3): the futures backtest's last trade labelled `flat_at` when the data ended
- Found: the label is made in futures/engine.py and engine_ref.py (design rule 9), not in my files, and it is correct on tonight's
  code. I re-ran the adversary's plan (guide example 2, 40-point target, seed 1) on the sandbox: result 15ad69d6f4b5, 315 trades. The
  last one (2026-12-11 12:00Z to 12:05Z) is `exit_reason: end_of_data`. The r1 stored result 66d3ee1795c0 (engine 7.2.0) has the
  same trade as `flat_at` at 07:05 New York, against a 09:30 flat. So the engine fix is in place, but old stored results keep the old
  label (NOT done, below).
- The tool side, ALL_ISSUES #68 (the answer left out the trade the end of the data closed):
  - Change: the futures backtest brief now has `exits` {reason: {trades, closed_by in words}}, counted from the trades.
  - When any trade ended at end_of_data it also has `closed_by_end_of_data` {trades: id/date/times/pnl, say: "... closed there
    because the data ends, not by the plan's exits: say so, and do not describe it as closed at the planned time."}. A withheld
    brief has neither. futures/guide.py "READING THE RESULT" names both fields.
  - Seen: get_result and run_backtest on 15ad69d6f4b5 give exits stop 201, target 113, end_of_data 1, and name trade 315.
  - Test: test_a_futures_backtest_brief_counts_its_exits_and_names_the_trade_the_end_of_the_data_closed.

### ALL_ISSUES #4 (tool side): the pass rate on three months of ES gave no warning next to the figure
- Change: when the input carries `sample`, the tool appends it to `say_first`. `_path_of` sets that for a futures backtest on fewer
  than 250 trade dates.
- Test: test_a_short_history_is_said_in_the_same_sentence_as_the_pass_rate (the futures input is monkeypatched).

### ALL_ISSUES #70 (tool side): no Pacific times; the assistant converted by hand
- Change: futures get_trades and get_trade items carry entry_ny, exit_ny, entry_pacific and exit_pacific beside the UTC times, as the
  result page shows (web.py _trade_row).
- Seen: trade 315 of 15ad69d6f4b5: entry_ny 2026-12-11 07:00, entry_pacific 04:00.
- Test: test_futures_trades_carry_new_york_and_pacific_clock_times_beside_utc.
- Session-window hours in Pacific are not done: the study reading's windows are in Tokyo, London and New York time.

### ALL_ISSUES #187 (guidance): the backtest ran on 5-minute bars though 1-minute bars are stored
- Change: futures/guide.py says the examples use 5 for brevity. When the user names no size and the stops or targets are a few
  points, the model should use the finest stored size and say so in "assumptions". This is guidance only; nothing forces it.
  The guide is now 917 words (the limit is 1,500).

### Lab finding titles (w4-lab patch): see "Patches applied". Test: test_lab_finding_titles_in_the_assistants_list_are_cut_at_a_word_not_mid_word.

## Rejected / not in a tool (one line each)
- #39, #51, #69 ("traceback"): the harness's unguarded st.py, as w4 said.
- #42 (first-candle direction on ES), #58 (trial count across backtests): missing capabilities, not wrong tools.
- #85 (lab fill price): finding_brief already carries `execution_assumptions` ("fill at the next bar's open"). The page is Discover's.
- #192, #62, #204, #205: the futures study engine and the result page.
- #240: the seed is already in the backtest's `reading` ("seed 1"), which the account tools pass as `backtest_reading`. The labels
  on the page and picker are not mine.

## NOT done
- Stored futures results made before the engine's design-rule-9 fix (e.g. 66d3ee1795c0, engine 7.2.0) still label an end-of-data
  close as `flat_at`. My brief counts what the record says, so for those records it repeats `flat_at`. A marker of affected futures
  results belongs to the futures engineer (futures/run.py or store). I did not detect it heuristically.
- Pacific hours for session windows in study readings.
- I did not re-run e4f697257a4f on tonight's engine, because another engineer is changing the options engine now.

## Tests run
- tests/test_v13_fix4_tools13_w5.py: 7 passed.
- Against a scratch copy of strata/ with my changes reverted (scratchpad/w5t13/old, run from there): 6 failed, 1 passed. The one
  that passes is the unit test of the new fallback helper, which the reverted copy keeps.
- Together: w5 + fix4_tools13_users + account_tools + int_tools + futures_plan_tools + account_api + fix4_account_denominator +
  lab_app_api + fix3_lab_merge + account_passrate: 87 passed, after the last edit.
- test_v13_futures_plan_tools::test_study_brief_carries_counts_baseline_and_interval failed on "Target first on". The futures engineer's
  studies.py headline is now per side ("Long: target first on ..."). The assertion is now case-insensitive. The headline is not mine.
- `python -c "import strata.api.app"`: ok.

## PATCHES FOR OTHERS
1. backend/strata/plan/guide.py, account topic (assistant engineer). Reason: tell the model to use the new fields.
   old: `forecast; iid_trades is refused when the trades are measurably dependent. On a short history (the futures sample) say how few
days the figures rest on.`
   new: `forecast; iid_trades is refused when the trades are measurably dependent. On a short history (the futures sample) say how few
days the figures rest on. Lead with account_pass_rate's headline.say_first (every start less the named still-running ones); never
quote decided_subset as the pass rate. Give the tool's `page` as the link to the Account rules page for the same question.`
2. backend/strata/api/lab_api.py (lab engineer, optional): `short_title` now exists in strata.lab.tools as well. lab_api could import
   it (`from strata.lab.tools import short_title`) instead of keeping its own copy. The two give the same result today.
3. Futures engineer (futures/run.py or a futures affected list): stored futures results made before design rule 9 (engine 7.2.0, e.g.
   66d3ee1795c0) carry `flat_at` on a trade the end of the data closed. Mark them, or say so on the page, as plan/affected.py does
   for options results.

## Browser tests affected
None. My changes are in tool outputs and the guide text the model reads. No page reads them. frontend/e2e has no reference to
account_pass_rate, decided, closed_by_end_of_data or the futures tool fields.
