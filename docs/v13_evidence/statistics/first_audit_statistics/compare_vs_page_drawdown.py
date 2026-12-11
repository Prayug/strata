"""For every stored confirmed V12 backtest (library SNAPSHOT, read-only): the maximum drawdown the comparison page gives
(strata.plan.compare.scope_figures: realised profit summed by ENTRY date) against the one its own result page gives
(figures.max_drawdown_dollars: the daily account, positions marked). Same backtest, same name, two numbers?"""
import json
import sys
from pathlib import Path

from strata.plan import compare as CP

D = Path(sys.argv[1])
n = diff = 0
for p in sorted((D / "plan_results").glob("*.json")):
    if p.name.endswith(".head.json"):
        continue
    r = json.loads(p.read_text())
    if r.get("kind") != "backtest" or r.get("status") != "confirmed" or not r.get("_trades"):
        continue
    n += 1
    page = (r.get("figures") or {}).get("max_drawdown_dollars")
    cmp_ = CP.scope_figures(CP.rows_of(r)[0])["max_drawdown_dollars"]
    if page is None or abs(page - cmp_) > 0.005:
        diff += 1
        hold = max((float(t.get("holding_minutes") or 0) for t in r["_trades"]), default=0)
        print(f"  {p.stem}: result page {page}, comparison page {cmp_:.2f}  (trades {len(r['_trades'])}, longest hold {hold:.0f} min)")
print(f"stored confirmed backtests with trades: {n}; where the two pages give a different maximum drawdown: {diff}")
