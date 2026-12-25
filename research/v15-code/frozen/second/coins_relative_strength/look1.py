import polars as pl, sys
B="@V15_WORK@"
d=pl.read_parquet(B+"/ext/part8/clean/dev/cm_daily.parquet")
print(d.schema); print(d.head(3)); print(d.tail(3))
print(d.null_count())
g=d.group_by("asset").agg(pl.col("date").min().alias("a"),pl.col("date").max().alias("b"),pl.len().alias("n"),
   pl.col("price").null_count().alias("pnull"),pl.col("cap").null_count().alias("cnull"),(pl.col("cap")==0).sum().alias("c0"),
   pl.col("price").last().alias("plast"),pl.col("cap").max().alias("cmax"),pl.col("cap").last().alias("clast")).sort("asset")
with pl.Config(tbl_rows=300,tbl_width_chars=200): print(g)
print(d.group_by("asset","date").len().filter(pl.col("len")>1))
e=pl.read_parquet(B+"/ext/part1/clean/dev/nyfed_effr.parquet"); print(e.schema); print(e.tail(5)); print(e.filter(pl.col("date")>=pl.date(2015,12,28)).head(8)); print(e.null_count())
