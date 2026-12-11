# w4-lab (fix round 4): the Discover page, findings, the research record

Sandbox: `$S/sandbox/lab-w4f4` (mk_sandbox.sh --with-library), with `$S/lab_final/registry` copied (cp -R) to `<data>/lab`; the
original was not modified. Server I started: port 8863, `STRATA_FRONTEND_DIST=$S/dist/w4lab` (scratch build; never the repo's
dist). Page text checked with `$S/w4lab_text.mjs` / `$S/w4lab_body.mjs` (Playwright, system Chrome), screenshots in `$S/shots/w4lab/`.

Files changed (all mine): backend/strata/api/lab_api.py, backend/strata/lab/strategy.py, backend/strata/lab/robust.py,
frontend/src/pages/v13/Discover.tsx, frontend/src/pages/v13/discover/{FindingView.tsx,api.ts,words.ts}, docs/LAB.md,
backend/tests/test_v13_lab_app_api.py (2 assertions updated to the lab tools' corrected counts + 1 new test),
new backend/tests/test_v13_fix4_lab_record.py (10 tests).

## The real research record (brief items a-e)

(a) Summary count. Was: 180 families, 26 candidates, 22 validated. Root cause: `summary` counted every family name in the
registry (`reg.families()`), which in the merged record includes the 10 families of `registry_live_repo_code_SUPERSEDED`
(a superseded copy of E2's registry, kept for the record) and two one-evaluation harness checks (`smoke`,
`E2-options-structures/probe-straddle`). Decision: a hypothesis family = a family with a written finding, or one in an
investigation not yet concluded. Not counted (listed with reason in `families_not_counted`): families whose every row comes from a
source named SUPERSEDED, and families with no finding and no open investigation. Configurations (18,944 distinct) and rows (20,230)
still count everything (every configuration tried counts against the search); candidates/validated leave out the superseded
copy's. Now: 168 families (180 names), 18,944 configurations, 20,230 rows, 24 candidates (26 recorded), 20 evaluated on validation,
no holdout. The page states what is and is not counted (`dv-count-note`). Tests: `test_the_summary_counts_hypothesis_families_not_superseded_copies_or_harness_checks`.

(b) 130 custom-signal findings had no map. Root cause: `strategy.normalise` raises "no custom signal X is registered" when the
team's signal function is not registered in this process; `robust.heatmap`, `robust.stability` and the route's one-axis map all
call `normalise`, so they failed. Reading recorded rows does not need the function. Change: `normalise(spec, require_registered=False)`
lays a custom spec out for hashing (evaluation still refuses it); robust.py and lab_api use it. Measured on the record: 117 of the 130
custom-signal findings now get a real map; the other 13 are configurations outside every recorded grid. Every finding without a map
now says why (`charts.heatmap_missing` -> `dv-no-map`): options plan (24), configuration not in a recorded grid (7), custom signal
not in a recorded grid (13), single configuration. Tests: `test_the_neighbourhood_rule_reads_a_custom_signals_recorded_rows_without_its_function`,
`test_a_custom_signal_finding_gets_its_neighbourhood_map_and_the_rule_applied_by_the_server`, `test_a_finding_without_a_map_says_why`
(the first two fail with the old normalise: checked by patching it back, 3 errors with SpecError).

(c) Market-neutral pairs (7 findings, reasons[0] starts "OFFICER JUDGMENT: Market-neutral pair"). List row: "figures shown are one
leg" in the class column, the pair's own development figure beside the leg's ("the pair itself: development +4.6 bp per trade over
194 trades · one leg: development −9.9 bp ..."). Finding page: a banner before the answer with the pair's own figures from
`sensitivity.pair_*` (development mean, interval, p, 2x/4x costs, placebo p) and "the record holds no validation figure of the pair in
this form; the reasons give it in words" (true: no pair_validation field); the answer says "the one leg made"; the splits, years,
cumulative, costs and plateau sections start with "Figures shown are one leg ...". Tests: `test_a_market_neutral_pair_finding_says_its_figures_are_one_leg_and_carries_the_pairs_own`,
`test_the_findings_list_marks_a_pair_row_as_one_leg`.

(d) "corrected stability is None" for the QQQ noise band (`cand-A2-qqq-noise-band`). Cause: the final officer's reclassification ran
in a process where the A2 team's custom signal `a2_band` was not registered; the record says
`stability_corrected: {stable: null, reason: "neighbourhood rule not applied: no custom signal 'a2_band' is registered"}`. Same
root cause as (b). With the fix, `robust.stability` on the same recorded rows gives stable=True, 80% of 10 neighbours positive, own
1.15x their median (identical to the team's figure). The record is not rewritten; the route returns `charts.stability_now` and the
page shows both ("The record's corrected check says ...; applied here to the same recorded rows, the protocol's rule gives a
plateau: 80% of 10 neighbours positive, 1.15 times their median"). Findings with a team's own neighbourhood rule (F-ml, 11) are
labelled as the team's rule, with the reason the protocol's rule could not be applied.

(e) Exploratory/Inconclusive: the summary now ends "No finding is waiting for a holdout evaluation." The holdout section of every
non-Promising finding says "This finding is <class>, so it is not waiting for a holdout evaluation: the holdout is offered only for
one that is Promising but unvalidated (it passed validation)". The route's `holdout.available` is false for all 190 (unchanged
gate). The list's top Inconclusive was a 6-trade family (+71.8 bp over 6 trades); within a class, rows under the protocol's 100
development trades and rows whose validation reversed sign now come after the rest, and the lede says so.

Also: a merged record has no session calendars, so every Period read "—" (and "On development (—)"). The split's bounds from the
protocol now stand in, labelled "(the split's bounds)". Test: `test_a_merged_record_without_calendars_shows_the_splits_bounds_as_its_period_and_says_so`.
docs/LAB.md: what the summary counts, the new route fields, the custom-signal layout, the noise-band explanation, and where the
record (scratch `lab_final/registry`) and the report (`docs/v13_evidence/lab/RESEARCH_REPORT.md`) are; the page links neither.

## TRIAGE rank 12 (A12) and ALL_ISSUES 85-101 (discover page group)

- 85, 86, 92 (fill price and costs hidden): the execution assumptions now sit under the headline (`dv-execution`) with a sentence
  stating fills are at recorded bar prices (open, stop/target level, last close), not bid/ask, so the per-side cost is the whole
  allowance for spread, commission and slippage. FIXED (wording only; no test beyond typecheck; seen on the page).
- 87, 89 (two counts / SPA on one page; 2,903 vs 2,960): the record's counts are as written at the time; the reviewer's paragraph is
  text written at its time. The page now says "When this finding was written its family had tried N ...", adds "The registry now holds
  M ... (the headline counts the registry as it is now)" when they differ (route field `search`), and labels the review as written at
  the time with the counts it was shown. Test: `test_a_finding_states_the_registrys_counts_now_beside_the_ones_it_recorded`. FIXED
  (explained, not unified: the record is immutable and both figures are true at their time).
- 88, 97 (sign-reversed idea ranked first under "Strongest evidence first"): lede rewritten (grouped by class in the protocol's
  order; Inconclusive = lacks evidence, Rejected = failed a test) and within a class reversed-validation and thin rows go last
  (`orderFindings`). Not moved across classes: the class is the protocol's verdict. FIXED (page; no JS unit test runner for pages).
- 90, 97 (duplicate rows): a row whose hypothesis appears more than once shows "Same hypothesis as another row; this row's
  configuration: <rule in words> (finding <id>, <symbol>)". FIXED.
- 91 (title claims more than the tested rule): the h1 is the family's pre-registered hypothesis; a line under it now says so and
  points to "The rule". FIXED (wording; the record's hypothesis text is not rewritten).
- 93 ("— of its —" plateau with an options excuse): single configuration -> "A single configuration was tested: there are no
  neighbours ..."; the options excuse is used only for options plans. FIXED.
- 94 (drawdown unit): rows now read "Deepest fall from a peak (sum of per-trade bp, not % of an account)" and "Worst day (bp of the
  amount traded)". Linking the worst day to a trade: NOT done (the lab stores per-session vectors, no trade list).
- 95 ("findings above" when there are none): conditional. FIXED.
- 96, 98 (/discover/not-a-real-finding raw error page): already fixed by the shell engineer (catch-all + errorElement in main.tsx);
  seen: "There is no page here." The finding route's 404 said "lab_findings lists them" (a tool name): now "There is no finding
  'x' in the lab's record." Test: `test_an_unknown_finding_is_a_404_in_plain_words_without_a_tool_name`. FIXED.
- 99 (CLI command with a temp path): moved into a closed "For developers" details, with a note that the folder may not exist;
  "Run it again" named as the way to reproduce. FIXED.
- 100 ("1 configurations", title cut mid-word): plural() everywhere in the list and the search sentence; list titles from the route
  are cut at a word boundary with an ellipsis (`short_title`, 200 chars). Test: `test_list_titles_are_cut_at_a_word_boundary_with_an_ellipsis`. FIXED.
- 101 (Tools menu stays open): not my file (Shell). LEFT.
- A12 "lab links the assistant gives are dead": already fixed in lab/tools.py (`_page_of` returns /discover?finding=) by its owner.
- Also fixed while checking: "[object Object]" in the map's "Held fixed" (stop dicts now written as "0.15 × the average true range
  of 14 days"), custom signal axes named "signal parameter L" instead of "entry.params.L", reasons joined as ".;" and wrapped in
  parentheses.

## Tests run

- `tests/test_v13_lab_app_api.py tests/test_v13_lab_page_routes.py tests/test_v13_lab_registry.py tests/test_v13_fix4_lab_custom_validation.py
  tests/test_v13_fix3_lab_merge.py tests/test_v13_fix3_lab_protocol.py tests/test_v13_fix4_lab_record.py tests/test_v13_lab_execution.py`:
  101 passed before my last 3 additions, 104 passed in the final run (06:40); also `test_v13_lab_app_api.py + test_v13_fix4_lab_record.py`: 17 passed, and
  `test_v13_fix4_lab_record.py` alone: 10 passed.
- Two failures in test_v13_lab_app_api.py were caused by another engineer's correct change to lab/tools.py (`trials_program` is now
  distinct configurations, plus `rows_program`); I updated the two assertions to the corrected meaning.
- `pnpm typecheck`: clean. `python -c "import strata.api.app"`: ok. e2e/zz_v13_discover.spec.ts not run (it asserts "412
  configurations" in the summary; I kept that wording so it still matches).

## NOT done

- Item 94's link from the worst day to a trade (no trade list in the lab's record).
- Item 101 (Shell's Tools menu).
- The 13 custom-signal findings and 7 share findings outside every recorded grid still have no map (they say why).
- The pair's own validation figures are only in the reasons text (the record has no structured pair validation field).
- e2e browser suite not run.

## PATCHES FOR OTHERS

None required. Optional, for lab/tools.py's owner (the assistant's list still cuts titles mid-word at 160 characters):
file backend/strata/lab/tools.py, old `"title": str(d.get("hypothesis", ""))[:160],` new
`"title": __import__("strata.api.lab_api", fromlist=["short_title"]).short_title(d.get("hypothesis"), 160),` (or move `short_title`
into lab/tools.py and import it from lab_api).
