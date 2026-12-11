"""SYNTHETIC store (hand-chosen prints, SPY flat at 500). A premium-target leg at 10:00 when the strike that has that premium (505 call,
0.10) is stored and trades that session, but its first print of the session comes at 10:30. What does the record call the skipped entry?"""
import sys, tempfile, json
from pathlib import Path
from datetime import date
sys.path.insert(0, "<scratch>/code_c2/backend")
from tests import fix_a_fixture as fx
D = date(2024, 3, 4)
px = {498: 3.0, 499: 2.2, 500: 1.5, 501: 0.9, 502: 0.5}
prints = []
for end in ("09:58", "09:59", "10:00", "10:01", "10:02", "10:03", "10:04", "10:05", "10:06"):
    for k, p in px.items():
        prints.append((D, end, k, "C", D, p)); prints.append((D, end, k, "P", D, p))
for end in ("10:30", "10:31", "12:00", "15:30"):
    for k in (503, 504, 505): prints.append((D, end, k, "C", D, {503: 0.3, 504: 0.18, 505: 0.10}[k]))
    for k, p in px.items(): prints.append((D, end, k, "C", D, p))
with tempfile.TemporaryDirectory() as d:
    st = fx.build(Path(d), [D], lambda d_, i: 500.0, prints)
    idx = st.option_bar_index("SPY")
    print("index rows for the 505 call:", idx.filter((idx["strike"] == 505.0) & (idx["right"] == "C")).select("date", "strike", "right", "bars", "status").to_dicts())
    p = fx.plan(period={"start": D.isoformat(), "end": D.isoformat()}, legs=[{"id": "c", "side": "buy", "right": "call", "strike": {"type": "premium", "dollars": 0.10}, "expiration": {"days": 0}}],
                entry={"at": ["10:00"]}, exits={"time": "15:00"})
    rec = fx.run(st, p, real_audit=True)
    print("status", rec["status"], "trades", len(rec["_trades"]))
    print("entries:", json.dumps(rec.get("entries"), default=str)[:1500])
    print("headline:", rec.get("headline"))
    print("coverage:", json.dumps(rec.get("coverage"), default=str)[:800])
