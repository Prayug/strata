# Two identical study requests at once (two threads, one toolkit, Inline runner) and then a third: ids, how many records, reuse.
import json, os, tempfile, threading
from pathlib import Path
from strata.plan.toolkit import Toolkit
from strata.data.store import MarketStore
res = Path(tempfile.mkdtemp(dir=os.environ["OUT"]))
kit = Toolkit(store=MarketStore(), results=res)
plan = {"kind": "study", "symbol": "QQQ", "period": {"start": "2023-01-03", "end": "2023-12-29"}, "where": [],
        "measure": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 0}, "op": ">", "right": {"type": "open", "day": 0}}}}
outs = [None, None]
def go(i): outs[i] = kit.call("run_study", {"plan": plan})
ts = [threading.Thread(target=go, args=(i,)) for i in range(2)]
[t.start() for t in ts]; [t.join() for t in ts]
print("ids", [o.get("result_id") for o in outs], "errors", [o.get("error") for o in outs], "reused flags", ["without calculating" in json.dumps(o) for o in outs])
print("record files", sorted(p.name for p in res.glob("*.json") if not p.name.endswith(".head.json")), "asked logs", [p.name for p in res.glob("*.asked.jsonl")])
third = kit.call("run_study", {"plan": plan})
print("third ask", third.get("result_id"), "reused:", "without calculating" in json.dumps(third))
