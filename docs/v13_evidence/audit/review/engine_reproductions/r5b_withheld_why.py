"""REAL data (sandbox). Why is the 10:00 -> 15:59 call spread withheld?"""
import os, json
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
from strata.data.store import MarketStore
from strata.plan import backtest as B, schema as S
st = MarketStore()
p = {"kind": "backtest", "symbol": "SPY", "period": {"start": "2024-10-28", "end": "2025-03-14"}, "costs": {"commission_per_contract": 0.7, "slippage_percent": 3}, "early_close": "exit_at_close",
     "legs": [{"id": "x", "side": "sell", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}, {"id": "w", "side": "buy", "right": "call", "strike": {"type": "from_leg", "leg": "x", "strikes": 3}, "expiration": {"days": 0}}],
     "entry": {"at": ["10:00"]}, "exits": {"time": "15:59"}}
r = B.run(S.Backtest.model_validate(p), st)
for c in r["check"]["checks"]:
    if not c["ok"]:
        print(c["name"], "| failed", c["failed"], "of", c["checked"], "|", str(c.get("detail"))[:500]); print("   ex:", json.dumps(c.get("examples"), default=str)[:1200])
for t in r["_trades"]:
    if t["entry_date"] in ("2025-01-06", "2025-01-24", "2025-02-07", "2024-11-29"):
        print(t["entry_date"], t["exit_time"], t["exit_reason"], t.get("exit_kind"), t.get("exit_requested_ts"), [(l["id"], l["strike"], l["exit_reason"], l["exit_price"], l.get("exit_print"), l.get("exit_print_ts"), l.get("exit_basis")) for l in t["legs"]], t["entry_spot"], t["exit_spot"], "audit:", t.get("audit", {}).get("problems"))
