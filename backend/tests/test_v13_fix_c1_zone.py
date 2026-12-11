"""V13 fix (audit finding study-engine-5): a time said in GMT is UTC+0 all year, not London's clock.

HAND-BUILT SYNTHETIC FIXTURE (not market data): one July session, 2025-07-15, flat at 100 with the 09:59 bar closing at
101 and the 10:29 bar at 102. In July New York is on EDT (UTC-4) and London on BST (UTC+1): 14:30 GMT = 14:30 UTC = 10:30
New York -> the 10:29 bar's close, 102. Read as London time (the old alias) it was 09:30 New York, the open, 100.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.plan import agree, recheck, study
from strata.plan import schema as S
from tests.helpers import make_store

DAY = date(2025, 7, 15)


@pytest.mark.parametrize("said", ["GMT", "gmt", "UTC"])
def test_gmt_is_utc_not_london(said):
    assert S.At.model_validate({"clock": "14:30", "zone": said}).zone == "UTC"
    assert S.At.model_validate({"clock": "14:30", "zone": "london"}).zone == "Europe/London"
    assert S.At.model_validate({"clock": "14:30", "zone": "bst"}).zone == "Europe/London"


@pytest.fixture
def store(tmp_path):
    st = make_store(tmp_path, "SPY", settlement="physical", exercise="american")
    st.write_daily("SPY", pl.DataFrame([{"date": DAY, "open": 100.0, "high": 102.0, "low": 100.0, "close": 100.0, "volume": 1e6}]))
    over = {599: 101.0, 629: 102.0}
    rows = []
    for m in range(570, 960):
        c = over.get(m, 100.0)
        ts = datetime(DAY.year, DAY.month, DAY.day, m // 60, m % 60, tzinfo=cal.ET).astimezone(timezone.utc)
        rows.append({"ts": ts, "open": 100.0, "high": max(100.0, c), "low": 100.0, "close": c, "volume": 100.0})
    st.write_minutes("SPY", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))))
    yield st
    study.clear_cache()
    recheck.clear_cache()


def test_a_july_price_said_in_gmt_is_taken_at_1030_new_york(store):
    plan = {"symbol": "SPY", "measure": {"type": "rows", "columns": [
        {"label": "gmt", "value": {"type": "price", "at": {"clock": "14:30", "zone": "GMT"}}},
        {"label": "utc", "value": {"type": "price", "at": {"clock": "14:30", "zone": "UTC"}}},
        {"label": "london", "value": {"type": "price", "at": {"clock": "14:30", "zone": "Europe/London"}}}]}}
    p = S.Study.model_validate(plan)
    a, b = study.calculate(p, store), recheck.calculate(p, store)
    assert agree.compare(a, b)["agree"]
    assert a["measure"]["rows"][0]["values"] == [102.0, 102.0, 100.0]
