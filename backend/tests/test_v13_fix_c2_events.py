"""V13 fix (data-time-3): the store-wide events table holds the sandbox generator's SIMULATED release schedule (source
'synthetic'). It must never be applied to a real instrument: before, the legacy day table, the event-premium query and the
legacy engine's event conditions flagged SPY sessions in 2023-2024 by invented dates.

Temporary stores; every price and every event here is SYNTHETIC (the 'real' instrument is a fixture named SPY)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.store import MarketStore, SymbolMeta

DAYS = cal.trading_days(date(2023, 1, 3), date(2023, 3, 31))
SIM_DAY, REAL_DAY = date(2023, 2, 1), date(2023, 3, 22)


@pytest.fixture
def st(tmp_path) -> MarketStore:
    s = MarketStore(tmp_path / "market")
    s.upsert_symbol(SymbolMeta(symbol="SPY", name="fixture standing for a real instrument"))
    s.upsert_symbol(SymbolMeta(symbol="DEMO", name="sandbox", synthetic=True))
    s.write_events(pl.DataFrame({"date": [SIM_DAY], "time": ["14:00"], "event_type": ["FOMC"], "description": ["SYNTHETIC FOMC release"], "source": ["synthetic"]}),
                   replace_source="synthetic")
    s.write_events(pl.DataFrame({"date": [REAL_DAY], "time": ["14:00"], "event_type": ["FOMC"], "description": ["FOMC decision"], "source": ["import"]}))
    return s


def test_a_real_instrument_never_reads_the_simulated_schedule(st):
    assert st.read_events("SPY")["date"].to_list() == [REAL_DAY]
    assert st.read_events({"SPY", "DEMO"})["date"].to_list() == [REAL_DAY]  # one real instrument in the calculation is enough


def test_a_sandbox_instrument_keeps_its_simulated_schedule(st):
    assert sorted(st.read_events("DEMO")["date"].to_list()) == [SIM_DAY, REAL_DAY]


def test_the_plain_listing_still_shows_every_row_with_its_source(st):
    ev = st.read_events()
    assert sorted(zip(ev["date"].to_list(), ev["source"].to_list())) == [(SIM_DAY, "synthetic"), (REAL_DAY, "import")]


def test_the_legacy_day_table_of_a_real_instrument_carries_no_simulated_event(st):
    from strata.research.queries import Research
    rows = []
    for d in DAYS:
        o = datetime.combine(d, datetime.min.time()).replace(tzinfo=cal.ET).replace(hour=9, minute=30).astimezone(timezone.utc)
        for i in range(390):
            p = 400.0 + 0.001 * i
            rows.append({"ts": o + timedelta(minutes=i), "open": p, "high": p + 0.05, "low": p - 0.05, "close": p, "volume": 1000.0})
    df = pl.DataFrame(rows)
    st.write_minutes("SPY", df, provider="import")
    st.write_daily("SPY", pl.DataFrame({"date": DAYS, "open": 400.0, "high": 401.0, "low": 399.0, "close": 400.4, "volume": np.full(len(DAYS), 1e6)}), provider="import")
    t = Research(st).day_table("SPY", DAYS[0], DAYS[-1])
    flagged = t.filter(pl.col("events").is_not_null())["date"].to_list()
    assert SIM_DAY not in flagged and REAL_DAY in flagged
