import sys; sys.path.insert(0,"@V15_WORK@/work/repl-I")
import numpy as np, polars as pl, repl_crypto_trend_ensemble as T, repl_crypto_eth_btc_relmom as E
from figures import nw
W="@V15_WORK@"; ROOT=W+"/dev"; Y=lambda a: a.astype("datetime64[D]").astype("datetime64[Y]").astype(int)+1970
def show(lab,r,size,pers):
    y=Y(r["dates"]); x=r["net"]-r["bench"]; print("  %-46s"%lab," | ".join(f"{p}: net {r['net'][m].mean():+.2f} ex {x[m].mean():+.2f} (t {nw(x[m]):+.2f}) n {m.sum()}" for p,(a,b) in pers.items() for m in [(y>=a)&(y<=b)] if m.any()),"missing",len(r["missing"]))
P1={"2016-2017":(2016,2017),"2018-2019":(2018,2019),"2020-2021":(2020,2021)}; P2={k:v for k,v in P1.items() if k!="2016-2017"}
real=T._kraken
def shifted(H):  # the same decisions; only the fill hour moves from 01:00 to H:00. Closes stay on their stamps, the open row of every hour from 01:00 to H-1 is dropped for the fill lookup
    def pnl(mod,size):
        r0=mod.run(ROOT); S=r0["signal"]; d=S["d"]; m=d>=16801; names=["kraken_spot_ETHUSD_1h","kraken_spot_BTCUSD_1h"] if mod is E else ["kraken_spot_BTCUSD_1h"]; F=[]
        for n in names:
            h,o,c,v=real(n,("dev",)); j=np.searchsorted(h,24*d+H); ok=(j<len(h))&(np.where(j<len(h),h[np.minimum(j,len(h)-1)],10**9)<24*(d+1)); F.append(np.where(ok,o[np.minimum(j,len(h)-1)],np.nan))
        F=np.array(F); w=np.array([S["size"]/(1+S["beta"]),-S["size"]*S["beta"]/(1+S["beta"])]) if mod is E else S["w"][None]; g=np.flatnonzero(m&~np.isnan(F).any(0)&~np.isnan(w).any(0)); held=np.zeros(len(F)); out=[[],[],[],[]]
        for a in range(len(g)-1):
            i,q=g[a],g[a+1]; r=F[:,q]/F[:,i]-1; net=(w[:,i]*r).sum()-1e-3*np.abs(w[:,i]-held).sum(); held=w[:,i]*(1+r)/(1+net); u=(r[0]-S["beta"][i]*r[1])/(1+S["beta"][i]) if mod is E else r[0]
            for z,v in zip(out,(d[i],1e4*net,1e4*u,S[size][i])): z.append(v)
        dd,n_,u,s=map(np.array,out); return dict(dates=dd,net=n_,bench=s.mean()*u,missing=[0]*int(m.sum()-len(g)))
    return pnl
for mod,size,nm in ((T,"w","TREND"),(E,"size","PAIR")):
    print(nm,"from 2016, same decisions, other fill hours (UTC)")
    for H in (1,2,6,12): show(f"filled from {H:02d}:00",shifted(H)(mod,size),size,P1)
def binance(name,splits):
    f=pl.read_parquet(f"{W}/ext/part1/clean/dev/binance_spot_{name[12:18]}T_1h.parquet",columns=["ts","open","close","volume"]).sort("ts"); h=f["ts"].dt.epoch("s").to_numpy()//3600; k=np.r_[True,np.diff(h)>0]
    return h[k],f["open"].to_numpy()[k],f["close"].to_numpy()[k],f["volume"].to_numpy()[k]
print("Same window 2018-2021, Kraken dollars against Binance Tether")
for mod,size,nm in ((T,"weight","TREND"),(E,"size","PAIR")):
    a=mod.run(ROOT,first=17532,**(dict(history="own") if mod is T else {})); show(nm+" Kraken",a,size,P2); mod._kraken=binance; b=mod.run(ROOT,first=17532,**(dict(history="own") if mod is T else {})); show(nm+" Binance",b,size,P2); mod._kraken=real
    c=np.intersect1d(a["dates"],b["dates"]); ia,ib=np.searchsorted(a["dates"],c),np.searchsorted(b["dates"],c); print("     correlation of the daily nets %.4f, mean gap %.2f bp"%(np.corrcoef(a["net"][ia],b["net"][ib])[0,1],(a["net"][ia]-b["net"][ib]).mean()))
