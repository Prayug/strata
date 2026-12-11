# Accounts with rules (V13)

How a strategy's historical trades behave inside an account that has limits: a funded-account evaluation, or any account
with a drawdown, a daily loss limit, a position limit or a profit target. The code is `backend/strata/account/`.

Everything here is research on recorded or simulated trades. Nothing places an order. No firm's rules are built in and no
preset carries a firm's name: **a firm's current rules must be entered, and checked against its current terms, by the
user.** `source` and `checked_on` in a rule set record where and when the user read them; nothing is fetched or checked.
A rule is modelled as written; nothing here helps to get around a rule or to hide trading behaviour.

## The trade path

A trade path is a list of plain JSON objects, one per trade:

| field | meaning |
|---|---|
| `entry_time`, `exit_time` | ISO-8601, UTC (a time without a zone is read as UTC) |
| `trade_date` | `YYYY-MM-DD`: the trading day the trade counts toward for daily rules (for futures, the exchange trade date) |
| `entry_trade_date` | optional, `YYYY-MM-DD`: the trading day of the entry under the same definition of a day; never after `trade_date` |
| `pnl` | net dollars after costs, realised at `exit_time` |
| `costs` | dollars already inside `pnl` |
| `contracts` | size |
| `mfe`, `mae` | best (>= 0) and worst (<= 0) unrealised dollars while open, or null |
| `marks` | optional, one per bar while open: `{time, low, high, close}` in unrealised dollars; the order of low and high inside a bar is unknown |

Three levels of detail exist: **marks**, **mae/mfe only**, **exit only**. A rule that cannot be decided at the level given
says so or gives bounds; it never guesses.

A trade whose `entry_trade_date` is earlier than its `trade_date`, or that was open more than 24 hours, **spans days**. It
is still counted wholly on its `trade_date`, so the daily loss limit of the day it was entered never sees its unrealised
result, and an end-of-day trailing threshold that moved when that day ended is applied to its whole path. Where its
unrealised result stood when the entry day ended is not recorded, so under a daily loss limit or an end-of-day trailing
drawdown an account that took such a trade is **not decided** (`why_not_decided` says so). A static or intraday trailing
threshold does not depend on the day.

## The rules (`account/rules.py`)

One validated JSON object; unknown fields are refused. Only `starting_balance` is required.

- `profit_target`: dollars of profit on the closed balance; looked at when a trade closes, never on unrealised profit.
- `drawdown`: `kind` = `static` (fixed threshold at start minus `amount`), `trailing_end_of_day` (highest closing balance of
  a finished day minus `amount`; moves only when a day ends) or `trailing_intraday` (highest equity, unrealised profit
  included, minus `amount`; moves the moment a high is made). `stops_rising_at`: the trailing threshold stops at the
  starting balance plus this many dollars (0 = locks at the starting balance). Equity touching the threshold ends the account.
- `daily_loss_limit`: `amount`, and `on_breach` = `stop_for_day` (the open trade is closed, no more trades that day) or
  `fail`. Measured on the day's closed result plus the open trade's unrealised result. No default for `on_breach`.
- `position_limit`: `contracts`, `over_limit` = `reject_trade` (counted) or `fail`.
- `consistency`: `max_day_percent`: at the moment of passing no single day may hold more than this share of the total
  profit; until it holds, the target does not count and trading goes on.
- `min_trading_days`, `max_trading_days`, `max_calendar_days`.
- `fees`: `commission_per_contract` (round turn, ONLY if the trades do not already include it), `evaluation`
  (`amount`, `billing` one_time | monthly), `reset`, `activation`. Fees other than commission are reported, never taken
  off the balance.
- `payout` (accounts without a target): `profit_split_percent`, `threshold`, `min_trading_days_between`, `buffer`. A
  withdrawal does not lower a trailing threshold, so a payout that leaves the balance at or under the threshold ends the
  account that day (rule `drawdown`, with the cause in the events); a `buffer` of at least the drawdown distance avoids it.

`reading(rules)` says the rule set back in plain English, for the user to compare with the account's terms.

### What is refused before anything is calculated

Every number in the rules must be an ordinary finite number: infinity and NaN are refused (a typed `1e400` reads as infinity).
Dollar amounts are at most $1,000,000,000 and day counts at most 100,000; amounts that must be positive (the starting balance,
the profit target, a drawdown or daily loss amount) are refused at 0 or below. The page's size multiplier is more than 0 and at
most 1,000, and the Monte Carlo view takes 100 to 20,000 simulated accounts, 1 to 2,520 trading days and blocks of 1 to 250
days. The page's routes (`/api/account/...`) check all of this first and name every problem at once, in one sentence, each by
the field the page shows; nothing is run when any is wrong. A saved rule set that was started from one of the examples is
labelled as the user's own rule set ("started from a Strata example"), not as the example.

Saved rule sets live in `account/rule_sets.json` in the data folder. When that file exists but cannot be read (not valid JSON,
not text, or not rule sets by name: a hand edit or a sync conflict), the list says so and names the file instead of listing
nothing, and saving or deleting a rule set is refused (HTTP 409) with the file left exactly as it was: writing would replace it
and lose the sets in it. Repair the file, or move it out of the data folder to start a new one. A missing or empty file holds
no rule sets.

### Two ILLUSTRATIVE rule sets

These are made-up examples to show the format. **They are not any firm's rules.** Enter and check your own.

```json
{"name": "ILLUSTRATIVE example A (not any firm's rules)", "starting_balance": 50000, "profit_target": 3000,
 "drawdown": {"kind": "trailing_end_of_day", "amount": 2000, "stops_rising_at": 0}, "min_trading_days": 5,
 "consistency": {"max_day_percent": 50}, "fees": {"evaluation": {"amount": 100, "billing": "monthly"}, "reset": 80}}
```

Example B is A with `"drawdown": {"kind": "trailing_intraday", "amount": 2000, "stops_rising_at": 0}` and
`"daily_loss_limit": {"amount": 500, "on_breach": "stop_for_day"}`.

## The event order (`account/simulate.py`)

1. Days in date order; inside a day, trades in entry order; inside a trade, its marks in time order, then its exit.
2. Before a trade: none on a day the daily limit stopped; the position limit rejects (or fails).
3. At every mark: equity = closed balance + unrealised. An intraday trailing threshold follows the highest equity
   including unrealised profit. The drawdown and the daily loss limit are checked on that equity. A breach ends the
   account (or stops the day) at that moment, whatever the trade did afterwards.
4. At the exit: the result joins the balance; the limits are checked again (a closed balance at or under the drawdown
   threshold ends the account even when the daily limit, being the higher level, stopped the day first); then the target,
   which counts only when the minimum trading days and the consistency rule hold.
5. At the end of the day: an end-of-day trailing threshold moves on the closing balance; payouts (and the threshold is
   looked at again after one); maximum trading days.

Inside one bar (or, with mae/mfe only, inside one trade) the order of the low and the high is unknown, so every account is
followed twice: **conservative** (favourable extreme first, which raises an intraday trailing threshold, then the adverse
one) and **optimistic** (adverse first). An outcome is `decided` only when both end the same way on the same day. With
exit-only trades and a rule that looks inside trades, only a failure on the closed balance is certain (and not even that
when a daily limit stops the day); everything else is `not_decided`. Trades open at the same time are followed one after
another, so such an account is reported as not decided.

## Historical pass rate (`account/passrate.py`)

An account is started on every trading day of the path and followed: passed (days taken), failed (rule, day), or
unresolved when the data ended. Unresolved starts are **censored**: reported apart, never counted as a pass or a failure.
`pass_rate_range_over_censored_percent` gives the rate if every censored start had failed and if every one had passed.

**The denominator, defined once** (`pass_rate` in the output): every start of the path, less only the starts still
running when the data ended, which are counted (`still_running`) and named (`still_running_starts`). No other start is
left out. The rate given first is the stricter (conservative) reading's; `bounds_percent` are the lower and the higher of
the two readings' rates over the same starts, so the headline lies inside its bounds by construction. `decided` carries
counts only (the starts both readings end the same way on the same day, and how many of the others still end the same way
under both): a rate over the decided starts alone is not given, because the starts left out of it (readings that differ
only in the day of the failure or in a daily-limit stop) are mostly failures under both readings. Until V13 fix5 that rate
was in the output and was quoted to a user first: 21.62% (144 passed / 522 failed of 717 starts) against the readings'
20.28% (145 / 570, 2 still running) and 20.42%. The page and the assistant's tool now lead with 20.28%, between 20.28%
and 20.42%; a stored answer that quoted the decided rate keeps its text, and the same question asked again gives the
stricter reading's rate.

`failing_day_result` summarises the trading result of the day each failed attempt ended (drawdown or daily loss limit
only; the account is closed at its threshold, so that loss is at most the distance left to it): one big day or the end of
a slow bleed. `path.contracts_per_trade_before_size` says what one trade of the backtest holds, so a size multiple can be
chosen knowing it. One account (`account_simulate`) carries `failing_day_result` too.

**With no profit target the answer is survival, not a pass rate** (V13 fix7, held-out users r2 A4). No start can pass, so
`answer_kind` is `"survival"` (otherwise `"pass_rate"`) and `pass_rate` holds the survival counts and their sentence (`words`:
"survived to the end of the data X times and failed Y times", the failures by rule, and "all 12 failed on 10 Dec 2026" when
every failure fell on one day). No rate is given anywhere: `pass_rate_percent` and `pass_rate_range_over_censored_percent`
are absent from both readings (and from the commission and size sensitivity and the control), `interval_95` is null and
`interval_is` says why. Before, the page led with "passed 0 times ... 0.0%", an interval of 0.0% to 85.3% and "if every
still-open start had passed, 65.2%" for an account that "never passes". The page follows `answer_kind`; it hides nothing on
its own. When every failure fell on one day, the shortest-lived failure is only the latest start: the page's example says so.

**The failing day, start by start** (users r2 A6). The page said "the day's trading came to -$239.51 at the median (the
middle half -$239.51 to -$239.51, the worst -$239.51)" for SPY backtest c065dd49a1f2 under a $9,663 trailing intraday limit,
and the assistant's `account_simulate` said -$222.76 for "the same moment". Recomputed by hand from the 713 stored trades
(mae/mfe at mid prices, the stricter order): both are right, for different starts. The start of 19 Jan 2024 peaks at
$100,356.48 (its first trade's best unrealised value), so its threshold is $90,693.48 and the last day, from $90,916.24,
ends at -$222.76; the start of 25 Jan 2024 ends at -$235.97 and the ten starts from 26 Jan to 12 Feb 2024 at -$239.51. The
same function (`simulate._run`) gives every one of these figures, for the pass rate and for one account alike.
`failing_day_result` now also carries `values` (each figure with its starts), `all_on_one_day` and `words`, which say this.

`drawdown_basis` says what the page's drawdown follows: equity with open results included (at mid prices for a stored options
backtest), so a trailing threshold can run higher than the backtest page's largest fall from a peak, which is measured on
closed trades at the end of each day (a $9,663 limit failed here on a backtest whose largest fall was $9,662.68).

The Account rules page's address names the question it answered: `/account?backtest=<result id>&rules=<the rules
object, JSON, URL-encoded>&size=<multiple>`. Opening it fills the form and runs that question (the run is
deterministic); the assistant's tools return such an address as `page`. A link whose rules are not a JSON object runs
nothing and says so. The page's Size box is read as a plain number above zero (a point for decimals): anything else (`1,5`,
empty, 0, words) runs nothing and says so beside the box; it never falls back to 1. A link without a size runs the backtest's own
size (1), and the address written after a run carries the number that was run, never the box's text.

Starts on neighbouring days share trades, so they are not independent: the 95% interval comes from a **moving-block
bootstrap over start days**, not a binomial interval. The block is the longer of the 90th percentile of the days a start
took to resolve and twice the lag at which the pass/fail series of the starts stops being autocorrelated (at least 5); a
history then holds few blocks (`effective_blocks`, printed as a number in `interval_is`), so the interval is the estimate plus or minus Student's t on
(blocks - 1) degrees of freedom times the bootstrap standard error. On synthetic dependent histories with a known truth
it covered the truth 80% of the time with 400 starts, 86% to 90% with 500 and 96% with 1,500, for a nominal 95% (the median-block
percentile interval used before: about 70%; a binomial interval: about 27%). With few blocks it is still somewhat too
narrow, and with 4 or 5 blocks it is very wide: that width is what the history can tell. When every resolved start ended
the same way (0% or 100%) every resample does too and the bootstrap has no spread; the interval is then a one-sided 95%
bound from the number of independent blocks of resolved starts B (resolved starts / block): all B pass with probability
p^B, so the lower bound is 0.05^(1/B) (60.7% for 6 blocks), and for 0% the upper bound is 1 - 0.05^(1/B). Also: days to pass, failures by
rule, how often the daily limit stopped trading, sensitivity to commission (each value replaces the rules' commission)
and to size (every trade's result, costs and unrealised values scaled; fills assumed unchanged), and a random-entry control
when a second trade path is given.

## Monte Carlo (`account/montecarlo.py`)

Each output lists its assumptions and is seeded. `block_days` (default): whole historical days in blocks of `block_days`
consecutive days. `iid_trades`: single trades drawn independently; it is run only after measuring the dependence of the
history (lag 1-5 autocorrelation of daily and trade P&L, Ljung-Box, Wald-Wolfowitz runs test; and for the size of the
results, since independent signs with large results in spells are not independent trades: the lag-1 autocorrelation of
|daily P&L| and of |trade P&L|, Ljung-Box on |daily P&L|, and the lag-1 autocorrelation of the number of trades a day) and is refused when any
measure is beyond its 95% band (or when the history has fewer than 20 trading days and the dependence cannot be measured), unless `allow_iid_with_dependence` is set, in which case the output still says it is not
appropriate. Several tests at 5% each will sometimes flag independent data; the refusal errs on the side of not using IID.
`parametric`: win rate, win and loss sizes (optionally spread), trades per day; a trade is assumed to go straight to its
result, so its path is known and the two readings agree. Outputs: pass / fail / censored shares with Monte Carlo standard errors, risk of ruin (share ended by the
drawdown), days to pass and to fail. Accounts still running at `horizon_days` are censored. A history of fewer than 30 trades
carries `few_trades`, a sentence the page shows above the figures: every simulated account is built from those same few trades
(users r2: "100.0% passed, standard error 0 points" from 12 Mondays picked after seeing a weekday table).

With `max_calendar_days` in the rules the resampling methods keep calendar time: they draw from every weekday between the
first and last day of the history (every calendar day when the path has trades on weekend dates), the ones without trades
included, and `horizon_days` counts those days traded or not. Without the calendar rule the days without trades are left
out (no other rule counts calendar days). `parametric` and a fixed `trades_per_day` trade every simulated weekday; under a
calendar limit that assumption is stated with the figures.

## Tools (`account/tools.py`)

`account_simulate`, `account_pass_rate`, `account_monte_carlo`: plain JSON in and out, each taking `trades` or the
`result_id` of a stored backtest. **What a stored Strata options backtest gives:** entry and exit time, net `pnl`, costs
(commissions + slippage), contracts (summed over the legs), and `mfe`/`mae` of the whole position at the engine's mark
times, valued at **mid prices** after the entry commission. No per-bar marks. So the level is mae/mfe only: intraday rules
come as bounds, and mid valuation is kinder than the bid/ask a forced close would get. Each trade counts toward the
New York session date of its exit; the session date of its entry is passed as `entry_trade_date`, so a position held
overnight spans days (above). A futures backtest's trades carry the engine's own `entry_trade_date` (futures trade dates
begin at 18:00 New York the evening before). Withheld (unconfirmed) results are refused.

## Verification (`backend/tests/test_v13_account_*.py`)

- Gambler's ruin: the probability of +a before -b and the expected number of trades, solved exactly by the linear
  recurrence (unequal win and loss sizes), equal the textbook formula when win = loss, and a hand-solved case; the
  parametric simulation (4,000 accounts) matches them within 4 standard errors (symmetric and two asymmetric walks) and
  the duration within 7%.
- Event order on hand-built paths: a trade that touches the intraday trailing threshold and then recovers fails; the same
  path survives under end-of-day trailing; the end-of-day threshold ignores an unrealised high given back; the daily limit
  counts unrealised; unknown order inside a bar is not decided; minimum days and consistency delay the pass.
- Hypothesis properties, start by start in each reading: a larger drawdown allowance never turns a pass into a non-pass;
  intraday trailing is never more lenient than end-of-day trailing with the same amount.
- Censoring: starts the data ends on are counted apart.
- An independent check (`test_v13_account_verify.py`): a second, plain simulator written from the trade-path contract
  is compared with this one in both readings on random synthetic paths and rule sets (all three drawdown kinds, daily
  limits that stop or fail, consistency, minimum and maximum days, position limits, payouts; exact ties included). The
  verifier ran it on 16,000 paths (56,846 runs) with no disagreement after the fixes it found: a closed balance at
  the threshold under a stopping daily limit, a payout onto the threshold, the record shown for exit-only trades, and
  parametric trades given two readings. Also there: a bar that makes a new high and breaches; target and drawdown in one
  bar; a daily limit hit exactly; a trade across midnight on its trade date; fees larger than the profit; whole days and
  seeds in the block Monte Carlo; and the coverage of the pass-rate interval on dependent histories.

## Worked example (real output)

On a sandbox snapshot (`mk_sandbox.sh account-build --with-library`), stored backtest `9c86c59aa60b`: SPY, buy 1
at-the-money put expiring the same day at 09:35 New York time, closed at 15:30, every session, $0.70 commission per
contract and 1% slippage; 709 trades from 2024-01-19 to 2026-12-04 (net -$752 over the period, after $3,424 costs).
Called through `Toolkit.call` with the registration below applied in memory.

`account_simulate`, rules A, from the first day: decided, **failed** by the drawdown on 2024-06-25 after 102 trading days
(balance $49,268.20 at the threshold); evaluation fees $600 for 6 months, $80 to start again.

`account_pass_rate` (0.82 s for A with the sensitivity runs, 0.36 s for B; rerun by the verifier after the interval changed):

| | starts | decided (count) | conservative passed / failed / censored | pass rate cons. | pass rate opt. | 95% block bootstrap (cons.) |
|---|---|---|---|---|---|---|
| A (end-of-day trailing) | 709 | 709 | 112 / 577 / 20 | 16.26% | 16.26% | 0% to 40.26% (block 164 days, 4.3 blocks) |
| B (intraday trailing, daily limit) | 709 | 570 | 41 / 657 / 11 | 5.87% | 18.48% | 0% to 12.54% (block 139 days, 5.1 blocks) |

Counting the censored starts as all failed or all passed: A 15.80% to 18.62%; B conservative 5.78% to 7.33%.

Under A the trading days to pass had median 56.5 (p10 17.1, p90 96.9, 5 to 123). Under B the daily limit stopped trading
in 81 of 709 conservative runs. Commission 0 / 1 / 2 dollars per contract on top: A 16.26 / 14.97 / 12.21%.
Size x1 / x2 / x4: A 16.26 / 8.13 / 6.83% (median days to pass 56.5 / 15 / 13); B conservative 5.87 / 4.30 / 0.85%,
optimistic 18.48 / 8.02 / 9.29%. The interval for A is wide because neighbouring starts share their trades: the 709
starts carry far less information than 709 independent accounts would: about four or five independent blocks.

`account_monte_carlo`, rules A: the dependence check found the lag-1 autocorrelation of daily (and trade) P&L at -0.0976,
outside +/-0.074 (Ljung-Box over 5 lags p = 0.053, runs test p = 0.134), so `iid_trades` was **not run** and said IID is not
appropriate. `block_days` (2,000 accounts, blocks of 5 days, horizon 250 days, 0.59 s): passed 22.85% (MC s.e. 0.94),
failed 76.55% (all by the drawdown), censored 0.6%, median 63 trading days to pass. That differs from the historical 16.26%
because the resampled order of days is not the historical one: the historical figure is what happened on this path, the
simulation is the spread under its assumptions. Neither is a forecast.
