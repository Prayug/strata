"""Reference for qe1258ba7d8: SPY opens down 0.75% or more -> share of days trading back up to the previous close.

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None

    D = load_daily(f"{DATA}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet")
    dates = D["date"].to_list()
    close = D["close"].to_list()
    dopen, dhigh = D["open"].to_list(), D["high"].to_list()
    idx = [i for i, d in enumerate(dates) if d >= start and (end is None or d <= end)]
    M = load_minutes("SPY", dates[idx[0]].year, dates[idx[-1]].year) if idx else {}

    def sess_open(i, minute=True):
        s = M.get(dates[i]) if minute else None
        return float(s["o"][0]) if s else dopen[i]

    def sess_high(i, minute=True):
        s = M.get(dates[i]) if minute else None
        return max(float(s["h"].max()), close[i]) if s else dhigh[i]

    def study(minute):
        k = n = unknown = ne = 0
        bk = bn = 0
        for i in idx:
            if i < 1:
                ne += 1
                continue
            o, pc = sess_open(i, minute), close[i - 1]
            c = None if o is None else r6((o / pc - 1) * 100) <= -0.75
            hi = sess_high(i, minute)
            out = None if hi is None else r6(hi) >= r6(pc)
            if c is None:
                ne += 1
                continue
            if out is not None:
                bn += 1
                bk += out
            if c:
                if out is None:
                    unknown += 1
                else:
                    n += 1
                    k += out
        return {"days_back_to_prev_close": k, "days": n, "percent": 100 * k / n if n else None, "unknown": unknown,
                "not_evaluable": ne, "baseline_k": bk, "baseline_n": bn,
                "baseline_percent": 100 * bk / bn if bn else None}

    figs = study(True)
    alt_daily = study(False)
    pdates = [dates[i] for i in idx]
    print(json.dumps({
        "what": "SPY sessions that open at least 0.75% below the previous close: share on which the price trades at or above the previous close at any time from 09:30 to the close.",
        "period": [str(pdates[0]), str(pdates[-1])] if pdates else [None, None],
        "sessions_in_period": len(pdates),
        "sessions_meeting_conditions": figs["days"] + figs["unknown"],
        "figures": figs,
        "alternatives": {
            "daily record open and high against the previous close": {"figures": alt_daily},
        },
        "conventions": [
            "open = first one-minute bar's open on a whole minute session, else the daily record open; closes from the daily record",
            "gap: (open / previous close - 1) * 100 <= -0.75, compared after rounding to 6 decimals",
            "back to unchanged: highest bar high from 09:30 to the close, together with the session close, >= previous close; daily high on sessions without whole minute bars",
            "prices rounded to 4 decimals; default period 2016-01-01 to the end of the stored history",
            "note: on several gap sessions the stored daily high (low) sits a few cents beyond the previous close although no regular-session minute bar reaches it (e.g. SPY 2020-02-24), so the daily-record alternative counts more touches than the minute reading",
        ],
    }))


if __name__ == "__main__":
    main()
