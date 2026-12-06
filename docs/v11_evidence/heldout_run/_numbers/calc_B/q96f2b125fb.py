"""Reference: QQQ, the calendar month with the lowest average monthly percent return.

A month's return is (close of the month's last session / close of the previous month's last session - 1) * 100, from
the daily record (closes rounded to 4 decimals): the `period_close` convention of PLAN_CALCULATION section 3. A month
counts only when it has ended in the stored history (a later session exists) and the previous month has a stored
session (so the first, partial month, March 1999, has no return). With --start/--end, a month counts when all its
sessions lie in the period; the previous month-end close may lie before the period.
"""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

SYM = "QQQ"
DAILY = f"/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
         "November", "December"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    d = d.with_columns(pl.col("close").round(4), pl.col("date").dt.year().alias("y"), pl.col("date").dt.month().alias("mo"))
    last_date = d["date"][-1]
    me = (d.group_by(["y", "mo"]).agg(pl.col("date").first().alias("first"), pl.col("date").last().alias("last"),
                                      pl.col("close").last().alias("c"), pl.len().alias("n"))
          .sort(["y", "mo"]))
    me = me.with_columns(pl.col("c").shift(1).alias("pc"), pl.col("y").shift(1).alias("py"), pl.col("mo").shift(1).alias("pmo"))
    # previous row must be the previous calendar month
    prev_ok = ((pl.col("py") * 12 + pl.col("pmo")) == (pl.col("y") * 12 + pl.col("mo") - 1))
    me = me.with_columns(pl.when(prev_ok).then(pl.col("pc")).otherwise(None).alias("pc"))
    # ended: a session exists after the month's end
    def month_end(y, m):
        return (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
    me = me.with_columns(pl.struct(["y", "mo"]).map_elements(lambda s: month_end(s["y"], s["mo"]), return_dtype=pl.Date).alias("cal_end"))
    me = me.filter(pl.col("cal_end") < last_date)
    s = dt.date.fromisoformat(a.start) if a.start else None
    e = dt.date.fromisoformat(a.end) if a.end else None
    if s:
        me = me.filter(pl.col("first") >= s)
    if e:
        me = me.filter(pl.col("last") <= e)
    period_sessions = d
    if s:
        period_sessions = period_sessions.filter(pl.col("date") >= s)
    if e:
        period_sessions = period_sessions.filter(pl.col("date") <= e)
    used = me.filter(pl.col("pc").is_not_null())
    used = used.with_columns(((pl.col("c") / pl.col("pc") - 1) * 100).alias("ret"))
    per = {}
    for m in range(1, 13):
        r = used.filter(pl.col("mo") == m)["ret"].to_numpy()
        if len(r) == 0:
            per[m] = None
            continue
        rr = np.round(r, 6)
        per[m] = {"n": int(len(r)), "mean": float(r.mean()), "median": float(np.median(r)),
                  "down": int((rr < 0).sum()), "up": int((rr > 0).sum()),
                  "pct_down": float(100.0 * (rr < 0).sum() / len(r))}
    have = {m: v for m, v in per.items() if v}
    worst = min(have, key=lambda m: have[m]["mean"]) if have else None
    worst_down = max(have, key=lambda m: (have[m]["pct_down"], -have[m]["mean"])) if have else None
    figures = {}
    for m, v in have.items():
        figures[f"{NAMES[m-1]} mean return %"] = v["mean"]
        figures[f"{NAMES[m-1]} n"] = v["n"]
    if worst:
        figures["worst month (number)"] = worst
        figures["worst month mean return %"] = have[worst]["mean"]
        figures["worst month median return %"] = have[worst]["median"]
        figures["worst month n"] = have[worst]["n"]
        figures["worst month times down"] = have[worst]["down"]
    alt = {}
    for m, v in have.items():
        alt[f"{NAMES[m-1]} % down"] = v["pct_down"]
        alt[f"{NAMES[m-1]} down"] = v["down"]
    if worst_down:
        alt["most often down month (number)"] = worst_down
        alt["most often down month % down"] = have[worst_down]["pct_down"]
    if used.height:
        period = [str(used["first"][0]), str(used["last"][-1])]
    else:
        period = [None, None]
    res = {
        "what": f"{SYM}: average monthly percent return (month-end close over previous month-end close) for each calendar month, and the month with the lowest average.",
        "period": period,
        "sessions_in_period": period_sessions.height,
        "sessions_meeting_conditions": int(used["n"].sum()) if used.height else 0,
        "figures": figures,
        "alternatives": {"ranking by how often the month was down": {"figures": alt}},
        "conventions": [
            "monthly return from month-end closes of the daily record (period_close convention), closes rounded to 4 decimals",
            "a month counts only when it has ended in the stored history and the previous month has a close; the first partial month (March 1999) and the current unfinished month are left out",
            "sessions_meeting_conditions = sessions in the months used; months used: %d" % used.height,
            "down = return < 0 after rounding to 6 decimals",
        ],
    }
    print(json.dumps(res))


if __name__ == "__main__":
    main()
