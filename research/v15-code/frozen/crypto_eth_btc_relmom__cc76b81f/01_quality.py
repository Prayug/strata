"""Data quality only: does the daily file's day end at 00:00 UTC, how thin are the early years, bad prints. Prices are compared between sources at the same moment, no strategy return is computed."""
import v15kit as K, polars as pl, numpy as np
d = pl.read_parquet(K.ROOT/"btc_daily.parquet").sort("date")
y = d.with_columns(pl.col("date").dt.year().alias("y"))
print(y.group_by("y").agg(pl.len().alias("days"), pl.col("volume").median().alias("med_vol_btc"), pl.col("volume").min().alias("min_vol"), (pl.col("high")==pl.col("low")).sum().alias("one_print_days"), pl.col("close").null_count().alias("null")).sort("y"))
o, c, h, l = (d[k].to_numpy() for k in ("open","close","high","low"))
print("open equals previous close:", np.mean(np.abs(o[1:]/c[:-1]-1) < 1e-9), "median gap bp", np.median(np.abs(o[1:]/c[:-1]-1))*1e4)
print("calendar gaps:", int((np.diff(d["date"].to_numpy().astype("datetime64[D]").astype(int))!=1).sum()))
print("days with high/low > 1.5:", int((h/l>1.5).sum()), d.filter(pl.col("high")/pl.col("low")>1.5).select("date","open","high","low","close","volume").head(30))
k = K.ext("part1/kraken_spot_BTCUSD_1h").sort("ts").with_columns(pl.col("ts").dt.date().alias("date"), pl.col("ts").dt.hour().alias("hr"))
# which kraken hour's close is nearest to the daily close: tells the daily file's cut-off
best = {}
dd = d.select("date", pl.col("close").alias("dc"))
for hr in (0, 1, 4, 5, 12, 16, 20, 21, 22, 23):
    j = k.filter(pl.col("hr")==hr).select("date", pl.col("close").alias("kc")).join(dd, on="date").filter(pl.col("date")>=pl.date(2017,1,1)); a = np.abs(j["kc"].to_numpy()/j["dc"].to_numpy()-1); best[hr] = round(float(np.median(a))*1e4, 2)
print("median |kraken close of hour h / daily close - 1| in bp, 2017 on:", best)
j = k.group_by("date").agg(pl.col("close").last().alias("kc"), pl.len().alias("bars")).join(dd, on="date").sort("date").with_columns((pl.col("kc")/pl.col("dc")-1).alias("gap"), pl.col("date").dt.year().alias("y"))
print(j.group_by("y").agg((pl.col("gap").median()*1e4).alias("median_gap_bp"), (pl.col("gap").abs().median()*1e4).alias("median_abs_gap_bp"), (pl.col("gap").abs().quantile(.99)*1e4).alias("p99_abs"), (pl.col("gap").abs().max()*1e4).alias("max_abs")).sort("y"))
for s in ("BTCUSD","ETHUSD"):
    x = K.ext(f"part1/kraken_spot_{s}_1h").sort("ts"); r = (x["high"]/x["low"]).to_numpy(); t = x["ts"].dt.strftime("%F %H").to_numpy(); i = np.flatnonzero(r > 1.35); print(s, "hours with high/low above 1.35:", [(t[a], round(float(r[a]),2), float(x["volume"][int(a)])) for a in i][:25])
    ts = x["ts"].dt.epoch("s").to_numpy(); g = np.diff(ts)/3600; b = np.flatnonzero((g > 6) & (ts[1:] > 1451606400)); print(s, "holes longer than 6 hours from 2016:", [(t[a], int(g[a])) for a in b][:40])
