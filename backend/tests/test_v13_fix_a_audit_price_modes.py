"""V13 fix (verification-claims-2): the independent audit demands trade-print times only of runs on trade prints.

A run on end-of-day quotes or on modeled prices has no trade print, so its legs carry no print time or age; the audit used to fail
`entries` and `exits` on every such trade and every such backtest was withheld. These tests run the DEFAULT auditor. SYNTHETIC
fixtures (tests/test_v11_backtest.py).
"""
from __future__ import annotations

from strata.plan import audit as A, backtest as B
from tests import test_v11_backtest as T


def failed(rec) -> list:
    return [(c["name"], c["examples"][:2]) for c in rec["check"]["checks"] if not c["ok"]]


def test_a_backtest_on_end_of_day_quotes_is_confirmed_by_the_real_audit(tmp_path):
    st = T.make_store(tmp_path / "m")
    T.eod_quotes(st)
    legs = [{"id": "p", "side": "buy", "right": "put", "strike": {"type": "atm"}, "expiration": {"date": T.EOD_EXP.isoformat()}}]
    p = T.plan(legs, prices="end_of_day", entry={"at": ["close"], "max_open": 1}, exits={"time": "close", "sessions_later": 1},
               costs={"commission_per_contract": 0.5, "slippage_percent": 2, "slippage_dollars": 0.03}, period={"start": "2024-03-25", "end": "2024-03-26"})
    rec = B.run(p, st)
    assert rec["prices"]["used"] == "end_of_day"
    assert rec["status"] == "confirmed", failed(rec)
    assert len(rec["_trades"]) == 2
    assert all(l["price_source"] == "quote" and l["entry_print_ts"] is None for t in rec["_trades"] for l in t["legs"])


def test_a_backtest_on_modeled_prices_is_confirmed_by_the_real_audit(tmp_path):
    st = T.make_store(tmp_path / "m")
    leg = {"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 30}}
    p = T.plan([leg], prices="modeled", entry={"at": ["close"], "max_open": 10}, exits={"time": "close", "sessions_later": 1},
               period={"start": T.DAYS[0].isoformat(), "end": T.DAYS[-1].isoformat()})
    rec = B.run(p, st)
    assert rec["status"] == "confirmed", failed(rec)
    assert rec["_trades"] and all(l["price_source"] == "model" for t in rec["_trades"] for l in t["legs"])


def test_the_audit_still_demands_print_times_on_trade_prints_and_the_right_source_elsewhere():
    leg = {"id": "c", "price_source": "trade_print", "entry_print_ts": None, "entry_print_age_seconds": None}
    t = {"legs": [leg]}
    assert "carries no entry_print_ts" in A._entry_prints(t, 100, 100, "intraday")
    # a leg that says it was priced from a print, in a run on quotes, is not how that mode prices: still a failure
    assert "priced from 'trade_print'" in A._entry_prints(t, 100, 100, "end_of_day")
    assert A._entry_prints({"legs": [{**leg, "price_source": "quote"}]}, 100, 100, "end_of_day") == ""
    assert "carries an entry print time" in A._entry_prints({"legs": [{**leg, "price_source": "model", "entry_print_ts": 40}]}, 100, 100, "modeled")
