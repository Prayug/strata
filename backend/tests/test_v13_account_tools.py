"""V13 account tools: the adapter from stored backtest trades to a trade path, and the three tools in plain JSON.
The stored trades here are synthetic, written in the shape the engine stores (see strata/engine/engine.py)."""
from __future__ import annotations

import json

import pytest

from strata.account import tools as AT
from strata.plan.toolkit import ResultStore, Toolkit, ToolError


def stored_trade(n: int, day: str, pnl: float, mfe: float, mae: float, units: int = 1) -> dict:
    return {"id": n, "entry_time": f"{day}T09:35:00-05:00", "exit_time": f"{day}T15:30:00-05:00", "pnl": pnl, "commissions": 1.4 * units, "slippage": 0.8 * units,
            "mfe": mfe, "mae": mae, "units": units,
            "legs": [{"kind": "option", "contracts": units, "side": "buy"}, {"kind": "option", "contracts": units, "side": "sell"}]}


class FakeToolkit:
    """Only what the account tools use of a Toolkit: reading stored results."""
    _trades = Toolkit._trades

    def __init__(self, root):
        self.results = ResultStore(root / "plan_results")
        self.runs_dir = root / "results"


@pytest.fixture
def tk(tmp_path):
    (tmp_path / "plan_results").mkdir()
    days = ["2025-03-03", "2025-03-04", "2025-03-05", "2025-03-06", "2025-03-07", "2025-03-10", "2025-03-11", "2025-03-12"]
    trades = [stored_trade(i + 1, d, (150 if i % 3 else -90), 180, -120, units=2) for i, d in enumerate(days)]
    (tmp_path / "plan_results" / "aaaaaaaaaaaa.json").write_text(json.dumps({"kind": "backtest", "status": "confirmed", "reading": "synthetic", "_trades": trades}))
    (tmp_path / "plan_results" / "bbbbbbbbbbbb.json").write_text(json.dumps({"kind": "backtest", "status": "withheld", "_trades": trades}))
    return FakeToolkit(tmp_path)


RULES = {"starting_balance": 25000, "profit_target": 400, "drawdown": {"kind": "trailing_end_of_day", "amount": 500}}


def test_stored_trades_become_mae_mfe_trade_paths_on_the_new_york_exit_date():
    t = AT.trades_from_stored([stored_trade(7, "2025-03-03", 50.0, 80.0, -30.0, units=3), {"id": 8, "pnl": None}])
    assert len(t) == 1
    t = t[0]
    assert t["entry_time"] == "2025-03-03T14:35:00+00:00" and t["exit_time"] == "2025-03-03T20:30:00+00:00" and t["trade_date"] == "2025-03-03"
    assert t["contracts"] == 6 and t["costs"] == pytest.approx(6.6) and t["mfe"] == 80 and t["mae"] == -30 and t["source_trade"] == 7
    assert "marks" not in t


def test_mfe_and_mae_are_clipped_to_their_sides():
    t = AT.trades_from_stored([stored_trade(1, "2025-03-03", -50.0, -10.0, 5.0)])[0]
    assert t["mfe"] == 0 and t["mae"] == 0


def test_account_simulate_on_a_stored_result(tk):
    out = AT.account_simulate(tk, RULES, result_id="aaaaaaaaaaaa")
    assert out["input"]["source"] == "stored backtest aaaaaaaaaaaa" and "mae/mfe only" in out["input"]["level_of_detail"]
    assert out["level_of_detail"] == "mae_mfe"
    json.dumps(out)


def test_account_pass_rate_and_monte_carlo_on_a_stored_result(tk):
    pr = AT.account_pass_rate(tk, RULES, result_id="aaaaaaaaaaaa", sizes=[1, 2])
    assert pr["starts"] == 8 and len(pr["sensitivity"]["size"]) == 2
    mc = AT.account_monte_carlo(tk, RULES, result_id="aaaaaaaaaaaa", method="block_days", n_sims=50, horizon_days=40, block_days=2)
    assert mc["status"] == "ok" and mc["method"] == "block_days"
    pm = AT.account_monte_carlo(tk, RULES, method="parametric", n_sims=50, win_rate=0.5, avg_win=100, avg_loss=80)
    assert pm["input"]["source"].startswith("parametric")
    json.dumps([pr, mc, pm])


def test_tools_refuse_withheld_results_and_bad_arguments(tk):
    with pytest.raises(ToolError) as e:
        AT.account_simulate(tk, RULES, result_id="bbbbbbbbbbbb")
    assert "withheld" in str(e.value.args)
    with pytest.raises(ToolError):
        AT.account_simulate(tk, RULES, trades=[], result_id="aaaaaaaaaaaa")
    with pytest.raises(ToolError) as e:
        AT.account_simulate(tk, {"starting_balance": 1000, "target": 5}, result_id="aaaaaaaaaaaa")
    assert e.value.kind == "invalid_arguments"
    with pytest.raises(ToolError):
        AT.account_simulate(tk, RULES, trades=[{"pnl": 5}])
    with pytest.raises(ToolError):
        AT.account_monte_carlo(tk, RULES, method="bootstrap", result_id="aaaaaaaaaaaa")


def test_tool_specs_name_only_arguments_the_functions_take():
    import inspect
    for spec in AT.ACCOUNT_TOOLS:
        fn = getattr(AT, spec["name"])
        params = set(inspect.signature(fn).parameters) - {"tk"}
        assert set(spec["parameters"]["properties"]) == params, spec["name"]


def test_arguments_of_the_wrong_type_are_refused_not_raised(tk):
    with pytest.raises(ToolError):
        AT.account_simulate(tk, RULES, result_id="aaaaaaaaaaaa", size="big")
    with pytest.raises(ToolError):
        AT.account_monte_carlo(tk, RULES, method="parametric", n_sims=[3], win_rate=0.5, avg_win=1, avg_loss=1)
    with pytest.raises(ToolError):
        AT.account_monte_carlo(tk, RULES, method="parametric", n_sims=20000, horizon_days=5000, win_rate=0.5, avg_win=1, avg_loss=1)
