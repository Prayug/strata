import os, json
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
from datetime import date
from strata.data.store import MarketStore
from strata.core import calendar as cal
from strata.plan import backtest as B, schema as S
st = MarketStore()
for d in (date(2024, 11, 29), date(2025, 7, 3), date(2025, 11, 28), date(2025, 12, 24), date(2026, 11, 27), date(2025, 3, 10)):
    print(d, [x.isoformat() for x in cal.session_bounds(d)])
p = {"kind": "backtest", "symbol": "SPY", "period": {"start": "2025-11-28", "end": "2025-11-28"}, "costs": {"commission_per_contract": 0, "slippage_percent": 0},
     "legs": [{"id": "x", "side": "buy", "right": "put", "strike": {"type": "atm"}, "expiration": {"days": 0}}], "entry": {"at": ["12:30"]}, "exits": {"time": "12:55"}}
r = B.run(S.Backtest.model_validate(p), st)
t = r["_trades"][0]
print(json.dumps({k: v for k, v in t.items() if k not in ("explain", "path", "exit_explain")}, default=str)[:3500])
print([m for m in dir(st) if "read" in m])
