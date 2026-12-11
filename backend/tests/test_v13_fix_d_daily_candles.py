"""V13 fix (api-db-security-9): a daily candle is stamped with midnight UTC of its session date.

The route stamped each daily bar with the server's LOCAL midnight; the pages read the date back in UTC (toISOString), so on a
computer east of Greenwich every daily candle was labelled with the day before. Synthetic bars on a throw-away folder.
"""
from __future__ import annotations

import os
import time
from datetime import date, datetime, timezone

import pytest

from tests.helpers import make_store, write_minutes
from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)

D1, D2 = date(2024, 3, 4), date(2024, 3, 5)


@pytest.fixture
def zone():
    old = os.environ.get("TZ")

    def set_(tz):
        os.environ["TZ"] = tz
        time.tzset()
    yield set_
    if old is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = old
    time.tzset()


@pytest.mark.parametrize("tz", ["Asia/Tokyo", "Europe/Berlin", "UTC", "America/Los_Angeles"])
def test_a_daily_candle_reads_back_as_its_own_session_date_in_any_server_time_zone(tmp_settings, zone, tz):
    from fastapi.testclient import TestClient

    from strata.api.app import app
    st = make_store(tmp_settings, "TST")
    write_minutes(st, "TST", [D1, D2], lambda d, i: 100.0 + i / 1000)
    zone(tz)
    bars = TestClient(app).get("/api/data/candles/TST?tf=1d").json()["bars"]
    # what the Prices chart does: new Date(t * 1000).toISOString().slice(0, 10)
    shown = [datetime.fromtimestamp(b[0], tz=timezone.utc).date() for b in bars]
    assert shown == [D1, D2], (tz, shown)
