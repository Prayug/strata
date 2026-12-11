import polars as pl
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo
from vlib import DS
NY, TK, LN, LA = ZoneInfo("America/New_York"), ZoneInfo("Asia/Tokyo"), ZoneInfo("Europe/London"), ZoneInfo("America/Los_Angeles")
def load(c, res="1m"):
    f = pl.read_parquet(f"{DS}/cnbc/{c}/futures/trade/{res}/v1/data/2026.parquet").drop_nulls(["open","high","low","close"]).sort("ts")
    days = {}
    for b in f.to_dicts():
        ny = b["ts"].astimezone(NY); d = ny.date() + timedelta(days=1) if ny.hour >= 18 else ny.date()
        if d >= date(2026, 9, 10): days.setdefault(d, []).append(b)
    return days, f["ts"][-1]
def at(d, hh, mm, z):
    a = datetime(d.year, d.month, d.day, 18, 0, tzinfo=NY) - timedelta(days=1); t = a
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
