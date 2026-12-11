# Recheck of /discover after the last pass (http://127.0.0.1:8850, sandbox final-check), 10:48-10:56 PST

Own reading: lab/findings/**/*.json (360 ids), lab/registry.jsonl (by (source, id)), lab/access.jsonl, lab/vectors/<team>/*.npy.
Scripts: dump.mjs (page texts pg_*.txt), rerun.mjs, back.mjs, m.mjs; python inline (comparisons quoted below).

## Units and figures
- 22 options rows (unit usd): row "development +$X per trade over N trades; validation +$Y per trade over M" vs finding file
  development/validation .metrics.figures.average_pnl and .trades: 22 of 22 equal (dev mean, dev trades, val mean, val trades); text
  present on the page for each.
- 150 bp rows (one-leg pair rows excluded): row "development ±x.x bp per trade over N trades" and validation vs registry metrics.mean_bp
  / trades of the finding's own evaluation ids: 146 equal, 4 off by 0.1 bp through double rounding (server rounds to 2 dp, page to 1):
  fam-C-regimes-C-oc__vix_lvl registry 4.9472 -> page "+5.0 bp" (true +4.9); fam-C-regimes-C-ampm__vix_chg5 1.2471 -> "+1.3" (true +1.2);
  fam-A1-breakouts-A1-pdbreak 3.1501 -> "+3.1" (true +3.2); fam-B1-daily-reversion-b1-gap-drive-exhaustion 19.4536 -> "+19.4" (true +19.5).
- Finding pages, options: cand-E1-qqq-0dte-follow (trades 117/145, net/trade +$5.58/-$20.65, CI, p 0.53/0.026, net +$652.63/-$2,994.36,
  win 45.3/39.3%, worst, drawdown, periods 18 Jan 2024-31 Dec 2024 / 10 Jan 2025-31 Dec 2025 = registry period, sessions 241/245 =
  registry vector.sessions; cumulative ends = sum of vectors/E1-options-directional/v0000292-1.npy 652.63 and v0000297-1.npy -2994.36):
  all equal. cand-E2-spy-ironfly-6: table and ends +$5,475.05 / +$4,969.94 = vectors/E2-options-structures/v0000187-1.npy and
  v0000247-1.npy sums (the same file names under E1-options-directional hold other figures; the page used the right team). cand-E1-spy:
  table equal at 1100x700. Drift/placebo/2x: options pages say the record holds none (true: figures has no such field).
- Reversed options rows: E1 QQQ +5.58 -> -20.65, E1 SPY +15.86 -> -22.06 (files): truly reversed.

## Sentences
- Refused validations (B2, C prevret, F logit): page reason = access.jsonl "aborted" reason / registry status failed ProtocolError text. True to the record.
  B2's page also shows the team's own line "validation could not be evaluated: the harness refused ... (perturbation-check defect)" - record says both.
- Custom signal times: noise band "10:00 and 15:30 (the signal's registered setting)" = params from 30, until 360; B2 10:01-11:00 = from 31/until 90; F, C 09:31-15:30 = entry from 1/until 360. True.
- Noise band "What would move it": adjusted p 0.24 = classification_reasons 0.2355. True.
- Merged repeats link both ways (fam-A2 noise band <-> cand; f10 family -> cand-E1-spy).

## Defects
1. Key: "BH: Benjamini-Hochberg, a correction of each p-value for the number of configurations tried in the whole program" - false.
   docs/LAB.md 107/144/148 and RESEARCH_REPORT ("Program-wide BH over the 20 candidates with a validation p: 0.114"): BH is over the
   candidates' validation p-values, not over the 18,944 configurations. Introduced by last pass (key added by w9discover).
2. Key: "placebo: the random-entry test: the same number of trades entered at random times" - false. backend/strata/lab/stats.py
   placebo(): the real trades' entry minute, exit minute and direction moved to sessions drawn at random; the noise band page itself says
   "random-entry draws at the same times of day". Introduced by last pass.
3. List protocol text: "an idea that made money over fewer than 100 development trades is Inconclusive before those tests" - 9 rows are
   Rejected with a positive development mean on <100 trades (fam-B1 vix-spike +27.0/62, gap-drive-exhaustion, C-gap__gap, monday-red-friday,
   A1-vol-break, E1 f4 +$20.49/29, f6, f7, cand-E1-spy-0dte-follow +$15.86/54). There before (text from 027254d).
4. Options finding pages: "How trades are filled and what they cost. ... Costs per side of notional SPY 0.5 bp, QQQ 0.5 bp, IWM 1.0 bp ...
   No overnight position." (also under "Under what assumptions?") right under "This is an options plan: its figures are dollars ...". The
   record's execution_assumptions holds the share-rule text; the plan's own costs are "default costs 3% + $0.70/contract" (failure_modes
   of ironfly-6). There before (FindingView.tsx line 76 from 5e1a638).
5. cand-E1-qqq-0dte-follow "What could be wrong with it?" lists "54 development trades (<100)" and "validation 2025: ... on 104 trades":
   those are the SPY candidate's figures (QQQ: 117/145). The record's failure_modes is a copy of the SPY one. Honest but awkward (shown verbatim).
6. Finding page rerun reason still jargon: "this copy's lab record is a merged program record: ... (research is evaluated in a team's
   registry and merged again)". The list top got plain words; finding pages did not. There before (first walk D4).
7. Rounding 0.1 bp on 4 rows (above). Origin unknown (2-dp server rounding of dev_mean_bp existed before).
8. Dollar sign: rows print "-$20.65" (hyphen) vs table "−$20.65". Cosmetic, known, there before.
9. D16 still: relvol rule names "e0007056 and e0007057" while the table shows D-intermarket/e0006563. There before.

## Rerun
cand-A2-qqq-noise-band, cand-E2-spy-ironfly-6, cand-B2-spy-vwapband-touch: "Run it again" disabled (disabled attribute), forced click sent
no non-GET request. lab file list + sizes: 2,753 files, identical before and after (before_list.txt / after_list.txt).

## List
Read-only line at top: step matches V13_REPORT.md section 12 (quit, move lab aside, e.g. lab-night, empty record, findings no longer listed).
Units line true. "not validated" on 156 rows = my count: 159 rows with no validation in the file minus the 3 refused (shown as refused).
Filter+search in the address (?class=Inconclusive&q=QQQ); browser Back and the page's back link both restore filter, search and #main
scrollTop 1500 at 1100x700; reload keeps filter and search. No horizontal overflow at 1100x700; options tables fit (1036/1036).

## Not reached
Per-year bars and neighbourhood maps; validation figures of bp finding pages beyond the list rows; every line of "What would change it"
on all 8; keyboard pass; timing.

## Added 10:55
bp finding pages cand-A1-spy-vix-fade and cand-C-spy-after-down-day: split table (trades, net, CI, p, excess, excess CI, placebo mean,
placebo p, 2x, 4x, win rate, worst day) and the cost sentence vs registry metrics + metrics.report.net/placebo: all equal; sessions
1,511/748 = registry. Placebo p 0.000999 printed "below 0.001": true. Cumulative chart end for bp findings not read (drawn only).
Figures tally: 285 compared, 281 equal, 4 differ (the 0.1 bp double-rounding rows).
