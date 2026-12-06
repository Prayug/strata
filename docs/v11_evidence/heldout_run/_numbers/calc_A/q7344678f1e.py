"""SPY 15:00 -> 16:00 close absolute % move on previous-session VIX close > 20 days, split by weekday."""
import argparse, datetime as dt, json
import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
DEFAULT_START = "2016-01-01"
# NYSE early closes (13:00) in the minute-bar years; checked against the bars (these sessions end at 12:59)
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def daily(sym):
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def minutes(sym, years):
    fr = []
    for y in years:
        try:
            fr.append(pl.read_parquet(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/{y}.parquet"))
        except FileNotFoundError:
            pass
    if not fr:
        return None
    m = pl.concat(fr).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(t=pl.col("ts").dt.convert_time_zone("America/New_York"))
    m = m.with_columns(d=pl.col("t").dt.date(), mm=pl.col("t").dt.hour().cast(pl.Int32) * 60 + pl.col("t").dt.minute().cast(pl.Int32))
    m = m.with_columns(C=pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960))
    m = m.filter((pl.col("mm") >= 570) & (pl.col("mm") < pl.col("C")))
    m = m.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    whole = m.group_by("d").agg(f=pl.col("mm").min(), l=pl.col("mm").max(), C=pl.col("C").first())
    whole = whole.filter((pl.col("f") <= 585) & (pl.col("l") + 1 >= pl.col("C") - 15))
    return m.filter(pl.col("d").is_in(whole["d"].implode())).sort("ts")


SPLIT = True
ALT = False
WHAT = "SPY: |16:00 close / 15:00 price - 1| * 100, mean and median per weekday (Monday to Friday), on sessions from 2016 where the VIX close of the previous session was above 20"

def vix_closes():
    v = pl.read_parquet(f"{DATA}/cboe/VIX/underlying/index/1d/v1/data/daily.parquet")
    v = v.filter(pl.col("close").is_not_null()).with_columns(pl.col("close").round(4))
    return dict(zip(v["date"].to_list(), v["close"].to_list()))


def stats(x):
    x = np.array(x)
    return {"n": int(len(x)), "mean_abs_pct": float(x.mean()) if len(x) else None,
            "median_abs_pct": float(np.median(x)) if len(x) else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start or DEFAULT_START)
    end = dt.date.fromisoformat(a.end) if a.end else None
    D = daily(SYM)
    alld = D["date"].to_list()
    prev = {alld[i]: (alld[i - 1] if i > 0 else None) for i in range(len(alld))}
    P = D.filter(pl.col("date") >= start)
    if end:
        P = P.filter(pl.col("date") <= end)
    dates = P["date"].to_list()
    closes = dict(zip(P["date"].to_list(), P["close"].to_list()))
    VIX = vix_closes()
    M = minutes(SYM, range(dates[0].year, dates[-1].year + 1)) if dates else None
    p15 = {}
    if M is not None:
        M = M.filter(pl.col("d").is_in(dates))
        t = M.filter(pl.col("mm") < 900).group_by("d").agg(p=pl.col("close").last(), C=pl.col("C").first())
        p15 = dict((r[0], (r[1], r[2])) for r in t.iter_rows())

    def move(d):
        x = p15.get(d)
        if x is None or x[1] != 960 or x[0] == 0:
            return None
        return abs((closes[d] / x[0] - 1) * 100)

    def run(vixday):
        sel, unknown, vals, novalue = [], 0, [], 0
        for d in dates:
            vd = prev[d] if vixday == "prev" else d
            vx = VIX.get(vd) if vd is not None else None
            if vx is None:
                unknown += 1
                continue
            if not (np.round(vx, 6) > 20):
                continue
            sel.append(d)
            mv = move(d)
            if mv is None:
                novalue += 1
            else:
                vals.append((d, mv))
        return sel, unknown, vals, novalue

    def figs(vals, novalue):
        f = stats([v for _, v in vals])
        f["selected_sessions_no_value"] = novalue
        if SPLIT:
            names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
            for k, nm in enumerate(names):
                g = stats([v for d, v in vals if d.weekday() == k])
                f[f"{nm}_n"] = g["n"]
                f[f"{nm}_mean_abs_pct"] = g["mean_abs_pct"]
                f[f"{nm}_median_abs_pct"] = g["median_abs_pct"]
        return f

    sel, unk, vals, nv = run("prev")
    alt = {}
    s2, u2, v2, n2 = run("same")
    alt["VIX close of the same day above 20"] = {"figures": dict(figs(v2, n2), selected_sessions=len(s2))}
    f = figs(vals, nv)
    f["sessions_vix_unknown"] = unk
    out = {
        "what": WHAT,
        "period": [str(dates[0]), str(dates[-1])] if dates else [None, None],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": len(sel),
        "figures": f,
        "alternatives": alt if ALT else {},
        "conventions": [
            "VIX condition: CBOE VIX daily close on the SPY session before (session i-1), rounded to 4 decimals, strictly > 20",
            "price at 15:00 = close of the last one-minute bar starting before 15:00 (the 14:59 bar)",
            "16:00 close = daily record close (Yahoo), prices rounded to 4 decimals",
            "only whole minute sessions (first bar by 09:45, last bar within 15 minutes of the close); before 2016 no minute bars",
            "early-close days (13:00) have no 15:00 price: selected but no value, counted apart",
            "sessions_meeting_conditions = sessions selected by the VIX condition; figures over those with a value",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
