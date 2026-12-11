"""Stored confirmed V12 backtests (library SNAPSHOT, read-only): which pages say the 95% range of the average trade does not
include zero, and what the trades look like (skew, share of winners, the worst trade against the largest loss the position
can have). A range above zero from a sample that never saw a loss near the maximum is the short-option pattern."""
import json
import sys
from pathlib import Path

import numpy as np
from scipy import stats as st

D = Path(sys.argv[1])
n = excl = 0
for p in sorted((D / "plan_results").glob("*.json")):
    if p.name.endswith(".head.json"):
        continue
    r = json.loads(p.read_text())
    if r.get("kind") != "backtest" or r.get("status") != "confirmed" or not r.get("_trades"):
        continue
    n += 1
    f = r["figures"]
    iv = f.get("average_pnl_interval_95")
    pnl = np.array([float(t["pnl"]) for t in r["_trades"]])
    if not iv or iv[0] <= 0 <= iv[1]:
        continue
    excl += 1
    sells = any(l.get("side") == "sell" for t in r["_trades"] for l in t.get("legs") or [])
    print(f"  {p.stem}: {len(pnl)} trades, average {pnl.mean():+.2f}, range {iv[0]:+.2f} to {iv[1]:+.2f}, p {f.get('p_value'):.3g}, winners {100 * (pnl > 0).mean():.0f}%, "
          f"skew {st.skew(pnl):+.2f}, worst trade {pnl.min():+.2f}, largest possible loss {f.get('largest_max_loss')}, sells options: {sells}")
print(f"stored confirmed backtests: {n}; pages saying the 95% range does not include zero: {excl}")
