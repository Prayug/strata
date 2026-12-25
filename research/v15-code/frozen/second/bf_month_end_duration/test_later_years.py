"""Do both programs run on more years? Cut the development tables in two pieces in the middle of a month (nothing after 2021 is touched), join them again and compare; then run the first piece alone."""
import os, sys, shutil, numpy as np, polars as pl
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_bf_month_end_duration as B, repl_eurusd_moved_fixing as E
T=D+"/t"; shutil.rmtree(T,ignore_errors=True)
for p in ("dev","ext/part1/clean/a","ext/part1/clean/b","ext/part2/clean/a","ext/part2/clean/b"): os.makedirs(f"{T}/{p}")
cut=pl.date(2016,6,28); f="fed_h15_treasury_cmt.parquet"; h=pl.read_parquet(f"{R}/ext/part1/clean/dev/{f}")
h.filter(pl.col("date")<=cut).write_parquet(f"{T}/ext/part1/clean/a/{f}"); h.filter(pl.col("date")>cut).write_parquet(f"{T}/ext/part1/clean/b/{f}")
g="EURUSD_1m.parquet"; e=pl.scan_parquet(f"{R}/ext/part2/clean/dev/{g}").select("ts_utc","open","close")
c=pl.datetime(2016,6,28,21,0,time_zone="UTC")
e.filter(pl.col("ts_utc")<c).collect().write_parquet(f"{T}/ext/part2/clean/a/{g}"); e.filter(pl.col("ts_utc")>=c).collect().write_parquet(f"{T}/ext/part2/clean/b/{g}")
def same(a,b,n=None):
    n=n or len(a["dates"]); return all(np.array_equal(a[k][:n],b[k][:n],equal_nan=True) if a[k].dtype.kind=="f" else (a[k][:n]==b[k][:n]).all() for k in ("dates","net","traded"))
for nm,m in (("bond",B),("euro",E)):
    full=m.run(R+"/dev"); j=m.run(T+"/dev",("a","b")); one=m.run(T+"/dev",("a",)); n=len(one["dates"])
    print(nm,"joined equals whole:",same(j,full),"bench max diff",np.nanmax(np.abs(j["bench"]-full["bench"])),"| first piece ends",one["dates"][-1],"trades",len(one["trades"]),"of",len(full["trades"]),"skipped",one.get("skipped"))
    k=(full["dates"][:n]<np.datetime64("2016-06-01")); print("   first piece alone, same net until 2016-05-31:",np.array_equal(one["net"][k],full["net"][:n][k],equal_nan=True),"last trade",one["trades"][-1])
shutil.rmtree(T)
