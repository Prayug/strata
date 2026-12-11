"""SYNTHETIC store (hand-chosen option trade prints, SPY flat at 500). The plan path with the real audit: does the audit accept the engine's
record of a 'late stop' whose earlier condition was in fact the TARGET on last known prices?"""
import sys, tempfile, json
from pathlib import Path
from datetime import date
sys.path.insert(0, "<scratch>/code_c2/backend")
from tests import fix_a_fixture as fx
from strata.core import calendar as cal
D = date(2024, 3, 4)
def hm(ts): return cal.to_et(int(ts) * 1_000_000_000).strftime("%H:%M") if ts else None
def go(name, series, exits):
    prints = []
    for k in range(490, 511):
        for r in "CP":
            if (k, r) in ((500, "P"), (495, "P")): continue
            prints.append((D, "10:00", k, r, D, 0.30))
    for (k, r), pts in series.items():
        for tm, px in pts: prints.append((D, tm, k, r, D, px))
    with tempfile.TemporaryDirectory() as d:
        st = fx.build(Path(d), [D], lambda d_, i: 500.0, prints)
        p = fx.plan(period={"start": D.isoformat(), "end": D.isoformat()},
                    legs=[{"id": "sp", "side": "sell", "right": "put", "strike": {"type": "atm"}, "expiration": {"days": 0}},
                          {"id": "lp", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "sp", "points": -5}, "expiration": {"days": 0}}],
                    entry={"at": ["10:00"]}, exits=exits)
        rec = fx.run(st, p, real_audit=True)
    print(f"=== {name}: status={rec['status']} trades={len(rec.get('_trades') or [])}")
    for t in rec.get("_trades") or []:
        pe = t.get("price_exit")
        print(f"   exit_reason={t['exit_reason']} exit={hm(t.get('exit_ts'))} pnl={t['pnl']} kind={t.get('exit_kind')}")
        if pe: print("   price_exit:", {k: (hm(v) if k.endswith('_ts') else v) for k, v in pe.items()})
        print("   why:", [e['text'] for e in (t.get('exit_explain') or [])])
    for c in (rec.get("audit") or rec.get("check") or {}).get("checks", []) if isinstance(rec.get("audit") or rec.get("check"), dict) else []:
        if not c.get("ok"): print("   AUDIT FAILED:", c.get("name"), "|", c.get("detail"), "|", c.get("examples"))
    fig = rec.get("figures") or {}
    print("   late_price_exits:", fig.get("late_price_exits"), " keys:", [k for k in rec.keys()][:30])
    return rec
both = {"profit_target": {"percent": 50}, "stop_loss": {"percent": 100}, "hold_to_expiration": True}
S1 = {(500, "P"): [("10:00", 0.50)] + [(f"11:{i:02d}", 0.25) for i in range(0, 21)] + [("11:21", 1.00), ("15:30", 1.00)],
      (495, "P"): [("10:00", 0.10), ("11:21", 0.10), ("15:30", 0.10)]}
r = go("S1 target met on last known prices 11:00-11:20, stop at 11:21 when the long leg prints", S1, both)
json.dump(r, open("<scratch>/review2/engine2/a2_plan_S1.json", "w"), default=str, indent=1)
# S2: stop met on last known prices from 11:00, long leg never prints again
S2 = {(500, "P"): [("10:00", 0.50)] + [(f"{h}:{i:02d}", 0.95) for h in range(11, 16) for i in range(60)] + [("16:00", 0.95)],
      (495, "P"): [("10:00", 0.10)]}
r = go("S2 stop met on last known prices 11:00 to the close, long leg never trades again", S2, {"stop_loss": {"percent": 100}, "hold_to_expiration": True})
json.dump(r, open("<scratch>/review2/engine2/a2_plan_S2.json", "w"), default=str, indent=1)
