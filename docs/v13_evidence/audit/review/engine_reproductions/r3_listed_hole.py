"""SYNTHETIC (hand-built store, not market data). The index lists the calls 500..510 and 515 for the session (a hole at 511-514, the
shape the real index has at the edge of the downloaded band). A plan asks for the FIXED strike 512 and for 2.4% out of the money
(spot 500 -> 512.00). Right: no trade (the 512 call is not stored: it cannot be known whether it traded). What does the engine do?"""
import sys, tempfile
from datetime import date
from pathlib import Path
from tests import fix_a_fixture as fx
MON = date(2024, 3, 4)
for label, strike in (("fixed 512", {"type": "fixed", "strike": 512}), ("2.4% otm (target 512.00)", {"type": "percent_otm", "percent": 2.4}),
                      ("fixed 513 (tie-free, nearer 515)", {"type": "fixed", "strike": 513})):
    for real in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            prints = [(MON, "09:35", k, "C", MON, 0.90 - 0.05 * (k - 500)) for k in list(range(500, 511)) + [515]]
            prints += [(MON, "15:00", k, "C", MON, 0.30) for k in list(range(500, 511)) + [515]]
            st = fx.build(Path(tmp), [MON], lambda d, i: 500.0, prints)
            leg = {"id": "c", "side": "buy", "right": "call", "strike": strike, "expiration": {"days": 0}}
            rec = fx.run(st, fx.plan(legs=[leg], entry={"at": ["09:35"]}, exits={"time": "15:00"}), real_audit=real)
            tr = rec.get("_trades") or []
            bad = [(c["name"], (c.get("examples") or [""])[:1]) for c in rec["check"]["checks"] if not c["ok"]] if rec.get("check") else None
            print(f"{label:34s} audit={'real' if real else 'stub'}: status {rec['status']}, trades {[(t['legs'][0]['strike'], t['legs'][0]['entry_price']) for t in tr]}, "
                  f"skips {[(s['reason'][:70], s['count']) for s in (rec.get('entries') or {}).get('skipped') or []]}, failed checks {bad}")
            if tr and real:
                print("    headline:", (rec.get("headline") or "")[:300])
                print("    reading :", str(rec.get("reading") or "")[:400])
