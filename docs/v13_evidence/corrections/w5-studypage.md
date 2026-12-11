# w5-studypage: how a study's result is shown (second pass)

Files edited: frontend/src/pages/v12/StudyView.tsx, charts/Histogram.tsx (allowed to me alone this pass), compare/SharedHistogram.tsx;
new exports appended at the END of api.ts (StoredGroupFigures, useStoredGroupFigures); nothing existing in api.ts/format.ts changed.
Tests: new frontend/e2e/zz_v13_studypage_w5.spec.ts (5 tests); frontend/e2e/zz_v13_studypage.spec.ts updated (labels changed).
Sandbox: scratchpad/sandbox/studypage-w5 (--with-library, plus the users' plan_results copied in from sandbox/users). Server: port
8881, STRATA_FRONTEND_DIST=scratchpad/dist/w5-studypage (built with `vite build --outDir`); stopped 06:58. Nothing written to
frontend/dist or the real data folder. Final: `pnpm typecheck` clean; `python -c "import strata.api.app"` ok.

## Patches addressed to my files (from the w4 reports)
- w4-assistant patch 5 (StudyView: name `interval_basis`): APPLIED. `methodOf(f)` = interval_method, else interval_basis; every
  "How the 95% range was worked out" sentence and the per-group method lines use it.
- No other w4 report has a patch for StudyView/SessionSheet/Compare/compare/** (w4-backtestpage only noted #252/#277 as open).

## Triage rank 8 (users r1 #190, #191, #207, #208, #234, #236, #272; #237 page part): group figures per measure
What was wrong: on a study comparing groups the page showed a pooled 95% range (unlabelled, or labelled only in a sentence), and
the per-group intervals, the difference and its chance figure existed only in the assistant's words.
Root cause: the result view (plan/insight.study_measures) does not carry figures.groups / figures.difference (w4 patch 1 is still
not applied in insight.py; checked 06:45). The page had code (ByGroup) for those fields but they never arrive.
Change:
- StudyView reads the stored figures from the EXISTING endpoint GET /api/plan/results/{id} (the toolkit's get_result: read-only,
  the same record the assistant quotes) when a grouped study's first MeasureView has no `groups` (`useStoredGroupFigures`, then
  `withStoredGroups`: figures for measure 0, more[i-1].figures for measure i; taken only when the record's own figure has the
  same n (and k) as the one the view shows and every group's figure is of the measure's type, else nothing is added). When the
  view itself carries `groups`/`difference` (patch 1) no request is made.
- ByGroup is now a table per measure: Group | Sessions | Share (k of n) or Average/95% range of the average/Median/Above zero |
  95% range | Difference ("10.0 points lower than other days" on the first group of the stored `between`, "the comparison" on the
  second; "—" otherwise), then an "All sessions" row (the measure's own pooled figure, bold) unless the groups count a measure of
  their own; a sentence with the difference and the chance figure plus the test named from `difference.method` (z -> two-proportion
  z-test, fisher_exact -> Fisher's exact test, welch -> Welch's t-test, chi_square -> chi-square test), or "No chance figure is
  given: <p_value_withheld>", or "The record gives no chance figure"; for 3+ groups / no difference stored: says no comparison is
  stored; "All sessions is this measure over every session the study counted, the groups together: it is not a group of its own";
  the method of each range (one line, or one per row behind a disclosure), or "The record does not name how these 95% ranges were
  worked out" (records stored before interval_basis).
- Without either source (server error, bands): a table from insight.groups (Sessions, Share/Average, 95% range) with the All
  sessions row, the server's own "Group by group" finding text (it holds the chance sentence), or "No chance figure ... is given";
  a dash explained.
- Every remaining pooled label says "All sessions": "All sessions, the groups together: its share was ..." (only when no table),
  "By year, all sessions (the groups together)", year/weekday ledes "All sessions, the groups together.".
Test: zz_v13_studypage_w5.spec.ts tests 1, 2, 4 (synthetic route-served views and records; 4 also pins the n-mismatch guard). All
fail on the before build (scratchpad/dist/w4-before), pass after.
Seen fixed (sandbox, real stored results): /r/6ad4604ed374 big down days 0.31% to 1.29%, other days 0.07% to 0.26%, All sessions
0.10% to 0.29%; second measure 53.9% to 65.4% / 55.8% to 59.5%, "No chance figure is given: the outcome spans 5 sessions ..."
(screenshot scratchpad/w5sp_6ad4_groups.png). /r/b8153d8c724d all three measures by group: red open 32.2% (95 of 295) 27.1% to
37.7%, "39.2 points lower than not a red open", "fewer than 1 time in 1,000"; 51.5% vs 54.3% "about 47 times in 100".
/r/cc28411177c8 Fridays -0.06% to 0.05% vs 0.02% to 0.08%, "about 7 times in 100" (the p-value the statistician got in chat).

## #252, #277: the grey histogram bar read as losing trades
Wrong: a bin from -$582 to $148.67 holding 23 trades, grey, left of $0: read as 23 losers (18 lost); nothing explained grey.
Root cause: the server's equal-width bins (insight.histogram) need not have an edge at 0, so one bin holds both sides; the chart
coloured it neutral and said nothing. Change (page): `straddleNote` under a signed histogram (Histogram.tsx and the compare page's
SharedHistogram): which colours mean what (only colours drawn), and "The grey bar spans $0.00 (from -$582.00 to $148.67, 23 trades):
it holds trades on both sides of $0.00, so it is not a count of losing or of winning trades." The root fix (0 as a bin edge) is the
server's: patch 2 below. Test: w5 spec test 3 (synthetic backtest view); fails before, passes after. Seen on /r/a3284eff6108.

## #275, #299 (rest): no group column in the sessions list
Change (page): the session list shows a Group column when the rows carry `groups` (never worked out on the page). Needs patch 3.
Test: w5 spec test 5 (route-served rows with `groups`); fails before, passes after. Not seen on a real page (server lacks it).

## Rejected / not a page defect
- "-0.00%" for a mean of -0.0004% (cc28411177c8 Fridays): format.ts valueFormat (I may not change existing format code); honest
  sign, cosmetic. Left.
- #233, #300 (comparison of two strategies only in chat), #255, #270, #273/#274, #237 headline: server (compare.py / insight / answer).

## NOT done
- Compare page cost-heading test (w4 NOT done) still has no automated test.
- Rows with no group per measure for split ("bands") studies: record carries figures.split, not groups; bands keep the insight table.
- The test name is shown only for records that store difference.method (stored since V13); older records show the chance figure only.

## PATCHES FOR OTHERS
1. (repeat of w4 patch 1, owner "assistant") backend/strata/plan/insight.py `_measure_parts` / `study_measures`: add `groups` and
   `difference` to each MeasureView exactly as in scratchpad/fixes/w4-studypage.md patch 1 (old/new text there, still valid at 06:45).
   With it the page skips its extra GET /api/plan/results/{id}. Result ids to check: 6ad4604ed374, b8153d8c724d, cc28411177c8.
2. (owner "assistant") backend/strata/plan/insight.py `histogram` (#252/#277): put an edge at 0 when values span it.
   OLD:
```
    w = (hi - lo) / k
    edges = [lo + i * w for i in range(k)] + [hi]
    counts = [0] * k
    for x in xs:
        counts[min(k - 1, int((x - lo) / w))] += 1
    return {"edges": [round(e, 6) for e in edges], "counts": counts}
```
   NEW:
```
    w = (hi - lo) / k
    start = lo
    if lo < 0 < hi:  # zero is an edge: no bin holds losing and winning trades together (users r1 #252, #277)
        start = math.floor(lo / w) * w
        k = math.ceil(round((hi - start) / w, 9))
    edges = [start + i * w for i in range(k)] + [max(hi, start + k * w)]
    counts = [0] * k
    for x in xs:
        counts[min(k - 1, int((x - start) / w))] += 1
    return {"edges": [round(e, 6) for e in edges], "counts": counts}
```
   Prototyped in a scratch script only (36 values from -582 to 3802: edges -730.67, 0.0, 730.67 ...; counts sum to n; all-positive
   values unchanged). Not run against tests (test_v12_insight may pin edges).
3. (owner "assistant") backend/strata/plan/library.py `session_rows` (#275, #299): each row's group(s). Before `rows.sort(...)`:
```
    # the group(s) each session is in, from each group's own stored lists of this measure (users r1 #275, #299)
    more = [m for m in rec.get("more") or [] if isinstance(m, dict)]
    src = rec if int(measure) == 0 else more[int(measure) - 1]
    member: dict[str, list[str]] = {}
    for g in ((src.get("_raw") or {}).get("first") or {}).get("groups") or []:
        gm = (g or {}).get("measure") or {} if isinstance(g, dict) else {}
        ds = [*(gm.get("hits") or []), *(gm.get("misses") or []), *(gm.get("unknown") or []),
              *(x[0] for x in gm.get("values") or [] if isinstance(x, (list, tuple)) and x)]
        for d in ds:
            member.setdefault(str(d), []).append(str(g.get("label")))
    if member:
        for r in rows:
            r["groups"] = member.get(r["date"], [])
```
   Field: `groups`: list of labels. Run as a function beside the real session_rows on the sandbox records (not in library.py):
   b8153d8c724d measures 0 and 1: 433 "not a red open" + 295 "red open" of 728; 6ad4604ed374 measure 0: 8,177 + 342 + 1 session in
   no group (8,520), measure 1: 8,181 + 343 + 1 (8,525). The page shows "none" for a session in no group.
4. (owner "assistant"/result.py) the notes footer "Intervals and p-values treat sessions as independent" (#209): w4 patch 3 stands;
   it can print the figures' `interval_basis`/`interval_method` instead.

## Tests run
- zz_v13_studypage_w5.spec.ts (5) + zz_v13_studypage.spec.ts (6): 11 passed on the final scratch build (E2E_DIST=dist/w5-studypage,
  PW_CHANNEL=chrome). w5 spec on the before build (dist/w4-before): 5 of 5 failed.
- Related: + zz_v12, zz_v13_result, zz_w4_result_pages, zz_v121 in one run: 29 passed, 2 failed, both outside my files:
  zz_v13_result "change and run again: a shorter period" (testid run-again-from resolves to 2 elements: Result.tsx/RunAgain.tsx) and
  zz_v121 status page (the server refused setting claude_code.path). A later run had one flaky failure each in zz_v13_studypage rows
  and zz_w4_result_pages; rerun alone: 11 of 11 passed.
- No backend test (no backend file edited). Typecheck clean; backend import ok.

## Browser tests affected
- frontend/e2e/zz_v13_studypage.spec.ts (labels: "How each 95% range was worked out", "All sessions, the groups together:",
  "By year, all sessions (the groups together)"; pooled row in the table instead of more-range when groups are shown).
- frontend/e2e/zz_v13_studypage_w5.spec.ts (new).
- Any spec reading the histogram on a backtest or compare page now also finds a `histogram-straddle` note when a bin spans 0.
