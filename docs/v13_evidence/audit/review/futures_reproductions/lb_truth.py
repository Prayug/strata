"""No strata import. (1) level break from raw 1m bars, the break bar's own low NOT allowed to decide a reversal. (2) a driftless walk with a horizon."""
import json, polars as pl, numpy as np
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
S = "<scratch>"
rows = json.load(open(f"{S}/review/futures/studies_out.json"))
d = pl.read_parquet(f"{S}/futures_raw/NQ_cnbc_front_1m_cnbc.parquet").sort("ts").unique("ts", keep="last", maintain_order=True)
ts = d["ts"].to_list(); H = d["high"].to_list(); L = d["low"].to_list(); O = d["open"].to_list()
pos = {t: i for i, t in enumerate(ts)}
NY = ZoneInfo("America/New_York")
def truth(r):
    t0 = datetime.fromisoformat(r["break_time"].replace("Z", "+00:00")); y, m, dd = map(int, r["trade_date"].split("-"))
    end = datetime(y, m, dd, 16, 0, tzinfo=NY).astimezone(timezone.utc)
    lvl, cont, rev = r["level"], r["continuation_level"], r["other_level"]
    # find the first 1m bar at or after t0 whose high is above the level
    i = next(k for k in range(pos.get(t0, 0), len(ts)) if ts[k] >= t0 and H[k] > lvl)
    if H[i] >= cont: return "continuation"       # the high is at or after the break; the low before it cannot be told apart, so it is not used
    for k in range(i + 1, len(ts)):
        if ts[k] >= end: return "neither"
        up, dn = H[k] >= cont, L[k] <= rev
        if O[k] >= cont: return "continuation"
        if O[k] <= rev: return "reversal"
        if up and dn: return "both"
        if up: return "continuation"
        if dn: return "reversal"
    return "neither"
for k in ("lb5", "lb1"):
    br = [r for r in rows[k]["_rows"] if r["broken"]]
    tr = [truth(r) for r in br]
    from collections import Counter
    print(k, "study:", dict(Counter(r["outcome"] for r in br)), "| 1m bars, break bar's low not counted as a reversal:", dict(Counter(tr)))
# (2) SYNTHETIC driftless walk: target 150 above, stop 75 below, a horizon that leaves about 74% undecided
rng = np.random.default_rng(1); n, steps = 200_000, 60
for sig in (5.0, 6.0, 7.0):
    x = np.cumsum(rng.normal(0, sig, (n, steps)), axis=1)
    up = (x >= 150); dn = (x <= -75)
    fu = np.where(up.any(1), up.argmax(1), steps + 1); fd = np.where(dn.any(1), dn.argmax(1), steps + 1)
    t = (fu < fd).sum(); s = (fd < fu).sum()
    print(f"driftless walk sigma {sig}/step: neither {100 * (1 - (t + s) / n):.1f}%, target first among decided {100 * t / (t + s):.1f}% (the study's baseline says 33.3%)")
