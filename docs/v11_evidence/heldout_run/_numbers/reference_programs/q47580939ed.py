"""Reference: QQQ 2018-2024, price at 9:45 more than 0.5% above the open and price at 11:00 below the session VWAP:
share of those days that close below the open. Reads only the stored price files."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
DEFAULT_START, DEFAULT_END = dt.date(2018, 1, 1), dt.date(2024, 12, 31)


def r6(x):
    return float(np.round(x, 6))


def early_closes(y0, y1):
    """NYSE 13:00 closes: day after Thanksgiving; July 3 and Dec 24 when on Mon-Thu (checked against the minute files)."""
    out = set()
    for y in range(y0, y1 + 1):
        thu = [dt.date(y, 11, d) for d in range(1, 31) if dt.date(y, 11, d).weekday() == 3][3]
        out.add(thu + dt.timedelta(1))
        for d in (dt.date(y, 7, 3), dt.date(y, 12, 24)):
            if d.weekday() <= 3:
                out.add(d)
    return out


def read_daily(sym):
    df = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    df = df.filter(pl.col("close").is_not_null()).sort("date")
    return df.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def read_minutes(sym, years, dates):
    frames = []
    for y in years:
        try:
            frames.append(pl.read_parquet(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/{y}.parquet"))
        except FileNotFoundError:
            pass
    if not frames:
        return {}
    m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(
        pl.col("ny").dt.date().alias("d"),
        (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
        pl.col("volume").fill_null(0.0),
        *[pl.col(c).round(4) for c in ("open", "high", "low", "close")],
    )
    m = m.filter(pl.col("d").is_in(list(dates)))
    E = early_closes(min(years), max(years))
    m = m.with_columns(pl.when(pl.col("d").is_in(list(E))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    out = {}
    for (d,), g in m.group_by(["d"]):
        mins = g["m"].to_list()
        C = g["C"][0]
        if mins[0] <= 585 and mins[-1] + 1 >= C - 15:
            out[d] = g
    return out


def price_at(g, T):
    s = g.filter(pl.col("m") < T)
    return None if s.height == 0 else float(s["close"][-1])


def vwap_at(g, T):
    s = g.filter(pl.col("m") < T)
    if s.height == 0:
        return None
    N = 0
    Dn = 0
    for h, l, c, v in zip(s["high"].to_list(), s["low"].to_list(), s["close"].to_list(), s["volume"].to_list()):
        w = int(np.round(v))
        if w <= 0:
            w = 1
        H, L, Cc = int(round(h * 10000)), int(round(l * 10000)), int(round(c * 10000))
        N += (H + L + Cc) * w
        Dn += 3 * w
    q, r = divmod(N, Dn)
    if 2 * r > Dn or (2 * r == Dn and q % 2 == 1):
        q += 1
    return q / 10000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else DEFAULT_START
    end = dt.date.fromisoformat(a.end) if a.end else DEFAULT_END
    D = read_daily(SYM)
    P = D.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    dates = P["date"].to_list()
    years = list(range(dates[0].year, dates[-1].year + 1)) if dates else []
    M = read_minutes(SYM, years, dates) if dates else {}
    sel, hits, misses, notev = [], [], [], 0
    base_k = base_n = 0
    c1t = c2t = 0
    for d, close in zip(dates, P["close"].to_list()):
        g = M.get(d)
        if g is None:
            notev += 1
            continue
        op = float(g["open"][0])
        p945 = price_at(g, 585)
        p1100 = price_at(g, 660)
        vw = vwap_at(g, 660)
        down = r6(close) < r6(op)
        base_n += 1
        base_k += down
        ch = (p945 / op - 1) * 100
        c1 = r6(ch) > 0.5
        c2 = r6(p1100) < r6(vw)
        c1t += c1
        c2t += c1 and c2
        if c1 and c2:
            sel.append(d)
            (hits if down else misses).append(str(d))
    k, n = len(hits), len(hits) + len(misses)
    print(json.dumps({
        "what": "QQQ sessions where the price at 09:45 ET (close of the 09:44 bar) is more than 0.5% above the session open (first bar's open) and the price at 11:00 ET (close of the 10:59 bar) is below the session VWAP at 11:00 (bars 09:30-10:59); percent of those sessions that close (daily close) below the open.",
        "period": [str(dates[0]), str(dates[-1])] if dates else [None, None],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": len(sel),
        "figures": {
            "days_close_below_open": k,
            "days_meeting_conditions": n,
            "percent_close_below_open": round(100 * k / n, 4) if n else None,
            "days_first_condition_true": c1t,
            "sessions_with_minute_bars": base_n,
            "baseline_percent_close_below_open_all_minute_sessions": round(100 * base_k / base_n, 4) if base_n else None,
            "baseline_k": base_k,
        },
        "alternatives": {},
        "conventions": [
            "only whole minute sessions (first bar by 09:45, last bar within 15 minutes of the close) are evaluable; others not evaluable (" + str(notev) + ")",
            "price at 09:45 = close of the last bar starting before 09:45; price at 11:00 = close of the last bar starting before 11:00",
            "open = first one-minute bar's open; close = daily record close; prices rounded to 4 decimals, comparisons at 6",
            "VWAP from 09:30 over bars starting before 11:00, typical price (H+L+C)/3, weights = volume rounded (min 1), exact integer arithmetic",
            "'more than 0.5%' strict (>), 'under VWAP' strict (<), 'closes below the open' strict (<)",
            "default period 2018-01-01 to 2024-12-31, both years included",
        ],
        "hits_sample": hits[:5],
    }))


if __name__ == "__main__":
    main()
