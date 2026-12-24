"""The CME Globex week, the exchange trade date, named sessions and user windows in their own time zones (design section 3).

Every clock time is resolved in its own zone for one trade date: the one instant with that local clock inside
[18:00 New York the calendar day before, 18:00 New York on the trade date). The three zones' daylight-saving changes all fall
while the market is closed, so inside one trade date each zone's offset is constant. Holidays and early closes are read from the
bars (`session_table`); the NYSE calendar is attached as a label only.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

from strata.futures import types as T

NYZ = ZoneInfo(T.NY if hasattr(T, "NY") else "America/New_York")
CALENDARS = ("cme_equity_index", "always")
_ROLL_H, _ROLL_M = (int(x) for x in T.TRADE_DATE_ROLLOVER.split(":"))
_CLOSE_H, _CLOSE_M = (int(x) for x in T.BREAK_NY[0].split(":"))
_CITY = {"America/New_York": "New York", "Europe/London": "London", "Asia/Tokyo": "Tokyo", "America/Los_Angeles": "Los Angeles",
         "America/Chicago": "Chicago", "Asia/Hong_Kong": "Hong Kong", "Europe/Berlin": "Frankfurt", "Australia/Sydney": "Sydney", "UTC": "UTC"}


def trade_date_expr(col: str = "ts") -> pl.Expr:
    """New York calendar date of the bar's start, plus one day when the New York time is 18:00 or later."""
    local = pl.col(col).dt.convert_time_zone(T.NY)
    late = (local.dt.hour().cast(pl.Int32) * 60 + local.dt.minute().cast(pl.Int32)) >= _ROLL_H * 60 + _ROLL_M
    return (local.dt.date() + pl.when(late).then(pl.duration(days=1)).otherwise(pl.duration(days=0))).cast(pl.Date)


def trade_date_of(ts: datetime) -> date:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    loc = ts.astimezone(NYZ)
    return loc.date() + timedelta(days=1) if (loc.hour, loc.minute) >= (_ROLL_H, _ROLL_M) else loc.date()


def _ny(d: date, h: int, m: int) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, tzinfo=NYZ).astimezone(timezone.utc)


def day_span(d: date) -> tuple[datetime, datetime]:
    """UTC [18:00 New York on the calendar day before d, 18:00 New York on d)."""
    return _ny(d - timedelta(days=1), _ROLL_H, _ROLL_M), _ny(d, _ROLL_H, _ROLL_M)


def session_span(d: date, calendar: str = "cme_equity_index") -> tuple[datetime, datetime]:
    """UTC [18:00 the evening before, 17:00 New York on d) for the CME calendar; the whole day_span for "always"."""
    if calendar == "always":
        return day_span(d)
    if calendar != "cme_equity_index":
        raise ValueError(f"unknown calendar {calendar!r}: one of {', '.join(CALENDARS)}")
    return day_span(d)[0], _ny(d, _CLOSE_H, _CLOSE_M)


def resolve(moment: T.Moment, d: date) -> datetime:
    """The UTC instant of the moment's clock, in its zone, inside day_span(d). The span is 24 hours, so exactly one calendar
    date of the moment's zone puts the clock inside it (a clock skipped by a daylight-saving change cannot fall inside: those
    changes happen while the market is closed, and such a clock is then taken with fold 0)."""
    lo, hi = day_span(d)
    z = ZoneInfo(moment.zone)
    hh, mm = (int(x) for x in moment.clock.split(":"))
    for k in (-2, -1, 0, 1):
        c = d + timedelta(days=k)
        t = datetime(c.year, c.month, c.day, hh, mm, tzinfo=z).astimezone(timezone.utc)
        if lo <= t < hi:
            return t
    raise ValueError(f"{moment.clock} {moment.zone} has no instant inside trade date {d}")  # pragma: no cover - a 24-hour span always holds one


def window_moments(window: T.Window) -> tuple[T.Moment, T.Moment]:
    """A named session's two moments with any replaced end, or the window's own two moments."""
    if window.session:
        s0, z0, s1, z1, _ = T.SESSION_DEFS[window.session]
        start, end = T.Moment(clock=s0, zone=z0), T.Moment(clock=s1, zone=z1)
        return window.start or start, window.end or end
    return window.start, window.end  # type: ignore[return-value]


def window_bounds(window: T.Window, d: date) -> tuple[datetime, datetime] | None:
    """UTC [start, end) of the window on trade date d; None when the end is not after the start on that date."""
    a, b = window_moments(window)
    s, e = resolve(a, d), resolve(b, d)
    return (s, e) if e > s else None


def _city(zone: str) -> str:
    return _CITY.get(zone) or zone.rsplit("/", 1)[-1].replace("_", " ")


def moment_text(moment: T.Moment) -> str:
    return f"{moment.clock} {_city(moment.zone)} time" if moment.zone != "UTC" else f"{moment.clock} UTC"


def window_text(window: T.Window) -> str:
    if window.session and window.start is None and window.end is None:
        return T.SESSION_DEFS[window.session][4]
    a, b = window_moments(window)
    if a.zone == b.zone:
        txt = f"{a.clock} to {b.clock} {_city(a.zone)} time" if a.zone != "UTC" else f"{a.clock} to {b.clock} UTC"
    else:
        txt = f"from {moment_text(a)} to {moment_text(b)}"
    if window.session:
        return f"{T.SESSION_DEFS[window.session][4].split(' (')[0]} with its ends changed ({txt})"
    return txt


def on_grid(moment: T.Moment, bar_seconds: int) -> bool:
    """The clock is a whole number of bars after the UTC hour grid the bars use, on winter and on summer dates alike."""
    if bar_seconds >= 86400:
        return True
    z = ZoneInfo(moment.zone)
    hh, mm = (int(x) for x in moment.clock.split(":"))
    for probe in (date(2026, 1, 15), date(2026, 7, 15)):
        t = datetime(probe.year, probe.month, probe.day, hh, mm, tzinfo=z).astimezone(timezone.utc)
        if (t.hour * 3600 + t.minute * 60) % bar_seconds:
            return False
    return True


def begins(ts: pl.Series) -> dict[int, int]:
    """How many bars begin at each minute of the New York day (0 is midnight)."""
    t = ts.dt.convert_time_zone(T.NY)
    g = pl.DataFrame({"m": t.dt.hour().cast(pl.Int32) * 60 + t.dt.minute().cast(pl.Int32)}).group_by("m").len().sort("m")
    return dict(zip(g["m"].to_list(), g["len"].to_list()))


def hours_of(starts: dict[int, int]) -> str:
    """The first four of the times most bars begin at, in the order of a trade date: "09:30, 10:30, 11:30, 12:30 …"."""
    top = max(starts.values(), default=0)
    ms = sorted((m for m, n in starts.items() if 2 * n > top), key=lambda m: (m - 18 * 60) % 1440)
    return ", ".join(f"{m // 60:02d}:{m % 60:02d}" for m in ms[:4]) + (" …" if len(ms) > 4 else "")


def _us(dt: datetime) -> int:
    return int(dt.timestamp()) * 1_000_000 + dt.microsecond


def _bar_seconds(frame: pl.DataFrame) -> int:
    if "bar_seconds" in frame.columns and frame.height:
        return int(frame["bar_seconds"][0])
    if frame.height > 1:
        d = frame["ts"].diff().drop_nulls().dt.total_seconds()
        return int(d.filter(d > 0).mode().min())
    return 60


def session_table(frame: pl.DataFrame) -> pl.DataFrame:
    """Every trade date with bars: first and last bar, the number of bars, the row range [i0, i1), and `status` full (the last
    bar ends within max(5 minutes, one bar) of 17:00 New York, or later) or short (an early close or a halt); every weekday
    between the first and the last trade date without bars is `closed`. `nyse_holiday` is the NYSE calendar's label only."""
    from strata.core import calendar as cal
    schema = {"trade_date": pl.Date, "first_ts": pl.Datetime("us", "UTC"), "last_ts": pl.Datetime("us", "UTC"), "bars": pl.Int64,
              "status": pl.String, "nyse_holiday": pl.Boolean, "i0": pl.Int64, "i1": pl.Int64}
    if frame.height == 0:
        return pl.DataFrame(schema=schema)
    bs = _bar_seconds(frame)
    td = frame["trade_date"] if "trade_date" in frame.columns else frame.select(trade_date_expr("ts"))["trade_date"]
    g = (pl.DataFrame({"trade_date": td, "ts": frame["ts"]}).with_row_index("i")
         .group_by("trade_date", maintain_order=True)
         .agg(pl.col("ts").first().alias("first_ts"), pl.col("ts").last().alias("last_ts"), pl.len().cast(pl.Int64).alias("bars"),
              pl.col("i").first().cast(pl.Int64).alias("i0"), (pl.col("i").last() + 1).cast(pl.Int64).alias("i1")))
    edge = max(T.WINDOW_EDGE_MINUTES * 60, bs)
    rows, have = [], {}
    for r in g.iter_rows(named=True):
        have[r["trade_date"]] = r
    d0, d1 = min(have), max(have)
    hol_years = {y: cal.holidays(y) for y in range(d0.year, d1.year + 1)}
    d = d0
    last_i1 = 0
    while d <= d1:
        r = have.get(d)
        if r is not None:
            close = _ny(d, _CLOSE_H, _CLOSE_M)
            end = r["last_ts"] + timedelta(seconds=bs)
            status = "full" if end >= close - timedelta(seconds=edge) else "short"
            rows.append({**r, "status": status, "nyse_holiday": d in hol_years[d.year]})
            last_i1 = r["i1"]
        elif d.weekday() < 5:
            rows.append({"trade_date": d, "first_ts": None, "last_ts": None, "bars": 0, "status": "closed", "nyse_holiday": d in hol_years[d.year],
                         "i0": last_i1, "i1": last_i1})
        d += timedelta(days=1)
    return pl.DataFrame(rows, schema=schema)


def early_dates(frame: pl.DataFrame) -> tuple[str | None, dict[date, str]]:
    """(when the bars of a trade date usually stop, {the trade dates whose bars stop earlier: when}), New York clock times. Told from the bars
    alone: the usual end is the middle one of the dates (17:00 at the latest), and earlier means by more than max(5 minutes, one bar). An
    early close and bars that are missing look the same here; there is no exchange calendar to tell them apart."""
    if frame.height == 0:
        return None, {}
    bar = timedelta(seconds=_bar_seconds(frame))
    ends = {r["trade_date"]: min(r["ts"] + bar, _ny(r["trade_date"], _CLOSE_H, _CLOSE_M))
            for r in frame.group_by("trade_date").agg(pl.col("ts").max()).iter_rows(named=True)}
    after = {d: t - _ny(d, _CLOSE_H, _CLOSE_M) for d, t in ends.items()}  # how long before 17:00 each date's bars stop, as a negative time
    usual = sorted(after.values())[len(after) // 2]
    edge = max(timedelta(minutes=T.WINDOW_EDGE_MINUTES), bar)
    d0 = next(d for d, x in after.items() if x == usual)
    return ends[d0].astimezone(NYZ).strftime("%H:%M"), {d: ends[d].astimezone(NYZ).strftime("%H:%M") for d in sorted(after) if usual - after[d] > edge}


def window_table(frame: pl.DataFrame, window: T.Window) -> pl.DataFrame:
    """For every trade date of session_table: the window's UTC bounds, its rows [i0, i1) (bars that start at or after the start
    and end at or before the end), the bars it holds and allows, and `status`: ok, window_missing (no bar, or a closed day),
    window_incomplete (an end not reached within max(5 minutes, one bar), or under 80% of the bars), spans_roll (two segments)."""
    schema = {"trade_date": pl.Date, "start": pl.Datetime("us", "UTC"), "end": pl.Datetime("us", "UTC"), "i0": pl.Int64, "i1": pl.Int64,
              "bars": pl.Int64, "expected": pl.Int64, "status": pl.String, "segment": pl.Int32}
    st = session_table(frame)
    if st.height == 0:
        return pl.DataFrame(schema=schema)
    bs = _bar_seconds(frame)
    ts = frame["ts"].dt.epoch("us").to_numpy()
    seg = frame["segment"].to_numpy() if "segment" in frame.columns else np.zeros(frame.height, dtype=np.int32)
    edge = max(T.WINDOW_EDGE_MINUTES * 60, bs) * 1_000_000
    bus = bs * 1_000_000
    rows = []
    for d, status0 in zip(st["trade_date"].to_list(), st["status"].to_list()):
        b = window_bounds(window, d)
        if b is None:
            rows.append({"trade_date": d, "start": None, "end": None, "i0": None, "i1": None, "bars": 0, "expected": 0, "status": "window_missing", "segment": None})
            continue
        s, e = _us(b[0]), _us(b[1])
        i0 = int(np.searchsorted(ts, s, "left"))
        i1 = int(np.searchsorted(ts, e - bus, "right"))
        n = max(0, i1 - i0)
        expected = max(1, (e - s) // bus)
        if n == 0 or status0 == "closed":
            status, sg = "window_missing", None
        else:
            sg = int(seg[i0])
            if int(seg[i1 - 1]) != sg:
                status = "spans_roll"
            elif ts[i0] - s <= edge and e - (ts[i1 - 1] + bus) <= edge and n >= T.WINDOW_MIN_COVERAGE * expected:
                status = "ok"
            else:
                status = "window_incomplete"
        rows.append({"trade_date": d, "start": b[0], "end": b[1], "i0": i0, "i1": i0 + n, "bars": n, "expected": int(expected), "status": status, "segment": sg})
    return pl.DataFrame(rows, schema=schema)


def trade_dates(frame: pl.DataFrame, period=None, weekdays: list[str] | None = None) -> list[date]:
    """The trade dates that have bars, inside the period (both ends included) and of the given weekdays."""
    if frame.height == 0:
        return []
    td = frame["trade_date"] if "trade_date" in frame.columns else frame.select(trade_date_expr("ts"))["trade_date"]
    out = sorted(set(td.to_list()))
    if period is not None:
        s, e = getattr(period, "start", None), getattr(period, "end", None)
        out = [d for d in out if (s is None or d >= s) and (e is None or d <= e)]
    if weekdays:
        names = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
        keep = {w.lower()[:3] for w in weekdays}
        out = [d for d in out if names[d.weekday()] in keep]
    return out
