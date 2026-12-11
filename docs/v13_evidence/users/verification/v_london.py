"""Replay the stored trades of 66d3ee1795c0 (NQ London, random side seed 1) from 5-minute bars, settling a bar that holds both
levels on 1-minute bars (finer_bars), flat at 09:30 New York; NQ $20/point, tick 0.25, 1 tick slippage on entry and stop, $2.25/side."""
import polars as pl, hashlib
from datetime import datetime, timedelta
from v_futures_lib import *
from vlib import result
d5, _ = load("NQZ2026", "5m"); d1, _ = load("NQZ2026", "1m")
b5 = {b["ts"]: b for v in d5.values() for b in v}; ts5 = sorted(b5)
b1 = {b["ts"]: b for v in d1.values() for b in v}
TICK, MULT, COMM = 0.25, 20.0, 2.25
def hit(b, side, stop, tgt):
    if side * (b["open"] - stop) <= 0: return "stop_open"
    if side * (b["open"] - tgt) >= 0: return "target_open"
    hs = b["low"] <= stop if side > 0 else b["high"] >= stop
    ht = b["high"] >= tgt if side > 0 else b["low"] <= tgt
    return "both" if hs and ht else ("stop" if hs else ("target" if ht else None))
T = result("66d3ee1795c0")["_trades"]; bad = 0; tot = 0; side_ok = 0
for t in T:
    et = datetime.fromisoformat(t["entry_time"].replace("Z", "+00:00")); side = 1 if t["side"] == "long" else -1
    side_ok += (("long" if hashlib.sha256(f"1|{t['entry_time']}".encode()).digest()[0] % 2 == 0 else "short") == t["side"])
    e = b5[et]["open"] + side * TICK; stop, tgt = e - side * 20, e + side * 40
    d = date.fromisoformat(t["trade_date"]); flat = at(d, 9, 30, NY)
    out = None
    for ts in ts5:
        if ts < et: continue
        b = b5[ts]
        if ts + timedelta(minutes=5) > flat:
            prev = b5[ts5[ts5.index(ts) - 1]]
            out = ("flat", prev["close"] if ts > flat else b["open"]); break
        h = hit(b, side, stop, tgt)
        if h == "both":
            for k in range(5):
                bb = b1.get(ts + timedelta(minutes=k))
                if bb is None: continue
                hh = hit(bb, side, stop, tgt)
                if hh in ("both",): h = "stop"; break
                if hh: h = hh; break
        if h in ("stop", "stop_open"): out = ("stop", (stop if h == "stop" else b["open"]) - side * TICK); break
        if h in ("target", "target_open"): out = ("target", tgt if h == "target" else b["open"]); break
    if out is None: out = ("end_of_data", b5[ts5[-1]]["close"])
    pnl = (out[1] - e) * side * MULT - 2 * COMM
    tot += pnl
    if abs(pnl - t["pnl"]) > 0.01: bad += 1; print(t["exit_time"], t["exit_price"], "diff", t["entry_time"], t["side"], t["exit_reason"], t["pnl"], "mine", out, round(pnl, 2))
print(f"trades {len(T)}, my total {tot:.2f}, stored net {sum(x['pnl'] for x in T):.2f}, trades differing {bad}, sides matching sha256(seed|time) {side_ok}/{len(T)}")
