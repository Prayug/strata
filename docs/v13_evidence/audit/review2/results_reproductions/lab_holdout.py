# SYNTHETIC finding whose holdout the USER spent from the findings page: what the assistant's `lab` tool returns of it.
import json, os, tempfile
from pathlib import Path
from strata.plan import toolkit as T
from strata.data.store import MarketStore
from strata.lab import tools as LT
kit = T.Toolkit(store=MarketStore(), results=Path(tempfile.mkdtemp(dir=os.environ["OUT"])))
lab = LT.lab_for(kit)
root = lab.registry.path
(root / "findings").mkdir(parents=True, exist_ok=True)
fid = "F-synthetic-1"
d = {"id": fid, "hypothesis": "synthetic", "classification": "candidate", "family": "fam", "configurations_tested_family": 3, "configurations_tested_program": 3,
     "development": {"id": "e1", "metrics": {"trades": 100, "mean_bp": 4.0}}, "validation": {"id": "e2", "metrics": {"trades": 50, "mean_bp": 3.0}},
     "holdout": {"id": "e3", "metrics": {"trades": 40, "mean_bp": -7.25, "win_rate": 0.41}}, "holdout_status": "spent"}
(root / "findings" / f"{fid}.json").write_text(json.dumps(d))
out = kit.call("lab", {"action": "finding", "id": fid})
print("lab finding -> holdout:", out.get("holdout"), "| status:", out.get("holdout_status"), "| error:", out.get("error"))
lst = kit.call("lab", {"action": "findings"})
rows = lst.get("findings") or lst.get("rows") or []
print("lab findings -> keys of the list:", sorted(lst.keys())[:12], "| first row holdout_mean_bp:", (rows[0] if rows else {}).get("holdout_mean_bp"))
print("guide says:", [t for t in T.TOOLS if t["name"] == "lab"][0]["description"][:400])
