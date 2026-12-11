"""Second batch of independent reference calculations (questions 17-21), written BEFORE the Strata plans for them were run.
Raw Parquet only (no strata import). Conventions chosen up front:
  * a session's high/low = minute-bar highs/lows (09:30..close-1) plus the daily-record close as one more observation;
  * open = open of the 09:30 bar; price at T = close of the last bar starting before T;
  * sessions 2016-01-04..2026-12-10; the session 2019-08-12 (bars stop 15:31) is left out of every minute question.
"""
import glob, json, os
import numpy as np, pandas as pd
D = "<scratch>/sandbox/recompute-studies/market/datasets"
OUT = os.path.dirname(os.path.abspath(__file__))
d = pd.read_parquet(f"{D}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet")
d["date"] = pd.to_datetime(d["date"]); d = d.sort_values("date").set_index("date")
for c in ["open", "high", "low", "close"]:
    d[c] = d[c].round(4)          # the daily record is single precision widened to double: 280.68 is 280.679993
m = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f"{D}/alpaca/SPY/underlying/trade/1m/v1/data/*.parquet"))])
ny = m["ts"].dt.tz_convert("America/New_York"); m["date"] = pd.to_datetime(ny.dt.date); m["minute"] = ny.dt.hour * 60 + ny.dt.minute
m = m[(m.minute >= 570) & (m.minute < 960)].sort_values(["date", "minute"])
BAD = {pd.Timestamp("2019-08-12")}
sess = [s for s in d.loc["2016-01-04":"2026-12-10"].index]
G = {k: g for k, g in m.groupby("date")}

def hl(day):
    g = G[day]; c = d.at[day, "close"]
    return max(g.high.max(), c), min(g.low.min(), c)

def px_at(g, t):
    b = g[g.minute < t]; return b.close.iloc[-1] if len(b) else None

def dump(n, obj):
    json.dump(obj, open(os.path.join(OUT, f"mine_{n}.json"), "w"), indent=1, default=str)
    print(n, json.dumps({k: v for k, v in obj.items() if not isinstance(v, list)}, default=str)[:900])

# 17: long at 10:00, stop 0.5% below, target 1% above, walk bars from the 10:00 bar to the close, official close as the last observation
res = {"target": [], "stop": [], "same": [], "neither": []}
for day in sess:
    if day in BAD: continue
    g = G[day]; e = px_at(g, 600); tg, st = e * 1.01, e * 0.995
    tg, st = round(tg, 4), round(st, 4)      # Strata's documented rule: a level is rounded to 4 decimals (applied to both, so the comparison is like for like)
    w = g[g.minute >= 600]
    H = np.r_[w.high.values, d.at[day, "close"]]; L = np.r_[w.low.values, d.at[day, "close"]]
    ht, hs = np.flatnonzero(H >= tg), np.flatnonzero(L <= st)
    it = ht[0] if len(ht) else 10**9; is_ = hs[0] if len(hs) else 10**9
    k = "neither" if it == is_ == 10**9 else "same" if it == is_ else "target" if it < is_ else "stop"
    res[k].append(day.strftime("%Y-%m-%d"))
dump(17, {"question": "long at 10:00 (price at 10:00 = 09:59 bar close), stop -0.5%, target +1.0%: which first", "n": sum(map(len, res.values())),
          **{k: len(v) for k, v in res.items()}, "days": res})

# 18: excursions from the open over the session
mfe, mae = [], []
for day in sess:
    if day in BAD: continue
    o = G[day].open.iloc[0]; h, l = hl(day)
    mfe.append((h / o - 1) * 100); mae.append((l / o - 1) * 100)
mfe, mae = np.array(mfe), np.array(mae)
dump(18, {"question": "change from the open to the session high (MFE) and to the session low (MAE), percent", "n": len(mfe),
          "mfe_mean": mfe.mean(), "mfe_median": float(np.median(mfe)), "mfe_p90": float(np.percentile(mfe, 90)),
          "mae_mean": mae.mean(), "mae_median": float(np.median(mae)), "mae_p10": float(np.percentile(mae, 10))})

# 19 / 20: outside day; break of yesterday's low and recovery. Yesterday's high/low: same rule on yesterday's session
# (2015-12-31 and the day before 2019-08-13 have no usable bars -> daily record high/low for those).
def hl_any(day):
    if day in G and day not in BAD: return hl(day)
    return d.at[day, "high"], d.at[day, "low"]
idx = list(d.index)
outside, outside_up, brk_low, brk_low_rec = [], [], [], []
for day in sess:
    prev = idx[idx.index(day) - 1]
    if day in BAD: continue
    h, l = hl(day); ph, pl = hl_any(prev); c = d.at[day, "close"]; o = G[day].open.iloc[0]
    if h > ph and l < pl:
        outside.append(day.strftime("%Y-%m-%d")); outside_up += [day.strftime("%Y-%m-%d")] if c > o else []
    if l < pl:
        brk_low.append(day.strftime("%Y-%m-%d")); brk_low_rec += [day.strftime("%Y-%m-%d")] if c > pl else []
dump(19, {"question": "outside days (high above yesterday's high AND low below yesterday's low); close > open among them",
          "n_outside": len(outside), "up": len(outside_up), "days": outside, "up_days": outside_up})
dump(20, {"question": "low below yesterday's low; close back above yesterday's low", "n": len(brk_low), "recovered": len(brk_low_rec),
          "days": brk_low, "rec_days": brk_low_rec})

# 21: first five minutes up at least 0.3% (price at 09:35 vs open); close above the 09:35 price
sel, cont = [], []
for day in sess:
    if day in BAD: continue
    g = G[day]; o = g.open.iloc[0]; p = px_at(g, 575)
    if round((p / o - 1) * 100, 6) >= 0.3:
        sel.append(day.strftime("%Y-%m-%d")); cont += [day.strftime("%Y-%m-%d")] if d.at[day, "close"] > p else []
dump(21, {"question": "first 5 minutes up >= 0.3%: how often is the close above the 09:35 price", "n": len(sel), "cont": len(cont), "days": sel, "cont_days": cont})
