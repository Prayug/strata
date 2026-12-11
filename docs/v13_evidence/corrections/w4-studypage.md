# w4-studypage: how a study's result is shown (StudyView, SessionSheet, Compare)

Files edited: frontend/src/pages/v12/StudyView.tsx, SessionSheet.tsx, compare/Costs.tsx; appended two exports at the END
of api.ts (MeasureViewGrouped, BarsResponseWithDay); new test file frontend/e2e/zz_v13_studypage.spec.ts.
No chart file was edited: every file under v12/charts/ is also imported by BacktestView, ResultCard, TradeSheet or v13 pages.
Sandbox: scratchpad/sandbox/studypage-w4 (with library; the users' plan_results copied in from sandbox/users, read only).
Server: port 8873, STRATA_FRONTEND_DIST=scratchpad/dist/w4-studypage (built with `vite build --outDir`), stopped at 06:40.
Nothing was written to frontend/dist. Final checks: `pnpm typecheck` clean; `python -c "import strata.api.app"` ok.

## Triage rank 9 (A9): study comparisons show a pooled interval unlabelled; group intervals, differences, tests only in chat

What was wrong: on a grouped study the page showed each further measure's POOLED 95% range as "Its 95% range is ..." (read
as a group's: /r/cc28411177c8, /r/96fdc66d7119, /r/b8153d8c724d, where the beginner read 51.9-59.1% as the red-open
recovery rate when the answer said 32.2%). No group interval, difference, p-value or method appeared on the page.

Root cause: two layers. (1) The view the server sends (plan/insight.study_measures) carries only the pooled figure per
measure; the stored record HAS figures.groups[i].measure (with interval_95 / mean_interval_95 and interval_method) and
figures.difference for the first measure and for every `more` measure, but they are dropped. (2) The page labelled the
pooled range as the measure's own and showed no per-group figure even where the server's headline had them.

Change (page):
- New `ByGroup` (StudyView): when a MeasureView carries `groups` / `difference`, a table per measure: group, share
  (k of n) or average / 95% range of the average / median / above zero, sessions, 95% range; then the difference sentence
  from `difference` (difference_points or difference_of_means) with its chance figure in words, or "No chance figure is
  given: <p_value_withheld>"; then how each group's range was worked out (`interval_method`, one line if shared, else one
  line per group behind a disclosure). Drawn under "How did the groups compare?" for the first measure and inside each
  further measure. Shows `difference.test` if the server ever sends it.
- Without those fields (today's server): a further measure in a grouped study shows the server's own headline (which
  names each group's share) and its pooled figure as "Over every session, the groups together, its share was 53.2%
  (387 of 728) and its 95% range 49.5% to 56.8%."; "By year" becomes "By year, the groups together".
- The interval method is named wherever a range is shown (`methodSentence`, from figure.interval_method).
- "The study had no conditions" is no longer said on a page that compares groups (#299).
Test: zz_v13_studypage.spec.ts tests 1 and 2 (synthetic route-served views). Both fail on the before-fix build
(scratchpad/dist/w4-before, built from HEAD StudyView/SessionSheet) and pass after.
Seen fixed: /r/b8153d8c724d now shows "SPY. red open: 51.5% (152 of 295); not a red open: 54.3% ..." and "32.2% (95 of
295); 71.4% (309 of 433)" with the pooled range labelled. With the insight patch below applied to a SCRATCH COPY of the
backend (scratchpad/w4sp/be) and the view served through page.route, /r/6ad4604ed374 shows 0.31% to 1.29% and 0.07% to
0.26% (stored 0.3095, 1.2937 / 0.074, 0.2587), 53.9% to 65.4% and 55.8% to 59.5% (stored 53.87/65.43, 55.75/59.50, the
figures the statistician got in chat), and /r/b8153d8c724d shows p 0.65 / 0.47 / <0.001 in words, matching the chat.
NOT done here (needs the server): a group column and filter in the sessions list, "By year" per group, the footer that
claims independence (patch 3 below), the five-weekday headline that drops Friday (#255, server headline).

## Triage rank 20 (B2), the page's part: chance statements without a plain verdict (#245)
Change: `chanceVerdict(p)` after every chance sentence the page writes (vs the sessions left out, and between groups):
p >= 0.05 "So a gap this size could easily be luck."; 0.01-0.05 "Luck gives a gap this size now and then, so it is a hint
at most."; < 0.01 "Luck alone would rarely give a gap this size, though that does not show that the conditions caused it."
Test: spec tests 1 and 4. Seen on /r/6af032d47cd7: "...about 15 times in 100 ... So a gap this size could easily be luck."

## ALL_ISSUES.md, result pages: items fixed
- #184 year summary quoted min/max from one-session years: with any year under 20 sessions each bar's label carries its
  count, the lede says how many years hold fewer than 20 and that such shares say little, and lowest/highest are quoted
  only from years of 20+ sessions with k of n. Root cause: ByYear reduced over every year regardless of n. Test 4.
  Seen on /r/09541381a8ba (every year under 20: no range quoted) and /r/c0d77bed199d ("Among the years with 20 or more
  sessions it ran from 3.8% in 2013 (1 of 26) to 38.7% in 2003 (12 of 31)").
- #185 weekday 100%/0% bars without counts: with any thin weekday the labels read "Fri (3 of 3)" and the lede says so.
  Test 4. Screenshot scratchpad/w4sp/0954_wd.png.
- #191, #207, #208, #234, #236: see rank 9.
- #195 "Second measure" unexplained on the chart: the bars are named by the measure's own wording (shortened at a word,
  full on hover), e.g. "Second measure: The close is below the open". The sentence in the answer block is the server's
  (see patches). Seen on /r/c0d77bed199d.
- #202, #213 (page part) the "rows" measure (year-by-year changes) showed only "SPY. 33 sessions meet the conditions":
  new `RowsTable` draws every stored row with its own columns (Date, "calendar-year change %", year). Test 5 (fails
  before, passes after). Seen on /r/46cafbd8deb6: 31 Dec 2008 -38.28%, 2002 -22.81%, 2022 -19.48% ... as in the answer.
- #209, #241 interval method never named: named beside each range from figure.interval_method (rank 9). The contradicting
  footer is server text: patch 3.
- #243 two baselines: the bar is now "Every session, these included"; the sentence names the sessions left out.
- #254, #323 statistics the plan lists never displayed: `StatisticsFigures` table under the histogram (n, average, 95%
  range of the average, median, SD, lowest, 10/25/75/90th percentiles, highest, above/below/at zero, no value) plus its
  method. Test 3.
- #259 (page part) session with no minute bars: SessionSheet shows the server's daily record (`day`) when sent and says
  there are no candles; the list ledes no longer promise candles for every session ("its one-minute candles where they
  are stored"). The daily record needs patch 2. Test 6 (route-served bars).
- #299 "no conditions" on a grouped page: fixed (rank 9). Group column in the sessions table: NOT done (server).
- #304 rounded difference read as an error: the difference against every session is written from the two figures as
  shown; the one against the sessions left out uses the server's stored difference_points. Seen on /r/09541381a8ba:
  "79.0% of 8,520: 38.1 points higher".
- #311 "1 session ... could not be judged and are left out": singular verb. Test 4. Seen on /r/09541381a8ba.
- Triage A14 (compare page part): the cost bars' heading said "at $0.00 a contract" while the selector said "as run".
  Root cause: Costs.tsx falls back to the grid's first commission when the tests' own commission is not on the grid or
  they differ, silently. The heading now says why ("the tests were run at different commissions, so the bars use one
  recalculated level for all" / "the tests were run at $X a contract, which is not one of the levels recalculated").
  Verified with a script (scratchpad/w4sp/cmp.mjs, real compare view of 6e758773d266,54923080e316 with one commission
  changed to 0.65 through page.route); NO automated test for this one (a full synthetic compare view was too large for
  the time). Cents-a-contract slippage on the grid needs the server's grid.

## Judged not a defect of this page (one line each)
- #313 full-page screenshot captured only the first screen: the persona's screenshot tool, not the page (the page scrolls
  in an inner container by design).
- #244/#250/#305 stale note repeats: ui.tsx/StaleNote and plan/affected.py, not my files; the current tree already shows
  one plain line plus "What changed" (seen on /r/6af032d47cd7), so someone fixed it.

## Left (not mine, or needs the server; result ids given)
- #190 weekday p-values / intervals (cc28411177c8 ...): shown once patch 1 lands (difference.p_value 0.0738 is stored for
  Fridays); the test's NAME is not stored anywhere (patch 4).
- #194, #204, #205, #192, #193, #256, #286 futures study pages (v13/futures/*): not my files.
- #203 the QQQ page never says QQQ at the top (796180a626bf): Result.tsx header, not my file.
- #211, #212, #231, #232, #297 withheld pages (triage rank 11 page part): Result.tsx, not my file.
- #233 compare by matched month with a paired test: server (plan/compare.py); the compare page draws what it is given.
- #237 study headline gives no reading / no "what to be careful about" on studies: server (insight findings, answer).
- #255 five-weekday headline leaves out Friday (b4e0425f1653 ...): server headline.
- #258, #278, #257 jargon in "What exactly was calculated?": server reading text.
- #268, #269, #214 "152-week blocks" in the largest type, years called "sessions": server answer / headline text.
- #270 year and weekday charts on a once-a-year question (46cafbd8deb6): the page could hide By weekday for calendar-
  period outcomes, but the page cannot tell an outcome's period without a server field; left.
- #272 withheld p-value reason only in chat (6ad4604ed374): shown once patch 1 lands (difference.p_value_withheld).
- #273, #274 episode counts and the "all other days" label (96fdc66d7119): server.
- #275 sessions list has no group column: needs the group of each session from /api/lib/results/<id>/sessions (server).
- #308, #310, #320 counts and wording in "What was left out?" notes: server notes.

## PATCHES FOR OTHERS

### 1. backend/strata/plan/insight.py (owner: "assistant" engineer) — per-group figures and the difference on every MeasureView
Why: triage rank 9. The stored record has them; the view drops them. The page (ByGroup) already draws them when present.
Verified on a scratch copy only (scratchpad/w4sp/be): 6ad4604ed374 -> 2 groups on both measures with p_value_withheld;
b8153d8c724d -> 2 groups on 3 measures, p 0.653 / 0.466 / 0.0; c0d77bed199d (no groups) -> groups None.
Fields added to each MeasureView: `groups`: [{label, figure}] where figure is the group's stored measure figure (k, n,
percent, interval_95, interval_method; or mean, median, mean_interval_95, share_positive ..., interval_method), or null;
`difference`: the stored figures.difference ({between, difference_points | difference_of_means, p_value,
p_value_withheld?}) when there are groups, else null.

In `_measure_parts`, old:
```
    parts = [{"figure": (record.get("figures") or {}).get("measure") or {}, "raw": first_raw, "status": record.get("status"),
              "headline": head}]
    for m in more:
        parts.append({"figure": (m.get("figures") or {}).get("measure") or {},
                      "raw": ((m.get("_raw") or {}).get("first") or {}).get("measure") or {},
                      "status": m.get("status"), "headline": m.get("headline")})
    return parts
```
new:
```
    figs = record.get("figures") or {}
    parts = [{"figure": figs.get("measure") or {}, "raw": first_raw, "status": record.get("status"), "headline": head,
              "groups": figs.get("groups"), "difference": figs.get("difference")}]
    for m in more:
        mf = m.get("figures") or {}
        parts.append({"figure": mf.get("measure") or {},
                      "raw": ((m.get("_raw") or {}).get("first") or {}).get("measure") or {},
                      "status": m.get("status"), "headline": m.get("headline"), "groups": mf.get("groups"), "difference": mf.get("difference")})
    return parts
```
In `study_measures`, old:
```
        out.append({"index": i, "label": label, "type": t, "status": p["status"], "headline": p["headline"], "figure": fig,
                    "by_year": by_y, "by_weekday": by_w, "values": values,
                    "value_kind": _value_kind(record, i) if t == "statistics" else None})
```
new:
```
        # a study with groups: each group's own figure of this measure (its interval and the interval's method included) and the
        # comparison between the groups, as stored, so that a page shows them instead of the pooled figure alone (users r1, A9)
        groups = [{"label": g.get("label"), "figure": g.get("measure") or {}} for g in p.get("groups") or [] if isinstance(g, dict)]
        out.append({"index": i, "label": label, "type": t, "status": p["status"], "headline": p["headline"], "figure": fig,
                    "by_year": by_y, "by_weekday": by_w, "values": values,
                    "value_kind": _value_kind(record, i) if t == "statistics" else None,
                    "groups": groups or None, "difference": (p.get("difference") or None) if groups else None})
```
Also add to frontend api.ts MeasureView (whoever owns its body): nothing needed; the page reads MeasureViewGrouped.
A backend test to add with it: study_measures of a grouped record returns groups with each group's interval_95.

### 2. backend/strata/plan/library.py `bars` (owner: "assistant" engineer) — the session's daily record (#259)
Why: sessions before the one-minute history open a sheet with "No one-minute bars" and nothing on why the day counted.
Field: `day`: {open, high, low, close} of that session from the stored daily bars, or null. SessionSheet draws it.
Old:
```
    prev = None
    try:
        import polars as pl
        daily = store.read_daily(sym)
        if not daily.is_empty():
            before = daily.filter(pl.col("date") < d).drop_nulls(["close"]).sort("date")
            prev = round(float(before["close"][-1]), 4) if before.height else None
    except Exception:  # noqa: BLE001  (no daily record: no previous close)
        prev = None
    if not out and prev is None:
        raise LibraryError("not_found", f"No one-minute bars of {sym} are stored for {d}.")
    return {"symbol": sym, "date": d.isoformat(), "bars": out, "previous_close": prev}
```
New:
```
    prev = day = None
    try:
        import polars as pl
        daily = store.read_daily(sym)
        if not daily.is_empty():
            before = daily.filter(pl.col("date") < d).drop_nulls(["close"]).sort("date")
            prev = round(float(before["close"][-1]), 4) if before.height else None
            # the session's own daily record: a session before the one-minute history still shows its open, high, low and close
            own = daily.filter(pl.col("date") == d)
            if own.height and all(own[c][0] is not None for c in ("open", "high", "low", "close")):
                day = {c: round(float(own[c][0]), 4) for c in ("open", "high", "low", "close")}
    except Exception:  # noqa: BLE001  (no daily record: no previous close)
        prev = day = None
    if not out and prev is None and day is None:
        raise LibraryError("not_found", f"No one-minute bars of {sym} are stored for {d}.")
    return {"symbol": sym, "date": d.isoformat(), "bars": out, "previous_close": prev, "day": day}
```
(Not run: check the daily frame's column names are open/high/low/close and that `date` compares to a date as above.)

### 3. backend/strata/plan/result.py, the notes footer (owner: whoever owns result.py) — #209
Why: "Intervals and p-values treat sessions as independent ..." is printed beside ranges worked out from whole blocks
(interval_method on the figure). That sentence is false for those ranges. Old (currently at about line 305):
```
    out.append("Intervals and p-values treat sessions as independent; volatile days cluster, so the real uncertainty is larger.")
```
New (the record's figures are where interval_method lives; adapt the variable if `a` is not the figures dict there):
```
    blocks = any(isinstance(x, dict) and x.get("interval_method")
                 for x in [a.get("measure") or {}, *[(r.get("measure") or {}) for r in a.get("groups") or []]])
    out.append("The 95% ranges come from whole blocks of sessions taken as the independent draws, as named beside each range; "
               "a p-value is not given where neighbouring sessions share the outcome." if blocks else
               "Intervals and p-values treat sessions as independent; volatile days cluster, so the real uncertainty is larger.")
```
(Not run; I could not confirm in the time which dict holds `interval_method` at that point.)

### 4. the study engine / plan/insight (owner: "assistant" or "eng") — name the test (#190, #241)
Why: figures.difference carries p_value but not which test gave it. Add `"test": "<name>"` (e.g. "Welch's t-test",
"two-proportion z-test", "Fisher's exact test") beside p_value; the page prints it in brackets after the chance sentence.

### 5. Answer sentences written by the server (owner: "assistant") — #195
/r/c0d77bed199d: "A second measure on the same sessions came to 43.1% (544 of 1,262): 24.9 points higher." The answer
should name the measure ("Closed below its own open: 43.1% ..."). The chart under it now does.

## Tests run
- frontend/e2e/zz_v13_studypage.spec.ts (new, 6 tests, synthetic route-served views): 6 passed on the fixed build;
  on the before-fix build (HEAD StudyView/SessionSheet) all 6 failed (5 in the first run, the rows test added later
  failed alone too).
- Related: zz_v12.spec.ts (7) + zz_v13_result.spec.ts (7) + the new spec: 19 passed (E2E_DIST = scratch build,
  E2E_PORT 8874, PW_CHANNEL=chrome, throw-away data dirs under scratchpad/w4sp).
- pnpm typecheck: clean. backend import check: ok. No backend test was run (no backend file edited).

## NOT done
- Sessions list group column / filter and per-group "By year" (needs server fields).
- A test for the compare cost heading (verified by script only).
- Patches 1-5 above are not applied (not my files); 1 was verified on a scratch copy, 2 and 3 were not run.
