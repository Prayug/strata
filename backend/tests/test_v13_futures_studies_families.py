"""Futures path and session studies (docs/FUTURES_DESIGN.md section 6) on hand-built bars.

Every frame here is SYNTHETIC: prices made up so that the answer can be worked out by hand, written beside each test.
Every study runs through `studies.run`, so each answer is also the agreement of the two calculations (numpy and plain loops).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from strata.futures import studies, studies_ref
from strata.futures import types as T

NY = ZoneInfo("America/New_York")
UTC = timezone.utc
NQ = T.BUILTIN_SPECS["NQ"]


def info(bar_minutes: int = 5) -> T.SeriesInfo:
    return T.SeriesInfo(provider="synthetic", series_id="NQZ2026", root="NQ", kind="contract", res=f"{bar_minutes}m", bar_seconds=bar_minutes * 60,
                        contract="NQZ2026", synthetic=True)


def bars(start_ny: datetime, prices: list, minutes: int = 5) -> list[tuple]:
    """Consecutive bars from a New York wall-clock start. A price is a number (a flat bar) or (open, high, low, close)."""
    t = start_ny.replace(tzinfo=NY).astimezone(UTC)
    out = []
    for p in prices:
        o, h, l, c = (p, p, p, p) if isinstance(p, (int, float)) else p
        out.append((t, float(o), float(h), float(l), float(c)))
        t += timedelta(minutes=minutes)
    return out


def frame(rows: list[tuple], minutes: int = 5, segments: list[int] | None = None, volume: float | None = 1.0) -> pl.DataFrame:
    recs = []
    for k, (ts, o, h, l, c) in enumerate(sorted(rows)):
        ny = ts.astimezone(NY)
        td = ny.date() + timedelta(days=1) if ny.hour >= 18 else ny.date()
        recs.append({"ts": ts, "open": o, "high": h, "low": l, "close": c, "volume": volume, "open_interest": None, "trade_date": td,
                     "series": "NQZ2026", "contract": "NQZ2026", "segment": segments[k] if segments else 0, "adj": 0.0, "bar_seconds": minutes * 60})
    return pl.DataFrame(recs, schema=T.FRAME_SCHEMA)


def plan(measure: dict, bar_minutes: int = 5, **kw) -> T.FuturesStudy:
    return T.FuturesStudy.model_validate({"symbol": "NQ", "bar_minutes": bar_minutes, "measure": measure, **kw})


def confirmed(f, p, other=None, minutes: int = 5) -> dict:
    out = studies.run(f, info(minutes), NQ, p, other)
    assert out["check"]["agree"], out["check"]
    assert out["status"] in ("confirmed", "empty")
    return out["result"]


# ----------------------------------------------------------------------------- first passage
def _fp_days():
    """Four trade dates, entry at the 09:30 bar's open (100). Target +10, stop -5, long:
    day 1: the second bar reaches 111 -> target, decided at the end of bar 2 = 10 minutes
    day 2: the first bar reaches 94 -> stop, 5 minutes
    day 3: the first bar reaches 111 and 94 -> both_in_one_bar (never assigned)
    day 4: stays inside 98..102 until 10:00 -> neither"""
    rows = []
    rows += bars(datetime(2026, 1, 5, 9, 30), [(100, 104, 98, 103), (103, 111, 102, 110), 110, 110, 110, 110])
    rows += bars(datetime(2026, 1, 6, 9, 30), [(100, 101, 94, 95), 95, 95, 95, 95, 95])
    rows += bars(datetime(2026, 1, 7, 9, 30), [(100, 111, 94, 100), 100, 100, 100, 100, 100])
    rows += bars(datetime(2026, 1, 8, 9, 30), [(100, 102, 98, 101), 101, 99, 100, 101, 100])
    return frame(rows)


def test_first_passage_counts_target_stop_both_in_one_bar_and_neither_apart():
    r = confirmed(_fp_days(), plan({"type": "first_passage", "entries": {"type": "at_time", "at": "09:30"}, "target": 10, "stop": 5,
                                    "side": "long", "horizon": {"until": "10:00"}}))
    f = r["figures"]["all"]
    assert (f["entries"], f["target_first"], f["stop_first"], f["both_in_one_bar"], f["neither"]) == (4, 1, 1, 1, 1)
    assert f["target_first_percent"] == pytest.approx(50.0)          # 1 of the 2 decided without ambiguity
    assert f["target_first_percent_low"] == pytest.approx(100 / 3)   # both-in-one-bar counted as the stop
    assert f["target_first_percent_high"] == pytest.approx(200 / 3)  # ... and as the target
    assert f["median_minutes_to_target"] == pytest.approx(10.0)
    assert f["median_minutes_to_stop"] == pytest.approx(5.0)
    assert f["break_even_percent"] == pytest.approx(100 * 5 / 15)
    assert r["baseline"]["break_even_percent"] is None  # 1 of 4 reached neither (25% > 2%): no driftless baseline (review F3)
    assert [x["outcome"] for x in r["rows"]] == ["target", "stop", "both_in_one_bar", "neither"]
    assert r["rows"][0]["time"] == "2026-01-05T14:30:00Z"            # each moment can be opened


def test_first_passage_both_sides_reports_a_short_as_the_mirror_of_the_long():
    r = confirmed(_fp_days(), plan({"type": "first_passage", "entries": {"type": "at_time", "at": "09:30"}, "target": 5, "stop": 10,
                                    "side": "both", "horizon": {"until": "10:00"}}))
    s = r["figures"]["short"]
    # short, target 95 below, stop 110 above: day 1 stop (bar 2 high 111), day 2 target (bar 1 low 94), day 3 both, day 4 neither
    assert (s["target_first"], s["stop_first"], s["both_in_one_bar"], s["neither"]) == (1, 1, 1, 1)
    assert r["figures"]["all"]["entries"] == 8


def test_random_side_is_reproducible_from_the_seed_and_differs_between_seeds():
    p = lambda seed: plan({"type": "first_passage", "entries": {"type": "at_time", "at": "09:30"}, "target": 10, "stop": 5, "side": "random",
                           "horizon": {"until": "10:00"}}, seed=seed)
    a = confirmed(_fp_days(), p(1))
    b = confirmed(_fp_days(), p(1))
    assert [x["side"] for x in a["rows"]] == [x["side"] for x in b["rows"]]
    sides = {tuple(x["side"] for x in confirmed(_fp_days(), p(s))["rows"]) for s in range(8)}
    assert len(sides) > 1


def test_a_missing_entry_bar_is_left_out_as_no_bar_and_counted():
    rows = bars(datetime(2026, 1, 5, 9, 30), [100] * 6) + bars(datetime(2026, 1, 6, 9, 45), [100] * 3)  # day 2 starts 09:45: nothing within 5 minutes of 09:30
    r = confirmed(frame(rows), plan({"type": "first_passage", "entries": {"type": "at_time", "at": "09:30"}, "target": 10, "stop": 5}))
    assert r["left_out"] == {"no_bar": 1} and r["left_out_examples"] == {"no_bar": ["2026-01-06"]}
    assert r["trade_dates"] == {"in_period": 2, "used": 1}


def test_a_path_that_crosses_a_segment_is_left_out_as_spans_roll():
    rows = bars(datetime(2026, 1, 5, 9, 30), [100, 100, 100, 100])
    r = confirmed(frame(rows, segments=[0, 0, 1, 1]), plan({"type": "first_passage", "entries": {"type": "at_time", "at": "09:30"}, "target": 10, "stop": 5}))
    assert r["left_out"] == {"spans_roll": 1} and r["rows"] == []


def test_every_entries_follow_the_window_and_atr_distances_need_history():
    # hourly entries in a 09:30-12:30 window on 5-minute bars: 09:30, 10:30, 11:30
    rows = bars(datetime(2026, 1, 5, 9, 30), [(100, 101, 99, 100)] * 36)
    w = {"start": "09:30", "end": "12:30"}
    r = confirmed(frame(rows), plan({"type": "excursion", "entries": {"type": "every", "minutes": 60, "window": w}, "horizon": {"minutes": 30}}))
    assert [x["entry_clock"] for x in r["rows"]] == ["09:30", "10:30", "11:30"]
    assert all(x["up_points"] == 1.0 and x["down_points"] == 1.0 and x["minutes"] == 30.0 for x in r["rows"])
    # an ATR of 14 bars needs 14 earlier bars of the segment: none at 09:30, 12 at 10:30 -> distance_unavailable twice;
    # at 11:30 every true range is 2 (99..101 around a close of 100) -> 1x ATR = 2 points
    r = confirmed(frame(rows), plan({"type": "first_passage", "entries": {"type": "every", "minutes": 60, "window": w},
                                     "target": {"atr": 1}, "stop": {"atr": 1}, "horizon": {"minutes": 30}}))
    assert r["left_out"] == {"distance_unavailable": 2}
    assert [x["target_points"] for x in r["rows"]] == [2.0]


# ----------------------------------------------------------------------------- excursion and time to move
def test_excursion_measures_up_down_and_end_from_the_entry_open():
    rows = bars(datetime(2026, 1, 5, 9, 30), [(100, 103, 99, 102), (102, 108, 101, 104), (104, 105, 96, 97)])
    rows += bars(datetime(2026, 1, 6, 9, 30), [(200, 201, 190, 195), (195, 196, 194, 195), (195, 210, 195, 209)])
    r = confirmed(frame(rows), plan({"type": "excursion", "entries": {"type": "at_time", "at": "09:30"}, "horizon": {"minutes": 15}}))
    assert [(x["up_points"], x["down_points"], x["end_points"]) for x in r["rows"]] == [(8.0, 4.0, -3.0), (10.0, 10.0, 9.0)]
    f = r["figures"]["all"]
    assert f["up_mean"] == 9.0 and f["down_mean"] == 7.0 and f["ending_above_percent"] == 50.0
    assert f["up_p90"] == pytest.approx(9.8)  # linear between 8 and 10


def test_time_to_move_reports_minutes_and_says_what_was_censored_and_why():
    # entry 100; +20 at the 3rd bar (15 minutes), +50 never: censored by the 30-minute horizon on day 1 and by the end of the day's bars on day 2
    day1 = bars(datetime(2026, 1, 5, 9, 30), [(100, 105, 99, 104), (104, 110, 103, 109), (109, 121, 108, 120)] + [120] * 9)
    day2 = bars(datetime(2026, 1, 6, 16, 45), [(100, 101, 99, 100), (100, 100, 79, 80), 80])  # the last bar ends at 17:00
    r = confirmed(frame(day1 + day2), plan({"type": "time_to_move", "entries": {"type": "at_time", "at": "09:30"}, "moves": [20, 50],
                                            "horizon": {"minutes": 30}}))
    f20, f50 = r["figures"]["20"], r["figures"]["50"]
    assert (f20["entries"], f20["reached"], f20["censored"]) == (1, 1, 0) and f20["median_minutes"] == 15.0
    assert (f50["reached"], f50["censored_horizon"], f50["censored_session_end"]) == (0, 1, 0)
    r = confirmed(frame(day1 + day2), plan({"type": "time_to_move", "entries": {"type": "at_time", "at": "16:45"}, "moves": [20, 50]}))
    assert r["figures"]["20"]["median_minutes"] == 10.0   # down 21 at the second bar
    assert r["figures"]["50"]["censored_session_end"] == 1


# ----------------------------------------------------------------------------- sessions, daylight saving, the Sunday open, early closes
def _utc_hours(day: date, first_hour: int, n: int, minutes: int = 60) -> list[tuple]:
    """Hourly bars starting at whole UTC hours; each bar's open is 100 + its UTC hour (so a window's first open names its start)."""
    out = []
    for k in range(n):
        t = datetime(day.year, day.month, day.day, tzinfo=UTC) + timedelta(hours=first_hour + k)
        out.append((t, 100.0 + t.hour, 100.5 + t.hour, 99.5 + t.hour, 100.0 + t.hour))
    return out


def test_london_session_follows_london_time_through_both_daylight_saving_changes():
    # 2026-01-15: both on winter time; 2026-03-16: New York on summer time, London not yet; 2026-07-15: both on summer time.
    rows = _utc_hours(date(2026, 1, 15), 0, 16) + _utc_hours(date(2026, 3, 16), 0, 16) + _utc_hours(date(2026, 7, 15), 0, 16)
    r = confirmed(frame(rows, minutes=60), plan({"type": "sessions", "windows": ["london"]}, bar_minutes=60), minutes=60)
    opens = {x["trade_date"]: x["open"] for x in r["rows"]}
    assert opens == {"2026-01-15": 108.0, "2026-03-16": 108.0, "2026-07-15": 107.0}  # 08:00 London = 08:00 UTC in winter, 07:00 UTC in summer
    closes = {x["trade_date"]: x["close"] for x in r["rows"]}
    assert closes == {"2026-01-15": 112.0, "2026-03-16": 112.0, "2026-07-15": 111.0}  # last bar starts one hour before 13:00 London


def test_asia_session_of_a_trade_date_is_the_evening_before_in_new_york():
    # 09:00 Tokyo = 00:00 UTC, which is 19:00 (winter) or 20:00 (summer) New York time on the calendar day before the trade date
    rows = _utc_hours(date(2026, 7, 14), 22, 10)  # 22:00 UTC on the 14th to 07:00 UTC on the 15th
    r = confirmed(frame(rows, minutes=60), plan({"type": "sessions", "windows": ["asia"]}, bar_minutes=60), minutes=60)
    assert [(x["trade_date"], x["open"], x["close"]) for x in r["rows"]] == [("2026-07-15", 100.0, 105.0)]


def test_the_sunday_evening_open_belongs_to_monday_and_an_early_close_leaves_the_full_session_out():
    # Monday 2026-01-12: bars from Sunday 18:00 to Monday 17:00 New York time (complete).
    # Friday 2026-11-27 (day after Thanksgiving): bars from Thursday 18:00 to Friday 13:00 only (an early close).
    mon = bars(datetime(2026, 1, 11, 18, 0), [(1000 + k, 1000.5 + k, 999.5 + k, 1000 + k) for k in range(23)], minutes=60)
    fri = bars(datetime(2026, 11, 26, 18, 0), [500] * 19, minutes=60)
    r = confirmed(frame(mon + fri, minutes=60), plan({"type": "sessions", "windows": ["eth", "rth"]}, bar_minutes=60), minutes=60)
    eth = [x for x in r["rows"] if x["window"] == "eth"]
    assert [(x["trade_date"], x["open"], x["close"]) for x in eth] == [("2026-01-12", 1000.0, 1022.0)]  # Sunday 18:00 bar opens Monday's session
    assert r["left_out"] == {"window_incomplete": 2}   # Friday's eth and rth both end at 13:00, not 17:00 / 16:00
    assert r["left_out_examples"]["window_incomplete"] == ["2026-11-27"]
    # rth on hourly bars: the bars 10:00..15:00 fit [09:30, 16:00); the first starts 30 minutes late (within one bar) and 6 of 6.5 bars -> ok
    assert [x["trade_date"] for x in r["rows"] if x["window"] == "rth"] == ["2026-01-12"]


def test_session_statistics_give_change_range_and_excursions_from_the_window_open():
    rows = bars(datetime(2026, 1, 5, 9, 30), [(100, 104, 97, 103), (103, 106, 102, 105)], minutes=5)
    w = {"start": "09:30", "end": "09:40", "label": "first ten"}
    r = confirmed(frame(rows), plan({"type": "sessions", "windows": [w]}))
    x = r["rows"][0]
    assert (x["change_points"], x["range_points"], x["up_points"], x["down_points"], x["volume"]) == (5.0, 9.0, 6.0, 3.0, 2.0)
    assert r["figures"]["first ten"]["up_days_percent"] == 100.0


# ----------------------------------------------------------------------------- session-conditional
def test_session_conditional_compares_the_qualifying_dates_with_the_unconditional_baseline():
    # london (03:00-08:00 New York in January) moves +20, -5, +30; the New York morning then moves +10, -4, -6.
    rows = []
    spec = [(5, 20, 10), (6, -5, -4), (7, 30, -6)]
    for d, lc, nc in spec:
        rows += bars(datetime(2026, 1, d, 3, 0), [(100, 100, 100, 100)] * 59 + [(100, 100 + max(lc, 0), 100 + min(lc, 0), 100 + lc)], minutes=5)
        rows += bars(datetime(2026, 1, d, 9, 30), [(200, 200, 200, 200)] * 29 + [(200, 200 + max(nc, 0), 200 + min(nc, 0), 200 + nc)], minutes=5)
    r = confirmed(frame(rows), plan({"type": "session_conditional", "given": "london", "move": {"op": ">=", "points": 15}, "then": "ny_morning"}))
    assert [x["qualifies"] for x in r["rows"]] == [True, False, True]
    assert r["figures"]["dates"] == 2 and r["figures"]["then_up_percent"] == 50.0 and r["figures"]["then_mean_change"] == 2.0
    assert r["baseline"]["dates"] == 3 and r["baseline"]["then_mean_change"] == 0.0
    assert r["baseline"]["then_up_percent"] == pytest.approx(100 / 3)


def test_session_conditional_refuses_overlapping_windows_date_by_date():
    rows = bars(datetime(2026, 1, 5, 9, 30), [100] * 30)
    r = confirmed(frame(rows), plan({"type": "session_conditional", "given": "rth", "move": {"op": ">=", "points": 1}, "then": "ny_afternoon"}))
    assert r["left_out"] == {"windows_overlap": 1} and r["rows"] == []


# ----------------------------------------------------------------------------- level breaks
def _asia_then_watch(d: int, asia: list, watch: list) -> list[tuple]:
    """Asia (09:00-15:00 Tokyo = 19:00-01:00 New York in January) as 6 hourly bars, then hourly bars of the watch from 01:00 New York."""
    return bars(datetime(2026, 1, d - 1, 19, 0), asia, minutes=60) + bars(datetime(2026, 1, d, 1, 0), watch, minutes=60)


def test_asia_high_break_reaching_the_asia_low_before_another_50_points():
    asia = [(100, 110, 90, 100)] + [100] * 5            # Asia high 110, low 90
    day1 = _asia_then_watch(6, asia, [(100, 111, 100, 111), (111, 161, 110, 160), 160, 160])        # broken at 01:00; 160 = 110 + 50 next -> continuation
    day2 = _asia_then_watch(7, asia, [(100, 112, 100, 101), (101, 102, 89, 90), 90, 90])            # broken; then the Asia low 90 -> reversal
    day3 = _asia_then_watch(8, asia, [(100, 109, 95, 100)] * 4)                                    # never broken
    day4 = _asia_then_watch(9, asia, [(111, 165, 85, 100), 100, 100, 100])                          # opens beyond 110 (the break at its open), then both levels in one bar (review F2)
    p = plan({"type": "level_break", "of": "asia", "side": "high", "watch": {"start": {"clock": "15:00", "zone": "Asia/Tokyo"}, "end": "05:00"},
              "continuation": 50, "reversal_to": "opposite_extreme"}, bar_minutes=60)
    r = confirmed(frame(day1 + day2 + day3 + day4, minutes=60), p, minutes=60)
    f = r["figures"]["high"]
    assert (f["dates"], f["broken"], f["continuation_first"], f["reversal_first"], f["both_in_one_bar"], f["neither"]) == (4, 3, 1, 1, 1, 0)
    assert f["reversal_percent"] == 50.0 and f["reversal_percent_low"] == pytest.approx(100 / 3) and f["reversal_percent_high"] == pytest.approx(200 / 3)
    assert f["closed_back_inside_percent"] == pytest.approx(200 / 3)   # days 2 and 4 end back under 110
    assert r["baseline"]["driftless_continuation_percent"] == pytest.approx(100 * 20 / 70)   # 20 back to the low, 50 further on
    assert [x["break_time"] for x in r["rows"]][0] == "2026-01-06T06:00:00Z"


# ----------------------------------------------------------------------------- opening range
def test_opening_range_counts_dates_that_took_both_sides_and_which_came_first():
    rng = [(100, 105, 95, 100)] + [100] * 5                # 09:30-10:00 range 95..105 on 5-minute bars
    d1 = bars(datetime(2026, 1, 5, 9, 30), rng + [(100, 106, 100, 104)] + [102] * 10 + [(100, 100, 94, 96)] + [96] * 59)   # high first, then low
    d2 = bars(datetime(2026, 1, 6, 9, 30), rng + [101] * 72)                                                              # neither
    d3 = bars(datetime(2026, 1, 7, 9, 30), rng + [(100, 106, 94, 100)] + [100] * 71)                                      # both in the same bar
    r = confirmed(frame(d1 + d2 + d3), plan({"type": "opening_range", "minutes": 30}))
    f = r["figures"]
    assert (f["dates"], f["both"], f["neither"], f["first_high"], f["first_same_bar"]) == (3, 2, 1, 1, 1)
    assert f["both_percent"] == pytest.approx(200 / 3)
    assert f["median_minutes_between"] == 55.0    # 10:00 to 10:55
    assert r["rows"][0]["close_vs_range"] == "inside" and r["rows"][2]["first"] == "same_bar"


# ----------------------------------------------------------------------------- time profile and relationship
def test_time_profile_ranks_buckets_and_both_calculations_agree():
    rows = []
    for d in range(5, 10):
        rows += bars(datetime(2026, 1, d, 9, 30), [(100 + (k % 4), 101 + (k % 4), 99 + (k % 4), 100 + ((k + d) % 4)) for k in range(78)])
    r = confirmed(frame(rows), plan({"type": "time_profile", "bucket_minutes": 30, "window": "rth"}))
    assert r["figures"]["buckets_looked_at"] == 13 and r["figures"]["buckets"][0]["dates"] == 5


def test_relationship_counts_missing_bars_and_never_fills_them():
    a = bars(datetime(2026, 1, 5, 9, 30), [100, 101, 102, 101, 103, 104])
    b = bars(datetime(2026, 1, 5, 9, 30), [1000, 1020, 1040, 1020, 1060, 1080])
    b = [x for k, x in enumerate(b) if k != 3]         # the second instrument lacks the 09:45 bar
    r = confirmed(frame(a), plan({"type": "relationship", "other": "BTC", "lags": 1, "rolling_dates": 5}), other=(frame(b), info(), T.SPOT_SPECS["BTC"]))
    f = r["figures"]
    assert (f["bars_aligned"], f["bars_only_first"], f["bars_only_second"]) == (5, 1, 0)
    assert r["left_out"] == {"not_aligned": 1}
    assert f["pairs"] == 3 and f["pairs_not_consecutive"] == 2   # 09:35, 09:40, 09:55 have an aligned bar just before; 09:30 and 09:50 do not
    assert [x["time"] for x in r["rows"]] == ["2026-01-05T14:35:00Z", "2026-01-05T14:40:00Z", "2026-01-05T14:55:00Z"]


# ----------------------------------------------------------------------------- the check itself
def test_a_disagreement_between_the_calculations_withholds_the_figures():
    f = _fp_days().with_columns(pl.col("trade_date") + pl.duration(days=1))   # a wrong trade-date column: only the reference works its own
    p = plan({"type": "first_passage", "entries": {"type": "at_time", "at": "09:30"}, "target": 10, "stop": 5, "horizon": {"until": "10:00"}})
    out = studies.run(f, info(), NQ, p)
    assert out["status"] == "withheld" and out["result"] is None and out["check"]["differences_total"] > 0
    assert "unconfirmed" in out


def test_daily_bars_are_refused_by_both_calculations():
    rows = bars(datetime(2026, 1, 4, 18, 0), [100, 101], minutes=1440)
    p = plan({"type": "sessions", "windows": ["rth"]}, bar_minutes=60)
    for mod in (studies, studies_ref):
        with pytest.raises(ValueError, match="daily"):
            mod.calculate(frame(rows, minutes=1440), info(), NQ, p)


def test_the_interval_allows_for_neighbouring_dates_and_needs_fifteen_of_them():
    # V14 (FU11): it needed ten, and at ten dates it held the true value 58 times in 100
    rows = []
    for k in range(18):
        d = date(2026, 1, 5) + timedelta(days=k)
        rows += bars(datetime(d.year, d.month, d.day, 9, 30), [(100, 111 if k % 3 else 101, 94 if k % 3 == 0 else 99, 100)] + [100] * 5)
    p = plan({"type": "first_passage", "entries": {"type": "at_time", "at": "09:30"}, "target": 10, "stop": 5, "horizon": {"until": "10:00"}})
    out = studies.run(frame(rows), info(), NQ, p)
    lo, hi = out["intervals"]["target_first_percent"]
    assert 0.0 <= lo <= out["result"]["figures"]["all"]["target_first_percent"] <= hi <= 100.0
    assert studies.interval(out["result"]["rows"][:14], "target_first_percent", p) is None


# ----------------------------------------------------------------------------- the clock-change days themselves
def test_an_entry_in_los_angeles_time_moves_in_utc_when_the_clocks_change():
    # 06:30 Los Angeles: 14:30 UTC on Friday 2026-03-06 (PST), 13:30 UTC on Monday 2026-03-09 (PDT, the day after the change)
    rows = bars(datetime(2026, 3, 6, 9, 0), [100] * 12) + bars(datetime(2026, 3, 9, 9, 0), [100] * 12)
    r = confirmed(frame(rows), plan({"type": "excursion", "entries": {"type": "at_time", "at": {"clock": "06:30", "zone": "America/Los_Angeles"}},
                                     "horizon": {"minutes": 10}}))
    assert [x["time"] for x in r["rows"]] == ["2026-03-06T14:30:00Z", "2026-03-09T13:30:00Z"]


def test_the_full_session_on_the_spring_and_autumn_change_dates_is_23_hours_from_18_00_new_york():
    # Monday 2026-03-09 opens Sunday 18:00 EDT (22:00 UTC); Monday 2026-11-02 opens Sunday 18:00 EST (23:00 UTC)
    spring = bars(datetime(2026, 3, 8, 18, 0), [(200 + k, 200.5 + k, 199.5 + k, 200 + k) for k in range(23)], minutes=60)
    autumn = bars(datetime(2026, 11, 1, 18, 0), [(300 + k, 300.5 + k, 299.5 + k, 300 + k) for k in range(23)], minutes=60)
    r = confirmed(frame(spring + autumn, minutes=60), plan({"type": "sessions", "windows": ["eth"]}, bar_minutes=60), minutes=60)
    assert [(x["trade_date"], x["open"], x["close"]) for x in r["rows"]] == [("2026-03-09", 200.0, 222.0), ("2026-11-02", 300.0, 322.0)]
    assert r["left_out"] == {}


def test_a_window_whose_bars_span_a_roll_is_left_out_and_counted():
    rows = bars(datetime(2026, 1, 5, 9, 30), [100] * 6)
    r = confirmed(frame(rows, segments=[3, 3, 3, 4, 4, 4]), plan({"type": "sessions", "windows": [{"start": "09:30", "end": "10:00"}]}))
    assert r["left_out"] == {"spans_roll": 1} and r["rows"] == []


def test_level_break_low_side_with_a_midpoint_reversal_and_the_period_and_weekday_filters():
    asia = [(100, 110, 90, 100)] + [100] * 5            # Asia high 110, low 90, midpoint 100
    tue = _asia_then_watch(6, asia, [(95, 96, 89, 90), (90, 91, 60, 61), 61, 61])      # low broken; 90 - 25 = 65 reached next -> continuation
    wed = _asia_then_watch(7, asia, [(95, 96, 88, 95), (95, 101, 94, 100), 100, 100])  # low broken; back to the midpoint 100 -> reversal
    thu = _asia_then_watch(8, asia, [(95, 96, 70, 95)] * 4)                            # left out by the weekday filter
    p = plan({"type": "level_break", "of": "asia", "side": "low", "watch": {"start": {"clock": "15:00", "zone": "Asia/Tokyo"}, "end": "05:00"},
              "continuation": 25, "reversal_to": "midpoint"}, bar_minutes=60, weekdays=["tue", "wed"], period={"start": "2026-01-06", "end": "2026-01-08"})
    r = confirmed(frame(tue + wed + thu, minutes=60), p, minutes=60)
    assert r["trade_dates"]["in_period"] == 2
    assert [(x["trade_date"], x["outcome"], x["other_level"], x["continuation_level"]) for x in r["rows"]] == [
        ("2026-01-06", "continuation", 100.0, 65.0), ("2026-01-07", "reversal", 100.0, 65.0)]


def test_time_to_move_in_one_direction_ignores_the_other():
    rows = bars(datetime(2026, 1, 5, 9, 30), [(100, 101, 70, 75), (75, 121, 75, 120)])
    p = lambda direction: plan({"type": "time_to_move", "entries": {"type": "at_time", "at": "09:30"}, "moves": [20], "direction": direction,
                                "horizon": {"minutes": 10}})  # the two bars are the whole horizon (without one the path is incomplete, review F4)
    assert confirmed(frame(rows), p("up"))["figures"]["20"]["median_minutes"] == 10.0
    assert confirmed(frame(rows), p("down"))["figures"]["20"]["median_minutes"] == 5.0
    assert confirmed(frame(rows), p("either"))["figures"]["20"]["median_minutes"] == 5.0
