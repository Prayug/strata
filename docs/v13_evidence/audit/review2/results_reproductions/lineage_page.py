# (1) "change and run again" with a run_again_from that names no stored result (and one that names an unrelated record);
# (2) the Account page address for a size the tool answered.
import json, os, tempfile
from pathlib import Path
from strata.plan import toolkit as T
from strata.data.store import MarketStore
from strata.api import plan_api
from strata.account.tools import account_page
res = Path(tempfile.mkdtemp(dir=os.environ["OUT"]))
kit = T.Toolkit(store=MarketStore(), results=res, origin={"via": "website", "conversation": None})
plan = {"kind": "study", "symbol": "SPY", "period": {"start": "2024-01-02", "end": "2024-03-28"}, "where": [],
        "measure": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 0}, "op": ">", "right": {"type": "open", "day": 0}}}}
out = plan_api._run_from(kit, plan, "q", "abcdefabcdef")
rid = out.get("result_id")
rec = json.loads((res / f"{rid}.json").read_text())
print("(1) new", rid, "stored run_again_from:", rec["origin"].get("run_again_from"), "| that record exists:", (res / "abcdefabcdef.json").exists())
out2 = plan_api._run_from(kit, plan, "q", rid)   # unchanged plan 'run again from' itself's id
rec2 = json.loads((res / f"{out2['result_id']}.json").read_text())
print("    same plan again from", rid, "-> new id", out2["result_id"], "status", rec2["status"], "| records now:", len(list(res.glob('*[0-9a-f].json'))))
for size in (1.0, 0.3333333, 1.2345678, 2500000.0):
    print("(2) size", size, "->", account_page("abcdefabcdef", {"x": 1}, size).split("&size=")[1])
