"""SYNTHETIC. (1) optimizer.objective_value for a one-winning-trade configuration; (2) the engine's expectancy_std_err beside its t_stat."""
import numpy as np, polars as pl, math
from datetime import date, timedelta
from strata.optimize import optimizer as O
from strata.analytics import metrics as M
one = {"ok": True, "metrics": {"profit_factor": None, "trades": 1, "net_pnl": 5.0, "calmar": None, "max_drawdown": 0, "cagr": 0.0001}}
good = {"ok": True, "metrics": {"profit_factor": 3.0, "trades": 200, "net_pnl": 40_000.0, "calmar": 4.0, "max_drawdown": -0.05, "cagr": 0.2}}
for obj in ("profit_factor", "calmar"):
    print(obj, "| one winning trade:", O.objective_value(one, obj, 30), O.unbounded_note(one, obj), "| 200 trades:", O.objective_value(good, obj, 30))
def bdays(n):
    out, d = [], date(2015, 1, 5)
    while len(out) < n:
        if d.weekday() < 5: out.append(d)
        d += timedelta(days=1)
    return out
rng = np.random.default_rng(1); days = bdays(60); trades = []
for d in days:
    x = float(rng.standard_normal() * 100)
    for k in range(5):   # five entries a session that move together
        trades.append({"pnl": x + float(rng.standard_normal()), "entry_date": d.isoformat(), "exit_time": d.isoformat() + "T15:59:00-05:00", "max_risk": 500.0, "return_on_risk": 0.0, "holding_minutes": 60,
                       "commissions": 0.0, "slippage": 0.0, "mfe": 0.0, "mae": 0.0, "flags": []})
eq = 100_000 + np.cumsum([sum(t["pnl"] for t in trades if t["entry_date"] == d.isoformat()) for d in days])
daily = pl.DataFrame({"date": days, "equity": eq, "bp_used": [0.0] * 60, "open_positions": [0] * 60, "benchmark": [100.0] * 60})
m = M.compute_metrics(trades, daily, 100_000.0)
print(f"expectancy {m['expectancy']:.2f}  expectancy_std_err {m['expectancy_std_err']:.2f}  -> expectancy/std_err = {m['expectancy']/m['expectancy_std_err']:.2f}   t_stat {m['t_stat']:.2f} ({m['t_stat_method']})  -> the s.e. that t_stat uses = {m['expectancy']/m['t_stat']:.2f}")
