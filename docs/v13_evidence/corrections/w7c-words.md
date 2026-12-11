# w7-words, round r2 of the held-out users (users_r2/LEAD.md, key "words"), 08:23-08:36

Files edited: backend/strata/plan/insight.py (exact edits only; `_value_kind` and its call line, which studyback edits, were not
touched and are intact at the end), tests/test_v12_insight.py (3 assertions moved to the corrected wording, a comment on each),
tests/test_v13_fix4_assistant_r1.py (the year-cutoff test: 5 -> 20, renamed, with a comment), new tests/test_v13_fix7_words2_r2.py
(11 tests, all records SYNTHETIC). stats.py: not changed.

## Lead's own item: ONE year cutoff `YEAR_MIN_SESSIONS = 20` (A3 server side). DONE
- Defined near the top of insight.py (after SMALL_SAMPLE). `YEAR_MIN` stays as an alias (= YEAR_MIN_SESSIONS) for old readers.
- Used by `_year_range` (analysis "Year by year" finding and the answer's point; it was 5) and by `_range_sentences` when the split is
  by year (the short view /i/ said "years ... with 30 sessions or more", from SMALL_SAMPLE). Other splits keep SMALL_SAMPLE (30).
- The "years" finding's numbers carry `min_sessions: 20` so a page can say the cutoff without its own constant.
- Page side (StudyView.tsx `THIN = 20`) is studypage's: it should use the server's sentence / `analysis` numbers (C-2).

## A17 (sentence-level errors). Server parts DONE; page parts are studypage's
1. "52.8% of 6,673: 5.2 points lower" (subject = the baseline). REAL in insight too: the "Against the other sessions" finding said
   "On the N other sessions with a value it was X, d points lower than Y". Now: "Here it was 60.0%, against 50.0% on the 250 other
   sessions with a value: 10.0 points higher." The short view's "On the 250 sessions the conditions left out it was 50.0%, 10.0 points
   lower; ..." is now "That is 10.0 points higher than the 50.0% on the 250 sessions the conditions left out; ...". (The exact
   sentence the user quoted, "On every session that could be judged, without the conditions, ...", is StudyView.tsx:255-257: page.)
2. Lead compares horizons with each other ("54.3%: 3.7 points higher"). REAL: `_study_short` compared every further measure with the
   first. Now each is set against ITS OWN baseline when the record has one: "... came to 54.0% (1,470 of 2,720), against 53.9% on every
   session with a value (2,746): 0.1 points higher." On the owner's real first-candle study (48f1880a8146) the old sentence said
   "3.1 points higher" (vs the first measure); against its own baseline it is 0.1 points. Without a baseline it says what it is
   compared with: "..., 22.0 points lower than the first measure's 60.0%."
3. Differences from the rounded figures shown. REAL ("46.1% ... 46.2%: 0.2 points"). New `_points(a, b)` = round(round(a,1) -
   round(b,1), 1) and `_gap_words`; used in the baseline finding, "Against the other measures", the short view, the two-group
   difference sentence (study() and `_group_short`).
4. "from 57.1% in 2008 (16 of 28) to 57.1% in 2008 (16 of 28)". The quoted text is the page's (StudyView THIN), but the server had the
   same hole for a split by year (`_range_sentences` pool fell back to all years) and gave nothing at all when one year qualified.
   New `_year_sentence`: one qualifying year -> "Only 2008 had 20 sessions or more: 57.1% (16 of 28); the other 1 year had fewer, too
   few to give a year's rate."; equal lowest/highest -> "it was X in each year". `_range_sentences(.., "years")` likewise.
5. Years with a thousands separator ("below 2,020"): NOT in my files. It is render.split() via render.num(). Patch below.
6. Not reached: "account for the unassigned session" (page sentence StudyView.tsx:981), "answer first on pairwise pages".
- Tests: test_v13_fix7_words2_r2.py (A3/A17: 7 tests). All FAIL against the committed insight.py (copy of backend in
  $S/words2old with `git show HEAD:backend/strata/plan/insight.py`: 11 failed of 11 over the file).

## A13 (exit priced beyond the spread's width / past the maximum loss). DONE (words and a count; no fill changed)
- Reproduced on the users' stored records (sandbox users2, read-only): 1e1507d6e0e5 has 4 of 672 trades closed past their maximum
  loss before commissions ($200.65 in all; largest 19 Nov 2026, bought back $5.92 a share on a $5-wide condor, $91.93 past); the
  user's trade 244 there: $5.12 a share, $11.57 past. f9ccaf26a786: 1 of 677 (7 Apr 2025, $5.75 a share, $74.93 past). These agree
  with the audit's own `beyond_max_loss` (11.57 on trade 244). Before: shown as "stop, on time" with nothing said.
- Change: `beyond_max_loss(trade)` (gross_pnl, or pnl + commissions, against the trade's `max_loss`; settlements left out; under half
  a cent ignored; for a credit position the width per share = (max_loss + credit) / shares and the exit debit per share). It never
  writes into the trade. `exit_words` appends "; bought back for $5.12 a share on a $5.00-wide spread, $11.57 past its maximum loss of
  $278.53 before commissions"; `exit_detail` adds the sentence to the note (recorded trades of the legs not at one moment, slippage on
  each leg, no single order could fill there, shown as recorded, not capped) and a key `beyond_max_loss`. New caution finding
  `beyond_max_loss` "Closes priced past the maximum loss" in backtest() with numbers {trades, of, beyond_dollars, beyond_width,
  largest}. No cap, no rounding (owner's backlog per LEAD).
- Tests: 3 in test_v13_fix7_words2_r2.py, all FAIL without the fix. Seen fixed: printed the finding and the row words on both stored
  records above (texts in this file's numbers).

## B2 (method in the large sentence). DONE for the server's short sentence
- The short view's sentence for an overlapping outcome carried "(whole 3-week blocks taken as the independent draws, 250 of them, with
  a cluster-robust standard error)". `_range_words(..., method=False)` in the short view: "The 95% range for the share is X to Y; it
  allows for neighbouring sessions sharing the outcome." The method stays in the "How many sessions" finding (small print).
- Test: 1, FAILS without the fix.

## D6: NOT in my files. Both sentences are BacktestView.tsx:596 (page: backtestpage) plus the engine's skipped reasons. Not done.
## D7: NOT in my files (backtest.py, eng's). Patch below.

## Stored results affected
None: words and one added finding computed on read; no figure, trade or count of a stored result changes. No affected.py entry.

## Tests run
- tests/test_v13_fix7_words2_r2.py: 11 passed (11 failed against the committed insight.py).
- 20 files together (words2_r2, v12_insight, fix4_assistant_r1, v12_library, v12_tools, fix3_stats_overlap, fix4_assistant_w5,
  fix6_reporting, fix7_words_exits, fix_a_exit_note_at_expiration, fix_b_compare, fix_b_research_years, fix_b_study_significance,
  r2_groups_test, r2_break_even, fix3_stats_pairs, fix_b_metrics, fix_b_trade_significance, v11_posteval_capped_study, v13_rs_results):
  287 passed. (A first run had 1 failure in test_v13_rs_results: `stale` gained "level" from the assistant engineer's C-3 change in
  library.py, not mine; it passed on the re-run, so that test was updated meanwhile.)
- `.venv/bin/python -c "import strata.api.app"`: OK.

## NOT done
A17: the unassigned session sentence and the pairwise "answer first" (not reached); years with separators (render.py, patch below).
D6 (page). D7 (patch below). The first measure's own baseline is not added to the short view when further measures exist (only the
further measures are set against theirs).

## PATCHES FOR OTHERS
1. backend/strata/plan/render.py, function split() (owner: studyback or whoever holds render.py). Years printed "2,020" (A17).
   old:
       k = V.kind(s.value)
       edges = [unit(S.Number(value=e), k) for e in s.edges]
   new:
       k = V.kind(s.value)
       # a calendar year is a label, never a quantity: "below 2,020" (users_r2 A17)
       is_year = isinstance(s.value, S.Calendar) and s.value.field == "year"
       edges = [str(int(e)) if is_year and float(e) == int(e) else unit(S.Number(value=e), k) for e in s.edges]
   (The same applies to a condition on the calendar year rendered through unit()/num(); not checked.)
2. backend/strata/plan/backtest.py, in the `status == "withheld"` branch (owner: eng). D7: the credit/debit check is about the plan.
   old:
           else:
               first = "A failed check is a defect to report, not a result."
   new:
           elif [c["name"] for c in bad] == ["each trade was a credit or a debit as the plan's multiple of the entry price implies"]:
               # users_r2 D7: not a defect: with slippage charged on each leg a small credit becomes a debit (or the reverse), and the
               # plan's target or stop multiple then means the opposite of what it says
               first = ("This is about the plan, not a fault in the calculation: on some entries the position opened for a debit while the "
                        "plan's target or stop is a multiple meant for a credit (or the reverse). With slippage charged on each leg, a credit "
                        "smaller than the slippage becomes a debit. The check lists the trades; a larger credit or a smaller slippage avoids it.")
           else:
               first = "A failed check is a defect to report, not a result."

## Browser tests affected
None run (no page touched). Page text that quotes the server's short sentences or findings may now read the new wordings above
(the "Against the other sessions" text, the short view's comparison and further-measure sentences, the new "beyond_max_loss"
finding, the year sentence); a spec asserting the old exact strings would need the new ones.
