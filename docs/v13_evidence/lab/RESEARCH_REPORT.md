# Strata V13 research programme: final evaluation (2026-12-11)

## 1. The answer

**No convincing edge was found.** Nine teams tested 168 hypothesis families on SPY, QQQ and IWM. No finding is above
**Exploratory**, and nothing is holdout-eligible. The holdout (underlying 2025-01-02 to 2026-12-10, options 2026) is still
unspent: no one evaluated it tonight, and no access log holds a holdout line.

Final classes over the 190 findings of the first officer's list: **Exploratory 2, Inconclusive 40, Rejected 148**. The two
Exploratory findings are the same strategy, the SPY/QQQ relative-volume pair (as a candidate and as its family). It reaches
"Promising but unvalidated" if the rules are applied to it by hand. I lowered it by judgment, because on validation its
return hedged for the QQQ/SPY beta is indistinguishable from zero (section 5.2).

The most consistent out-of-sample number in the programme is the QQQ noise-band rule: validation +5.66 bp per trade
(CI 0.91 to 10.49, p 0.011, positive in all three years). Its class is **Inconclusive** under the corrected rules,
because the rule the team registered did not pass the family-wise correction on development. Its own adjusted p is 0.2355;
the 0.0495 belonged to a neighbouring cell. That validation figure is also **not a blind test**: a skeptic computed it
before it was recorded (section 5.1).

Every figure here is a simulation on recorded history under the protocol's assumptions
(`/private/tmp/claude-501/s/257825369439/scratchpad/LAB_PROTOCOL.md`). A class describes what that history did. It is not a
forecast and promises no profit. The protocol's own limitation stands: earlier versions of Strata and its user have looked at
all of these years for other questions, so the holdout is untouched by this programme but not by all eyes.

## 2. The record

The final record is `/private/tmp/claude-501/s/257825369439/scratchpad/lab_final/registry`. It was merged with the corrected
`python -m strata.lab merge` from COPIES of the ten team registries: the nine teams plus E2's superseded registry, which
re-ran the same configurations with the repository's code. The originals in `.../scratchpad/lab_run` were not modified.

| | count |
|---|---|
| source registries verified with the corrected `verify` | 10 of 10 intact |
| hypothesis families | 168 |
| family names in the record | 170 (adds E1's `smoke` and E2's `probe-straddle`), or 180 counting E2's superseded copy as its own source |
| registry rows | 20,230 (20,226 before tonight, plus the 4 validations run tonight) |
| distinct configurations (the trial count the corrected harness uses) | 18,944. 247 configurations were evaluated by two sources and count once. |
| candidate records | 26 (24 distinct: E2's two iron flies are in both E2 registries). Counting each D pair as one, that is the first officer's 22. |
| validation rows | 28: 22 ok and 6 failed. The 6 are the evaluations the defect aborted; they are kept. |
| holdout rows | 0 |
| holdout lines in the access logs | 0 in each of the ten team logs, in the first officer's merge and in the final merge |

Integrity caveat: these registries were written before the head files of review item M2 existed, so `verify` reports
`last_line_covered: false` for them. An edit to, or removal of, the last line of a team file written before tonight could not
be detected. Every hash chain is intact.

## 3. The defect that aborted six validations, now corrected

`strategy.check_custom` checks that a custom signal does not read the future. One of its tests reruns the signal on a
history cut after a random session and compares the result with the entries that were traded. On validation the evaluator's
view keeps the 2016-2021 sessions for trailing windows, and the split mask sets those sessions to "no trade". The rerun on
the cut history is unmasked. So every custom signal that traded at all before 2022 differed on those sessions and was refused
as "reads the future".

This aborted six candidates: A2 noise band, B1 close location, B2 VWAP-band touch, C's custom regime rule, D relvol's SPY
leg and F-ml's 10:00 logit. The same comparison was also sensitive to sessions removed by filters.

The live harness still had the defect. It is corrected in `backend/strata/lab/strategy.py`: the cut-history rerun is now
compared with the same signal on the whole history, before the mask and the filters. The other test, which replaces bars
after each decision with noise, is unchanged.

Regression test: `backend/tests/test_v13_fix4_lab_custom_validation.py`, on synthetic data, 3 tests. They show that an
honest custom signal registered on development is evaluated on validation, that the check ignores masked sessions, and that
a signal that reads the session's close is still refused on validation. Against the frozen harness, 2 of the 3 tests fail,
as intended; the third pins behaviour that must stay. With the related lab tests (`test_v13_lab_registry`,
`test_v13_fix3_lab_protocol`, `test_v13_fix3_lab_merge`, `test_v13_lab_execution`), all 81 tests pass.

## 4. Validations run tonight (once each, exactly as registered, recorded)

Each was run with the live harness on a sandbox copy of the stored data (data fingerprint 006073c4ed9624c4, the same as the
development rows), into the team's copied registry, and then merged. Every one passed the corrected look-ahead check.

| candidate | validation (2022-2024 after the 5-session embargo), net of 1x costs | blind? |
|---|---|---|
| A2 QQQ noise band (A2-timeofday/e0002125) | 544 trades, **+5.66 bp** (CI 0.91 to 10.49), p 0.0114. Excess over drift +5.64 (CI 1.13 to 10.44). Placebo p 0.021. 2x +4.32, 4x +1.65. Years: 2022 +8.72, 2023 +3.48, 2024 +4.81. Top 5 days removed: +3.29. | **No.** A confirmation of the A2 skeptic's look (+5.66, p 0.0096). |
| D relvol pair, SPY leg (e0007060) and QQQ leg (e0007061) | Pair: 118 trades, **+2.20 bp** of gross notional (CI -1.01 to 5.18), p 0.074. Years: 2022 +3.05, 2023 +2.12, 2024 +1.01. Beta-hedged +0.97 (CI -1.14 to 3.03), p 0.18. 2x +1.19, 4x -0.81. Legs: SPY -11.06, QQQ +15.45 bp. | **No.** A confirmation of the D skeptic's look (+2.20, p 0.07). |
| B1 QQQ after a low close (e0003529) | 165 trades, **+2.78 bp** (CI -13.25 to 20.08), p 0.37. Placebo p 0.42. 2x +1.78, 4x -0.22. Years: 2022 -2.99, 2023 +10.43, 2024 +2.41. Top 5 days removed: -7.43. | **No.** A confirmation of the B1 skeptic's look (+2.78, p 0.37). |

The custom signal functions were loaded from the teams' own helper files, unchanged. D's helper forces the frozen harness on import, so for D only its two path lines and its frozen-path assertion were dropped before loading (`.../lab_final_work/officer_final/run_val.py`).

Each recorded figure equals the skeptic's earlier look. The configurations were not changed, so the look selected nothing.
But these are confirmations, not blind tests.

Not run, and why:
- **B2 VWAP-band touch:** killed on development (p 0.062; negative without its 12 best trades, 10 of them in Feb-Apr 2020).
- **C custom regime rule:** negative on development (-2.93 bp, 406 trades).
- **F-ml 10:00 IWM logit:** killed on development. 61% of its profit came from 39 trades in Feb-Apr 2020, and its own
  family-adjusted p is 0.603.
- **F-ml pooled IWM 15:00 model:** killed on development. The same procedure loses at 14:45 and 15:15.

Running any of these four now would add a trial and could not lift its class.

## 5. The leads that remain

### 5.1 QQQ noise-band continuation: Inconclusive

- **Rule.** QQQ only. Let D be the mean of |daily close / daily open - 1| over the previous 20 sessions.
  - The upper band at minute t is max(open, adjusted previous close) x (1 + D x sqrt((t+1)/390)). The lower band is
    min(open, previous close) x (1 - D x sqrt((t+1)/390)).
  - Every 15 minutes from 10:00 to 15:30, a one-minute close beyond a band triggers an entry in the direction of the
    break. The fill is the next bar's open. Only the first break counts.
  - The stop is 0.15 x ATR(14 days). Otherwise exit at the session's close.
  - Spec hash c7f9d75b62ea20f4.
- **Development (2016-2021).**
  - Return: 1,050 trades, +4.23 bp (CI 1.27 to 7.21), p 0.0028. Excess over drift +4.13. Placebo p 0.006.
  - Costs: 2x +2.89, 4x +0.21.
  - By year: 2016 +1.45, 2017 +4.11, 2018 +13.59, 2019 -0.27, 2020 +3.23, 2021 +3.31.
  - Top 5 days removed: +2.58.
- **Validation:** section 4. +5.66 bp, p 0.011, 3/3 years, placebo p 0.021. It is a confirmation of a look.
- **Corrected chance figures.**
  - **Family-wise, the configuration's own adjusted p is 0.2355** (rule H4). The family's 0.0495 belongs to a different cell:
    L=10 sessions, checks every 30 minutes, +5.47 bp. The team registered the centre of the region instead.
  - Program-wide BH over the 20 candidates with a validation p: 0.114.
  - Deflated Sharpe about 0 (annual Sharpe 1.03 against an expected maximum of 3.65 over 18,944 trials).
  - The corrected neighbourhood rule could not be established on the merged record (stability None). The team had 8 of 10
    neighbours positive, own/median 1.15.
- **Skeptic's strongest objection.** The family-wise pass exists only with the families split as the team split them;
  merged per the protocol it is about 0.053. The result depends on the best ~20 trades in both splits (without the best 20
  development trades: -0.37 bp). It does not transfer: SPY +1.86 bp, IWM -0.07 bp.
- **What would change the class.** Nothing in the stored history can lift it honestly. The development family-wise test is
  fixed, and re-registering the family's best cell now would be selection after seeing validation. Only new data can: a
  pre-registered prospective paper test of exactly this rule on sessions after 2026-12-10. The skeptic's scale estimate is
  about 940 trades (roughly five years) to tell 4 bp from zero at 80% power.

### 5.2 SPY/QQQ relative-volume pair: Exploratory (lowered by judgment from "Promising but unvalidated")

- **Rule.** At 10:00, find the stronger of SPY and QQQ (open to 09:59).
  - If its first-30-minute volume, relative to its own 20-session average, is at least 1.25x the weaker's, and the relative
    return exceeds 20 bp, go long the stronger and short the weaker, in equal dollars.
  - Fill at the next open; exit at the session's close.
  - Candidates c-54d0a9c47e4a068a (SPY leg) and c-b44f11790f60ff9a (QQQ leg).
- **Development.**
  - Return: 194 pair trades, +4.64 bp of gross notional (CI 2.16 to 7.05), p 0.0004. Pair placebo p 0.001.
  - Beta-hedged +3.81 (p 0.0025).
  - Costs: 2x +3.64, 4x +1.64 (p 0.096).
  - By year: 2016 -4.88, 2017 +5.46, 2018 +6.46, 2019 +2.50, 2020 +9.49, 2021 +2.94.
  - One-minute delay: +4.40.
  - Transfer: SPY-IWM +0.06, QQQ-IWM +2.06.
  - Neighbours: 5 of 5 positive, own 4.64 against a median of 3.38.
- **Validation:** section 4. +2.20 bp, p 0.074, 3/3 years; beta-hedged +0.97, p 0.18; 4x -0.81. It is a confirmation of a look.
- **Chance figures.**
  - Team-computed pair SPA: 0.013 over 144 pair cells, with this cell the best; 0.028 pooled with its related pair families.
    The corrected harness cannot compute a pair's own adjusted p.
  - The harness's BH treats the two legs separately: QQQ leg p_bh 0.29, SPY leg 0.98.
  - Deflated Sharpe about 0 (annual Sharpe 1.43 against 3.65 expected over 18,944 trials).
- **How the class was set.**
  - The harness classifies each leg as a directional strategy, so it calls the team's finding (which names the SPY leg)
    Rejected. That describes one leg, not the strategy.
  - Applied by hand to the pair, the corrected rules give "Promising but unvalidated": development passes, stability and 2x
    costs pass, and validation has the same sign without significance.
  - **I lowered it to Exploratory, for these reasons:**
    1. The validation's drift control fails. Hedged for beta it is +0.97 bp (p 0.18), against +3.81 bp on development. The
       same sign on validation is mostly QQQ's higher beta on days QQQ already leads.
    2. The volume filter is a side selector (192 of 194 development trades were QQQ-led). The same QQQ-led rule without it
       validated at +1.59 bp, beta-hedged +0.15 bp.
    3. The family-wise and placebo figures that carry the development pass were computed by the team, not by the corrected
       harness.
    4. It is negative at 4x costs on validation, and its deflated Sharpe is 0.
    5. Its validation is a confirmation of a look.
  - Even at "Promising but unvalidated" it would not be holdout-eligible. The corrected `spend_holdout` refuses a candidate
    whose validation is not significant after BH (review H2), and no holdout result could lift it to "Survived", which needs
    a significant validation.
- **Skeptic's strongest objection.** The filter mostly picks a side, and the result is a spike along the minutes axis
  (n=15: +2.03, n=45: +1.61).
- **What would change the class.**
  - A pair-level beta-neutral result that holds on new data.
  - A pre-registered test showing that the volume filter adds anything beyond plain QQQ-led days (out of sample it added
    about +0.1 bp).
  - At 2.2 bp, about 390 pair trades are needed, roughly 10 years at 39 a year. This is a weak lead.

### 5.3 Other findings at Inconclusive worth one line

| finding | evidence |
|---|---|
| A1 SPY gap-up (>= 50 bp) 15-minute range break, long to close | Development +12.51 bp (188 trades, p 0.025), own family-adjusted p 0.542. Validation +8.73 bp (94 trades, p 0.15, BH 0.44); 2024 -4.71. |
| D QQQ-led pair (built-in legs) | Pair SPA 0.053. Validation +1.59 bp (p 0.134), beta-hedged +0.15 bp. The QQQ leg's own family-adjusted p is 0.48. |
| B1 QQQ after a close in the bottom 20% of yesterday's range | Development +22.48 bp (239 trades, p 0.0075), own family-adjusted p 0.2235, 2020 alone +67.9 bp. Validation +2.78 bp, p 0.37, a confirmation of a look. |
| E2 SPY 0DTE iron fly, $6 wings, 14:00, held to expiration (PROVISIONAL, options engine 7.1.0) | Validation +616 bp of capital at risk; program BH 0.060 now that the superseded duplicate counts once (first officer 0.053). The profit exists only under the engine's cash settlement of physically settled options: closed at 15:59 it is -146 bp on validation. One validation year; placebo never run. |
| F-ml IWM models (10:00 logit, pooled 15:00) | Own family-adjusted p 0.603 and 0.1895. Killed on development (2020 concentration; isolated in decision time). Validation never run. |

## 6. What was tried, by family, and why it failed

The figures are the teams' and skeptics' recorded results, as checked by the first officer
(`.../scratchpad/lab_run/RESEARCH_REPORT.md`, sections 4 and 7). Rows are registry evaluations.

| team | families | rows | what was tried | outcome |
|---|---|---|---|---|
| A1 breakouts | 14 | 2,831 | Opening-range, previous-day, compression, volume and late breakouts; first-candle continuation | Range breakouts show no continuation even before costs. Held to the close, 10 of 12 symbol x range cells are negative gross. The first-candle follow (SPY +4.54, QQQ +4.88 bp on development) was negative on validation (-3.45, -1.22). The high-volatility fade (+29.4 bp) lost 14.3 bp on validation. |
| A2 time of day | 12 | 2,124 | First/last half hour, closing momentum, noise bands, half-hour map | Only the QQQ noise band is left (5.1). The half-hour map's best of 139 cells has adjusted p 0.89. |
| B1 daily reversion | 18 | 3,528 | Gap fades, after-weak-day longs, close location, streaks, VIX spikes | "After a weak day" effects were crash rebounds. SPY after a -50 bp day made +11.3 bp on development, 76% of it from 2020, and -7.1 bp on validation. The QQQ gap-down bounce lives inside the 09:31 bar: entering a minute later gives +0.47 bp; validation -3.74 bp. |
| B2 intraday reversion | 10 | 921 | VWAP bands, extreme moves from the open, failed breakouts | The VWAP-band fade (+3.39 bp, p 0.062) was carried by Feb-Apr 2020. Other families fell below 100 trades or failed correction. |
| C regimes | 72 | 2,314 | 6 intraday effects x 12 pre-session regimes | Nothing survived correction. Gap-down follow (+3.72 bp on validation) was negative on development (-6.67 bp). |
| D intermarket | 13 | 7,059 | Lead-lag, breadth divergence, relative-strength pairs | Minute-level lead-lag is real but tiny: SPY to IWM next-minute correlation 0.033, about 0.19 bp, a tenth of IWM's cost. No relative-move fade was positive after costs (0 of 360 cells). The relvol pair is 5.2. |
| E1 options, directional (PROVISIONAL) | 10 | 313 | Bought 0DTE/1DTE calls and puts by clock, moneyness, exits, morning direction | Every cell of the clock, moneyness, exit and opening-window families lost after costs. A round trip costs 6.8-6.9% of an ATM 0DTE premium. The morning-direction follow (+9.8% of premium in 2024) lost 11.0% in 2025. |
| E2 options, structures (PROVISIONAL) | 10 | 260 (+242 superseded) | Straddles, condors, flies, verticals, calendars, overnight | Short-premium profits held to expiration rest on the engine's settlement model. The 15:59 prints of a SPY ATM fly exceeded settlement value by $16.34 per unit in 2024. |
| F-ml | 9 | 634 | Regularised logit, ridge, lasso, boosted trees, pooled and rolling models | Rest-of-day direction is barely predictable (out-of-fold AUC 0.509-0.523; one AUC's SE is about 0.018). The next hour is not (0.485-0.489). Candidate models were 2020-driven or isolated in decision time. |

## 7. Class changes against the first officer, and why

**Ten findings changed, all from Inconclusive to Rejected:**
- C-regimes: C-lh__trend200, C-f30__gap, C-lh__weekday, C-gap__trend50, C-lh__tom, C-gap__rv20, C-oc__year;
- B1: b1-highvol-control;
- F-ml: F-ml-rolling, F-ml-cross.

**The rule:** the first officer raised each of these above the harness's class by judgment. Their recorded development
evaluation is indistinguishable from zero (one-sided p 0.08 to 0.19) or from drift (C-f30__gap p 0.063, C-lh__weekday
0.067). The corrected rules classify that as Rejected, and a class is never raised above the rules. In practice nothing
changes: both classes mean there is no evidence of an edge.

**No class rose.** Re-derivations that moved but did not change the final class:
- **A2 noise band.** The team said Exploratory; the corrected harness says Inconclusive (H4, own adjusted p 0.2355). This
  agrees with the first officer's Inconclusive, now for a firmer reason.
- **D relvol pair.** The harness says Rejected (one leg). Hand-applied rules give "Promising but unvalidated"; judgment
  gives Exploratory. The final class equals the first officer's.
- **D div-z, open-rel and rs-firsthour pair families.** The harness rejects one leg. The first officer's hand class
  (Inconclusive) is kept, flagged as not re-verified.
- **A2 band-construction.** The rules give Exploratory, because it is split as its own family with p 0.012. The first
  officer's Inconclusive is kept: it is a sensitivity variant of the noise-band family, not a family of its own.

Every reason is in each finding's `classification_reasons` and `sensitivity.final_evaluation`.

## 8. The holdout: unspent, and nothing awaits your decision

**No candidate qualifies as "Promising but unvalidated", so nothing was frozen.** If you disagree with my judgment on the
relvol pair, the application would still refuse its holdout, because its validation is not significant after BH (H2).

For a lead whose validation does pass, a single holdout evaluation (from the Discover page, once) would show whether the
sign held on 2025-01-02 .. 2026-12-10 under the same costs. It would **not** prove an edge:
- it is one draw from about two years, about 75 pair trades or about 350 noise-band trades;
- its interval would be roughly +/-4 to +/-5 bp for these rules, wide enough to "include the validation estimate" for
  almost any positive result;
- those years have been seen by earlier work outside this programme.

What should make you drop such an idea: a holdout mean at or below zero, or a holdout positive only at 1x costs and negative
at 2x.

## 9. The options teams' figures are provisional

E1 and E2 ran on options engine 7.1.0, before tonight's corrections (`.../scratchpad/fixes/A-engine-backtest.md`) and before
the strike-ladder-hole defect (E1 of `.../scratchpad/review/engine/REVIEW.md`) was addressed. In that defect a missing strike
is filled with a distant one, and the result is still confirmed. Their figures were not re-run. Their classes are the first
officer's, and they cannot be re-derived from the registry (review M1, not corrected).

## 10. Protocol breaches and harness defects of the night, and what they mean

1. **The check_custom masking defect** (section 3) blocked six validations. Four were recorded tonight; four were not run,
   because those candidates were dead on development.
2. **Unregistered validation looks.** The A2, B1 and D skeptics each computed one validation figure outside the registry
   before it was recorded. All three recorded validations equal those looks, so they confirm a look rather than test blind.
   That is stated at every place the figures appear.
3. **E2's iron flies** were validated twice, once in each E2 registry, with identical figures. In the current registry the
   candidates were registered after their validation had been seen. The corrected merge counts the configuration once in
   BH (program BH 0.060). `program_checks` flags both flies as over the per-strategy limit and as identical across sources.
4. **Harness rules corrected after the teams ran** (fixes/w3-FX-lab.md):
   - the family p inherited by every family member (H4) moved A2's own p from 0.0495 to 0.2355;
   - BH and trial counts were per registry (H3). They are now program-wide: 18,944 distinct configurations, 20 candidates
     with a validation p;
   - minimum evidence (H5);
   - holdout reuse (H1/H2);
   - one-neighbour stability (L3).
5. **Still not corrected** (not mine to fix tonight):
   - options findings cannot be classified from the registry (M1);
   - the family test counts robustness rows (delay, transfer) as family members;
   - pairs cannot be classified by the harness at all;
   - registries written before tonight cannot prove that their last line is unaltered.
6. **Several teams' scripts imported the live `strata`** instead of the frozen copy at some point (first officer, section 8).
   The lab code hash was identical, so their figures stand.

## 11. A serious next step

1. Freeze the A2 noise-band rule exactly as registered (spec c7f9d75b62ea20f4) and, separately, the relvol pair. Track
   both on paper from 2026-12-11, with the protocol's costs, for at least a year before any money. Decide now that the
   test fails if the paper mean is at or below zero after 2x costs over the first 150 noise-band trades.
2. Do not search the stored 2016-2024 history again for variants of these two. Every new cell lowers what the remaining
   evidence is worth, and the validation years are already seen.
3. If options remain of interest, re-run E2's fly on the corrected engine, close it in the market rather than at
   settlement, and use a cash-settled index (XSP/SPX) before spending any options holdout.
4. Teach the harness pairs: one registry configuration with both legs, its own placebo, its own beta control and its own
   family column. The programme's best leads were pairs, and the harness could not judge them.

## 12. What the application shows (checked on a sandbox server, port 8855, with this record as `<data>/lab`)

`GET /api/lab/summary` reported:

| field | value | what it means |
|---|---|---|
| holdouts_spent | 0 | correct |
| findings | 190 | correct |
| by_class | Rejected 148, Inconclusive 40, Exploratory 2 | matches the record |
| candidates | 26 | candidate records; 24 are distinct |
| validated | 22 | each pair leg and each E2 duplicate counted separately |
| families | 180 | family names, including E2's superseded copy and the smoke/probe rows; the true count is 168 |
| configurations | 20,230 | registry rows; the distinct configurations are 18,944 |

`GET /api/lab/findings` lists all 190 findings, in class order, with their reasons. Two problems:
- A pair's list row shows the dev/val figures of one leg. For the relvol pair that is -9.94 / -11.06, the SPY leg.
- `trials_program` is 20,230 (rows).

`GET /api/lab/findings/{id}`:
- Works and matches the registry file exactly for built-in-rule findings: Inconclusive `cand-A1-spy-gapup-orb`, Rejected
  `cand-A1-qqq-hv-fade`, options `cand-E2-spy-ironfly-6`. The holdout button is not offered on any of them.
- **Fails with HTTP 500 for every finding whose rule is a team's custom signal**: 130 of 190, including both Exploratory
  findings and the A2 noise band. The finding page's heat map calls `normalise()` on the grid's base spec, and the team's
  signal function is not registered in the server process (`SpecError: no custom signal 'd_relvol' is registered`).
- With the heat map made optional (the patch in the final report), `finding_full` returns the correct record, splits and
  "holdout not available" for `cand-D-relvol-pair`, `cand-A2-qqq-noise-band` and `fam-C-regimes-C-lh__trend200`. I checked
  this in a separate Python process; `lab_api.py` was not edited.

Added 2026-12-11 at about 09:00 PST by the documentation pass (the text above is unchanged): both problems were corrected after this
section was written. The HTTP 500 on custom-signal findings: the heat map was made optional, and 117 of the 130 now get a map
(docs/V13_AUDIT.md section 4.13, row lab-api-heatmap; tests/test_v13_lab_app_api.py). The counts: `trials_program` and the summary
now give the record's true counts (168 families, 18,944 distinct configurations, 20,230 registry rows, 24 candidates, 0 holdouts),
and a pair's row is marked "figures shown are one leg" (row users-r1-A12; tests/test_v13_fix4_lab_record.py). The Discover page
lists 177 findings after merging repeats (1 Exploratory, 33 Inconclusive, 143 Rejected); the registry holds the 190 above.

## 13. Files

- Final record: `/private/tmp/claude-501/s/257825369439/scratchpad/lab_final/registry`
  - `findings/*.json`: the 190 final findings, written through `leaderboard.build`/`save`;
  - `findings/<team>/`: the teams' own findings;
  - `reclassification.json` and `program.json`.
- Leaderboard: `docs/v13_evidence/lab/LEADERBOARD.json`.
- Officer scripts and outputs: `/private/tmp/claude-501/s/257825369439/scratchpad/lab_final_work/officer_final/`
  (`run_val.py`, `val_*.json`, `final_findings.py`, `final_items.json`, `reclassify.out`).
- Harness fix: `backend/strata/lab/strategy.py` (check_custom).
- Test: `backend/tests/test_v13_fix4_lab_custom_validation.py`.
