import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DEFAULT_START = "2016-01-01"


def args():
    p = argparse.ArgumentParser()
    p.add_argument("--start", default=None)
    p.add_argument("--end", default=None)
    a = p.parse_args()
    start = dt.date.fromisoformat(a.start or DEFAULT_START)
    end = dt.date.fromisoformat(a.end) if a.end else None
    return start, end


def early_closes(y0, y1):
    """NYSE 13:00 closes: day after Thanksgiving; July 3 and Dec 24 when they fall Monday to Thursday."""
    out = set()
    for y in range(y0, y1 + 1):
        n = dt.date(y, 11, 1)
        thanksgiving = n + dt.timedelta(days=(3 - n.weekday()) % 7 + 21)
        out.add(thanksgiving + dt.timedelta(days=1))
        for mo, da in ((7, 3), (12, 24)):
            x = dt.date(y, mo, da)
            if x.weekday() <= 3:
                out.add(x)
    return out


def r6(x):
    return float(np.round(x, 6))


def load_daily(sym):
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    for c in ("open", "high", "low", "close"):
        d = d.with_columns(pl.col(c).round(4))
    d = d.with_columns(pl.col("close").shift(1).alias("prev_close"), pl.col("date").shift(1).alias("prev_date"))
    return d


def load_vix():
    v = pl.read_parquet(f"{DATA}/cboe/VIX/underlying/index/1d/v1/data/daily.parquet")
    v = v.filter(pl.col("close").is_not_null()).with_columns(pl.col("close").round(4))
    return dict(zip(v["date"].to_list(), v["close"].to_list()))


def load_minutes(sym, years):
    frames = []
    for y in years:
        try:
            frames.append(pl.read_parquet(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/{y}.parquet"))
        except FileNotFoundError:
            pass
    if not frames:
        return {}
    m = pl.concat(frames)
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    for c in ("open", "high", "low", "close"):
        m = m.with_columns(pl.col(c).round(4))
    m = m.sort("ts")
    out = {}
    for (d,), g in m.group_by(["d"], maintain_order=True):
        out[d] = (g["m"].to_numpy(), g["open"].to_numpy(), g["high"].to_numpy(), g["low"].to_numpy(), g["close"].to_numpy())
    return out


def gap_sessions(sym, start, end, threshold=-0.75):
    """Per session of the period: open, previous close, gap %, gap condition, fill (touch at or above previous close
    from the open to the close, the close included), first fill minute."""
    d = load_daily(sym)
    d = d.filter(pl.col("date") >= start)
    if end is not None:
        d = d.filter(pl.col("date") <= end)
    rows = d.to_dicts()
    if not rows:
        return [], {}
    years = range(rows[0]["date"].year, rows[-1]["date"].year + 1)
    E = early_closes(rows[0]["date"].year, rows[-1]["date"].year)
    M = load_minutes(sym, years)
    out = []
    for r in rows:
        day = r["date"]
        C = 780 if day in E else 960
        whole = False
        bars = None
        if day in M:
            mm, o, h, l, c = M[day]
            keep = (mm >= 570) & (mm < C)
            mm, o, h, l, c = mm[keep], o[keep], h[keep], l[keep], c[keep]
            if len(mm) and mm[0] <= 585 and mm[-1] + 1 >= C - 15:
                whole = True
                bars = (mm, o, h, l, c)
        opn = float(bars[1][0]) if whole else r["open"]
        pc = r["prev_close"]
        rec = {"date": day, "whole": whole, "open": opn, "close": r["close"], "prev_close": pc, "prev_date": r["prev_date"],
               "C": C, "gap_pct": None, "gap": None, "fill": None, "fill_minute": None}
        if pc is None or opn is None:
            out.append(rec)
            continue
        gp = (opn / pc - 1) * 100
        rec["gap_pct"] = gp
        rec["gap"] = r6(gp) <= r6(threshold)
        L = float(np.round(pc, 4))
        if whole:
            mm, o, h, l, c = bars
            hi = h.astype(float).copy()
            mins = mm.astype(int).copy()
            # the close as one more observation at minute C-1
            if mins[-1] == C - 1:
                hi[-1] = max(hi[-1], r["close"])
            else:
                hi = np.append(hi, r["close"])
                mins = np.append(mins, C - 1)
            hit = np.round(hi, 6) >= r6(L)
            rec["fill"] = bool(hit.any())
            if hit.any():
                rec["fill_minute"] = int(mins[np.argmax(hit)])
        else:
            rec["fill"] = r6(r["high"]) >= r6(L)
        out.append(rec)
    return out, {"with_minute_bars": sum(1 for x in out if x["whole"])}


def clock(minute):
    if minute is None:
        return None
    h = int(minute // 60)
    mn = minute - 60 * h
    s = f"{h:02d}:{int(mn):02d}"
    if mn != int(mn):
        s += ":30"
    return s


def period_of(recs):
    return [recs[0]["date"].isoformat(), recs[-1]["date"].isoformat()] if recs else [None, None]


COMMON_CONVENTIONS = [
    "daily record from the yahoo daily file, prices rounded to 4 decimals; minute bars from the alpaca files, rounded to 4 decimals, regular session 09:30 to 16:00 New York (13:00 on early closes: day after Thanksgiving, July 3 and Dec 24 when Mon-Thu)",
    "whole minute session: first bar at or before 09:45 and last bar ending at or after 15:45 (12:45 on early close)",
    "open = first one-minute bar's open on a whole minute session, else the daily open; previous close = daily close of the previous session",
    "gap condition: (open / previous close - 1) * 100 <= -0.75, compared after rounding both sides to 6 decimals",
    "fill: some one-minute bar from 09:30 to the close has high >= previous close, or the session's close is >= previous close (the close counts as an observation at the last minute); on a session without whole minute bars the daily high is compared",
    "fill time: New York minute of the first such observation (bar start time)",
]


def stats(sym, start, end):
    recs, info = gap_sessions(sym, start, end)
    sel = [x for x in recs if x["gap"] is True]
    known = [x for x in sel if x["fill"] is not None]
    k = sum(1 for x in known if x["fill"])
    n = len(known)
    times = [x["fill_minute"] for x in known if x["fill"] and x["fill_minute"] is not None]
    med = float(np.median(times)) if times else None
    return recs, sel, {
        "gap days (n)": n,
        "filled days": k,
        "not filled days": n - k,
        "fill rate percent": (100.0 * k / n) if n else None,
        "filled days with a fill time": len(times),
        "median fill time, New York minute of day": med,
        "median fill time, minutes after 09:30": (med - 570) if med is not None else None,
    }, med, info


def main():
    start, end = args()
    figures, per, firsts, lasts, sel_total, in_total = {}, {}, [], [], 0, 0
    for sym in ("SPY", "QQQ", "IWM"):
        recs, sel, figs, med, info = stats(sym, start, end)
        for k, v in figs.items():
            figures[f"{sym} {k}"] = v
        per[sym] = {"period": period_of(recs), "sessions_in_period": len(recs), "sessions_meeting_conditions": len(sel),
                    "median_fill_clock_new_york": clock(med), "sessions_with_whole_minute_bars": info.get("with_minute_bars")}
        if recs:
            firsts.append(recs[0]["date"]); lasts.append(recs[-1]["date"])
        sel_total += len(sel); in_total += len(recs)
    out = {
        "what": "For SPY, QQQ and IWM separately: among sessions whose open is at least 0.75% below that ticker's previous close, the share that trade at or above the previous close before the close the same session, the number of such sessions and the median New York time of the first touch",
        "period": [min(firsts).isoformat(), max(lasts).isoformat()] if firsts else [None, None],
        "sessions_in_period": in_total,
        "sessions_meeting_conditions": sel_total,
        "figures": figures,
        "per_symbol": per,
        "alternatives": {},
        "conventions": COMMON_CONVENTIONS + ["each ticker against its own previous close and its own sessions; sessions_in_period and sessions_meeting_conditions at the top are summed over the three tickers (per ticker in per_symbol)",
                                             "median time over the filled days only (numpy median)"],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
