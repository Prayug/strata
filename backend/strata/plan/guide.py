"""How to write a research plan: the text a language model reads (tool `plan_guide`) before it writes one.

The guide is all a model knows about the plan language, and small local models read it too, so it is short and teaches by
example: a request in a user's words, the plan, and where the choice is not obvious one line saying why. The examples are
data, not prose: a test parses every one against the schema, runs the static checks and renders its reading, and checks
that every `name` the text quotes is a field or a value of the schema, so the guide cannot drift from the language.

A `from_result` in an example stands for the id of an earlier result; the tools fill in its dates (`Toolkit._prepare`).
"""
from __future__ import annotations

import json

# ============================================================================= studies
STUDY_GUIDE = """\
HOW TO WRITE A STUDY PLAN (a question about what the price did)

Strata calculates exactly what the plan says and shows the user its reading. The plan says everything asked, nothing else.

{"kind": "study",
 "symbol": "SPY" | "QQQ" | "IWM",
 "period": {"start": "2018-01-01", "end": "2023-12-31"}  or  {"last": {"years": 5}} | {"last": {"months": 6}} | {"last": {"sessions": 250}},
           optional; left out = the whole stored history; either end may be left out ("since 2020": {"start": "2020-01-01"})
 "where": [condition, ...],                   which sessions; ALL must hold; may be empty
 "measure": measure  or  [measure, ...],      what is reported about those sessions (up to 4, all on the same sessions)
 "split_by": {"type": "weekday" | "month" | "quarter" | "year"}  or  {"type": "buckets", "value": value, "edges": [15, 25]},   optional
 "groups": [{"label": "...", "where": [condition, ...], "period": {...}, "measure": measure}, ...],   optional: two or more, side by side
 "assumptions": ["what the request left open and how you filled it in", ...]}

SESSIONS AND DAYS. A session is one regular trading day, 09:30 to 16:00 New York time. A plan speaks from ONE session; other
sessions are reached with "day": -1 the previous session, 1 the next, 5 five sessions later. "After a red day, what does the
next day do" looks at the next day: the condition uses day -1, the measure day 0.

MOMENTS. "10:30" is New York time; "open", "close", "open+30" (30 minutes after the open), "close-15". A time said in another
zone keeps its zone: {"clock": "07:00", "zone": "America/Los_Angeles"} (or America/Chicago, America/Denver, Europe/London ...).
Never convert a zone yourself. A time before 09:30 with no zone ("6:30", "0700") was said in the user's own zone. If nothing
tells you which: a time from 06:30 to 07:29 is inside the session in only one of the mainland United States zones, Pacific, so
write {"clock": "06:40", "zone": "America/Los_Angeles"} and say in "assumptions" that you took it as Pacific time; a later one
("8:00", "9:15") is inside the session in two or three of them: ask which.

VALUES (a number for a session)
  2, -0.5                                   a plain number (a percentage is written as the number: 1 for 1%)
  "open" "high" "low" "close" "volume", "prev_close" "prev_high" "prev_low" "prev_open", "next_open" "next_close"
  {"type": "close", "day": 5}               the close five sessions later (open, high, low, volume alike)
  {"type": "price", "at": "12:00"}          the last traded price at that moment
  {"type": "highest" | "lowest", "from": "open", "to": "10:30"}     the highest / lowest price in a window
  {"type": "vwap", "at": "10:30"}           {"type": "volume_between", "from": "open", "to": "10:00"}
  {"type": "change", "from": A, "to": B}    percent change from A to B; "unit": "points" for B - A in dollars
     shorthands: "gap_percent" (previous close to open), "open_to_close_percent", "day_change_percent" (previous close to
     close), "prev_day_change_percent" (the previous session's own close-to-close change)
  {"type": "level", "base": "open", "percent": 1}     a PRICE 1% above the open (-1: below); "points": 2 for $2 above
  {"type": "math", "op": "abs" | "negate" | "add" | "subtract" | "multiply" | "divide" | "min" | "max", "of": [values]}
  "vix"                                     the VIX close of the PREVIOUS session (known before the open); {"type": "vix", "day": 0} that day's close
  {"type": "time_of", "what": "high" | "low", "from": "open", "to": "close"}     WHEN the high / low was made
  {"type": "first_time", "event": reaches, "from": ..., "to": ...}               WHEN something first happened
  {"type": "clock", "at": "10:30"}          a fixed time, to compare a time_of or first_time with
  {"type": "streak", "of": condition, "ending_day": 0}     sessions in a row the condition held, up to this session (-1: up to the previous one)
  {"type": "rolling", "stat": "mean" | "max" | "min" | "sum" | "median" | "std", "value": value, "sessions": 50, "ending_day": 0}
                                            a moving average or an N-day high / low; ending_day 0 includes this session, -1 stops before it
  {"type": "period_close", "unit": "week" | "month" | "quarter" | "year", "offset": -1}    the final close of the previous month (week ...)
  {"type": "calendar", "field": "weekday" | "month" | "year" | "quarter" | "day_of_month" | "trading_day_of_month" | "trading_days_left_in_month"}
  reaches (something that happens at a minute): {"type": "reaches", "level": price value, "side": "at_or_above" | "above" | "at_or_below" | "below"}

CONDITIONS (true or false for a session)
  {"type": "compare", "left": value, "op": ">" | ">=" | "<" | "<=" | "==" | "!=", "right": value}
  {"type": "between", "value": value, "low": value, "high": value}       both ends included
  {"type": "all" | "any", "of": [conditions]}      {"type": "not", "of": condition}
  {"type": "weekday", "days": ["mon", "fri"]}      {"type": "month", "months": [1, 12]}      add "day": -1 for the previous session's
  {"type": "on_day", "day": -1, "condition": condition}     the condition as it was on another session
  {"type": "touches", "level": price value, "side": ..., "from": "open", "to": "close"}     the price trades at or through a level
  {"type": "before", "first": reaches, "second": reaches, "from": ..., "to": ...}          the first happens, the second not earlier
  {"type": "dates", "dates": ["2024-03-20", "2024-05-01"], "label": "the Fed days you listed"}     dates the USER gave
  {"type": "dates", "from_result": "<result_id>", "which": "misses"}     the sessions of an earlier result ("all", "hits", "misses",
       "a_first", "b_first", "neither" for a study; "all", "winners", "losers" for a backtest's entry days); the tools fill them in

MEASURES
  {"type": "frequency", "outcome": condition}     "how often", "odds", "what share": k of n, the percentage
  {"type": "statistics", "value": value}          "how much", "how far", "average", "median", "typical", "distribution"
  {"type": "time_distribution", "value": time value, "bucket_minutes": 30}     "what time of day does ..."
  {"type": "path", "from": "open", "to": "close", "step_minutes": 5}            the typical path through the session
  {"type": "race", "a": reaches, "b": reaches, "from": "open", "to": "close"}   "does it hit X before Y"
  {"type": "rows", "columns": [{"label": "...", "value": value}], "order": "date" | "date_desc" | "first_column" | "first_column_desc", "limit": 20}
  {"type": "count"}                               how many sessions, and what share of all sessions in the period

WHAT A RESULT ALREADY HOLDS (do not write another plan for these)
  frequency: a 95% interval, and the rate over every session of the period with whether the difference is chance.
  statistics: mean, median, spread, percentiles, extremes, the share above zero, a 95% interval for the mean. So "how much
  on average and how often up" is one statistics. Two groups: their difference and its p-value. "Is it luck?" is answered
  from these. A split also gives the overall figure.
  A percent change times a constant (100: basis points) is not a percent: set the statistics measure's "unit" ("bp",
  "$ per $10,000"). Never tell the user to read "%" as another unit.
  "List those days": the tool `get_rows` (which: "hits", "misses" ...) on the result, not a new plan.

RULES
1. Say exactly what was asked. "above" / "more than" is ">"; "at least", "or more" is ">="; "down 1%" or "down 1% or more"
   is "<=" -1; "down more than 1%" is "<" -1. "A 1% move either way" is math abs ">=" 1.
2. An AVERAGE or a size is `statistics`; "how often" is `frequency`. Never one for the other.
3. A COMPARISON of two sets of days is `groups`, never one condition that merges them.
4. Like with like: a price with a price (use `level` for "1% above the open"), a percentage with a number, a time of day
   with a `clock`.
5. What you fill in that the user did not say goes in `assumptions`: the instrument ("the market" is SPY), the period, the
   zone, what "red", "bounce" or "recover" means. If the request can honestly mean two different calculations, or a number
   it needs is missing, ask ONE short question instead.
6. Never drop or bend a part of the request. If a part cannot be written (below), tell the user so.
7. One-minute bars start in 2016; anything at a time of day has no data before that. Daily bars go back to 1993 (SPY),
   1999 (QQQ), 2000 (IWM).

CANNOT BE DONE (decline that part; never replace it with something close)
  - any other ticker, index, future or crypto (NVDA, TSLA, SPX, the Dow); a condition on another instrument ("SPY when
    QQQ is down"; the VIX is the only exception)
  - indicators: RSI, MACD, EMA, Bollinger bands, ATR, stochastics. A simple moving average IS `rolling` "mean"
  - premarket or after-hours prices; the VIX during the day (only its daily open, high, low, close)
  - news and calendars: Fed / FOMC days, CPI, payrolls, earnings, option-expiration weeks, unless the user lists the dates
  - results shown in another time zone (they are in New York time: say so)
  - live prices, forecasts, advice ("should I hold my calls?"): offer the history only
  - the fall from the RECORD high and how long it took to regain it: `rolling` reaches 400 sessions at most. Say so, then
    offer the nearest, named as not the same: the change from the 252-session high (`rolling` "max" of close, ending_day 0)
    to the close, and its worst value; and the page /encyclopedia/drawdown-recovery (one-year high too). "Down 10% from its
    high", no window named: the one-year high, said so.

EXAMPLES
"""

STUDY_EXAMPLES: list[tuple[str, dict]] = [
    ("What usually happens after a red day?  (no ticker: SPY; why: \"what happens\" is a size, so statistics; it also gives how often the next day is up)",
     {"kind": "study", "symbol": "SPY",
      "where": [{"type": "compare", "left": "prev_day_change_percent", "op": "<", "right": 0}],
      "measure": {"type": "statistics", "value": "day_change_percent"},
      "assumptions": ["no instrument named: SPY", "a red day: closed below the close before it", "no period given: the whole stored history"]}),
    ("After three down closes in a row, what has SPY returned over the next five sessions, close to close?  (why: the streak ends ON the session, ending_day 0, and the change runs from its close)",
     {"kind": "study", "symbol": "SPY",
      "where": [{"type": "compare", "left": {"type": "streak", "of": {"type": "compare", "left": "day_change_percent", "op": "<", "right": 0}, "ending_day": 0}, "op": ">=", "right": 3}],
      "measure": {"type": "statistics", "value": {"type": "change", "from": "close", "to": {"type": "close", "day": 5}}},
      "assumptions": ["three or more down closes in a row, measured from the close of the third or later one"]}),
    ("spy gap up >.5%, how often does it fill same day",
     {"kind": "study", "symbol": "SPY",
      "where": [{"type": "compare", "left": "gap_percent", "op": ">", "right": 0.5}],
      "measure": {"type": "frequency", "outcome": {"type": "touches", "level": "prev_close", "side": "at_or_below", "from": "open", "to": "close"}},
      "assumptions": ["the gap fills when the price trades back down to the previous close during the session"]}),
    ("is monday or friday more likely to close red in spy? since 2016",
     {"kind": "study", "symbol": "SPY", "period": {"start": "2016-01-01"},
      "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "day_change_percent", "op": "<", "right": 0}},
      "groups": [{"label": "Mondays", "where": [{"type": "weekday", "days": ["mon"]}]}, {"label": "Fridays", "where": [{"type": "weekday", "days": ["fri"]}]}],
      "assumptions": ["red: closed below the previous close"]}),
    ("For IWM since 2016: if 9:30 to 10:00 is up more than 0.4%, what are the average and median return from 10:00 to the close, compared with days the first half hour is down?",
     {"kind": "study", "symbol": "IWM", "period": {"start": "2016-01-01"},
      "measure": {"type": "statistics", "value": {"type": "change", "from": {"type": "price", "at": "10:00"}, "to": "close"}},
      "groups": [{"label": "first half hour up more than 0.4%", "where": [{"type": "compare", "left": {"type": "change", "from": "open", "to": {"type": "price", "at": "10:00"}}, "op": ">", "right": 0.4}]},
                 {"label": "first half hour down", "where": [{"type": "compare", "left": {"type": "change", "from": "open", "to": {"type": "price", "at": "10:00"}}, "op": "<", "right": 0}]}]}),
    ("Since 2016, on what share of days does IWM trade below the previous day's low, and how many of those finish back above it?  (why: `count` gives the share of all sessions, the frequency the share of those days)",
     {"kind": "study", "symbol": "IWM", "period": {"start": "2016-01-01"},
      "where": [{"type": "touches", "level": "prev_low", "side": "below", "from": "open", "to": "close"}],
      "measure": [{"type": "count"}, {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "prev_low"}}]}),
    ("How often does SPY poke above yesterday's high in the first hour and then close back under it?",
     {"kind": "study", "symbol": "SPY",
      "measure": {"type": "frequency", "outcome": {"type": "all", "of": [
          {"type": "touches", "level": "prev_high", "side": "above", "from": "open", "to": "10:30"},
          {"type": "compare", "left": "close", "op": "<", "right": "prev_high"}]}},
      "assumptions": ["the first hour: 09:30 to 10:30 New York time"]}),
    ("The S&P is down 1% or more at noon and the VIX is above 25: average move noon to close, and how often it ends higher?",
     {"kind": "study", "symbol": "SPY",
      "where": [{"type": "compare", "left": {"type": "change", "from": "prev_close", "to": {"type": "price", "at": "12:00"}}, "op": "<=", "right": -1},
                {"type": "compare", "left": "vix", "op": ">", "right": 25}],
      "measure": {"type": "statistics", "value": {"type": "change", "from": {"type": "price", "at": "12:00"}, "to": "close"}},
      "assumptions": ["the S&P: SPY", "down at noon: from the previous close", "the VIX: its previous close (the VIX during the day is not stored)"]}),
    ("Does SPY close above its 7 AM Pacific price on days after it fell at least 1%?",
     {"kind": "study", "symbol": "SPY",
      "where": [{"type": "compare", "left": "prev_day_change_percent", "op": "<=", "right": -1}],
      "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": {"type": "price", "at": {"clock": "07:00", "zone": "America/Los_Angeles"}}}}}),
    ("IWM opens down 0.75% or more and the first five-minute bar is green. Does the bounce stick?",
     {"kind": "study", "symbol": "IWM",
      "where": [{"type": "compare", "left": "gap_percent", "op": "<=", "right": -0.75},
                {"type": "compare", "left": {"type": "price", "at": "open+5"}, "op": ">", "right": "open"}],
      "measure": [{"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": {"type": "price", "at": "open+5"}}},
                  {"type": "statistics", "value": {"type": "change", "from": {"type": "price", "at": "open+5"}, "to": "close"}}],
      "assumptions": ["the bounce sticks: the close is above the price at 09:35"]}),
    ("On days SPY is up more than 0.5% by 10:30, does it hit +1% before it gives back to flat? VIX above 20 only.",
     {"kind": "study", "symbol": "SPY",
      "where": [{"type": "compare", "left": {"type": "change", "from": "prev_close", "to": {"type": "price", "at": "10:30"}}, "op": ">", "right": 0.5},
                {"type": "compare", "left": "vix", "op": ">", "right": 20}],
      "measure": {"type": "race", "from": "10:30", "to": "close",
                  "a": {"type": "reaches", "level": {"type": "level", "base": "prev_close", "percent": 1}, "side": "at_or_above"},
                  "b": {"type": "reaches", "level": "prev_close", "side": "at_or_below"}},
      "assumptions": ["up and +1% measured from the previous close"]}),
    ("what time does qqq usually put in the low of the day? pacific pls",
     {"kind": "study", "symbol": "QQQ",
      "measure": {"type": "time_distribution", "value": {"type": "time_of", "what": "low"}, "bucket_minutes": 30},
      "assumptions": ["times are given in New York time (Pacific is 3 hours earlier); results cannot be shown in another zone"]}),
    ("What does QQQ's day usually look like after it gaps down 1% or more?",
     {"kind": "study", "symbol": "QQQ",
      "where": [{"type": "compare", "left": "gap_percent", "op": "<=", "right": -1}],
      "measure": {"type": "path", "from": "open", "to": "close", "step_minutes": 15}}),
    ("show me the 10 worst mondays for spy",
     {"kind": "study", "symbol": "SPY",
      "where": [{"type": "weekday", "days": ["mon"]}],
      "measure": {"type": "rows", "columns": [{"label": "close-to-close %", "value": "day_change_percent"}], "order": "first_column", "limit": 10}}),
    ("When SPY closes below its 200-day average, how often is it higher 21 sessions later? By year.",
     {"kind": "study", "symbol": "SPY",
      "where": [{"type": "compare", "left": "close", "op": "<", "right": {"type": "rolling", "stat": "mean", "value": "close", "sessions": 200, "ending_day": 0}}],
      "measure": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 21}, "op": ">", "right": "close"}},
      "split_by": {"type": "year"}}),
    ("How often is a calendar month green for SPY, by month?  (why: looked at on each month's last session, from last month's final close)",
     {"kind": "study", "symbol": "SPY",
      "where": [{"type": "compare", "left": {"type": "calendar", "field": "trading_days_left_in_month"}, "op": "==", "right": 0}],
      "measure": [{"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": {"type": "period_close", "unit": "month", "offset": -1}}},
                  {"type": "statistics", "value": {"type": "change", "from": {"type": "period_close", "unit": "month", "offset": -1}, "to": "close"}}],
      "split_by": {"type": "month"}}),
    ("Over the last 5 years, how many times has QQQ gapped down more than 1%?",
     {"kind": "study", "symbol": "QQQ", "period": {"last": {"years": 5}},
      "where": [{"type": "compare", "left": "gap_percent", "op": "<", "right": -1}],
      "measure": {"type": "count"}}),
    ("Average size of SPY's daily move, either direction, when the VIX is between 15 and 20?",
     {"kind": "study", "symbol": "SPY",
      "where": [{"type": "between", "value": "vix", "low": 15, "high": 20}],
      "measure": {"type": "statistics", "value": {"type": "math", "op": "abs", "of": ["day_change_percent"]}}}),
    ("Which part of the day has the biggest range in IWM: the first hour, lunch or the last hour?  (why: several measures on the same days)",
     {"kind": "study", "symbol": "IWM",
      "measure": [{"type": "statistics", "value": {"type": "change", "from": {"type": "lowest", "from": "open", "to": "10:30"}, "to": {"type": "highest", "from": "open", "to": "10:30"}}},
                  {"type": "statistics", "value": {"type": "change", "from": {"type": "lowest", "from": "11:30", "to": "13:30"}, "to": {"type": "highest", "from": "11:30", "to": "13:30"}}},
                  {"type": "statistics", "value": {"type": "change", "from": {"type": "lowest", "from": "close-60", "to": "close"}, "to": {"type": "highest", "from": "close-60", "to": "close"}}}],
      "assumptions": ["range: high minus low as a percent of the low", "lunch: 11:30 to 13:30 New York time"]}),
    ("(after a backtest) Do the losing trades' days open differently from the winners'?  (why: an earlier result's days are `dates` with `from_result`)",
     {"kind": "study", "symbol": "SPY",
      "measure": {"type": "statistics", "value": "gap_percent"},
      "groups": [{"label": "losing days", "where": [{"type": "dates", "from_result": "<result_id>", "which": "losers"}]},
                 {"label": "winning days", "where": [{"type": "dates", "from_result": "<result_id>", "which": "winners"}]}]}),
]


# ============================================================================= backtests
BACKTEST_GUIDE = """\
HOW TO WRITE A BACKTEST PLAN (an options position opened and closed by fixed rules, on recorded option prices)

{"kind": "backtest",
 "symbol": "SPY",
 "period": as in a study; left out = all the option prices there are,
 "legs": [leg, ...],                       one position; for alternatives write "positions" instead (below)
 "shares": 100,                            optional: shares bought with each unit (a covered call); negative for short
 "entry": {"at": ["10:00"], "where": [condition, ...], "max_open": 1},
 "exits": {...},
 "size": {"type": "contracts", "value": 1},               optional; default 1
 "account": {"capital": 100000, "reinvest": true, "daily_loss_limit": 1500},     optional
 "costs": {"commission_per_contract": 0.7, "slippage_percent": 3, "slippage_dollars": 0}, optional; defaults
     slippage_dollars is per share (0.01 = $1 a contract); 3% of an option under $0.34 is under a cent: say so; if asked, "slippage_at_least": 0.01
 "prices": "auto",
 "assumptions": [...]}

LEGS. Every option is written out; there are no named structures. A vertical spread is 2 legs, a straddle or strangle 2, a
butterfly 3 (the body "quantity": 2), an iron condor 4, a calendar 2 with different expirations, a covered call 1 sold call
with "shares": 100 (bought and sold with every trade). Shares HELD THROUGHOUT with calls sold against them: test the calls
alone; `underlying_change_per_100_shares` is the held shares' own gain; give both and their sum, as a sum.
  {"id": "short_put", "side": "buy" | "sell", "right": "call" | "put", "quantity": 1, "strike": strike, "expiration": expiration}

STRIKES
  {"type": "atm"}                          the listed strike nearest the price at entry
  {"type": "atm", "strikes": 1}            one listed strike above it (-1 below): "one strike out of the money" is +1 for a call, -1 for a put
  {"type": "atm", "points": -2}            $2 below the at-the-money strike: "$2 in the money" for a call
  {"type": "delta", "delta": 0.20}         the 20-delta option, written positive for puts too
  {"type": "percent_otm", "percent": 1}    1% out of the money (above the price for a call, below for a put); negative = in the money
  {"type": "from_leg", "leg": "short_put", "points": -5}    $5 below that leg's strike: spread widths and wings; 0 = the same strike
  {"type": "fixed", "strike": 450}         {"type": "premium", "dollars": 1.5}  (the option costing nearest $1.50)

EXPIRATIONS (exactly one of days, sessions, weekday, date)
  {"days": 0}                              expiring the same day (0DTE)
  {"days": 30}                             30 calendar days out; above 7 days the nearest expiration is used
  {"sessions": 1}                          the next trading session's expiration
  {"weekday": "fri"}                       that week's Friday; {"weekday": "fri", "weeks_ahead": 1} next week's
  {"date": "2025-06-20"}
  "pick": what to do when nothing expires exactly then: "exact" (no trade that day, counted), "nearest", "at_least" (the
  first after), "at_most" (the last before). Left out: "nearest" for days above 7, else "exact". "The expiration closest to
  7 days" is {"days": 7, "pick": "nearest"}.

ENTRY
  "at": ["10:00"], ["close"], or several times ["10:30", "12:00"]: each is its own entry. Options have no recorded price at
       09:30 itself: "at the open" is ["open+1"] (09:31, the first recorded prices), said in "assumptions".
  "trigger": {"event": reaches, "from": "09:45", "to": "11:00"} instead of "at": enter when it first happens (at the end of
       that minute). The level must be known when the window starts.
  "where": conditions as in a study, all known at the moment of entry. "entry" is the moment of entry: with several entry
       times, {"type": "price", "at": "entry"} is the price at each one; "entry-5" is five minutes before it.
  "max_open": how many positions may be open at once. REQUIRED whenever they can overlap: several entry times, a hold past
       the next entry, alternatives. Entries over it are skipped and counted.
  Alternatives: "positions": [{"label": "calls", "legs": [...], "when": [conditions]}, {"label": "puts", ...}] (no top-level legs).

EXITS (whichever comes first closes the whole position; exactly one of time, after_minutes, hold_to_expiration)
  "profit_target" / "stop_loss": {"percent": 50} | {"multiple": 2} | {"dollars": 100}. Left out = none.
     SOLD for a credit: "take it off at half the credit" is profit_target percent 50; "stop if it costs 2x (double) the credit
     to buy back", "stop at 2x" is stop_loss multiple 2; "a loss of 200%", "lose twice the credit" is stop_loss percent 200;
     "buy back when it is worth 20% of the credit" is profit_target percent 80.
     A bare "200% stop" on a SOLD position (no "loss of", no "x") is read two ways: buy back at 200% of the credit (multiple
     2), or at a LOSS of 200% of it (percent 200, a buy-back at 3x). Ask which is meant.
     BOUGHT: "+50%" is profit_target percent 50; "sell at a double" is multiple 2; "-25%" is stop_loss percent 25.
  "underlying_up" / "underlying_down": close when the underlying rises / falls this many percent from entry.
     "A 0.6% move either way" sets both.
  "time": "11:00" closes at that time on the entry day; with "sessions_later": 1 on the next session; with
     "on_expiration_day": true on the day the nearest leg expires.
  "after_minutes": 20, in the same session.
  "hold_to_expiration": true, settled at the official close ("let it expire"). "Sell at the close": "time": "close" (a leg
     expiring that day settles so, no costs; others sell at the last recorded price).

SIZE
  {"type": "contracts", "value": 2}        a fixed number of units of the position
  {"type": "risk_percent", "value": 5}     units whose maximum loss fits 5% of the account (risk_dollars: in dollars). Needs every
       sold option covered and one expiration. "basis": "stop_loss" only when the user says the risk is the loss at the stop.
  {"type": "premium_dollars", "value": 500}  as many units as $500 buys, for bought positions (premium_percent: of the account)
  "at_least_one": true when the user says to trade one even if the budget is smaller.
  account: "capital" the starting amount; "reinvest": false for "no compounding"; "daily_loss_limit": dollars lost in a
  session after which no new entry is made (only CLOSED trades count: say so in assumptions).

PRICES. Option prices: one-minute TRADES of the expirations describe_data lists; end-of-day quotes (at
the close) of any expiration. <<STORED NOW>>
"auto": trades where the plan's expirations are stored (no trade on a session without; none: refused); all at
"close": quotes if trades hold them on under half the period's sessions, quotes on more
(entry conditions aside; rare entries can name "prices"). A test before
the first stored date, an instrument without that kind of price, or fills at the bid, the ask or the mid cannot be tested: say so.
"modeled" only when the user asks for an estimate. "early_close":
"skip_day" or "exit_at_close" only when the user says what to do on 13:00 closes.

WHAT A RESULT HOLDS. Trades, win rate, net and average profit after costs with a 95% interval and p-value, drawdown, the
largest possible loss, the average cash to open and to close a unit ("average debit", "average payout"), exit reasons, what
100 shares simply held did ("against holding the shares"), each alternative's figures, why entries were skipped. "Show the
losers": `get_trades` (which: "losers"). "What do the losing days have in common": a study with `dates` from the result.
Compare two runs with `compare_results`.

RULES. Every number the user gave goes into the plan exactly. Unsaid parts are filled in and listed in `assumptions` (no
expiration said for a position closed the same day: the same-day expiration). A question about the shares' own price is a
study, not a backtest. Decline what cannot be written: an exit "when 21 days are left", a condition on another
instrument, an indicator, an event calendar.

EXAMPLES
"""

_ATM_CALL_0 = {"id": "call", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}

BACKTEST_EXAMPLES: list[tuple[str, dict]] = [
    ("buy a spy 0dte call at the money every day at 9:45 and sell it at 11. 1 contract",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [_ATM_CALL_0],
      "entry": {"at": ["09:45"]}, "exits": {"time": "11:00"}}),
    ("SPY put credit spread every morning at the open, short leg around 20 delta, 5 wide, expires same day, let it expire. 10k account, risk 5% per trade.",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [{"id": "short_put", "side": "sell", "right": "put", "strike": {"type": "delta", "delta": 0.2}, "expiration": {"days": 0}},
               {"id": "long_put", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "short_put", "points": -5}, "expiration": {"days": 0}}],
      "entry": {"at": ["open+1"]}, "exits": {"hold_to_expiration": True},
      "size": {"type": "risk_percent", "value": 5}, "account": {"capital": 10000},
      "assumptions": ["at the open: 09:31, the first recorded option prices"]}),
    ("0dte spy iron condor at 10:00, shorts at 12 delta, wings 5 wide. take it off at 50% of the credit, stop out if it costs double the credit to buy back, otherwise let it expire. 2 lots  (why: \"costs double the credit\" is the price, multiple 2)",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [{"id": "short_put", "side": "sell", "right": "put", "strike": {"type": "delta", "delta": 0.12}, "expiration": {"days": 0}},
               {"id": "long_put", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "short_put", "points": -5}, "expiration": {"days": 0}},
               {"id": "short_call", "side": "sell", "right": "call", "strike": {"type": "delta", "delta": 0.12}, "expiration": {"days": 0}},
               {"id": "long_call", "side": "buy", "right": "call", "strike": {"type": "from_leg", "leg": "short_call", "points": 5}, "expiration": {"days": 0}}],
      "entry": {"at": ["10:00"]},
      "exits": {"profit_target": {"percent": 50}, "stop_loss": {"multiple": 2}, "hold_to_expiration": True},
      "size": {"type": "contracts", "value": 2}}),
    ("Buy a same-day SPY call butterfly at noon, centred at the money, wings $5 away, and hold it to expiration.",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [{"id": "body", "side": "sell", "right": "call", "quantity": 2, "strike": {"type": "atm"}, "expiration": {"days": 0}},
               {"id": "lower", "side": "buy", "right": "call", "strike": {"type": "from_leg", "leg": "body", "points": -5}, "expiration": {"days": 0}},
               {"id": "upper", "side": "buy", "right": "call", "strike": {"type": "from_leg", "leg": "body", "points": 5}, "expiration": {"days": 0}}],
      "entry": {"at": ["12:00"]}, "exits": {"hold_to_expiration": True}}),
    ("long the atm spy 0dte straddle right at the open. dump it on a .6% move either way, otherwise out at 0900 pt. 2 lots",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [{"id": "call", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}},
               {"id": "put", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "call", "points": 0}, "expiration": {"days": 0}}],
      "entry": {"at": ["open+1"]},
      "exits": {"underlying_up": 0.6, "underlying_down": 0.6, "time": {"clock": "09:00", "zone": "America/Los_Angeles"}},
      "size": {"type": "contracts", "value": 2}, "assumptions": ["at the open: 09:31"]}),
    ("spy gaps up at least .3%: buy a 0dte put one strike out of the money right at the open, sell at +50% or at 10:30, whichever first. 2 contracts",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [{"id": "put", "side": "buy", "right": "put", "strike": {"type": "atm", "strikes": -1}, "expiration": {"days": 0}}],
      "entry": {"at": ["open+1"], "where": [{"type": "compare", "left": "gap_percent", "op": ">=", "right": 0.3}]},
      "exits": {"profit_target": {"percent": 50}, "time": "10:30"},
      "size": {"type": "contracts", "value": 2}, "assumptions": ["at the open: 09:31"]}),
    ("SPY at 9:35: if the first five minutes were down, buy the 0dte put one strike out of the money with $500 of premium. Out at 11:00 no matter what. Only when the VIX is over 18.",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [{"id": "put", "side": "buy", "right": "put", "strike": {"type": "atm", "strikes": -1}, "expiration": {"days": 0}}],
      "entry": {"at": ["09:35"], "where": [{"type": "compare", "left": {"type": "price", "at": "09:35"}, "op": "<", "right": "open"},
                                           {"type": "compare", "left": "vix", "op": ">", "right": 18}]},
      "exits": {"time": "11:00"}, "size": {"type": "premium_dollars", "value": 500},
      "assumptions": ["the VIX: its previous close (the VIX during the day is not stored)"]}),
    ("buy the spy 0dte atm call the first time spy trades 0.3% above the open between 9:45 and 11, out at +40%, -25% or noon  (why: an entry on an event is a trigger)",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [_ATM_CALL_0],
      "entry": {"trigger": {"event": {"type": "reaches", "level": {"type": "level", "base": "open", "percent": 0.3}, "side": "at_or_above"}, "from": "09:45", "to": "11:00"}},
      "exits": {"profit_target": {"percent": 40}, "stop_loss": {"percent": 25}, "time": "12:00"}}),
    ("30k account: at 10:30, noon and 1:30, whenever SPY is above VWAP at that time, sell a same-day put spread, short 20 delta, long 5 under, let it expire. Risk 3% each, done for the day after $1,500 of losses, no compounding.  (why: \"entry\" checks VWAP at each entry time; several times need max_open)",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [{"id": "short_put", "side": "sell", "right": "put", "strike": {"type": "delta", "delta": 0.2}, "expiration": {"days": 0}},
               {"id": "long_put", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "short_put", "points": -5}, "expiration": {"days": 0}}],
      "entry": {"at": ["10:30", "12:00", "13:30"], "max_open": 3,
                "where": [{"type": "compare", "left": {"type": "price", "at": "entry"}, "op": ">", "right": {"type": "vwap", "at": "entry"}}]},
      "exits": {"hold_to_expiration": True},
      "size": {"type": "risk_percent", "value": 3}, "account": {"capital": 30000, "reinvest": False, "daily_loss_limit": 1500},
      "assumptions": ["the daily loss limit counts the trades closed that session"]}),
    ("SPY gaps down 0.4% or more: buy same-day calls at 9:45, $2 in the money. Gaps up that much: buy the puts instead. Out at +30% or 11:00.",
     {"kind": "backtest", "symbol": "SPY",
      "positions": [{"label": "calls after a gap down", "when": [{"type": "compare", "left": "gap_percent", "op": "<=", "right": -0.4}],
                     "legs": [{"id": "call", "side": "buy", "right": "call", "strike": {"type": "atm", "points": -2}, "expiration": {"days": 0}}]},
                    {"label": "puts after a gap up", "when": [{"type": "compare", "left": "gap_percent", "op": ">=", "right": 0.4}],
                     "legs": [{"id": "put", "side": "buy", "right": "put", "strike": {"type": "atm", "points": 2}, "expiration": {"days": 0}}]}],
      "entry": {"at": ["09:45"], "max_open": 1},
      "exits": {"profit_target": {"percent": 30}, "time": "11:00"}}),
    ("mondays 0700 pt: sell a spy call credit spread expiring that friday, short 20 delta, 5 wide. hold to expiration unless spy rallies 2% from entry. risk $1k a trade",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [{"id": "short_call", "side": "sell", "right": "call", "strike": {"type": "delta", "delta": 0.2}, "expiration": {"weekday": "fri"}},
               {"id": "long_call", "side": "buy", "right": "call", "strike": {"type": "from_leg", "leg": "short_call", "points": 5}, "expiration": {"weekday": "fri"}}],
      "entry": {"at": [{"clock": "07:00", "zone": "America/Los_Angeles"}], "where": [{"type": "weekday", "days": ["mon"]}], "max_open": 1},
      "exits": {"underlying_up": 2, "hold_to_expiration": True},
      "size": {"type": "risk_dollars", "value": 1000}}),
    ("Every Monday at 10:00 sell a SPY strangle 1% out of the money each side, expiring that Friday. Stop at 2x the credit, else close it Friday at 10:00. Size it so the loss at the stop is $2,000, at least one. Assume $1 a contract and 5 cents slippage.",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [{"id": "short_call", "side": "sell", "right": "call", "strike": {"type": "percent_otm", "percent": 1}, "expiration": {"weekday": "fri"}},
               {"id": "short_put", "side": "sell", "right": "put", "strike": {"type": "percent_otm", "percent": 1}, "expiration": {"weekday": "fri"}}],
      "entry": {"at": ["10:00"], "where": [{"type": "weekday", "days": ["mon"]}], "max_open": 1},
      "exits": {"stop_loss": {"multiple": 2}, "time": "10:00", "on_expiration_day": True},
      "size": {"type": "risk_dollars", "value": 2000, "basis": "stop_loss", "at_least_one": True},
      "costs": {"commission_per_contract": 1, "slippage_percent": 0, "slippage_dollars": 0.05},
      "assumptions": ["the 5 cents of slippage replaces the standard 3%"]}),
    ("Every Tuesday at 3:00 pm sell 3 SPY puts at about 25 delta in the expiration closest to seven days away. Buy back at half their value, else hold to expiration.  (why: last week's puts can still be open at the next entry, so max_open 2)",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [{"id": "put", "side": "sell", "right": "put", "strike": {"type": "delta", "delta": 0.25}, "expiration": {"days": 7, "pick": "nearest"}}],
      "entry": {"at": ["15:00"], "where": [{"type": "weekday", "days": ["tue"]}], "max_open": 2},
      "exits": {"profit_target": {"percent": 50}, "hold_to_expiration": True},
      "size": {"type": "contracts", "value": 3}}),
    ("Buy a SPY call expiring the next trading day at 15:50 and sell it at 10:00 the next morning.",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [{"id": "call", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"sessions": 1}}],
      "entry": {"at": ["15:50"], "max_open": 1}, "exits": {"time": "10:00", "sessions_later": 1},
      "assumptions": ["at the money"]}),
    ("Covered call on SPY: own 100 shares, sell the roughly 30-delta call about 30 days out, let it expire, then sell the next one.  (why: a month out, so end-of-day quotes: enter at the close)",
     {"kind": "backtest", "symbol": "SPY", "shares": 100,
      "legs": [{"id": "call", "side": "sell", "right": "call", "strike": {"type": "delta", "delta": 0.3}, "expiration": {"days": 30}}],
      "entry": {"at": ["close"], "max_open": 1}, "exits": {"hold_to_expiration": True}, "prices": "end_of_day",
      "assumptions": ["the shares are bought with each call and sold at its expiration", "a new call is sold at the close of the first session with none open"]}),
    ("SPY call calendar: each Monday at the close sell the ~30-day ATM call and buy the ~60-day one at the same strike; close it 10 sessions later at the close.",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [{"id": "near", "side": "sell", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 30}},
               {"id": "far", "side": "buy", "right": "call", "strike": {"type": "from_leg", "leg": "near", "points": 0}, "expiration": {"days": 60}}],
      "entry": {"at": ["close"], "where": [{"type": "weekday", "days": ["mon"]}], "max_open": 2},
      "exits": {"time": "close", "sessions_later": 10}}),
    ("scalp idea: spy 0dte atm puts at 10:00 and 11:00, only if spy is under vwap at that moment; out at +25%, -15% or after 20 minutes. $2k of premium each.",
     {"kind": "backtest", "symbol": "SPY",
      "legs": [{"id": "put", "side": "buy", "right": "put", "strike": {"type": "atm"}, "expiration": {"days": 0}}],
      "entry": {"at": ["10:00", "11:00"], "max_open": 2,
                "where": [{"type": "compare", "left": {"type": "price", "at": "entry"}, "op": "<", "right": {"type": "vwap", "at": "entry"}}]},
      "exits": {"profit_target": {"percent": 25}, "stop_loss": {"percent": 15}, "after_minutes": 20},
      "size": {"type": "premium_dollars", "value": 2000}}),
]

EXAMPLES: list[tuple[str, dict]] = STUDY_EXAMPLES + BACKTEST_EXAMPLES


def _examples(examples: list[tuple[str, dict]]) -> str:
    return "\n".join(f"Q: {q}\n{json.dumps(plan, separators=(', ', ': '))}\n" for q, plan in examples)


def study_guide() -> str:
    return STUDY_GUIDE + "\n" + _examples(STUDY_EXAMPLES)


STORED_MARK = "<<STORED NOW>>"


def backtest_guide(stored: str | None = None) -> str:
    """`stored`: which option prices the store holds, for which instrument and dates, written by the toolkit from the store
    itself. A guide that named them in fixed words said "SPY only" on a store that had QQQ and IWM as well."""
    now = f"STORED NOW: {stored}" if stored else "Which instrument has which, and from when: `describe_data`."
    return BACKTEST_GUIDE.replace(STORED_MARK, now) + "\n" + _examples(BACKTEST_EXAMPLES)


ACCOUNT_GUIDE = """\
ACCOUNT RULES (account_simulate, account_pass_rate, account_monte_carlo). Simulated accounts only: nothing here reaches a broker.
Order of work: run the strategy as a backtest first (run_backtest; options or futures), then pass its `result_id` with `rules`.
The rules are the USER'S OWN numbers. No firm's rules are built in and none may be assumed from a firm's name: if the user names a
firm without the numbers, ask for them (balance, target, drawdown and its kind, daily limit), and keep `source`/`checked_on`.

"rules" (one JSON object; only starting_balance is required):
  "name", "source", "checked_on" (YYYY-MM-DD)      the user's label and where they read the rules (kept, never fetched)
  "starting_balance": 50000
  "profit_target": 3000                              passes on the closed balance once every condition holds (an evaluation)
  "drawdown": {"kind": "static" | "trailing_end_of_day" | "trailing_intraday", "amount": 2000, "stops_rising_at": 100}
       static: start minus amount, never moves. trailing_end_of_day: highest closing balance of a finished day minus amount.
       trailing_intraday: highest equity ever, unrealised included, minus amount. stops_rising_at: the threshold locks at
       start + this (0 = locks at the start). The account ends the moment equity touches the threshold, or reaches $0 (rule
       no_money) whatever the rules say.
  "daily_loss_limit": {"amount": 1000, "on_breach": "stop_for_day" | "fail"}   on_breach has no default: ask
  "position_limit": {"contracts": 5, "over_limit": "reject_trade" | "fail"}
  "consistency": {"max_day_percent": 50}            no day may hold more than this share of the profit at passing (needs a target)
  "min_trading_days": 5, "max_trading_days": 60, "max_calendar_days": 90   trading days are days with a trade; calendar days
       count from the day the account is opened
  "fees": {"commission_per_contract": 0, "evaluation": {"amount": 150, "billing": "one_time" | "monthly"}, "reset": 0, "activation": 0}
       commission_per_contract only for costs the trades do not already include (a backtest's pnl is after its own costs)
  "payout": {"profit_split_percent": 90, "threshold": 500, "min_trading_days_between": 5, "buffer": 2100}   funded accounts
       only, never with a profit_target

READING THE ANSWER: stored options trades carry only their worst and best unrealised values (mae/mfe), so rules on unrealised
equity are given as a conservative and an optimistic reading; an account is decided only when both agree and nothing unrecorded
could change it (with trades open together or held overnight the truth can lie outside both, worse or better: say `not_decided`); futures trades
carry per-bar marks.
Lead with account_pass_rate's `headline.say_first` (every start less the named still-running ones; the figures the Account rules
page shows); never quote `decided_subset` as the pass rate. Give the tool's `page` as the link to the Account rules page.
A pass rate starts an account on every day a trade was entered; starts still running when the data ended are censored and reported apart;
its interval is a block bootstrap (overlapping starts share trades). Monte Carlo is a model with stated assumptions, not a
forecast; iid_trades is refused when the trades are measurably dependent. On a short history (the futures sample) say how few
days the figures rest on. For "what if the drawdown were intraday" or "twice the size" call account_pass_rate once with
`compare_with` and quote `comparison.answer`: it follows the same start dates both ways and names the first rule that made a
difference to each one that switched. For a Monte Carlo lead with its `answer`.
"""


def guide(topic: str = "all", stored: str | None = None) -> str:
    """The guide for one topic: "study", "backtest", "all" (study and backtest), "futures" or "account"."""
    if topic == "futures":
        from strata.futures.guide import GUIDE
        return GUIDE
    if topic == "account":
        return ACCOUNT_GUIDE
    parts = []
    if topic in ("study", "all"):
        parts.append(study_guide())
    if topic in ("backtest", "all"):
        parts.append(backtest_guide(stored))
    return "\n\n".join(parts)
