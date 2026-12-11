"""V13 futures data (F1): built continuous series, back-adjustment, roll location in a provider-rolled series.
Every frame here is SYNTHETIC (hand-built prices), never market data."""

from datetime import date, timedelta
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from strata.futures import continuous as C
from strata.futures import sessions as S
from strata.futures import specs
from strata.futures import types as T
from strata.futures.store import to_frame

NY = ZoneInfo("America/New_York")
NQ = T.BUILTIN_SPECS["NQ"]


def weekdays(first: date, last: date) -> list[date]:
    out, d = [], first
    while d <= last:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def bars(days, price, bar_minutes=60, volume=lambda d: 100.0) -> pl.DataFrame:
    """SYNTHETIC hourly Globex bars: price(d, k) gives the open of bar k of trade date d; each bar closes 0.25 above its open."""
    rows = []
    for d in days:
        t, end, k = S.day_span(d)[0], S.session_span(d)[1], 0
        while t < end:
            p = price(d, k)
            rows.append({"ts": t, "open": p, "high": p + 1.0, "low": p - 1.0, "close": p + 0.25, "volume": volume(d)})
            t += timedelta(minutes=bar_minutes)
            k += 1
    return pl.DataFrame(rows, schema={"ts": pl.Datetime("us", "UTC"), "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64})


def contract(cid: str, days, price, volume=lambda d: 100.0):
    p = specs.parse_series(cid)
    ff, ft = specs.front_span(NQ, cid)
    info = T.SeriesInfo(provider="synthetic", series_id=cid, root="NQ", kind="contract", res="60m", bar_seconds=3600, contract=cid,
                        expiration=specs.expiration_date(NQ, p["year"], p["month"]), front_from=ff, front_to=ft, synthetic=True)
    return to_frame(bars(days, price, volume=volume), info), info


def two_contracts(volume_u=lambda d: 100.0, volume_z=lambda d: 50.0):
    # NQU2026 expires Friday 2026-09-18 (calendar roll trade date 2026-09-10); NQZ2026 trades 100 points higher throughout
    days = weekdays(date(2026, 9, 1), date(2026, 9, 18))
    u = contract("NQU2026", days, lambda d, k: 1000.0, volume_u)
    z = contract("NQZ2026", days, lambda d, k: 1100.0, volume_z)
    return u, z


def test_calendar_roll_starts_a_new_segment_at_the_first_bar_of_the_roll_date():
    u, z = two_contracts()
    frame, info, rolls = C.build([z, u], NQ)
    assert info.kind == "built_continuous" and info.series_id == "NQ.b" and info.rolls == "known"
    roll_day = date(2026, 9, 10)  # expiration 18 Sep minus 8 days
    assert rolls.height == 1
    r = rolls.row(0, named=True)
    assert r["trade_date"] == roll_day and r["ts"] == S.day_span(roll_day)[0]  # the 18:00 bar of the evening before
    assert (r["from_contract"], r["to_contract"]) == ("NQU2026", "NQZ2026")
    assert (r["from_price"], r["to_price"], r["gap"]) == (1000.25, 1100.25, 100.0)
    before, after = frame.filter(pl.col("trade_date") < roll_day), frame.filter(pl.col("trade_date") >= roll_day)
    assert set(before["contract"]) == {"NQU2026"} and set(before["segment"]) == {0}
    assert set(after["contract"]) == {"NQZ2026"} and set(after["segment"]) == {1}
    # prices are each contract's own: the 100-point jump is in the data, not smoothed
    assert before["open"].max() == 1000.0 and after["open"].min() == 1100.0
    assert frame["ts"].is_sorted() and frame["ts"].n_unique() == frame.height


def test_back_adjustment_by_difference_adds_later_gaps_for_signals_only():
    u, z = two_contracts()
    frame, info, _ = C.build([u, z], NQ, adjust="difference")
    assert info.signal_adjust == "difference"
    old = frame.filter(pl.col("segment") == 0)
    assert set(old["adj"]) == {100.0} and set(frame.filter(pl.col("segment") == 1)["adj"]) == {0.0}
    s = C.signal_prices(frame, info)
    assert s.filter(pl.col("segment") == 0)["sopen"].unique().to_list() == [1100.0]
    assert old["open"].unique().to_list() == [1000.0]  # the prices themselves are never adjusted


def test_back_adjustment_by_ratio_multiplies_later_ratios():
    u, z = two_contracts()
    frame, info, rolls = C.build([u, z], NQ, adjust="ratio")
    ratio = 1100.25 / 1000.25
    assert rolls["ratio"][0] == pytest.approx(ratio)
    assert frame.filter(pl.col("segment") == 0)["adj"].unique().to_list() == [pytest.approx(ratio)]
    assert frame.filter(pl.col("segment") == 1)["adj"].unique().to_list() == [1.0]
    s = C.signal_prices(frame, info)
    assert s.filter(pl.col("segment") == 0)["sclose"][0] == pytest.approx(1000.25 * ratio)


def test_volume_rule_rolls_the_trade_date_after_the_next_contract_trades_more():
    u, z = two_contracts(volume_u=lambda d: 100.0, volume_z=lambda d: 200.0 if d >= date(2026, 9, 8) else 10.0)
    _, _, rolls = C.build([u, z], NQ, T.RollRule(type="volume"))
    assert rolls["trade_date"][0] == date(2026, 9, 9)  # Z traded more on 8 Sep: from the next trade date


def test_volume_rule_rolls_at_the_latest_the_trade_date_before_expiration():
    u, z = two_contracts(volume_u=lambda d: 100.0, volume_z=lambda d: 10.0)
    _, _, rolls = C.build([u, z], NQ, T.RollRule(type="volume"))
    assert rolls["trade_date"][0] == date(2026, 9, 17)


def test_a_missing_contract_ends_the_built_series_at_the_hole():
    days = weekdays(date(2026, 9, 1), date(2026, 12, 18))
    u = contract("NQU2026", days[:15], lambda d, k: 1000.0)
    h = contract("NQH2027", days, lambda d, k: 1200.0)  # NQZ2026 is not given
    frame, info, rolls = C.build([u, h], NQ)
    assert set(frame["contract"]) == {"NQU2026"} and rolls.height == 0
    assert any("NQU2026" in x and "not stored" in x for x in info.limitations)


def provider_series(jump_day: date | None, jump: float = 300.0, days=None):
    """SYNTHETIC provider-rolled hourly series: a small daily drift, and one jump of `jump` points at the first bar of `jump_day`."""
    days = days or weekdays(date(2026, 7, 20), date(2026, 9, 30))

    def price(d, k):
        base = 1000.0 + (days.index(d) % 3) * 2.0 + k * 0.0
        return base + (jump if jump_day and d >= jump_day else 0.0)
    info = T.SeriesInfo(provider="synthetic", series_id="NQ.c", root="NQ", kind="provider_continuous", res="60m", bar_seconds=3600, rolls="detected", synthetic=True)
    return to_frame(bars(days, price), info), info


def test_provider_roll_jump_is_detected_and_flagged_not_smoothed():
    jump_day = date(2026, 9, 14)  # the Monday of expiration week, as CNBC rolled in September 2026
    frame, info = provider_series(jump_day)
    out, rolls = C.locate_rolls(frame, info, NQ)
    det = rolls.filter(pl.col("how") == "detected")
    assert det.height == 1
    r = det.row(0, named=True)
    assert r["trade_date"] == jump_day and 295.0 <= r["gap"] <= 305.0 and r["confidence"] >= T.ROLL_CONFIDENCE
    assert r["from_contract"] is None and r["to_contract"] is None
    seg_before = out.filter(pl.col("trade_date") < jump_day)["segment"].unique().to_list()
    seg_after = out.filter(pl.col("trade_date") >= jump_day)["segment"].unique().to_list()
    assert len(seg_before) == 1 and len(seg_after) == 1 and seg_after[0] == seg_before[0] + 1
    assert out["open"].to_list() == frame["open"].to_list()  # prices untouched


def test_provider_roll_without_a_standing_out_gap_is_unlocated_and_every_window_day_is_its_own_segment():
    frame, info = provider_series(None)
    out, rolls = C.locate_rolls(frame, info, NQ)
    sep = rolls.filter(pl.col("trade_date") >= date(2026, 9, 1))
    assert sep["how"].to_list() == ["unlocated"]
    win = out.filter((pl.col("trade_date") >= date(2026, 9, 6)) & (pl.col("trade_date") <= date(2026, 9, 21)))
    per_day = win.group_by("trade_date").agg(pl.col("segment").n_unique().alias("n"), pl.col("segment").first().alias("s")).sort("trade_date")
    assert per_day["n"].to_list() == [1] * per_day.height
    assert per_day["s"].n_unique() == per_day.height  # 7..18 Sep and the first trade date after the window: a segment each


def test_daily_provider_series_rolls_are_always_unlocated():
    days = weekdays(date(2026, 1, 5), date(2026, 12, 10))
    rows = [{"date": d, "open": 1000.0 + (300.0 if d >= date(2026, 9, 14) else 0.0), "high": 1310.0, "low": 990.0, "close": 1000.0 + (300.0 if d >= date(2026, 9, 14) else 0.0)} for d in days]
    info = T.SeriesInfo(provider="synthetic", series_id="NQ.c", root="NQ", kind="provider_continuous", res="1d", bar_seconds=86400, rolls="detected", daily_basis="unknown")
    frame = to_frame(pl.DataFrame(rows), info)
    assert frame["ts"][0] == S.day_span(days[0])[0] and frame["trade_date"][0] == days[0]
    _, rolls = C.locate_rolls(frame, info, NQ)
    assert set(rolls["how"]) == {"unlocated"} and rolls.height == 4  # March, June, September, December windows


def test_declared_roll_table_replaces_detection():
    frame, info = provider_series(date(2026, 9, 14))
    declared = pl.DataFrame({"ts": [S.day_span(date(2026, 9, 11))[0]], "from_contract": ["NQU2026"], "to_contract": ["NQZ2026"]})
    out, rolls = C.locate_rolls(frame, info, NQ, declared)
    assert rolls["how"].to_list() == ["declared"] and rolls["trade_date"][0] == date(2026, 9, 11)
    assert out.filter(pl.col("trade_date") >= date(2026, 9, 11))["segment"].unique().to_list() == [1]


def test_roll_windows_are_the_twelve_days_before_each_expiration():
    assert C.roll_windows(NQ, date(2026, 8, 1), date(2026, 10, 1)) == [(date(2026, 9, 6), date(2026, 9, 18), date(2026, 9, 18))]
