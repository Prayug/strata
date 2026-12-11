"""strata.optimize.optimizer: a configuration with NO losing trade, or with NO drawdown, is ranked last instead of first, and is
left off the return/drawdown front. Synthetic fixtures; the ranking lines are optimizer.py:385-390 used as they are written."""
import math
from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import polars as pl

from strata.analytics.metrics import compute_metrics
from strata.optimize import optimizer as OP


def run(pnls: list[float], initial: float = 100_000.0) -> dict:
    """An engine-shaped result for a rule that makes one trade a session with these profits (closed the same day)."""
    days, d = [], date(2024, 1, 2)
    while len(days) < len(pnls):
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    eq = initial + np.cumsum(pnls)
    daily = pl.DataFrame({"date": days, "equity": eq, "bp_used": [500.0] * len(pnls), "open_positions": [0] * len(pnls), "benchmark": [470.0 + i for i in range(len(pnls))]})
    trades = [{"pnl": p, "max_risk": 500.0, "return_on_risk": p / 500.0, "holding_minutes": 60, "commissions": 1.3, "slippage": 1.0, "mfe": 0.0, "mae": 0.0, "flags": []} for p in pnls]
    m = compute_metrics(trades, daily, initial)
    keep = ["net_pnl", "total_return", "cagr", "sharpe", "sortino", "calmar", "max_drawdown", "win_rate", "profit_factor", "expectancy", "trades"]
    return {"ok": True, "metrics": {k: m.get(k) for k in keep}, "returns": (eq / np.r_[initial, eq[:-1]] - 1).tolist()}


A = run([50.0] * 40)                                    # 40 trades, every one a $50 winner: no loss, no drawdown
B = run(([50.0] * 3 + [-100.0]) * 10)                   # 30 winners of $50, 10 losers of $100
C = run(([60.0] * 2 + [-100.0]) * 13 + [60.0])          # worse still
names = ["A: 40 winners, no loser", "B: 30 winners, 10 losers", "C: 27 winners, 13 losers"]
for n, r in zip(names, (A, B, C)):
    m = r["metrics"]
    print(f"{n}: net {m['net_pnl']:+.0f}  profit_factor {m['profit_factor']}  max_drawdown {m['max_drawdown']}  calmar {m['calmar']}  cagr {m['cagr']:.4f}")

for objective in ("profit_factor", "calmar"):
    results = [A, B, C]
    # optimizer.py:385-390
    scores_arr = np.array([OP.objective_value(r, objective, 30) for r in results])
    trades_arr = np.array([(r.get("metrics") or {}).get("trades") or 0 for r in results])
    eligible = np.where(trades_arr >= 30, scores_arr, -np.inf)
    order = np.argsort(-np.where(np.isfinite(eligible), eligible, -1e18))
    best_i = int(order[0])
    print(f"\nobjective {objective!r}: scores {scores_arr.tolist()}")
    print(f"  best configuration observed: {names[best_i]}")
    print(f"  best configuration expected: {names[0]}  (it has no loss at all, so its {objective} is unbounded, not missing)")

# the return / drawdown front (optimizer.py:451-453), through analyse()
rows = [{"params": {"x": i}, "result": r, "phase": "in_sample"} for i, r in enumerate((A, B, C))]
oc = SimpleNamespace(objective="cagr", method="grid", validation="none", prior_trials=0, min_trades=30)
space = [OP.ParamSpec(path="x", kind="int", values=[0, 1, 2])]
scores = np.array([OP.objective_value(r, "cagr", 30) for r in (A, B, C)])
out = OP.analyse(oc, space, rows, scores, np.full(3, np.nan), int(np.argmax(scores)), [], [], 0.0)
print(f"\nreturn/drawdown front observed: configurations {out['pareto']}")
print("return/drawdown front expected: [0]  (A has the highest return AND the smallest drawdown: it dominates B and C)")
