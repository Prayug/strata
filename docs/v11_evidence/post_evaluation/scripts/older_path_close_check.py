"""The older path's check of "sell at the close": the engine runs the exit the older path compiles ("16:00"), and
strata.research.verify.backtest re-prices the draft whose exit is "close".  verify_close.py <config> <out.json>"""
import json, sys
from strata.engine.models import BacktestConfig
from strata.engine.engine import Backtester
from strata.research import verify

cfg, out = sys.argv[1:3]
c = json.load(open(cfg)); c.pop("_research", None); c.setdefault("pricing", {})["mode"] = "trades"
c["start"], c["end"] = "2024-01-18", "2026-11-27"
c["strategies"][0]["exits"]["time_exit"]["time"] = "16:00"  # strata.ai.draft: an exit "close" is compiled as a time exit at 16:00
res = Backtester(BacktestConfig.model_validate(c), None, None).run()
draft = {"symbol": "SPY", "structure": "long_call", "entry_time": "10:00", "exit_time": "close", "dte": 0, "quantity": 1, "strike": {"method": "atm", "value": 0}}
v = verify.backtest({"config": c}, res.trades, draft)
s = {"engine_trades": len(res.trades), "engine_total": round(sum(t["pnl"] for t in res.trades), 2), "check_status": v.get("status"), "check_text": v.get("text") or v.get("note") or v.get("summary"),
     "check_keys": sorted(v.keys()), "repricing_total": v.get("ref_pnl")}
json.dump({"summary": s, "check": {k: v[k] for k in v if k != "details"}}, open(out, "w"), indent=1, default=str)
print(json.dumps(s)[:900])
