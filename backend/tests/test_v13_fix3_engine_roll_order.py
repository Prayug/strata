"""V13 fix 3, review E5: a roll's new position is opened in its strategy's entry phase, after every strategy's exits of that minute, so
whether it fits the account does not depend on the order of the strategies (the two-pass tick's promise). SYNTHETIC fixture (bid = ask
quotes chosen by hand), engine configuration path (plans have no rolls).

TST at 100 until 11:00, then 98. Account 210 dollars.
  "roller": buys the 100 call at 1.00 at 10:00 (cash 110 left); a roll when it has lost 40% of its premium. At 11:00 the 100 call is
            at 0.50 (-50%): it is closed (+50) and the call at the money now, 98, is bought again at 1.00 (100 dollars).
  "put":    buys the 100 put at 1.00 at 10:00 (cash 10 left); a time exit at 11:00, where the put is at 2.50 (+250).
At 11:00 the roller's re-entry needs 100 dollars. After its own close the account holds 60 in cash; after the put's exit too, 310.
Before the fix the re-entry was made inside the exit pass: with the roller listed first it was rejected (the put had not been sold
yet), with the put first it was made. Right: made in both orders.
"""
from __future__ import annotations

from datetime import date

import pytest

from strata.engine.engine import run_backtest
from tests.helpers import chain, make_store, write_minutes, write_options

D1 = date(2024, 3, 4)
ON = {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "entry_times", "params": {"times": "10:00"}}]}
OFF = {"profit_target": {"enabled": False}, "stop_loss": {"enabled": False}}
ROLLER = {"name": "roller", "symbol": "TST", "legs": [{"id": "c", "side": "buy", "right": "C", "dte": 0, "strike": {"method": "atm_offset", "value": 0}}],
          "entry": {"conditions": ON, "max_entries_per_day": 1}, "sizing": {"method": "fixed", "contracts": 1},
          "exits": {**OFF, "roll": {"enabled": True, "trigger": "loss_pct", "value": 40, "max_rolls": 1}}}
PUT = {"name": "put", "symbol": "TST", "legs": [{"id": "p", "side": "buy", "right": "P", "dte": 0, "strike": {"method": "atm_offset", "value": 0}}],
       "entry": {"conditions": ON, "max_entries_per_day": 1}, "sizing": {"method": "fixed", "contracts": 1},
       "exits": {**OFF, "time_exit": {"enabled": True, "time": "11:00"}}}


def run(tmp_path, strategies):
    st = make_store(tmp_path)
    write_minutes(st, "TST", [D1], lambda d, i: 100.0 if i < 89 else 98.0)  # the bar ending 11:00 (index 89) closes at 98
    q = chain("10:00", {(100, "C"): (1.00, 1.00, 0.5), (100, "P"): (1.00, 1.00, -0.5), (98, "C"): (2.00, 2.00, 0.6), (98, "P"): (0.40, 0.40, -0.4)}, D1)
    q += chain("11:00", {(100, "C"): (0.50, 0.50, 0.4), (100, "P"): (2.50, 2.50, -0.6), (98, "C"): (1.00, 1.00, 0.5), (98, "P"): (1.00, 1.00, -0.5)}, D1, underlying=98.0)
    q += chain("15:30", {(100, "C"): (0.05, 0.05, 0.1), (100, "P"): (2.00, 2.00, -0.9), (98, "C"): (0.20, 0.20, 0.3), (98, "P"): (0.20, 0.20, -0.3)}, D1, underlying=98.0)
    write_options(st, "TST", D1, q)
    cfg = {"start": D1.isoformat(), "end": D1.isoformat(), "strategies": strategies, "execution": {"commission_per_contract": 0},
           "capital": {"initial_capital": 210.0}}
    return run_backtest(cfg, store=st)


@pytest.mark.parametrize("order", ["roller_first", "put_first"])
def test_a_rolls_new_position_is_opened_after_every_strategys_exits_whatever_the_order(tmp_path, order):
    res = run(tmp_path, [ROLLER, PUT] if order == "roller_first" else [PUT, ROLLER])
    by = sorted((t["strategy"], t["exit_reason"], t["legs"][0]["strike"], t["entry_time"][11:16]) for t in res.trades)
    # the roller's first position closed by the roll, its new 98 call opened at 11:00 (and held to expiration), the put sold at 11:00
    assert by == [("put", "time_exit", 100.0, "10:00"), ("roller", "expiration", 98.0, "11:00"), ("roller", "roll", 100.0, "10:00")], by
