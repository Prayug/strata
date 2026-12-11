"""Every stored confirmed V12 backtest (library SNAPSHOT, read-only): its stored figures recomputed independently from its
own stored trades with numpy/scipy. Prints only disagreements."""
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy import stats as st

from strata.plan import insight

D = Path(sys.argv[1])
n = bad = 0
for p in sorted((D / "plan_results").glob("*.json")):
    if p.name.endswith(".head.json"):
        continue
    r = json.loads(p.read_text())
    if r.get("kind") != "backtest" or r.get("status") != "confirmed" or not r.get("_trades"):
        continue
    n += 1
    f, ts = r["figures"], r["_trades"]
    pnl = np.array([float(t["pnl"]) for t in ts])
    cap = float(r["plan"]["account"]["capital"])
    want = {"trades": len(pnl), "net_pnl": pnl.sum(), "average_pnl": pnl.mean(), "median_pnl": float(np.median(pnl)), "win_rate_percent": 100 * (pnl > 0).mean(),
            "profit_factor": (pnl[pnl > 0].sum() / -pnl[pnl < 0].sum()) if (pnl < 0).any() else None, "return_percent": 100 * pnl.sum() / cap,
            "commissions": sum(float(t.get("commissions") or 0) for t in ts), "slippage": sum(float(t.get("slippage") or 0) for t in ts)}
    if len(pnl) > 1 and pnl.std() > 0:
        lo, hi = st.t.interval(0.95, len(pnl) - 1, loc=pnl.mean(), scale=st.sem(pnl))
        tt = st.ttest_1samp(pnl, 0)
        want.update(t_stat=tt.statistic, p_value=tt.pvalue)
        if not np.allclose(f["average_pnl_interval_95"], [lo, hi], rtol=1e-9, atol=1e-6):
            bad += 1
            print(p.stem, "average_pnl_interval_95", f["average_pnl_interval_95"], [lo, hi])
    for k, w in want.items():
        g = f.get(k)
        if (g is None) != (w is None) or (g is not None and not math.isclose(float(g), float(w), rel_tol=1e-9, abs_tol=0.006)):
            bad += 1
            print(f"  {p.stem} {k}: stored {g}  recomputed {w}")
    eq = [v for _, v in r["_raw"]["equity"]]
    if eq and not math.isclose(eq[-1] - cap, pnl.sum(), abs_tol=0.01):
        bad += 1
        print(f"  {p.stem}: the account's last value less its capital {eq[-1] - cap:.2f} is not the trades' net {pnl.sum():.2f}")
    c = insight.costs(ts)
    if not math.isclose(c["before_costs"] - c["slippage"] - c["commissions"], c["net"], abs_tol=0.005):
        bad += 1
        print(f"  {p.stem}: costs do not add up")
print(f"stored confirmed backtests checked: {n}; disagreements: {bad}")
