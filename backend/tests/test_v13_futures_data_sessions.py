"""V13 futures data (F1): the trade date, the Globex week, sessions in their own zones. Every frame here is SYNTHETIC (hand-built)."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from strata.futures import sessions as S
from strata.futures import types as T
from strata.futures.store import to_frame

NY = ZoneInfo("America/New_York")
UTC = timezone.utc


def ny(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=NY).astimezone(UTC)


def synthetic_frame(days: list[date], bar_minutes: int = 60, close_ny: tuple[int, int] = (17, 0), skip=()) -> pl.DataFrame:
    """SYNTHETIC bars: every bar of each trade date from 18:00 New York the evening before to `close_ny`, price 100 + bar number."""
    rows, k = [], 0
    for d in days:
        t = S.day_span(d)[0]
        end = datetime(d.year, d.month, d.day, *close_ny, tzinfo=NY).astimezone(UTC)
        while t < end:
            if t not in skip:
                p = 100.0 + k * 0.25
                rows.append({"ts": t, "open": p, "high": p + 0.5, "low": p - 0.5, "close": p + 0.25, "volume": 10.0})
            k += 1
            t += timedelta(minutes=bar_minutes)
    info = T.SeriesInfo(provider="synthetic", series_id="NQZ2026", root="NQ", kind="contract", res=f"{bar_minutes}m", bar_seconds=bar_minutes * 60,
                        contract="NQZ2026", synthetic=True)
    return to_frame(pl.DataFrame(rows, schema={"ts": pl.Datetime("us", "UTC"), "open": pl.Float64, "high": pl.Float64, "low": pl.Float64,
                                                "close": pl.Float64, "volume": pl.Float64}), info)


def test_sunday_evening_bar_belongs_to_monday():
    sunday_1800 = ny(2026, 3, 8, 18)  # also the first evening of US summer time
    assert S.trade_date_of(sunday_1800) == date(2026, 3, 9)
    assert S.trade_date_of(ny(2026, 3, 8, 17, 59)) == date(2026, 3, 8)
    df = pl.DataFrame({"ts": [sunday_1800, ny(2026, 3, 9, 9, 30), ny(2026, 3, 9, 17, 59), ny(2026, 3, 9, 18)]}, schema={"ts": pl.Datetime("us", "UTC")})
    got = df.select(S.trade_date_expr("ts"))["ts"].to_list()
    assert got == [date(2026, 3, 9), date(2026, 3, 9), date(2026, 3, 9), date(2026, 3, 10)]


def test_day_span_and_the_17_to_18_break():
    lo, hi = S.day_span(date(2026, 7, 15))
    assert lo == ny(2026, 7, 14, 18) and hi == ny(2026, 7, 15, 18)
    s0, s1 = S.session_span(date(2026, 7, 15))
    assert s0 == lo and s1 == ny(2026, 7, 15, 17)  # the hour 17:00-18:00 belongs to no session
    assert S.session_span(date(2026, 7, 15), "always") == (lo, hi)
    with pytest.raises(ValueError):
        S.session_span(date(2026, 7, 15), "nyse")


@pytest.mark.parametrize("d, start_ny, end_ny", [
    (date(2026, 1, 14), (3, 0), (8, 0)),    # both on winter time: London is 5 hours ahead
    (date(2026, 3, 10), (4, 0), (9, 0)),    # US on summer time since 8 March, Britain not until 29 March: 4 hours ahead
    (date(2026, 3, 31), (3, 0), (8, 0)),    # both on summer time
    (date(2026, 10, 28), (4, 0), (9, 0)),   # Britain back on winter time 25 October, the US not until 1 November
    (date(2026, 11, 3), (3, 0), (8, 0)),
])
def test_london_session_in_new_york_time_across_daylight_saving(d, start_ny, end_ny):
    b = S.window_bounds(T.Window(session="london"), d)
    assert b == (ny(d.year, d.month, d.day, *start_ny), ny(d.year, d.month, d.day, *end_ny))


def test_asia_session_starts_the_evening_before_and_moves_with_new_york_daylight_saving():
    winter = S.window_bounds(T.Window(session="asia"), date(2026, 3, 6))   # Friday, US winter time
    summer = S.window_bounds(T.Window(session="asia"), date(2026, 3, 9))   # Monday after the US change; Tokyo has none
    assert winter == (ny(2026, 3, 5, 19), ny(2026, 3, 6, 1))
    assert summer == (ny(2026, 3, 8, 20), ny(2026, 3, 9, 2))


def test_new_york_window_resolves_on_the_daylight_saving_sunday_trade_date():
    # trade date Monday 2026-03-09 begins Sunday 18:00 EDT (the clocks changed at 02:00 that Sunday, while the market was closed)
    lo, hi = S.day_span(date(2026, 3, 9))
    assert (hi - lo) == timedelta(hours=24)
    assert S.window_bounds(T.Window(session="rth"), date(2026, 3, 9)) == (ny(2026, 3, 9, 9, 30), ny(2026, 3, 9, 16))
    assert S.window_bounds(T.Window(session="eth"), date(2026, 3, 9)) == (ny(2026, 3, 8, 18), ny(2026, 3, 9, 17))
    la = T.Window(start=T.Moment(clock="06:30", zone="America/Los_Angeles"), end=T.Moment(clock="16:00"))
    assert S.window_bounds(la, date(2026, 3, 9)) == (ny(2026, 3, 9, 9, 30), ny(2026, 3, 9, 16))


def test_window_with_end_before_start_has_no_bounds():
    w = T.Window(start=T.Moment(clock="12:00"), end=T.Moment(clock="10:00"))
    assert S.window_bounds(w, date(2026, 7, 15)) is None


def test_window_texts_and_moments():
    assert S.window_text(T.Window(session="london")) == "the London session (08:00 to 13:00 London time)"
    w = T.Window(start=T.Moment(clock="06:30", zone="America/Los_Angeles"), end=T.Moment(clock="16:00"))
    assert S.window_text(w) == "from 06:30 Los Angeles time to 16:00 New York time"
    a, b = S.window_moments(T.Window(session="london", end=T.Moment(clock="09:30")))
    assert (a.clock, a.zone, b.clock, b.zone) == ("08:00", "Europe/London", "09:30", "America/New_York")


def test_on_grid_refuses_half_hour_on_hourly_bars():
    assert S.on_grid(T.Moment(clock="09:30"), 300)
    assert not S.on_grid(T.Moment(clock="09:30"), 3600)
    assert S.on_grid(T.Moment(clock="08:00", zone="Europe/London"), 3600)
    assert not S.on_grid(T.Moment(clock="09:00", zone="Asia/Kolkata"), 3600)  # 03:30 UTC


def test_session_table_marks_early_close_short_and_missing_weekday_closed():
    days = [date(2026, 11, 24), date(2026, 11, 25), date(2026, 11, 27)]  # Thanksgiving Thursday 26 Nov absent
    full = synthetic_frame(days[:2])
    early = synthetic_frame([days[2]], close_ny=(13, 0))  # SYNTHETIC early close at 13:00 New York
    frame = pl.concat([full, early]).sort("ts")
    st = S.session_table(frame)
    status = dict(zip(st["trade_date"].to_list(), st["status"].to_list()))
    assert status == {date(2026, 11, 24): "full", date(2026, 11, 25): "full", date(2026, 11, 26): "closed", date(2026, 11, 27): "short"}
    hol = dict(zip(st["trade_date"].to_list(), st["nyse_holiday"].to_list()))
    assert hol[date(2026, 11, 26)] is True and hol[date(2026, 11, 24)] is False
    row = st.filter(pl.col("trade_date") == date(2026, 11, 24)).row(0, named=True)
    assert row["bars"] == 23 and row["i0"] == 0 and row["i1"] == 23


def test_window_table_statuses_ok_incomplete_missing_and_spans_roll():
    days = [date(2026, 7, 13), date(2026, 7, 14), date(2026, 7, 15)]
    hole = {ny(2026, 7, 14, h) for h in (10, 11, 12)}  # SYNTHETIC missing bars inside RTH on the 14th
    frame = synthetic_frame(days, bar_minutes=60, skip=hole)
    seg = (frame["trade_date"] == date(2026, 7, 15)) & (frame["ts"] >= ny(2026, 7, 15, 12))
    frame = frame.with_columns(pl.when(seg).then(1).otherwise(0).cast(pl.Int32).alias("segment"))
    w = T.Window(start=T.Moment(clock="09:00"), end=T.Moment(clock="16:00"))
    wt = S.window_table(frame, w)
    got = dict(zip(wt["trade_date"].to_list(), wt["status"].to_list()))
    assert got == {date(2026, 7, 13): "ok", date(2026, 7, 14): "window_incomplete", date(2026, 7, 15): "spans_roll"}
    r = wt.row(0, named=True)
    assert r["bars"] == 7 and r["expected"] == 7 and frame["ts"][r["i0"]] == ny(2026, 7, 13, 9)
    # a weekday without bars is window_missing
    frame2 = synthetic_frame([date(2026, 7, 13), date(2026, 7, 15)])
    assert S.window_table(frame2, w).filter(pl.col("trade_date") == date(2026, 7, 14))["status"][0] == "window_missing"


def test_trade_dates_period_and_weekdays():
    frame = synthetic_frame([date(2026, 7, 13), date(2026, 7, 14), date(2026, 7, 17)])
    assert S.trade_dates(frame) == [date(2026, 7, 13), date(2026, 7, 14), date(2026, 7, 17)]
    assert S.trade_dates(frame, T.Period(start=date(2026, 7, 14)), ["fri"]) == [date(2026, 7, 17)]
