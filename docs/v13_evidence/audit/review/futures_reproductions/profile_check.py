import json
from pathlib import Path
from strata.data.store import MarketStore
from strata.futures import tools
m = MarketStore(); assert "sandbox/review-futures" in str(m.root)
RES = Path(str(m.root)).parent / "plan_results_review"
for w in ("asia", "london"):
    r = tools.run({"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "measure": {"type": "time_profile", "bucket_minutes": 60, "window": w}}, m, RES, question="tp")["record"]
    print(w, r["status"], "buckets_looked_at", r["figures"]["buckets_looked_at"], "(the window is", 6 if w == "asia" else 5, "hours long)")
    for b in sorted(r["figures"]["buckets"], key=lambda b: b["start"]):
        idx = sorted({x["bucket"] for x in r["_rows"] if x["start"] == b["start"]})
        print("   start (New York)", b["start"], "dates", b["dates"], "hour-of-window numbers mixed in it:", idx, "mean_range", round(b["mean_range"], 1), "next corr", None if b["next_bucket_correlation"] is None else round(b["next_bucket_correlation"], 3))
    print("   notes:", [n for n in r["notes"] if "bucket" in n.lower() or "york" in n.lower()][:3])
# short-history note
for per in ({}, {"start": "2026-10-01"}):
    r = tools.run({"kind": "futures_backtest", "symbol": "NQ", "bar_minutes": 5, "period": per, "entry": {"type": "at_time", "at": "09:30"}, "direction": "long", "exits": {"stop": 20, "targets": [{"distance": 40}]}, "size": {"contracts": 1}}, m, RES)["record"]
    print("period", per, "trade dates", r["series"]["stored_trade_dates"], "| short-history note:", any(n.startswith("Short history") for n in r["notes"]), "| trades", r["figures"]["trades"])
