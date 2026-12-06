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
    s, e = period_args(dt.date(2022, 1, 3), dt.date(2025, 12, 31))
    D = load_daily("IWM")
    idx = [i for i, d in enumerate(D["date"]) if in_period(d, s, e)]
    dates = [D["date"][i] for i in idx]
    if not dates:
        raise SystemExit("no session in the period")
    M = load_whole_minute_sessions("IWM", dates[0].year, dates[-1].year, dates)
    slots = [(570 + 30 * j, 600 + 30 * j) for j in range(13)]
    ret = {j: [] for j in range(13)}
    rng = {j: [] for j in range(13)}
    used_sessions = set()
    for i in idx:
        d = D["date"][i]
        ms = M.get(d)
        if ms is None:
            continue
        o = session_open(ms, D["open"][i])
        cl = float(D["close"][i])
        C = ms["C"]
        for j, (F, T) in enumerate(slots):
            if T > C:  # window does not exist (early close)
                continue
            pf = price_at(ms, F, o, cl)
            pt = price_at(ms, T, o, cl)
            if pf is None or pt is None or pf == 0:
                continue
            ret[j].append(abs(pt / pf - 1) * 10000)
            used_sessions.add(d)
            # alternative: high-low range of the window's observations, relative to the slot's starting price
            sel = (ms["m"] >= F) & (ms["m"] < T)
            hs = list(ms["high"][sel])
            ls = list(ms["low"][sel])
            if T == C:
                hs.append(cl)
                ls.append(cl)
            if hs:
                rng[j].append((max(hs) - min(ls)) / pf * 10000)

    def lab(j):
        F, T = slots[j]
        return f"{F // 60:02d}:{F % 60:02d}-{T // 60:02d}:{T % 60:02d}"

    def summarise(vals):
        means = {lab(j): float(np.mean(vals[j])) for j in range(13) if vals[j]}
        jmax = max(means, key=means.get)
        jmin = min(means, key=means.get)
        figs = {f"mean_abs_bp {k}": round(v, 4) for k, v in means.items()}
        figs.update({f"n {lab(j)}": len(vals[j]) for j in range(13)})
        figs["argmax slot"] = jmax
        figs["max mean bp"] = round(means[jmax], 4)
        figs["argmin slot"] = jmin
        figs["min mean bp"] = round(means[jmin], 4)
        figs["ratio max/min"] = round(means[jmax] / means[jmin], 4)
        return figs

    out = {
        "what": "IWM: for each of the 13 half-hour slots 09:30-16:00 NY, the mean over whole minute sessions of |price at slot end / price at slot start - 1| in basis points; the slot with the largest and the smallest mean and their ratio.",
        "period": [str(dates[0]), str(dates[-1])],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": len(used_sessions),
        "figures": summarise(ret),
        "alternatives": {
            "slot high-low range (highest high minus lowest low of the slot's bars, plus the close in the last slot) in bp of the slot's starting price": {"figures": summarise(rng)}
        },
        "conventions": [
            "only whole minute sessions (first bar by 09:45, last bar within 15 minutes of the close) are used; others have no slot values",
            "price at a slot start/end = close of the last bar that started before that minute; at 09:30 the first bar's open; at the session close the daily record's close",
            "on 13:00 early closes slots after 13:00 do not exist; the 12:30-13:00 slot ends at that day's close",
            "prices rounded to 4 decimals on load; mean of absolute returns, each slot over the sessions where it has a value",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
