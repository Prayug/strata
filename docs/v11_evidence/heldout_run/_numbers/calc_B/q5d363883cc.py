import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
# NYSE early closes (13:00 New York) in the span of the one-minute store, 2016 onwards.
EARLY_CLOSES = {dt.date.fromisoformat(s) for s in (
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03",
    "2019-11-29", "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03",
    "2023-11-24", "2024-07-03", "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24",
    "2026-11-27", "2026-12-24")}


def close_minute(d):
    return 780 if d in EARLY_CLOSES else 960


def r6(x):
    return float(np.round(x, 6))


def args(default_start=None, default_end=None):
    p = argparse.ArgumentParser()
    p.add_argument("--start")
    p.add_argument("--end")
    a = p.parse_args()
    s = dt.date.fromisoformat(a.start) if a.start else default_start
    e = dt.date.fromisoformat(a.end) if a.end else default_end
    return s, e


def load_daily(sym):
    df = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    df = df.filter(pl.col("close").is_not_null()).sort("date")
    df = df.with_columns([pl.Series(c, np.round(df[c].to_numpy(), 4)) for c in ("open", "high", "low", "close")])
    return df


def load_vix():
    p = glob.glob(f"{DATA}/cboe/VIX/underlying/*/1d/v1/data/daily.parquet")[0]
    df = pl.read_parquet(p).sort("date")
    return {d: (None if c is None else float(np.round(c, 4))) for d, c in zip(df["date"], df["close"])}


def load_minutes(sym):
    """Whole minute sessions only: {date: dict of numpy arrays m, open, high, low, close, volume}."""
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    m = pl.concat([pl.read_parquet(f) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"]).with_columns(pl.col("volume").fill_null(0.0))
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.sort("ts")
    m = m.with_columns([pl.Series(c, np.round(m[c].to_numpy(), 4)) for c in ("open", "high", "low", "close")])
    out = {}
    for (d,), g in m.group_by("d", maintain_order=True):
        C = close_minute(d)
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C))
        if g.height == 0:
            continue
        mm = g["m"].to_numpy()
        if mm[0] <= 585 and mm[-1] + 1 >= C - 15:
            out[d] = {"m": mm, "open": g["open"].to_numpy(), "high": g["high"].to_numpy(),
                      "low": g["low"].to_numpy(), "close": g["close"].to_numpy(), "volume": g["volume"].to_numpy()}
    return out


def session_hlo(d, row, M):
    """open, high, low of a session: minute bars (with the daily close) on a whole minute session, else the daily row."""
    b = M.get(d)
    if b is not None:
        return float(b["open"][0]), max(float(b["high"].max()), row["close"]), min(float(b["low"].min()), row["close"])
    return row["open"], row["high"], row["low"]


def main():
    start, end = args(dt.date(2016, 1, 1), None)
    D = load_daily("QQQ")
    M = load_minutes("QQQ")
    rows = D.to_dicts()
    hlo = [session_hlo(r["date"], r, M) for r in rows]
    res = {"cc": {"n": 0, "below": 0, "above": 0, "both": 0, "dates": []},
           "oc": {"n": 0, "below": 0, "above": 0, "both": 0}}
    in_period = []
    for i, r in enumerate(rows):
        d = r["date"]
        if (start and d < start) or (end and d > end):
            continue
        in_period.append(d)
        if i < 2:
            continue
        dn, prev = rows[i - 1], rows[i - 2]
        o_dn, h_dn, l_dn = hlo[i - 1]
        o_i, h_i, l_i = hlo[i]
        below = r6(l_i) < r6(l_dn)
        above = r6(h_i) > r6(h_dn)
        cc = (dn["close"] / prev["close"] - 1) * 100
        oc = (dn["close"] / o_dn - 1) * 100
        for key, chg in (("cc", cc), ("oc", oc)):
            if r6(chg) <= r6(-1.5):
                x = res[key]
                x["n"] += 1
                x["below"] += below
                x["above"] += above
                x["both"] += below and above
                if key == "cc":
                    x["dates"].append(d)

    def figs(x):
        n = x["n"]
        pc = lambda k: (100 * k / n) if n else None
        return {"following_days": n, "trade_below_down_day_low": x["below"], "trade_above_down_day_high": x["above"],
                "trade_both": x["both"], "pct_below_low": pc(x["below"]), "pct_above_high": pc(x["above"]),
                "pct_both": pc(x["both"])}

    out = {
        "what": "QQQ: sessions following a session whose close was 1.5% or more below its previous close; share of those following sessions whose regular-session low is below the down day's low, whose high is above the down day's high, and both.",
        "period": [str(in_period[0]), str(in_period[-1])] if in_period else [None, None],
        "sessions_in_period": len(in_period),
        "sessions_meeting_conditions": res["cc"]["n"],
        "figures": figs(res["cc"]),
        "alternatives": {"down day measured open to close (close <= open * 0.985)": {"figures": figs(res["oc"])}},
        "conventions": [
            "Period applies to the following session (the one measured); the down day may be the session before the period's first.",
            "Down day: (close / previous close - 1) * 100 <= -1.5, compared at 6 decimals; prices rounded to 4 decimals.",
            "High/low of a session: on a whole minute session the highest/lowest one-minute bar (09:30-16:00, 13:00 on early close) together with the daily close; otherwise the daily record's high/low.",
            "'Trade through' is strict: low < down day's low, high > down day's high.",
            "Open (for the open-to-close alternative): first one-minute bar's open on a whole minute session.",
        ],
    }
    print(json.dumps(out))


main()
