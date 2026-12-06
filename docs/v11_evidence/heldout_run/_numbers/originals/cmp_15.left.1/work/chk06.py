import glob, polars as pl
DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
d = pl.read_parquet(f"{DATA}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
v = pl.concat([pl.read_parquet(p).select(["date","close"]) for p in glob.glob(f"{DATA}/cboe/VIX/underlying/*/1d/v1/data/daily.parquet")]).unique("date").rename({"close":"vix"})
d = d.with_columns(pl.col("date").cast(pl.Date)).join(v.with_columns(pl.col("date").cast(pl.Date)), on="date", how="left").sort("date")
d = d.with_columns([(pl.col("open").round(4)/pl.col("close").round(4).shift(1)*100-100).alias("gap"), pl.col("vix").shift(1).alias("pv")])
print(d.filter((pl.col("pv")>25) & (pl.col("gap")<=-0.99) & (pl.col("gap")>=-1.01)).select(["date","open","close","gap","pv"]))
