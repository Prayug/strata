"""V13 fix (audit finding study-engine-2): a daily volume row that cannot be right has no value in either calculation.

HAND-BUILT SYNTHETIC FIXTURE (not market data): 30 sessions of 1,000,000 shares, except session 12 (1,200 shares, like the
stored IWM 2019-07-30 row), session 20 (60,000: 6% of the median, kept) and session 25 (49,000: 4.9%, no value).
Rule (docs/PLAN_CALCULATION.md section 3): no value when 20 * volume < median of the 21 sessions i-10..i+10.
"""
from __future__ import annotations

from datetime import date, timedelta

import polars as pl
import pytest

from strata.plan import agree, recheck, study
from strata.plan import schema as S
from tests.helpers import make_store


def _sessions(n: int) -> list[date]:
    out, d = [], date(2024, 1, 2)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


D = _sessions(30)
VOL = {12: 1200.0, 20: 60000.0, 25: 49000.0}


@pytest.fixture
def store(tmp_path):
    st = make_store(tmp_path, "SPY", settlement="physical", exercise="american")
    st.write_daily("SPY", pl.DataFrame([{"date": d, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": VOL.get(i, 1e6)}
                                        for i, d in enumerate(D)]))
    yield st
    study.clear_cache()
    recheck.clear_cache()


def both(store, plan):
    p = S.Study.model_validate(plan)
    a, b = study.calculate(p, store), recheck.calculate(p, store)
    assert agree.compare(a, b)["agree"], agree.compare(a, b)["differences"]
    return a


def test_a_volume_far_below_its_neighbours_has_no_value(store):
    a = both(store, {"symbol": "SPY", "measure": {"type": "rows", "columns": [{"label": "v", "value": "volume"}], "limit": 100}})
    got = {r["date"]: r["values"][0] for r in a["measure"]["rows"]}
    assert got[D[12].isoformat()] is None
    assert got[D[25].isoformat()] is None
    assert got[D[20].isoformat()] == 60000.0  # 6% of the median: kept
    assert got[D[0].isoformat()] == 1e6


def test_statistics_of_volume_leave_the_bad_rows_out(store):
    a = both(store, {"symbol": "SPY", "measure": {"type": "statistics", "value": "volume"}})
    m = a["measure"]
    assert m["n"] == 28 and m["no_value"] == 2
    assert m["min"] == 60000.0


# ----------------------------------------------------------------------------- audit finding study-engine-6
# HAND-BUILT SYNTHETIC FIXTURE (not market data): two whole minute sessions, 390 one-minute bars each at 100 (bar 09:30 at
# 101). Daily volume 100,000 on both. Session A's bars carry 200 shares each (78,000 in all: 0.78 of the daily volume);
# session B's 1,000 each (390,000: 3.9 times, like Yahoo's minute volumes) -> B gives no vwap and no volume_between.
A_DAY, B_DAY = date(2026, 11, 9), date(2026, 11, 10)


@pytest.fixture
def minute_store(tmp_path):
    from datetime import datetime, timezone

    from strata.core import calendar as cal
    st = make_store(tmp_path, "SPY", settlement="physical", exercise="american")
    st.write_daily("SPY", pl.DataFrame([{"date": d, "open": 101.0, "high": 101.0, "low": 100.0, "close": 100.0, "volume": 100000.0}
                                        for d in (A_DAY, B_DAY)]))
    rows = []
    for d, vol in ((A_DAY, 200.0), (B_DAY, 1000.0)):
        for m in range(570, 960):
            p = 101.0 if m == 570 else 100.0
            ts = datetime(d.year, d.month, d.day, m // 60, m % 60, tzinfo=cal.ET).astimezone(timezone.utc)
            rows.append({"ts": ts, "open": p, "high": p, "low": p, "close": p, "volume": vol})
    st.write_minutes("SPY", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))))
    yield st
    study.clear_cache()
    recheck.clear_cache()


def test_bars_whose_volumes_far_exceed_the_daily_volume_give_no_vwap_or_window_volume(minute_store):
    a = both(minute_store, {"symbol": "SPY", "measure": {"type": "rows", "columns": [
        {"label": "vol", "value": {"type": "volume_between", "from": "open", "to": "10:00"}},
        {"label": "vwap", "value": {"type": "vwap", "at": "10:00"}},
        {"label": "hi", "value": "high"}]}})
    got = {r["date"]: r["values"] for r in a["measure"]["rows"]}
    # A: 30 bars of 200 shares before 10:00; VWAP = (101 * 200 + 29 * 100 * 200) / (30 * 200) = 100.0333...
    assert got[A_DAY.isoformat()][0] == 6000.0 and got[A_DAY.isoformat()][1] == pytest.approx(100.0333, abs=1e-4)
    # B: its bar volumes cannot be used; its prices still can
    assert got[B_DAY.isoformat()] == [None, None, 101.0]
