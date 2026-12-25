"""Second, separate implementation of family eurusd_moved_fixing (written from the rule in words and the raw tables only).

Rule: every weekday sell EURUSD at 02:00 New York, buy it back at the minute of the fixing in force: 14:15 Frankfurt to 30 June 2016, 14:00 Frankfurt from 1 July 2016.
Clock: both times are turned into UTC with the public time-zone rules of New York and Frankfurt for that very day (so the exit is 09:15 or 09:00 New York in the weeks when only
one side has summer time). Fill: the first bid of the first minute that has a quote, at the asked time or up to 15 minutes after it; never an earlier quote. No quote = missing day (NaN).
Result: one unit of notional short, 1 - exit/entry, less 0.6 bp a side. Nothing overnight.
Benchmark: EURUSD held around the clock (17:00 to 17:00 New York, weekday to weekday, week-end in Monday) at the rule's average exposure = - (minutes held) / 1440, averaged over all trades.
All returns in basis points of notional."""
import os, datetime as dt
from zoneinfo import ZoneInfo
import numpy as np, polars as pl

SPEC = {"pair": "EURUSD", "legs": [["ny0200", "fix0", -1]], "lag": 0, "cost_side": 0.6}
MOVE = dt.date(2016, 7, 1)
TOL = 15
NY, FRA, UTC = ZoneInfo("America/New_York"), ZoneInfo("Europe/Berlin"), dt.timezone.utc
EXT_FALLBACK = "@V15_WORK@/ext"

def ext_dir(root):
    for p in (os.path.join(root, "ext"), os.path.join(os.path.dirname(os.path.abspath(root)), "ext"), EXT_FALLBACK):
        if os.path.isdir(p): return p
    raise FileNotFoundError("outside tables not found")

def load_minutes(root, splits):
    parts = [pl.read_parquet(f"{ext_dir(root)}/part2/clean/{s}/EURUSD_1m.parquet", columns=["ts_utc", "open", "close"]) for s in splits]
    t = pl.concat(parts).filter(pl.col("open").is_finite() & (pl.col("open") > 0)).unique("ts_utc").sort("ts_utc")
    return t["ts_utc"].dt.epoch("s").to_numpy() // 60, t["open"].to_numpy(), t["close"].to_numpy()

def utc_minute(day, hh, mm, tz):
    return int(dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz).astimezone(UTC).timestamp()) // 60

def run(root, ext_splits=("dev",)):
    ts, op, cl = load_minutes(root, ext_splits)
    d0 = dt.datetime.fromtimestamp(int(ts[0]) * 60, UTC).astimezone(NY).date(); d1 = dt.datetime.fromtimestamp(int(ts[-1]) * 60, UTC).astimezone(NY).date()
    days = [d0 + dt.timedelta(k) for k in range((d1 - d0).days + 1)]; days = [x for x in days if x.weekday() < 5]
    t_in = np.array([utc_minute(x, 2, 0, NY) for x in days]); t_out = np.array([utc_minute(x, 14, 15 if x < MOVE else 0, FRA) for x in days]); t_17 = np.array([utc_minute(x, 17, 0, NY) for x in days])
    def fill(t):
        i = np.searchsorted(ts, t); ok = i < ts.size; ii = np.minimum(i, ts.size - 1); ok &= ts[ii] - t <= TOL
        return np.where(ok, op[ii], np.nan), np.where(ok, ts[ii] - t, -1), ok
    p_in, late_in, ok_in = fill(t_in); p_out, late_out, ok_out = fill(t_out)
    ok = ok_in & ok_out
    side = SPEC["legs"][0][2]
    gross = side * (p_out / p_in - 1.0) * 1e4
    net = np.where(ok, gross - 2 * SPEC["cost_side"], np.nan)
    held = t_out - t_in
    exposure = side * float(held[ok].mean()) / 1440.0
    k = np.searchsorted(ts, t_17) - 1                                          # last bar that began before 17:00 New York
    fresh = (k >= 0) & (t_17 - ts[np.maximum(k, 0)] <= 24 * 60)
    mark = np.where(fresh, cl[np.maximum(k, 0)], np.nan)
    bench = np.full(len(days), np.nan); last = np.nan
    for q in range(len(days)):
        if np.isnan(mark[q]): continue
        if not np.isnan(last): bench[q] = exposure * (mark[q] / last - 1.0) * 1e4
        last = mark[q]
    trades = [{"date": str(days[q]), "p_in": float(p_in[q]), "p_out": float(p_out[q]), "late_in": int(late_in[q]), "late_out": int(late_out[q]), "minutes": int(held[q]), "gross": float(gross[q]), "net": float(net[q])}
              for q in np.flatnonzero(ok)]
    missing = [(str(days[q]), "no entry quote" * (not ok_in[q]) + " / " * (not ok_in[q] and not ok_out[q]) + "no exit quote" * (not ok_out[q])) for q in np.flatnonzero(~ok)]
    return {"dates": np.array(days, dtype="datetime64[D]"), "net": net, "bench": bench, "traded": ok, "trades": trades, "missing": missing, "exposure": exposure, "gross": np.where(ok, gross, np.nan)}
