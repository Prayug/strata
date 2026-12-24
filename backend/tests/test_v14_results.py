"""V14, saved results: what a stored result says of itself when the calculation, the stored data or the result it was built on has
changed since it was made.

Every record here is written by hand or calculated on a SYNTHETIC store built in the test; nothing is a market figure."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.store import MarketStore, SymbolMeta, minutes_to_daily
from strata.plan import affected as AF
from strata.plan import library as L
from strata.plan import toolkit as T
from strata.plan.worker import Inline
from tests.helpers import UTC, make_store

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
def older_run(engine: str | None = "7.1.0", slippage: float = 0.02, stop: bool = True, basis: str = "max_loss", **execution) -> dict:
    """The result file of an older run, to the shape the engine writes (engine/models.py BacktestConfig, engine.py `_result`)."""
    exits = {"profit_target": {"enabled": False, "mode": "pct", "value": 50}, "stop_loss": {"enabled": stop, "mode": "pct", "value": 50}}
    return {"meta": {"engine_version": engine}, "metrics": {"net_pnl": -100.0}, "series": {},
            "config": {"capital": {"initial_capital": 10_000.0}, "execution": {"slippage_per_contract": slippage, **execution}, "pricing": {"mode": "trades"},
                       "strategies": [{"legs": [{"id": "a", "kind": "option"}], "exits": exits, "sizing": {"method": "risk_dollars", "dollars": 500, "risk_basis": basis}}]}}


def test_an_older_run_with_a_stop_and_slippage_is_told_its_stops_fired_early():
    said = AF.notices(older_run())
    assert len(said) == 1 and "a stop" in said[0] and "stops fired early" in said[0]
    assert any("stops fired early" in s for s in AF.notices(older_run(slippage=0.0, trade_bar_slippage_pct=3.0)))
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


def test_a_futures_result_on_a_series_built_from_two_contracts_is_judged_by_both(tmp_path):
    from strata.futures.store import FuturesStore
    from tests.test_v13_futures_plan_tools import ST, _bars
    tk, put = _futures_kit(tmp_path)

    def put_next(days: int, shift: float = 0.0) -> None:
        df = _bars(days).with_columns([(pl.col(c) + 150.0 + shift).alias(c) for c in ("open", "high", "low", "close")])
        FuturesStore(tk.store).write_bars("synthetic", "NQH2027", "5m", df, root="NQ", asset_class="future", series_kind="contract", contract="NQH2027",
                                          expiration="2027-03-19", synthetic=True, adjustment="none")
        AF.clear()
    put_next(6)
    rid = tk.call("run_study", {"plan": ST})["result_id"]
    assert tk.results.load(rid)["series"]["kind"] == "built_continuous"
    assert tk.call("get_result", {"result_id": rid})["stale"] is None
    put_next(6, shift=1.0)  # the later contract only
    assert tk.call("get_result", {"result_id": rid})["stale"]["reasons"] == [
        "The stored bars of NQH2027 in November and December 2026 are not what they were when this was calculated."]
    without_marks(tk, rid)  # one stored before the marks: the series' own fingerprint still tells
    assert "stored again" in tk.call("get_result", {"result_id": rid})["stale"]["reasons"][0]
    put(12)
    put_next(12)
    assert tk.call("get_result", {"result_id": rid})["stale"]["reasons"] == [
        "Its period has no end date, and 5 sessions were stored after its last one (2026-12-04)."]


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
    assert got["level"] == "affected" and got["reasons"] == [f"Its days come from result {parent}, which is out of date: run that one again first."]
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
        f"Its days come from result {parent}, which is out of date: run that one again first."]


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
