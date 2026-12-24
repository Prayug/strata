"""An invented market to try Strata out with, on a Mac that holds no prices yet. Never market facts.

    backend/.venv/bin/python scripts/made_up_market.py "FOLDER" [--start 2023-01-03] [--end 2026-12-04] [--opt-from 2025-01-02] [--no-options] [--no-futures]

It makes a library of its own in FOLDER, which must be new or empty: SPY and QQQ by the minute (two random walks that move together, busier at the open and
the close, with real early closes and five days of QQQ left out), recorded trades of same-day SPY options (sparse, around a model price) and NQ and ES by the
minute for the quarter to 11 December 2026. The same command makes the same market. The file MADE-UP MARKET.txt marks the library: every page of Strata,
every table and every answer to an assistant then says that its prices are invented (strata.core.madeup). Open it with Choose Data Folder... in the menu.

SPY and QQQ drift upwards and nothing else in it is a pattern: a rule that does better than that here was lucky."""
from __future__ import annotations

import argparse
import math
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

ap = argparse.ArgumentParser(description="Make a library with an invented market, to try Strata out with.")
ap.add_argument("root")
ap.add_argument("--start", default="2023-01-03")
ap.add_argument("--end", default="2026-12-04")
ap.add_argument("--opt-from", default="2025-01-02")
ap.add_argument("--no-futures", action="store_true")
ap.add_argument("--no-options", action="store_true")
a = ap.parse_args()
root = Path(a.root).expanduser().resolve()
if root.exists() and any(p.name != ".DS_Store" for p in root.iterdir()):
    sys.exit(f"{root} is not empty. An invented market gets a folder of its own, so that it is never mixed with real prices.")
root.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from strata.config import override_settings
override_settings(data_dir=root)
from strata.api import db
db.init_db()
from strata.api.settings import set_setting
from strata.core import calendar as cal
from strata.core import madeup
from strata.data.providers import sources as SRC
from strata.data.store import MarketStore, SymbolMeta, minutes_to_daily

(root / madeup.NAME).write_text("Every price in this folder was invented by scripts/made_up_market.py to try Strata out. It is not market history.\n"
                                "Strata says so on every page as long as this file is here.\n")   # first: a library that is half made is marked too
NY = ZoneInfo("America/New_York")
st = MarketStore(root / "market")
start, end = date.fromisoformat(a.start), date.fromisoformat(a.end)
days = cal.trading_days(start, end)
QQQ_MISSING = {d for d in days if d in {date(2024, 7, 8), date(2025, 2, 11), date(2025, 9, 3), date(2026, 3, 17), date(2026, 8, 21)}}


def ushape(n):
    x = np.linspace(0, 1, n)
    u = 0.75 + 1.1 * np.exp(-x * 14) + 0.55 * np.exp(-(1 - x) * 9)
    return u / math.sqrt((u ** 2).mean())


rng = np.random.default_rng(20261224)
state = {"SPY": 380.0, "QQQ": 265.0}
vol = 0.0095
frames = {"SPY": [], "QQQ": []}
opens: dict[date, tuple[np.ndarray, int]] = {}
for d in days:
    n = cal.session_minutes(d)
    vol = float(np.clip(vol * math.exp(0.18 * rng.standard_normal()) * (0.0095 / vol) ** 0.06, 0.0045, 0.035))
    if d == date(2025, 4, 9):
        vol_d = 0.055
    else:
        vol_d = vol
    common_gap, common = rng.standard_normal(), rng.standard_normal(n)
    o_ts = int(cal.session_bounds(d)[0].timestamp())
    for sym, beta, own, drift in (("SPY", 1.0, 0.28, 0.00055), ("QQQ", 1.25, 0.45, 0.0008)):
        g = drift * 0.6 + vol_d * 0.45 * (beta * common_gap * 0.95 + own * rng.standard_normal())
        o = state[sym] * math.exp(g)
        u = ushape(n)
        steps = vol_d * 0.86 / math.sqrt(n) * u * (beta * common * 0.93 + own * rng.standard_normal(n)) + drift * 0.4 / n
        if d == date(2025, 4, 9):
            k = int(n * 0.55)
            steps[k:k + 12] += 0.006 * beta
        path = o * np.exp(np.cumsum(steps))
        op = np.concatenate([[o], path[:-1]])
        wig = vol_d * 0.5 / math.sqrt(n) * u * path
        hi = np.maximum(op, path) + np.abs(rng.standard_normal(n)) * wig * 0.6
        lo = np.minimum(op, path) - np.abs(rng.standard_normal(n)) * wig * 0.6
        v = (rng.gamma(3.0, 1.0, n) * u * (90000 if sym == "SPY" else 60000)).round()
        op, hi, lo, cl = (np.round(x, 2) for x in (op, hi, lo, path))
        hi, lo = np.maximum.reduce([hi, op, cl]), np.minimum.reduce([lo, op, cl])
        state[sym] = float(cl[-1])
        if sym == "QQQ" and d in QQQ_MISSING:
            continue
        frames[sym].append(pl.DataFrame({"ts": o_ts + 60 * np.arange(n), "open": op, "high": hi, "low": lo, "close": cl, "volume": v}))
        if sym == "SPY":
            opens[d] = (cl, o_ts)
for sym, fr in frames.items():
    df = pl.concat(fr).with_columns(pl.from_epoch("ts", time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC")))
    st.upsert_symbol(SymbolMeta(symbol=sym, kind="etf", multiplier=100.0))
    st.write_minutes(sym, df, provider="import", source="invented")
    st.write_daily(sym, minutes_to_daily(df), provider="import", source="invented")
    print(sym, df.height, "bars", len(fr), "sessions", flush=True)

if not a.no_options:
    from scipy.special import ndtr
    odays = [d for d in days if d >= date.fromisoformat(a.opt_from)]
    rows_all, index = [], []
    total = 0
    for i, d in enumerate(odays):
        cl, o_ts = opens[d]
        n = len(cl)
        atm = round(float(cl[4]))
        ks = np.arange(atm - 14, atm + 15, dtype=float)
        if d == date(2024, 3, 1) or d == date(2025, 6, 13):   # a ladder mixing $0.50 and $1 rungs near the money
            ks = np.sort(np.concatenate([ks, np.arange(atm - 2, atm + 2, dtype=float) + 0.5]))
        if d == date(2025, 3, 31):  # a hole in the stored ladder around the money
            ks = np.array([k for k in ks if k not in (float(atm), float(atm - 1))])
        sig = 0.15 * (0.7 + 0.6 * rng.random())
        t_left = (n - np.arange(n)) / 390 / 252
        for r in ("C", "P"):
            for k in ks:
                dist = abs(k - cl) / cl
                p_print = np.clip(0.95 * np.exp(-(dist / 0.006) ** 1.3) + 0.02, 0, 0.97)
                m = np.nonzero(rng.random(n) < p_print)[0]
                occ = SRC.occ_symbol("SPY", d, r, float(k))
                index.append({"date": d, "occ": occ, "expiration": d, "strike": float(k), "right": r, "bars": int(len(m)), "status": "ok" if len(m) else "empty", "pages": 1})
                if not len(m):
                    continue
                s, t = cl[m], t_left[m]
                sd = sig * np.sqrt(t)
                d1 = (np.log(s / k) + 0.5 * sd ** 2) / sd
                c = s * ndtr(d1) - k * ndtr(d1 - sd)
                px = c if r == "C" else c - s + k
                noise = 1 + 0.012 * rng.standard_normal(len(m))
                close = np.maximum(0.01, np.round(px * noise, 2))
                open_ = np.maximum(0.01, np.round(px * (1 + 0.012 * rng.standard_normal(len(m))), 2))
                hi = np.maximum(open_, close) + np.round(np.abs(rng.standard_normal(len(m))) * 0.01 * px, 2)
                lo = np.maximum(0.01, np.minimum(open_, close) - np.round(np.abs(rng.standard_normal(len(m))) * 0.01 * px, 2))
                rows_all.append(pl.DataFrame({"ts": o_ts + 60 * m, "occ": [occ] * len(m), "expiration": [d] * len(m), "strike": np.full(len(m), k), "right": [r] * len(m),
                                              "open": open_, "high": np.round(hi, 2), "low": np.round(lo, 2), "close": close, "volume": np.maximum(1, rng.gamma(1.2, 40, len(m)).round())}))
        if (i + 1) % 60 == 0 or i == len(odays) - 1:
            df = pl.concat(rows_all).with_columns(pl.from_epoch("ts", time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC")))
            total += df.height
            st.write_option_bars("SPY", "import", df, index, source="invented")
            rows_all, index = [], []
            print("options", i + 1, "of", len(odays), total, "rows", flush=True)

# ---- NQ and ES by the minute, 2026-09-10 to 2026-12-11, each day from 18:00 to 17:00 New York
frng = np.random.default_rng(777)
f_start, f_end = date(2026, 9, 10), date(2026, 12, 11)
HALT_1300 = {date(2026, 11, 26)}          # Thanksgiving: trading halts at 13:00 New York
HALT_1315 = {date(2026, 11, 27)}          # the Friday after: closes 13:15
px = {"NQ": 25100.0, "ES": 6890.0}
tick = 0.25
fr = {"NQ": [], "ES": []}
d = f_start
while d <= f_end:
    if d.weekday() < 5:
        prev = d - timedelta(days=1)
        t0 = datetime.combine(prev, time(18, 0), NY)
        close_t = time(13, 0) if d in HALT_1300 else time(13, 15) if d in HALT_1315 else time(17, 0)
        t1 = datetime.combine(d, close_t, NY)
        n = int((t1 - t0).total_seconds() // 60)
        mins = np.arange(n)
        ts = int(t0.timestamp()) + 60 * mins
        hour = ((mins / 60.0) + 18) % 24
        act = 0.35 + 0.55 * np.exp(-((hour - 3.5) / 1.6) ** 2) + 1.9 * np.exp(-((hour - 9.75) / 0.9) ** 2) + 1.0 * np.exp(-((hour - 12.5) / 2.6) ** 2) + 0.9 * np.exp(-((hour - 15.6) / 0.6) ** 2)
        dv = 0.008 * math.exp(0.3 * frng.standard_normal())
        common = frng.standard_normal(n)
        for sym, beta, own in (("NQ", 1.3, 0.4), ("ES", 1.0, 0.25)):
            s = dv / math.sqrt((act ** 2).sum()) * act * (beta * common * 0.95 + own * frng.standard_normal(n))
            path = px[sym] * np.exp(np.cumsum(s))
            op = np.concatenate([[px[sym] * math.exp(0.0002 * frng.standard_normal())], path[:-1]])
            wig = np.abs(np.diff(np.concatenate([[px[sym]], path]))) + path * dv / math.sqrt((act ** 2).sum()) * act * 0.4
            hi = np.maximum(op, path) + np.abs(frng.standard_normal(n)) * wig * 0.4
            lo = np.minimum(op, path) - np.abs(frng.standard_normal(n)) * wig * 0.4
            o_, h_, l_, c_ = (np.round(x / tick) * tick for x in (op, hi, lo, path))
            h_, l_ = np.maximum.reduce([h_, o_, c_]), np.minimum.reduce([l_, o_, c_])
            keep = frng.random(n) > np.where(act < 0.45, 0.02, 0.0005)   # quiet minutes sometimes do not print
            fr[sym].append(pl.DataFrame({"ts": ts[keep], "open": o_[keep], "high": h_[keep], "low": l_[keep], "close": c_[keep], "volume": (frng.gamma(2.0, 1.0, n) * act * 700).round()[keep]}))
            px[sym] = float(c_[-1])
    d += timedelta(days=1)
if not a.no_futures:
    import tempfile

    from strata.futures import importers
    from strata.futures.store import FuturesStore
    with tempfile.TemporaryDirectory() as tmp:
        for sym, parts in fr.items():
            f = Path(tmp) / f"{sym}Z2026.parquet"
            pl.concat(parts).with_columns(pl.from_epoch("ts", time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC"))).write_parquet(f)
            got = importers.import_file(FuturesStore(st), str(f), sym, "contract", res="1m", contract=f"{sym}Z2026", tz="UTC", name=f"invented {sym}.parquet")
            print(sym, got["bars"], "bars", len(parts), "trading days", flush=True)
set_setting("ui.timezone_confirmed", True)
print("made", root)
