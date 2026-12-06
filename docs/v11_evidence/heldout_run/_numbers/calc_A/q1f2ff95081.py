"""QQQ from January 2022: list the sessions that complete four (or more) consecutive lower closes, with the next session's result."""
import argparse
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/QQQ/underlying/trade/1d/v1/data/daily.parquet"
RUN = 4
DEFAULT_START = "2022-01-01"


def sgn(a, b):
    if np.isnan(a) or np.isnan(b):
        return None
    a, b = np.round(a, 6), np.round(b, 6)
    return 1 if a > b else (-1 if a < b else 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = a.start or DEFAULT_START
    end = a.end
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = [x.isoformat() for x in d["date"].to_list()]
    close = np.round(d["close"].to_numpy().astype(np.float64), 4)
    n_s = len(dates)
    sign = [None] + [sgn(close[i], close[i - 1]) for i in range(1, n_s)]
    streak = [0] * n_s
    for i in range(n_s):
        if sign[i] == -1:
            streak[i] = (streak[i - 1] if i > 0 else 0) + 1
    in_period = [i for i in range(n_s) if dates[i] >= start and (end is None or dates[i] <= end)]

    def listing(test):
        rows = []
        for i in in_period:
            if not test(streak[i]):
                continue
            if i + 1 < n_s:
                ch = (close[i + 1] / close[i] - 1) * 100
                o = sign[i + 1]
                res = "green" if o == 1 else ("red" if o == -1 else "flat")
                rows.append({"date": dates[i], "run_length_so_far": streak[i], "close": float(close[i]),
                             "next_date": dates[i + 1], "next_close": float(close[i + 1]),
                             "next_change_percent": round(float(ch), 4), "next_result": res})
            else:
                rows.append({"date": dates[i], "run_length_so_far": streak[i], "close": float(close[i]),
                             "next_date": None, "next_close": None, "next_change_percent": None, "next_result": "unknown"})
        g = sum(r["next_result"] == "green" for r in rows)
        rd = sum(r["next_result"] == "red" for r in rows)
        fl = sum(r["next_result"] == "flat" for r in rows)
        n = g + rd + fl
        return rows, {"listed sessions": len(rows), "next green": g, "next red": rd, "next flat": fl,
                      "n with known next session": n, "percent next green": (100.0 * g / n) if n else None}

    rows, figs = listing(lambda s: s >= RUN)
    rows_x, figs_x = listing(lambda s: s == RUN)
    out = {
        "what": "QQQ sessions from 2022-01-01 that complete a run of at least 4 consecutive closes below the previous close, "
                "each with the next session's close against that session's close.",
        "period": [dates[in_period[0]], dates[in_period[-1]]] if in_period else [None, None],
        "sessions_in_period": len(in_period),
        "sessions_meeting_conditions": len(rows),
        "figures": figs,
        "rows": rows,
        "alternatives": {
            "exactly 4 lower closes in a row (one entry per run; the 4th red day only)": {
                "figures": figs_x, "dates": [r["date"] for r in rows_x]},
        },
        "conventions": [
            "daily record closes rounded to 4 decimals, compared at 6 decimals",
            "red = close < previous close; green = close > previous close; equal = flat",
            "runs counted on the whole record (a run may start before the period); a run of 5+ lists every session from its 4th on",
            "the period applies to the listed (4th red) session; the next session may lie after the period end",
            "default period: 2022-01-01 to the last stored session",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
