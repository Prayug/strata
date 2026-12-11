"""Real ES 5m bars: one long a trade date at 18:00 New York, held overnight up to 4000 minutes, stop 60, daily loss limit $1,000.
For every trade closed by the limit: how much had it lost SINCE THE START OF THAT TRADE DATE (from its own marks)?"""
import json
from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from strata.data.store import MarketStore
from strata.futures import tools
m = MarketStore(); assert "sandbox/review-futures" in str(m.root)
RES = Path(str(m.root)).parent / "plan_results_review"
p = {"kind": "futures_backtest", "symbol": "ES", "bar_minutes": 5, "entry": {"type": "at_time", "at": "12:00"}, "direction": "long",
     "exits": {"stop": 60, "overnight": True, "max_minutes": 4000}, "size": {"contracts": 1}, "account": {"daily_loss_limit": 1000, "max_open_trades": 3}}
r = tools.run(p, m, RES, question="dll")["record"]
print(r["status"], r["headline"]); print(r["figures"]["by_exit_reason"], r["entries"])
NY = ZoneInfo("America/New_York"); wrong = 0; n = 0
for t in r["_trades"]:
    if t["exit_reason"] != "daily_loss_limit": continue
    n += 1
    y, mo, d = map(int, t["trade_date"].split("-"))
    day0 = (datetime(y, mo, d, 18, 0, tzinfo=NY) - timedelta(days=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    before = [mk for mk in t["marks"] if mk["time"] <= day0]
    base = before[-1]["close"] if before else 0.0
    day_loss = t["marks"][-2]["close"] - base if len(t["marks"]) > 1 else t["pnl"]
    if t["entry_trade_date"] != t["trade_date"]:
        print("  trade", t["id"], "entered", t["entry_trade_date"], "cut on", t["trade_date"], "| result at the start of that date", round(base, 2), "| at the bar that tripped", round(t["marks"][-1]["close"], 2), "| pnl", t["pnl"])
print("closed by the daily loss limit:", n)
