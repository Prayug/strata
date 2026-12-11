"""REAL data (sandbox copy, read only). Does the wrong late-exit record (a target met on last known prices, then a stop carried out and
recorded as 'stop reached at <the target's minute>') occur on real SPY trades, and does the audit then withhold the result?
A 0DTE put credit spread with a far long leg (which trades rarely), a target and a stop."""
import sys, os, json, time
from pathlib import Path
sys.path.insert(0, "<scratch>/code_c2/backend")
from strata.data.store import MarketStore
from strata.plan import backtest as B, schema as S
from strata.core import calendar as cal
def hm(ts): return cal.to_et(int(ts) * 1_000_000_000).strftime("%Y-%m-%d %H:%M") if ts else None
st = MarketStore(Path(os.environ["STRATA_DATA_DIR"]) / "market")
for name, width, tgt, stop, period in (("wide", -10, 30, 100, ("2024-01-02", "2024-12-31")), ("5 wide", -5, 50, 100, ("2025-01-02", "2025-12-31"))):
    p = S.Backtest.model_validate({"kind": "backtest", "symbol": "SPY", "period": {"start": period[0], "end": period[1]},
        "legs": [{"id": "sp", "side": "sell", "right": "put", "strike": {"type": "atm", "strikes": -3}, "expiration": {"days": 0}},
                 {"id": "lp", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "sp", "points": width}, "expiration": {"days": 0}}],
        "entry": {"at": ["10:00"]}, "exits": {"profit_target": {"percent": tgt}, "stop_loss": {"percent": stop}, "hold_to_expiration": True}})
    t0 = time.time(); rec = B.run(p, st)
    tr = rec.get("_trades") or []
    late = [t for t in tr if (t.get("price_exit") or {}).get("late")]
    fails = [(c.get("name"), c.get("failed"), (c.get("examples") or [])[:3]) for c in (rec.get("check") or {}).get("checks", []) if not c.get("ok")]
    print(f"=== {name} {period}: status {rec['status']} trades {len(tr)} late price exits {len(late)} (stops {sum(1 for t in late if t['exit_reason'] == 'stop_loss')}) in {time.time() - t0:.0f}s")
    print("   late_price_exits:", (rec.get("figures") or rec.get("unconfirmed_figures") or {}).get("late_price_exits"))
    for f in fails: print("   AUDIT FAILED:", json.dumps(f)[:1500])
    for t in late[:6]:
        pe = t["price_exit"]
        print("   late:", hm(t["entry_ts"]), t["exit_reason"], "condition", hm(pe["condition_ts"])[11:], "carried out", hm(pe["carried_out_ts"])[11:], "waited", pe["waited_for"], "level", pe["level_pnl"], "pnl then", pe["pnl_carried_out"])
