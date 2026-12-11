# How a price-history plan is calculated

This is the definition of every part of a research plan (`backend/strata/plan/schema.py`) on the stored data. Two
calculations are written from it by different code, `strata.plan.study` and `strata.plan.recheck`; a figure is shown as
reliable only when the two agree, session for session. Where this text and either program differ, the program is wrong.

The rules come from tracing every disagreement of the V10 audit to its cause (`docs/V11_REPORT.md`): a level compared
with `<=` where the reading said "below"; the previous session's low taken from one feed and the session's own low from
another; a daily record stored in single precision, so that a tie was decided by rounding noise; a streak counted on the
rows left after a filter; a VIX value taken from a holiday row; two denominators in one sentence.

## 1. The data

- **Instruments**: the instruments of the store with a daily record that are not indexes (on the store as it stands
  SPY, QQQ and IWM, and DEMO, which is generated demonstration data and not market history). A plan
  whose symbol is not one of them (an index such as VIX, or a symbol that is not stored) is refused before anything
  is calculated (by the tools: `Toolkit.parse`); what a calculation does when handed one directly is not defined. The
  volatility index of an instrument is the symbol its metadata names (`MarketStore.symbol_meta(symbol).vol_index`: VIX
  for SPY, QQQ and IWM, DEMOVIX for DEMO; VIX itself when the metadata names none); it is available only through the value `vix`. Its daily
  record is read with `read_daily` and its values are rounded to 4 decimals like every other stored price; a row whose
  requested field is null gives no value.
- **Daily record** `D`: `MarketStore.read_daily(symbol)`: one row per session with `date, open, high, low, close,
  volume`, sorted by date. Rows with a null close are dropped. The sessions of the instrument are exactly the dates of
  `D`. Session `i` is the i-th row; "`day` k from session i" is session `i + k`, and has no value when that index does
  not exist. For a symbol with no stored daily dataset `read_daily` derives the record from the symbol's one-minute
  bars, and the symbol is studied from that. A symbol for which it gives no row has no session: a calculation refuses
  it and says so, it does not return an empty result.
- **One-minute bars** `M`: `MarketStore.read_minutes(symbol)`: `ts` (the bar's START, UTC), `open, high, low, close,
  volume`. A bar belongs to the session of its New York date and has a minute of day `m` (570 = 09:30). Only bars with
  `570 <= m < C(d)` are used, where `C(d)` is the session's closing minute: 960, or 780 on an early close
  (`strata.core.calendar.session_close_time`). A bar with a null open, high, low or close is dropped before anything
  else; a null volume counts as 0. A daily row with a null open, high, low or volume keeps no value for that field.
- **Whole minute session**: a session whose first bar has `m <= 585` and whose last bar has `m + 1 >= C(d) - 15` (the
  test is made on the bars left after those outside `570 <= m < C(d)` are dropped). Only
  whole minute sessions have minute bars as far as a plan is concerned; on any other session every value that needs
  minute bars has no value.
- **Rounding**: every stored price (daily and minute: open, high, low, close) is rounded to 4 decimal places with
  `numpy.round(x, 4)` when it is loaded, before anything is derived from it. (The daily record is stored in single
  precision: 280.68 is held as 280.679993.) A price level made by `level` is rounded the same way. A VWAP is rounded
  to 4 decimals too, but exactly (section 3): it is worked out in whole numbers, so that no floating-point sum, and
  so no order of adding the bars, can decide its last digit.
- **Comparing**: `a op b` is decided on `numpy.round(a, 6)` and `numpy.round(b, 6)`.
- **No value**: a value that needs something not stored (minute bars on a session that has none stored, which on the
  store as it stands is every session before 2016-01-04; a session beyond either end of the history; a missing VIX
  row; a division by zero) has no value (null). The date is a fact about the store, not a rule: minute bars that are
  stored are used whatever their date. A condition on a null is unknown (null),
  never false. `all` is false if any part is false, else unknown if any part is unknown, else true; `any` is true if
  any part is true, else unknown if any part is unknown, else false; `not` of unknown is unknown.

## 2. A moment of a session (`At`)

For a session with date `d`, a moment resolves to a New York minute of day `T`, or to nothing:

- `anchor: "open"` with `minutes: k` (k >= 0): `T = 570 + k`. `anchor: "close"` with `minutes: k` (k <= 0):
  `T = C(d) + k`.
- `clock: "HH:MM"` in `zone`: the wall-clock time HH:MM in that zone on the local date (one of `d - 1`, `d`, `d + 1`)
  for which the moment falls on New York date `d`; `T` is its New York minute of day. For New York itself,
  `T = 60 * HH + MM`.
- A moment with `T < 570` or `T > C(d)` is outside the session: it resolves to nothing and whatever uses it has no
  value on that session. (A clock time after 13:00 has no value on an early-close day; "close" always resolves.)
- `anchor: "entry"` (the moment a position is entered) exists only inside a backtest plan, where it is replaced by the
  entry's own moment moved by `minutes` before any condition is calculated. A study that holds one anywhere is refused
  before anything is calculated.
- A moment **is the close** when `T == C(d)`.
- A **window** from `F` to `T` **exists** on a session when both moments resolve and `F < T`. Where it does not exist
  (a 13:30 start on an early close, a zone-converted time that falls outside the session) whatever is asked of it has
  no value: a `highest`, `lowest`, `time_of`, `first_time` or `volume_between` has none, a `touches` or `before` is
  unknown, a `race` counts the session as not evaluable and a `path` leaves it out.
- The **observations** of a window that exists, on a whole minute session: the bars with `F <= m < T`, each with its
  high and low; and, when `T` is the close, the session's `close` as one more observation at minute `C(d) - 1`, the
  session's last minute (its high and its low are both the close; if a bar exists at that minute, the bar's high is
  raised and its low lowered to contain the close). So the highest observation of the window from the open to the
  close is the session's `high`, and anything that asks whether or when a level was reached sees the closing price.
- A **hole**: on a whole minute session with a bar in at least 75% of the minutes 570 <= m < C(d), a run of 3 or more
  consecutive minutes between its first bar and its last that have no bar, the minutes of a market-wide trading halt
  (2020-03-09 09:34-09:49, 2020-03-12 09:35-09:50, 2020-03-16 09:30-09:45, 2020-03-18 12:56-13:11) counting as minutes
  with a bar. What the price did inside a hole is unknown: a `touches` not met in a window that overlaps a hole is
  unknown; a `before`, `race` or `first_time` is unknown (not evaluable, no value) when a hole of the window starts before
  the first minute at which either event holds, or neither holds and the window has a hole; `price` at T has no value
  when minute T - 1 lies in a hole (V13).

## 3. Values

Each value is a number for a session `i` (or no value). A `day` k on any value or condition means that it is looked at
from session `i + k`: everything inside it (the level of a `touches` or a `first_time`, a window, a nested value) is
worked out for that session, exactly as if it were wrapped in `on_day` k. It has no value when that session does not
exist.

| value | definition |
|---|---|
| `number` | the constant |
| `open` (day k) | session `i + k`: the first bar's open on a whole minute session, else the daily record's open |
| `close` (day k) | session `i + k`: the daily record's close |
| `high`, `low` (day k) | session `i + k`: on a whole minute session, the highest bar high (lowest bar low) together with the session's `close`; else the daily record's high (low) |
| `volume` (day k) | session `i + k`: the daily record's volume; no value when 20 times it is below the median of the daily record's volumes of sessions `i + k - 10` to `i + k + 10` (those that exist and have one, its own included): such a row cannot be right (the record holds rows like IWM 2019-07-30, 1,200 shares on a day the minute bars sum to 19.5 million). It comes from the daily record's provider and counts prints outside the 09:30-16:00 bars, so it is larger than a `volume_between` from the open to the close (by about 10-15% on the stored sessions) |
| `price` at `T` (day k) | session `i + k`. `T == 570`: its `open`. `T` is the close: its `close`. Otherwise (whole minute session only) the close of the last bar with `m < T`; no value if there is none; no value when minute T - 1 lies in a hole (section 2) |
| `highest`, `lowest` from `F` to `T` (day k) | session `i + k`; the window must exist. If `F == 570` and `T` is the close: the session's `high` (`low`). Otherwise (whole minute session only): the highest high (lowest low) of the window's observations; no value if it has none |
| `vwap` at `T` (day k) | whole minute session only: over the bars with `m < T`, the volume-weighted average of each bar's typical price `(high + low + close) / 3`, with weight `w` = the bar's volume rounded to a whole number with `numpy.round` (1 when that is not positive; a null volume counts as 0, so its weight is 1). It is worked out exactly, in whole numbers: with `H`, `L`, `C` the bar's (already rounded) high, low and close in ten-thousandths of a unit (`round(price * 10000)`, a whole number), `N = sum((H + L + C) * w)` and `D = 3 * sum(w)`; the VWAP in ten-thousandths is `N / D` rounded to the nearest whole number, an exact tie (`2 * (N mod D) == D`) going to the even one; the value is that whole number divided by 10000. The sums are exact whatever their size (whole numbers wider than 64 bits where needed). No value when no bar has `m < T`, or when the session's bar volumes cannot be used (below) |
| `volume_between` `F`, `T` (day k) | whole minute session only; the window must exist: the summed volume of the bars with `F <= m < T` (0 when it holds no bar). No value when the session's bar volumes cannot be used: the volumes of all its bars (570 <= m < C) sum to more than 1.5 times its `volume` (not checked when `volume` has no value). A feed's minute volumes several times the real figure (seen on Yahoo's one-minute bars) would otherwise give the session's every VWAP and window volume |
| `change` | `percent`: `(to / from - 1) * 100`; `points`: `to - from`; no value when either side has none, or `from` is 0 for percent |
| `level` | `base * (1 + percent / 100)` or `base + points`, rounded to 4 decimals |
| `math` | `add`, `multiply`, `min`, `max` over all the values; `subtract` and `divide` first by second (no value when dividing by 0); `abs`, `negate` of one; no value if any input has none |
| `vix` (field, day k) | the volatility index's daily row whose date is the date of session `i + k` of the instrument; no value when there is no such row or the field is null |
| `period_close` unit, offset | with `P` the calendar period (a week from Monday to Sunday, a month, a quarter, a year) that holds the date of session `i`, and `Q` the period `offset` periods after `P`: the `close` of the last session of `D` dated in `Q`, provided `D` has a session dated after the end of `Q` (the period has ended in the stored history). No value when `D` has no session in `Q` or `Q` has not ended. It has no `day` of its own: inside `on_day` or `rolling`, `P` is the period of the session it is looked at from |
| `clock` at `T` | `T`, as a minute of day |
| `time_of` high / low, `F` to `T` (day k) | whole minute session only; the window must exist: the minute of the first of the window's observations whose high equals the highest high among them (low, lowest); no value if it has none. (When only the session's closing price reaches the high, the time is the last minute, `C(d) - 1`; a bar earlier in the window that reaches the same high comes first.) |
| `first_time` event, `F` to `T` (day k) | whole minute session only; the window must exist: the minute of the first of the window's observations at which the event holds (section 4); no value when it never holds or the level has no value |
| `streak` of `X`, `ending_day` e | with `c[j]` the truth of `X` looked at from session `j`: the number of consecutive sessions `j = i + e, i + e - 1, ...` with `c[j]` true, stopping at the first that is false or unknown or before the first session. No value when session `i + e` does not exist |
| `rolling` stat of `v` over `n` sessions, `ending_day` e | the statistic of `v` looked at from each of the sessions `i + e - n + 1 ... i + e`: `mean`, `max`, `min`, `sum`, `median`, `std` (sample standard deviation, n - 1). No value when any of those sessions does not exist or any of the n values is missing |
| `calendar` (day k) | of session `i + k`: `weekday` 1 (Monday) to 5; `month`; `year`; `day_of_month`; `quarter`; `trading_day_of_month` (1 for the month's first trading day); `trading_days_left_in_month` (0 for its last); both counted on the exchange calendar (`strata.core.calendar`: the trading days of that month), not over the sessions of `D`, so a month still in progress or only partly stored is counted whole; no value for a date that is not a trading day of the calendar (before V13 both were counted over `D`) |

"Looked at from session j" means evaluated with `j` in the place of `i`: inside a `streak`, a `rolling` or an `on_day`,
`day` offsets count from the session being looked at.

The **kind** of a value decides what it may be compared with: a price (`open, high, low, close, price, highest, lowest,
vwap, level`), a percentage (`change` in percent), points (`change` in points), a time of day (`clock, time_of,
first_time`), a count (`streak`), a volume, a calendar number, the VIX, or a plain number. A plain number may be
compared with anything; otherwise both sides of a comparison must be of the same kind (`math` and `rolling` take the
kind of their inputs; a ratio from `divide` is a plain number). A plan that compares a price with a percentage is
refused before anything is calculated.

## 4. Things that happen at a minute (`reaches`)

For an observation (a bar, or the closing price at the last minute: section 2) and a level `L` (a value of the session,
rounded to 4 decimals): `at_or_above`: `high >= L`; `above`: `high > L`; `at_or_below`: `low <= L`; `below`: `low < L`.

## 5. Conditions

| condition | truth for session `i` |
|---|---|
| `compare` | `left op right`; unknown when either side has no value |
| `between` | `low <= value <= high`; unknown when any of the three has no value |
| `all`, `any`, `not` | as in section 1 |
| `weekday` (day k), `month` (day k) | session `i + k` falls on one of the days (months); unknown when that session does not exist |
| `on_day` k of `X` | the truth of `X` looked at from session `i + k`; unknown when that session does not exist |
| `touches` level, side, `F` to `T` (day k) | on a whole minute session: true when one of the window's observations meets the event of section 4; false otherwise (also when the window holds no observation); unknown instead of false when the window overlaps a hole (section 2). On a session without minute bars: when `F == 570` and `T` is the close, the daily record's high (for the two "above" sides) or low is compared with the level; otherwise unknown. Unknown when the level has no value or the window does not exist |
| `before` first, second, `F` to `T` (day k) | whole minute session only (else unknown); unknown when the window does not exist or either level has no value. With `t1`, `t2` the minutes of the first of the window's observations at which each event holds: false when `first` never holds; true when `second` never holds or `t1 < t2`; unknown when `t1 == t2`; false when `t2 < t1` |
| `dates` (day k) | the date of session `i + k` is one of the listed dates; unknown when that session does not exist |

## 6. Which sessions, and what is reported

- **Period**: the sessions of `D` with `start <= date <= end` (either end open). Values may reach outside the period
  (the previous close of the period's first session is used).
- **Evaluable**: sessions of the period on which every condition in `where` is known. "Every condition" goes into `all`,
  `any` and `not`: such a condition is known only when each of its parts is (whatever its own truth: an `all` with one part
  false and another unknown is false, and an `any` with one part true and another unknown is true, and either way the session
  is not evaluable), and an `on_day` k only when its condition is known looked at from session `i + k`. **Selected**: evaluable
  sessions on which every condition is true. **Not evaluable**: the other sessions of the period; they are counted and left out.
  A session kept for the part of an `any` that could be checked and dropped when that part was false would choose the sessions
  by that part alone (before V13 wave 3 such sessions were selected). Every condition is also counted by itself (true, false,
  unknown over the period, three-valued), in the order written, and cumulatively (true and known, with every one before it).
- `frequency`: over the selected sessions, `k` = outcome true, `n` = outcome true or false; `percent = 100 * k / n`.
  Sessions whose outcome is unknown are counted apart and are in neither figure. **Baseline**: the same `k / n` over
  every evaluable session of the period, selected or not (so a condition that needs one-minute bars is compared with
  the sessions that have them, not with the decades before).
- `statistics`: over the selected sessions with a value: `n`, mean, median, sample standard deviation, minimum,
  maximum, the percentiles asked for (linear interpolation, `numpy.percentile` default), and the shares above, below
  and equal to zero (after rounding to 6 decimals). Sessions with no value are counted apart. **Baseline**: `n`, mean
  and median over every evaluable session of the period that has a value.
- `time_distribution`: over the selected sessions with a value `t`: bucket `floor((t - 570) / bucket_minutes)`; the
  count and share of each bucket from 09:30 to 16:00, and `n`. Sessions with no value are counted apart.
- `path`: over the selected whole minute sessions on which `F` and `T` resolve with `F < T`: at each step `s = F,
  F + step, ...` up to and including `T` (the last step is `T` itself), the `price` at `s`; as a percentage change from
  `relative_to` (default: the price at `F`). Per step: the mean, the median, the 25th and 75th and the 10th and 90th
  percentiles across sessions, and the number of sessions. Sessions with any missing step or no `relative_to` are
  counted apart.
- `race` a, b, `F` to `T`: over the selected whole minute sessions on which the window exists and both levels have a
  value (the others are counted apart as not evaluable), with `ta`, `tb` the minutes of the first of the window's
  observations at which each event holds: `a_first` (`ta` exists and `tb` does not, or `ta < tb`),
  `b_first`, `same_minute` (`ta == tb`), `neither`. All four counts share one denominator `n`, their sum.
- `rows`: the selected sessions in the order asked for, each with its date and the columns' values; the total count,
  and at most `limit` rows.
- `count`: the number of selected sessions, the number of sessions in the period, the number not evaluable and the
  number evaluable (the period's less the not evaluable); the percentage is of the evaluable sessions.
- `split_by` a calendar unit: the measurement is made separately on the selected sessions of each weekday (Monday to
  Friday), month (1 to 12), quarter (1 to 4) or year (each year present). `split_by` buckets with edges
  `e1 < e2 < ...`: groups `value < e1`, `e1 <= value < e2`, ..., `value >= e_last` (compared by the rule of section 1);
  sessions with no value form no group and the selected ones among them are counted apart. Every session of the
  period that has a value belongs to its group, selected or not. Each group is calculated as
  if the period held only that group's sessions: its baseline is over the group's own evaluable sessions, and a
  `count` gives the group's own sessions in the period, not evaluable and evaluable.
- `groups`: each group is a study of its own: the study's conditions followed by the group's, the group's period if it
  has one (it replaces the study's period entirely; a start or an end left out stays open, it is not taken from the study's period), the group's measure if it has one.
  Groups are never merged.
- `more_measures`: not calculated here. The caller runs the plan once per measure, each as a plan of its own.

## 7. What a result carries

The plan exactly as calculated; the period and sessions actually used (first, last, how many, how many of them had
minute bars); the count of each condition; the figures above; the evidence (one row per selected session: the date,
the outcome or value, and the inputs behind it); and the verdict of the second calculation. When the two calculations
do not select the same sessions or do not give the same figures, the result is **withheld**: its headline gives no
figure and says in words what the two calculations differ in. Both sets of counts, and the sessions on which they
differ with each side's inputs, are kept apart as unconfirmed values and not as an answer (in a tool result under the
one key `unconfirmed`). A study with several measures that is withheld on any one of them is withheld as a whole; its
check lists the differences of every such measure, each with the number of its measure.

A stored result is filed under the plan, the stored data it read, the engine version and (in a checkout) a fingerprint of
the calculation code, and an identical request later is answered from it. Two rules keep that filing true (V13 fix7):
- When the stored data changes while a plan is being calculated, what the calculation read is neither state of the data, so
  it is calculated again on the data as it is now (at most three runs in all). If the data changes through every run, the
  last result is kept marked `data_changed_during_run`, under an id of its own, says so in its notes, and is never returned
  for a later request.
- The code fingerprint is the one worked out when the process loaded its code, never read again from the files later; a
  calculation worker refuses a job ("Strata's files changed after its engine started ... Nothing was calculated") when the
  code on disk is not the code that fingerprint names. A result therefore never carries the fingerprint of code that did not
  calculate it.
A run "changed from" an earlier result names it (`run_again_from`) only when that result is stored and of the same kind;
otherwise the plan runs as an ordinary request and the answer says the link was not made (`not_linked`).

## 8. What both calculations return

`calculate(plan: Study, store: MarketStore | None = None) -> dict`, the same shape from `strata.plan.study` and
`strata.plan.recheck`, so that the two can be compared field by field. The plan has already passed
`strata.plan.validate.check` (kinds, windows, limits); a calculation need not repeat those checks. Dates are ISO
strings, in ascending order unless said otherwise. Numbers are not rounded for display.

```
{
  "sessions":   {"in_period": int, "first": date | null, "last": date | null, "with_minute_bars": int},
  "conditions": [{"true": int, "false": int, "unknown": int, "cumulative_true": int}, ...],   one per entry of `where`, over the period
  "selected": [date, ...],
  "not_evaluable": [date, ...],
  "measure": { ... },                         by type, below; over the selected sessions
  "split":  [{"group": str, "selected": int, "dates": [date, ...], "measure": { ... }}, ...],     only with `split_by`; `dates`: the group's selected sessions
  "split_no_value": int,                                                    only with `split_by` buckets
  "groups": [{"label": str, "sessions": ..., "conditions": ..., "selected": ..., "not_evaluable": ..., "measure": ...}, ...]   only with `groups`
}
```

With `groups`, the top level still holds the study's own `sessions`, `conditions`, `selected`, `not_evaluable` and
`measure` (the study's conditions and measure without any group's), and each group holds its own, calculated with the
study's conditions followed by the group's (its `conditions` list covers both, in that order).

Split labels: weekday `"Monday"` ... `"Friday"` (always all five); month `"1"` ... `"12"` (all twelve); quarter `"1"` ...
`"4"`; year: every year that has a session in the period, as `"2016"`. Buckets with edges `e1 < e2 < ...`: `"below e1"`,
`"e1 to e2"`, ..., `"e_last or more"`, the edges written with `repr(float)` stripped of a trailing `.0`.

Measures:

```
frequency          {"type": "frequency", "k": int, "n": int, "percent": float | null, "hits": [date], "misses": [date], "unknown": [date],
                    "baseline": {"k": int, "n": int, "percent": float | null}}
statistics         {"type": "statistics", "n": int, "mean", "median", "std", "min", "max": float | null,
                    "percentiles": {"10": float, ...},          keys are repr of the percentile stripped of a trailing ".0"
                    "share_positive", "share_negative", "share_zero": float | null,       fractions of n
                    "no_value": int, "values": [[date, float], ...],
                    "baseline": {"n": int, "mean": float | null, "median": float | null}}
time_distribution  {"type": "time_distribution", "n": int, "no_value": int,
                    "buckets": [{"start": "09:30", "end": "10:00", "count": int, "share": float | null}, ...],    every bucket from 09:30 to 16:00, the last cut at 16:00
                    "values": [[date, int], ...]}
path               {"type": "path", "n": int, "left_out": int, "length_minutes": int | null,
                    "steps": [{"offset_minutes": int, "label": "HH:MM" | null, "n": int, "mean", "median", "p10", "p25", "p75", "p90": float}, ...]}
race               {"type": "race", "n": int, "a_first": int, "b_first": int, "same_minute": int, "neither": int, "not_evaluable": int,
                    "dates": {"a_first": [date], "b_first": [date], "same_minute": [date], "neither": [date]}}
rows               {"type": "rows", "total": int, "columns": [label, ...], "rows": [{"date": date, "values": [float | null, ...]}, ...]}
count              {"type": "count", "selected": int, "in_period": int, "not_evaluable": int, "evaluable": int, "percent": float | null}
```

Details that both must share:

- `std` is null when `n < 2`; every statistic is null when `n == 0`; `percent` and shares are null when the
  denominator is 0.
- `path`: for each selected whole minute session `d` on which both moments resolve with `F_d < T_d`, the length is
  `L_d = T_d - F_d`. `length_minutes` is the most common `L_d` (the largest on a tie); sessions with another length are
  left out. Offsets are `0, step, 2 * step, ...` below the length, then the length itself. The price at offset `o` is
  the `price` at minute `F_d + o` by the rule of section 3. A session with a missing price at any offset, or with no
  `relative_to` value or one equal to 0, is left out. When no session is used (`n` is 0), `steps` is `[]`;
  `length_minutes` is then null if no selected whole minute session has `F_d < T_d`, else still the most common length. `left_out` counts every selected session not used. `label` is the clock time of
  `F + o` when every session used has the same `F`, else null. `n` at the top is the number of sessions used.
- `time_distribution`: a value `t` falls in the bucket with `start <= t < end` (compared by the rule of section 1).
  Its value is a `time_of` or a `first_time` (validation accepts nothing else), so `t` is always a whole minute and
  `values` lists it as an integer.
- A `streak` stops at a session on which the condition is unknown, as at one on which it is false; it has no value
  only when session `i + e` does not exist.
- A clock time in another zone that does not exist or occurs twice on a day that zone changes its clocks is resolved
  as Python's `zoneinfo` does by default (`fold=0`).
- `rows` order: `date` ascending; `date_desc` descending; `first_column` ascending by the first column's value with
  missing values last and ties by date ascending; `first_column_desc` descending by value, missing last, ties by date
  ascending. `total` is the number of selected sessions; `rows` holds the first `limit` of them in that order.
- `count.percent` is `100 * selected / evaluable`, null when no session is evaluable.
- A whole minute session is one by the rule of section 1 whatever the plan asks; `sessions.with_minute_bars` counts
  them among the sessions of the period.
