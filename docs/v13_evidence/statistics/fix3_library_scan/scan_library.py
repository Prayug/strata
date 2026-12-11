"""Which stored results in a SNAPSHOT of the saved library (sandbox copy) can change with FX-stats: S1 (horizon of a study's
measures), S4 (a `where` holding any / not), S2 (backtests whose positions overlap later entries: their comparisons)."""
import json, sys, pathlib
sys.path.insert(0, sys.argv[2])
from strata.plan import stats as ST
root = pathlib.Path(sys.argv[1]) / "plan_results"
def has_or(x):
    if isinstance(x, dict):
        return x.get("type") in ("any", "not") or any(has_or(v) for v in x.values())
    return isinstance(x, list) and any(has_or(v) for v in x)
for f in sorted(root.glob("*.json")):
    if f.name.endswith(".head.json"):
        continue
    r = json.loads(f.read_text())
    p = r.get("plan") or {}
    if r.get("kind") == "study":
        ms = [p.get("measure")] + list(p.get("more_measures") or []) + [g.get("measure") for g in p.get("groups") or [] if isinstance(g, dict) and g.get("measure")]
        hs = [ST.horizon(m) for m in ms if m]
        wh = list(p.get("where") or []) + [w for g in p.get("groups") or [] if isinstance(g, dict) for w in g.get("where") or []]
        print(f"study {r['result_id']} {r.get('status')} horizons {hs} any/not-in-where {has_or(wh)}")
    elif r.get("kind") == "backtest":
        tr = r.get("_trades") or r.get("trades") or []
        ov = ST.overlap(tr) if tr else None
        print(f"backtest {r['result_id']} {r.get('status')} trades {len(tr)} overlap lag {ov and ov['lag']} crowded {ov and ov['crowded']}")
