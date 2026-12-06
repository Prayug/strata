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
    dates = D["date"]
    close = D["close"]
    n = len(dates)
    # calendar weeks Monday-Sunday: last session of each week
    wk = {}
    for i, d in enumerate(dates):
        mon = d - dt.timedelta(days=d.weekday())
        wk[mon] = i  # sorted, so the last assignment is the week's last session
    last_date = dates[-1]

    def week_close(mon):
        """close of the week's last session, provided the week has ended in the stored history."""
        if mon not in wk:
            return None
        if not last_date > mon + dt.timedelta(days=6):
            return None
        return float(close[wk[mon]])

    pidx = [i for i, d in enumerate(dates) if in_period(d, s, e)]
    if not pidx:
        raise SystemExit("no session in the period")

    rows = []  # (date of rough week's last session, next week change %)
    weeks_in_period = 0
    rough_weeks = 0
    for mon, i in sorted(wk.items()):
        d = dates[i]
        if not in_period(d, s, e):
            continue
        weeks_in_period += 1
        c0 = week_close(mon)
        cp = week_close(mon - dt.timedelta(days=7))
        if c0 is None or cp is None:
            continue
        chg = (c0 / cp - 1) * 100
        if r6(chg) <= -3:
            rough_weeks += 1
            cn = week_close(mon + dt.timedelta(days=7))
            nxt = None if cn is None else (cn / c0 - 1) * 100
            rows.append((d, chg, nxt))

    def stats(rs):
        vals = [x for _, _, x in rs if x is not None]
        k = sum(1 for x in vals if r6(x) > 0)
        return {
            "rough weeks": len(rs),
            "with a completed next week (n)": len(vals),
            "next week up (k)": k,
            "percent next week up": round(100 * k / len(vals), 4) if vals else None,
            "mean next-week change %": round(float(np.mean(vals)), 4) if vals else None,
            "median next-week change %": round(float(np.median(vals)), 4) if vals else None,
        }

    g1 = [r for r in rows if r[0] <= dt.date(2009, 12, 31)]
    g2 = [r for r in rows if r[0] >= dt.date(2010, 1, 1)]
    figs = {}
    for name, g in (("1993-2009", g1), ("2010-on", g2), ("all", rows)):
        for k, v in stats(g).items():
            figs[f"{name}: {k}"] = v

    # alternative: any five-trading-day decline of 3% or more, then the next five trading days
    a = []
    for i in pidx:
        if i - 5 < 0:
            continue
        ch = (close[i] / close[i - 5] - 1) * 100
        if r6(ch) <= -3:
            nx = (close[i + 5] / close[i] - 1) * 100 if i + 5 < n else None
            a.append((dates[i], ch, nx))
    afigs = {}
    for name, g in (("1993-2009", [r for r in a if r[0] <= dt.date(2009, 12, 31)]),
                    ("2010-on", [r for r in a if r[0] >= dt.date(2010, 1, 1)]), ("all", a)):
        for k, v in stats(g).items():
            afigs[f"{name}: {k.replace('rough weeks', 'sessions with a 5-day drop of 3%+').replace('next week', 'next 5 days').replace('next-week', 'next-5-day')}"] = v

    out = {
        "what": "SPY calendar weeks (Mon-Sun) whose last close is >= 3% below the previous week's last close; for the following week (last close to last close) the share that finished higher and the mean % change, for weeks ending 1993-2009 and 2010 onward.",
        "period": [str(dates[pidx[0]]), str(dates[pidx[-1]])],
        "sessions_in_period": len(pidx),
        "sessions_meeting_conditions": rough_weeks,
        "figures": figs,
        "alternatives": {"any five-trading-day decline of 3% or more (overlapping), followed by the next five trading days": {"figures": afigs}},
        "conventions": [
            f"weeks are calendar weeks Monday-Sunday; a week's close is the daily close of its last session (Thursday when Friday is a holiday); {weeks_in_period} weeks have their last session in the period",
            "a week belongs to the period (and to a bucket) by the date of its last session; the previous and following weeks may lie outside the period",
            "the previous week must be the calendar week just before (a week with no sessions gives no value); the following week must have ended in the stored history",
            "rough: change <= -3.0% compared after rounding to 6 decimals; up: next-week change > 0",
            "daily closes rounded to 4 decimals on load",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
