"""What a file of prices, option bids and offers, splits or events says, read and checked row by row before anything is stored. Both forms of the Data
page and `strata import` go through here.

Times and numbers are read by the reader of the Futures import (strata.futures.table): the values of a text file stay text until the whole of them has
said how they are written. Dates such as 01/05/2026 have two readings. Which one a file means is told by all its dates together; where nothing in it
tells, it is not read until somebody says which (`TwoReadings`). A row that cannot be right is left out and counted by its reason. Nothing is repaired.
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from strata.core import calendar as cal
from strata.futures import table

NY = "America/New_York"
WAYS = {"mdy": "month first", "dmy": "day first"}
_TWO = r"^\s*(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(.*)$"        # 01/05/2026
_SHORT = r"^\s*(\d{1,2})[/.](\d{1,2})[/.](\d{2})(\D.*)?$"      # 1/5/26, as a spreadsheet writes it


# ----------------------------------------------------------------------------- the file
def read(path: str) -> pl.DataFrame:
    """The table of a CSV or Parquet file, in words when it is none. A text file's values stay text."""
    p = Path(path)
    if p.stat().st_size == 0:
        raise ValueError("the file is empty")
    with p.open("rb") as f:
        head = f.read(4)
    if head[:2] == b"PK":
        raise ValueError("it is an Excel workbook or a ZIP archive. Save the sheet as CSV and import that, or give the archive to the form for folders and archives")
    df = table.read(path)
    if df.height == 0:
        raise ValueError("it holds the names of its columns and no row under them")
    return df


def why_not(e: Exception) -> str:
    """Why a file could not be read, in words: a reader's own sentence, or what every other failure comes to."""
    if type(e).__name__ == "NoDataError":
        return "the file is empty"
    if isinstance(e, ValueError) and not isinstance(e, UnicodeError):
        return str(e)[:400]
    if isinstance(e, PermissionError):
        return "this Mac does not let Strata open it"
    return "it is not a table of rows and columns that Strata can read"


# ----------------------------------------------------------------------------- how long its bars are
LENGTHS = {60: "1m", 300: "5m", 900: "15m", 1800: "30m", 3600: "60m"}
_STORED = "Strata stores bars of 1, 5, 15, 30 or 60 minutes"


FEW = 5  # with fewer steps than this between its bars a file hardly tells their length


def steps(ts: pl.Series) -> pl.Series:
    """The seconds from each bar to the next one of the same day in New York."""
    s = ts.drop_nulls().unique().sort().to_frame("ts")
    return s.select(pl.col("ts").diff().over(pl.col("ts").dt.convert_time_zone(NY).dt.date()).dt.total_seconds().alias("s"))["s"].drop_nulls()


def bar_length(ts: pl.Series, beside: Iterable[str] = ()) -> str:
    """How long the bars of a file are, from their starts inside the regular session: the longest step that all of them fall on within a day. Bars may be missing, so the
    commonest gap alone does not tell. Raises ValueError, in words, for a length that is not stored: 10-minute bars taken for one-minute ones gave the price of 10:10
    for that of 10:05, in results that both calculations confirmed. A file with one row a day tells nothing and is refused: taken for one-minute bars, the price of its whole
    day became that of 09:31. `beside`: the lengths that the other files of the same folder tell; one with only a few rows has to agree with one of them."""
    if ts.drop_nulls().is_empty():
        return "1m"  # nothing to store
    gaps = steps(ts)
    if gaps.is_empty():
        raise ValueError("it has one row a day, so nothing in it tells how long its bars are. Daily prices are imported as a file by itself, under “Daily prices”")
    counted = gaps.value_counts().sort(["count", "s"], descending=[True, False])
    often = [(int(g), k) for g, k in counted.iter_rows() if gaps.len() < 200 or k >= gaps.len() * .01]  # one odd row in a hundred is passed over
    common, times = often[0]
    step = math.gcd(*(g for g, _ in often))
    if step < 60:
        if common >= 60:
            return "1m"  # stamped a second early or late
        raise ValueError(f"its rows are {common} second{'s' * (common != 1)} apart, and the shortest bar Strata stores is one minute. Export it again by the minute")
    if common > step and times >= gaps.len() / 2:  # hourly bars of which the first of a day is a half hour, or two lengths in one file
        raise ValueError(f"its bars are not all equally long: most are {_minutes(common)} apart and some {_minutes(step)}. {_STORED}, all of one length")
    if step not in LENGTHS:
        raise ValueError(f"its bars are {_minutes(step)} long. {_STORED}: export it again in one of these lengths")
    others = sorted({s for s, name in LENGTHS.items() if name in set(beside)})
    if gaps.len() < FEW and others and step not in others:
        raise ValueError(f"it has too few rows to tell how long its bars are: they are {_minutes(step)} apart, and the files beside it hold bars of "
                         f"{' and '.join(_minutes(s) for s in others)}")
    return LENGTHS[step]


def _minutes(seconds: int) -> str:
    m = seconds / 60
    return f"{m:g} minute{'s' * (m != 1)}"


# ----------------------------------------------------------------------------- which way round its dates are
class TwoReadings(ValueError):
    """The file's dates can be read month first or day first, and nothing in it tells which."""

    def __init__(self, order: "Order"):
        super().__init__(order.words)
        self.order = order


@dataclass
class Order:
    """How the dates of a file that have two readings were read. `way` None: every date has one reading only."""
    way: str | None = None
    open: bool = False                                             # two readings, and nothing tells which
    example: str | None = None                                     # a date of the file that the two readings read differently
    readings: dict[str, dict] = field(default_factory=dict)        # way -> {"example", "first", "last"}
    words: str = ""

    def as_dict(self) -> dict:
        return {"way": self.way, "open": self.open, "example": self.example, "readings": self.readings, "words": self.words}


def said(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def _day(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def closed(d: date) -> bool:
    """Whether the market was closed on a day. The calendar's holidays are those of the years since 1971; before it only Sundays are certain."""
    return d.weekday() == 6 or (d.year >= 1971 and not cal.is_trading_day(d))


def _unlike(days: list[date], trades: bool) -> int:
    """How unlike the days of a market these are: every day it was closed and, of days with prices, every day still to come and the days missing between
    one and the next, a long gap counted as a week."""
    u = np.array(sorted(set(days)), dtype="datetime64[D]")
    n = sum(closed(d) for d in set(days))
    if trades and len(u):
        n += 1000 * int((u > np.datetime64(date.today())).sum())
        n += int(np.minimum(np.busday_count(u[:-1] + np.timedelta64(1, "D"), u[1:]), 5).sum()) if len(u) > 1 else 0
    return n


def order_of(columns: list[pl.Series], trades: bool = True, way: str | None = None) -> Order:
    """Which way round the dates of these columns of one file are written. `trades`: the first column holds days of prices, not of announcements.
    `way`: what somebody said of it, which is taken."""
    parts = []
    for i, s in enumerate(columns):
        if s.dtype != pl.String:
            continue
        for rx in (_TWO, _SHORT):
            g = s.to_frame("s").select(pl.col("s").str.extract_groups(rx)).unnest("s").select("1", "2", "3").drop_nulls().unique()
            parts += [(i, int(a), int(b), int(y) if len(y) == 4 else int(y) + (1900 if int(y) >= 70 else 2000)) for a, b, y in g.iter_rows()]
    if not parts:
        return Order()
    reads = {"mdy": [(i, _day(y, a, b)) for i, a, b, y in parts], "dmy": [(i, _day(y, b, a)) for i, a, b, y in parts]}
    whole = {k: v for k, v in reads.items() if all(d is not None for _, d in v)}
    if way in WAYS:
        whole = {way: reads[way]} if way in whole or not whole else {}
        if not whole:
            other = next(k for k in WAYS if k != way)
            bad = next(p for p, (_, d) in zip(parts, reads[way]) if d is None)
            raise ValueError(f"its dates cannot be read {WAYS[way]}: {bad[1]:02d}/{bad[2]:02d}/{bad[3]} is no date that way. They are written {WAYS[other]}")
    if not whole:
        return Order()                                              # the reader of times names the row
    differ = next((n for n, (a, b) in enumerate(zip(reads["mdy"], reads["dmy"])) if a[1] != b[1] and a[1] and b[1]), None)
    first = columns[0].name
    ex = None if differ is None else f"{parts[differ][1]:02d}/{parts[differ][2]:02d}/{parts[differ][3]}"
    about = {k: {"example": None if differ is None or v[differ][1] is None else said(v[differ][1]), "first": min(d for i, d in v if i == 0 or first is None).isoformat() if any(i == 0 for i, _ in v) else min(d for _, d in v).isoformat(),
                 "last": max(d for i, d in v if i == 0).isoformat() if any(i == 0 for i, _ in v) else max(d for _, d in v).isoformat()} for k, v in whole.items()}
    if len(whole) == 1 or differ is None:
        k = next(iter(whole))
        return Order(k, False, None, about, "")
    here = {k: [d for i, d in v if i == 0] or [d for _, d in v] for k, v in whole.items()}
    rank = {k: _unlike(v, trades) for k, v in here.items()}
    if rank["mdy"] == rank["dmy"]:
        return Order(None, True, ex, about, f"its dates can be read two ways: {ex} is {about['mdy']['example']} or {about['dmy']['example']}, and nothing in the file tells which")
    k = min(rank, key=lambda x: rank[x])
    other = next(x for x in WAYS if x != k)
    shut, days = sum(closed(d) for d in set(here[other])), len(set(here[other]))
    why = (f"{shut} of its {days} days would be {'a day' if shut == 1 else 'days'} the market was closed" if shut > sum(closed(d) for d in set(here[k])) else "its days would not follow one another")
    return Order(k, False, ex, about, f"Its dates could be read two ways. They were read {WAYS[k]}, {ex} as {about[k]['example']}: the other way {why}.")


def iso(col: str, way: str | None) -> pl.Expr:
    """A column of written dates with those that have two readings put year first, the way they were found to be written; everything else as it is."""
    if way is None:
        return pl.col(col)
    out = pl.col(col)
    for rx in (_TWO, _SHORT):
        g = pl.col(col).str.extract_groups(rx)
        a, b, y, rest = (g.struct.field(str(n)) for n in (1, 2, 3, 4))
        m, d = (a, b) if way == "mdy" else (b, a)
        year = pl.when(y.str.len_chars() == 4).then(y).when(y.cast(pl.Int32, strict=False) >= 70).then(pl.lit("19") + y).otherwise(pl.lit("20") + y)
        out = pl.when(a.is_not_null()).then(year + pl.lit("-") + m.str.zfill(2) + pl.lit("-") + d.str.zfill(2) + rest.fill_null("")).otherwise(out)
    return out.alias(col)


def days_of(s: pl.Series) -> pl.Series:
    """A column of dates as dates; a value without one is missing."""
    if s.null_count() == s.len():
        return pl.Series(s.name, [None] * s.len(), dtype=pl.Date)
    if s.dtype == pl.Date:
        return s
    return table.times(pl.DataFrame({"date": s}), NY).day.alias(s.name)


# ----------------------------------------------------------------------------- the check of each row
_TWICE = "the same {what} is given twice, and the last one was kept"
WORDS = {"no_day": "no date is given", "no_time": "no time is given", "no_such_time": "the time does not exist on that clock, which went forward over it",
         "not_a_number": "a price is missing or is not a number", "not_above_zero": "a price is zero or below",
         "impossible": "the high is below the low, or the open or the close lies outside them", "future": "the day is still to come",
         "closed": "the market was closed on that day", "outside": "it is outside the regular session (before 09:30, or at or after the close)",
         "no_contract": "it names no strike above zero or no expiration", "no_right": "it is neither a call nor a put",
         "no_quote": "the bid or the offer is missing or is not a number", "below_zero": "the bid is below zero, or the offer is zero or below",
         "crossed": "the offer is below the bid (crossed)", "expired": "the contract had expired before that day",
         "no_action": "it is neither a split nor a dividend", "no_ratio": "the split has no ratio above zero", "no_amount": "the dividend has no amount above zero",
         "no_type": "it does not say what the event is", "twice_day": _TWICE.format(what="date"), "twice_time": _TWICE.format(what="time"),
         "twice_contract": _TWICE.format(what="contract at the same time"), "twice_event": _TWICE.format(what="event on the same day")}


def shut_days(days: pl.Series) -> list[date]:
    return [d for d in days.drop_nulls().unique().to_list() if closed(d)]


def _bad(e: pl.Expr) -> pl.Expr:
    return e.fill_null(True)


def why_no_bar(shut: list[date], daily: bool) -> pl.Expr:
    """The first reason a row is no price bar of a day (`_d`) or a minute, or null. Prices a hundred-thousandth apart are the same price."""
    o, h, l, c = (pl.col(x) for x in ("open", "high", "low", "close"))
    near = 1e-6 * h.abs()
    return (pl.when(pl.col("_d").is_null()).then(pl.lit("no_day" if daily else "no_time"))
            .when(~pl.all_horizontal([x.is_finite().fill_null(False) for x in (o, h, l, c)])).then(pl.lit("not_a_number"))
            .when(pl.min_horizontal(o, h, l, c) <= 0).then(pl.lit("not_above_zero"))
            .when((h < l) | (pl.max_horizontal(o, c) > h + near) | (pl.min_horizontal(o, c) < l - near)).then(pl.lit("impossible"))
            .when(pl.col("_d") > date.today()).then(pl.lit("future"))
            .when(pl.col("_d").is_in(shut)).then(pl.lit("closed")).otherwise(pl.lit(None)))


def why_no_quote(shut: list[date]) -> pl.Expr:
    """The first reason a row is no recorded bid and offer of one option contract, or null."""
    b, a, k = pl.col("bid"), pl.col("ask"), pl.col("strike")
    return (pl.when(pl.col("_d").is_null()).then(pl.lit("no_time"))
            .when(_bad(~(k > 0)) | pl.col("expiration").is_null()).then(pl.lit("no_contract"))
            .when(~pl.col("right").is_in(["C", "P"]).fill_null(False)).then(pl.lit("no_right"))
            .when(~(b.is_finite().fill_null(False) & a.is_finite().fill_null(False))).then(pl.lit("no_quote"))
            .when((b < 0) | (a <= 0)).then(pl.lit("below_zero")).when(a < b).then(pl.lit("crossed"))
            .when(pl.col("expiration") < pl.col("_d")).then(pl.lit("expired"))
            .when(pl.col("_d") > date.today()).then(pl.lit("future"))
            .when(pl.col("_d").is_in(shut)).then(pl.lit("closed")).otherwise(pl.lit(None)))


def why_no_action(shut: list[date]) -> pl.Expr:
    split = pl.col("action") == "split"
    return (pl.when(pl.col("_d").is_null()).then(pl.lit("no_day")).when(~pl.col("action").is_in(["split", "dividend"]).fill_null(False)).then(pl.lit("no_action"))
            .when(split & _bad(~(pl.col("ratio") > 0))).then(pl.lit("no_ratio")).when(~split & _bad(~(pl.col("amount") > 0))).then(pl.lit("no_amount"))
            .when(pl.col("_d").is_in(shut)).then(pl.lit("closed")).otherwise(pl.lit(None)))


def why_no_event() -> pl.Expr:
    return (pl.when(pl.col("_d").is_null()).then(pl.lit("no_day")).when(_bad(pl.col("event_type").str.len_chars() == 0)).then(pl.lit("no_type")).otherwise(pl.lit(None)))


def sift(df: pl.DataFrame, why: pl.Expr) -> tuple[pl.DataFrame, dict[str, int]]:
    """(the rows with nothing against them, how many of the others by reason)."""
    d = df.with_columns(why.alias("_why"))
    counts = {k: n for k, n in d.filter(pl.col("_why").is_not_null()).group_by("_why").len().iter_rows()}
    return d.filter(pl.col("_why").is_null()).drop("_why"), {k: counts[k] for k in WORDS if k in counts}


def once(df: pl.DataFrame, by: list[str], reason: str, counts: dict[str, int]) -> pl.DataFrame:
    """One row for each of `by`, the last of those given twice; how many were left out goes into `counts`."""
    out = df.unique(subset=by, keep="last", maintain_order=True)
    if df.height > out.height:
        counts[reason] = counts.get(reason, 0) + df.height - out.height
    return out


def in_words(counts: dict[str, int]) -> dict[str, int]:
    return {WORDS[k]: n for k, n in counts.items() if n}

