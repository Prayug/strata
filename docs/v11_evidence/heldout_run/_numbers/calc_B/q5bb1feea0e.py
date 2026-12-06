"""QQQ intraday path (percent change from the 09:30 open at every 30-minute mark to the 16:00 close), split by the
previous session's VIX close (> 25 and < 15). Reads only the stored price files."""
import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
DAILY = f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
VIX = f"{DATA}/cboe/VIX/underlying/index/1d/v1/data/daily.parquet"
MIN_DIR = f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data"

# NYSE early closes (13:00 New York), 2016 onward.
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24",
    "2019-07-03", "2019-11-29", "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26",
    "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03", "2024-11-29", "2024-12-24",
    "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}

STEP = 30


def r4(x):
    return np.round(x, 4)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2016-01-01")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start)
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    closes = dict(zip(dates, r4(d["close"].to_numpy()).tolist()))
    prev = {dates[i]: (dates[i - 1] if i > 0 else None) for i in range(len(dates))}

    v = pl.read_parquet(VIX).filter(pl.col("close").is_not_null())
    vix = dict(zip(v["date"].to_list(), np.round(v["close"].to_numpy(), 4).tolist()))

    period = [x for x in dates if x >= start and (end is None or x <= end)]

    # minute bars of the years needed
    years = sorted({x.year for x in period})
    frames = []
    for y in years:
        p = f"{MIN_DIR}/{y}.parquet"
        if os.path.exists(p):
            frames.append(pl.read_parquet(p))
    m = pl.concat(frames) if frames else None
    bars = {}
    if m is not None:
        m = m.drop_nulls(["open", "high", "low", "close"])
        m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
        m = m.with_columns([pl.col("ny").dt.date().alias("d"),
                            (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m")])
        m = m.filter((pl.col("m") >= 570) & (pl.col("m") < 960))
        m = m.sort(["d", "m"])
        for key, g in m.group_by("d", maintain_order=True):
            day = key[0]
            C = 780 if day in EARLY else 960
            g = g.filter(pl.col("m") < C)
            if g.height == 0:
                continue
            bars[day] = (C, g["m"].to_numpy(), r4(g["open"].to_numpy()), r4(g["close"].to_numpy()))

    def whole(day):
        if day not in bars:
            return False
        C, ms, _, _ = bars[day]
        return ms[0] <= 585 and ms[-1] + 1 >= C - 15

    def path(day):
        C, ms, op, cl = bars[day]
        F, T = 570, 960
        if T > C:
            return None  # 16:00 is outside an early-close session
        steps = list(range(0, T - F, STEP)) + [T - F]
        out = []
        for o in steps:
            t = F + o
            if t == 570:
                p = op[0]
            elif t == C:
                p = closes[day]
            else:
                idx = np.searchsorted(ms, t, side="left") - 1
                if idx < 0:
                    return None
                p = cl[idx]
            out.append(p)
        base = out[0]
        if base == 0:
            return None
        return [(x / base - 1) * 100 for x in out]

    groups = {"VIX prev close above 25": lambda x: np.round(x, 6) > 25,
              "VIX prev close below 15": lambda x: np.round(x, 6) < 15}
    res = {}
    alts_mean = {}
    alts_iqr = {}
    total_selected = 0
    labels = [f"{(570 + o) // 60:02d}:{(570 + o) % 60:02d}" for o in list(range(0, 390, STEP)) + [390]]
    check = {}
    for name, cond in groups.items():
        sel, unknown = [], 0
        for day in period:
            pd_ = prev[day]
            if pd_ is None or pd_ not in vix:
                unknown += 1
                continue
            if cond(vix[pd_]):
                sel.append(day)
        total_selected += len(sel)
        paths, left = [], 0
        used = []
        for day in sel:
            if not whole(day):
                left += 1
                continue
            p = path(day)
            if p is None:
                left += 1
                continue
            paths.append(p)
            used.append(day)
        arr = np.array(paths) if paths else np.zeros((0, len(labels)))
        fig = {"sessions selected": len(sel), "sessions used (curve)": len(paths), "sessions left out": left,
               "not evaluable (no VIX row)": unknown}
        mean_fig, iqr_fig = {}, {}
        for j, lab in enumerate(labels):
            if len(paths):
                fig[f"median % at {lab}"] = round(float(np.median(arr[:, j])), 6)
                mean_fig[f"mean % at {lab}"] = round(float(np.mean(arr[:, j])), 6)
                iqr_fig[f"p25 % at {lab}"] = round(float(np.percentile(arr[:, j], 25)), 6)
                iqr_fig[f"p75 % at {lab}"] = round(float(np.percentile(arr[:, j], 75)), 6)
        res[name] = fig
        alts_mean[name] = mean_fig
        alts_iqr[name] = iqr_fig
        check[name] = [str(x) for x in used[:3]]

    figures = {}
    for g, f in res.items():
        for k, val in f.items():
            figures[f"{g}: {k}"] = val
    print(json.dumps({
        "what": "QQQ regular sessions: median percent change from the 09:30 open at 10:00, 10:30, ..., 16:00 (close), "
                "separately for sessions whose previous session's VIX close was above 25 and below 15, with sessions per curve.",
        "period": [str(period[0]), str(period[-1])] if period else [None, None],
        "sessions_in_period": len(period),
        "sessions_meeting_conditions": total_selected,
        "figures": figures,
        "alternatives": {
            "mean path": {"figures": {f"{g}: {k}": v for g, f in alts_mean.items() for k, v in f.items()}},
            "interquartile band": {"figures": {f"{g}: {k}": v for g, f in alts_iqr.items() for k, v in f.items()}},
        },
        "conventions": [
            "VIX condition on the VIX daily close dated the instrument's previous session (holiday VIX rows ignored); compared after rounding to 6 decimals, strictly above 25 / below 15",
            "09:30 price = first one-minute bar's open; 10:00..15:30 = close of the last bar starting before the mark; 16:00 = daily record close",
            "prices rounded to 4 decimals on load",
            "only whole minute sessions (first bar by 09:45, last bar within 15 minutes of the close); early-close sessions (no 16:00 mark) left out",
            "sessions_meeting_conditions counts both groups' selected sessions; curve counts are the sessions used",
        ],
    }))


if __name__ == "__main__":
    main()
