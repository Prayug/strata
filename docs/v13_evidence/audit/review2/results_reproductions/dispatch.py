# Tool dispatch: every tool_<name> method against the TOOLS list; a call to each one not in TOOLS; wrong-kind plans; wrong types.
import json, os, tempfile
from pathlib import Path
from strata.plan import toolkit as T
from strata.data.store import MarketStore
kit = T.Toolkit(store=MarketStore(), results=Path(tempfile.mkdtemp(dir=os.environ["OUT"])), origin={"via": "website", "conversation": None})
methods = sorted(n[5:] for n in dir(kit) if n.startswith("tool_"))
names = [t["name"] for t in T.TOOLS]
print("tool_ methods not in TOOLS:", [m for m in methods if m not in names])
print("TOOLS without a method    :", [n for n in names if n not in methods])
for m in [m for m in methods if m not in names]:
    try:
        out = kit.call(m, {})
        print(" call", m, "->", json.dumps(out)[:160])
    except BaseException as e:
        print(" call", m, "-> RAISED", type(e).__name__, e)
fut = {"kind": "futures_study", "symbol": "ES"}
print("futures_study to run_backtest:", json.dumps(kit.call("run_backtest", {"plan": fut}))[:220])
print("plan as a number             :", json.dumps(kit.call("run_study", {"plan": 5}))[:220])
print("question as a list           :", json.dumps(kit.call("run_study", {"plan": {"kind": "study", "symbol": "SPY"}, "question": ["x"]}))[:220])
print("result_ids as a string       :", json.dumps(kit.call("compare_results", {"result_ids": "abc"}))[:220])
print("get_result id a dict         :", json.dumps(kit.call("get_result", {"result_id": {"a": 1}}))[:220])
