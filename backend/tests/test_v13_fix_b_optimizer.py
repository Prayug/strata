"""The optimizer's ranking of configurations whose objective has no value because they are as good as it gets (hand-made,
synthetic metrics): no losing trade (profit factor) or no drawdown (Calmar) ranks first, not last, and a drawdown or CAGR of
exactly 0 is a point of the return/drawdown front."""
from __future__ import annotations

import numpy as np

from strata.optimize import optimizer as O
from strata.optimize.overfitting import pareto_front

A = {"ok": True, "metrics": {"trades": 40, "net_pnl": 2000.0, "profit_factor": None, "max_drawdown": 0.0, "calmar": None, "cagr": 0.1329}}
B = {"ok": True, "metrics": {"trades": 40, "net_pnl": 500.0, "profit_factor": 1.5, "max_drawdown": -0.001, "calmar": 31.97, "cagr": 0.0319}}
NONE = {"ok": True, "metrics": {"trades": 0, "net_pnl": 0.0, "profit_factor": None, "max_drawdown": 0.0, "calmar": None, "cagr": 0.0}}
LOST = {"ok": True, "metrics": {"trades": 5, "net_pnl": -50.0, "profit_factor": None, "max_drawdown": 0.0, "calmar": None, "cagr": -0.01}}


def test_no_losing_trade_and_no_drawdown_rank_first():
    for objective in ("profit_factor", "calmar"):
        scores = [O.objective_value(r, objective, 1) for r in (A, B)]
        assert scores[0] > scores[1] and np.isfinite(scores[0])
    assert O.unbounded_note(A, "profit_factor") == "no losing trade" and O.unbounded_note(A, "calmar") == "no drawdown"


def test_a_missing_objective_without_a_gain_is_still_last():
    for r in (NONE, LOST):
        assert O.objective_value(r, "profit_factor", 1) == -np.inf and O.objective_value(r, "calmar", 1) == -np.inf
    assert O.objective_value({"ok": False}, "calmar", 1) == -np.inf


def test_a_drawdown_of_zero_is_on_the_front():
    cg = np.array([O._or_nan(r["metrics"]["cagr"]) for r in (A, B)])
    dd = np.array([O._or_nan(r["metrics"]["max_drawdown"]) for r in (A, B)])
    assert pareto_front(cg, dd) == [0]
