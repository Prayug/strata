"""V13 fix 3, review E4: a trailing stop in dollars "a unit" after an exit stage is armed and fired by the profit of ONE unit open, not
by the whole position's peak (which holds the cash the stage realised) against `activate` times the fewer units left. Without a stage
nothing changes. SYNTHETIC fixture (bid = ask quotes chosen by hand), engine configuration path (plans have no stages).

4 calls bought at 1.00. At 11:00 they are at 1.50: the stage (+50% of premium) sells 2 (+50 each, +100 realised). Trailing stop in
dollars: activate 80 a unit, trail 30 a unit.
"""
from __future__ import annotations

from datetime import date

import pytest

from strata.engine.engine import run_backtest
from tests.helpers import chain, make_store, write_minutes, write_options

D1 = date(2024, 3, 4)
TRAIL = {"enabled": True, "mode": "dollars", "activate": 80, "trail": 30}
OFF = {"profit_target": {"enabled": False}, "stop_loss": {"enabled": False}}
STAGE = {"stages": [{"name": "half", "profit_pct": 50, "close_pct": 50}]}


def run(tmp_path, exits: dict, marks):
    st = make_store(tmp_path)
    write_minutes(st, "TST", [D1], lambda d, i: 100.0)  # the underlying at 100 all day: the 100 call expires worthless
    q = []
    for tm, px in marks:
        q += chain(tm, {(100, "C"): (px, px, 0.5)}, D1)
    write_options(st, "TST", D1, q)
    s = {"name": "long call", "symbol": "TST", "legs": [{"id": "c", "side": "buy", "right": "C", "dte": 0, "strike": {"method": "atm_offset", "value": 0}}],
         "entry": {"conditions": {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "entry_times", "params": {"times": "10:00"}}]}},
         "sizing": {"method": "fixed", "contracts": 4}, "exits": {"trailing_stop": TRAIL, **OFF, **exits}}
    res = run_backtest({"start": D1.isoformat(), "end": D1.isoformat(), "strategies": [s], "execution": {"commission_per_contract": 0}}, store=st)
    (t,) = res.trades
    return t


def test_the_cash_a_stage_realised_does_not_arm_a_dollar_trailing_stop_no_unit_reached(tmp_path):
    # 12:00 at 1.15 (+15 a unit), 13:00 and 15:30 at 1.60 (+60 a unit): no unit ever gains 80, so the stop is never armed. The old rule
    # compared the whole position's peak, 200 at 11:00, with 80 x 2 units left and fired at 12:00 (gave back 200 - 130 = 70 >= 60)
    t = run(tmp_path, STAGE, [("10:00", 1.00), ("11:00", 1.50), ("12:00", 1.15), ("13:00", 1.60), ("15:30", 1.60)])
    assert [(x["stage"], x["units"]) for x in t["stage_exits"]] == [("half", 2)]
    assert t["exit_reason"] == "expiration"
    assert t["pnl"] == pytest.approx(100 + 2 * (0.0 - 1.00) * 100)  # +100 from the stage, the 2 left expire worthless: -100


def test_a_unit_that_gains_the_activation_after_a_stage_and_gives_back_the_trail_is_stopped(tmp_path):
    # 12:00 at 1.90: +90 a unit >= 80, armed; 13:00 at 1.55: +55, gave back 35 >= 30 a unit: stopped at 13:00
    t = run(tmp_path, STAGE, [("10:00", 1.00), ("11:00", 1.50), ("12:00", 1.90), ("13:00", 1.55), ("15:30", 1.55)])
    assert t["exit_reason"] == "trailing_stop" and t["exit_time"][11:16] == "13:00"
    assert t["pnl"] == pytest.approx(100 + 2 * 0.55 * 100)
    assert "a unit" in " ".join(str(e.get("text")) for e in t.get("exit_explain") or [])


def test_without_a_stage_the_dollar_trailing_stop_is_unchanged(tmp_path):
    # the same quotes, no stage: the best is +60 a unit (240 for 4 units), never 80 x 4 = 320: never armed, the 4 calls expire
    t = run(tmp_path, {}, [("10:00", 1.00), ("11:00", 1.50), ("12:00", 1.15), ("13:00", 1.60), ("15:30", 1.60)])
    assert t["exit_reason"] == "expiration" and t["pnl"] == pytest.approx(-400.0)
    assert "trail_peak_unit" not in (t.get("meta") or {})  # nothing new is written into a record without stages
    # armed and fired as before: +90 a unit at 12:00 (360 >= 320), back to +55 at 13:00 (gave back 140 >= 120)
    t = run(tmp_path / "b", {}, [("10:00", 1.00), ("11:00", 1.50), ("12:00", 1.90), ("13:00", 1.55), ("15:30", 1.55)])
    assert t["exit_reason"] == "trailing_stop" and t["exit_time"][11:16] == "13:00" and t["pnl"] == pytest.approx(4 * 0.55 * 100)
