# How a backtest plan is tested

This is the definition of what happens to a plan of `"kind": "backtest"` (`backend/strata/plan/schema.py`, class
`Backtest`): an options position opened and closed by fixed rules and tested on recorded option prices. It is run by
`strata.plan.backtest.run`, which compiles the plan into one configuration of the options engine, reads that
configuration back, runs it, and has every trade checked by an independent audit (`strata.plan.audit`). A figure is
reported only when every check passes.

The other kind of plan, a price-history study, is defined in `docs/PLAN_CALCULATION.md`. A backtest uses that document's
moments (section 2), values and conditions (sections 3 to 5) for its entry conditions.

## 1. The parts of a plan

| field | what it says | left out |
|---|---|---|
| `symbol` | the instrument | required |
| `period` | the dates to test, as in a study | every date the chosen prices cover |
| `legs`, `shares` | one position: its options, and shares held with each unit | |
| `positions` | two to four alternative positions instead of `legs`, each with a `label` and its own `when` | |
| `entry` | when a position is opened: `at` or `trigger`, `where`, `max_open` | required |
| `exits` | how it ends | required |
| `size` | how many units each trade takes | 1 contract |
| `account` | `capital`, `reinvest`, `daily_loss_limit` | $100,000, reinvesting, no limit |
| `costs` | `commission_per_contract`, `slippage_percent`, `slippage_dollars` | $0.70, 3%, $0 |
| `prices` | `"auto"`, `"intraday"`, `"end_of_day"` or `"modeled"` | `"auto"` |
| `assumptions` | what the request left open and how it was filled in, shown with the result | none |

A **unit** is one copy of the position: every leg's `quantity` of contracts, and `shares` shares. A butterfly unit is
one bought call, two sold calls and one bought call. Every leg is written out; there are no named structures.

## 2. The prices a backtest runs on

- **Intraday trades**: one-minute bars of option TRADES, that is prices at which contracts actually traded. There is no
  bid, no ask and no open interest. `describe_data` describes them as covering expirations 0 to 7 calendar days from the
  session, and strikes within about 3% of the previous close, and lists the sessions stored as incomplete.
- **End-of-day quotes**: the bid and ask of the whole option chain once a session, at the 16:00 close, for any
  expiration.
- What a given store holds (which instruments, which kind, from which date to which) is stated by `describe_data` and by
  the "STORED NOW" line of the backtest guide that the `plan_guide` tool returns, both written from the store itself
  (the guide printed by `python -m strata.plan guide` has no such line and points to `describe_data`). This document
  names no dates.

`prices` chooses the source:

- `"auto"`: the intraday trades when every leg of every position can only expire within 7 calendar days of the entry;
  otherwise the end-of-day quotes. The most days a leg can be from its entry is counted from its rule alone, whatever its
  `pick`: `days` n: n. `sessions` n: 0 for 0,
  else `n + 2 * ((n + 4) // 5) + 1` (1 session can be 4 days: a Friday to the Tuesday after a Monday holiday).
  `weekday`: `7 * weeks_ahead + 4`. `date`: the days from the first day of the plan's period to that date (no entry is
  earlier); with no first day in the period it is unbounded, and the end-of-day quotes are used. So "the 10 January
  expiration" entered at 10:00 is tested on intraday trades when the period starts between 3 and 10 January (not later:
  a period may not start after a leg's own date), and is refused
  with that way out when it starts earlier. With several dates, the start offered is the LATEST date less 7 days, and only
  when following it alone is accepted: when the dates are more than 7 days apart no start works (the period may not start
  after a leg's date), and the refusal says so instead; with a leg counted from the entry (`days` 30) beside a date, the
  refusal says that leg must change too. The other ways out it offers are also ones that are accepted when followed as
  written: entering and exiting at the close means an exit at the close of a LATER session (`sessions_later` 1 or more)
  or `hold_to_expiration` (an exit at the close of the entry day is not after the entry), and it needs end-of-day quotes
  of the instrument, which the plan check cannot see (it says so, and the store's own refusal follows when there are
  none); "expirations within 7 days" names every leg that must change, a dated one included. The reason for the choice
  is kept in the result (`prices.why`).
- `"intraday"` or `"end_of_day"`: that source. A plan with `"intraday"` and a leg whose expiration is given as `days`,
  `sessions` or `weekday` and always falls more than 7 days after the entry is refused (again counted from its rule alone:
  `days` 10 with `pick` `at_most` is refused). A leg given as an exact `date`, or
  one that falls more than 7 days out on some entries only, is not refused for that, although nearly every
  stored one-minute trade is of a contract within 7 days of expiring (section 12).
- `"modeled"`: theoretical prices (American options priced from a volatility taken from the VIX), used only when an
  estimate is asked for. The headline then says "on THEORETICAL option prices from a volatility estimate, not recorded
  ones", a note says every figure is an estimate, and the audit compares no fill with a stored price.

The two recorded sources are never mixed in one result, and one is never swapped for the other after a plan is accepted.

On end-of-day quotes:

- Every entry must be `"at": ["close"]` (no trigger), and the exit must be `"time": "close"` (on any session) or
  `hold_to_expiration`. `after_minutes`, `underlying_up` and `underlying_down` are refused.
- The position's price is known once a session, at the close, so a target or stop is looked at only then.

**The tested period** is the plan's period cut to the first and last stored session of the chosen source. When it is cut,
the headline says "tested only from ... to ..." and the first note says why. A period that does not overlap the stored
prices is refused. The engine runs on to the last stored session, so that a position opened near the end of the period
reaches its own exit.

## 3. Entry moments

An **entry moment** is a session and a New York minute of day at which a position is to be opened.

- `at`: each moment in the list is its own entry, resolved on each session as in `PLAN_CALCULATION.md` section 2. A
  moment that does not resolve on a session (14:00 on a 13:00 close) gives no entry there. Two entry times on the same
  minute are refused.
- `trigger`: the first minute of the window `from` to `to` (default: the open to the close) at which the event of a
  `reaches` holds; the entry is at the END of that one-minute bar, its minute plus 1. A bar starting at 11:30 that
  reaches the level gives an entry at 11:31. The level must be known when the window starts.
- `where` (and, for an alternative, its own `when`): every condition must be true. A session on which a condition is
  unknown is not entered, and is counted as not evaluable. Everything a condition reads must be known at the moment of
  entry: the session's own close, high, low or volume, a price after the entry, the VIX close of the entry session, or
  any `day` above 0 is refused (an entry at the close may use the session's own figures).
- `"entry"` as an anchor (`{"type": "price", "at": "entry"}`, `"entry-5"`) is replaced, for each entry time, by that time
  moved by its minutes. With a `trigger` it is refused, because the moment of entry differs from session to session.
- On intraday prices an entry at or before 09:30 is refused: a recorded price is the last trade in the five minutes
  before the moment, and options begin trading at 09:30. "At the open" is written `"open+1"` (09:31) and said in
  `assumptions`.

**Worked out twice.** For each position and each entry time, the entry conditions become a study whose period is the
tested period and whose measure lists the entry minute of every session that meets them. That study is calculated by
the two independently written study programs, and the results are compared session for session and minute for minute
(`strata.plan.agree.compare`). When they differ in any place, the result is withheld and nothing is run. More than
10,000 sessions meeting the conditions of one entry is refused.

**`max_open`** is how many positions may be open at once across the whole account, all alternatives together. Left out,
it is 1. It must be given whenever two positions could be open together: several entry times; `sessions_later`;
`hold_to_expiration` or `on_expiration_day` with a leg that can expire after the entry day; or alternatives. An entry
that would exceed it is skipped, counted as "a position was already open (the plan allows N at a time)".

**Alternatives** (`positions`): at each entry moment, every position whose own `when` holds is opened, subject to
`max_open`. Each is compiled as its own engine strategy in one shared account.

## 4. Moments that do not become trades

Every moment is either a trade or skipped with a reason; the result lists each reason with its count and up to five
example dates, and a check fails when `moments != trades + skipped`.

| reason | when |
|---|---|
| the expiration's weekday had already passed in the entry's week | a `weekday` expiration with `weeks_ahead` 0, entered later in the week |
| the expiration date had already passed | a `date` expiration before the entry |
| closing N minutes after the entry would be after the session's close | `after_minutes` past a 13:00 close |
| the exit time does not exist on the exit session (it closes at 13:00) | a clock exit after 13:00 on an early close |
| the exit time is outside the regular session on the exit session (said in another zone, it is a different New York time in part of the year) | an exit time said in a zone whose clocks do not move with New York's (Arizona, Hawaii, or a zone that changes its clocks on other dates, such as London), on the sessions where it falls outside 09:30 to 16:00 New York time |
| the exit time is not after the entry time on that session | |
| the position would still be open when the stored option prices end (date) | |
| two of the plan's entry times fall on the same minute of that session | |
| no contract with that expiration | an `exact` pick with nothing listed (a holiday Friday) |
| no strike near enough | a dollar offset to a strike that is not listed (section 5) |
| no recorded price within five minutes | a leg had no usable price at the moment |
| no usable recorded price for the contract (no bid, or a crossed quote) | |
| the session has no option data | |
| a position was already open (the plan allows N at a time) | `max_open` reached |
| the daily loss limit was reached | section 9 |
| the size came to less than one unit | section 9 |
| the size is set by premium spent, and the position took in a credit | section 9 |
| the recorded prices at that moment gave no credit (or debit) | a `multiple` rule (section 7) |
| the account did not have the buying power for it | Reg T margin |
| the engine never reached this moment (no underlying price bar ends at that minute) | |

A reason the engine gives that is not in this list is kept in its own words, after "not taken by the engine:".

## 5. Which contracts

**Expirations.** Exactly one of:

| rule | the expiration aimed at, for an entry on date d |
|---|---|
| `days` n | d plus n calendar days |
| `sessions` n | the n-th trading session after d (d itself for 0), across weekends and holidays |
| `weekday` w, `weeks_ahead` k | weekday w of the week of d (Monday to Sunday), k weeks later; with k = 0, d itself counts |
| `date` | that date |

`pick` says what is taken when nothing expires exactly then: `exact` (no trade, counted), `nearest` (a tie goes to the
later one), `at_least` (the first on or after), `at_most` (the last on or before). Left out, it is `nearest` for `days`
above 7 and `exact` for everything else. `nearest` to 0 days is the first expiration on or after the entry day.

A contract dated on a day with no session expires at the close of the session before, and every distance above is
counted to the session a contract really ends on. The one case in the stored history is 2025-01-09, a national day of
mourning: the series dated the 9th kept its symbol and stopped trading at the close of the 8th, so from the 8th it is 0
days away, as far as the series dated the 8th (the one taken when both are stored). A count of days, sessions or a
weekday that lands on the closed day itself finds nothing expiring "exactly then". A `date` that names the closed day
finds no contract either (a known limit: the runner turns a date into a count of days from each entry, and no contract
really ends that many days away), so such a plan has no trades and says why; nothing is substituted. The audit measures
the stored expirations the same way; until V11 it compared the printed dates, which withheld every backtest whose pick
fell next to that day.

**Strikes.** A listed strike is a strike of that expiration and right in the stored chain at the moment. The contract
chosen must have a usable recorded price at the moment (section 6), and a sold leg a price above zero.

| rule | the strike |
|---|---|
| `atm` | the listed strike nearest the underlying's price at the entry |
| `atm` with `points` p | the at-the-money strike plus p dollars |
| `atm` with `strikes` n | n listed strikes above it (below for negative n) |
| `delta` | the contract whose delta, in size, is nearest; where the stored data gives no delta it is worked out from the recorded price |
| `percent_otm` p | the listed strike nearest `S * (1 + p / 100)` for a call, `S * (1 - p / 100)` for a put, `S` the underlying's price at the entry |
| `from_leg` with `points` p | the other leg's strike plus p dollars (0 is the same strike) |
| `from_leg` with `strikes` n | n listed strikes from the other leg's strike |
| `fixed` | the listed strike nearest that number |
| `premium` | the contract whose recorded price is nearest that many dollars a share |

The strict rules (`exact_strike_offsets`): a neighbouring strike is never taken in place of the one asked for.

- A dollar offset (`atm` with `points`, `from_leg` with `points`) to a strike that is not listed, or that is listed but
  has no usable price: no trade, counted as "no strike near enough". With whole-dollar strikes, `atm` +2.5 is never
  traded.
- A percentage out of the money whose nearest listed strike has no usable price: no trade, counted (as "no recorded
  price within five minutes"), not the next strike that did trade.

## 6. The price of a fill

- **Intraday**: the recorded price of a contract at minute T is the close of its last one-minute trade bar that ended by
  T (the bar starting at T - 1 for T itself), provided it is at most 300 seconds old. No such bar: no price at T.
- **End of day**: the ask when buying, the bid when selling.
- An order is filled at its moment itself. A trade filled at any later time fails the check of section 10.
- **Slippage**: a fill is the recorded price `p` made worse by the percentage first and the dollars after it:
  `p * (1 + s * slippage_percent / 100) + s * slippage_dollars`, with `s` = +1 when buying and -1 when selling, never
  below 0. With 3% and $0.05: a print of $0.96 is bought at `0.96 * 1.03 + 0.05 = $1.0388`; a print of $0.51 is sold
  at `0.51 * 0.97 - 0.05 = $0.4447`.
- **Commissions**: `commission_per_contract` for every contract each time it is bought or sold. Nothing is charged per
  order, and nothing when an option expires or is settled.
- Slippage and commissions apply to options only. Shares are filled at the underlying's own price, with no cost.
- **No size limit**: the size shown on the quote and the volume traded are ignored; every fill is the whole order at the
  recorded price, never a partial fill.
- An entry at which any leg has no usable price is not taken, and is counted (section 4).
- The account is a Reg T margin account. It never closes a position on a margin call and earns no interest on cash.

## 7. Exits

Whichever rule is met first closes the whole position. Exactly one of `time`, `after_minutes` and `hold_to_expiration`
must be given, so that the plan says how the position ends when no target or stop is hit.

**Targets and stops** (`profit_target`, `stop_loss`) are measured per unit against the **premium**: the cash paid or
received to open one unit, at the entry fills (after slippage, before commissions). The position's gain or loss is what
closing it would give at the closing fills (the recorded prices made worse by the slippage), before commissions.

- `percent` p: a target is met when the gain reaches p% of the premium; a stop when the loss does.
- `multiple` m: the position's price at m times its entry price; the same as `percent` `|m - 1| * 100`.
- `dollars` x: the gain (or loss) reaches x dollars per unit.
- On intraday prices they are looked at once a minute, and only at a minute when every open leg has a usable recorded
  price. On end-of-day quotes, once a session at the close. A price can pass through a stop between two looks, and the
  loss is then larger than the stop.

A position BOUGHT with an entry fill of $1.00 a share ($100 a unit):

| rule | closes when the position can be sold for |
|---|---|
| target `percent` 50 | $1.50 (a gain of $50) |
| target `multiple` 2 | $2.00 (the same as `percent` 100) |
| stop `percent` 50 | $0.50 (the same as `multiple` 0.5) |
| target `dollars` 100 | $2.00 (a gain of $100 a unit) |

A position SOLD with an entry fill of $1.00 a share ($100 a unit of credit):

| rule | closes when buying it back costs |
|---|---|
| target `percent` 50 | $0.50 (the same as `multiple` 0.5) |
| stop `multiple` 2 | $2.00 (a loss of $100, the same as `percent` 100) |
| stop `percent` 200 | $3.00 (a loss of $200, `multiple` 3) |

These are refused: a `multiple` of 1; a target and a stop that are both multiples on the same side of 1; and, when every
leg is bought, a stop of 100 percent or more, a stop multiple above 1 or a target multiple below 1; when every leg is
sold, a target above 100 percent, a target multiple above 1 or a stop multiple below 1.

**A `multiple` fixes the side.** A target below 1 or a stop above 1 is written for a position opened for a credit; a
target above 1 or a stop below 1 for one opened for a debit. A moment at which the entry fills would open the position
the other way, or for nothing, is not traded, and is counted ("the recorded prices at that moment gave no credit").
Every trade is checked again after the run.

**The underlying** (`underlying_up`, `underlying_down`): the position is closed when the underlying has risen (fallen) by
at least that many percent from its price at the entry. It is looked at once a minute.

**Time:**

- `time` alone: at that time on the entry day. It must be after every entry time, and at or after the end of a trigger
  window (refused otherwise).
- `time` with `sessions_later` n: at that time on the n-th session after the entry day.
- `time` with `on_expiration_day`: at that time on the day the nearest leg expires.
- `after_minutes` n: n minutes after the entry, within the same session (one that would end after 16:00 is refused).
- `hold_to_expiration`: nothing closes it but a target, a stop, an underlying rule or expiration.
- `"close"` is the session's close, 13:00 on an early close. A clock time in another zone must be one New York time on
  every session where it falls inside the regular session, or the plan is refused (11:30 Arizona time is 14:30 New York
  time in summer and 13:30 in winter: the refusal names the times and says to test each stretch of the period in which it
  is one New York time as a plan of its own, each year's separately, or to tell the user; a stretch in which the time is
  outside the regular session has nothing to test, and the refusal says so). Where it is inside the session
  in part of the year only (10:30 Hawaii time: 15:30, or 16:30), the sessions on which it falls outside are skipped with
  that reason. On intraday prices an exit at 09:30 on a later session is refused; when a time said in another zone is 09:30
  in part of the year only (07:30 Arizona time), the refusal says not to write "open+1" in its place, which would move it
  on every other session too.

**Settlement.** An option still open at its expiration is settled at its value against the underlying's official close
that day: `max(S - K, 0)` for a call, `max(K - S, 0)` for a put. Below $0.01 it expires worthless. No shares are
delivered and no option is assigned early. An exit at the close of the day an option expires IS that expiration, on a
13:00 close as on any other day: the option is settled, not sold. What is not settled there (the shares, a leg expiring
later) is sold by that exit at the close, at its price at that minute; with no exit decided before the settlement, a leg
or the shares filled rather than settled must be the plan's time exit at that same close, or the audit fails it under
`exits`.

**Options that expire before the time exit** (an entry on a Friday into that Friday's expiration, closed "at the next
session's close"): the options are settled at their expiration, the trade's exit reason is "expiration", and a note
counts such trades.

**An exit that finds no recent price.** When a leg has had no trade in the five minutes before the exit's moment, the
exit waits for that leg's next trade in the same session, and no longer.

- If every such leg traded earlier in the session, the exit is made at the session's close at each leg's last trade of
  the session, however old. Such exits are flagged (`exit_at_last_session_price`), counted in a note, and checked by the
  audit against that bar.
- If a leg has no stored price at all that session (it did not trade, or its strike is outside the strikes stored for that
  day), the exit cannot be priced there and is filled on a later session. This fails the audit's late-exit check,
  whichever rule the exit came from (the time exit, a target, a stop or an exit on the underlying), and the whole result
  is withheld: no figure is given rather than figures with positions held longer than the plan says.
- A position expiring that day may instead be settled at its expiration. When the exit was decided on that session and a
  leg had no recent price, the exit waits; at the close the legs expiring that day are settled and the others (and the
  shares) are filled at the close at their recorded prices. The engine records such a trade as "expiration"; the audit
  judges it by the rule that decided it. That rule is the one the legs filled at the exit are recorded with (legs naming
  different rules fail). With no leg left to fill it is the time exit when the decision is at the plan's time on that
  session, an exit on the underlying when the underlying had moved that far at the decision, and otherwise unknown: such a
  trade is "not checkable" (never passed) when the plan has a target or a stop, and is judged as a settlement (refused
  unless the plan holds to expiration) when it has neither. A time exit decided at its moment and finished this way is a
  time exit filled late within its session, accepted as above; one decided after the plan's time fails; a target or a stop
  is judged as any deferred one (its level at the decision is not in the record). Every settlement and every fill of such a
  trade is still checked under `prices`, and its money under `profit_and_loss`.
- A position whose exit was decided on one session and never filled, and one of whose options then expired on a later
  session, is recorded by the engine as an expiration. The audit treats it as what it is, the same late exit as above
  (the plan's exit fired and the position was held past that session), not as a settlement the plan does not allow.

A trade still open when the stored prices end fails a check (section 10); such moments are skipped beforehand (section 4).

## 8. Shares in a position

`shares` is the number of shares in one unit, negative for short. 100 shares with one sold call is a covered call.

- The shares are bought and sold with the options, at the underlying's price at that moment, with no slippage and no
  commission.
- When the options are settled at expiration, the shares are closed with them, by one rule read from the trade record:
  shares recorded with the settlement's name (held to expiration, nothing else closes them) are closed at the same
  official close; shares recorded with the name of an exit of the plan (a time exit at the close of the expiration day,
  or an exit decided earlier that session and finished by the settlement, section 7) were sold by that exit at the close,
  at the underlying's price at that minute, which can differ from the official close. The audit checks each against that
  price, and that the shares were closed on the session the options were settled; a note counts the two kinds.
- Shares alone are not a position: a plan needs at least one option leg.
- For the maximum loss, 100 shares count as one bought call. Short shares make the maximum loss undefined.

Shares held through many trades, with calls sold against them, are tested as the calls alone; the figure
`underlying_change_per_100_shares` is what 100 shares held over the period did.

## 9. Size and the account

Units are rounded down.

| `size.type` | units |
|---|---|
| `contracts` | `value` (a whole number, at most 1000) |
| `risk_dollars` | `value` divided by the risk of one unit |
| `risk_percent` | `value`% of the account, divided by the risk of one unit |
| `premium_dollars` | `value` divided by the premium paid for one unit at the entry fills |
| `premium_percent` | `value`% of the account, divided by the premium paid for one unit |

- **The risk of one unit** (`basis` `"max_loss"`, the default) is its maximum loss at expiration, worked out from the
  strikes and the entry fills (slippage included, commissions not). It needs one expiration for every leg and no more
  calls sold than bought (100 shares count as one); otherwise the plan is refused.
- `basis` `"stop_loss"` (risk sizes only, and only with a stop): the loss at the stop, `percent` of the premium or the
  stop's dollars, capped at the maximum loss. The real loss can be larger when the price jumps through the stop.
- Premium sizes are for positions that cost money to open. A plan whose legs are all sold is refused; a moment at which
  the position takes in a credit is skipped.
- `at_least_one`: one unit when the budget covers less than one. Otherwise such a moment is skipped ("the size came to
  less than one unit"). It is not allowed with `contracts`.
- **The account**: percentage sizes are of the account's value at each entry when `reinvest` is true (the default), or of
  `capital` when it is false.
- `daily_loss_limit`: no new entry in a session once the positions CLOSED in that session, across the whole account,
  have lost that many dollars or more in total, commissions included. Open positions are not counted.
- The engine's own cap on units is set to 1,000,000; a trade that reaches it fails a check.

## 10. The checks, and the three statuses

Before anything runs, a plan is refused, with the reason and what to write instead, when it breaks a static rule
(`strata.plan.validate`), when the compiler cannot execute it faithfully (`backtest.refusals`), or when the stored data
cannot serve it (`backtest.scope`: no prices of that kind for the instrument, or no overlap with the period). The plan
check (`check_plan`, `python -m strata.plan check`) applies all three, so a reading is not shown for a plan the run would
refuse for one of these reasons.

Then, in order:

1. **The entry moments** are worked out by both study programs and must agree (section 3).
2. **The read-back**: the engine configuration is read back into plan terms and compared with the plan, field by field:
   prices, costs and the order of the two slippages, once-a-minute looks at prices at most five minutes old, no size
   limit, the strict strikes, settlement and shares, `capital`, `max_open`, every leg's side, right, quantity, strike
   rule and expiration on every entry date, every exit rule, the size and the account, and every entry moment. An
   exit that the engine holds as an expression is compared by its structure: which comparisons, joined by `and` or
   `or`, in which order, and any `not`. Only spelling is ignored (spaces, redundant brackets, `-0` for `0`). Any
   difference stops the run with an error: it is a defect of the compiler, not a result.
3. **The run's own checks**: every entry moment is a trade or skipped with a reason, and every trade was entered at one
   of the moments; with no `max_open`, no moment was skipped because a position was still open; with a `multiple`, each
   trade was a credit or a debit as the multiple implies; no size reached the cap; every trade ended by a rule of the
   plan (none at the end of the stored prices).
4. **The independent audit**, written from the plan, the trade records and the stored data only, never from the code
   that compiled the plan:

| check | verifies |
|---|---|
| `entries` | every trade starts at one of its position's moments, and no moment holds two trades |
| `structure` | each trade holds exactly its position's legs: side, call or put, `quantity x units` contracts, and the shares |
| `expirations` | each leg's expiration, recomputed from the entry date, obeys the plan's `pick` among the stored expirations |
| `strikes` | each strike follows its rule; a dollar offset from another leg on every trade, the rest on the sampled trades |
| `exits` | each exit is one the plan contains and happens when the plan says (a time exit decided exactly at the plan's time: neither before nor after it, whatever minute its fill comes at), a target or stop only at its level; a trade recorded as an expiration after an exit decided earlier that session is judged by the rule that decided it (section 7) |
| `late_exits` | a time exit filled after the plan's time (no recent price) is still within that session; no target, stop or exit on the underlying is filled on a later session than the one it was decided on, or left unfilled until an option of the position expired on a later session |
| `missed_exits` | following the sampled trades minute by minute (session by session on end-of-day quotes), no target, stop or underlying level was passed before the exit |
| `size` | units follow the plan's size, recomputed from the budget and the risk of one unit |
| `profit_and_loss` | each trade's profit or loss, recomputed from its legs' prices less commissions, equals the record to the cent |
| `maximum_loss` | the maximum loss at expiration, recomputed from the strikes and entry cash, equals the record's; no trade held to expiration lost more |
| `prices` | on the sampled trades, each fill is the stored price made worse by the plan's slippage; settlements are at the official close; shares at the underlying's price |
| `costs_conformance` | each trade's slippage as the engine records it (from the middle of the recorded prices) and the total commissions and slippage equal the record's; the cost figure of the result (section 11) is recomputed apart |
| `summary` | trades, winners, losers and the net result, recomputed from the trade records alone |

5. **The audit's figures equal the record's**: trades, winners, losers, net result (to the cent), commissions and
   slippage (to the cent), the average cash to open and to close a unit, and the trades that lost more than their
   maximum loss and by how much.

The audit checks every trade against the plan, but it reads stored option prices for at most 200 trades spread evenly
over the period (all of them when there are fewer), and for none when the prices are theoretical. A strike that needs
the listed chain is checked on those sampled trades; a strike set in dollars from another leg is checked on every
trade; a strike set by delta on intraday prices cannot be checked (no delta is stored). The listed expirations are
read for every trade on recorded intraday prices, for the sampled trades on end-of-day prices, and for none on
theoretical prices; an expiration whose pick is `exact` (the default for every rule but `days` above 7) needs no
listed expirations and is checked on every trade. An item a check could not look at
is listed in its detail as "not checkable", never counted as passed.

**Statuses:**

- **confirmed**: every check passed and there is at least one trade. The headline reads, for example, "SPY, 2024-03-25
  to 2024-03-25: 1 trade, 0.0% profitable, net loss of $45.00 after $0.00 of costs (average -$45.00 a trade)." The
  tool result says under `check.coverage` what the audit looked at, for example
  `{"trades": 274, "prices_read_for": 200, "prices": "recorded", "strikes_checked": 200, "expirations_checked": 200}`:
  for how many of the trades the stored option prices were read (`"theoretical"`, and none read, when the prices are
  a model's), and on how many the strikes and the listed expirations were checked. The last two count a trade only
  when every one of its legs was checked, so a trade with one leg set by delta on intraday prices is not counted.
- **empty**: every check passed and there is no trade. The headline says that no session met the conditions, or that
  every moment was skipped and the most common reason. When there was no entry moment to trade, nothing was compiled,
  run or audited, and the result's `check.method` says so.
- **withheld**: a check failed. `figures` is empty and the headline names each failed check (the first three, then how
  many more) with how many items failed it and their share of those checked: "1 failed (about 2% of those checked)".
  The number checked is not said, because it is often the number of trades of the withheld result itself; for the
  same reason, when every item checked failed, no number is said at all: "all of those checked failed". For the check
  that the audit's figures equal the record's the headline says how many figures
  differ ("2 figures differ"). When the two calculations of the entry moments disagree, nothing is run, and the
  headline says that they pick different sessions or minutes and where the first difference lies, with no count;
  `check.method` says that nothing further was run.
  The headline holds none of the values that were compared. Those are kept apart, as unconfirmed values and not an
  answer: in the stored record (`check.checks`, `unconfirmed_figures`, `unconfirmed_notes`), in a tool result under
  the one key `unconfirmed`, on the command line under the line TECHNICAL DETAILS, and in the application under
  Technical details. A note of the run that states a number is kept with them. When only `late_exits` failed, the
  headline says how many trades could not be closed on the session the plan closes them on, with their share of those
  checked, and the first note says this is a limit of the recorded prices: an option with no stored price on that
  session (it did not trade, or its strike is outside the strikes stored for that day) has no price to close it at,
  and none is guessed.

## 11. The figures of a result

Money is in dollars, after commissions and slippage unless said otherwise. A "unit" is defined in section 1.

| figure | meaning |
|---|---|
| `trades` | number of trades |
| `winners`, `losers` | trades with a profit above 0, below 0 (a trade at exactly 0 is neither) |
| `win_rate_percent` | `100 * winners / trades` |
| `net_pnl` | sum of every trade's profit or loss |
| `average_pnl`, `median_pnl` | mean and median profit or loss a trade |
| `best_pnl`, `worst_pnl` | the largest and the smallest profit or loss of one trade |
| `average_winner`, `average_loser` | mean of the winners (positive), of the losers (negative) |
| `profit_factor` | sum of the winners divided by minus the sum of the losers; null with no loser |
| `average_pnl_interval_95` | 95% interval of the average (Student's t); null with fewer than 2 trades |
| `t_stat`, `p_value` | the average against zero, with the same t distribution |
| `commissions` | total commissions |
| `slippage` | total distance between the fills and the recorded prices they were taken from (the print; the ask when buying, the bid when selling), `x 100 x contracts`; settlements excluded |
| `total_costs` | `commissions + slippage` |
| `return_percent` | `100 * net_pnl / capital`, the starting amount |
| `max_drawdown_dollars`, `max_drawdown_percent` | the largest fall of the account's daily value from its highest earlier value, in dollars and as a percentage of that high. The starting capital is the first of those values: a loss on the first day is a fall from it (until V11 the first day's own value was the first high, so losses before the first gain were not counted). When no trade is held overnight the audit works both figures out again from the trades alone (capital plus the profit and loss of the trades closed by each day), and a difference withholds the result |
| `largest_max_loss` | the largest maximum loss at expiration of any trade, plus its commissions (a positive number); null when any trade has none |
| `largest_realized_loss` | the largest loss of one trade, as a positive number |
| `trades_beyond_max_loss` | trades that lost more than their maximum loss plus their commissions (by more than half a cent) |
| `largest_loss_beyond_max` | the largest such excess, in dollars |
| `average_units` | mean units a trade |
| `average_entry_cash_per_unit` | mean cash to open one unit, all legs together, at the fills, before commissions: positive received (a credit), negative paid (a debit) |
| `average_exit_cash_per_unit` | the same for closing or settling one unit |
| `exit_reasons` | count of trades by how they ended: "profit target", "stop loss", "the plan's time of day", "the plan's minutes after the entry", "expiration", "the underlying rose", "the underlying fell" |
| `days_to_expiration_used` | per leg (per `label.leg` with alternatives): the calendar days from the entry date to the leg's expiration, and how many trades used each |
| `underlying_first_close`, `underlying_last_close` | the underlying's close on the first and the last session of the tested period |
| `underlying_change_percent` | `(last / first - 1) * 100`: the price alone, no dividends |
| `underlying_change_per_100_shares` | `100 * (last - first)`, rounded to cents: what 100 shares held over the period gained |
| `by_position` | with alternatives only: each position's `label`, `trades`, `net_pnl` and `win_rate_percent` |

The maximum loss is the most a position can lose AT EXPIRATION. A position closed before expiration is closed at each
leg's own last recorded trade, which were not made at the same moment, made worse by the slippage, and can lose more.
Such trades are counted (`trades_beyond_max_loss`) and said in a note; a trade held to expiration that lost more fails
the audit.

Notes give, when they apply: fewer than 30 trades; the largest share of the account tied up by one position; the
largest size taken; exits made later than their moment or at a session's last trade; trades that expired before the
time exit; how settlement works; the costs used; and that targets and stops are looked at only at the close on
end-of-day quotes.

## 12. What cannot be tested

- Fills at the bid, the ask or the midpoint during the day: only traded prices are stored intraday.
- An entry or exit during the day for an option whose expiration, counted as section 2 says (from its rule alone,
  whatever its `pick`), can be more than 7 days after the entry. In a plan left to choose its
  prices (`"auto"`) the end-of-day quotes are chosen for it, and they price only entries and exits at the close, so the
  plan is refused, with ways out offered (section 2). A plan that asks for `"intraday"` is refused for such a leg only in
  the cases section 2 gives, although nearly every stored one-minute trade is of a contract within 7 days of expiring.
- An exit on the underlying's move with end-of-day quotes.
- A test before the first stored date of the chosen prices, or an instrument without that kind of price.
- An exit "when N days are left" to expiration.
- A condition on another instrument (other than the VIX values a study can read), an indicator, or an event calendar
  (Fed meetings, earnings, economic releases).
- Displayed size and partial fills, early assignment, delivery of shares at expiration, margin calls.
- A risk-based size for a position with uncovered sold calls, or with legs of different expirations.
- An entry at 09:30 itself on intraday prices.
- A position that is open across a session the data provider holds only in part. The engine leaves such a session out
  whole: it takes no entry there, and it also reads no option prices there for a position that is already open, so a target or a stop
  reached on that session is not acted on and an exit by the clock that falls there is carried out only on a later session. The audit reads the
  stored bars itself and sees it, and the result is withheld. For the stored option trades of SPY, QQQ and IWM alike these are
  seven sessions of early 2024 (01-22, 01-23, 01-24, 01-29, 02-02, 02-26 and 03-15). A plan with no position open across one of them is
  not affected.
