# w7-lab: Discover page, api/lab_api.py, lab/** (except tools.py, guide.py), docs/LAB.md, 2026-12-11 08:22-08:37

Sandbox: data copied from sandbox/users2 into $S/w7lab/data, backend copied into $S/w7lab/backend, scratch build in
$S/dist/w7-lab, server on :8871 (stopped). Page checks in Chrome via Playwright ($S/w7lab_probe*.mjs, $S/drive.mjs).

## A15. Discover findings: wrong rule descriptions, broken chart dates. REAL, fixed (three parts)
1. Chart dates. Reproduced: `finding_full(cand-D-relvol-pair)` gave development `x_kind: "date"` but validation
   `x_kind: "session_index"` with x = [0, 1, 3, ...]; TimeSeries reads numbers as Unix seconds ("31 Dec 1969"). Root cause: a
   record merged from a team's registry has no `<lab>/calendars/<fp>-validation.json`. Fix: `Lab.calendar` (lab/investigate.py)
   falls back to the lab data cache of the same fingerprint (`<data>/cache/lab/<fp>/calendar.npz`) through `protocol.split_mask`
   (embargo included); `_split_figures` (api/lab_api.py) uses dates only when their count equals the vector's length. Page:
   only dated series are drawn (x label "Session date"); an undated one is said in words with its server end value
   (`dv-cumulative-undated`). Seen fixed: validation now `x_kind "date"`, 748 dates from 2022-01-10 (= vector length 748); the
   chart in Chrome shows 2016..Jul 2024 on the axis ($S/w7lab/cumulative.png). The leg's validation period now reads
   "10 Jan 2022 to 31 Dec 2024" (its sessions, after the embargo) instead of "3 Jan 2022 ... (the split's bounds)".
2. Rule words. Root cause: for entry type "custom" the registered signal returns entry minute AND side
   (strategy.signals), but words.ts wrote the spec's `direction` ("Buy SPY on a custom signal"). Fix: `customWords` describes it
   from the registered configuration: signal name, symbol, compared-with symbol, follow/fade (params.mode), threshold, other
   settings, "the signal decides each session's entry minute and the side of the trade (long or short)". A pair finding's rule
   paragraph (`dv-pair-rule`) names the pair's two symbols and both legs' evaluation ids, then the shown leg's rule. Seen in Chrome:
   "A market-neutral pair of SPY and QQQ: two registered legs ... (the legs' evaluations e0007056 and e0007057). The leg whose
   figures are in the sections below: A research team's own signal (“d_relvol”) on SPY, compared with QQQ; following the move
   (mode follow); threshold 20; other settings V 1.25, n 30. ..."
3. Pair figures as the main table. New `PairTable` (`dv-pair-table`) first in "How did it do on each part of the history?" from
   the server's `pair` (record's sensitivity.pair_*): trades 194, +4.64 bp, +2.16 to +7.05, p below 0.001, placebo, 2x/4x, win,
   worst day, deepest fall; it says the record holds no validation figure of the pair in this form. The leg table follows with a
   "One leg, not the pair." caption (`dv-leg-caption`). The answer paragraph gives the pair's development figure before the
   leg's. "the reasons above" (they are below) corrected to "below" in three places.
Test: none automated for the page words (no frontend unit tests in this tree; browser specs are not mine tonight). Backend test
`test_a_split_without_a_stored_calendar_takes_its_dates_from_the_lab_data_cache_with_the_embargo` fails without the fix (seen).

## A16. Refused investigation shown as "not concluded yet". REAL, fixed
Reproduced with st.py on the copy: `lab {"action":"run_family", investigation i20261211-cd40f9 ...}` →
`refused: "This is a merged program record ... it is read, not written"` (registry._append), while `lab_start` had written the
start event, so the page showed "Not concluded yet" and nothing recorded the refusal.
Fix: `Lab.read_only()` (reason when `<lab>/program.json` exists). `run_family` checks it first, before any calculation, appends a
chained `refused` event to the investigation's own record with the pre-registration (hypothesis, mechanism, refutation, base,
grid) and reason, rewrites state.json (`refused` list), and refuses. Routes: `/investigations/{id}` → `refused` {reason, time,
families} and `read_only`; an older investigation with no family and no conclusion on a read-only record is reported refused with
that reason; `/investigations` rows → `refused`; `/summary` → `read_only`. Page: "Refused: <reason>. Nothing was evaluated, so
there are no figures." (`dv-inv-refused`), each refused family's pre-registration listed (`dv-inv-preregistered`); list row says
"refused: <reason>" (`dv-investigation-refused`); the question box is disabled with "Nothing can be investigated here: <reason>"
(`dv-ask-read-only`). Seen in Chrome on :8871: box disabled true, the row and the investigation page say refused.
The owner's real data/lab has no program.json (checked with ls only), so the box stays enabled there.
Tests (all fail without the fix, seen by running them against HEAD's investigate.py/lab_api.py in the scratch copy):
`test_an_investigation_on_a_merged_record_with_no_family_is_reported_refused_not_pending`,
`test_a_family_asked_for_on_a_merged_record_is_refused_before_any_calculation_and_recorded_with_its_preregistration`,
`test_a_writable_record_is_not_read_only_and_nothing_is_called_refused`.

## C1. Discover slow. REAL, fixed (server side; the page already rendered the summary independently and fetched one finding)
Measured on the copy: finding_full 14.6 s cold / 1.8 s warm, summary 0.36 s, listing 0.30 s per request (quiet machine).
Fix: `/summary`, `/findings`, `/findings/{id}` are kept per `stamp(lab)` (size + mtime_ns of registry/candidates/access/grids/
program.json, every findings file, every investigation's events.jsonl, every calendar); any write recalculates. Seen: second
request summary 0.002 s, findings 0.003 s (first 0.67 s). Test
`test_the_summary_and_the_list_are_calculated_once_per_state_of_the_lab_files` fails without the fix (seen).

## D10 (Discover parts listed by the lead). REAL, fixed in words
- "— times their median": the plateau sentence now writes the ratio to three decimals with the own result and the median in bp,
  says in words when no multiple can be formed (missing ratio, or a median at or below zero: "−9.94 over −4.14" was "2.401
  times"), and states the whole rule (own result above zero, at least 2 neighbours, 60% positive, at most 2 times). Seen in Chrome.
- One p-value everywhere: the list truncated reasons' p to 3 decimals (0.0789 → 0.078) while the finding page rounds with pval
  (0.079); the list now uses pval too.
- Ordering of Rejected and Inconclusive: a sentence under the list explains the protocol's fixed test order (leaderboard.classify).
NOT done of D10: the bookkeeping paragraph, the two chance figures (0.091 vs 0.008), "5 of 6 years positive" with one-trade years,
the top bar on first load.

## Stored results affected
None: no figure, trade or count changes. Only the displayed period of merged findings' splits without a stored calendar changes
from the protocol's bounds to their actual sessions. No entry for plan/affected.py.

## Tests run
- tests/test_v13_lab_*.py + test_v13_fix7_lab_r2.py + test_v13_fix4_lab_*.py + test_v13_fix3_lab_*.py: 139 passed.
- test_v13_fix4_tools13_users.py, test_v13_fix4_tools13_w5.py, test_v13_fix6_reporting.py, test_v13_fix7_tools13_review2.py: 36 passed.
- New tests/test_v13_fix7_lab_r2.py: 5 passed; all 5 fail against HEAD's investigate.py and lab_api.py.
- `pnpm typecheck` clean; `import strata.api.app` OK.
- Browser: e2e/zz_v13_discover.spec.ts against the scratch build (E2E_DIST, E2E_PORT=8879, PW_CHANNEL=chrome): 4 passed (not edited).

## NOT done
A15 "the headline figures do not name the symbol" (not in the lead's list for me); D10 items above; no automated test of the
page's words (customWords, PairTable, undated series), checked in the browser only.

## PATCHES FOR OTHERS
None.

## Browser tests affected
None of the existing specs assert the changed text (grep of frontend/e2e for every changed phrase and test id; zz_v13_discover.spec.ts
passes unchanged). New test ids a spec could pin: dv-pair-rule, dv-pair-table, dv-leg-caption, dv-cumulative,
dv-cumulative-undated, dv-inv-refused, dv-inv-preregistered, dv-investigation-refused, dv-ask-read-only. New expected texts:
"Refused: this copy's lab record is a merged program record: it can be read but not added to ..." (investigation page),
"refused: ..." (investigation row), "Nothing can be investigated here: ..." with the textarea disabled (when /summary read_only).
