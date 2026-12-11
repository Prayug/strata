# Adversarial review: strata.lab and strata.account (frozen copy code_w1, commit e526ec0)

Reviewer key: lab-account. Run 2026-12-11 05:03 to 05:20 PST. Nothing was edited in the frozen copy or the live repository.
Scripts and their outputs are in this folder (`*.py`, `*.out`). Real market data was read only through the sandbox
`sandbox/review-lab-account`, development split only (no validation or holdout figure of real data was evaluated by me).
`lab_g.py` reads, without running anything, the nine registries the research teams wrote under `scratchpad/lab_run`.
Everything labelled SYNTHETIC is generated data and describes no market.

Paths below are relative to the repository (`backend/strata/...`).

## Findings, most serious first

### H1. One strategy can have its holdout evaluated any number of times (reproduced)
- `lab/strategy.py:81` (`normalise` keeps keys it never reads), `lab/registry.py:52` (`skeleton`), `lab/registry.py:250` (holdout
  spent only by family or equal skeleton), `lab/registry.py:310` and `:325` (`spent = allowed > aborted`, and `aborted()` is public).
- `lab_d.py` (SYNTHETIC): the same gap-down strategy written three ways (plain; plus `"note": "second look"`; plus
  `"signal": "gap"`, which a fixed direction never reads) gets three spec hashes and three skeletons. Printed: three candidates,
  each `holdout_spent_at_registration=False`, each `holdout ALLOWED, trades 51, mean_bp 26.7794`, vectors identical, 3 allowed
  holdout accesses, chain intact. Right: the second and third are refused.
- `lab_a.py` section 2: after one holdout, a second is refused; one call of `registry.aborted("holdout", ...)` by any caller and
  the third is ALLOWED. Dropping the tail of `access.jsonl` (5 lines to 3) leaves `verify()` intact and the holdout is ALLOWED again.
- Correction: `normalise` refuses unknown keys and removes keys the chosen entry/direction does not read, so equal behaviour
  gives one hash. `authorize` treats a holdout as spent when a holdout row with status ok exists in `registry.jsonl` for that
  spec hash in any family (the access log alone must not decide), and an `aborted` line counts only when no ok holdout row
  follows its `allowed` line. Before a holdout is allowed, compare the candidate's development vector with the development
  vectors of every candidate whose holdout was seen: identical (or near-identical) vectors mean the holdout is spent.

### H2. The user's holdout can be spent on a candidate that failed validation (reproduced)
- `lab/investigate.py:50` and `:657`: the gate is the class name "Promising but unvalidated", which `classify` gives both to
  "passed validation, holdout not evaluated" and to "validation same sign but not significant".
- `lab_b.py` (SYNTHETIC, effect fades after 2021): candidate with validation 2.539 bp, p 0.1039, class "Promising but
  unvalidated ... not significant". `spend_holdout` printed ALLOWED and returned holdout figures (99 trades, -1.786 bp, interval
  [-6.827, 3.214]); class unchanged. The comment at line 658 says this case is refused. The holdout of that candidate, and of
  every later parameter variant of it, is gone and its figures were shown.
- Correction: gate on the evidence recomputed at that moment (`val_p_bh < VALIDATION_P`, at least 2 positive validation years,
  holdout not spent), not on the class name.

### H3. "Across all candidates" and "program-wide" are per registry, and the nine teams wrote nine registries (reproduced on tonight's records)
- `lab/stats.py:194` (`validation_bh`), `lab/leaderboard.py:139` (`configurations_tested_program=registry.count()`),
  `lab/stats.py:186` (deflated Sharpe trials), `lab/registry.py:250` (holdout-spent and the 3-candidate rule).
- `lab_g.py` (read-only): 9 registries, 19,972 rows, 24 candidates, 16 with a validation p. Findings report 248 to 7,059 as
  "program" trials. D-intermarket `c-a8499818027da59c`: raw p 0.0250, adjusted within its team 0.049995 (below 0.05), over the
  program 0.2000. E2-options `c-a637f0453db72581`: 0.0060 within the team, 0.0480 over the program. Below 0.05: 2 by team
  registries, 1 over the program. No stored class flips tonight (D's finding is Rejected on other grounds, E2's Inconclusive),
  but every stored `configurations_tested_program` and `val_p_bh` is understated.
- Second part (`lab_b.py`, end): the adjustment is taken when a finding is concluded and never again. One candidate with raw p
  0.04 gets p_bh 0.04; after four later candidates with p 0.5 to 0.8 it is 0.2, and the stored finding keeps its class.
- Correction: one registry per program (refuse a second registry under the same program, or give `validation_bh`, the trial
  counts, the skeleton rule and the holdout-spent rule the list of all registries); store with each finding the number of
  candidates in its adjustment, and reclassify every finding whenever a candidate is added.

### H4. The family-wise p-value is the best configuration's, and every member of the family inherits it (reproduced)
- `lab/leaderboard.py:203` with `classify` (`family_p < 0.05` is one gate for any configuration of the family).
- `lab_a.py` section 4 (SYNTHETIC, 1,500 sessions, 1 column with a true +5 bp edge and 199 noise columns): family SPA p 0.0.
  7 of the 199 noise columns have their own unadjusted p < 0.05; each passes the family gate, and `classify` of the
  best-looking noise column printed "Exploratory: not taken to validation" (the class for "passes development after
  correction"). A max-statistic adjusted p from the same bootstrap: true column 0.0, smallest noise column 0.927, 0 noise columns below 0.05.
- Correction: `reality_check` returns a per-configuration adjusted p (share of resampled maxima at or above that
  configuration's own studentised statistic, step-down if wanted) and `evidence_from` uses the candidate's own.

### H5. A class can be awarded on a handful of validation or holdout trades (reproduced)
- `lab/leaderboard.py:77` and `:88`, `lab/stats.py:47`. The 100-trade minimum applies to development only.
- `lab_a.py` section 3: a validation vector with 2 trades (+5, +6 bp) gives one-sided p 0.000115 (the bootstrap cannot produce
  a mean of twice the estimate, so p is 1/(draws+1)); 5 trades give 0.022. With a 2-trade holdout (+1, +10; interval [1, 10])
  `classify` printed "Survived historical validation". A year with one winning trade counts as a positive year.
- Correction: a minimum number of trades on validation and on holdout (the protocol leaves the number open: say so in
  docs/LAB.md), `bootstrap_mean` returns p None below about 20 trades, and a validation year counts only with a minimum of trades.

### M1. Options plans cannot be classified from the registry; their vector is not what stats.py says a vector is (reproduced, real data)
- `lab/options.py:69` (zero on a session without a trade, NaN nowhere), `:74` (the "excess" row is a copy of the net row),
  metrics without `mean_bp`, `mean_bp_2x`, `by_year`; `lab/leaderboard.py:201`.
- `lab_f.py` (real option prices, development): plan SPY_f30follow_t0.1_h30, 126 trades, net -563.95 USD = sum of trade pnl =
  the engine's `net_pnl` (sound). But `bootstrap_mean` reports "trades" 241 (sessions) and a mean per session; `dev_excess_p`
  0.7707 is the same vector with another seed, not an excess over anything; `evidence_from` gives `dev_mean_bp None`.
  `lab_a.py` section 7 (SYNTHETIC, +4,020 USD over 150 trades): `classify` -> "Rejected: not positive on development after costs".
  The options validation split is one year, so "positive in 2 of 3 validation years" can never hold.
- Consequence seen in tonight's records: the options teams fill `Evidence` by hand (E2 `dev_mean_bp` 811.28, E1 981: not basis
  points of notional), so "classify reads only figures from the registry" is not true for options.
- Also: `run_plan(..., "validation", slippage_mult=2.0)` for a registered candidate is refused (the stress changes the spec
  hash), so the protocol's doubled-slippage stress exists on development only.
- Correction: NaN on no-trade sessions, mean per trade and by-year in the metrics, the stress multiplier outside the hashed
  spec, `dev_excess_p` None for options, and the years rule for options written down.

### M2. The chain does not notice a changed or dropped last line, or any change to a stored vector (reproduced)
- `lab/registry.py:114`, `:131`, `:157`. `lab_a.py` section 1: last line's `mean_bp` edited 1.0 -> 99.0, `verify()` intact True;
  last line dropped, intact True; a vector file overwritten (-5 -> +50), intact True and `bootstrap_mean` reads 50.0. The family
  test, Benjamini-Hochberg and the holdout interval are all computed from those vector files.
- Correction: each line carries its own hash, a head file (last seq and hash) written with every append and checked by
  `verify`, and each row carries the sha256 of its vector block.

### M3. Monte Carlo drops the calendar, so calendar rules are not simulated (reproduced)
- `account/montecarlo.py:196` and `:234`. `acct_a.py` section 7 (SYNTHETIC: +$300 every Monday; target $3,000;
  `max_calendar_days` 30; ten Mondays span 64 days): historical pass rate 0.0 with 95 failures by `max_calendar_days`;
  `monte_carlo(block_days)` pass_percent 100.0, no failures. The assumption line is printed but the figure is still given.
- Correction: with `max_calendar_days` (or a monthly fee) in the rules, resample exchange sessions including the ones without
  trades (empty days inside the blocks), or return `not_run` with the reason.

### M4. A position held overnight for under 24 hours is put wholly on its exit day and the result is called decided (reproduced)
- `account/tools.py:51`, `account/simulate.py:156` (the note only counts trades longer than 86,400 s).
- `acct_b.py` (a): trade A entered 15:30 on 03-03, closed 10:00 on 03-04, worst unrealised -700, after a realised -800 on
  03-03; daily limit 1,000 (fail). If the -700 came before the close of 03-03 the account failed that day. Printed:
  `decided: True, status: unresolved`, no note. Right: not decided (or failed), with the reason.
- Correction: the adapter passes the entry's session date; any trade whose entry and exit trade dates differ is flagged, and
  under a daily loss limit or a drawdown an account that took one is not decided unless it has per-day marks.

### M5. Validation figures reach the assistant before the investigation is closed, and new families may follow (reproduced)
- `lab/investigate.py:521` (the whole validation report is returned), `:380`/`:406` (families and the twin check are per investigation).
- `lab_b.py`: after `lab_validate` returned trades, mean, p and the by-year table, a second family was run and validated in
  the same investigation. Budgets (8 to 12 families, 4,000 to 10,000 configurations) are per investigation and nothing limits
  the number of investigations; Benjamini-Hochberg counts the looks but does not correct choices made after reading them.
- Correction: `lab_validate` returns "recorded" and the figures appear at `lab_conclude`; or no new family after the first validation.

### L1. Pass-rate interval of zero width at 0% and 100% (reproduced)
- `account/passrate.py:89`. `acct_c.py` 8: 27 resolved starts, all passed, 6 effective blocks: interval [100.0, 100.0]
  (and [0.0, 0.0] for all losses). Correction: when every resolved start agrees, give a one-sided bound from the number of
  blocks (for 6 blocks, 0.05^(1/6) = 60.7%).

### L2. The iid refusal rule does not look at dependence in the size of results (reproduced)
- `account/montecarlo.py:54`, `:214`. `acct_b.py` (b) (SYNTHETIC regime-switching sizes, independent signs): 10 of 30
  histories are called not material and `iid_appropriate: True`, with lag-1 autocorrelation of |pnl| 0.82 to 0.91. Seed 9: iid
  pass 52.0%, block_days(20) 65.9%, historical 72.5%. Correction: add the autocorrelation and Ljung-Box of |pnl| (daily and per trade).

### L3. `stability()` calls a losing configuration stable, and accepts one neighbour (reproduced)
- `lab/robust.py:91`, `:93`. `lab_a.py` section 6: own mean -3.0 bp with neighbours +4 and +5 -> `stable: True`; on a
  two-value axis a single neighbour decides. `investigate.regions` requires a positive own mean and skips zero-trade
  neighbours; `stability` counts them as losses. Correction: one rule in one place, own mean > 0, a stated minimum of neighbours.

### L4. Candidate ids collide across families (reproduced)
- `lab/registry.py:251` (`c-{hash}` without the family). `lab_a.py` section 5: the same spec registered in famB removes the
  frozen candidate from famA's list (`candidates("famA")` -> `[]`), so `evidence_from` drops its validation and holdout.
  Correction: the id includes the family, or a spec already a candidate anywhere is refused.

### L5. The deflated Sharpe ratio is in no finding (by reading; grep)
- `lab/stats.py:186` `program_deflated` has no caller in the package. The protocol lists it under multiple testing.
  Correction: compute it in `leaderboard.build` with the program's trial count and store it with the finding.

## Suspected, not reproduced
- An options position entered in the last sessions of a split and held into the next one: the 5-session embargo should cover
  expirations up to 7 days, but I ran only a same-day plan (0 exits after 2024-12-31).
- `investigate.run_family`: if the centre's full evaluation or the family test raises after the grid is recorded, no family
  event is written, so the same family name and grid can be run again. Read, not run.

## Attacked and found correct
See the `sound` list of the structured result; the outputs are in `lab_c.out`, `lab_e.out`, `lab_f.out`, `acct_a.out`, `acct_c.out`.
One thing to know when reading `acct_c.out` case 3: my hand expectation there was wrong, the simulator's "not decided" is right
(with mae/mfe only, a winner whose best unrealised value reaches the trailing distance may have come back before the exit).
