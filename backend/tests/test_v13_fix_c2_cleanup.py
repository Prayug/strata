"""V13 fix (data-time-14): the retention clean-up read a date from each file name, so yearly underlying files (2024.parquet)
were never cleaned, and an option session's file was removed while index.parquet still listed its pairs as downloaded (so
they would never be fetched again and a backtest would find no bars for contracts the index says traded).

Temporary store, SYNTHETIC rows; the clean-up policy is replaced for the test only."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import polars as pl
import pytest

from strata.collector import service as CS
from strata.data.store import MarketStore

OLD, NEW = date(2024, 3, 11), date(2024, 3, 12)
OCC = "AUDQ240315C00100000"


def _minutes(d: date) -> pl.DataFrame:
    t0 = datetime(d.year, d.month, d.day, 13, 30, tzinfo=timezone.utc)
    return pl.DataFrame({"ts": [t0 + timedelta(minutes=i) for i in range(390)], "open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0, "volume": 1.0})


def _option(st: MarketStore, d: date) -> None:
    t0 = datetime(d.year, d.month, d.day, 13, 30, tzinfo=timezone.utc)
    bars = pl.DataFrame({"ts": [t0 + timedelta(minutes=i) for i in range(3)], "occ": OCC, "expiration": date(2024, 3, 15), "strike": 100.0, "right": "C",
                         "open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0, "volume": 10})
    st.write_option_bars("AUDQ", "yahoo_options", bars, [{"date": d, "occ": OCC, "expiration": date(2024, 3, 15), "strike": 100.0, "right": "C", "bars": 3, "status": "ok"}])


@pytest.fixture
def st(tmp_path, monkeypatch) -> MarketStore:
    s = MarketStore(tmp_path / "m")
    for d in (OLD, NEW):
        s.write_bars("AUDQ", "1m", _minutes(d), provider="yahoo")
        _option(s, d)
    for k in s.datasets("AUDQ"):
        s.mark_sessions(k, {OLD: {"status": "complete"}, NEW: {"status": "complete"}})
    s.rebuild_manifest("AUDQ")
    # keep everything from NEW on: "today" is far later, so the policy is expressed as a number of days back to NEW
    days = (datetime.now(CS.cal.ET).date() - NEW).days
    monkeypatch.setattr(CS, "load_config", lambda: {**CS.DEFAULT, "cleanup": {"enabled": True, "keep_underlying_1m_days": days, "keep_option_trade_days": days}})
    return s


def test_old_rows_of_a_yearly_minute_file_are_removed_and_newer_rows_kept(st):
    rep = CS.cleanup(st, dry_run=False)
    m = st.read_minutes("AUDQ")
    assert m.height == 390 and set(m["ts"].dt.convert_time_zone("America/New_York").dt.date().to_list()) == {NEW}
    assert rep["files"] == 2
    key = st.datasets("AUDQ", "underlying", res="1m")[0]
    assert set(st.session_states(key)) == {NEW.isoformat()}


def test_a_removed_option_session_leaves_the_index_and_the_session_states(st):
    CS.cleanup(st, dry_run=False)
    idx = st.option_bar_index("AUDQ", provider="yahoo_options")
    assert idx["date"].to_list() == [NEW]
    assert st.read_option_bars("AUDQ", OLD, provider="yahoo_options") is None
    key = st.datasets("AUDQ", "options", "trade")[0]
    assert set(st.session_states(key)) == {NEW.isoformat()}
    assert CS.integrity(st, "AUDQ", "yahoo_options", [OLD, NEW])["problems"] == []


def test_a_dry_run_removes_nothing_and_says_what_would_go(st):
    before = st.dataset_version("AUDQ")
    rep = CS.cleanup(st, dry_run=True)
    assert rep["files"] == 2 and rep["bytes"] > 0
    assert st.read_minutes("AUDQ").height == 780 and st.option_bar_index("AUDQ", provider="yahoo_options").height == 2
    assert st.dataset_version("AUDQ") == before


def test_the_clean_up_changes_the_dataset_version(st):
    before = st.dataset_version("AUDQ")
    CS.cleanup(st, dry_run=False)
    assert st.dataset_version("AUDQ") != before
