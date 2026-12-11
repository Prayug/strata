# w2 R2-studies-insight: data holes in studies, break-even costs, one chance figure for 3+ groups

Engineer key R2-studies-insight. Wave 2, 2026-12-11 (started 05:00 by `date`). Git untouched (read-only).

## Files changed (all owned)
- backend/strata/plan/study.py: holes (HOLE_MINUTES = 3, DENSE_SHARE = 0.75, `Tables._holes`, `Evaluator.hole_from`, `Evaluator.unsure`); price_at, `_first_time`, `_touches`, `_before` and race use them. Imports MARKET_WIDE_HALTS from strata.audit.bars (a list of facts, not engine code).
- backend/strata/plan/recheck.py: the same rule written again one session at a time (`_holes_of`, `Session.holes`, `Interpreter.hole_start`, `hidden_by_hole`); price_at, `_first_time`, `_touches`, `_before`, `_race`.
- backend/strata/plan/breakeven.py (new): `break_even(record)`.
- backend/strata/plan/insight.py: `break_even_finding(record)` and one call in `backtest()`; in `study()`, only the groups finding: `_spread_test` for 3+ frequency groups, words "weekdays/months/quarters/years" for calendar splits, month and quarter labels named in that sentence.
- backend/strata/plan/stats.py: additive `k_proportions(ks, ns)` (scipy chi2_contingency, correction=False).
- New tests: backend/tests/test_v13_r2_study_holes.py (9), test_v13_r2_break_even.py (8), test_v13_r2_groups_test.py (12).
  (The proposals named tests/test_v13_break_even.py and tests/test_v13_groups_test.py; my brief owns test_v13_r2_*.py, so they carry that prefix.)

## 1. recompute-studies-1: a hole in a whole session counted as "did not happen"
Rule (both engines, written separately): a HOLE is a run of 3 or more consecutive minutes with no bar, between a session's first and last bar,
on a whole minute session that has a bar in at least 75% of its minutes (QQQ 2016-02-22, with its hole, still has 340 of 390), not counting
the minutes of a market-wide halt (2020-03-09/12/16/18, from strata.audit.bars). Then:
- touches: seen anywhere in the window -> true; not seen and the window overlaps a hole -> unknown (was false).
- before / race / first_time: unknown (race: not evaluable; first_time: no value) when a hole in the window starts before the earliest event found, or no event was found and the window has a hole.
- price at T (not the open, not the close): no value when minute T-1 lies in a hole (was the last bar before the hole, silently stale).
Why the two limits: sparse sessions (hand-made fixtures, a thin tape) have missing minutes that are minutes without a trade; the first version without the 75% gate failed 60 existing tests in test_v11_study.py that pin that meaning. The gaps before the first bar / after the last are what the whole-session rule allows (up to 15 min) and test_v11_recheck pins "15:50 on a session that stops at 15:44 = the last bar", so they are not holes.

Ran:
- Census on sandbox r2 (`work/r2_holes.py`), study engine vs recheck: identical lists. SPY 3 holes (2016-02-02 11:19-11:28, 2021-05-05 11:27-11:32, 2023-06-05 09:52-09:56), QQQ 3 (2016-02-02 11:18-11:27, 2016-02-22 10:26-11:12, 11:14-11:18), IWM 3 (same as SPY). Halt sessions: none (correct). IWM 2019-08-12 (in the auditor's raw census) is not a hole here; not investigated why (likely not a whole session or merged feed) - both engines agree.
- Repro via st.py (toolkit, exactly as the assistant calls it): QQQ 2016-02-19..23 touches 50% below open 10:30-11:00 -> `confirmed, k 2, n 2, outcome_unknown 1` (was 2 of 3, unknown 0). Price at 11:00 on 2016-02-22 -> no value (was 102.92). first_time 10:30-12:00 that day -> no value.
- Tests: test_v13_r2_study_holes.py 9 passed; with test_v11_agree/edges/fuzz/recheck/study, test_v13_fix_c1_* and test_v11_posteval_capped_study: **536 passed**.

Effect on stored results (sandbox snapshot of the library, `work/r2_effect.py`: HEAD study.py vs new, every stored study plan incl. more_measures): 19 plans, 5 change:
- 3ecdcc276758 and 78b98717c752 (QQQ first-candle groups): only group 4 ("first 60 min", uses price at 10:30): 2016-02-22 becomes not evaluable; 1506/2737 = 55.02% -> 1505/2736 = 55.01%, and 1458/2737 = 53.27% -> 1457/2736 = 53.25%. Headline figures unchanged.
- 741e516aa2d0 (2 of 3 -> 2 of 2, one unknown) and 9fe99b2f27b6 (2 measures: price 102.92 / time 672 -> no value): these are the auditor's repro results of this finding, saved into the library.
Stored files are not rewritten; a result changes only when it is run again. The real library was not scanned (rules).

## 2. Break-even costs on every backtest (proposal rank 1)
`breakeven.break_even(record)`: only when `compare.recostable` is ok; net(c) = sum of `compare.recost_trade` pnl. Bisection to net 0 on two axes, one at a time: commission per contract per side 0-50 (plan slippage held), slippage % 0-100 (plan commission and slippage $ held); the bisection stops at |net| < $0.005 and promises < $1; the point is re-costed through `compare.recost` (which also walks the account; if the account could not afford every trade there, no number and recost's reason). Loses before costs -> "it loses before any cost", no number. Not recostable -> recostable's reason, no number. Net at the guide defaults 0.70 / 3% / 0 (schema.py default commission 0.70) when the plan's commission or slippage is lower. The finding `break_even` ("Costs it could bear") is emitted for every confirmed backtest with trades, zero cost included; `numbers` carry before_costs, commission_break_even, slippage_break_even_percent, net_at_guide_costs, net_at_*_break_even.
backtest.py and toolkit.py untouched; the finding reaches MCP through `analysis` (checked).

Ran: st.py get_result on sandbox r2, real stored result 062080530bb0 (zero-cost, the "$1,964" case): analysis[0] =
"This run assumed no costs at all. Before any cost these trades made $1,964.00. They would still have broken even with a commission of about $1.39 a contract each time one is bought or sold (and no slippage), or with slippage of about 0.8% of every price paid or received (and no commission). At the costs the guide uses when none are given ($0.70 a contract each side and 3% slippage) the same trades would have lost $6,272.16. Worked out by re-pricing the same recorded trades at other costs, one cost at a time; it assumes the same trades would have been taken at the same recorded prices."
All 28 stored backtests in the snapshot get the finding (all were recostable; cases seen: loses before costs, > $50, the plan's other cost alone takes the profit, guide net positive/negative). Tests: test_v13_r2_break_even.py 8 passed (synthetic records; recost at the break-even |net| < $1 on both axes; exact hand values $10.00 and 9.09%; stop -> reason; withheld -> none).
Page: without a page change the finding shows under "What to be careful about" on the result page (checked with playwright text on the sandbox server, port 8857). Under "Where did the money go?" needs the BacktestView patch below (applied to a scratch copy: tsc 0 errors, built to scratchpad/dist/r2, served, text and screenshot checked: work/r2_costs.png).

## 3. One chance figure for 3+ groups (proposal rank 3)
`stats.k_proportions(ks, ns)`: Pearson chi-square of homogeneity on groups x (happened, not), None if any expected count < 5, < 2 groups, or all/none happened. In insight.study's groups finding, for 3+ frequency groups with n > 0: withheld (sentence says why) when the outcome spans several sessions (_overlap_why / a group's interval withheld for overlap), any group n < OTHER_ENOUGH (100), groups written as conditions share sessions (checked on `_raw.first.groups[i].selected`; if those lists are not stored -> withheld), or k_proportions is None. Never a figure for the extreme pair. Year split: "If every year had one underlying rate, differences between the years this large would come up about N times in 100 by chance, so the years differed more than chance would explain (at the usual 5% level)." / "so chance alone could explain how much the years differed." Others: "If all N <groups> had one underlying rate, a spread this wide would come up about N times in 100 by chance. That one figure is for the whole table: the gap between the highest and the lowest alone, picked after seeing them, would look rarer than it is. The test is Pearson's chi-square test that all N <groups> share one rate (chi-square X, df degrees of freedom); it takes each session as an independent draw."
Read time only: result.py and agree.py untouched.

Ran (sandbox r2, st.py): stored group studies: none gets a figure (8 groups-studies share sessions; 10-band studies have bands < 100) - each says why. New studies run tonight on the sandbox: SPY close>open by weekday, last 2 years (191d76a280b6): withheld, "a weekday has fewer than 100 sessions" (96-99 each); SPY by year, whole history (75e8355b298c): chi-square 51.44, 33 df, "about 2 times in 100", years differed; QQQ by month (aef2686f5a12): chi-square 20.66, 11 df, "about 4 times in 100". The 20.66 was recomputed by hand from the stored counts (20.6582). Tests: test_v13_r2_groups_test.py 12 passed (scipy and hand formula agree on QQQ_MONTHS (real counts, labelled) and a synthetic 5-group table; 2000 synthetic null 5-group tables: share below 0.05 within 0.04-0.06; expected < 5 -> None; gates).
StudyView: the gate is not duplicated there (its chance sentence is for against_other_sessions). The sentence does NOT show on the result page without a page change (checked); patch below (scratch copy: tsc 0, built, served: shown, work/r2_groups.png).

Related tests after all three: test_v12_compare, test_v12_insight, test_v13_fix_b_compare/contrast/study_significance/trade_significance/research_years, test_v11_toolkit, test_v11_toolkit_backtest, test_v13_fix_e_toolkit, test_v11_audit_answers + mine: 219 passed; test_v12_tools, test_v12_library, test_v4_stats, test_v13_lab_stats: 91 passed; final rerun of mine + insight/compare/library/tools: 217 passed.

Server on 8857 started and stopped by me (killed by its pid). Frontend dist not touched; scratch build at scratchpad/dist/r2.

## NOT done / not verified
- Highest/lowest, time_of, vwap, volume_between, path over a window that partly overlaps a hole still use the bars present (no value only when the window is empty). Not changed: out of the finding's stated scope; the same reasoning would apply.
- No note listing the hole sessions is added to a result (the finding suggested one; notes live in result.py, not mine). The sessions do appear in the `unknown` / not-evaluable lists.
- docs/PLAN_CALCULATION.md not updated (not mine): patch below. Without it the doc and the two engines disagree on holes.
- HOLE_MINUTES = 3 and DENSE_SHARE = 0.75 are judgements, documented in code; on the real store every session with a 3+ minute interior gap is listed above.
- The "beginner's last-2-years table" of the proposal was not found in the scratchpad; that weekday case (96-99 sessions a day) is withheld by the brief's own n < 100 gate.
- Not run: the whole suite (rules), e2e.
- The study page still calls weekday/month/year splits "bands" and labels months "1".."12" (page-owned).

## PATCHES FOR OTHERS
1. frontend/src/pages/v12/StudyView.tsx (show the 3+ group sentence). Full diff: <scratch>/work/r2_fe/r2_StudyView.patch (typechecked and rendered on a scratch copy). In short:
   old `          <GroupsSection groups={groups} bands={bands} />`
   new `          <GroupsSection groups={groups} bands={bands} spread={spreadSentence(s.insight)} />`
   add before `function GroupsSection`:
   ```
   function spreadSentence(ins: { findings?: { id: string; numbers?: Record<string, any> }[] } | null | undefined): string | null {
     const sp = ins?.findings?.find((f) => f.id === "groups")?.numbers?.spread;
     return sp && typeof sp.sentence === "string" ? sp.sentence : null;
   }
   ```
   signature `function GroupsSection({ groups, bands, spread }: { groups: StudyGroup[]; bands: boolean; spread?: string | null })`, and after
   `+ \`${bands ? "" : " Hover a bar for the group's exact definition."}\`` add `+ \`${spread ? \` ${spread}\` : ""}\``.
   Reason: insight computes the sentence; the page shows only bars today.
2. frontend/src/pages/v12/BacktestView.tsx (break-even under "Where did the money go?"). Full diff: <scratch>/work/r2_fe/r2_BacktestView.patch. Adds `moneyShown(bt)`, reads `bt.insight?.findings?.find((f) => f.id === "break_even")?.text`, appends it to both ledes (zero-cost lede drops the repeated "This run assumed no costs at all."), and CarefulSection filters `break_even` only when the money section is shown. Reason: brief asks for it there; today it shows under "What to be careful about".
3. backend/strata/plan/backtest.py `_headline` (headline clause; brief says report as patch):
   old `            f"after {money(f['total_costs'])} of costs (average {money(f['average_pnl'])} a trade).{gap_words}")`
   new `            + (f"after {money(f['total_costs'])} of costs" if f['total_costs'] else "with no costs assumed (the analysis gives the costs at which it would break even)")`
       `            + f" (average {money(f['average_pnl'])} a trade).{gap_words}")`
   (the preceding f-string line ends at `... '$0.00'} "`; keep it and join with `+`). Reason: a zero-cost headline says "made $1,964 after $0.00 of costs" with no warning.
4. docs/PLAN_CALCULATION.md section 2, after the bullet "- The **observations** of a window ...", add:
   "- A **hole**: on a whole minute session with a bar in at least 75% of the minutes 570 <= m < C(d), a run of 3 or more consecutive minutes between its first bar and its last that have no bar, the minutes of a market-wide trading halt (2020-03-09 09:34-09:49, 2020-03-12 09:35-09:50, 2020-03-16 09:30-09:45, 2020-03-18 12:56-13:11) counting as minutes with a bar. What the price did inside a hole is unknown: a `touches` not met in a window that overlaps a hole is unknown; a `before`, `race` or `first_time` is unknown (not evaluable, no value) when a hole of the window starts before the first minute at which either event holds, or neither holds and the window has a hole; `price` at T has no value when minute T - 1 lies in a hole (V13)."
   and in the table rows of `touches` ("false otherwise (also when the window holds no observation)") append "; unknown instead of false when the window overlaps a hole (section 2)"; `price` at T row append "; no value when minute T - 1 lies in a hole". Reason: the doc is the shared text both engines implement.
