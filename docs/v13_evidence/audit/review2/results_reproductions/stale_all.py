# Runs affected.stale over every plan record of the sandbox library (read-only) and prints facts to judge each reason.
import json, sys, os
from pathlib import Path
from strata.data.store import MarketStore
from strata.plan import affected as A
root = Path(os.environ["STRATA_DATA_DIR"]) / "plan_results"
store = MarketStore()
print("current", A.current())
for p in sorted(root.glob("*.json")):
    if p.name.endswith(".head.json"): continue
    rec = json.loads(p.read_text())
    st = A.stale(rec, store)
    plan = rec.get("plan") or {}
    trades = rec.get("_trades") or []
    print("==", p.stem, rec.get("kind"), rec.get("asset_class"), rec.get("status"), "eng", rec.get("engine_version"),
          "period", json.dumps(plan.get("period")), "span", A.span(rec), "ntrades", len(trades),
          "trade keys", sorted(trades[0].keys())[:40] if trades else None)
    if rec.get("kind") == "study":
        print("   sessions", json.dumps(rec.get("sessions"))[:300])
    print("   exits", json.dumps(plan.get("exits"))[:200], "costs", json.dumps(plan.get("costs"))[:200], "positions", len(plan.get("positions") or []))
    for r in (st or {}).get("reasons", []):
        print("   -", r[:400])
