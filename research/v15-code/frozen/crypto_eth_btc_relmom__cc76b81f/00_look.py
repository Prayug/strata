"""Data structure only: rows, dates, holes. No returns are computed here."""
import v15kit as K, polars as pl, numpy as np, json
from pathlib import Path
d = pl.read_parquet(K.ROOT/"btc_daily.parquet"); print("btc_daily", d.shape, d.columns, d.dtypes); print(d.head(3)); print(d.tail(3))
for n in ("kraken_spot_BTCUSD_1h","kraken_spot_ETHUSD_1h","binance_spot_BTCUSDT_1h","binance_spot_ETHUSDT_1h"):
    x = K.ext("part1/"+n).sort("ts"); print(n, x.shape, dict(zip(x.columns, x.dtypes)), x["ts"].min(), x["ts"].max())
    y = x.with_columns(pl.col("ts").dt.year().alias("y"), pl.col("ts").dt.date().alias("d"), pl.col("ts").dt.hour().alias("h"))
    g = y.group_by("y").agg(pl.len().alias("bars"), pl.col("d").n_unique().alias("days"), (pl.col("h")==1).sum().alias("h01"), (pl.col("h")==23).sum().alias("h23"), (pl.col("h")==0).sum().alias("h00"), pl.col("volume").sum().alias("vol")).sort("y"); print(g)
fam = [(r["team"], r["family"], r["asset"]) for r in K.rows("prereg.jsonl")]
print(len(fam), "families registered so far")
for f in fam: print(f)
