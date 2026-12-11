# w4-assistant: fix round 4, the assistant's instructions, guide and tool answers (users round r1)

Engineer w4-assistant, 2026-12-11 06:22-06:45 PST. Git read-only. Real data folder and port 8765 untouched; no server started,
nothing built. Sandbox: scratchpad/sandbox/assistant-w4 (mk_sandbox.sh assistant-w4 --with-library). Tool replays went through
scratchpad/w4asst/st.py, a copy of st.py with an `if __name__ == "__main__"` guard (see H1 below). Scripts and outputs: scratchpad/w4asst/.

Files changed: backend/strata/plan/{toolkit,guide,library,insight,result,stats,compare}.py; tests/test_v12_library.py (one card
assert), tests/test_v12_compare.py (one wording row); new tests/test_v13_fix4_assistant_r1.py (17 tests, SYNTHETIC data).

## Bytes before the first question (real MCP client, same method as perf/measure.py; scratchpad/w4asst/measure_bytes.py)

| | tools | tool list | instructions |
|---|---|---|---|
| before (06:24) | 19 | 21,634 B | 4,314 B |
| after (06:38) | 19 | 21,634 B | 4,716 B |

Tool list untouched: 2,366 B left under 24 KB (tools13's 600 B fit). Instructions under 5 KB; no honesty rule dropped (a test pins
six of them by their words). The guide's own small-model budget (2,780 words / 19,600 chars per guide) is kept: study 2,737 / 19,304,
backtest 2,749 / 19,580. The words came from cutting repetition: "Costs: the defaults unless the user gives others" (said on the costs
line) and "If a leg cannot be written, decline: a butterfly is never run as a single call" (instructions point 2 and the guide's
RULES both say it).

## Items fixed (TRIAGE rank / ALL_ISSUES number)

1. **A4, ALL 196/216/223/230/235: "Price in/out" summed a spread's legs.** Root cause: plan/library.py `_unit_price` multiplied the side
   sign by the stored `ratio`, which the engine stores already signed (engine.py: `"side": "buy" if l.ratio > 0 else "sell"`), so a sold
   leg counted as bought. Change: `abs(ratio)`. Tests: credit spread 0.08/0.02 -> -0.06 (was 0.10), 4-leg condor, ratio size kept.
   The page's column name and "credit/debit" wording are frontend (patch below).
2. **A3, ALL 197/226/229/238: a stopped trade read "Closed at the planned time".** Root cause: insight.exit_detail wrote the timing
   sentence for every on-time exit whatever closed it. Change: when `exit_reason` is a price rule (target, stop, underlying move, daily
   limit) the note reads "Closed when the plan's stop fired, 10:04, at a trade recorded in that minute"; a clock exit keeps "at the planned
   time". trade_row gains `exit_reason` and `exit_rule`, so the table can show the reason (frontend patch below). Test pins both.
3. **A16 / ALL 40,46,49,50,55,59,63,66,72,73,77,79,82,84: internal words, pages it cannot see, the terminal.** Instructions point 5 now:
   plain market words, never plans/tools/checkers/field names/error text; "You cannot see Strata's pages: describe one only as a tool or
   the guide describes it"; point 10: a file import is "the Import form on the Futures page". The in-app assistant keeps them (test on
   toolagent._tools_of). The CLI wording inside futures/*.py is tools13's (patch below; their NOT_STORED_NEEDS already points to the form).
4. **A10 / ALL 53, 80: figures with no page.** Point 5: "name the result_id each figure comes from". (Saving compare/account answers as
   pages is not done: see NOT done.)
5. **A16 "at most ~12 lines" / ALL 64, 71, 75: long answers.** Point 5: "Asked for just the number, give it, its main limit and the
   result_id, in three lines."
6. **B5 counts / ALL 45, 48, 63: a share without its count.** Point 5: "a count beside each share ("29 of 64 days")". Plan studies already
   return k and n (replay: "On 657 of 8,274 sessions (7.9%)"). Whether the futures study output carries k is tools13's to check.
7. **B5 / ALL 35, 37, 47, 60 (brief item c): worst peak-to-trough fall and recovery time.** Decision: REFUSE PLAINLY AND NAME THE NEAREST,
   not a new measure. Why: an all-time running maximum plus a recovery date is a new value and a new episode measure in schema, study.py,
   recheck.py (written independently), validate, render and the guide, plus its tests; not safe in 45 minutes beside eight other engineers
   in the same files. The guide's CANNOT BE DONE now says: the record high and the time to regain it cannot be followed (`rolling` reaches
   400 sessions); say so plainly and offer the nearest, named as not the same: the change from the 252-session high to the close and its
   worst value, and the page Market behaviour, "Historical drawdown recovery"; "down 10% from its high" with no window: use the one-year
   high and say so (ALL 47: run it, do not ask). Replay (investor question through plan_guide + run_study, 415cc8535636, confirmed):
   worst fall from the one-year high -52.39% over 8,274 sessions; 657 of 8,274 sessions (7.9%) closed 20% or more below it; get_rows
   "hits" lists the days (2001-03-12 ...). The answer can now say: Strata cannot follow the record high, so not the peak-to-trough drop or
   the recovery time; nearest, not the same: -52.39% from the one-year high (result 415cc8535636).
8. **A14 / ALL 41: 3% slippage under a tick; the unit of slippage_dollars.** Guide costs line: "slippage_dollars is per share (0.01 = $1 a
   contract); 3% of an option under $0.34 is under a cent: say so". The default max(3%, $0.01) is engine/backtest (locked, not mine).
9. **ALL 38 / A9 (method named): the interval method was never named.** result.py adds `interval_basis` to a study measure's figures:
   "Wilson score interval, sessions taken as independent; p-values here are two-sided" (share) and "Student t interval of the mean, ..."
   (mean). stats.allow_for_overlap removes it where the block method (`interval_method`) applies. A separate key because insight.py and
   StudyView.tsx read `interval_method` as "block method". All three tests verified two-sided in stats.py. Test pins both and the overlap case.
10. **ALL 57: "The tools don't state this rule anywhere".** get_result now carries the record's `conventions` (the same list the page shows);
    replay on 055ff3d704f6 returns "An exit at a moment when a leg has had no trade in the last five minutes waits for ...". Test.
11. **A18 / ALL 200: one huge winner never pointed out; "worst 5% (35 trades)" with 32 losers.** insight.backtest: on a losing result with
    more than three trades: "Its single best trade made $X; without it the result would be $Y." insight.top_share: no share for a fraction
    of the whole test larger than every trade of that sign (it named more losers than exist); one winner that made it all is still said.
12. **A18: boilerplate that does not fit the plan.** compare.recostable names what the plan has ("at a stop", "at a profit target and a stop")
    instead of "a profit target or a stop" on a plan with no target (test_v12_compare row updated to the truthful words, plus a both-rules row).
    The drift note no longer asks an every-session plan to be "compared with the same trade made on every session": it says the plan is
    itself that baseline. Tests.
13. **ALL 184 / D "min/max across one-session years".** Year range sentences (study analysis and answer points) use only years with at least 5
    sessions and name the others. Replay on 09541381a8ba: was "0.0% in 1998 to 100.0% in 1997"; now "from 0.0% in 2020 (0 of 5) to 50.0% in
    2008 (5 of 10), over the years with at least 5 sessions (1997, 1998, 2000, 2001, 2009, 2011, 2025 had fewer)".
14. **B2 / ALL 74: "could be chance (p 0.57)" beside "the sign test rules out chance (p 0.0)".** Two causes, both fixed: toolkit._round turned
    any figure under 0.00005 into 0.0 (now two significant figures, never 0.0 and never -0.0, which is also ALL 81's "-0.00%" at its server
    end); and compare._pair_verdict now says what each test answers when they disagree. Replay 573f04b44c79 vs 8a011e379612: "... includes
    zero). Strategy B was ahead on 387 sessions and Strategy C on 322: that count is unlikely to be chance, but it says how often one was
    ahead, not by how much; the difference in money is what could be chance."
15. **Brief (d), w4-INT-B NOT done.** compare_results' note now says what is true of the p-values given: "Its p-value treats the two results
    as independent samples: they share no session" / "No p-value is given for the difference: `p_value_withheld` says why" / for backtests
    "The tests in `comparison` pair the results session by session". Replayed on b41edf7b53f9 vs 415cc8535636 and three backtest pairs.
    Cards: /api/lib/results/{id}/card now carries `stale` (worked out per request, never cached with the card); group cards carry the entry's
    own `stale`. test_v12_library's cache assert updated (the kept card has no `stale`; the answer has it).

## Judged not a defect (one line each)
- H1 / ALL 39, 51, 69 "process failed and printed a traceback": a harness fault. scratchpad/st.py has no `__main__` guard, so a spawned
  worker re-runs it (reproduced: RuntimeError "bootstrapping phase"); strata.mcp_server has an entry point. Fix st.py, not the product.
- ALL 43 (coin-flip interval unmentioned), 68 (end_of_data trade left out of the answer): the tools returned both; the answer's choice.
  Instructions point 9 already asks for chance and the analysis; no new rule added (bytes).
- ALL 44, 76, 83 (speed, "? seconds"): not in my files (triage H9: mostly the operator's thinking time).
- ALL 70 (Pacific times): the guide already says results are in New York time and must be said so; a display zone is a feature (B5 later).
- ALL 42, 54, 56, 58, 61, 62: features the plan language lacks (candle-direction futures entry, credit filter, stale-leg setting, trial count,
  lab benchmark, per-side futures interval); the refusals were honest. Left as features.

## NOT done
- Saving compare_results / account answers as pages with a URL (A10 second half): a store and a page are needed (lib_api, frontend).
- A per-group interval table and "pooled" labels on study pages (A9): result view and StudyView.tsx (frontend). The server now names methods.
- A13 sibling subtitles and the random-direction headline: headline is plan/backtest.py (locked).
- ALL 65 (delta "not stored" vs the page's delta at entry): get_trade already returns per-leg entry_delta; I did not check the wording the
  assistant read. ALL 36 provider fallback, 62, futures counts: tools13.
- An expanding record-high value and a drawdown/recovery measure (item c): decided against tonight, see item 7.
- ALL 81 "Band" vs "Group" label: the page's.
- Remaining result-page items 181-240 not listed above: frontend or locked files.

## Tests (cwd backend/, -o addopts="", POLARS_MAX_THREADS=2)
- tests/test_v13_fix4_assistant_r1.py: 17 passed. Each fails without its fix (old text/old formula pinned by the assert).
- Related: test_v11_guide, v11_toolkit, v12_tools, v12_library, v12_insight, v13_int_b, v13_int_tools, v11_posteval_withheld, v11_mcp,
  v11_toolagent, v12_compare, v13_fix3_stats_{any,overlap,pairs}, v13_fix_e_{figures,library,toolkit}, v13_rs_results, v12_plan_execution,
  v12_lib_api, v12_ask_api: 590 passed (06:37, before items 13-14); after them: fix4 + v12_insight + rs_results + fix_e_figures 92 passed,
  fix4 + v11_toolkit + v12_tools + v12_compare + fix_e_toolkit + fix3_stats_pairs 129 passed, fix4 + v12_compare 48 passed;
  v11_heldout_tool + v11_plan_cli + v13_account_tools 50 passed. FINAL (06:42, after every change): all 25 files above in one run,
  643 passed. `python -c "import strata.api.app"`: OK.

## PATCHES FOR OTHERS
1. tools13, backend/strata/futures/providers.py line 27 (CNBC_NOT_FETCHED):
   OLD `"2026-12-11. More futures history comes in as a file: `strata futures import <file> <ROOT>`.")`
   NEW `"2026-12-11. More futures history comes in as a file of intraday bars, imported with the import form on the Futures page.")`
2. tools13, backend/strata/futures/run.py line 256:
   OLD `"longer intraday history needs the user's own files (strata futures import).")`
   NEW `"longer intraday history needs the user's own files, imported with the import form on the Futures page.")`
3. tools13, backend/strata/futures/plan.py line 158:
   OLD `"or import bars with `strata futures import`")]`
   NEW `"or import bars with the import form on the Futures page")]`
   Reason (all three): users_r1 A16, a desktop user was sent to a terminal four times; my instructions now name the form.
4. frontend (result pages), frontend/src/pages/v12/BacktestView.tsx / TradeSheet.tsx: trade rows now carry `exit_reason` and `exit_rule`
   (e.g. "the plan's stop"); show the rule in "How it was closed" when `exit_rule` is set, keep `exit_label` as the timing note. Rename
   "Price in/out" to "Net price in/out" and show a negative value as "credit $0.06", a positive one as "debit $x" (values are now net).
5. frontend, StudyView.tsx: a measure without `interval_method` now has `interval_basis` (Wilson / Student t, two-sided); the footer
   "Intervals and p-values treat sessions as independent" can print `interval_basis` instead.
6. orchestrator: scratchpad/st.py needs `if __name__ == "__main__":` around its body (H1); scratchpad/w4asst/st.py is a guarded copy.
