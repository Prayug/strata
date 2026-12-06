"""Reference: list the QQQ sessions from 2022-01-01 on that complete a run of four (or more) consecutive lower closes,
each with what the following session did (its close against the signal session's close).

Studied session = the fourth (or later) red day. The run may start before the period; the next session may lie after it."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

N = 4
SYM = "QQQ"
DAILY = f"/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
DEFAULT_START = dt.date(2022, 1, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = pl.read_parquet(DAILY).drop_nulls(["close"]).sort("date")
    dates = D["date"].to_list()
    c4 = np.round(D["close"].to_numpy().astype(float), 4)
    c = np.round(c4, 6)
    lo = dt.date.fromisoformat(a.start) if a.start else DEFAULT_START
    hi = dt.date.fromisoformat(a.end) if a.end else dates[-1]
    T = len(dates)
    red = [bool(i >= 1 and c[i] < c[i - 1]) for i in range(T)]
    streak = [0] * T
    for i in range(T):
        streak[i] = streak[i - 1] + 1 if red[i] and i >= 1 else 0
    idx = [i for i, d in enumerate(dates) if lo <= d <= hi]
    if not idx:
        raise SystemExit("no session in the period")
    sel = [i for i in idx if streak[i] >= N]
    rows = []
    up = down = flat = unknown = 0
    for i in sel:
        if i + 1 < T:
            ch = round((c4[i + 1] / c4[i] - 1) * 100, 4)
            res = "up" if c[i + 1] > c[i] else ("down" if c[i + 1] < c[i] else "unchanged")
            up += res == "up"
            down += res == "down"
            flat += res == "unchanged"
            rows.append({"date": dates[i].isoformat(), "red_days_in_row": streak[i], "close": float(c4[i]), "next_date": dates[i + 1].isoformat(), "next_close": float(c4[i + 1]), "next_change_pct": ch, "next_day": res})
        else:
            unknown += 1
            rows.append({"date": dates[i].isoformat(), "red_days_in_row": streak[i], "close": float(c4[i]), "next_date": None, "next_close": None, "next_change_pct": None, "next_day": "not yet known"})
    n = up + down + flat
    out = {
        "what": f"{SYM}: sessions in the period that complete four or more consecutive closes each below the previous close, with the next session's close against that close",
        "period": [dates[idx[0]].isoformat(), dates[idx[-1]].isoformat()],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "figures": {
            "cases (4+ lower closes in a row)": len(sel),
            "runs (sessions on which the run first reaches 4)": sum(1 for i in sel if streak[i] == N),
            "next day known": n,
            "next day up": up,
            "next day down": down,
            "next day unchanged": flat,
            "next day not yet known": unknown,
            "percent next day up": round(100 * up / n, 4) if n else None,
        },
        "rows": rows,
        "alternatives": {
            "one case per run: only the session on which the run first reaches 4 (5th and later red days left out)": {"figures": {
                "cases": sum(1 for i in sel if streak[i] == N),
                "next day up": sum(1 for i in sel if streak[i] == N and i + 1 < T and c[i + 1] > c[i]),
            }},
        },
        "conventions": [
            "daily record close rounded to 4 decimals (numpy.round), compared after rounding to 6",
            "red = close strictly below the previous session's close; up/down/unchanged = next close against the signal close",
            "a session counts when the last four closes were each lower (a run of 5 lists both its 4th and 5th day), matching the earlier turn's count",
            "default period starts 2022-01-01 and runs to the last stored session; the run may start before the period",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
