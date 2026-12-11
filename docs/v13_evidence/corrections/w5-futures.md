# w5-futures: second pass on the futures pages, results and data (users_r1)

Engineer w5-futures, 2026-12-11 06:43-07:01 PST (the clock by `date`). Rules read and followed. Git untouched; the real data folder
untouched; port 8765 untouched. Sandbox `sandbox/futures-w5` (made with mk_sandbox.sh --with-library; the futures sample copied from
sandbox/users/imports/futures_sample and loaded with `web.load_sample(True)`: 47 datasets; three results copied from sandbox/users for
display: 66d3ee1795c0, 7933cbc7a42e, 70d18cac9ede). Server: port 8871, `STRATA_FRONTEND_DIST=scratchpad/dist/w5-futures` (built with
`vite build --outDir`), started and stopped by me. Engine and options files not touched.

## Patches applied (from the first pass's PATCHES FOR OTHERS, old text checked against the file)
- assistant #1: futures/providers.py CNBC_NOT_FETCHED: "...imported with the import form on the Futures page." (old text matched)
- assistant #2: futures/run.py notes(): "...imported with the import form on the Futures page." (matched)
- assistant #3 / tools13 #2 (same line, two wordings): futures/plan.py line 158: tools13's "or import intraday bars with the import form
  at the bottom of the Futures page" (says intraday, which the refusal is about). No test pinned the old text (grep).
- w4-futures #1 (resultActions.ts withSymbol clears series.id, #206): already in the tree when I looked (not mine; checked only).

## SPECIFIC TO ME
### (1) Cost rows and the trade popup count slippage once (triage A7, items 219, 220)
- Was wrong / root cause: engine `gross` is at the fill prices (slippage inside); the page printed it as "before costs" and subtracted
  slippage again. The first pass added `before_costs` (gross + slippage) in web.py and used it on the page, with a test on a hand-made
  record.
- Added now: a test on a trade the REAL engine makes (`test_a_real_engine_trade_before_costs_is_at_the_market_and_less_commission_and_
  slippage_is_its_net`): long at the 100 open, stop filled 90.00 with a tick each way; before costs = (90.25 - 100) * 20 = -$195;
  before - commission - slippage = pnl = -$209.50. Pins the engine convention the page relies on.
- Seen: /r/7933cbc7a42e "Before costs -$2,010.00 / Commissions -$936.00 / Slippage -$660.00 / After costs -$3,606.00" (adds up);
  /r/66d3ee1795c0 trade 315 popup "+$475.00 ... before $14.50 of costs, +$460.50 after".
### (2) Both sides: a headline and an interval per side; sessions by range (triage A17, items 192, 62, 204, 205)
- Root cause: studies.HEADLINE_INTERVALS gave first_passage only the pooled `target_first_percent`; run.headline printed the pooled
  figure only; sessions intervals and `ranked_by_mean_up_points` were for the high above the open, never the range.
- Change: studies.py HEADLINE_INTERVALS adds `target_first_percent:long` / `:short` when side is "both" (the `_stat` key already
  existed), and `mean_range_points:<window>` FIRST for sessions (so the page's interval chart, which draws what the server sends in
  order, charts the range first). studies.py and studies_ref.py both add `ranked_by_mean_range_points` (checked by compare()).
  run.headline: side both leads with "Long: target first on X% of N decided (95% interval a to b); short: ...", then "Both sides
  together: ..."; sessions lead with "Largest mean range first: New York morning, Asia, ..." and each window's "mean range R points
  (95% interval a to b) (median m)" before the up/down excursions; window keys in words.
- Tests: `test_a_study_of_both_sides_gives_each_side_its_own_headline_figure_and_interval`, `test_a_study_of_one_side_keeps_one_figure_
  and_one_interval`, `test_a_sessions_study_ranks_by_the_range_and_gives_the_range_an_interval` (synthetic; fail without: KeyError on
  the new keys / old headline).
- Seen (sandbox, the users' plans re-run with st.py): c58eacc0f0c5 "Long: target first on 27.4% of 62 decided (95% interval 14.5 to
  40.3); short: target first on 42.4% of 59 decided (95% interval 31.7 to 55.7). Both sides together: ..."; ff8e1659e8c5 "Largest mean
  range first: ny_morning, asia, ny_afternoon, london. asia: mean range 277.0 points (95% interval 218.6 to 332.5) ..." (words added
  after this run). The page's "How sure is it" lists the per-side and per-range intervals.
- Popup follows the clicked row's side and levels: done by the first pass (StudyPage), seen again. Symbol change clears series.id:
  resultActions.ts withSymbol already carries it (not my file).
### (3) The last trade cut by the end of the data
- Where: engine.py time_exit rule 9 already names it `end_of_data` since fix 3 (test_v13_fix3_futures_review::test_a_flat_time_after_
  the_last_stored_bar_is_named_end_of_data). The users' 66d3ee1795c0 (13:08Z, before that fix) still says `flat_at` for trade 315
  (exit 07:05 New York, flat time 09:30); 832c03aa5ba2 (13:55Z, same plan) says end_of_data.
- Change (view, web.py): `_cut_by_data_end(raw, plan)`: the run's last exit, named flat_at or max_minutes, more than one bar before the
  planned moment, is shown as `end_of_data` with `exit_reason_stored` and a note "The last trade was still open when the stored data
  ended ... the figures are unchanged." Read from the record's own times and plan; nothing recalculated.
- Tests: `test_an_older_record_naming_the_last_exit_flat_at_after_the_bars_stopped_is_shown_as_end_of_the_data`, `test_a_last_exit_
  at_its_planned_time_is_not_renamed`. Seen: /r/66d3ee1795c0 row 315 "end of the data", popup "by end of the data", the note shown.
### (4) Times and a display-zone setting (items 70, 156)
- Change: one setting "Your clock" (common.tsx: MY_ZONES, useMyZone via useSyncExternalStore, localStorage key strata.futures.myZone,
  default the browser's zone), shown on /futures (sessions section) and at the top of every confirmed futures result. Applied in the
  view only (Intl formatting of the record's ISO instants): trade table columns "Entry (Chicago · New York · Pacific)", the trade
  popup, the study rows table (a column in your zone), each session lane of the clock strip ("09:30-12:00 New York · 06:30-09:00
  Pacific"), the day chart note ("times in New York (Pacific is 3 hours behind New York on this date)"). The conversion is given once
  in the picker's sentence. Row columns ending in `_time` now say "(New York)". No calculation reads it.
- Seen: /futures lanes in Pacific; /r/66d3ee1795c0 table and popup; selecting Mountain re-labels (drive.mjs step, no errors).
- No backend test (display only); `pnpm typecheck` clean.

## Other ALL_ISSUES items fixed
- 201/240 (futures part of triage A13): run.random_prefix: a run with direction (or side) "random" starts its headline "Random
  direction (seed N), a baseline, not a rule: ..."; web.result_page adds it to older records' headlines. Tests: `test_a_random_
  direction_backtest_headline_starts_by_saying_it_is_a_baseline_with_its_seed`, `test_an_older_random_direction_record_gets_the_
  baseline_words_on_its_page`. Seen on /r/66d3ee1795c0.
- 330: backtest headline writes "-$3,606" (was "$-3,606") and "with the one ambiguous bar taken the other way" (was "the 1 ambiguous
  bars"); test `test_the_backtest_headline_writes_money_as_the_pages_do_and_counts_one_ambiguous_bar_in_the_singular`.
- 249, 256, 286 (chart too zoomed out): DaySheet opens on the hour before the first marker to the hour after the last ("Drawn: ... 13
  of 157 bars") with "Show the whole trade date"; same stored bars. Seen (shots/w5fut_trade315_zoom.png).
- 331 (one-row session table): replaced by "Every trade was entered in the New York morning session (65 trades)." Seen.
- 164, 165 (47-row stored table): a short list (finest stored bar size of each series, imported series first: 21 rows on the sample)
  with "Show every bar size"; no inner scroll box. Seen on /futures.
- 284 (best while open above a target win): explained, not changed. Worked out on trade 16 of 7933cbc7a42e: mfe 946.80 =
  (30740.25 - 30700.50) * $24 - $7.20 (entry commission only); a target win 945.60 = 960 - 14.40. The trades lede now says best/worst
  are at the best/worst prices reached less the commission paid so far. Changing the mark basis is an engine change (engine and
  engine_ref, account marks): FOR THE OWNER.

## Rejected / not a defect tonight
- 42 (first-candle-direction rule on ES): a new entry type in the plan language (two engines, guide); a feature, not tonight.
- 6 (build your own futures strategy in the app): feature.
- 187: harness/agent's plan choice (TRIAGE H7), as the first pass judged.

## NOT done
271 (thin roll days), 287/B6 (change and run again for futures backtests: toolkit side), 288 (title carried by the assistant), 306
(money written two ways: Money format of shared v12 helpers), 309, 321 and the rest of 331's wording ("What exactly was calculated"
jargon: "prices to 1e-9", "moving-block bootstrap ... seed 0", repeated CNBC notes), 322 (wide figures table), 329 (Candles "$" axis,
shared chart: first pass's patch 3 still open). e2e zz_v13_futures.spec.ts not run (Playwright's headless shell is not installed;
the drive/shot scripts use the system Chrome channel).

## Tests (cwd backend/)
- New tests/test_v13_fix4_futures_sides_and_times.py: 9 passed.
- All futures files plus related: tests/test_v13_futures_*.py, tests/test_v13_fix*futures*.py, test_v13_fix3_account_overnight,
  test_v13_fix4_tools13_users, test_v13_fix4_tools13_w5, test_v13_int_b, test_v13_int_tools: 217 passed.
- `python -c "import strata.api.app"`: ok. `pnpm typecheck`: clean after the last edit.

## Files changed by me
backend/strata/futures/{studies.py, studies_ref.py, run.py, web.py, providers.py, plan.py}; frontend/src/pages/v13/{Futures.tsx,
FuturesResult.tsx}, frontend/src/pages/v13/futures/{common.tsx, BacktestPage.tsx, StudyPage.tsx, DaySheet.tsx, ClockStrip.tsx};
docs/FUTURES.md, docs/FUTURES_DESIGN.md; backend/tests/test_v13_fix4_futures_sides_and_times.py (new).

## Browser tests affected
frontend/e2e/zz_v13_futures.spec.ts: its assertions (lead, instruments table "NQ bars, scaled", futures-clock "London session",
futures-cannot) are unchanged by these edits; the clock strip gains a "Your clock" line and a third zone per lane (still contains
"London session"). No spec reads futures-series-table, futures-by-session or the trade table headers (grep).

## PATCHES FOR OTHERS
1. backend/strata/futures/guide.py line 39 (tools13 / assistant owner), so the assistant reports the new figures. Old:
   `{"until":M}; neither: the trade date's last bar. Studies include no costs.`
   New:
   `{"until":M}; neither: the trade date's last bar. Studies include no costs. side "both" gives each side its own figure and interval`
   `(intervals "target_first_percent:long" and ":short"): report each side first. sessions ranks windows by their range`
   `("ranked_by_mean_range_points", intervals "mean_range_points:<window>"): a question about which session moves most is the range.`
   (three physical lines of the GUIDE string, ~140 columns each, in place of the one old line.)
2. FOR THE OWNER (no patch): `mfe`/`mae` and the marks are valued less the commission paid so far (entry only), so a best a tick short
   of the target reads above a target win. Valuing marks less both commissions would change every stored futures result's mfe/mae
   and the marks the account rules read (strata.account); it needs a plan/affected.py entry. Left as is, explained on the page.
3. Still open from the first pass: frontend/src/pages/v12/charts/Candles.tsx `priceFormat` prop for points (items 307, 329).
