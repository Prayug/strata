# w5-lab (fix round, second pass): the Discover page, findings, investigations, the research record

Sandboxes: `$S/sandbox/lab-w5` (mk_sandbox.sh --with-library, `$S/lab_final/registry` copied to `<data>/lab`) and `$S/sandbox/lab-w5u`
(a copy of the users' r1 lab folder `$S/sandbox/users/lab`, copied with cp -R; the original was only read). Servers I started:
127.0.0.1:8857 and :8859 with `STRATA_FRONTEND_DIST=$S/dist/w5lab`; both stopped at the end. Scratch build: `$S/w5fe` (a copy of
frontend/ with the Result.tsx patch below applied ONLY there), built with `vite build --outDir $S/dist/w5lab`. Never the repo's dist.
Pages driven with `$S/drive.mjs` (steps `$S/w5lab_steps*.json`), screenshots `$S/shots/w5lab/`.

Files changed (all mine): backend/strata/api/lab_api.py, frontend/src/pages/v13/Discover.tsx,
frontend/src/pages/v13/discover/{api.ts,FindingView.tsx,InvestigationView.tsx}, docs/LAB.md, backend/tests/test_v13_lab_app_api.py
(+1 test), new backend/tests/test_v13_fix4_lab_rank13.py (6 tests).

## Patches from the first pass addressed to my files
- w4-tools13 patch 1 (test_v13_lab_app_api.py lines 38 and 50, `rows_program` beside `trials_program`): already in the file
  (applied by the first-pass lab engineer); checked against the file as it is: identical. Nothing else in any w4-*.md is addressed to a
  file of mine.

## Triage rank 13 (A12) and ALL_ISSUES items

1. Sign-reversed finding ranked above ones that kept their sign (#88, #97). Was: the page's `orderFindings` demoted a reversed row only
   inside its class, so an Inconclusive +29.4/-14.3 bp row sat above every Rejected row that kept its sign. Root cause: ordering lived in
   the page and only within class. Change: `lab_api.listing` orders the list on the server: every row with `reversed_in_validation`
   (dev mean x validation mean < 0) after every other, then class (protocol order), then rows under P.MIN_TRADES development trades,
   then the leaderboard's order; the page no longer reorders (orderFindings removed). The row's first line starts "Reversed in
   validation:"; the finding page's first line (kicker) reads "<class> · reversed in validation" (`reversed_in_validation` on
   GET /findings/{id}). Test: `test_a_finding_reversed_in_validation_is_never_ranked_above_one_that_kept_its_sign`. Seen: on the real
   record the 9 reversed rows are rows 169-177 of 177 with no non-reversed row after the first; /discover?finding=cand-A1-qqq-hv-fade
   shows "REJECTED · REVERSED IN VALIDATION · A1-HV-FADE".
2. Duplicate rows (#90). Was: labelled "Same hypothesis as another row". Root cause: the merged record holds a candidate's finding
   (`cand-...`) and its family's finding (`fam-...`) for the same configuration. First keyed on evaluation ids: 11 pairs; the relvol pair
   has two development evaluation ids of the same spec with identical figures, so the key is (family, spec hash on each split, class,
   dev/val/holdout trades and means). Change: such rows are one, the others in `also_recorded_as`; the row says "The same configuration
   and figures are also recorded as <id> (one row here)". `total` counts rows, `total_recorded` files; summary `findings`/`by_class`
   count rows, `findings_recorded` files, and the count note says so. Real record: 190 files -> 177 rows (13 cand/fam pairs; classes
   agree in every pair). Test: `test_findings_recording_the_same_configuration_and_figures_are_one_row_naming_the_other`.
3. One source for family / program counts and the family-wise figure (#87, #89). Was: list rows carried the counts the finding recorded
   when written (e.g. 154, 2,824) beside a headline from the registry now (2,903); the page called `evidence.family_p` "Hansen's SPA"
   though since merge H4 it is the configuration's own adjusted p. Change: list rows' `trials_family`/`trials_program` are the registry's
   distinct configurations now (record's kept as `*_when_written`); GET /findings/{id} adds `search.family_wise_now` = stats.family_test
   over the family's development rows now (SPA, RC, own adjusted p, evaluations); the page leads with those and adds the as-written
   figures only when they differ, labelled as what the reasons and review quote. `evidence.family_p` is now called "the family-wise
   p-value it recorded" (its meaning changed with H4 and a record does not say which). Investigations: `evaluations` (budget rows) and
   `configurations` (distinct spec hashes) on both routes; the page says "Used 3 evaluations of the 4,000 allowed (1 distinct
   configuration: ...)" and "1 configuration (3 evaluations)" instead of "2 configurations" for one. Cross-check: on cand-A1-qqq-hv-fade
   the recomputation reproduces the record exactly (SPA 0.267, RC 0.0315, own 0.275, 163 evaluations). Tests:
   `test_list_rows_count_the_registry_now_and_keep_what_the_finding_recorded_as_written_then`,
   `test_a_finding_carries_the_family_wise_figure_over_the_registry_now_beside_its_counts`,
   `test_an_investigation_counts_its_evaluations_and_its_distinct_configurations_apart`. Seen on a1-orb-gap (users' record): "The
   registry holds 147 distinct configurations ... 2,903 ... Over the family's 154 development evaluations ... SPA 0.17, own 0.54 ...
   When this finding was written its family had tried 154 configurations and the whole program 2,824, the family-wise SPA figure was
   0.17: the reasons and the review on this page quote those figures, as they stood then". Cost: largest family 4.2 s first time, memoised.
4. /r/<lab id> (#189, A12). New route GET /api/lab/page-of/{id}: finding -> /discover?finding=, investigation -> /discover?investigation=,
   evaluation id -> the finding recording it; else 404. Hook `useLabPageOf` in discover/api.ts. The redirect itself needs Result.tsx
   (not mine): patch below. Test: `test_a_lab_id_says_where_its_page_is_and_an_unknown_id_is_a_404`. Seen (scratch build with the
   patch): /r/cand-A2-qqq-noise-band -> /discover?finding=cand-A2-qqq-noise-band; /r/e0002960 -> /discover?finding=i20261211-de27c8-orb15-plain;
   /r/i20261211-de27c8 -> /discover?investigation=i20261211-de27c8; /r/0123456789ab still "There is no saved result".
5. Also: "1 configurations" in the investigation's family rows (plural), route test `test_a_route_reads_the_merged_and_reordered_list`
   (limit applied after merge and order).

Rejected / not mine: #107, #109, #115, #139 are the Knowledge base page (/findings), not the Discover page or its files. #58/#174
(trial count across ordinary backtests) is a feature request outside the lab (as the tools engineer judged). #101 Shell menu.

## Tests run
- backend: test_v13_lab_app_api, test_v13_lab_page_routes, test_v13_lab_registry, test_v13_fix4_lab_custom_validation,
  test_v13_fix3_lab_merge, test_v13_fix3_lab_protocol, test_v13_fix4_lab_record, test_v13_lab_execution, test_v13_fix4_lab_rank13:
  111 passed (07:02). The new tests fail on the old code (listing / page_of / _evaluated / family_wise_now did not exist; the old route
  returned total 4 for the 3-row fixture).
- `python -c "import strata.api.app"` ok; `pnpm typecheck` clean (07:02; an error in Shell.tsx seen at 06:52 was another engineer's
  edit in progress and was gone at 06:55).
- e2e/zz_v13_discover.spec.ts against $S/dist/w5lab (PW_CHANNEL=chrome, E2E_PORT=8861): 4 passed.

## NOT done
- The assistant's tool (lab/tools.py, not mine) still lists 190 rows in class/dev order with as-written counts: patch 2 below.
- #94's worst-day-to-trade link, the 13+7 findings outside every recorded grid (unchanged from the first pass).
- The record's own text (reasons, review) still quotes the counts and SPA of its time: labelled, not rewritten (the record is immutable).

## PATCHES FOR OTHERS
1. frontend/src/pages/v12/Result.tsx (owner: result page) — /r/<lab id> opens its lab page. Exact diff in `$S/w5_Result.patch`:
   old `import { Link, useParams } from "react-router-dom";` new `import { Link, Navigate, useParams } from "react-router-dom";`
   after `import FuturesResult from "@/pages/v13/FuturesResult";` add `import { useLabPageOf } from "@/pages/v13/discover/api";`
   old:
   ```
     const missing = r.isError && r.error instanceof ApiError && (r.error.status === 404 || r.error.status === 422);
     return (
       <Page testid="result">
         {missing && (
   ```
   new:
   ```
     const missing = r.isError && r.error instanceof ApiError && (r.error.status === 404 || r.error.status === 422);
     // a lab id (a finding, an investigation, an evaluation) is not a result id: its page is under /discover (users r1 A12)
     const lab = useLabPageOf(id, missing);
     if (missing && lab.data) return <Navigate replace to={lab.data} />;
     return (
       <Page testid="result">
         {missing && !lab.isFetching && (
   ```
   Built and driven in the scratch copy only (results above). No e2e spec asserts result-missing.
2. backend/strata/lab/tools.py (owner: tools13), optional, so the assistant's list never ranks a reversed finding above one that kept
   its sign: old `    out.sort(key=lambda x: (order.get(x["class"], 99), -(x["dev_mean_bp"] or -1e9)))`
   new `    out.sort(key=lambda x: ((x["dev_mean_bp"] or 0) * (x["val_mean_bp"] or 0) < 0, order.get(x["class"], 99), -(x["dev_mean_bp"] or -1e9)))`
   (lab_api.listing sorts again with a stable sort, so the page is unaffected either way).

## Browser tests affected
- frontend/e2e/zz_v13_discover.spec.ts (Discover list and finding page): run, 4 passed on the scratch build. No other spec references
  the Discover testids changed or the result-missing text.
