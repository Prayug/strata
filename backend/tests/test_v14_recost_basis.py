"""Other costs may be recalculated from a record's trades only when they cannot move an exit (strata.plan.compare.recostable). A percent target or
stop of a position whose recorded premiums cancel to 0.00 is measured against the largest loss, and that holds the slippage of the entry: V13
recalculated such a record (7.20 a trade) where a new run at the same costs leaves at another minute (16.40). SYNTHETIC two-session store."""
from __future__ import annotations

from datetime import date

import pytest

from strata.plan import compare as C
from tests import fix_a_fixture as fx

DAYS = [date(2024, 3, 5), date(2024, 3, 6)]


def _leg(i, side, right, strike):
    return {"id": i, "side": side, "right": right, "strike": strike, "expiration": {"days": 0}}


LEGS = [_leg("lc", "buy", "call", {"type": "atm"}), _leg("sp", "sell", "put", {"type": "atm"}),
        _leg("lp", "buy", "put", {"type": "from_leg", "leg": "sp", "points": -2}), _leg("sc", "sell", "call", {"type": "from_leg", "leg": "lc", "points": 2})]


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    at = {(500, "C"): {571: 1.00, 700: 1.60, 720: 1.62, 740: 1.70, 760: 1.90}, (500, "P"): {571: 1.00}, (498, "P"): {571: 0.50}, (502, "C"): {571: 0.50}}
    rows = []
    for d in DAYS:
        for (k, r), prices in at.items():
            px = None
            for m in range(571, 961):
                px = prices.get(m, px)
                rows.append((d, fx.hm(m), k, r, d, px))
    return fx.build(tmp_path_factory.mktemp("even"), DAYS, lambda d, i: 500.0, rows)


def _run(store, slippage, **exits):
    return fx.run(store, fx.plan(legs=LEGS, entry={"at": ["10:00"]}, exits={**exits, "time": "15:00"}, costs={"commission_per_contract": 0, "slippage_percent": slippage}), real_audit=True)


def test_a_percent_target_on_a_premium_of_zero_is_not_recalculated_at_other_costs(store):
    here, there = _run(store, 0, profit_target={"percent": 30}), _run(store, 8, profit_target={"percent": 30})
    assert [t["exit_time"][11:16] for t in here["_trades"]] != [t["exit_time"][11:16] for t in there["_trades"]]  # the costs moved the exit
    ok, why = C.recostable(here)
    assert not ok and "0.00" in why, (ok, [round(r["pnl"], 2) for r in C.recost(here, 0, 8, 0)], [round(t["pnl"], 2) for t in there["_trades"]])


def test_a_dollar_target_on_a_premium_of_zero_still_is(store):
    here, there = _run(store, 0, profit_target={"dollars": 60}), _run(store, 8, profit_target={"dollars": 60})
    assert C.recostable(here)[0]
    assert [round(r["pnl"], 2) for r in C.recost(here, 0, 8, 0)] == [round(t["pnl"], 2) for t in there["_trades"]]
