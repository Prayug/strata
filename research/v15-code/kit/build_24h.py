"""The around-the-clock index pack: HistData one-minute Nasdaq-100 and S&P 500 index quotes laid out by futures trade date. dev ends 2021-12-31; val (sealed) ends 2024-12-31."""
import glob, os, sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np, polars as pl
from strata.core import calendar as cal
W = Path(os.environ["V15_W"]); which = sys.argv[1]; root = W / ("dev" if which == "dev" else "sealed/val"); out = root / "ix_24h"; out.mkdir(parents=True, exist_ok=True); src = W / "ext/part2/clean"; parts = ("dev",) if which == "dev" else ("dev", "val"); T = {}
for s, f in (("NQ", "NSXUSD"), ("ES", "SPXUSD")):
    d = pl.concat([pl.read_parquet(src / p / f"{f}_1m.parquet", columns=["ts_ny", "open", "high", "low", "close"]) for p in parts]).filter(pl.col("ts_ny") >= datetime(2010, 11, 14, 18))
    d = d.with_columns((pl.col("ts_ny") + pl.duration(hours=6)).dt.date().alias("d"), ((pl.col("ts_ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ts_ny").dt.minute().cast(pl.Int32) - 1080) % 1440).alias("m")).filter(pl.col("m") < 1380).unique(["d", "m"], keep="first"); T[s] = d
end = date(2021, 12, 31) if which == "dev" else date(2024, 12, 31); days = sorted(x for x in set().union(*[set(t["d"].unique().to_list()) for t in T.values()]) if x.weekday() < 5 and x <= end); ix = {x: i for i, x in enumerate(days)}; S = len(days)
for s, d in T.items():
    d = d.filter(pl.col("d").is_in(days)); B = np.full((5, S, 1380), np.nan); r = d["d"].replace_strict(ix, return_dtype=pl.Int64).to_numpy(); m = d["m"].to_numpy()
    for j, c in enumerate(("open", "high", "low", "close")): B[j, r, m] = d[c].to_numpy()
    np.save(out / f"{s}.npy", B); T[s] = np.isfinite(B[3])
cash = np.array([cal.session_minutes(x) if cal.is_trading_day(x) else 0 for x in days]); ny, ld, tk = ZoneInfo("America/New_York"), ZoneInfo("Europe/London"), ZoneInfo("Asia/Tokyo")
col = lambda dt: int((dt.astimezone(ny).replace(tzinfo=None) - datetime(dt.astimezone(ny).year, dt.astimezone(ny).month, dt.astimezone(ny).day)).total_seconds() // 60 - 1080) % 1440
london = np.array([col(datetime(x.year, x.month, x.day, 8, tzinfo=ld)) for x in days]); tokyo = np.array([col(datetime(x.year, x.month, x.day, 9, tzinfo=tk)) for x in days])
v = dict(pl.read_parquet(glob.glob(str(W / "vault/data/market/datasets/cboe/VIX/underlying/index/1d/v1/data/**/*.parquet"), recursive=True)).select("date", "close").iter_rows())
def pv(x):
    y = x - timedelta(days=1)
    while y not in v and (x - y).days < 8: y -= timedelta(days=1)
    return v.get(y, np.nan)
def alive(t):  # an outage test that does not depend on how much the price moved: some quote in every 30 minutes of the cash session and in every 2 hours of the night
    return np.all([t[:, a:a + 30].any(1) for a in range(930, 1320, 30)], 0) & np.all([t[:, a:a + 120].any(1) for a in range(90, 930, 120)], 0)
ok = (cash == 390) & alive(T["NQ"]); ok_es = ok & alive(T["ES"])
np.savez(out / "cal.npz", dates=np.array(days, "datetime64[D]").astype(np.int64), vix_prev=np.array([pv(x) for x in days]), london=london, tokyo=tokyo, cash=cash, ok24=ok, ok_es=ok_es, trade_from=np.array("2011-01-03" if which == "dev" else "2022-01-10"))
y = np.array([x.year for x in days]); print(S, "trade dates", days[0], days[-1], "| usable", int(ok.sum()), "both", int(ok_es.sum()), {int(k): [int((ok & (y == k)).sum()), int((y == k).sum())] for k in np.unique(y)}, "| London col", dict(zip(*np.unique(london, return_counts=True))), "| Tokyo", dict(zip(*np.unique(tokyo, return_counts=True))))
