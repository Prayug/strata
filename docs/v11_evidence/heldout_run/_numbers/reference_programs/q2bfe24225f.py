import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"


def period_args(default_start=None, default_end=None):
    p = argparse.ArgumentParser()
    p.add_argument("--start")
    p.add_argument("--end")
    a = p.parse_args()
    s = dt.date.fromisoformat(a.start) if a.start else default_start
    e = dt.date.fromisoformat(a.end) if a.end else default_end
    return s, e


def in_period(d, s, e):
    return (s is None or d >= s) and (e is None or d <= e)


def load_daily(sym):
    """Daily record: null closes dropped, sorted, every price rounded to 4 decimals (numpy.round)."""
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    out = {"date": d["date"].to_list()}
    for c in ("open", "high", "low", "close"):
        out[c] = np.round(d[c].cast(pl.Float64).fill_null(np.nan).to_numpy(), 4)
    out["volume"] = d["volume"].cast(pl.Float64).fill_null(np.nan).to_numpy()
    return out


def is_early_close(d):
    """NYSE 13:00 closes: the day after Thanksgiving; 3 July and 24 December when they fall Monday to Thursday.
    (Checked against the stored minute bars 2016-2026: exactly the 22 sessions whose bars stop at 12:59.)"""
    if d.month == 11 and d.weekday() == 4 and 23 <= d.day <= 29:
        return True
    if d.month == 7 and d.day == 3 and d.weekday() <= 3:
        return True
    if d.month == 12 and d.day == 24 and d.weekday() <= 3:
        return True
    return False


def close_minute(d):
    return 780 if is_early_close(d) else 960


def load_whole_minute_sessions(sym, first_year, last_year, dates):
    """Whole minute sessions: {date: dict(m, open, high, low, close, volume)} (numpy arrays sorted by minute).
    Bars with a null OHLC dropped, null volume = 0, prices rounded to 4 decimals, only 570 <= m < C(d);
    whole when the first bar has m <= 585 and the last m + 1 >= C(d) - 15."""
    frames = []
    for y in range(max(first_year, 2000), last_year + 1):
        f = f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/{y}.parquet"
        if os.path.exists(f):
            frames.append(pl.read_parquet(f))
    if not frames:
        return {}
    m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("volume").fill_null(0.0))
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("mi"))
    dset = set(dates)
    m = m.filter(pl.col("d").is_in(list(dset)))
    m = m.sort("ts")
    out = {}
    dcol = m["d"].to_list()
    mi = m["mi"].to_numpy()
    o = np.round(m["open"].to_numpy(), 4)
    h = np.round(m["high"].to_numpy(), 4)
    lo = np.round(m["low"].to_numpy(), 4)
    c = np.round(m["close"].to_numpy(), 4)
    v = m["volume"].to_numpy()
    # boundaries per date
    starts = {}
    for idx, d in enumerate(dcol):
        if d not in starts:
            starts[d] = [idx, idx + 1]
        else:
            starts[d][1] = idx + 1
    for d, (a, b) in starts.items():
        C = close_minute(d)
        sl = slice(a, b)
        keep = (mi[sl] >= 570) & (mi[sl] < C)
        if not keep.any():
            continue
        mm = mi[sl][keep]
        if mm[0] <= 585 and mm[-1] + 1 >= C - 15:
            out[d] = {"m": mm, "open": o[sl][keep], "high": h[sl][keep], "low": lo[sl][keep],
                      "close": c[sl][keep], "volume": v[sl][keep], "C": C}
    return out


def r6(x):
    return float(np.round(x, 6))


def session_open(ms, daily_open):
    """open: the first bar's open on a whole minute session, else the daily record's open."""
    if ms is not None:
        return float(ms["open"][0])
    return None if np.isnan(daily_open) else float(daily_open)


def price_at(ms, T, day_open, day_close):
    """price at minute T: T == 570 -> open; T == C -> the daily close; else close of the last bar with m < T."""
    if ms is None:
        return None
    C = ms["C"]
    if T < 570 or T > C:
        return None
    if T == 570:
        return day_open
    if T == C:
        return day_close
    idx = np.searchsorted(ms["m"], T, side="left") - 1
    if idx < 0:
        return None
    return float(ms["close"][idx])


def vwap_at(ms, T):
    """Exact VWAP over the bars with m < T (typical price, integer weights), in units, or None."""
    sel = ms["m"] < T
    if not sel.any():
        return None
    H = [int(round(x * 10000)) for x in ms["high"][sel].tolist()]
    L = [int(round(x * 10000)) for x in ms["low"][sel].tolist()]
    Cc = [int(round(x * 10000)) for x in ms["close"][sel].tolist()]
    W = []
    for v in ms["volume"][sel].tolist():
        w = int(np.round(v))
        W.append(w if w > 0 else 1)
    N = sum((h + l + c) * w for h, l, c, w in zip(H, L, Cc, W))
    Dd = 3 * sum(W)
    q, r = divmod(N, Dd)
    if 2 * r > Dd or (2 * r == Dd and q % 2 == 1):
        q += 1
    return q / 10000


def main():
    s, e = period_args(dt.date(2016, 1, 1), None)
    D = load_daily("QQQ")
    pidx = [i for i, d in enumerate(D["date"]) if in_period(d, s, e)]
    if not pidx:
        raise SystemExit("no session in the period")
    pdates = [D["date"][i] for i in pidx]
    M = load_whole_minute_sessions("QQQ", pdates[0].year, pdates[-1].year, pdates)
    T = 13 * 60  # 12:00 Central = 13:00 New York, every day of the year
    sel = []
    not_eval = 0
    base_k = base_n = 0
    for i in pidx:
        d = D["date"][i]
        ms = M.get(d)
        if ms is None or i == 0:
            not_eval += 1
            continue
        o = session_open(ms, D["open"][i])
        cl = float(D["close"][i])
        pc = float(D["close"][i - 1])
        p = price_at(ms, T, o, cl)
        vw = vwap_at(ms, T)
        if p is None or vw is None:
            not_eval += 1
            continue
        red = r6(cl) < r6(pc)
        base_n += 1
        base_k += red
        if r6(p) < r6(vw):
            sel.append((d, p, vw, o, cl, pc))
    n = len(sel)
    k = sum(1 for x in sel if r6(x[4]) < r6(x[5]))
    k_open = sum(1 for x in sel if r6(x[4]) < r6(x[3]))
    k_13 = sum(1 for x in sel if r6(x[4]) < r6(x[1]))
    pct = lambda a, b: round(100 * a / b, 4) if b else None
    out = {
        "what": "QQQ: whole minute sessions where the price at 13:00 New York (12:00 Central) is below the session VWAP at that moment; the share that close below the previous session's close.",
        "period": [str(pdates[0]), str(pdates[-1])],
        "sessions_in_period": len(pidx),
        "sessions_meeting_conditions": n,
        "figures": {
            "below VWAP at 13:00 (n)": n,
            "closed red vs previous close (k)": k,
            "percent red": pct(k, n),
            "not evaluable (no whole minute session)": not_eval,
            "baseline: evaluable sessions red (k)": base_k,
            "baseline n": base_n,
            "baseline percent red": pct(base_k, base_n),
        },
        "alternatives": {
            "red = close below the day's open": {"figures": {"n": n, "k": k_open, "percent": pct(k_open, n)}},
            "red = close below the 13:00 New York price": {"figures": {"n": n, "k": k_13, "percent": pct(k_13, n)}},
        },
        "conventions": [
            "only whole minute sessions (2016 onward in the store) are evaluable",
            "price at 13:00 = close of the 12:59 bar; on a 13:00 early close it is the daily close",
            "VWAP at 13:00 = volume-weighted mean of (high+low+close)/3 over the bars that started before 13:00, weights = volume rounded to whole numbers (min 1), computed exactly and rounded to 4 decimals",
            "below = price < VWAP after rounding both to 6 decimals; red = daily close < previous daily close",
            "prices rounded to 4 decimals on load",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
