import numpy as np, polars as pl
W="@V15_WORK@"
D=lambda n: str(np.datetime64(int(n),"D"))
H=lambda h: str(np.datetime64(int(h)*3600,"s"))[:13]
b=pl.read_parquet(f"{W}/dev/btc_daily.parquet",columns=["date","open","high","low","close","volume"])
bd=b["date"].cast(pl.Int32).to_numpy().astype(int); bc=b["close"].to_numpy(); bv=b["volume"].to_numpy(); bo=b["open"].to_numpy()
print("bitstamp days",len(bd),"holes",int((np.diff(bd)!=1).sum()))
z=np.where(bv<=0)[0]; print("zero volume days",[(D(bd[i]),bc[i]) for i in z][:60],len(z))
fl=np.where((b["high"].to_numpy()==b["low"].to_numpy()))[0]; print("high=low days from 2013 on",[(D(bd[i]),bc[i],bv[i]) for i in fl if bd[i]>=15706])
same=np.where(np.diff(bc)==0)[0]+1; print("close same as day before, from 2013 on",[(D(bd[i]),bc[i],bv[i]) for i in same if bd[i]>=15706])
K={}
for s in ("BTCUSD","ETHUSD"):
    k=pl.read_parquet(f"{W}/ext/part1/clean/dev/kraken_spot_{s}_1h.parquet").with_columns((pl.col("ts").dt.epoch("s")).alias("sec"))
    sec=k["sec"].to_numpy(); assert (sec%3600==0).all(); h=sec//3600; o,c,v,n=(k[x].to_numpy() for x in ("open","close","volume","trades")); K[s]=(h,o,c,v,n)
    print("\n",s,"bad prices",int((~(o>0)|~(c>0)).sum()),"zero volume rows",int((v<=0).sum()))
    days=np.arange(np.datetime64("2014-01-01","D").astype(int) if s=="BTCUSD" else np.datetime64("2015-08-08","D").astype(int), np.datetime64("2022-01-01","D").astype(int))
    i=np.searchsorted(h,24*days,"left")-1; age=24*days-(h[i]+1)
    j=np.searchsorted(h,24*days+1,"left"); ok=j<len(h); dl=np.full(len(days),10**6); dl[ok]=h[j[ok]]-(24*days[ok]+1)
    y=days.astype("datetime64[D]").astype("datetime64[Y]").astype(int)+1970
    for yy in np.unique(y):
        m=y==yy; print(yy,"midnights",m.sum(),"age>0h",int((age[m]>0).sum()),"age>=6h",int((age[m]>=6).sum()),"age>=24h",int((age[m]>=24).sum()),"max age",int(age[m].max()),"| fill delay>0h",int((dl[m]>0).sum()),">=6h",int((dl[m]>=6).sum()),"no fill before next midnight",int((dl[m]>=23).sum()),"| median $ volume of the filled hour",round(float(np.median((v*o)[np.minimum(j[m],len(h)-1)])),0),"5th pct",round(float(np.quantile((v*o)[np.minimum(j[m],len(h)-1)],.05)),1))
    g=np.diff(h); big=np.where(g>6)[0]; big=[q for q in big if h[q]>=24*np.datetime64("2016-01-01","D").astype(int)]
    print("gaps over 5 missing hours from 2016:",[(H(h[q]),H(h[q+1]),int(g[q]-1),c[q],o[q+1]) for q in big][:80])
# which midnight does a Bitstamp close belong to?
h,o,c,v,n=K["BTCUSD"]; d=np.arange(np.datetime64("2017-01-01","D").astype(int),np.datetime64("2021-12-30","D").astype(int)); km=c[np.searchsorted(h,24*d,"left")-1]
pos={int(x):q for q,x in enumerate(bd)}
for lag in (-2,-1,0,1):
    x=np.array([bc[pos[int(t)+lag]] for t in d]); print("Bitstamp close of date d%+d against Kraken at 00:00 of d: median abs gap bp %.1f, corr of daily returns %.4f"%(lag,1e4*np.median(np.abs(x/km-1)),np.corrcoef(np.diff(np.log(x)),np.diff(np.log(km)))[0,1]))
