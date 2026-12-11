import polars as pl, numpy as np
from datetime import datetime, timedelta, date
from v_futures_lib import *
from vlib import result
days, _ = load("NQZ2026"); bar = timedelta(minutes=1); TICK = 0.25; MULT = 2.0; Q = 12; COMM = 0.60
trades = []; skipped = []
for d in sorted(days):
    s, e = at(d, 9, 30, NY), at(d, 9, 45, NY); we = at(d, 16, 0, NY)
    stt, rb = window(days, d, s, e, bar)
    if stt != "ok": skipped.append((d, stt)); continue
    hi, lo = max(b["high"] for b in rb), min(b["low"] for b in rb)
    bs = days[d]
    k = next((i for i, b in enumerate(bs) if b["ts"] >= e and b["ts"] + bar <= we and (b["high"] > hi or b["low"] < lo)), None)
    if k is None or k + 1 >= len(bs): continue
    side = 1 if bs[k]["high"] > hi else -1
    if bs[k]["high"] > hi and bs[k]["low"] < lo: side = 0  # both sides in the break bar
    eb = bs[k + 1]; fill = eb["open"] + side * TICK
    stop, tgt = fill - side * 20, fill + side * 40
    out = None
    for b in bs[k + 1:]:
        if b["ts"] + bar > we:
            out = ("flat", b["open"]); break
        if side * (b["open"] - stop) <= 0: out = ("stop", b["open"] - side * TICK); break
        if side * (b["open"] - tgt) >= 0: out = ("target", b["open"]); break
        hs = (b["low"] <= stop) if side > 0 else (b["high"] >= stop)
        ht = (b["high"] >= tgt) if side > 0 else (b["low"] <= tgt)
        if hs: out = ("stop" + ("*" if ht else ""), stop - side * TICK); break
        if ht: out = ("target", tgt); break
    pnl = (out[1] - fill) * side * MULT * Q - 2 * COMM * Q
    trades.append(dict(d=str(d), side=side, entry_ts=eb["ts"], fill=fill, reason=out[0], exit=out[1], pnl=round(pnl, 2)))
t = pl.DataFrame(trades)
pn = t["pnl"].to_numpy(); eq = np.cumsum(pn); dd = (np.maximum.accumulate(np.concatenate([[0], eq]))[1:] - eq).max()
print("trades", t.height, "long", (t["side"] == 1).sum(), "short", (t["side"] == -1).sum(), "wins", (pn > 0).sum(), "net", round(pn.sum(), 2), "maxDD", round(dd, 2), "skipped", skipped)
print(t.group_by("reason").agg(pl.len(), pl.col("pnl").sum()))
st = result("7933cbc7a42e")["_trades"]
S = pl.DataFrame([dict(d=x["trade_date"], s_side=1 if x["side"] == "long" else -1, s_fill=x["entry_price"], s_exit=x["exit_price"], s_reason=x["exit_reason"], s_pnl=round(x["pnl"], 2)) for x in st])
j = t.join(S, on="d", how="full", coalesce=True)
bad = j.filter((pl.col("pnl") != pl.col("s_pnl")) | (pl.col("fill") != pl.col("s_fill")) | pl.col("pnl").is_null() | pl.col("s_pnl").is_null())
print("mismatching trades:", bad.height); print(bad)
