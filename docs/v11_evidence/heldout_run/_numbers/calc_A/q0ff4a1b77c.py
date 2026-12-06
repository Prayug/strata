"""QQQ, 2016 to the latest stored day: sessions whose two previous closes were each below the close before, and whose
open is below the previous close. Share of those sessions on which the 09:30->10:00 move and the 10:00->close move have
the same direction (flat legs left out), overall and split by VIX (previous session's close) above 20 / at or below 20."""
import argparse
import datetime as dt
import json
from pathlib import Path

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
EARLY = {dt.date.fromisoformat(s) for s in (
    "2016-11-25 2017-07-03 2017-11-24 2018-07-03 2018-11-23 2018-12-24 2019-07-03 2019-11-29 2019-12-24 "
    "2020-11-27 2020-12-24 2021-11-26 2022-11-25 2023-07-03 2023-11-24 2024-07-03 2024-11-29 2024-12-24 "
    "2025-07-03 2025-11-28 2025-12-24 2026-11-27 2026-12-24").split()}
DEFAULT_START = dt.date(2016, 1, 1)


def r6(x):
    return float(np.round(x, 6))


def load_daily(path):
    d = pl.read_parquet(path)
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def minute_info(sym):
    """date -> (first bar open, price at 10:00 = close of the last bar with m < 600), whole minute sessions only."""
    folder = Path(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data")
    m = pl.concat([pl.read_parquet(f) for f in sorted(folder.glob("*.parquet"))])
    m = m.drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(pl.col("ny").dt.date().alias("d"),
                       (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
    out = {}
    for (d,), g in m.group_by(["d"]):
        C = 780 if d in EARLY else 960
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C)).sort("m")
        if g.height == 0:
            continue
        if not (g["m"][0] <= 585 and g["m"][-1] + 1 >= C - 15):
            continue
        before = g.filter(pl.col("m") < 600)
        p10 = float(np.round(before["close"][-1], 4)) if before.height else None
        out[d] = (float(np.round(g["open"][0], 4)), p10)
    return out


def sign(x):
    x = r6(x)
    return 0 if x == 0 else (1 if x > 0 else -1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = load_daily(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    V = load_daily(f"{DATA}/cboe/VIX/underlying/index/1d/v1/data/daily.parquet")
    vix = dict(zip(V["date"].to_list(), V["close"].to_list()))
    dates = D["date"].to_list()
    close = D["close"].to_numpy()
    dopen = D["open"].to_numpy()
    mi = minute_info(SYM)
    start = dt.date.fromisoformat(a.start) if a.start else DEFAULT_START
    end = dt.date.fromisoformat(a.end) if a.end else None
    idx = [i for i, d in enumerate(dates) if d >= start and (end is None or d <= end)]

    def opn(i):
        return mi[dates[i]][0] if dates[i] in mi else dopen[i]

    sel = []
    for i in idx:
        if i < 3:
            continue
        if r6(close[i - 1]) < r6(close[i - 2]) and r6(close[i - 2]) < r6(close[i - 3]) and r6(opn(i)) < r6(close[i - 1]):
            sel.append(i)

    res = []  # (i, same, vix_prev, vix_same)
    no_minutes = flat = 0
    for i in sel:
        d = dates[i]
        if d not in mi or mi[d][1] is None:
            no_minutes += 1
            continue
        o, p10 = mi[d]
        s1 = sign(p10 - o)
        s2 = sign(close[i] - p10)
        if s1 == 0 or s2 == 0:
            flat += 1
            continue
        res.append((i, s1 == s2, vix.get(dates[i - 1]), vix.get(d)))

    def summ(rows):
        n = len(rows)
        k = sum(1 for r in rows if r[1])
        return {"same_direction": k, "n": n, "percent": (100 * k / n) if n else None}

    allr = summ(res)

    def split(pos):
        hi = [r for r in res if r[pos] is not None and r6(r[pos]) > 20]
        lo = [r for r in res if r[pos] is not None and r6(r[pos]) <= 20]
        nov = sum(1 for r in res if r[pos] is None)
        return summ(hi), summ(lo), nov

    hi, lo, nov = split(2)
    hi2, lo2, nov2 = split(3)
    out = {
        "what": "QQQ sessions after two lower closes that open below the previous close: % on which the 09:30-10:00 "
                "move and the 10:00-close move point the same way (flat legs excluded), overall and by previous-day "
                "VIX close above 20 versus at or below 20.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "figures": {
            "all_same_direction": allr["same_direction"], "all_n": allr["n"], "all_percent": allr["percent"],
            "vix_above_20_same_direction": hi["same_direction"], "vix_above_20_n": hi["n"],
            "vix_above_20_percent": hi["percent"],
            "vix_at_or_below_20_same_direction": lo["same_direction"], "vix_at_or_below_20_n": lo["n"],
            "vix_at_or_below_20_percent": lo["percent"],
            "excluded_flat_leg": flat, "excluded_no_minute_bars": no_minutes, "excluded_no_vix_row": nov,
        },
        "alternatives": {
            "VIX of the same day's close instead of the previous close": {"figures": {
                "vix_above_20_same_direction": hi2["same_direction"], "vix_above_20_n": hi2["n"],
                "vix_above_20_percent": hi2["percent"],
                "vix_at_or_below_20_same_direction": lo2["same_direction"], "vix_at_or_below_20_n": lo2["n"],
                "vix_at_or_below_20_percent": lo2["percent"], "excluded_no_vix_row": nov2}}},
        "conventions": [
            "prices rounded to 4 decimals on load; comparisons and signs on values rounded to 6 decimals",
            "closed down = close strictly below the previous session's close; open below = strictly below previous close",
            "open = first one-minute bar's open on whole minute sessions, else the daily record's open",
            "price at 10:00 = close of the last one-minute bar starting before 10:00 New York time (the 09:59 bar)",
            "close = daily record's close (16:00, or 13:00 on an early close)",
            "only whole minute sessions are evaluable for the two legs; a day with either leg exactly flat is left out",
            "VIX = the VIX daily row dated on the previous QQQ session; above 20 means strictly above",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
