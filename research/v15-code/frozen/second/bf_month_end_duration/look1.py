import polars as pl
R="@V15_WORK@"
h=pl.read_parquet(R+"/ext/part1/clean/dev/fed_h15_treasury_cmt.parquet")
print(h.schema); print(h.head(3)); print(h.tail(5))
x=h.filter(pl.col("date")>=pl.date(1982,1,4))
print(h["date"].n_unique(), h.height, h["date"].is_sorted())
print(h.select([pl.col(c).is_null().sum() for c in ["m1","m3","m6","y2","y5","y7","y10","y20","y30"]]))
print(h.filter(pl.col("m3").is_not_null())["date"].min(), h.filter(pl.col("y10").is_not_null())["date"].min())
print(h.filter((pl.col("m3").is_null())&(pl.col("date")>=pl.date(1982,1,4))).select("date","m3","y10"))
print(h.group_by(pl.col("date").dt.year().alias("y")).agg(pl.len(), pl.col("y10").is_null().sum().alias("null10")).sort("y").tail(35).to_dict(as_series=False))
e=pl.scan_parquet(R+"/ext/part2/clean/dev/EURUSD_1m.parquet")
print(e.collect_schema()); print(e.head(3).collect()); print(e.tail(3).collect())
d=pl.scan_parquet(R+"/dev/us_daily.parquet")
print(d.collect_schema()); print(d.group_by("symbol").agg(pl.len(),pl.col("date").min().alias("a"),pl.col("date").max().alias("b")).collect())
