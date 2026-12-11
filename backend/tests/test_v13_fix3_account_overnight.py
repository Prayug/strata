"""V13 fix3 (review lab-account M4): a position entered on an earlier trading day than the one it counts toward spans days.
Under a daily loss limit (or an end-of-day trailing drawdown) the account that took one is not decided, because where its
unrealised loss stood when the entry day ended is not recorded. Every trade here is SYNTHETIC."""
from __future__ import annotations

import pytest

from strata.account import tools as AT
from strata.account.simulate import PathError, compile_path, simulate

S = 50000
# synthetic stored backtest trades (New York times): b loses 800 on 03-03; a is entered 15:30 on 03-03 and closed 10:00 on 03-04,
# worst unrealised -700, result +200
STORED = [{"id": "a", "entry_time": "2025-03-03T15:30:00-05:00", "exit_time": "2025-03-04T10:00:00-05:00", "pnl": 200.0, "mae": -700.0, "mfe": 300.0,
           "legs": [{"kind": "option", "contracts": 1}]},
          {"id": "b", "entry_time": "2025-03-03T10:00:00-05:00", "exit_time": "2025-03-03T11:00:00-05:00", "pnl": -800.0, "mae": -800.0, "mfe": 0.0,
           "legs": [{"kind": "option", "contracts": 1}]}]
DLL = {"starting_balance": S, "daily_loss_limit": {"amount": 1000, "on_breach": "fail"}}


def test_the_adapter_gives_the_new_york_session_date_of_the_entry():
    path = AT.trades_from_stored(STORED)
    a = next(t for t in path if t["source_trade"] == "a")
    assert (a["entry_trade_date"], a["trade_date"]) == ("2025-03-03", "2025-03-04")
    assert compile_path(path).spanning_days == 1


def test_overnight_trade_under_a_daily_loss_limit_is_not_decided():
    # by hand: if the -700 came before the 03-03 close, 03-03 stood at -800 - 700 = -1,500 and the account failed (limit 1,000);
    # if it came on 03-04 it did not. The old code put the trade wholly on 03-04 and printed decided True, status unresolved.
    o = simulate(DLL, AT.trades_from_stored(STORED))
    assert o["decided"] is False and o["status"] == "not_decided"
    assert any("earlier trading day" in w for w in o["why_not_decided"])
    assert any("span trading days" in n for n in o["notes"])


def test_overnight_trade_under_a_static_drawdown_alone_stays_decided():
    # a static threshold does not depend on the day: -800 then -700 unrealised = 48,500 > 47,000 either way; the trades do not overlap
    o = simulate({"starting_balance": S, "drawdown": {"kind": "static", "amount": 3000}}, AT.trades_from_stored(STORED))
    assert o["decided"] is True and o["status"] == "unresolved" and o["balance"] == 49400.0


def test_overnight_trade_under_an_end_of_day_trailing_drawdown_is_not_decided():
    o = simulate({"starting_balance": S, "drawdown": {"kind": "trailing_end_of_day", "amount": 3000}}, AT.trades_from_stored(STORED))
    assert o["decided"] is False


def test_a_trade_entered_and_closed_on_its_trade_date_is_unchanged():
    # a futures trade entered 18:30 New York on 03-03 belongs to trade date 03-04 (futures trade dates begin at 18:00 the evening
    # before); with entry_trade_date equal to trade_date it does not span days and the account is decided as before
    path = [{"entry_time": "2025-03-03T23:30:00+00:00", "exit_time": "2025-03-04T15:00:00+00:00", "trade_date": "2025-03-04", "entry_trade_date": "2025-03-04",
             "pnl": -300.0, "contracts": 1, "mae": -900.0, "mfe": 0.0}]
    o = simulate(DLL, path)
    assert compile_path(path).spanning_days == 0
    assert o["decided"] is True and o["status"] == "unresolved" and o["balance"] == 49700.0


def test_an_entry_trade_date_after_the_trade_date_is_refused():
    with pytest.raises(PathError, match="entry_trade_date"):
        compile_path([{"entry_time": "2025-03-03T15:00:00Z", "exit_time": "2025-03-03T16:00:00Z", "trade_date": "2025-03-03",
                       "entry_trade_date": "2025-03-04", "pnl": 1.0}])


def test_a_stored_futures_backtest_carries_the_engines_entry_trade_date():
    # synthetic futures record: entered 15:00 New York on trade date 03-03, closed 10:00 on trade date 03-04 (held over the 18:00 roll)
    rec = {"asset_class": "future", "status": "ok",
           "_trades": [{"id": "f1", "entry_time": "2025-03-03T20:00:00+00:00", "exit_time": "2025-03-04T15:00:00+00:00", "trade_date": "2025-03-04",
                        "entry_trade_date": "2025-03-03", "pnl": 100.0, "costs": 4.0, "contracts": 1, "mae": -600.0, "mfe": 200.0, "marks": None}]}

    class Tk:
        def _trades(self, rid):
            return rec["_trades"], rec

    path, src = AT._path_of(Tk(), None, "synthetic")
    assert path[0]["entry_trade_date"] == "2025-03-03"
    assert compile_path(path).spanning_days == 1
