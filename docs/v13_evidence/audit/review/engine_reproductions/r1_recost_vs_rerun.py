"""REAL data (sandbox review-engine). Does compare.recost / cost_grid give the figure a new run at those costs gives?
For each plan: run at 0/0, run at (0.70, 3%), recost the first to the second's costs, compare per trade and in total."""
import os, sys, copy, json
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
from strata.data.store import MarketStore
from strata.plan import backtest as B, schema as S, compare as C
st = MarketStore()
base = {"kind": "backtest", "symbol": "SPY", "period": {"start": "2025-09-02", "end": "2025-10-31"}}
plans = {
 "long call 10:00->15:30 cap default": {**base, "legs": [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}], "entry": {"at": ["10:00"]}, "exits": {"time": "15:30"}},
 "long call hold to exp, capital 3000": {**base, "account": {"capital": 3000}, "legs": [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}], "entry": {"at": ["10:00"]}, "exits": {"hold_to_expiration": True}},
 "long call 3 entries a day, capital 2500": {**base, "account": {"capital": 2500}, "legs": [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}], "entry": {"at": ["10:00", "11:00", "12:00"], "max_open": 3}, "exits": {"time": "15:30"}},
}
def run(p, comm, slip):
    q = copy.deepcopy(p); q["costs"] = {"commission_per_contract": comm, "slippage_percent": slip}
    return B.run(S.Backtest.model_validate(q), st)
for name, p in plans.items():
    try:
        a = run(p, 0, 0); b = run(p, 0.70, 3)
    except Exception as e:
        print(name, "ERROR", type(e).__name__, str(e)[:300]); continue
    ta, tb = a.get("_trades") or [], b.get("_trades") or []
    print(f"\n== {name}: run@0/0 {a['status']} {len(ta)} trades net {sum(t['pnl'] for t in ta):.2f}; run@0.70/3% {b['status']} {len(tb)} trades net {sum(t['pnl'] for t in tb):.2f}")
    print("   skips @0/0:", [(s['reason'][:60], s['count']) for s in (a.get('entries') or {}).get('skipped') or []])
    print("   skips @0.7/3:", [(s['reason'][:60], s['count']) for s in (b.get('entries') or {}).get('skipped') or []])
    ok, why = C.recostable(a); print("   recostable:", ok, why[:200])
    # recost at own costs must reproduce the record
    own = [C.recost_trade(t, 0, 0, 0)["pnl"] for t in ta]
    print("   recost at own costs max abs diff vs record:", max((abs(x - t["pnl"]) for x, t in zip(own, ta)), default=None))
    if ok:
        try:
            rows = C.recost(a, 0.70, 3, 0)
            print(f"   recost -> {len(rows)} trades net {sum(r['pnl'] for r in rows):.2f}  (new run: {len(tb)} trades net {sum(t['pnl'] for t in tb):.2f})")
            bykey = {(t["entry_ts"]): t["pnl"] for t in tb}
            d = [(t["entry_date"], round(r["pnl"], 2), round(bykey.get(t["entry_ts"], float('nan')), 2)) for t, r in zip(ta, rows) if abs(r["pnl"] - bykey.get(t["entry_ts"], 1e18)) > 0.005]
            print("   per-trade differences (date, recost, new run):", len(d), d[:6])
        except ValueError as e:
            print("   recost refused:", str(e)[:250])
        a.setdefault("result_id", "A"); g = C.cost_grid([a])
        cell = g["net"][a["result_id"]][2][3]
        print("   cost_grid cell (0.70, 3%):", cell, "| empty note:", (g.get("empty") or {}).get(a["result_id"], "")[:200])
    # recost of b back to 0/0 against run a
    okb, whyb = C.recostable(b); print("   recostable(run@0.7/3):", okb, whyb[:160])
    if okb:
        try:
            rows = C.recost(b, 0, 0, 0); print(f"   recost of the costly run to 0/0 -> {len(rows)} trades net {sum(r['pnl'] for r in rows):.2f} (new run @0/0: {len(ta)} trades net {sum(t['pnl'] for t in ta):.2f})")
        except ValueError as e:
            print("   recost refused:", str(e)[:250])
