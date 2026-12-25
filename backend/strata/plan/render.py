"""A plan in plain English.

The text is made from the plan and from nothing else, by fixed rules, so that what a person approves is exactly what is
calculated. Three laws: every field that changes the calculation is said (a test changes each field of a few hundred plans
in turn and requires the reading to change); it says what is calculated in the calculation's own terms ("at or above" is not
"above"); and a person who trades but does not program can read it once. No language model writes or edits this text.

`sentence(plan)` is the whole reading; `parts(plan)` is the same reading cut into the pieces a person can point at and change
(the instrument, the period, each condition, what is measured, each group; for a backtest each leg, entry, exit rule, the
size, the account, the costs and the prices). `conventions(plan)` lists the standing definitions a reader needs for it.

Day offsets are said from the session being looked at. Inside a `streak` (each session of the run in turn) the wording
switches to "that session" and "the session before it", so that "the previous close" never means two things in one phrase.
An `on_day`, and the `day` of a `touches`, `first_time` or `before`, is worded by moving every day inside it by its offset
(docs/PLAN_CALCULATION.md, section 3: "exactly as if it were wrapped in `on_day` k").
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from strata.plan import schema as S
from strata.plan import validate as V
from strata.plan.prices import price_mode

WEEKDAY = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday", "fri": "Friday"}
DAYNAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
MONTH = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
ZONE_WORD = {"America/Chicago": "Chicago", "America/Denver": "Denver", "America/Los_Angeles": "Los Angeles", "Europe/London": "London", "UTC": "UTC",
             "America/Phoenix": "Phoenix", "America/Anchorage": "Anchorage", "Pacific/Honolulu": "Honolulu",
             "Europe/Berlin": "Berlin", "Europe/Paris": "Paris", "Asia/Singapore": "Singapore", "Asia/Hong_Kong": "Hong Kong", "Asia/Tokyo": "Tokyo",
             "Asia/Kolkata": "India", "Australia/Sydney": "Sydney"}
SMALL = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
DATES_LISTED = 12  # a list of dates up to this long is written out; a longer one by its count, first and last (and its label)

# What the wording depends on besides the node itself: whose session day 0 is ("session": the session being looked at;
# "counted": each session of a streak in turn), whether day-0 figures must be called "this session's" because another
# session's figures are in the same phrase, and whether "New York time" has been said yet (None: not in a reading).
_CTX: ContextVar[dict] = ContextVar("strata_render", default={"frame": "session", "mixed": False, "ny": None, "zones": None, "terms": None})


@contextmanager
def _ctx(**kw):
    tok = _CTX.set({**_CTX.get(), **kw})
    try:
        yield
    finally:
        _CTX.reset(tok)


def _counted() -> bool:
    return _CTX.get()["frame"] == "counted"


def num(x: float) -> str:
    """A number as a person writes it, and exactly: 1 not 1.0, 0.25 not 0.250000, 1,500,000 not 1500000.0, 0.1234567 in full."""
    if x == int(x) and abs(x) < 1e15:
        return f"{int(x):,}"
    s = format(x, ",")
    return s if "e" not in s else f"{x:,.12f}".rstrip("0").rstrip(".")


def join(xs: list[str], word: str = "and") -> str:
    xs = [x for x in xs if x]
    if len(xs) <= 1:
        return "".join(xs)
    if len(xs) == 2:
        return f"{xs[0]} {word} {xs[1]}"
    return ", ".join(xs[:-1]) + f", {word} {xs[-1]}"


def sessions(n: int) -> str:
    n = abs(n)
    return f"{SMALL[n] if n <= 10 else n} session{'s' if n != 1 else ''}"


def ordinal(n: int) -> str:
    words = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth", 7: "seventh", 8: "eighth", 9: "ninth", 10: "tenth"}
    if n in words:
        return words[n]
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def money(x: float) -> str:
    """Dollars: $1,000, $0.70, $1.255."""
    s = num(x)
    if "." in s and len(s.split(".")[1]) == 1:
        s += "0"
    return "$" + s


def _first_time(term: str) -> bool:
    """Whether a term is being used for the first time in this reading (always true outside a reading)."""
    terms = _CTX.get()["terms"]
    if terms is None:
        return True
    if term in terms:
        return False
    terms.add(term)
    return True


def _plural(n: float, word: str) -> str:
    return f"{num(n)} {word}{'' if n == 1 else 's'}"


# ----------------------------------------------------------------------------- moments and days
def _ny() -> str:
    """ " New York time" the first time a New York clock time is said in a reading, else nothing."""
    said = _CTX.get()["ny"]
    if said is None or said[0]:
        return ""
    said[0] = True
    return " New York time"


def at(a: S.At) -> str:
    if a.anchor == "entry":
        return "the moment of entry" if a.minutes == 0 else f"{_plural(-a.minutes, 'minute')} before the moment of entry"
    if a.anchor is not None:
        if a.minutes == 0:
            return f"the {a.anchor}"
        return f"{_plural(abs(a.minutes), 'minute')} {'after the open' if a.anchor == 'open' else 'before the close'}"
    if a.zone == S.NY:
        return a.clock + _ny()
    zones = _CTX.get()["zones"]
    if zones is not None and (a.clock, a.zone) in zones:
        return f"{a.clock} {ZONE_WORD.get(a.zone, a.zone)} time"
    if zones is not None:
        zones.add((a.clock, a.zone))
    return f"{a.clock} {ZONE_WORD.get(a.zone, a.zone)} time ({_in_new_york(a)})"


WEEKS = 45  # days of a year: other New York times that hold no longer than this in all are "the weeks when the two zones' clocks differ"
# Every day from the first stored one-minute bars to some years ahead: every pairing of two zones' clock changes, and the years in
# which a zone's own rules changed (Brazil 2019, Mexico 2022, Kazakhstan 2024), which one sample year does not show.
SPAN = [date(2016, 1, 1) + timedelta(days=i) for i in range((date(2031, 1, 1) - date(2016, 1, 1)).days)]


@lru_cache(maxsize=4096)
def _ny_times(clock: str, zone: str) -> tuple[tuple[int, ...], int, bool]:
    """Over SPAN: the New York minutes of day a clock time said in a zone falls on (the one that holds on most days first); the most
    days of any one year on which it is not that first one; and whether the zone's own clocks never change."""
    hh, mm = (int(x) for x in clock.split(":"))
    z, n = ZoneInfo(zone), ZoneInfo(S.NY)
    held: dict[int, int] = {}
    by_year: dict[int, dict[int, int]] = {}
    offsets = set()
    for d in SPAN:
        t = datetime(d.year, d.month, d.day, hh, mm, tzinfo=z).astimezone(n)
        m = t.hour * 60 + t.minute
        held[m] = held.get(m, 0) + 1
        y = by_year.setdefault(d.year, {})
        y[m] = y.get(m, 0) + 1
        offsets.add(datetime(d.year, d.month, d.day, 12, tzinfo=z).utcoffset())
    ms = tuple(sorted(held, key=lambda m: -held[m]))
    return ms, max(sum(v for k, v in y.items() if k != ms[0]) for y in by_year.values()), len(offsets) == 1


def _in_new_york(a: S.At) -> str:
    """The New York time of a clock time said in another zone, and when each holds if there are several:
      - a zone that changes its clocks with New York (Chicago): one time;
      - a zone whose clocks never change (Arizona, Hawaii, UTC, Tokyo): one time while New York is on daylight time and another
        for the rest of the year, which is months, not weeks. Its offset must be the same on every day looked at (two dates are
        not enough: Morocco's clocks move for a month in spring; one year is not enough: Kazakhstan's moved once, in 2024);
      - a zone that changes its clocks on other dates (London): the usual time, and the other "in the weeks when the two zones'
        clocks differ" when that is all it lasts in every year; otherwise (Sydney, whose seasons are reversed; a zone whose rules
        changed) every time, "depending on the date".
    A New York time outside the regular session is said to be so: on those sessions the moment does not exist."""
    ms, most_other, fixed = _ny_times(a.clock, a.zone)
    ny = [V.hhmm(m) for m in ms]
    if len(ms) == 1:
        said = f"{ny[0]} New York time"
    elif fixed and len(ms) == 2:
        hh, mm = (int(x) for x in a.clock.split(":"))
        z, n = ZoneInfo(a.zone), ZoneInfo(S.NY)
        summer, winter = (datetime(2025, month, 15, hh, mm, tzinfo=z).astimezone(n).strftime("%H:%M") for month in (7, 1))
        said = (f"{summer} New York time while New York is on daylight time, from the second Sunday of March to the first Sunday of November, "
                f"and {winter} the rest of the year: that zone's clocks do not change")
    elif most_other <= WEEKS:
        said = f"{ny[0]} New York time; {join(ny[1:], 'or')} in the weeks when the two zones' clocks differ"
    else:
        said = f"{join(ny, 'or')} New York time, depending on the date: the two zones' clocks do not move together"
    out = [V.hhmm(m) for m in ms if not V.OPEN <= m <= V.CLOSE]
    if out and len(out) < len(ms):
        said += f"; {join(out, 'and')} {'is' if len(out) == 1 else 'are'} outside the regular session, so on those sessions there is no such moment"
    return said


def at_phrase(a: S.At) -> str:
    """A moment after a verb: "at 10:30", "at the close", "30 minutes after the open"."""
    t = at(a)
    return t if (a.anchor is not None and a.minutes) else f"at {t}"


def subject(day: int) -> str:
    """The session `day` sessions from the one being looked at, as a noun: "the session", "the previous session"; inside a
    streak "that session", "the session before it"."""
    if _counted():
        if day == 0:
            return "that session"
        return f"the session {'before' if day < 0 else 'after'} it" if abs(day) == 1 else f"the session {sessions(day)} {'before' if day < 0 else 'after'} it"
    if day == 0:
        return "the session"
    if day in (-1, 1):
        return "the previous session" if day < 0 else "the next session"
    return f"the session {sessions(day)} {'earlier' if day < 0 else 'later'}"


def whose(day: int) -> str:
    return subject(day) + "'s"


def on(day: int) -> str:
    """ "" for the session itself, else " on the previous session", " on the session five sessions later"."""
    if day == 0:
        return " on that session" if _counted() else ""
    return f" on {subject(day)}"


def upto(day: int) -> str:
    """The last session of a run or a moving window: "this session", "the previous session"."""
    return "this session" if day == 0 and not _counted() else subject(day)


def ending(day: int) -> str:
    return f"up to and including {upto(day)}"


def window(f: S.At, t: S.At) -> str:
    """ "" for the whole session, else " between 10:00 and the close". "New York time", when it is due, follows the window's last
    New York clock time ("between 10:00 and 11:00 New York time")."""
    if f.anchor == "open" and f.minutes == 0 and t.anchor == "close" and t.minutes == 0:
        return ""
    if f.anchor == "open" and f.minutes == 0 and t.anchor == "open":
        return f" in the first {_plural(t.minutes, 'minute')}"
    if t.anchor == "close" and t.minutes == 0 and f.anchor == "close":
        return f" in the last {_plural(-f.minutes, 'minute')}"
    with _ctx(ny=None):
        a, b = at(f), at(t)
    ny = lambda x: x.clock is not None and x.zone == S.NY  # noqa: E731
    if ny(t):
        b += _ny()
    elif ny(f):
        a += _ny()
    if f.anchor == "open" and f.minutes == 0:
        return f" from the open until {b}"
    if t.anchor == "close" and t.minutes == 0:
        return f" from {a} to the close"
    return f" between {a} and {b}"


def _during(f: S.At, t: S.At, day: int) -> str:
    """A window on a session: " between 10:00 and 11:00 on the previous session", " at some point during the session"."""
    w = window(f, t)
    if w:
        return w + on(day)
    return f" at some point during {subject(day)}" if day or _counted() else " at some point in the session"


# ----------------------------------------------------------------------------- moving day offsets
DAY_NODES = (S.SessionValue, S.Price, S.Extreme, S.Vwap, S.WindowVolume, S.Vix, S.TimeOf, S.FirstTime, S.Calendar, S.Weekday, S.Month, S.OnDay,
             S.Touches, S.Before, S.Dates)


def shift(n: S.Node, k: int) -> S.Node | None:
    """The same value or condition looked at from `k` sessions later: every day offset that counts from the session being looked
    at moves by k (the inside of a node with its own `day`, `streak` or `rolling` counts from that node and is left alone). None
    when that cannot be written with day offsets (a `period_close` counts calendar periods, not sessions)."""
    if not k or isinstance(n, (S.Number, S.Clock)):
        return n
    if isinstance(n, S.PeriodClose):
        return None
    if isinstance(n, (S.Streak, S.Rolling)):
        return n.model_copy(update={"ending_day": n.ending_day + k})
    if isinstance(n, DAY_NODES):
        return n.model_copy(update={"day": n.day + k})
    upd = {}
    for name in type(n).model_fields:
        v = getattr(n, name)
        if isinstance(v, S.Node):
            s = shift(v, k)
            if s is None:
                return None
            upd[name] = s
        elif isinstance(v, list) and v and isinstance(v[0], S.Node):
            xs = [shift(x, k) for x in v]
            if any(x is None for x in xs):
                return None
            upd[name] = xs
    return n.model_copy(update=upd)


def _days_in(n: S.Node) -> set[tuple[str, int]]:
    """The (figure, day) pairs a phrase looks at, not going inside a streak or a moving window (they have their own sessions)."""
    out: set[tuple[str, int]] = set()
    if isinstance(n, S.SessionValue):
        out.add((n.type, n.day))
    elif isinstance(n, DAY_NODES) and not isinstance(n, (S.Vix, S.Calendar, S.Weekday, S.Month, S.Dates)):
        out.add(("other", n.day))
    elif isinstance(n, (S.Streak, S.Rolling)):
        out.add(("other", n.ending_day))
        return out
    elif isinstance(n, S.PeriodClose):
        out.add(("other", 1))
    for _, c in V.children(n):
        out |= _days_in(c)
    return out


@contextmanager
def _phrase(*nodes: S.Node):
    """One phrase: the session's own figures are called "this session's" when another session's (other than the previous
    close, a well-known phrase) appear in it."""
    seen = set().union(*(_days_in(n) for n in nodes))
    with _ctx(mixed=any(d != 0 and (t, d) != ("close", -1) for t, d in seen)):
        yield


# ----------------------------------------------------------------------------- values
def _sv(t: str, day: int) -> str:
    if _counted():
        if day == 0:
            return f"that session's {t}"
        return "the close before it" if (t, day) == ("close", -1) else f"the {t} of {subject(day)}"
    if day == 0:
        return f"this session's {t}" if _CTX.get()["mixed"] else f"the {t}"
    if day == -1:
        return "the previous close" if t == "close" else f"the previous session's {t}"
    if day == 1:
        return f"the next session's {t}"
    return f"the {t} {sessions(day)} {'earlier' if day < 0 else 'later'}"


def _own(c: S.Change) -> tuple[str, str, str, str] | None:
    """A session's own change, said from that session: (subject, verb, reference, what) for the change from a session's
    previous close to its close ("closed", "its own previous close"), to its open ("opened"), or from its open to its close.
    None for any other change, and for the session's own change when it is said plainly ("the close ... the previous close")."""
    a, b = c.from_, c.to
    if not (isinstance(a, S.SessionValue) and isinstance(b, S.SessionValue)) or (b.day == 0 and not _counted()):
        return None
    d = b.day
    if a.type == "close" and a.day == d - 1 and b.type in ("close", "open"):
        verb = "closes" if b.type == "close" else "opens"
        return subject(d), verb, "its own previous close", f"from its own previous close to its {b.type}"
    if a.type == "open" and a.day == d and b.type == "close":
        return subject(d), "closes", "its own open", "from its own open to its close"
    return None


def _range(c: S.Change) -> str | None:
    """The change from a window's lowest price to its highest: the high-low range."""
    a, b = c.from_, c.to
    low = (isinstance(a, S.Extreme) and a.type == "lowest") or (isinstance(a, S.SessionValue) and a.type == "low")
    high = (isinstance(b, S.Extreme) and b.type == "highest") or (isinstance(b, S.SessionValue) and b.type == "high")
    if not (low and high and a.day == b.day):
        return None
    wa = (a.from_, a.to) if isinstance(a, S.Extreme) else (S.At(anchor="open"), S.At(anchor="close"))
    wb = (b.from_, b.to) if isinstance(b, S.Extreme) else (S.At(anchor="open"), S.At(anchor="close"))
    if wa[0].model_dump() != wb[0].model_dump() or wa[1].model_dump() != wb[1].model_dump():
        return None
    w = window(*wa) or (" of " + (subject(a.day) if a.day or _counted() else "the session"))
    if a.day and window(*wa):
        w += on(a.day)
    return f"the high-to-low range{w}, " + ("as a percentage of the low" if c.unit == "percent" else "in points (the high minus the low)")


def _period_close(v: S.PeriodClose) -> str:
    u = v.unit
    whose_ = "that session's" if _counted() else "the session's"
    if v.offset == 0:
        return f"the final close of {whose_} own {u} (known only once that {u} has ended)"
    if v.offset == -1:
        return f"the final close of the {u} before {whose_} {u}" if _counted() else f"the final close of the previous {u}"
    if v.offset == 1:
        return f"the final close of the {u} after {whose_} {u}" if _counted() else f"the final close of the next {u}"
    n = abs(v.offset)
    if not _counted():
        return f"the final close of the {u} {num(n)} {u}s {'earlier' if v.offset < 0 else 'later'}"
    return f"the final close of the {u} {num(n)} {u}s {'before' if v.offset < 0 else 'after'} {whose_} {u}"


def value(v: S.Node) -> str:
    if isinstance(v, S.Number):
        return num(v.value)
    if isinstance(v, S.SessionValue):
        return _sv(v.type, v.day)
    if isinstance(v, S.Price):
        if v.at.anchor in ("open", "close") and v.at.minutes == 0:
            return _sv(v.at.anchor, v.day)
        return f"the price {at_phrase(v.at)}{on(v.day)}"
    if isinstance(v, S.Extreme):
        w = window(v.from_, v.to)
        if not w:
            return _sv("high" if v.type == "highest" else "low", v.day)
        return f"the {v.type} price{w}{on(v.day)}"
    if isinstance(v, S.Vwap):
        return f"the VWAP from the open up to {at(v.at)}{on(v.day)}"
    if isinstance(v, S.WindowVolume):
        return f"the volume traded{window(v.from_, v.to) or ' over the whole session (from the one-minute bars)'}{on(v.day)}"
    if isinstance(v, S.Change):
        r = _range(v)
        if r:
            return r
        own = _own(v)
        if own and v.unit == "percent":
            return f"{own[0]}'s percent change {own[3]}"
        return f"the {'percent change' if v.unit == 'percent' else 'change in points'} from {value(v.from_)} to {value(v.to)}"
    if isinstance(v, S.Level):
        return level(v)
    if isinstance(v, S.Math):
        xs = [value(x) for x in v.of]
        if v.op == "abs":
            return f"the size of {xs[0]} (ignoring its direction)"
        if v.op == "negate":
            return f"minus {xs[0]}"
        if v.op in ("min", "max"):
            return f"the {'smaller' if v.op == 'min' else 'larger'} of {join(xs)}" if len(xs) == 2 else f"the {'smallest' if v.op == 'min' else 'largest'} of {join(xs)}"
        word = {"add": "plus", "subtract": "minus", "multiply": "times", "divide": "divided by"}[v.op]
        return f" {word} ".join(f"({x})" if isinstance(o, (S.Math, S.Change)) else x for x, o in zip(xs, v.of))
    if isinstance(v, S.Vix):
        if v.day == 0:
            return f"the VIX {v.field} of {'that' if _counted() else 'the same'} session"
        if abs(v.day) == 1 or _counted():
            return f"{whose(v.day)} VIX {v.field}"
        return f"the VIX {v.field} {sessions(v.day)} {'earlier' if v.day < 0 else 'later'}"
    if isinstance(v, S.Clock):
        return at(v.at)
    if isinstance(v, (S.TimeOf, S.FirstTime)):
        return f"the time of day at which {event(v)}"
    if isinstance(v, S.Streak):
        with _ctx(frame="counted", mixed=False):
            inner = condition(v.of)
        return f"the number of sessions in a row, {ending(v.ending_day)}, on each of which {inner} (0 when it does not hold on {upto(v.ending_day)})"
    if isinstance(v, S.Rolling):
        stat = {"mean": "average", "max": "highest", "min": "lowest", "sum": "total", "median": "median", "std": "standard deviation"}[v.stat]
        end = ending(v.ending_day)
        with _ctx(frame="session", mixed=False):
            inner = value(v.value)
        return f"the {stat} of {inner} over the {v.sessions} sessions {end}"
    if isinstance(v, S.Calendar):
        word = {"weekday": "weekday (1 Monday to 5 Friday)", "month": "month (1 to 12)", "year": "year", "day_of_month": "day of the month", "quarter": "quarter (1 to 4)",
                "trading_day_of_month": "place among its month's sessions (1 for the first)", "trading_days_left_in_month": "number of sessions left in its month after it (0 for the last)"}[v.field]
        return f"{whose(v.day)} {word}" if abs(v.day) <= 1 or _counted() else f"the {word.split(' (')[0]} of {subject(v.day)}{' (' + word.split(' (')[1] if ' (' in word else ''}"
    if isinstance(v, S.PeriodClose):
        return _period_close(v)
    raise TypeError(f"no wording for {type(v).__name__}")


def event(v: S.Node) -> str:
    """What a time-of-day value is the time of, as a clause: "the session's low was first traded", "the price first trades at
    or above $450 between 10:00 and 12:00"."""
    if isinstance(v, S.TimeOf):
        w = window(v.from_, v.to)
        what = "high" if v.what == "high" else "low"
        if w:
            return f"the {what}{w}{on(v.day)} was first traded"
        return f"{whose(v.day)} {what} was first traded"
    ev = shift(v.event, v.day)
    w = window(v.from_, v.to)
    span = w + on(v.day) if w else (f" during {subject(v.day)}" if v.day or _counted() else "")
    if ev is None:
        return f"the price first {reaches(v.event)}{span} (its level worked out on that session)"
    return f"the price first {reaches(ev)}{span}"


def level(v: S.Level) -> str:
    base = value(v.base)
    if v.percent is not None:
        return base if v.percent == 0 else f"{num(abs(v.percent))}% {'above' if v.percent > 0 else 'below'} {base}"
    return base if v.points == 0 else f"${num(abs(v.points))} {'above' if v.points > 0 else 'below'} {base}"


def reaches(e: S.Reaches) -> str:
    word = {"at_or_above": "trades at or above", "above": "trades above", "at_or_below": "trades at or below", "below": "trades below"}[e.side]
    offset = isinstance(e.level, S.Level) and (e.level.percent or e.level.points)
    return f"{word} {'the level ' if offset else ''}{priced(e.level)}"


def priced(v: S.Node) -> str:
    """A value standing where a price is expected: a bare number is a dollar level."""
    return f"${num(v.value)}" if isinstance(v, S.Number) else value(v)


def unit(v: S.Node, k: str) -> str:
    """A bare number written with the unit of what it is compared with."""
    if not isinstance(v, S.Number):
        return value(v)
    x = v.value
    if k == V.PRICE:
        return f"${num(x)}"
    if k == V.PERCENT:
        return f"{num(x)}%"
    if k == V.POINTS:
        return f"{num(x)} points" if x >= 0 else f"minus {num(-x)} points"
    if k == V.VOLUME:
        return f"{num(x)} shares"
    if k == V.TIME:
        m = int(x)
        return f"minute {num(x)} of the day ({V.hhmm(m)})" if x == m and 0 <= m < 1440 else f"minute {num(x)} of the day"
    if k == "calendar:weekday" and x in (1, 2, 3, 4, 5):
        return DAYNAMES[int(x) - 1]
    if k == "calendar:month" and x == int(x) and 1 <= x <= 12:
        return MONTH[int(x)]
    return num(x)


# ----------------------------------------------------------------------------- conditions
ABOVE = {">": "is above", ">=": "is at or above", "<": "is below", "<=": "is at or below", "==": "equals", "!=": "differs from"}
AFTER = {">": "is after", ">=": "is at or after", "<": "is before", "<=": "is at or before", "==": "is exactly at", "!=": "is not at"}
MORE = {">": "is more than", ">=": "is at least", "<": "is less than", "<=": "is at most", "==": "is exactly", "!=": "is not"}
WHERE = {">": "above", ">=": "at or above", "<": "below", "<=": "at or below", "==": "exactly at", "!=": "anywhere but exactly at"}
FLIP = {">": "<", ">=": "<=", "<": ">", "<=": ">=", "==": "==", "!=": "!="}
NEGATE = {">": "<=", ">=": "<", "<": ">=", "<=": ">", "==": "!=", "!=": "=="}


def condition(c: S.Node) -> str:
    if isinstance(c, S.Compare):
        with _phrase(c.left, c.right):
            return compare(c)
    if isinstance(c, S.Between):
        with _phrase(c.value, c.low, c.high):
            k = V._same([V.kind(c.value), V.kind(c.low), V.kind(c.high)])
            return f"{value(c.value)} is between {unit(c.low, k)} and {unit(c.high, k)} (both included)"
    if isinstance(c, S.All):
        xs = _conds(c.of)
        return xs[0][0] if len(xs) == 1 else join([_wrap(t, n) for t, n in xs], "and")
    if isinstance(c, S.AnyOf):
        if len(c.of) == 1:
            return condition(c.of[0])
        if len(c.of) == 2:
            return "either " + join([_wrap(condition(x), x) for x in c.of], "or")
        xs = [condition(x) for x in c.of]
        return "at least one of these holds: " + "; ".join(xs[:-1]) + "; or " + xs[-1]
    if isinstance(c, S.Not):
        return negated(c.of)
    if isinstance(c, S.Weekday):
        return f"{subject(c.day)} is a {join([WEEKDAY[d] for d in c.days], 'or')}"
    if isinstance(c, S.Month):
        return f"{subject(c.day)} is in {join([MONTH[m] for m in c.months], 'or')}"
    if isinstance(c, S.OnDay):
        s = shift(c.condition, c.day)
        if s is not None:
            return condition(s)
        with _ctx(frame="counted", mixed=False):
            inner_ = condition(c.condition)
        return f"looking at {subject(c.day)} (\"that session\" below): {inner_}"
    if isinstance(c, S.Touches):
        ev = reaches(_level_on(c.level, c.side, c.day))
        w = window(c.from_, c.to)
        if w and _windowed(c.level):  # the level has a window of its own: say the touch's window first so the two do not run together
            return f"{w.strip()}{on(c.day)}, the price {ev}"
        return f"the price {ev}{_during(c.from_, c.to, c.day)}"
    if isinstance(c, S.Before):
        a, b = _level_on(c.first.level, c.first.side, c.day), _level_on(c.second.level, c.second.side, c.day)
        w = window(c.from_, c.to)
        span = (w.strip() + on(c.day)) if w else ("at some point during " + subject(c.day) if c.day or _counted() else "at some point in the session")
        b_ = reaches(b)
        return (f"{span}, the price {reaches(a)} before it {b_} (it need not {b_.replace('trades', 'trade', 1)} at all; "
                f"both in the same minute counts as unknown)")
    if isinstance(c, S.Dates):
        return dates(c)
    raise TypeError(f"no wording for {type(c).__name__}")


def _windowed(v: S.Node) -> bool:
    return any(isinstance(n, (S.Extreme, S.WindowVolume, S.Vwap, S.Price)) and window_of(n) for _, n in V.walk(v))


def window_of(n: S.Node) -> str:
    if isinstance(n, (S.Extreme, S.WindowVolume)):
        return window(n.from_, n.to)
    return "x" if isinstance(n, (S.Vwap, S.Price)) and not (n.at.anchor in ("open", "close") and n.at.minutes == 0) else ""


def _level_on(lv: S.Node, side: str, day: int) -> S.Reaches:
    """The event of a touch on another session, with its level said from the session being looked at."""
    s = shift(lv, day)
    return S.Reaches.model_construct(level=s if s is not None else lv, side=side, type="reaches")


def _wrap(text: str, node: S.Node | None) -> str:
    """A condition inside a list joined by "and" or "or", in brackets when it is itself a list."""
    compound = isinstance(node, (S.All, S.AnyOf)) and len(node.of) > 1
    return f"({text})" if compound or ";" in text else text


def negated(c: S.Node) -> str:
    """The opposite of a condition, said directly where that is exact (an unknown stays unknown either way)."""
    if isinstance(c, S.Not):
        return condition(c.of)
    if isinstance(c, S.Compare):
        return condition(c.model_copy(update={"op": NEGATE[c.op]}))
    if isinstance(c, S.OnDay):
        s = shift(c.condition, c.day)
        if s is not None:
            return negated(s)
    if isinstance(c, S.Touches):
        ev = reaches(_level_on(c.level, c.side, c.day))
        w = window(c.from_, c.to)
        if w and _windowed(c.level):
            return f"{w.strip()}{on(c.day)}, the price never {ev}"
        if w:
            return f"the price never {ev}{w}{on(c.day)}"
        return f"the price never {ev} during {subject(c.day) if c.day or _counted() else 'the session'}"
    if isinstance(c, S.Weekday):
        return f"{subject(c.day)} is not a {join([WEEKDAY[d] for d in c.days], 'or')}"
    if isinstance(c, S.Month):
        return f"{subject(c.day)} is not in {join([MONTH[m] for m in c.months], 'or')}"
    if isinstance(c, S.Between):
        with _phrase(c.value, c.low, c.high):
            k = V._same([V.kind(c.value), V.kind(c.low), V.kind(c.high)])
            return f"{value(c.value)} is outside the range from {unit(c.low, k)} to {unit(c.high, k)} (below the first or above the second)"
    if isinstance(c, S.AnyOf) and len(c.of) > 1:
        return "none of these holds: " + "; ".join(condition(x) for x in c.of)
    if isinstance(c, S.All) and len(c.of) > 1:
        return "not all of these hold: " + "; ".join(condition(x) for x in c.of)
    return f"it is not the case that {condition(c)}"


def dates(c: S.Dates) -> str:
    ds = [d.isoformat() for d in c.dates]
    label = f" ({c.label})" if c.label else ""
    who = subject(c.day)
    if len(ds) == 1:
        return f"{who} is dated {ds[0]}{label}"
    if len(ds) <= DATES_LISTED:
        return f"{who} is one of {len(ds)} dates{label}: {join(ds, 'or')}"
    return f"{who} is one of {len(ds):,} listed dates{label}, from {ds[0]} to {ds[-1]}"


def _calendar(c: S.Compare) -> str | None:
    """Calendar idioms: "the session is the last session of its month", "a Friday", "one of the first 3 sessions of its month"."""
    cal, x, op = c.left, c.right.value, c.op
    if x != int(x):
        return None
    n, who = int(x), subject(cal.day)
    f = cal.field
    if op == "==":
        if f == "weekday" and 1 <= n <= 5:
            return f"{who} is a {DAYNAMES[n - 1]}"
        if f == "month" and 1 <= n <= 12:
            return f"{who} is in {MONTH[n]}"
        if f == "year":
            return f"{who} is in {n}"
        if f == "quarter" and 1 <= n <= 4:
            return f"{who} is in the {ordinal(n)} quarter of its year"
        if f == "day_of_month" and n >= 1:
            return f"{who} falls on day {n} of its month"
        if f == "trading_day_of_month" and n >= 1:
            return f"{who} is the {ordinal(n)} session of its month"
        if f == "trading_days_left_in_month" and n >= 0:
            return f"{who} is the last session of its month" if n == 0 else f"{who} is the {ordinal(n + 1)}-to-last session of its month"
    if f == "trading_day_of_month" and op in ("<", "<=") and (n - (op == "<")) >= 1:
        k = n - (op == "<")
        return f"{who} is the first session of its month" if k == 1 else f"{who} is one of the first {k} sessions of its month"
    if f == "trading_days_left_in_month" and op in ("<", "<=") and (n - (op == "<")) >= 0:
        k = n - (op == "<") + 1
        return f"{who} is the last session of its month" if k == 1 else f"{who} is one of the last {k} sessions of its month"
    if f == "weekday" and op == "!=" and 1 <= n <= 5:
        return f"{who} is not a {DAYNAMES[n - 1]}"
    return None


def _streak(left: S.Streak, op: str, n: float) -> str:
    with _ctx(frame="counted", mixed=False):
        inner_ = condition(left.of)
    end = ending(left.ending_day)
    if n == int(n) and n >= 1 and op in (">=", ">", "=="):
        k = int(n) + (op == ">")
        head = {">=": f"at least {k}", ">": f"at least {k}", "==": f"exactly {k}"}[op]
        tail = f" (and not on the session before those {k})" if op == "==" else ""
        return f"on each of {head} sessions in a row {end}, {inner_}{tail}"
    many = {">=": "at least", ">": "more than", "<=": "at most", "<": "fewer than", "==": "exactly", "!=": "any number but"}[op]
    return f"the number of sessions in a row {end} on each of which {inner_} is {many} {num(n)}"


def compare(c: S.Compare) -> str:
    kl, kr = V.kind(c.left), V.kind(c.right)
    left, right, op = c.left, c.right, c.op
    if isinstance(left, S.Number) and not isinstance(right, S.Number):
        left, right, op, kl, kr = right, left, FLIP[op], kr, kl
    k = kl if kl != V.NUMBER else kr
    if isinstance(left, S.Streak) and isinstance(right, S.Number):
        return _streak(left, op, right.value)
    if isinstance(left, S.Calendar) and isinstance(right, S.Number):
        idiom = _calendar(S.Compare.model_construct(left=left, op=op, right=right, type="compare"))
        if idiom:
            return idiom
    # one session's close (or open) against its own previous close or open: "the previous session closed above its own open"
    if isinstance(left, S.SessionValue) and isinstance(right, S.SessionValue) and (left.day != 0 or _counted()):
        if right.day > left.day:
            left, right, op = right, left, FLIP[op]
        own = S.Change.model_construct(from_=right, to=left, unit="percent", type="change")
        o = _own(own)
        if o:
            return f"{o[0]} {o[1]} {WHERE[op]} {o[2]}"
    # a percentage change against a number: "the close is at least 1% above the open"
    if isinstance(left, S.Change) and isinstance(right, S.Number) and op in (">", ">=", "<", "<=") and not _range(left):
        x, pct = right.value, left.unit == "percent"
        amount = (lambda y: f"{num(y)}%") if pct else (lambda y: f"{num(y)} points" if V.kind(left) != V.POINTS else f"${num(y)}")
        o = _own(left) if pct else None
        if o:
            subj, b, a = f"{o[0]} {o[1]}", "", o[2]
            verb = lambda w: f"{subj} {w}"  # noqa: E731
        else:
            a, b = value(left.from_), value(left.to)
            verb = lambda w: f"{b} is {w}"  # noqa: E731
        if x == 0:
            return f"{o[0]} {o[1]} {WHERE[op]} {a}" if o else f"{b} {ABOVE[op]} {a}"
        if x > 0 and op in (">", ">="):
            return verb(f"{'more than' if op == '>' else 'at least'} {amount(x)} above {a}")
        if x < 0 and op in ("<", "<="):
            return verb(f"{'more than' if op == '<' else 'at least'} {amount(-x)} below {a}")
        if x > 0:  # < or <= a positive number: anything from a fall up to that rise
            return verb(f"{'less than' if op == '<' else 'at most'} {amount(x)} above {a} (or below it)")
        return verb(f"{'less than' if op == '>' else 'at most'} {amount(-x)} below {a} (or above it)")
    words = AFTER if k == V.TIME else (MORE if k in (V.PERCENT, V.POINTS, V.COUNT, V.VOLUME, V.NUMBER) or k.startswith("calendar") else ABOVE)
    if k.startswith("calendar") and op in ("==", "!="):
        words = {"==": "is", "!=": "is not"}
    return f"{value(left)} {words[op]} {unit(right, k)}"


def _bound(c: S.Node) -> tuple[str, str, S.Node] | None:
    """A comparison of a value with a constant number, as (key of the value, op with the value on the left, the number)."""
    if not isinstance(c, S.Compare):
        return None
    left, right, op = c.left, c.right, c.op
    if isinstance(left, S.Number) and not isinstance(right, S.Number):
        left, right, op = right, left, FLIP[op]
    if not isinstance(right, S.Number) or isinstance(left, (S.Number, S.Streak, S.Calendar)) or op not in (">", ">=", "<", "<="):
        return None
    return repr(left.model_dump()), op, right


def _between(c1: S.Compare, c2: S.Compare) -> str | None:
    """Two comparisons of one value, one from below and one from above, read as a range."""
    b1, b2 = _bound(c1), _bound(c2)
    if not b1 or not b2 or b1[0] != b2[0]:
        return None
    lo, hi = (b1, b2) if b1[1] in (">", ">=") else (b2, b1)
    if lo[1] not in (">", ">=") or hi[1] not in ("<", "<="):
        return None
    v = c1.left if not isinstance(c1.left, S.Number) else c1.right
    with _phrase(v):
        k = V.kind(v)
        a, b = unit(lo[2], k), unit(hi[2], k)
        incl = {(">=", "<="): "both included", (">", "<"): "neither included", (">=", "<"): f"{a} included, {b} not", (">", "<="): f"{b} included, {a} not"}[(lo[1], hi[1])]
        return f"{value(v)} is between {a} and {b} ({incl})"


def conds(cs: list) -> list[str]:
    """The conditions of a list, each in words, with a value bounded from below and from above said once as a range."""
    return [t for t, _ in _conds(cs)]


def _conds(cs: list) -> list[tuple[str, S.Node | None]]:
    out, used = [], set()
    for i, c in enumerate(cs):
        if i in used:
            continue
        for j in range(i + 1, len(cs)):
            if j not in used:
                r = _between(c, cs[j])
                if r:
                    out.append((r, None))
                    used.add(j)
                    break
        else:
            out.append((condition(c), c))
    return out


def where(cs: list) -> str:
    return "; and ".join(conds(cs))


# ----------------------------------------------------------------------------- what is measured
def _pcts(ps: list[float]) -> str:
    return join([_nth(p) for p in ps]) + " percentiles"


def _nth(p: float) -> str:
    if p != int(p):
        return f"{num(p)}th"
    n = int(p)
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def measure(m: S.Node) -> str:
    if isinstance(m, S.Frequency):
        return f"how often {condition(m.outcome)}"
    if isinstance(m, S.Statistics):
        k = V.kind(m.value)
        if k == V.TIME and isinstance(m.value, (S.TimeOf, S.FirstTime)):
            return (f"the average, median, standard deviation (in minutes), earliest, latest and {_pcts(m.percentiles)} of the time of day "
                    f"(New York time) at which {_said_ny(lambda: event(m.value))}, over the sessions on which it happens")
        with _phrase(m.value):
            v = value(m.value)
        return (f"the average and median of {v}, with its standard deviation, smallest and largest values and {_pcts(m.percentiles)}, "
                f"and how often it is above, below and exactly at zero")
    if isinstance(m, S.TimeDistribution):
        b = m.bucket_minutes
        parts_ = f"{V.hhmm(570)} up to {V.hhmm(570 + b)}, {V.hhmm(570 + b)} up to {V.hhmm(570 + 2 * b)}, and so on to the close"
        if isinstance(m.value, (S.TimeOf, S.FirstTime)):
            what = _said_ny(lambda: event(m.value))
            return f"in which {b}-minute part of the day (New York time: {parts_}) {what}: the share of sessions for each"
        with _phrase(m.value):
            v = _said_ny(lambda: value(m.value))
        return f"in which {b}-minute part of the day (New York time: {parts_}) {v} falls: the share of sessions for each"
    if isinstance(m, S.Path):
        a, b = at(m.from_), at(m.to)
        rel = value(m.relative_to) if m.relative_to is not None else f"the price at {at(m.from_)}"
        return (f"the typical path of the price from {a} to {b}, in {m.step_minutes}-minute steps, as a percentage change from "
                f"{rel} (the average, the median and the middle half at each step)")
    if isinstance(m, S.Race):
        return (f"which happens first{window(m.from_, m.to) or ' during the session'}: the price {reaches(m.a)}, or the price {reaches(m.b)} "
                f"(counting also both in the same minute, and neither)")
    if isinstance(m, S.Rows):
        cols = []
        for c in m.columns:
            with _phrase(c.value):
                cols.append(f"\"{c.label}\" ({value(c.value)})")
        first = f"\"{m.columns[0].label}\"" if m.columns else "the first column"
        order = {"date": "oldest first", "date_desc": "newest first", "first_column": f"smallest {first} first (sessions without a value last)",
                 "first_column_desc": f"largest {first} first (sessions without a value last)"}[m.order]
        with_ = f", with the columns {join(cols)}" if cols else ""
        return f"the sessions themselves, one row each with its date{with_}, {order}, at most {_plural(m.limit, 'row')} (and how many there are in all)"
    if isinstance(m, S.Count):
        return "how many sessions that is, and what share of all sessions in the period"
    raise TypeError(f"no wording for {type(m).__name__}")


def period(p: S.Period | None, coverage: dict | None = None, minutes: bool = False) -> str:
    """The period in words. `coverage` ({"daily_first", "daily_last", "minutes_first"}, ISO dates) lets the open ends be said
    with dates; `minutes` says that the plan needs one-minute prices, which start later than the daily history."""
    cov = coverage or {}
    mf = cov.get("minutes_first")
    if p is None or (p.start is None and p.end is None):
        if minutes:
            return "over every stored session with one-minute prices" + (f" (from {mf})" if mf else "")
        if cov.get("daily_first") and cov.get("daily_last"):
            return f"over the whole stored history ({cov['daily_first']} to {cov['daily_last']})"
        return "over the whole stored history"
    a, b = p.start, p.end
    if a and b:
        if a.month == 1 and a.day == 1 and b.month == 12 and b.day == 31:
            out = f"in {a.year}" if a.year == b.year else f"from {a.year} through {b.year}"
        else:
            out = f"from {a.isoformat()} to {b.isoformat()}"
    elif a:
        out = f"since {a.year}" if (a.month, a.day) == (1, 1) else f"from {a.isoformat()} on"
    else:
        out = f"up to the end of {b.year}" if (b.month, b.day) == (12, 31) else f"up to {b.isoformat()}"
    if minutes and mf and (a is None or a.isoformat() < mf) and (b is None or b.isoformat() >= mf):
        out += f" (one-minute prices start on {mf}: any earlier session cannot be evaluated)"
    elif minutes and mf and b is not None and b.isoformat() < mf:
        out += f" (one-minute prices start only on {mf}: no session of this period can be evaluated)"
    return out


def split(s: S.Node) -> str:
    if isinstance(s, S.GroupBy):
        return f"separately for each {s.type}"
    k = V.kind(s.value)
    # a calendar year is a label, never a quantity: "below 2020", not "below 2,020" (users_r2 A17)
    is_year = isinstance(s.value, S.Calendar) and s.value.field == "year"
    edges = [str(int(e)) if is_year and float(e) == int(e) else unit(S.Number(value=e), k) for e in s.edges]
    cuts = [f"below {edges[0]}"] + [f"{a} up to {b} ({a} included)" for a, b in zip(edges, edges[1:])] + [f"{edges[-1]} or more"]
    with _phrase(s.value):
        v = value(s.value)
    return f"separately by {v}: {join(cuts)}"


def group(g: S.Group, i: int = 0, shared: bool | None = None) -> str:
    """One group of a comparison. `shared`: whether the study has conditions of its own (None: not known here)."""
    bits = []
    if g.where:
        bits.append(f"sessions where {where(g.where)}")
    elif g.period is not None and shared is False:
        bits.append("every session")
    else:
        bits.append({True: "every session that meets the study's conditions", False: "every session in the period",
                     None: "no condition of its own (every session the study selects)"}[shared])
    if g.period is not None:
        own = period(g.period)
        if g.where:
            bits.append(f"over this group's own period: {own}")
        else:
            bits[-1] += f" {own}"
    if g.measure is not None:
        bits.append(f"measuring {measure(g.measure)}")
    return f"[{g.label}] " + ", ".join(bits)


def _top_measure_used(p: S.Study) -> bool:
    return not (p.groups and all(g.measure is not None for g in p.groups))


def _said_ny(fn) -> str:
    """Words already said to be in New York time: no clock time inside them repeats it."""
    said = _CTX.get()["ny"]
    if said is None or said[0]:
        return fn()
    said[0] = True
    return fn()


@contextmanager
def _reading():
    with _ctx(ny=[False], zones=set(), terms=set(), frame="session", mixed=False):
        yield


def sentence(p: S.Node, coverage: dict | None = None) -> str:
    if isinstance(p, S.Backtest):
        return _bt_sentence(p, coverage)
    with _reading():
        head = f"On {p.symbol}, {period(p.period, coverage, V.uses_minutes(p))}"
        if p.where:
            head += f", on sessions where {where(p.where)}"
        ms = ([p.measure] if _top_measure_used(p) else []) + list(p.more_measures)
        out = head + (": " + "; and also ".join(measure(m) for m in ms) if ms else "")
        if p.split_by is not None:
            out += f", {split(p.split_by)}"
        if p.groups:
            out += (": " if out == head else ", ") + "compared between " + "; ".join(group(g, i, bool(p.where)) for i, g in enumerate(p.groups))
        return out + "."


def parts(p: S.Node, coverage: dict | None = None) -> list[dict]:
    """The reading cut into the pieces a person can point at. `path` is the place in the plan each piece comes from."""
    if isinstance(p, S.Backtest):
        return _bt_parts(p, coverage)
    out = [{"path": "symbol", "role": "instrument", "text": p.symbol},
           {"path": "period", "role": "period", "text": period(p.period, coverage, V.uses_minutes(p))}]

    def add(path: str, role: str, fn, x) -> None:
        with _reading():
            out.append({"path": path, "role": role, "text": fn(x)})

    for i, c in enumerate(p.where):
        add(f"where[{i}]", "condition", condition, c)
    if _top_measure_used(p):
        add("measure", "measure", measure, p.measure)
    for i, m in enumerate(p.more_measures):
        add(f"more_measures[{i}]", "measure", measure, m)
    if p.split_by is not None:
        add("split_by", "split", split, p.split_by)
    for i, g in enumerate(p.groups):
        add(f"groups[{i}]", "group", lambda x: group(x, i, bool(p.where)), g)
    for i, a in enumerate(p.assumptions):
        out.append({"path": f"assumptions[{i}]", "role": "assumption", "text": a})
    return out


# ----------------------------------------------------------------------------- a backtest
def _times(x: float) -> str:
    x = round(x, 10)
    return {2: "twice", 3: "three times", 4: "four times", 0.5: "half", 0.25: "a quarter of"}.get(x) or f"{num(x)} times"


def _share(x: float) -> str:
    """A fraction of an amount: "half", "30% of"."""
    x = round(x, 10)
    return {0.5: "half", 0.25: "a quarter of", 0.75: "three quarters of"}.get(x) or f"{num(round(x * 100, 8))}% of"


def _pct(x: float) -> str:
    return f"{num(round(x, 8))}%"


def _side(pos: S.Position) -> str | None:
    """"bought" when opening the position costs money and "sold" when it brings money in, as far as the legs alone say so:
    every leg bought (shares not short) or every leg sold (no shares); or every leg paired into a vertical spread (two legs of
    the same right, expiration and quantity on opposite sides, one strike set a distance from the other) and all the pairs
    agree. A call costs more the lower its strike, a put the higher. None when only the prices of the day can tell."""
    if all(l.side == "buy" for l in pos.legs) and pos.shares >= 0:
        return "bought"
    if all(l.side == "sell" for l in pos.legs) and pos.shares == 0:
        return "sold"
    if pos.shares:
        return None
    by, used, sides = {l.id.lower(): l for l in pos.legs}, set(), set()
    for l in pos.legs:
        s = l.strike
        o = by.get(s.leg.lower()) if isinstance(s, S.LegStrike) else None
        if o is None or {l.id, o.id} & used or o.right != l.right or o.side == l.side or o.quantity != l.quantity:
            continue
        d = s.points if s.points is not None else s.strikes
        if not d or o.expiration.model_dump() != l.expiration.model_dump():
            continue
        high, low = (l, o) if d > 0 else (o, l)
        dear = low if l.right == "call" else high
        sides.add("sold" if dear.side == "sell" else "bought")
        used |= {l.id, o.id}
    return sides.pop() if len(used) == len(pos.legs) and len(sides) == 1 else None


def strike(s: S.Node, legs: list[S.Leg], symbol: str, right: str) -> str:
    if isinstance(s, S.AtmStrike):
        atm = "the at-the-money strike" + (f" (the listed strike nearest {symbol}'s price at entry)" if _first_time("atm") else "")
        if s.points:
            return f"the listed strike nearest {money(abs(s.points))} {'above' if s.points > 0 else 'below'} {atm}"
        if s.strikes:
            return f"the listed strike {_plural(abs(s.strikes), 'strike')} {'above' if s.strikes > 0 else 'below'} {atm}"
        return atm
    if isinstance(s, S.DeltaStrike):
        return f"the strike whose delta is nearest {num(s.delta)} in size (a {num(round(s.delta * 100, 4))}-delta {right})"
    if isinstance(s, S.OtmStrike):
        up = (s.percent >= 0) == (right == "call")
        state = "out of the money" if s.percent >= 0 else "in the money"
        return f"the listed strike nearest {num(abs(s.percent))}% {'above' if up else 'below'} {symbol}'s price at entry ({num(abs(s.percent))}% {state})"
    if isinstance(s, S.LegStrike):
        ids = [l.id.lower() for l in legs]
        i = ids.index(s.leg.lower()) if s.leg.lower() in ids else -1
        ref = f"leg {i + 1}'s strike" if i >= 0 else f"the strike of a leg called {s.leg!r}"
        if not (s.points or s.strikes):
            return f"the same strike as {ref[:-len("'s strike")] if i >= 0 else 'that leg'}"
        if s.points is not None:
            return f"the listed strike nearest {money(abs(s.points))} {'above' if s.points > 0 else 'below'} {ref}"
        return f"the listed strike {_plural(abs(s.strikes), 'strike')} {'above' if s.strikes > 0 else 'below'} {ref}"
    if isinstance(s, S.FixedStrike):
        return f"the listed strike nearest {money(s.strike)}"
    if isinstance(s, S.PremiumStrike):
        return f"the strike whose option costs nearest {money(s.dollars)} a share ({money(round(s.dollars * 100, 6))} a contract) at entry"
    raise TypeError(f"no wording for {type(s).__name__}")


def expiration(e: S.Expiration) -> str:
    if e.days is not None:
        when = "expiring the same day as the entry" if e.days == 0 else f"expiring {_plural(e.days, 'calendar day')} after the entry"
    elif e.sessions is not None:
        when = "expiring on the entry session itself" if e.sessions == 0 else f"expiring {sessions(e.sessions)} after the entry (sessions, not calendar days)"
    elif e.weekday is not None:
        day = WEEKDAY[e.weekday]
        if e.weeks_ahead == 0:
            when = f"expiring on the {day} of the entry's own week (an entry on a {day} uses that same day)"
        elif e.weeks_ahead == 1:
            when = f"expiring on the {day} of the week after the entry's"
        else:
            when = f"expiring on the {day} of the week {e.weeks_ahead} weeks after the entry's"
    else:
        when = f"expiring on {e.date.isoformat()}"
    pick = {"exact": "and only that exact expiration (no trade when none is listed)",
            "nearest": "or else the nearest listed expiration (the later one on a tie)",
            "at_least": "or else the first listed expiration after it",
            "at_most": "or else the last listed expiration before it"}[e.picked()]
    return f"{when}, {pick}"


def leg(l: S.Leg, legs: list[S.Leg], symbol: str, with_expiry: bool = True) -> str:
    what = f"{'buy' if l.side == 'buy' else 'sell'} {l.quantity} {l.right}{'s' if l.quantity != 1 else ''}"
    out = f"{what} at {strike(l.strike, legs, symbol, l.right)}"
    return out + (f", {expiration(l.expiration)}" if with_expiry else "")


def position(pos: S.Position, symbol: str) -> str:
    one = _one_expiry(pos.legs)
    if len(pos.legs) == 1:
        body = leg(pos.legs[0], pos.legs, symbol)
    else:
        body = "; ".join(f"({i + 1}) {leg(l, pos.legs, symbol, not one)}" for i, l in enumerate(pos.legs))
        if one:
            body += f"; every leg {expiration(pos.legs[0].expiration)}"
    if pos.shares:
        body += f"; and {'buy' if pos.shares > 0 else 'sell short'} {abs(pos.shares):,} shares of {symbol}"
    return body


def _rule(r: S.PremiumRule, side: str | None, target: bool) -> str:
    verb = "take the profit" if target else "stop out"
    if r.dollars is not None:
        return f"{verb} when the {'gain' if target else 'loss'} reaches {money(r.dollars)} per unit"
    if side is None:
        if r.percent is not None:
            return f"{verb} when the {'gain' if target else 'loss'} reaches {_pct(r.percent)} of the premium paid or received at entry"
        return f"{verb} when the position's price reaches {_times(r.multiple)} its entry price"
    if side == "bought":
        m = r.multiple if r.multiple is not None else (1 + r.percent / 100 if target else 1 - r.percent / 100)
        pct = r.percent if r.percent is not None else abs(m - 1) * 100
        if target:
            return f"{verb} when it can be sold for {_times(m)} what was paid (a gain of {_pct(pct)} of it)"
        return f"{verb} when it is worth {_share(m)} what was paid (a loss of {_pct(pct)} of it)"
    m = r.multiple if r.multiple is not None else (1 - r.percent / 100 if target else 1 + r.percent / 100)
    pct = r.percent if r.percent is not None else abs(m - 1) * 100
    if target:
        back = "nothing" if round(m, 10) == 0 else f"{_share(m)} the credit received"
        return f"{verb} when it can be bought back for {back} (a gain of {_pct(pct)} of the credit)"
    return f"{verb} when buying it back costs {_times(m)} the credit received (a loss of {_pct(pct)} of the credit)"


def exit_rules(p: S.Backtest) -> list[tuple[str, object]]:
    """Each way the position ends, as (path, a function giving the words)."""
    x, sym = p.exits, p.symbol
    sides = {_side(pos) for pos in p.alternatives()}
    side = sides.pop() if len(sides) == 1 else None
    out = []
    if x.profit_target is not None:
        out.append(("exits.profit_target", lambda: _rule(x.profit_target, side, True)))
    if x.stop_loss is not None:
        out.append(("exits.stop_loss", lambda: _rule(x.stop_loss, side, False)))
    if x.underlying_up is not None:
        out.append(("exits.underlying_up", lambda: f"close it when {sym} has risen {_pct(x.underlying_up)} from its price at entry"))
    if x.underlying_down is not None:
        out.append(("exits.underlying_down", lambda: f"close it when {sym} has fallen {_pct(x.underlying_down)} from its price at entry"))
    if x.time is not None:
        if x.on_expiration_day:
            day = "the day its nearest leg expires"
        elif x.sessions_later:
            day = "the next session after the entry" if x.sessions_later == 1 else f"the {ordinal(x.sessions_later)} session after the entry day"
        else:
            day = "the entry day"
        t = x.time
        out.append(("exits.time", lambda: f"close it {at_phrase(t) + ' on ' + day if not (t.anchor == 'close' and t.minutes == 0) else 'at the close of ' + day}"))
    elif x.after_minutes is not None:
        out.append(("exits.after_minutes", lambda: f"close it {_plural(x.after_minutes, 'minute')} after the entry"))
    else:
        with_shares = any(pos.shares for pos in p.alternatives())
        out.append(("exits.hold_to_expiration", lambda: f"hold it to expiration, where it is settled at its value against {sym}'s official close"
                    + (" and its shares are sold at that close" if with_shares and all(pos.shares >= 0 for pos in p.alternatives()) else
                       " and its shares are closed at that close" if with_shares else "")))
    return out


def entry_times(p: S.Backtest) -> list[tuple[str, object]]:
    e = p.entry
    if e.trigger is not None:
        t = e.trigger
        return [("entry.trigger", lambda: f"when the price first {reaches(t.event)}{window(t.from_, t.to) or ' during the session'} (entering at the end of that one-minute bar)")]
    return [(f"entry.at[{i}]", lambda a=a: at_phrase(a)) for i, a in enumerate(e.at)]


def size(p: S.Backtest) -> str:
    z, acct = p.size, p.account
    of_account = "of the account as it stands at each entry" if acct.reinvest else "of the account's starting amount"
    rounding = ("rounded down, and at least one unit even when the budget covers less" if z.at_least_one
                else "rounded down, with no trade when the budget covers less than one unit")
    if z.type == "contracts":
        return f"{_plural(z.value, 'unit')} of the position per trade"
    if z.type.startswith("risk"):
        budget = money(z.value) if z.type == "risk_dollars" else f"{_pct(z.value)} {of_account}"
        basis = ("its largest possible loss at the prices of its entry (slippage counted, commissions not)" if z.basis == "max_loss"
                 else "its loss at the stop (the real loss can be larger when the price jumps through the stop)")
        return f"as many units as keep the amount at risk within {budget}, one unit's risk counted as {basis}; {rounding}"
    budget = f"{money(z.value)} of premium" if z.type == "premium_dollars" else f"{_pct(z.value)} {of_account}"
    return f"as many units as can be bought with {budget}, the premium paid at entry; {rounding}"


def account(a: S.Account) -> str:
    out = f"{money(a.capital)} at the start"
    if a.daily_loss_limit is not None:
        out += f"; no new entry in a session once the trades closed that session have lost {money(a.daily_loss_limit)} in total (open positions are not counted)"
    return out


def costs(c: S.Costs) -> str:
    com = f"{money(c.commission_per_contract)} commission per contract each time it is bought or sold" if c.commission_per_contract else "no commission"
    if c.slippage_percent or c.slippage_dollars:
        bits = ([f"{_pct(c.slippage_percent)}"] if c.slippage_percent else []) + ([f"{money(c.slippage_dollars)} a share ({money(round(c.slippage_dollars * 100, 6))} a contract)"] if c.slippage_dollars else [])
        slip = f"every option fill {join(bits, 'plus')} worse than the recorded price it is taken from" + (
            f", and never less than {money(c.slippage_at_least)} a share worse" if c.slippage_at_least else "")
    else:
        slip = "option fills at the recorded prices, with no slippage"
    return f"{com}; {slip}"


def _mode(p: S.Backtest, coverage: dict | None) -> tuple[str, str]:
    """The price source and why: the one the run decided (`coverage["price_mode"]`, strata.plan.backtest), else
    strata.plan.prices.price_mode, which reads the application's store only for a plan left to "auto" with every entry and exit
    at the close."""
    said = (coverage or {}).get("price_mode")
    return tuple(said) if said else price_mode(p)


def prices(p: S.Backtest, coverage: dict | None = None) -> str:
    mode, why = _mode(p, coverage)
    cov = coverage or {}
    if mode == "intraday":
        since = f", stored from {cov['option_trades_first']}" if cov.get("option_trades_first") else ""
        out = f"the recorded intraday option trades (one-minute bars{since}): targets and stops are looked at once a minute"
    elif mode == "end_of_day":
        out = "the end-of-day option quotes, one snapshot a session at the 16:00 close: the position is looked at once a day, at the close"
    else:
        out = "modeled (theoretical) option prices from a volatility estimate: an estimate, not recorded prices"
    return out + (f" (chosen because {why.split(', so ')[0]})" if p.prices == "auto" else " (as the plan asks)")


def _bt_period(p: S.Backtest, coverage: dict | None) -> str:
    if p.period.start is None and p.period.end is None:
        mode = _mode(p, coverage)[0]
        return {"intraday": "over every stored session with recorded intraday option trades",
                "end_of_day": "over every stored session with end-of-day option quotes",
                "modeled": "over the whole stored history"}[mode]
    return period(p.period, coverage)


def _bt_pieces(p: S.Backtest, coverage: dict | None) -> list[tuple[str, str, object]]:
    """(path, role, a function giving the words) for every piece of a backtest, in reading order. The words are made when the
    function is called, so that a reading says "New York time" once and each part read on its own says it again."""
    out: list[tuple[str, str, object]] = [("symbol", "instrument", lambda: p.symbol), ("period", "period", lambda: _bt_period(p, coverage))]
    if p.positions:
        for j, pos in enumerate(p.positions):
            out.append((f"positions[{j}]", "position", lambda pos=pos: f"[{pos.label}] {position(pos, p.symbol)}"))
            for i, c in enumerate(pos.when):
                out.append((f"positions[{j}].when[{i}]", "condition", lambda c=c: condition(c)))
    else:
        one = _one_expiry(p.legs)
        for i, l in enumerate(p.legs):
            out.append((f"legs[{i}]", "leg", lambda l=l: leg(l, p.legs, p.symbol, not one)))
        if one:
            out.append(("legs", "leg", lambda: f"every leg {expiration(p.legs[0].expiration)}"))
        if p.shares:
            out.append(("shares", "leg", lambda: f"{'buy' if p.shares > 0 else 'sell short'} {abs(p.shares):,} shares of {p.symbol}"))
    for path, t in entry_times(p):
        out.append((path, "entry", t))
    for i, c in enumerate(p.entry.where):
        out.append((f"entry.where[{i}]", "condition", lambda c=c: condition(c)))
    n = p.entry.max_open
    out.append(("entry.max_open", "entry", lambda: "one position at a time (nothing in this plan lets two be open together)" if n is None
                else f"at most {_plural(n, 'position')} open at a time (an entry that would go beyond that is skipped)"))
    for path, t in exit_rules(p):
        out.append((path, "exit", t))
    out.append(("size", "size", lambda: size(p)))
    out.append(("account", "account", lambda: account(p.account)))
    out.append(("costs", "costs", lambda: costs(p.costs)))
    out.append(("prices", "prices", lambda: prices(p, coverage)))
    if p.early_close in ("skip_day", "exit_at_close"):
        out.append(("early_close", "entry", lambda: early_close(p)))
    return out


def early_close(p: S.Backtest) -> str:
    """The plan's policy for sessions that close early, when it is not the default (V12 convention, section 5)."""
    if p.early_close == "skip_day":
        return ('on a session that closes early (13:00) no position is opened, and none that is planned to close on such a session '
                '(early closes: "skip_day")')
    if p.early_close == "exit_at_close":
        return ("on a session that closes early (13:00), an exit time that does not exist that day is replaced by that session's close, and the "
                'position is still opened (early closes: "exit_at_close")')
    return 'clock times mean themselves on a session that closes early (13:00): a time after it does not exist that day (early closes: "keep_times")'


def _one_expiry(legs: list[S.Leg]) -> bool:
    """Several legs with the same expiration rule: it is said once."""
    return len(legs) > 1 and len({repr(l.expiration.model_dump()) for l in legs}) == 1


def _bt_sentence(p: S.Backtest, coverage: dict | None) -> str:
    with _reading():
        pcs = [(path, role, fn) for path, role, fn in _bt_pieces(p, coverage)]
        said: dict[str, str] = {}

        def get(path: str) -> str:
            if path not in said:
                said[path] = next(fn for q, _, fn in pcs if q == path)()
            return said[path]

        out = [f"On {p.symbol}, {get('period')}."]
        if p.positions:
            alts = []
            for j, pos in enumerate(p.positions):
                when = f"; opened only when {where(pos.when)}" if pos.when else "; opened at every entry (no condition of its own)"
                alts.append(get(f"positions[{j}]") + when)
            out.append("At each entry, every one of these positions whose own condition holds is opened: " + "; ".join(alts) + ".")
        else:
            legs = [get(f"legs[{i}]") for i in range(len(p.legs))]
            body = legs[0] if len(legs) == 1 else "; ".join(f"({i + 1}) {t}" for i, t in enumerate(legs))
            rest = [get(q) for q, r, _ in pcs if r == "leg" and not q.startswith("legs[")]
            out.append("The position (one unit): " + "; ".join([body, *rest]) + ".")
        times = [get(q) for q, r, _ in pcs if r == "entry" and q not in ("entry.max_open", "early_close")]
        when = join(times) + (" (each time a separate entry)" if len(times) > 1 else "")
        cs = conds(p.entry.where)
        out.append(f"Opened {when}, " + (f"on sessions where {'; and '.join(cs)}" if cs else "on every session") + f"; {get('entry.max_open')}.")
        if any(q == "early_close" for q, _, _ in pcs):
            ec = get("early_close")
            out.append(ec[0].upper() + ec[1:] + ".")
        rules = [get(q) for q, r, _ in pcs if r == "exit"]
        last = rules[-1]
        out.append(("It ends at whichever comes first: " + "; ".join(rules[:-1]) + f"; otherwise {last}." if len(rules) > 1
                    else f"It has one way out, with no target and no stop: {last}."))
        out.append(f"Size: {get('size')}. Account: {get('account')}. Costs: {get('costs')}. Prices: {get('prices')}.")
        return " ".join(out)


def _bt_parts(p: S.Backtest, coverage: dict | None) -> list[dict]:
    out = []
    for path, role, fn in _bt_pieces(p, coverage):
        with _reading():
            out.append({"path": path, "role": role, "text": fn()})
    for i, a in enumerate(p.assumptions):
        out.append({"path": f"assumptions[{i}]", "role": "assumption", "text": a})
    return out


# ----------------------------------------------------------------------------- what a reader must know
def conventions(p: S.Node, coverage: dict | None = None) -> list[str]:
    """The standing definitions a reader needs for this plan, and no others. `coverage` as for `sentence` (the price source)."""
    out = ["A session is the regular trading day, 09:30 to 16:00 New York time (13:00 on an early close). Days before and after a split are compared in prices adjusted for it; no price is adjusted for dividends."]
    if V.uses_minutes(p):
        out.append("Anything measured at a time of day uses one-minute bars; a session without them cannot be evaluated and is counted apart.")
    if any(isinstance(n, (S.Reaches, S.Touches)) for _, n in V.walk(p)):
        out.append("\"Trades at or above\" a level means a one-minute bar's high reached it; when two things happen inside the same minute their order is unknown.")
    if V.uses_vix(p):
        out.append("The VIX is taken from its daily record; the default is its close on the previous session, which is what was known before the open.")
    if any(isinstance(n, S.At) and n.clock is not None and n.zone != S.NY for _, n in V.walk(p)):
        out.append("Times said in another zone are converted to New York time session by session, daylight saving included.")
    if isinstance(p, S.Study) and _reads_session_range(p):
        out.append("A session's open, high and low come from its one-minute bars when it has them, and from the daily record on the sessions "
                   "before the bars begin. The two records differ: the daily record's high and low include prints the bars do not show (often "
                   "at the previous close), and its open is at times the previous close, so a gap, a range or a touch of a level is met somewhat "
                   "more often on sessions without bars. A figure over both kinds of session mixes the two; a period that starts on the first "
                   "session with bars keeps to one.")
    if isinstance(p, S.Study) and _reads_across_sessions(p):
        out.append("On an ex-dividend date the price opens lower by about the dividend, and prices here are not adjusted for dividends: a gap "
                   "or a change from an earlier session that spans an ex-dividend date includes that drop.")
    if isinstance(p, S.Backtest):
        out += _bt_conventions(p, coverage)
    return out


def _whole_session(n) -> bool:
    return n.from_.anchor == "open" and n.from_.minutes == 0 and n.to.anchor == "close" and n.to.minutes == 0


def _reads_session_range(p: S.Node) -> bool:
    """Whether the plan reads a session's open, high or low, which section 3 takes from the minute bars on a whole minute
    session and from the daily record elsewhere (a whole-session highest/lowest or touches is the session's high or low)."""
    for _, n in V.walk(p):
        if isinstance(n, S.SessionValue) and n.type in ("open", "high", "low"):
            return True
        if isinstance(n, S.Price) and n.at.anchor == "open" and n.at.minutes == 0:
            return True
        if isinstance(n, (S.Extreme, S.Touches)) and _whole_session(n):
            return True
    return False


def _reads_across_sessions(p: S.Node) -> bool:
    """Whether the plan reads a price of another session (a previous close, a gap, a change over several sessions)."""
    for _, n in V.walk(p):
        if isinstance(n, (S.SessionValue, S.Price, S.Extreme)) and n.day != 0 and getattr(n, "type", "") != "volume":
            return True
        if isinstance(n, S.PeriodClose):
            return True
    return False


def ex_dividend_note(p: S.Node, selected: list[str], store=None) -> list[str]:
    """For a study that reads a price of another session: how many of its selected sessions (ISO dates) are ex-dividend
    dates of the instrument in the store's reference/corporate_actions, whose change from the previous session includes
    the dividend (prices are not adjusted for it). Nothing when none is, or when the store holds no dividends for it."""
    if not selected or not isinstance(p, S.Study) or not _reads_across_sessions(p):
        return []
    import polars as pl
    from strata.data.store import MarketStore
    try:
        ca = (store or MarketStore()).read_corporate_actions(p.symbol)
    except (AttributeError, OSError, pl.exceptions.PolarsError):
        return []  # a store without a reference folder (a test's stand-in) has no dividends to name
    ex = {d.isoformat() for d, a in zip(ca["ex_date"].to_list(), ca["action"].to_list()) if a == "dividend" and d is not None}
    n = sum(1 for d in selected if d in ex)
    if not n:
        return []
    return [f"{n:,} of the {len(selected):,} selected sessions {'is an ex-dividend date' if n == 1 else 'are ex-dividend dates'} of {p.symbol}: "
            f"on {'it' if n == 1 else 'them'} the change from the previous session includes the drop of about the dividend."]


def _bt_conventions(p: S.Backtest, coverage: dict | None = None) -> list[str]:
    mode = _mode(p, coverage)[0]
    x = p.exits
    out = []
    if mode == "intraday":
        out.append("Every option is bought or sold at its last recorded trade (from one-minute bars), made worse by the slippage in the plan.")
    elif mode == "end_of_day":
        out.append("Every option is bought or sold at its recorded end-of-day quote at the 16:00 close, made worse by the slippage in the plan.")
    else:
        out.append("Every option is bought or sold at a theoretical price from a volatility estimate, made worse by the slippage in the plan; no recorded price is used.")
    if x.profit_target or x.stop_loss or x.underlying_up or x.underlying_down:
        if mode == "end_of_day":
            out.append("Targets and stops are looked at once a day, at the close; a price can pass through a stop during the day and the loss is then larger than the stop.")
        else:
            out.append("Targets and stops are looked at once a minute; a price can jump through a stop between two looks, and the loss is then larger than the stop.")
    out.append("An option still open at its expiration is settled at its value against the underlying's official close that day"
               + (": an exit at the close of the day an option expires is that expiration, not a sale." if x.time is not None and x.time.anchor == "close" and x.time.minutes == 0 else "."))
    if any(pos.shares for pos in p.alternatives()):
        out.append("The shares of a position are bought and sold with its options, at the underlying's own price at that moment and with no "
                   "slippage or commission (the plan's costs are for options); when the options are settled at expiration the shares are "
                   "closed with them: at the same official close when nothing else closes them (held to expiration), or, when the plan's exit "
                   "closes the position at that close, at the underlying's price at the minute of that exit.")
    early = bool(not x.hold_to_expiration or x.profit_target or x.stop_loss or x.underlying_up or x.underlying_down)
    if early and any(len(pos.legs) > 1 for pos in p.alternatives()):
        out.append("A position's maximum loss is its loss at expiration. Closed before expiration, its legs are bought and sold at their own last recorded "
                   "prices, which were not made at the same moment, so a trade can lose more than that; the result counts such trades and says by how much.")
    if any(l.side == "sell" for pos in p.alternatives() for l in pos.legs):
        out.append("Early assignment of a sold option is not modelled.")
    side = next(("credit" if (r.multiple < 1) == (kind == "target") else "debit" for kind, r in (("target", x.profit_target), ("stop", x.stop_loss))
                 if r is not None and r.multiple is not None), None)
    if side:
        out.append(f"A target or stop written as a multiple of the entry price is written for a position opened for a {side}: a moment at which the recorded "
                   f"prices would open it for {'a debit' if side == 'credit' else 'a credit'} (or for nothing) is not traded, and such moments are counted and reported.")
    if mode == "intraday":
        out.append("An entry for which a leg has no recorded trade in the five minutes before it is not taken, and such entries are counted and reported; "
                   "so is an entry on a session whose option record is stored only in part.")
        out.append("An exit is made at the minute the plan's rule decides it when every leg has a trade in the five minutes before; otherwise it waits "
                   "for the first minute at which every leg has one. At the session's close it is made at each leg's last trade of the session, however "
                   "old, when every leg traded that session; when one did not, it is carried to the next session. An option still open at its expiration "
                   "is settled. Each trade says how its exit was made (at the planned time, from an older trade, later than planned, or settled), and "
                   "none but the first is counted as on time.")
        out.append("A position that still has no exit price when the stored prices end is left out of every figure and counted apart. A session and "
                   "contract that was never downloaded is not taken to mean that the contract did not trade: a result whose trades were held through "
                   "one is withheld until it is fetched.")
    elif mode == "end_of_day":
        out.append("An entry for which a leg has no usable quote that session is not taken, and such entries are counted and reported.")
    return out
