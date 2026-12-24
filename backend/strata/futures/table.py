"""A file of bars as trading programs write it: which mark separates its columns, how its numbers are written, which way round its dates are and
whose clock its times are on (design section 2.2).

`read` gives the table with every value of a text file still as text; `numbers` and `times` make of the text what the file means, or say in words
what cannot be read and how it should look. Nothing is stored here, and what the file leaves open is said, never settled in silence.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from strata.futures import sessions
from strata.futures import types as T

EXAMPLE = "2026-12-01 09:30"
_THOUSANDS = r"^[-+]?\d{1,3}(,\d{3})+(\.\d*)?$"           # 21,000.25
_DECIMAL = r"^[-+]?(\d+|\d{1,3}(\.\d{3})+),\d+$"          # 21000,25 and 21.000,25
_DOTTED = r"^[-+]?\d{1,3}(\.\d{3})+$"                      # 21.000 beside a decimal comma


# ----------------------------------------------------------------------------- the table
def _separator(line: str) -> str:
    bare = re.sub(r'"[^"]*"', "", line)
    best = max(";\t,|", key=bare.count)
    return best if bare.count(best) else ","


def _named(fields: list[str], sep: str) -> str:
    """A header for a file without one, as an example to write above its first bar."""
    apart = bool(re.match(r"^[\d/.-]{6,10}$", fields[0]) and re.match(r"^(\d{1,2}:\d{2}(:\d{2})?|\d{3,6})$", fields[1]))  # a date alone, and a time beside it
    names = (["Date", "Time"] if apart else ["DateTime"]) + ["Open", "High", "Low", "Close", "Volume"]
    return sep.join((names + ["Other"] * len(fields))[:max(len(fields), 5 + apart)])


def read(path: str, typed: bool = False) -> pl.DataFrame:
    """The table of a CSV or Parquet file. A text file's values stay text, without the blanks around them (`typed`: as the library reads them)."""
    p = Path(path)
    if p.suffix.lower() in (".parquet", ".pq"):
        try:
            return pl.read_parquet(p)
        except Exception:  # noqa: BLE001 - whatever the library says of it, the file is not one
            raise ValueError("it is not a Parquet file, or it is damaged") from None
    data = p.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):  # a spreadsheet's "Unicode text"
        data = data.decode("utf-16", "replace").encode()
    if b"\n" not in data:  # the ends of lines of old Mac programs, which some spreadsheets still offer
        data = data.replace(b"\r", b"\n")
    head = data[:65536].decode("utf-8-sig", "replace").splitlines()
    line = next((x for x in head if x.strip()), "")
    sep = _separator(line)
    fields = [x.strip().strip('"') for x in line.split(sep)]
    if sum(bool(re.match(r"^[-+]?\d+([.,]\d+)?$", x)) for x in fields) >= 4:
        raise ValueError(f"it has no line that names its columns, its first line holds a bar already. Write one line above it, in the order of the file's columns, such as {_named(fields, sep)}")
    try:
        df = pl.read_csv(io.BytesIO(data), separator=sep, infer_schema=typed, infer_schema_length=10000, try_parse_dates=False)
    except Exception:  # noqa: BLE001
        raise ValueError(f"some of its rows have more values than its first line has names for them. The first line must name the columns, and it says {line.strip()[:60]!r}"
                         + ("; prices written with a decimal comma need semicolons between the columns" if sep == "," else "")) from None
    if typed:
        return df
    text = pl.col(pl.String).str.strip_chars()
    return df.with_columns(pl.when(text != "").then(text).name.keep())


# ----------------------------------------------------------------------------- numbers
def numbers(df: pl.DataFrame, prices: list[str], others: list[str]) -> pl.DataFrame:
    """The columns of prices and the others (volume, open interest) as numbers, whatever marks the file writes them with; a value that is no number is
    missing. Whether a comma is a decimal mark or marks thousands is decided by all the prices of the file together."""
    texts = [c for c in prices if df[c].dtype == pl.String]
    comma = False
    if texts:
        s = pl.concat([df[c].alias("x") for c in texts]).drop_nulls()
        marked = s.filter(s.str.contains(",", literal=True))
        if marked.len():
            th, de = marked.str.contains(_THOUSANDS), marked.str.contains(_DECIMAL)
            a, b = marked.filter(th & ~de), marked.filter(de & ~th)
            if a.len() and b.len():
                raise ValueError(f"its prices are written in two ways, {a[0]} and {b[0]}. Write them all like 21000.25")
            both = marked.filter(th & de)
            if both.len() and not a.len() and not b.len() and not s.str.contains(r"^\d+\.\d{1,2}$").any():
                raise ValueError(f"its prices are written like {both[0]}, and nothing in the file tells whether the comma marks thousands or is a decimal comma. Write them like 21000.25")
            comma = bool(b.len())
            point = s.filter(s.str.contains(r"^[-+]?\d+\.\d+$") & ~s.str.contains(_DOTTED))
            if comma and point.len():
                raise ValueError(f"its prices are written in two ways, {point[0]} and {b[0]}. Write them all like 21000.25")

    def value(c: str) -> pl.Expr:
        if df[c].dtype != pl.String:
            return pl.col(c).cast(pl.Float64, strict=False)
        x = pl.col(c)
        if comma:
            x = pl.when(x.str.contains(_DECIMAL) | x.str.contains(_DOTTED)).then(x.str.replace_all(".", "", literal=True).str.replace(",", ".", literal=True)).otherwise(x)
        else:
            x = pl.when(x.str.contains(_THOUSANDS)).then(x.str.replace_all(",", "", literal=True)).otherwise(x)
        return x.cast(pl.Float64, strict=False)
    return df.with_columns([value(c).alias(c) for c in (*prices, *others)])


# ----------------------------------------------------------------------------- times
@dataclass
class Times:
    ts: pl.Series                 # UTC; null where the row gives no time, and where its clock skipped the time given
    given: pl.Series              # the row gives a time
    day: pl.Series                # the trade date a daily bar of this time belongs to
    clock: str | None = None      # a sentence on the file's own clock, when its times carry one
    found: list[tuple[str, int, str]] = field(default_factory=list)  # what the page says of how the dates were read


_FAST = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d", "%Y%m%d %H:%M:%S", "%Y%m%d %H:%M", "%Y%m%d")
_DATES = {"ymd": r"(?P<y>\d{4})[-/.](?P<m>\d{1,2})[-/.](?P<d>\d{1,2})", "compact": r"(?P<y>\d{4})(?P<m>\d{2})(?P<d>\d{2})",
          "abc": r"(?P<a>\d{1,2})[-/.](?P<b>\d{1,2})[-/.](?P<c>\d{4}|\d{2})",
          "dmony": r"(?P<d>\d{1,2})[-\s](?P<mon>[A-Za-z]{3,9})\.?[-,\s]+(?P<y>\d{4}|\d{2})", "mondy": r"(?P<mon>[A-Za-z]{3,9})\.?\s+(?P<d>\d{1,2}),?\s+(?P<y>\d{4})"}
_CLOCK = (r"(?:(?:\s*[T,;]\s*|\s+)(?:(?P<H>\d{1,2}):(?P<M>\d{2})(?::(?P<S>\d{2})(?:[.,](?P<f>\d{1,9}))?)?(?:\s*(?P<ap>[AaPp])\.?[Mm]\.?)?|(?P<H4>\d{2})(?P<M4>\d{2})(?P<S4>\d{2})?))?"
          r"\s*(?P<off>[Zz]|UTC|GMT|[+-]\d{2}(?::?\d{2})?)?$")
_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_ORDERS = {"mdy": ("month first", ("c", "a", "b")), "dmy": ("day first", ("c", "b", "a")), "ymd": ("year first", ("a", "b", "c"))}  # -> the parts that are year, month, day


def _said(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def _instants(y: pl.Expr, m: pl.Expr, d: pl.Expr) -> pl.Expr:
    """The moment made of a row's parts, on whatever clock they are; null when there is no such date or time. Two digits are a year from 1970 to 2069."""
    num = lambda e: e.cast(pl.Int32, strict=False)  # noqa: E731
    y, m, d = num(y), num(m), num(d)
    y = pl.when(y >= 100).then(y).when(y >= 70).then(y + 1900).otherwise(y + 2000)
    h, mi, s = (pl.coalesce(num(pl.col(a)), num(pl.col(a + "4")), pl.lit(0)) for a in "HMS")
    us = num(pl.col("f").str.pad_end(6, "0").str.slice(0, 6)).fill_null(0)
    half = pl.col("ap").str.to_lowercase()
    hour = pl.when(half.is_null()).then(h).when(h.is_between(1, 12)).then(h % 12 + pl.when(half == "p").then(12).otherwise(0)).otherwise(99)
    midnight = (hour == 24) & (mi == 0) & (s == 0)  # 24:00 is how some programs write the end of a day
    leap = ((y % 4 == 0) & (y % 100 != 0)) | (y % 400 == 0)
    last = pl.when(m == 2).then(pl.when(leap).then(29).otherwise(28)).when(m.is_in([4, 6, 9, 11])).then(30).otherwise(31)
    good = (m.is_between(1, 12) & (d >= 1) & (d <= last) & (hour.is_between(0, 23) | midnight) & (mi <= 59) & (s <= 59)).fill_null(False)
    or1 = lambda e, x: pl.when(good).then(e).otherwise(x)  # noqa: E731
    at = pl.datetime(or1(y, 2000), or1(m, 1), or1(d, 1), pl.when(good & ~midnight).then(hour).otherwise(0), or1(mi, 0), or1(s, 0), or1(us, 0), time_unit="us")
    return pl.when(good).then(at + pl.duration(days=pl.when(midnight).then(1).otherwise(0)))


def _likely(dates: pl.Series) -> int:
    """How unlike a run of trading days these dates are: those still to come, those on a Saturday, and the weekdays without a bar between one date and
    the next, a long hole counted as a week so that one mistyped date does not decide."""
    u = dates.drop_nulls().unique().sort().to_numpy().astype("datetime64[D]")
    if not u.size:
        return 10**9
    holes = np.minimum(np.busday_count(u[:-1] + np.timedelta64(1, "D"), u[1:]), 5)
    return int(holes.sum() + np.is_busday(u, weekmask="Sat").sum() + 1000 * (u > np.datetime64(date.today() + timedelta(days=1))).sum())


def _layout(s: pl.Series, name: str) -> pl.DataFrame:
    """A column of written times read as one kind of date: the moment in each order its parts may stand in (null when it is not of this kind, or there is no
    such date) and `off`, the minutes from UTC when they are given. In pieces: the parts of a long file as text would take more memory than its bars."""
    if name == "abc":
        orders = {k: [pl.col(x) for x in parts] for k, (_, parts) in _ORDERS.items()}
    else:
        month = pl.col("mon").str.slice(0, 3).str.to_lowercase().replace_strict(_MONTHS, default=None, return_dtype=pl.Int32) if "mon" in _DATES[name] else pl.col("m")
        orders = {"t": [pl.col("y"), month, pl.col("d")]}
    hours, sign = pl.col("off").str.extract(r"^[+-](\d{2})").cast(pl.Int32).fill_null(0), pl.when(pl.col("off").str.starts_with("-")).then(-1).otherwise(1)
    off = pl.when(pl.col("off").is_not_null()).then(sign * (60 * hours + pl.col("off").str.extract(r"^[+-]\d{2}:?(\d{2})").cast(pl.Int32).fill_null(0)))
    return pl.concat([s.slice(k, 200_000).to_frame("s").select(pl.col("s").str.extract_groups("^" + _DATES[name] + _CLOCK)).unnest("s")
                      .select(*[_instants(*e).alias(k) for k, e in orders.items()], off.alias("off")) for k in range(0, s.len(), 200_000)])


def _text(s: pl.Series) -> tuple[pl.Series, bool, list[tuple[str, int, str]]]:
    """(the moments, whether they are in UTC, findings) of a column of written times; every row that gives one must be readable."""
    for fmt in _FAST:
        t = s.str.to_datetime(fmt, strict=False, time_unit="us")
        if t.null_count() == s.null_count() and t.dt.year().min() >= 1000:  # type: ignore[operator]  ("26-11-16" is read as the year 26)
            return t, False, []
    out, off, found = pl.Series("t", [None] * s.len(), dtype=pl.Datetime("us")), pl.Series("off", [None] * s.len(), dtype=pl.Int32), []
    for name in _DATES:
        got = _layout(s, name)
        read = {k: got[k] for k in got.columns if k != "off" and got[k].null_count() < s.len()}
        if not read:
            continue
        fewest = min(t.null_count() for t in read.values())
        full = {k: t for k, t in read.items() if t.null_count() == fewest}  # the orders in which every date there is, or most of them, exist
        rank = {k: _likely(t.dt.date()) for k, t in full.items()} if len(full) > 1 else dict.fromkeys(full, 0)
        best = min(full, key=lambda k: rank[k])  # the first of those alike is month first, as most programs write a date
        t, rivals = full[best], [k for k in full if k != best and not full[k].dt.date().equals(full[best].dt.date())]
        if rivals and (best != "mdy" or min(rank[k] for k in rivals) <= rank[best]):
            at = int((full[rivals[0]] != t).fill_null(False).arg_true()[0])
            why = ", because its days then follow one another" if min(rank[k] for k in rivals) > rank[best] else f". Write dates like {t[at]:%Y-%m-%d} if that is not what the file means"
            found.append(("order_of_date", t.len() - t.null_count(), f"the file's dates can be read more than one way. They were read {_ORDERS[best][0]}: {str(s[at]).split()[0]} is {_said(t[at])}{why}"))
        out, off = out.fill_null(t), off.fill_null(got["off"])
        if out.null_count() == s.null_count():
            break
    if out.null_count() > s.null_count():
        # F-159: name the first value that could not be read and its row, not the first value of the file
        row = int((s.is_not_null() & out.is_null()).arg_true()[0])
        if re.match(r"^\d{1,2}:\d{2}(:\d{2})?$", str(s[row])):
            raise ValueError(f"it gives a time but no date (data row {row + 1} says {s[row]!r}); a time is written like {EXAMPLE}")
        raise ValueError(f"cannot read the time on data row {row + 1} of the file ({s[row]!r}); a time is written like {EXAMPLE}")
    if off.null_count() == off.len():
        return out, False, found
    if off.null_count() > s.null_count():
        row = int((s.is_not_null() & off.is_null()).arg_true()[0])
        raise ValueError(f"some of its times say how far they are from UTC and others do not (data row {row + 1} says {s[row]!r}); write them all the same way")
    return pl.DataFrame({"t": out, "o": off}).select(pl.col("t") - pl.duration(minutes="o")).to_series(), True, found


def _numbers_as_times(s: pl.Series) -> tuple[pl.Series, str | None]:
    """(the moments, the unit when they are Unix times) of a column of whole numbers: a date (20261115), a date and time (20261115093000), or the time since
    1970 in seconds, or in thousandths, millionths or billionths of one, told apart by their size."""
    v = s.cast(pl.Int64)
    big = int(v.abs().max() or 0)  # type: ignore[arg-type]
    for digits, fmt in ((8, "%Y%m%d"), (12, "%Y%m%d%H%M"), (14, "%Y%m%d%H%M%S")):
        if len(str(big)) == digits and str(big)[:2] in ("19", "20"):
            t = v.cast(pl.String).str.to_datetime(fmt, strict=False, time_unit="us")
            if t.null_count() == s.null_count():
                return t, None
    if big < 10**8:
        row = int(s.is_not_null().arg_true()[0])
        raise ValueError(f"its times are numbers such as {s[row]}, and it cannot be told what they count; a time is written like {EXAMPLE}")
    unit, words = next((u, w) for most, u, w in ((10**11, "s", "seconds"), (10**14, "ms", "milliseconds"), (10**17, "us", "microseconds"), (2**63, "ns", "nanoseconds")) if big < most)
    return pl.from_epoch(v, unit).cast(pl.Datetime("us")), words  # type: ignore[arg-type]


def _padded(s: pl.Series) -> pl.Series:
    """A column of times of day beside one of dates: 930 is 09:30 and 93000 is 09:30:00, as a spreadsheet writes 0930 and 093000."""
    t = s.cast(pl.String).str.strip_chars()
    if t.drop_nulls().len() and t.drop_nulls().str.contains(r"^\d{1,6}$").all():
        return t.str.zfill(4 if int(t.str.len_chars().max()) <= 4 else 6)  # type: ignore[arg-type]
    return t


def times(df: pl.DataFrame, tz: str) -> Times:
    """When each row's bar is, in UTC. `tz`: the clock chosen for a file whose times carry none; Unix numbers, times with their distance from UTC and
    Parquet columns with a zone carry their own, and it is never put on them."""
    if "ts" in df.columns:
        s = df["ts"]
    elif "date" in df.columns and "time" in df.columns:
        s = df["date"].cast(pl.String).str.strip_chars() + " " + _padded(df["time"])
    elif "date" in df.columns or "time" in df.columns:
        s = df["date" if "date" in df.columns else "time"]
    else:
        raise ValueError("the file has no time column (Timestamp, Datetime, or Date with or without Time)")
    if s.null_count() == s.len():
        raise ValueError("the file holds no row with a time")
    clock, found, own = None, [], None
    if s.dtype == pl.Time:
        raise ValueError(f"it gives a time but no date; a time is written like {EXAMPLE}")
    if s.dtype.is_temporal():
        own = getattr(s.dtype, "time_zone", None)
        t = s.cast(pl.Datetime("us", own)) if own else s.cast(pl.Datetime("us"))
    else:
        if s.dtype == pl.String and s.drop_nulls().str.contains(r"^\d{8,19}(\.\d+)?$").all():
            t, unit = _numbers_as_times(s.str.extract(r"^(\d+)"))
        elif s.dtype.is_numeric():
            t, unit = _numbers_as_times(s.fill_nan(None).floor().cast(pl.Int64) if s.dtype.is_float() else s)
        else:
            t, utc, found = _text(s.cast(pl.String).str.strip_chars())
            unit = "distance" if utc else None
        if unit is not None:
            own, t = "UTC", t.dt.replace_time_zone("UTC")
            clock = "The file's times say how far they are from UTC" if unit == "distance" else f"The file gives its times as Unix numbers ({unit} since 1970), which are UTC"
    if own and clock is None:
        clock = f"The file's times carry their own clock ({own})"
    given = t.is_not_null()
    if own is None:
        day = t.dt.date()
        ts = t.dt.replace_time_zone(tz, ambiguous="earliest", non_existent="null")
    else:
        # a daily bar dated at midnight on its own clock means that date; one dated at another moment is of the trading day that moment lies in
        ts, at = t, t.drop_nulls()
        day = t.dt.date() if (at.dt.time() == datetime.min.time()).all() else t.to_frame("t").select(sessions.trade_date_expr("t")).to_series()
    return Times(ts.dt.convert_time_zone("UTC").cast(pl.Datetime("us", "UTC")).alias("ts"), given, day.alias("date"), f"{clock}, so the clock chosen for it was not used." if clock else None, found)


# ----------------------------------------------------------------------------- whose bars they are
def names_in(df: pl.DataFrame) -> list[pl.Series]:
    """The columns that name the instrument, or the contract month, of each row."""
    known = ("symbol", "ticker", "instrument", "contract", "product", "rawsymbol", "localsymbol", "contractmonth")
    return [df[c].cast(pl.String).str.strip_chars().alias("name") for c in df.columns if re.sub(r"[^a-z]", "", c.lower()) in known]


def month_of(name: str, root: str) -> tuple[int, str] | str | None:
    """What a name in a file says of the contract month: the month and the digits of its year (NQZ6, NQZ2026, NQ 12-26, NQ DEC26, Z26, 202612);
    "joined" for a series that goes from one month to the next (NQ1!, NQ=F, @NQ, /NQ, NQ.c.0, NQ ##-##); None when it says neither."""
    x = re.sub(r"\s+", " ", name.upper().rsplit(":", 1)[-1].strip())
    if re.fullmatch(rf"[@/]{root}|[@/]?{root} ?(\d{{1,2}}!?|=F|#|##-##|\.[CNV]\.\d+)( INDEX)?", x):
        return "joined"
    of = rf"(?:[@/]?{root}[ ._-]?)?"
    if m := re.match(rf"{of}([{''.join(T.MONTH_CODES)}]) ?(\d{{4}}|\d{{1,2}})(?![0-9A-Z])", x):
        return T.MONTH_CODES[m[1]], m[2]
    if m := re.match(rf"{of}({'|'.join(_MONTHS).upper()})[A-Z]*[ ._'-]?(\d{{4}}|\d{{2}})(?!\d)", x):
        return _MONTHS[m[1].lower()], m[2]
    if m := re.match(rf"[@/]?{root} ?(\d\d)-(\d{{4}}|\d\d)(?!\d)", x):
        return (int(m[1]), m[2]) if 1 <= int(m[1]) <= 12 else None
    m = re.fullmatch(r"(20\d\d)-?(\d\d)(?:-?\d\d)?", x)  # the expiration, as brokers write it
    return (int(m[2]), m[1]) if m and 1 <= int(m[2]) <= 12 else None


def month_in_name(file: str, root: str) -> str | None:
    """The part of a file's name that says a contract month, or a joined history: "NQ1!" of "CME_MINI_NQ1!, 30.csv", "NQ 12-26" of NinjaTrader's
    "NQ 12-26.Last.txt". Bar sizes (NQ_H4, NQ_M15) are none."""
    x = file.upper()
    found = re.findall(rf"(?<![A-Z0-9])({root}(?:\d!|=F| ?##-##| ?\d\d-\d\d(?=\.(?:LAST|BID|ASK)\b)|[{''.join(T.MONTH_CODES)}](?:20\d\d|\d\d)(?![0-9A-Z])))", x)
    found = [n for n in found if not re.fullmatch(rf"{root}(M15|M30)", n)]
    return found[0] if len(found) == 1 else None


def root_of(name: str) -> str | None:
    """The futures root a name in a file begins with: "NQ" of NQZ2026, @NQ, /NQ and CME_MINI:NQ1!; None when it is none that Strata knows."""
    x = re.sub(r"[^A-Z0-9]", "", name.upper().rsplit(":", 1)[-1])
    known = [r for r in T.BUILTIN_SPECS if re.match(rf"{r}(?:[FGHJKMNQUVXZ]?\d.*)?$", x)]
    return max(known, key=len) if known else None
