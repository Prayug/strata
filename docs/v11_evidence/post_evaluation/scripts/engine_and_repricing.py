"""The engine and the independent re-pricing on the same configuration, trade by trade.  both.py <config> <exit HH:MM> <out.json>"""
import json, sys
import strata
from strata.engine.models import BacktestConfig
from strata.engine.engine import Backtester
from strata.research.reference import reference
import strata.research.reference_options as RO

cfg, ex, out = sys.argv[1:4]
c = json.load(open(cfg)); c.pop("_research", None); c.setdefault("pricing", {})["mode"] = "trades"
c["start"], c["end"] = "2024-01-18", "2026-11-27"
c["strategies"][0]["exits"]["time_exit"]["time"] = ex
res = Backtester(BacktestConfig.model_validate(c), None, None).run()
eng = {t["entry_time"][:10]: {"pnl": round(t["pnl"], 4), "reason": t["exit_reason"], "exit": t["exit_time"]} for t in res.trades}
r = RO.option_backtest({"symbol": "SPY", "right": "call", "entry": "10:00", "exit": ex, "dte": 0, "contracts": 1}, reference())
ref = {t["date"]: {"pnl": round(t["pnl"], 4), "settled": t.get("settled"), "minute": t.get("exit_minute")} for t in r["per_trade"]}
dates = sorted(set(eng) | set(ref))
diff = [d for d in dates if d not in eng or d not in ref or abs(eng[d]["pnl"] - ref[d]["pnl"]) > 0.005]
big = sorted(diff, key=lambda d: -abs((eng.get(d) or {"pnl": 0})["pnl"] - (ref.get(d) or {"pnl": 0})["pnl"]))[:6]
summary = {"exit": ex, "engine_trades": len(eng), "engine_total": round(sum(v["pnl"] for v in eng.values()), 2),
           "reference_trades": len(ref), "reference_total": round(sum(v["pnl"] for v in ref.values()), 2), "dates_that_differ": len(diff),
           "engine_reasons": {k: sum(1 for v in eng.values() if v["reason"] == k) for k in sorted({v["reason"] for v in eng.values()})},
           "largest": [{"date": d, "engine": eng.get(d), "reference": ref.get(d)} for d in big]}
json.dump({"summary": summary, "engine": eng, "reference": ref}, open(out, "w"))
print(json.dumps(summary))
