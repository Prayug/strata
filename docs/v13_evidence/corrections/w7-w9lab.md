# w9lab: the finding page and the lab's routes (LEAD.md, key w9lab). 11 Dec 2026, 10:11 to 10:22 PST

Sandbox: a clone of final-verify at scratchpad/sandbox/w9lab, served on 127.0.0.1:8864 (stopped at the end) from a scratch build at
scratchpad/dist/w9lab. Scripts: scratchpad/w9lab/q.py (calls lab_api functions on the sandbox), scratchpad/w9lab/sec.mjs (reads
sections and the table width at 1100x700). The repository's frontend/dist was not touched. No git command that writes was run.

Files changed: backend/strata/api/lab_api.py, backend/strata/lab/investigate.py, frontend/src/pages/v13/discover/{FindingView.tsx,
api.ts, words.ts}, discover.css (three rules ADDED at the end, nothing else changed), new backend/tests/test_v13_fix9_lab_units.py,
new frontend/e2e/zz_v13_fix9_lab_finding.spec.ts.

## 1. SERIOUS: "Run it again" answered "A2-timeofday/e0001711: Method Not Allowed" as a failed reproduction. REAL.
- Reproduced: on the sandbox at HEAD the route `@router.post("/rerun/{evaluation_id}")` cannot match an id with "/"; the
  verifier saw 405. My test against HEAD's code: 404 "Not Found" (the bare router has no catch-all), id never reached the lab.
- Root cause: the route parameter did not take a slash; the page called every failed request "Not everything reproduced".
- Change: route is `/rerun/{evaluation_id:path}`. `investigate.rerun` refuses on a read-only record BEFORE anything is
  evaluated ("Not run again: <reason>.", 409): a rerun records a new evaluation, which a read-only record never takes.
  `finding_full` now returns `rerun: {available, reason: "read_only"|"options"|"no_evaluation"|null, detail}` and `read_only`.
  Page: on a read-only record the button is disabled with one sentence why ("It cannot be run again here, and nothing is run: a
  rerun is recorded as a new evaluation, and this research record is read-only: ..."); the lede "Each rerun is recorded ..." is
  said only when it can run ("recorded in this research record", not "the registry"); "Under what assumptions?" no longer says
  "Run it again above reproduces it" when it cannot. Results: a request that failed reads "<id>: could not be run again (<reason>);
  nothing was compared" and the head line separates "Ran again: ... reproduced" from "could not be run again". Options rows are
  also marked unavailable (investigate.rerun refuses them: "an options plan is rerun with the plan engine").
- Seen fixed: live sandbox `POST /api/lab/rerun/A2-timeofday%2Fe0001711` -> 409 "Not run again: this copy's lab record is a merged
  program record ..."; the registry was not written. The noise band page at 1100x700: button disabled, the sentence above.
- Tests: test_the_rerun_route_takes_an_evaluation_id_that_carries_its_team, test_a_rerun_on_a_read_only_record_is_refused_before_
  anything_is_evaluated_or_recorded (route 409, registry count unchanged, investigate.rerun raises), test_a_writable_record_offers_
  the_rerun; browser: zz_v13_fix9_lab_finding.spec.ts (disabled on read-only; a 405 says "could not be run again", never "Not
  everything reproduced"). All FAIL on HEAD's code (run on a `git archive HEAD` copy in scratchpad/w9lab/head and a HEAD build).

## 2. SERIOUS: options findings showed dollars labelled bp. REAL.
- Reproduced: cand-E2-spy-ironfly-6 served `ci_bp [7.24, 38.06]` (the session bootstrap of the DOLLAR vector, zeros of no-trade
  sessions included, so not even per trade), `mean_bp null`, cumulative `y_bp` ending 5475.05 (dollars).
- Root cause: lab_api._split_figures/_cumulative treated every vector as bp; an options row's vector is dollars per session
  (strata/lab/options.py), with no drift row (row 1 = row 0) and no cost-stress figures.
- Change (contract C-A): `unit_of`, `options_mean`; an options split now comes from the record's own backtest (`metrics.figures`):
  mean = average_pnl, ci = average_pnl_interval_95 (Student's t over trades), p_value (two-sided t, `p_kind`), win rate, profit
  factor, worst TRADE (`worst_kind: "trade"`), max_drawdown_dollars, net_total = net_usd, the evaluation's own period. All bp
  fields are null for it (the bogus bootstrap interval is gone). Every split also carries unit-free `unit/mean/ci/mean_2x/...`.
  Cumulative carries `unit` and `y` (`y_bp` only when bp). Page: every figure printed through `fig(x, unit)`; an options table of
  its own; one sentence that the record holds no drift, placebo or 2x/4x figure for an options plan; the "doubled costs" sentence
  appears only when a 2x figure exists; the per-year axis label follows the unit.
- Seen fixed (sandbox page): "+$30.42 per trade after costs over 180 trades, 95% interval +$11.82 to +$49.02. On validation it
  made +$21.99 per trade over 226 trades (interval +$6.15 to +$37.83)"; "it ended at +$5,475.05"; table Net over the part
  +$5,475.05 / +$4,969.94. Equal to the record's headline ($5,475.05, average $30.42).
- Tests: test_an_options_split_is_in_dollars_from_its_own_backtest_and_never_labelled_basis_points (FAILS on HEAD); browser spec.

## 3. A refused validation read "It was not taken to validation". REAL.
- Reproduced: cand-B2-spy-vwapband-touch, cand-C-spy-prevret-custom, cand-F-iwm-logit-1000 each have a validation registry row
  with status "failed" for the same spec hash (and access.jsonl "aborted").
- Change: `validation_state(reg, record)` -> ("ok"|"refused"|"none", reason); the reason is the protocol's sentence without the
  class name and the detail dict. Finding page: "Its validation was attempted and refused before it produced a figure: The custom
  signal 'b2_band_touch' changed its entries when bars after the decision were replaced: it reads the future." List rows carry the
  same (C-A, below). Test: test_a_validation_that_was_attempted_and_refused_is_said_with_its_reason (FAILS on HEAD).

## 4. "What would change it" contradicted the finding. REAL.
- Change: `NextSteps` (FindingView) for Inconclusive/Exploratory lists only lines the record's own server figures make true:
  dev trades < 100; this configuration's family-wise adjusted p (`search.family_wise_now.own_p`, what the class rule reads) at or
  above the level; placebo not run; not a plateau by the recorded/current rule; 2x figure <= 0; no validation. Otherwise: "The
  record's own figures do not show what would move it: the reasons above say what holds it in this class." Other classes unchanged.
- Seen: noise band (1,050 trades) now "passing the family-wise correction (this configuration's adjusted p is 0.24 ...)"; relvol
  pair (validated, 5/5, 2x +3.64) now the "do not show" sentence. Browser test: none specific (NOT done).

## 5. Custom signal window read "between 09:31 and 15:30". REAL.
- Change: words.ts customWords uses the signal's own `params.from/until` when numeric (and drops them from "other settings"),
  adding "(the signal's registered setting)". Seen: noise band "between 10:00 and 15:30 (the signal's registered setting)".
  No unit test (the frontend has no unit-test runner for words.ts); seen on the sandbox page only.

## 6. A merged repeat opened by its own address. REAL.
- Change: `finding_full.listed = {row, merged_into, also_recorded_as}` (from the same `listing` the list uses). Page:
  fam-A2-timeofday-a2-noise-band says "The list shows this finding as one row with cand-A2-qqq-noise-band (link): both record the
  same configuration ..."; a row's own page says "Also recorded as <links>". Browser spec checks the link.

## 7. 1100x700: options split table cut off Validation. REAL.
- Change: split tables are wrapped in `.dv-split-wrap`; their first column wraps (discover.css, rules added). Seen: table
  scrollWidth 1036 = clientWidth 1036 on ironfly-6, relvol pair, noise band, vol-break at 1100x700 (was 1059/1036).

## 8. Contract C-B: read_only_help. DONE.
- `Lab.read_only_help()` (investigate.py), served as `/api/lab/summary.read_only_help`: "This research record was put together
  from several research teams' own records, so it can be read here but nothing new can be added to it. To ask questions of your
  own, quit Strata, then move the folder <the lab folder's real path> aside (for example rename it to lab-night) and start Strata
  again: it then starts an empty record of your own, and the findings listed here are no longer shown." null when writable.
  `read_only` (the reason) is unchanged. Test: test_the_summary_says_what_the_owner_can_do_about_a_read_only_record (FAILS on HEAD).

## Contract C-A, list rows (for w9discover)
Each row of /api/lab/findings now also carries `unit`, `dev_mean`, `val_mean` (per trade, in `unit`; val_mean null without a
validation evaluation), `dev_trades`, `val_trades` (filled from the record for options rows), `validation`, `validation_reason`.
Sandbox: cand-E2-spy-ironfly-6 usd 30.42 / 21.99, 180/226, ok; cand-E2-spy-ironfly-3, cand-E1-qqq-0dte-follow, cand-E1-spy-0dte-follow
usd, ok; the three refused ones bp, refused, with the reason. Test: test_every_list_row_carries_its_unit_... (FAILS on HEAD).
NOTE: `reversed_in_validation` now reads dev_mean/val_mean, so the two options rows whose validation went the other way
(cand-E1-qqq-0dte-follow +$5.58 -> -$20.65, cand-E1-spy-0dte-follow +$15.86 -> -$22.06) are now marked reversed and listed after
every row that kept its sign (before, null bp means hid it). The finding page's "reversed in validation" mark follows the same rule.
The list's order changes for these two rows; nothing else in the merge key or order changed.

## Back link (helps w9discover's item 4)
FindingView's "Everything the lab has tried" link now goes to `/discover` + the search the list stored in sessionStorage
("strata.discover.list", written by Discover.tsx's `remember`), so the link, like Back, returns to the filtered list and place.

## Tests run
- backend/tests/test_v13_fix9_lab_units.py: 7 passed; the same file on a `git archive HEAD` copy: 7 failed (all seven).
- Related files: test_v13_lab_app_api, test_v13_fix7_lab_r2, test_v13_lab_page_routes, test_v13_fix4_lab_record,
  test_v13_fix4_lab_rank13, test_v13_fix4_lab_custom_validation, test_v13_fix3_lab_merge, test_v13_fix3_lab_protocol,
  test_v13_lab_app_investigation: 76 passed.
- `import strata.api.app`: OK. `pnpm typecheck`: OK.
- Browser (scratch build, E2E_PORT 8865, PW_CHANNEL=chrome, --output in scratch): zz_v13_discover.spec.ts (8, w9discover's file,
  not edited by me) + zz_v13_fix9_lab_finding.spec.ts (2): 10 passed. My 2 fail on a HEAD build. One earlier run of the Back test
  failed only with "browserContext.close: ENOENT ... test-results/.playwright-artifacts-0/traces" (another engineer's run sharing
  frontend/test-results); with --output in scratch it passed.

## Stored results affected
None. No figure, trade or count of a stored result changed: the lab record is read, never rewritten; the options figures are the
record's own. No entry for backend/strata/plan/affected.py.

## NOT done
- No browser test for NextSteps (item 4) or the custom-signal window (item 5): seen on the sandbox page only.
- The options finding page still shows the record's `execution_assumptions` (share-rule fills and bp costs) as written: it is the
  record's text (LEAD "Not tonight": the record's own stale texts); not changed.
- The Ask assistant's lab tools (tools.py, not mine) still describe options figures as they did; not looked at.
- D16 (pair leg ids without team prefix), D17 (headings), D5, D7, D9, D13: not in my list.

## PATCHES FOR OTHERS
None needed. (w9discover: the C-A row fields and C-B `read_only_help` are served as described above.)
