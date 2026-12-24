"""V14, what the fourth independent reading of the app found outside imports, comparisons and account rules: how often a gap is filled, what is said without a
volatility index, best and worst on a day that opens beyond the level, exchange days without a price, and a run of the older notebook run again.

HAND-BUILT SYNTHETIC FIXTURES (not market data)."""
from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.plan import insight as I
from strata.plan import result as R
from strata.plan import schema as S
from strata.research.encyclopedia import run_entry
from strata.research.study import run_study
from tests.helpers import make_store
from tests.test_v2_research import tmp_settings  # noqa: F401


def _store(tmp_path, bars: list[tuple[float, float, float, float]], leave_out: tuple[int, ...] = ()):
    st = make_store(tmp_path, settlement="physical", exercise="american")
    days = cal.trading_days(date(2024, 1, 2), date(2024, 12, 31))
    st.write_daily("TST", pl.DataFrame([{"date": days[i], "open": o, "high": h, "low": l, "close": c, "volume": 1e6} for i, (o, h, l, c) in enumerate(bars) if i not in leave_out]))
    return st, days


def test_a_gap_is_filled_when_the_price_is_back_at_the_previous_close(tmp_path):
    """Every day closes at 100. A gap down opens at 98.9 (1.1%): a day that trades at 99.6 has risen 0.7% from its open and has not filled it. V14 and before said it had."""
    flat, near, back = (100, 100.1, 99.9, 100), (98.9, 99.6, 98.5, 100), (98.9, 100, 98.5, 100)
    down = [near] * 8 + [back] * 4
    # the close of a day is a price of it: a day that opens below and closes at 100 has filled its gap, so these close where they traded to and the next day opens there
    down = [(98.9, 99.6, 98.5, 99.6) if d is near else d for d in down]
    bars = [flat] * 5
    for o, h, l, c in down:
        bars += [(o, h, l, c), (c, 100.1, min(c, 99.5), 100)]
    for k in range(10):
        bars += [(101.1, 101.4, 100.0 if k < 3 else 100.4, 100.4), (100.4, 100.5, 99.9, 100)]
    st, _ = _store(tmp_path, bars)
    said = run_entry("overnight-gaps", {"symbol": "TST", "size": 1.0}, st)
    assert "came back to the previous close the same day after 4 of 12 such gaps down (33.3%) and 3 of 10 gaps up (30.0%)." in said["summary"]
    assert "retraced" not in str(said)
    moved = next(r for r in said["tables"][0]["rows"] if r["label"] == "gap down 1%+ : trades 1% or more above the open")
    assert (moved["n"], moved["hits"]) == (12, 4)


def test_without_a_volatility_index_nothing_is_said_of_it(tmp_path):
    st, _ = _store(tmp_path, [(100, 101, 99, 100)] * 60)
    got = run_entry("volatility-regimes", {"symbol": "TST", "move": 1.0}, st)
    assert got["summary"] == "No volatility index (VIX) is stored for these days, so TST's sessions cannot be told apart by it."
    assert (got["charts"], got["stats"]) == ([], [])      # no empty picture and no row of "n/a"


def test_best_is_towards_the_target_also_on_a_day_that_opens_beyond_it(tmp_path):
    """Yesterday's high before yesterday's low. The second day opens at 104, above the high of 102, trades up to 105.04 and down to 103.48: +1.00% at best, -0.50% at worst."""
    st, days = _store(tmp_path, [(100, 101, 99, 100), (100, 102, 98, 101), (104, 105.04, 103.48, 104), (104, 104.5, 103.6, 104)])
    always = {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "expr", "params": {"expr": "price > 0"}}]}
    got = run_study({"symbol": "TST", "condition": always, "entry_time": "open", "target": {"kind": "expr", "expr": "previous_session.high"},
                     "stop": {"kind": "expr", "expr": "previous_session.low"}}, st)
    row = next(r for r in got["sessions"] if r["date"] == days[2].isoformat())
    assert (row["mfe_pct"], row["mae_pct"]) == (pytest.approx(1.0), pytest.approx(-0.5))


def test_an_exchange_day_without_a_price_is_named(tmp_path):
    """The 9th of January 2024 has no price: how often is the next day up? The 8th is followed by the 10th, and the result says so."""
    bars = [(100, 101, 99, 100 + (i % 3)) for i in range(20)]
    whole, _ = _store(tmp_path / "whole", bars)
    st, days = _store(tmp_path / "gap", bars, leave_out=(5,))
    assert days[5] == date(2024, 1, 9)
    plan = _plan()
    rec, all_there = R.run_study(plan, st), R.run_study(plan, whole)
    note = [n for n in rec["notes"] if "exchange day" in n]
    assert note == ["No price of TST is stored for 1 exchange day in between (9 Jan 2024). It is not counted, and where the question looks at the day before or the day after, "
                    "the nearest stored day was taken."]
    assert (I.not_stored(rec["sessions"]), I.not_stored(all_there["sessions"])) == (1, 0) and not any("exchange day" in n for n in all_there["notes"])
    assert I.not_stored(None) == I.not_stored({"first": None, "last": None, "in_period": 3}) == 0


def _plan():
    later = {"type": "price", "at": "close", "day": 1}
    return S.Study.model_validate({"symbol": "TST", "measure": {"type": "frequency", "outcome": {"type": "compare", "left": later, "op": ">", "right": {"type": "price", "at": "close"}}}})


def test_a_run_of_the_older_notebook_runs_again_with_its_own_request(monkeypatch):
    """The record keeps the rules and, apart from them, the request: sent back as a backtest it was refused with "3 validation errors for BacktestConfig"."""
    from fastapi import HTTPException
    from strata.api import app, launch
    asked = {}
    monkeypatch.setattr(launch, "launch_research", lambda jobs, spec, name="", force=False: asked.update(spec=spec, name=name, force=force) or {"id": "new", "cached": False})
    rules, request = {"strategies": [{"symbol": "SPY", "name": "a"}], "capital": 10_000}, {"mode": "trades", "requested": {"start": "2025-01-02", "stated": True}, "approvals": {"reduced_window": True}, "provider": None}
    assert app.backtest_create(app.BacktestReq(config={**rules, "_research": request}, name="My run", force=True)) == {"id": "new", "cached": False}
    s = asked["spec"]
    assert (s["kind"], s["backtest"], s["symbol"], asked["name"], asked["force"]) == ("options", rules, "SPY", "My run", True) and {k: s[k] for k in request} == request
    with pytest.raises(HTTPException) as e:
        app.backtest_create(app.BacktestReq(config={"_research": request}))
    assert e.value.status_code == 422 and "Ask its question again in the Notebook" in e.value.detail


def test_an_older_notebook_carries_what_stands_against_its_runs(monkeypatch):
    """The notebook was listed "Up to date" beside its own run, which was listed with a mistake corrected since."""
    from strata.plan import library as L
    known = {"aaa": None, "bbb": {"level": "older", "reasons": ["x"]}, "ccc": {"level": "affected", "reasons": ["y"]}}
    monkeypatch.setattr(L, "_run_stale", lambda rid, engine=None: known.get(rid))
    assert L.runs_stale(["aaa", "gone"]) is None and L.runs_stale(["bbb", "ccc"]) == known["ccc"] and L.runs_stale(["bbb", "gone"]) == known["bbb"]
    import sqlite3
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE messages (session_id TEXT, content TEXT)")
    say = lambda text: con.execute("INSERT INTO messages VALUES ('s1', ?)", (text,))  # noqa: E731
    say('{"run_id": "bbb", "answer": {"viz": {"run_id":"ccc"}}}'), say('{"text": "no run"}'), say(None)
    assert L._runs_of_notebook(con, {"id": "s1", "n": 3, "updated_at": "a"}) == ["bbb", "ccc"]
    say('{"run_id": "aaa"}')
    assert L._runs_of_notebook(con, {"id": "s1", "n": 3, "updated_at": "a"}) == ["bbb", "ccc"]      # nothing new was said: not read again
    assert L._runs_of_notebook(con, {"id": "s1", "n": 4, "updated_at": "b"}) == ["bbb", "ccc", "aaa"]


def test_a_comparison_with_an_id_that_is_not_stored_says_so(tmp_settings, monkeypatch):  # noqa: F811
    """Beside a futures backtest an unknown id was called "an options or shares backtest"."""
    from fastapi import HTTPException
    from strata.api import lib_api
    monkeypatch.setattr(lib_api, "_future", lambda rid: {"asset_class": "future"} if rid == "a" * 12 else None)
    with pytest.raises(HTTPException) as e:
        lib_api.lib_compare(ids="a" * 12 + "," + "f" * 12)
    assert e.value.status_code == 404 and "f" * 12 in str(e.value.detail)
