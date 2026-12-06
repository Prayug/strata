"""Reference: QQQ, after N consecutive lower closes (the signal session is the Nth red day), how often the next session
closes above the signal session's close. N = 4 here.

Studied session = the session that completes the run of red days; its outcome is the next session's close against its
own close. The run may start before the period and the next session may lie after it (values may reach outside the
period, PLAN_CALCULATION section 6)."""
import argparse
import datetime as dt
import json
from pathlib import Path

import numpy as np
import polars as pl

N = 4
SYM = "QQQ"
DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MIN_DIR = f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data"


def r4(a):
    return np.round(np.asarray(a, dtype=float), 4)


def r6(a):
    return np.round(np.asarray(a, dtype=float), 6)


def close_minute(d: dt.date) -> int:
    """NYSE regular close (minute of day): 780 on the early-close days, else 960."""
    # day after Thanksgiving
    nov1 = dt.date(d.year, 11, 1)
    first_thu = nov1 + dt.timedelta(days=(3 - nov1.weekday()) % 7)
    if d == first_thu + dt.timedelta(days=22):
        return 780
    if d.month == 12 and d.day == 24 and d.weekday() < 5:
        return 780
    if d.month == 7 and d.day == 3 and d.weekday() < 4:
        return 780
    return 960


def minute_sessions(first: dt.date, last: dt.date) -> dict:
    """date -> first-bar open, for whole minute sessions (PLAN_CALCULATION section 1)."""
    frames = []
    for y in range(first.year, last.year + 1):
        p = Path(f"{MIN_DIR}/{y}.parquet")
        if p.exists():
            frames.append(pl.read_parquet(p))
    if not frames:
        return {}
    m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(pl.col("ny").dt.date().alias("d"), (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
    m = m.filter((pl.col("d") >= first) & (pl.col("d") <= last))
    dates = m.select("d").unique()["d"].to_list()
    cm = pl.DataFrame({"d": dates, "C": [close_minute(x) for x in dates]}, schema={"d": pl.Date, "C": pl.Int32})
    m = m.join(cm, on="d").filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = m.group_by("d").agg(pl.col("m").first().alias("m0"), pl.col("m").last().alias("m1"), pl.col("open").first().alias("o"), pl.col("C").first())
    g = g.filter((pl.col("m0") <= 585) & (pl.col("m1") + 1 >= pl.col("C") - 15))
    return dict(zip(g["d"].to_list(), r4(g["o"].to_numpy()).tolist()))


def study(dates, sig, out, lo, hi):
    """frequency over sessions in [lo, hi] with sig true; out: True/False/None per session."""
    idx = [i for i, d in enumerate(dates) if lo <= d <= hi]
    sel = [i for i in idx if sig[i]]
    k = sum(1 for i in sel if out[i] is True)
    n = sum(1 for i in sel if out[i] is not None)
    bk = sum(1 for i in idx if out[i] is True)
    bn = sum(1 for i in idx if out[i] is not None)
    return idx, sel, k, n, bk, bn


def pct(k, n):
    return round(100.0 * k / n, 4) if n else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = pl.read_parquet(DAILY).drop_nulls(["close"]).sort("date")
    dates = D["date"].to_list()
    c = r6(r4(D["close"].to_numpy()))
    lo = dt.date.fromisoformat(a.start) if a.start else dates[0]
    hi = dt.date.fromisoformat(a.end) if a.end else dates[-1]
    T = len(dates)
    red = [bool(i >= 1 and c[i] < c[i - 1]) for i in range(T)]
    sig = [bool(i >= N and all(red[i - j] for j in range(N))) for i in range(T)]
    exact = [bool(sig[i] and not (i - N >= 0 and red[i - N])) for i in range(T)]
    out = [bool(c[i + 1] > c[i]) if i + 1 < T else None for i in range(T)]

    idx, sel, k, n, bk, bn = study(dates, sig, out, lo, hi)
    if not idx:
        raise SystemExit("no session in the period")
    _, sel_e, ke, ne, _, _ = study(dates, exact, out, lo, hi)
    flat = sum(1 for i in sel if out[i] is not None and c[i + 1] == c[i])
    # also_fine: three and four side by side
    sig3 = [bool(i >= 3 and all(red[i - j] for j in range(3))) for i in range(T)]
    _, sel3, k3, n3, _, _ = study(dates, sig3, out, lo, hi)

    # also_fine: red / green = close against the same session's open (open per section 3: first bar's open on a
    # whole minute session, else the daily record's open)
    mo = minute_sessions(dates[max(idx[0] - N - 1, 0)], dates[min(idx[-1] + 1, T - 1)])
    o_daily = r4(D["open"].to_numpy())
    o = r6(np.array([mo.get(d, o_daily[i]) for i, d in enumerate(dates)]))
    red_o = [bool(c[i] < o[i]) for i in range(T)]
    sig_o = [i >= N - 1 and all(red_o[i - j] for j in range(N)) for i in range(T)]
    out_o = [bool(c[i + 1] > o[i + 1]) if i + 1 < T else None for i in range(T)]
    _, sel_o, ko, no, bko, bno = study(dates, sig_o, out_o, lo, hi)

    res = {
        "what": f"{SYM}: share of sessions following {N} (or more) consecutive closes each below the previous close whose close is above the previous close",
        "period": [dates[idx[0]].isoformat(), dates[idx[-1]].isoformat()],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "figures": {
            f"signal sessions ({N}+ lower closes in a row)": len(sel),
            "next day known (n)": n,
            "next day up (k)": k,
            "next day down": n - k - flat,
            "next day unchanged": flat,
            "percent next day up": pct(k, n),
            "baseline: sessions with next day known": bn,
            "baseline: next day up": bk,
            "baseline percent next day up": pct(bk, bn),
        },
        "alternatives": {
            "three and four side by side": {"figures": {"3+: signal sessions": len(sel3), "3+: n": n3, "3+: k": k3, "3+: percent next day up": pct(k3, n3), "4+: signal sessions": len(sel), "4+: n": n, "4+: k": k, "4+: percent next day up": pct(k, n)}},
            f"exactly {N} lower closes (the streak is exactly {N} long)": {"figures": {"signal sessions": len(sel_e), "n": ne, "k": ke, "percent next day up": pct(ke, ne)}},
            "red/green = close against the same session's open": {"figures": {"signal sessions": len(sel_o), "n": no, "k": ko, "percent next day green": pct(ko, no), "baseline n": bno, "baseline k": bko, "baseline percent": pct(bko, bno)}},
        },
        "conventions": [
            "daily record close rounded to 4 decimals (numpy.round), compared after rounding to 6",
            "red = close strictly below the previous session's close; green = strictly above; an unchanged close is neither",
            f"'{N} red days in a row' read as the last {N} closes each lower ({N} or more in a row); exactly {N} given as an alternative",
            "the studied session is the last red day; the run may begin before the period start and the next session may fall after its end",
            "the last stored session has no next day and is left out of n",
            "for the close-vs-open alternative the open is the first one-minute bar's open on a whole minute session (from 2016), else the daily open",
        ],
    }
    print(json.dumps(res))


if __name__ == "__main__":
    main()
