"""Strata plan for Q22 (after mine3.py)."""
import json, os
from pathlib import Path
HERE = Path(__file__).resolve().parent
SB = "<scratch>/sandbox/recompute-studies"
assert os.environ.get("STRATA_DATA_DIR") == SB
from strata.data.store import MarketStore
from strata.plan.toolkit import Toolkit
tk = Toolkit(store=MarketStore(Path(SB) / "market"), results=HERE / "results")
cmp = lambda l, op, r: {"type": "compare", "left": l, "op": op, "right": r}
plan = {"kind": "study", "symbol": "SPY", "period": {"start": "2016-01-04", "end": "2026-12-10"},
        "where": [cmp({"type": "vix"}, ">", 25), cmp("prev_day_change_percent", "<=", -2)],
        "measure": [{"type": "count"}, {"type": "frequency", "outcome": cmp("day_change_percent", ">", 0)}]}
out = tk.call("run_study", {"plan": plan})
(HERE / "strata_22_vix_after_2pct_down.json").write_text(json.dumps(out, indent=1, default=str))
rec = tk.results.load(out["result_id"]); (HERE / "rec_22_vix_after_2pct_down.json").write_text(json.dumps(rec, indent=1, default=str))
print(out.get("status"), out.get("headline")); [print(" note:", n) for n in out.get("notes") or []]
print(json.dumps(out.get("figures"))[:600]); [print(" more:", json.dumps(m.get("figures"))[:500]) for m in out.get("more") or []]
mine = json.load(open(HERE / "mine_22.json"))
print("selected only mine:", sorted(set(mine["days"]) - set(rec["selected"])), "only strata:", sorted(set(rec["selected"]) - set(mine["days"])))
print("not_evaluable:", rec.get("not_evaluable"))
