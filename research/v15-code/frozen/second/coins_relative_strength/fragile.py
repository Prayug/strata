import importlib.util, json, numpy as np, polars as pl
from collections import defaultdict
B="@V15_WORK@/"; W=B+"work/repl-Q/"
sp=importlib.util.spec_from_file_location("r",W+"repl_coins_relative_strength.py"); R=importlib.util.module_from_spec(sp); sp.loader.exec_module(R)
a=R.run(B+"dev"); D=a["dates"]; net,ben=a["net"],a["bench"]; x=net-ben
days,names,P,C,rate,_=R.load(B+"dev",("dev",)); Q=R.carry(P); i0=int((D[0]-days[0]).astype(int)); n=len(D)
btc=(Q[i0:,0]/Q[i0-1:-1,0]-1-rate[i0:]/360)*1e4
yr=D.astype("datetime64[Y]").astype(int)+1970
t=lambda v:v.mean()/v.std(ddof=1)*len(v)**.5
print("mean bp/day rule",net.mean(),"yardstick",ben.mean(),"bitcoin held",btc.mean(),"| rule-btc",(net-btc).mean(),"t",t(net-btc),"| rule-yard t",t(x))
for y in range(2016,2022):
    k=yr==y; print(y,"rule %.1f yard %.1f btc %.1f | excess %.1f t %.2f | rule-btc %.1f | coins held %.2f"%(net[k].mean(),ben[k].mean(),btc[k].mean(),x[k].mean(),t(x[k]),(net-btc)[k].mean(),a["coin_weight"][k].mean()))
o=np.argsort(-x); tot=x.sum()
for m in (5,10,20,40): print("without the best",m,"days (of",n,"): mean excess",np.delete(x,o[:m]).mean(),"share of sum",x[o[:m]].sum()/tot)
print("best days",[(str(D[q]),round(x[q])) for q in o[:8]],"worst",[(str(D[q]),round(x[q])) for q in o[-5:]])
eq=np.cumprod(1+net/1e4); print("deepest fall of the rule",(eq/np.maximum.accumulate(eq)-1).min(),"bitcoin",(lambda e:(e/np.maximum.accumulate(e)-1).min())(np.cumprod(1+btc/1e4)))
eb=np.cumprod(1+x/1e4); f=eb/np.maximum.accumulate(eb)-1; print("deepest fall of excess",f.min(),str(D[f.argmin()]))
# contribution of each coin against bitcoin, before cost: rebuild drifted weights from the lists
w=np.zeros(len(names)); con=defaultdict(float); conb=defaultdict(float); L={np.datetime64(l["decision"]):l for l in a["lists"]}; wq=np.zeros(len(names)); held=[]
for k in range(n):
    t0=i0+k; mon=days[t0]-np.timedelta64(1,"D")
    if mon in L:
        l=L[mon]; m=len(l["listed"]); w[:]=0; wq[:]=0
        for nm,s in zip(l["listed"],l["sign"]):
            j=names.index(nm); wq[j]=a["amount"]/m
            if s>0: w[j]=1/m; held.append((str(mon),nm,1/m))
        w[0]=1-w.sum(); wq[0]=1-wq.sum()
    for v,c in ((w,con),(wq,conb)):
        on=np.flatnonzero(v); r=np.zeros(len(names)); r[on]=Q[t0,on]/Q[t0-1,on]-1
        for j in on:
            if j: c[names[j]]+=v[j]*(r[j]-r[0])*1e4
        v[:]=v*(1+r)/(1+v@r)
top=sorted(con.items(),key=lambda z:-z[1]); S=sum(con.values()); print("sum of coin minus bitcoin, bp of the day:",S,"per day",S/n); print("largest",[(c,round(v/S,3)) for c,v in top[:8]],"smallest",[(c,round(v/S,3)) for c,v in top[-6:]])
e2={c:con[c]-conb.get(c,0) for c in set(con)|set(conb)}; te=sorted(e2.items(),key=lambda z:-z[1]); SE=sum(e2.values()); print("excess over yardstick by coin",[(c,round(v/SE,3)) for c,v in te[:8]],[(c,round(v/SE,3)) for c,v in te[-5:]],"sum/day",SE/n)
# state: quarters in which the listed coins beat bitcoin
qtr=D.astype("datetime64[M]").astype(int)//3; g=(ben-btc); up=np.array([g[qtr==q].sum()>0 for q in qtr])
print("quarters coins beat bitcoin:",len(set(qtr[up])),"excess",x[up].mean(),"t",t(x[up])," rule-btc",(net-btc)[up].mean(),"| other quarters",len(set(qtr[~up])),"excess",x[~up].mean(),"t",t(x[~up]),"rule-btc",(net-btc)[~up].mean())
# cost: turnover and break-even
c0=a["cost"].mean(); b0=a["bench_cost"].mean(); print("cost/day",c0,b0,"weekly cost bp",a["cost"][a["traded"]].mean())
for m in (1.5,2,3): print("costs times",m,": excess about",x.mean()-(m-1)*(c0-b0),"rule-btc about",(net-btc).mean()-(m-1)*c0)
print("cost multiple that takes all of the excess",1+x.mean()/(c0-b0))
# what stood on the public page: volume of the held coins (monthly pages, last page before the day)
r=pl.read_parquet(B+"ext/part8/clean/dev/ranking_archive.parquet"); print(r.schema)
r=r.with_columns(pl.col("ts").dt.date().alias("d"),pl.col("ticker").str.to_lowercase().alias("k")).sort("d")
pages=sorted(r["d"].unique().to_list()); by={p:{k:(v,rk) for k,v,rk in zip(*[g[c].to_list() for c in ("k","volume","rank")])} for p,g in ((p,r.filter(pl.col("d")==p)) for p in pages)}
import datetime as dt, bisect
tab=defaultdict(lambda:[0,0,0,0,0.0])
for m,c,v in held:
    d=dt.date.fromisoformat(m); q=bisect.bisect_right(pages,d)-1; z=tab[m[:4]]; z[4]+=v
    if q<0: z[3]+=v; continue
    h=by[pages[q]].get(c)
    if h is None: z[2]+=v
    elif h[0] is None: z[3]+=v
    else:
        z[0]+=v*(h[0]<1e6); z[1]+=v*(h[0]<1e7)
for y,z in sorted(tab.items()): print(y,"share of coin purchases with 24h volume under 1m: %.2f, under 10m: %.2f, not among the first 100: %.2f, unknown %.2f"%tuple(q/z[4] for q in z[:4]))
