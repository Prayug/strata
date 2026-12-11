"""V13 fix (data-time-10): the derived daily implied-volatility series counted every expiration to end at 16:00 New York. On a
13:00 close the contracts expiring that day were then three hours from expiry at the 13:00 snapshot and became the "front"
point (front/30-day ratio 0.18-0.47 on the eleven shortened sessions 2020-2025 against a median of 1.0).

Temporary store; every quote is SYNTHETIC."""
from __future__ import annotations

from datetime import date, datetime, timezone

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.derived import derive_iv_history, ensure_iv
from strata.data.store import MarketStore


def test_an_expiration_ends_at_its_own_sessions_close():
    from strata.data.derived import expiry_close
    assert expiry_close(date(2024, 12, 24)) == datetime(2024, 12, 24, 18, 0, tzinfo=timezone.utc)  # 13:00 New York, shortened session
    assert expiry_close(date(2024, 12, 23)) == datetime(2024, 12, 23, 21, 0, tzinfo=timezone.utc)
    assert expiry_close(date(2025, 1, 9)) == datetime(2025, 1, 8, 21, 0, tzinfo=timezone.utc)  # market closed that day: the session before


def _snapshot(d: date, hhmm: str, ivs: dict[date, float]) -> pl.DataFrame:
    ts = datetime.combine(d, datetime.strptime(hhmm, "%H:%M").time(), tzinfo=cal.ET).astimezone(timezone.utc)
    rows = [{"ts": ts, "expiration": e, "strike": k, "right": r, "bid": 1.0, "ask": 1.1, "underlying_price": 500.0, "iv": v}
            for e, v in ivs.items() for k in (495.0, 500.0, 505.0) for r in ("C", "P")]
    return pl.DataFrame(rows)


def test_on_a_1300_close_the_contracts_expiring_that_day_are_not_the_front_point(tmp_path):
    st = MarketStore(tmp_path / "m")
    half, next_exp, month = date(2024, 12, 24), date(2024, 12, 26), date(2025, 1, 24)
    st.write_option_day("AUDI", half, _snapshot(half, "13:00", {half: 0.03, next_exp: 0.11, month: 0.12}), provider="import")
    out = derive_iv_history(st, "AUDI")
    row = out.filter(pl.col("date") == half).row(0, named=True)
    assert row["atm_iv_front"] == pytest.approx(0.11)


def test_on_a_full_session_the_rule_is_unchanged(tmp_path):
    st = MarketStore(tmp_path / "m")
    d, nxt, month = date(2024, 12, 23), date(2024, 12, 24), date(2025, 1, 24)
    st.write_option_day("AUDI", d, _snapshot(d, "16:00", {d: 0.03, nxt: 0.10, month: 0.12}), provider="import")
    assert derive_iv_history(st, "AUDI").filter(pl.col("date") == d)["atm_iv_front"][0] == pytest.approx(0.10)


def test_time_to_expiry_for_a_quote_without_iv_runs_to_the_shortened_close():
    from strata.core.pricing import bs_price_scalar
    half = date(2024, 12, 24)
    ts = datetime(2024, 12, 24, 15, 0, tzinfo=timezone.utc)  # 10:00 New York: three hours before the 13:00 close
    T = 3 / (365 * 24)
    price = bs_price_scalar(500.0, 500.0, T, 0.05, 0.0, 0.2, True)
    df = pl.DataFrame({"ts": [ts], "expiration": [half], "strike": [500.0], "right": ["C"], "bid": [price], "ask": [price], "underlying_price": [500.0],
                       "iv": [None]}, schema_overrides={"iv": pl.Float64, "ts": pl.Datetime("us", "UTC")})
    assert ensure_iv(df, r=0.05)["iv"][0] == pytest.approx(0.2, abs=1e-3)
