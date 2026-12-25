import polars as pl, datetime as dt
W="@V15_WORK@"
u=dt.timezone.utc
for s in ("BTCUSD","ETHUSD"):
    k=pl.read_parquet(f"{W}/ext/part1/clean/dev/kraken_spot_{s}_1h.parquet")
    print(s); print(k.filter((pl.col("ts")>=dt.datetime(2018,1,11,0,tzinfo=u))&(pl.col("ts")<=dt.datetime(2018,1,13,16,tzinfo=u))).to_pandas().to_string() if False else "\n".join(str(r) for r in k.filter((pl.col("ts")>=dt.datetime(2018,1,11,0,tzinfo=u))&(pl.col("ts")<=dt.datetime(2018,1,13,15,tzinfo=u))).rows()))
b=pl.read_parquet(f"{W}/dev/btc_daily.parquet").filter((pl.col("date")>=dt.date(2015,1,2))&(pl.col("date")<=dt.date(2015,1,12)))
print("\n".join(str(r[:6]) for r in b.rows()))
b=pl.read_parquet(f"{W}/dev/btc_daily.parquet").filter((pl.col("date")>=dt.date(2018,1,9))&(pl.col("date")<=dt.date(2018,1,14)))
print("\n".join(str(r[:6]) for r in b.rows()))
m=pl.scan_parquet(f"{W}/ext/part1/clean/dev/kraken_spot_BTCUSD_1m.parquet").filter((pl.col("ts")>=dt.datetime(2018,1,12,0,tzinfo=u))&(pl.col("ts")<=dt.datetime(2018,1,13,12,tzinfo=u))).collect()
print("minutes with a trade between 2018-01-12 00:00 and 01-13 12:00:",m.height); print("\n".join(str(r) for r in m.head(8).rows()))
