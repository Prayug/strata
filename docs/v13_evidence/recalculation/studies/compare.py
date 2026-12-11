"""Step (d): my lists against Strata's stored lists, session by session, with the raw values of every disagreement.
Run with the system python that has pandas: /opt/anaconda3/bin/python3 compare.py
"""
import glob
import json

import numpy as np
import pandas as pd

D = "<scratch>/sandbox/recompute-studies/market/datasets"
pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.precision", 6)


def mine(n):
    return json.load(open(f"mine_{n}.json"))


def rec(name):
    return json.load(open(f"rec_{name}.json"))


def raw(name, measure=0):
    r = rec(name)
    return r["_raw"]["first"] if measure == 0 else r["more"][measure - 1]["_raw"]["first"]


d = pd.read_parquet(f"{D}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet")
d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
d = d.set_index("date")
d["prev_close"] = d["close"].shift(1)
m = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f"{D}/alpaca/SPY/underlying/trade/1m/v1/data/*.parquet"))], ignore_index=True)
ny = m["ts"].dt.tz_convert("America/New_York")
m["date"] = ny.dt.strftime("%Y-%m-%d")
m["minute"] = ny.dt.hour * 60 + ny.dt.minute
g = m.groupby("date")
s = pd.DataFrame({"m_open": g["open"].first(), "m_high": g["high"].max(), "m_low": g["low"].min(), "m_last": g["close"].last(), "last_min": g["minute"].max()})
T = d.join(s)
T["prev_m_high"] = T["m_high"].shift(1)
T["prev_d_high"] = T["high"].shift(1)


def show(dates, cols):
    if not dates:
        return
    print(T.loc[sorted(dates), cols].to_string(float_format=lambda x: f"{x:.6f}"))


def diff(label, mine_set, strata_set):
    a, b = set(mine_set), set(strata_set)
    print(f"\n### {label}: mine {len(a)}, strata {len(b)}, only mine {len(a - b)}, only strata {len(b - a)}")
    return sorted(a - b), sorted(b - a)


# ---- 1a green close > open
r = raw("1a_green_close_gt_open")["measure"]
om, os_ = diff("1a green (mine C: daily close > 09:30 bar open)", mine(1)["C_days"], r["hits"])
show(om + os_, ["open", "close", "m_open", "last_min"])
om, os_ = diff("1a green (mine A: daily close > daily open)", mine(1)["A_days"], r["hits"])
print(" only mine:", om[:40], "\n only strata:", os_[:40])
show((om + os_)[:12], ["open", "close", "m_open"])
om, os_ = diff("1b green close > prev close", mine(1)["B_days"], raw("1b_green_close_gt_prev_close")["measure"]["hits"])

# ---- 3/4 time of high / low: per-session times.  Strata keeps the values of a time_distribution?
for n, name, k in ((3, "3_time_of_high", "high"), (4, "4_time_of_low", "low")):
    rw = raw(name)["measure"]
    print(f"\n### {name}: keys of the stored measure: {sorted(rw.keys())}")
    vals = rw.get("values")
    if vals:
        sv = {a: b for a, b in vals}
        mw, mb = mine(n)["per_session_W"], mine(n)["per_session"]
        dw = [x for x in sv if x in mw and int(mw[x]) != int(sv[x])]
        db = [x for x in sv if x in mb and int(mb[x]) != int(sv[x])]
        print(f"   sessions strata {len(sv)}, mine {len(mw)}; differ from my W variant on {len(dw)}; from my bars-only variant on {len(db)}; not in strata: {sorted(set(mw) - set(sv))}")
        for x in dw[:10]:
            print("   W differs:", x, "mine", mw[x], "strata", sv[x])
        for x in db[:5]:
            print("   bars-only differs (official close is the extreme):", x, "mine", mb[x], "strata", sv[x], "daily close", T.loc[x, "close"], "bar high/low", T.loc[x, "m_high"], T.loc[x, "m_low"])

# ---- 5 gap: per-session values
rw = raw("5_gap")["measure"]
sv = {a: b for a, b in rw["values"]}
mg = mine(5)["per_session_M"]
dd = pd.DataFrame({"mine": pd.Series(mg), "strata": pd.Series(sv)})
dd["diff"] = (dd["mine"] - dd["strata"]).abs()
print(f"\n### 5 gap: sessions mine {dd['mine'].notna().sum()} strata {dd['strata'].notna().sum()}; max abs diff {dd['diff'].max():.6f}; over 1e-4 on {int((dd['diff'] > 1e-4).sum())}")
print(dd[dd["diff"] > 1e-4].to_string())
z = dd[(dd["strata"] == 0)]
print("   strata gap exactly 0 on:", list(z.index))
show(list(z.index), ["prev_close", "open", "m_open"])
show(["2019-08-12", "2019-08-13"], ["prev_close", "open", "high", "low", "close", "m_open", "m_high", "m_low", "m_last", "last_min"])

# ---- 6 gap fill
ra, rb = rec("6a_gap_up_fill"), rec("6b_gap_down_fill")
fa, fb = ra["more"][0]["_raw"]["first"], rb["more"][0]["_raw"]["first"]
om, os_ = diff("6a gap-up sessions", mine(6)["gap_up_days"], fa["selected"])
show(om + os_, ["prev_close", "open", "m_open", "m_low", "close"])
om, os_ = diff("6a gap-up filled", mine(6)["gap_up_filled_days"], fa["measure"]["hits"])
show(om + os_, ["prev_close", "open", "m_open", "m_low", "close", "last_min"])
om, os_ = diff("6b gap-down sessions", mine(6)["gap_down_days"], fb["selected"])
show(om + os_, ["prev_close", "open", "m_open", "m_high", "close"])
om, os_ = diff("6b gap-down filled", mine(6)["gap_down_filled_days"], fb["measure"]["hits"])
show(om + os_, ["prev_close", "open", "m_open", "m_high", "close", "last_min"])

# ---- 7 first hour / last hour
r7 = raw("7_first_vs_last_hour")
gu = r7["groups"][0]
om, os_ = diff("7 first-hour-up sessions with an outcome", mine(7)["first_up_days"], gu["measure"]["hits"] + gu["measure"]["misses"])
print(" only mine:", om, " only strata:", os_)
om, os_ = diff("7 first hour up AND final hour up", mine(7)["first_up_final_up_days"], gu["measure"]["hits"])
print(" only mine:", om, " only strata:", os_)
p1500 = m[m["minute"] < 900].groupby("date")["close"].last()
p1030 = m[m["minute"] < 630].groupby("date")["close"].last()
T["p1500"], T["p1030"] = p1500, p1030
show(om + os_, ["m_open", "p1030", "p1500", "close", "m_last", "last_min"])
print(" unknown in the first-hour-up group:", gu["measure"]["unknown"])
print(" not evaluable in the group:", gu["not_evaluable"])

# ---- 8
om, os_ = diff("8x close within 0.1% of high", mine(8)["M_X_days"], raw("8x_close_within_0.1pct_of_high")["measure"]["hits"])
show(om + os_, ["high", "low", "close", "m_high", "m_low", "last_min"])
hi = np.maximum(T["m_high"], T["close"])
lo = np.minimum(T["m_low"], T["close"])
T["pos_m"] = (T["close"] - lo) / (hi - lo)
T["pos_d"] = (T["close"] - T["low"]) / (T["high"] - T["low"])
P = T.loc["2016-01-04":"2026-12-10"]
om, os_ = diff("8y close in the top tenth of the range", list(P.index[P["pos_m"] >= 0.9]), raw("8y_close_top_tenth_of_range")["measure"]["hits"])
show(om + os_, ["high", "low", "close", "m_high", "m_low", "pos_m", "pos_d", "last_min"])

# ---- 9, 10, 11
om, os_ = diff("9 Mondays after a red Friday", mine(9)["days"], raw("9_monday_after_red_friday")["selected"])
om, os_ = diff("10 after a 2% down day", mine(10)["days"], raw("10_after_2pct_down")["selected"])
om, os_ = diff("11a after at least three red days", mine(11)["atleast_days"], raw("11a_after_3_red_at_least")["selected"])
om, os_ = diff("11b after exactly three red days", mine(11)["exactly_days"], raw("11b_after_3_red_exactly")["selected"])

# ---- 12 break of yesterday's high
r12 = rec("12_break_prev_high")
f12 = r12["more"][0]["_raw"]["first"]
om, os_ = diff("12 breaks (mine M: yesterday's high from minute bars + close)", mine(12)["M_break_days"], f12["selected"])
show(om + os_, ["prev_d_high", "prev_m_high", "m_high", "high", "close", "last_min"])
om, os_ = diff("12 breaks (mine D: yesterday's high from the daily record)", mine(12)["D_break_days"], f12["selected"])
show((om + os_)[:15], ["prev_d_high", "prev_m_high", "m_high", "high", "close", "last_min"])
om, os_ = diff("12 close above yesterday's high (mine M)", mine(12)["M_cont_days"], f12["measure"]["hits"])
show(om + os_, ["prev_d_high", "prev_m_high", "m_high", "high", "close", "last_min"])

# ---- 13 / 14 races
pairs = [("13_long_1to1", 13, "long_1to1_stop0.5_target0.5", False), ("13_long_1to2", 13, "long_1to2_stop0.5_target1.0", False), ("13_long_2to1", 13, "long_2to1_stop1.0_target0.5", False),
         ("13_short_1to2", 13, "short_1to2_stop0.5_target1.0", False), ("13_short_1to1", 13, "short_1to1_stop0.5_target0.5", False),
         ("14_tight_0.1", 14, "stop0.1_target0.1", False), ("14_tight_0.05", 14, "stop0.05_target0.05", False), ("14_tight_0.2", 14, "stop0.2_target0.2", False)]
for name, n, key, _ in pairs:
    sd = raw(name)["measure"]["dates"]
    md = mine(n)[key]["days"]
    out = []
    for mk, sk in (("target", "a_first"), ("stop", "b_first"), ("same_bar", "same_minute"), ("neither", "neither")):
        a, b = set(md[mk]), set(sd[sk])
        out.append(f"{mk}: mine {len(a)} strata {len(b)} only-mine {sorted(a - b)} only-strata {sorted(b - a)}")
    print(f"\n### {name}\n   " + "\n   ".join(out))

# ---- 16
r16 = rec("16_decline_1pct_recover")
f16 = r16["more"][0]["_raw"]["first"]
om, os_ = diff("16 sessions with a 1% decline from the open", mine(16)["decline_days"], f16["selected"])
om, os_ = diff("16 recovered", mine(16)["recovered_days"], f16["measure"]["hits"])

# ---- what did 2019-08-12 do against the levels Strata says it did NOT touch?
print("\n### 2019-08-12 (bars stop at 15:31; Strata: no minute value)")
show(["2019-08-09", "2019-08-12", "2019-08-13"], ["open", "high", "low", "close", "prev_close", "prev_d_high", "m_open", "m_high", "m_low", "m_last", "last_min"])
for name in ("6a_gap_up_fill", "6b_gap_down_fill", "12_break_prev_high", "16_decline_1pct_recover"):
    f = rec(name)["more"][0]["_raw"]["first"]
    print(f"   {name}: 2019-08-12 selected={'2019-08-12' in f['selected']} not_evaluable={'2019-08-12' in f['not_evaluable']} hit={'2019-08-12' in f['measure']['hits']} miss={'2019-08-12' in f['measure']['misses']} unknown={'2019-08-12' in f['measure']['unknown']}")
