# A write to the stored data that commits WHILE a plan runs (simulated: the store's dataset_version for SPY changes after the
# worker has read the data, as a re-download that corrects a closed session would). Real SPY daily data in a sandbox; the
# simulated write is a monkeypatch of dataset_version only (no market file is changed).
import json, os, tempfile
from pathlib import Path
from strata.data.store import MarketStore
from strata.plan.toolkit import Toolkit
store = MarketStore()
res = Path(tempfile.mkdtemp(dir=os.environ["OUT"]))
kit = Toolkit(store=store, results=res)
real_version = store.dataset_version
state = {"written": False}
def version(sym):
    v = real_version(sym)
    return v + ("-corrected" if state["written"] and sym == "SPY" else "")
store.dataset_version = version
real_run = kit.runner.run
def run(kind, payload, seconds=0):
    out = real_run(kind, payload, seconds)          # the calculation reads the data as it was
    state["written"] = True                          # ...and the corrected session is committed before the run returns
    return out
kit.runner.run = run
plan = {"kind": "study", "symbol": "SPY", "period": {"start": "2024-01-02", "end": "2024-12-31"}, "where": [],
        "measure": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 0}, "op": ">", "right": {"type": "open", "day": 0}}}}
a = kit.call("run_study", {"plan": plan})
print("first ask :", a.get("result_id"), a.get("status"), "reused" if a.get("reused") or "without calculating" in json.dumps(a) else "calculated")
rec = json.loads((res / f"{a['result_id']}.json").read_text())
print("  record data_fingerprint:", rec["data_fingerprint"], "  identity now (after the write):", kit._mark("SPY"))
kit.runner.run = lambda *x, **k: (_ for _ in ()).throw(RuntimeError("calculated again"))
b = kit.call("run_study", {"plan": plan})
print("second ask on the corrected data:", b.get("result_id"), "same id:", a.get("result_id") == b.get("result_id"),
      "| returned without calculating:", "without calculating" in json.dumps(b), "| error:", b.get("error"))
