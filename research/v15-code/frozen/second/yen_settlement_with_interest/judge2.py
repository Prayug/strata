import importlib.util, numpy as np, polars as pl
H="@V15_WORK@/work/repl-O/"; S="@V15_WORK@"
s=importlib.util.spec_from_file_location("r",H+"repl_yen_tokyo_fix.py"); r=importlib.util.module_from_spec(s); s.loader.exec_module(r)
_run=r.run; r.run=lambda *a,**k:(lambda q:{**q,"dates":q["dates"].astype("datetime64[D]")})(_run(*a,**k))
R=S+"/dev"; T=lambda x: x.mean()/x.std(ddof=1)*len(x)**.5
t,px=r._table(R,("dev",)); r._table=lambda *a,**k:(t,px)
print("== late fills by era, first form net")
for a,b in ((0,0),(1,1),(2,2),(0,1),(0,5),(5,5)):
    u=r.run(R,shift_in=a,shift_out=b); z=u["net"][u["traded"]]; y=u["dates"][u["traded"]].astype("datetime64[Y]").astype(int)+1970
    print(a,b,[(f"{c}-{d}",round(float(z[(y>=c)&(y<=d)].mean()),2),round(float(T(z[(y>=c)&(y<=d)])),2)) for c,d in ((2010,2013),(2014,2017),(2018,2021))])
q=r.run(R); m=q["traded"]; x=q["net"][m]; dd=q["dates"][m]; yr=dd.astype("datetime64[Y]").astype(int)+1970
# excess over the other days of the same year by era
e=x-q["bench"][m]; print("== excess over same-year other days (net minus their gross):",[(c,d,round(float(e[(yr>=c)&(yr<=d)].mean()),2),round(float(T(e[(yr>=c)&(yr<=d)])),2)) for c,d in ((2010,2013),(2014,2017),(2018,2021),(2010,2021))])
print("without 2011-03-18 and 2016-12-15: %.2f t %.2f"%((lambda z:(z.mean(),T(z)))(np.sort(x)[:-2])))
print("quarters positive:",(lambda k:(int(sum(x[k==c].sum()>0 for c in np.unique(k))),len(np.unique(k))))((dd.astype("datetime64[M]").astype(int)//3)))
c=np.cumsum(x); print("deepest fall of the running sum: %.0f bp, sum %.0f"%((np.maximum.accumulate(np.r_[0,c])[1:]-c).max(),c[-1]))
# trend with the last valid price
P=[]; w=q["dates"].astype(np.int64)*1440-540+180; j=np.searchsorted(t,w,side="right")-1; P=px[np.maximum(j,0)]
tr=np.array([np.nan if i<61 else P[i-1]/P[i-61]-1 for i in range(len(P))])[m]; k=np.isfinite(tr); print("dollar up over 60 business days: n %d net %.2f; down: n %d net %.2f"%((k&(tr>0)).sum(),x[k&(tr>0)].mean(),(k&(tr<=0)).sum(),x[k&(tr<=0)].mean()))
# clock in the weeks from 2019 when only New York is on summer time
z=pl.DataFrame({"u":t*60}).select(pl.from_epoch("u",time_unit="s").dt.replace_time_zone("UTC").alias("u")).select(pl.col("u").dt.convert_time_zone("America/New_York").dt.dst_offset().dt.total_minutes().alias("n"),pl.col("u").dt.convert_time_zone("Europe/London").dt.dst_offset().dt.total_minutes().alias("l"))
mis=(z["n"].to_numpy()!=z["l"].to_numpy()); tok=t+540; mod=tok%1440; y=(tok//1440).astype("datetime64[D]").astype("datetime64[Y]").astype(int)+1970
r1=np.r_[np.abs(np.diff(px)),0]/px*1e4; r1[np.r_[np.diff(t),0]!=1]=np.nan
for nm,k in (("mismatch weeks 2019-21",mis&(y>=2019)),("other weeks 2019-21",~mis&(y>=2019)),("mismatch weeks 2010-18",mis&(y<2019))):
    print("clock",nm,{f"{h:02d}:{mi:02d}":round(float(np.nanmean(r1[k&(mod==h*60+mi)])),2) for h,mi in ((8,0),(8,54),(9,0),(9,54),(10,0),(10,54))})
# last business days of the table, first ones
print("first trade",str(dd[0]),"last trade",str(dd[-1]))
