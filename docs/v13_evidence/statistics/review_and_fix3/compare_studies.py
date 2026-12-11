"""REAL SPY (sandbox). The assistant's compare_results tool on two STUDIES whose outcome spans 10 sessions: run_study withholds the
chance figure (statistics-3); does the comparison still give one? Results are written under the review folder, not the data folder."""
import os, pathlib, tempfile, json
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
from strata.data.store import MarketStore
from strata.plan import toolkit as T
from strata.plan.worker import Inline
tmp = pathlib.Path(tempfile.mkdtemp(dir="<scratch>/review/statistics"))
st = MarketStore()
kit = T.Toolkit(store=st, results=tmp / "plan_results", runner=Inline(st.root), db_path=tmp / "app.db", runs_dir=tmp / "results")
UP10 = {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 10}, "op": ">", "right": "close"}}
below = {"type": "compare", "left": "close", "op": "<", "right": {"type": "rolling", "stat": "mean", "value": "close", "sessions": 50, "ending_day": 0}}
ids = []
for where in ([below], []):
    r = kit.call("run_study", {"plan": {"kind": "study", "symbol": "SPY", "where": where, "measure": UP10}})
    f = (r.get("figures") or {}).get("measure") or r.get("figures") or {}
    print("run_study:", r.get("status"), r.get("result_id"), "|", r.get("headline"), "| against_other_sessions p_value:", (f.get("against_other_sessions") or {}).get("p_value", "n/a"), "| interval:", f.get("interval_95"), "|", "block" if f.get("interval_method") else "")
    ids.append(r.get("result_id"))
c = kit.call("compare_results", {"result_ids": ids})
print("compare_results figures:", c.get("figures")); print("compare_results difference:", c.get("difference")); print({k: v for k, v in c.items() if k.startswith("note")})
