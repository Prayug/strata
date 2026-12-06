"""Two further counts of the stored option trades, made after the fourth check of the report.

    python stored_options_added.py <the market folder, data/market>      (run with the application's Python, from backend/)

Read-only. 1. The rows of each index of stored option trades whose contract expires more than 7 calendar days after the
session: how many, on how many sessions, between which dates, and by month. 2. How far from the previous close the
stored strikes reach, as the application's collector measures it itself (strata.collector.service.stored_universe: for
each session the reach of the lowest and the highest stored strike from the previous close, in percent, and the median
of those over the sessions), over every stored session and over the last 45 days."""
import json, sys
from pathlib import Path

import polars as pl

root = sys.argv[1]
for sym in ("SPY", "QQQ", "IWM"):
    idx = pl.read_parquet(f"{root}/datasets/alpaca/{sym}/options/trade/1m/v1/index.parquet")
    x = idx.with_columns((pl.col("expiration") - pl.col("date")).dt.total_days().alias("dte"))
    far = x.filter(pl.col("dte") > 7)
    print(f"{sym}: {x.height:,} rows on {x['date'].n_unique()} sessions; expiring more than 7 days out: {far.height:,} rows on {far['date'].n_unique()} sessions"
          + (f", {far['date'].min()} to {far['date'].max()}; by status {dict(sorted(far['status'].value_counts().iter_rows()))}" if far.height else ""))
    if far.height:
        g = far.with_columns(pl.col("date").dt.strftime("%Y-%m").alias("m")).group_by("m").agg(pl.col("date").n_unique().alias("s"), pl.len().alias("n")).sort("m")
        print("    by month (sessions, rows):", ", ".join(f"{m} ({s}, {n})" for m, s, n in g.iter_rows()))

from strata.collector.service import stored_universe
from strata.data.store import MarketStore

store = MarketStore(Path(root))
for days, word in ((100000, "every stored session"), (45, "the last 45 days")):
    u = stored_universe(store, "alpaca", days)
    print(f"the reach of the stored strikes from the previous close, median over {word}:",
          json.dumps({k: f"{v['band_pct']}%" for k, v in sorted(u["symbols"].items())}))
