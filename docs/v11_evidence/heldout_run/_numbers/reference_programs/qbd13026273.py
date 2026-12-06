import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"


def args(default_start=None, default_end=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=default_start)
    ap.add_argument("--end", default=default_end)
    a = ap.parse_args()
    s = dt.date.fromisoformat(a.start) if a.start else None
    e = dt.date.fromisoformat(a.end) if a.end else None
    return s, e


def r4(x):
    return np.round(np.asarray(x, dtype=float), 4)


def r6(x):
    return np.round(np.asarray(x, dtype=float), 6)


def daily(sym):
    p = f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet"
    d = pl.read_parquet(p).filter(pl.col("close").is_not_null()).sort("date")
    out = {"date": d["date"].to_list()}
    for c in ("open", "high", "low", "close"):
        out[c] = r4(d[c].cast(pl.Float64).fill_null(np.nan).to_numpy())
    return out


def vix():
    p = f"{DATA}/cboe/VIX/underlying/index/1d/v1/data/daily.parquet"
    d = pl.read_parquet(p).sort("date")
    res = {}
    for row in d.iter_rows(named=True):
        res[row["date"]] = {c: (None if row[c] is None else float(np.round(row[c], 4))) for c in ("open", "high", "low", "close")}
    return res


def _nth_weekday(y, m, wd, n):
    d = dt.date(y, m, 1)
    while d.weekday() != wd:
        d += dt.timedelta(1)
    return d + dt.timedelta(7 * (n - 1))


def early_close(d):
    """NYSE 13:00 closes: day after Thanksgiving; July 3 when July 4 is Tue-Fri; Dec 24 Mon-Thu."""
    if d == _nth_weekday(d.year, 11, 3, 4) + dt.timedelta(1):
        return True
    if d.month == 7 and d.day == 3 and d.weekday() <= 3:
        return True
    if d.month == 12 and d.day == 24 and d.weekday() <= 3:
        return True
    return False


def close_minute(d):
    return 780 if early_close(d) else 960


def minutes(sym, years):
    """Whole minute sessions only: date -> (m array, open, high, low, close arrays), rounded to 4 decimals."""
    import os
    frames = []
    for y in years:
        p = f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/{y}.parquet"
        if os.path.exists(p):
            frames.append(pl.read_parquet(p))
    if not frames:
        return {}
    m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(
        pl.col("ny").dt.date().alias("d"),
        (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
    ).sort("ts")
    out = {}
    for (d,), g in m.group_by(["d"]):
        C = close_minute(d)
        mm = g["m"].to_numpy()
        keep = (mm >= 570) & (mm < C)
        if not keep.any():
            continue
        mm = mm[keep]
        if not (mm[0] <= 585 and mm[-1] + 1 >= C - 15):
            continue
        out[d] = {
            "m": mm,
            "open": r4(g["open"].to_numpy()[keep]),
            "high": r4(g["high"].to_numpy()[keep]),
            "low": r4(g["low"].to_numpy()[keep]),
            "close": r4(g["close"].to_numpy()[keep]),
            "C": C,
        }
    return out


def in_period(d, s, e):
    return (s is None or d >= s) and (e is None or d <= e)


def high_time(b, close):
    """Minute of the first observation (bars from 09:30 to the close, plus the daily close at the last minute)
    whose high equals the highest."""
    C = b["C"]
    hi = b["high"].copy()
    mm = b["m"]
    obs_m = list(mm)
    obs_h = list(hi)
    if len(mm) and mm[-1] == C - 1:
        obs_h[-1] = max(obs_h[-1], close)
    else:
        obs_m.append(C - 1)
        obs_h.append(close)
    H = r6(max(obs_h))
    for m_, h_ in zip(obs_m, obs_h):
        if r6(h_) == H:
            return int(m_)
    return None


def run(sym, s, e):
    D = daily(sym)
    dates = D["date"]
    years = sorted({d.year for d in dates if in_period(d, s, e)})
    M = minutes(sym, years)
    idx = [i for i, d in enumerate(dates) if in_period(d, s, e)]
    sel, hits, hits_strict, no_minute = [], [], [], 0
    for i in idx:
        d = dates[i]
        if d not in M:
            no_minute += 1
            continue
        b = M[d]
        o = b["open"][0]
        before = b["m"] < 630
        if not before.any():
            no_minute += 1
            continue
        p1030 = b["close"][before][-1]
        if not (r6((p1030 / o - 1) * 100) > 1):
            continue
        sel.append(d)
        t = high_time(b, D["close"][i])
        if t is not None and t >= 900:
            hits.append(d)
        if t is not None and t > 900:
            hits_strict.append(d)
    return dates, idx, sel, hits, hits_strict, no_minute


def main():
    s, e = args("2016-01-01", None)
    dates, idx, sel, hits, hs, nm = run("QQQ", s, e)
    n, k = len(sel), len(hits)
    pct = lambda k, n: (100 * k / n) if n else None
    alts = {}
    for sym in ("SPY", "IWM"):
        _, _, s2, h2, _, _ = run(sym, s, e)
        alts[f"{sym} instead of QQQ (side by side)"] = {"figures": {"first_hour_up_days": len(s2), "high_after_15_00": len(h2),
                                                                 "percent_high_after_15_00": pct(len(h2), len(s2))}}
    alts["high strictly after the 15:00 minute (time of high > 15:00, i.e. from 15:01)"] = {"figures": {
        "first_hour_up_days": n, "high_after_15_00": len(hs), "percent_high_after_15_00": pct(len(hs), n)}}
    print(json.dumps({
        "what": "QQQ whole minute sessions whose price at 10:30 is more than 1% above the 09:30 open: share whose regular-session high is first reached at or after 15:00",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": n,
        "figures": {"first_hour_up_days": n, "high_after_15_00": k, "high_before_15_00": n - k,
                    "percent_high_after_15_00": pct(k, n), "sessions_without_minute_bars": nm},
        "alternatives": alts,
        "conventions": [
            "ticker QQQ, from the author's answer if asked",
            "open = first one-minute bar's open; price at 10:30 = close of the last bar starting before 10:30 (the 10:29 bar)",
            "first hour up: (price at 10:30 / open - 1) * 100 > 1, strict, rounded to 6 decimals",
            "time of high: first minute whose bar high equals the session's highest observation (bars 09:30 to close plus the daily close at the last minute); 'after 15:00' = that bar starts at 15:00 or later",
            "early-close sessions (13:00) are included and cannot have a high after 15:00",
            "only whole minute sessions (first bar by 09:45, last bar within 15 minutes of the close)",
        ],
    }))


if __name__ == "__main__":
    main()
