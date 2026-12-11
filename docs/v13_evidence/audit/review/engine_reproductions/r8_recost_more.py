"""REAL data (sandbox). recost against a new run: several units, a spread held to expiration, dollars-a-share slippage with cheap
options (the sell floor at zero)."""
import os, copy
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
from strata.data.store import MarketStore
from strata.plan import backtest as B, schema as S, compare as C
st = MarketStore()
base = {"kind": "backtest", "symbol": "SPY", "period": {"start": "2025-09-02", "end": "2025-10-31"}}
plans = {
 "3 units put credit spread 10:00 hold to expiration": {**base, "size": {"type": "contracts", "value": 3}, "legs": [{"id": "s", "side": "sell", "right": "put", "strike": {"type": "atm", "strikes": -2}, "expiration": {"days": 0}},
        {"id": "l", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "s", "strikes": -3}, "expiration": {"days": 0}}], "entry": {"at": ["10:00"]}, "exits": {"hold_to_expiration": True}},
 "2 units far call 14:00 -> 15:55 (cheap prints)": {**base, "size": {"type": "contracts", "value": 2}, "legs": [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm", "strikes": 4}, "expiration": {"days": 0}}], "entry": {"at": ["14:00"]}, "exits": {"time": "15:55"}},
}
def run(p, comm, slip, dol):
    q = copy.deepcopy(p); q["costs"] = {"commission_per_contract": comm, "slippage_percent": slip, "slippage_dollars": dol}
    return B.run(S.Backtest.model_validate(q), st)
for name, p in plans.items():
    a = run(p, 0.7, 3, 0.02); b = run(p, 1.0, 5, 0.02); c = run(p, 0, 0, 0.05)
    ta = a.get("_trades") or []
    print(f"\n== {name}: own costs {a['status']} {len(ta)} trades net {sum(t['pnl'] for t in ta):.2f}")
    print("   recostable:", C.recostable(a)[0], C.recostable(a)[1][:140])
    own = [C.recost_trade(t, 0.7, 3, 0.02)["pnl"] for t in ta]
    print("   recost at own costs, max abs diff vs record:", max((abs(x - t["pnl"]) for x, t in zip(own, ta)), default=None))
    for lab, other, (cm, sl, dl) in (("1.00/5%/$0.02", b, (1.0, 5, 0.02)), ("0/0%/$0.05", c, (0, 0, 0.05))):
        tb = other.get("_trades") or []
        rows = [C.recost_trade(t, cm, sl, dl) for t in ta]
        by = {t["entry_ts"]: t["pnl"] for t in tb}
        diffs = [(t["entry_date"], round(r["pnl"], 2), round(by.get(t["entry_ts"], float("nan")), 2)) for t, r in zip(ta, rows) if abs(r["pnl"] - by.get(t["entry_ts"], 1e18)) > 0.005]
        print(f"   at {lab}: recost {len(rows)} trades net {sum(r['pnl'] for r in rows):.2f} | new run {other['status']} {len(tb)} trades net {sum(t['pnl'] for t in tb):.2f} | per-trade differences {len(diffs)} {diffs[:5]}")
        # the slippage and commission columns against the new run's own
        sa, sb = sum(r["slippage"] for r in rows), sum(C.trade_row(t)["slippage"] for t in tb)
        ca, cb = sum(r["commissions"] for r in rows), sum(t["commissions"] for t in tb)
        print(f"      slippage recost {sa:.2f} vs new run {sb:.2f}; commissions recost {ca:.2f} vs new run {cb:.2f}")
