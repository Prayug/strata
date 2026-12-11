"""V13 fix 7 (second adversarial review): the futures findings R2-5 and S2-3.

R2-5: an older futures record's trade cut by an evening end of data was left as "closed at flat_at": the due time was the flat time on
the calendar day of the exit, not the first flat time after the entry.
S2-3: importing a file into a dataset id that is already stored merged into it without a word (the last copy of a timestamp wins);
the preview now says so and counts the bars it would replace, and the commit refuses without an explicit confirmation.
Every bar and trade here is SYNTHETIC.
"""
from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strata import config
from strata.api.futures_api import router
from strata.data.store import MarketStore
from strata.futures import web as W
from strata.futures.store import FuturesStore
from tests.test_v13_futures_api import _bars

FLAT = {"bar_minutes": 1, "exits": {"flat_at": {"clock": "09:30", "zone": "America/New_York"}}}


# ------------------------------------------------------------------ R2-5: the due time of flat_at is the first after the entry
def test_a_trade_entered_in_the_evening_and_cut_by_bars_ending_that_evening_is_named_end_of_data():
    # entered 18:05 New York on 4 March, the stored bars end 23:30 the same evening: the flat time is 09:30 the next morning
    raw = [{"id": 2, "entry_time": "2025-03-04T23:05:00+00:00", "exit_time": "2025-03-05T04:30:00+00:00", "exit_reason": "flat_at"}]
    assert W._cut_by_data_end(raw, FLAT) == {2}
    # the same with the record's trade date (the engine writes the trade date of the exit bar: 5 March, as the evening belongs to it)
    assert W._cut_by_data_end([{**raw[0], "trade_date": "2025-03-05"}], FLAT) == {2}


def test_a_trade_cut_early_the_next_morning_is_still_named_end_of_data_and_one_closed_at_its_flat_time_is_not():
    a = {"id": 1, "entry_time": "2025-03-04T23:05:00+00:00", "exit_time": "2025-03-05T12:05:00+00:00", "exit_reason": "flat_at"}
    assert W._cut_by_data_end([a], FLAT) == {1}
    on_time = {**a, "exit_time": "2025-03-05T14:30:00+00:00"}  # 09:30 New York (EST): closed when the plan said
    assert W._cut_by_data_end([on_time], FLAT) == set()


def test_a_friday_entry_after_the_flat_time_is_due_on_monday_not_on_saturday():
    # entered Friday 7 March 10:00 New York, held overnight; the bars end Sunday 9 March 20:00 New York (Monday's trade date has begun):
    # the flat time is Monday 09:30, after the end, so the trade was cut by the data
    raw = [{"id": 3, "entry_time": "2025-03-07T15:00:00+00:00", "exit_time": "2025-03-10T00:00:00+00:00", "exit_reason": "flat_at"}]
    assert W._cut_by_data_end(raw, FLAT) == {3}


# ------------------------------------------------------------------ S2-3: an import into a stored dataset id says so and asks first
@pytest.fixture()
def client(tmp_path):
    before = config.get_settings().data_dir
    config.override_settings(data_dir=tmp_path)
    W._quality_cache.clear()
    app = FastAPI()
    app.include_router(router)
    yield TestClient(app), tmp_path
    config.override_settings(data_dir=before)
    W._quality_cache.clear()


def _csv(tmp: Path, name: str, days: int, shift: float = 0.0) -> bytes:
    df = _bars(days=days).with_columns([pl.col(c) + shift for c in ("open", "high", "low", "close")])
    df = df.with_columns(pl.col("ts").dt.convert_time_zone("America/Chicago").dt.strftime("%Y-%m-%d %H:%M").alias("Timestamp")).drop("ts")
    p = tmp / name
    df.select(["Timestamp", "open", "high", "low", "close", "volume"]).write_csv(p)
    return p.read_bytes()


FORM = {"root": "NQ", "kind": "contract", "contract": "NQZ26", "tz": "America/Chicago", "stamp": "start"}


def _preview(c: TestClient, body: bytes, name: str = "nq.csv") -> dict:
    r = c.post("/api/futures/import/preview", data=FORM, files={"file": (name, body, "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()


def _stored(data_dir: Path) -> pl.DataFrame:
    fs = FuturesStore(MarketStore(data_dir / "market"))
    (k,) = fs.keys()
    return fs._read_stored(k)


def test_a_first_import_says_nothing_is_stored_under_its_id_and_stores_without_a_confirmation(client):
    c, data_dir = client
    pre = _preview(c, _csv(data_dir, "a.csv", 3))
    assert pre["existing"] is None and pre["dataset"].startswith("import/NQZ2026/")
    done = c.post("/api/futures/import/commit", json={"token": pre["token"]}).json()
    assert done["committed"] is True and done["merged"] is None


def test_a_second_import_of_the_same_contract_says_what_it_would_replace_and_is_refused_without_a_confirmation(client):
    c, data_dir = client
    first = _preview(c, _csv(data_dir, "a.csv", 3), "first.csv")
    assert c.post("/api/futures/import/commit", json={"token": first["token"]}).status_code == 200
    before = _stored(data_dir)
    # a second file of NQZ2026 that covers the first file's days and two more, at other prices (SYNTHETIC)
    pre = _preview(c, _csv(data_dir, "b.csv", 5, shift=100.0), "second.csv")
    ex = pre["existing"]
    assert ex is not None and ex["series_id"] == "NQZ2026" and ex["stored_bars"] == before.height and ex["source_file"]
    assert ex["replaced_bars"] == before.height  # every stored time is in the second file
    assert ex["added_bars"] == pre["bars"] - before.height
    # without the confirmation nothing is stored, and the refusal says why in words
    r = c.post("/api/futures/import/commit", json={"token": pre["token"]})
    assert r.status_code == 409 and "already stored" in r.json()["detail"] and "Nothing was stored" in r.json()["detail"]
    assert _stored(data_dir).equals(before)
    # with it, the merge is stored and counted
    r = c.post("/api/futures/import/commit", json={"token": pre["token"], "replace": True})
    assert r.status_code == 200, r.text
    m = r.json()["merged"]
    assert m == {"stored_before": before.height, "bars_now": _stored(data_dir).height, "added_bars": ex["added_bars"],
                 "replaced_bars": ex["replaced_bars"], "previous_source_file": ex["source_file"]}


def test_a_dataset_stored_after_the_preview_is_not_overwritten_without_a_confirmation(client):
    c, data_dir = client
    late = _preview(c, _csv(data_dir, "b.csv", 4, shift=50.0), "late.csv")  # previewed while nothing is stored
    assert late["existing"] is None
    first = _preview(c, _csv(data_dir, "a.csv", 3), "first.csv")
    assert c.post("/api/futures/import/commit", json={"token": first["token"]}).status_code == 200
    before = _stored(data_dir)
    r = c.post("/api/futures/import/commit", json={"token": late["token"]})
    assert r.status_code == 409 and "Read the file again" in r.json()["detail"]
    assert _stored(data_dir).equals(before)

