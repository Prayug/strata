# affected.notices over every older run of the sandbox library (read-only): for each notice, an independent recomputation of the
# drawdown from the stored equity curve, with and without the starting capital, against the stored max_drawdown.
import json, os
from pathlib import Path
from strata.plan.affected import notices
root = Path(os.environ["STRATA_DATA_DIR"]) / "results"
n = fired_dd = fired_b = wrong = 0
for p in sorted(root.glob("*/result.json")):
    try: r = json.loads(p.read_text())
    except Exception: continue
    n += 1
    out = notices(r)
    m = r.get("metrics") or {}; eq = (r.get("series") or {}).get("equity") or []
    cap = ((r.get("config") or {}).get("capital") or {}).get("initial_capital")
    stored = m.get("max_drawdown")
    if eq and cap:
        vals = [float(x) for x in eq]
        pk = vals[0]; dd_nocap = 0.0
        for x in vals: pk = max(pk, x); dd_nocap = min(dd_nocap, x / pk - 1)
        pk = float(cap); dd_cap = 0.0
        for x in vals: pk = max(pk, x); dd_cap = min(dd_cap, x / pk - 1)
    else:
        dd_nocap = dd_cap = None
    has_dd = any("maximum drawdown" in s for s in out)
    fired_dd += has_dd; fired_b += any("buy-and-hold" in s for s in out)
    # a drawdown notice is right only when the curve's first value is below the capital (the fall from the capital was left out)
    if has_dd and not (dd_cap is not None and dd_cap < dd_nocap - 1e-9):
        wrong += 1; print("WRONG?", p.parent.name, "stored", stored, "recomputed without capital", dd_nocap, "with capital", dd_cap)
    if not has_dd and dd_cap is not None and stored is not None and dd_cap < float(stored) - 1e-6:
        print("MISSED?", p.parent.name, "stored", stored, "with capital", dd_cap)
print("runs", n, "drawdown notices", fired_dd, "buy-and-hold notices", fired_b, "suspect drawdown notices", wrong)
