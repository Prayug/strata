import sys, json, importlib.util, numpy as np, polars as pl
W="@V15_WORK@/work/repl-Q/"
sp=importlib.util.spec_from_file_location("r",W+"repl_coins_relative_strength.py"); R=importlib.util.module_from_spec(sp); sp.loader.exec_module(R)
root="@V15_WORK@/dev"
a=R.run(root)
# 1. nothing looks ahead: cut the table at three days, the common days must not change
for cut in ("2017-06-14","2019-04-22","2020-12-31"):
    b=R.run(root,last_day=cut); n=len(b["net"])
    print("cut",cut,n,"largest change of net",np.abs(a["net"][:n]-b["net"]).max(), "amount",b["amount"])
# 2. second bookkeeping in units and dollars
days,names,P,C,rate,_=R.load(root,("dev",)); Q=R.carry(P); T,N=P.shape
i0=int((a["dates"][0]-days[0]).astype(int))
cash,units=1.0,np.zeros(N); rates=np.full(N,.006); rates[0]=.004; net=[]
lists={np.datetime64(x["decision"]):x for x in a["lists"]}
for t in range(i0,T):
    px=np.where(np.isfinite(Q[t-1]),Q[t-1],0.0); V0=cash+units@px
    mon=days[t]-np.timedelta64(1,"D")
    if mon in lists:
        x=lists[mon]; tgt=np.zeros(N); n=len(x["listed"])
        for nm,sg in zip(x["listed"],x["sign"]):
            if sg>0: tgt[names.index(nm)]=1/n
        tgt[0]=1-tgt[1:].sum()
        c=(np.abs(tgt*V0-units*px)*rates).sum(); V1=V0-c
        units=np.where(px>0,tgt*V1/np.where(px>0,px,1),0.0); cash=0.0
    pt=np.where(np.isfinite(Q[t]),Q[t],0.0); V2=cash+units@pt
    net.append(V2/V0-1-rate[t]/360)
print("units against weights, largest difference in bp",np.abs(np.array(net)*1e4-a["net"]).max())
# 3. clock: price of row D against Kraken's last trade before 00:00 of D+1 and of D
k=pl.read_parquet("@V15_WORK@/ext/part1/clean/dev/kraken_spot_BTCUSD_1h.parquet",columns=["ts","close"])
k=k.with_columns(pl.col("ts").dt.date().alias("d"),pl.col("ts").dt.hour().alias("h")).filter(pl.col("h")==23)
kd={d:c for d,c in zip(k["d"].to_list(),k["close"].to_list())}
import datetime as dt
g0,g1=[],[]
for t in range(i0,T):
    d=days[t].astype(object)
    if d in kd: g0.append(abs(np.log(P[t,0]/kd[d])))
    if d-dt.timedelta(1) in kd: g1.append(abs(np.log(P[t,0]/kd[d-dt.timedelta(1)])))
print("median gap bp: row D vs Kraken at 24:00 of D",np.median(g0)*1e4," at 00:00 of D",np.median(g1)*1e4,len(g0))
# 4. the lists
L=a["lists"]; n=np.array([len(x["listed"]) for x in L]); print("listed per week min/max",n.min(),n.max(),"weeks under 15:",(n<15).sum(), "first full", next(x["decision"] for x in L if len(x["listed"])==15))
print("weeks with doubles:",[(x["decision"],x["doubles"]) for x in L if x["doubles"]][:3],sum(bool(x["doubles"]) for x in L))
for w in ("2016-01-04","2018-05-28","2018-06-04","2018-06-25","2018-07-02","2019-04-29","2019-05-06","2020-11-30","2021-01-11","2021-12-27"):
    x=lists[np.datetime64(w)]; print(w,len(x["listed"]),[f"{c}{'+' if s>0 else '-'}" for c,s in zip(x["listed"],x["sign"])])
print("signs exactly zero or odd:",sorted({round(s,3) for x in L for s in x["sign"]}))
print("carried sales:",[(z["row"],z["asset"],round(z["from"],4)) for z in a["trades"] if z["carried"]])
from collections import Counter
print(Counter(c for x in L for c in x["listed"]).most_common())
