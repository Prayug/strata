"""V13 fix (backtest-engine-3): a strike written as a percentage out of the money or as a fixed number is the LISTED strike nearest its
target; when that contract has not traded in the five minutes before the entry the moment is skipped, never filled with a neighbour that
had traded (which the independent audit then rejected, withholding the whole result). SYNTHETIC fixture: every price chosen by hand.
"""
from __future__ import annotations

from datetime import date

import pytest

from tests import fix_a_fixture as fx

MON = date(2024, 3, 4)
NOT_TRADED = "the chosen contract had not traded in the five minutes before the entry"


def store(tmp_path, with_510_early: bool):
    # SPY flat at 500; the index lists the calls 500..520 expiring that day. By 09:35 the 505 and 515 calls have traded; the 510 call
    # (the listed strike nearest 500 * 1.02) trades at 09:35 only when `with_510_early`, otherwise first at 11:00
    prints = [(MON, "09:35", 505, "C", MON, 1.50), (MON, "09:34", 515, "C", MON, 0.20)]
    prints += [(MON, "11:00", k, "C", MON, 0.60) for k in range(500, 521) if k not in (505, 515)]
    if with_510_early:
        prints.append((MON, "09:35", 510, "C", MON, 0.90))
    return fx.build(tmp_path, [MON], lambda d, i: 500.0, prints)


@pytest.mark.parametrize("strike", [{"type": "percent_otm", "percent": 2}, {"type": "fixed", "strike": 510}])
def test_the_listed_strike_asked_for_without_a_recent_trade_is_skipped_not_replaced_by_a_neighbour(tmp_path, strike):
    leg = {"id": "c", "side": "buy", "right": "call", "strike": strike, "expiration": {"days": 0}}
    rec = fx.run(store(tmp_path, False), fx.plan(legs=[leg], entry={"at": ["09:35"]}, exits={"hold_to_expiration": True}), real_audit=True)
    assert rec["status"] == "empty" and not rec.get("_trades")
    assert [(s["reason"], s["count"]) for s in rec["entries"]["skipped"]] == [(NOT_TRADED, 1)]


@pytest.mark.parametrize("strike", [{"type": "percent_otm", "percent": 2}, {"type": "fixed", "strike": 510}])
def test_the_listed_strike_asked_for_with_a_recent_trade_is_taken_and_confirmed(tmp_path, strike):
    leg = {"id": "c", "side": "buy", "right": "call", "strike": strike, "expiration": {"days": 0}}
    rec = fx.run(store(tmp_path, True), fx.plan(legs=[leg], entry={"at": ["09:35"]}, exits={"hold_to_expiration": True}), real_audit=True)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    (t,) = rec["_trades"]
    assert t["legs"][0]["strike"] == 510.0 and t["legs"][0]["entry_price"] == pytest.approx(0.90)
