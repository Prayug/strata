import json, sys
from pathlib import Path
from strata.data.store import MarketStore
from strata.futures import tools
m = MarketStore()
assert "sandbox/review-futures" in str(m.root)
RES = Path(str(m.root)).parent / "plan_results_review"
W = {"clock": "06:30", "zone": "America/Los_Angeles"}
plans = {
 "A": {"kind": "futures_backtest", "symbol": "NQ", "bar_minutes": 5, "entry": {"type": "at_time", "at": W}, "direction": "random", "seed": 1, "exits": {"stop": 20, "targets": [{"distance": 40}], "flat_at": "16:00"}, "size": {"contracts": 1}},
 "B": {"kind": "futures_backtest", "symbol": "NQ", "bar_minutes": 1, "entry": {"type": "every", "minutes": 60, "window": "rth"}, "direction": "long", "exits": {"stop": 15, "targets": [{"distance": 60}], "trail": {"distance": 20, "after": 10}, "max_minutes": 45}, "size": {"contracts": 2}},
 "C": {"kind": "futures_backtest", "symbol": "MNQ", "bar_minutes": 5, "entry": {"type": "every", "minutes": 120, "window": "london"}, "direction": "short", "exits": {"stop": {"percent": 0.1}, "targets": [{"distance": {"percent": 0.15}}], "break_even": {"after": 15, "offset_ticks": 2}, "flat_at": "09:30"}, "size": {"risk_dollars": 300}},
 "D": {"kind": "futures_backtest", "symbol": "ES", "bar_minutes": 5, "entry": {"type": "at_time", "at": "18:00"}, "direction": "long", "exits": {"stop": 30, "targets": [{"distance": 30}], "overnight": True, "max_minutes": 4000}, "size": {"contracts": 1}},
}
out = {}
for k in (sys.argv[1:] or list(plans)):
    r = tools.run(plans[k], m, RES, question=k)
    b = r.get("brief") or r
    rid = r.get("id") or b.get("id")
    print("=====", k, list(r.keys())[:20])
    print(json.dumps(b, default=str)[:1800])
    out[k] = r
Path(sys.argv[0]).with_name("run_plans_out.json").write_text(json.dumps(out, default=str))
