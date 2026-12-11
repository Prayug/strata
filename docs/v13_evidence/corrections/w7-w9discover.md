# w9discover: the Discover list (final walk, 11 Dec, 10:11-10:21 PST)

Files edited: frontend/src/pages/v13/Discover.tsx, frontend/src/pages/v13/discover/discover.css (rules ADDED at the end:
.dv-read-only, .dv-notes-key ...), frontend/e2e/zz_v13_discover.spec.ts (four tests APPENDED, nothing existing changed).
InvestigationView.tsx: not changed (no finding concerned it). api.ts read only (w9lab had already added the C-A/C-B types; Discover.tsx
keeps local intersection types `Row`/`Sum`, compatible with them).

Sandbox: cp -Rc final-verify -> sandbox/w9discover, server on :8866 (STRATA_NO_DOTENV=1 STRATA_OFFLINE=1 STRATA_SECRET_STORE=file,
STRATA_FRONTEND_DIST=$S/dist/w9discover, scratch build with vite --outDir). Restarted once after w9lab's lab_api edits; stopped at the end.
Driver: $S/w9d_back.mjs and $S/w9d_back2.mjs (1100x700, system Chrome). Screenshots: $S/shots/w9discover/.

## 1. Read-only said only under 177 rows, in jargon, while the section invited a question (D4) - REAL, FIXED
Reproduced: on the sandbox, the only mention was the box note "Nothing can be investigated here: this copy's lab record is a merged
program record ...", after every row; the lede said "Describe an idea ... within 8 families ...".
Cause: Discover.tsx printed `read_only` only inside Investigate; the lede and the closing line were unconditional.
Change: ReadOnlyTop right under the summary sentence: "Read only." + the server's `read_only_help` (C-B; w9lab's text names the folder,
says to quit Strata first and that the findings are then no longer listed). Fallback when a server has no `read_only_help`: the same
step in words from docs/V13_REPORT.md. At the box: "Nothing can be investigated on this record." + the same help; the lede becomes
"Not on this record: it can be read but not added to (what you can do is below the box)."; the "Every configuration it tries is
recorded..." line and the example placeholder are not printed while read-only. The server's jargon reason is shown only when it gives
no help text.
Test: "a record that can only be read says so at the top in plain words, and the question box does not invite a question" - FAILED on
a build of the committed Discover.tsx (dv-read-only-top not found), passes now.
Seen fixed: sandbox page text: the note follows the summary, before the list; the investigate section shows no invitation.

## 2. Validated options candidates listed "not validated"; figures without their own unit (D3, Discover half of D2) - REAL, FIXED
Reproduced: /api/lab/findings row cand-E2-spy-ironfly-6 had val_trades 226, val_mean_bp null -> rowWords printed "not validated".
Cause: rowWords read only `*_mean_bp` and called every row without val_mean_bp unvalidated.
Change: rowWords prints from C-A: `unit` ("usd" -> "+$30.42 per trade", "bp" -> "+3.4 bp per trade"), `dev_mean`/`val_mean`, `validation`
("ok" / "refused" -> "validation refused: <validation_reason>" / "none" -> "not validated"). The interval is printed only for a bp row. A
server without the C-A fields: the old *_bp fields, and a validation trade count alone gives "validated over N trades (its per-trade
figure is on the finding's page)", never "not validated". The page derives nothing; it prints the server's numbers.
Test: "each row prints its figures in the unit the server gives; ..." - FAILED on the committed build, passes now.
Seen fixed (sandbox, w9lab's server side live): ironfly-6 "development +$30.42 per trade over 180 trades; validation +$21.99 per trade
over 226"; E1 QQQ follow "+$5.58 ... ; validation -$20.65 per trade over 145"; B2 vwapband, C prevret, F logit: "validation refused:
The custom signal '...' changed its entries when bars after the decision were replaced: it reads the future". "not validated" rows:
156 of 177 = the server's 156 rows with validation "none" (18 ok, 3 refused).

## 3. The list never says the figures are simulated, bp undefined (D13) - REAL, FIXED
Change: one line under the summary (dv-units-note): simulated trades on recorded prices, after costs, nothing traded; bp per trade in
hundredths of a percent of what the trade put on, 1 bp = $1 on $10,000; and, only when a row has unit "usd", that options findings are in
dollars per trade. Covered by the test of item 2 (failed before, passes).

## 4. Back from a finding loses class filter, search and place (D9) - REAL, FIXED
Reproduced by reading the code: filter and search were component state, nothing kept the scroll of #main.
Change: filter and search live in the address (?class=, ?q=, replace navigation, an unknown class ignored); clicking a row stores
{search, scrollTop of #main} in sessionStorage "strata.discover.list"; the list gives the place back once when it mounts with the same
search. w9lab's FindingView back link already reads that key, so both the browser's Back and "← Everything the lab has tried" work.
Test: "Back from a finding keeps the class filter, the search and the place in the list" - FAILED on the committed build, passes now.
Seen fixed (sandbox, 1100x700): Inconclusive + "QQQ" (18 rows), scrolled to 2284, opened a finding; Back -> same address, filter and
search kept, scrollTop 2284, the clicked row visible; the same through the page's back link.

## 5. The teams' notes shown as written, unexplained (D7) - REAL, FIXED (key only; the record is not rewritten)
Change: above the list, "On a research team's finding, the reason given first is that team's or its reviewers' own note, shown as
written." and a closed <details> "What the terms in these notes mean" listing only terms that occur in the rows' reasons: harness, first
officer / OFFICER JUDGMENT, skeptic, PROVISIONAL, SPA / reality check, BH, placebo, registry, H1-H5/M1/E1 (review item numbers), file
names ending in .md. Sources: docs/LAB.md (lines 3, 6, 19, 20, 124), docs/v13_evidence/lab/RESEARCH_REPORT.md (sections 1, 7, 9, 10:
"the first officer's merge", "raised ... above the harness's class by judgment", "Skeptic's strongest objection", H/M list, "defect E1
of review/engine/REVIEW.md"); fixes/ and review/ do not exist in the repository. Not defined (not certain from those sources):
deflated Sharpe/DSR, spend_holdout, check_custom. (docs/RESEARCH_REPORT.md does not exist at that path; the report is under
docs/v13_evidence/lab/.)
Test: "the teams' notes are shown as written, with a key to only the terms that occur in them" - FAILED on the committed build, passes.
Seen fixed: sandbox key lists the ten terms above; rows still carry the notes verbatim.

## Tests run
- e2e/zz_v13_discover.spec.ts on the final scratch build (E2E_DIST=$S/dist/w9discover, PW_CHANNEL=chrome, --output $S/w9d_pw_out):
  8 passed. On a build of the committed Discover.tsx + discover.css ($S/dist/w9discover-head): 4 original passed, my 4 new FAILED.
- e2e/zz_v13_shell.spec.ts and e2e/zz_w6_frontend.spec.ts (touch /discover): 9 passed. One run of test 8 failed with ENOENT on
  frontend/test-results/... trace files (another engineer's concurrent Playwright run shares that folder); rerun with --output: passed.
- pnpm typecheck: 0 errors. backend `import strata.api.app`: ok.

## Stored results affected
None: the page prints the server's figures; no figure, trade or count of a stored result changes.

## NOT done
- D5 (V13_REPORT names "SPY/QQQ relative-volume pair", "QQQ noise band" that no row is titled): not under my key.
- The minus sign: dollar figures print "-$20.65" (format.ts moneySigned, hyphen) beside bp figures with "−". Left as the shared helper does it.

## PATCHES FOR OTHERS
None needed. (FindingView's back link already reads sessionStorage key "strata.discover.list" with `search`; keep that key in sync.)

## Browser tests affected
frontend/e2e/zz_v13_discover.spec.ts: four tests appended (lines ~85-168), existing tests untouched and passing.
