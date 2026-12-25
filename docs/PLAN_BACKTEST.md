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
| `costs` | `commission_per_contract`, `slippage_percent`, `slippage_dollars`, `slippage_at_least` | $0.70, 3%, $0, no least slippage (the field is then not written, so the plan's id is that of the same plan before V15) |
| `prices` | `"auto"`, `"intraday"`, `"end_of_day"` or `"modeled"` | `"auto"` |
| `early_close` | `"keep_times"`, `"skip_day"` or `"exit_at_close"`: what the plan does on a session that closes early (section 7) | `"keep_times"` (the field is then not written, so the plan's id is that of the same plan before V12) |
| `assumptions` | what the request left open and how it was filled in, shown with the result | none |

A **unit** is one copy of the position: every leg's `quantity` of contracts, and `shares` shares. A butterfly unit is
one bought call, two sold calls and one bought call. Every leg is written out; there are no named structures.

## 2. The prices a backtest runs on

- **Intraday trades**: one-minute bars of option TRADES, that is prices at which contracts actually traded. There is no
  bid, no ask and no open interest. Which (session, contract) pairs are stored is listed by the store's option-bar index
  (`MarketStore.option_bar_index`): one row for each pair downloaded to completion, `"ok"` (bars stored) or `"empty"`
  (the contract did not trade that session). A pair that is not in the index was never downloaded: nothing is known
  about it, and it is never read as "did not trade" (section 10, the check `coverage`). Which expirations the index
  holds differs from instrument to instrument and from session to session. `describe_data` lists the sessions stored
  as incomplete.
- **End-of-day quotes**: the bid and ask of the whole option chain once a session, at the 16:00 close, for any
  expiration.
- What a given store holds (which instruments, which kind, from which date to which) is stated by `describe_data` and by
  the "STORED NOW" line of the backtest guide that the `plan_guide` tool returns, both written from the store itself
  (the guide printed by `python -m strata.plan guide` has no such line and points to `describe_data`). This document
  names no dates.

`prices` chooses the source (`strata.plan.prices.price_mode`):

- `"auto"`: the intraday trades whenever they can price the plan; there is no fixed number of days (until V12 the rule
  was "every leg within 7 calendar days of the entry"). A plan that enters or exits during the session (an entry not at
  the close, a trigger, `after_minutes`, an exit time not at the close, or an exit on the underlying's move,
  `underlying_up` / `underlying_down`, which is looked at every minute) can only be priced by the intraday trades, so
  it uses them. A plan whose every entry and exit is at the close (or that holds to expiration) is decided by three
  counts over the sessions that could have its expirations (`prices.auto_sessions`): the trading sessions from the later
  of the period's start and the first session either source holds to the earlier of the period's end and the last
  session either source holds, whether or not the index has a row for them. A session could have the expirations
  unless a leg wants an expiration exactly so many days away and that day is not a trading day (a Wednesday has no
  contract exactly 3 days out). The counts are those sessions, the ones among them on which the index holds the plan's
  expirations (every position of the plan, when it has several), and the ones among them for which end-of-day quotes
  are stored. It uses the intraday trades when they are held on at least half of the sessions that could have them, or
  on at least as many sessions as the quotes are stored for (quotes stored for a sliver of the period do not displace
  trades that cover far more of it); when no quotes are stored for those sessions, it uses the trades wherever the
  index holds the expirations at all; and it uses the end-of-day quotes otherwise, including when the index holds none
  of the plan's expirations in the period. Trades of an expiration stored on a few sessions only would price those few
  and skip the rest, while the quotes hold the whole chain on every session they are stored for. The reason for the
  choice, with the counts it was made from, is kept in the result (`prices.why`) and said in the reading. The counts
  are over every session of the period, whatever the plan's entry conditions: a plan that enters on a few sessions
  only (one weekday, a rare condition) may find its expirations on most sessions of the period but not on the ones it
  enters on, or the reverse. Such a plan can name its prices itself (`"intraday"` or `"end_of_day"`).
- `"intraday"` or `"end_of_day"`: that source. No expiration is refused for its number of days. A plan that asks for
  `"end_of_day"` with a time not at the close is refused, with two ways out: enter and exit at the close (an exit at the
  close of a LATER session, `sessions_later` 1 or more, or `hold_to_expiration`), or write `"prices": "auto"`.

**What the index holds** (`strata.plan.prices.taken`). A leg's expiration is held on a session when the index has a
row, of any status, for the expiration the leg asks for from that session. `exact` (and `nearest` with 0 days) needs
exactly that many days. For `nearest`, `at_least` and `at_most` the engine takes the nearest stored expiration its rule
allows, within a tolerance of `max(6, 25% of the days)`; the plan layer is stricter, because the nearest STORED
expiration is not always the one the plan asks for. A 10-day leg picked by `nearest` would be filled with 7-day
contracts on a store that holds nothing longer, and that is a different trade. So the stored expiration the engine
would take counts as the one asked for only when no trading day lies nearer to the days asked than it does (for
`nearest`, an equally near but longer one counts as nearer, as in the engine; for `at_least` and `at_most`, no trading
day lies between the days asked and it), and the engine's tolerance remains an upper bound. The days run to the session
the contract really ends on (the session before a date on which the market is closed). A session with no row at all is
left to the run ("the session has no option data"). A position is held on a session when every one of its legs is.

This rule is exact for an instrument with an expiration on every trading day (SPY, QQQ and IWM, the only instruments
with stored intraday option trades as this is written). For an instrument that has no expiration on some trading days
it is too strict on those days for a pick other than `exact`: the store does not record which expirations were listed,
only which were downloaded, so a nearer trading day cannot be told from a day with no contract, and the moment is
skipped rather than filled with a contract that might not be the one asked for (section 12).

On the intraday trades (asked for, or chosen by `"auto"`) a plan is **refused before it runs** when no session of its
period holds any of its positions. The refusal names the leg, says what the index holds for that symbol (for example "the
recorded one-minute option trades of SPY are of expirations 0 to 7 days out, stored from ...; other expirations (8 to
12, 23 to 25, 28 to 31, 87 to 88 and 91 to 94 days out) only on 141 sessions": the usual expirations and the others
are both listed as the runs of days that are stored, never as one span from the least to the most; a number of days
counts as usual when it is stored on at least a quarter of the sessions that have any), says that longer expirations can be collected (`strata
download <source> option_trades <symbol> --max-dte <days>`, or the Data page) and the plan run again; where they apply,
it also says what the end-of-day quotes of that symbol would allow, and that a nearer expiration is a different trade.
When some sessions hold the expiration and others do not, the plan runs, and each session that does not is a moment not
taken (section 4): for a leg picked by anything but `exact` the plan layer skips the moment itself, before the engine
could fill it with the nearest stored expiration, and a check after the run (section 10) confirms that every leg of
every trade has the expiration the plan asks for. Where the index holds that expiration but none of its contracts had
traded by the entry minute, the engine takes another one; such a moment is then skipped too, with its own reason
(section 4), and the engine is run again.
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
that would exceed it is skipped, counted as "a position was already open (the plan allows N at a time)". A position held to
expiration is open until that day's close: "every Friday, 7 days" with one position at a time takes every second Friday, because
at the next Friday's entry the last one has not expired yet; every Friday takes `max_open` 2.

**Alternatives** (`positions`): at each entry moment, every position whose own `when` holds is opened, subject to
`max_open`. Each is compiled as its own engine strategy in one shared account.

## 4. Moments that do not become trades

Every moment is either a trade, a position with no exit price (section 7), or skipped with a reason; the result lists
each reason with its count and up to five example dates, and a check fails when the three do not add up to the moments.

| reason | when |
|---|---|
| the expiration's weekday had already passed in the entry's week | a `weekday` expiration with `weeks_ahead` 0, entered later in the week |
| the expiration date had already passed | a `date` expiration before the entry |
| closing N minutes after the entry would be after the session's close | `after_minutes` past a 13:00 close |
| the exit time does not exist on the exit session, which closes early, at 13:00 (the plan's early-close policy is "keep_times", the default) | a clock exit at or after 13:00 on an early close, under `keep_times` or `skip_day` (section 7) |
| the session closes early, at 13:00, and the plan's early-close policy "skip_day" opens no position on such a session | `skip_day`: an entry on an early close |
| the planned exit session closes early, at 13:00, and the plan's early-close policy "skip_day" opens no position that is planned to close on such a session | `skip_day` with an exit `time`: the exit's session closes early |
| the entry time does not exist on this session, which closes early, at 13:00 (the plan's early-close policy is "...") | an `at` time after 13:00 on an early close that meets the conditions (13:00 itself is the close, and an entry then is made at the last prices): counted among the moments (`entries.entry_times_not_on_early_closes` says how many) and skipped, not left out |
| no option trades are stored for an expiration N days out on this session | intraday trades: the index does not hold the expiration the leg asks for on that session, even when it holds a nearer or a longer one (section 2); a day on which the market is closed is not said so (see "no contract with that expiration") |
| the option with the expiration the plan asks for had not traded by the entry time, so no entry is taken | intraday trades, a leg picked by anything but `exact`: the index holds the expiration the plan's rule gives, but none of its contracts had traded by the entry minute, and the engine took another expiration. The moment is skipped and the engine run again, at most three times (section 10) |
| the option trade history of this session is stored only in part, so no entry is taken on it | the store marks the session as stored in part |
| the chosen contract had not traded in the five minutes before the entry | intraday trades: the contract the strike rule chose has no trade in the five minutes before the entry |
| the exit time is outside the regular session on the exit session (said in another zone, it is a different New York time in part of the year) | an exit time said in a zone whose clocks do not move with New York's (Arizona, Hawaii, or a zone that changes its clocks on other dates, such as London), on the sessions where it falls outside 09:30 to 16:00 New York time |
| the exit time is not after the entry time on that session | |
| the position would (or could) still be open when the stored option prices end (date) | "could" where the leg takes the nearest of several expirations and the stored ones do not show which. A position whose option ends inside the stored prices is a trade (V14) |
| two of the plan's entry times fall on the same minute of that session | |
| no contract with that expiration | an `exact` pick whose day is not a trading day (a weekend, a holiday Friday), on either source: the calendar decided it, not what was downloaded, so the note about sessions the store does not hold leaves it out; also any other moment for which the engine finds no contract of the expiration and the index does not say why |
| the strike the plan asks for is further out than any strike in this session's prices | end-of-day quotes and modeled prices: these hold the whole chain, so past its last strike there is nothing to trade. Until V14 the last strike was taken for it |
| the legs' last recorded trades together give a price no order could have had: at that price the position could not lose, or could not earn back what it costs | two or more legs priced from trades some minutes apart (V14). Up to 8% a year of interest until the expiration is allowed for, so an ordinary collar passes |
| one unit had almost nothing at risk at the entry's prices, so no number of units follows from the plan's budget | a size worked out from the risk of one unit (V14) |
| the strike the plan asks for lies outside the strikes stored for this session (never downloaded: it is not known whether it traded) | intraday trades: the strike the rule asks for (at the money, or so many strikes from it) lies beyond the band of strikes in the store's index for that session and expiration (section 5, strikes). A gap of the store, not a fact of the market: the band is downloaded around one price, so these are often the sessions that moved most. Counted in `coverage.entries_strike_not_stored`, said in the coverage check, a note and the headline (V13) |
| the strike the plan asks for falls in a gap of the strikes stored for this session (no stored strike within half their usual spacing, or a count of strikes across the gap): a nearer strike may exist that is not stored, so no trade was taken rather than a different contract | intraday trades: the strike lies INSIDE the band of stored strikes, in a hole of the ladder (section 5, strikes). Whether a nearer strike exists is not known from the store: it may never have been downloaded, or it may not exist on a ladder that mixes spacings, so the words say "may". Counted with the row above in `coverage.entries_strike_not_stored`, and said apart from it in the coverage check, a note and the headline (V13, fix 4) |
| no strike near enough | a dollar offset to a strike that is not listed (section 5) |
| no recorded price within five minutes | a leg had no usable price at the moment. A strike beyond the stored strikes is never counted here: it is "lies outside the strikes stored" even when, at the last minute of the order, no stored contract had a recent price (V13, fix 6) |
| no usable recorded price for the contract (no bid, or a crossed quote) | end-of-day quotes: the strike the plan asks for, also one chosen by price or delta, has a quote that is no price; its neighbour is not taken in its place (V14) |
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
weekday that lands on the closed day itself finds nothing expiring "exactly then". A `date` that names a closed day is
refused before the plan runs, and the refusal names the session before it as the date to write (the runner turns a
date into a count of days from each entry, and no contract really ends that many days away; until V12 such a plan ran
and found no contract). Nothing is substituted. The audit measures the stored expirations the same way; until V11 it
compared the printed dates, which withheld every backtest whose pick fell next to that day.

**Strikes.** A listed strike is a strike of that expiration and right in the stored chain at the moment. The contract
chosen must have a usable recorded price at the moment (section 6), and a sold leg a price above zero.

| rule | the strike |
|---|---|
| `atm` | the listed strike nearest the underlying's price at the entry |
| `atm` with `points` p | the at-the-money strike plus p dollars |
| `atm` with `strikes` n | n listed strikes above it (below for negative n) |
| `delta` | the contract whose delta, in size, is nearest; where the stored data gives no delta it is worked out from the recorded price. No trade where a listed strike without a recent trade, or one that may be listed and is not stored, could be nearer (V14) |
| `percent_otm` p | the listed strike nearest `S * (1 + p / 100)` for a call, `S * (1 - p / 100)` for a put, `S` the underlying's price at the entry |
| `from_leg` with `points` p | the other leg's strike plus p dollars (0 is the same strike) |
| `from_leg` with `strikes` n | n listed strikes from the other leg's strike |
| `fixed` | the listed strike nearest that number |
| `premium` | the contract whose recorded price is nearest that many dollars a share, under the same condition as `delta` |

**Only what was known at the entry's own minute (V14).** The store keeps the moment at which each contract was first asked for. A strike
downloaded because of a later question about the same day (a 13:15 entry, say) is not offered to an entry of 10:00: nobody at 10:00 could
have known where the price would go. Contracts stored before V14 carry no such moment and stay eligible all day; the result counts the
trades that rest on one. The order in which questions are asked changes no result.

The strict rules (`exact_strike_offsets`): a neighbouring strike is never taken in place of the one asked for.

- A dollar offset (`atm` with `points`, `from_leg` with `points`) to a strike that is not listed, or that is listed but
  has no usable price: no trade, counted as "no strike near enough". With whole-dollar strikes, `atm` +2.5 is never
  traded.
- A percentage out of the money, or a `fixed` strike, is the strike listed in the store's index for the session nearest
  its target, whatever its status (V13; before, the engine chose among the strikes that had traded by the entry, and a
  neighbour could be taken). When that contract has not traded in the five minutes before the entry: no trade, counted as
  "the chosen contract had not traded in the five minutes before the entry", not the next strike that did trade. A
  target beyond the listed strikes by more than half a strike spacing is counted as a strike never downloaded (section 4).
- `atm` and `strikes` offsets (engine 7.1.0) are counted over the strikes listed in the store's index for the session,
  whatever their status. When the contract so chosen has not traded in the five minutes before the entry, no trade is
  taken and the moment is counted as "the chosen contract had not traded in the five minutes before the entry", in the
  same words whether or not other contracts of that expiration had traded then.
- A hole in the listed strikes is never filled (V13, review E1). The index of a session can skip strikes inside its range
  (a second download band, $5 strikes beyond a $1 band: SPY 2025-04-10 lists the calls 490 to 496, then 524 to 566).
  The usual spacing of a ladder is the median distance between its neighbouring listed strikes; beside two equal finer steps, that finer one
  (V15: $1 strikes inside $5 wings, for any symbol; the two half steps around a multiple of $2.50 that stands alone among whole dollars, as 517,
  517.50, 518, are none); and near the money, for SPY, QQQ and IWM, the exchange's own (next point). The underlying's price
  for `atm`, the target of a `percent_otm`, and a `fixed` strike each need a listed strike within half that spacing, and
  `strikes` n (from the money or from another leg) may not count across two neighbours further apart than that spacing.
  Otherwise the moment gives no trade, with the reason "falls in a gap of the strikes stored for this session ... a nearer
  strike may exist that is not stored" (section 4). Before, the nearest listed strike was taken however far away it was
  (the 524 call as "at the money" with SPY at 514.61), and the audit confirmed it; it now checks the hole on every trade.
- **What shows that no strike is missing (V15, engine 7.4.0, `backend/strata/core/ladder.py`).** The provider's list of contracts names every
  strike between its two ends. A download keeps, for each contract it stores, the strikes that the list had next to it and when the list was
  made (`listed.parquet`; the first list made after a session had closed speaks for that session). So two stored strikes that stood next to
  each other on the list have nothing listed between them, however far apart they are and whatever other strikes the expiration has, and the
  nearer of them is traded; and a strike the list had beside a stored one, and that is not stored, is missing, for any symbol. A contract whose name the application put
  together itself says so (`source` in the definitions) and shows nothing.
- **Which session a list speaks for.** A list names what was listed on a session and what has been listed since. That two strikes stood next to each
  other on it therefore holds for every earlier session. A strike it names that is not stored counts as missing only when nothing can have been
  listed in between: the list was made before the contract was downloaded for that session, or the contract had expired by then. Otherwise a question about
  Tuesday, when new strikes had been added, would take Monday's entry away. Massive is asked for its list as of a date; that one says nothing
  of a later session. Every list is kept beside the earlier ones, so asking again changes nothing for a session that had one.
- **When only the list changes.** Asking for stored contracts again downloads no price and can still show that a strike is, or is not, missing. A saved result
  whose sessions it concerns is then told that the stored option data is not what it was, even where the answer turns out the same.
- `listed.parquet`, or the file of the moments (`asked.parquet`), that cannot be read counts as not there: strikes and moments are then judged as in
  a library filled by an older version, and the next download writes the file anew.
- **What was stored before V15 has no such list.** The moment a contract was fetched (`fetched_at`) does not say which list named it: a question
  keeps a run of strikes around each leg and each entry and fetches them all together, and two of those runs can have a hole between them. Only
  the download of a whole band shows something, because it kept every contract it was told of. It is known by its shape: full batches of 100 and
  a rest within minutes, nothing of it asked for at a moment of the session, and at least three expirations that end at the same two strikes
  for calls and puts, 3.5% of the price or more apart. Two neighbours of one such band have nothing between them when another expiration of it
  has a strike there, or when no whole dollar near the money (elsewhere: no usual step) lies between them. Anything else is judged by the
  rules below. This is a conclusion and not a record: downloading a session again from the Data page puts the list in its place.
- A strike the store knows of (from the other right, or asked for by this moment of the session or on an earlier one) and does not hold here is
  missing whatever else is shown. Until 7.3.0 a half dollar anywhere in the expiration made the rule ask for half dollars around the price as
  well: 570 of the 573 at-the-money strikes it refused on the stored data were the nearest listed ones.
- Where the store does not show it, the rules below decide, and in doubt they refuse (V13, fix 4, the lead's ruling): a hole can be a strike
  that was never downloaded or a strike that does not exist, and trading the neighbour would put a different contract in the result under the
  plan's name. Skipping the moment leaves it out and says so, with the words that a nearer strike MAY exist that is not stored.
- **Near the money the exchange's own step is used (V14).** For SPY, QQQ and IWM, within 3% of the share's price and up to a week from
  the expiration, every whole dollar is listed. So a whole dollar missing there is a hole however thin the stored ladder is, unless the
  list or a whole band shows that it was not listed: on 2025-03-31 SPY had 547 and 550 and nothing between, and at 548.69 the 550 put is "at the money".
  The other way round, a run of neighbouring whole dollars with no half dollar around it counts as complete although the same
  ladder lists half dollars elsewhere: IWM on 2024-03-01 lists 197 to 200 by $0.50, then whole dollars and multiples of $2.50, and at
  204.43 the 204 put, which V13 refused, is bought. Further out, for longer expirations and for every other symbol, the median rule holds.

## 6. The price of a fill

- **Intraday**: the recorded price of a contract at minute T is the close of its last one-minute trade bar that ended by
  T (the bar starting at T - 1 for T itself), provided it is at most 300 seconds old. No such bar: no price at T.
- **End of day**: the ask when buying, the bid when selling.
- An order is filled at its moment itself. A trade filled at any later time fails the check of section 10.
- **Slippage**: a fill is the recorded price `p` made worse by the percentage first and the dollars after it:
  `p * (1 + s * slippage_percent / 100) + s * slippage_dollars`, with `s` = +1 when buying and -1 when selling, never
  below 0. With 3% and $0.05: a print of $0.96 is bought at `0.96 * 1.03 + 0.05 = $1.0388`; a print of $0.51 is sold
  at `0.51 * 0.97 - 0.05 = $0.4447`. With `slippage_at_least` (V15) a fill is never less than that many dollars a share worse than `p`:
  at 3% and 0.01 a print of $0.20 is bought at $0.21, not $0.206. Without it the plan's own arithmetic stands, and the result says how many
  fills were less than a cent worse, how many are between two whole cents, and what the same trades make with a cent on each (section 11).
- **No more than the position is worth (V15)**: closing a position of one expiration cannot bring in more than it can ever be worth. The
  recorded trades of its legs were not made at one moment and can add up to more; the rest is left out of the trade's result
  (`gain_past_most`), counted and said. The other way round nothing is taken off a loss.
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

**Targets and stops are checked on recorded prices** (engine 7.2.3). `profit_target` and `stop_loss` are measured per unit
against the **premium**: the cash paid or received to open one unit at the RECORDED prices its entry fills started from (the
print; on quotes the ask when buying and the bid when selling), before slippage and commissions. The position's gain or loss is
what closing it would give at the recorded prices a closing fill would start from, again before slippage and commissions.
Slippage and commissions are charged on the fills only and never move a trigger, so the same plan at other costs has the same
exits (and its result can be recalculated at other costs where nothing else depends on them). Before 7.2.3 both sides were
taken after slippage: with one cent a leg, a put spread sold at 0.09 / 0.01 (a 0.08 credit, 0.06 at the fills) whose short leg
went to 0.11 counted as down 100% (6 in, 12 to buy back) and a stop at twice the credit fired; on the recorded prices it is down
25% (8 in, 10 to buy back). Stored results made before 7.2.3 with a target or stop and slippage are marked as affected. Account
limits (the daily loss limit, buying power, sizing) still use money after costs. The record says `trigger_basis: "recorded"` and
keeps each trade's premium at recorded prices (`entry_rec_cash`, `trigger_premium`).

- `percent` p: a target is met when the gain reaches p% of the premium; a stop when the loss does. Reaching includes
  equality: a gain of exactly p% meets the target (compared to within a billionth, since prices like 1.9982 are not exact in
  binary arithmetic).
- `multiple` m: the position's price at m times its entry price; the same as `percent` `|m - 1| * 100`.
- `dollars` x: the gain (or loss) reaches x dollars per unit.
- On intraday prices they are looked at once a minute, also in a minute in which the share itself did not trade (V14; before, such a minute
  was passed over and a target reached in it was not carried out), and only at a minute when every open leg has a usable recorded
  price. On end-of-day quotes, once a session at the close. A price can pass through a stop between two looks, and the
  loss is then larger than the stop.
- **A target or stop that waits for a leg with no recent trade is reported as late.** A target or stop is carried out only at
  a minute when every leg has a recorded trade at most five minutes old: no price is invented for a fill. But while a leg has
  none, the rule is still worked out on each leg's last known price of that session (a print made at or before that minute,
  never a later one). When the condition was met that way before the exit could be made, the trade records the first such
  minute (`price_exit.condition_ts`, also its `exit_requested_ts`), the minute it was carried out, how many seconds later, the
  legs without a recent trade then (`waited_for`), and, for a stop, how far past its level it was carried out
  (`beyond_level_dollars`). Its exit kind is "delayed" and its reason says so ("stop reached at 13:43 on the legs' last known
  prices, carried out 11 minutes later: the 575 put had not traded"), never "at the planned time". The result counts them
  (`figures.late_price_exits`: how many, the median and the longest wait, the total loss beyond the stop levels). A wait never
  reaches back into an earlier session. From engine 7.2.4 the first minute is kept for each rule on its own and is forgotten the
  first minute that rule is not met, so the record of a stop names the minute the stop was met (before, the first minute any target
  or stop was), and `waited_for` names every leg that had no recent trade at any minute of the wait.
- **A target or stop met on last known prices and never carried out is recorded** (engine 7.2.4). When the trade ends by another
  rule or by settlement while such a condition still stands (the leg never traded again that session), the trade carries
  `price_exit_unfilled`: the rule (`reason`, the stop first when several stood), the minute it was first met (`condition_ts`), the
  legs waited for (`waited_for`), the rule's level (`level_pnl`, whole position at recorded prices) and, for a stop, how much worse
  than its level the trade ended at recorded prices before costs (`beyond_level_dollars`; 0 when not worse and for every other
  rule). The close instant that values an expiring leg that never traded again at its settlement is the trade's end, not a leg
  trading again. `figures.late_price_exits` counts them: `never_carried_out`, `never_carried_out_stops` and
  `never_carried_out_beyond_stop_dollars`. A record made before 7.2.4 has none of these keys: absent means not recorded, never zero. Whether such a leg should instead be valued at its last price, or the short leg closed
  alone, would change how trades are executed; it is not done.

A position BOUGHT at a recorded entry price of $1.00 a share ($100 a unit), whatever its fill after slippage:

| rule | closes when the position's recorded price (before slippage) is |
|---|---|
| target `percent` 50 | $1.50 (a gain of $50) |
| target `multiple` 2 | $2.00 (the same as `percent` 100) |
| stop `percent` 50 | $0.50 (the same as `multiple` 0.5) |
| target `dollars` 100 | $2.00 (a gain of $100 a unit) |

A position SOLD at a recorded entry price of $1.00 a share ($100 a unit of credit):

| rule | closes when its recorded price to buy back (before slippage) is |
|---|---|
| target `percent` 50 | $0.50 (the same as `multiple` 0.5) |
| stop `multiple` 2 | $2.00 (a loss of $100, the same as `percent` 100) |
| stop `percent` 200 | $3.00 (a loss of $200, `multiple` 3) |

These are refused: a `multiple` of 1; a target and a stop that are both multiples on the same side of 1; and, when every
leg is bought, a stop of 100 percent or more, a stop multiple above 1 or a target multiple below 1; when every leg is
sold, a target above 100 percent, a target multiple above 1 or a stop multiple below 1.

**A `multiple` fixes the side.** A target below 1 or a stop above 1 is written for a position opened for a credit; a
target above 1 or a stop below 1 for one opened for a debit. A moment at which the recorded entry prices (before slippage,
since 7.2.3) would open the position the other way, or for nothing, is not traded, and is counted ("the recorded prices at that moment gave no credit").
Every trade is checked again after the run.

**The underlying** (`underlying_up`, `underlying_down`): the position is closed when the underlying has risen (fallen) by
at least that many percent from its price at the entry. It is looked at once a minute. A move met exactly is met: 100.00 to 100.50 is half a
percent (V14).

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

**An exit that finds no recent price** (engine 7.1.0). Let T be the minute a rule decides the exit (the plan's clock
time, or the first minute a target, a stop or an underlying rule is met). The position is closed as a whole; its legs are
never closed at different minutes.

- If at T every open leg has a recent recorded price (its last trade in the five minutes before T), the position is
  closed at T at those prices.
- Otherwise the exit waits: it is closed at the first later minute of the session at which every leg has a recent price.
- At the session's last minute, if it is still waiting and every leg has traded at least once that session, it is closed
  there, each leg at its last recorded trade of the session, however old. This never closes a leg on its own last session
  (its expiration day): see two points down.
- Otherwise (a leg has not traded at all that session) the exit is carried to the next session, where the same two rules
  apply from the first minute on; and so on, session after session, while every pair needed is in the index (section 10).
- A leg still open at the close of its last session is settled (below). That includes an exit that was decided on that
  session and found no recent trade from then to the close, even when the contract had traded earlier that day: a print
  that may be hours old is an acceptable price for a position that could otherwise only be carried to tomorrow, not a
  substitute for a contract's value at its own expiration. (A same-day option that is nearly worthless and has stopped
  trading before the exit time expires; it is not sold at its last print.) The close itself is not a minute at which a
  waiting exit can still be sold: when every leg printed in the session's last minute (the bar that ends at the close),
  the position is still settled at that close, as an exit decided at the close is. Until V13 (review E2) the audit
  expected a delayed sale from that last bar there and withheld such a run, though the engine had settled it. When the legs of a position have different
  last sessions, the leg on its last session is settled and the others follow the rules above on their own.
  A limit of the checks: a position whose legs have different last sessions, with an exit waiting at the close of the
  earlier leg's last session while a later-expiring leg did not trade at all that session. The engine settles the
  expiring leg and carries the other leg's exit to the next session (the trade is a `settlement`). The independent
  check does not follow that case yet and expects the whole position to end at that close, so such a result is
  withheld; it is never shown with a wrong figure.
- When the stored data ends while an exit is still waiting, the position has no exit price. It is not among the trades:
  it is written to a separate list (`_unresolved`, the same shape with every exit value null), counted in no figure, and
  a note says how many there are and that they are left out of every figure. No position is closed at an old price to
  make a number.

Each trade records how it was closed (`exit_kind`), with the minute T (`exit_requested_ts`), the sessions between T and
the fill (`exit_sessions_late`), and each leg's print and its age (`exit_print_ts`, `exit_print_age_seconds`). On
end-of-day quotes and modeled prices no trade print is used: a leg carries no print time or age (its `price_source` is
`quote` or `model`), and the audit demands none there (V13; until then every such backtest was withheld):

| `exit_kind` | the position was closed |
|---|---|
| `on_time` | at T, every leg from a trade recorded in the minute before T |
| `older_trade` | at T with some leg's price 60 to 300 seconds old, or at the close of the session it was decided on, from the legs' last trades of that session |
| `delayed` | later than T at newly recorded trades, or on a later session than it was decided on |
| `settlement` | by expiration settlement, including after an exit that was decided and found no recent trade before the leg's last session closed |
| `unavailable` | not at all: no exit price exists (the `_unresolved` list) |
| `reach_not_recorded` | by a target or stop of a result made before engine 7.2.3, whose record does not say when the level was reached: it is not called "on time" (V14) |

When the legs end in different ways, the kind is the first that applies in this order: unavailable, settlement, delayed,
older_trade, on_time. A leg settled at its own expiration on a session BEFORE the one on which a rule decided to close the rest
(the near leg of a diagonal or calendar that expired days earlier) is not part of that exit: the kind is that of the exit the rule
made (engine 7.2.4; before, such a trade was called a settlement while the audit judged the rule's exit on time, and the result was
withheld). A leg settled on the session of the decision or later still makes the kind `settlement`. The audit uses the same rule. A late exit is not a failure in itself: one that is labelled as what it is and is the earliest the
rules allow passes the audit's `exits` check. A delayed, older-trade or settled-after-waiting exit is never counted,
described or labelled as on time; a note counts each kind (section 11). Records made before 7.1.0 carry none of these
fields, and no reader guesses them.

**Early closes** (`early_close`). On a session that closes early (13:00), a clock time at or after 13:00 does not exist.
"close" always means that session's own close.

| policy | entries | a position whose planned exit time does not exist on its exit session |
|---|---|---|
| `keep_times` (the default, also when the field is left out) | clock times mean themselves: an entry at a time that does not exist gives no trade | is not opened |
| `skip_day` | no position is opened on an early-close session, nor one whose planned exit session (with an exit `time`) is one | is not opened |
| `exit_at_close` | as `keep_times` | is opened, and its exit is decided at that session's close (T = the close) |

Each moment not taken for this reason is counted under the skipped reasons (section 4), with the policy named. A result
records `"early_closes": {"policy", "sessions_in_period", "entries_not_taken", "exits_moved_to_close"}`. Under
`exit_at_close` the compiled clock exit reads "at the time, or at the session's close when that comes first", and the
read-back compares it in that structure. An exit moved to the close of the day an option expires is that expiration:
the option is settled, not sold. Studies are not changed by the policy.

**Sessions stored only in part.** No entry is taken on a session whose option record the store marks as stored only in
part. A position that is open on one is priced from the trades that are stored, as on any other session, by the rules
above; the trade carries the flag `held_through_partial_session`, and a note counts such trades.

A trade still open when the stored prices end fails a check (section 10); such moments are skipped beforehand (section 4).

## 8. Shares in a position

`shares` is the number of shares in one unit, negative for short. 100 shares with one sold call is a covered call.

- The shares are bought and sold with the options, at the underlying's price at that moment, with no slippage and no
  commission.
- When all the options of a position are settled at a close, its shares end with them at the same official close, whatever
  rule of the plan falls on that minute (V14, round 3: a target, a stop or a time exit "at the close" sold them at the last
  minute's price before, which can be cents away, so that a covered call whose most is $60 could be recorded with $90). In
  that minute nothing is decided on a mixture of the two prices: the position is settled, and its exit is called an
  expiration. The audit checks the shares against that close, and that they were closed on the session the options were
  settled. Stored results of before are marked where the two prices differ.
- Shares alone are not a position: a plan needs at least one option leg.
- Dividends are not paid on shares in a position: no figure includes them. A holder of record (shares held at the close
  of the session before an ex-dividend date) would have received the dividend on long shares and owed it on short ones.
  The record's `dividends_left_out` block counts the trades and ex-dates concerned and the dollars left out, from the
  store's corporate actions, and a note says it (V13). A covered call held over an ex-date is understated by about that
  amount.
  Where the store does not hold the dividends of the days the shares were held, the record says that they are not known, and why, and never
  that there were none (V14).
- For the maximum loss, 100 shares count as one bought call. Short shares make the maximum loss undefined. A position whose options are all
  settled cannot lose more than it: its shares end at the same official close.
- **Splits.** Every question about a period with a split uses the shares of each day, for the share's price, the strikes and the settlement
  alike, and the check allows for the split by its own means (V14). A position held across the split itself is withheld. An amount of
  dollars in an entry condition (a distance from a price, "$1.00 above the previous close", or a price itself, "above $500") is meant
  in the shares of the day it is looked at as well (round 3; it was read in today's shares): on the days before a split both
  calculations of the entry moments turn the stored prices back into those shares, each in its own code, and the result says so.
  Share prices that were never adjusted for a recorded split of 3-for-2 or more are refused when the period, or what a condition
  looks back at, reaches across that day: the split would look like a fall of half to every condition. That is told from the prices
  themselves (the close before and the first price of the day stand as far apart as the split), never from how they are described.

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
- `basis` `"stop_loss"` (risk sizes only, and only with a stop): the loss at the stop, capped at the maximum loss. From engine
  7.2.4 that is the money one unit loses when its stop fires: the stop's level at recorded prices (`percent` of the premium at the
  recorded prices the entry fills start from, or the stop's dollars), plus the slippage the entry fills paid, plus the slippage the
  closing fills are charged at the stop's prices (the dollars a share on every contract share, and the percentage of the value
  bought back or sold at the stop); commissions are not counted. Before 7.2.4 it was `percent` of the premium after slippage,
  which for a position sold for a credit is smaller, so slippage bought more units: a $600 budget at $0.01 a share bought 100
  units of a spread sold at 0.09 / 0.01 that lost $1,200 at its stop (now 50 units, $600). The audit's range for the risk of one
  unit uses the same formula and refuses the old size. The real loss can be larger when the price jumps through the stop.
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
cannot serve it (`backtest.scope`: no prices of that kind for the instrument, no overlap with the period, or, on the
intraday trades, no session of the tested period that holds every leg of one of its positions). The plan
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
   On intraday trades, the check **`coverage`**: every (session, contract) pair the trades were held through is in the
   store's option-bar index. A trade needs, for each option leg, every session from its entry session through the
   session it was closed on (for a settlement, through the last session on or before the expiration; for a position with
   no exit price, through the last stored session). A pair that is not in the index was never downloaded, so it is not
   known whether that contract traded then, and an exit that waited over it cannot be judged. The result records
   `"coverage": {"pairs_needed", "pairs_missing", "trades_affected", "missing": [["YYYY-MM-DD", "<occ>"], ...],
   "truncated"}` (at most 5,000 pairs listed; with nothing missing the block is still written, with zeros and an empty
   list). When a pair is missing, the check fails with the detail "143 contract-days that these trades were held through
   are not stored, so their exits cannot be judged: fetch them and run again", and the result is withheld. There is no
   such block or check on end-of-day quotes or on modeled prices.
   On intraday trades, for a plan with a leg picked by anything but `exact`, the check **"every leg's expiration is the
   one the plan asks for"**: the expiration of each option leg of each trade (and of each position with no exit price)
   is the one `prices.taken` gives for that leg on its entry session (section 2). This can differ although the moments
   were chosen from the index: the index says a contract of the right expiration was downloaded for that session, not
   that it had traded by the entry minute, and the engine then takes the nearest expiration that had. When a leg holds
   another expiration while the index holds the one the rule gives, the moment of that trade is skipped ("the option
   with the expiration the plan asks for had not traded by the entry time, so no entry is taken", section 4) and the
   engine is run again without it, at most three times. A leg that still holds another expiration after that fails the
   check, and the result is withheld.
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
| `coverage` | the record's `coverage` block, recomputed apart from the trade records and the index, matches, and no needed pair is missing |
| `unresolved` | each position with no exit price (`_unresolved`) really reached the end of the stored data with no minute that qualified, is in no figure, and every position the plan opened is in the trades or in that list |
| `summary` | trades, winners, losers and the net result, recomputed from the trade records alone |

5. **The audit's figures equal the record's**: trades, winners, losers, net result (to the cent), commissions and
   slippage (to the cent), the average cash to open and to close a unit, and the trades that lost more than their
   maximum loss and by how much.

The audit checks every trade against the plan, but it reads stored option prices for at most 200 trades spread evenly
over the period (all of them when there are fewer), and for none when the prices are theoretical. A strike that needs
the listed chain is checked on those sampled trades; a strike set in dollars from another leg is checked on every
trade; for a strike set by delta or by price on intraday prices the check works out the delta from the recorded prices itself, and
looks for a nearer strike that had not traded or is not stored (V14); a modeled strike is held against the share's stored price. The listed expirations are
read for every trade on recorded intraday prices, for the sampled trades on end-of-day prices, and for none on
theoretical prices; an expiration whose pick is `exact` (the default for every rule but `days` above 7) needs no
listed expirations and is checked on every trade. An item a check could not look at
is listed in its detail as "not checkable", never counted as passed.

**Statuses:**

- **confirmed**: every check passed and there is at least one trade. The headline reads, for example, "SPY, 2024-03-25
  to 2024-03-25: 1 trade, 0.0% profitable, net loss of $45.00 with no costs assumed (commissions and slippage would only
  add to the loss) (average -$45.00 a trade)." A plan with costs says "after $X of costs" there instead (V13, fix 4: "after
  $0.00 of costs" read as if costs had been counted). The
  tool result says under `check.coverage` what the audit looked at, for example
  `{"trades": 274, "prices_read_for": 200, "prices": "recorded", "strikes_checked": 200, "expirations_checked": 200}`:
  for how many of the trades the stored option prices were read (`"theoretical"`, and none read, when the prices are
  a model's), and on how many the strikes and the listed expirations were checked. The last two count a trade only
  when every one of its legs was checked, so a trade with a leg that could not be is not counted.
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
  Technical details. A note of the run that states a number is kept with them. When only `coverage` failed, the
  headline says how many contract-days the trades were held through are not stored (never downloaded), that it is not
  known whether those contracts traded then, that no figure is given, and to fetch them and run the plan again; the
  first note says the data has a gap. When only `late_exits` failed, the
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
| `average_pnl_interval_95` | 95% interval of the average (Student's t); null with fewer than 10 trades (V14; before, 2) |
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
| `trades_beyond_max_gain`, `gain_beyond_max_left_out` | trades closed at prices past the most their position can ever be worth (by more than half a cent), and the dollars left out for it |
| `option_fills`, `fills_under_a_cent`, `fills_between_cents` | option orders filled; those less than one cent a share worse than their recorded price, and those between two whole cents (null without slippage) |
| `net_pnl_at_least_a_cent` | what the same trades make when every fill is at least one cent a share worse; null when no fill was under a cent |
| `average_units` | mean units a trade |
| `average_entry_cash_per_unit` | mean cash to open one unit, all legs together, at the fills, before commissions: positive received (a credit), negative paid (a debit) |
| `average_exit_cash_per_unit` | the same for closing or settling one unit |
| `exit_kinds` | count of trades by how the exit was filled (section 7): `on_time`, `older_trade`, `delayed`, `settlement`, `unavailable` (the last are in no other figure) |
| `exit_reasons` | count of trades by how they ended: "profit target", "stop loss", "the plan's time of day", "the plan's minutes after the entry", "expiration", "the underlying rose", "the underlying fell" |
| `days_to_expiration_used` | per leg (per `label.leg` with alternatives): the calendar days from the entry date to the leg's expiration, and how many trades used each |
| `underlying_first_close`, `underlying_last_close` | the underlying's close on the first and the last session of the tested period |
| `underlying_change_percent` | `(last / first - 1) * 100`: the price alone, no dividends |
| `underlying_change_per_100_shares` | `100 * (last - first)`, rounded to cents: what 100 shares held over the period gained |
| `by_position` | with alternatives only: each position's `label`, `trades`, `net_pnl` and `win_rate_percent` |

The maximum loss is the most a position can lose AT EXPIRATION. A position closed before expiration is closed at each
leg's own last recorded trade, which were not made at the same moment, made worse by the slippage, and can lose more.
Such trades are counted (`trades_beyond_max_loss`) and said in a note; a trade held to expiration that lost more fails
the audit. For the same reason a close can add up to more than the position can ever be worth. No order for the whole
position could have had that price, so this gain ends at the most it can be worth, and the note says what was left out.
Of both sides the less flattering figure is kept.

**While a trade is open** it stands at each leg's last recorded price: its worst and best while open (`mae`, `mfe`), the
account's value at each close, the largest fall, and the balance a percent size is taken from all rest on that. Those prices
were made at different moments, so legs that expire together (and shares held with them) are held between the least and the
most they can be worth together at expiration, wherever the underlying ends (V14, round 3): a $3 wide spread sold for $0.50
never stands at a loss of more than $250, however old the last trade of one leg is. Two allowances: an amount that is certain
at expiration may be worth less now by interest (at most 8% a year), and shares held overnight with a put have no upper bound,
because dividends that are not stored are in the put's price. Targets, stops and fills use the recorded prices as before, and
a position closed at them was worth just that in that minute.

Beside the figures a result records, on intraday trades, `coverage` (section 10), and on every backtest
`early_closes` (section 7).

Notes give, when they apply: fewer than 30 trades; the largest share of the account tied up by one position; the
largest size taken; how many exits were not on time (older trades, split into an aged print and the session's last
trades; delayed ones, and how many of them on a later session; settlements after a decided exit), with "None of them is
counted as on time"; positions with no exit price, left out of every figure; trades held through a session stored only
in part; moments skipped because the store holds no option trades of the expiration the plan asks for; trades that
expired before the time exit; how settlement works; the costs used; and that targets and stops are looked at only at
the close on end-of-day quotes. A record made before engine 7.1.0 keeps its older notes on late exits and old prices.

## 12. What cannot be tested

- Fills at the bid, the ask or the midpoint during the day: only traded prices are stored intraday.
- An entry during the day for an option whose expiration the store's index does not hold on that session: the
  session gives no trade, and a plan none of whose sessions has it is refused (section 2). A position held through, or
  closed on, a session whose (session, contract) pair is not in the index is not skipped: the check `coverage` fails
  and the whole result is withheld until the pair is fetched (section 10). For the stored option trades most sessions
  hold only near expirations and a few hold longer ones. A plan that enters or exits during the day is tested on the
  intraday trades of those few sessions, with the rest skipped (a moment not taken, counted with its reason); an
  `"auto"` plan at the close is tested on the end-of-day quotes instead when the trades hold its expirations on under
  half of the period's sessions that could have them and the quotes are stored on more of those sessions (section 2).
- An expiration picked by `nearest`, `at_least` or `at_most` on a trading day for which the instrument lists no
  expiration at that distance, for an instrument without an expiration on every trading day: the store records which
  expirations were downloaded, not which were listed, so the plan layer cannot tell that day from one whose contract
  was never downloaded, and skips the moment (section 2). To test such an instrument, write the expiration as a
  `weekday`, a `date` or a count of `sessions` (picked `exact` unless the plan says otherwise).
- An expiration `date` on a day the market is closed: a contract is picked by the session it ends on, so the plan is
  refused, with the session before that date named as the date to write.
- An exit on the underlying's move with end-of-day quotes.
- A test before the first stored date of the chosen prices, or an instrument without that kind of price.
- An exit "when N days are left" to expiration.
- A condition on another instrument (other than the VIX values a study can read), an indicator, or an event calendar
  (Fed meetings, earnings, economic releases).
- Displayed size and partial fills, early assignment, delivery of shares at expiration, margin calls.
- A risk-based size for a position with uncovered sold calls, or with legs of different expirations.
- An entry at 09:30 itself on intraday prices.

## 13. What is added when a stored record is read (V13)

These fields are worked out by the server each time a record is read (the result page, `get_result`, `get_trades`,
`get_trade`); they are not stored in the record and a page derives nothing from them. A record made before engine 7.2.3
has no exit bookkeeping, so the fields that need it are `null` there: `null` means "not known", never "none".

| field | where | meaning |
|---|---|---|
| `subtitle` | library entries, result views, cards, comparison items | a short phrase saying what differs between this result's plan and its closest stored sibling ("exit 15:30", "random direction (seed 5): a baseline, not a rule"); an empty string when there is no sibling |
| `empty` | result view | true when no moment qualified and every check passed: a confirmed answer of "no trades", shown with the reasons the moments were skipped and with no statistics |
| `backtest.exit_reasons` | result view | a list of `{reason, label, count}` over every trade, in the order to show; `reason` equals the trade rows' `exit_reason` |
| `backtest.trigger_basis`, `backtest.trigger_basis_words` | result view | `"recorded"` when every trade's targets and stops were checked on recorded prices (engine 7.2.3), `"mixed"` when only some were, `null` for an older record; the words are the sentence to show |
| `backtest.late_price_exits` | result view | the record's `figures.late_price_exits`: how many price exits were carried out later than the minute their condition was met, how many of them stops, the median and the longest wait in minutes, the dollars lost beyond the stop levels at recorded prices, and one example; `recorded: false` on an older record |
| `backtest.slippage_per_share` | result view | `{dollars, cents, dollars_a_contract, basis}`: the average slippage charged per option share on the fills |
| `exit_words` | each trade row | the rule that closed the trade and how: "profit target, on time", "stop, reached 13:43, carried out 11 minutes later: the 575 put had not traded", "settled at expiration" |
| `exit_late` | each trade row; the trade view's `exit.late_price_exit` | `null`, or for a price exit carried out late: the rule, the minute its condition was reached (New York), the minute it was carried out, the minutes between, the legs that were waited for, the dollars beyond the stop level (stops only), and whether the position was settled because the leg never traded again |

"What to be careful about" gains three findings from the same fields: `late_price_exits` (only when there is at least one),
`slippage_under_a_tick` (the average slippage in cents a share with the break-even cost beside it, when it is under one cent)
and `trigger_basis` (when the plan has a price exit and the record says "recorded").
