# w11: corrections of the recheck's defects (frontend only)

All edits are in <repo>/frontend/src and <repo>/frontend/e2e. Nothing under backend, docs, macos or data. No git command that writes. The uncommitted futures form (futures/RunStudy.tsx, its section in Futures.tsx, zz_v13_fix10_futures_form.spec.ts) is untouched.
Checked by hand on a scratch build ($S/dist/w11) served from a copy of the data ($S/sandbox/w11) on 127.0.0.1:8856 (stopped), driven with drive.mjs (w11-steps1/2/3.json). No button that reaches a provider was pressed.

## A. Key to the terms (frontend/src/pages/v13/Discover.tsx lines 219-220)
Wrong: BH "a correction of each p-value for the number of configurations tried in the whole program"; placebo "the same number of trades entered at random times".
Now:
- BH: "Benjamini-Hochberg, a correction of each candidate's validation p-value for the number of candidates evaluated on validation in the whole program" (docs/LAB.md 107, 144, 148).
- placebo: "the random-entry test: the real trades, at the same times of day and in the same direction, moved to sessions drawn at random" (backend/strata/lab/stats.py placebo() docstring).
The other eight, checked:
- harness: LAB.md line 3 ("the harness research agents ... use to test"), protocol.py assigns classes: true.
- first officer, OFFICER JUDGMENT: RESEARCH_REPORT.md line 9 ("the first officer's list"), line 38 (merge), LAB.md line 95 (officer token): true as written.
- skeptic: RESEARCH_REPORT.md lines 17, 75-77 (skeptics' looks at a team's findings): true.
- PROVISIONAL: RESEARCH_REPORT.md line 178 ("PROVISIONAL, options engine 7.1.0"), section 9 "The options teams' figures are provisional": true.
- SPA, reality check: LAB.md line 20 (White's reality check and Hansen's SPA over a family), 122-126: true.
- registry: LAB.md lines 6 and 19 ("append-only registry of every evaluation"): true.
- H1 to H5, M1, E1: LAB.md section "Rules changed ... after the adversarial review (H1-H5, M2, M5, L3-L5)": H and M are review items of the lab's code: true. E1: docs/V13_AUDIT.md line 353 and docs/PLAN_BACKTEST.md line 251 ("review E1", a strike-ladder defect of the backtest engine): true. (E1 is also an options team's name, "cand-E1-...", which the key does not mention; not changed.)
- file names ending in .md: notes of the research and reviews, not part of the application: true (they are docs/evidence files).
Test: e2e/zz_v13_discover.spec.ts "the key defines BH and the placebo as the lab computes them; ..." (asserts the new words and the absence of the old).

## B. Protocol sentence (Discover.tsx line 66)
Wrong: "an idea that made money over fewer than 100 development trades is Inconclusive before those tests" while 9 rows are Rejected so by a reviewer's judgment.
Now: "(an idea that made money over fewer than 100 development trades is Inconclusive before those tests, and so is one whose random-entry test was not run, unless a reviewer's judgment, shown in the finding's reasons, set another class)".
Test: same discover test (the sentence is visible).

## C. bp rounded twice in list rows (Discover.tsx lines 250-270)
Wrong: the server sends 2 decimals (4.95), the row printed 1 ("+5.0").
Now every bp figure of a list row prints the server's two decimals: the development and validation figure (rowFigure, bp(x, 2)), the development interval (bpRange(..., 2)), the holdout, and the pair line. Seen on the copy: "development +4.95 bp per trade over 316 trades" (C-oc__vix_lvl), "development +3.15 bp per trade over 821 trades (−0.21 to +6.55 bp)" (A1-pdbreak).
Test: discover test asserts "development +4.95 bp per trade over 62 trades (−1.25 to +11.15 bp)" and no "+5.0 bp".

## D. Options finding shows the share rules' fills and costs (discover/FindingView.tsx lines 76-80, 164, 490-493)
Wrong: under "This is an options plan ..." the page printed the record's execution_assumptions (share-engine text: bp of notional, 2x/4x, no overnight position), in the top paragraph and under "Under what assumptions?".
An options finding record holds totals (development "commissions": 163.80 ...) but no per-contract rate or slippage rule, so the page says only that they are the plan's own.
Now, for a finding whose unit is dollars, in both places: "The record also carries the share rules' standard text on fills and costs, which does not describe an options plan; an options plan is charged its own commissions and slippage." Share findings unchanged.
Test: e2e/zz_v13_fix9_lab_finding.spec.ts "an options finding does not present the share rules' fills and costs as its own; a share finding keeps them".

## E. Older run's staleness words (results/RunDetail.tsx lines 177-181)
Wrong: "This run may be out of date." while its Library row says "May change: a correction made since applies to it".
Now the page prints staleLine3({ level: "affected" }) from pages/v12/format.ts: "May change: a correction made since applies to it." followed by the notices. The level is "affected" because the Library gives exactly the runs with notices that level (backend plan/library.py _run_stale, same notices function); /api/runs/<id> sends no level of its own.
Seen on /results/9f3845ecbf6d. Test: e2e/zz_w4_result_pages.spec.ts "a run filled on trade prints ..." now carries a synthetic notice and asserts the new line and the absence of the old one.

## F. Fills check page (RunDetail.tsx lines 138-143, 155-159)
Wrong: "It is shown with the backtest it checks, in the notebook that ran that backtest (its Performance tab)", linking /results/<backtest>, which draws no fills check.
Now the page reads the checked backtest's run; when its config names a notebook: "It is shown in [the notebook that ran the backtest it checks](/ask/<session>), under that backtest's Execution tab, if that notebook still exists." When none is known: "No page draws it: only a notebook draws a fills check (under a backtest's Execution tab), and no notebook is recorded for the backtest it checks (3e6abeb525b5). The raw stored record below holds its summary." (the raw run record holds the summary: text and counts; the full check is in the backtest's hires.json). While the backtest is being read: "Looking up the backtest it checks."
Seen on /results/ab5231ac3aa7 (no notebook known). Other kinds' sentences unchanged.
Test: zz_w4_result_pages.spec.ts "a fills check names the notebook tab that draws it, or says that no page draws it; ..." (both cases).

## G. Interrupted run's heading (RunDetail.tsx lines 53-56)
Wrong: "Run error: session 2021-12-27 (501/1496)" (the last progress message).
Now: "Run error: interrupted: server restarted while the job was running" then "Where it stopped: session 2021-12-27 (501/1496)". The progress line is left out when the message is the start of the error (a run that failed with an exception stores it in both) or the status word. Seen on /results/bd7f0d89bc0f.
Test: same w4 test.

## H. Palette cannot find optimization or ML runs (components/Shell.tsx lines 387-396)
Now the palette asks /api/runs/search?kind=backtest,study,discovery,portfolio,optimization,ml&limit=300 (db.list_runs splits kind on commas: backend/strata/api/db.py 380-382). On the copy the route returned 278 runs including 1 optimization and 1 ml. In the browser, Cmd+K, "Optimise", Enter opened /optimize/3301e2916e27.
Test: e2e/zz_v13_shell.spec.ts "the palette asks for optimization and ML runs too, and Enter opens an optimization on its own page".

## I. Readiness panel offline (pages/data/Readiness.tsx lines 76-110, fmtWhen at the end)
Wrong: after an offline press, "Alpaca: offline  tested 59m ago", the offline sentence, then an earlier check's findings and "4 requests" as if they were this one's; the button promised requests.
Now, when the report says offline: no "tested ... ago"; the offline sentence alone; then, if the saved report has a date, "The last check made while online, on 11 Dec 2026, 09:52, found:" above its findings; the diagnostics button reads "Show the sanitized diagnostics (4 requests, made by the last check while online, on 11 Dec 2026, 09:52)"; the button is switched off and reads "Nothing is sent while offline" (title: "Strata was started in offline mode: nothing is sent while offline"). Online is unchanged.
Tests: e2e/v6.spec.ts data readiness test (button disabled with the new words, no "Re-check without a key", no "tested ... ago"); new v6 test "offline, an earlier online check's findings are shown only under a line that says so, with its date" (synthetic report).

## J. "Run again from" with an identical plan (pages/v12/Result.tsx lines 305-308, 350-372)
The page compares the two records' plans (key order ignored). When identical, the line reads: "Run again from <earlier title> (11 Dec 2026, 09:46). Nothing was changed: the plan is the same as that result's, and it was calculated again." If both records carry different engine versions it adds "That result was made with engine X, this one with engine Y." (the result view sends engine_version, not code_fingerprint, so a code difference is not named). Seen on /r/30babe0c4459 (both engine 7.2.4, so no engine sentence).
Test: e2e/zz_w9_respages.spec.ts "a result run again from an identical plan says that nothing was changed, ..." (also asserts no such sentence when the plans differ).

## NOT done
- Nothing of A to J left undone.
- Not mine (as briefed): provider buttons in an offline copy, graph/experiment results not sent with a run, a changed result's title, record content, chart price tags, the costs paragraph.

## Specs changed
v6.spec.ts (assertions added + 1 test), zz_v13_discover.spec.ts (+1 test), zz_v13_fix9_lab_finding.spec.ts (+1 test), zz_v13_shell.spec.ts (+1 test), zz_w4_result_pages.spec.ts (a synthetic notice and assertions added to one test, +1 test), zz_w9_respages.spec.ts (+1 test). No spec pinned the corrected words; nothing weakened, skipped or deleted.

## Whole suite
`cd frontend && pnpm typecheck`: clean (after the last edit).
Script: <scratch>/e2e-w11.sh (the integrator's e2e-w9-final.sh with its own tree copy e2e-w11-tree-<n>, scratch build dist/w11-<n>, port 8879, --output e2e-w11-results-<n>).
- Run 0 (only the six changed specs): 41 passed. Log e2e-w11-0.log.
- Run 1 (whole suite): 164 passed (3.0m), EXIT 0. Log e2e-w11-1.log. After it, G was refined (no "Where it stopped" when the message repeats the error), so:
- Run 2 (whole suite, snapshot 11:12:41 of the tree as left): 164 passed (3.0m), EXIT 0 = 157 + the futures form's 1 + 6 new. Log <scratch>/e2e-w11-2.log.
Nothing left listening on 8856 or 8879.
