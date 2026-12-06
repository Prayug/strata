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
    """Price at minute T on a whole minute session: open at 570, daily close at the close, else close of the last bar with m < T."""
    if T < 570 or T > C:
        return None
    if T == 570:
        return float(b["open"][0])
    if T == C:
        return daily_close
    j = int(np.searchsorted(b["m"], T, side="left")) - 1
    return float(b["close"][j]) if j >= 0 else None


def window_hl(b, F, T, C, daily_close):
    """Highest and lowest observation of the window F..T (bars F <= m < T, plus the close when T is the close)."""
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


def main():
    start, end = args(dt.date(2022, 1, 3), dt.date(2025, 12, 31))
    D = load_daily("IWM")
    M = load_minutes("IWM")
    slots = [(570 + 30 * k, 600 + 30 * k) for k in range(13)]
    ret = {k: [] for k in range(13)}
    rng = {k: [] for k in range(13)}
    in_period = []
    used = 0
    for d, close in zip(D["date"].to_list(), D["close"].to_list()):
        if (start and d < start) or (end and d > end):
            continue
        in_period.append(d)
        b = M.get(d)
        if b is None:
            continue
        used += 1
        C = close_minute(d)
        for k, (F, T) in enumerate(slots):
            if T > C:
                continue
            p0, p1 = price_at(b, F, C, close), price_at(b, T, C, close)
            if p0 is None or p1 is None or p0 == 0:
                continue
            ret[k].append(abs(p1 / p0 - 1) * 10000)
            hl = window_hl(b, F, T, C, close)
            if hl is not None:
                rng[k].append((hl[0] - hl[1]) / p0 * 10000)

    def lab(k):
        F, T = slots[k]
        return f"{F // 60:02d}:{F % 60:02d}-{T // 60:02d}:{T % 60:02d}"

    def summarize(series, name):
        means = {k: float(np.mean(v)) for k, v in series.items() if v}
        kmax = max(means, key=lambda k: means[k])
        kmin = min(means, key=lambda k: means[k])
        f = {f"{name}_bp {lab(k)}": means[k] for k in sorted(means)}
        f.update({f"n {lab(k)}": len(series[k]) for k in sorted(means)})
        f["argmax_slot_number(1-13)"] = kmax + 1
        f["argmax_slot_start_hhmm"] = slots[kmax][0] // 60 * 100 + slots[kmax][0] % 60
        f["argmax_mean_bp"] = means[kmax]
        f["argmin_slot_number(1-13)"] = kmin + 1
        f["argmin_slot_start_hhmm"] = slots[kmin][0] // 60 * 100 + slots[kmin][0] % 60
        f["argmin_mean_bp"] = means[kmin]
        f["ratio_max_over_min"] = means[kmax] / means[kmin]
        return f

    out = {
        "what": "IWM: for each of the 13 half-hour slots 09:30-16:00 New York, the mean over sessions of |price at slot end / price at slot start - 1| in basis points; the slot with the largest and smallest mean and their ratio.",
        "period": [str(in_period[0]), str(in_period[-1])] if in_period else [None, None],
        "sessions_in_period": len(in_period),
        "sessions_meeting_conditions": used,
        "figures": summarize(ret, "mean_abs_return"),
        "alternatives": {"slot high-low range (as bp of the slot's starting price) instead of start-to-end change": {"figures": summarize(rng, "mean_range")}},
        "conventions": [
            "Only whole minute sessions; sessions_meeting_conditions = whole minute sessions in the period.",
            "Price at slot start/end: 09:30 = first bar's open; 16:00 (or 13:00 on an early close) = the daily record's close; otherwise the close of the last one-minute bar starting before that minute.",
            "On early-close days (13:00) slots ending after 13:00 have no value; the 12:30-13:00 slot ends at the daily close. Each slot's mean is over the sessions on which it has a value.",
            "Prices rounded to 4 decimals before use.",
        ],
    }
    print(json.dumps(out))


main()
