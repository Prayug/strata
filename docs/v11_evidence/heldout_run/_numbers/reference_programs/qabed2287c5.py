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


def window_hl(b, F, T, C, daily_close):
    if F < 570 or T > C or not F < T:
        return None
    sel = (b["m"] >= F) & (b["m"] < T)
    hs, ls = list(b["high"][sel]), list(b["low"][sel])
    if T == C:
        hs.append(daily_close)
        ls.append(daily_close)
    if not hs:
        return None
    return float(max(hs)), float(min(ls))


SLOTS = [(570 + 30 * k, 600 + 30 * k) for k in range(13)]


def lab(k):
    F, T = SLOTS[k]
    return f"{F // 60:02d}:{F % 60:02d}-{T // 60:02d}:{T % 60:02d}"


def main():
    start, end = args(dt.date(2016, 1, 1), None)
    D = load_daily("SPY")
    M = load_minutes("SPY")
    VIX = load_vix()
    dates, closes = D["date"].to_list(), D["close"].to_list()
    in_period = []
    # metric -> vix reading -> group -> slot -> list
    acc = {(met, rd): {"high": {k: [] for k in range(13)}, "low": {k: [] for k in range(13)}}
           for met in ("range", "move") for rd in ("prior", "same")}
    days = {(rd, g): 0 for rd in ("prior", "same") for g in ("high", "low")}
    for i, (d, close) in enumerate(zip(dates, closes)):
        if (start and d < start) or (end and d > end):
            continue
        in_period.append(d)
        b = M.get(d)
        if b is None:
            continue
        C = close_minute(d)
        vx = {"prior": VIX.get(dates[i - 1]) if i >= 1 else None, "same": VIX.get(d)}
        groups = {}
        for rd, v in vx.items():
            if v is None:
                continue
            if r6(v) > r6(25.0):
                groups[rd] = "high"
            elif r6(v) < r6(15.0):
                groups[rd] = "low"
        if not groups:
            continue
        vals = {}
        for k, (F, T) in enumerate(SLOTS):
            if T > C:
                continue
            p0, p1 = price_at(b, F, C, close), price_at(b, T, C, close)
            hl = window_hl(b, F, T, C, close)
            if p0 is None or p0 == 0:
                continue
            if hl is not None:
                vals[("range", k)] = (hl[0] - hl[1]) / p0 * 100
            if p1 is not None:
                vals[("move", k)] = abs(p1 / p0 - 1) * 100
        for rd, g in groups.items():
            days[(rd, g)] += 1
            for (met, k), v in vals.items():
                acc[(met, rd)][g][k].append(v)

    def figs(met, rd):
        f = {}
        for g, name in (("high", "vix_above_25"), ("low", "vix_below_15")):
            means = {k: float(np.mean(v)) for k, v in acc[(met, rd)][g].items() if v}
            f[f"{name}_days"] = days[(rd, g)]
            for k in sorted(means):
                f[f"{name} mean_pct {lab(k)}"] = means[k]
            if means:
                kmax = max(means, key=lambda k: means[k])
                f[f"{name}_top_block_number(1-13)"] = kmax + 1
                f[f"{name}_top_block_start_hhmm"] = SLOTS[kmax][0] // 60 * 100 + SLOTS[kmax][0] % 60
                f[f"{name}_top_block_mean_pct"] = means[kmax]
        a, b2 = f.get("vix_above_25_top_block_number(1-13)"), f.get("vix_below_15_top_block_number(1-13)")
        f["same_top_block(1=yes,0=no)"] = int(a == b2) if a is not None and b2 is not None else None
        return f

    out = {
        "what": "SPY one-minute data: mean high-to-low range of each of the 13 half-hour blocks 09:30-16:00 New York, as a percent of the block's starting price, on days whose previous session's VIX close is above 25 and on days whose previous session's VIX close is below 15; the block with the largest mean in each group.",
        "period": [str(in_period[0]), str(in_period[-1])] if in_period else [None, None],
        "sessions_in_period": len(in_period),
        "sessions_meeting_conditions": days[("prior", "high")] + days[("prior", "low")],
        "figures": figs("range", "prior"),
        "alternatives": {
            "same-day VIX close sorts the days": {"figures": figs("range", "same")},
            "absolute start-to-end move of each block instead of high-low range (prior-day VIX)": {"figures": figs("move", "prior")},
            "absolute start-to-end move, same-day VIX": {"figures": figs("move", "same")},
        },
        "conventions": [
            "VIX = CBOE VIX daily close of the previous SPY session's date (if_asked: prior day's close); above 25 / below 15 strict, compared at 6 decimals.",
            "Block range = (highest high - lowest low of the bars starting in the block, plus the daily close for the block ending at the close) / price at block start * 100; price at 09:30 = first bar's open, else close of the last bar before the block start.",
            "Only whole minute sessions; on early closes (13:00) blocks ending after 13:00 have no value and each block's mean is over sessions where it has a value.",
            "sessions_meeting_conditions = days in the VIX>25 group plus days in the VIX<15 group.",
        ],
    }
    print(json.dumps(out))


main()
