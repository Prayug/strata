"""Derived figures quoted in answers that are not stored as such (per-year sums, without best/worst trades, month-end equity), from the stored trades."""
import numpy as np, sys
from collections import defaultdict
from vlib import result
for rid in sys.argv[1:]:
    r = result(rid); T = r.get("_trades") or []
    if not T: print(rid, "no trades", r.get("status")); continue
    pn = np.array([t["pnl"] for t in T]); yr = defaultdict(float); yn = defaultdict(int)
    for t in T:
        y = (t.get("entry_date") or t.get("trade_date"))[:4]; yr[y] += t["pnl"]; yn[y] += 1
    s = np.sort(pn); eq = np.cumsum(pn)
    print(f"{rid}: n={len(pn)} net={pn.sum():.2f} by_year={{{', '.join(f'{y}: {v:.2f} ({yn[y]})' for y, v in sorted(yr.items()))}}} "
          f"w/o worst1={pn.sum()-s[0]:.2f} w/o worst3={pn.sum()-s[:3].sum():.2f} w/o best1={pn.sum()-s[-1]:.2f} w/o best3={pn.sum()-s[-3:].sum():.2f} median={np.median(pn):.2f}")
    if "--months" in sys.argv[-1:] or rid == "e8e6526364c3":
        me = {}
        for t, e in zip(T, eq): me[(t.get("exit_time") or t["entry_date"])[:7]] = round(e, 2)
        print("   month-end equity (by exit month):", list(me.items())[:6], "...", list(me.items())[-3:])
