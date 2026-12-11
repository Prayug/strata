# W3 FX-account: review lab-account findings M3, M4, L1, L2

All four reproduced on the live code before any edit, and all four are corrected. Before and after outputs of the
reviewer's scripts are in <scratch>/fixes/fx_account/ (acct_a/acct_b/acct_c .before and .after).
Old-code proof: I copied the new tests to fixes/fx_account/oldtests/ and ran them against the frozen copy code_w1. 15 failed and 3 passed.
The 3 that pass are guards that should not change: the historical rate, the no-calendar-rule case and static drawdown only.
On the live code: tests/test_v13_account_*.py, tests/test_v13_fix3_account_*.py, tests/test_v13_int_tools.py and
tests/test_v11_toolkit.py all pass (the last run printed 144 passed). The real data folder, port 8765 and git were not touched.
No sandbox was needed: every input is synthetic.

Files changed: backend/strata/account/montecarlo.py, simulate.py, passrate.py and tools.py (edited after w2-INT-tools.md
existed), docs/ACCOUNT.md. New: backend/tests/test_v13_fix3_account_calendar.py, test_v13_fix3_account_overnight.py,
test_v13_fix3_account_interval.py. rules.py and analytic.py were not changed.

## M3. Monte Carlo left out days without trades, so max_calendar_days was not simulated
- Reproduced: acct_a.py section 7 (synthetic, +$300 every Monday, target $3,000, max_calendar_days 30). The history gave
  0% with 95 failures by max_calendar_days. monte_carlo(block_days) gave pass_percent 100.0 with failed_by_rule {}.
- Root cause: `hist_days` held only the days that traded, and those days were laid onto consecutive simulated weekdays.
  A weekly strategy therefore traded every simulated day.
- Change (montecarlo.py): when the rules contain `max_calendar_days`, the resampling methods draw from every weekday
  between the first and last day of the history. Days without trades are drawn as empty days, and a holiday counts as a
  weekday without trades. The simulated calendar is consecutive weekdays, so calendar time is kept one to one. If the path
  has trades on weekend dates, every calendar day is drawn instead and the simulated calendar is consecutive calendar days.
  - block_days draws blocks over that calendar.
  - iid_trades draws the number of trades a day from the counts of every session, zeros included.
  - `history` gains `sessions_drawn_from` and `sessions_without_trades`.
  - The assumptions say what was drawn, and `horizon_days` then counts weekdays whether traded or not.
  - parametric and a fixed `trades_per_day` keep trading every weekday. This is a stated assumption, so under a calendar
    rule a line now says that max_calendar_days is simulated on it. I did not add a trading-frequency argument.
  - Without a calendar rule nothing changes: no other rule in the Monte Carlo counts calendar days. Fees are not part of it.
- After: acct_a section 7 gives pass_percent 0.0 with failed_by_rule {'max_calendar_days': 500}.
- Tests (test_v13_fix3_account_calendar.py):
  - Hand count: 496 weekdays, 396 of them without a trade. block_days gives 0% passed and all 400 accounts fail by
    max_calendar_days, because any 5-weekday block holds exactly one Monday and 30 days hold 22 weekdays, so at most
    $1,500 can be made.
  - iid gives under 1%. By hand, P(Bin(22, 100/496) >= 10) is about 0.0006.
  - With no calendar rule, every account still passes on its 10th trading day.
  - The parametric assumption line is checked.
- Effect on stored results: any stored or published Monte Carlo run whose rules include max_calendar_days. Its pass, fail
  and censored shares and its days figures change, and they change a lot for strategies that do not trade every session.
  Strategies that trade every session also shift a little, because holidays are now empty weekdays.
  Results produced before this fix should be rerun. The docs/ACCOUNT.md worked example has no calendar rule and does not change.

## M4. An overnight position under 24 hours was counted wholly on its exit day and the result was called decided
- Reproduced: acct_b.py (a) printed `decided: True, status: unresolved` with no note.
- Root cause: the adapter gave only the exit's session date. compile_path flagged only trades longer than 86,400 s, and
  even those were never treated as a reason the result is not decided.
- Change:
  - simulate.py:
    - Trade paths accept an optional `entry_trade_date`, refused if it is after `trade_date`.
    - `Trade.spans` (default False, appended last) is true when the entry is on an earlier trading day than `trade_date`,
      or when the trade was open more than 24 hours.
    - `Path.spanning_days` is added, with a default and appended last.
    - `_run` counts the spanning trades the account took.
    - `judge` gives a why-not-decided reason when such a trade was taken under a daily loss limit or an end-of-day
      trailing drawdown. In both cases the day the trade is assigned to changes what the rule sees, and where the
      unrealised result stood when the entry day ended is not recorded.
    - A static or intraday trailing threshold does not depend on the day, so those accounts stay decided. Trades open
      together are already reported as not decided.
    - The old ">24h" note is replaced by one note that counts spanning trades.
  - tools.py:
    - trades_from_stored passes the New York session date of the entry as `entry_trade_date`.
    - For futures, `_path_of` copies the engine's own stored `entry_trade_date` into the path. That date already follows
      the 18:00 New York roll, set in futures/engine.py:599. FT.account_path drops it; see the patches below.
    - The text and the tool's `trades` description mention the new field.
- After: acct_b (a) gives `decided: False, status: not_decided` with the note.
- acct_a section 8 changed too. Before it said decided failed on 03-04. Now it is not decided, and both runs show failed
  daily_loss_limit 03-04. In that case the failure is certain but its day (03-03 or 03-04) is not; see NOT DONE.
- Tests (test_v13_fix3_account_overnight.py):
  - The adapter gives entry_trade_date 2025-03-03 and exit trade date 2025-03-04.
  - The reviewer's case is not decided under the daily loss limit.
  - The same trades under a static drawdown stay decided: hand balance 49,400.
  - An end-of-day trailing drawdown gives not decided.
  - A futures-style trade entered 18:30 New York on its own trade date is unchanged and decided: hand balance 49,700.
  - An entry_trade_date after the trade_date is refused.
  - A synthetic stored futures record carries its entry_trade_date through `_path_of`.
- Effect on stored results: stored account simulations and pass rates of options backtests that hold positions overnight,
  under a daily loss limit or an end-of-day trailing drawdown, and of trades longer than 24 hours under those rules.
  - Those starts move from decided to not decided.
  - `decided_starts` and the `decided` rate change. The conservative and optimistic rates do not change, because both
    runs are the same.
  - Same-day strategies such as the docs example (09:35 to 15:30) do not change.

## L1. The pass-rate interval had zero width at 0% and 100%
- Reproduced: acct_c case 8 gave [100.0, 100.0]. acct_a section 5, all losses, gave [0.0, 0.0].
- Root cause: when every resolved start agrees, every bootstrap resample agrees too, so the standard error is 0.
- Change (passrate._block_interval): in that case the interval is a one-sided 95% bound from B = resolved starts / block
  independent pieces, with a minimum of 1:
  - low = 100 x 0.05^(1/B) when every start passed, high = 100 - that when every start failed.
  - `method` says so, and `resamples` is 0.
  - B counts resolved starts only, so it is slightly more cautious than the reviewer's 6. The reviewer's case gives
    57.42%, from 5.4 blocks.
  - I used the one-sided 0.05, as the reviewer proposed, so the interval keeps its 95% coverage (the side at 100% cannot
    miss). A two-sided Clopper-Pearson analogue would use 0.025.
- After: acct_c 8 gives [57.42, 100]. All losses gives [0, 43.79].
- Tests (test_v13_fix3_account_interval.py): 30 starts, all passed, block 5. Then 0.05^(1/6) = exp(-0.49929) = 60.70, so
  the interval is [60.70, 100]. All failed gives [0, 39.30].
- Effect on stored results: only the interval of stored pass rates of exactly 0% or 100%. The rate does not change.

## L2. The iid refusal rule did not measure dependence in the size of results
- Reproduced: acct_b (b). 10 of 30 regime histories were called not material, with |pnl| lag-1 autocorrelation 0.82 to 0.91.
- Change (montecarlo.dependence): new measurements, each joining `material` at its 95% band:
  - the lag-1 autocorrelation of |daily P&L| (lags 1-5 are reported) and of |trade P&L|
  - Ljung-Box on |daily P&L| over 5 lags
  - the lag-1 autocorrelation of trades per day
  The new fields are `abs_daily_pnl_autocorrelation`, `abs_daily_ljung_box`, `abs_trade_pnl_autocorrelation_lag1` and
  `trades_per_day_autocorrelation_lag1`.
- After: 'not material' in 0 of 30 histories.
- Cost, measured on synthetic independent histories (200 each, random signs, exponential sizes): `material` was true in
  33, 30 and 45 of 200 at 60, 250 and 500 days. By the old four measurements alone it was 23, 20 and 29.
  So iid is refused on independent data about 15-22% of the time instead of 10-15%. The refusal sends the user to
  block_days, the default.
  I did not correct for multiple tests: that would weaken the check. docs/ACCOUNT.md already says the refusal errs on the
  side of not using IID.
- Tests:
  - On reviewer seeds 4, 5, 9 and 11, the reported |daily| acf equals a numpy hand computation (above 0.8), only the size
    measurements flag the history, and iid returns not_run.
  - Trades per day in 10-day spells of 1 and 3: by hand, (39 - 2x3)/40 = 0.825 > 0.310, so the history is flagged.
- Effect on stored results: no figures. Stored iid runs on such histories would now be refused.

## NOT DONE
- M4: when both runs fail on the exit day and the spanning trade could only have moved the failure to the entry day, the
  status is certain and only the day is unknown. That case is now reported as not decided, with both runs shown, instead
  of "failed, on this day or the entry day". This is cautious, not wrong. A finer rule needs care: with a daily loss limit
  the entry-day part of the path could also have recovered before the close, so I did not write it tonight.
- M4: per-day marks would let the simulator split the path, but marks with times are not split at the day boundary yet.
  A trade with marks that spans days is also reported as not decided under those rules.
- M3: parametric gets no trading-frequency argument. Its every-weekday assumption is stated under a calendar rule
  instead of being changed.
- The independent verifier (tests/test_v13_account_verify.py) was not extended to spanning trades or calendar-preserving
  Monte Carlo. It still passes.

## PATCHES FOR OTHERS
1. backend/strata/futures/tools.py, account_path (owner: futures). Carry the engine's entry trade date. account/tools.py
   already copies it in, but the /account page or any other caller of account_path would miss it.
   old: `    keys = ("entry_time", "exit_time", "trade_date", "pnl", "costs", "contracts", "mfe", "mae", "marks")`
   new: `    keys = ("entry_time", "exit_time", "trade_date", "entry_trade_date", "pnl", "costs", "contracts", "mfe", "mae", "marks")`
2. For the /account page and backend/strata/api/account_api.py. No function's arguments changed, no field was removed,
   only fields were added:
   - simulate: notes text changed, and there is a new why_not_decided reason for spanning trades.
   - Path: new `spanning_days`. Trade: new `spans`.
   - pass_rate: `interval_95.method` has new text and `resamples` is 0 when all resolved starts agree.
   - monte_carlo: new `history.sessions_drawn_from` and `sessions_without_trades` under max_calendar_days, and new
     dependence fields.
   - Trade path dicts accept `entry_trade_date`.
   If the page builds trade paths itself from stored trades, it should use AT.trades_from_stored or pass `entry_trade_date` too.
