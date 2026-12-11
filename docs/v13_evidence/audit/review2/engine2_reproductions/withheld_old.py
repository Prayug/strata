"""SYNTHETIC store. Plans 96 and 140 of the differential on the code of e526ec0 (the first review's commit): same verdict?"""
import sys, tempfile
from pathlib import Path
sys.argv = [sys.argv[0], "0"]
sys.path.insert(0, "<scratch>/review2/engine2")
import importlib.util
src = open("<scratch>/review2/engine2/diff_fast_plain.py").read().replace('sys.path.insert(0, "<scratch>/code_c2/backend")', '')
ns = {"__name__": "dfp"}; exec(compile(src, "dfp", "exec"), ns)
import strata; print("code:", strata.__file__)
P = {96: {"legs": [{"id": "l0", "side": "buy", "right": "call", "quantity": 1, "strike": {"type": "fixed", "strike": 500}, "expiration": {"days": 0}}, {"id": "l1", "side": "sell", "right": "call", "quantity": 1, "strike": {"type": "from_leg", "leg": "l0", "strikes": 2}, "expiration": {"sessions": 1}}], "entry": {"at": ["13:30"], "max_open": 1}, "exits": {"stop_loss": {"percent": 200}, "hold_to_expiration": True}, "account": {"capital": 20000, "reinvest": False}, "costs": {"commission_per_contract": 0.7, "slippage_percent": 3, "slippage_dollars": 0.01}},
     140: {"legs": [{"id": "l0", "side": "buy", "right": "put", "quantity": 1, "strike": {"type": "delta", "delta": 0.6}, "expiration": {"sessions": 1}}, {"id": "l1", "side": "buy", "right": "call", "quantity": 1, "strike": {"type": "from_leg", "leg": "l0", "points": 3}, "expiration": {"days": 0}}], "entry": {"at": ["12:55"], "max_open": 5}, "exits": {"stop_loss": {"dollars": 80}, "underlying_down": 0.2, "hold_to_expiration": True}, "account": {"capital": 300, "reinvest": True, "daily_loss_limit": 50}, "early_close": "keep_times"}}
fx = ns["fx"]
with tempfile.TemporaryDirectory() as tmp:
    st = fx.build(Path(tmp), ns["DAYS"], ns["spot"], ns["prints"])
    for j, raw in P.items():
        rec = fx.run(st, fx.plan(period={"start": ns["DAYS"][0].isoformat(), "end": ns["DAYS"][-1].isoformat()}, **raw), real_audit=True)
        fails = [(c.get("name"), (c.get("examples") or [""])[:2]) for c in (rec.get("check") or {}).get("checks", []) if not c.get("ok")]
        print(f"plan {j}: status {rec['status']} trades {len(rec['_trades'])} kinds {[(t['exit_reason'], t.get('exit_kind')) for t in rec['_trades']]} fails {fails}")
