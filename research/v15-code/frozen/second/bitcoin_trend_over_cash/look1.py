import polars as pl
W="@V15_WORK@"
b=pl.read_parquet(f"{W}/dev/btc_daily.parquet")
print(b.schema, b.shape); print(b.head(4)); print(b.tail(4)); print(b.describe())
for s in ("BTCUSD","ETHUSD"):
    k=pl.read_parquet(f"{W}/ext/part1/clean/dev/kraken_spot_{s}_1h.parquet")
    print(s,k.schema,k.shape); print(k.head(3)); print(k.tail(3)); print(k.null_count())
    print("dup ts",k.height-k["ts"].n_unique(),"sorted",k["ts"].is_sorted())
