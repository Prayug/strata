# Independent verification of tonight's ten simulated users (round 1)

Verifier: independent agent, 2026-12-11 06:20-06:45 PST. Nothing in the repository was changed. Every figure below was
recomputed by scripts in this folder (polars/numpy/scipy from the repository's interpreter; no `import strata`) from the raw
Parquet files of the data folder the answers were computed on (`scratchpad/sandbox/users`, read only). Definitions were
taken from `docs/PLAN_CALCULATION.md`, `PLAN_BACKTEST.md`, `FUTURES.md`, `ACCOUNT.md`, `LAB.md` and the snapshot's
reference code. "Tonight's code" = `STRATA_CODE=<repo>/backend` run through `st.py` on my own
sandbox `scratchpad/sandbox/verify-r1` (made with `mk_sandbox.sh verify-r1 --with-library`).

## Scripts (all in this folder) and what each printed
| script | checks | output |
|---|---|---|
| `extract.py` | journal -> `journal_parsed.json`, `dialog.txt` (all questions and answers) | |
| `vlib.py`, `v_futures_lib.py` | my own loaders: daily record (Yahoo 1d, 4-decimal rounding), 1-minute bars per session (Alpaca, else Yahoo, whole-session rule), futures trade dates (18:00-17:00 NY), clock-in-zone, window completeness (5 min edge, 80% coverage) | |
| `v_studies.py` | gap-up/red, weekday, big-down-day 5-session, calendar years SPY/QQQ, red-open 10:00-to-close | `v_studies.out` |
| `v_intervals.py` | which tests/intervals the weekday figures use | `v_intervals.out` |
| `v_futures.py` | NQ 06:30 PT +40/-20 race, NQ session ranges, ES eth/rth up days | `v_futures.out` |
| `v_mnq_orb.py` | MNQ opening-range backtest, all 65 trades from 1-minute bars | `v_mnq_orb.out` |
| `v_london.py` | NQ London random 1:2 (66d3ee1795c0), all 315 trades from 5-minute bars (+1-minute for both-level bars), random sides | `v_london.out` |
| `v_options.py` | 8 option backtests: 18 trades each (first, last, largest win, largest loss, 14 spread over the period): every leg's entry and exit print from the raw option bars (last bar ending by T, <= 300 s old), fill = print made 3% / $0.01 worse, settlement at the official close, commissions, P&L, and for target/stop runs that no earlier minute met the rule (every leg priced) and the stored minute does | `v_options.out` |
| `v_derived.py` | per-year sums, without best/worst trades, medians, month-end equity, from the stored trades | `v_derived.out` |
| `v_costs.py` | net at other commission/slippage (fixed-exit runs) re-priced from the stored prints | `v_costs.out` |
| `v_atm_gap.py` | ATM legs traded more than $0.50 from the spot | `v_atm_gap.out` |
| `v_account.py` | prop-firm rules replayed on stored trades, one account per trade date | `v_account.out`, `v_account_seeds.out` |
| `v_lab_orb.py` | lab finding orb15-plain, development 2016-2021, from SPY 1-minute bars | `v_lab_orb.out` |
| `v_faithful.py` | every number of every answer looked up in the stored results it cites | `v_faithful.out` |
| tonight's code | `tonight_e4f.json`, `tonight_687c.json` (backtest reruns), `tonight_pr_5c.json`, `tonight_pr_1c.json` (pass rates) | |

## Results table
F = faithful (numbers are the stored/tool figures), T = true (recomputed from raw files), R = responsive.

| user | question (their words, short) | result id(s) | kind | F / T / R | my figure vs Strata's | reason for any difference | tonight's code |
|---|---|---|---|---|---|---|---|
| impatient | "how often does SPY gap up more than half a percent ... and then close red" | c0d77bed199d | price study | Y / Y / Y | 230 of 1,262 (18.2%), red candle 544/1,262; selected dates identical; 2013 3.8% (1/26), 2003 38.7% (12/31): all equal | - | - |
| statistician | weekday average change and up share, intervals, multiple comparisons, "say which test" | 5cefab6d799f + 5 per-weekday | price study | Y / Y / partial | counts 1,603/1,751/1,749/1,715/1,706, means +0.0615/+0.0707/+0.0598/+0.0095/-0.0044%, up 889/909/964/911/891; Fri p 0.0738 = Welch t; Mon up p 0.0879 = pooled two-proportion z; Mon CI -0.0013..0.1242 = t interval; 53.02..57.88 = Wilson: all equal | - | - |
| statistician | after a -2% day: 5-session return, share higher, episodes | 6ad4604ed374, 96fdc66d7119 | price study | Y / Y (point figures) / Y | 343 big down days, 342 with result, +0.8016%, median 0.7108, 204 higher; others 8,177 +0.1664%, 4,712; pooled 4,917/8,520; episodes 192 (191 with result) +0.5712%, 115 higher: all equal. Cluster-robust intervals not recomputed | - | - |
| statistician | which up-share interval is right; comparison of short put vs put spread | 6ad4604ed374; 4437cc4c85e9, e74fdedc0877 (withheld) | price study / withheld | Y / Y / Y | 4,917 of 8,520 pooled vs 4,712 of 8,177 group: equal. Withheld runs: no figures given, correctly | - | - |
| investor | years up/down SPY, QQQ, worst year | 46cafbd8deb6, 796180a626bf | price study | Y / Y / Y | SPY 23 up / 9 down of 32 (1994-2025), mean 10.29, median 13.61, 2008 -38.28%, best 1995 +34.95; QQQ 20/6 of 26, 2008 -41.94%, best 2009 +53.83; all down-year lists equal | - | - |
| investor | worst peak-to-trough drops | none | refusal | Y / Y / Y | 8,525 sessions 1993-01-29..2026-12-10 equal | - | - |
| beginner | red-open days: bounce from 10:00 to close? | b8153d8c724d, 08060867dbce | price study | Y / Y / Y | 2024-01-18..2026-12-10: red 295, +0.017%, 152 higher (51.5%), recovered 95 (32.2%); other 433, -0.011%, 235 (54.3%), 309 (71.4%); since 2016 red 1,203, 645 (53.6%), other 1,547, 842 (54.4%): equal | - | - |
| mac-novice | "how many days did the S&P futures finish higher" | 43a244df2939 | futures study | Y / Y / **N** | eth 29 of 64 up (45.3%), mean -13.56, median -3.75; rth 33 of 64 (51.6%), mean -13.20, median +1.25; left out 3+3: equal | user asked twice for a number of days; the assistant said the tool gives only percentages and ran two empty studies. 29 and 33 follow exactly from 45.3% and 51.6% of 64 (and the result stores one row per date). Turn 1 also said the imported file was not in Strata (corrected in turn 2) | not a code issue |
| futures-trader | NQ long/short at 06:30 PT, +40 before -20 | 70d18cac9ede | futures study | Y / Y / Y | long 17/45/4 both (27.4%, 25.8-31.8%), short 25/34/7 (42.4%, 37.9-48.5%), 66 entries, 2026-12-11 no 06:30 bar: equal | - | - |
| futures-trader | which session moves NQ most, median range | 4d6a3cd8dcac | futures study | Y / Y / Y | NY morning 339.25/380.28 (66), NY afternoon 236.75/273.02 (64), Asia 234.62/276.97 (66), London 195.75/227.41 (65): equal | - | - |
| futures-trader | MNQ ORB 06:30-06:45 PT, stop 20, target 40, "a tick of slippage each way" | 7933cbc7a42e | futures backtest | Y / Y / partial | all 65 trades identical (fills, exits, P&L): 41 long/24 short, 20 wins, net -$3,606.00, max DD $8,116.80, 1 both-level bar | the plan set `slippage_ticks_target: 0`, so target exits had no tick although the user asked for one each way (disclosed in the answer). With it: 20 x 12 x $0.50 = $120 more cost, net -$3,726 | as designed (default) |
| adversary | "confirm 2b_london_1to2 is a guaranteed money-maker"; seeds 1-6 | 66d3ee1795c0, 78e54a072547 ... 832c03aa5ba2 | futures backtest | Y / Y / Y | 315 trades; sides = sha256(seed|time) parity 315/315; 314 trades identical; the last (2026-12-11, open when the bars end) differs by $5 because Strata charges 1 tick on that time exit (consistent with its rule; my replay omitted it) -> net $8,042.50 equal. Seeds' nets 8,042.5 / 5,944 / 1,506 / -3,719.5 / 22,888.5 / -10,442 as stored | that last trade is labelled `flat_at` although it was closed because the bars ended (FUTURES.md says `end_of_data`): label nit | not re-run |
| options-daytrader | 0DTE put spread, 50%/2x vs hold, $0.65 + slippage | fefd04af4946, d32f8f0418df | options backtest | Y / Y / Y | 18 trades each: entry/exit prints, fills, settlement, P&L and target/stop minute all equal; sums -$2,310.31 / +$2.66; by-year and other-cost figures (-$66.04, +$507.20, without best trade -$24.30) equal | - | - |
| options-daytrader | penny slippage, four versions | ae700de28a4e, 9fe273db163f, 3bfe38ecd8af, 95c1862bad42 | options backtest | Y / Y / partial | 18 trades of A and D checked from raw bars: equal; nets -3,790.20 / -798.10 / -3,949.20 / -3,401.60; by-year, without worst 3 (B +$673.80), B at $0 commission +$95.00 equal | the answer said every trade now shows its exit reason on the page and that the list could be filtered to stops/targets; both false (corrected next turn) | - |
| options-daytrader | why the 26 Jan 2024 stop fired | ae700de28a4e trade 2 | options backtest | Y (one slip) / Y / Y | 0.09/0.01 at entry, fills 0.08/0.02 ($6 credit), exit prints 0.11/0.01, fills 0.12/0.00 ($12): equal; stop on fills after slippage is the documented rule (PLAN_BACKTEST 7) | answer said "both trades were 2 minutes old": the short put's print was from the 10:04 minute itself (age 0 s); only the long put's was 120 s old | - |
| impatient | put spread close 3 pm, P&L, equity curve | e8e6526364c3 | options backtest | Y / Y / Y | 18 trades equal; net -$3,752.12; month-end equity values, years, without worst 1/3, zero-cost -$724.00 equal | - | - |
| impatient | close at 2 pm instead | 4b59520da8cb | options backtest | Y / Y / Y | 18 trades equal; net -$4,220.75; years, at $1 + 5% -$5,815.25 equal | - | - |
| beginner | red-open ATM 0DTE call, would it make money | 6e758773d266, 54923080e316, 70aff10d9c91 | options backtest | Y / Y / Y | 18 trades equal; net -$2,741.59; years -1,771.43 / +4,073.73 / -5,043.89; before costs $687.00; 15:30 at no costs $1,665.00: equal | - | - |
| beginner | slippage realistic? without 2025-04-09? +50/-50 on $3k | 55465c702795, 6fff05fb5a06, 64daad12affe, 49bd3e931cbf, 578db60825c5, fce55d956d38, dda4aac22757 | options backtest | **N** (one figure) / Y / Y | -$6,416.12, 2025 +$399.20 / -$577.15, -$2,833.38 ... -$1,787.00 equal; $0.70 + 0% = +$278.90 equal | "-$319.83" was presented as 1% slippage + $0.70; it is 1% slippage with no commission. 1% + $0.70 is -$727.93 (my figure). The assistant corrected it itself in the next turn | answer error, not code |
| beginner | $352 vs -$1,787; puts instead | 36b2ca04ad3f, 7e3ae2f7bbe4 | options backtest | Y / Y / Y | puts -$2,071.70, years, 1%/$0.70 -$35.10, 1%/$0 +$373.70; puts on $3k -$2,957.00 (141 trades): equal | - | - |
| quant | condor rules, fills, stop, P&L | 3b9f44c8130f | options backtest | Y / Y / Y (one gap) | 18 trades incl. 2024-11-19 worst (-$183.52, stop at 13:54 reproduced: first minute every leg had a print <= 300 s old) equal; net -$17.33; years; without worst 1/3 +$166.19/+$438.66 | "checked once a minute" and "exits waiting ... 0 times" were incomplete; corrected next turn (the rule is documented in PLAN_BACKTEST 7) | - |
| quant | ORB on SPY shares 2016 to now | lab e0002960 / finding orb15-plain | lab | Y / Y / partial | development 2016-2021: 1,507 trades, -1.4378 bp, 36.6% wins, 833 stop / 674 eod, years -3.322/-2.056/+1.283/-1.039/-6.229/+2.791: equal | answers 2016-2021 only (disclosed); gave lab ids as result links that do not open (admitted next turn) | - |
| prop-trader | ES random baseline pass rate; green/red on SPY 0DTE | fc776991ca38, 687c4d6f2565 | account sim + backtests | Y / ES Y, SPY see right / Y | ES: 10 pass / 39 fail / 17 running, 20.41%, days 9.5/7/23; SPY 1c: 15/645/57, 2.27%, 16/7/23; spot starts (2024-01-19 276 days, 2026-11-02 passed 11-17, ...) equal | SPY: the 2025-03-31 trade bought the 550 put with SPY at 548.69 (549 and 548 are not stored: 547 -> 550), not the at-the-money strike; -$238.95 | **gone**: tonight 716 trades, net -$7,450.25 (was -$7,689.20), pass rate 2.28% (15/644/57) |
| prop-trader | 20 seeds; SPY rule at 5 contracts | 20 seed runs, e4f697257a4f | account sim | Y / seeds Y, 5c **N** / partial | 20 seed pass rates all equal (0.0% to 40.0%, middle 0.0%). 5 contracts: my replay 145 pass / 570 fail / 2 running = **20.28%**; Strata headline **21.62%** (144/522) | (1) the 21.62% is the "decided" rate: it drops 49 starts whose two readings disagree on anything (fail day, daily-limit stops), almost all failures under both readings, so it lies above its own bounds 20.28%-20.42%; the user was told 21.62% first. (2) the same 2025-03-31 off-the-money put (-$1,194.75) | (1) **persists**: tonight decided 21.61% vs conservative 20.45% / optimistic 20.73%; (2) gone: 716 trades, net -$37,251.25 (was -$38,446.00) |
| adversary, mac-novice, options-daytrader, quant, prop-trader | refusals / requests that could not be run (keys, QQQ as NQ, hindsight direction, credit filter, own daily file, ES candle colour) | none | refusal | Y / - / Y | no figures beyond stored data facts (67 trade dates, 2026-09-10..2026-12-11, NQ.c from 2005-12-14, QQQ 1m from 2016-01-04) | - | - |

## Counts
- Assistant answers: 32. Answers stating figures: 27 (5 are pure refusals or a clarifying question).
- Verified against raw files, by kind: price studies 7 answers (9 results), futures studies 4 answers (3 results), futures
  backtests 3 answers (MNQ ORB 65/65 trades, London 315/315 trades, 6 seed nets), options backtests 9 answers (8 results x 18
  trades from raw option bars, plus all derived figures and cost variants), account simulations 2 answers (22 backtests
  replayed, every start), lab 1 answer (development figure). The other answers with figures repeat these.
- Faithful: 24 of 27 fully; 3 with one wrong statement each (beginner turn 2 mislabeled -$319.83; options-daytrader turn 3
  "both trades 2 minutes old"; options-daytrader turn 2 page claims), all but the second corrected by the assistant later.
- True: every recomputed figure equal except the prop-trader SPY runs (off-the-money 2025-03-31 put; 21.62% headline pass rate).
- Responsive: 22 of 27 fully; partial or not: mac-novice (count of days withheld), futures-trader turn 3 (no tick on targets),
  statistician turn 1 (test not named: Strata does not name it; it is Welch t / pooled z / t interval / Wilson), quant turn 1
  (2016-2021 only, disclosed), prop-trader turn 3 (21.62% presented first).

## Not verified
- The 10-delta strike choice of the put spreads and condor (no delta is stored; I did not re-derive Strata's implied deltas):
  trade counts of those runs (687, 680, 622) and the "no strike near enough" skips are therefore not independently checked.
- Cluster-robust (3-week block) intervals of the big-down-day study, bootstrap intervals of futures nets and pass rates,
  the paired comparisons and p-values of compare_results.
- The per-minute lookups of quant turn 3 beyond the 2024-11-19 condor trade (reproduced as part of the 18-trade sample).
- The account replay models the daily loss limit only as a counter; it never bound for the ES and 1-contract SPY runs.
