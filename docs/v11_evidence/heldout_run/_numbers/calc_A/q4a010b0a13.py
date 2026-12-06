"""Reference for q4a010b0a13: QQQ, open >= 0.5% above previous close -> time of day of the session high.

Self-contained: reads only the price files by absolute path."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"


def early_closes(years):
    out = set()
    for y in years:
        thu = [dt.date(y, 11, d) for d in range(1, 31) if dt.date(y, 11, d).weekday() == 3]
        out.add(thu[3] + dt.timedelta(days=1))  # day after Thanksgiving
        for d in (dt.date(y, 7, 3), dt.date(y, 12, 24)):
            if d.weekday() <= 3:  # Mon-Thu
                out.add(d)
    return out


def load_daily(path):
    df = pl.read_parquet(path).filter(pl.col("close").is_not_null()).sort("date")
    return df.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def load_minutes(sym, y0, y1):
    files = [f for f in sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
             if y0 <= int(f.rsplit("/", 1)[1][:4]) <= y1]
    if not files:
        return {}
    df = pl.concat([pl.read_parquet(f) for f in files]).drop_nulls(["open", "high", "low", "close"])
    df = df.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    df = df.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    ec = early_closes(range(y0, y1 + 1))
    out = {}
    for (d,), g in df.sort("ts").partition_by("d", as_dict=True).items():
        C = 780 if d in ec else 960
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C))
        if g.height == 0:
            continue
        m = g["m"].to_numpy()
        if not (m[0] <= 585 and m[-1] + 1 >= C - 15):
            continue  # not a whole minute session
        out[d] = dict(C=C, m=m, o=g["open"].to_numpy(), h=g["high"].to_numpy(), l=g["low"].to_numpy(), c=g["close"].to_numpy())
    return out


def r6(x):
    return float(np.round(x, 6))


def time_of_high(s, close):
    """Minute of the first observation (bars 09:30..close, plus the session close at the last minute) reaching the high."""
    m = list(s["m"])
    h = [float(x) for x in s["h"]]
    last = s["C"] - 1
    if m[-1] == last:
        h[-1] = max(h[-1], close)
    else:
        m.append(last)
        h.append(close)
    hi = r6(max(h))
    for mm, hh in zip(m, h):
        if r6(hh) == hi:
            return int(mm)


def hhmm(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def buckets(times, width, n):
    edges = list(range(570, 960, width)) + [960]
    out = {}
    for a, b in zip(edges[:-1], edges[1:]):
        k = sum(1 for t in times if a <= t < b)
        out[f"{hhmm(a)}-{hhmm(b)} count"] = k
        out[f"{hhmm(a)}-{hhmm(b)} share_pct"] = 100 * k / n if n else None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None

    D = load_daily(f"{DATA}/yahoo/QQQ/underlying/trade/1d/v1/data/daily.parquet")
    dates = D["date"].to_list()
    close = D["close"].to_list()
    dopen = D["open"].to_list()
    idx = [i for i, d in enumerate(dates) if d >= start and (end is None or d <= end)]
    M = load_minutes("QQQ", dates[idx[0]].year, dates[idx[-1]].year) if idx else {}

    sel, times, no_value, ne = [], [], 0, 0
    for i in idx:
        d = dates[i]
        s = M.get(d)
        o = float(s["o"][0]) if s else dopen[i]
        if i < 1 or o is None or close[i - 1] in (None, 0):
            ne += 1
            continue
        if not r6((o / close[i - 1] - 1) * 100) >= 0.5:
            continue
        sel.append(d)
        if s is None:
            no_value += 1
            continue
        times.append(time_of_high(s, close[i]))
    n = len(times)
    figs = {"n": n, "no_value": no_value, "selected": len(sel)}
    figs.update(buckets(times, 30, n))
    figs["median_time_minute_of_day"] = float(np.median(times)) if n else None
    hourly = buckets(times, 60, n)
    morning = sum(1 for t in times if t < 690)
    midday = sum(1 for t in times if 690 <= t < 900)
    last = sum(1 for t in times if t >= 900)
    summary = {"morning 09:30-11:30 count": morning, "midday 11:30-15:00 count": midday, "last hour 15:00-16:00 count": last,
               "morning share_pct": 100 * morning / n if n else None, "midday share_pct": 100 * midday / n if n else None,
               "last hour share_pct": 100 * last / n if n else None}
    pdates = [dates[i] for i in idx]
    print(json.dumps({
        "what": "QQQ sessions whose open is at least 0.5% above the previous close: distribution of the New York time at which the session high is first made (regular session, half-hour buckets).",
        "period": [str(pdates[0]), str(pdates[-1])] if pdates else [None, None],
        "sessions_in_period": len(pdates),
        "sessions_meeting_conditions": len(sel),
        "figures": figs,
        "alternatives": {"hourly buckets": {"figures": hourly}, "morning / midday / last hour": {"figures": summary}},
        "conventions": [
            "open = first one-minute bar's open on a whole minute session, else the daily record open; previous close = daily record close",
            "change >= 0.5 percent compared after rounding to 6 decimals",
            "time of the high = minute of the first observation (bars from 09:30, plus the session close at the last minute) whose high equals the session high",
            "only whole one-minute sessions have a time; selected sessions without one are counted as no_value",
            "buckets start <= t < end from 09:30; early-close sessions (13:00) included",
            "default period 2016-01-01 to the end of the stored history",
        ],
    }))


if __name__ == "__main__":
    main()
