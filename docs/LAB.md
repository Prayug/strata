# The research lab (V13)

`backend/strata/lab` is the harness research agents (and later the user, through the application) use to test intraday
hypotheses on the stored history without fooling themselves. It enforces the research protocol fixed on 2026-12-11
(`LAB_PROTOCOL.md`, transcribed constant by constant into `lab/protocol.py`): chronological splits with an embargo, an
append-only registry of every evaluation, at most 3 candidates per hypothesis family, a holdout that research roles cannot
evaluate, the protocol's execution rules and costs, and its statistics and classes.

Nothing here can place an order. Every figure is a simulation on recorded history under the assumptions below. No class
promises profit.

## Files

| file | what it does |
|---|---|
| `data.py` | one-minute bars of SPY/QQQ/IWM as dense arrays `[sessions x 390]` (NaN where a minute has no bar; a shortened session has 210 minutes and says so in `n_minutes`), the daily record, yesterday's VIX, dividends and splits. Cached on disk under `<data folder>/cache/lab/<fingerprint>/`; the fingerprint hashes every store file the loader reads (name, size, mtime) and each dataset's HEAD, so a data revision invalidates it. |
| `protocol.py` | the protocol's numbers: splits, embargo, costs, bootstrap settings, levels, classes. `view(data, split, role)` gives a caller the history truncated after its split and the mask of the sessions it may trade. |
| `strategy.py` | the JSON strategy spec, its signals and filters, the execution kernel (numba), `evaluate` (one spec, one split) and `evaluate_grid` (a search on development). Both write to the registry themselves. |
| `registry.py` | the append-only registry: `registry.jsonl` (one chained line per evaluation), `vectors/*.npy` (per-session net and excess returns), `candidates.jsonl`, `access.jsonl` (every request for validation / holdout / prospective, allowed or refused), `grids.jsonl`. `verify()` checks the hash chain. |
| `stats.py` | session-clustered stationary bootstrap (mean block 5, 10,000 draws), drift-adjusted excess, matched random-entry placebo (1,000 draws), White's reality check and Hansen's SPA over a family, Benjamini-Hochberg, deflated Sharpe ratio, by-year table, top-5-days removed. |
| `robust.py` | the neighbourhood rule (>= 60% of immediate neighbours positive after costs and own result <= 2x their median), cost stress (1x/2x/4x and the optimistic same-bar bound), cross-symbol transfer, heat-map data. |
| `leaderboard.py` | the finding record (every field of section 20 of the brief), `classify(Evidence)` (the protocol's classes as one function), storage of findings beside the registry, `register_prospective`. |
| `options.py` | `run_plan(plan, split, ...)`: an options plan backtest through `strata.plan.toolkit`, restricted to a split of the options calendar, recorded in the same registry. |
| `__main__.py` | `python -m strata.lab ...` (below). |

Reused instead of rewritten: `research.robust.stationary_indices` (Politis-Romano index generator) and `research.robust.adjust`
(Benjamini-Hochberg), `optimize.overfitting.deflated_sharpe`, `plan.compare.per_session` (options per-session P&L),
`core.calendar` (sessions, shortened sessions), `data.store.MarketStore` (all reads). `research/registry.py` and
`research/ledger.py` (the V8 study registry and its ledger) were read and not reused: they record studies, not strategy
configurations with per-session vectors, and have no notion of splits or roles.

## Your own record beside a closed one (V14)

A record merged from several teams' registries (`<data folder>/lab` with a `program.json`) is read and never written. What is asked after that is kept in
`<data folder>/lab-own`: the same files, chains and rules in a folder of its own, created when the first question is asked. `backend/strata/own_lab.py` holds it
(outside `strata/lab`, whose files are hashed into every evaluation).

It is not a fresh start. The rules tried (distinct configurations: one tried in both records is one), the candidates of the Benjamini-Hochberg step, the three
candidates per idea and the final test years are read over both records together. A candidate that makes nearly the same trades as one of the closed
record whose final years were seen there finds them spent here, whatever its rule is called: 80% of the trades of either one, or results that move together. The page lists both records and marks your own ideas; an idea of the closed record can be run again, and that evaluation
is written into yours. The closed folder is not touched by any of it (`backend/tests/test_v14_own_lab.py` compares it byte for byte). Leaving the page out, `python -m strata.lab`
works on one folder at a time (`--registry`).

## The spec

```json
{"symbol": "SPY",
 "entry": {"type": "or_break", "minutes": 30, "side": "both", "from": "09:31", "until": "15:30"},
 "direction": "follow",
 "filters": [{"feature": "rv", "days": 20, "max": 15}, {"feature": "vix_prev", "min": 12}],
 "exit": {"at": "15:55", "stop": {"kind": "or", "value": 1.0, "minutes": 30},
          "target": {"kind": "atr", "value": 0.5, "days": 14}, "trail": {"kind": "pct", "value": 0.3}}}
```

- `entry.type`: `time` (`at`), `or_break` (close beyond the high/low of the first `minutes` bars), `prev_day_break` (close
  beyond yesterday's high/low), `vwap_dev` (close more than `bp` from the running VWAP), `custom` (a registered function).
  Events take `side` (up/down/both), `from`, `until` (first and last fill minute). One trade per session at most.
- `direction`: `long`, `short`, `follow`, `fade`. For a clock entry, follow/fade need `signal`: `gap`, `first_n`
  (`signal_minutes`), `rel_strength` (vs `other`, default QQQ), `prev_return`.
- `filters` (all must hold): `gap_bp`, `first_n_bp`, `rel_strength_bp`, `or_width_bp` (with `minutes`), `prev_return_bp`,
  `streak` (+k = k up closes in a row, -k down), `rv` (annualised % realised volatility over the previous `days` sessions),
  `vix_prev` (yesterday's VIX close); each with `min` and/or `max`.
- `exit.at`: a clock time (the open of that minute) or `eod` (the last bar's close). `stop`, `target`, `trail`: `kind` `pct`
  (percent of the fill), `or` (multiple of the opening range of `minutes` bars), `atr` (multiple of the mean true range of
  the previous `days` sessions). A stop may be `{"kind": "or_edge", "minutes": n}`: the range's low for a long, its high for a short (a fill already through it exits at the fill bar's open).
- A grid is `{"base": spec, "axes": {"dotted.path": [values]}}`, e.g. `"exit.stop.value": [0.5, 1, 2]` or
  `"filters.0.max": [-10, -20]`. A combination that is not a valid spec is recorded as `invalid`.

## Execution (exactly the protocol's)

Signal from closed bars, fill at the next bar's open (the first bar that exists at or after it; the trade records that minute as `entry_min`, beside the signal's `signal_min`). Stop at the stop price, or
at the open when a bar opens beyond it. Target as a limit at the target price, or the open beyond it. Stop and target in one
bar: stopped (conservative, the recorded figure); the optimistic bound (target first) is recorded beside it as
`mean_bp_optimistic`. Trailing stop: the best price of bars already closed (and the fill) minus the distance; a trailing exit
is a stop. Time exit at the open of the exit minute; end of day at the session's last bar close (13:00 on shortened
sessions; a time exit after an early close becomes that close). No overnight position (an overnight spec is refused in this
version). Costs per side of notional: SPY 0.5 bp, QQQ 0.5 bp, IWM 1.0 bp, plus 0.5 bp on a stop fill, the exit side on the
exit notional; every evaluation also records 2x and 4x.

Returns are in basis points of the entry notional; net dollars per $10,000 traded = the same number (1 bp of $10,000 = $1).

## Look-ahead guards

1. A research caller holds `data.upto(end of its split)`: later sessions do not exist in what the evaluator receives.
2. Every built-in feature declares `known_at`, the first fill minute at which it is known from closed bars (gap: 1; first-n
   return, relative strength, opening range: n; trailing features: 0). A clock entry before that is a `SpecError`; for event
   entries those minutes are masked.
3. Trailing windows (realised volatility, ATR, streaks, yesterday's high/low/return) read previous sessions only; the VIX is
   yesterday's close (today's close is never loaded).
4. `run` / `execute` called directly refuse the stored history (synthetic data only, development only): every figure of the stored history is recorded. Trade lists: `evaluate(..., trades=True)`.
5. The execution kernel walks bars forward from the fill; a stop/target level is fixed at the fill, a trailing level uses
   bars already closed.
6. An overnight gap is measured against the previous close less a dividend going ex that day (`prev_close_adj`).
7. Custom signals are run again on perturbed histories (bars after each entry replaced by a random walk; the history cut
   after random sessions); any changed entry refuses the evaluation and the refusal is recorded. Not caught: a decision NOT
   to trade that depends on later bars of the same session.
8. Tests: `test_changing_bars_after_the_decision_never_changes_an_entry_or_a_fill_decided_before_them` (four specs covering
   every built-in entry type, a signal and most filters; custom signals are covered by the perturbation check).

## The protocol as enforced

- `evaluate` asks the registry first (`authorize`), which writes the request to `access.jsonl` whether allowed or refused.
- Development: any role. A grid is development only.
- Validation: only a registered candidate (`register` needs a recorded development evaluation of exactly that spec; at most 3
  per family). Every validation evaluation is a trial row.
- Holdout: refused for the research role; for `evaluation_officer` only for a frozen candidate (frozen after a validation
  evaluation and with a reference to the skeptics' review), once. A registry may be given an officer token
  (`set_officer_token`), after which the token is also needed. A candidate registered after a holdout of its family was seen
  has its holdout spent. This is a recorded procedure, not a security boundary: anyone who can read the data folder can read
  the bars.
- Candidates differing only in parameter values are one family under any name: at most 3, and a holdout seen for one spends the holdout of later ones. A configuration whose placebo was never run is at most Inconclusive.
- Prospective: a frozen candidate registered with `leaderboard.register_prospective` may be evaluated on split
  `prospective` (sessions from 2026-12-11), recorded like the others.
- A failed evaluation is recorded with `status: failed` (an aborted holdout is marked so that a crash does not spend it).
- Trials: `registry.trials(family)` and `registry.trials()`, the number of distinct configurations (spec hashes) evaluated on
  any split, failed or not, are what a finding reports; `registry.count()` (rows) is reported beside them in `adjustment`.

Settled where the protocol text leaves a number or case open (cautious side): the family-wise level is 5%; a candidate whose
validation or holdout has the opposite sign is Rejected; "survived" needs the Benjamini-Hochberg-adjusted validation p < 0.05
(the stricter of the two numbers in the text); a placebo p >= 0.05 rejects.

### Rules changed on 2026-12-11 after the adversarial review (H1-H5, M2, M5, L3-L5)

Minimum evidence for a class above Exploratory (protocol.py; the protocol text names only the 100 development trades):

| figure | minimum | below it |
|---|---|---|
| trades on development | 100 (`MIN_TRADES`, unchanged) | Inconclusive |
| trades in validation | 50 (`MIN_TRADES_VALIDATION`) | at most "Promising but unvalidated", reason "N trades in validation (fewer than 50)"; the holdout is not offered |
| trades in the holdout | 30 (`MIN_TRADES_HOLDOUT`) | at most "Promising but unvalidated", reason "N trades in the holdout (fewer than 30)" |
| trades in a validation year for it to count as a positive year | 10 (`MIN_TRADES_YEAR`) | the year is not counted (2 positive years of 3 are still needed) |
| trades for any bootstrap p-value or interval | 20 (`MIN_TRADES_FOR_P`) | p and interval are None (a validation p of None does not enter Benjamini-Hochberg and cannot pass) |
| recorded neighbours for the neighbourhood rule | 2 (`STABILITY_MIN_NEIGHBOURS`) | not stable |

- Family-wise p (H4): each configuration is judged on its OWN max-statistic adjusted p, the share of the family's resampled
  SPA maxima at or above its own studentised statistic (`stats.reality_check(...)["adjusted_p"]`, `family_test(...)["adjusted_p"]`
  by evaluation id). For the family's best configuration this equals the SPA p; every other member gets a larger one. Before,
  every member inherited the best's SPA p.
- Neighbourhood rule (L3): stable needs, besides the 60% / 2x conditions, a positive own mean and at least 2 recorded neighbours.
  (`investigate.regions`, which draws the grid's stable regions for the page, still skips zero-trade neighbours where
  `robust.stability` counts them as losses.)
- Holdout spent (H1): a holdout is spent when an evaluation of the same spec hash with figures (`status: ok`) is recorded on the
  holdout split in ANY family, or when an allowed holdout request has no later `aborted` line. An `aborted` line therefore re-arms
  only a holdout that produced no figures (a crash). Before allowing a holdout, the candidate's development vector is compared with
  those of every candidate whose holdout was seen: identical trades (same trade sessions, values within 1e-6 bp) mean the same
  strategy spelled differently, and its holdout is spent. A holdout is refused while `registry.jsonl` or `access.jsonl` no longer
  ends at the line its head file names.
- One configuration is one candidate (L4): registering a spec that is already a candidate of another family is refused (the
  candidate id is `c-<spec hash>`; before, the second family's entry overwrote the first's).
- The holdout is spent only on validated evidence (H2): `spend_holdout` reads the evidence again at that moment (Benjamini-Hochberg
  over every candidate recorded so far) and requires `leaderboard.validation_passed`: validation mean > 0 on at least 50 trades,
  BH-adjusted p < 0.05, at least 2 positive validation years with at least 10 trades each, and the holdout not spent. The class
  name is no longer the gate ("Promising but unvalidated" is also the class of a validation that was not significant).
- No new family after validation (M5): once a validation of an investigation was evaluated (its figures were returned),
  `lab_run_family` refuses further families in that investigation. The number of investigations is not limited; every
  validation is counted in the program-wide Benjamini-Hochberg step.
- Registry integrity (M2): every append writes `<file>.head` (last sequence number and line hash), so an edited, added or dropped
  LAST line breaks `verify()`; each new row stores `vector.sha256` of its [2, sessions] float32 block and `verify()` recomputes it.
  A registry written before these existed reports `last_line_covered: false` and has no vector hashes to check.
- Program-wide figures (H3, L5): Benjamini-Hochberg over validation p-values, the trial count and the deflated Sharpe ratio are
  computed over the registry given. When teams wrote one registry each, they are program-wide only on a merged record (below).
  In Benjamini-Hochberg a configuration put forward by two teams (same spec hash) is one hypothesis. A finding now stores
  `adjustment`: its scope (one registry, or a merged program record and its sources), the trials and rows of the program, the
  candidates in the Benjamini-Hochberg step and the deflated Sharpe ratio of its development evaluation with that trial count.
- Not changed tonight (M1): an options plan's registry row has no per-trade mean or years, so `classify` cannot read an options
  finding from the record; `reclassify` leaves such findings at the class their team wrote and says so.

### Merging team registries into one program record

```
python -m strata.lab merge lab_run/A1-breakouts/registry lab_run/B1-daily-reversion/registry ... --into lab_run/_program
python -m strata.lab reclassify --registry lab_run/_program
python -m strata.lab verify --registry lab_run/_program
```

`merge` (merge.py) refuses a non-empty target folder and any source that does not verify. Each source is read under its lock.
Every line of every source is copied whole, in the order the sources are given and, inside a team, in the team's own order,
as `{"source", "source_seq", "source_hash", "record"}`; `source_hash` is the hash the team's chain gave the line, and the merged
file chains its own lines over them (`verify()` also checks that every `record` still has its `source_hash`). Vectors are copied
under `vectors/<team>/`, findings under `findings/<team>/`. In the merged view, ids are `<team>/<id>` (two teams' `e0000001` stay
apart); a family name two teams both used becomes `<team>/<family>` (listed in `program.json`); a configuration two teams both
evaluated is one trial (`trials()`), one Benjamini-Hochberg hypothesis, and stays a row and a candidate under each team
(`program.json: duplicate_configurations`). A merged record refuses writes: evaluate in a team registry and merge again.
`reclassify` re-derives every intraday finding's evidence and class from the merged record under the rules above and writes
`reclassification.json`: for every finding the stored class and evidence, the new ones, and for a class that changed, the
evidence fields that changed and the rule behind each. The stored findings are not rewritten.

## Commands

```
cd backend
STRATA_DATA_DIR=<folder> python -m strata.lab evaluate spec.json --family F --team T [--split S] [--quick] [--full] [--registry DIR]
python -m strata.lab grid grid.json --family F --team T
python -m strata.lab list [--family F] | candidates | register spec.json --family F | family-test F | stability F spec.json
python -m strata.lab classify EVAL_ID | write-finding finding.json | finding ID | findings | rerun EVAL_ID | verify
python -m strata.lab merge REGISTRY_DIR... --into DIR | reclassify --registry MERGED_DIR
```

`classify` reads the Evidence of a development evaluation from the registry (`leaderboard.evidence_from`: its bootstrap and
placebo, its own family-wise adjusted p-value, the neighbourhood rule, and for a candidate its validation p after Benjamini-Hochberg
across all candidates, its validation years and its holdout interval) and applies `leaderboard.classify`. `write-finding`
takes `{"development_id", "hypothesis", "mechanism", "failure_modes", "reviewer_assessment", "validation_id", "holdout_id"}`
and stores the leaderboard record under `<registry>/findings/`. Spec times are stored as minute indices (`"at": 30` is 10:00).

## Three worked examples (run on a sandbox copy of the real store, 2026-12-11)

The sandbox was made with `mk_sandbox.sh lab-build`; data fingerprint `006073c4ed9624c4`, 2,751 sessions 2016-01-04 to
2026-12-10 (22 shortened). The registry was a scratch folder (`--registry`). Output below is pasted as printed; only the
middle of long JSON is cut where marked `...`.

### 1. One configuration with its full report: 30-minute opening-range break, followed, stop one range, out at 15:55

`orb.json`: `{"symbol": "SPY", "entry": {"type": "or_break", "minutes": 30}, "direction": "follow", "exit": {"at": "15:55", "stop": {"kind": "or", "value": 1.0, "minutes": 30}}}`

```
$ python -m strata.lab evaluate orb.json --team A --family orb --registry reg
{
 "id": "e0000001", "family": "orb", "split": "development", "status": "ok", "spec_hash": "2917eb16236cf00e",
 "data_fingerprint": "006073c4ed9624c4", "candidate": null, "error": null,
 "metrics": {
  "trades": 1496, "mean_bp": -1.915, "mean_bp_2x": -3.138, "mean_bp_4x": -5.582, "mean_bp_optimistic": -1.915,
  "excess_mean_bp": -2.05, "per_10k_usd": -1.915, "win_rate": 0.398, "profit_factor": 0.905, "sharpe_annual": -0.529,
  "max_drawdown_bp": 4725.314, "worst_day_bp": -413.019, "cvar5_bp": -119.997, "t_naive": -1.296,
  "exits": {"stop": 665, "target": 0, "time": 823, "eod": 8}, "sessions": 1511, "seconds": 0.94
 },
 "years": {"2016": -3.77, "2017": 0.131, "2018": 1.411, "2019": -1.459, "2020": -7.404, "2021": -0.277},
 "report": {
  "net": {"mean": -1.9152, "ci": [-5.595, 1.338], "p_one_sided": 0.8614, "se": 1.7733, "trades": 1496, "draws": 10000, "mean_block": 5},
  "excess_over_drift": {"mean": -2.0499, "ci": [-5.938, 1.1], "p_one_sided": 0.8692, ...},
  "placebo": {"p": 0.7532, "placebo_mean_bp": -0.8312, "placebo_95": [-3.736, 2.205], "draws": 1000},
  "top_5_days_removed_bp": -2.875554651333023, "years_positive": "2/6"
 }
}
```

(Here and below some JSON is reflowed onto fewer lines; the values are as printed. Examples were run again with the final
code on the same sandbox; every figure was identical to the first run.) Reading: on development the rule lost 1.9 bp per trade
after costs, with a session-clustered 95% interval of -5.6 to +1.3 bp; worse than matched random entries at the same times
(placebo p 0.75). Class by `classify`: Rejected (not positive on development). The 8 `eod` exits are shortened sessions,
where 15:55 does not exist.

### 2. A family searched as a grid, then the family-wise test: buy SPY at 09:31 after a gap down

`gap_grid.json`: base `{"symbol": "SPY", "entry": {"type": "time", "at": "09:31"}, "direction": "long", "filters": [{"feature": "gap_bp", "max": -20}], "exit": {"at": "11:00"}}`,
axes `{"filters.0.max": [-10, -20, -30, -50, -75], "exit.at": ["10:00", "10:30", "11:00", "12:00", "eod"]}`.

```
$ python -m strata.lab grid gap_grid.json --team B --family gap-down-long --registry reg
{
 "configurations": 25,
 "seconds": 0.176,
 "grid": 1,
 "best_5": [
  {"id": "e0000022", ..., "trades": 88, "mean_bp": 15.25, "mean_bp_2x": 14.249, ...},
  {"id": "e0000025", ..., "trades": 88, "mean_bp": 9.036, "mean_bp_2x": 8.035, ...},
  {"id": "e0000026", ..., "trades": 88, "mean_bp": 7.463, "mean_bp_2x": 6.462, ...},
  {"id": "e0000024", ..., "trades": 88, "mean_bp": 7.401, "mean_bp_2x": 6.401, ...},
  {"id": "e0000017", ..., "trades": 166, "mean_bp": 6.962, "mean_bp_2x": 5.962, ...}
 ],
 "positive_after_costs": 23,
 "trials_in_family": 25,
 "trials_in_program": 26
}
$ python -m strata.lab family-test gap-down-long --registry reg
{
 "rc_p": 0.476,
 "spa_p": 0.1025,
 "best": 20,
 "best_mean": 0.8881650023867482,
 "strategies": 25,
 "sessions": 1511,
 "draws": 2000,
 "trials": 25,
 "best_evaluation": "e0000022"
}
```

```
$ python -m strata.lab classify e0000022 --registry reg
{
 "evaluation": "e0000022",
 "family": "gap-down-long",
 "class": "Inconclusive",
 "reasons": [
  "88 trades on development (fewer than 100)"
 ],
 "evidence": {
  "dev_mean_bp": 15.250197118014414, "dev_trades": 88, "dev_p": 0.014798520147985201, "dev_excess_p": 0.022397760223977603,
  "placebo_p": null, "lookahead_ok": true, "family_p": 0.1025, "stable": false, "dev_mean_bp_2x": 14.249384567530988,
  "val_mean_bp": null, ...
 },
 "trials_family": 25,
 "trials_program": 26
}
```

Reading: 23 of 25 configurations were positive after costs on development (the market's drift helps any long), but the best
of the family is not significant once the search is accounted for: reality check p 0.48, SPA p 0.10. The best configuration
(gap below -75 bp, out at 10:00) has 88 trades, below the protocol's 100. Under `classify` it is Inconclusive.

### 3. The protocol at work: stability, the validation gate, the holdout lock, a rerun

`gap75.json` is the best configuration of example 2: `{"symbol": "SPY", "entry": {"type": "time", "at": "09:31"}, "direction": "long", "filters": [{"feature": "gap_bp", "max": -75}], "exit": {"at": "10:00"}}`.

```
$ python -m strata.lab stability gap-down-long gap75.json
{
 "stable": false,
 "share_positive": 1.0,
 "neighbours": 2,
 "missing": 0,
 "own_mean_bp": 15.250197118014414,
 "neighbour_median_bp": 6.9429167562571195,
 "own_over_median": 2.1965115892064495
}
$ python -m strata.lab evaluate gap75.json --split validation --family gap-down-long
{
 "refused": "This configuration is not a registered candidate of the family 'gap-down-long': validation is evaluated for registered candidates only."
}
$ python -m strata.lab register gap75.json --family gap-down-long
{
 "candidate": "c-f0d5f5e298e556ad",
 "family": "gap-down-long",
 "spec_hash": "f0d5f5e298e556ad",
 "development_evaluation": "e0000022",
 "holdout_spent": false,
 "frozen": false
}
$ python -m strata.lab evaluate gap75.json --split validation --family gap-down-long --quick
{
 "id": "e0000027", "family": "gap-down-long", "split": "validation", "status": "ok", "spec_hash": "f0d5f5e298e556ad",
 "data_fingerprint": "006073c4ed9624c4", "candidate": "c-f0d5f5e298e556ad", "error": null,
 "metrics": {"trades": 70, "mean_bp": -11.239, "mean_bp_2x": -12.238, "mean_bp_4x": -14.237, ..., "win_rate": 0.371, ...,
             "exits": {"stop": 0, "target": 0, "time": 70, "eod": 0}, "sessions": 748, "seconds": 0.142},
 "years": {"2022": -14.796, "2023": 1.138, "2024": -6.644}
}
$ python -m strata.lab evaluate gap75.json --split holdout --family gap-down-long
{
 "refused": "Holdout is not evaluated by a research role."
}
$ python -m strata.lab rerun e0000022
{
 "rerun_of": "e0000022", "new_id": "e0000028", "seconds": 0.64, "same_data": true, "same_code": true,
 "figures": {"trades": [88, 88], "mean_bp": [15.250197118014414, 15.250197118014414], ...},
 "vectors_identical": true,
 "figures_identical": true
}
$ python -m strata.lab verify
{"registry.jsonl": {"lines": 28, "intact": true}, "candidates.jsonl": {"lines": 1, "intact": true},
 "access.jsonl": {"lines": 3, "intact": true}, "grids.jsonl": {"lines": 1, "intact": true}, "intact": true}
```

Reading: the best configuration sits on a peak (its 15.3 bp is 2.2x its neighbours' median; the rule allows 2x). Validation
was refused until it was registered as a candidate, and then it lost 11.2 bp per trade over 70 trades on 2022-2024 (the
first 5 sessions of 2022 embargoed): a textbook overfit peak. The holdout request was refused and recorded. The rerun
reproduced every figure and the per-session vector exactly, and was itself recorded as a trial (row 28).

## Checks run on the real history (sandbox)

- Dividends: on SPY's 43 ex-dividend sessions the mean opening gap against the raw previous close is -39.8 bp; against the
  dividend-adjusted previous close (`gap_bp`) it is 0.4 bp (4.0 bp on the other sessions either way).
- Calendar: 2,751 sessions, 22 shortened (the first is 2016-11-25), each with its last bar at minute 209 (12:59); no print
  after an early close was found.
- Kernel: the compiled (numba) and pure-Python execution paths gave identical entries, exits and reasons on IWM VWAP fades
  (2,328 trades), QQQ previous-day breaks with a trailing range stop (2,369) and an SPY relative-strength clock entry with
  streak and VIX filters (739).

## Measured speed (sandbox, this Mac, 2026-12-11)

- Data: build of the arrays from the store 0.75-1.36 s (two builds); warm load from the disk cache 0.007-0.038 s.
- One configuration over all 2,751 sessions: 3.7-4.3 ms (opening-range break with stop) and 2.5-2.7 ms (clock entry,
  trailing ATR stop), best of 5, two runs.
- A grid of 1,200 configurations on development (opening-range break, stop, target, direction, exit time), evaluated and
  recorded: 2.1-2.6 s (two runs).
- A single full evaluation (10,000 bootstrap draws for net and excess, 1,000 placebos): 0.7-0.9 s.
- An options plan on the development options split (0DTE ATM call 09:45 to 11:00): 5.4 s, 232 trades, in the plan engine.

## Not done / limits

- No overnight holding (the protocol allows it only when a hypothesis says so; the dividend-adjusted previous close is
  loaded, the evaluator refuses `overnight: true`).
- One trade per session per spec.
- The drift baseline of a trade that exits on a stop or target uses the open of its exit minute, not the intrabar fill price.
- The loader subtracts dividends from the previous close assuming the store's prices are split-adjusted only (it is "split"
  for SPY, QQQ and IWM in this store); a dividend-adjusted store would be double-counted.
- The placebo moves the real trades' (entry minute, exit minute, direction) to random sessions with time exits at the
  trade's actual exit minute; it does not replay stops on the placebo sessions.
- Custom-signal perturbation cannot catch a no-trade decision that depends on later bars of the same session.
- The perturbation check assumes a custom signal reads only the data it is given; one that reads the store itself is not caught.
- Options: the per-session vector is the net dollars of trades entered each session; the protocol's list of incomplete
  option sessions is left to the plan engine's coverage rules; the embargo uses the exchange calendar.
- The prospective hand-off records the frozen candidate in the lab registry and evaluates it on stored sessions after
  2026-12-10; it does not create a `research.forward` experiment (that module freezes engine strategy configurations, not
  lab specs).

## In the application

The lab is reachable from the assistant inside Strata (and any assistant connected through the MCP server) as seven tools,
and from a page as routes under `/api/lab`. A request such as "Find potentially profitable intraday strategies for SPY,
explain your hypotheses, test them, reject bad ones, and show me the strongest remaining candidates" becomes a bounded
investigation whose whole record is saved.

| file | what it does |
|---|---|
| `lab/investigate.py` | the investigation: start, run a family, validate a candidate, conclude; the user's holdout (`spend_holdout`); `rerun` |
| `lab/tools.py` | the tools (`LAB_TOOLS`, plain JSON in and out, errors returned as `{"error": {...}}`, every result under 8,000 characters), `toolkit_method` for the toolkit, `call` for a caller without one |
| `lab/guide.py` | `lab_guide`: the spec language, the protocol in short, how an investigation runs, its limits (about 930 words) |
| `api/lab_api.py` | the routes of the findings page; `listing` is the one list of findings: the Discover page and the assistant's `lab_findings` read it (V13 fix 6), so both have the same rows (duplicates merged), the same order (a finding that reversed in validation after every other) and the same counts (trials = the registry's distinct configurations); the tool keeps fewer fields per row and at most 30 rows |

### An investigation

- Limits are fixed by `lab_start`: by default at most 8 hypothesis families, 4,000 configurations, 300 seconds of calculation and
  3 candidates per family. A caller may lower them; the hard caps are 12 / 10,000 / 900 s / 3. A grid larger than what is left,
  or whose estimated time exceeds the seconds left, is refused before it runs; one family's grid holds at most 2,500
  configurations. Time is measured and charged after each call (a call that is running is not stopped, so the seconds used can
  end a little above the limit; every later call is then refused).
- Storage. Every evaluation goes to the shared registry `<data>/lab` with the family `<investigation>:<name>` and the team
  `investigation <id>`, so the program-wide trial count, the cross-family candidate limit, Benjamini-Hochberg across candidates and
  the deflated Sharpe ratio count every configuration any investigation ran. `<data>/lab/investigations/<id>/events.jsonl` is the
  investigation's own append-only, hash-chained record (start, each family with its pre-registration and figures, each
  candidate, the conclusion, a holdout); `state.json` beside it is a summary for listings rebuilt from the events.
  `<data>/lab/calendars/` keeps the session dates of each split (the registry stores vectors without dates) for charts. A record
  merged from team registries has no calendar for some splits; `Lab.calendar` then takes the dates from the lab's data cache of
  the same fingerprint (`<data>/cache/lab/<fingerprint>/calendar.npz`) through the split's mask, embargo included, and the routes
  use dates only when their count equals the vector's length (users r2 A15: a validation curve was drawn against session
  numbers read as Unix seconds, "31 Dec 1969").
- A record that cannot be added to (`Lab.read_only()`: a merged program record, `program.json`) refuses `lab_run_family` before any
  calculation, and writes the refusal into the investigation's own record as a `refused` event carrying the pre-registration
  (hypothesis, mechanism, refutation, base, grid) and the reason. `GET /investigations/{id}` gives `refused` ({reason, time,
  families}) and `read_only`; `GET /investigations` gives each row's `refused` reason; `GET /summary` gives `read_only`, and the
  Discover page then disables its question box and says why (users r2 A16: a refused investigation read "not concluded yet").
- `lab_run_family` needs the pre-registration (hypothesis, mechanism, refutation: refused when any is empty), runs the whole grid on
  development, finds the stable regions by the protocol's rule over the whole grid (positive, at least 60% of one-step neighbours
  positive, at most twice their median; stable neighbours form a region), evaluates the centre of the largest region in full
  (bootstrap interval, excess over drift, placebo, cost stress, years; with no region, the best configuration, said so) and the
  family-wise SPA / reality-check p-values. A family name runs once; the same base and grid twice in one investigation is refused.
- `lab_validate` registers a configuration of the family's grid as a candidate (registry limits apply), gives it a full
  development report if it had none, and evaluates validation once.
- `lab_conclude` classifies every family's candidates (or its centre, when none was put forward) with `leaderboard.evidence_from`
  and `leaderboard.classify`, writes one finding per family (rejected ones included) with every field of section 20 plus the
  investigation, the refutation, the grid and the holdout status, and returns the summary to report. The reviewer field is the
  lab's automatic check of the figures and says that it is not an independent human review.
- The holdout is not a tool. `POST /api/lab/findings/{id}/holdout` with `{"confirm": "evaluate the holdout once"}` (optional
  `review`, `token`) freezes the finding's validated candidate (the review reference is the user's words, or the record of their
  confirmation), evaluates it once through the evaluation-officer role (the registry records the access), classifies the finding
  again and saves it. It is offered only for a finding that is "Promising but unvalidated" (the one class the holdout can
  change) AND whose validation passed when the evidence is read again at that moment (`leaderboard.validation_passed`, see
  "Rules changed on 2026-12-11"); spent on any other it would decide nothing and would spend the holdout of later candidates of
  the same skeleton.

### Routes (`/api/lab`)

`GET /findings?class=&search=` (class, title, family, team, investigation, trial counts, headline figures), `GET /findings/{id}`
(the record, and charts: per-year bars of every split evaluated, the cumulative net return of each split at most 500 points with
dates, the heat map of its family's grid through the finding's configuration, cost stress; whether the holdout can be spent),
`GET /investigations`, `GET /investigations/{id}` (families with their regions, candidates, conclusion, budget, chain check),
`GET /summary` (families, configurations, candidates, holdouts spent, findings by class, `read_only`), `POST /findings/{id}/holdout`,
`POST /rerun/{evaluation_id}` (evaluates again, recorded, and says whether every figure and the vector reproduced; a holdout is
never run again). The read-only routes create nothing and answer an empty lab with empty lists and zero counts. `/summary`,
`/findings` and `/findings/{id}` are kept per state of the lab's files (size and modification time of the registry, candidates,
access, grids, `program.json`, every findings file, every investigation's events and every calendar): any write is a new state
and is calculated again (users r2 C1: about a second each on every request, three for a finding page).

What the summary counts (V13 fix4). `families` is the number of hypothesis families: a family with a written finding, or one in
an investigation not yet concluded. Not counted, and listed in `families_not_counted` with the reason: the families of a merged
source whose folder name says SUPERSEDED (a superseded copy of a team's registry, kept for the record; the current copy is counted
under the team's name), and recorded families with no finding and no open investigation (a smoke or probe check of the harness).
`families_recorded` is every family name in the registry. `configurations` (distinct spec hashes) and `rows` (every evaluation)
count everything, the superseded copy and the checks included: every configuration tried counts against the search. `candidates`
and `validated` leave out the superseded copy's (`candidates_recorded` counts all). On tonight's merged record: 168 hypothesis
families (180 names: 10 superseded, `smoke` and `E2-options-structures/probe-straddle`), 18,944 configurations, 20,230 rows,
24 candidates (26 recorded), 20 evaluated on validation, 190 finding files (148 Rejected, 40 Inconclusive, 2 Exploratory) shown as 177 rows once duplicates are merged (143, 33, 1; see below), no holdout.

A finding's page also gets: `charts.heatmap_missing` (why there is no map: an options plan, a single configuration, a configuration
outside every recorded grid), `charts.stability_now` (the protocol's neighbourhood rule applied by the server to the recorded
development rows), `search` (the registry's counts now beside the ones the finding recorded when it was written), and `pair` for a
market-neutral pair (`classification_reasons[0]` starts "OFFICER JUDGMENT: Market-neutral pair"): the figures attached to such a
finding are one leg's, and `pair` carries the pair's own development figures, cost stress and placebo from `sensitivity.pair_*`.

One source for the counts (V13 fix4, second pass; users r1 A12, items 87-90 and 189). Every count and family-wise figure a page
shows as current comes from the registry as it is now; what a finding recorded when it was written is kept and labelled as such.
- `GET /findings` (`lab_api.listing`): `trials_family` / `trials_program` are the registry's distinct configurations now (the
  headline's source); `trials_family_when_written` / `trials_program_when_written` are the record's. A finding whose validation mean
  has the opposite sign of its development mean has `reversed_in_validation: true` and is listed after every finding that did not
  reverse, whatever its class (then class in the protocol's order, then rows under 100 development trades). Findings of one family
  that record the same configuration (spec hash) on each split with the same class and the same figures are one row, the other ids
  in `also_recorded_as`; on the merged record 13 such pairs (`cand-...` and its family's `fam-...`): 190 finding files, 177 rows.
  `total` counts rows, `total_recorded` the files; the summary's `findings` and `by_class` count rows, `findings_recorded` the files.
- `GET /findings/{id}`: `search.family_wise_now` is the family-wise test (`stats.family_test`, Hansen's SPA and White's RC, seed
  fixed) over the family's development rows now, with this configuration's own max-statistic adjusted p (`own_p`, what the class
  rule reads) and `trials` (evaluations, a repeated configuration counted again). On `cand-A1-qqq-hv-fade` it reproduces the
  record's figures exactly (SPA 0.267, RC 0.0315, own 0.275 over 163 evaluations). The largest family (2,308 evaluations) takes
  about 4 s the first time; the result is memoised per registry size. `reversed_in_validation` is set on the finding as well.
- `GET /investigations` and `/investigations/{id}`: `evaluations` (every row, what the budget counts; the same number as
  `configurations_used`) and `configurations` (distinct spec hashes): one configuration evaluated on development and on validation
  is one configuration and two evaluations.
- `GET /page-of/{id}`: where a lab id has its page: a finding id gives `/discover?finding=<id>`, an investigation id
  `/discover?investigation=<id>`, an evaluation id the finding that records it on one of its splits; anything else is a 404. The
  result page `/r/<id>` asks it after its own 404, so the lab ids the assistant quotes open their pages.

A research team's custom signal is a function registered only in the process that ran it. Reading its recorded configurations
does not need the function: `strategy.normalise(spec, require_registered=False)` lays the spec out for hashing, and
`robust.stability` and `robust.heatmap` use it, so the neighbourhood rule and the map work on recorded rows in any process
(117 of the 130 custom-signal findings of the merged record get a map; the other 13 are configurations outside every recorded
grid, and the page says so). Evaluating a custom spec still needs the function. This is why the final officer's re-classification
recorded "corrected stability: None" for the QQQ noise band (`cand-A2-qqq-noise-band`): it ran where `a2_band` was not registered.
Applied to the same recorded rows, the rule gives a plateau (8 of 10 one-step neighbours positive, own result 1.15 times their
median), the same as the team's own figure; the record is not rewritten, the page shows both.

Where the record and the report are. The merged research record of 2026-12-11 is kept outside the repository, in the scratch
folder of that night's session (`lab_final/registry`); a copy placed at `<data>/lab` is what the Discover page reads. The report
for the owner is `docs/v13_evidence/lab/RESEARCH_REPORT.md` with `docs/v13_evidence/lab/LEADERBOARD.json`; the page does not link
them (it links nothing it cannot open).

### Two real investigations (sandbox `mk_sandbox.sh lab-app`, 2026-12-11)

Data fingerprint `006073c4ed9624c4` (the stored history, SPY). Run through the tool functions (`tools.call`), the assistant
played by hand. In the first, the driver validated each family whose centre was positive on development; the guide now says to
validate only a configuration whose development figures already pass (the second investigation follows that rule). Both
validations are recorded trials. Output of `lab_conclude` of the first, as returned:

```
{
 "investigation": "i20261211-a414d7",
 "summary": "Investigation i20261211-a414d7: SPY intraday: gap-up fade and VWAP stretch fade. 2 hypothesis families, 124 configurations evaluated by this investigation (124 in the whole program), 2 candidates taken to validation, 2.9 s of calculation.\nTried and judged:\n- gap-up-fade (75 configurations; family-wise SPA p 0.792): Inconclusive, because 65 trades on development (fewer than 100). Candidate made 2.19 bp per trade after costs on development over 65 trades (95% interval [-20.32, 29.98]); on validation -1.53 bp (adjusted p 0.852, positive in 1 of 3 years).\n- vwap-fade (45 configurations; family-wise SPA p 0.287): Rejected, because indistinguishable from zero on development (one-sided p = 0.17328267173282672). Candidate made 3.78 bp per trade after costs on development over 286 trades (95% interval [-4.06, 11.91]); on validation -3.37 bp (adjusted p 0.852, positive in 0 of 3 years).\nNothing remains above Inconclusive: no family produced evidence the protocol accepts. Every family's record is kept, the rejected ones included.\nNo class promises profit; every figure is a simulation on recorded history.",
 "families": [
  {"family": "gap-up-fade", "class": "Inconclusive", "reasons": ["65 trades on development (fewer than 100)"], "finding": "i20261211-a414d7-gap-up-fade",
   "candidates": [{"candidate": "c-7bf466486765d5f3", "class": "Inconclusive"}]},
  {"family": "vwap-fade", "class": "Rejected", "reasons": ["indistinguishable from zero on development (one-sided p = 0.17328267173282672)"], "finding": "i20261211-a414d7-vwap-fade",
   "candidates": [{"candidate": "c-edd953ba9d289b69", "class": "Rejected"}]}
 ],
 "findings": ["i20261211-a414d7-gap-up-fade", "i20261211-a414d7-vwap-fade"],
 "trials": {"investigation": 124, "program": 124},
 "holdout": "not offered to the assistant; the user spends it from the findings page"
}
```

(The family lists are reflowed onto fewer lines; the values are as returned.) The families: gap-up fade = short at 09:31 after a
gap up of at least 20-100 bp, out at 10:00-close, stop 0.25-1% (75 configurations; 22 positive after costs; three stable
"regions" of one configuration each); VWAP fade = fade a close 20-80 bp from the running VWAP between 10:00 and 15:00, out at
12:00-15:55, stop 0.25-1% (45; 15 positive; one region of 5). Wall time of the whole script, data load included: 5.3 s
(`time`: real 5.59 s); calculation charged to the investigation: 2.9 s.

The second investigation ran in the same lab afterwards (late-day momentum: follow the sign of the first 15-90 minutes from
15:00-15:45 to 15:55 or the close, 32 configurations, none positive after costs; previous-day break followed, 27). Neither
centre passed development, so neither was validated. Its summary, as returned:

```
Investigation i20261211-f45c95: SPY intraday: late-day momentum and previous-day breaks. 2 hypothesis families, 61 configurations evaluated by this investigation (185 in the whole program), 0 candidates taken to validation, 2.2 s of calculation.
Tried and judged:
- late-momentum (32 configurations; family-wise SPA p 1.0): Rejected, because not positive on development after costs. Its reported configuration made -0.36 bp per trade after costs on development over 1489 trades (95% interval [-1.29, 0.62]).
- prev-day-break (27 configurations; family-wise SPA p 0.316): Rejected, because indistinguishable from zero on development (one-sided p = 0.3982601739826017). Its reported configuration made 0.42 bp per trade after costs on development over 1170 trades (95% interval [-2.64, 3.54]).
Nothing remains above Inconclusive: no family produced evidence the protocol accepts. Every family's record is kept, the rejected ones included.
No class promises profit; every figure is a simulation on recorded history.
```

Wall time 3.7 s (real 3.94 s). The routes were then read on the same lab with FastAPI's TestClient: `/summary` gave 4 families,
185 configurations, 2 candidates, 0 holdouts spent, 3 Rejected and 1 Inconclusive; `/findings/{id}` answered in 0.18 s (30 KB,
cumulative series of 1,511 and 748 sessions cut to 500 points with dates); `POST /rerun/e0000076` reproduced every figure and the
vector (`same_code` false: the lab's code fingerprint hashes every file of `lab/`, and these application files were edited after
the run). No holdout of the stored history was evaluated: the holdout route was exercised on synthetic bars only.

### Not done / limits

- The tools are not yet registered in `plan/toolkit.py`, `mcp_server.py` and `api/app.py` (shared files): the patches are with the
  lead engineer. No page draws these routes yet.
- A lab calculation runs in the process that calls the tool (the MCP server or the application), not in the toolkit's worker pool:
  the investigation's seconds limit is checked before each call and charged after it, but a running call is not stopped and has
  no memory limit (measured: a 75-configuration grid with its centre and family test, 1.2 s).
- The family-wise bootstrap grows with the grid: a family of 2,500 configurations needs a few hundred MB and several seconds
  (estimated, not measured on the real history).
- The lab's code fingerprint covers every file of `lab/`, so editing an application file (tools, guide, investigate) makes a rerun
  report `same_code: false` although the evaluator did not change.
- Class reasons carry the p-value as `classify` writes it (unrounded).
