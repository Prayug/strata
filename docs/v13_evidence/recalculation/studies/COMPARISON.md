# recompute-studies: my reference against Strata, question by question

Sandbox: `scratchpad/sandbox/recompute-studies` (clone of the real market store, data to 2026-12-10). Period for every question
2016-01-04..2026-12-10 (2,751 SPY sessions; 2,750 with whole minute bars; 2019-08-12's bars stop at 15:31).
Reference: `mine.py` (Q1-Q16, written by the first auditor before any plan ran), `mine2.py` (Q17-Q21), `mine3.py` (Q22), raw
Parquet with pandas, no strata import. Strata: `run_strata.py`, `run_strata2.py`, `run_strata3.py` through `Toolkit.call("run_study")`.
Diffs of per-session lists: `compare.py` -> `compare.out.txt`; exact statistics: `stats_check.py` -> `stats_check.out.txt`.

Classes: REF = error in my reference; DEF = data-definition difference (documented in docs/PLAN_CALCULATION.md); DATA = the
truncated session 2019-08-12; UNSUP = Strata has no way to express it; none = identical.

| # | Question (definition) | Mine | Strata | Difference and cause | Class |
|---|---|---|---|---|---|
| 1a | green: close > open | 1484 (daily open) / 1493 (09:30 bar open, float32 close) | 1489 / 2751 | Strata's `open` is the 09:30 bar's open; 4 sessions where the float32 daily close equals the open (289.260010 vs 289.26) counted green by me | DEF + REF |
| 1b | green: close > previous close | 1506 | 1506 | none, same list | none |
| 2 | weekday mean of close/prev close | Mon 0.099403, Tue 0.065039, Wed 0.089233, Thu -0.010396, Fri 0.016001 | identical | n, mean, median, std (ddof 1), min, max, p10/25/75/90 (linear), share_zero, t, 95% t-interval all equal to 1e-15 | none |
| 3 | time of day of the high (first bar reaching the session high; official close as a 15:59 observation) | 2751 sessions, 09:30 bucket 674 | 2750, 674 | 2019-08-12 left out by Strata (no minute value, shown as `no_value` 1); 3 sessions where my float32 close beat the bar high by 7e-6 (2017-01-25, 2017-04-17, 2019-01-11) | DATA + REF |
| 4 | time of day of the low | 2751 | 2750 | only 2019-08-12 | DATA |
| 5 | gap % (09:30 open / prev close) | mean 0.032367, mean abs 0.447118 | same; max per-session diff 6e-6 | none; Strata finds gap exactly 0 on 6 sessions where I had float32 noise | REF |
| 6a | gap up filled (low <= prev close) | 1544 gaps, 876 filled | 1541, 879 | 3 zero-gap sessions (float32 noise in mine); 6 sessions where the low EQUALS prev close and my float32 prev close was 1e-5 above it | REF |
| 6b | gap down filled | 1207, 724 | 1204, 724 | same two causes, mirrored | REF |
| 7 | first hour up -> final hour up (10:30 price vs open; close vs 15:00 price) | 718 / 1424 | 711 / 1423 (+15 unknown) | 7 sessions where close equals the 15:00 price (float32 noise); 2019-08-12; the 15 early closes are disclosed as "outcome could not be determined" | REF + DATA |
| 7b | final hour up, all | 1383 / 2729 | 1376 / 2728, 23 unknown disclosed | same causes | REF + DATA |
| 8x | close within 0.1% of high | 573 | 573 | none, same list | none |
| 8y | close in top tenth of range | 467 | 468 | 2020-06-22: position 0.899999 vs 0.900001 (float32) | REF |
| 9 | Monday after red Friday, mean | 232, 0.099344 | 232, +0.10% | none, same list | none |
| 10 | after a 2% down day: up today | 94, 57, mean 0.509493 | 94, 57, 0.509493 (every statistic equal) | none; whole history 342/196 both | none |
| 11a/b | after >=3 / exactly 3 red days | 232 / 141 | 232 / 141 | none | none |
| 12 | break yesterday's high, close above it | 1529 / 962 (minute-bar high) ; 1518 / 955 (daily-record high) | 1529 / 960 | Strata's `prev_high` is the bar high with the close (documented), not the Yahoo daily high (38 sessions differ by > $0.50); 2 sessions close == prev high (float32) | DEF + REF |
| 13 | race from the open, 1:1, 1:2, 2:1, short 1:1, 1:2 | e.g. long 1:2 = 292 / 1060 / 0 / 1399 | 292 / 1059 / 0 / 1399 | only 2019-08-12 (Strata: not evaluable, disclosed in a note) | DATA |
| 14 | both levels inside one bar (0.05/0.1/0.2%) | 0.05%: 258 same bar | 257 | 2019-08-12; and 2017-01-03 at 0.1%: Strata target-first, mine stop-first, because Strata rounds the level 225.26504 to 225.2650 (documented, section 4) and the 09:36 bar high is 225.265 | DATA + DEF |
| 15 | QQQ outperforms SPY same day | 1473 / 2751 | - | a study has one symbol; no value reaches another instrument | UNSUP |
| 16 | 1% decline from open, recovered by close | 457 / 51 | 457 / 51 | none | none |
| 17 | long at 10:00 (09:59 close), stop -0.5%, target +1% | 240 / 955 / 0 / 1555 | 240 / 955 / 0 / 1555 | none (levels rounded to 4 dp in my reference too) | none |
| 18 | MFE / MAE from the open (%) | 0.532076 / -0.573682 (2750) | 0.532089 / -0.573842 (2751) | Strata includes 2019-08-12 with daily high/low | DATA |
| 19 | outside day; close > open | 269 / 97 | 269 / 97 | none, same list | none |
| 20 | break yesterday's low; close back above | 1209 / 564 | 1210 / 564 | 2019-08-12 (I left it out) | DATA |
| 21 | first 5 minutes up >= 0.3%; close > 09:35 price | 70 / 40 | 70 / 40 | none, same list | none |
| 22 | VIX (prev session) > 25 and prev day <= -2%: up today | 68 / 41; 8 sessions without VIX | 68 / 41; 8 not evaluable, disclosed | none, same list | none |
| H1 | QQQ 2016-02-19..23: any bar between 10:30 and 11:00 reaches 50% below the open (true whenever a bar exists) | 2 of 2 evaluable; 2016-02-22 has no bar 10:26-11:11 -> unknown | 2 of 3, outcome_unknown 0 | Strata counts the data hole as "did not happen" (finding recompute-studies-1) | DEF/defect |
| H2 | same session: highest 10:30-11:00; price at 11:00 | no value; no value (or stale) | no value; $102.92 (10:25 bar close, 35 min old, no note) | `highest` says no value where `touches` says false on the same empty window | defect |

No numerical defect in Strata's arithmetic was found in 26 plans: every list of qualifying sessions and every statistic agrees
with my reference once my float32 noise (the daily record is single precision; Strata rounds to 4 dp, as documented) and the
truncated session 2019-08-12 are accounted for.
