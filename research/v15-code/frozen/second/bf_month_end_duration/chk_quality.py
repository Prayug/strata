import polars as pl
R="@V15_WORK@"
q=pl.read_parquet(R+"/ext/part2/clean/quality_EURUSD.parquet")
for sp in ("dev","val"):
    v=q.filter((pl.col("split")==sp)&(pl.col("session").dt.weekday()<=5)); print(sp,"weekday sessions with a row",v.height,v["session"].min(),v["session"].max())
    print("   no minute 08:00-09:29:",v.filter(pl.col("pre_0800_0929")==0).height,"under 45 of 90:",v.filter(pl.col("pre_0800_0929")<45).height,"| 18:00-02:59 under 480 of 540:",v.filter(pl.col("asia_1800_0259")<480).height,"| London part under 240 of 300:",v.filter(pl.col("london_0300_0759")<240).height,"| gap of an hour or more:",v.filter(pl.col("max_gap_1800_1600")>=60).height)
v=q.filter((pl.col("split")=="val")&(pl.col("max_gap_1800_1600")>=60)); print(v.group_by(pl.col("session").dt.strftime("%Y-%m")).agg(pl.len(),pl.col("asia_1800_0259").median(),pl.col("london_0300_0759").median(),pl.col("pre_0800_0929").median(),pl.col("rth_0930_1559").median(),pl.col("max_gap_1800_1600").median()).sort("session"))
