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


def price_at(b, T, C, daily_close):
    if T < 570 or T > C:
        return None
    if T == 570:
        return float(b["open"][0])
    if T == C:
        return daily_close
    j = int(np.searchsorted(b["m"], T, side="left")) - 1
    return float(b["close"][j]) if j >= 0 else None


def vwap_at(b, T):
    """Exact VWAP of the bars with m < T: typical price (H+L+C)/3 in ten-thousandths, weight = round(volume) (1 if not positive)."""
    sel = b["m"] < T
    if not sel.any():
        return None
    Nsum, Dsum = 0, 0
    for h, l, c, v in zip(b["high"][sel], b["low"][sel], b["close"][sel], b["volume"][sel]):
        w = int(np.round(v))
        if w <= 0:
            w = 1
        H, L, Cc = int(round(h * 10000)), int(round(l * 10000)), int(round(c * 10000))
        Nsum += (H + L + Cc) * w
        Dsum += 3 * w
    q, r = divmod(Nsum, Dsum)
    if 2 * r > Dsum or (2 * r == Dsum and q % 2 == 1):
        q += 1
    return q / 10000


def main():
    start, end = args(dt.date(2016, 1, 1), None)
    D = load_daily("QQQ")
    M = load_minutes("QQQ")
    rows = D.to_dicts()
    T = 13 * 60  # 12:00 Chicago = 13:00 New York
    in_period = []
    sel = []
    base = {"prev_close": [0, 0], "open": [0, 0], "price_1300": [0, 0]}
    res = {"prev_close": [0, 0], "open": [0, 0], "price_1300": [0, 0]}
    for i, r in enumerate(rows):
        d = r["date"]
        if (start and d < start) or (end and d > end):
            continue
        in_period.append(d)
        b = M.get(d)
        if b is None:
            continue
        C = close_minute(d)
        p = price_at(b, T, C, r["close"])
        vw = vwap_at(b, T)
        if p is None or vw is None:
            continue
        below = r6(p) < r6(vw)
        outs = {
            "prev_close": (r6(r["close"]) < r6(rows[i - 1]["close"])) if i >= 1 else None,
            "open": r6(r["close"]) < r6(float(b["open"][0])),
            "price_1300": r6(r["close"]) < r6(p),
        }
        if below:
            sel.append(d)
        for key, o in outs.items():
            if o is None:
                continue
            base[key][1] += 1
            base[key][0] += o
            if below:
                res[key][1] += 1
                res[key][0] += o

    def figs(key):
        k, n = res[key]
        bk, bn = base[key]
        return {"sessions_below_vwap_at_1300": n, "closed_red": k, "pct_red": (100 * k / n) if n else None,
                "baseline_all_whole_minute_sessions_n": bn, "baseline_red": bk,
                "baseline_pct_red": (100 * bk / bn) if bn else None}

    out = {
        "what": "QQQ: on sessions where the price at 13:00 New York (12:00 Central) is below the session VWAP at 13:00, how often the session closes below the previous session's close.",
        "period": [str(in_period[0]), str(in_period[-1])] if in_period else [None, None],
        "sessions_in_period": len(in_period),
        "sessions_meeting_conditions": len(sel),
        "figures": figs("prev_close"),
        "alternatives": {"red = close below the session open": {"figures": figs("open")},
                         "red = close below the 13:00 New York price": {"figures": figs("price_1300")}},
        "conventions": [
            "Price at 13:00 = close of the last one-minute bar starting before 13:00 (the 12:59 bar); on an early close (13:00) it is the daily close and those sessions are included.",
            "VWAP at 13:00 over the bars 09:30-12:59: typical price (H+L+C)/3 weighted by rounded volume, computed exactly in ten-thousandths and rounded half-even to 4 decimals.",
            "Below = strictly less, compared at 6 decimals; red = close strictly below the previous session's daily close.",
            "Only whole minute sessions; prices rounded to 4 decimals; open = first bar's open.",
        ],
    }
    print(json.dumps(out))


main()
