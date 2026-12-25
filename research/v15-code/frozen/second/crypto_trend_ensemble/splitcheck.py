"""The same dev rows laid out as two split folders must give the same records; a window inside the table must keep its last day."""
import sys, os; sys.path.insert(0,"@V15_WORK@/work/repl-I")
import numpy as np, polars as pl, datetime as dt, repl_crypto_trend_ensemble as T, repl_crypto_eth_btc_relmom as E
W="@V15_WORK@"; ROOT=W+"/dev"; MY=W+"/work/repl-I/"; c=dt.datetime(2020,1,1,tzinfo=dt.timezone.utc)
for s in ("a","b"): os.makedirs(MY+f"fake/part1/clean/{s}",exist_ok=True)
for n in ("kraken_spot_BTCUSD_1h","kraken_spot_ETHUSD_1h"):
    f=pl.read_parquet(f"{W}/ext/part1/clean/dev/{n}.parquet"); f.filter(pl.col("ts")<c).write_parquet(MY+f"fake/part1/clean/a/{n}.parquet"); f.filter(pl.col("ts")>=c).write_parquet(MY+f"fake/part1/clean/b/{n}.parquet")
for mod,old in ((T,"before_T.npz"),(E,"before_E.npz")):
    x=mod.run(ROOT); z=np.load(MY+old); print(mod.__name__,"unchanged by the last edit:",all(np.array_equal(x[k],z[k],equal_nan=True) for k in ("dates","net","bench")),"records",len(x["dates"]))
    keep=mod.EXT; mod.EXT=MY+"fake"; y=mod.run(ROOT,("a","b")); mod.EXT=keep; print("  two split folders identical:",all(np.array_equal(x[k],y[k]) for k in ("dates","net","bench","traded")),"trades",len(x["trades"])==len(y["trades"]))
    v=mod.run(ROOT,first=18262,last=18627); m=(x["dates"]>=18262)&(x["dates"]<=18627); print("  window 2020 alone:",len(v["dates"]),"records of 366, last",np.datetime64(int(v["dates"][-1]),"D"),"largest gap to the running record",np.abs(v["net"]-x["net"][m]).max().round(3),"after day one",np.abs(v["net"]-x["net"][m])[1:].max().round(6),"bench weight",round(float((v["weight"] if "weight" in v else v["size"]).mean()),4))
