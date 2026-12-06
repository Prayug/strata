import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"


def period_args(default_start=None, default_end=None):
    p = argparse.ArgumentParser()
    p.add_argument("--start")
    p.add_argument("--end")
    a = p.parse_args()
    s = dt.date.fromisoformat(a.start) if a.start else default_start
    e = dt.date.fromisoformat(a.end) if a.end else default_end
    return s, e


def in_period(d, s, e):
    return (s is None or d >= s) and (e is None or d <= e)


def load_daily(sym):
    """Daily record: null closes dropped, sorted, every price rounded to 4 decimals (numpy.round)."""
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    out = {"date": d["date"].to_list()}
    for c in ("open", "high", "low", "close"):
        out[c] = np.round(d[c].cast(pl.Float64).fill_null(np.nan).to_numpy(), 4)
    out["volume"] = d["volume"].cast(pl.Float64).fill_null(np.nan).to_numpy()
    return out


def is_early_close(d):
    """NYSE 13:00 closes: the day after Thanksgiving; 3 July and 24 December when they fall Monday to Thursday.
    (Checked against the stored minute bars 2016-2026: exactly the 22 sessions whose bars stop at 12:59.)"""
    if d.month == 11 and d.weekday() == 4 and 23 <= d.day <= 29:
        return True
    if d.month == 7 and d.day == 3 and d.weekday() <= 3:
        return True
    if d.month == 12 and d.day == 24 and d.weekday() <= 3:
        return True
    return False


def close_minute(d):
    return 780 if is_early_close(d) else 960


def load_whole_minute_sessions(sym, first_year, last_year, dates):
    """Whole minute sessions: {date: dict(m, open, high, low, close, volume)} (numpy arrays sorted by minute).
    Bars with a null OHLC dropped, null volume = 0, prices rounded to 4 decimals, only 570 <= m < C(d);
    whole when the first bar has m <= 585 and the last m + 1 >= C(d) - 15."""
    frames = []
    for y in range(max(first_year, 2000), last_year + 1):
        f = f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/{y}.parquet"
        if os.path.exists(f):
            frames.append(pl.read_parquet(f))
    if not frames:
        return {}
    m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("volume").fill_null(0.0))
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("mi"))
    dset = set(dates)
    m = m.filter(pl.col("d").is_in(list(dset)))
    m = m.sort("ts")
    out = {}
    dcol = m["d"].to_list()
    mi = m["mi"].to_numpy()
    o = np.round(m["open"].to_numpy(), 4)
    h = np.round(m["high"].to_numpy(), 4)
    lo = np.round(m["low"].to_numpy(), 4)
    c = np.round(m["close"].to_numpy(), 4)
    v = m["volume"].to_numpy()
    # boundaries per date
    starts = {}
    for idx, d in enumerate(dcol):
        if d not in starts:
            starts[d] = [idx, idx + 1]
        else:
            starts[d][1] = idx + 1
    for d, (a, b) in starts.items():
        C = close_minute(d)
        sl = slice(a, b)
        keep = (mi[sl] >= 570) & (mi[sl] < C)
        if not keep.any():
            continue
        mm = mi[sl][keep]
        if mm[0] <= 585 and mm[-1] + 1 >= C - 15:
            out[d] = {"m": mm, "open": o[sl][keep], "high": h[sl][keep], "low": lo[sl][keep],
                      "close": c[sl][keep], "volume": v[sl][keep], "C": C}
    return out


def r6(x):
    return float(np.round(x, 6))


def session_open(ms, daily_open):
    """open: the first bar's open on a whole minute session, else the daily record's open."""
    if ms is not None:
        return float(ms["open"][0])
    return None if np.isnan(daily_open) else float(daily_open)


def price_at(ms, T, day_open, day_close):
    """price at minute T: T == 570 -> open; T == C -> the daily close; else close of the last bar with m < T."""
    if ms is None:
        return None
    C = ms["C"]
    if T < 570 or T > C:
        return None
    if T == 570:
        return day_open
    if T == C:
        return day_close
    idx = np.searchsorted(ms["m"], T, side="left") - 1
    if idx < 0:
        return None
    return float(ms["close"][idx])


def main():
    s, e = period_args(dt.date(2016, 1, 1), None)
    D = load_daily("IWM")
    pidx = [i for i, d in enumerate(D["date"]) if in_period(d, s, e)]
    if not pidx:
        raise SystemExit("no session in the period")
    pdates = [D["date"][i] for i in pidx]
    M = load_whole_minute_sessions("IWM", pdates[0].year, pdates[-1].year, pdates)
    sel = []
    not_eval = 0
    with_minutes = 0
    base_k = base_n = 0
    for i in pidx:
        d = D["date"][i]
        ms = M.get(d)
        if ms is not None:
            with_minutes += 1
        o = session_open(ms, D["open"][i])
        if i == 0 or o is None:
            not_eval += 1
            continue
        pc = float(D["close"][i - 1])
        cl = float(D["close"][i])
        green = r6(cl) > r6(pc)
        base_n += 1
        base_k += green
        gap = (o / pc - 1) * 100
        if r6(gap) <= -1:
            sel.append((d, o, pc, cl, gap))
    k = sum(1 for (_, o, pc, cl, _) in sel if r6(cl) > r6(pc))
    k2 = sum(1 for (_, o, pc, cl, _) in sel if r6(cl) > r6(o))
    n = len(sel)
    out = {
        "what": "IWM: sessions whose open is at least 1% below the previous session's close; the share that close above the previous close, with n.",
        "period": [str(pdates[0]), str(pdates[-1])],
        "sessions_in_period": len(pidx),
        "sessions_meeting_conditions": n,
        "figures": {
            "gap-down days (n)": n,
            "green vs previous close (k)": k,
            "percent green vs previous close": round(100 * k / n, 4) if n else None,
            "baseline: all evaluable sessions green vs previous close (k)": base_k,
            "baseline n": base_n,
            "baseline percent": round(100 * base_k / base_n, 4) if base_n else None,
        },
        "alternatives": {
            "green = close above the same day's open": {"figures": {"gap-down days (n)": n, "close above open (k)": k2,
                                                                     "percent close above open": round(100 * k2 / n, 4) if n else None}},
        },
        "conventions": [
            "open = first one-minute bar's open on whole minute sessions, else the daily record's open (IWM 2019-08-12 is not a whole minute session)",
            "gap = (open / previous daily close - 1) * 100 <= -1, compared after rounding to 6 decimals",
            "close = daily record's close; prices rounded to 4 decimals on load",
            "the previous close of the period's first session is taken from before the period",
            f"{with_minutes} of the period's sessions are whole minute sessions",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
