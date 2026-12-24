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
    assert "stored again" in tk.call("get_result", {"result_id": rid})["stale"]["reasons"][0]
    put(12)
    put_next(12)
    assert tk.call("get_result", {"result_id": rid})["stale"]["reasons"] == [
        "Its period has no end date, and 5 sessions were stored after its last one (2026-12-04)."]


def test_a_futures_result_whose_bars_were_stored_again_with_other_prices_says_so(tmp_path):
    from tests.test_v13_futures_plan_tools import ST
    tk, put = _futures_kit(tmp_path)
    rid = tk.call("run_study", {"plan": ST})["result_id"]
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
