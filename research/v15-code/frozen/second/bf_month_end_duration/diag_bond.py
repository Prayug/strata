import sys, numpy as np, polars as pl
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_bf_month_end_duration as B
r=B.run(R+"/dev"); d=r["dates"]; T=r["trades"]; net=np.array([t["net"] for t in T]); ben=np.array([t["bench"] for t in T]); ey=np.array([int(t["exit"][:4]) for t in T]); en=np.array([np.datetime64(t["entry"]) for t in T])
def s(x): x=np.asarray(x,float); x=x[np.isfinite(x)]; return f"n {x.size:4d} mean {x.mean():7.2f} t {x.mean()/x.std(ddof=1)*x.size**.5:5.2f} median {np.median(x):6.2f}"
print("ALL net",s(net),"| net-control",s(net-ben))
for lo,hi in ((1981,2021),(2010,2021)):
    k=(ey>=lo)&(ey<=hi); x=np.sort(net[k])[::-1]; print(lo,hi,"sum",x.sum().round(0),"share of best 5",(x[:5].sum()/x.sum()).round(2),"best 10",(x[:10].sum()/x.sum()).round(2),"best 5% trades",(x[:max(1,x.size//20)].sum()/x.sum()).round(2),"| without best 10: mean",x[10:].mean().round(2),"| without best and worst 5%:",x[x.size//20:-(x.size//20)].mean().round(2))
# yields: state known at entry
_,y10,m3,_=B.load_yields(R+"/dev",("dev",)); i=np.searchsorted(d,en); prev=np.where(i>=250,y10[i]-y10[np.maximum(i-250,0)],np.nan)
print("yield higher than a year before (known at entry): net",s(net[prev>0]),"| net-control",s((net-ben)[prev>0])); print("yield lower: net",s(net[prev<=0]),"| net-control",s((net-ben)[prev<=0]))
yc=np.array([ (lambda k: y10[k[-1]]-y10[k[0]-1] if k[0]>0 else np.nan)(np.flatnonzero(d.astype('datetime64[Y]')==np.datetime64(str(y)))) for y in range(1981,2022)]); up=[y for y,q in zip(range(1981,2022),yc) if q>0]
k=np.isin(ey,up); print("calendar years in which the yield rose",up,": net",s(net[k]),"| net-control",s((net-ben)[k])); print("years in which it fell: net",s(net[~k]),"| net-control",s((net-ben)[~k]))
# by held day
ex=r["ex_bond"]; m=[[],[],[]]
for t in T:
    a,b=np.searchsorted(d,np.datetime64(t["entry"])),np.searchsorted(d,np.datetime64(t["exit"]))
    if b-a==3:
        for q in range(3): m[q].append(ex[a+1+q])
print("gross by held session 1,2,3:",[s(x) for x in m]); print("  2010-2021:",[s(np.array(x)[[int(t['exit'][:4])>=2010 for t in T if t['sessions']==3]]) for x in m])
mo=np.array([int(t["exit"][5:7]) for t in T]); print("quarter ends",s(net[mo%3==0]),"| other months",s(net[mo%3!=0]))
# VIX at the close before entry
v=pl.scan_parquet(R+"/dev/us_daily.parquet").filter(pl.col("symbol")=="VIX").select("date","close").sort("date").collect(); vd=v["date"].to_numpy().astype("datetime64[D]"); vc=v["close"].to_numpy(); j=np.searchsorted(vd,en)-1; vx=np.where(j>=0,vc[np.maximum(j,0)],np.nan)
q=np.nanpercentile(vx,[33,67]); print("VIX before entry, terciles at",q); 
for nm,k in (("low",vx<=q[0]),("mid",(vx>q[0])&(vx<=q[1])),("high",vx>q[1])): print("  ",nm,s(net[k]),"| net-control",s((net-ben)[k]))
# another price of a real fund: SSGA NAV
f=pl.read_parquet(R+"/ext/part2/clean/dev/etf_nav_ssga_other.parquet"); print(f.columns, f["symbol"].unique().to_list() if "symbol" in f.columns else "")
f.head(3).glimpse()
