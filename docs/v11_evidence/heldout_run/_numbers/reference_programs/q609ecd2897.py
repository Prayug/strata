"""Reference: gap up of more than 0.7% followed by a red first half hour; how often the close is below the 10:00 price.

Main reading (the author's answer when asked): QQQ, all sessions with one-minute bars.
Alternatives (also fine): SPY and IWM, the same question.
"""
import argparse
import datetime as dt
import glob
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
GAP_PCT = 0.7
T10 = 600  # 10:00 New York, minute of day


def r4(a):
    return np.round(np.asarray(a, dtype=float), 4)


def r6(x):
    return float(np.round(x, 6))


def early_close(d: dt.date) -> bool:
    """NYSE 13:00 closes: day after Thanksgiving, 24 Dec on Mon-Thu, 3 Jul on Mon-Thu."""
    if d.month == 11 and d.weekday() == 4:
        # Thanksgiving: 4th Thursday of November
        first = dt.date(d.year, 11, 1)
        thu = first + dt.timedelta(days=(3 - first.weekday()) % 7)
        thanksgiving = thu + dt.timedelta(days=21)
        return d == thanksgiving + dt.timedelta(days=1)
    if d.month == 12 and d.day == 24 and d.weekday() <= 3:
        return True
    if d.month == 7 and d.day == 3 and d.weekday() <= 3:
        return True
    return False


def close_minute(d: dt.date) -> int:
    return 780 if early_close(d) else 960


def load_daily(sym):
    df = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    df = df.filter(pl.col("close").is_not_null()).sort("date")
    dates = df["date"].to_list()
    opens = r4(df["open"].fill_null(np.nan).to_numpy())
    closes = r4(df["close"].to_numpy())
    return dates, opens, closes


def load_minutes(sym):
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    m = pl.concat([pl.read_parquet(f, columns=["ts", "open", "high", "low", "close"]) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(
        ny.dt.date().alias("d"),
        (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"),
    )
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < 960)).sort("ts")
    # per session: first bar open, last bar minute, close of last bar with m < 600, early-close filter
    out = {}
    for (d,), g in m.group_by(["d"], maintain_order=True):
        C = close_minute(d)
        g = g.filter(pl.col("m") < C)
        if g.height == 0:
            continue
        ms = g["m"].to_numpy()
        if not (ms[0] <= 585 and ms[-1] + 1 >= C - 15):
            continue  # not a whole minute session
        closes = r4(g["close"].to_numpy())
        before = ms < T10
        p10 = float(closes[before][-1]) if before.any() else None
        out[d] = {"open": float(r4(g["open"].to_numpy()[0])), "p10": p10}
    return out


def study(sym, start, end):
    dates, dopen, dclose = load_daily(sym)
    mins = load_minutes(sym)
    first_minute = min(mins) if mins else None
    lo = start or first_minute
    hi = end
    in_period = [i for i, d in enumerate(dates) if (lo is None or d >= lo) and (hi is None or d <= hi)]
    selected, not_eval, evaluable, hits, misses, unknown = [], [], [], [], [], []
    base_k = base_n = 0
    whole = 0
    for i in in_period:
        d = dates[i]
        w = mins.get(d)
        if w is not None:
            whole += 1
        o = w["open"] if w else (None if np.isnan(dopen[i]) else float(dopen[i]))
        pc = float(dclose[i - 1]) if i > 0 else None
        # condition 1: gap up of more than 0.7%
        if o is None or pc is None or pc == 0:
            c1 = None
        else:
            c1 = r6((o / pc - 1) * 100) > r6(GAP_PCT)
        # condition 2: price at 10:00 below the open
        p10 = w["p10"] if w else None
        c2 = None if (p10 is None or o is None) else (r6(p10) < r6(o))
        # outcome: close below the 10:00 price
        cl = float(dclose[i])
        out = None if p10 is None else (r6(cl) < r6(p10))
        conds = [c1, c2]
        if any(c is False for c in conds):
            ev = True
            sel = False
        elif any(c is None for c in conds):
            ev = False
            sel = False
            not_eval.append(d)
        else:
            ev = True
            sel = True
        if ev and out is not None:
            base_n += 1
            base_k += int(out)
        if sel:
            selected.append(d)
            if out is None:
                unknown.append(d)
            elif out:
                hits.append(d)
            else:
                misses.append(d)
    k, n = len(hits), len(hits) + len(misses)
    return {
        "period": [str(dates[in_period[0]]), str(dates[in_period[-1]])] if in_period else [None, None],
        "sessions_in_period": len(in_period),
        "with_minute_bars": whole,
        "selected": len(selected),
        "not_evaluable": len(not_eval),
        "figures": {
            "sessions gap up >0.7% and 10:00 price below open": len(selected),
            "of those, close below 10:00 price (k)": k,
            "of those, close at or above 10:00 price": len(misses),
            "n (outcome known)": n,
            "percent close below 10:00 price": (100.0 * k / n) if n else None,
            "outcome unknown": len(unknown),
            "baseline k (all evaluable sessions, close below 10:00 price)": base_k,
            "baseline n": base_n,
            "baseline percent": (100.0 * base_k / base_n) if base_n else None,
        },
        "first_hits": [str(x) for x in hits[:3]],
        "first_misses": [str(x) for x in misses[:3]],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None
    main_r = study("QQQ", start, end)
    alts = {}
    for sym in ("SPY", "IWM"):
        r = study(sym, start, end)
        alts[f"{sym} (answering for SPY, QQQ and IWM side by side)"] = {
            "figures": r["figures"], "period": r["period"], "sessions_in_period": r["sessions_in_period"],
            "sessions_meeting_conditions": r["selected"],
        }
    res = {
        "what": "QQQ: among sessions whose open is more than 0.7% above the previous close and whose 10:00 ET price is "
                "below the 09:30 open, the share whose 16:00 close is below the 10:00 price.",
        "period": main_r["period"],
        "sessions_in_period": main_r["sessions_in_period"],
        "sessions_meeting_conditions": main_r["selected"],
        "figures": main_r["figures"],
        "alternatives": alts,
        "conventions": [
            "Default period: every stored session from the first session with one-minute bars to the last stored session (the author's 'all years with minute data').",
            "Only whole minute sessions (first regular bar at or before 09:45, last ending no earlier than 15 minutes before the close; 13:00 close on early-close days) have minute values; others are not evaluable.",
            "Open = first regular-session bar's open on a whole minute session; previous close = the daily record's close of the prior session.",
            "Price at 10:00 = close of the last bar starting before 10:00 (the 09:59 bar).",
            "Close = the daily record's close.",
            "Prices rounded to 4 decimals on load; comparisons on values rounded to 6 decimals; gap is strictly more than 0.7% ((open/prev close - 1)*100 > 0.7); 'red' is 10:00 price strictly below the open; the fade continuing is close strictly below the 10:00 price.",
            "Early closes taken as the NYSE rule (day after Thanksgiving; 24 Dec and 3 Jul on Monday to Thursday), worked out here, not read from the tool's calendar.",
            f"sessions with minute bars in the period (QQQ): {main_r['with_minute_bars']}; not evaluable: {main_r['not_evaluable']}.",
        ],
    }
    print(json.dumps(res))


if __name__ == "__main__":
    main()
