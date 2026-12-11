# Held-out users (round r2): the lead's decisions (BINDING). Written 08:22 on 2026-12-11.

Read TRIAGE.md in this folder for the evidence (ids A1..D12 below are its ids; pages named there can be opened on the
sandbox server http://127.0.0.1:8842, which serves the build the users saw). Everything listed under your key is
ACCEPTED: fix it at its root, most severe first, for as long as your time lasts; say what you did not reach.
What is NOT listed under any key is not for tonight (it goes to the owner as backlog): do not start it.
Two passes: PAGES (started 08:22) and BACKEND (starts when the engineers of the review pass are free, about 08:50).
A page shows what the server computed and derives no statistic. Where a page needs a new field, its NAME IS FIXED HERE:
the page engineer reads it when present (and keeps today's behaviour when absent), the backend engineer writes it.

## Fixed field names (contracts between the two passes)
C-1 (A1)  study measure: `value_kind` is "percent" ONLY when the value is a percent; a percent change that the plan
          scales (times 100, times 10000...) is `value_kind: "number"` with `unit_label` (a short string printed after
          every value of that measure: "bp", "$ per $10,000", "points"; may be absent = print the bare number). The
          page prints "%" only for value_kind "percent"; differences are said in the same unit, never "percentage
          points" unless the unit is percent. The server's own sentences (measure.headline) follow the same rule.
C-2 (A3)  every statistics measure already carries `figure` (min, max, percentiles, share above/below zero) and its own
          `headline` sentence: the page shows that block for EVERY measure, not only the first. The year sentence uses
          ONE cutoff, the server's: `analysis.years`/insight text as served; the page computes no cutoff of its own.
C-3 (B1)  `stale.level`: "affected" (a named correction may change this result) or "older" (made with an earlier
          engine; no named correction applies). Cards and the short view show ONE line by level; the sentences that
          exist today go behind a "What changed" disclosure.
C-4 (A5)  compare view: `uncommon` = [{"id", "label", "sessions": n, "net": dollars}] for the sessions only that result
          traded, and `uncommon_words` (one server sentence). The server no longer says "no session made a difference"
          when the totals differ. The page shows `uncommon_words` directly under the headline in the default view.
C-5 (A2)  futures result page: `account.wiped_out` = {"date", "equity"} when equity reached zero or below,
          `account.start_is_default`: true/false, `account.drawdown_percent`, and a note "margin is not modelled".
C-6 (A10) result view: `batch` = {"size": n, "compare": "/compare?ids=..."} when the result was run as one of several
          settings together; the "neighbouring settings were not run" sentence is then not said.

## PAGES pass (now)

### studypage  (StudyView.tsx, SessionSheet.tsx, the study charts)   NOT Compare.tsx this pass
1. A1 page side (C-1). 2. A3 page side (C-2): the spread block and the server's sentence for every measure; remove the
description's promise of figures the page does not show, or show them. 3. A12: the day panel labels what its value is
("next day's move, 23 Mar"), shows every later day the measure reads (their dates and moves, from what the server
gives; do not compute), says "official close" and "last one-minute bar" where both appear, marks the bar whose price was
used, and calls the arrows "Next in list" / "Previous in list". 4. B7: every bar of the year chart the text names has
its label. 5. B3: one labelled column per measure value in the session list; header sort. 6. D11.

### comparepage  (Compare.tsx, compare/**)
1. A11: colours go to the switched-on strategies in order; `beyond` counts only those; the toggles are in the address.
2. A5 page side (C-4), and each result is labelled by where it comes from (original / run again, engine version, date)
from the fields the server gives. 3. D8: "Add or remove" returns to the comparison. 4. D1: the pair matrix scrolls
visibly.

### backtestpage  (BacktestView.tsx, TradeSheet.tsx, MissingPrices.tsx, pages/results/**)
1. A7: pages/results never shows the observed-quotes badge on a run over simulated symbols. 2. A13 page side: the
"Price in"/"Price out" cells are never cut off, and a buy-back is a debit, not a "credit". 3. A6 label: the drawdown
tile says its basis ("closed trades, end of day") with the peak and trough dates when the server gives them.
4. D1 for your tables (credit column, coverage table, the cost tile "slip $3,…", the ES trade table's last columns
are the futures engineer's). 5. B3: a total row under the trade list from the server's totals. 6. D3 (round once).

### shell  (components/**, main.tsx, index.css, lib/**, pages/*.tsx, v12/{Home,Conversation,SignIn,ui,Markdown,Investigation}.tsx, v12.css, theme.ts, api.ts, format.ts)
1. B4: focus stays inside the day sheet and the command palette while they are open (visible focus ring), focus returns
to the opener, a skip link, focus moves to the page heading on navigation, Library is in the palette and "g l" opens
it, the top bar wraps or folds at 200% zoom. 2. C2: a running-job row in the top bar (count, time elapsed, Cancel)
from /api/jobs. 3. C3: the Data page shows a skeleton while loading and never "0 B" for a value not known yet.
4. B10: the bell says what it counts. 5. The Tools menu on /lab closes by itself when the page re-renders (found by
the browser-test engineer). 6. D4 in your files (no "MCP server", no raw folder path, no "JSON" in a button a beginner
meets first).

### library  (v12/{Library,Result,ResultCard,RunAgain,AskAbout}.tsx, resultActions.ts; new file v12/library.css for your rules; you may ADD exports at the END of api.ts and format.ts)
1. B1 page side (C-3), on cards, on the result page and on the short view /i/. 2. A9: on a result marked stale the
run-again form says that running it with the present engine may change it (never "would only give this result
again"); a re-run is linked from its original with who ran it, from the fields the server gives. 3. B9: Library
filters by symbol, by kind and by who made it; provenance in plain words ("made by the assistant", "made by you on
the page"); card titles are not cut mid-word. 4. A7: the Library card of a run on simulated symbols says so.
5. B6: the "Change and run again" fields take their labels from the reading where the server gives one, and fields
that do not apply to the plan are not shown.

### lab  (the Discover page and its helpers, api/lab_api.py, lab/** except tools.py and guide.py)
1. A15: the rule is described from the registered configuration (symbol, follow or fade, threshold, both legs of a
pair); a pair's own figures are the main table; the build-up chart is plotted against session dates (today it shows
"31 Dec 1969"). 2. A16: an investigation that was refused says so with its reason, never "not concluded yet"; when the
record cannot be added to, the box is disabled and says why. 3. C1: /api/lab/summary and /api/lab/findings are cached
by the registry's modification time and a finding page fetches one finding. 4. D10 (one p-value everywhere; no
"— times"; the ordering of Rejected and Inconclusive explained in a sentence).

## BACKEND pass (about 08:50; keys and files as in the review pass)

### studyback  (plan/study.py and the study modules, plan/result.py)
1. A1 (C-1), with the plan guide's sentence given as an exact patch for the "assistant" engineer if guide.py is not
yours. 2. A3 server side (C-2: one year cutoff constant, 20 sessions, used by every place that says a year range).
3. B5: the left-out dates are named with their reasons (get_rows which=not_evaluable returns them).

### assistant  (plan/toolkit.py, plan/guide.py, plan/library.py, plan/compare.py, mcp_server.py, ai/**)
1. A9: only an EARLIER result can be "the same plan as X, run again" (library._sibling); a re-run's title comes from
the changed plan's reading; provenance says who ran it. 2. C-3 `stale.level`. 3. C-4 (compare). 4. C-6 (batch).
5. A18: a title is a short reading of the plan; comparison names come from the plan, not from the chat. 6. The
instructions: asked for a short answer, at most three sentences and no unexplained statistical term; quote only what
the tool returned and never claim a figure is on a page.

### words  (plan/insight.py, plan/stats.py)
1. A17 (the selected days are the subject; each horizon against its own baseline; differences from the rounded figures
shown; a single-year sentence when one year qualifies; years never with a thousands separator). 2. A13: an exit priced
beyond the spread's width or past the position's maximum loss is said in that trade's exit words and counted in a
"careful about" finding with its dollars (the legs' recorded trades were not simultaneous; such a fill could not
happen as one order). NO cap and no rounding of fills: prices are never invented. 3. B2: the lead sentence says the
plain meaning; the method goes to the small print. 4. D6, D7.

### futures  (futures/** except tools.py and guide.py, api/futures_api.py, the futures pages)
1. A2 (C-5), blocker: both sides, the page says it in the headline. 2. A14: "128 side-days (64 trade dates)"; the
baseline only on the bar it belongs to; "early close" only from the exchange calendar; the import check warns when a
file has no bars outside 09:30-16:00 New York; "66 trades x 2 conventions". 3. B5: the dollar value of each distance
of the plan for each contract named (10 points = $500 on ES, $50 on MES). 4. B8, D2, D9.

### account  (account/** except tools.py, api/account_api.py, the account page)
1. A4: with no profit target the headline is survival ("survived to the end of the data: X of N; failed: Y"), and the
pass rate, its interval, the best-case line and the time-to-pass section are not shown; a Monte Carlo on fewer than 30
trades is flagged in words; time is counted in trading days of the calendar; "all 12 failed on 10 Dec 2026" when
every failure falls on one day; the number of effective blocks is printed, never a dash. 2. A6: find which of
-$239.51 and -$222.76 is right, one function for both, and say the basis of each drawdown figure. 3. D5.

## Not tonight (owner's backlog, with the reason)
A13's cap of slippage at the width and tick rounding (a change of the fill model: the owner decides); A14's new
"start after the breakout bar" study option; B3's CSV download; D12 (regression and joint tests, walk-forward page,
entry filter on credit, more than four measures); the overnight futures session of B8.
