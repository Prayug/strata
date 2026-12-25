import polars as pl
R="@V15_WORK@/ext/part2/clean"
f=R+"/dev/USDJPY_1m.parquet"
print(pl.read_parquet_schema(f))
d=pl.scan_parquet(f)
print(d.select(pl.len(),pl.col("ts_utc").min().alias("a"),pl.col("ts_utc").max().alias("b"),pl.col("ts_utc").is_sorted().alias("s")  if False else pl.col("ts_utc").n_unique().alias("nu")).collect())
print(d.head(3).collect()); print(d.tail(3).collect())
q=pl.scan_parquet(R+"/quality_USDJPY.parquet")
print(pl.read_parquet_schema(R+"/quality_USDJPY.parquet"))
print(q.head(5).collect())
