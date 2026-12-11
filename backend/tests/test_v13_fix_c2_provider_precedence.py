"""V13 fix (data-time-13): a session's intraday bars went to the first-ranked provider holding ANY bar of it, so a fragment from
the preferred provider (an interrupted download) turned a session with whole minute bars from another provider into a
daily-only session.

Temporary stores; every price is SYNTHETIC."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import polars as pl

from strata.core import calendar as cal
from strata.data.store import MarketStore

D = date(2024, 3, 11)


def _bars(first: str, n: int, price: float) -> pl.DataFrame:
    t0 = datetime.combine(D, datetime.strptime(first, "%H:%M").time(), tzinfo=cal.ET).astimezone(timezone.utc)
    return pl.DataFrame({"ts": [t0 + timedelta(minutes=i) for i in range(n)], "open": price, "high": price, "low": price, "close": price, "volume": 1.0})


def test_a_fragment_from_the_preferred_provider_does_not_shadow_a_whole_session(tmp_path):
    st = MarketStore(tmp_path / "m")
    st.write_bars("AUDP", "1m", _bars("09:30", 30, 1.0), provider="alpaca")
    st.write_bars("AUDP", "1m", _bars("09:30", 390, 2.0), provider="yahoo")
    b = st.read_bars("AUDP", "1m", with_provider=True)
    assert b.height == 390 and set(b["provider"]) == {"yahoo"}
    best = st.read_best_bars("AUDP")
    assert best.height == 390 and set(best["res"]) == {60}


def test_when_both_hold_the_whole_session_the_preferred_provider_keeps_it(tmp_path):
    st = MarketStore(tmp_path / "m")
    st.write_bars("AUDP", "1m", _bars("09:30", 385, 1.0), provider="alpaca")
    st.write_bars("AUDP", "1m", _bars("09:30", 390, 2.0), provider="yahoo")
    b = st.read_bars("AUDP", "1m", with_provider=True)
    assert b.height == 385 and set(b["provider"]) == {"alpaca"}


def test_when_no_provider_holds_the_whole_session_the_one_with_most_bars_gives_it(tmp_path):
    st = MarketStore(tmp_path / "m")
    st.write_bars("AUDP", "1m", _bars("09:30", 30, 1.0), provider="alpaca")
    st.write_bars("AUDP", "1m", _bars("09:30", 200, 2.0), provider="yahoo")
    assert set(st.read_bars("AUDP", "1m", with_provider=True)["provider"]) == {"yahoo"}
    st2 = MarketStore(tmp_path / "m2")
    st2.write_bars("AUDP", "1m", _bars("09:30", 200, 1.0), provider="alpaca")
    st2.write_bars("AUDP", "1m", _bars("09:30", 200, 2.0), provider="yahoo")
    assert set(st2.read_bars("AUDP", "1m", with_provider=True)["provider"]) == {"alpaca"}  # a tie goes to the higher-ranked


def test_a_session_held_by_one_provider_only_is_read_from_it_whatever_its_size(tmp_path):
    st = MarketStore(tmp_path / "m")
    st.write_bars("AUDP", "1m", _bars("09:30", 30, 1.0), provider="yahoo")
    st.write_bars("AUDP", "1m", _bars("09:30", 390, 2.0).with_columns(pl.col("ts") + pl.duration(days=1)), provider="alpaca")
    b = st.read_bars("AUDP", "1m", with_provider=True)
    assert b.filter(pl.col("provider") == "yahoo").height == 30 and b.filter(pl.col("provider") == "alpaca").height == 390
