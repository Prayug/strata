"""V13 F4: futures plans, their reading, the run and the stored record. Every bar here is SYNTHETIC (built in the test), not market data."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import polars as pl
import pytest

from strata.data.store import MarketStore
from strata.futures import guide as G
from strata.futures import plan as P
from strata.futures import tools
from strata.futures.store import FuturesStore
from strata.plan.validate import PlanError


def _bars(days: int = 12) -> pl.DataFrame:
    """SYNTHETIC 5-minute bars, 18:00 to 17:00 New York (EST, December 2026), a slow zig-zag so that stops and targets are reached."""
    rows, px = [], 21000.0
    start = datetime(2026, 11, 29, 23, 0, tzinfo=timezone.utc)  # Sunday 18:00 New York
    for d in range(days):
        t0 = start + timedelta(days=d)
        if t0.weekday() in (4, 5):  # no session opens Friday or Saturday evening
            continue
        for i in range(276):  # 23 hours of 5-minute bars
            step = 6.0 if (i // 12) % 2 == 0 else -5.0
            o = px
            px = round((px + step) * 4) / 4
            rows.append({"ts": t0 + timedelta(minutes=5 * i), "open": o, "high": max(o, px) + 1.0, "low": min(o, px) - 1.0, "close": px, "volume": 100.0, "open_interest": None})
    return pl.DataFrame(rows, schema={"ts": pl.Datetime("us", "UTC"), "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64,
                                      "volume": pl.Float64, "open_interest": pl.Float64})


@pytest.fixture()
def store(tmp_path):
    m = MarketStore(tmp_path / "market")
    FuturesStore(m).write_bars("synthetic", "NQZ2026", "5m", _bars(), root="NQ", asset_class="future", series_kind="contract", contract="NQZ2026",
                               expiration="2026-12-18", synthetic=True, adjustment="none")
    return m


BT = {"kind": "futures_backtest", "symbol": "nq", "bar_minutes": 5, "period": {"start": "2026-11-30"},
      "entry": {"type": "at_time", "at": {"clock": "06:30", "zone": "America/Los_Angeles"}}, "direction": "random", "seed": 1,
      "exits": {"stop": 20, "targets": [{"distance": 40}], "flat_at": "16:00"}, "size": {"contracts": 1}}
ST = {"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "period": {"start": "2026-11-30"},
      "measure": {"type": "first_passage", "entries": {"type": "every", "minutes": 30, "window": "london"}, "target": 50, "stop": 25, "side": "both"}}


def test_parse_writes_the_series_choice_into_the_plan(store):
    node = P.parse(BT, store)
    assert node.symbol == "NQ" and node.series.id == "NQZ2026" and node.series.provider == "synthetic"


def test_an_unknown_field_is_refused_at_its_place(store):
    with pytest.raises(PlanError) as e:
        P.parse({**BT, "exits": {**BT["exits"], "stopp": 5}}, store)
    assert any(p.path == "exits.stopp" for p in e.value.problems)


def test_a_moment_off_the_bar_grid_is_refused_with_what_to_write(store):
    out = tools.check_plan({**ST, "bar_minutes": 60, "measure": {"type": "opening_range"}}, store)
    assert out["valid"] is False
    assert any(p["path"] == "measure.start" and "bar grid" in p["message"] for p in out["problems"])


def test_daily_bars_and_unknown_roots_are_refused_in_words(store):
    out = tools.check_plan({**ST, "bar_minutes": 1440}, store)
    assert out["problems"][0]["path"] == "bar_minutes" and "daily" in out["problems"][0]["message"]
    out = tools.check_plan({**ST, "symbol": "CL"}, store)
    assert out["problems"][0]["path"] == "symbol" and "NQ" in out["problems"][0]["message"]


def test_a_bar_size_not_stored_says_what_is_stored(store):
    out = tools.check_plan({**ST, "bar_minutes": 1}, store)
    assert out["valid"] is False and "NQZ2026 5m" in out["problems"][0]["message"]


def test_relationship_without_the_other_instrument_is_refused(store):
    out = tools.check_plan({**ST, "measure": {"type": "relationship", "other": "BTC"}}, store)
    assert out["valid"] is False and out["problems"][0]["path"] == "measure.other"


def test_reading_names_series_times_and_assumed_commission(store):
    out = tools.check_plan(BT, store)
    r = out["reading"]
    assert out["valid"] and "NQZ2026" in r and "06:30 Los Angeles time" in r and "Strata's assumption" in r and "seeded draw (seed 1)" in r


def test_backtest_runs_twice_and_is_stored_for_the_library(store, tmp_path):
    out = tools.run(BT, store, tmp_path / "plan_results", question="synthetic")
    b, rec = out["brief"], out["record"]
    assert b["status"] in ("confirmed", "empty") and b["check"]["agree"] is True
    assert rec["asset_class"] == "future" and rec["kind"] == "backtest"
    saved = json.loads((tmp_path / "plan_results" / f"{rec['result_id']}.json").read_text())
    head = json.loads((tmp_path / "plan_results" / f"{rec['result_id']}.head.json").read_text())
    assert saved["result_id"] == rec["result_id"] and head["asset_class"] == "future"
    assert b["notes"][0].startswith("SYNTHETIC DATA")
    assert any(n.startswith("Short history") for n in b["notes"])
    assert len(tools.account_path(rec)) == len(rec["_trades"])


def test_study_brief_carries_counts_baseline_and_interval(store, tmp_path):
    b = tools.run(ST, store, tmp_path / "r")["brief"]
    assert b["status"] == "confirmed" and b["kind"] == "study"
    assert b["trade_dates"]["used"] > 0 and b["baseline"]["break_even_percent"] == pytest.approx(100 / 3)
    assert "target first on" in b["headline"].lower()  # the wording of studies.py (per side, since fix4 futures)


def test_a_study_whose_reference_disagrees_is_withheld_without_figures(store, tmp_path, monkeypatch):
    from strata.futures import studies_ref
    real = studies_ref.calculate

    def off(*a, **k):
        out = real(*a, **k)
        out["figures"] = {**out["figures"], "all": {**out["figures"]["all"], "entries": -1}}
        return out
    monkeypatch.setattr(studies_ref, "calculate", off)
    b = tools.run(ST, store, tmp_path / "r")["brief"]
    assert b["status"] == "withheld" and "figures" not in b and b["unconfirmed"]["what_this_is"].startswith("values")


def test_a_backtest_whose_reference_raises_is_withheld(store, tmp_path, monkeypatch):
    from strata.futures import engine_ref

    def boom(*a, **k):
        raise RuntimeError("synthetic failure")
    monkeypatch.setattr(engine_ref, "simulate", boom)
    b = tools.run(BT, store, tmp_path / "r")["brief"]
    assert b["status"] == "withheld" and "figures" not in b and "synthetic failure" in b["check"]["error"]


def test_the_result_id_depends_on_plan_and_data(store, tmp_path):
    a = tools.run(BT, store, None)["record"]["result_id"]
    b = tools.run({**BT, "seed": 2}, store, None)["record"]["result_id"]
    assert a != b and a == tools.run(BT, store, None)["record"]["result_id"]


def test_describe_lists_stored_futures_and_micros_priced_from_minis(store):
    d = tools.describe(store)
    roots = {i["root"]: i for i in d["instruments"]}
    assert roots["NQ"]["series"][0]["series_id"] == "NQZ2026" and roots["MNQ"]["priced_from"] == "NQ"


def test_guide_is_compact_and_every_example_is_a_valid_plan_shape():
    assert len(G.GUIDE.split()) < 1500
    import re
    from pydantic import TypeAdapter
    blobs = [m for m in re.findall(r"^(\{\"kind\".*?)(?=^\S|\Z)", G.GUIDE, flags=re.S | re.M)]
    assert len(blobs) >= 8
    for blob in blobs:
        text = blob.strip().split(" and the same")[0].split("\nUses only")[0]
        P._PLAN.validate_python(json.loads(text))
