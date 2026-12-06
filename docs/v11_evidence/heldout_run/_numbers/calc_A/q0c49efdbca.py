"""Reference for q0c49efdbca: SPY, VIX prior close > 25 and SPY red at 10:30 ET -> 10:30-to-close move.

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


def price_at(s, T):
    idx = np.nonzero(s["m"] < T)[0]
    return float(s["c"][idx[-1]]) if len(idx) else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None

    D = load_daily(f"{DATA}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet")
    V = load_daily(glob.glob(f"{DATA}/cboe/VIX/underlying/*/1d/v1/data/daily.parquet")[0])
    vix = dict(zip(V["date"].to_list(), V["close"].to_list()))
    dates = D["date"].to_list()
    close = D["close"].to_list()
    idx = [i for i, d in enumerate(dates) if d >= start and (end is None or d <= end)]
    M = load_minutes("SPY", dates[idx[0]].year, dates[idx[-1]].year) if idx else {}

    def study(vix_day, red_ref):
        sel, vals, ne = [], [], 0
        for i in idx:
            d = dates[i]
            # condition 1: VIX close (> 25)
            j = i + vix_day
            v = vix.get(dates[j]) if j >= 0 else None
            c1 = None if v is None else r6(v) > 25
            # condition 2: price at 10:30 below reference
            s = M.get(d)
            p = price_at(s, 630) if s else None
            if red_ref == "prev_close":
                ref = close[i - 1] if i >= 1 else None
            else:
                ref = float(s["o"][0]) if s else None
            c2 = None if (p is None or ref is None) else r6(p) < r6(ref)
            conds = [c1, c2]
            if any(c is False for c in conds):
                continue
            if any(c is None for c in conds):
                ne += 1
                continue
            ch = (close[i] / p - 1) * 100
            sel.append(d)
            vals.append(ch)
        x = np.array(vals)
        n = len(x)
        up = int(sum(1 for v in x if r6(v) > 0))
        figs = {
            "n": n,
            "mean_change_pct": float(x.mean()) if n else None,
            "median_change_pct": float(np.median(x)) if n else None,
            "days_up": up,
            "share_up_pct": 100 * up / n if n else None,
            "days_down": int(sum(1 for v in x if r6(v) < 0)),
            "not_evaluable": ne,
        }
        return sel, figs

    sel, figs = study(-1, "prev_close")
    _, f_same = study(0, "prev_close")
    _, f_open = study(-1, "open")
    pdates = [dates[i] for i in idx]
    print(json.dumps({
        "what": "SPY sessions (whole one-minute sessions) where the VIX closed above 25 on the previous session and SPY's 10:30 ET price is below the previous close: percent change from the 10:30 price to the session close; mean, median and share positive.",
        "period": [str(pdates[0]), str(pdates[-1])] if pdates else [None, None],
        "sessions_in_period": len(pdates),
        "sessions_meeting_conditions": len(sel),
        "figures": figs,
        "alternatives": {
            "same-day VIX close above 25": {"figures": f_same},
            "red = 10:30 price below the session open": {"figures": f_open},
        },
        "conventions": [
            "price at 10:30 = close of the last one-minute bar starting before 10:30 (bar 10:29)",
            "close = daily record close (rounded to 4 decimals); prices rounded to 4 decimals, compared at 6",
            "only whole one-minute sessions (first bar by 09:45, last bar within 15 minutes of the close); others not evaluable",
            "VIX value = VIX daily close on the date of the previous SPY session; strictly above 25",
            "default period 2016-01-01 to the end of the stored history",
        ],
    }))


if __name__ == "__main__":
    main()
