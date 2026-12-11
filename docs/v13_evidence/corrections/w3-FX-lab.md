# w3 FX-lab: the lab findings of review:lab-account (H1-H5, M1, M2, M5, L3-L5), merge and reclassify

Engineer FX-lab, 2026-12-11 05:21-05:40 PST. Files edited: backend/strata/lab/{protocol,registry,stats,leaderboard,robust,investigate,__main__}.py,
new backend/strata/lab/merge.py, backend/tests/test_v13_lab_registry.py (3 expectations, see "Tests changed"), new
backend/tests/test_v13_fix3_lab_protocol.py (16 tests) and backend/tests/test_v13_fix3_lab_merge.py (10 tests), docs/LAB.md
(new section "Rules changed on 2026-12-11 after the adversarial review" and "Merging team registries into one program record").
Another engineer edited investigate.py in the same window (candidate_id, a grid-axis check); my edits sit beside theirs, nothing of theirs was changed.

Test run (live tree, cwd backend/): `pytest tests/test_v13_fix3_lab_protocol.py tests/test_v13_fix3_lab_merge.py tests/test_v13_lab_registry.py
tests/test_v13_lab_stats.py tests/test_v13_lab_execution.py tests/test_v13_lab_app_investigation.py tests/test_v13_lab_app_api.py`: 108 passed.
New tests against the frozen old code (code_w1, same test file copied to fixes/w3lab/oldtests): 15 of 16 fail, as intended; the one that passes
(`test_an_aborted_line_with_no_figures_still_lets_a_crashed_holdout_run_once_more`) pins behaviour that must stay (crash recovery). Output:
fixes/w3lab/old_code_protocol_tests.out. test_v13_fix3_lab_merge.py cannot import on the old code (no merge module).
All outputs of the reviewer's scripts re-run on the live code are in fixes/w3lab/*.live.out.

New minimum evidence for a class above Exploratory (protocol.py, docs/LAB.md table): development 100 trades (unchanged); validation 50
trades; holdout 30 trades; a validation year counts as positive only with >= 10 trades; no bootstrap p or interval below 20 trades;
the neighbourhood rule needs >= 2 recorded neighbours. All enforced in `leaderboard.classify` / `validation_passed`, `stats.bootstrap_mean`,
`robust.stability`. P.fingerprint() now includes these numbers, so rows written after this change carry a new `protocol` hash.

---------------------------------------------------------------------------------------------------------------------------------------

## H1. One strategy can have its holdout evaluated many times

Reproduced on live code before the change: yes (lab_d: three spellings, three ALLOWED holdouts; lab_a section 2 truncation re-armed).

Root cause: "spent" was read only from access.jsonl (allowed > aborted), which a public `aborted()` call or a shortened file undoes, and
nothing looked at the evidence: a key the evaluator never reads changes the spec hash, so the same trades became a new candidate.

Change (registry.py):
- `holdout_specs()`: spec hashes with a recorded `status: ok` holdout row, any family. `authorize` treats the holdout as spent when this
  holds OR an allowed request has no later aborted line. So `aborted` re-arms only a holdout that produced no figures (a crash).
- `same_trades(a, b)` (same trade sessions, values within 1e-6 bp). `register_candidate` refuses a configuration whose development trades
  are identical to an existing candidate's (any family): "the same strategy spelled differently, and it is already a candidate". This
  also closes the 3-per-family limit evasion by spelling variants. `holdout_twin()` in `authorize` keeps the same rule for pairs
  registered before it existed.
- `authorize` refuses a holdout while registry.jsonl or access.jsonl fail their head check (M2).
- NOT done: `normalise` refusing/stripping unknown keys (the reviewer's first fix). Refusing them would make `stability()`/`rerun` raise on
  rows already stored with such keys, and stripping them changes spec hashes so stored rows stop being found by hash. The identical-trades
  rule covers the harm (the same trades put forward twice) without touching stored hashes.

Tests: test_an_aborted_line_after_recorded_holdout_figures_does_not_re_arm_the_holdout,
test_a_shortened_access_log_refuses_the_holdout_instead_of_re_arming_it, test_the_same_strategy_spelled_differently_finds_its_holdout_spent,
test_an_aborted_line_with_no_figures_still_lets_a_crashed_holdout_run_once_more (behaviour kept).

Reviewer's reproduction now: lab_d.live.out: fam-one ALLOWED, fam-two refused at registration ("development trades are identical to those
of the candidate c-00ed3be1f01e6ff1"). lab_a section 2: truncating access.jsonl -> verify intact False, "holdout again: refused". The
script's "third holdout ALLOWED after aborted()" still prints ALLOWED because that script records NO holdout figures before calling
aborted(): that is exactly the crash case the rule keeps; with figures recorded it is refused (test above).

Effect on stored results: no figure changes. Twins already evaluated tonight will show in `reclassify`'s program_checks
(identical_across_teams / holdout_spent_by_another_team).

## H2. spend_holdout accepted a candidate whose validation was not significant

Reproduced: yes (lab_b old: ALLOWED, holdout -1.786 bp shown). Root cause: the gate was the class name, shared by "passed validation" and
"validation not significant". Change: `leaderboard.validation_passed(e)` (validation mean > 0 on >= 50 trades, BH-adjusted p < 0.05 over
every candidate recorded now, >= 2 positive years with >= 10 trades each); `classify` uses it; `investigate.spend_holdout` re-reads the
evidence (`evidence_from`) and requires it, and refuses a candidate with `holdout_spent`, before freezing or loading data.
Test: test_the_holdout_is_not_spent_on_a_candidate_whose_validation_was_not_significant (no access line, candidate not frozen, data never loaded).
Reviewer's reproduction now (lab_b.live.out): "spend_holdout refused: ... validation not significant after Benjamini-Hochberg ... (p =
0.10388961103889612, level 0.05). It is not spent." holdout accesses recorded: [].
Effect on stored results: none; decides which holdouts may still be spent. The findings page still shows the button (see PATCHES).

## H3. Benjamini-Hochberg and "program-wide" counts were per registry

Reproduced: the per-registry computation is structural (reviewer's lab_g read nine registries; I did not re-run it: those registries are
still being written). Root cause: every program-wide figure took one Registry object; teams wrote nine.
Change:
- New `strata/lab/merge.py` + CLI `python -m strata.lab merge <registry dirs...> --into <dir>`: refuses a non-empty target and any source that
  does not verify; reads each source under its lock; copies every line whole, in source order and team order, as
  {source, source_seq, source_hash, record}; the merged files chain their own lines over them and keep head files; vectors under
  vectors/<team>/, findings under findings/<team>/; program.json lists sources, their verify result, family names two teams shared
  (renamed <team>/<family> in the merged view only), and duplicate configurations (spec hash -> teams). `Registry` reads a merged folder
  through (`_unwrap`: ids `<team>/<id>`, vector paths prefixed) and refuses writes. `verify()` on a merged record also checks every
  record still has its source_hash.
- Trials: `Registry.trials()` = distinct spec hashes on any split (a configuration evaluated by two teams, or re-evaluated, is one trial);
  findings' configurations_tested_family/program now use it; rows are still reported (`adjustment.rows_program`).
- `stats.validation_bh`: a configuration put forward by two teams enters once (by spec hash) and both get its adjusted p; each entry carries
  `candidates_in_adjustment`; validation p only from >= 20 trades.
- Per-strategy limits across teams: `merge.program_checks` finds skeletons over 3 candidates program-wide, candidates registered after
  another team's holdout of the same skeleton was seen, and identical development trades across teams (holdout spent for the later one).
  `reclassify` sets holdout_spent from these before classifying.
- Each finding stores `adjustment` (scope: "this registry only" or "merged program record" + sources; trials, rows, candidates in BH,
  deflated Sharpe).
- `python -m strata.lab reclassify --registry <merged>` re-derives every intraday finding (stability, evidence_from, classify) from the
  merged record and writes <merged>/reclassification.json: per finding old class/reasons/evidence, new ones, evidence fields that changed,
  and for a class change the rule(s) (RULES map: H1/H3, H3, H4, H5, L3). Findings are not rewritten.
Tests (test_v13_fix3_lab_merge.py, SYNTHETIC registries): order and source hashes kept, chain over them, ids prefixed, vectors readable;
duplicate counted once (13 rows, 6 trials) and shown under both teams; BH across the program by hand: team alone 0.025 -> program 0.125
(p 0.025, 0.5, 0.6, 0.7, 0.8; 0.025*5/1); writes refused; non-empty target refused; a source with a dropped last line refused; an edited
team record inside the merged file found; reclassify writes old/new class and rule; cross-team holdout and identical-strategy checks.
Proof on a COPY of the one finished team registry (E2-options-structures has REPORT.md; no second team is finished) plus one SYNTHETIC
team registry: fixes/w3lab/prove_merge.py, output fixes/w3lab/prove_merge.out: merge 280 rows, 276 distinct configurations, verify
intact; reclassify: 11 findings, 1 changed (synthetic "noise": Exploratory -> Inconclusive, rule H4), 10 not re-derived (E2's are options
plans, M1), candidates_in_adjustment 2. Not run on the teams' registries (instructions).
Effect on stored results: YES. Every stored configurations_tested_program (and _family) changes meaning (distinct configurations; the
program figure only on the merged record), every stored val_p_bh becomes program-wide on the merged record (the reviewer's E2 example
0.006 -> 0.048; D-intermarket 0.049995 -> 0.2000 class unaffected per the reviewer). `reclassify` lists which classes flip. Not done:
findings concluded inside the app's single shared registry are not automatically reclassified when a later candidate changes BH (see NOT done).

## H4. Every member of a family inherited the best configuration's family-wise p

Reproduced: yes (structural; reviewer's lab_a §4 constructs it). Root cause: `evidence_from` used `family_test(...)["spa_p"]`, the p of
"the best of K beats zero", for whichever configuration was judged. Change: `stats.reality_check` returns `adjusted_p` per column: the share
of the SPA resampled maxima at or above that column's own studentised statistic (single-step max-statistic; for the best column it equals
the SPA p); `family_test` returns it by evaluation id; `stats.own_family_p` picks the configuration's own; `evidence_from` uses it.
There is no second (reference) implementation of this calculation in the lab, so nothing was mirrored.
Tests: test_each_configuration_gets_its_own_family_wise_p_not_the_best_ones (SYNTHETIC 1 true + 19 noise: best's adjusted p == SPA p,
best-looking noise > 0.5), test_reality_check_adjusted_p_is_never_below_the_spa_p_and_orders_with_the_statistic.
Reviewer's matrix through the corrected code (fixes/w3lab/h4_live.py/.out): SPA p 0.0; true column 0.0; smallest noise 0.945; noise below
0.05: 0; best-looking noise column (own p 0.0165) -> family_p 0.945 -> Inconclusive.
Effect on stored results: YES for any finding at Exploratory or above whose configuration is not its family's best: family_p rises and
the class can fall to Inconclusive. `reclassify` finds them (rule H4).

## H5. "Survived" on two validation and two holdout trades

Reproduced: yes (lab_a §3 old: Survived). Change: minimum evidence above; `bootstrap_mean` returns p/interval None below 20 trades (with a
reason); Evidence gains val_trades and holdout_trades (read from the rows); a year counts as positive only with >= 10 trades.
Tests: test_a_handful_of_trades_gets_no_bootstrap_p_value, test_survived_needs_the_minimum_trades_in_validation_and_in_the_holdout,
test_a_validation_year_with_one_winning_trade_is_not_a_positive_year. Reviewer's §3 now: p None, ci [None, None], classify ->
Promising but unvalidated ("0 trades in validation (fewer than 50)"; the script builds Evidence without val_trades, which now counts as unknown).
Effect on stored results: only findings that passed validation on < 50 trades or the holdout on < 30, or counted a year on < 10 trades;
the reviewer found none tonight. Any stored p from < 20 trades (development rows that small are already Inconclusive) would now be None.

## M1. Options plans cannot be classified from the registry — NOT corrected tonight

Still reproduces (lab_a_cont.live.out §7: Rejected for a SYNTHETIC +4,020 USD plan). Reason not done: the correction changes what
`options.run_plan` writes (NaN on no-trade sessions, a per-trade/per-session USD mean and by_year, a NaN excess row, the 2x stress moved out
of the hashed spec) while team E1 is still writing options rows with the current code: one registry would hold rows of two meanings and
stressed rows would change hash mid-run. It also needs a protocol decision for the one-year options validation (2 positive years are
impossible). What I did: `reclassify` does not re-derive options findings and says so ("the stored class stands as its team wrote it"), so it
cannot silently turn them into Rejected. Effect: E1/E2 evidence fields remain hand-filled, not registry figures (as the reviewer said).

## M2. verify() missed an edited/dropped last line and any vector change

Reproduced: yes (lab_a §1 old: True, True, True). Change: every append writes `<file>.head` {seq, hash}; `_head_check` reports False when
the named line is missing or changed (edited last line, file cut short), and reports lines appended after it by a writer that keeps no head
(old code still running in another process) as `uncovered_tail_lines`, not broken; each new row stores `vector.sha256` of its float32
block and `verify()` recomputes all of them (each file loaded once). Registries written before: `last_line_covered: false`, no vector hashes.
Tests: test_verify_reports_an_edited_last_line_a_dropped_last_line_and_a_changed_vector,
test_a_line_appended_by_a_writer_without_heads_is_uncovered_not_broken. Reviewer's §1 now: False, False, False.
Effect on stored results: none. Note: the first append by the new code into a team registry creates its head files.

## M5. Validation figures reached the assistant mid-investigation; new families could follow

Reproduced: yes (lab_b). Change: `investigate.run_family` refuses a new family once the investigation has a candidate (a validation was
evaluated and returned). Validation figures are still returned by lab_validate (withholding them changes the tool's reply the /discover
page is being built on). The number of investigations is still unlimited; every validation counts in the program-wide BH.
Test: test_no_new_family_is_opened_after_a_validation_of_the_investigation_was_seen. lab_b's own line still prints "allowed" because the
script runs the second family BEFORE validating the first; with families run after validation it is refused (test).
Effect on stored results: none.

## L3. stability() called a losing configuration stable; one neighbour was enough
Reproduced: yes. Change (robust.stability): stable also needs own mean > 0 and >= 2 recorded neighbours (reason given otherwise).
Not done: `investigate.regions` (grid regions for the page) still skips zero-trade neighbours where `stability` counts them as losses
(stated in docs/LAB.md). Test: test_a_losing_configuration_is_not_stable_and_one_neighbour_is_not_enough. Reviewer's §6 now: False / False.
Effect: stored `stability.stable` can change True -> False; for a positive configuration with one neighbour the class can fall to Exploratory.

## L4. Candidate ids collided across families
Reproduced: yes. Change: `register_candidate` refuses a spec that is already a candidate of another family. Test:
test_one_configuration_cannot_be_a_candidate_of_two_families. Reviewer's §5 now: REFUSED, famA's candidate intact. Effect: none stored.

## L5. Deflated Sharpe ratio in no finding
Change: `leaderboard.build` stores `adjustment.deflated_sharpe` = `stats.program_deflated` (trials = distinct configurations of the
registry given, Sharpe dispersion over distinct intraday configurations; vector files read once each); `reclassify` reports it per finding
on the merged record. Test: test_a_finding_carries_the_deflated_sharpe_with_the_program_trial_count. Effect: adds a figure, changes none.

## Tests changed in test_v13_lab_registry.py (rule changes, not weakened checks)
- classification order test: the passing case now states val_trades=200, holdout_trades=120 (the new minimum evidence).
- finding counts test: 3 rows but 2 distinct configurations (SPEC is also the grid's 15:00 configuration): program 3 -> 2, plus adjustment asserts.
- evidence test: deflated Sharpe n_trials == trials() == 1 (one configuration on development and validation; rows 2).

## NOT done
- M1 (above): options evidence in the registry; options findings are left at their written class by reclassify.
- H1: normalise does not refuse/strip unknown keys (reason above); the identical-trades rule is the guard.
- H3: findings stored in the app's single shared registry are not reclassified automatically when a later candidate changes BH; the
  stored class is the class at conclusion. `reclassify` works on merged records only (as specified); a single registry can be merged alone
  (`merge <one dir> --into X`) to reclassify it.
- M5: lab_validate still returns validation figures; investigations are not counted or limited program-wide.
- L3: investigate.regions vs robust.stability disagreement on zero-trade neighbours.
- investigate.py summaries still say "N configurations evaluated ... (M in the whole program)" with row counts (registry.count()).
- I did not merge or reclassify the nine team registries (instructions: the lead runs it when the teams finish). Expect ~minutes: one
  family test (2,000 draws) per family with a finding.
- Running teams pick up these rule changes in any new Python process (identical-trades and cross-family refusals, min trades, heads).

## PATCHES FOR OTHERS
1. backend/strata/api/lab_api.py (the findings page shows "spend holdout" for a validation that was not significant; the backend now
   refuses it, but the button should not be offered). Reason: H2.
   old:  `    can_spend = bool(cand) and not d.get("holdout") and d.get("classification") in I.HOLDOUT_CLASSES`
   new:  ```
       can_spend = bool(cand) and not d.get("holdout") and d.get("classification") in I.HOLDOUT_CLASSES
       if can_spend and rows["development"]:
           c = next((x for x in reg.candidates() if x["candidate"] == cand), None)
           ev = LB.evidence_from(reg, c["family"], rows["development"]["id"], None) if c else None
           can_spend = bool(ev) and LB.validation_passed(ev)[0] and not ev.holdout_spent
   ```
   (needs `from strata.lab import leaderboard as LB` in that module if not imported.)
2. Lead engineer, when the teams finish: `cd backend && python -m strata.lab merge $S/lab_run/<team>/registry ... --into $S/lab_run/_program`
   then `python -m strata.lab reclassify --registry $S/lab_run/_program`; read reclassification.json `changed`, `program_checks`, `validation_bh`.
