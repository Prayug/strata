"""V13 fix (backtest-engine-2): the engine pays no dividend on shares held in a position; the record now says so, with the ex-dates
and the dollars left out (block `dividends_left_out`, a note, docs/PLAN_BACKTEST.md section 8). No figure includes them.
SYNTHETIC fixture (tests/test_v11_backtest.py) with a made-up dividend of 1.50 a share.
"""
from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from strata.plan import backtest as B
from tests import test_v11_backtest as T


def covered_call(store, start="2024-03-25", end="2024-03-28"):
    sold = {"id": "c", "side": "sell", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 1}}
    p = T.plan([sold], shares=100, entry={"at": ["10:00"], "max_open": 1}, exits={"hold_to_expiration": True}, period={"start": start, "end": end})
    return B.run(p, store, auditor=T.stub_audit)


def test_shares_held_over_an_ex_dividend_date_have_the_dividend_left_out_said_with_its_dollars(tmp_path):
    st = T.make_store(tmp_path / "m")
    # ex-date Tue 2024-03-26: the first covered call (entered Mon 10:00, settled Tue 16:00) held 100 shares at Monday's close
    st.write_corporate_actions("SPY", pl.DataFrame({"ex_date": [date(2024, 3, 26), date(2024, 3, 28)], "action": ["dividend", "dividend"],
                                                    "ratio": [None, None], "amount": [1.50, 2.00]}))
    rec = covered_call(st)
    t = T.by_day(rec)
    assert sorted(t) == ["2024-03-25", "2024-03-27"]
    dv = rec["dividends_left_out"]
    # Thu 03-28 is the second call's expiration day: it was entered Wed 10:00 and held at Wednesday's close, so it is owed 2.00 too
    assert dv["counted_in_figures"] is False and dv["trades"] == 2 and dv["ex_dates"] == 2
    assert dv["dollars"] == pytest.approx(100 * 1.50 + 100 * 2.00)
    assert dv["examples"][0] == {"trade": t["2024-03-25"]["id"], "ex_date": "2024-03-26", "shares": 100.0, "per_share": 1.5, "dollars": 150.0}
    assert any(n.startswith("Dividends are not counted: 2 trades held shares over an ex-dividend date") and "$350.00" in n for n in rec["notes"])


def test_shares_sold_before_the_ex_date_or_no_shares_at_all_leave_nothing_out(tmp_path):
    st = T.make_store(tmp_path / "m")
    # ex-date Mon 2024-03-25: the holder of record held at Friday's close, before any position of the period was opened
    st.write_corporate_actions("SPY", pl.DataFrame({"ex_date": [date(2024, 3, 25)], "action": ["dividend"], "ratio": [None], "amount": [1.50]}))
    rec = covered_call(st)
    assert rec["dividends_left_out"]["trades"] == 0 and not any("Dividends" in n for n in rec["notes"])
    calls = B.run(T.plan([T.CALL], period={"start": "2024-03-25", "end": "2024-03-26"}), st, auditor=T.stub_audit)
    assert calls["dividends_left_out"]["trades"] == 0
