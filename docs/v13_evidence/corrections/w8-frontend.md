# w8-frontend (page integrator), 08:48-09:06

Sandbox: copy of sandbox/users2 made with `cp -Rc` into $S/w8f/data (nothing written to users2). Scratch build $S/dist/w8-frontend
(`pnpm exec vite build --outDir ... --emptyOutDir`; nothing written to frontend/dist). Server from the live tree on :8884, started only after
w8-backend.md existed and after reading it, restarted after each backend edit, stopped at the end (`lsof -i :8884` empty).
Pages read with $S/drive.mjs at 1440 px (text and screenshots in $S/w8f/out_*.txt and $S/w8f/shots/), plus $S/w8f/elshot.mjs for chart regions.

## 1. Patches applied (none of them were in the tree yet)
| report / patch | file | outcome |
|---|---|---|
| w7-studypage 1 (B7 year labels) | pages/v12/charts/Bars.tsx | applied: rotate 45 degrees above 12 upright bars, hideOverlap false (grid has containLabel) |
| w7-studypage 2 (C-1 histogram unit) | pages/v12/charts/Histogram.tsx, StudyView.tsx | applied: `unitLabel` prop (also in the destructuring and useMemo deps), StudyView passes `unitLabelOf(m)` |
| w7-comparepage 2 (?pick=) | pages/v12/Library.tsx | applied as written |
| w7-backtestpage 1 (A7 one badge on a simulated run) | components/research/BacktestReport.tsx | applied as written |
| w7-library 1 (C-3 stale line, simulated tag) | pages/v12/ui.tsx | applied; plus: StaleNote's general second sentence ("...so its figures may differ now") only when the server sent no level (it contradicted "no known correction applies") |
| w7-shell 1 (Skeleton status role) | pages/lab/bits.tsx | applied: role="status" aria-label="Loading", sr-only "Loading…" |
| w7-shell 2 (jobs row lists assistant batches) | backend | NOT done, as the brief says: those batches run in another process; the running-job row cannot list them |
| w7-lab | none | - |
| w7c-assistant 3 (source_label, optional) | - | not needed: Result.tsx already shows `source_label` beside makerWords |
| w8-backend "NOT done" | - | nothing page-side in it (all backend items) |

## 2. Backend patches that were mine (each with a test that fails without it; seen failing in a scratch copy with the edits removed)
- (a) w7-comparepage PATCH 1, plan/library.py compare_view: items carry `created`, `engine_version`, `run_again_from` (None when not stored).
  On the users' pair: 155f0c393fc0 (created 7 Dec, engine None, from None), ecba5283709e (engine 7.2.3, run_again_from 155f0c393fc0).
- (b) A6 drawdown dates, worked out when the record is READ: `library.drawdown_dates(rec)` walks the stored `_raw.equity` from the
  capital exactly as backtest._drawdown does and returns {peak_date (None = the starting balance), trough_date, recovered_date (None =
  never back)}; it returns None when its walk does not give the stored max_drawdown_dollars to the cent (dates of another fall are never
  shown). Added to the result view as `backtest.drawdown_dates`; no stored figure, no engine or backtest.py change. Page: BacktestView's
  dd-basis now reads `bt.drawdown_dates` (api.ts type added); the old reading of figures.max_drawdown_*_date is gone (no record has them).
- (b) patch 3, plan/insight.py _answer_backtest: the lead runs from the first trade's entry date to the last's.
  tests/test_v12_insight.py: two exact leads updated with a comment (18 Jan 2024 -> 19 Jan 2024, the first trade; the 4-trade fixture
  now "19 Jan 2024 to 4 Mar 2025"): the agreed D3 change, nothing loosened.
- (c) Discover finding page, first opening: NOT reproduced and nothing changed. The calendar fallback reads `cache/lab/<fp>/calendar.npz`,
  50 KB (milliseconds). Measured on a freshly started server on the copy: GET /api/lab/findings/cand-D-relvol-pair 1.55 s cold alone;
  the page in Chrome (fresh server, /discover?finding=cand-D-relvol-pair, until the rule paragraph shows) 2.56 s; it makes only that one
  request. With /summary and /findings fired at the same moment (cold) 3.3 s. In-process every one of the 177 findings opens in at most
  4.1 s (fam-D-intermarket-leadlag-clock), and that time is _family_wise_now -> lab.stats.reality_check (memoised after), plus the scipy
  import (about 0.6 s, once per process). The 14.6 s in w7-lab.md is the "C1 cold" figure measured before its cache, on a busy machine.
- Tests: new tests/test_v13_fix8_frontend_views.py (5 tests, all 5 fail without the edits, seen). Run after the last edit, exit 0, no
  FAILED: test_v13_fix8_frontend_views, test_v12_insight, test_v12_library, test_v12_lib_api, test_v12_compare, test_v13_rs_results,
  test_v13_fix8_backend_heads, test_v13_fix_b_compare, test_v13_account_passrate (+ test_v7_quotes). `import strata.api.app`: ok.

## 3. Pages read (server :8884, users' copy, 1440 px). Console errors and failed /api requests: none on any page below.
- /r/1d81bf227a57 (A1): "Opens 1% or more below the previous close: an average of +14.79 $ per $10,000 (562 sessions). all other days
  ...: an average of -1.47 $ per $10,000"; table "14.79 $ per $10,000 | -5.61 $ per $10,000 to 35.20 $ per $10,000 | ... | 50.5% | 16.27
  $ per $10,000 higher". Every "%" left is a share or the question's own "1%". GONE.
- /r/b3b3a8886d45 (A1): "-0.40 bp / the average over 992 sessions / The median was +0.17 bp; the values ran from -135.23 bp to +192.49
  bp. It was above zero on 50.1% of the sessions."; histogram axis "-143.38 bp ... 0 bp ... 194.58 bp" (screenshot b3_canvas.png); the
  session list "-90.86 bp", the day panel "...: -90.86 bp (1 of 992 in the list)". GONE.
- /r/bcd2abc0063c (A1): "2016-2019: an average of -0.40 bp (992 sessions). 2020-2022: an average of -0.46 bp"; table "0.06 bp higher
  than 2020-2022" (difference in the same unit). GONE.
- /r/9fda64fb38d5 (A3): each further measure shows its spread block (sessions, average, 95% range, median, standard deviation, lowest,
  10/25/75/90th percentiles, highest, above/below/at zero, left out) and the server's sentence ("Across 608 qualifying sessions, ...
  averages +0.23% (median +0.13%; ...)"). GONE.
- Library (B1): one line per row by level, "Made with an earlier engine; no known correction applies", the server's reasons behind it
  (sr-only "What changed: ..."); filter "Out of date: earlier engine, no known correction / may change (a correction applies)". An older
  result (1d81bf227a57): "This result was made with an earlier engine; no known correction applies to it. Running it again ... Run it
  again / What changed". GONE.
- /compare?ids=155f0c393fc0,ecba5283709e (A5): "Outside the 708 sessions all of them traded, gross traded 1 session that not all the
  others did (on 31 Mar 2025), for $535.00. ..."; origins "original (run again as gross (no commission, no slippage)), made 7 Dec 2026"
  and "run again of gross, engine 7.2.3, made 11 Dec 2026"; the pair sentence ends "Their totals differ only by what was traded alone";
  the sessions panel: "These two made exactly the same on every session they both traded, but not over each one's full history: gross
  made +$738.00 and ... +$203.00 ...". "no session made a difference" is not on the page. GONE.
- Comparison of twelve (A11; from 072f04881969's batch.compare): "12 strategies over 711 common sessions"; clicking a strategy off ->
  address gains "&off=2673b7d9d813", "11 strategies over 711 common sessions", "Only eight lines can be told apart: the last 3 switched on
  appear in the tables, not in the charts. Switch some off to draw them." FIXED here: the list under the server's sentence said "on 2
  sessions only it traded" for each of twelve; with more than two compared it now says "on 2 sessions not all the others traded"
  (the server's meaning). GONE.
- /r/5d035b108081 (A2): headline "The account was wiped out on 10 Dec 2026: closed trades took it from $50,000 to -$1,147 (trade 66);
  later trades could not have been placed, and as this was the last trade of the test, none is in the figures."; "Starting balance:
  $50,000, Strata's default (...)"; "Margin is not modelled: ...". No trade after zero exists to mark. GONE.
- /account (A4): not driven through the form (time). POST /api/account/pass-rate (072f04881969, trailing drawdown $2,000, no target)
  answers answer_kind "survival", pass_rate = {starts, failed, survived_to_end_of_data, ..., words}, exactly the page's Survival type;
  words "... survived to the end of the data 87 times and failed 626 times ... no pass rate is given". w7c-account's spec covers the page.
- /discover and the pair finding (A15; the route is /discover?finding=cand-D-relvol-pair): "The rule. A market-neutral pair of SPY and
  QQQ: two registered legs ... (the legs' evaluations e0007056 and e0007057). The leg whose figures are in the sections below: A research
  team's own signal (“d_relvol”) on SPY, compared with QQQ; following the move (mode follow); threshold 20; ..."; cumulative charts
  x_kind "date" for both splits (2016-01-04..2021-12-31, 2022-01-10..2024-12-31). GONE.
- /r/1e1507d6e0e5 (A13): "Closes priced past the maximum loss: 4 of the 672 trades were closed at prices past their maximum loss, $200.65
  beyond it in all ... (4 bought back for more than the spread's width) ..."; trade table price cells whole ("credit $0.3959", "debit
  $1.3511"; screenshot r1e15_trades.png); only the long exit words end in "…". GONE.
- /futures: "Strata holds intraday bars of ES, MYM, NQ, RTY, YM: at most 67 front-month trade dates (10 Sep 2026 to 11 Dec 2026). That is
  a short history ...". /data: "market 2.4 GB · results 242.6 MB · download cache 123.4 MB", Readiness ... No errors.
- Command palette (⌘K on /library): "Library  Saved research: every study, backtest and comparison  g l" first under Pages; after 8 Tab
  presses the focus is still in the palette's search box (palette.png). GONE.
- Session sheet on a study (A12; b3b3a8886d45): "Previous in list / Next in list"; "One-minute bars: open $200.49, high $201.03, low
  $198.59, last one-minute bar's close $200.99. Official close $201.02: -1.40% (-$2.85) from the previous official close of $203.87."
  (sheet.png). GONE.
- /r/072f04881969 after (b): lead "Over 713 trades from 19 Jan 2024 to 10 Dec 2026 this lost $6,339.72 ..."; drawdown tile "From the peak
  on 19 Jan 2024 to the low on 10 Dec 2026, not back to the peak by the end. Measured on the account at each day's close ...".

## 4. NOT fixed / not checked
- The running-job row cannot list the assistant's batches (another process); w7-shell PATCH 2 needs a design. Left.
- /account not driven through its form (API shape checked only). The twelve-way comparison's charts after a toggle were read as text,
  not inspected in a screenshot.
- From w8-backend: chart_data/get_rows unit of a scaled measure is "" (not "bp"); stored older `parts` keep "2,020"; a stored futures note
  "$-109,499": unchanged stored text, not page matters.
- Trade table: entry prices are printed as stored ("credit $0.231" beside "credit $0.3959"); not touched.

## 5. Browser specs affected (I edited no spec; collected from the six page reports and my changes)
- zz_v13_studypage.spec.ts:176 -> "Daily record: open $41.00, high $42.50, low $39.50, official close $42.00"; :177 -> "from the previous
  official close of $40.00"; :132 statistics-figures is drawn once per statistics measure (use .first() with two). Suggested new: a
  value_kind "number"/unit_label "bp" view shows "-0.40 bp" and no "%"; the histogram axis carries " bp".
- zz_w4_result_pages.spec.ts:80-101: fixture line 90 exit_price 0.1 -> -0.1 (a buy-back of a sold spread is money paid); then lines
  100 ("credit $0.06") and 101 ("debit $0.10") hold.
- dd-basis (mine): dates now come from `backtest.drawdown_dates` {peak_date, trough_date, recovered_date}; e.g. "From the peak on 19 Jan
  2024 to the low on 10 Dec 2026, not back to the peak by the end." / "From the starting balance to the low on ..."; a stub of
  figures.max_drawdown_*_date no longer shows dates. New test ids: dd-basis, trades-total, trades-total-net.
- zz_v12.spec.ts:108-124 (comparison toggle): passes per w7-comparepage; the address now carries &off=<id>. New texts: "Only eight lines
  can be told apart: the last N switched on appear in the tables, not in the charts. Switch some off to draw them."; uncommon list (mine)
  "on N sessions only it traded:" with two compared, "on N sessions not all the others traded:" with more. New test ids cmp-uncommon,
  cmp-uncommon-words, cmp-uncommon-list, strategy-origin, compare-origin, add-or-remove, cmp-beyond, pair-matrix-scroll.
- zz_v13_shell.spec.ts:109-110 hold (entry-stale visible text now "May be out of date" without a level; title unchanged); :113 holds (its
  STALE has no level, so the note still begins "This result may be out of date." and keeps the general second sentence). With a level:
  "This result may change: a correction made since applies to it." / "This result was made with an earlier engine; no known correction
  applies to it." and no general second sentence. New: entry-stale data-level, entry-simulated "SIMULATED market, not history".
- zz_v13_result.spec.ts:52, :118 ("Nothing yet") hold on current results. zz_v12.spec.ts:66-69 hold.
- Lab Skeleton now has role="status" (no spec uses getByRole("status")). Shell's proposed specs (a)-(h) in w7-shell.md.
- zz_v13_discover.spec.ts: unaffected (w7-lab). zz_v13_account.spec.ts / zz_v13_futures.spec.ts: tests added by w7a/w7c engineers.

## Files I changed
frontend/src: pages/v12/charts/Bars.tsx, pages/v12/charts/Histogram.tsx, pages/v12/StudyView.tsx, pages/v12/Library.tsx, pages/v12/ui.tsx,
pages/v12/BacktestView.tsx, pages/v12/api.ts, pages/v12/Compare.tsx, components/research/BacktestReport.tsx, pages/lab/bits.tsx.
backend: strata/plan/library.py (compare_view provenance; drawdown_dates in the backtest view), strata/plan/insight.py (lead span),
tests/test_v12_insight.py (two leads), tests/test_v13_fix8_frontend_views.py (new).
Checks after the last edit: `pnpm typecheck` clean; `import strata.api.app` ok; the test files above exit 0.
