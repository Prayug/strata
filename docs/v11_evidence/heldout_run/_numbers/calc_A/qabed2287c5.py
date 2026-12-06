"""Reference: SPY, average high-to-low range of each half-hour block of the regular session (09:30-16:00 New York,
13 blocks) as a percent of the price at the block's start, on days whose PRIOR session's VIX close is above 25 and on
days whose prior VIX close is below 15; which block has the largest average range in each group."""
import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
VIX = f"{DATA}/cboe/VIX/underlying/index/1d/v1/data/daily.parquet"


def r4(a):
    return np.round(np.asarray(a, dtype=float), 4)


def r6(a):
    return np.round(a, 6)


def hhmm(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)  # intent: 2016 to the latest stored day
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    d = d.with_columns(pl.Series("close", r4(d["close"].to_numpy())))
    v = pl.read_parquet(VIX).filter(pl.col("close").is_not_null())
    vix = dict(zip(v["date"].to_list(), r4(v["close"].to_numpy()).tolist()))
    all_dates = d["date"].to_list()
    prev = {all_dates[i]: (all_dates[i - 1] if i > 0 else None) for i in range(len(all_dates))}
    closes = dict(zip(all_dates, d["close"].to_list()))

    per = d
    if start:
        per = per.filter(pl.col("date") >= start)
    if end:
        per = per.filter(pl.col("date") <= end)
    dates = per["date"].to_list()

    years = sorted({x.year for x in dates})
    files = [f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/{y}.parquet" for y in years]
    files = [f for f in files if os.path.exists(f)]

    # per session: list of 13 (range_pct or None), (abs_move_pct or None)
    sess = {}
    if files:
        m = pl.concat([pl.read_parquet(f) for f in files])
        m = m.drop_nulls(["open", "high", "low", "close"])
        ny = pl.col("ts").dt.convert_time_zone("America/New_York")
        m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
        m = m.filter(pl.col("d").is_in(dates) & (pl.col("m") >= 570) & (pl.col("m") < 960)).sort("ts")
        for c in ("open", "high", "low", "close"):
            m = m.with_columns(pl.Series(c, r4(m[c].to_numpy())))
        for (day,), g in m.group_by(["d"], maintain_order=True):
            mm = g["m"].to_numpy()
            C = 780 if mm.max() < 780 else 960  # early close inferred: no bar at or after 13:00
            sel = mm < C
            mm = mm[sel]
            if not (mm.min() <= 585 and mm.max() + 1 >= C - 15):
                continue  # not a whole minute session
            op = g["open"].to_numpy()[sel]
            hi = g["high"].to_numpy()[sel].copy()
            lo = g["low"].to_numpy()[sel].copy()
            cl = g["close"].to_numpy()[sel]
            close = closes[day]
            # the session's close as an observation at minute C-1
            mm2, hi2, lo2 = list(mm), list(hi), list(lo)
            if mm[-1] == C - 1:
                hi2[-1] = max(hi2[-1], close)
                lo2[-1] = min(lo2[-1], close)
            else:
                mm2.append(C - 1)
                hi2.append(close)
                lo2.append(close)
            mm2, hi2, lo2 = np.array(mm2), np.array(hi2), np.array(lo2)

            def price_at(t):
                if t == 570:
                    return op[0]
                if t == C:
                    return close
                k = np.nonzero(mm < t)[0]
                return cl[k[-1]] if len(k) else None

            rng, mov = [], []
            for j in range(13):
                F, T = 570 + 30 * j, 600 + 30 * j
                if T > C:
                    rng.append(None)
                    mov.append(None)
                    continue
                pF = price_at(F)
                pT = price_at(T)
                obs = (mm2 >= F) & (mm2 < T) if T < C else (mm2 >= F)
                if pF is None or pF == 0 or not obs.any():
                    rng.append(None)
                else:
                    rng.append((hi2[obs].max() - lo2[obs].min()) / pF * 100)
                mov.append(abs(pT / pF - 1) * 100 if (pF and pT is not None) else None)
            sess[day] = (rng, mov)

    def study(vix_of, which):
        res = {}
        for name, test in (("vix_above_25", lambda x: r6(x) > 25), ("vix_below_15", lambda x: r6(x) < 15)):
            days = [dd for dd in dates if dd in sess and vix_of(dd) is not None and test(vix_of(dd))]
            avgs = []
            ns = []
            for j in range(13):
                vals = [sess[dd][which][j] for dd in days if sess[dd][which][j] is not None]
                ns.append(len(vals))
                avgs.append(float(np.mean(vals)) if vals else None)
            valid = [(x, j) for j, x in enumerate(avgs) if x is not None]
            best = max(valid)[1] if valid else None
            res[name] = {"days": len(days), "avgs": avgs, "ns": ns, "best": best}
        return res

    def prior_vix(dd):
        p = prev.get(dd)
        return vix.get(p) if p is not None else None

    def same_vix(dd):
        return vix.get(dd)

    def figs_of(res, label):
        f = {}
        for g, r in res.items():
            f[f"{g}_days"] = r["days"]
            b = r["best"]
            f[f"{g}_largest_block_start_minute_of_day"] = (570 + 30 * b) if b is not None else None
            f[f"{g}_largest_block_start_hhmm"] = int(hhmm(570 + 30 * b).replace(":", "")) if b is not None else None
            f[f"{g}_largest_block_avg_{label}_pct"] = round(r["avgs"][b], 6) if b is not None else None
            for j in range(13):
                x = r["avgs"][j]
                f[f"{g}_avg_{label}_pct_{hhmm(570 + 30 * j)}"] = round(x, 6) if x is not None else None
                f[f"{g}_n_{hhmm(570 + 30 * j)}"] = r["ns"][j]
        a, b = res["vix_above_25"]["best"], res["vix_below_15"]["best"]
        f["same_block_in_both_groups"] = (1 if a == b else 0) if (a is not None and b is not None) else None
        return f

    main_res = study(prior_vix, 0)
    figs = figs_of(main_res, "range")
    alts = {
        "Sorting days by the same day's VIX close (range)": {"figures": figs_of(study(same_vix, 0), "range")},
        "Absolute start-to-end move of each half-hour instead of high-to-low range (prior-day VIX)": {"figures": figs_of(study(prior_vix, 1), "abs_move")},
    }
    out = {
        "what": "SPY whole minute sessions: for each of the 13 half-hour blocks 09:30-16:00 New York, the mean of (block high - block low) / price at block start * 100, separately for days whose prior session's VIX close is > 25 and < 15; the block with the largest mean in each group.",
        "period": [str(dates[0]) if dates else None, str(dates[-1]) if dates else None],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": main_res["vix_above_25"]["days"] + main_res["vix_below_15"]["days"],
        "figures": figs,
        "alternatives": alts,
        "conventions": [
            "blocks are [F, F+30) minutes from 09:30 New York; the last block (ending at the close) also contains the daily close as an observation at the last minute",
            "range denominator = price at the block's start: the session open at 09:30, else the close of the last bar starting before the block",
            "VIX = CBOE VIX daily close of the SPY session before (if_asked); a missing VIX row gives no value; > 25 and < 15 strict, compared at 6 decimals",
            "only whole minute sessions; on early-close days (13:00, inferred from no bars at/after 13:00) blocks after 13:00 do not exist and the mean of each block is over the days that have it",
            "highs/lows from one-minute bars rounded to 4 decimals",
            f"whole minute sessions in period: {len(sess)}",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
