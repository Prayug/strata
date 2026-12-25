"""V14, saved results: what a stored result says of itself when the calculation, the stored data or the result it was built on has
changed since it was made.

Every record here is written by hand or calculated on a SYNTHETIC store built in the test; nothing is a market figure."""
from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.store import MarketStore, SymbolMeta, minutes_to_daily
from strata.plan import affected as AF
from strata.plan import library as L
from strata.plan import toolkit as T
from strata.plan import work, worker
from strata.plan.worker import Inline
from tests.helpers import UTC, make_store
from tests.test_v2_research import tmp_settings  # noqa: F401  (a data folder and a database of the test's own)

SYM = "AUDR"
DAYS = [d for d in (date(2024, 1, 2) + timedelta(days=i) for i in range(200)) if cal.is_trading_day(d)][:100]
UP = {"type": "compare", "left": "close", "op": ">", "right": "open"}
PLAN = {"kind": "study", "symbol": SYM, "measure": {"type": "frequency", "outcome": UP}}


@pytest.fixture(autouse=True)
def _nothing_kept():
    AF.clear()
    L.clear_cache()
    yield
    AF.clear()
    L.clear_cache()


def daily(days: list[date], up_when=lambda i: i % 3 != 0) -> pl.DataFrame:
    """One bar a session: open 100, close 101 on an up day and 99 on a down day."""
    c = np.array([101.0 if up_when(i) else 99.0 for i in range(len(days))])
    o = np.full(len(days), 100.0)
    return pl.DataFrame({"date": days, "open": o, "high": np.maximum(o, c) + 0.5, "low": np.minimum(o, c) - 0.5, "close": c, "volume": np.full(len(days), 1e6)})


def put_daily(store: MarketStore, n: int, up_when=lambda i: i % 3 != 0) -> None:
    store.write_daily(SYM, daily(DAYS[:n], up_when), provider="import")
    store.rebuild_manifest(SYM)
    AF.clear()


@pytest.fixture
def kit(tmp_path, monkeypatch) -> T.Toolkit:
    monkeypatch.delenv(T.NO_REUSE_ENV, raising=False)
    s = MarketStore(tmp_path / "market")
    s.upsert_symbol(SymbolMeta(symbol=SYM, name="synthetic fixture", has_options=False))
    put_daily(s, 60)
    tk = T.Toolkit(store=s, results=tmp_path / "plan_results", runner=Inline(s.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results",
                   origin={"via": "website", "conversation": None})
    monkeypatch.setattr(L, "results_dir", lambda: tk.results.root)
    monkeypatch.setattr(L, "_market_store", lambda: s)
    monkeypatch.setattr(L, "_db_entries", lambda: [])
    return tk


def closed(first: int, last: int) -> dict:
    return {**PLAN, "period": {"start": DAYS[first].isoformat(), "end": DAYS[last].isoformat()}}


def edit_record(tk, rid: str, **changes) -> dict:
    """A stored record as an older engine would have written it (the test's own folder only)."""
    p = tk.results.root / f"{rid}.json"
    rec = json.loads(p.read_text())
    rec.update(changes)
    p.write_text(json.dumps(rec))
    AF.clear()
    L.clear_cache()
    return rec


# ----------------------------------------------------------------------------- the corrections a record is told of (A11, A12)
PRICE_EXITS = {"stop_loss": {"percent": 50}, "profit_target": {"percent": 50}, "time": {"anchor": "close"}}
LEG = {"id": "a", "side": "sell", "right": "put", "strike": {"type": "delta", "delta": 0.2}, "expiration": {"days": 0}}
FREE = {"commission_per_contract": 0.65, "slippage_percent": 0.0, "slippage_dollars": 0.0}


def bt(engine: str | None, *, exits=PRICE_EXITS, trades=(), status="confirmed", failed=(), costs=FREE, **plan) -> dict:
    rec = {"kind": "backtest", "symbol": "SPY", "engine_version": engine, "status": status, "_trades": list(trades),
           "period": {"tested": {"start": "2024-01-02", "end": "2024-01-31"}},
           "plan": {"kind": "backtest", "symbol": "SPY", "legs": [LEG], "entry": {"at": [{"clock": "10:00", "zone": "America/New_York"}]}, "exits": exits,
                    "costs": costs, "period": {"start": "2024-01-02", "end": "2024-01-31"}, **plan}}
    if status == "withheld":
        rec["check"] = {"agree": False, "checks": [{"name": "prices", "ok": True, "detail": ""},
                                                   {"name": "exits", "ok": False, "detail": "The rules of the plan.", "examples": list(failed)}]}
    return rec


def st(engine: str | None, measure: dict, symbol="SPY", first="2024-03-04", last="2024-03-06", question="", **plan) -> dict:
    return {"kind": "study", "symbol": symbol, "engine_version": engine, "status": "confirmed", "question": question,
            "sessions": {"first": first, "last": last, "in_period": 3}, "figures": {"measure": {"type": measure["type"]}},
            "plan": {"kind": "study", "symbol": symbol, "period": {"start": first, "end": last}, "measure": measure, **plan}}


def late(reason="stop_loss", waited=1261) -> dict:
    return {"id": 1, "exit_reason": reason, "exit_kind": "delayed", "trigger_basis": "recorded",
            "price_exit": {"reason": reason, "condition_ts": 1000, "carried_out_ts": 1000 + waited, "late": waited > 0, "waited_for": ["495 put"]}}


TOUCH = {"type": "frequency", "outcome": {"type": "touches", "level": 101.0, "side": "at_or_above", "from": "10:00", "to": "11:00"}}
AT_1430 = {"type": "price", "at": {"clock": "14:30", "zone": "Europe/London"}}
CASES = {  # name: (a record the correction touches, one of the same engine it does not, words of its sentence, the level)
    "a late exit can name another rule's minute": (
        bt("7.2.3", trades=[late()]), bt("7.2.3", trades=[{**late(waited=0), "price_exit_unfilled": None}]), "was carried out late", "report"),
    "with one rule a late exit can still leave out one of two legs it waited for": (
        bt("7.2.3", trades=[late()], legs=[LEG, {**LEG, "id": "b", "side": "buy"}], exits={"stop_loss": {"percent": 50}, "time": {"anchor": "close"}}),
        bt("7.2.3", trades=[late()], shares=100, exits={"stop_loss": {"percent": 50}, "time": {"anchor": "close"}}), "was carried out late", "report"),
    "a stop reached and never carried out is counted nowhere": (
        bt("7.2.3", trades=[{"id": 1, "exit_reason": "time_exit", "exit_kind": "on_time"}]),
        bt("7.2.3", trades=[{"id": 1, "exit_reason": "time_exit", "exit_kind": "on_time"}], exits={"time": {"anchor": "close"}}),
        "but never carried out", "report"),
    "withheld because the check said on time where the calculation said settled": (
        bt("7.2.3", status="withheld", exits={"time": {"anchor": "close"}},
           failed=["trade 2 (stop_loss, settlement): recorded as settlement, but the stored bars make it on_time: the bar of 10:14"]),
        bt("7.2.3", status="withheld", exits={"time": {"anchor": "close"}}, failed=["trade 2 (stop_loss, on_time): closed 10:14; the earliest minute is 10:13"]),
        "said an exit was on time", "recheck"),
    "withheld because the check left the shares out": (
        bt("7.2.3", status="withheld", shares=100, exits={"time": {"anchor": "close"}},
           failed=["trade 24: the stop was already met at 2024-11-26 09:37 on the legs' last known prices, before the minute the record names"]),
        bt("7.2.3", status="withheld", exits={"time": {"anchor": "close"}},
           failed=["trade 24: the stop was already met at 2024-11-26 09:37 on the legs' last known prices, before the minute the record names"]),
        "left the position's shares out", "recheck"),
    "minutes missing inside a session": (st("7.2.0", TOUCH), st("7.2.0", {"type": "frequency", "outcome": UP}), "three or more minutes in a row", "affected"),
    "a daily volume that cannot be right": (
        st("7.1.0", {"type": "count"}, where=[{"type": "compare", "left": {"type": "volume"}, "op": ">", "right": 1.0}]),
        st("7.1.0", {"type": "count"}, where=[UP]), "a daily volume that cannot be right", "affected"),
    "one-minute volumes several times the day's": (
        st("7.1.0", {"type": "statistics", "value": {"type": "volume_between", "from": "open", "to": "10:00"}}),
        st("7.1.0", {"type": "statistics", "value": {"type": "price", "at": "10:00"}}), "add up to more than one and a half times", "affected"),
    "the place of a session in its month": (
        st("7.1.0", {"type": "count"}, where=[{"type": "compare", "left": {"type": "calendar", "field": "trading_days_left_in_month"}, "op": "==", "right": 0}]),
        st("7.1.0", {"type": "count"}, where=[{"type": "compare", "left": {"type": "calendar", "field": "weekday"}, "op": "==", "right": 1}]),
        "exchange calendar", "affected"),
    "a time said in GMT": (st("7.1.0", {"type": "statistics", "value": AT_1430}, question="What is SPY at 14:30 GMT?"),
                           st("7.1.0", {"type": "statistics", "value": AT_1430}, question="What is SPY at 14:30 London time?"), "said in GMT", "affected"),
}


@pytest.mark.parametrize("name", CASES)
def test_a_record_a_correction_touches_is_told_so_and_one_without_the_trait_is_not(name):
    touched, control, words, level = CASES[name]
    said = AF.engine_reasons(touched)
    assert len([s for s in said if words in s]) == 1, said
    assert not any(words in s for s in AF.engine_reasons(control))
    now = {**touched, "engine_version": AF.current()}
    assert not any(words in s for s in AF.engine_reasons(now)), "a record of the current engine has every correction in it"
    assert [lv for lv, s in AF.corrections(touched) if words in s] == [level]


def test_the_level_is_the_strongest_of_what_applies():
    skipped = {"skipped": [{"reason": "no recorded price within five minutes", "count": 3}]}
    plain = bt("7.2.2", exits={"time": {"anchor": "close"}}, trades=[{"id": 1, "exit_reason": "time_exit", "exit_kind": "on_time"}])
    only_counted = {**plain, "entries": skipped}  # its own sentence ends: no trade or figure changes, only how its skipped entries are counted
    assert AF.stale(only_counted)["level"] == "report"
    slipped = bt("7.2.2", trades=[{"id": 1, "exit_reason": "time_exit", "exit_kind": "on_time"}], costs={**FREE, "slippage_percent": 3.0})
    assert AF.stale({**slipped, "entries": skipped})["level"] == "affected"
    held = CASES["withheld because the check said on time where the calculation said settled"][0]
    assert AF.stale(held)["level"] == "recheck"
    assert AF.stale(plain)["level"] == "older" and AF.stale({**plain, "engine_version": AF.current()}) is None
    assert AF.LEVELS == ("affected", "data", "recheck", "report", "older")


def _minute_store(tmp_path, lacking: tuple[int, int] | None = None, day_volume: float | None = None) -> MarketStore:
    """SYNTHETIC: SPY one-minute bars of three sessions, 100 shares a minute (39,000 a day). `lacking`: minutes of the day removed
    from 2024-03-05. `day_volume`: the daily record's volume, when it is not the sum of the bars."""
    store, days = make_store(tmp_path, "SPY", settlement="physical", exercise="american"), [date(2024, 3, 4), date(2024, 3, 5), date(2024, 3, 6)]
    rows = []
    for d in days:
        t0 = int(cal.session_bounds(d)[0].timestamp())
        rows += [(t0 + 60 * i, 100.0, 100.5, 99.5, 100.0, 100.0, d, 570 + i) for i in range(390)]
    df = pl.DataFrame(rows, schema=["ts", "open", "high", "low", "close", "volume", "d", "m"], orient="row").with_columns(
        pl.from_epoch("ts", time_unit="s").dt.replace_time_zone(UTC).cast(pl.Datetime("us", UTC)))
    whole = minutes_to_daily(df.drop("d", "m"))
    if day_volume is not None:
        whole = whole.with_columns(pl.lit(day_volume).alias("volume"))
    store.write_daily("SPY", whole)
    if lacking:
        df = df.filter(~((pl.col("d") == days[1]) & pl.col("m").is_between(lacking[0], lacking[1])))
    store.write_minutes("SPY", df.drop("d", "m"))
    store.rebuild_manifest("SPY")
    return store


def test_with_the_store_a_minute_study_is_marked_only_when_its_period_lacks_minutes(tmp_path):
    rec = CASES["minutes missing inside a session"][0]
    whole, gone, two = _minute_store(tmp_path / "a"), _minute_store(tmp_path / "b", lacking=(626, 640)), _minute_store(tmp_path / "c", lacking=(626, 627))
    words = "three or more minutes in a row"
    assert not any(words in s for s in AF.engine_reasons(rec, whole))
    assert not any(words in s for s in AF.engine_reasons(rec, two)), "two minutes without a trade are not a hole"
    (said,) = [s for s in AF.engine_reasons(rec, gone) if words in s]
    assert said.startswith("May be affected: 1 session ") and "2024-03-05" in said
    before = {**rec, "sessions": {"first": "2024-03-04", "last": "2024-03-04"}}
    assert not any(words in s for s in AF.engine_reasons(before, gone)), "the hole is on a session it does not cover"


def test_with_the_store_a_volume_is_marked_only_when_one_cannot_be_right(tmp_path):
    rec = CASES["one-minute volumes several times the day's"][0]
    words = "add up to more than one and a half times"
    assert not any(words in s for s in AF.engine_reasons(rec, _minute_store(tmp_path / "a")))
    (said,) = [s for s in AF.engine_reasons(rec, _minute_store(tmp_path / "b", day_volume=10_000.0)) if words in s]  # 39,000 against 10,000
    assert said.startswith("May be affected: 3 sessions ")
    store = MarketStore(tmp_path / "c" / "market")
    store.upsert_symbol(SymbolMeta(symbol=SYM, name="synthetic fixture", has_options=False))
    odd = daily(DAYS[:40]).with_columns(pl.when(pl.col("date") == DAYS[20]).then(1200.0).otherwise(pl.col("volume")).alias("volume"))
    store.write_daily(SYM, odd)
    vol = st("7.1.0", {"type": "count"}, symbol=SYM, first=DAYS[0].isoformat(), last=DAYS[39].isoformat(),
             where=[{"type": "compare", "left": {"type": "volume"}, "op": ">", "right": 1.0}])
    (said,) = [s for s in AF.engine_reasons(vol, store) if "a daily volume that cannot be right" in s]
    assert "1 session" in said and DAYS[20].isoformat() in said
    early = {**vol, "sessions": {"first": DAYS[0].isoformat(), "last": DAYS[10].isoformat()}}
    assert not any("a daily volume that cannot be right" in s for s in AF.engine_reasons(early, store))


# ----------------------------------------------------------------------------- older runs (A13)
def older_run(engine: str | None = "7.1.0", slippage: float = 0.02, stop: bool = True, basis: str = "max_loss", mode: str = "historical", **execution) -> dict:
    """The result file of an older run, to the shape the engine writes (engine/models.py BacktestConfig, engine.py `_result`)."""
    exits = {"profit_target": {"enabled": False, "mode": "pct", "value": 50}, "stop_loss": {"enabled": stop, "mode": "pct", "value": 50}}
    return {"meta": {"engine_version": engine}, "metrics": {"net_pnl": -100.0}, "series": {},
            "config": {"capital": {"initial_capital": 10_000.0}, "execution": {"slippage_per_contract": slippage, **execution}, "pricing": {"mode": mode},
                       "strategies": [{"legs": [{"id": "a", "kind": "option"}], "exits": exits, "sizing": {"method": "risk_dollars", "dollars": 500, "risk_basis": basis}}]}}


def test_an_older_run_with_a_stop_and_slippage_is_told_its_stops_fired_early():
    said = AF.notices(older_run())
    assert len(said) == 1 and "a stop" in said[0] and "stops fired early" in said[0]
    assert any("stops fired early" in s for s in AF.notices(older_run(mode="trades", slippage=0.0, trade_bar_slippage_pct=3.0)))
    for untouched in (older_run(slippage=0.0), older_run(stop=False), older_run(engine=AF.current()), older_run(engine="7.2.4"), older_run(engine="7.2.3")):
        assert not any("stops fired early" in s for s in AF.notices(untouched))


def test_an_older_run_sized_by_the_loss_at_the_stop_with_slippage_is_told_its_positions_were_too_large():
    words = "its positions were too large"
    assert any(words in s for s in AF.notices(older_run(engine="7.2.3", basis="stop")))
    for untouched in (older_run(engine="7.2.3"), older_run(engine="7.2.3", basis="stop", slippage=0.0), older_run(engine="7.2.4", basis="stop")):
        assert not any(words in s for s in AF.notices(untouched))


def test_an_older_run_no_correction_touches_names_its_engine_in_one_line_and_has_the_weakest_level():
    said = AF.notices(older_run(engine="7.2.1", slippage=0.0))
    assert said == [f"It was calculated by engine 7.2.1; the current engine is {AF.current()}."]
    assert AF.run_stale(older_run(engine="7.2.1", slippage=0.0))["level"] == "older"
    assert AF.run_stale(older_run())["level"] == "affected"
    assert AF.run_stale(older_run(engine=AF.current(), slippage=0.0)) is None
    # an older study run keeps its engine beside its file, in the list of runs
    assert AF.run_stale({"kind": "study", "summary": {}}, engine="7.0.2")["reasons"] == [f"It was calculated by engine 7.0.2; the current engine is {AF.current()}."]


# ----------------------------------------------------------------------------- an end date in the future (A9)
def test_sessions_stored_before_an_end_date_that_had_not_come_are_counted(kit):
    plan = {**PLAN, "period": {"start": DAYS[0].isoformat(), "end": DAYS[80].isoformat()}}  # 60 sessions are stored
    rid = kit.call("run_study", {"plan": plan})["result_id"]
    past = kit.call("run_study", {"plan": closed(0, 40)})["result_id"]
    assert kit.call("get_result", {"result_id": rid})["stale"] is None
    put_daily(kit.store, 70)
    got = kit.call("get_result", {"result_id": rid})["stale"]
    assert got["level"] == "data" and got["reasons"] == [
        f"Its period runs to {DAYS[80].isoformat()}, and 10 sessions were stored after its last one ({DAYS[59].isoformat()})."]
    put_daily(kit.store, 100)  # sessions 60 to 80 are in its period, the nineteen after them are not
    assert "and 21 sessions were stored" in kit.call("get_result", {"result_id": rid})["stale"]["reasons"][0]
    assert kit.call("get_result", {"result_id": past})["stale"] is None, "a period that had ended is not touched by later sessions"


# ----------------------------------------------------------------------------- earlier history stored later: the other end of the same thing
@pytest.fixture
def late_kit(kit):
    """The same store without its first twenty sessions, as before a longer history was downloaded."""
    base = kit.store.dataset_dir(next(iter(kit.store.datasets(SYM)))) / "data" / "daily.parquet"
    base.unlink()
    kit.store.write_daily(SYM, daily(DAYS[:60])[20:], provider="import")
    kit.store.rebuild_manifest(SYM)
    AF.clear()
    return kit


def test_sessions_stored_before_the_first_one_are_said_when_the_plan_asks_for_them(late_kit):
    first, start, inside, end = (DAYS[i].isoformat() for i in (20, 0, 25, 50))
    asked = {"every day": {}, "to a day": {"end": end}, "from a day before the data": {"start": start, "end": end}, "from a day inside it": {"start": inside, "end": end}}
    ids = {k: late_kit.call("run_study", {"plan": {**PLAN, "period": per}})["result_id"] for k, per in asked.items()}
    assert {k: stale_now(late_kit, r) for k, r in ids.items()} == dict.fromkeys(ids)
    put_daily(late_kit.store, 60)
    got = {k: stale_now(late_kit, r) for k, r in ids.items()}
    assert got["from a day inside it"] is None
    every = f"Its period has no first date, and 20 sessions were stored before its first one ({first})."
    assert got["every day"]["level"] == "data" and got["every day"]["reasons"] == got["to a day"]["reasons"] == [every]
    assert got["from a day before the data"]["reasons"] == [f"Its period begins on {start}, and 20 sessions were stored before its first one ({first})."]
    put_daily(late_kit.store, 62)
    assert stale_now(late_kit, ids["every day"])["reasons"] == [f"Its period has no end date, and 2 sessions were stored after its last one ({DAYS[59].isoformat()}).", every]
    for r in ids.values():
        without_marks(late_kit, r)  # one stored before results kept marks: a study's own first session still tells
    assert stale_now(late_kit, ids["to a day"])["reasons"] == [every] and stale_now(late_kit, ids["from a day inside it"]) is None


def test_earlier_sessions_a_result_looks_back_to_are_said_when_they_are_stored_later(late_kit):
    above = {"type": "compare", "left": "close", "op": ">", "right": {"type": "rolling", "stat": "mean", "value": "close", "sessions": 10}}
    plan = {**closed(24, 49), "where": [above]}  # session 24 looks at sessions 14 to 23; 20 to 23 are stored, so six are missing
    rid = late_kit.call("run_study", {"plan": plan})["result_id"]
    enough = late_kit.call("run_study", {"plan": {**plan, "period": closed(30, 49)["period"]}})["result_id"]
    assert stale_now(late_kit, rid) is None
    late_kit.store.write_daily(SYM, daily(DAYS[:60])[17:], provider="import")
    late_kit.store.rebuild_manifest(SYM)
    AF.clear()
    assert stale_now(late_kit, rid)["reasons"] == ["3 sessions that it looks back to were stored since."]
    put_daily(late_kit.store, 60)
    assert stale_now(late_kit, rid)["reasons"] == ["6 sessions that it looks back to were stored since."], "the other fourteen it does not read"
    assert stale_now(late_kit, enough) is None
    again = late_kit.call("run_study", {"plan": plan})
    assert again["result_id"] != rid and stale_now(late_kit, again["result_id"]) is None


# ----------------------------------------------------------------------------- futures (A5)
def _futures_kit(tmp_path):
    from strata.futures.store import FuturesStore
    from tests.test_v13_futures_plan_tools import _bars
    m = MarketStore(tmp_path / "market")

    def put(days: int, shift: float = 0.0) -> None:
        df = _bars(days)
        if shift:
            df = df.with_columns([(pl.col(c) + shift).alias(c) for c in ("open", "high", "low", "close")])
        FuturesStore(m).write_bars("synthetic", "NQZ2026", "5m", df, root="NQ", asset_class="future", series_kind="contract", contract="NQZ2026",
                                   expiration="2026-12-18", synthetic=True, adjustment="none")
        AF.clear()
    put(6)
    tk = T.Toolkit(store=m, results=tmp_path / "plan_results", runner=Inline(m.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results",
                   origin={"via": "website", "conversation": None})
    return tk, put


def without_marks(tk, rid: str) -> dict:
    """The stored record as it was before results kept `period_data`."""
    p = tk.results.root / f"{rid}.json"
    rec = json.loads(p.read_text())
    assert rec.pop("period_data")["parts"]
    p.write_text(json.dumps(rec))
    AF.clear()
    return rec


def test_a_futures_result_says_how_many_sessions_were_stored_after_its_last_one(tmp_path):
    from tests.test_v13_futures_plan_tools import ST
    tk, put = _futures_kit(tmp_path)
    rid = tk.call("run_study", {"plan": ST})["result_id"]
    ended = tk.call("run_study", {"plan": {**ST, "period": {"start": "2026-11-30", "end": "2026-12-03"}}})["result_id"]
    assert tk.call("get_result", {"result_id": rid})["stale"] is None
    put(12)  # Monday 7 to Friday 11 December: five more trade dates
    got = tk.call("get_result", {"result_id": rid})["stale"]
    assert got["level"] == "data" and got["can_rerun"] is True
    assert got["reasons"] == ["Its period has no end date, and 5 sessions were stored after its last one (2026-12-04)."]
    assert tk.call("get_result", {"result_id": ended})["stale"] is None


def test_earlier_bars_stored_later_are_said_and_the_back_month_a_contract_leaves_out_is_not(tmp_path):
    """A contract is read from the day it becomes the front one: bars stored before that day are no news."""
    from strata.futures.store import FuturesStore
    from tests.test_v13_futures_plan_tools import ST, _bars
    m = MarketStore(tmp_path / "market")

    def put(series: str, expires: str, starts: list[int]) -> None:
        """A week of bars (five trade dates, Monday to Friday) from each of these days after Sunday 29 November 2026."""
        df = pl.concat([_bars(6).with_columns(pl.col("ts") + pl.duration(days=d)) for d in starts]).sort("ts")
        FuturesStore(m).write_bars("synthetic", series, "5m", df, root=series[:2], asset_class="future", series_kind="contract", contract=series,
                                   expiration=expires, synthetic=True, adjustment="none")
        AF.clear()
    put("NQZ2026", "2026-12-18", [0])
    put("ESH2027", "2027-03-19", [0, 14])  # the front contract from the middle of December
    tk = T.Toolkit(store=m, results=tmp_path / "plan_results", runner=Inline(m.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    every = {k: v for k, v in ST.items() if k != "period"}
    nq, es = (tk.call("run_study", {"plan": {**every, "symbol": x}})["result_id"] for x in ("NQ", "ES"))
    began = tk.call("run_study", {"plan": ST})["result_id"]
    kept = tk.results.load(es)
    assert kept["period"]["first"] >= "2026-12-14", "the first five trade dates are of the back month"
    assert [stale_now(tk, r) for r in (nq, es, began)] == [None, None, None]
    put("NQZ2026", "2026-12-18", [-7, 0])
    first = tk.results.load(nq)["period"]["first"]
    assert stale_now(tk, nq)["reasons"] == [f"Its period has no first date, and 5 sessions were stored before its first one ({first})."]
    assert stale_now(tk, es) is None and stale_now(tk, began) is None
    without_marks(tk, es)
    without_marks(tk, nq)  # older ones, stored without marks
    assert stale_now(tk, es) is None
    assert stale_now(tk, nq)["reasons"] == [f"Its period has no first date, and 5 sessions were stored before its first one ({first})."]


def test_a_futures_result_on_a_series_built_from_two_contracts_is_judged_by_both(tmp_path):
    from strata.futures.store import FuturesStore
    from tests.test_v13_futures_plan_tools import ST, _bars
    tk, put = _futures_kit(tmp_path)

    def put_next(days: int, shift: float = 0.0) -> None:
        df = _bars(days).with_columns([(pl.col(c) + 150.0 + shift).alias(c) for c in ("open", "high", "low", "close")])
        FuturesStore(tk.store).write_bars("synthetic", "NQH2027", "5m", df, root="NQ", asset_class="future", series_kind="contract", contract="NQH2027",
                                          expiration="2027-03-19", synthetic=True, adjustment="none")
        AF.clear()
    put(24)  # the evenings of 29 November to 22 December 2026: the March contract becomes the front one on the way
    put_next(24)
    rid = tk.call("run_study", {"plan": ST})["result_id"]
    assert tk.results.load(rid)["series"]["kind"] == "built_continuous"
    assert tk.call("get_result", {"result_id": rid})["stale"] is None
    put_next(24, shift=1.0)  # the later contract only
    assert tk.call("get_result", {"result_id": rid})["stale"]["reasons"] == [
        "The stored bars of NQH2027 in December 2026 are not what they were when this was calculated."]
    without_marks(tk, rid)  # one stored before the marks: the series' own fingerprint still tells
    assert "stored again" in tk.call("get_result", {"result_id": rid})["stale"]["reasons"][0]
    put(25)
    put_next(25)
    assert tk.call("get_result", {"result_id": rid})["stale"]["reasons"] == [
        "Its period has no end date, and 1 session was stored after its last one (2026-12-23)."]


def test_a_joined_series_that_ends_at_a_missing_contract_is_marked_when_that_one_is_stored_and_not_before(tmp_path):
    """December 2026, March and September 2027 are stored and June is not: the series ends with the March contract."""
    from strata.futures import specs, types as FT
    from strata.futures.store import FuturesStore
    from tests.test_v13_futures_plan_tools import ST, _bars
    tk, _ = _futures_kit(tmp_path)
    fs = FuturesStore(tk.store)

    def put(series: str, expires: str, days: int, later: int = 0) -> None:
        fs.write_bars("synthetic", series, "5m", _bars(days).with_columns(pl.col("ts") + pl.duration(days=later)), root="NQ", asset_class="future",
                      series_kind="contract", contract=series, expiration=expires, synthetic=True, adjustment="none")
        AF.clear()
    put("NQZ2026", "2026-12-18", 24)
    put("NQH2027", "2027-03-19", 24)
    put("NQU2027", "2027-09-17", 12, 42)  # ten trade dates, from 11 January on
    rid, older = (tk.call("run_study", {"plan": {**ST, "bar_minutes": m}})["result_id"] for m in (5, 15))
    was = tk.results.load(rid)
    assert (was["series"]["kind"], was["period"]["last"]) == ("built_continuous", "2026-12-23")
    rec = without_marks(tk, older)  # one stored before results kept marks, when a joined series was named by every contract stored
    rec["series"]["fingerprint"] = fs.fingerprint(fs.keys("NQ"), specs.get("NQ", tk.store), FT.Series.model_validate(rec["plan"]["series"]))
    (tk.results.root / f"{older}.json").write_text(json.dumps(rec))
    AF.clear()
    assert [stale_now(tk, r) for r in (rid, older)] == [None, None], "calculated again now, each would be the same"
    put("NQM2027", "2027-06-18", 5, 98)  # 8 to 12 March; the series goes over to it eight days before the March contract expires, on the 11th
    for r in (rid, older):
        assert stale_now(tk, r)["reasons"] == ["Its period has no end date, and 2 sessions were stored after its last one (2026-12-23)."]
    assert tk.results.load(tk.call("run_study", {"plan": ST})["result_id"])["period"]["last"] == "2027-03-12"


def test_a_contract_corrected_on_dates_that_were_read_from_another_one_marks_nothing(tmp_path):
    """The December contract expires on Friday 18 December 2026 and the series goes over to the March one eight days before, on the 10th."""
    from strata.futures.store import FuturesStore
    from tests.test_v13_futures_plan_tools import ST, _bars
    tk, _ = _futures_kit(tmp_path)

    def put(series: str, expires: str, first: date | None = None, last: date | None = None) -> None:
        """Both contracts over the same evenings; on the days from `first` to `last` seven points higher."""
        on = pl.col("ts").dt.date().is_between(first, last) if first else pl.lit(False)
        df = _bars(24).with_columns([pl.when(on).then(pl.col(c) + 7.0).otherwise(pl.col(c)).alias(c) for c in ("open", "high", "low", "close")])
        FuturesStore(tk.store).write_bars("synthetic", series, "5m", df, root="NQ", asset_class="future", series_kind="contract", contract=series,
                                          expiration=expires, synthetic=True, adjustment="none")
        AF.clear()
    old, new = ("NQZ2026", "2026-12-18"), ("NQH2027", "2027-03-19")
    put(*old), put(*new)
    rid = tk.call("run_study", {"plan": ST})["result_id"]
    was = tk.results.load(rid)
    assert was["series"]["kind"] == "built_continuous"
    for contract, first, last in ((new, date(2026, 12, 1), date(2026, 12, 3)), (old, date(2026, 12, 14), date(2026, 12, 17))):
        put(*contract, first, last)
        assert stale_now(tk, rid) is None, (contract, "not read on these dates")
        again = tk.results.load(tk.call("run_study", {"plan": ST})["result_id"])
        assert again["result_id"] != rid and again["figures"] == was["figures"]
        put(*contract)
    for contract, first, last in ((old, date(2026, 12, 1), date(2026, 12, 3)), (new, date(2026, 12, 14), date(2026, 12, 17))):
        put(*contract, first, last)
        assert stale_now(tk, rid)["reasons"] == [f"The stored bars of {contract[0]} in December 2026 are not what they were when this was calculated."]
        put(*contract)
    assert stale_now(tk, rid) is None, "with the first prices stored again it is what it was"


def test_a_futures_result_whose_bars_were_stored_again_with_other_prices_says_so(tmp_path):
    from tests.test_v13_futures_plan_tools import ST
    tk, put = _futures_kit(tmp_path)
    rid = tk.call("run_study", {"plan": ST})["result_id"]
    without_marks(tk, rid)
    assert tk.call("get_result", {"result_id": rid})["stale"] is None
    put(6, shift=1.0)
    got = tk.call("get_result", {"result_id": rid})["stale"]
    assert got["level"] == "data" and len(got["reasons"]) == 1 and "stored again" in got["reasons"][0]


# ----------------------------------------------------------------------------- data written while it was calculated (A6)
def test_a_result_whose_data_changed_while_it_was_calculated_is_marked_wherever_it_is_read(kit):
    run, wrote = kit.runner.run, []

    def go(name, payload, seconds):
        out = run(name, payload, seconds)
        wrote.append(name)
        put_daily(kit.store, 60 + len(wrote))
        return out
    kit.runner.run = go
    first = kit.call("run_study", {"plan": closed(0, 40)})  # a period that had ended: no later session can mark it
    kit.runner.run = run
    rid = first["result_id"]
    assert kit.results.load(rid)["data_changed_during_run"] is True and first["status"] == "confirmed"
    entry = next(e for e in L.entries(kind="result")["entries"] if e["ref"] == f"result:{rid}")
    for got in (kit.call("get_result", {"result_id": rid})["stale"], entry["stale"], L.result_view(rid)["stale"]):
        assert got["reasons"] == ["The stored data changed while this was calculated; run it again."]
        assert got["level"] == "affected" and got["can_rerun"] is True


# ----------------------------------------------------------------------------- built on another result's days (A10)
def test_a_study_on_the_days_of_another_result_is_marked_when_that_result_is_out_of_date(kit):
    parent = kit.call("run_study", {"plan": closed(0, 40)})["result_id"]
    child_plan = {**closed(0, 40), "where": [{"type": "dates", "from_result": parent, "which": "hits"}]}
    child = kit.call("run_study", {"plan": child_plan})["result_id"]
    assert kit.results.load(child)["origin"]["uses"] == [parent]
    assert kit.call("get_result", {"result_id": child})["stale"] is None
    # the parent as engine 7.1.0 would have left it, with sessions it could not evaluate: a correction touches it
    edit_record(kit, parent, engine_version="7.1.0", not_evaluable=3)
    assert kit.call("get_result", {"result_id": parent})["stale"]["level"] == "affected"
    got = kit.call("get_result", {"result_id": child})["stale"]
    assert got["level"] == "affected" and got["reasons"] == [f"Its days come from result {parent}, which is out of date. Run that one again, then ask this question on the days of the new result: this one, run again, would keep the old days."]
    # the same is said as a note when a new study is built on it
    other = kit.call("run_study", {"plan": {**child_plan, "measure": {"type": "count"}}})
    assert any(parent in n and "out of date" in n for n in other["notes"]), other["notes"]
    edit_record(kit, parent, engine_version=AF.current(), not_evaluable=0)
    assert kit.call("get_result", {"result_id": child})["stale"] is None
    (kit.results.root / f"{parent}.json").unlink()
    AF.clear()
    gone = kit.call("get_result", {"result_id": child})["stale"]
    assert gone["reasons"] == [f"Its days come from result {parent}, which is no longer stored."]


def test_a_study_run_again_from_its_page_still_knows_whose_days_it_uses(kit):
    parent = kit.call("run_study", {"plan": closed(0, 40)})["result_id"]
    child = kit.call("run_study", {"plan": {**closed(0, 40), "where": [{"type": "dates", "from_result": parent, "which": "hits"}]}})["result_id"]
    stored = kit.results.load(child)["plan"]  # what the page sends: the days themselves, with their label
    again = kit.call("run_study", {"plan": {**stored, "measure": {"type": "count"}}})["result_id"]
    edit_record(kit, parent, engine_version="7.1.0", not_evaluable=3)
    assert kit.call("get_result", {"result_id": again})["stale"]["reasons"] == [
        f"Its days come from result {parent}, which is out of date. Run that one again, then ask this question on the days of the new result: this one, run again, would keep the old days."]


# ----------------------------------------------------------------------------- the stored data inside the period (A4)
def change_day(store: MarketStore, i: int, **columns) -> None:
    """One stored daily row with other values, as a repaired download would leave it."""
    df = store.read_daily(SYM)
    for c, v in columns.items():
        df = df.with_columns(pl.when(pl.col("date") == DAYS[i]).then(pl.lit(float(v))).otherwise(pl.col(c)).alias(c))
    store.write_daily(SYM, df, provider="import")
    store.rebuild_manifest(SYM)
    AF.clear()


def stale_now(kit, rid: str) -> dict | None:
    return kit.call("get_result", {"result_id": rid})["stale"]


def test_a_price_corrected_inside_a_closed_period_marks_the_result_and_sessions_added_after_it_do_not(kit):
    rid = kit.call("run_study", {"plan": closed(0, 49)})["result_id"]
    assert stale_now(kit, rid) is None
    put_daily(kit.store, 70)
    assert stale_now(kit, rid) is None, "ten sessions after a period that had ended are not in it"
    assert DAYS[20] == date(2024, 1, 31)  # the 21st session of 2024
    change_day(kit.store, 20, close=99.0, low=98.5)
    got = stale_now(kit, rid)
    assert got["level"] == "data" and got["can_rerun"] is True
    assert got["reasons"] == [f"The stored daily prices of {SYM} in January 2024 are not what they were when this was calculated."]
    entry = next(e for e in L.entries(kind="result")["entries"] if e["ref"] == f"result:{rid}")
    assert entry["stale"] == got and L.result_view(rid)["stale"] == got
    put_daily(kit.store, 70)
    assert stale_now(kit, rid) is None, "the same prices stored again are the same data"
    change_day(kit.store, 60, close=99.0, low=98.5)
    assert stale_now(kit, rid) is None, "a session after its period is not in it"


def test_the_days_a_condition_looks_back_to_are_part_of_what_a_result_was_calculated_on(kit):
    above = {"type": "compare", "left": "close", "op": ">", "right": {"type": "rolling", "stat": "mean", "value": "close", "sessions": 10}}
    rid = kit.call("run_study", {"plan": {**closed(30, 49), "where": [above]}})["result_id"]
    change_day(kit.store, 18, close=95.0, low=94.0)  # the first session looks at sessions 20 to 29: this one is out of reach
    assert stale_now(kit, rid) is None
    change_day(kit.store, 20, close=95.0, low=94.0)
    assert "in January 2024" in stale_now(kit, rid)["reasons"][0]


def test_sessions_an_outcome_looks_ahead_to_are_said_when_they_are_stored_later(kit):
    later = {"type": "compare", "left": {"type": "close", "day": 5}, "op": ">", "right": "close"}
    plan = {**closed(0, 57), "measure": {"type": "frequency", "outcome": later}}  # 60 stored: sessions 55 to 57 cannot be decided yet
    rid = kit.call("run_study", {"plan": plan})["result_id"]
    assert stale_now(kit, rid) is None
    put_daily(kit.store, 61)
    assert stale_now(kit, rid)["reasons"] == ["1 session that its last days look ahead to was stored since."]
    put_daily(kit.store, 80)
    assert stale_now(kit, rid)["reasons"] == ["3 sessions that its last days look ahead to were stored since."]


def test_a_volume_corrected_marks_only_a_result_that_reads_volumes(kit):
    busy = {"type": "compare", "left": "volume", "op": ">", "right": 5.0}
    prices = kit.call("run_study", {"plan": closed(0, 49)})["result_id"]
    volumes = kit.call("run_study", {"plan": {**closed(0, 49), "where": [busy]}})["result_id"]
    change_day(kit.store, 30, volume=1.5e6)
    assert stale_now(kit, prices) is None
    assert stale_now(kit, volumes)["reasons"] == [f"The stored daily volumes of {SYM} in February 2024 are not what they were when this was calculated."]


def test_a_minute_price_corrected_marks_only_a_result_that_reads_minutes(tmp_path):
    store = _minute_store(tmp_path)
    tk = T.Toolkit(store=store, results=tmp_path / "plan_results", runner=Inline(store.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    period = {"period": {"start": "2024-03-04", "end": "2024-03-06"}}
    minutes = tk.call("run_study", {"plan": {"kind": "study", "symbol": "SPY", "measure": TOUCH, **period}})["result_id"]
    days = tk.call("run_study", {"plan": {"kind": "study", "symbol": "SPY", "measure": {"type": "statistics", "value": "day_change_percent"}, **period}})["result_id"]
    assert stale_now(tk, minutes) is None and stale_now(tk, days) is None
    m = store.read_minutes("SPY")
    at = int(cal.session_bounds(date(2024, 3, 5))[0].timestamp()) + 60 * 40  # 10:10 New York time
    m = m.with_columns(pl.when(pl.col("ts").dt.epoch("s") == at).then(pl.lit(103.0)).otherwise(pl.col("high")).alias("high"))
    store.write_minutes("SPY", m)
    store.rebuild_manifest("SPY")
    AF.clear()
    assert stale_now(tk, minutes)["reasons"] == ["The stored one-minute prices of SPY in March 2024 are not what they were when this was calculated."]
    assert stale_now(tk, days) is None


def _backtest_kit(tmp_path):
    """The hand-written option store of test_v11_backtest (25 March to 5 April 2024) and one confirmed backtest of its first six sessions."""
    from tests.test_v11_backtest import CALL, FREE as NO_COSTS
    from tests.test_v11_backtest import make_store as option_store
    pytest.importorskip("strata.plan.audit")
    store = option_store(tmp_path / "market")
    tk = T.Toolkit(store=store, results=tmp_path / "plan_results", runner=Inline(store.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    plan = {"kind": "backtest", "symbol": "SPY", "legs": [CALL], "entry": {"at": ["10:00"]}, "exits": {"time": "15:55"}, "costs": NO_COSTS,
            "period": {"start": "2024-03-25", "end": "2024-04-02"}}
    out = tk.call("run_backtest", {"plan": plan})
    assert out["status"] == "confirmed" and out["figures"]["trades"] == 6
    return tk, store, out["result_id"], plan


def add_option_bar(store: MarketStore, d: date, strike: float) -> None:
    from datetime import datetime, timezone
    from tests.helpers import et_epoch
    from strata.data.providers.sources import occ_symbol
    occ = occ_symbol("SPY", d, "C", strike)
    row = {"ts": datetime.fromtimestamp(et_epoch(d, "09:59"), tz=timezone.utc), "occ": occ, "expiration": d, "strike": strike, "right": "C", "open": 0.5, "high": 0.5,
           "low": 0.5, "close": 0.5, "volume": 10.0}
    store.write_option_bars("SPY", "testfeed", pl.DataFrame([row]).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))),
                            [{"date": d, "occ": occ, "expiration": d, "strike": strike, "right": "C", "status": "ok", "bars": 1}])
    store.rebuild_manifest("SPY")
    AF.clear()


def test_option_prices_fetched_inside_the_tested_period_mark_a_backtest_and_a_session_after_it_does_not(tmp_path):
    tk, store, rid, _ = _backtest_kit(tmp_path)
    assert stale_now(tk, rid) is None
    add_option_bar(store, date(2024, 4, 4), 515.0)
    assert stale_now(tk, rid) is None, "4 April is after its period, which ended on the 2nd"
    add_option_bar(store, date(2024, 3, 27), 515.0)
    got = stale_now(tk, rid)
    assert got["level"] == "data" and got["reasons"] == ["The stored option prices of SPY in March 2024 are not what they were when this was calculated."]


def ask_for_option(store: MarketStore, d: date, strike: float, at: str, price: float | None = None) -> None:
    """A call of this session is asked for at this New York time: the moment the store's list of contracts keeps for it from V14 on.
    With `price` it is downloaded too, with one print at 9:59; without one nothing but the list changes."""
    from datetime import datetime, timezone
    from tests.helpers import et_epoch
    from strata.data.providers.sources import occ_symbol
    row = {"occ": occ_symbol("SPY", d, "C", strike), "expiration": d, "strike": strike, "right": "C"}
    if price is not None:
        ts = datetime.fromtimestamp(et_epoch(d, "09:59"), tz=timezone.utc)
        store.write_option_bars("SPY", "testfeed", pl.DataFrame([{**row, "ts": ts, "open": price, "high": price, "low": price, "close": price, "volume": 10.0}]).with_columns(
            pl.col("ts").cast(pl.Datetime("us", "UTC"))), [])
    ip = store.dataset_dir(store.option_dataset("SPY", "trade")) / "index.parquet"
    held = pl.read_parquet(ip).filter(~((pl.col("date") == d) & (pl.col("occ") == row["occ"])))
    fetched = {} if price is None else {"fetched_at": datetime.now(timezone.utc)}
    listed = pl.DataFrame([{"date": d, **row, "status": "empty" if price is None else "ok", "bars": int(price is not None), "asked_ts": et_epoch(d, at), **fetched}])
    pl.concat([held, listed], how="diagonal_relaxed").sort(["date", "expiration", "right", "strike"]).write_parquet(ip)
    store.rebuild_manifest("SPY")
    AF.clear()


OPTIONS_CHANGED = ["The stored option prices of SPY in March 2024 are not what they were when this was calculated."]


def test_an_option_asked_for_after_the_entry_of_its_day_marks_nothing_until_the_entry_could_choose_it(tmp_path):
    """From V14 on an entry is offered the contracts that had been asked for by its own minute (10:00 here) and no others."""
    tk, store, rid, plan = _backtest_kit(tmp_path)
    day = date(2024, 3, 27)
    ask_for_option(store, day, 515.0, "13:15", price=0.5)
    assert stale_now(tk, rid) is None, "a question about the afternoon stored it, and a 10:00 entry is not offered it"
    ask_for_option(store, day, 515.0, "11:00")
    assert stale_now(tk, rid) is None
    ask_for_option(store, day, 515.0, "09:45")
    got = stale_now(tk, rid)
    assert got and (got["level"], got["reasons"]) == ("data", OPTIONS_CHANGED), "no price changed, and yet its 10:00 entry can choose the 515 call now"
    again = tk.call("run_backtest", {"plan": plan})["result_id"]
    assert again != rid and stale_now(tk, again) is None
    ask_for_option(store, day, 515.0, "09:30")
    assert stale_now(tk, again) is None, "its entry could choose it already"


def test_a_corrected_option_price_marks_a_backtest_also_when_a_later_question_stored_more(tmp_path):
    tk, store, rid, _ = _backtest_kit(tmp_path)
    ask_for_option(store, date(2024, 3, 27), 515.0, "13:15", price=0.5)
    assert stale_now(tk, rid) is None
    ask_for_option(store, date(2024, 3, 28), 500.0, "09:30", price=9.0)
    assert (stale_now(tk, rid) or {}).get("reasons") == OPTIONS_CHANGED, "the price of a contract its entry could choose is another one"


def test_an_option_that_did_not_trade_counts_among_those_an_entry_can_choose_from(tmp_path):
    """Strikes are counted over the contracts on the store's list, those without a trade among them."""
    tk, store, rid, _ = _backtest_kit(tmp_path)
    ask_for_option(store, date(2024, 3, 27), 501.5, "13:15")
    assert stale_now(tk, rid) is None
    ask_for_option(store, date(2024, 3, 27), 501.5, "09:30")
    assert (stale_now(tk, rid) or {}).get("reasons") == OPTIONS_CHANGED


def test_an_entry_at_any_minute_between_two_times_is_judged_by_the_moments_between_them(tmp_path):
    tk, store, rid, plan = _backtest_kit(tmp_path)
    rec, day = json.loads((tk.results.root / f"{rid}.json").read_text()), date(2024, 3, 27)
    high = {"type": "reaches", "level": "prev_high", "side": "at_or_above"}
    between = {**rec, "plan": {**rec["plan"], "entry": {"trigger": {"event": high, "from": "10:00", "to": "12:00"}}}}
    twice = {**rec, "plan": {**rec["plan"], "entry": {"at": ["10:00", "12:00"], "max_open": 2}}}

    def same_after(at: str, price: float | None = None) -> tuple[bool, bool]:
        marked = [{**r, "period_data": AF.period_data({k: v for k, v in r.items() if k != "period_data"}, store)} for r in (between, twice)]
        ask_for_option(store, day, 515.0, at, price)
        return tuple(AF.same_data(r, store) for r in marked)
    assert same_after("13:15", 0.5) == (True, True)
    assert same_after("11:30") == (False, False), "an entry at 11:40 and the one at 12:00 can choose it now"
    assert same_after("11:00") == (False, True), "one at 11:10 can now; those at fixed times could at 12:00 before, and still cannot at 10:00"
    assert same_after("10:00") == (False, False)
    assert same_after("09:40") == (True, True), "every entry could choose it already"


def test_the_marks_of_the_list_of_contracts_are_what_plain_arithmetic_gives(tmp_path):
    """They are kept in the record for years, so no library may decide what they are."""
    def mixed(x: int) -> int:
        for shift, by in ((30, 0xBF58476D1CE4E5B9), (27, 0x94D049BB133111EB)):
            x = (x ^ (x >> shift)) * by % 2**64
        return x ^ (x >> 31)
    _, store, _, _ = _backtest_kit(tmp_path)
    ask_for_option(store, date(2024, 3, 27), 515.5, "13:15", price=0.5)
    key, sums = store.option_dataset("SPY", "trade"), {}
    for r in store.option_bar_index("SPY", dataset=key).iter_rows(named=True):
        which = mixed((r["expiration"] - date(1970, 1, 1)).days * 2**34 + int(r["strike"] * 1000) * 2 + (r["right"] == "C"))
        fetched = mixed(which ^ mixed(round(r["fetched_at"].timestamp() * 1e6) if r["fetched_at"] else 0))
        a, b = sums.get((str(r["date"]), r["asked_ts"] or 0), (0, 0))
        sums[str(r["date"]), r["asked_ts"] or 0] = (a + which) % 2**64, (b + fetched) % 2**64
    assert len(sums) == 10, "nine sessions, and one of them with two moments"
    assert AF._asked_for(store, key) == [(d, asked, *two) for (d, asked), two in sorted(sums.items())]


def test_unchanged_data_has_the_same_marks_in_every_later_version(tmp_path):
    """Written down when V14 was made: worked out in another way later, they would call every stored result out of date."""
    tk, _, rid, _ = _backtest_kit(tmp_path)
    parts = {p["what"]: p for p in json.loads((tk.results.root / f"{rid}.json").read_text())["period_data"]["parts"]}

    def of_2024(march: str, april: str) -> dict:
        return {"2024": "000000" * 2 + march + april + "000000" * 8}
    assert parts["daily"]["marks"] == of_2024("154aa0", "4953d1") and parts["minutes"]["marks"] == of_2024("d912a4", "2dcb7e")
    assert parts["options"]["entry"] == {"at": [{"clock": "10:00"}]}
    assert parts["options"]["contracts"] == {"offered": of_2024("72351c", "3589bf"), "fetched": of_2024("9b9d37", "c124d8"), "later": {}}


def test_earlier_option_sessions_mark_a_backtest_that_asks_for_them(tmp_path, monkeypatch):
    from strata.data import store as DS
    from tests.test_v11_backtest import make_store as option_store
    pytest.importorskip("strata.plan.audit")
    _, _, _, plan = _backtest_kit(tmp_path / "whole")
    store = option_store(tmp_path / "market", days=[date(2024, 3, 28), date(2024, 4, 1), date(2024, 4, 2)])
    tk = T.Toolkit(store=store, results=tmp_path / "plan_results", runner=Inline(store.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    ids = [tk.call("run_backtest", {"plan": {**plan, "period": {**p, "end": "2024-04-02"}}})["result_id"] for p in ({}, {"start": "2024-03-27"}, {"start": "2024-03-28"})]
    assert [stale_now(tk, r) for r in ids] == [None] * 3
    monkeypatch.setattr(DS, "_now", lambda: "2099-01-01T00:00:00+00:00")  # the store notes the time of each change
    for d in (date(2024, 3, 26), date(2024, 3, 27)):
        add_option_bar(store, d, 500.0)
    said = ["Its period has no first date, and 2 sessions were stored before its first one (2024-03-28).",
            "Its period begins on 2024-03-27, and 1 session was stored before its first one (2024-03-28)."]
    got = [stale_now(tk, r) for r in ids]
    assert [x and x["reasons"] for x in got] == [[said[0]], [said[1]], None] and got[0]["level"] == "data"
    for r in ids:
        without_marks(tk, r)  # an older one: the store's own history says which sessions there were
    assert [x and x["reasons"] for x in (stale_now(tk, r) for r in ids)] == [[said[0]], [said[1]], None]


def test_a_test_on_modeled_prices_is_judged_by_the_days_it_can_be_tested_on(tmp_path):
    """With a time of day in it those are the days with minute prices; with everything at the close, all days with daily prices."""
    from tests.test_v11_backtest import DAYS as MINUTES, PREV, make_store as option_store, spot, write_minutes
    pytest.importorskip("strata.plan.audit")
    store = option_store(tmp_path / "market")

    def put_minutes(days: list[date]) -> None:
        """One-minute prices on these days; the same daily prices on every day from February to April 2024."""
        write_minutes(store, "SPY", days, spot)
        every = cal.trading_days(date(2024, 2, 1), date(2024, 4, 30))
        for sym, px in (("SPY", 500.0), ("VIX", 15.0)):
            store.write_daily(sym, pl.DataFrame({"date": every, "open": px, "high": px + 1, "low": px - 1, "close": px, "volume": 1e6}), provider="import")
            store.rebuild_manifest(sym)
        AF.clear()
    put_minutes([PREV, *MINUTES])
    tk = T.Toolkit(store=store, results=tmp_path / "plan_results", runner=Inline(store.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")

    def ran(at: str, exits: dict, days: int, period: dict) -> str:
        leg = {"id": "a", "right": "call", "side": "buy", "strike": {"type": "atm"}, "expiration": {"days": days}, "quantity": 1}
        out = tk.call("run_backtest", {"plan": {"kind": "backtest", "symbol": "SPY", "prices": "modeled", "legs": [leg], "entry": {"at": [at], "max_open": 1}, "exits": exits, "period": period}})
        assert "error" not in out, out
        return out["result_id"]
    timed = {str(p): ran("10:00", {"time": "15:55"}, 0, p) for p in ({}, {"start": "2024-02-01", "end": "2024-04-30"})}
    closing = ran("close", {"time": "close", "sessions_later": 1}, 7, {})
    tested = {k: tk.results.load(r)["period"]["tested"] for k, r in {**timed, "closing": closing}.items()}
    assert {(t["start"], t["end"]) for k, t in tested.items() if k != "closing"} == {(PREV.isoformat(), MINUTES[-1].isoformat())}
    assert (tested["closing"]["start"], tested["closing"]["end"]) == ("2024-02-01", "2024-04-30")
    assert [stale_now(tk, r) for r in (*timed.values(), closing)] == [None] * 3, "calculated again now, each would be the same"
    put_minutes([PREV, *MINUTES, date(2024, 4, 8)])
    said = [stale_now(tk, r)["reasons"] for r in timed.values()]
    assert said == [["Its period has no end date, and 1 session was stored after its last one (2024-04-05)."],
                    ["Its period runs to 2024-04-30, and 1 session was stored after its last one (2024-04-05)."]]
    assert stale_now(tk, closing)["reasons"] == ["The stored one-minute prices of SPY in April 2024 are not what they were when this was calculated."], (
        "8 April lies inside its period, and a day's close is taken from its minutes when it has any")


def test_a_backtest_stored_before_the_mark_existed_is_judged_by_the_store_s_own_history(tmp_path, monkeypatch):
    from strata.data import store as DS
    tk, store, rid, _ = _backtest_kit(tmp_path)
    p, rec = tk.results.root / f"{rid}.json", without_marks(tk, rid)
    assert stale_now(tk, rid) is None
    monkeypatch.setattr(DS, "_now", lambda: "2099-01-01T00:00:00+00:00")  # the store notes the time of each change
    add_option_bar(store, date(2024, 4, 4), 515.0)
    assert stale_now(tk, rid) is None
    add_option_bar(store, date(2024, 3, 27), 515.0)
    assert stale_now(tk, rid)["reasons"] == ["The stored option prices of SPY in March 2024 are not what they were when this was calculated."]
    # one made before the store kept any history of its files says nothing rather than guess
    p.write_text(json.dumps({**rec, "created": "2001-01-01T00:00:00+00:00"}))
    AF.clear()
    assert stale_now(tk, rid) is None


def test_a_futures_bar_corrected_inside_a_closed_period_marks_the_result_even_when_later_bars_were_stored(tmp_path):
    from tests.test_v13_futures_plan_tools import ST
    tk, put = _futures_kit(tmp_path)
    ended = tk.call("run_study", {"plan": {**ST, "period": {"start": "2026-11-30", "end": "2026-12-03"}}})["result_id"]
    put(12)
    assert stale_now(tk, ended) is None
    put(12, shift=1.0)
    assert stale_now(tk, ended)["reasons"] == ["The stored bars of NQZ2026 in November and December 2026 are not what they were when this was calculated."]


def test_the_finer_bars_a_futures_test_read_mark_it_when_they_are_corrected(tmp_path):
    """They say what came first inside a bar that holds both the stop and the target, so its trades rest on them too."""
    from strata.futures.store import FuturesStore
    from tests.test_v13_futures_plan_tools import BT, ST, _bars
    tk, _ = _futures_kit(tmp_path)

    def put_minutes(change: float = 0.0) -> None:
        """Five one-minute bars inside each five-minute one: at its open, up to its high, down to its low, back to its close, and there."""
        five, legs = _bars(6), [("open", "open"), ("open", "high"), ("high", "low"), ("low", "close"), ("close", "close")]
        df = pl.concat([five.select((pl.col("ts") + pl.duration(minutes=k)).alias("ts"), pl.col(a).alias("open"), pl.max_horizontal(a, b).alias("high"),
                                    pl.min_horizontal(a, b).alias("low"), pl.col(b).alias("close"), pl.lit(20.0).alias("volume"), pl.col("open_interest"))
                        for k, (a, b) in enumerate(legs)]).sort("ts")
        at = pl.arange(0, df.height, eager=True) == df.height - 2  # one of the last minutes of the last trade date, 4 December
        FuturesStore(tk.store).write_bars("synthetic", "NQZ2026", "1m", df.with_columns(pl.when(at).then(pl.col("high") + change).otherwise(pl.col("high")).alias("high")),
                                          root="NQ", asset_class="future", series_kind="contract", contract="NQZ2026", expiration="2026-12-18", synthetic=True, adjustment="none")
        AF.clear()
    put_minutes()
    read, without, study = (tk.call(tool, {"plan": plan})["result_id"] for tool, plan in (("run_backtest", BT), ("run_backtest", {**BT, "finer_bars": False}), ("run_study", ST)))
    assert [(tk.results.load(r).get("finer") or {}).get("used") for r in (read, without)] == [True, False]
    assert [stale_now(tk, r) for r in (read, without, study)] == [None] * 3
    put_minutes(change=5.0)
    got = stale_now(tk, read)
    assert got["level"] == "data" and got["reasons"] == ["The stored 1-minute bars of NQZ2026 in December 2026 are not what they were when this was calculated."]
    assert AF.same_data(tk.results.load(read), tk.store) is False
    assert stale_now(tk, without) is None and stale_now(tk, study) is None, "they did not read them"


def test_the_stored_data_is_looked_at_once_for_each_state_of_it_and_not_for_each_reading(kit, monkeypatch):
    ids = [kit.call("run_study", {"plan": {**closed(0, 49), "measure": {"type": t}}})["result_id"] for t in ("count", "rows")]
    AF.clear()
    read, n = kit.store.read_daily, []
    monkeypatch.setattr(kit.store, "read_daily", lambda *a, **k: (n.append(a), read(*a, **k))[1])
    for _ in range(3):
        for rid in ids:
            assert AF.stale_at(kit.results.root / f"{rid}.json", kit.store) is None
    assert len(n) <= 1, "the daily rows are read once, whatever the number of results and readings"


def test_a_comparison_of_periods_that_have_all_ended_is_not_marked_by_later_sessions(kit):
    def groups(second: dict) -> dict:
        return {**PLAN, "groups": [{"label": "early", "period": {"start": DAYS[0].isoformat(), "end": DAYS[19].isoformat()}}, {"label": "late", "period": second}]}
    ended = kit.call("run_study", {"plan": groups({"start": DAYS[30].isoformat(), "end": DAYS[49].isoformat()})})["result_id"]
    going = kit.call("run_study", {"plan": groups({"start": DAYS[30].isoformat()})})["result_id"]
    put_daily(kit.store, 70)
    assert stale_now(kit, ended) is None
    assert stale_now(kit, going)["reasons"] == [f"Its period has no end date, and 10 sessions were stored after its last one ({DAYS[59].isoformat()})."]
    change_day(kit.store, 5, close=95.0, low=94.0)
    assert stale_now(kit, ended)["reasons"] == [f"The stored daily prices of {SYM} in January 2024 are not what they were when this was calculated."]


def test_sessions_added_to_a_period_without_an_end_are_said_once(kit):
    later = {"type": "compare", "left": {"type": "close", "day": 5}, "op": ">", "right": "close"}
    rid = kit.call("run_study", {"plan": {**PLAN, "measure": {"type": "frequency", "outcome": later}}})["result_id"]
    put_daily(kit.store, 62)
    assert stale_now(kit, rid)["reasons"] == [f"Its period has no end date, and 2 sessions were stored after its last one ({DAYS[59].isoformat()})."]


def test_a_position_still_open_when_the_stored_prices_ended_is_said_when_more_sessions_come(kit):
    from tests.test_v11_backtest import CALL
    rec = {"kind": "backtest", "symbol": SYM, "engine_version": AF.current(), "prices": {"used": "modeled"}, "_trades": [],
           "plan": {"kind": "backtest", "symbol": SYM, "legs": [CALL], "entry": {"at": ["10:00"]}, "exits": {"time": "15:55", "sessions_later": 2},
                    "period": {"start": DAYS[0].isoformat(), "end": DAYS[59].isoformat()}},
           "period": {"tested": {"start": DAYS[0].isoformat(), "end": DAYS[59].isoformat(), "sessions": 60}}}
    waiting = {**rec, "_unresolved": [{"entry_date": DAYS[59].isoformat(), "legs": [{"kind": "option", "expiration": DAYS[61].isoformat()}]}]}
    for r in (rec, waiting):
        r["period_data"] = AF.period_data(r, kit.store)
        assert AF.stale(r, kit.store) is None
    put_daily(kit.store, 61)
    assert AF.stale(rec, kit.store) is None
    assert AF.stale(waiting, kit.store)["reasons"] == ["1 session that its open positions were waiting for was stored since."]
    put_daily(kit.store, 80)
    assert AF.stale(waiting, kit.store)["reasons"] == ["2 sessions that its open positions were waiting for were stored since."]


def test_an_older_study_of_a_whole_year_is_marked_when_that_year_of_minute_prices_was_stored_again(tmp_path, monkeypatch):
    from strata.data import store as DS
    s = MarketStore(tmp_path / "market")
    s.upsert_symbol(SymbolMeta(symbol=SYM, name="synthetic fixture", has_options=False))
    opens = [cal.session_bounds(d)[0] for d in cal.trading_days(date(2023, 12, 1), date(2025, 1, 31))]

    def put(shift: float) -> None:  # one bar a session is enough here: nothing is calculated on them
        o = np.full(len(opens), 100.0) + np.array([shift if t.date().isoformat() == "2024-07-01" else 0.0 for t in opens])
        s.write_minutes(SYM, pl.DataFrame({"ts": opens, "open": o, "high": o + 1, "low": o - 1, "close": o, "volume": np.full(len(opens), 5.0)}).with_columns(
            pl.col("ts").dt.convert_time_zone("UTC").dt.cast_time_unit("us")))
        s.rebuild_manifest(SYM)
        AF.clear()
    put(0.0)

    def old(first: str, last: str, outcome) -> dict:
        return {"kind": "study", "symbol": SYM, "engine_version": AF.current(), "created": "2098-01-01T00:00:00+00:00", "sessions": {"first": first, "last": last},
                "plan": {"kind": "study", "symbol": SYM, "measure": {"type": "frequency", "outcome": outcome}, "period": {"start": first, "end": last}}}
    whole, part, closes = old("2024-01-02", "2024-12-31", TOUCH["outcome"]), old("2024-02-01", "2024-12-31", TOUCH["outcome"]), old("2024-01-02", "2024-12-31", UP)
    closes["plan"]["measure"]["outcome"] = {"type": "compare", "left": "close", "op": ">", "right": {"type": "close", "day": -1}}
    assert all(AF.stale(r, s) is None for r in (whole, part, closes))
    monkeypatch.setattr(DS, "_now", lambda: "2099-01-01T00:00:00+00:00")
    put(3.0)
    assert AF.stale(whole, s)["reasons"] == [f"The one-minute prices of {SYM} for 2024 were stored again after this was calculated, and may not be the same."]
    assert AF.stale(whole, s)["level"] == "data"
    assert AF.stale(part, s) is None, "part of the year: which of its days changed is not known, so nothing is said"
    assert AF.stale(closes, s) is None, "it reads daily prices only"


# ----------------------------------------------------------------------------- the same mark wherever a result's figures are handed over (A1)
def _shown_from(monkeypatch, tk) -> None:
    """The library reads the test's own folder and store."""
    monkeypatch.setattr(L, "results_dir", lambda: tk.results.root)
    monkeypatch.setattr(L, "_market_store", lambda: tk.store)
    monkeypatch.setattr(L, "_db_entries", lambda: [])


def _two_backtests(tmp_path, monkeypatch):
    """Two confirmed backtests of the same sessions; the second has a stop and slippage and was stored by engine 7.2.2."""
    tk, _, first, plan = _backtest_kit(tmp_path)
    _shown_from(monkeypatch, tk)
    second = tk.call("run_backtest", {"plan": {**plan, "exits": {"time": "15:55", "stop_loss": {"percent": 90}}, "costs": {**plan["costs"], "slippage_percent": 1.0}}})
    assert second["status"] == "confirmed" and second["figures"]["trades"] == 6
    edit_record(tk, second["result_id"], engine_version="7.2.2")
    return tk, first, second["result_id"]


def test_a_comparison_and_the_trades_of_a_backtest_say_that_it_is_out_of_date(tmp_path, monkeypatch):
    tk, now, old = _two_backtests(tmp_path, monkeypatch)
    page = L.result_view(old)["stale"]
    assert page["level"] == "affected"
    items = {it["id"]: it for it in L.compare_view([now, old])["items"]}
    assert items[old]["stale"] == page and items[now]["stale"] is None
    got = tk.call("compare_results", {"result_ids": [now, old]})
    assert [r["stale"] for r in got["results"]] == [None, page] and got["stale_next"] == T.STALE_NEXT
    trades = tk.call("get_trades", {"result_id": old})
    assert trades["stale"] == page and trades["stale_next"] == T.STALE_NEXT and trades["total"] == 6
    assert tk.call("get_trade", {"result_id": old, "trade": 1})["stale"] == page
    current = tk.call("get_trades", {"result_id": now})
    assert "stale" not in current and "stale_next" not in current


def test_a_comparison_and_the_trades_of_a_futures_backtest_say_that_it_is_out_of_date(tmp_path):
    from tests.test_v13_futures_plan_tools import BT
    tk, put = _futures_kit(tmp_path)
    ids = [tk.call("run_backtest", {"plan": {**BT, "seed": s, "period": p}})["result_id"] for s, p in
           ((1, BT["period"]), (2, {"start": "2026-11-30", "end": "2026-12-03"}))]
    put(12)
    got = tk.call("compare_results", {"result_ids": ids})
    assert [i["result_id"] for i in got["items"]] == ids
    assert got["items"][0]["stale"]["level"] == "data" and got["items"][1]["stale"] is None and got["stale_next"] == T.STALE_NEXT
    assert tk.call("get_trades", {"result_id": ids[0]})["stale"]["level"] == "data"
    assert "stale" not in tk.call("get_trades", {"result_id": ids[1]})


def test_the_trades_of_an_older_run_say_what_its_own_page_says(tmp_path, kit):
    d = kit.runs_dir / "0123456789ab"
    d.mkdir(parents=True)
    run = older_run()
    run["meta"] = {"engine_version": "7.0.1"}
    (d / "result.json").write_text(json.dumps(run))
    (d / "trades.json").write_text(json.dumps([{"id": 1, "pnl": 5.0}]))
    got = kit.call("get_trades", {"result_id": "run:0123456789ab"})
    assert got["total"] == 1 and got["stale"] == AF.run_stale(run) and got["stale"]["reasons"]


def test_the_command_line_prints_one_line_that_says_a_result_is_out_of_date(tmp_path, monkeypatch):
    from strata.plan import __main__ as CLI
    tk, now, old = _two_backtests(tmp_path, monkeypatch)
    lines = CLI._lines(tk.call("get_result", {"result_id": old}))
    said = [x for x in lines if "out of date" in x.lower()]
    assert len(said) == 1 and "targets and stops" in said[0] and "figures" in said[0]
    assert not any("out of date" in x.lower() or "earlier engine" in x for x in CLI._lines(tk.call("get_result", {"result_id": now})))


def test_an_answer_that_hands_back_a_stored_result_says_when_the_result_its_days_come_from_is_out_of_date(kit):
    parent = kit.call("run_study", {"plan": closed(0, 49)})["result_id"]
    plan = {**closed(0, 49), "where": [{"type": "dates", "from_result": parent, "which": "hits"}]}
    first = kit.call("run_study", {"plan": plan})
    edit_record(kit, parent, data_changed_during_run=True)
    again = kit.call("run_study", {"plan": plan})
    assert again["result_id"] == first["result_id"] and again["reused"]
    assert again["stale"]["level"] == "affected" and parent in again["stale"]["reasons"][0]


# ----------------------------------------------------------------------------- the sessions of a study and the prices beside them (A3)
def test_rows_never_put_a_stored_outcome_beside_prices_that_contradict_it(kit):
    rid = kit.call("run_study", {"plan": {**PLAN, "period": {"start": DAYS[0].isoformat()}}})["result_id"]
    before = kit.call("get_rows", {"result_id": rid, "limit": 5})
    assert "read_now" not in before and "stale" not in before

    def true_to_its_values(got: dict) -> bool:  # worked out here from the values shown: the close against the open
        names = [c["what"] for c in got["columns"]]
        close, open_ = names.index(next(n for n in names if "close" in n)), names.index(next(n for n in names if "open" in n))
        return all((r["outcome"] == "yes") == (r["values"][close] > r["values"][open_]) for r in got["rows"])
    assert true_to_its_values(before)
    # sessions added after it: the same sessions, the same outcomes
    put_daily(kit.store, 70)
    more = kit.call("get_rows", {"result_id": rid, "limit": 5})
    assert more["rows"] == before["rows"] and more["stale"]["level"] == "data"
    # one of the five shown is corrected: refused, and the reason is said
    was = next(r["outcome"] for r in before["rows"] if r["date"] == DAYS[1].isoformat())
    change_day(kit.store, 1, **({"close": 99.0, "low": 98.5} if was == "yes" else {"close": 101.0, "high": 101.5}))
    got = kit.call("get_rows", {"result_id": rid, "limit": 5})
    assert got["error"]["kind"] == "data_changed" and "run its plan again" in got["error"]["message"].lower()
    assert "1 of the 5 sessions" in got["error"]["message"] and DAYS[1].isoformat() in got["error"]["message"] and "rows" not in got
    # a page without that session still answers, and says when its values were read
    other = kit.call("get_rows", {"result_id": rid, "offset": 10, "limit": 5})
    assert true_to_its_values(other) and "as it is now" in other["read_now"] and other["stale"]["level"] == "data"


def test_rows_of_an_older_result_without_marks_are_checked_by_calculating_again(kit):
    rid = kit.call("run_study", {"plan": closed(0, 49)})["result_id"]
    without_marks(kit, rid)
    put_daily(kit.store, 70)
    got = kit.call("get_rows", {"result_id": rid, "limit": 5})
    assert len(got["rows"]) == 5 and "as it is now" in got["read_now"]
    put_daily(kit.store, 70, up_when=lambda i: i % 3 == 0)  # every day the other way round
    got = kit.call("get_rows", {"result_id": rid, "limit": 5})
    assert got["error"]["kind"] == "data_changed" and "5 of the 5 sessions" in got["error"]["message"]


def test_rows_of_a_statistic_are_refused_when_the_stored_value_is_not_the_one_read_now(kit):
    rid = kit.call("run_study", {"plan": {**closed(0, 49), "measure": {"type": "statistics", "value": "day_change_percent"}}})["result_id"]
    change_day(kit.store, 3, close=104.0, high=104.5)
    assert kit.call("get_rows", {"result_id": rid, "limit": 10})["error"]["kind"] == "data_changed"
    assert len(kit.call("get_rows", {"result_id": rid, "offset": 10, "limit": 10})["rows"]) == 10


def test_rows_of_a_result_of_an_earlier_engine_are_checked_against_the_present_calculation(kit):
    rid = kit.call("run_study", {"plan": closed(0, 49)})["result_id"]
    rec = edit_record(kit, rid, engine_version="7.2.2")
    got = kit.call("get_rows", {"result_id": rid, "limit": 5})
    assert got["read_now"].startswith("What calculates this result changed since it was made.") and len(got["rows"]) == 5
    m = rec["_raw"]["first"]["measure"]  # an outcome the present calculation does not give: one hit filed as a miss
    m["hits"], m["misses"] = m["hits"][1:], sorted([*m["misses"], m["hits"][0]])
    edit_record(kit, rid, _raw=rec["_raw"])
    got = kit.call("get_rows", {"result_id": rid, "limit": 5})
    assert got["error"]["kind"] == "data_changed" and "it says no; now it is yes" in got["error"]["message"]


# ------------------------------------------------------------------------------------------------ a result is named by its plan
def stored_plan(p: dict) -> dict:
    """A plan as a record keeps it: checked, with its defaults written out."""
    from strata.plan import result as RS
    return RS.plan_json(T.PLAN.validate_python(p))


def named(p: dict) -> str:
    from strata.plan import words
    return words.title(stored_plan(p))


def option(strike: dict, *, right: str = "call", side: str = "buy", expires: dict | None = None, id: str = "a", n: int = 1) -> dict:
    return {"id": id, "right": right, "side": side, "strike": strike, "expiration": expires or {"days": 0}, "quantity": n}


def trade(*legs: dict, **more) -> dict:
    return {"kind": "backtest", "symbol": "SPY", "legs": list(legs), "entry": {"at": ["10:00"]}, "exits": {"time": "15:55"}, **more}


def ask(measure: dict | None = None, **more) -> dict:
    return {"kind": "study", "symbol": "SPY", "measure": measure or {"type": "frequency", "outcome": UP}, **more}


ATM = {"type": "atm"}
CHANGE = {"type": "statistics", "value": {"type": "change", "from": "prev_close", "to": "close"}}


def is_(left, op: str, right) -> dict:
    return {"type": "compare", "left": left, "op": op, "right": right}


def at(clock: str) -> dict:
    return {"type": "price", "at": {"clock": clock}}


@pytest.mark.parametrize("plan, title", [
    # a strike that is not at the money, and costs that are not the usual ones, tell two results of one rule apart
    (trade(option(ATM)), "SPY: Same-day ATM call, 10:00 to 15:55"),
    (trade(option({**ATM, "points": 5})), "SPY: Same-day call $5 above the money, 10:00 to 15:55"),
    (trade(option({**ATM, "strikes": -2}, right="put")), "SPY: Same-day put 2 strikes below the money, 10:00 to 15:55"),
    (trade(option({"type": "fixed", "strike": 500})), "SPY: Same-day 500 call, 10:00 to 15:55"),
    (trade(option({"type": "premium", "dollars": 1.25})), "SPY: Same-day call near $1.25, 10:00 to 15:55"),
    (trade(option({"type": "percent_otm", "percent": -1})), "SPY: Same-day 1% ITM call, 10:00 to 15:55"),
    (trade(option(ATM), costs={"commission_per_contract": 1, "slippage_percent": 0}), "SPY: Same-day ATM call, 10:00 to 15:55, commission $1.00, no slippage"),
    (trade(option(ATM), costs={"commission_per_contract": 0, "slippage_percent": 0}), "SPY: Same-day ATM call, 10:00 to 15:55, no costs"),
    (trade(option(ATM), costs={"slippage_percent": 0.125, "slippage_dollars": 0.05}), "SPY: Same-day ATM call, 10:00 to 15:55, slippage 0.125% + $0.05 a share"),
    # two options at one strike are a straddle, however the second strike is written; two strikes are a strangle
    (trade(option(ATM), option({"type": "from_leg", "leg": "a", "points": 0}, right="put", id="b")), "SPY: Same-day ATM straddle, 10:00 to 15:55"),
    (trade(option(ATM), option(ATM, right="put", id="b")), "SPY: Same-day ATM straddle, 10:00 to 15:55"),
    (trade(option({"type": "delta", "delta": 0.3}, side="sell"), option({"type": "from_leg", "leg": "a", "strikes": 0}, right="put", side="sell", id="b")),
     "SPY: Sold same-day 30-delta straddle, 10:00 to 15:55"),
    (trade(option({"type": "percent_otm", "percent": 1}), option({"type": "percent_otm", "percent": 1}, right="put", id="b")), "SPY: Same-day 1% OTM strangle, 10:00 to 15:55"),
    (trade(option({"type": "delta", "delta": 0.5}), option({"type": "delta", "delta": 0.5}, right="put", id="b")), "SPY: Same-day 50-delta strangle, 10:00 to 15:55"),
    # a spread says whether it is sold or bought: a call costs more the lower its strike, a put the higher
    (trade(option({"type": "delta", "delta": 0.2}, right="put", side="sell"), option({"type": "from_leg", "leg": "a", "points": -5}, right="put", id="b")),
     "SPY: Sold same-day 20-delta put spread $5 wide, 10:00 to 15:55"),
    (trade(option({"type": "delta", "delta": 0.2}, right="put"), option({"type": "from_leg", "leg": "a", "points": -5}, right="put", side="sell", id="b")),
     "SPY: Bought same-day 20-delta put spread $5 wide, 10:00 to 15:55"),
    (trade(option(ATM), option({"type": "from_leg", "leg": "a", "strikes": 3}, side="sell", id="b")), "SPY: Bought same-day ATM call spread 3 strikes wide, 10:00 to 15:55"),
    (trade(option({"type": "fixed", "strike": 505}, side="sell"), option({"type": "fixed", "strike": 510}, id="b")), "SPY: Sold same-day 505/510 call spread, 10:00 to 15:55"),
    (trade(option({"type": "delta", "delta": 0.3}, right="put", side="sell"), option({"type": "delta", "delta": 0.15}, right="put", id="b")),
     "SPY: Sold same-day 30/15-delta put spread, 10:00 to 15:55"),
    # a premium names no strike until the prices of the day are known, so nothing is claimed about which one is higher
    (trade(option({"type": "premium", "dollars": 1}), option(ATM, side="sell", id="b")), "SPY: Same-day call spread, 10:00 to 15:55"),
    # an opening candle says how long it is, so 5 and 15 minutes are two titles
    (trade(option(ATM), entry={"at": ["09:45"], "where": [is_(at("09:45"), ">", "open")]}), "SPY: Same-day ATM call, 09:45 to 15:55, after a green 15-minute candle"),
    # what is asked of a study comes first and short; its condition is always there
    (ask(CHANGE), "SPY: Average change from the previous close to the close"),
    (ask(CHANGE, where=[is_("open", "<", "prev_close")]), "SPY: Average change from the previous close to the close after a gap down"),
    (ask(CHANGE, where=[is_("prev_day_change_percent", "<=", -1)]), "SPY: Average change from the previous close to the close after a fall of 1% or more the day before"),
    (ask(where=[is_("day_change_percent", ">=", 1.5)]), "SPY: How often it closes above its open on days up 1.5% or more"),
    (ask(where=[is_("close", ">", "prev_close")]), "SPY: How often it closes above its open on up days"),
    (ask({"type": "frequency", "outcome": is_("next_close", ">", "close")}, where=[is_("day_change_percent", "<=", -1)]), "SPY: How often the next day is up after a fall of 1% or more"),
    (ask(where=[{"type": "weekday", "days": ["mon", "fri"]}, is_("gap_percent", ">", 0.5)]), "SPY: How often it closes above its open on Mondays and Fridays after a gap up of more than 0.5%"),
    (ask({"type": "frequency", "outcome": is_("close", "<", "prev_close")},
         groups=[{"label": "A", "where": [{"type": "weekday", "days": ["mon"]}]}, {"label": "Fridays", "where": [{"type": "weekday", "days": ["fri"]}]}]),
     "SPY: How often it closes below the day before, Mondays against Fridays"),
    (ask({"type": "rows", "columns": [{"label": "x", "value": "day_change_percent"}], "order": "first_column", "limit": 10}, where=[{"type": "weekday", "days": ["mon"]}]),
     "SPY: The 10 days with the smallest change from the previous close to the close, on Mondays"),
    (ask({"type": "race", "a": {"level": {"type": "level", "percent": 1, "base": "prev_close"}, "side": "at_or_above"}, "b": {"level": "prev_close", "side": "at_or_below"}, "from": "10:30"},
         where=[is_(at("10:30"), ">", "prev_close"), is_("gap_percent", ">", 0.5), {"type": "weekday", "days": ["tue"]}]),
     "SPY: Which comes first, 1% above the previous close or the previous close, from 10:30 to the close, under 3 conditions"),
])
def test_a_title_says_what_the_plan_does(plan, title):
    assert named(plan) == title and len(title) <= 118


def _guide_plans() -> list[dict]:
    from strata.futures import guide as FG
    from strata.futures import plan as FP
    from strata.futures import types as FT
    from strata.plan import guide as G
    futures = lambda o: FP.plan_json((FT.FuturesStudy if o["kind"] == "futures_study" else FT.FuturesBacktest).model_validate(o))  # noqa: E731
    out = []
    for text, read in ((G.guide("all"), stored_plan), (FG.GUIDE, futures)):
        i = 0
        while (i := text.find('{"kind"', i)) >= 0:
            try:
                o, n = json.JSONDecoder().raw_decode(text[i:])
            except ValueError:
                i += 1
                continue
            i += n
            try:
                out.append(read(o))
            except Exception:  # noqa: BLE001  (the guide shows two plans that are refused on purpose)
                continue
    return out


def test_no_title_loses_a_condition_or_runs_on():
    """Every example of both plan guides: at most 118 characters, and a plan with a condition is never named like the same plan
    without it, nor one with two conditions like the same plan with one of them."""
    from strata.plan import words
    plans = _guide_plans()
    assert len(plans) > 40
    seen = 0
    for p in plans:
        title = words.title(p)
        assert len(title) <= 118, title
        for path in (("where",), ("entry", "where"), ("weekdays",)):
            holder = p
            for key in path[:-1]:
                holder = holder.get(key) or {}
            conds = holder.get(path[-1]) or []
            for i in range(len(conds)):
                other = json.loads(json.dumps(p))
                h = other
                for key in path[:-1]:
                    h = h[key]
                h[path[-1]].pop(i)
                assert words.title(other) != title, (title, conds[i])
                seen += 1
        for j, pos in enumerate(p.get("positions") or []):
            if pos.get("when"):
                other = json.loads(json.dumps(p))
                other["positions"][j]["when"] = []
                assert words.title(other) != title, title
                seen += 1
    assert seen > 25


def test_a_long_condition_is_counted_and_never_cut():
    """The condition does not fit: the title says that there is one. The thing that was measured may be cut, where it can be seen."""
    from strata.plan import words
    long = is_({"type": "math", "op": "subtract", "of": ["high", {"type": "math", "op": "multiply", "of": ["low", 1.0123]}]}, ">",
               {"type": "rolling", "stat": "std", "value": {"type": "math", "op": "subtract", "of": ["close", "open"]}, "sessions": 33, "ending_day": -1})
    assert named(ask(where=[long])).endswith("on some days")
    two = named(ask({"type": "frequency", "outcome": {"type": "all", "of": [long, UP]}}, where=[long, long]))
    assert len(two) <= 118 and two.endswith("under 2 conditions") and "\u2026" in two
    assert words.title({"kind": "study", "symbol": "SPY", "where": [{"type": "no such thing"}], "measure": {"type": "frequency", "outcome": UP}}).endswith("on some days")


FUTURES = {"kind": "futures_backtest", "symbol": "NQ", "bar_minutes": 5, "entry": {"type": "at_time", "at": "09:30"}, "direction": "long",
           "exits": {"stop": 20, "targets": [{"distance": 40}], "flat_at": "16:00"}, "size": {"contracts": 1}}


@pytest.mark.parametrize("more, title", [
    ({}, "NQ: Buy at 09:30, +40 points / \u221220 points, flat by 16:00"),
    ({"weekdays": ["mon", "wed"]}, "NQ: Buy at 09:30, +40 points / \u221220 points, flat by 16:00, on Mondays and Wednesdays"),
    ({"costs": {"commission_per_side": 2.5, "slippage_ticks": 0}}, "NQ: Buy at 09:30, +40 points / \u221220 points, flat by 16:00, commission $2.50 a side, no slippage"),
    ({"entry": {"type": "on_break", "of": "asia", "side": "high", "watch": {"session": "london", "end": "09:30"}}, "direction": "follow"},
     "NQ: Follow a move beyond the Asia high in London until 09:30, +40 points / \u221220 points, flat by 16:00"),
    ({"entry": {"type": "on_break", "of": {"start": "09:30", "end": "10:00"}, "side": "either", "watch": {"start": "10:00", "end": "15:00"}}, "direction": "follow"},
     "NQ: Follow a break of the 09:30 to 10:00 range from 10:00 to 15:00, +40 points / \u221220 points, flat by 16:00"),
    ({"entry": {"type": "on_move", "move": 100, "within_minutes": 30, "window": "rth"}, "direction": "fade", "exits": {"stop": {"atr": 1.5}, "trail": {"distance": 1}}},
     "NQ: Fade a move of 100 points within 30 min in regular hours, \u22121.5 ATR, trailing 1 point"),
])
def test_a_futures_title_says_when_it_trades_how_it_ends_and_its_own_costs(more, title):
    from strata.futures import plan as FP
    from strata.futures import types as FT
    from strata.plan import words
    assert words.title(FP.plan_json(FT.FuturesBacktest.model_validate({**FUTURES, **more}))) == title


def test_the_label_of_a_group_names_it_only_when_the_plan_cannot():
    """A label can be left behind when its group is changed: the condition itself comes first."""
    g = [{"label": "Mondays", "where": [{"type": "weekday", "days": ["tue"]}]}, {"label": "Gaps up", "where": [is_("gap_percent", ">", 0)]}]
    assert named(ask(groups=g)) == "SPY: How often it closes above its open, Tuesdays against days with a gap up"


def test_the_label_of_a_position_names_it_only_when_its_condition_cannot_be_read():
    """"Call on some days or put on some days" would tell nobody which is which."""
    from strata.plan import words
    pos = [{"label": label, "legs": [option(ATM, right=right)], "when": [is_(at("10:00"), op, "open")]}
           for label, right, op in (("Call after a strong open", "call", "<"), ("Put after a weak open", "put", ">"))]
    p = stored_plan({**{k: v for k, v in trade().items() if k != "legs"}, "positions": pos})
    assert words.title(p) == "SPY: Same-day ATM call after a red 30-minute candle, put after a green one, 10:00 to 15:55"  # the labels were left behind
    for x in p["positions"]:
        x["when"] = [{"type": "a kind of an older version"}]
    assert words.title(p) == "SPY: Call after a strong open or put after a weak open, 10:00 to 15:55"
    p["positions"][1]["label"] = "Position B"  # says nothing
    assert words.title(p) == "SPY: Same-day ATM call on some days or ATM put on some days, 10:00 to 15:55"


# ---- the question is kept as it was typed, and what a page changed is kept beside it
ASKED = "Buy a call at ten, no commission and no slippage"


def page(monkeypatch, tk):
    """The plan routes over one toolkit, without the rest of the application."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from strata.api import plan_api
    monkeypatch.setattr(plan_api, "_kit", lambda: tk)
    app = FastAPI()
    app.include_router(plan_api.router)
    return TestClient(app)


def run_from(web, plan: dict, question: str = ASKED, **more) -> str:
    r = web.post("/api/plan/run", json={"plan": plan, "question": question, **more})
    assert r.status_code == 200, r.text[:300]
    return r.json()["result_id"]


def at_costs(plan: dict, commission: float) -> dict:
    return {**plan, "costs": {"commission_per_contract": commission, "slippage_percent": 0}}


@pytest.fixture
def changed_twice(tmp_path, monkeypatch):
    """One rule asked for without costs, then changed on its page to 65 cents and then to a dollar a contract."""
    tk, _, _, plan = _backtest_kit(tmp_path)
    plan = {**plan, "period": {"start": "2024-03-25", "end": "2024-04-01"}}  # not the kit's own result, which nobody asked for
    tk.origin = {"via": "website", "conversation": None}
    _shown_from(monkeypatch, tk)
    web = page(monkeypatch, tk)
    one = run_from(web, at_costs(plan, 0))
    two = run_from(web, at_costs(plan, 0.65), run_again_from=one, changes=["commission per contract ($): 0 \u2192 0.65"])
    three = run_from(web, at_costs(plan, 1), run_again_from=two, changes=["commission per contract ($): 0.65 \u2192 1"])
    assert len({one, two, three}) == 3
    return tk, web, plan, one, two, three


def test_a_plan_changed_twice_is_named_by_what_it_does_wherever_it_is_named(changed_twice):
    tk, _, _, one, _, three = changed_twice
    names = {
        "entry": next(e for e in L.entries()["entries"] if e["ref"] == f"result:{three}")["title"],
        "page": L.result_view(three)["title"],
        "card": L.card_of(L.record(three))["title"],
        "comparison": next(i for i in L.compare_view([one, three])["items"] if i["id"] == three)["title"],
        "list of research": next(i for i in tk.call("list_research", {"kind": "result"})["items"] if i["ref"] == f"result:{three}")["title"],
        "comparison given to the assistant": next(i for i in tk.call("compare_results", {"result_ids": [one, three]})["comparison"]["results"] if i["result_id"] == three)["label"],
        "a result given to the assistant": tk.call("get_result", {"result_id": three})["title"],
    }
    for where, name in names.items():
        assert name == "SPY: Same-day ATM call, 10:00 to 15:55, commission $1.00, no slippage", (where, name)


def test_the_question_stays_as_typed_and_what_was_changed_stands_beside_it(changed_twice):
    tk, _, _, one, two, three = changed_twice
    last = ["commission per contract ($): 0.65 \u2192 1"]
    entries = {e["ref"][7:]: e for e in L.entries()["entries"]}
    for rid, changes in ((one, []), (two, ["commission per contract ($): 0 \u2192 0.65"]), (three, last)):
        assert (entries[rid]["question"], entries[rid]["changes"]) == (ASKED, changes)
        view = L.result_view(rid)
        assert (view["question"], view["changes"]) == (ASKED, changes)
    assert L.record(three)["origin"]["changes"] == last and "changes" not in L.record(one)["origin"]
    listed = next(i for i in tk.call("list_research", {"kind": "result"})["items"] if i["ref"] == f"result:{three}")
    assert listed["question"] == ASKED
    for words in ("no commission", "atm call", "commission $1.00"):  # what was asked, and what the plan is called
        assert f"result:{three}" in [i["ref"] for i in tk.call("list_research", {"kind": "result", "search": words})["items"]], words
    assert tk.call("list_research", {"kind": "result", "search": "commission $1.00"})["total"] == 1


def test_what_was_changed_is_a_short_list_of_short_texts_and_needs_the_result_it_was_changed_from(changed_twice):
    tk, web, plan, one, _, _ = changed_twice
    many = [f"  change   {i} " + "x" * 400 for i in range(40)]
    rid = run_from(web, at_costs(plan, 2), run_again_from=one, changes=["", "   ", *many])
    kept = L.record(rid)["origin"]["changes"]
    assert len(kept) == 12 and all(len(x) <= 160 for x in kept) and kept[0].startswith("change 0 xxx")
    alone = run_from(web, at_costs(plan, 3), changes=["commission per contract ($): 1 \u2192 3"])
    assert "changes" not in L.record(alone)["origin"] and L.result_view(alone)["changes"] == []
    assert web.post("/api/plan/run", json={"plan": plan, "run_again_from": one, "changes": "not a list"}).status_code == 422


def test_a_change_that_leads_to_a_stored_result_is_noted_beside_it(changed_twice):
    _, web, plan, one, _, three = changed_twice
    back = run_from(web, at_costs(plan, 0), question="And without costs again?", run_again_from=three, changes=["commission per contract ($): 1 \u2192 0"])
    assert back == one
    asked = L.result_view(one)["asked_again"][-1]
    assert asked["question"] == "And without costs again?" and asked["changes"] == ["commission per contract ($): 1 \u2192 0"]
    assert L.result_view(one)["changes"] == [], "the stored result itself was not changed from anything"


def test_the_changes_a_page_once_wrote_behind_the_question_are_read_as_changes(changed_twice):
    """Until V14 the page kept "(changed: ...)" in the question, once for every change in a row."""
    tk, _, _, _, two, three = changed_twice
    rec = L.record(three)
    origin = {k: v for k, v in rec["origin"].items() if k != "changes"}
    long = f"{ASKED} (changed: commission per contract ($): 0 \u2192 0.65) (changed: commission per contract ($): 0.65 \u2192 1; symbol: QQQ \u2192 SPY)"
    edit_record(tk, three, question=long, origin=origin)
    head = tk.results.root / f"{three}.head.json"
    head.write_text(json.dumps({**json.loads(head.read_text()), "question": long, "origin": origin}))
    L.clear_cache()
    both = ["commission per contract ($): 0.65 \u2192 1", "symbol: QQQ \u2192 SPY"]
    entry = next(e for e in L.entries()["entries"] if e["ref"] == f"result:{three}")
    assert (entry["question"], entry["changes"]) == (ASKED, both)
    assert (L.result_view(three)["question"], L.result_view(three)["changes"]) == (ASKED, both)
    # typed by a person, about nothing that was run again, it is their own words
    edit_record(tk, two, question="Why (changed: the plan)", origin={k: v for k, v in rec["origin"].items() if k not in ("changes", "run_again_from")})
    assert L.result_view(two)["question"] == "Why (changed: the plan)"


def test_fetching_what_a_result_is_missing_is_named_by_the_plan(tmp_path, monkeypatch):
    from strata.api import plan_api
    rec = {"result_id": "0123456789ab", "question": ASKED, "plan": stored_plan(trade(option(ATM)))}
    started = []
    standing = {"symbol": "SPY", "pairs_needed": 12, "pairs_missing": 12, "trades_affected": 3, "sessions": 2, "contracts": 6, "first": "2024-03-25", "last": "2024-03-26",
                "missing": [], "stored_since": False, "run_again_as": None}
    monkeypatch.setattr(plan_api, "_fill_state", lambda rid: (rec, standing, {"possible": True}))
    monkeypatch.setattr(plan_api, "_fill_body", lambda *a: {"what": ""})
    monkeypatch.setattr(plan_api, "_launch_fill", lambda rid, title: started.append(title) or "job")
    plan_api.plan_result_fill("0123456789ab")
    standing["stored_since"] = True
    plan_api.plan_result_fill("0123456789ab")
    assert started == ["Fetch 12 missing contract-days, then run again: SPY: Same-day ATM call, 10:00 to 15:55", "Run again with the prices it was missing: SPY: Same-day ATM call, 10:00 to 15:55"]


# ----------------------------------------------------------------------------- one plan calculated more than once (A8), and the version that says so
def test_the_history_of_the_version_starts_with_the_present_one_and_every_correction_names_a_version_in_it():
    import re

    from strata import config
    versions = re.findall(r"^# (\d+\.\d+\.\d+): ", Path(config.__file__).read_text(), re.M)
    number = lambda v: tuple(int(x) for x in v.split("."))  # noqa: E731
    assert versions[0] == config.ENGINE_VERSION == "7.4.0" and versions == sorted(versions, key=number, reverse=True)
    assert {f.fixed_in for f in AF.FIXES} <= set(versions)


def stored_at(tk, rid: str, created: str, **more) -> None:
    """The stored record and its listing entry as if they had been made at that time (the test's own folder only)."""
    edit_record(tk, rid, created=created, **more)
    head = tk.results.root / f"{rid}.head.json"
    head.write_text(json.dumps({**json.loads(head.read_text()), "created": created, **{k: v for k, v in more.items() if k in ("status", "engine_version")}}))
    L.clear_cache()


def newer_of(rid: str) -> dict | None:
    entry = next(e for e in L.entries(kind="result")["entries"] if e["ref"] == f"result:{rid}")
    assert L.result_view(rid)["newer"] == entry["newer"], "the list and the page say the same"
    return entry["newer"]


def test_the_older_result_of_a_plan_calculated_again_names_the_newer_one(kit, monkeypatch):
    old = kit.call("run_study", {"plan": closed(0, 49)})["result_id"]
    other = kit.call("run_study", {"plan": closed(0, 48)})["result_id"]
    assert newer_of(old) is None and newer_of(other) is None
    monkeypatch.setattr(T, "_CODE_AT_IMPORT", "another-code")  # what a change of the calculation's sources does
    new = kit.call("run_study", {"plan": {**closed(0, 49), "assumptions": ["No period was given."]}})["result_id"]
    assert new != old
    stored_at(kit, old, "2026-12-01T15:00:00+00:00")
    stored_at(kit, new, "2026-12-03T15:00:00+00:00")
    got = newer_of(old)
    assert (got["id"], got["href"], got["created"], got["status"]) == (new, f"/r/{new}", "2026-12-03T15:00:00+00:00", "confirmed")
    assert got["text"] == "The same plan was calculated again on 3 Dec 2026, after the code that calculates it had changed."
    assert newer_of(new) is None and newer_of(other) is None


def test_what_differs_between_two_results_of_one_plan_is_said(kit):
    old = kit.call("run_study", {"plan": PLAN})["result_id"]
    put_daily(kit.store, 70)
    new = kit.call("run_study", {"plan": PLAN})["result_id"]
    assert new != old
    stored_at(kit, old, "2026-12-01T15:00:00+00:00")
    stored_at(kit, new, "2026-12-03T15:00:00+00:00")
    assert newer_of(old)["text"] == "The same plan was calculated again on 3 Dec 2026, on the data stored by then."
    stored_at(kit, old, "2026-12-01T15:00:00+00:00", engine_version="7.2.4")
    assert newer_of(old)["text"] == f"The same plan was calculated again on 3 Dec 2026, by version {AF.current()} of the calculation and on the data stored by then."
    stored_at(kit, new, "2026-12-03T15:00:00+00:00", status="withheld")
    got = newer_of(old)
    assert got["status"] == "withheld" and got["text"].endswith("by then. That result is withheld.")


def test_of_three_results_of_one_plan_both_older_ones_name_the_newest(kit, monkeypatch):
    ids = []
    for i, code in enumerate(("one", "two", "three")):
        monkeypatch.setattr(T, "_CODE_AT_IMPORT", code)
        ids.append(kit.call("run_study", {"plan": closed(0, 49)})["result_id"])
        stored_at(kit, ids[-1], f"2026-12-0{i + 1}T15:00:00+00:00")
    assert len(set(ids)) == 3
    assert [newer_of(i) and newer_of(i)["id"] for i in ids] == [ids[2], ids[2], None]


def test_an_older_futures_result_names_the_newer_one_of_its_plan(tmp_path, monkeypatch):
    tk, put = _futures_kit(tmp_path)
    _shown_from(monkeypatch, tk)
    from tests.test_v13_futures_plan_tools import ST
    old = tk.call("run_study", {"plan": ST})["result_id"]
    put(12)
    new = tk.call("run_study", {"plan": ST})["result_id"]
    assert new != old
    stored_at(tk, old, "2026-12-08T15:00:00+00:00")
    stored_at(tk, new, "2026-12-15T15:00:00+00:00")
    assert newer_of(old)["id"] == new and newer_of(new) is None


# ---- the range of an outcome that spans several sessions (E2-7, account A9)
def test_the_range_from_blocks_of_weeks_has_the_spread_the_average_really_has():
    """Every session's value is the sum of the next `span` daily moves, so the true spread of their average is known exactly. The
    expected squared standard error is worked out from the function itself: it is a quadratic form of the values, so its expectation is the
    sum of what it gives for each principal part of them."""
    from scipy.stats import t as student

    from strata.plan import stats as PS
    for span, weeks, blocks in ((2, 2, 30), (5, 3, 30), (10, 6, 20)):
        assert PS.block_weeks(span) == weeks
        n = 5 * weeks * blocks
        days, d = [], date(2000, 1, 3)
        while len(days) < n:
            days += [d.isoformat()] if d.weekday() < 5 else []
            d += timedelta(days=1)
        lag = np.abs(np.subtract.outer(np.arange(n), np.arange(n)))
        shared = np.maximum(span - lag, 0).astype(float)  # the moves two sessions' outcomes have in common, each of variance 1
        true = shared.sum() / n ** 2
        size, part = np.linalg.eigh(shared)
        expected = 0.0
        for k in range(n):
            if size[k] > 1e-9:
                r = PS.block_mean_interval([float(x) for x in part[:, k]], days, span)
                assert r["blocks"] == blocks
                if r["low"] is not None:
                    expected += size[k] * ((r["high"] - r["low"]) / 2 / student.ppf(0.975, blocks - 1)) ** 2
        assert expected / true == pytest.approx(1.0, abs=0.01), (span, expected / true)


LATER = {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 5}, "op": ">", "right": "close"}}
RANGE_SAID = ("Its 95% range is 3 to 6% too narrow: an outcome that spans several sessions is shared by the weeks next to each other, and that part was "
              "left out. Its counts and averages do not change.")


def test_a_stored_range_from_blocks_of_weeks_is_told_that_it_was_too_narrow(tmp_path):
    s = MarketStore(tmp_path / "market")
    s.upsert_symbol(SymbolMeta(symbol=SYM, name="synthetic fixture", has_options=False))
    many = [d for d in (date(2022, 1, 3) + timedelta(days=i) for i in range(560)) if cal.is_trading_day(d)]
    rng = np.random.default_rng(4)
    c = 100 + np.cumsum(rng.standard_normal(len(many)) * 0.3)
    o = np.r_[100.0, c[:-1]]
    s.write_daily(SYM, pl.DataFrame({"date": many, "open": o, "high": np.maximum(o, c) + 0.1, "low": np.minimum(o, c) - 0.1, "close": c, "volume": np.full(len(many), 1e6)}), provider="import")
    s.rebuild_manifest(SYM)
    tk = T.Toolkit(store=s, results=tmp_path / "plan_results", runner=Inline(s.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    five = tk.call("run_study", {"plan": {**PLAN, "measure": LATER}})
    one = tk.call("run_study", {"plan": PLAN})
    few = tk.call("run_study", {"plan": {**PLAN, "measure": LATER, "period": {"start": many[0].isoformat(), "end": many[60].isoformat()}}})
    held = {k: json.dumps(tk.results.load(v["result_id"])["figures"]) for k, v in (("five", five), ("one", one), ("few", few))}
    assert "interval_method" in held["five"] and "interval_method" not in held["one"] and "interval_method" not in held["few"], "the last has too few weeks for a range"
    assert all(stale_now(tk, x["result_id"]) is None for x in (five, one, few))
    for x in (five, one, few):
        edit_record(tk, x["result_id"], engine_version="7.2.4")
    got = stale_now(tk, five["result_id"])
    assert got["level"] == "affected" and RANGE_SAID in got["reasons"]
    for x in (one, few):
        assert stale_now(tk, x["result_id"])["level"] == "older" and RANGE_SAID not in stale_now(tk, x["result_id"])["reasons"]


# ----------------------------------------------------------------------------- a futures plan changed on its page (A15)
def test_a_futures_plan_changed_on_its_page_is_linked_to_the_result_it_came_from(tmp_path, monkeypatch):
    from tests.test_v13_futures_plan_tools import BT, ST
    tk, _ = _futures_kit(tmp_path)
    _shown_from(monkeypatch, tk)
    web = page(monkeypatch, tk)
    for plan, changed in ((ST, {**ST, "measure": {**ST["measure"], "target": 40}}), (BT, {**BT, "exits": {**BT["exits"], "stop": 30}})):
        said = ["a level (points): 50 \u2192 40"]
        first = run_from(web, plan, "How often does it get there first?")
        kept = L.record(first)
        second = run_from(web, changed, "How often does it get there first?", run_again_from=first, changes=said)
        assert second != first
        origin = L.record(second)["origin"]
        assert (origin["run_again_from"], origin["changes"], origin["by"]) == (first, said, "page")
        assert L.result_view(second)["neighbours"]["run_again_from"]["ref"] == f"result:{first}" and L.result_view(second)["changes"] == said
        assert [e["ref"] for e in L.result_view(first)["neighbours"]["run_again_as"]] == [f"result:{second}"]
        assert L.record(first) == kept, "the result it came from is not changed"
        # the same change once more gives the stored result, and notes beside it where it was asked from
        r = web.post("/api/plan/run", json={"plan": changed, "question": "Again?", "run_again_from": first, "changes": said}).json()
        assert r["result_id"] == second and r["reused"] is True and "not_linked" not in r
        assert L.result_view(second)["asked_again"][-1]["changes"] == said


def test_a_run_that_could_not_be_linked_says_why(tmp_path, monkeypatch, kit):
    from tests.test_v13_futures_plan_tools import ST
    futures, _ = _futures_kit(tmp_path / "futures")
    of_study = kit.call("run_study", {"plan": PLAN})["result_id"]
    of_futures = futures.call("run_study", {"plan": ST})["result_id"]
    for other, home, rid in ((futures, kit, of_study), (kit, futures, of_futures)):  # each kit holds the other's result too
        rec = home.results.load(rid)
        other.results.create(rid, rec, {"result_id": rid, "kind": rec["kind"], **({"asset_class": rec["asset_class"]} if rec.get("asset_class") else {})})
    for tk, plan, source, why in ((futures, ST, of_study, "that stored result is a study, not a futures study"),
                                  (kit, PLAN, of_futures, "that stored result is a futures study, not a study"),
                                  (futures, ST, "abcdefabcdef", "no stored result has that id"),
                                  (kit, PLAN, "not an id", "no stored result has that id")):
        web = page(monkeypatch, tk)
        r = web.post("/api/plan/run", json={"plan": {**plan, "assumptions": [source]}, "question": "q", "run_again_from": source, "changes": ["x"]})
        assert r.status_code == 200 and why in r.json()["not_linked"], (why, r.text[:300])
        origin = tk.results.load(r.json()["result_id"])["origin"]
        assert "run_again_from" not in origin and "changes" not in origin


def test_a_link_stored_between_a_futures_study_and_a_study_is_not_drawn(tmp_path, monkeypatch, kit):
    from tests.test_v13_futures_plan_tools import ST
    futures, _ = _futures_kit(tmp_path / "futures")
    of_study = kit.call("run_study", {"plan": PLAN})["result_id"]
    rec = futures.results.load(futures.call("run_study", {"plan": ST})["result_id"])
    rid = rec["result_id"]
    origin = {**rec["origin"], "run_again_from": of_study}
    kit.results.create(rid, {**rec, "origin": origin}, {"result_id": rid, "kind": rec["kind"], "asset_class": "future", "created": rec["created"], "status": "confirmed", "origin": origin})
    L.clear_cache()
    assert L.result_view(rid)["neighbours"]["run_again_from"] is None and L.result_view(of_study)["neighbours"]["run_again_as"] == []


# ---- what is being calculated: workers, twins, stops and the code that calculates (A16, A17, A19, A20)
def within(seconds: float, true) -> bool:
    until = time.monotonic() + seconds
    while not true():
        if time.monotonic() > until:
            return False
        time.sleep(0.02)
    return True


class Gate:
    """A runner that counts the calculations it is asked for and holds each one until it is let go. As the pool does, it ends the
    calculation when a stop is asked for. `after`: what happens in the world once a calculation has read its data."""

    def __init__(self, root, after=None):
        self.inner, self.after, self.calls = Inline(root), after, []
        self.started, self.go = threading.Event(), threading.Event()

    def run(self, name, payload, seconds):
        self.calls.append(name)
        self.started.set()
        while not self.go.wait(0.02):
            if work.current().stopping():
                raise worker.JobError("stopped", worker.STOPPED)
        out = self.inner.run(name, payload, seconds)
        if self.after:
            then, self.after = self.after, None
            then()
        return out


@contextlib.contextmanager
def at_once(gate: Gate):
    """Requests made at the same time; the gate is opened in any case at the end, so that nothing waits for ever."""
    with ThreadPoolExecutor(3) as ex:
        try:
            yield lambda tk, name, **args: ex.submit(tk.call, name, args)
        finally:
            gate.go.set()


def beside(tk) -> T.Toolkit:
    """The toolkit of another process (Claude Code's tool server) on the same folders."""
    root = tk.results.root.parent
    return T.Toolkit(store=MarketStore(tk.store.root), results=tk.results.root, runner=tk.runner, db_path=root / "app.db", runs_dir=root / "results",
                     origin={"via": "mcp", "conversation": "aaaaaaaaaaaa"})


def listed(tk) -> list[dict]:
    return work.listing(tk.results.root.parent)


def waiting(tk) -> dict | None:
    return next((w for w in listed(tk) if w["status"] == "running" and w["now"].startswith("Waiting")), None)


def stored_ids(tk) -> set[str]:
    return {p.stem for p in tk.results.root.glob("*.json") if not p.name.endswith(".head.json")}


def test_the_same_plan_asked_twice_at_one_moment_is_calculated_once(kit):
    gate = kit.runner = Gate(kit.store.root)
    other = beside(kit)
    with at_once(gate) as ask_now:
        one = ask_now(kit, "run_study", plan=PLAN, question="from a page")
        assert gate.started.wait(10)
        two = ask_now(other, "run_study", plan=PLAN, question="from the assistant")
        assert within(5, lambda: waiting(kit)), "the second request says that it waits for the same calculation"
        gate.go.set()
        one, two = one.result(20), two.result(20)
    assert gate.calls == ["study"] and len(stored_ids(kit)) == 1
    assert one["result_id"] == two["result_id"] and one["figures"] == two["figures"] and one["status"] == "confirmed"
    assert "reused" not in one and "reused" in two
    assert [n["question"] for n in kit.results.asked_again(one["result_id"])] == ["from the assistant"]
    assert not list((kit.results.root.parent / "work").glob("run-*")), "nothing is left behind"


def test_a_different_plan_does_not_wait(kit):
    gate = kit.runner = Gate(kit.store.root)
    with at_once(gate) as ask_now:
        one, two = ask_now(kit, "run_study", plan=PLAN), ask_now(kit, "run_study", plan=closed(0, 40))
        assert within(10, lambda: len(gate.calls) == 2)
        gate.go.set()
        assert one.result(20)["result_id"] != two.result(20)["result_id"]


def test_stopping_the_run_that_calculates_leaves_the_identical_one_to_calculate_for_itself(kit):
    gate = kit.runner = Gate(kit.store.root)
    with at_once(gate) as ask_now:
        one = ask_now(kit, "run_study", plan=PLAN)
        assert gate.started.wait(10)
        first = listed(kit)[0]["id"]
        two = ask_now(beside(kit), "run_study", plan=PLAN)
        assert within(5, lambda: waiting(kit))
        assert work.stop(first, kit.results.root.parent)
        assert one.result(5)["error"]["kind"] == "stopped" and not stored_ids(kit)
        assert within(5, lambda: len(gate.calls) == 2), "the other one takes its turn"
        gate.go.set()
        got = two.result(20)
    assert got["status"] == "confirmed" and "reused" not in got and stored_ids(kit) == {got["result_id"]}


def test_stopping_the_run_that_waits_ends_only_its_waiting(kit):
    gate = kit.runner = Gate(kit.store.root)
    with at_once(gate) as ask_now:
        one = ask_now(kit, "run_study", plan=PLAN)
        assert gate.started.wait(10)
        two = ask_now(beside(kit), "run_study", plan=PLAN)
        assert within(5, lambda: waiting(kit))
        asked = time.monotonic()
        assert work.stop(waiting(kit)["id"], kit.results.root.parent)
        got = two.result(5)
        assert got["error"]["kind"] == "stopped" and time.monotonic() - asked < 1
        assert "goes on" in got["error"]["message"], "what it waited for was not stopped"
        gate.go.set()
        assert one.result(20)["status"] == "confirmed"
    assert gate.calls == ["study"]


def test_a_run_that_waits_for_a_process_that_was_killed_takes_its_turn(kit):
    gate = kit.runner = Gate(kit.store.root)
    root = kit.results.root.parent
    with at_once(gate) as ask_now:
        one = ask_now(kit, "run_study", plan=PLAN)
        assert gate.started.wait(10)
        [held] = (root / "work").glob("run-*")
        work.stop(listed(kit)[0]["id"], root)
        assert one.result(5)["error"]["kind"] == "stopped" and not held.exists()
        code = "import fcntl, sys, time; f = open(sys.argv[1], 'a+'); fcntl.flock(f, fcntl.LOCK_EX); print('held', flush=True); time.sleep(60)"
        p = subprocess.Popen([sys.executable, "-c", code, str(held)], stdout=subprocess.PIPE, text=True)
        try:
            assert p.stdout.readline().strip() == "held"
            two = ask_now(kit, "run_study", plan=PLAN)
            assert within(5, lambda: waiting(kit)) and len(gate.calls) == 1
            gate.go.set()
            p.kill()
            p.wait()
            assert two.result(20)["status"] == "confirmed" and len(gate.calls) == 2
        finally:
            if p.poll() is None:
                p.kill()


def test_data_stored_while_two_identical_runs_are_under_way_gives_both_the_result_on_the_new_data(kit):
    gate = kit.runner = Gate(kit.store.root, after=lambda: put_daily(kit.store, 61))
    with at_once(gate) as ask_now:
        one = ask_now(kit, "run_study", plan=PLAN)
        assert gate.started.wait(10)
        two = ask_now(beside(kit), "run_study", plan=PLAN)
        assert within(5, lambda: waiting(kit))
        gate.go.set()
        one, two = one.result(20), two.result(20)
    assert gate.calls == ["study", "study"], "the first is calculated again on the new data; the second is not calculated at all"
    assert one["result_id"] == two["result_id"] and two["reused"] and one["figures"]["measure"]["n"] == 61


def test_the_same_futures_plan_asked_twice_at_one_moment_is_calculated_once(tmp_path):
    from tests.test_v13_futures_plan_tools import ST
    tk, put = _futures_kit(tmp_path)
    gate = tk.runner = Gate(tk.store.root)
    with at_once(gate) as ask_now:
        one = ask_now(tk, "run_study", plan=ST)
        assert gate.started.wait(10)
        two = ask_now(beside(tk), "run_study", plan=ST)
        assert within(5, lambda: waiting(tk))
        gate.go.set()
        one, two = one.result(20), two.result(20)
    assert gate.calls == ["futures_study"] and one["result_id"] == two["result_id"]
    assert "reused" not in one and "reused" in two
    # bars stored after the first one read them: it is calculated again on the bars as they are now, and the second is given that result
    gate = tk.runner = Gate(tk.store.root, after=lambda: put(8))
    later = {**ST, "bar_minutes": 10}
    with at_once(gate) as ask_now:
        one = ask_now(tk, "run_study", plan=later)
        assert gate.started.wait(10)
        two = ask_now(beside(tk), "run_study", plan=later)
        assert within(5, lambda: waiting(tk))
        gate.go.set()
        one, two = one.result(20), two.result(20)
    assert len(gate.calls) == 2 and one["result_id"] == two["result_id"] and "reused" in two
    assert tk.results.load(one["result_id"])["period"]["last"] == "2026-12-07", "Sunday evening's bars were stored while it was calculated"


def test_a_folder_that_is_a_record_of_its_own_gets_no_locks(kit, tmp_path):
    """The lab's options backtests are kept in its own folder, a sealed record: nothing else may be written into it."""
    lab = T.Toolkit(store=kit.store, results=tmp_path / "lab" / "plan_results", runner=kit.runner, listed=False)
    assert lab.call("run_study", {"plan": PLAN})["status"] == "confirmed"
    assert [p.name for p in (tmp_path / "lab").iterdir()] == ["plan_results"]


SERVER = """
import threading, time
from strata.plan.worker import Pool
if __name__ == "__main__":
    pool = Pool(None, workers=1, memory_mb=0)
    pool.run("sleep", {"seconds": 0}, seconds=60)
    threading.Thread(target=lambda: pool.run("sleep", {"seconds": 30}, seconds=60), daemon=True).start()
    time.sleep(0.5)
    print(pool._procs[0][0].pid, flush=True)
    time.sleep(60)
"""


def test_a_worker_ends_when_the_server_that_started_it_is_gone(tmp_path):
    from strata.api.jobs import _alive
    script = tmp_path / "server.py"
    script.write_text(SERVER)
    env = {**os.environ, "STRATA_PLAN_TEST_JOBS": "1", "PYTHONPATH": str(Path(T.__file__).parents[2]), "STRATA_DATA_DIR": str(tmp_path / "data")}
    server = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, text=True, env=env)
    pid = int(server.stdout.readline())
    try:
        assert _alive(pid)
        server.kill()  # a crash, or Force Quit: it cannot stop its workers any more
        server.wait()
        assert within(3, lambda: not _alive(pid)), "the worker goes on calculating for nobody"
    finally:
        if _alive(pid):
            os.kill(pid, signal.SIGKILL)
        if server.poll() is None:
            server.kill()


def test_an_in_process_run_is_refused_when_its_files_are_not_those_it_started_with(kit, monkeypatch):
    from strata.desktop import CODE_CHANGED
    from strata.plan import jobs
    calculated, real = [], jobs.run
    monkeypatch.setattr(jobs, "run", lambda *a: calculated.append(a[0]) or real(*a))
    started_with = worker.calculation_code()
    monkeypatch.setattr(worker, "calculation_code", lambda: "edited since")
    got = kit.call("run_study", {"plan": PLAN})
    assert (got["error"]["kind"], got["error"]["message"]) == ("code_changed", CODE_CHANGED) and not calculated and not stored_ids(kit)
    codes = iter([started_with, "edited while it ran"])
    monkeypatch.setattr(worker, "calculation_code", lambda: next(codes))
    assert kit.call("run_study", {"plan": PLAN})["error"]["kind"] == "code_changed" and calculated == ["study"] and not stored_ids(kit)
    monkeypatch.setattr(worker, "calculation_code", lambda: "edited on purpose")
    kit.runner = Inline(kit.store.root, check_code=False)  # a script that changes the calculation says so
    assert kit.call("run_study", {"plan": PLAN})["status"] == "confirmed"


EDIT_WHILE_IT_RUNS = """
import json, sys, threading, time
from pathlib import Path
import strata
from strata.plan import toolkit as T
from strata.plan.worker import JobError, Pool
if __name__ == "__main__":
    target = Path(strata.__file__).parent / "engine" / "engine.py"
    pool, out = Pool(sys.argv[1], workers=1, memory_mb=0), {"package": strata.__file__}
    out["before"] = pool.run("sleep", {"seconds": 0}, seconds=60)
    def edit():
        time.sleep(0.5)
        target.write_text(target.read_text() + "\\n# an edit saved while a calculation runs\\n")
    threading.Thread(target=edit).start()
    try:
        out["ran"] = pool.run("sleep", {"seconds": 1.5}, seconds=60)
    except JobError as e:
        out["refused"] = [e.kind, e.message]
    pool.close()
    print(json.dumps(out))
"""


def test_a_calculation_whose_files_were_edited_while_it_ran_is_refused(tmp_path):
    """On a scratch copy of the package, with a .git folder as a checkout has: the files are compared only there."""
    from strata.desktop import CODE_CHANGED, CODE_ENV
    copy = tmp_path / "tree"
    shutil.copytree(Path(T.__file__).parents[1], copy / "backend" / "strata", ignore=shutil.ignore_patterns("__pycache__"))
    (copy / ".git").mkdir()
    (copy / "run.py").write_text(EDIT_WHILE_IT_RUNS)
    env = {k: v for k, v in os.environ.items() if k != CODE_ENV}
    env.update(PYTHONPATH=str(copy / "backend"), STRATA_PLAN_TEST_JOBS="1", STRATA_DATA_DIR=str(tmp_path / "data"))
    done = subprocess.run([sys.executable, str(copy / "run.py"), str(tmp_path / "market")], cwd=copy / "backend", env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    out = json.loads(done.stdout.strip().splitlines()[-1])
    assert out["package"].startswith(str(copy)) and out["before"] == {"slept": 0}
    assert out.get("refused") == ["code_changed", CODE_CHANGED] and "ran" not in out


class Asleep:
    """The real pool, with a calculation that takes as long as it is told."""

    def __init__(self, root, seconds):
        self.pool, self.seconds, self.workers = worker.Pool(root, workers=1, memory_mb=0), seconds, 1

    def run(self, name, payload, seconds):
        return self.pool.run("sleep", {"seconds": self.seconds}, seconds)


def test_a_slow_run_is_found_in_the_list_and_stopped_from_there(kit, monkeypatch):
    from strata.api.jobs import _alive
    monkeypatch.setenv("STRATA_PLAN_TEST_JOBS", "1")
    slow = Asleep(kit.store.root, 0)
    slow.pool.run("sleep", {"seconds": 0}, 60)
    pid, slow.seconds, kit.runner = slow.pool._procs[0][0].pid, 60, slow
    try:
        with ThreadPoolExecutor(1) as ex:
            asked = ex.submit(kit.call, "run_study", {"plan": PLAN})
            assert within(5, lambda: listed(kit))
            [w] = listed(kit)
            assert (w["title"], w["status"]) == (named(PLAN), "running")
            time.sleep(0.3)
            at = time.monotonic()
            assert work.stop(w["id"], kit.results.root.parent)
            got = asked.result(10)
        assert got["error"]["kind"] == "stopped" and time.monotonic() - at < 1
        assert not stored_ids(kit) and not _alive(pid) and listed(kit)[0]["status"] == "stopped"
    finally:
        slow.pool.close()


def test_a_stop_tells_an_assistant_not_to_run_the_plans_again_unasked(kit):
    """The sentence a person reads says what happened; what an assistant is to do stands beside it, never in it."""
    class Stopped:
        workers = 1

        def run(self, *a):
            work.stop(work.current().id, kit.results.root.parent)
            raise worker.JobError("stopped", worker.STOPPED)
    kit.runner = Stopped()
    e = kit.call("run_study", {"plan": PLAN})["error"]
    assert e["kind"] == "stopped" and e["message"] == worker.STOPPED and "assistant" not in e["message"]
    assert "Do not run it again" in e["hint"] and "unless the user asks" in e["hint"]


def test_a_stopped_batch_does_not_ask_for_its_plans_to_be_run_again(tmp_path):
    tk, store, rid, plan = _backtest_kit(tmp_path)

    class StoppedAfterTheFirst:
        workers, calls, inner = 1, 0, Inline(store.root)

        def run(self, name, payload, seconds):
            self.calls += 1
            if self.calls == 1:
                return self.inner.run(name, payload, seconds)
            work.stop(work.current().id, tk.results.root.parent)
            raise worker.JobError("stopped", worker.STOPPED)
    tk.runner = StoppedAfterTheFirst()
    plans = [{**plan, "entry": {"at": [t]}} for t in ("10:05", "10:10", "10:15")]
    out = tk.call("run_backtests", {"plans": plans})
    assert [(r["error"] or {}).get("kind") for r in out["results"]] == [None, "stopped", "stopped"] and out["results"][0]["result_id"]
    assert "2 of the plans were stopped" in out["next"] and "unless the user asks" in out["next"]
    assert "correct them and run them again" not in out["next"]
    # a plan that failed for a reason of its own is still to be corrected
    out = tk.call("run_backtests", {"plans": [plan, {**plan, "symbol": "NONE"}]})
    assert "correct them and run them again" in out["next"] and "stopped" not in out["next"]


class _Job:
    """The job of one run as its own process does it (api/jobs.py `_worker`), here in a thread."""

    def __init__(self, tmp_settings, monkeypatch, execute, kind="result_fill"):
        from strata.api import app, db, jobs, tasks
        self.db, self.rid, self.cancel = db, db.create_run(kind, "Fetch 3 missing contract-days, then run again: a plan", {}), threading.Event()
        monkeypatch.setattr(tasks, "execute", execute)
        rid, me = self.rid, self

        class Jobs:
            def active(self):
                return [{"id": rid, "kind": kind, "status": "running", "progress": 0.85, "message": "running the plan again"}] if me.thread.is_alive() else []
        monkeypatch.setattr(app, "jobs", Jobs())
        self.thread = threading.Thread(target=jobs._worker, args=(rid, kind, {}, str(tmp_settings), queue.Queue(), self.cancel))
        self.thread.start()

    @property
    def row(self) -> dict:
        return self.db.get_run(self.rid)


def _work_list() -> dict:
    from strata.api import work_api
    return json.loads(work_api.work_list().body)


@pytest.fixture
def filling(tmp_path, tmp_settings, monkeypatch):  # noqa: F811
    """A fill whose fetch is over and whose plan is being run again: (toolkit, gate, job)."""
    tk, store, rid, plan = _backtest_kit(tmp_settings)
    assert tk.results.root.parent == tmp_settings
    gate = tk.runner = Gate(store.root)
    again = {"result_id": rid, "plan": {**plan, "entry": {"at": ["10:05"]}}, "question": "q"}

    def execute(run_id, kind, payload, progress, cancelled):
        got = tk.run_again(again)  # as data/fill.py `run_job` ends
        if "error" in got:
            return {"fetched": {}, "result_id": None, "status": "error", "message": "The plan could not be run again: " + got["error"]["message"]}
        return {"fetched": {}, "result_id": got["result_id"], "status": got["status"]}
    job = _Job(tmp_settings, monkeypatch, execute)
    assert gate.started.wait(20)
    yield tk, gate, job
    gate.go.set()
    job.thread.join(20)


def test_a_job_that_runs_a_plan_is_one_entry_of_the_list_and_ends_with_the_way_to_its_result(filling):
    tk, gate, job = filling
    seen = _work_list()
    assert [(w["id"], w["kind"]) for w in seen["active"]] == [(f"job:{job.rid}", "result_fill")], "its calculation is part of it, not a second entry"
    gate.go.set()
    job.thread.join(20)
    [ended] = [w for w in _work_list()["recent"] if w["id"].startswith("job:")]
    new = job.row["summary"]["result_id"]
    assert (ended["status"], ended["results"], ended["href"], ended["error"]) == ("finished", [new], f"/r/{new}", None) and new in stored_ids(tk)
    assert _work_list()["active"] == []


def test_cancelling_a_job_stops_the_calculation_it_is_doing(filling):
    tk, gate, job = filling
    before, at = stored_ids(tk), time.monotonic()
    job.cancel.set()
    job.thread.join(10)
    assert not job.thread.is_alive() and time.monotonic() - at < 1
    assert job.row["status"] == "cancelled" and stored_ids(tk) == before and len(gate.calls) == 1


def test_a_job_whose_plan_could_not_be_run_again_says_so_in_the_list(tmp_settings, monkeypatch):  # noqa: F811
    why = "The plan could not be run again: the calculation needed more memory than one calculation may use."
    job = _Job(tmp_settings, monkeypatch, lambda *a: {"fetched": {}, "result_id": None, "status": "error", "message": why})
    job.thread.join(10)
    [ended] = _work_list()["recent"]
    assert (ended["status"], ended["error"], ended["results"], ended["href"]) == ("failed", why, [], None)


def test_what_the_lab_calculates_is_listed_and_what_it_reads_is_not(kit, monkeypatch):
    from strata.lab import tools as LT
    seen = {}

    def call(lab, name, kw):
        seen[name] = [(w["kind"], w["title"], w["by"]) for w in listed(kit) if w["status"] == "running"]
        if kw.get("name") == "refused":
            return T.ToolError("limit", "This grid is estimated at 900 s of calculation; 300 s are left in this investigation's budget.").body()
        return {"ok": True}
    monkeypatch.setattr(LT, "lab_for", lambda tk: SimpleNamespace(read_only=lambda: False, data=lambda: None))
    monkeypatch.setattr(LT, "call", call)
    kit.origin["via"] = "mcp"
    kit.call("lab", {"action": "guide"})
    assert seen["lab_guide"] == [] and listed(kit) == []
    kit.call("lab", {"action": "run_family", "investigation": "i1", "name": "gap-fade"})
    assert seen["lab_run_family"] == [("lab", "Lab search: gap-fade", "claude")]
    kit.call("lab", {"action": "validate", "investigation": "i1", "family": "gap-fade"})
    assert seen["lab_validate"] == [("lab", "Lab check: gap-fade", "claude")]
    assert [w["status"] for w in listed(kit)] == ["finished", "finished"]
    kit.call("lab", {"action": "run_family", "investigation": "i1", "name": "refused"})
    assert listed(kit)[0]["status"] == "failed" and "300 s are left" in listed(kit)[0]["error"]


def test_work_that_cannot_be_stopped_offers_no_stop(tmp_settings):  # noqa: F811
    """The lab calculates in the tool server's own process, bounded by the investigation's seconds: nothing there looks for a stop."""
    w = work.begin("lab", "Lab search: gap-fade", by="claude", can_stop=False)
    [seen] = _work_list()["active"]
    assert (seen["id"], seen["can_stop"]) == (w.id, False)
    assert work.stop(w.id) is False and _work_list()["active"][0]["status"] == "running"
    w.end("finished")


def test_a_lock_left_by_a_process_that_died_is_no_obstacle_and_is_cleared_away(kit):
    from strata.plan import result as RS
    where = kit.results.root.parent / "work"
    where.mkdir()
    node = kit.parse(PLAN)
    left = where / f"run-{RS.plan_id(node, kit._identity(node))}.lock"
    left.write_text("0123456789ab")  # it ended between saying what it had stored and removing its file; that id is not stored here
    old = where / "run-ffffffffffff.lock"
    old.write_text("")
    os.utime(old, (time.time() - work.KEEP_SECONDS - 5,) * 2)
    out = kit.call("run_study", {"plan": PLAN})
    assert out["status"] == "confirmed" and "reused" not in out
    assert not left.exists() and not old.exists()


# ----------------------------------------------------------------------------- a result as a table for a spreadsheet (A21)
def library_routes():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from strata.api import lib_api
    app = FastAPI()
    app.include_router(lib_api.router)
    return TestClient(app)


def read_table(r) -> tuple[list[str], list[dict]]:
    """A downloaded file as a spreadsheet reads it: the first line is the header, every other line is a row of it."""
    assert r.status_code == 200, r.text[:300]
    assert r.headers["content-type"] == "text/csv; charset=utf-8" and r.headers["content-disposition"].startswith('attachment; filename="')
    assert r.content.startswith(b"\xef\xbb\xbf"), "without this mark Excel takes the file for another alphabet and spoils every accent and dash"
    lines = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"), newline="")))
    assert all(len(x) == len(lines[0]) for x in lines)
    return lines[0], [dict(zip(lines[0], x)) for x in lines[1:]]


def test_a_text_is_never_run_as_a_formula_and_a_number_stays_a_number():
    from strata.api import csvout
    rows = [{"a": "=1+1", "b": -5.25}, {"a": "+1 C500", "b": "-5.25"}, {"a": "@SUM(A1)", "b": 6.300000000000001}, {"a": "\tx", "b": None}, {"a": "\rx", "b": float("nan")},
            {"a": "-1 P500", "b": np.float64(0.1) + np.float64(0.2)}, {"a": "plain, with a comma", "b": np.int64(-3)}, {"a": True, "b": float("-inf")}, {"b": -0.0}]
    body = csvout.table({"a": "", "b": "$"}, rows)
    assert body.startswith("\ufeffa,b ($)\r\n")
    got = list(csv.reader(io.StringIO(body[1:], newline="")))[1:]
    assert [x[0] for x in got] == ["'=1+1", "'+1 C500", "'@SUM(A1)", "'\tx", "'\rx", "'-1 P500", "plain, with a comma", "True", ""]
    assert [x[1] for x in got] == ["-5.25", "-5.25", "6.3", "", "", "0.3", "-3", "", "0.0"]
    assert csvout.table({"=cmd": ""}, []) == "\ufeff'=cmd\r\n", "a header can be a label somebody typed"


def test_a_time_is_written_in_new_york_time_in_a_form_a_spreadsheet_reads():
    """In summer New York is four hours behind UTC, in winter five."""
    from strata.api import csvout
    given = ["2024-07-01T14:00:00Z", "2024-01-16T15:00:00+00:00", 1711375200, "2024-07-01T10:00:00-04:00", "2024-07-01 10:00:00", 570, "15:55", None]
    body = csvout.table({"at": csvout.NEW_YORK}, [{"at": x} for x in given])
    assert body[1:].split("\r\n")[:-1] == ["at (New York)", "2024-07-01 10:00:00", "2024-01-16 10:00:00", "2024-03-25 10:00:00", "2024-07-01 10:00:00", "2024-07-01 10:00:00",
                                           "09:30", "15:55", '""']


TRADE_COLUMNS = ["trade", "date", "position", "what was traded", "entry (New York)", "exit (New York)", "units", "contracts", "entry price ($ per share)", "exit price ($ per share)",
                 "before costs ($)", "commissions ($)", "slippage ($)", "after costs ($)", "buying power used ($)", "best while open ($)", "worst while open ($)",
                 "SPY at entry ($)", "SPY at exit ($)", "how it closed", "age of the exit price (seconds)", "result id"]


def test_the_trades_of_a_backtest_are_a_table_whose_columns_add_up(tmp_path, monkeypatch):
    tk, _, _, plan = _backtest_kit(tmp_path)
    _shown_from(monkeypatch, tk)
    out = tk.call("run_backtest", {"plan": at_costs(plan, 0.7)})
    rid = out["result_id"]
    web = library_routes()
    r = web.get(f"/api/lib/results/{rid}/trades.csv")
    head, rows = read_table(r)
    assert head == TRADE_COLUMNS and f'filename="strata-{rid}-trades.csv"' in r.headers["content-disposition"]
    # the first trade by hand: a call bought at 0.96 at ten and sold at 0.51 at 15:55, one contract of 100 shares, 70 cents each time
    one = rows[0]
    assert [one[c] for c in ("trade", "date", "what was traded", "entry (New York)", "exit (New York)", "units", "contracts", "result id")] == [
        "1", "2024-03-25", "500 call exp 2024-03-25", "2024-03-25 10:00:00", "2024-03-25 15:55:00", "1", "1", rid]
    assert [float(one[c]) for c in head[8:14]] == [0.96, 0.51, -45, 1.4, 0, -46.4]
    assert len(rows) == len(web.get(f"/api/lib/results/{rid}/trades").json()["rows"]) == out["figures"]["trades"] == 6
    for x in rows:
        assert float(x["before costs ($)"]) - float(x["commissions ($)"]) - float(x["slippage ($)"]) == pytest.approx(float(x["after costs ($)"]))
    assert sum(float(x["after costs ($)"]) for x in rows) == pytest.approx(out["figures"]["net_pnl"])
    # the trades a page shows under its filters, and the file's name says how many of all they are
    r = web.get(f"/api/lib/results/{rid}/trades.csv?only=1,4-5")
    assert read_table(r) == (head, [rows[0], rows[3], rows[4]]) and f'filename="strata-{rid}-trades-3-of-6.csv"' in r.headers["content-disposition"]
    whole = web.get(f"/api/lib/results/{rid}/trades.csv?only=1-6")
    assert read_table(whole)[1] == rows and f'filename="strata-{rid}-trades.csv"' in whole.headers["content-disposition"]
    for wrong, said in (("1,99", "There is no trade '99' in this result, so no file was made."), ("7-9", "There is no trade '7' in this result, so no file was made."), ("5-7", "There is no trade '7' in this result, so no file was made."),
                        ("3-1", "There is no trade '3-1' in this result, so no file was made."),
                        ("=1+1", "There is no trade '=1+1' in this result, so no file was made."), ("", "No trade was chosen, so no file was made."), (" , ", "No trade was chosen, so no file was made.")):
        bad = web.get(f"/api/lib/results/{rid}/trades.csv", params={"only": wrong})
        assert bad.status_code == 422 and bad.json()["detail"] == said, wrong


def test_the_table_says_what_the_price_of_several_legs_is(tmp_path, monkeypatch):
    """A put sold at 1.20 with a lower one bought at 0.45 as its protection: the two together bring in 0.75 a share."""
    tk, _, rid, _ = _backtest_kit(tmp_path)
    _shown_from(monkeypatch, tk)
    rec = tk.results.load(rid)
    leg = rec["_trades"][0]["legs"][0]
    rec["_trades"][0]["legs"] = [{**leg, "id": "s", "right": "P", "strike": 498.0, "side": "sell", "ratio": -1, "entry_price": 1.2, "exit_price": 0.1},
                                 {**leg, "id": "l", "right": "P", "strike": 495.0, "side": "buy", "ratio": 1, "entry_price": 0.45, "exit_price": 0.05}]
    edit_record(tk, rid, _trades=rec["_trades"])
    head, rows = read_table(library_routes().get(f"/api/lib/results/{rid}/trades.csv"))
    price = [h for h in head if "price (" in h][:2]
    assert price == ["entry price ($ per share; several legs together, a credit negative)", "exit price ($ per share; several legs together, a credit negative)"]
    assert rows[0]["what was traded"] == "sold 498 put exp 2024-03-25 + 495 put exp 2024-03-25" and rows[0]["contracts"] == "2"
    assert [float(rows[0][h]) for h in price] == [-0.75, -0.05] and float(rows[1][price[0]]) > 0


GROUPS = [{"label": "Tuesdays", "where": [{"type": "weekday", "days": ["tue"]}]}, {"label": "=the other days", "where": [{"type": "weekday", "days": ["mon", "wed", "thu", "fri"]}]}]


def test_the_sessions_of_a_study_are_a_table_of_what_the_page_lists(kit):
    rid = kit.call("run_study", {"plan": {**closed(0, 49), "groups": GROUPS}})["result_id"]
    web = library_routes()
    at_ = f"/api/lib/results/{rid}/sessions"
    head, rows = read_table(web.get(f"{at_}.csv"))
    assert head == ["session", "the close is above the open", "group", "result id"]
    # 50 sessions of which every third (the 1st, 4th, 7th, ...) closed lower: 17 of 50
    assert [r["the close is above the open"] for r in rows].count("no") == 17 and len(rows) == 50 and {r["result id"] for r in rows} == {rid}
    assert rows[0] == {"session": "2024-01-02", "the close is above the open": "no", "group": "Tuesdays", "result id": rid} and rows[1]["group"] == "'=the other days"
    r = web.get(f"{at_}.csv?outcome=hit")
    _, hits = read_table(r)
    page = web.get(f"{at_}?outcome=hit").json()
    assert len(hits) == page["total"] == 33 and [x["session"] for x in hits] == [x["date"] for x in page["rows"]] and {x["the close is above the open"] for x in hits} == {"yes"}
    assert f'filename="strata-{rid}-sessions-yes.csv"' in r.headers["content-disposition"]
    _, tue = read_table(web.get(f"{at_}.csv", params={"group": "Tuesdays"}))
    tuesdays = [str(d) for d in DAYS[:50] if d.weekday() == 1]
    assert [x["session"] for x in tue] == tuesdays
    _, both = read_table(web.get(f"{at_}.csv", params={"group": "=the other days", "outcome": "miss"}))
    assert [x["session"] for x in both] == [str(d) for i, d in enumerate(DAYS[:50]) if d.weekday() != 1 and i % 3 == 0]
    few = web.get(f"{at_}.csv", params={"outcome": "miss", "only": "2024-01-02,2024-01-05"})
    assert [x["session"] for x in read_table(few)[1]] == ["2024-01-02", "2024-01-05"] and f'filename="strata-{rid}-sessions-no-2-of-17.csv"' in few.headers["content-disposition"]
    assert web.get(f"{at_}.csv", params={"outcome": "hit", "only": "2024-01-02"}).json()["detail"] == "There is no day '2024-01-02' in this result, so no file was made."
    bad = web.get(f"{at_}.csv", params={"group": "Mondays"})
    assert bad.status_code == 422 and "Tuesdays" in bad.json()["detail"] and "=the other days" in bad.json()["detail"]


@pytest.mark.parametrize("value, header, first", [
    ({"type": "change", "from": "open", "to": "close", "unit": "percent"}, "the percent change from the open to the close (%)", -1),
    ({"type": "change", "from": "open", "to": "close", "unit": "points"}, "the change in points from the open to the close (points)", -1),
    ("close", "the close ($)", 99),
    ("volume", "the volume (shares)", 1_000_000),
])
def test_the_value_of_each_session_stands_under_its_words_and_unit(kit, value, header, first):
    rid = kit.call("run_study", {"plan": {**closed(0, 49), "measure": {"type": "statistics", "value": value}, "more_measures": [{"type": "frequency", "outcome": UP}]}})["result_id"]
    web = library_routes()
    head, rows = read_table(web.get(f"/api/lib/results/{rid}/sessions.csv"))
    assert head == ["session", header, "result id"] and float(rows[0][header]) == pytest.approx(first) and len(rows) == 50
    second = web.get(f"/api/lib/results/{rid}/sessions.csv?measure=1")
    assert read_table(second)[0] == ["session", "the close is above the open", "result id"] and f"strata-{rid}-sessions-measure-2.csv" in second.headers["content-disposition"]
    assert web.get(f"/api/lib/results/{rid}/sessions.csv?measure=2").status_code == 422
    alone = web.get(f"/api/lib/results/{rid}/sessions.csv?group=Tuesdays")
    assert alone.status_code == 422 and alone.json()["detail"] == "This study has no groups."


def test_a_withheld_result_gives_no_file_and_a_result_of_the_other_kind_says_so(tmp_path, monkeypatch, kit):
    study = kit.call("run_study", {"plan": closed(0, 49)})["result_id"]
    web = library_routes()
    wrong = web.get(f"/api/lib/results/{study}/trades.csv")
    assert wrong.status_code == 422 and wrong.json()["detail"] == "This is a study: it has sessions, not trades."
    edit_record(kit, study, status="withheld")
    for what in ("sessions.csv", "about.txt"):
        r = web.get(f"/api/lib/results/{study}/{what}")
        assert r.status_code == 409 and "withheld" in r.json()["detail"], what
    tk, _, rid, _ = _backtest_kit(tmp_path / "options")
    _shown_from(monkeypatch, tk)
    assert web.get(f"/api/lib/results/{rid}/sessions.csv").status_code == 422
    edit_record(tk, rid, status="withheld")
    assert web.get(f"/api/lib/results/{rid}/trades.csv").status_code == 409 and web.get("/api/lib/results/0123456789ab/trades.csv").status_code == 404


def test_a_result_in_which_nothing_qualified_has_an_empty_table_and_is_not_called_withheld(kit):
    """"None" is a confirmed answer: its lists are empty, and no check of it failed."""
    out = kit.call("run_study", {"plan": {**closed(0, 49), "where": [is_("close", ">", 1000)]}})
    assert out["status"] == "empty"
    web = library_routes()
    at_ = f"/api/lib/results/{out['result_id']}"
    assert web.get(f"{at_}/sessions").json() == {"rows": [], "total": 0}
    assert read_table(web.get(f"{at_}/sessions.csv")) == (["session", "the close is above the open", "result id"], [])
    assert "no session in the period meets the conditions" in web.get(f"{at_}/about.txt").text
    none = {"result_id": "0123456789ab", "kind": "backtest", "status": "empty", "symbol": SYM, "plan": PLAN, "check": {"status": "ok", "levels": []}, "figures": {"trades": 0}}
    (kit.results.root / "0123456789ab.json").write_text(json.dumps(none))
    assert web.get("/api/lib/results/0123456789ab/trades").json() == {"rows": [], "total": 0}
    head, rows = read_table(web.get("/api/lib/results/0123456789ab/trades.csv"))
    assert head[0] == "trade" and rows == []


def test_the_minutes_of_a_session_are_a_table(tmp_path, monkeypatch):
    tk, store, _, _ = _backtest_kit(tmp_path)
    _shown_from(monkeypatch, tk)
    monkeypatch.setattr(L, "_store", lambda: store)
    web = library_routes()
    r = web.get("/api/lib/bars.csv?symbol=spy&date=2024-03-25")
    head, rows = read_table(r)
    assert head == ["minute it starts (New York)", "open ($)", "high ($)", "low ($)", "close ($)", "volume (shares)"] and 'filename="strata-SPY-2024-03-25-minutes.csv"' in r.headers["content-disposition"]
    page = web.get("/api/lib/bars?symbol=SPY&date=2024-03-25").json()["bars"]
    assert len(rows) == len(page) == 390 and rows[0][head[0]] == "2024-03-25 09:30:00" and rows[-1][head[0]] == "2024-03-25 15:59:00"
    assert [float(rows[7][h]) for h in head[1:]] == page[7][1:]
    assert web.get("/api/lib/bars.csv?symbol=SPY&date=2024-03-23").status_code == 404, "a Saturday"
    # an index has points, not dollars; and what the sandbox made up says so in every row
    store.upsert_symbol(SymbolMeta(symbol="SPX", kind="index"))
    store.write_minutes("SPX", store.read_minutes("SPY", date(2024, 3, 25), date(2024, 3, 25)), provider="synthetic", synthetic=True)
    head, rows = read_table(web.get("/api/lib/bars.csv?symbol=SPX&date=2024-03-25"))
    assert head[1:3] == ["open (points)", "high (points)"] and head[-1] == "prices" and {r["prices"] for r in rows} == {"SYNTHETIC, not market prices"}
    # the day is stored without its minutes: there is nothing to put in a table
    store.write_daily("SPY", pl.DataFrame({"date": [date(2024, 3, 1)], "open": [500.0], "high": [501.0], "low": [499.0], "close": [500.0], "volume": [1e6]}), provider="import")
    none = web.get("/api/lib/bars.csv?symbol=SPY&date=2024-03-01")
    assert none.status_code == 404 and none.json()["detail"] == "No one-minute bars of SPY are stored for 2024-03-01."


def test_the_file_beside_a_table_holds_the_exact_plan_and_the_version_of_the_data(changed_twice):
    tk, _, _, one, two, _ = changed_twice
    web = library_routes()
    r = web.get(f"/api/lib/results/{two}/about.txt")
    assert r.status_code == 200 and r.headers["content-type"] == "text/plain; charset=utf-8" and f'filename="strata-{two}-about.txt"' in r.headers["content-disposition"]
    text, rec = r.content.decode("utf-8-sig"), tk.results.load(two)
    assert json.loads(text[text.index("\n{") + 1:]) == rec["plan"], "the plan is the last thing in the file, exactly as it was calculated"
    said = text[:text.index("\n{")]
    for needed in (L.result_view(two)["title"], two, rec["headline"], rec["reading"], ASKED, "commission per contract ($): 0 \u2192 0.65", rec["data_fingerprint"], f"engine {AF.current()}"):
        assert needed in said, needed
    assert "Nothing that changes this result had changed since it was calculated." in said and "0.65 \u2192 1" not in said
    edit_record(tk, two, engine_version="7.2.2")
    later = web.get(f"/api/lib/results/{two}/about.txt").content.decode("utf-8-sig")
    stale = L.result_view(two)["stale"]
    assert AF.in_words(stale) in later and all(x in later for x in stale["reasons"]) and "Nothing that changes" not in later


def test_the_trades_and_the_rows_of_a_futures_result_are_tables_too(tmp_path, monkeypatch):
    from tests.test_v13_futures_plan_tools import BT, ST
    from strata.futures import web as FW
    tk, put = _futures_kit(tmp_path)
    put(8)
    _shown_from(monkeypatch, tk)
    web = library_routes()
    bt = tk.call("run_backtest", {"plan": BT})["result_id"]
    head, rows = read_table(web.get(f"/api/lib/results/{bt}/trades.csv"))
    assert head == ["trade", "trade date", "contract", "side", "entry (New York)", "exit (New York)", "contracts", "entry price (points)", "exit price (points)", "result (points)",
                    "before costs ($)", "commission ($)", "slippage ($)", "after costs ($)", "best while open ($)", "worst while open ($)", "closed by",
                    "stop and target in one bar", "prices", "result id"]
    assert {r["prices"] for r in rows} == {"SYNTHETIC, not market prices"}, "a table travels without its page"
    # by hand: bought at 21,126.25 and stopped at 21,106.00, 20.25 points of $20; $10 of that is slippage, and $4.50 is the commission
    one = rows[0]
    assert [one[h] for h in head[:7]] == ["1", "2026-11-30", "NQZ2026", "long", "2026-11-30 09:30:00", "2026-11-30 09:50:00", "1"]
    assert [float(one[h]) for h in head[7:14]] == [21126.25, 21106, -20.25, -395, 4.5, 10, -409.5] and one["closed by"] == "the stop" and one["stop and target in one bar"] == "no"
    page = FW.result_page(bt)["trades"]
    assert [float(r["after costs ($)"]) for r in rows] == [t["pnl"] for t in page] and len(rows) == 6
    some = web.get(f"/api/lib/results/{bt}/trades.csv?only=2,6")
    assert read_table(some)[1] == [rows[1], rows[5]] and f'filename="strata-{bt}-trades-2-of-6.csv"' in some.headers["content-disposition"]
    st = tk.call("run_study", {"plan": ST})["result_id"]
    head, rows = read_table(web.get(f"/api/lib/results/{st}/sessions.csv"))
    assert head == ["time (New York)", "trade date", "side", "entry (points)", "target price (points)", "stop price (points)", "target points", "stop points", "outcome", "minutes", "prices", "result id"]
    assert len(rows) == 120 and rows[0]["time (New York)"] == "2026-11-30 03:00:00" and rows[0]["result id"] == st
    _, target = read_table(web.get(f"/api/lib/results/{st}/sessions.csv?outcome=target"))
    assert 0 < len(target) < 120 and {r["outcome"] for r in target} == {"target"} and len(target) == [r["outcome"] for r in rows].count("target")
    assert web.get(f"/api/lib/results/{st}/sessions.csv?outcome=hit").status_code == 422
    some = web.get(f"/api/lib/results/{st}/sessions.csv?only=2,118-120")
    assert read_table(some)[1] == [rows[1], *rows[117:]] and f'filename="strata-{st}-sessions-4-of-120.csv"' in some.headers["content-disposition"]
    assert web.get(f"/api/lib/results/{st}/sessions.csv?only=121").json()["detail"] == "There is no row '121' in this result, so no file was made."
    assert web.get(f"/api/lib/results/{st}/sessions.csv?only=118-9999999").json()["detail"] == "There is no row '121' in this result, so no file was made."   # it gave three rows
    about = web.get(f"/api/lib/results/{st}/about.txt").content.decode("utf-8-sig")
    rec = tk.results.load(st)
    assert f"Stored data: {rec['data_fingerprint']}" in about and "Its prices are SYNTHETIC" in about and json.loads(about[about.index("\n{") + 1:]) == rec["plan"]
    edit_record(tk, st, status="withheld")
    edit_record(tk, bt, status="withheld")
    assert [web.get(f"/api/lib/results/{x}").status_code for x in (f"{st}/sessions.csv", f"{bt}/trades.csv", f"{bt}/about.txt")] == [409, 409, 409]


def test_the_files_of_the_older_runs_say_dollars_and_new_york_time(tmp_settings, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient

    import strata.api.app as appmod
    from strata.engine import hires as H
    from strata.research import experiment as EXP
    from strata.research.report import csv_text
    web = TestClient(appmod.app)
    trade = {"id": 1, "strategy": "=1+1", "symbol": "SPY", "entry_time": "2024-03-25T10:00:00-04:00", "exit_time": None, "units": 1, "entry_cash": -96.0, "exit_cash": 51.0,
             "commissions": 1.4, "slippage": 0.0, "pnl": -46.4, "return_on_risk": -0.483333333333333, "entry_iv": 18.4, "flags": ["stale_quotes", "trade_based_fill"],
             "legs": [{"side": "buy", "contracts": 1, "strike": 500.0, "right": "C", "entry_price": 0.96, "exit_price": 0.51}]}
    monkeypatch.setattr(appmod, "load_trades", lambda rid: [trade])
    head, [row] = read_table(web.get("/api/backtests/0123456789ab/trades.csv"))
    assert (row["strategy"], row["entry_time (New York)"], row["exit_time (New York)"], row["pnl ($)"], row["entry_iv (%)"]) == ("'=1+1", "2024-03-25 10:00:00", "", "-46.4", "18.4")
    assert row["legs (prices in $ per share)"] == "buy1x500.0C@0.96->0.51" and row["flags"] == "stale_quotes|trade_based_fill" and len(head) == 24
    figures = {"trades": 2, "expectancy": -3.5, "net": -7.0}
    cell = {"key": {"exit_minutes": 15}, "label": "-15 min", "status": "done", "metrics": {**figures, "win_rate": 50.0, "profit_factor": None, "max_drawdown": 9.0, "ci95": [-8.0, 1.0],
            "t": None, "earlier": figures, "later": figures, "coverage": {"signals": 2, "executed": 2, "pct": 100.0}, "sensitivity": {"2%": -9.25}}}
    monkeypatch.setattr(EXP, "load", lambda rid: {"cells": [cell]})
    head, [row] = read_table(web.get("/api/experiments/0123456789ab/table.csv"))
    assert row["net ($)"] == "-7.0" and row["expectancy ($ per trade)"] == "-3.5" and row["win_rate (%)"] == "50.0" and row["net_with_2%_worse_fills ($)"] == "-9.25" and row["label"] == "'-15 min"
    assert row["setting_exit_minutes"] == "15" and row["ci95_low ($ per trade)"] == "-8.0"
    leg = {"contract": "O:SPY", "side": "buy", "contracts": 1, "entry": {"decision": "2024-03-25T14:00:00.000000001Z", "bar_price": 1.05, "bar_print_age_seconds": 4}, "exit": {}}
    monkeypatch.setattr(H, "saved", lambda rid: {"decision_clock": {"positions": [{"id": 1, "date": "2024-03-25", "status": "repriced", "legs": [leg], "bar": {"pnl": -5.0}}]}})
    head, [row] = read_table(web.get("/api/backtests/0123456789ab/hires.csv"))
    assert row["entry_decision_utc"] == "2024-03-25T14:00:00.000000001Z" and row["entry_bar_price ($ per share)"] == "1.05" and row["pnl_bar ($)"] == "-5.0"
    assert row["entry_bar_print_age_s (seconds)"] == "4"
    body = csv_text(["date", "outcome", "entry_minute", "end_return_pct", "contract", "pnl"], [{"date": "2024-03-25", "outcome": "target", "entry_minute": 570, "end_return_pct": -0.4,
                                                                                             "contract": "+1 C500", "pnl": -5.0}])
    assert body[1:].split("\r\n")[:2] == ["date,outcome,entry_minute (New York),end_return_pct (%),contract,pnl ($)", "2024-03-25,target,09:30,-0.4,'+1 C500,-5.0"]


# ----------------------------------------------------------------------------- what the assistant is told of a comparison (account A12)
def test_the_note_on_a_comparison_says_over_which_sessions_each_pair_is_tested(tmp_path):
    """Every session (six), Mondays and Tuesdays (four of them), Tuesdays and Wednesdays (three of them): 26 March and 2 April are in all three."""
    tk, _, first, plan = _backtest_kit(tmp_path)
    ids = [first]
    for days in (["mon", "tue"], ["tue", "wed"]):
        ids.append(tk.call("run_backtest", {"plan": {**plan, "entry": {**plan["entry"], "where": [{"type": "weekday", "days": days}]}}})["result_id"])
    out = tk.call("compare_results", {"result_ids": ids})
    assert out["comparison"]["scopes"]["common"]["sessions"] == 2
    assert {(p["a"], p["b"]): p["n"] for p in out["comparison"]["pairs"]} == {(ids[0], ids[1]): 4, (ids[0], ids[2]): 3, (ids[1], ids[2]): 2}
    assert "each pair over the sessions both of that pair traded" in out["note"] and "all of them traded" not in out["note"]


def test_the_tool_that_compares_says_when_other_costs_need_no_new_run(tmp_path):
    from strata.plan import compare as CP
    tk, _, first, plan = _backtest_kit(tmp_path)
    exits = {"time": "15:55", "stop_loss": {"percent": 90}, "profit_target": {"percent": 300}}
    stopped = tk.call("run_backtest", {"plan": {**plan, "exits": exits}})["result_id"]
    budget = tk.call("run_backtest", {"plan": {**plan, "size": {"type": "premium_dollars", "value": 500}}})["result_id"]
    got = {r["result_id"]: r["costs_can_be_recalculated"] for r in tk.call("compare_results", {"result_ids": [first, stopped, budget]})["comparison"]["results"]}
    assert got == {first: True, stopped: True, budget: False} and CP.recostable(tk.results.load(stopped))[0] is True
    said = next(t for t in T.TOOLS if t["name"] == "compare_results")["description"]
    assert "at a target or stop checked on the recorded prices" in said and "no target, stop" not in said and "budget" in said
