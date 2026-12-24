"""Which dates a set gets. The same seed and the same dates always give the same draw, so a finished set can be drawn again by anyone.

Dates that wait undecided in another unfinished set are never drawn: the end of one round would tell the future of the other. That they are passed over must
not tell which they are, so whether a draw is possible is decided on the worst case (`sure`), from how many wait and never from which.
"""
from __future__ import annotations

import hashlib
from datetime import date, timedelta
from typing import Collection, Iterable

from strata.core import calendar


def ordered(dates: Iterable[date], seed: str) -> list[date]:
    """The dates in the order of sha256("seed|date"): the first `count` of them are a random set."""
    return sorted(dates, key=lambda d: hashlib.sha256(f"{seed}|{d}".encode()).hexdigest())


def _nothing_missing(a: date, b: date, stored: Collection[date]) -> bool:
    """Every weekday between two dates is stored (and was left out) or was a holiday: nothing says the history has a hole there."""
    between = (a + timedelta(days=k) for k in range(1, (b - a).days))
    return all(d.weekday() >= 5 or d in stored or d in calendar.holidays(d.year) for d in between)


def stretches(dates: list[tuple[date, str | None]], usable: Collection[date]) -> list[list[date]]:
    """The usable dates in unbroken stretches. A stored date that is left out does not break one; a date that can be practised but is not usable (it was seen) does,
    and so does a weekday of which nothing is stored."""
    stored, out, last = {d for d, _ in dates}, [], None
    for d in (d for d, why in dates if why is None):
        if d not in usable:
            last = None
            continue
        if last is None or not _nothing_missing(last, d, stored):
            out.append([])
        out[-1].append(d)
        last = d
    return out


def runs(parts: list[list[date]], count: int, passed_over: Collection[date] = ()) -> dict[date, list[date]]:
    """{first date: the `count` dates in a row from it}, without those that hold a date to be passed over."""
    found = (p[k:k + count] for p in parts for k in range(len(p) - count + 1))
    return {r[0]: r for r in found if not any(d in passed_over for d in r)}


def sure(parts: list[list[date]], count: int, order: str, waiting: int) -> bool:
    """Whether a set can be drawn wherever the `waiting` dates lie. In a row: each waiting date can spoil one of the runs that do not overlap, and no more."""
    if order == "random":
        return sum(map(len, parts)) - waiting >= count
    return sum(len(p) // count for p in parts) > waiting


def draw(parts: list[list[date]], count: int, order: str, seed: str, waiting: Collection[date]) -> list[date]:
    """The dates of a set, in the order they are offered."""
    if order == "random":
        return ordered((d for p in parts for d in p if d not in waiting), seed)[:count]
    free = runs(parts, count, waiting)
    return free[ordered(free, seed)[0]]
