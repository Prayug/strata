"""What can be said about a plan before anything is calculated.

`check(plan)` returns the problems that make a plan impossible to calculate as written: a price compared with a percentage, a
window that ends before it starts, a clock time outside the session, a condition that does not look at the data. Each problem
names the place in the plan and says what to write instead, because the reader of these messages is usually a language model
that will correct its plan and try again. An empty list means the plan can be calculated; it does not mean the plan says what
the user asked (that is what the plain-English reading and the user are for).

Nothing here reads market data.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from typing import Iterator
from zoneinfo import ZoneInfo

from strata.plan import schema as S
from strata.plan.prices import INTRADAY_MAX_DAYS, all_at_close, far, max_days, price_mode

OPEN, CLOSE, EARLY_CLOSE = 570, 960, 780
_NY = ZoneInfo(S.NY)
_YEAR = [date(2025, 1, 1) + timedelta(days=i) for i in range(365)]  # a year of dates: every pairing of two zones' clock changes

PRICE, PERCENT, POINTS, TIME, COUNT, VOLUME, VIX, NUMBER = "price", "percent", "points", "time", "count", "volume", "vix", "number"
KIND_WORDS = {PRICE: "a price", PERCENT: "a percentage", POINTS: "a difference in points", TIME: "a time of day", COUNT: "a count of sessions",
              VOLUME: "a volume", VIX: "a VIX level", NUMBER: "a plain number"}
MAX_NODES, MAX_LOOKS = 300, 3


@dataclass(frozen=True)
class Problem:
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message}" if self.path else self.message


class PlanError(ValueError):
    """A plan that cannot be calculated as written. `problems` says where and why."""

    def __init__(self, problems: list[Problem]):
        self.problems = list(problems)
        super().__init__("; ".join(str(p) for p in self.problems))


# ----------------------------------------------------------------------------- moments
def minute_on(at: S.At, d: date, close: int = CLOSE) -> int | None:
    """The New York minute of day a moment falls on for the session dated `d`, or None when it is outside that session
    (docs/PLAN_CALCULATION.md, section 2). `close` is the session's closing minute."""
    if at.anchor == "open":
        t = OPEN + at.minutes
    elif at.anchor == "close":
        t = close + at.minutes
    else:
        hh, mm = (int(x) for x in at.clock.split(":"))
        t = None
        if at.zone == S.NY:
            t = hh * 60 + mm
        else:
            z = ZoneInfo(at.zone)
            for off in (0, -1, 1):
                ny = datetime.combine(d + timedelta(days=off), time(hh, mm), tzinfo=z).astimezone(_NY)
                if ny.date() == d:
                    t = ny.hour * 60 + ny.minute
                    break
    return None if t is None or t < OPEN or t > close else t


@lru_cache(maxsize=2048)
def _minutes(clock: str | None, zone: str, anchor: str | None, minutes: int) -> tuple[int | None, ...]:
    at = S.At(clock=clock, zone=zone, anchor=anchor, minutes=minutes)
    if anchor is not None or zone == S.NY:
        return (minute_on(at, _YEAR[0]),)
    return tuple(minute_on(at, d) for d in _YEAR)


def year_minutes(at: S.At) -> tuple[int | None, ...]:
    """The minute a moment resolves to on a regular (16:00) session: one entry when it is the same all year, else one per day of
    a sample year (a clock time said in a zone whose clocks change on other dates than New York's)."""
    return _minutes(at.clock, at.zone, at.anchor, at.minutes)


def ny_clock_minutes(at: S.At) -> list[int]:
    """Every New York minute of day a clock time said in another zone falls on over a year, most common first, whether or not it
    is inside the session. For the wording of a reading."""
    if at.clock is None:
        return []
    hh, mm = (int(x) for x in at.clock.split(":"))
    if at.zone == S.NY:
        return [hh * 60 + mm]
    z, seen = ZoneInfo(at.zone), {}
    for d in _YEAR:
        ny = datetime.combine(d, time(hh, mm), tzinfo=z).astimezone(_NY)
        m = ny.hour * 60 + ny.minute
        seen[m] = seen.get(m, 0) + 1
    return sorted(seen, key=lambda m: -seen[m])


def hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def stretch_outside(ny_minutes) -> str:
    """For the advice to test each stretch of a period as a plan of its own: the clause that says which New York times are outside
    the regular session, where there is nothing to test ("" when none is)."""
    out = [hhmm(m) for m in sorted(set(ny_minutes)) if not OPEN <= m <= CLOSE]
    return f"; a stretch at {' or '.join(out)} is outside the regular session: it has no such moment and nothing to test" if out else ""


def _window(f: S.At, t: S.At) -> str | None:
    """Why a window from one moment to another can never hold a bar, or None when it can."""
    a, b = year_minutes(f), year_minutes(t)
    n = max(len(a), len(b))
    pairs = [(a[i % len(a)], b[i % len(b)]) for i in range(n)]
    if all(x is None for x, _ in pairs):
        return _outside(f)
    if all(y is None for _, y in pairs):
        return _outside(t)
    if not any(x is not None and y is not None and x < y for x, y in pairs):
        return "the window ends at or before the moment it starts: `from` must be earlier in the session than `to`"
    return None


# the United States zones other than New York's: (zone, name, one of the four mainland time zones). Arizona and Hawaii do not change
# their clocks, so a time said there is a different New York time in summer and in winter
US_ZONES = (("America/Chicago", "Central", True), ("America/Denver", "Mountain", True), ("America/Los_Angeles", "Pacific", True),
            ("America/Phoenix", "Arizona", False), ("America/Anchorage", "Alaska", False), ("Pacific/Honolulu", "Hawaii", False))


def zones_inside(clock: str) -> list[tuple[str, str, bool, int]]:
    """The US zones (other than New York's) in which this clock time is ONE New York time all year, inside the regular session:
    (zone, name, mainland, New York minute). Written with such a zone it is accepted as an entry, a condition or an exit time (an
    exit time that is inside the session at two different New York times is refused: backtest.refusals)."""
    out = []
    for zone, name, mainland in US_ZONES:
        ms = set(ny_clock_minutes(S.At(clock=clock, zone=zone)))
        if len(ms) == 1 and OPEN <= next(iter(ms)) <= CLOSE:
            out.append((zone, name, mainland, ms.pop()))
    return out


def zones_partly_inside(clock: str) -> list[tuple[str, str, list[int]]]:
    """The US zones in which this clock time is a New York time that changes with the season, inside the session for at least part
    of the year: (zone, name, the New York minutes)."""
    out = []
    for zone, name, _ in US_ZONES:
        ms = sorted(set(ny_clock_minutes(S.At(clock=clock, zone=zone))))
        if len(ms) > 1 and any(OPEN <= m <= CLOSE for m in ms):
            out.append((zone, name, ms))
    return out


def _early(clock: str) -> str:
    """What to do with a clock time before 09:30 written with no zone: it is New York time, so outside the session; if the user said
    it with no zone, it was said in their own zone. A zone is shown as something to write only where writing it is accepted: inside the
    session after the open (at 09:30 itself, the open, no option has a recorded price yet and an entry there is refused)."""
    head = (". A time written with no zone is New York time; if the user said this time without a zone, it was said in their own zone, "
            "not New York's")
    inside = zones_inside(clock)
    usable = [z for z in inside if z[3] > OPEN]
    main = [z for z in inside if z[2]]

    def ex(z):
        return f'{{"clock": "{clock}", "zone": "{z[0]}"}} ({hhmm(z[3])} New York time)'

    at_open = [z for z in inside if z[3] == OPEN]
    opening = ("" if not at_open else
               f". In {_list([z[1] for z in at_open])} time {clock} is 09:30 New York time, the open itself, at which no option has a "
               "recorded price yet: on the recorded intraday prices an entry there (or an exit there on a later session) is refused, so "
               'it is not shown as something to write; if that zone was meant, the first moment with a price is 09:31, written "open+1"')
    others = [z for z in usable if not z[2]]
    also = f" ({_list([z[1] for z in others])} time also puts it inside the session: {_list([ex(z) for z in others])})" if others else ""
    if len(main) == 1 and main[0] in usable:
        # the guide's rule, learned on V10's held-out questions (a zone question nobody needed): with one mainland zone only, the time
        # is taken as that zone and the assumption is said; it is not asked
        return (f"{head}. Of the four mainland time zones (Eastern, Central, Mountain, Pacific) only {main[0][1]} time puts {clock} inside the "
                f"session{also}. Unless the user named another zone or the conversation shows where they are, take it as {main[0][1]} time "
                f"(the guide's rule): write {ex(main[0])} and say in `assumptions` that it was taken as {main[0][1]} time")
    if len(main) == 1:
        # the same rule when that one zone gives the open itself (06:30 Pacific): taken as that zone and said, not asked. What is
        # written is the open, which for an option trade is its first minute with a recorded price
        return (f"{head}. Of the four mainland time zones (Eastern, Central, Mountain, Pacific) only {main[0][1]} time puts {clock} inside the "
                f"session{opening}{also}. Unless the user named another zone or the conversation shows where they are, take it as "
                f'{main[0][1]} time (the guide\'s rule): write "open+1" for an option trade\'s entry or exit, or "open" where the underlying\'s '
                f"price at the open is meant, and say in `assumptions` that it was taken as {main[0][1]} time")
    if main:
        mu = [z for z in main if z in usable]
        return (f"{head}. {clock} is inside the session in several US zones ({_list([f'{z[1]} ({hhmm(z[3])} New York time)' for z in main])}): do "
                f'not guess: ask the user which zone they meant and write it as {{"clock": "{clock}", "zone": "<that zone>"}}, for example '
                f"{ex(mu[0])}{opening}")
    if inside:
        # a zone whose clocks never change (Hawaii, Arizona) can put it inside the session too, at a New York time that changes
        # with the season: "only" is said of the zones with one New York time all year, and the others are named
        seasonal = [z for z in zones_partly_inside(clock) if all(OPEN <= m <= CLOSE for m in z[2])]
        too = ("" if not seasonal else "; in " + _list([f"{z[1]} time it is {' or '.join(hhmm(m) for m in z[2])} New York time by the season" for z in seasonal])
               + ", inside the session all year")
        return (f"{head}. No mainland US time zone puts {clock} inside the session; at one New York time all year only "
                f"{_list([z[1] for z in inside])} time does" + (f" ({_list([ex(z) for z in usable])})" if usable else "")
                + f"{too}{opening}. Do not guess: ask the user which zone they meant")
    part = zones_partly_inside(clock)
    if part:
        said = _list([f"{z[1]} time it is {' or '.join(hhmm(m) for m in z[2])} New York time by the season, inside the session "
                      f"{'all year' if all(OPEN <= m <= CLOSE for m in z[2]) else 'for part of the year only'}" for z in part])
        return (f"{head}. No US zone puts {clock} inside the session at one New York time all year: in {said} (its clocks do not change, so "
                "the moment is a different New York time in summer and in winter; an exit time that is inside the session at two different "
                "New York times is refused). Do not guess: ask the user which zone they meant")
    return (f"{head}. No US zone from Central to Hawaii puts {clock} inside the session on any day of the year: it is outside the session "
            "whichever of them was meant, and cannot be tested; say so to the user")


def _outside(at: S.At) -> str:
    if at.clock is not None and at.zone != S.NY:
        ny = ", ".join(hhmm(m) for m in ny_clock_minutes(at))
        return f"{at.clock} in {at.zone} is {ny} New York time, outside the regular session (09:30 to 16:00 New York time)"
    if at.clock is not None:
        early = ""
        hh, mm = (int(x) for x in at.clock.split(":"))
        if hh * 60 + mm < OPEN:
            # the guide's rule for a time said without a zone: it was said in the user's own zone, never premarket by default
            early = _early(at.clock)
        return f"{at.clock} New York time is outside the regular session (09:30 to 16:00); premarket and after-hours prices are not stored{early}"
    return f"{abs(at.minutes)} minutes {'after the open' if at.anchor == 'open' else 'before the close'} is outside the regular session (it lasts 390 minutes)"


# ----------------------------------------------------------------------------- walking a plan
def children(node: S.Node) -> Iterator[tuple[str, S.Node]]:
    for name, f in type(node).model_fields.items():
        v = getattr(node, name)
        label = f.alias or name
        if isinstance(v, S.Node):
            yield label, v
        elif isinstance(v, list):
            for i, x in enumerate(v):
                if isinstance(x, S.Node):
                    yield f"{label}[{i}]", x


def walk(node: S.Node, path: str = "") -> Iterator[tuple[str, S.Node]]:
    yield path, node
    for label, child in children(node):
        yield from walk(child, f"{path}.{label}" if path else label)


def uses_minutes(node: S.Node) -> bool:
    """Whether calculating this needs one-minute bars on at least one session (so that sessions before 2016 cannot be used)."""
    for _, n in walk(node):
        if isinstance(n, (S.Vwap, S.WindowVolume, S.TimeOf, S.FirstTime, S.Before, S.Race, S.Path)):
            return True
        if isinstance(n, S.Price):
            if not (n.at.anchor is not None and n.at.minutes == 0):
                return True
        if isinstance(n, (S.Extreme, S.Touches)):
            if not (n.from_.anchor == "open" and n.from_.minutes == 0 and n.to.anchor == "close" and n.to.minutes == 0):
                return True
    return False


def uses_vix(node: S.Node) -> bool:
    return any(isinstance(n, S.Vix) for _, n in walk(node))


# ----------------------------------------------------------------------------- kinds of values
def _whole_minute(v: S.Node) -> bool:
    """A time of day that is a whole minute on every session: what a `time_distribution` counts (PLAN_CALCULATION.md section 8)."""
    return isinstance(v, (S.TimeOf, S.FirstTime))


def kind(v: S.Node) -> str:
    """What sort of number a value is. Never fails: a value that mixes kinds is reported by `check`."""
    if isinstance(v, S.Number):
        return NUMBER
    if isinstance(v, S.SessionValue):
        return VOLUME if v.type == "volume" else PRICE
    if isinstance(v, (S.Price, S.Extreme, S.Vwap, S.Level)):
        return PRICE
    if isinstance(v, S.WindowVolume):
        return VOLUME
    if isinstance(v, S.Change):
        if v.unit == "percent":
            return PERCENT
        return POINTS if PRICE in (kind(v.from_), kind(v.to)) else _same([kind(v.from_), kind(v.to)])
    if isinstance(v, S.Math):
        ks = [kind(x) for x in v.of]
        if v.op in ("abs", "negate"):
            return ks[0]
        if v.op == "subtract":
            return POINTS if ks == [PRICE, PRICE] else (PRICE if ks == [PRICE, POINTS] else (NUMBER if ks == [TIME, TIME] else _same(ks)))
        if v.op == "add":
            return PRICE if set(ks) == {PRICE, POINTS} and ks.count(PRICE) == 1 else _same(ks)
        if v.op in ("min", "max"):
            return _same(ks)
        if v.op == "multiply":
            real = [k for k in ks if k != NUMBER]
            return real[0] if len(real) == 1 else NUMBER
        if v.op == "divide":
            return ks[0] if ks[1] == NUMBER else NUMBER
    if isinstance(v, S.Vix):
        return VIX
    if isinstance(v, (S.Clock, S.TimeOf, S.FirstTime)):
        return TIME
    if isinstance(v, S.Streak):
        return COUNT
    if isinstance(v, S.Rolling):
        k = kind(v.value)
        return POINTS if v.stat == "std" and k == PRICE else k
    if isinstance(v, S.Calendar):
        return f"calendar:{v.field}"
    if isinstance(v, S.PeriodClose):
        return PRICE
    return NUMBER


def _same(ks: list[str]) -> str:
    real = [k for k in ks if k != NUMBER]
    return real[0] if real else NUMBER


def kind_word(k: str) -> str:
    return KIND_WORDS.get(k, "a calendar number (" + k.split(":")[-1].replace("_", " ") + ")")


def comparable(a: str, b: str) -> bool:
    if a == b:
        return True
    if NUMBER in (a, b):
        return TIME not in (a, b)
    return False


def _constant(v: S.Node) -> bool:
    return all(isinstance(n, (S.Number, S.Clock, S.At, S.Math, S.Level)) for _, n in walk(v))


# ----------------------------------------------------------------------------- the check
def check(plan: S.Node) -> list[Problem]:
    out: list[Problem] = []
    nodes = list(walk(plan))
    if len(nodes) > MAX_NODES:
        out.append(Problem("", f"the plan has {len(nodes)} parts; the most that is calculated in one go is {MAX_NODES}. Split the question"))
        return out
    for path, n in nodes:
        _node(path, n, out)
    for path, n in nodes:  # after every part has been looked at, so that a fixed comparison inside is the one message
        if isinstance(n, S.Frequency) and _constant_condition(n.outcome) and not _reported(path + ".outcome", out):
            out.append(Problem(path, "the outcome does not look at the data, so it is the same on every session"))
    _looks(plan, "", 0, out)
    _entry_anchors(plan, out)
    if isinstance(plan, S.Study):
        _study(plan, out)
    if isinstance(plan, S.Backtest):
        _backtest(plan, out)
    seen, uniq = set(), []
    for p in out:
        if (p.path, p.message) not in seen:
            seen.add((p.path, p.message))
            uniq.append(p)
    return uniq


def require(plan: S.Node) -> None:
    problems = check(plan)
    if problems:
        raise PlanError(problems)


def _mix(path: str, what: str, parts: list[tuple[str, S.Node]], out: list[Problem], allow_time_number: bool = False) -> None:
    ks = [(label, kind(v)) for label, v in parts]
    real = [(label, k) for label, k in ks if k != NUMBER]
    if len({k for _, k in real}) > 1:
        said = ", ".join(f"`{label}` is {kind_word(k)}" for label, k in real)
        out.append(Problem(path, f"{what} mixes different kinds of value: {said}. Compare like with like: a price with a price (use `level` to make "
                                 "a price from a percentage), a percentage with a number, a time of day with a `clock`"))
    elif real and real[0][1] == TIME and len(real) < len(ks) and not allow_time_number:
        out.append(Problem(path, f'{what} sets a time of day against a plain number: write the time as {{"type": "clock", "at": "10:30"}}'))


def _node(path: str, n: S.Node, out: list[Problem]) -> None:
    # A moment written as "entry" depends on the entry time: it is checked once per entry time by `_backtest`.
    if isinstance(n, S.At) and n.anchor != "entry" and all(m is None for m in year_minutes(n)):
        out.append(Problem(path, _outside(n)))
    if isinstance(n, (S.Extreme, S.WindowVolume, S.TimeOf, S.FirstTime, S.Touches, S.Before, S.Path, S.Race, S.Trigger)) and "entry" not in (n.from_.anchor, n.to.anchor):
        why = _window(n.from_, n.to)
        if why:
            out.append(Problem(path, why))
    if isinstance(n, S.Compare):
        _mix(path, "the comparison", [("left", n.left), ("right", n.right)], out)
        if _constant(n.left) and _constant(n.right):
            out.append(Problem(path, "both sides are fixed numbers, so this is the same on every session: one side must be something measured (a price, a change, a time)"))
        elif _same_node(n.left, n.right):
            out.append(Problem(path, "both sides are the same value, so this is the same on every session: compare it with something else (another session's figure, a level, a number)"))
        else:
            _calendar_never(path, n, out)
        if n.op in ("==", "!=") and PERCENT in (kind(n.left), kind(n.right)):
            out.append(Problem(path, "a percentage change is almost never exactly equal to a number: use >= or <= with the threshold meant, or `between`"))
    if isinstance(n, S.Between):
        _mix(path, "the range", [("value", n.value), ("low", n.low), ("high", n.high)], out)
        if _constant(n.value):
            out.append(Problem(path, "`value` is a fixed number, so this is the same on every session"))
        if isinstance(n.low, S.Number) and isinstance(n.high, S.Number) and n.low.value > n.high.value:
            out.append(Problem(path, f"the range runs from {n.low.value:g} down to {n.high.value:g}: `low` must not be above `high`"))
        else:
            _calendar_never(path, n, out)
    if isinstance(n, S.Change):
        ka, kb = kind(n.from_), kind(n.to)
        if TIME in (ka, kb) or ka.startswith("calendar") or kb.startswith("calendar"):
            out.append(Problem(path, "a change is measured between two prices (or two volumes, two VIX levels), not between times or calendar numbers; "
                                     "for minutes between two times use math `subtract`"))
        elif not comparable(ka, kb):
            out.append(Problem(path, f"a change must be between two values of the same kind: `from` is {kind_word(ka)}, `to` is {kind_word(kb)}"))
        elif n.unit == "percent" and PERCENT in (ka, kb):
            out.append(Problem(path, "a percent change of a percentage is not meaningful here: for the difference between two percentages use math `subtract`"))
        elif _same_node(n.from_, n.to):
            out.append(Problem(path, "`from` and `to` are the same value, so the change is always 0: measure from one moment or session to another"))
    if isinstance(n, S.Level) and kind(n.base) not in (PRICE,):
        out.append(Problem(path, f"a level is set off from a price (the open, the previous close, the price at a time); `base` is {kind_word(kind(n.base))}"))
    elif isinstance(n, S.Level) and n.percent is not None and n.percent <= -100:
        out.append(Problem(path, f"a level {abs(n.percent):g}% below a price is at or below zero, which no price reaches: write the distance meant (for 2% below, `percent` -2)"))
    if isinstance(n, (S.Reaches, S.Touches)) and kind(n.level) not in (PRICE, NUMBER):
        out.append(Problem(path, f'`level` must be a price (for 1% above the open write {{"type": "level", "base": {{"type": "open"}}, "percent": 1}}); it is {kind_word(kind(n.level))}'))
    if isinstance(n, S.Math):
        ks = [kind(x) for x in n.of]
        real = [k for k in ks if k != NUMBER]
        if n.op in ("add", "subtract", "min", "max") and len(set(real)) > 1 and not (set(real) == {PRICE, POINTS} and n.op in ("add", "subtract")):
            out.append(Problem(path, f"`{n.op}` mixes different kinds of value ({', '.join(kind_word(k) for k in real)})"))
        if n.op in ("add", "min", "max", "multiply") and TIME in real:
            out.append(Problem(path, f"`{n.op}` of a time of day is not meaningful; the only arithmetic on times is `subtract` (minutes between two times)"))
        if any(k.startswith("calendar") for k in real):
            out.append(Problem(path, "arithmetic on calendar numbers is not supported: compare the calendar value itself, or use the `weekday` and `month` conditions"))
        if n.op == "divide" and isinstance(n.of[1], S.Number) and n.of[1].value == 0:
            out.append(Problem(path, "this divides by 0, which has no value on any session: divide by the number meant"))
    if isinstance(n, S.TimeDistribution) and kind(n.value) != TIME:
        out.append(Problem(path, f"`value` must be a time of day (`time_of` the high or low, or `first_time` something happens); it is {kind_word(kind(n.value))}. "
                                 "For the distribution of a size use the measure `statistics`"))
    elif isinstance(n, S.TimeDistribution) and not _whole_minute(n.value):
        out.append(Problem(path, "`value` must be one time of day as it happened: `time_of` the high or low, or `first_time` something happens. "
                                 "For the average of a time over several sessions use the measure `statistics`"))
    elif isinstance(n, (S.Statistics, S.TimeDistribution)) and _constant(n.value):
        out.append(Problem(path, "`value` is a fixed number, the same on every session: measure something that changes from session to session (a change, a price, a time of day)"))
    if isinstance(n, S.Buckets):
        k = kind(n.value)
        if k == TIME:
            out.append(Problem(path, "to group by a time of day use the measure `time_distribution`; bucket edges are plain numbers"))
        elif _constant(n.value):
            out.append(Problem(path, "`value` is a fixed number, so every session falls in the same group: split by something measured on each session"))
    if isinstance(n, S.Path) and n.relative_to is not None and kind(n.relative_to) != PRICE:
        out.append(Problem(path, f"`relative_to` is the price the path is measured from (the open, the previous close); it is {kind_word(kind(n.relative_to))}"))
    if isinstance(n, S.Rolling):
        k = kind(n.value)
        if k == TIME and n.stat in ("sum", "std"):
            out.append(Problem(path, f"the {n.stat} of a time of day is not meaningful"))
        if _constant(n.value):
            out.append(Problem(path, "`value` is a fixed number: a rolling statistic needs something measured on each session"))
    if isinstance(n, (S.Weekday,)) and len(set(n.days)) != len(n.days):
        out.append(Problem(path, "a weekday is listed twice"))
    if isinstance(n, S.Rows):
        labels = [c.label.strip().lower() for c in n.columns]
        if len(set(labels)) != len(labels):
            out.append(Problem(path, "two columns have the same label"))
        if n.order.startswith("first_column") and not n.columns:
            out.append(Problem(path + ".order", f'the rows are ordered by the first column ("{n.order}"), and there is no column: add the column to order by, or order by "date"'))
    if isinstance(n, S.Race) and _same_node(n.a, n.b):
        out.append(Problem(path, "`a` and `b` are the same event, so neither can come first: race two different levels (for example +1% against -0.5%)"))
    if isinstance(n, S.Before) and _same_node(n.first, n.second):
        out.append(Problem(path, "`first` and `second` are the same event, so one can never come before the other: give two different levels"))
    if isinstance(n, S.Dates) and all(d.weekday() >= 5 for d in n.dates):
        out.append(Problem(path, "every one of these dates is a Saturday or a Sunday, when there is no session, so this never holds: give the trading days meant"))


def _constant_condition(c: S.Node) -> bool:
    return not any(isinstance(n, (S.SessionValue, S.Price, S.Extreme, S.Vwap, S.WindowVolume, S.Vix, S.TimeOf, S.FirstTime, S.Streak, S.Rolling, S.Calendar,
                                  S.Weekday, S.Month, S.Touches, S.Before, S.Dates, S.PeriodClose)) for _, n in walk(c))


def _same_node(a: S.Node, b: S.Node) -> bool:
    return type(a) is type(b) and a.model_dump(by_alias=True) == b.model_dump(by_alias=True)


# The values a calendar field can take on a session (trading days of a month: at most 23).
CALENDAR_RANGE = {"weekday": (1, 5), "month": (1, 12), "quarter": (1, 4), "day_of_month": (1, 31), "trading_day_of_month": (1, 23),
                  "trading_days_left_in_month": (0, 22)}
_FLIP = {">": "<", ">=": "<=", "<": ">", "<=": ">=", "==": "==", "!=": "!="}
_OP = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b, "<=": lambda a, b: a <= b, "==": lambda a, b: a == b, "!=": lambda a, b: a != b}


def _calendar_never(path: str, n: S.Node, out: list[Problem]) -> None:
    """A calendar number held against fixed numbers that it can never satisfy (weekday 6, month 13, day of month above 31)."""
    if isinstance(n, S.Compare):
        cal, num, op = (n.left, n.right, n.op) if isinstance(n.left, S.Calendar) else (n.right, n.left, _FLIP[n.op])
        if not (isinstance(cal, S.Calendar) and isinstance(num, S.Number)):
            return
        ok = lambda v: _OP[op](v, num.value)
    elif isinstance(n, S.Between) and isinstance(n.value, S.Calendar) and isinstance(n.low, S.Number) and isinstance(n.high, S.Number):
        cal = n.value
        ok = lambda v: n.low.value <= v <= n.high.value
    else:
        return
    if cal.field not in CALENDAR_RANGE:
        return
    lo, hi = CALENDAR_RANGE[cal.field]
    if not any(ok(v) for v in range(lo, hi + 1)):
        word = cal.field.replace("_", " ")
        out.append(Problem(path, f"the {word} of a session is a whole number from {lo} to {hi}, so this never holds: write a value in that range"
                                 + (" (1 is Monday, 5 Friday; there are no weekend sessions)" if cal.field == "weekday" else "")))


def _looks(n: S.Node, path: str, depth: int, out: list[Problem]) -> None:
    """Streaks, rolling statistics and `on_day` each look at other sessions afresh; three deep is the limit."""
    d = depth + (1 if isinstance(n, (S.Streak, S.Rolling, S.OnDay)) else 0)
    if d > MAX_LOOKS:
        out.append(Problem(path, f"streaks, rolling statistics and `on_day` are nested more than {MAX_LOOKS} deep; split the question into steps"))
        return
    for label, child in children(n):
        _looks(child, f"{path}.{label}" if path else label, d, out)


def _study(p: S.Study, out: list[Problem]) -> None:
    measures = [("measure", p.measure)] + [(f"more_measures[{i}]", m) for i, m in enumerate(p.more_measures)]
    if p.split_by is not None and any(isinstance(m, S.Rows) for _, m in measures):
        out.append(Problem("split_by", "a list of sessions cannot be split into groups: ask for the rows with the grouping value as a column, or measure something (`frequency`, `statistics`, `count`) per group"))
    for i, (path, m) in enumerate(measures):
        if any(_same_node(m, earlier) for _, earlier in measures[:i]):
            out.append(Problem(path, "this measure is written twice: leave the repeat out"))
    _conditions(p.where, "where", p.period, out, check_period=not any(g.period is not None for g in p.groups))
    for gi, g in enumerate(p.groups):
        _conditions(g.where, f"groups[{gi}].where", g.period or p.period, out)
        if any(_same_node(g.model_copy(update={"label": ""}), h.model_copy(update={"label": ""})) for h in p.groups[:gi]):
            out.append(Problem(f"groups[{gi}]", "this group has the same conditions, period and measure as an earlier one, so it would give the same figures: give each group its own conditions"))
    # A frequency whose outcome is one of the conditions that chose the sessions is 100% by construction.
    targets = [(p.where, measures)] + [(p.where + g.where, [(f"groups[{gi}].measure", g.measure)] if g.measure is not None else measures)
                                       for gi, g in enumerate(p.groups)]
    for where, ms in targets:
        for path, m in ms:
            if isinstance(m, S.Frequency) and any(_same_node(m.outcome, c) for c in where):
                out.append(Problem(path + ".outcome", "the outcome is one of the conditions that choose the sessions, so it holds on every one of them (100%): "
                                                      "measure something else, or move it out of `where`"))
    kinds = {type(g.measure or p.measure).__name__ for g in p.groups}
    if len(kinds) > 1:
        out.append(Problem("groups", "the groups measure different kinds of thing, so they cannot be set side by side: give every group the same kind of measurement, or ask two questions"))


def _reported(path: str, out: list[Problem]) -> bool:
    """Whether a problem has been reported at this place or inside it (so that one mistake gives one message)."""
    return any(q.path == path or q.path.startswith(path + ".") for q in out)


def _conditions(where: list, path: str, period: S.Period, out: list[Problem], check_period: bool = True) -> None:
    """Conditions that choose sessions: each must look at the data, and listed dates must fall in the period."""
    for i, c in enumerate(where):
        here = f"{path}[{i}]"
        if _reported(here, out):
            continue  # already reported (a comparison of two fixed numbers, say): one mistake, one message
        if _constant_condition(c):
            out.append(Problem(f"{path}[{i}]", "this condition does not look at the data, so it is the same on every session"))
        elif (check_period and isinstance(c, S.Dates) and c.day == 0 and any(d.weekday() < 5 for d in c.dates)
              and all((period.start and d < period.start) or (period.end and d > period.end) for d in c.dates)):
            out.append(Problem(f"{path}[{i}]", f"none of these dates falls in the period ({period.start or 'the first stored session'} to {period.end or 'the last'}), "
                                                "so no session is chosen: widen the period or give dates inside it"))


# ----------------------------------------------------------------------------- the moment of entry
def _in_conditions(path: str) -> bool:
    return path.startswith("entry.where[") or (path.startswith("positions[") and ".when[" in path)


def _entry_anchors(plan: S.Node, out: list[Problem]) -> None:
    """"entry" is the moment a backtest opens its position: it means something only inside the conditions that decide that
    entry, and only when the entry minute is fixed (`entry.at`, not a trigger)."""
    trigger = isinstance(plan, S.Backtest) and plan.entry.trigger is not None
    for path, n in walk(plan):
        if not (isinstance(n, S.At) and n.anchor == "entry"):
            continue
        if isinstance(plan, S.Study):
            out.append(Problem(path, '"entry" is the moment a backtest opens its position; a study has no entry. Write the time of day meant ("10:00", "open", "close-15")'))
        elif not _in_conditions(path):
            out.append(Problem(path, '"entry" (the moment the position is opened) can be used only in the entry conditions, `entry.where` and each position\'s `when`. '
                                     'Write a time of day here ("10:00", "open", "close")'))
        elif trigger:
            out.append(Problem(path, '"entry" cannot be used with a trigger: the minute of entry is not fixed, it is whenever the trigger happens. '
                                     'Write a time of day, or the trigger\'s own `from` time'))


@lru_cache(maxsize=2048)
def _day_minutes(clock: str | None, zone: str, anchor: str | None, minutes: int) -> tuple[tuple[int | None, ...], tuple[int | None, ...]]:
    """The minutes a moment resolves to over a sample year, on regular sessions and on early-close (13:00) sessions."""
    at = S.At(clock=clock, zone=zone, anchor=anchor, minutes=minutes)
    days = _YEAR[:1] if anchor is not None or zone == S.NY else _YEAR
    return tuple(minute_on(at, d) for d in days), tuple(minute_on(at, d, EARLY_CLOSE) for d in days)


def _pairs(a: S.At, b: S.At) -> list[tuple[int, int]]:
    """The minutes of two moments on the same session, over every day of a sample year and both lengths of session, where
    both fall inside the session."""
    out = []
    for x, y in zip(_day_minutes(a.clock, a.zone, a.anchor, a.minutes), _day_minutes(b.clock, b.zone, b.anchor, b.minutes)):
        n = max(len(x), len(y))
        out += [(x[i % len(x)], y[i % len(y)]) for i in range(n) if x[i % len(x)] is not None and y[i % len(y)] is not None]
    return out


def _same_moment(a: S.At, b: S.At) -> bool:
    return _day_minutes(a.clock, a.zone, a.anchor, a.minutes) == _day_minutes(b.clock, b.zone, b.anchor, b.minutes)


def _at_close(a: S.At) -> bool:
    """An entry or exit at the session's close: "close", or 16:00 New York time (no session has that minute on an early close)."""
    return (a.anchor == "close" and a.minutes == 0) or (a.anchor is None and year_minutes(a) == (CLOSE,))


def words(a: S.At) -> str:
    """A moment in a few words, for messages."""
    if a.anchor == "entry":
        return "the moment of entry" if not a.minutes else f"{-a.minutes} minutes before the entry"
    if a.anchor == "open":
        return "the open" if not a.minutes else f"{a.minutes} minutes after the open"
    if a.anchor == "close":
        return "the close" if not a.minutes else f"{-a.minutes} minutes before the close"
    return a.clock if a.zone == S.NY else f"{a.clock} {a.zone} time"


@dataclass(frozen=True)
class _Entry:
    at: S.At           # the moment, as written
    label: str         # how a message names it
    close: bool        # an entry at the close: the session's own close, high, low and volume are known
    trigger: bool


def _entry_times(p: S.Backtest) -> list[tuple[str, _Entry]]:
    if p.entry.trigger is not None:
        f = p.entry.trigger.from_
        return [("entry.trigger.from", _Entry(f, f"the start of the trigger window ({words(f)}), the earliest moment of entry", False, True))]
    return [(f"entry.at[{i}]", _Entry(a, words(a), _at_close(a), False)) for i, a in enumerate(p.entry.at)]


def _resolve(a: S.At, e: _Entry) -> S.At | None:
    """A moment with every "entry" replaced by the entry time (as `At.shifted` does for the run); None when it falls before
    the open."""
    if a.anchor != "entry" or e.trigger:
        return a
    try:
        return e.at.shifted(a.minutes)
    except ValueError:
        return None


# ----------------------------------------------------------------------------- what is known at the moment of entry
CALENDAR_FACTS = (S.Calendar, S.Weekday, S.Month, S.Dates)
LOOKS = (S.SessionValue, S.Price, S.Extreme, S.Vwap, S.WindowVolume, S.Vix, S.TimeOf, S.FirstTime, S.Touches, S.Before, S.PeriodClose)
WINDOWS = (S.Extreme, S.WindowVolume, S.TimeOf, S.FirstTime, S.Touches, S.Before)


def _own_day(n: S.Node) -> int:
    if isinstance(n, (S.Streak, S.Rolling)):
        return n.ending_day
    d = getattr(n, "day", 0)
    return d if isinstance(d, int) else 0


def _not_after(a: S.At, e: _Entry) -> bool:
    """Whether a moment of the entry session is at or before the entry, on every session it falls on."""
    if e.close or a.anchor == "entry":
        return True
    return all(x <= y for x, y in _pairs(a, e.at))


def _window_words(n: S.Node) -> str:
    span = f"from {words(n.from_)} to {words(n.to)}"
    if isinstance(n, S.Extreme):
        return f"the {n.type} price {span}"
    if isinstance(n, S.WindowVolume):
        return f"the volume {span}"
    if isinstance(n, S.TimeOf):
        return f"the time of the {n.what} {span}"
    if isinstance(n, S.FirstTime):
        return f"the first time the level is reached {span}"
    if isinstance(n, S.Touches):
        return f"whether the price touches the level {span}"
    return f"which level is reached first {span}"


def _unknown(n: S.Node, path: str, day: int, e: _Entry) -> list[tuple[str, str, str]]:
    """The parts of a condition not yet known at the entry: (path, what, what to write instead). The day offsets around a
    node add up (docs/PLAN_CALCULATION.md, section 3); only the outermost part that is not known is reported."""
    if isinstance(n, CALENDAR_FACTS):
        return []
    entry_ok = not e.trigger
    d = day + _own_day(n)
    if d > 0:
        if not any(isinstance(x, LOOKS) for _, x in walk(n)):
            return []
        return [(path, f"this looks {d} session{'s' if d > 1 else ''} ahead, which",
                 "entry conditions can look only at the entry session and earlier ones: use `day` 0 or below (-1 is the previous session)")]
    at_entry = ', the price at the entry (`{"type": "price", "at": "entry"}`)' if entry_ok else ""
    at_close = ', or enter at the close (`"at": ["close"]`)' if entry_ok else ""
    if isinstance(n, S.SessionValue):
        if d < 0 or n.type == "open" or e.close:
            return []
        if n.type == "volume":
            so_far = ', the volume so far (`{"type": "volume_between", "from": "open", "to": "entry"}`)' if entry_ok else ""
            return [(path, "the session's volume", f'use the previous session\'s volume (`"day": -1`){so_far}{at_close}')]
        return [(path, f"the session's {n.type}", f'use the previous session\'s {n.type} (`"day": -1`){at_entry}{at_close}')]
    if isinstance(n, (S.Price, S.Vwap)):
        if d < 0 or _not_after(n.at, e):
            return []
        what = "the price" if isinstance(n, S.Price) else "the VWAP"
        moment = ' ("entry" is the moment of entry itself, "entry-15" fifteen minutes before it)' if entry_ok else ""
        later = "or a later entry time" if entry_ok else "or start the trigger window later"
        before = "the entry" if entry_ok else "the start of the trigger window"
        return [(path, f"{what} at {words(n.at)}", f"use a moment at or before {before}{moment}, the previous session's figure (`\"day\": -1`), {later}")]
    if isinstance(n, WINDOWS):
        if d == 0 and not _not_after(n.to, e):
            end = ' (`"to": "entry"`)' if entry_ok else ""
            later = "or enter later" if entry_ok else "or start the trigger window later"
            return [(path, _window_words(n), f"end the window at or before the entry{end}, look at the previous session (`\"day\": -1`), {later}")]
        return [x for label, c in children(n) if not isinstance(c, S.At) for x in _unknown(c, f"{path}.{label}", d, e)]
    if isinstance(n, S.Vix):
        if d < 0 or n.field == "open":
            return []
        return [(path, f"the VIX {n.field} of the entry session",
                 'use the previous session\'s VIX close (`"day": -1`, the default) or the session\'s VIX open (`"field": "open"`)')]
    if isinstance(n, S.PeriodClose):
        if n.offset < 0:
            return []
        which = f"the {n.unit} the session is in" if n.offset == 0 else f"the {n.unit} {n.offset} {n.unit}s later"
        return [(path, f"the close of {which}", f'use `"offset": -1`, the last {n.unit} that has ended')]
    return [x for label, c in children(n) if not isinstance(c, S.At) for x in _unknown(c, f"{path}.{label}", d, e)]


def _moments_inside(n: S.Node, path: str, e: _Entry) -> list[tuple[str, str]]:
    """Moments written relative to the entry that fall outside the session, or windows that end before they start, for one
    entry time. With a trigger "entry" is refused outright (`_entry_anchors`)."""
    out = []
    if e.trigger:
        return out
    for p, x in walk(n, path):
        if isinstance(x, S.At) and x.anchor == "entry":
            r = _resolve(x, e)
            if r is None or all(m is None for m in year_minutes(r)):
                out.append((p, f"{words(x)} is outside the session (09:30 to 16:00 New York time): fewer minutes before the entry, or a later entry time"))
        elif isinstance(x, (S.Extreme, S.WindowVolume, S.TimeOf, S.FirstTime, S.Touches, S.Before)) and "entry" in (x.from_.anchor, x.to.anchor):
            f, t = _resolve(x.from_, e), _resolve(x.to, e)
            if f is not None and t is not None and any(m is not None for m in year_minutes(f)) and any(m is not None for m in year_minutes(t)):
                why = _window(f, t)
                if why:
                    out.append((p, why))
    return out


def _lookahead(p: S.Backtest, out: list[Problem]) -> None:
    conds = [(f"entry.where[{i}]", c) for i, c in enumerate(p.entry.where)]
    conds += [(f"positions[{j}].when[{k}]", c) for j, pos in enumerate(p.positions) for k, c in enumerate(pos.when)]
    found: dict[str, list] = {}  # path -> [what, remedy, [entry labels]]: one message per place, naming every entry time it fails at
    for _, e in _entry_times(p):
        for path, c in conds:
            for q, what in _moments_inside(c, path, e):
                found.setdefault(q, [what, None, []])[2].append(e.label)
            for q, what, remedy in _unknown(c, path, 0, e):
                found.setdefault(q, [what, remedy, []])[2].append(e.label)
    for q, (what, remedy, labels) in found.items():
        if remedy is None:  # the moment or window itself says what to write
            out.append(Problem(q, f"with the entry at {_list(labels)}, {what}"))
        elif what.endswith("which"):
            out.append(Problem(q, f"{what} is not known when the position is opened ({_list(labels)}): {remedy}"))
        elif p.entry.trigger is not None:
            out.append(Problem(q, f"{what} is not known yet at {_list(labels)}: {remedy}"))
        else:
            out.append(Problem(q, f"{what} is not known yet at the entry at {_list(labels)}: {remedy}"))
    t = p.entry.trigger
    if t is not None:
        e = _entry_times(p)[0][1]
        for q, what, remedy in _unknown(t.event.level, "entry.trigger.event.level", 0, e):
            out.append(Problem(q, f"the trigger's level must be known when its window starts ({words(t.from_)}), and {what} is not: {remedy}"))


def _list(xs: list[str]) -> str:
    xs = list(dict.fromkeys(xs))
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


# ----------------------------------------------------------------------------- a backtest
def _backtest(p: S.Backtest, out: list[Problem]) -> None:
    _lookahead(p, out)
    conds = [(f"entry.where", p.entry.where)] + [(f"positions[{j}].when", pos.when) for j, pos in enumerate(p.positions)]
    for path, where in conds:
        _conditions(where, path, p.period, out)
    _times(p, out)
    _overlap(p, out)
    for j, pos in enumerate(p.alternatives()):
        pre = f"positions[{j}]." if p.positions else ""
        who = f"in position {pos.label!r}, " if p.positions else ""
        _legs(p, pos, pre, out)
        _rules(p, pos, who, out)
        _size(p, pos, who, out)
    _prices(p, out)


def _times(p: S.Backtest, out: list[Problem]) -> None:
    x, entries = p.exits, _entry_times(p)
    for i, (path, e) in enumerate(entries):
        for _, earlier in entries[:i]:
            if _same_moment(e.at, earlier.at):
                out.append(Problem(path, f"{e.label} is the same entry time as {earlier.label}, written twice: leave the repeat out"))
                break
    if x.time is not None and x.sessions_later == 0 and (not x.on_expiration_day or any(_expires_on_entry_day(l) for pos in p.alternatives() for l in pos.legs)):
        when = "on the entry day" if not x.on_expiration_day else "on the expiration day, which is the entry day"
        if p.entry.trigger is not None:
            late = p.entry.trigger.to
            bad = [] if late.anchor == "entry" else [(a, b) for a, b in _pairs(x.time, late) if a < b]  # "entry" there is refused by itself
            if bad:
                out.append(Problem("exits.time", f"the position is closed at {words(x.time)} {when}, before the trigger window ends ({words(late)}), so a trigger late in the "
                                                 f"window would be entered after the exit: close at or after {words(late)}, or end the trigger window earlier"))
        else:
            late = [e for _, e in entries if any(a <= b for a, b in _pairs(x.time, e.at))]
            if late:
                sooner = "" if any(e.close for e in late) else "close it later in the session, or "
                out.append(Problem("exits.time", f"the position is closed at {words(x.time)} {when}, which is not after the entry at {_list([e.label for e in late])}: "
                                                 f"{sooner}close it on a later session (`\"sessions_later\": 1` with the time meant) or hold it to expiration"))
    if x.after_minutes is not None:
        starts = [(e.label, e.at) for _, e in entries] if p.entry.trigger is None else [(f"the end of the trigger window ({words(p.entry.trigger.to)})", p.entry.trigger.to)]
        late = [label for label, a in starts if a.anchor != "entry" and any(m is not None and m + x.after_minutes > CLOSE for m in year_minutes(a))]
        if late:
            out.append(Problem("exits.after_minutes", f"{x.after_minutes} minutes after an entry at {_list(late)} is after the session ends (16:00 New York time), and a "
                                                      "position is not carried overnight by `after_minutes`: for a hold of several sessions use `time` with "
                                                      "`sessions_later` (for example `\"time\": \"close\", \"sessions_later\": 1`), or fewer minutes"))


def _expires_on_entry_day(l: S.Leg) -> bool:
    e = l.expiration
    return (e.days == 0 or e.sessions == 0) and e.picked() in ("exact", "at_most")


def _can_outlive_entry_day(l: S.Leg) -> bool:
    e = l.expiration
    if e.days == 0 or e.sessions == 0:
        return e.picked() in ("nearest", "at_least")
    return True


def _overlap(p: S.Backtest, out: list[Problem]) -> None:
    if p.entry.max_open is not None:
        return
    x, why = p.exits, []
    times = []
    for a in p.entry.at:
        if not any(_same_moment(a, b) for b in times):
            times.append(a)
    if len(times) > 1:
        why.append(f"there are {len(times)} entry times a session")
    if x.sessions_later:
        why.append(f"a position is held for {x.sessions_later} session{'s' if x.sessions_later > 1 else ''}, past the next entry")
    if (x.hold_to_expiration or x.on_expiration_day) and any(_can_outlive_entry_day(l) for pos in p.alternatives() for l in pos.legs):
        why.append("a position is held to an expiration that can be after the entry day")
    if p.positions:
        why.append(f"there are {len(p.positions)} alternative positions, and more than one can be opened at the same entry")
    if why:
        out.append(Problem("entry.max_open", f"two positions can be open at once ({'; '.join(why)}), so say how many may be open together with `entry.max_open` "
                                             "(for example 1): an entry that would exceed the number is skipped, and the skipped entries are counted in the result"))


def _strike_key(l: S.Leg, by: dict[str, S.Leg]) -> tuple:
    """A leg's strike rule followed through `from_leg` to the rule it starts from, with the distance added up."""
    points, strikes, cur = 0.0, 0, l
    while isinstance(cur.strike, S.LegStrike):
        points += cur.strike.points or 0.0
        strikes += cur.strike.strikes or 0
        cur = by[cur.strike.leg.lower()]
    return (repr(cur.strike.model_dump()), round(points, 6), strikes)


def _expiry_key(l: S.Leg) -> tuple:
    return repr({**l.expiration.model_dump(), "pick": l.expiration.picked()})


def _legs(p: S.Backtest, pos: S.Position, pre: str, out: list[Problem]) -> None:
    by = {l.id.lower(): l for l in pos.legs}
    keys = [(_strike_key(l, by), l.right, _expiry_key(l)) for l in pos.legs]
    for i, l in enumerate(pos.legs):
        for j in range(i):
            if keys[i] != keys[j]:
                continue
            a = pos.legs[j]
            how = f" (a `from_leg` strike 0 away from leg {a.id!r} is its strike)" if isinstance(l.strike, S.LegStrike) else ""
            if a.side == l.side:
                out.append(Problem(f"{pre}legs[{i}]", f"leg {l.id!r} is the same option as leg {a.id!r}: same side, right, strike and expiration{how}. "
                                                      f"Write it once with `quantity` {a.quantity + l.quantity}"))
            else:
                part = "" if a.quantity == l.quantity else " in part"
                out.append(Problem(f"{pre}legs[{i}]", f"leg {l.id!r} {'buys' if l.side == 'buy' else 'sells'} the same option that leg {a.id!r} "
                                                      f"{'buys' if a.side == 'buy' else 'sells'} (same right, strike and expiration{how}), so the two cancel{part}: "
                                                      "remove the pair, or set a different strike or expiration for one of them"))
            break
    close_entries = [e.label for _, e in _entry_times(p) if e.close]
    x = p.exits
    for i, l in enumerate(pos.legs):
        path, e = f"{pre}legs[{i}].expiration", l.expiration
        if close_entries and _expires_on_entry_day(l):
            out.append(Problem(path, f"leg {l.id!r} expires on the entry day, and the position is opened at {_list(close_entries)}, when that option has already "
                                     "expired: choose an expiration at least one session later (`\"sessions\": 1`), or enter before the close"))
            continue
        if x.sessions_later and e.picked() in ("exact", "at_most"):
            most, least = max_days(e), _least_days(S.Expiration(sessions=x.sessions_later))
            if (e.sessions < x.sessions_later) if e.sessions is not None else (most is not None and most < least):
                when = f"{e.sessions} session{'s' if e.sessions != 1 else ''}" if e.sessions is not None else f"at most {most} days"
                out.append(Problem(path, f"leg {l.id!r} expires {when} after the entry, before the position is closed {x.sessions_later} sessions later: "
                                         "choose a later expiration, close it sooner, or close it on its expiration day (`\"on_expiration_day\": true`)"))
                continue
        if e.date is not None and p.period.start is not None and e.date < p.period.start:
            out.append(Problem(path + ".date", f"leg {l.id!r} expires on {e.date}, before the period starts ({p.period.start}), so no entry could use it: "
                                               "give an expiration counted from the entry (`days`, `sessions` or `weekday`), or a date inside the period"))


def _side(pos: S.Position) -> str | None:
    """"bought" when every leg is bought (and no shares are short), "sold" when every leg is sold (and there are no shares),
    None for a mixed position, whose debit or credit is known only trade by trade."""
    if all(l.side == "buy" for l in pos.legs) and pos.shares >= 0:
        return "bought"
    if all(l.side == "sell" for l in pos.legs) and pos.shares == 0:
        return "sold"
    return None


def _rules(p: S.Backtest, pos: S.Position, who: str, out: list[Problem]) -> None:
    side, t, s = _side(pos), p.exits.profit_target, p.exits.stop_loss

    def add(path: str, text: str) -> None:
        out.append(Problem(path, f"{who}every leg is {side}, {text}"))
    if side == "bought":
        if s is not None and s.percent is not None and s.percent >= 100:
            add("exits.stop_loss.percent", f"and a bought position can lose at most what it cost (100 percent of the premium), so a stop at {s.percent:g} "
                                           "percent is never reached: write a smaller percentage (50 is half the premium), or leave the stop out")
        if s is not None and s.multiple is not None and s.multiple > 1:
            add("exits.stop_loss.multiple", f"so the stop is below the price paid: `multiple` {s.multiple:g} would be a gain. "
                                            "For a stop at half the price paid write `multiple` 0.5")
        if t is not None and t.multiple is not None and t.multiple < 1:
            add("exits.profit_target.multiple", f"so the target is above the price paid: `multiple` {t.multiple:g} would be a loss. For a double write `multiple` 2")
    if side == "sold":
        if t is not None and t.percent is not None and t.percent > 100:
            add("exits.profit_target.percent", f"and a sold position can gain at most the credit received (100 percent), so a target of {t.percent:g} percent "
                                               "is never reached: write 100 or less (50 is half the credit)")
        if t is not None and t.multiple is not None and t.multiple > 1:
            add("exits.profit_target.multiple", f"so the target buys it back below the credit: `multiple` {t.multiple:g} would be a loss. "
                                                "For half the credit write `multiple` 0.5")
        if s is not None and s.multiple is not None and s.multiple < 1:
            add("exits.stop_loss.multiple", f"so the stop buys it back above the credit: `multiple` {s.multiple:g} would be a gain. "
                                            "For a stop at twice the credit write `multiple` 2")


def _size(p: S.Backtest, pos: S.Position, who: str, out: list[Problem]) -> None:
    z = p.size
    if z.type.startswith("risk") and z.basis == "max_loss":
        calls = sum((l.quantity if l.side == "buy" else -l.quantity) for l in pos.legs if l.right == "call") + pos.shares / 100
        why = None
        if calls < 0:
            why = "more calls are sold than bought (100 shares count as one bought call), so the loss has no limit as the price rises"
        elif len({_expiry_key(l) for l in pos.legs}) > 1:
            why = "its legs expire on different dates, so the most it can lose is not fixed when it is opened"
        if why:
            out.append(Problem("size", f"{who}the size is set by the most the position can lose (`basis` \"max_loss\"), and {why}: use a fixed number of contracts "
                                            "(`\"type\": \"contracts\"`), a premium-based size (`premium_dollars` or `premium_percent`), or `\"basis\": \"stop_loss\"` with a stop"))
    if z.basis == "stop_loss" and p.exits.stop_loss is None:
        out.append(Problem("size.basis", "the size is set by the loss at the stop (`basis` \"stop_loss\"), and the plan has no stop: add `exits.stop_loss`, or use `basis` \"max_loss\""))
    if z.type.startswith("premium") and all(l.side == "sell" for l in pos.legs) and pos.shares <= 0:
        out.append(Problem("size.type", f"{who}every leg is sold, so opening the position brings in a credit and costs nothing; a premium-based size has nothing to divide "
                                        "by: use a fixed number of contracts or a risk-based size (`risk_dollars`, `risk_percent`)"))


def _prices(p: S.Backtest, out: list[Problem]) -> None:
    mode, why = price_mode(p)
    if mode == "end_of_day" and not all_at_close(p):
        x, e = p.exits, p.entry
        where = [(f"entry.at[{i}]", f"the entry at {words(a)}") for i, a in enumerate(e.at) if not (a.anchor == "close" and a.minutes == 0)]
        if e.trigger is not None:
            where.append(("entry.trigger", "the trigger entry"))
        if x.after_minutes is not None:
            where.append(("exits.after_minutes", "the exit after a number of minutes"))
        elif x.time is not None and not (x.time.anchor == "close" and x.time.minutes == 0):
            where.append(("exits.time", f"the exit at {words(x.time)}"))
        legs = [l for pos in p.alternatives() for l in pos.legs if far(l.expiration, p.period.start)]
        dated = [l.expiration.date for l in legs if l.expiration.date is not None]
        auto = ' (with `"prices": "auto"`)' if p.prices == "end_of_day" else ""
        # an exit at the close of the entry session itself would not come after an entry at the close: it must be on a later one
        ways = ('enter and exit at the close (`"at": ["close"]`, and `"time": "close"` with `"sessions_later"` of 1 or more, or '
                f'`hold_to_expiration`), which needs end-of-day option quotes of {p.symbol} (describe_data says which instruments have them; '
                'where there are none, this cannot be tested as asked: tell the user)',)
        if not legs or len(dated) < len(legs):
            fixed = [l for l in legs if l.expiration.date is not None]
            ways += (f"or choose expirations within {INTRADAY_MAX_DAYS} days of the entry"
                     + (f" for every leg, including {_list([f'leg {l.id!r} (now dated {l.expiration.date})' for l in fixed])}" if fixed else "")
                     + f", for which the recorded intraday trades are used{auto}",)
        note = ""
        if dated:
            way, note = _later_start(p, legs, auto)
            ways += (way,) if way else ()
        if p.prices == "auto" and legs and all(l.expiration.sessions is not None and l.expiration.sessions <= 5 for l in legs):
            ways += ('or write `"prices": "intraday"`: the days on which the expiration is more than 7 days away then have no trade',)
        head = why if p.prices == "auto" else "the plan asks for the end-of-day option quotes"
        out.append(Problem(where[0][0], f"{head}; those are one snapshot a session at the 16:00 close, so every entry and the exit must be at the close, and "
                                        f"{_list([w for _, w in where])} {'is' if len(where) == 1 else 'are'} not. "
                                        + ("Either " + ", ".join(ways) if len(ways) > 1 else ways[0][0].upper() + ways[0][1:])
                                        + (f". {note}" if note else "")))
    if mode == "intraday":
        # a recorded price is an option's last trade in the five minutes BEFORE the moment, and options begin trading at 09:30:
        # at 09:30 itself nothing has traded, so an entry there could never be filled (every session would be a counted skip)
        why_not = ("no option has a recorded price at 09:30: a recorded price is the option's last trade in the five minutes before the moment, and options "
                   "begin trading at 09:30. The first moment of a session with recorded prices is 09:31: write \"open+1\" (or a later time), and say in "
                   "`assumptions` that the open was taken as 09:31")
        def at_the_open(what: str, a: S.At) -> str:
            if len(set(year_minutes(a))) == 1:  # the open on every session
                return f"the {what} at {words(a)} cannot be filled: {why_not}"
            # said in a zone whose clocks do not move with New York's, it is the open in part of the year only: "open+1" in its place
            # would move it on every other session too, to a time nobody asked for
            times = sorted(set(ny_clock_minutes(a)))
            ny = " or ".join(hhmm(m) for m in times)
            # a stretch in which the time is before the open or after the close has no such moment: written as that New York time it
            # would be refused as outside the session, so the advice must not send the model there
            nothing = stretch_outside(times)
            return (f"the {what} at {words(a)} is not one New York time all year ({ny}, depending on the date), and on the sessions where it is 09:30, "
                    "the open itself, no option has a recorded price yet, so it cannot be filled there. Do not write \"open+1\" in its place: that would "
                    "move it on every other session too. Either tell the user it cannot be tested as asked, or test each stretch of the period in which "
                    "it is one New York time as a plan of its own (each year's stretches separately; a stretch at 09:30 written \"open+1\", the first "
                    f"minute with a price{nothing}), saying so to the user")

        if p.entry.trigger is None:
            for i, a in enumerate(p.entry.at):
                if a.anchor != "entry" and any(m is not None and m <= OPEN for m in year_minutes(a)):
                    out.append(Problem(f"entry.at[{i}]", at_the_open("entry", a)))
        x = p.exits
        if x.time is not None and x.time.anchor != "entry" and (x.sessions_later or x.on_expiration_day) and any(m is not None and m <= OPEN for m in year_minutes(x.time)):
            out.append(Problem("exits.time", at_the_open("exit", x.time)))
    if p.prices == "intraday":
        for j, pos in enumerate(p.alternatives()):
            pre = f"positions[{j}]." if p.positions else ""
            for i, l in enumerate(pos.legs):
                e = l.expiration
                least = _least_days(e)
                if least is not None and least > INTRADAY_MAX_DAYS:
                    out.append(Problem(f"{pre}legs[{i}].expiration", f"`prices` \"intraday\" uses the recorded option trades, which exist only for expirations up to "
                                                                     f"{INTRADAY_MAX_DAYS} days out, and leg {l.id!r} always expires at least {least} days after the "
                                                                     "entry, so they cannot price it. Leave `prices` \"auto\": an instrument that has end-of-day "
                                                                     "quotes is then tested on those, with entry and exit at the close (describe_data says which "
                                                                     "instruments have them). Where there are none the request cannot be tested as asked: say so; a "
                                                                     "nearer expiration is a different trade, to be tested only if the user asks for it"))


def _later_start(p: S.Backtest, far_legs: list[S.Leg], auto: str) -> tuple[str, str]:
    """The way out by a later start of the period, for a plan held on end-of-day prices by legs with exact expiration dates. It is
    offered only when following it alone (or with the one change it names) makes every leg expire within 7 days of every entry:
    the latest far date minus 7 days must not be after any leg's date (no leg may expire before the period starts) nor after the
    period's end. Otherwise it says why no later start helps, never a date that would be refused again. (way, note): either may be ""."""
    def ids(ls: list[S.Leg]) -> str:
        return _list([repr(l.id) for l in ls])
    dated = [l for l in far_legs if l.expiration.date is not None]
    counted = [l for l in far_legs if l.expiration.date is None]
    last = max(dated, key=lambda l: l.expiration.date)
    start = last.expiration.date - timedelta(days=INTRADAY_MAX_DAYS)
    every = [l for pos in p.alternatives() for l in pos.legs if l.expiration.date is not None]
    first = min(every, key=lambda l: l.expiration.date)
    if first.expiration.date < start:
        return "", (f"A later start of the period does not help: leg {first.id!r} expires on {first.expiration.date} and leg {last.id!r} on "
                    f"{last.expiration.date}, more than {INTRADAY_MAX_DAYS} days apart, and the period may not start after a leg's expiration "
                    f"date, so the first entry is always more than {INTRADAY_MAX_DAYS} days before {last.expiration.date}. The recorded intraday "
                    f"trades can price exact dates at most {INTRADAY_MAX_DAYS} days apart")
    if p.period.end is not None and p.period.end < start:
        return "", (f"A later start of the period does not help: the period ends on {p.period.end}, more than {INTRADAY_MAX_DAYS} days before "
                    f"{last.expiration.date}, the expiration of leg {last.id!r}; on the recorded intraday trades every entry would have to be on "
                    f"{start} or later")
    also = ""
    if counted:
        also = (f" and also give leg{'s' if len(counted) != 1 else ''} {ids(counted)} an expiration within {INTRADAY_MAX_DAYS} days of the "
                f"entry ({'they are' if len(counted) != 1 else 'it is'} counted from each entry, so a later start alone leaves "
                f"{'them' if len(counted) != 1 else 'it'} beyond {INTRADAY_MAX_DAYS} days)")
    # the start that works is a bounded range: from the latest far date less 7 days, to the first leg's own date (the period may
    # not start after a leg has expired) or the period's end, whichever comes first
    upper = first.expiration.date if p.period.end is None else min(first.expiration.date, p.period.end)
    if upper == start:
        why = f"leg {first.id!r} expires that day" if upper == first.expiration.date else "the period ends that day"
        when = f"on {start} (it can start no later: {why})"
    else:
        when = f"on a day from {start} to {upper}"
    return (f"or start the period {when}{also}, so that no entry is more than {INTRADAY_MAX_DAYS} days before "
            f"{_list([str(d) for d in sorted({l.expiration.date for l in dated})])}; the recorded intraday trades are then used{auto}"), ""


def _least_days(e: S.Expiration) -> int | None:
    """The fewest calendar days there can be from an entry to this expiration (None for one exact date): n sessions span at
    least n days and a weekend for every five; a weekday `weeks_ahead` weeks on is at least a Friday-to-Monday gap away."""
    if e.days is not None:
        return e.days
    if e.sessions is not None:
        return e.sessions + 2 * (e.sessions // 5)
    if e.weekday is not None:
        return max(0, 7 * e.weeks_ahead - 4)
    return None

