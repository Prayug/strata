"""SPY, all stored daily history: on Fridays, how often the close is above the previous session's close."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

PATH = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"


def r6(x):
    return float(np.round(x, 6))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date.min
    end = dt.date.fromisoformat(a.end) if a.end else dt.date.max

    d = pl.read_parquet(PATH).filter(pl.col("close").is_not_null()).sort("date")
    D = [dict(date=r["date"], open=None if r["open"] is None else float(np.round(r["open"], 4)),
              close=float(np.round(r["close"], 4))) for r in d.iter_rows(named=True)]
    period = [i for i, r in enumerate(D) if start <= r["date"] <= end]

    by_wd = {w: {"n": 0, "up": 0, "chg": []} for w in range(5)}
    co = {"n": 0, "up": 0}
    no_prev = 0
    for i in period:
        r = D[i]
        wd = r["date"].weekday()
        if wd == 4 and r["open"] is not None:
            co["n"] += 1
            co["up"] += int(r6(r["close"]) > r6(r["open"]))
        if i == 0:
            if wd == 4:
                no_prev += 1
            continue
        pc = D[i - 1]["close"]
        g = by_wd[wd]
        g["n"] += 1
        g["up"] += int(r6(r["close"]) > r6(pc))
        g["chg"].append((r["close"] / pc - 1) * 100)

    f = by_wd[4]
    pct = lambda k, n: None if n == 0 else 100.0 * k / n
    names = ["monday", "tuesday", "wednesday", "thursday", "friday"]
    first = D[period[0]]["date"].isoformat() if period else None
    last = D[period[-1]]["date"].isoformat() if period else None
    print(json.dumps({
        "what": "SPY Fridays: number and share whose close is above the previous session's close",
        "period": [first, last],
        "sessions_in_period": len(period),
        "sessions_meeting_conditions": f["n"],
        "figures": {"fridays": f["n"], "green_fridays": f["up"], "percent_green": pct(f["up"], f["n"]),
                    "fridays_without_previous_session": no_prev},
        "alternatives": {
            "green = close above the same day's open": {"figures": {"fridays": co["n"], "green_fridays": co["up"],
                                                                    "percent_green": pct(co["up"], co["n"])}},
            "average Friday move and other weekdays": {"figures": {
                "friday_mean_change_pct": float(np.mean(f["chg"])) if f["chg"] else None,
                **{f"{names[w]}_percent_green": pct(by_wd[w]["up"], by_wd[w]["n"]) for w in range(5)},
                **{f"{names[w]}_n": by_wd[w]["n"] for w in range(5)},
                "all_sessions_percent_green": pct(sum(g["up"] for g in by_wd.values()), sum(g["n"] for g in by_wd.values())),
            }},
        },
        "conventions": [
            "daily record; prices rounded to 4 decimals, compared after rounding to 6",
            "previous close = previous stored session's close (Thursday, or the session before when Thursday was a holiday)",
            "green = close strictly above the previous close; a Friday that is the first stored session has no previous close and is left out",
        ],
    }))


main()
