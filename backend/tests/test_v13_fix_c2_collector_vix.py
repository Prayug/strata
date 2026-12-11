"""V13 fix (data-time-2): a collection cycle keeps the stored volatility index current. Before, no cycle ever asked for the VIX,
so the record stopped on the day it was first downloaded while the instruments went on, and every study with a VIX condition
lost one more recent session each day.

Every request goes through a mocked transport; the VIX levels served here are SYNTHETIC."""
from __future__ import annotations

from datetime import date

import httpx
import polars as pl

from strata.core import calendar as cal
from tests.test_v6_alpaca import use
from tests.test_v7_collector import FRI, env, provider  # noqa: F401 - `env` is the collector fixture

VIX_PATH = "/api/global/us_indices/daily_prices/VIX_History.csv"


def _csv(last: date) -> str:
    rows = ["DATE,OPEN,HIGH,LOW,CLOSE"] + [f"{d:%m/%d/%Y},14.0,15.0,13.5,{14.0 + i * 0.1:.2f}" for i, d in enumerate(cal.trading_days(date(2024, 1, 2), last))]
    return "\n".join(rows) + "\n"


def _with_cboe(handler, last: date | None, status: int = 200):
    def h(req: httpx.Request) -> httpx.Response:
        if req.url.host == "cdn.cboe.com" and req.url.path == VIX_PATH:
            return httpx.Response(status, text=_csv(last) if status == 200 and last else "unavailable")
        return handler(req)
    return h


def _store_vix(st, last: date) -> None:
    days = cal.trading_days(date(2024, 1, 2), last)
    st.write_daily("VIX", pl.DataFrame({"date": days, "open": 14.0, "high": 15.0, "low": 13.5, "close": 14.0, "volume": 0.0}), provider="cboe", obs="index")
    st.rebuild_manifest("VIX")


def test_a_cycle_continues_a_stored_vix_record_to_the_last_completed_session(env, monkeypatch):
    CS, st = env
    _store_vix(st, date(2024, 2, 27))
    calls = use(monkeypatch, _with_cboe(provider([]), FRI))
    r = CS.run_once(store=st, today=FRI, trigger="test")
    assert any(c.url.path == VIX_PATH for c in calls)
    assert st.read_daily("VIX")["date"].max() == FRI
    assert r["vol_index"]["VIX"]["last"] == FRI.isoformat() and r["vol_index"]["VIX"]["fetched"] is True
    assert r["status"] == "done" and not any("VIX" in e for e in r["errors"])


def test_a_vix_record_the_source_has_not_caught_up_says_how_many_sessions_it_is_behind(env, monkeypatch):
    CS, st = env
    _store_vix(st, date(2024, 2, 27))
    use(monkeypatch, _with_cboe(provider([]), date(2024, 3, 6)))
    r = CS.run_once(store=st, today=FRI, trigger="test")
    assert r["vol_index"]["VIX"]["sessions_behind"] == 2
    assert any("VIX: the record ends on 2024-03-06, 2 sessions before the last completed one (2024-03-08)" in n for n in r["notes"])


def test_a_current_vix_record_is_not_asked_for_again(env, monkeypatch):
    CS, st = env
    _store_vix(st, FRI)
    calls = use(monkeypatch, _with_cboe(provider([]), FRI))
    r = CS.run_once(store=st, today=FRI, trigger="test")
    assert not any(c.url.host == "cdn.cboe.com" for c in calls) and r["vol_index"]["VIX"]["fetched"] is False


def test_a_failed_vix_request_is_reported_and_the_record_is_left_as_it_was(env, monkeypatch):
    CS, st = env
    _store_vix(st, date(2024, 2, 27))
    use(monkeypatch, _with_cboe(provider([]), None, status=404))
    r = CS.run_once(store=st, today=FRI, trigger="test")
    assert r["status"] == "partial" and any(e.startswith("VIX daily (cboe): HTTP 404") for e in r["errors"])
    assert st.read_daily("VIX")["date"].max() == date(2024, 2, 27)


def test_without_a_stored_vix_record_nothing_is_downloaded_for_it(env, monkeypatch):
    CS, st = env
    calls = use(monkeypatch, _with_cboe(provider([]), FRI))
    r = CS.run_once(store=st, today=FRI, trigger="test")
    assert not any(c.url.host == "cdn.cboe.com" for c in calls) and r["vol_index"] == {}
