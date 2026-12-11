"""Independent reference calculations for the recompute-studies audit.

Reads ONLY the raw Parquet files of the sandbox store (no import of strata). pandas + numpy.
Written BEFORE any Strata plan was run. Each block states the definition it uses and writes mine_<n>.json.

Data used
  daily record : datasets/yahoo/<SYM>/underlying/trade/1d/v1/data/daily.parquet   (date, open, high, low, close, volume)
  minute record: datasets/alpaca/<SYM>/underlying/trade/1m/v1/data/<YYYY>.parquet (ts UTC = START of the bar)
Period for every question: sessions 2016-01-04 .. 2026-12-10 (the span of the minute record), unless said otherwise.
"""
import glob
import json
import os

import numpy as np
import pandas as pd

D = "<scratch>/sandbox/recompute-studies/market/datasets"
OUT = "<scratch>/findings/recompute-studies"
P0, P1 = pd.Timestamp("2016-01-04"), pd.Timestamp("2026-12-10")


def daily(sym):
    d = pd.read_parquet(f"{D}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d["date"] = pd.to_datetime(d["date"])
    d = d.sort_values("date").reset_index(drop=True)
    assert d["date"].is_unique and d[["open", "high", "low", "close"]].notna().all().all()
    return d


def minutes(sym):
    files = sorted(glob.glob(f"{D}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    m = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    ny = m["ts"].dt.tz_convert("America/New_York")
    m["date"] = pd.to_datetime(ny.dt.date)
    m["minute"] = ny.dt.hour * 60 + ny.dt.minute
    m = m.sort_values(["date", "minute"]).reset_index(drop=True)
    assert not m.duplicated(["date", "minute"]).any()
    return m


def dump(n, obj):
    with open(os.path.join(OUT, f"mine_{n}.json"), "w") as f:
        json.dump(obj, f, indent=1, default=str)
    brief = {k: v for k, v in obj.items() if not isinstance(v, (list,)) or len(v) < 12}
    print(f"--- mine_{n}:", json.dumps(brief, default=str)[:1800])


def ds(dates):
    return [pd.Timestamp(x).strftime("%Y-%m-%d") for x in dates]


spy_d = daily("SPY")
spy_m = minutes("SPY")
qqq_d = daily("QQQ")

# ---- per-session table from the minute record ------------------------------------------------------------------
g = spy_m.groupby("date", sort=True)
ses = pd.DataFrame({
    "m_first": g["minute"].min(), "m_last": g["minute"].max(), "nbars": g["minute"].size(),
    "m_open": g["open"].first(), "m_high": g["high"].max(), "m_low": g["low"].min(), "m_lastclose": g["close"].last(),
})
# first minute at which the session's highest high / lowest low is printed
idx_hi = spy_m.loc[spy_m["high"] == spy_m.groupby("date")["high"].transform("max")].groupby("date")["minute"].min()
idx_lo = spy_m.loc[spy_m["low"] == spy_m.groupby("date")["low"].transform("min")].groupby("date")["minute"].min()
ses["t_high"], ses["t_low"] = idx_hi, idx_lo
ses["close_min"] = np.where(ses["m_last"] <= 779, 780, 960)  # the session's closing minute as the bars show it

d = spy_d.copy()
d["prev_close"] = d["close"].shift(1)
d["prev_high"] = d["high"].shift(1)
d["prev_low"] = d["low"].shift(1)
d["ret"] = (d["close"] / d["prev_close"] - 1) * 100
d["wd"] = d["date"].dt.dayofweek
d = d.set_index("date").join(ses, how="left")
P = d.loc[P0:P1].copy()
print("sessions in period:", len(P), "with minute bars:", int(P["nbars"].notna().sum()))
odd = P[(P["m_first"] != 570) | (~P["m_last"].isin([959, 779]))]
print("sessions whose bars do not run 09:30..close-1:", ds(odd.index), odd[["m_first", "m_last", "nbars"]].values.tolist())
short = P[(P["close_min"] == 780)]
print("sessions ending 12:59:", len(short))

# ===== 1. What percentage of SPY trading days are green? ===========================================================
a = P["close"] > P["open"]                 # A: daily-record close above daily-record open
b = P["close"] > P["prev_close"]           # B: close above the previous close
c = P["close"] > P["m_open"]               # C: daily-record close above the 09:30 minute bar's open
dump(1, {
    "question": "What percentage of SPY trading days are green? 2016-01-04..2026-12-10",
    "definition": "A: close > open, both from the daily record. B: close > previous session's close. C: daily close > open of the 09:30 minute bar.",
    "sessions": len(P),
    "A_green": int(a.sum()), "A_pct": round(100 * a.mean(), 4),
    "B_green": int(b.sum()), "B_pct": round(100 * b.mean(), 4),
    "C_green": int(c.sum()), "C_pct": round(100 * c.mean(), 4),
    "A_equal_open_close": int((P["close"] == P["open"]).sum()),
    "A_vs_C_differ_on": ds(P.index[a != c]),
    "A_days": ds(P.index[a]), "C_days": ds(P.index[c]), "B_days": ds(P.index[b]),
})

# ===== 2. Which weekday has historically been the strongest? ======================================================
names = ["Mon", "Tue", "Wed", "Thu", "Fri"]
wk = {}
for i, nme in enumerate(names):
    r = P.loc[P["wd"] == i, "ret"]
    oc = (P.loc[P["wd"] == i, "close"] / P.loc[P["wd"] == i, "open"] - 1) * 100
    wk[nme] = {"sessions": int(r.size), "mean_close_to_close_pct": round(float(r.mean()), 6), "median_cc_pct": round(float(r.median()), 6),
               "share_up_cc_pct": round(float((r > 0).mean() * 100), 4), "mean_open_to_close_pct_daily_open": round(float(oc.mean()), 6)}
dump(2, {
    "question": "Average SPY return by weekday, 2016-01-04..2026-12-10",
    "definition": "return = close / previous session's close - 1, in percent, daily record; grouped by the weekday of the session.",
    "by_weekday": wk, "strongest_by_mean_cc": max(wk, key=lambda k: wk[k]["mean_close_to_close_pct"]),
})

# ===== 3 / 4. Time of the daily high / low ==========================================================================
M = P[P["nbars"].notna()].copy()


def tdist(col):
    t = M[col].astype(int)
    half = ((t - 570) // 30) * 30 + 570
    by_half = half.value_counts().sort_index()
    top_min = t.value_counts().head(5)
    return {
        "sessions": int(t.size),
        "by_half_hour": {f"{int(k)//60:02d}:{int(k)%60:02d}": int(v) for k, v in by_half.items()},
        "most_common_half_hour": f"{int(by_half.idxmax())//60:02d}:{int(by_half.idxmax())%60:02d}",
        "share_first_half_hour_pct": round(100 * float((t < 600).mean()), 4),
        "share_last_half_hour_pct_full_days": round(100 * float(((t >= 930) & (M["close_min"] == 960)).sum() / (M["close_min"] == 960).sum()), 4),
        "count_at_0930": int((t == 570).sum()), "count_at_1559": int((t == 959).sum()),
        "top_minutes": {f"{int(k)//60:02d}:{int(k)%60:02d}": int(v) for k, v in top_min.items()},
        "median_minute": float(t.median()), "mean_minute": round(float(t.mean()), 4),
    }


# variant that also counts the official (daily-record) close as a last observation at close-1 minute
def t_with_close(kind):
    out = M["t_high" if kind == "high" else "t_low"].astype(int).copy()
    if kind == "high":
        later = M["close"] > M["m_high"] + 1e-9
    else:
        later = M["close"] < M["m_low"] - 1e-9
    out[later] = M.loc[later, "close_min"] - 1
    return out, int(later.sum())


th2, nh2 = t_with_close("high")
tl2, nl2 = t_with_close("low")
dump(3, {
    "question": "What time of day is the SPY daily high most commonly reached? 2016-01-04..2026-12-10",
    "definition": "per session, the New York start minute of the FIRST 1-minute bar whose high equals the highest high of that session's minute bars. Variant W: the daily-record close is one more observation stamped close-1 (15:59 / 12:59) when it is above every bar high.",
    **tdist("t_high"),
    "W_sessions_where_official_close_is_the_high": nh2, "W_count_at_last_minute": int((th2 == M["close_min"] - 1).sum()),
    "W_mean_minute": round(float(th2.mean()), 4), "W_median_minute": float(th2.median()),
    "W_by_half_hour": {f"{int(k)//60:02d}:{int(k)%60:02d}": int(v) for k, v in (((th2 - 570) // 30) * 30 + 570).value_counts().sort_index().items()},
    "per_session": {k: int(v) for k, v in zip(ds(M.index), M["t_high"].astype(int))},
    "per_session_W": {k: int(v) for k, v in zip(ds(M.index), th2)},
})
dump(4, {
    "question": "What time of day is the SPY daily low most commonly reached? 2016-01-04..2026-12-10",
    "definition": "as question 3 with the lowest low.",
    **tdist("t_low"),
    "W_sessions_where_official_close_is_the_low": nl2, "W_count_at_last_minute": int((tl2 == M["close_min"] - 1).sum()),
    "W_mean_minute": round(float(tl2.mean()), 4), "W_median_minute": float(tl2.median()),
    "W_by_half_hour": {f"{int(k)//60:02d}:{int(k)%60:02d}": int(v) for k, v in (((tl2 - 570) // 30) * 30 + 570).value_counts().sort_index().items()},
    "per_session": {k: int(v) for k, v in zip(ds(M.index), M["t_low"].astype(int))},
    "per_session_W": {k: int(v) for k, v in zip(ds(M.index), tl2)},
})

# ===== 5. How large is the average opening gap? =====================================================================
gap_m = (M["m_open"] / M["prev_close"] - 1) * 100      # 09:30 bar open against previous daily close
gap_d = (P["open"] / P["prev_close"] - 1) * 100        # daily-record open against previous daily close
dump(5, {
    "question": "How large is the average SPY opening gap? 2016-01-04..2026-12-10",
    "definition": "gap% = (open / previous session's daily-record close - 1) * 100. M: open = open of the 09:30 minute bar. D: open = daily-record open.",
    "M_sessions": int(gap_m.size), "M_mean_pct": round(float(gap_m.mean()), 6), "M_mean_abs_pct": round(float(gap_m.abs().mean()), 6),
    "M_median_abs_pct": round(float(gap_m.abs().median()), 6), "M_up": int((gap_m > 0).sum()), "M_down": int((gap_m < 0).sum()), "M_zero": int((gap_m == 0).sum()),
    "D_sessions": int(gap_d.size), "D_mean_pct": round(float(gap_d.mean()), 6), "D_mean_abs_pct": round(float(gap_d.abs().mean()), 6),
    "D_median_abs_pct": round(float(gap_d.abs().median()), 6), "D_up": int((gap_d > 0).sum()), "D_down": int((gap_d < 0).sum()), "D_zero": int((gap_d == 0).sum()),
    "sessions_where_daily_open_differs_from_0930_open_by_more_than_5c": int(((M["open"] - M["m_open"]).abs() > 0.05).sum()),
    "per_session_M": {k: round(float(v), 6) for k, v in zip(ds(M.index), gap_m)},
})

# ===== 6. How often are opening gaps filled? ========================================================================
up = M["m_open"] > M["prev_close"]
dn = M["m_open"] < M["prev_close"]
fill_up = up & (M["m_low"] <= M["prev_close"])
fill_dn = dn & (M["m_high"] >= M["prev_close"])
# variant W: the official close also counts as an observation (a gap up is filled if the daily close is at/below the previous close)
fill_up_w = up & ((M["m_low"] <= M["prev_close"]) | (M["close"] <= M["prev_close"]))
fill_dn_w = dn & ((M["m_high"] >= M["prev_close"]) | (M["close"] >= M["prev_close"]))
big = gap_m.abs() >= 0.25
dump(6, {
    "question": "How often are SPY opening gaps filled the same day? 2016-01-04..2026-12-10",
    "definition": "gap up: 09:30 bar open > previous daily close; filled when the lowest low of the session's minute bars <= previous close. gap down mirrored with the highest high. Variant W also counts the daily-record close as an observation.",
    "sessions": int(len(M)), "gap_up": int(up.sum()), "gap_down": int(dn.sum()), "no_gap": int((~up & ~dn).sum()),
    "gap_up_filled": int(fill_up.sum()), "gap_up_fill_pct": round(100 * fill_up.sum() / up.sum(), 4),
    "gap_down_filled": int(fill_dn.sum()), "gap_down_fill_pct": round(100 * fill_dn.sum() / dn.sum(), 4),
    "all_filled": int((fill_up | fill_dn).sum()), "all_fill_pct": round(100 * (fill_up | fill_dn).sum() / (up | dn).sum(), 4),
    "W_gap_up_filled": int(fill_up_w.sum()), "W_gap_down_filled": int(fill_dn_w.sum()),
    "gaps_of_0.25pct_or_more": int(big.sum()), "of_those_filled": int(((fill_up | fill_dn) & big).sum()),
    "big_fill_pct": round(100 * ((fill_up | fill_dn) & big).sum() / big.sum(), 4),
    "gap_up_days": ds(M.index[up]), "gap_up_filled_days": ds(M.index[fill_up]),
    "gap_down_days": ds(M.index[dn]), "gap_down_filled_days": ds(M.index[fill_dn]),
})

# ===== 7. Does the first hour predict the final hour? ===============================================================
mm = spy_m.set_index(["date", "minute"])["close"]


def px_before(minute):
    """close of the last bar that STARTS before `minute` (so 10:30 = the 10:29 bar when it exists)."""
    sub = spy_m[spy_m["minute"] < minute].groupby("date").agg(c=("close", "last"), m=("minute", "last"))
    return sub["c"].reindex(M.index), sub["m"].reindex(M.index)


p1030, m1030 = px_before(630)
p1500, m1500 = px_before(900)
full = M["close_min"] == 960
fh = (p1030 / M["m_open"] - 1) * 100
lh = (M["close"] / p1500 - 1) * 100                      # 15:00 -> official close
lh_bar = (M["m_lastclose"] / p1500 - 1) * 100            # 15:00 -> close of the 15:59 bar
F = M[full].index
fhF, lhF, lhbF = fh[F], lh[F], lh_bar[F]
upf, dnf = fhF > 0, fhF < 0
dump(7, {
    "question": "Does the first hour predict the final hour (SPY)? 2016-01-04..2026-12-10",
    "definition": "first hour = price at 10:30 / 09:30 bar open - 1; final hour = daily-record close / price at 15:00 - 1; price at T = close of the last minute bar starting before T. Full sessions only (the 22 sessions ending 13:00 have no 15:00). Variant BAR ends the final hour at the 15:59 bar's close.",
    "full_sessions": int(len(F)), "first_hour_up": int(upf.sum()), "first_hour_down": int(dnf.sum()), "first_hour_flat": int((fhF == 0).sum()),
    "final_up_given_first_up": int((upf & (lhF > 0)).sum()), "final_up_given_first_up_pct": round(100 * (upf & (lhF > 0)).sum() / upf.sum(), 4),
    "final_up_given_first_down": int((dnf & (lhF > 0)).sum()), "final_up_given_first_down_pct": round(100 * (dnf & (lhF > 0)).sum() / dnf.sum(), 4),
    "final_up_all": int((lhF > 0).sum()), "final_up_all_pct": round(100 * (lhF > 0).mean(), 4),
    "mean_final_hour_pct_given_first_up": round(float(lhF[upf].mean()), 6), "mean_final_hour_pct_given_first_down": round(float(lhF[dnf].mean()), 6),
    "mean_final_hour_pct_all": round(float(lhF.mean()), 6),
    "correlation_first_final": round(float(np.corrcoef(fhF, lhF)[0, 1]), 6),
    "BAR_final_up_given_first_up": int((upf & (lhbF > 0)).sum()), "BAR_final_up_given_first_down": int((dnf & (lhbF > 0)).sum()),
    "BAR_mean_final_hour_pct_given_first_up": round(float(lhbF[upf].mean()), 6),
    "sessions_whose_bar_before_1030_is_not_1029": ds(M.index[(m1030 != 629)]), "sessions_whose_bar_before_1500_is_not_1459": ds(F[(m1500[F] != 899)]),
    "first_up_days": ds(F[upf]), "first_up_final_up_days": ds(F[upf & (lhF > 0)]),
})

# ===== 8. How often does SPY close near its daily high? ============================================================
rng_d = (P["high"] - P["low"])
pos_d = (P["close"] - P["low"]) / rng_d
hi_m = np.maximum(M["m_high"], M["close"])
lo_m = np.minimum(M["m_low"], M["close"])
pos_m = (M["close"] - lo_m) / (hi_m - lo_m)
within_d = P["close"] >= P["high"] * (1 - 0.001)
within_m = M["close"] >= hi_m * (1 - 0.001)
dump(8, {
    "question": "How often does SPY close near its daily high? 2016-01-04..2026-12-10",
    "definition": "X: close within 0.1% of the day's high (close >= high * 0.999). Y: close in the top tenth of the day's range ((close-low)/(high-low) >= 0.9). D uses the daily record's high/low/close; M uses the highest/lowest minute-bar price together with the daily close.",
    "D_sessions": int(len(P)), "D_X_count": int(within_d.sum()), "D_X_pct": round(100 * within_d.mean(), 4),
    "D_Y_count": int((pos_d >= 0.9).sum()), "D_Y_pct": round(100 * (pos_d >= 0.9).mean(), 4),
    "M_sessions": int(len(M)), "M_X_count": int(within_m.sum()), "M_X_pct": round(100 * within_m.mean(), 4),
    "M_Y_count": int((pos_m >= 0.9).sum()), "M_Y_pct": round(100 * (pos_m >= 0.9).mean(), 4),
    "close_equals_daily_high": int((P["close"] == P["high"]).sum()),
    "daily_high_above_minute_high_by_more_than_10c": int((M["high"] - hi_m > 0.10).sum()),
    "D_X_days": ds(P.index[within_d]), "M_X_days": ds(M.index[within_m]),
})

# ===== 9. Average Monday return following a red Friday =============================================================
dd = spy_d.copy()
dd["prev_close"] = dd["close"].shift(1)
dd["ret"] = (dd["close"] / dd["prev_close"] - 1) * 100
dd["wd"] = dd["date"].dt.dayofweek
dd["prev_date"] = dd["date"].shift(1)
dd["prev_wd"] = dd["wd"].shift(1)
dd["prev_ret"] = dd["ret"].shift(1)
dd["prev_oc_red"] = (dd["close"] < dd["open"]).shift(1)
dd = dd.set_index("date").loc[P0:P1]
mon = dd[dd["wd"] == 0]
mon_after_fri = mon[(mon["prev_wd"] == 4) & ((mon.index - mon["prev_date"]).dt.days == 3)]
q9 = mon_after_fri[mon_after_fri["prev_ret"] < 0]
q9b = mon_after_fri[mon_after_fri["prev_oc_red"] == True]  # noqa: E712
# looser reading: a Monday whose PREVIOUS SESSION was red, whatever weekday that was (Friday holiday -> Thursday)
q9c = mon[mon["prev_ret"] < 0]
dump(9, {
    "question": "What is the average SPY Monday return following a red Friday? 2016-01-04..2026-12-10",
    "definition": "Mondays whose previous session is the Friday three calendar days earlier and that Friday closed below ITS previous close; return = Monday close / Friday close - 1 in percent. Variant OC: Friday red = close < open (daily record). Variant ANY: Monday whose previous session (any weekday) closed down.",
    "mondays": int(len(mon)), "mondays_after_a_friday_session": int(len(mon_after_fri)),
    "n": int(len(q9)), "mean_pct": round(float(q9["ret"].mean()), 6), "median_pct": round(float(q9["ret"].median()), 6), "share_up_pct": round(100 * float((q9["ret"] > 0).mean()), 4),
    "all_mondays_mean_pct": round(float(mon["ret"].mean()), 6),
    "OC_n": int(len(q9b)), "OC_mean_pct": round(float(q9b["ret"].mean()), 6),
    "ANY_n": int(len(q9c)), "ANY_mean_pct": round(float(q9c["ret"].mean()), 6),
    "days": ds(q9.index),
})

# ===== 10. If yesterday was down 2%, how often does today recover? ==================================================
full_d = spy_d.copy()
full_d["prev_close"] = full_d["close"].shift(1)
full_d["ret"] = (full_d["close"] / full_d["prev_close"] - 1) * 100
full_d["prev_ret"] = full_d["ret"].shift(1)
full_d = full_d.set_index("date")
q10 = full_d.loc[P0:P1]
sel = q10[q10["prev_ret"] <= -2.0]
selH = full_d[full_d["prev_ret"] <= -2.0]
dump(10, {
    "question": "If yesterday was down 2% or more, how often does SPY close up today? 2016-01-04..2026-12-10 (and whole daily history)",
    "definition": "yesterday: close / close of the session before - 1 <= -2%. today recovers: close > yesterday's close. Daily record only.",
    "n": int(len(sel)), "up_today": int((sel["ret"] > 0).sum()), "up_pct": round(100 * float((sel["ret"] > 0).mean()), 4),
    "mean_today_pct": round(float(sel["ret"].mean()), 6), "median_today_pct": round(float(sel["ret"].median()), 6),
    "baseline_sessions": int(len(q10)), "baseline_up_pct": round(100 * float((q10["ret"] > 0).mean()), 4),
    "H_n": int(len(selH)), "H_up_today": int((selH["ret"] > 0).sum()), "H_up_pct": round(100 * float((selH["ret"] > 0).mean()), 4), "H_mean_today_pct": round(float(selH["ret"].mean()), 6),
    "H_first": str(full_d.index[0].date()), "H_sessions_with_a_prev_ret": int(full_d["prev_ret"].notna().sum()),
    "days": ds(sel.index),
})

# ===== 11. What happens after three consecutive red days? ============================================================
fd = full_d.copy()
red = (fd["ret"] < 0)
r1, r2, r3, r4 = red.shift(1), red.shift(2), red.shift(3), red.shift(4)
atleast3 = (r1 == True) & (r2 == True) & (r3 == True)  # noqa: E712
exactly3 = atleast3 & (r4 == False)  # noqa: E712
fd["atleast3"], fd["exactly3"] = atleast3, exactly3
w = fd.loc[P0:P1]
s3, e3 = w[w["atleast3"]], w[w["exactly3"]]
dump(11, {
    "question": "What happens after three consecutive red days (SPY)? 2016-01-04..2026-12-10",
    "definition": "red day: close below the previous session's close. AT LEAST: the three sessions before today were all red. EXACTLY: and the one before them was not red. Outcome: today's close / yesterday's close - 1.",
    "atleast_n": int(len(s3)), "atleast_up": int((s3["ret"] > 0).sum()), "atleast_up_pct": round(100 * float((s3["ret"] > 0).mean()), 4), "atleast_mean_pct": round(float(s3["ret"].mean()), 6),
    "exactly_n": int(len(e3)), "exactly_up": int((e3["ret"] > 0).sum()), "exactly_up_pct": round(100 * float((e3["ret"] > 0).mean()), 4), "exactly_mean_pct": round(float(e3["ret"].mean()), 6),
    "baseline_mean_pct": round(float(w["ret"].mean()), 6), "baseline_up_pct": round(100 * float((w["ret"] > 0).mean()), 4),
    "atleast_days": ds(s3.index), "exactly_days": ds(e3.index),
})

# ===== 12. If price breaks yesterday's high, does it typically continue? ============================================
# yesterday's high: D = daily-record high of the previous session; M = highest minute-bar high (with the daily close) of the previous session
M2 = M.copy()
M2["hi_m"] = np.maximum(M2["m_high"], M2["close"])
full_hi_m = pd.Series(np.maximum(d["m_high"], d["close"]), index=d.index)
M2["prev_hi_m"] = full_hi_m.shift(1).reindex(M2.index)
brk_d = M2["hi_m"] > M2["prev_high"]
brk_m = M2["hi_m"] > M2["prev_hi_m"]
cont_d = brk_d & (M2["close"] > M2["prev_high"])
cont_m = brk_m & (M2["close"] > M2["prev_hi_m"])
dump(12, {
    "question": "If SPY breaks yesterday's high, how often does it close above it? 2016-01-04..2026-12-10",
    "definition": "break: today's highest price (minute-bar highs and the daily close) > yesterday's high. continue: today's daily close > yesterday's high. D: yesterday's high from the daily record. M: yesterday's high from yesterday's minute bars and daily close (no value on the first minute session).",
    "sessions": int(len(M2)),
    "D_breaks": int(brk_d.sum()), "D_close_above": int(cont_d.sum()), "D_pct": round(100 * cont_d.sum() / brk_d.sum(), 4),
    "M_sessions_with_prev": int(M2["prev_hi_m"].notna().sum()), "M_breaks": int(brk_m.sum()), "M_close_above": int(cont_m.sum()), "M_pct": round(100 * cont_m.sum() / brk_m.sum(), 4),
    "D_break_days": ds(M2.index[brk_d]), "M_break_days": ds(M2.index[brk_m]), "M_cont_days": ds(M2.index[cont_m]),
})

# ===== 13 / 14. Target before stop from the open ======================================================================
dates = spy_m["date"].values
starts = np.r_[0, np.flatnonzero(dates[1:] != dates[:-1]) + 1]
ends = np.r_[starts[1:], len(dates)]
H, L, O, MN = spy_m["high"].values, spy_m["low"].values, spy_m["open"].values, spy_m["minute"].values
sess_dates = pd.to_datetime(dates[starts])
inP = (sess_dates >= P0) & (sess_dates <= P1)
closes = d["close"].reindex(sess_dates).values


def race(stop_pct, tgt_pct, side="long", use_close=False):
    """entry = open of the session's first bar. Walk bars from the first one. long: target = entry*(1+t), stop = entry*(1-s)."""
    out = {"target": [], "stop": [], "same_bar": [], "neither": []}
    for k, (a_, b_) in enumerate(zip(starts, ends)):
        if not inP[k]:
            continue
        e = O[a_]
        if side == "long":
            tg, st = e * (1 + tgt_pct / 100), e * (1 - stop_pct / 100)
            ht, hs = H[a_:b_] >= tg, L[a_:b_] <= st
        else:
            tg, st = e * (1 - tgt_pct / 100), e * (1 + stop_pct / 100)
            ht, hs = L[a_:b_] <= tg, H[a_:b_] >= st
        it = int(np.argmax(ht)) if ht.any() else 10**9
        is_ = int(np.argmax(hs)) if hs.any() else 10**9
        if use_close and it == 10**9 and is_ == 10**9:
            c_ = closes[k]
            if side == "long":
                if c_ >= tg:
                    it = 10**8
                if c_ <= st:
                    is_ = 10**8
            else:
                if c_ <= tg:
                    it = 10**8
                if c_ >= st:
                    is_ = 10**8
        key = "neither" if it == is_ == 10**9 else "same_bar" if it == is_ else "target" if it < is_ else "stop"
        out[key].append(sess_dates[k])
    n = sum(len(v) for v in out.values())
    res = {"sessions": n}
    for k_, v in out.items():
        res[k_] = len(v)
        res[k_ + "_pct"] = round(100 * len(v) / n, 4)
    res["days"] = {k_: ds(v) for k_, v in out.items()}
    return res


q13 = {
    "question": "Long at the 09:30 open: how often is the target hit before the stop? SPY 2016-01-04..2026-12-10",
    "definition": "entry = open of the first minute bar. stop S% below, target T% above entry. A level is hit in the first bar whose low <= stop / high >= target (the entry bar counts). Outcome by which bar comes first; both in one bar = same_bar; neither by the last bar = neither. Variant CLOSE also lets the daily-record close hit a level when no bar did.",
    "long_1to1_stop0.5_target0.5": race(0.5, 0.5),
    "long_1to2_stop0.5_target1.0": race(0.5, 1.0),
    "long_2to1_stop1.0_target0.5": race(1.0, 0.5),
    "short_1to2_stop0.5_target1.0": race(0.5, 1.0, "short"),
    "short_1to1_stop0.5_target0.5": race(0.5, 0.5, "short"),
    "CLOSE_long_1to1": {k: v for k, v in race(0.5, 0.5, use_close=True).items() if k != "days"},
    "CLOSE_long_1to2": {k: v for k, v in race(0.5, 1.0, use_close=True).items() if k != "days"},
}
with open(os.path.join(OUT, "mine_13.json"), "w") as f:
    json.dump(q13, f, indent=1, default=str)
for k_, v in q13.items():
    if isinstance(v, dict):
        print("--- mine_13", k_, {a_: b_ for a_, b_ in v.items() if a_ != "days"})

q14 = {
    "question": "How often are both the stop and the target inside the same recorded bar? SPY 2016-01-04..2026-12-10, long at the open",
    "definition": "as question 13 with tight levels; same_bar = the first bar that reaches either level reaches both.",
    "stop0.1_target0.1": race(0.1, 0.1),
    "stop0.05_target0.05": race(0.05, 0.05),
    "stop0.2_target0.2": race(0.2, 0.2),
}
with open(os.path.join(OUT, "mine_14.json"), "w") as f:
    json.dump(q14, f, indent=1, default=str)
for k_, v in q14.items():
    if isinstance(v, dict):
        print("--- mine_14", k_, {a_: b_ for a_, b_ in v.items() if a_ != "days"})

# ===== 15. How often does QQQ outperform SPY on the same day? =======================================================
q = qqq_d.copy()
q["ret_q"] = (q["close"] / q["close"].shift(1) - 1) * 100
j = P[["ret"]].join(q.set_index("date")[["ret_q"]], how="inner")
dump(15, {
    "question": "How often does QQQ outperform SPY on the same day? 2016-01-04..2026-12-10",
    "definition": "QQQ close/previous close - 1 > SPY close/previous close - 1, both daily records.",
    "sessions": int(len(j)), "qqq_better": int((j["ret_q"] > j["ret"]).sum()), "pct": round(100 * float((j["ret_q"] > j["ret"]).mean()), 4),
    "equal": int((j["ret_q"] == j["ret"]).sum()),
})

# ===== 16. How often does a 1% intraday decline recover before the close? ==========================================
dec = M["m_low"] <= M["m_open"] * 0.99
rec = dec & (M["close"] >= M["m_open"])
decw = np.minimum(M["m_low"], M["close"]) <= M["m_open"] * 0.99
dump(16, {
    "question": "How often does a 1% intraday decline from the open recover by the close (SPY)? 2016-01-04..2026-12-10",
    "definition": "decline: lowest minute-bar low <= 09:30 bar open * 0.99. recovered: daily-record close >= that open. Variant W lets the daily close itself be the low.",
    "sessions": int(len(M)), "declines": int(dec.sum()), "recovered": int(rec.sum()), "pct": round(100 * rec.sum() / dec.sum(), 4),
    "W_declines": int(decw.sum()),
    "decline_days": ds(M.index[dec]), "recovered_days": ds(M.index[rec]),
})
print("done")
