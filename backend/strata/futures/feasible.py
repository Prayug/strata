"""What a plan's clock times, sizes and distances can never do, said before it runs (V14).

One check for the form, a saved result that is changed and the assistant: `plan.problems` asks here for all three. It takes the trade dates
the plan would read and asks where in the trading day each clock time of the plan falls on those dates (London and New York change their
clocks in different weeks, so it can differ from date to date). What fails on every date, or on more than half of them, is refused with what
to write instead; what fails on a few is allowed and said (`cautions`). No bar is read here: a hole in the data is the engine's business.
"""
from __future__ import annotations

import math
from collections import Counter
from datetime import date
from functools import lru_cache
from itertools import permutations
from typing import Iterator

from strata.futures import sessions
from strata.futures import types as T
from strata.futures.specs import round_to_tick
from strata.plan.validate import Problem

CLOSE = 23 * 60  # 17:00 New York in minutes after 18:00 the evening before: the daily halt begins, and no bar starts before the next 18:00
HALT = "the daily halt (17:00 to 18:00 New York time), when nothing trades"
MISMATCH = "the clocks of the city it names do not change with New York's"
WEEKDAYS = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday", "fri": "Friday"}


# ----------------------------------------------------------------------------- what the plan names, each with its place in it
def windows(node) -> list[tuple[str, T.Window]]:
    out: list[tuple[str, T.Window]] = []
    src, at = (node.entry, "entry") if node.kind == "futures_backtest" else (node.measure, "measure")
    for name in ("window", "of", "watch", "given", "then"):
        w = getattr(src, name, None)
        if isinstance(w, T.Window):
            out.append((f"{at}.{name}", w))
    if node.kind == "futures_study":
        ent = getattr(node.measure, "entries", None)
        if ent is not None and getattr(ent, "window", None) is not None:
            out.append(("measure.entries.window", ent.window))
        out += [(f"measure.windows[{i}]", w) for i, w in enumerate(getattr(node.measure, "windows", None) or [])]
    return out


def moments(node) -> list[tuple[str, T.Moment]]:
    out: list[tuple[str, T.Moment]] = []
    for path, w in windows(node):
        a, b = sessions.window_moments(w)
        out += [(f"{path}.start", a), (f"{path}.end", b)]
    if node.kind == "futures_backtest":
        if node.entry.type == "at_time":
            out.append(("entry.at", node.entry.at))
        if node.exits.flat_at is not None:
            out.append(("exits.flat_at", node.exits.flat_at))
    else:
        m = node.measure
        ent = getattr(m, "entries", None)
        if ent is not None and ent.type == "at_time":
            out.append(("measure.entries.at", ent.at))
        if getattr(m, "horizon", None) is not None and m.horizon.until is not None:
            out.append(("measure.horizon.until", m.horizon.until))
        if m.type == "opening_range":
            out += [("measure.start", m.start), ("measure.until", m.until)]
    return out


def distances(node) -> list[tuple[str, str, T.Distance]]:
    """(place, what it is in words, the distance)."""
    out: list[tuple[str, str, T.Distance]] = []
    if node.kind == "futures_backtest":
        e = node.exits
        if e.stop:
            out.append(("exits.stop", "a stop", e.stop))
        out += [(f"exits.targets[{i}].distance", "a target", t.distance) for i, t in enumerate(e.targets)]
        if e.trail:
            out.append(("exits.trail.distance", "a trailing stop", e.trail.distance))
            if e.trail.after:
                out.append(("exits.trail.after", "the move that starts the trailing stop", e.trail.after))
        if e.break_even:
            out.append(("exits.break_even.after", "the move that takes the stop to the entry", e.break_even.after))
        out += [(f"adds[{i}].after", "the move that adds contracts", a.after) for i, a in enumerate(node.adds)]
        if node.entry.type == "on_move":
            out.append(("entry.move", "the move that starts a trade", node.entry.move))
    else:
        for name, what in (("target", "a target"), ("stop", "a stop"), ("continuation", "the continuation"), ("reversal", "the reversal")):
            d = getattr(node.measure, name, None)
            if isinstance(d, T.Distance):
                out.append((f"measure.{name}", what, d))
    return out


# ----------------------------------------------------------------------------- the clock
@lru_cache(maxsize=100_000)
def _minute(clock: str, zone: str, d: date) -> int:
    """Minutes from 18:00 New York the evening before trade date d to this clock time on it."""
    t = sessions.resolve(T.Moment(clock=clock, zone=zone), d)
    return int((t - sessions.day_span(d)[0]).total_seconds() // 60)


def _ny(m: int) -> str:
    m = (18 * 60 + m) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def _times(node, bar: int, x: dict[str, tuple[T.Moment, int]]) -> Iterator[tuple[str, str, bool, str]]:
    """(place, rule, refused, words) of what the plan's clock times cannot do on a trade date on which they fall at these minutes."""
    def said(path: str) -> str:
        mo, m = x[path]
        return sessions.moment_text(mo) + ("" if mo.zone == T.NY else f" ({_ny(m)} in New York)")

    def at(path: str) -> int:
        return x[path][1]

    broken = set()
    for path, _ in windows(node):
        s, e = at(f"{path}.start"), at(f"{path}.end")
        if s >= CLOSE:
            broken.add(path)
            yield path, "halt", True, f"this window starts at {said(f'{path}.start')}, in {HALT}. Write a start before 17:00 New York time, or from 18:00 on."
        elif e <= s:
            broken.add(path)
            yield path, "order", True, (f"this window ends, at {said(f'{path}.end')}, before it starts, at {said(f'{path}.start')}: nothing is inside it. Write the earlier time first. "
                                        "A trade date runs from 18:00 the evening before to 17:00 New York time, so no window runs across 17:00 to 18:00.")
        elif e > CLOSE:
            broken.add(path)
            yield path, "halt", True, f"this window ends at {said(f'{path}.end')}, in {HALT}: it would never be complete. Write 17:00 New York time as its end."

    evening = "a trade date runs from 18:00 the evening before to 17:00 New York time, so "

    def after(path: str, end: str, what: str, first: int, words: str, fix: str) -> Iterator[tuple[str, str, bool, str]]:
        """The bar that starts at `first` must end by the moment `end`."""
        if at(end) > CLOSE:
            yield end, "halt", True, f"{said(end)} is in {HALT}: {what} cannot end then. Write 17:00 New York time, the last moment of a trade date, or leave it out."
        elif at(end) < bar:
            yield end, "begins", True, f"{said(end)} is when a trade date begins, so no bar of it has ended by then. Write 17:00 New York time for the end of a trade date."
        elif first + bar > at(end):
            lead = f"{evening}{said(end)} comes before {words}, not after it." if at(end) < 6 * 60 and at(end) < first else f"{words} leaves no bar before {said(end)}."
            yield end, "late", True, f"{lead} {fix}"

    if node.kind == "futures_backtest":
        ent, first = node.entry, None
        if ent.type == "at_time":
            first = at("entry.at")
            words = f"the entry at {said('entry.at')}"
            if first >= CLOSE:
                yield "entry.at", "halt", True, (f"{said('entry.at')} is in {HALT}: no trade could be entered. Write a time before 17:00 New York time, or from 18:00 on, "
                                                 "which is the evening the next trade date begins.")
                first = None
        elif ent.type == "every" and "entry.window" not in broken:
            first = at("entry.window.start")
            words = f"the first entry, at {said('entry.window.start')},"
        elif ent.type == "on_move" and "entry.window" not in broken:
            s, e = at("entry.window.start"), at("entry.window.end")
            need = ent.within_minutes + bar
            if e - s < need:
                yield "entry.window", "short", True, (f"this window is {e - s} minutes long, and a move within {ent.within_minutes} minutes is measured between two bars that both lie in it: "
                                                      f"it needs at least {need} minutes. Write a longer window or a shorter move.")
            elif s + need >= CLOSE:
                yield "entry.window", "last", True, "the first move could only be seen at 17:00 New York time, when nothing trades any more. Write an earlier window."
            else:
                first, words = s + need, f"the earliest entry, at {_ny(s + need)} New York time,"
        elif ent.type == "on_break" and not broken & {"entry.of", "entry.watch"}:
            from_ = max(at("entry.of.end"), at("entry.watch.start"))
            if from_ + bar > at("entry.watch.end"):
                yield "entry.watch", "over", True, _over(said, "entry")
            elif from_ + bar >= CLOSE:
                yield "entry.watch", "last", True, "the first break could only be seen at 17:00 New York time, when nothing trades any more. Write an earlier window."
            else:
                first, words = from_ + bar, f"the earliest entry, at {_ny(from_ + bar)} New York time,"
        if node.exits.flat_at is not None:
            fix = ('Write an earlier entry, a later flat time (17:00 New York time at the latest), or let the trade be held overnight, to the flat time of the next trade date '
                   '("overnight": true).')
            hold = node.exits.overnight
            yield from after("entry", "exits.flat_at", "a trade", 0 if first is None or hold else first, words if first is not None else "the entry", fix)
            if ent.type == "every" and first is not None and not hold and first + bar <= at("exits.flat_at") <= CLOSE:
                yield from _late_ones(first, at("entry.window.end"), ent.minutes, at("exits.flat_at") - bar, "exits.flat_at", f"the flat time is {said('exits.flat_at')}", "made")
        return

    m = node.measure
    ent, until = getattr(m, "entries", None), getattr(getattr(m, "horizon", None), "until", None)
    if ent is not None:
        first = words = None
        if ent.type == "at_time":
            first, words = at("measure.entries.at"), f"the entry at {said('measure.entries.at')}"
            if first >= CLOSE:
                yield "measure.entries.at", "halt", True, (f"{said('measure.entries.at')} is in {HALT}: there is no price to start from. Write a time before 17:00 New York time, or from 18:00 on, "
                                                           "which is the evening the next trade date begins.")
                first = None
        elif "measure.entries.window" not in broken:
            first, words = at("measure.entries.window.start"), f"the first entry, at {said('measure.entries.window.start')},"
        if until is not None:
            yield from after("measure.entries", "measure.horizon.until", "a path", 0 if first is None else first, words or "the entry", "Write an earlier entry or a later end (17:00 New York time at the latest).")
            if ent.type == "every" and first is not None and first + bar <= at("measure.horizon.until") <= CLOSE:
                yield from _late_ones(first, at("measure.entries.window.end"), ent.minutes, at("measure.horizon.until") - bar, "measure.horizon.until",
                                      f"the path is followed only to {said('measure.horizon.until')}", "used")
    elif m.type == "level_break" and not broken:
        if max(at("measure.of.end"), at("measure.watch.start")) + bar > at("measure.watch.end"):
            yield "measure.watch", "over", True, _over(said, "measure")
        elif at("measure.watch.start") < at("measure.of.end"):
            yield "measure.watch", "early", True, (f"the time watched starts, at {said('measure.watch.start')}, before the range whose high and low it watches is complete, at {said('measure.of.end')}: "
                                                   f"no such date is counted. Write a start at {said('measure.of.end')} or later.")
    elif m.type == "session_conditional" and not broken:
        if at("measure.then.start") < at("measure.given.end"):
            yield "measure.then", "overlap", True, (f"the second window starts, at {said('measure.then.start')}, before the first has ended, at {said('measure.given.end')}: it is not what came after it. "
                                                    "Write a second window that starts when the first has ended, or later.")
    elif m.type == "opening_range":
        s = at("measure.start")
        if s >= CLOSE or s + m.minutes > CLOSE:
            yield "measure.start", "halt", True, (f"the range of the {m.minutes} minutes from {said('measure.start')} runs into {HALT}. Write a start that leaves the whole range before 17:00 New York time.")
        else:
            yield from after("measure.start", "measure.until", "the day that follows the range", s + m.minutes, f"the range, complete at {_ny(s + m.minutes)} New York time,", "Write a later end or a shorter range.")
    elif m.type == "time_profile" and not broken:
        long = at("measure.window.end") - at("measure.window.start")
        if m.bucket_minutes > long:
            yield "measure.bucket_minutes", "short", True, f"a stretch of {m.bucket_minutes} minutes does not fit in a window of {long} minutes. Write a shorter stretch or a longer window."


def _over(said, at: str) -> str:
    return (f"the window watched has ended, at {said(f'{at}.watch.end')}, before one bar has traded after the window whose high and low it watches, which ends at {said(f'{at}.of.end')}. "
            "Write a later end for the window watched, or an earlier window to take the high and low from.")


def _late_ones(first: int, end: int, step: int, last: int, path: str, why: str, done: str) -> Iterator[tuple[str, str, bool, str]]:
    """The entries of a repeated rule that come after the last one that still leaves a bar."""
    late = first + ((last - first) // step + 1) * step
    if late < end:
        yield path, "some late", False, f"Entries from {_ny(late)} New York time on are not {done}: {why}."


def between_bars(mo: T.Moment, bar: int, begins: dict[int, int] | None, dates: list[date]) -> str | None:
    """Why no bar of `bar` minutes can begin or end at this time; None when one can. `begins`: when the stored bars do (store.begins): some files of hourly
    bars start at 09:30, 10:30 …, and then those are the times there are. Where no bar is stored around that time of day, or the bars are made here, the
    clock decides: a whole number of bars after the hour."""
    if begins and bar > T.ENTRY_GRACE_MINUTES and dates:
        at = Counter((_minute(mo.clock, mo.zone, d) + 18 * 60) % 1440 for d in dates).most_common(1)[0][0]
        inside = max(range(1, bar), key=lambda k: begins.get((at - k) % 1440, 0))
        most = begins.get((at - inside) % 1440, 0)
        if begins.get(at, 0) > most or begins.get((at - bar) % 1440, 0) >= max(most, 1):
            return None  # a bar begins then, or ends then
        if most and (at - inside) % bar:
            a, z = (f"{m % 1440 // 60:02d}:{m % 60:02d}" for m in (at - inside, at - inside + bar))
            smaller = [s for s in (30, 15, 10, 5) if s < bar and at % s == 0]
            return (f"{sessions.moment_text(mo)} falls inside one of the stored {bar}-minute bars: they start at {sessions.hours_of(begins)} New York time. "
                    f"Write {a} or {z}{'' if mo.zone == T.NY else ' New York time'}, or use bars of {smaller[0] if smaller else 1} minutes or less")
    if sessions.on_grid(mo, bar * 60):
        return None
    return f"{mo.clock} {mo.zone} is not on the {bar}-minute bar grid: write a time that is a whole number of bars after the hour, or a smaller `bar_minutes`"


def measured(node) -> list[tuple[str, T.Window]]:
    """The windows that count only when whole: not one in which entries (a backtest's break too) are looked for one by one, each at its own bar."""
    return [(path, w) for path, w in windows(node) if path not in ("entry.window", "entry.watch", "measure.entries.window")]


def spans(node) -> list[tuple[T.Moment, T.Moment]]:
    """The two moments of everything `measured`, and of the first minutes' range and what follows it."""
    out, m = [sessions.window_moments(w) for _, w in measured(node)], getattr(node, "measure", None)
    if m is not None and m.type == "opening_range":
        at = int(m.start.clock[:2]) * 60 + int(m.start.clock[3:5]) + m.minutes
        mid = T.Moment(clock=f"{at % 1440 // 60:02d}:{at % 60:02d}", zone=m.start.zone)
        out += [(m.start, mid), (mid, m.until)]
    return out


def beyond_bars(node, stored: list[tuple[int, dict[int, int]]], dates: list[date]) -> list[Problem]:
    """Windows that are longer than the stored day. A day whose bars do not reach both ends of a window is left out by name; where that is so on most days and
    a bar begins (ends) within the next bar, the plan is refused with the time there is, not answered from the few days left. `stored`: for each stored
    dataset read, the minutes of its bars and how many of them begin at each minute of the New York day."""
    out, bar = [], node.bar_minutes
    if bar <= T.ENTRY_GRACE_MINUTES or not dates:
        return out
    usual = lambda mo: Counter(_minute(mo.clock, mo.zone, d) for d in dates).most_common(1)[0][0]  # noqa: E731  (minutes after 18:00)
    for path, w in measured(node):
        start, stop = sessions.window_moments(w)
        long = usual(stop) - usual(start)
        for end, mo in ((False, start), (True, stop)):
            at, away = usual(mo) + 18 * 60, Counter()  # how many bars begin so many minutes after the start (end so many before the end), inside the window
            for size, begins in stored:
                for k in range(min(bar + 1 if size == bar else 2 * bar, long - size + 1)):
                    away[k] += begins.get((at - size - k if end else at + k) % 1440, 0)
            here = max((n for k, n in away.items() if k <= T.WINDOW_EDGE_MINUTES), default=0)
            most = max((n for k, n in away.items() if k > T.WINDOW_EDGE_MINUTES), default=0)
            if 2 * here >= most:
                continue
            k = min(k for k, n in away.items() if k > T.WINDOW_EDGE_MINUTES and 2 * n > most)
            real, city = at - k if end else at + k, "" if mo.zone == T.NY else " New York time"
            clock = lambda m: f"{m % 1440 // 60:02d}:{m % 60:02d}"  # noqa: E731
            write = f"{clock(real)}{city}"
            if real % bar and all(size != bar for size, _ in stored):  # bars made here begin on the clock
                write = f"{clock((real if end else real + bar - 1) // bar * bar)}{city}, use bars of {next((x for x in (30, 15, 10, 5) if x < bar and real % x == 0), 1)} minutes or less"
            out.append(Problem(f"{path}.{'end' if end else 'start'}", f"{'On most days no' if here else 'No'} stored bar {'ends' if end else 'begins'} at {sessions.moment_text(mo)}"
                               f"{f' ({clock(at)} in New York)' if city else ''}: the {'last one before it ends' if end else 'first one after it begins'} at {clock(real)}{city}, "
                               f"so {'mostly' if here else 'only'} a shorter window could be measured. Write {write}, or import bars that {'go on longer' if end else 'begin earlier'}"))
    return out


def _by_clock(node, dates: list[date]) -> list[tuple[dict[str, tuple[T.Moment, int]], list[date]]]:
    """The trade dates, grouped by where the plan's clock times fall in them."""
    ms = moments(node)
    out: dict[tuple, list[date]] = {}
    for d in dates:
        out.setdefault(tuple(_minute(mo.clock, mo.zone, d) for _, mo in ms), []).append(d)
    return [({path: (mo, k) for (path, mo), k in zip(ms, key)}, ds) for key, ds in out.items()]


def clock_times(node, dates: list[date]) -> tuple[list[Problem], list[str]]:
    """What the plan's clock times cannot do on these trade dates: refused, and allowed but said."""
    found: dict[tuple, list] = {}
    for x, ds in _by_clock(node, dates):
        for path, rule, refuse, words in _times(node, node.bar_minutes, x):
            hit = found.setdefault((path, rule, refuse), [[], words, 0])
            hit[0] += ds
            if len(ds) > hit[2]:  # the words of the kind of day most of the failing dates are
                hit[1], hit[2] = words, len(ds)
    bad, said = [], []
    for (path, _, refuse), (ds, words, _) in found.items():
        some = f"{len(ds)} of the {len(dates)} trade dates"
        if refuse and 2 * len(ds) > len(dates):
            bad.append(Problem(path, words[0].upper() + words[1:] + (f" This is so on {some}: {MISMATCH}." if len(ds) < len(dates) else "")))
        elif refuse:
            ds = sorted(ds)
            said.append(f"On {some} ({ds[0]}{f' to {ds[-1]}' if len(ds) > 1 else ''}) this plan cannot run as written, because {MISMATCH}: {words}")
        else:
            said.append(words if len(ds) == len(dates) else f"On {some}: {words}")
    return bad, said


# ----------------------------------------------------------------------------- the period
def no_dates(node, ch: dict, dates: list[date]) -> list[Problem]:
    """The period (or the weekdays) asked holds no trade date with bars."""
    if dates:
        return []
    p, stored = node.period, ch["stored_dates"]
    if ch["dates"]:
        names = " or ".join(WEEKDAYS[w] for w in node.weekdays)
        return [Problem("weekdays", f"none of the {len(ch['dates'])} trade dates with bars in this period is a {names}: write other weekdays or a longer period")]
    span = f"{ch['id']} at this bar size is stored from {ch['first']} to {ch['last']} (trade dates)"
    if ch.get("front_from") and p.start is None and stored[-1] < ch["front_from"] and (p.end is None or p.end >= stored[0]):
        return [Problem("period", f"{span}, all before {ch['front_from']}, when it becomes the contract most of the market trades. To use its earlier, thinly traded bars, write the first trade date in `period`")]
    before = max((d for d in stored if p.start is not None and d < p.start), default=None)
    after = min((d for d in stored if p.end is not None and d > p.end), default=None)
    if before and after:
        asked = f"from {p.start} to {p.end}" if p.start != p.end else f"on {p.start}"
        why = " (a weekend)" if all(date.fromordinal(k).weekday() >= 5 for k in range(p.start.toordinal(), p.end.toordinal() + 1)) else ""
        return [Problem("period", f"there is no trade date with bars {asked}{why}: the nearest are {before} and {after}. Change `period`")]
    return [Problem("period", f"{span}; the period asked has no bars: change `period` or leave it out")]


# ----------------------------------------------------------------------------- distances, holding times and sizes
def _num(v: float) -> str:
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def _cash(v: float) -> str:
    return f"${v:,.2f}".removesuffix(".00")


def _points(d: T.Distance, spec) -> float | None:
    """The distance in points when it is the same on every trade (points or ticks), as the engine rounds it."""
    raw = d.points if d.points is not None else d.ticks * spec.tick_size if d.ticks is not None else None
    return None if raw is None else max(spec.tick_size, round_to_tick(raw, spec.tick_size))


def steps(node, spec) -> list[Problem]:
    """Distances under one tick, and stretches of time that are not a whole number of bars."""
    out, bar = [], node.bar_minutes
    tick = f"one tick ({_num(spec.tick_size)} point{'s' if spec.tick_size != 1 else ''} for {node.symbol})"
    for path, what, d in distances(node):
        if d.points is not None and d.points < spec.tick_size - 1e-12:
            out.append(Problem(path, f"{what} of {d.points:g} points is less than {tick}, the smallest step its price can move: write {_num(spec.tick_size)} or more"))
    times = [("exits.max_minutes", "the longest holding time", node.exits.max_minutes)] if node.kind == "futures_backtest" else []
    if node.kind == "futures_study":
        m = node.measure
        if m.type == "time_to_move":
            out += [Problem(f"measure.moves[{i}]", f"a move of {x:g} points is less than {tick}: write {_num(spec.tick_size)} or more") for i, x in enumerate(m.moves) if 0 < x < spec.tick_size - 1e-12]
            out += [Problem(f"measure.moves[{i}]", "a move is at most 1,000,000 points") for i, x in enumerate(m.moves) if not x <= 1_000_000]
        times = [("measure.horizon.minutes", "the time a path is followed", getattr(getattr(m, "horizon", None), "minutes", None)),
                 ("measure.entries.minutes", "the time between two entries", getattr(getattr(m, "entries", None), "minutes", None)),
                 ("measure.minutes", "the length of the range", m.minutes if m.type == "opening_range" else None),
                 ("measure.bucket_minutes", "the length of a stretch", m.bucket_minutes if m.type == "time_profile" else None)]
    for path, what, v in times:
        if v is None or v % bar == 0:
            continue
        near = " or ".join(str(k) for k in (v // bar * bar, (v // bar + 1) * bar) if k)
        short = f"shorter than one {bar}-minute bar: it must be a whole number of {bar}-minute bars" if v < bar else f"not a whole number of {bar}-minute bars"
        out.append(Problem(path, f"{what}, {v} minute{'s' if v != 1 else ''}, is {short}. Write {near}, or a smaller bar size"))
    return out


def too_far(node, spec, lowest: float | None) -> list[Problem]:
    """Distances as large as the price itself. Nothing trades below zero, so a stop that far under a price is no stop, and a study with one says that
    its target came first every time. `lowest`: the lowest price on the dates the plan reads; one at or below zero makes nothing impossible."""
    if lowest is None or lowest <= 0:
        return []
    ways = [(path, what, _points(d, spec)) for path, what, d in distances(node)]
    if node.kind == "futures_study" and node.measure.type == "time_to_move":
        ways += [(f"measure.moves[{i}]", "a move", x) for i, x in enumerate(node.measure.moves)]
    return [Problem(path, f"{what} of {x:,.10g} points is as far as the price itself: on the dates read {node.symbol} trades as low as {lowest:,.2f}, and it would have to fall to zero. "
                          "Write a smaller distance") for path, what, x in ways if x is not None and lowest <= x <= 1_000_000]


def closes(contracts: int, targets: list[T.Target]) -> list[int] | None:
    """How many contracts each target closes, in the plan's order, when all are reached: the engine's rule (round(share x contracts), at least one,
    never more than is open; the nearest target first). None when the targets are in different units: which is nearer is not known."""
    unit = {next(k for k in ("points", "ticks", "percent", "atr") if getattr(t.distance, k) is not None) for t in targets}
    if len(unit) > 1:
        return None
    k = unit.pop()
    return _closes(contracts, targets, sorted(range(len(targets)), key=lambda i: getattr(targets[i].distance, k)))


def _closes(contracts: int, targets: list[T.Target], order) -> list[int]:
    left, out = contracts, [0] * len(targets)
    for i in order:
        out[i] = min(left, max(1, math.floor(targets[i].fraction * contracts + 0.5)))
        left -= out[i]
    return out


def sizes(node, spec) -> list[Problem]:
    """Targets a whole number of contracts cannot fill, and sizes the plan's own limits never let in."""
    out: list[Problem] = []
    e, a, n = node.exits, node.account, node.size.contracts
    if n is not None and a.max_contracts is not None and n > a.max_contracts:
        out.append(Problem("size.contracts", f"a trade of {n} contracts can never be opened under a limit of {a.max_contracts}: write a size of {a.max_contracts} or less, or a higher limit"))
    if n is not None and e.targets:
        most = n + sum(x.contracts for x in node.adds)  # with scaling in a target closes its share of all that were bought
        have = f"{most} contract{'s' if most != 1 else ''}"
        small = [i for i, t in enumerate(e.targets) if t.fraction * most < 0.75 - 1e-9]  # a third written 0.33 of 3 contracts is one contract
        if small:
            f, least = e.targets[small[0]].fraction, min(e.targets[i].fraction for i in small)
            out.append(Problem(f"exits.targets[{small[0]}].fraction", f"{_num(100 * f)}% of {have} is less than one whole contract, the least that can be closed: this target would close "
                                                                      f"{_num(100 / most)}% of the trade. Write a size of {max(math.ceil(0.75 / least - 1e-9), round(1 / least))} contracts or more, or one target for the whole trade"))
        if not out and len(e.targets) > 1:
            got = closes(most, e.targets)
            tries = [got] if got is not None else [_closes(most, e.targets, o) for o in permutations(range(len(e.targets)))]
            if all(0 in x for x in tries):
                i = tries[0].index(0)
                out.append(Problem(f"exits.targets[{i}].fraction", f"with {have} the nearer targets already close the whole trade, so this target is never reached: each target closes a whole number "
                                                                   "of contracts. Write more contracts or fewer targets"))
    stop = _points(e.stop, spec) if e.stop is not None else None
    if n is None and stop is not None:
        c = node.costs
        comm = c.commission_per_side if c.commission_per_side is not None else spec.commission_per_side
        one = stop * spec.multiplier + c.slippage_ticks * spec.tick_value + 2 * comm
        path = "size.risk_dollars" if node.size.risk_dollars is not None else "size.risk_percent"
        budget = node.size.risk_dollars if node.size.risk_dollars is not None else node.size.risk_percent / 100.0 * a.equity
        fits = math.floor(budget / one + 1e-9)
        if fits < 1:
            micro = next((r for r, s in T.BUILTIN_SPECS.items() if s.mini == node.symbol), None)
            out.append(Problem(path, f"one {node.symbol} contract loses {_cash(one)} at this stop, costs included, more than the {_cash(budget)} allowed a trade: no trade could be opened. "
                                     f"Write at least {_cash(math.ceil(one))}, a nearer stop" + (f", or {micro}, a tenth of the size" if micro else "")))
        elif a.max_contracts is not None and fits > a.max_contracts:
            out.append(Problem("account.max_contracts", f"{_cash(budget)} a trade buys {fits} contracts at this stop, more than the limit of {a.max_contracts}: every entry would be skipped. "
                                                        "Write a smaller risk or a higher limit"))
    return out


def check(node, spec, ch: dict, dates: list[date]) -> tuple[list[Problem], list[str]]:
    """Everything here at once: what stops the plan, and what it does otherwise than it reads on some dates."""
    bad = no_dates(node, ch, dates) + steps(node, spec)
    if node.kind == "futures_backtest":
        bad += sizes(node, spec)
    more, said = clock_times(node, dates) if dates else ([], [])
    return bad + more, said
