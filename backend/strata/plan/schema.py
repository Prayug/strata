"""The research plan: the one authoritative description of what is to be calculated.

Everything is a small JSON object with a `type`. Nothing here is computed; `strata.plan.study` and `strata.plan.recheck`
calculate a price-history plan (twice, by different code), `strata.plan.backtest` runs an options plan on the existing
backtester, and `strata.plan.render` writes the plan out in plain English. Unknown fields are refused everywhere: a part of a
request that has no place in the plan must stop the request, never disappear from it.

Vocabulary
  session   one regular trading day of the instrument (09:30 to 16:00 New York time; 13:00 on an early close)
  day       an offset in sessions from the session being looked at: 0 that session, -1 the one before, +5 five later
  At        a moment of a session: a clock time (New York unless a zone is given), the open, the close, or minutes from either
  Value     a number worked out for a session: a price, a change, a time of day, a count
  Condition something true or false for a session (or unknown, when the data needed is not stored)
  Measure   what is reported about the sessions that meet every condition
"""
from __future__ import annotations

import re
from datetime import date
from datetime import date as _Date  # for a field that is itself named `date`
from typing import Annotated, Any, Literal, Optional, Union
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator

NY = "America/New_York"
ZONES = {  # what people and models write for a zone; anything else must be an IANA name
    "et": NY, "est": NY, "edt": NY, "eastern": NY, "new york": NY, "ny": NY, "nyc": NY, "america/new_york": NY, "us/eastern": NY,
    "ct": "America/Chicago", "cst": "America/Chicago", "cdt": "America/Chicago", "central": "America/Chicago", "chicago": "America/Chicago", "us/central": "America/Chicago",
    "mt": "America/Denver", "mst": "America/Denver", "mdt": "America/Denver", "mountain": "America/Denver", "denver": "America/Denver", "us/mountain": "America/Denver",
    "pt": "America/Los_Angeles", "pst": "America/Los_Angeles", "pdt": "America/Los_Angeles", "pacific": "America/Los_Angeles", "los angeles": "America/Los_Angeles", "us/pacific": "America/Los_Angeles",
    # "gmt" is Greenwich Mean Time, UTC+0 all year (as the IANA zone GMT), not London's clock, which is on BST in summer
    "london": "Europe/London", "uk": "Europe/London", "bst": "Europe/London", "gmt": "UTC", "utc": "UTC",
    "cet": "Europe/Berlin", "cest": "Europe/Berlin", "frankfurt": "Europe/Berlin", "paris": "Europe/Paris",
    "sgt": "Asia/Singapore", "singapore": "Asia/Singapore", "hkt": "Asia/Hong_Kong", "hong kong": "Asia/Hong_Kong",
    "jst": "Asia/Tokyo", "tokyo": "Asia/Tokyo", "ist": "Asia/Kolkata", "india": "Asia/Kolkata", "aest": "Australia/Sydney", "sydney": "Australia/Sydney",
}
SYMBOLS = ("SPY", "QQQ", "IWM")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri")
OPS = (">", ">=", "<", "<=", "==", "!=")


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ----------------------------------------------------------------------------- a moment of a session
class At(Node):
    """A moment of a session. Write "10:30" (New York time), "open", "close", or an object: {"clock": "08:30", "zone":
    "America/Chicago"} for a time said in another zone, {"anchor": "open", "minutes": 30} for 30 minutes after the open,
    {"anchor": "close", "minutes": -15} for 15 minutes before the close. Inside the entry conditions of a backtest only,
    "entry" is the moment the position is opened (each entry time in turn), and "entry-15" is 15 minutes before it."""
    clock: Optional[str] = Field(None, description='A clock time "HH:MM", 24-hour, in `zone`.')
    zone: str = Field(NY, description="The zone the clock time was said in (an IANA name such as America/Chicago). Converted to New York time for every session, daylight saving included.")
    anchor: Optional[Literal["open", "close", "entry"]] = Field(None, description="Instead of a clock time: the session's open, its close (13:00 on an early close), or, in a backtest's entry conditions, the moment of entry.")
    minutes: int = Field(0, description="With `anchor`: minutes after it; negative for before.")

    @model_validator(mode="before")
    @classmethod
    def _short(cls, v: Any) -> Any:
        if isinstance(v, str):
            s = v.strip().lower()
            if s in ("open", "close", "entry"):
                return {"anchor": s}
            m = re.fullmatch(r"(open|close|entry)\s*([+-])\s*(\d{1,3})(?:\s*m(?:in(?:ute)?s?)?)?", s)
            if m:
                return {"anchor": m.group(1), "minutes": int(m.group(3)) * (1 if m.group(2) == "+" else -1)}
            return {"clock": v.strip()}
        return v

    @field_validator("clock")
    @classmethod
    def _clock(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})(?::00)?\s*", v)
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise ValueError(f'a clock time is written "HH:MM" in 24-hour form (for example "09:45" or "15:30"), not {v!r}')
        return f"{int(m.group(1)):02d}:{m.group(2)}"

    @field_validator("zone")
    @classmethod
    def _zone(cls, v: str) -> str:
        z = ZONES.get(str(v).strip().lower(), str(v).strip())
        try:
            ZoneInfo(z)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            raise ValueError(f"unknown time zone {v!r}: use an IANA name such as America/New_York, America/Chicago, America/Los_Angeles, Europe/London or Asia/Singapore") from None
        return z

    @model_validator(mode="after")
    def _one(self) -> "At":
        if (self.clock is None) == (self.anchor is None):
            raise ValueError('a moment is either a clock time ("10:30") or an anchor ("open", "close", or {"anchor": "open", "minutes": 30}), not both and not neither')
        if self.clock is not None and self.minutes:
            raise ValueError("`minutes` belongs with `anchor`; for a clock time write the time itself")
        if self.anchor == "open" and self.minutes < 0:
            raise ValueError("prices before the open are not stored: the session starts at 09:30 New York time")
        if self.anchor == "close" and self.minutes > 0:
            raise ValueError("prices after the close are not stored: the session ends at 16:00 New York time (13:00 on an early close)")
        if self.anchor == "entry" and self.minutes > 0:
            raise ValueError("an entry condition cannot look past the moment of entry: `minutes` after \"entry\" must be 0 or negative")
        return self

    def shifted(self, minutes: int) -> "At":
        """This moment moved by a number of minutes (same zone, same anchor)."""
        if not minutes:
            return self
        if self.anchor is not None:
            return At(anchor=self.anchor, minutes=self.minutes + minutes)
        h, m = (int(x) for x in self.clock.split(":"))
        t = (h * 60 + m + minutes) % 1440
        return At(clock=f"{t // 60:02d}:{t % 60:02d}", zone=self.zone)


def _at(v: Any) -> Any:
    return v


# ----------------------------------------------------------------------------- values
class Number(Node):
    """A plain number: a percentage, a price level in dollars, a count. A bare number may be written instead."""
    type: Literal["number"] = "number"
    value: float


class SessionValue(Node):
    """One figure of a whole session. `open`: the first trade of the regular session. `close`: the official close.
    `high` / `low`: the highest and lowest regular-session prices. `volume`: shares traded. `day` picks the session:
    0 the session itself, -1 the previous one (so {"type": "close", "day": -1} is the previous close), +1 the next."""
    type: Literal["open", "high", "low", "close", "volume"]
    day: int = Field(0, ge=-260, le=260, description="Sessions from the session being looked at: 0 itself, -1 the previous session, +5 five sessions later.")


class Price(Node):
    """The price at a moment of a session: the last traded price at that time (the close of the last one-minute bar that
    ended by then). At the open it is the session's open; at or after the close it is the official close."""
    type: Literal["price"] = "price"
    at: At
    day: int = Field(0, ge=-260, le=260)


class Extreme(Node):
    """The highest or the lowest price traded between two moments of a session (`from` included, `to` excluded; to the
    close when `to` is the close). With from "open" and to "close" it is the session's high or low."""
    type: Literal["highest", "lowest"]
    from_: At = Field(alias="from")
    to: At
    day: int = Field(0, ge=-260, le=260)
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Vwap(Node):
    """The session's volume-weighted average price from the open up to a moment (each one-minute bar's typical price,
    (high + low + close) / 3, weighted by its volume)."""
    type: Literal["vwap"] = "vwap"
    at: At
    day: int = Field(0, ge=-260, le=260)


class WindowVolume(Node):
    """Shares traded between two moments of a session, from the one-minute bars (`from` included, `to` excluded)."""
    type: Literal["volume_between"] = "volume_between"
    from_: At = Field(alias="from")
    to: At
    day: int = Field(0, ge=-260, le=260)
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Change(Node):
    """How far one value is from another: percent = (to / from - 1) x 100, points = to - from. The change from the
    previous close to the open is the gap; from the open to the close, the session's move; from the previous close to the
    close, the day's change."""
    type: Literal["change"] = "change"
    from_: "Value" = Field(alias="from")
    to: "Value"
    unit: Literal["percent", "points"] = "percent"
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Level(Node):
    """A price level set off from another price: `percent` above it (negative: below), or `points` (dollars) above it.
    {"type": "level", "base": {"type": "open"}, "percent": 1} is 1% above the open."""
    type: Literal["level"] = "level"
    base: "Value"
    percent: Optional[float] = None
    points: Optional[float] = None

    @model_validator(mode="after")
    def _one(self) -> "Level":
        if (self.percent is None) == (self.points is None):
            raise ValueError("a level gives either `percent` or `points` from its base, not both and not neither")
        return self


class Math(Node):
    """Arithmetic on values. `abs` and `negate` take one value; `subtract` and `divide` take two (first minus second,
    first over second); `add`, `multiply`, `min` and `max` take two or more."""
    type: Literal["math"] = "math"
    op: Literal["add", "subtract", "multiply", "divide", "abs", "negate", "min", "max"]
    of: list["Value"] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def _arity(self) -> "Math":
        n = len(self.of)
        need = {"abs": (1, 1), "negate": (1, 1), "subtract": (2, 2), "divide": (2, 2)}.get(self.op, (2, 8))
        if not need[0] <= n <= need[1]:
            raise ValueError(f"`{self.op}` takes {need[0] if need[0] == need[1] else 'two or more'} value{'s' if need[1] > 1 else ''}, not {n}")
        return self


class Vix(Node):
    """The VIX index on one of the instrument's sessions, from its daily record. `day` -1 (the default) is the VIX's close
    on the previous session: what was known before the open. `day` 0 with `field` "close" is only known after that day's
    close. Intraday VIX history is not stored."""
    type: Literal["vix"] = "vix"
    field: Literal["close", "open", "high", "low"] = "close"
    day: int = Field(-1, ge=-260, le=260)


class Clock(Node):
    """A moment as a time of day, for comparing with `time_of` or `first_time` ("the low was made before 10:30")."""
    type: Literal["clock"] = "clock"
    at: At


class TimeOf(Node):
    """The time of day at which the highest (or lowest) price between two moments was traded: the start of the first
    one-minute bar that reached it."""
    type: Literal["time_of"] = "time_of"
    what: Literal["high", "low"]
    from_: At = Field(default_factory=lambda: At(anchor="open"), alias="from")
    to: At = Field(default_factory=lambda: At(anchor="close"))
    day: int = Field(0, ge=-260, le=260)
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Reaches(Node):
    """Something that happens at a minute of a session: the price trades at or through a level. `side` "at_or_above": a
    one-minute bar's high is at or above the level; "above": strictly above; "at_or_below" and "below": the same with
    the bar's low. The level is worked out once per session (it may use the open, an earlier session, or the price at a
    time before the window starts)."""
    type: Literal["reaches"] = "reaches"
    level: "Value"
    side: Literal["at_or_above", "above", "at_or_below", "below"]


class FirstTime(Node):
    """The time of day at which something first happens between two moments of a session. It has no value on a session
    where it never happens; to ask WHETHER it happens use the condition `touches`, and for which of two things happens
    first use the condition `before` or the measure `race`."""
    type: Literal["first_time"] = "first_time"
    event: Reaches
    from_: At = Field(default_factory=lambda: At(anchor="open"), alias="from")
    to: At = Field(default_factory=lambda: At(anchor="close"))
    day: int = Field(0, ge=-260, le=260)
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Streak(Node):
    """How many sessions in a row a condition has held, counting back from the session `ending_day` sessions away (-1: up
    to and including the previous session; 0: including the session itself). 0 when it does not hold on that session.
    The condition is looked at afresh on each of those sessions: inside it, `day` 0 is the session being counted."""
    type: Literal["streak"] = "streak"
    of: "Condition"
    ending_day: int = Field(-1, ge=-260, le=260)


class Rolling(Node):
    """A statistic of a value over the `sessions` sessions ending `ending_day` sessions away (-1: ending with the previous
    session; 0: including the session itself): its mean (a moving average), highest, lowest, sum, median or standard
    deviation. Inside `value`, `day` 0 is each of those sessions in turn."""
    type: Literal["rolling"] = "rolling"
    stat: Literal["mean", "max", "min", "sum", "median", "std"]
    value: "Value"
    sessions: int = Field(ge=2, le=400)
    ending_day: int = Field(-1, ge=-260, le=260)


class Calendar(Node):
    """A calendar fact about a session: weekday (1 Monday to 5 Friday), month (1 to 12), year, day_of_month, quarter
    (1 to 4), or the session's place in its month (trading_day_of_month: 1 for the first session of the month;
    trading_days_left_in_month: 0 for the last), counted on the exchange calendar, so a month still in progress counts
    the sessions still to come."""
    type: Literal["calendar"] = "calendar"
    field: Literal["weekday", "month", "year", "day_of_month", "quarter", "trading_day_of_month", "trading_days_left_in_month"]
    day: int = Field(0, ge=-260, le=260)


class PeriodClose(Node):
    """The close of the last session of a calendar week, month, quarter or year. `offset` -1 is the period before the one
    the session is in (so with unit "month" it is last month's final close), 0 the session's own period (its final close,
    known only once the period has ended), +1 the next. No value for a period that has not ended in the stored history.
    A whole month's change, looked at on the month's last session: change from period_close month -1 to close."""
    type: Literal["period_close"] = "period_close"
    unit: Literal["week", "month", "quarter", "year"]
    offset: int = Field(-1, ge=-60, le=60)


NAMED = {  # shorthands a value may be written as; each stands for exactly the object beside it
    "open": {"type": "open"}, "high": {"type": "high"}, "low": {"type": "low"}, "close": {"type": "close"}, "volume": {"type": "volume"},
    "prev_open": {"type": "open", "day": -1}, "prev_high": {"type": "high", "day": -1}, "prev_low": {"type": "low", "day": -1},
    "prev_close": {"type": "close", "day": -1}, "prev_volume": {"type": "volume", "day": -1},
    "next_open": {"type": "open", "day": 1}, "next_close": {"type": "close", "day": 1},
    "gap_percent": {"type": "change", "from": {"type": "close", "day": -1}, "to": {"type": "open"}},
    "day_change_percent": {"type": "change", "from": {"type": "close", "day": -1}, "to": {"type": "close"}},
    "open_to_close_percent": {"type": "change", "from": {"type": "open"}, "to": {"type": "close"}},
    "prev_day_change_percent": {"type": "change", "from": {"type": "close", "day": -2}, "to": {"type": "close", "day": -1}},
    "vix": {"type": "vix"},
}


def _value(v: Any) -> Any:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return {"type": "number", "value": float(v)}
    if isinstance(v, str):
        s = v.strip()
        if s.lower() in NAMED:
            return NAMED[s.lower()]
        if re.fullmatch(r"[+-]?\d+(?:\.\d+)?%?", s):
            return {"type": "number", "value": float(s.rstrip("%"))}
        if re.fullmatch(r"\d{1,2}:\d{2}", s):
            return {"type": "price", "at": s}
        raise ValueError(f"{v!r} is not a value: write an object with a `type`, a number, or one of {', '.join(sorted(NAMED))}")
    return v


Value = Annotated[
    Annotated[Union[Number, SessionValue, Price, Extreme, Vwap, WindowVolume, Change, Level, Math, Vix, Clock, TimeOf, FirstTime, Streak, Rolling, Calendar, PeriodClose], Field(discriminator="type")],
    BeforeValidator(_value),
]


# ----------------------------------------------------------------------------- conditions
class Compare(Node):
    """One value against another: left op right, with op one of > >= < <= == !=. Both sides are compared after rounding to
    6 decimal places (stored prices are held to 4), so 100.004 is above 100."""
    type: Literal["compare"] = "compare"
    left: Value
    op: Literal[">", ">=", "<", "<=", "==", "!="]
    right: Value


class Between(Node):
    """A value inside a range, both ends included."""
    type: Literal["between"] = "between"
    value: Value
    low: Value
    high: Value


class All(Node):
    """Every one of several conditions."""
    type: Literal["all"] = "all"
    of: list["Condition"] = Field(min_length=1, max_length=12)


class AnyOf(Node):
    """At least one of several conditions."""
    type: Literal["any"] = "any"
    of: list["Condition"] = Field(min_length=1, max_length=12)


class Not(Node):
    """The opposite of a condition."""
    type: Literal["not"] = "not"
    of: "Condition"


class Weekday(Node):
    """The session falls on one of these weekdays."""
    type: Literal["weekday"] = "weekday"
    days: list[Literal["mon", "tue", "wed", "thu", "fri"]] = Field(min_length=1, max_length=5)
    day: int = Field(0, ge=-260, le=260)

    @field_validator("days", mode="before")
    @classmethod
    def _days(cls, v: Any) -> Any:
        if isinstance(v, str):
            v = [v]
        return [str(x).strip().lower()[:3] for x in v] if isinstance(v, list) else v


class Month(Node):
    """The session falls in one of these months (1 January to 12 December)."""
    type: Literal["month"] = "month"
    months: list[int] = Field(min_length=1, max_length=12)
    day: int = Field(0, ge=-260, le=260)

    @field_validator("months")
    @classmethod
    def _months(cls, v: list[int]) -> list[int]:
        if any(m < 1 or m > 12 for m in v):
            raise ValueError("months are numbered 1 (January) to 12 (December)")
        return v


class OnDay(Node):
    """A condition as it was on another session: `day` -1 the previous session, -2 the one before, +1 the next. Inside it,
    `day` 0 is that session. {"type": "on_day", "day": -1, "condition": X} reads "X held on the previous session"."""
    type: Literal["on_day"] = "on_day"
    day: int = Field(ge=-260, le=260)
    condition: "Condition"


class Touches(Node):
    """Between two moments of a session the price trades at or through a level: `side` "above" (strictly above it),
    "at_or_above" (reaches it from below), "below", "at_or_below". From the one-minute bars' highs and lows."""
    type: Literal["touches"] = "touches"
    level: Value
    side: Literal["at_or_above", "above", "at_or_below", "below"]
    from_: At = Field(default_factory=lambda: At(anchor="open"), alias="from")
    to: At = Field(default_factory=lambda: At(anchor="close"))
    day: int = Field(0, ge=-260, le=260)
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Before(Node):
    """Of two things that can happen between two moments of a session, `first` happens, and `second` has not happened in
    an earlier minute. When both happen in the same one-minute bar their order is unknown: the condition is then neither
    true nor false, and those sessions are counted apart."""
    type: Literal["before"] = "before"
    first: Reaches
    second: Reaches
    from_: At = Field(default_factory=lambda: At(anchor="open"), alias="from")
    to: At = Field(default_factory=lambda: At(anchor="close"))
    day: int = Field(0, ge=-260, le=260)
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Dates(Node):
    """The session is one of a given list of dates (`day` -1: the previous session is). For dates the user names, or the
    sessions of an earlier result: instead of `dates`, give `from_result` (a result id) and `which` ("all", "hits",
    "misses", "a_first", "b_first", "neither" for a study; "all", "winners", "losers" for a backtest's entry dates) and the
    dates are filled in from that result before anything is calculated."""
    type: Literal["dates"] = "dates"
    dates: list[date] = Field(min_length=1, max_length=10000)
    day: int = Field(0, ge=-260, le=260)
    label: str = Field("", max_length=120, description="What these dates are, in a few words, for the reading (for example \"the losing trades of the 10:00 call test\").")

    @field_validator("dates")
    @classmethod
    def _sorted(cls, v: list[date]) -> list[date]:
        return sorted(set(v))


Condition = Annotated[Union[Compare, Between, All, AnyOf, Not, Weekday, Month, OnDay, Touches, Before, Dates], Field(discriminator="type")]


# ----------------------------------------------------------------------------- what is measured
class Frequency(Node):
    """How often something is true on the sessions that meet the conditions: a count out of a count, and the percentage.
    This is the answer to "how often", "what are the odds", "what share of days"."""
    type: Literal["frequency"] = "frequency"
    outcome: Condition


class Statistics(Node):
    """The size of something on the sessions that meet the conditions: its average, median, spread, percentiles, largest
    and smallest, and how often it is above zero. This is the answer to "how far", "how much on average", "the typical
    move", "the distribution". For the size of a move regardless of direction, wrap the value in math `abs`."""
    type: Literal["statistics"] = "statistics"
    value: Value
    percentiles: list[float] = Field(default_factory=lambda: [10, 25, 75, 90], max_length=12)
    # V13 (users r2, A1): the unit of a value the plan has scaled ("bp" for a percent change times 100, "$ per $10,000"), printed
    # after every figure of the measure. A percent change that is multiplied or divided by a constant is no longer a percent.
    unit: str | None = Field(default=None, description="The unit of a scaled value, at most 16 characters: \"bp\" for a percent "
                             "change times 100, \"$ per $10,000\". Set it whenever the value multiplies or divides a percent change "
                             "by a constant; never \"%\".")

    @field_validator("percentiles")
    @classmethod
    def _pct(cls, v: list[float]) -> list[float]:
        if any(p <= 0 or p >= 100 for p in v):
            raise ValueError("percentiles lie strictly between 0 and 100")
        return sorted(set(v))

    @field_validator("unit")
    @classmethod
    def _unit(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = " ".join(str(v).split())
        if not v or len(v) > 16:
            raise ValueError("`unit` is a short label of 1 to 16 characters, such as \"bp\" or \"$ per $10,000\"")
        if "%" in v or "percent" in v.lower() or not v.isprintable():
            raise ValueError("`unit` names the unit of a scaled value (\"bp\", \"$ per $10,000\"); a percent change that is not "
                             "scaled needs no unit, and a scaled one is not a percent")
        return v


class TimeDistribution(Node):
    """When in the session something happens: the share of sessions in each part of the day. `value` is a time of day
    (`time_of` the high or low, or `first_time` something happens)."""
    type: Literal["time_distribution"] = "time_distribution"
    value: Value
    bucket_minutes: Literal[5, 10, 15, 30, 60] = 30


class Path(Node):
    """The typical path of the price between two moments of a session, as a percentage change from a starting value
    (by default the price at `from`): the average, the median and the middle half at every step."""
    type: Literal["path"] = "path"
    from_: At = Field(default_factory=lambda: At(anchor="open"), alias="from")
    to: At = Field(default_factory=lambda: At(anchor="close"))
    relative_to: Optional[Value] = None
    step_minutes: Literal[1, 5, 10, 15, 30] = 5
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Race(Node):
    """Which of two things happens first between two moments of a session: counts of `a` first, `b` first, both in the same
    minute (order unknown) and neither. This is the answer to "does it hit +1% before -0.5%"."""
    type: Literal["race"] = "race"
    a: Reaches
    b: Reaches
    from_: At = Field(default_factory=lambda: At(anchor="open"), alias="from")
    to: At = Field(default_factory=lambda: At(anchor="close"))
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Column(Node):
    label: str = Field(min_length=1, max_length=60)
    value: Value


class Rows(Node):
    """The sessions themselves: one row per session that meets the conditions, with the date and the values asked for.
    This is the answer to "list the days", "show me those sessions"."""
    type: Literal["rows"] = "rows"
    columns: list[Column] = Field(default_factory=list, max_length=8)
    order: Literal["date", "date_desc", "first_column", "first_column_desc"] = "date"
    limit: int = Field(200, ge=1, le=10000)


class Count(Node):
    """How many sessions meet the conditions, and what share of all the sessions in the period that is."""
    type: Literal["count"] = "count"


Measure = Annotated[Union[Frequency, Statistics, TimeDistribution, Path, Race, Rows, Count], Field(discriminator="type")]


# ----------------------------------------------------------------------------- a price-history study
class Period(Node):
    """First and last date, both included. Leave either out for "as far as the stored history goes"."""
    start: Optional[date] = None
    end: Optional[date] = None

    @model_validator(mode="after")
    def _order(self) -> "Period":
        if self.start and self.end and self.start > self.end:
            raise ValueError(f"the period ends ({self.end}) before it starts ({self.start})")
        return self


class Buckets(Node):
    """Groups made by cutting a value at these edges: below the first, between each pair, at or above the last."""
    type: Literal["buckets"] = "buckets"
    value: Value
    edges: list[float] = Field(min_length=1, max_length=12)

    @field_validator("edges")
    @classmethod
    def _edges(cls, v: list[float]) -> list[float]:
        if sorted(set(v)) != list(v):
            raise ValueError("bucket edges are written in increasing order, without repeats")
        return v


class GroupBy(Node):
    """The same measurement for each weekday, month, quarter or year."""
    type: Literal["weekday", "month", "quarter", "year"]


class Group(Node):
    """One of the groups in a comparison: its own extra conditions (on top of the study's), optionally its own period
    and its own measurement. Each group is calculated separately and reported separately."""
    label: str = Field(min_length=1, max_length=60)
    where: list[Condition] = Field(default_factory=list, max_length=12)
    period: Optional[Period] = None
    measure: Optional[Measure] = None


class Study(Node):
    """A question about what the price did: on which sessions (`where`: every condition must hold), what is reported about
    them (`measure`), optionally split by a calendar unit or a value (`split_by`), or as two or more groups side by side
    (`groups`). One instrument; the VIX only inside conditions."""
    kind: Literal["study"] = "study"
    symbol: str = Field(min_length=1, max_length=8, pattern=r"^[A-Z][A-Z0-9.]*$", description="The instrument's ticker, one of those `describe_data` lists (SPY, QQQ, IWM).")
    period: Period = Field(default_factory=Period)
    where: list[Condition] = Field(default_factory=list, max_length=12)
    measure: Measure
    more_measures: list[Measure] = Field(default_factory=list, max_length=3, description="Further things measured on the same sessions (for example how often, and also how much on average). `measure` may also simply be written as a list.")
    split_by: Optional[Annotated[Union[GroupBy, Buckets], Field(discriminator="type")]] = None
    groups: list[Group] = Field(default_factory=list, max_length=14)
    assumptions: list[str] = Field(default_factory=list, max_length=8, description="What the request left open and how it was filled in, in plain words, for the user to see (for example: 'no period given: the whole stored history').")

    @field_validator("symbol", mode="before")
    @classmethod
    def _sym(cls, v: Any) -> Any:
        return v.strip().upper() if isinstance(v, str) else v

    @model_validator(mode="before")
    @classmethod
    def _measures(cls, v: Any) -> Any:
        if isinstance(v, dict) and isinstance(v.get("measure"), list) and v["measure"]:
            if v.get("more_measures"):
                raise ValueError("write the measures either as a list in `measure` or as `measure` plus `more_measures`, not both")
            return {**v, "measure": v["measure"][0], "more_measures": v["measure"][1:]}
        return v

    def measures(self) -> list:
        return [self.measure, *self.more_measures]

    @model_validator(mode="after")
    def _shape(self) -> "Study":
        if self.more_measures and any(g.measure is not None for g in self.groups):
            raise ValueError("with several measures every group is measured the same way: leave the groups' own `measure` out, or run one plan per measure")
        if self.split_by is not None and self.groups:
            raise ValueError("a study is either split by a unit (`split_by`) or compared between named groups (`groups`), not both")
        if len(self.groups) == 1:
            raise ValueError("a comparison needs at least two groups; for one set of sessions put the conditions in `where`")
        labels = [g.label.strip().lower() for g in self.groups]
        if len(set(labels)) != len(labels):
            raise ValueError("every group in a comparison needs its own label")
        return self



# ----------------------------------------------------------------------------- an options trade, tested on history
class AtmStrike(Node):
    """The listed strike nearest the underlying's price at the entry, optionally moved by dollars (`points`: +5 is five
    dollars above it, -5 five below) or by listed strikes (`strikes`: +2 is two strikes above)."""
    type: Literal["atm"] = "atm"
    points: float = 0.0
    strikes: int = 0

    @model_validator(mode="after")
    def _one(self) -> "AtmStrike":
        if self.points and self.strikes:
            raise ValueError("move the at-the-money strike by `points` (dollars) or by `strikes` (listed strikes), not both")
        return self


class DeltaStrike(Node):
    """The strike whose option has the delta nearest to this (0.30, or 30, is a 30-delta option; always given as a positive
    number, for puts too)."""
    type: Literal["delta"] = "delta"
    delta: float = Field(gt=0, le=100)

    @field_validator("delta")
    @classmethod
    def _unit(cls, v: float) -> float:
        v = v / 100.0 if v > 1 else v
        if not 0.01 <= v <= 0.99:
            raise ValueError("a delta lies between 0.01 and 0.99 (or 1 and 99 when written as a whole number)")
        return round(v, 4)


class OtmStrike(Node):
    """The strike nearest to `percent` out of the money: that far ABOVE the underlying's price for a call, BELOW it for a
    put. A negative number is in the money."""
    type: Literal["percent_otm"] = "percent_otm"
    percent: float = Field(ge=-50, le=50)


class LegStrike(Node):
    """A strike set from another leg's strike: `points` dollars above it (negative: below), or `strikes` listed strikes
    above it. 0 points is the same strike. This is how the width of a spread or the wings of a butterfly are written."""
    type: Literal["from_leg"] = "from_leg"
    leg: str = Field(min_length=1, max_length=24, description="The `id` of the other leg.")
    points: Optional[float] = None
    strikes: Optional[int] = None

    @model_validator(mode="after")
    def _one(self) -> "LegStrike":
        if (self.points is None) == (self.strikes is None):
            raise ValueError("give the distance from the other leg as `points` (dollars) or as `strikes` (listed strikes): one of them")
        return self


class FixedStrike(Node):
    """A strike price in dollars (the nearest listed strike is used)."""
    type: Literal["fixed"] = "fixed"
    strike: float = Field(gt=0)


class PremiumStrike(Node):
    """The strike whose option costs nearest to this many dollars per share at the entry (1.50 is a $150 contract)."""
    type: Literal["premium"] = "premium"
    dollars: float = Field(gt=0)


Strike = Annotated[Union[AtmStrike, DeltaStrike, OtmStrike, LegStrike, FixedStrike, PremiumStrike], Field(discriminator="type")]


class Expiration(Node):
    """Which expiration a leg uses, counted from the day of entry. Exactly one of:
      days      calendar days after the entry (0: expiring the same day; 30: about a month out)
      sessions  trading sessions after the entry (1: the next session, whatever the weekend or holiday between)
      weekday   the expiration falling on that weekday: of the entry's own week with `weeks_ahead` 0 (the entry day itself
                counts), of the following week with 1 ("this Friday's", "next Friday's")
      date      one exact date
    `pick` says what to do when no contract expires exactly then: "exact" (no trade that day; such days are counted and
    reported), "nearest" (a tie goes to the later one), "at_least" (the first on or after), "at_most" (the last on or
    before). Left out, it is "nearest" for `days` above 7 and "exact" for everything else."""
    days: Optional[int] = Field(None, ge=0, le=760)
    sessions: Optional[int] = Field(None, ge=0, le=260)
    weekday: Optional[Literal["mon", "tue", "wed", "thu", "fri"]] = None
    weeks_ahead: int = Field(0, ge=0, le=8)
    date: Optional[_Date] = None
    pick: Optional[Literal["nearest", "exact", "at_least", "at_most"]] = None

    @model_validator(mode="before")
    @classmethod
    def _short(cls, v: Any) -> Any:
        if isinstance(v, int) and not isinstance(v, bool):
            return {"days": v}
        if isinstance(v, dict) and isinstance(v.get("weekday"), str):
            return {**v, "weekday": v["weekday"].strip().lower()[:3]}
        return v

    @model_validator(mode="after")
    def _one(self) -> "Expiration":
        given = [n for n in ("days", "sessions", "weekday", "date") if getattr(self, n) is not None]
        if len(given) != 1:
            raise ValueError("an expiration is exactly one of: `days` after the entry (0 for the same day), `sessions` after it, a `weekday`, or a `date`" + (f"; this one gives {', '.join(given)}" if given else ""))
        if self.weeks_ahead and self.weekday is None:
            raise ValueError("`weeks_ahead` belongs with `weekday`")
        return self

    def picked(self) -> str:
        return self.pick or ("nearest" if (self.days or 0) > 7 else "exact")


class Leg(Node):
    """One option of the position: bought or sold, a call or a put, how many per unit of the position, which strike and
    which expiration. A vertical spread has two legs, a butterfly three (the middle one with quantity 2), an iron condor
    four. Every leg is written out: there are no named structures."""
    id: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z][A-Za-z0-9_]*$", description='A short name for the leg, e.g. "short_put". Other legs refer to it by this name.')
    side: Literal["buy", "sell"]
    right: Literal["call", "put"]
    quantity: int = Field(1, ge=1, le=20, description="Contracts of this leg in one unit of the position (2 for the body of a butterfly).")
    strike: Strike
    expiration: Expiration


class Position(Node):
    """One position the plan can open. A plan with several positions opens, at each entry, every one whose own `when`
    holds: "buy the call when the gap is down, the put when it is up" is two positions with opposite `when`."""
    label: str = Field(min_length=1, max_length=40)
    legs: list[Leg] = Field(default_factory=list, max_length=8)
    shares: int = Field(0, ge=-10_000, le=10_000)
    when: list["Condition"] = Field(default_factory=list, max_length=8, description="Entry conditions for this position only, on top of `entry.where`.")


class Trigger(Node):
    """Enter when something first happens between two moments of the session, instead of at a fixed time. The order goes
    in at the end of the one-minute bar in which it happened. The level must be known before the window starts (the
    open, an earlier session's figures, the price at a time not after `from`)."""
    event: Reaches
    from_: At = Field(default_factory=lambda: At(anchor="open"), alias="from")
    to: At = Field(default_factory=lambda: At(anchor="close"))
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Entry(Node):
    """When a position is opened: at fixed times of day (`at`; each time is its own entry), or on a `trigger`. `where`
    limits the sessions: every condition must hold, and everything in it must be known at the moment of entry (the
    session's own close, high or low cannot decide a 10:00 entry; the previous session's can, and so can the price at
    "entry"). `max_open` is how many positions may be open at once: an entry that would exceed it is skipped, and skipped
    entries are counted in the result. It must be given whenever positions can overlap (several entry times, or a
    position held past the next entry)."""
    at: list[At] = Field(default_factory=list, max_length=16)
    trigger: Optional[Trigger] = None
    where: list[Condition] = Field(default_factory=list, max_length=12)
    max_open: Optional[int] = Field(None, ge=1, le=50)

    @field_validator("at", mode="before")
    @classmethod
    def _one_time(cls, v: Any) -> Any:
        return [v] if isinstance(v, (str, dict)) else v

    @model_validator(mode="after")
    def _one(self) -> "Entry":
        if bool(self.at) == (self.trigger is not None):
            raise ValueError("an entry needs either its time(s) of day (`at`) or a `trigger`: one of them")
        if any(a.anchor == "entry" for a in self.at):
            raise ValueError('`at` is the entry time itself: write a time of day, "open" or "close"')
        return self


class PremiumRule(Node):
    """A profit target or a stop, measured on the position's own price. Exactly one of:
      percent   the gain (for a target) or loss (for a stop) as a percentage of the premium paid or received at entry
      multiple  the position's price as a multiple of its entry price
      dollars   the gain or loss in dollars per unit of the position
    For a position SOLD for a $1.00 credit: "take profit at 50%" is percent 50 (bought back at $0.50, the same as multiple
    0.5); "stop at 2x the credit" is multiple 2 (bought back at $2.00: a loss of 100% of the credit, the same as percent
    100); "stop when the loss is twice the credit" is percent 200 (bought back at $3.00, multiple 3).
    For a position BOUGHT for $1.00: "sell at a double" is multiple 2 (percent 100); "stop at half" is multiple 0.5
    (percent 50)."""
    percent: Optional[float] = Field(None, gt=0, le=5000)
    multiple: Optional[float] = Field(None, gt=0, le=100)
    dollars: Optional[float] = Field(None, gt=0)

    @model_validator(mode="before")
    @classmethod
    def _short(cls, v: Any) -> Any:
        return {"percent": v} if isinstance(v, (int, float)) and not isinstance(v, bool) else v

    @model_validator(mode="after")
    def _one(self) -> "PremiumRule":
        if sum(x is not None for x in (self.percent, self.multiple, self.dollars)) != 1:
            raise ValueError("give exactly one of `percent` (of the premium paid or received), `multiple` (of the entry price) or `dollars` (per unit of the position)")
        if self.multiple == 1:
            raise ValueError("a `multiple` of 1 is the entry price itself: it is neither a gain nor a loss")
        return self


class Exits(Node):
    """How a position ends. Whichever rule is met first closes the whole position. A target or stop that is left out does
    not exist. One of `time`, `after_minutes` or `hold_to_expiration` must be given, so that the plan says what happens
    when no target or stop is hit.
      time                a time of day: on the entry day; or `sessions_later` sessions after it; or, with
                          `on_expiration_day`, on the day the nearest leg expires. A position closed at a time is sold
                          (bought back) at the last recorded option prices at that time.
      hold_to_expiration  nothing closes it early (other than a target or stop): at expiration it is settled at its
                          value against the underlying's official close.
      underlying_up / underlying_down   close when the UNDERLYING has risen / fallen this many percent from its price at
                          the entry (whichever direction helps or hurts the position)."""
    profit_target: Optional[PremiumRule] = None
    stop_loss: Optional[PremiumRule] = None
    underlying_up: Optional[float] = Field(None, gt=0, le=50)
    underlying_down: Optional[float] = Field(None, gt=0, le=50)
    time: Optional[At] = None
    sessions_later: int = Field(0, ge=0, le=260, description="With `time`: how many sessions after the entry day the position is closed (0 = the same day).")
    on_expiration_day: bool = Field(False, description="With `time`: close at that time on the day the nearest leg expires, instead of on the entry day.")
    after_minutes: Optional[int] = Field(None, ge=1, le=100_000, description="Close this many minutes after the entry.")
    hold_to_expiration: bool = False

    @model_validator(mode="after")
    def _way_out(self) -> "Exits":
        ways = sum([self.time is not None, self.after_minutes is not None, self.hold_to_expiration])
        if ways == 0:
            raise ValueError("say how the position ends when no target or stop is hit: `time` (a time of day), `after_minutes`, or `hold_to_expiration`: true")
        if ways > 1:
            raise ValueError("give one of `time`, `after_minutes` and `hold_to_expiration`, not several: they say different things about when the position ends")
        if (self.sessions_later or self.on_expiration_day) and self.time is None:
            raise ValueError("`sessions_later` and `on_expiration_day` need the `time` of day at which the position is closed on that session (\"close\" for its close)")
        if self.sessions_later and self.on_expiration_day:
            raise ValueError("the day of the time exit is either `sessions_later` sessions after the entry or the expiration day, not both")
        if self.time is not None and self.time.anchor == "entry":
            raise ValueError('an exit time is a time of day, "open" or "close"; for "N minutes after the entry" use `after_minutes`')
        return self


class Size(Node):
    """How many units of the position each trade takes.
      contracts        a fixed number of units
      risk_dollars     as many units as keep the amount at risk within that many dollars
      risk_percent     ... within that percentage of the account
      premium_dollars  as many units as that much premium buys (positions that cost money to open)
      premium_percent  ... as that percentage of the account buys
    The amount at risk of one unit is its maximum possible loss (`basis` "max_loss", the default; the position must have
    one: every sold option covered), or the loss at the stop when the user asks for that (`basis` "stop_loss": the real
    loss can be larger when the price jumps through the stop). Units are rounded down; when the budget covers less than one
    unit there is no trade that time, unless `at_least_one` is true."""
    type: Literal["contracts", "risk_dollars", "risk_percent", "premium_dollars", "premium_percent"] = "contracts"
    value: float = Field(1, gt=0)
    basis: Literal["max_loss", "stop_loss"] = "max_loss"
    at_least_one: bool = False

    @model_validator(mode="after")
    def _whole(self) -> "Size":
        if self.type == "contracts" and (self.value != int(self.value) or self.value > 1000):
            raise ValueError("a number of contracts is a whole number, at most 1000")
        if self.type.endswith("percent") and self.value > 100:
            raise ValueError("a percentage of the account cannot be more than 100")
        if self.basis == "stop_loss" and not self.type.startswith("risk"):
            raise ValueError("`basis` belongs to the two risk-based sizes (risk_dollars, risk_percent)")
        if self.at_least_one and self.type == "contracts":
            raise ValueError("`at_least_one` belongs to the sizes worked out from a budget; a fixed number of contracts is always traded")
        return self


class Account(Node):
    """The account the trades are taken in."""
    capital: float = Field(100_000, gt=0, le=1e9, description="Starting amount in dollars.")
    reinvest: bool = Field(True, description="Percentage sizes are of the account as it stands at each entry (true), or always of the starting amount (false).")
    daily_loss_limit: Optional[float] = Field(None, gt=0, description="No new entry in a session once the trades CLOSED that session have lost this many dollars in total (open positions are not counted).")


class Costs(Node):
    """What trading costs are assumed. The defaults are the application's standard, deliberately unfavourable assumption."""
    commission_per_contract: float = Field(0.70, ge=0, le=10, description="Dollars per contract, each time it is bought or sold (commission and exchange fees together).")
    slippage_percent: float = Field(3.0, ge=0, le=25, description="Every option fill is this many percent worse than the recorded price it is taken from.")
    slippage_dollars: float = Field(0.0, ge=0, le=5, description="And this many dollars per share worse (0.05 is $5 a contract), on top of the percentage.")
    slippage_at_least: float | None = Field(None, gt=0, le=1, description="But never less than this many dollars per share worse, however little the percentage comes to on a "
                                            "cheap option. 0.01: at least one cent on every fill, the smallest step of an option's price. Left out: no such floor.")


class Backtest(Node):
    """An options position opened by fixed rules, closed by fixed rules, and tested on recorded option prices. The legs
    are always written out one by one. One position: `legs` (and `shares`). Alternative positions: `positions`.

    Which prices: recorded intraday option trades exist for the expirations the store's index holds (`describe_data` says
    which); end-of-day option quotes (one a day, at the 16:00 close) cover longer-dated options. `prices` "auto" uses the
    intraday trades whenever the index holds the plan's expirations, and the end-of-day quotes only when it holds none of
    them and every entry and exit is at the close. "modeled" (theoretical prices from a volatility estimate) is used only
    when the user asks for an estimate. Which instrument has which kind of price, and from when, is not fixed here:
    `describe_data` reads it from the store.

    `early_close` says what happens on a session that closes early (13:00): left out or "keep_times", clock times mean
    themselves (an entry or exit time after 13:00 does not exist that day, so there is no trade); "skip_day", no position is
    opened on such a session, nor one whose planned exit session is one; "exit_at_close", a position whose exit time does
    not exist on its exit session is still opened and closed at that session's 13:00 close."""
    kind: Literal["backtest"] = "backtest"
    symbol: str = Field(min_length=1, max_length=8, pattern=r"^[A-Z][A-Z0-9.]*$", description="The instrument's ticker, one of those `describe_data` lists (SPY, QQQ, IWM).")
    period: Period = Field(default_factory=Period)
    legs: list[Leg] = Field(default_factory=list, max_length=8)
    shares: int = Field(0, ge=-10_000, le=10_000, description="Shares of the underlying in one unit of the position, bought and sold with it: 100 with one sold call is a covered call. Negative for short.")
    positions: list[Position] = Field(default_factory=list, max_length=4)
    entry: Entry
    exits: Exits
    size: Size = Field(default_factory=Size)
    account: Account = Field(default_factory=Account)
    costs: Costs = Field(default_factory=Costs)
    prices: Literal["auto", "intraday", "end_of_day", "modeled"] = "auto"
    early_close: Optional[Literal["keep_times", "skip_day", "exit_at_close"]] = Field(
        None, description='Sessions that close early (13:00): "keep_times" (the default when left out: a time after 13:00 does not exist that day, '
                          'so no trade), "skip_day" (no position opened on such a session or planned to close on one), "exit_at_close" (an '
                          'exit time that does not exist that day becomes that session\'s close).')
    assumptions: list[str] = Field(default_factory=list, max_length=8, description="What the request left open and how it was filled in, in plain words, for the user to see.")

    @field_validator("symbol", mode="before")
    @classmethod
    def _sym(cls, v: Any) -> Any:
        return v.strip().upper() if isinstance(v, str) else v

    def alternatives(self) -> list[Position]:
        """The positions of the plan: the listed alternatives, or the single position written at the top."""
        return list(self.positions) if self.positions else [Position(label="the position", legs=self.legs, shares=self.shares)]

    @model_validator(mode="after")
    def _shape(self) -> "Backtest":
        if self.positions and (self.legs or self.shares):
            raise ValueError("write either one position (`legs`, `shares`) or the alternatives (`positions`), not both")
        labels = [p.label.strip().lower() for p in self.positions]
        if len(set(labels)) != len(labels):
            raise ValueError("every position needs its own label")
        if len(self.positions) == 1:
            raise ValueError("`positions` is for alternatives (two or more); write a single position as `legs` at the top")
        for pos in self.alternatives():
            who = f"position {pos.label!r}: " if self.positions else ""
            if not pos.legs and not pos.shares:
                raise ValueError(who + "a position needs at least one option leg")
            if not pos.legs:
                raise ValueError(who + "shares alone are not an options position; a question about the shares' own price is a study")
            ids = [l.id.lower() for l in pos.legs]
            if len(set(ids)) != len(ids):
                raise ValueError(who + "every leg needs its own `id`")
            by = {l.id.lower(): l for l in pos.legs}
            for l in pos.legs:
                seen, cur = {l.id.lower()}, l
                while isinstance(cur.strike, LegStrike):
                    ref = cur.strike.leg.lower()
                    if ref not in by:
                        raise ValueError(who + f"leg {l.id!r} sets its strike from a leg called {cur.strike.leg!r}, which is not one of the legs ({', '.join(x.id for x in pos.legs)})")
                    if ref in seen:
                        raise ValueError(who + f"leg {l.id!r} sets its strike from itself, directly or through other legs")
                    seen.add(ref)
                    cur = by[ref]
        return self


Plan = Annotated[Union[Study, Backtest], Field(discriminator="kind")]


for _m in (Change, Level, Math, Reaches, FirstTime, Streak, Rolling, Compare, Between, All, AnyOf, Not, OnDay, Touches, Before, Frequency, Statistics, TimeDistribution, Path, Race, Column, Rows, Buckets, Group, Study,
           Position, Trigger, Entry, Leg, Exits, Backtest):
    _m.model_rebuild()
