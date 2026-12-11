import polars as pl, numpy as np, json
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo
from vlib import DS, result
NY, TK, LN, LA = ZoneInfo("America/New_York"), ZoneInfo("Asia/Tokyo"), ZoneInfo("Europe/London"), ZoneInfo("America/Los_Angeles")
UTC = ZoneInfo("UTC")
def load(c, res="1m"):
    f = pl.read_parquet(f"{DS}/cnbc/{c}/futures/trade/{res}/v1/data/2026.parquet").drop_nulls(["open","high","low","close"]).sort("ts")
    rows = f.to_dicts()
    days = {}
    for b in rows:
        ny = b["ts"].astimezone(NY); d = ny.date() + timedelta(days=1) if ny.hour >= 18 else ny.date()
        if d >= date(2026, 9, 10): days.setdefault(d, []).append(b)
    return days, rows[-1]["ts"]
def at(d, hh, mm, z):
    # instant of clock hh:mm in zone z inside trade date d (18:00 NY d-1 .. 18:00 NY d)
    a = datetime(d.year, d.month, d.day, 18, 0, tzinfo=NY) - timedelta(days=1)
    t = a
    while t < a + timedelta(days=1):
        lt = t.astimezone(z)
        if lt.hour == hh and lt.minute == mm: return t
        t += timedelta(minutes=1)
def window(days, d, s, e, bar):
    bars = [b for b in days.get(d, []) if b["ts"] >= s and b["ts"] + bar <= e]
    if not bars: return "missing", bars
    exp = (e - s) / bar
    if bars[0]["ts"] - s > max(timedelta(minutes=5), bar) or e - (bars[-1]["ts"] + bar) > max(timedelta(minutes=5), bar) or len(bars) < 0.8 * exp: return "incomplete", bars
    return "ok", bars
# ---- 1. first passage NQ 06:30 PT, +40/-20, to end of trade date
days, last = load("NQZ2026"); bar = timedelta(minutes=1)
print("NQ trade dates", len(days), min(days), max(days))
res = {"long": {}, "short": {}}; skipped = []; tmin = []
for d in sorted(days):
    t = at(d, 6, 30, LA)
    eb = next((b for b in days[d] if t <= b["ts"] < t + timedelta(minutes=5)), None)
    if eb is None: skipped.append(d); continue
    end = datetime(d.year, d.month, d.day, 18, 0, tzinfo=NY)
    path = [b for b in days[d] if b["ts"] >= eb["ts"] and b["ts"] + bar <= end]
    e = eb["open"]
    for side, up, dn in (("long", e + 40, e - 20), ("short", e + 20, e - 40)):
        out = "neither"
        for b in path:
            if b["open"] >= up: out = "up"; break
            if b["open"] <= dn: out = "dn"; break
            hu, hd = b["high"] >= up, b["low"] <= dn
            if hu and hd: out = "both"; break
            if hu: out = "up"; break
            if hd: out = "dn"; break
        if out != "neither": tmin.append((b["ts"] - eb["ts"]).total_seconds() / 60)
        win = {"long": "up", "short": "dn"}[side]
        res[side][d] = "target" if out == win else ("both" if out == "both" else ("neither" if out == "neither" else "stop"))
for side in res:
    v = list(res[side].values()); tg, sp, bo = v.count("target"), v.count("stop"), v.count("both")
    print(f"FP {side}: n={len(v)} target={tg} stop={sp} both={bo} neither={v.count('neither')} pct={tg/(tg+sp)*100:.1f} range {tg/(len(v))*100:.1f}-{(tg+bo)/len(v)*100:.1f}")
print("FP skipped", skipped, "median minutes to level", np.median(tmin))
st = result("70d18cac9ede"); print("stored figures:", json.dumps(st["figures"])[:600])
# ---- 2. sessions ranges NQ
W = {"asia": ((9, 0, TK), (15, 0, TK)), "london": ((8, 0, LN), (13, 0, LN)), "ny_morning": ((9, 30, NY), (12, 0, NY)), "ny_afternoon": ((12, 0, NY), (16, 0, NY))}
for name, (a, b) in W.items():
    rng = []; lo = {}
    for d in sorted(days):
        s, e = at(d, *a), at(d, *b)
        if s is None or e is None or e <= s: lo["missing"] = lo.get("missing", 0) + 1; continue
        stt, bars = window(days, d, s, e, bar)
        if stt != "ok": lo[stt] = lo.get(stt, 0) + 1; continue
        rng.append(max(x["high"] for x in bars) - min(x["low"] for x in bars))
    print(f"SESSION {name}: n={len(rng)} median={np.median(rng):.2f} mean={np.mean(rng):.2f} left_out={lo}")
# ---- 3. ES eth / rth up days, 5m bars
edays, _ = load("ESZ2026", "5m"); b5 = timedelta(minutes=5)
for name, (a, b) in {"eth": ((18, 0, NY), (17, 0, NY)), "rth": ((9, 30, NY), (16, 0, NY))}.items():
    ups = []; ch = []; lo = {}
    for d in sorted(edays):
        if name == "eth": s = datetime(d.year, d.month, d.day, 18, 0, tzinfo=NY) - timedelta(days=1); e = datetime(d.year, d.month, d.day, 17, 0, tzinfo=NY)
        else: s, e = at(d, *a), at(d, *b)
        stt, bars = window(edays, d, s, e, b5)
        if stt != "ok": lo[stt] = lo.get(stt, 0) + 1; continue
        c = bars[-1]["close"] - bars[0]["open"]; ch.append(c); ups.append(c > 0)
    print(f"ES {name}: n={len(ups)} up={sum(ups)} ({sum(ups)/len(ups)*100:.1f}%) mean={np.mean(ch):.2f} median={np.median(ch):.2f} left_out={lo}")
print("ES trade dates", len(edays))
