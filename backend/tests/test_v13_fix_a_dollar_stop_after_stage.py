"""V13 fix (backtest-engine-4): a dollar target or stop "per unit" after an exit stage is compared with the profit of the units still
open, not with the whole position's profit (which holds the cash the stage realised) scaled by the units left.
SYNTHETIC fixture (bid = ask quotes chosen by hand), engine configuration path.
"""
from __future__ import annotations

from datetime import date

import pytest

from strata.engine.engine import run_backtest
from tests.helpers import chain, make_store, write_minutes, write_options

D1 = date(2024, 3, 4)


def run(tmp_path, exits: dict, marks):
    st = make_store(tmp_path)
    write_minutes(st, "TST", [D1], lambda d, i: 100.0)
    q = []
    for tm, px in marks:
        q += chain(tm, {(100, "C"): (px, px, 0.5)}, D1)
    write_options(st, "TST", D1, q)
    s = {"name": "long call", "symbol": "TST", "legs": [{"id": "c", "side": "buy", "right": "C", "dte": 0, "strike": {"method": "atm_offset", "value": 0}}],
         "entry": {"conditions": {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "entry_times", "params": {"times": "10:00"}}]}},
         "sizing": {"method": "fixed", "contracts": 4}, "exits": {"stages": [{"name": "half", "profit_pct": 50, "close_pct": 50}], **exits}}
    res = run_backtest({"start": D1.isoformat(), "end": D1.isoformat(), "strategies": [s], "execution": {"commission_per_contract": 0}}, store=st)
    (t,) = res.trades
    return t


def test_a_dollar_stop_after_a_profitable_stage_stops_the_units_left_when_they_lose_that_much_each(tmp_path):
    # 4 calls at 1.00; 11:00 the stage sells 2 at 1.50 (+100); 12:00 the 2 left are at 0.60, -40 each, beyond the 30 a unit stop
    t = run(tmp_path, {"profit_target": {"enabled": False}, "stop_loss": {"enabled": True, "mode": "dollars", "value": 30}},
            [("10:00", 1.00), ("11:00", 1.50), ("12:00", 0.60), ("13:00", 0.20), ("15:30", 0.20)])
    assert [(x["stage"], x["units"]) for x in t["stage_exits"]] == [("half", 2)]
    assert t["exit_reason"] == "stop_loss" and t["exit_time"][11:16] == "12:00"
    assert t["pnl"] == pytest.approx(100 + 2 * (0.60 - 1.00) * 100)


def test_a_dollar_target_after_a_profitable_stage_waits_for_the_units_left_to_earn_that_much_each(tmp_path):
    # target 60 a unit: at 12:00 the 2 calls left are at 1.40 (+40 each, +180 for the whole position, which is more than 60 x 2 but
    # not 60 a unit open); at 13:00 they are at 1.70 (+70 each): the target is reached then
    t = run(tmp_path, {"profit_target": {"enabled": True, "mode": "dollars", "value": 60}, "stop_loss": {"enabled": False}},
            [("10:00", 1.00), ("11:00", 1.50), ("12:00", 1.40), ("13:00", 1.70), ("15:30", 1.70)])
    assert t["exit_reason"] == "profit_target" and t["exit_time"][11:16] == "13:00"
    assert t["pnl"] == pytest.approx(100 + 2 * 0.70 * 100)
