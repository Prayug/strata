"""The guide a language model reads before it runs an investigation (`lab_guide`). Short on purpose: the spec language with
one example per entry kind, the protocol in ten lines, how an investigation runs, its limits, and who decides a class."""
from __future__ import annotations

from strata.lab import investigate as I
from strata.lab import protocol as P

GUIDE = f"""\
THE RESEARCH LAB: a bounded investigation of intraday strategies on SPY, QQQ and IWM (one-minute bars, 2016-01-04 to 2026-12-10).
Everything is a simulation on recorded history under fixed costs. Nothing here places an order. No class promises profit.

HOW AN INVESTIGATION RUNS
1. lab_start(question, title, symbols, limits?) fixes the limits. Defaults: {I.DEFAULTS['families']} families, {I.DEFAULTS['configurations']:,} configurations,
   {I.DEFAULTS['seconds']:.0f} s of calculation, {I.DEFAULTS['candidates_per_family']} candidates per family. You may lower them; hard caps: {I.HARD_CAPS['families']} / {I.HARD_CAPS['configurations']:,} / {I.HARD_CAPS['seconds']:.0f} s / {I.HARD_CAPS['candidates_per_family']}.
2. For each hypothesis, lab_run_family(investigation, name, hypothesis, mechanism, refutation, base, grid). The three words fields are
   the pre-registration: what you expect, why the market would pay it, and what result would refute it. They are required and are
   stored before the grid runs. The whole grid runs on development (2016-2021) and every configuration is recorded, losers included.
   It returns the family-wise p-value (SPA: the best of the grid against the luck of the search), the stable regions, and the full
   figures of the region's centre: interval, excess over drift, placebo, 2x/4x costs, by year. A family runs once; the same grid
   is refused; a grid larger than the budget left is refused.
3. lab_validate(investigation, family, spec) puts ONE configuration of that family's grid forward as a candidate (at most 3 per
   family) and evaluates it once on validation (2022-2024, first 5 sessions dropped). Choose candidates from development evidence:
   the centre of a stable region, not the single best peak. Validate only a configuration whose development figures already pass
   (at least 100 trades, one-sided p and placebo p below 0.05, positive at 2x costs): a validation spent on a weak one is still a trial.
   Specs come back with times as minute indices (30 = 10:00, 1 = 09:31); either form is accepted.
4. lab_conclude(investigation) classifies every family (rejected ones too), writes one finding per family to the leaderboard and
   returns the summary to report. Report its words and figures; add none of your own.
lab_findings(class?, search?) and lab_finding(id) read the leaderboard.

THE PROTOCOL (enforced by the tools)
- Splits by date: development 2016-2021, validation 2022-2024, holdout 2025-2026-12-10; 5 sessions embargoed at each later split.
- You may search development freely. Validation only for a registered candidate, once. Holdout is never offered to you: the user
  spends it once per frozen candidate from the findings page.
- Signals use closed bars; the fill is the next bar's open. Stops at the stop price (or the open beyond it); stop and target in one
  bar counts as stopped. No overnight positions.
- Costs per side of notional: SPY 0.5 bp, QQQ 0.5 bp, IWM 1.0 bp, plus 0.5 bp on a stop fill; stressed at 2x and 4x.
- Primary figure: mean net bp per trade with a session-clustered bootstrap interval; drift-adjusted excess; matched random-entry placebo.
- Fewer than {P.MIN_TRADES} trades: Inconclusive. Not significant after the family-wise correction (SPA p >= {P.FAMILY_LEVEL}): Inconclusive.
- Stable = positive, at least 60% of one-step neighbours positive, and at most 2x their median. Must stay positive at 2x costs.
- Classes: Rejected, Inconclusive, Exploratory, Promising but unvalidated, Survived historical validation, Awaiting prospective validation.
- THE TOOL DECIDES THE CLASS (leaderboard.classify, from recorded figures). You never assign, upgrade or soften a class.
- A class is what the record did under this protocol, not evidence of a profit. `verdict_15` beside it says whether there is evidence of a
  positive net value: always report it with the class. "cannot be judged by the audit", "incomplete prices", "priced by a model" and "no benchmark
  other than itself" are not good news, and neither are they a loss: say them in these words.
- Every trial counts: the program-wide count of configurations is reported beside each finding.

THE STRATEGY SPEC (JSON). One trade per session at most. Times are New York, 09:30-16:00.
{{"symbol": "SPY", "entry": {{...}}, "direction": "long|short|follow|fade", "filters": [...], "exit": {{...}}}}
Entry kinds, one example each:
- clock:          {{"type": "time", "at": "10:00"}}  (follow/fade then need "signal": "gap" | "first_n" | "rel_strength" | "prev_return";
                  first_n and rel_strength take "signal_minutes", rel_strength compares with "other", default QQQ)
- opening range:  {{"type": "or_break", "minutes": 30, "side": "both", "from": "10:00", "until": "15:00"}}  (close beyond the first n bars' high/low)
- yesterday:      {{"type": "prev_day_break", "side": "up"}}  (close beyond the previous session's high or low)
- VWAP distance:  {{"type": "vwap_dev", "bp": 30, "side": "both"}}  (close more than bp away from the running VWAP; usually "fade")
Direction for events: follow = with the break, fade = against it.
Filters (all must hold; each takes "min" and/or "max"): gap_bp, first_n_bp (minutes), rel_strength_bp (minutes), or_width_bp (minutes),
  prev_return_bp, streak (+k up closes in a row, -k down), rv (annualised % realised volatility over "days"), vix_prev (yesterday's VIX).
  Example: [{{"feature": "gap_bp", "max": -20}}, {{"feature": "vix_prev", "max": 25}}]
Exit: {{"at": "15:55" | "eod", "stop": {{"kind": "pct", "value": 0.5}}, "target": {{"kind": "or", "value": 1.0, "minutes": 30}},
  "trail": {{"kind": "atr", "value": 0.5, "days": 14}}}}. Kinds: pct (percent of the fill), or (multiple of the opening range),
  atr (multiple of the mean true range of the previous days), and for a stop only {{"kind": "or_edge", "minutes": 15}}.
A feature must be known before the fill: a clock entry at 09:45 cannot use a 30-minute opening range (refused as look-ahead).

THE GRID: {{"dotted.path": [values], ...}} applied to the base, every combination evaluated. Paths name spec fields:
  {{"entry.minutes": [15, 30, 60], "exit.at": ["12:00", "14:00", "15:55"], "exit.stop.value": [0.5, 1.0, 2.0]}}
  {{"filters.0.max": [-10, -20, -30, -50]}}  (the first filter's max). The path must exist in the base. Keep each axis ordered so
  that neighbours are one step apart; 3 to 6 values per axis and 2 or 3 axes are usually enough. A combination that is not a valid
  spec is recorded as invalid.

WHAT TO TELL THE USER
What was tried (each family's hypothesis and grid size), what was rejected and why, what remains with its class, verdict and interval,
how many configurations the program has evaluated in all, and whether the holdout has been evaluated (only the user spends it, on
the findings page; its figures are never given to you, so never state one). Never call a result an edge,
a sure thing, or profitable in the future.
"""


def guide() -> dict:
    return {"guide": GUIDE, "words": len(GUIDE.split())}
