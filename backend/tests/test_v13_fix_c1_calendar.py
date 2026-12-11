"""V13 fix (audit finding study-engine-4): trading_day_of_month and trading_days_left_in_month count the exchange month, not
the stored rows.

HAND-BUILT SYNTHETIC FIXTURE (not market data): the exchange's trading days from Wednesday 2024-01-17 to Wednesday
2024-02-14, flat prices. By the calendar January 2024 has 21 trading days (Jan 1 and MLK Jan 15 closed) and February 20
(Presidents' Day Feb 19 closed). So 2024-01-17 is trading day 11 of January with 10 left; 2024-02-14 is day 10 of
February with 10 left. Counted over the stored rows (the old rule) they were day 1 and 0 left.
"""
from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.plan import agree, recheck, study
from strata.plan import schema as S
from tests.helpers import make_store

DAYS = cal.trading_days(date(2024, 1, 17), date(2024, 2, 14))


@pytest.fixture
def store(tmp_path):
    st = make_store(tmp_path, "SPY", settlement="physical", exercise="american")
    st.write_daily("SPY", pl.DataFrame([{"date": d, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 1e6} for d in DAYS]))
    yield st
    study.clear_cache()
    recheck.clear_cache()


def both(store, plan):
    p = S.Study.model_validate(plan)
    a, b = study.calculate(p, store), recheck.calculate(p, store)
    assert agree.compare(a, b)["agree"], agree.compare(a, b)["differences"]
    return a


def _field(f):
    return {"type": "calendar", "field": f}


def test_the_first_stored_row_is_not_the_first_trading_day_of_its_month(store):
    a = both(store, {"symbol": "SPY", "measure": {"type": "rows", "limit": 100,
                                                  "columns": [{"label": "day", "value": _field("trading_day_of_month")},
                                                              {"label": "left", "value": _field("trading_days_left_in_month")}]}})
    got = {r["date"]: r["values"] for r in a["measure"]["rows"]}
    assert got["2024-01-17"] == [11.0, 10.0]
    assert got["2024-01-31"] == [21.0, 0.0]
    assert got["2024-02-01"] == [1.0, 19.0]
    assert got["2024-02-14"] == [10.0, 10.0]


def test_the_latest_stored_session_of_an_unfinished_month_is_not_its_last(store):
    a = both(store, {"symbol": "SPY", "where": [{"type": "compare", "left": _field("trading_days_left_in_month"), "op": "==", "right": 0}],
                     "measure": {"type": "count"}})
    assert a["selected"] == ["2024-01-31"]
    a = both(store, {"symbol": "SPY", "where": [{"type": "compare", "left": _field("trading_day_of_month"), "op": "==", "right": 1}],
                     "measure": {"type": "count"}})
    assert a["selected"] == ["2024-02-01"]
