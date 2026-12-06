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
    s, e = period_args(None, None)
    D = load_daily("SPY")
    pidx = [i for i, d in enumerate(D["date"]) if in_period(d, s, e)]
    if not pidx:
        raise SystemExit("no session in the period")
    pdates = [D["date"][i] for i in pidx]
    M = load_whole_minute_sessions("SPY", max(pdates[0].year, 2016), pdates[-1].year, pdates)
    fri = []
    not_eval = 0
    base = {}
    for i in pidx:
        d = D["date"][i]
        if i == 0:
            not_eval += 1
            continue
        cl = float(D["close"][i])
        pc = float(D["close"][i - 1])
        o = session_open(M.get(d), D["open"][i])
        chg = (cl / pc - 1) * 100
        g = r6(cl) > r6(pc)
        wd = d.weekday()
        b = base.setdefault(wd, [0, 0, []])
        b[0] += g
        b[1] += 1
        b[2].append(chg)
        if wd == 4:
            fri.append((d, cl, pc, o, chg))
    n = len(fri)
    k = sum(1 for x in fri if r6(x[1]) > r6(x[2]))
    ko = [x for x in fri if x[3] is not None]
    k2 = sum(1 for x in ko if r6(x[1]) > r6(x[3]))
    bk = sum(v[0] for v in base.values())
    bn = sum(v[1] for v in base.values())
    pct = lambda a, b: round(100 * a / b, 4) if b else None
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    other = {f"{names[w]} percent green": pct(base[w][0], base[w][1]) for w in sorted(base) if w < 5}
    other.update({f"{names[w]} n": base[w][1] for w in sorted(base) if w < 5})
    out = {
        "what": "SPY: Fridays (sessions dated on a Friday) on which the close is above the previous session's close, as a share of all Fridays with a previous session.",
        "period": [str(pdates[0]), str(pdates[-1])],
        "sessions_in_period": len(pidx),
        "sessions_meeting_conditions": n,
        "figures": {
            "Fridays (n)": n,
            "green Fridays (k)": k,
            "percent green": pct(k, n),
            "baseline: all evaluable sessions green (k)": bk,
            "baseline n": bn,
            "baseline percent green": pct(bk, bn),
        },
        "alternatives": {
            "green = close above the same day's open": {"figures": {"Fridays (n)": len(ko), "k": k2, "percent": pct(k2, len(ko))}},
            "average Friday move and other weekdays": {"figures": dict({"mean Friday change %": round(float(np.mean([x[4] for x in fri])), 4) if fri else None}, **other)},
        },
        "conventions": [
            "green = daily close > previous session's daily close, compared after rounding to 6 decimals (the previous session is Thursday or earlier when Thursday is a holiday)",
            "the first stored session (1993-01-29, a Friday) has no previous close and is left out",
            "open (alternative only) = first one-minute bar's open on whole minute sessions, else the daily open",
            "daily prices rounded to 4 decimals on load",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
