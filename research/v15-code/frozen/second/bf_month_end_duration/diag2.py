import sys, datetime as dt, numpy as np, polars as pl
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_eurusd_moved_fixing as E, repl_bf_month_end_duration as B
def s(x): x=np.asarray(x,float); x=x[np.isfinite(x)]; return f"n {x.size:4d} mean {x.mean():6.2f} t {x.mean()/x.std(ddof=1)*x.size**.5:5.2f}"
ts,op,cl=E.load_minutes(R+"/dev",("dev",)); a=np.load(D+"/own_euro.npz"); d=a["dates"]; days=[dt.date.fromisoformat(str(x)) for x in d]; y=d.astype("datetime64[Y]").astype(int)+1970
def px(t):
    i=np.minimum(np.searchsorted(ts,t),ts.size-1); return np.where(ts[i]-t<=15,op[i],np.nan)
tin=np.array([E.utc_minute(x,2,0,E.NY) for x in days]); tout=np.array([E.utc_minute(x,14,15 if x<E.MOVE else 0,E.FRA) for x in days])
f=lambda a,b: -(px(tout+b)/px(tin+a)-1)*1e4-1.2
print("EURO: only one fill late")
for a_,b_ in ((0,0),(1,0),(5,0),(0,-5),(0,-2),(0,-1),(0,1),(0,2),(0,5)): print("  entry +",a_,"exit",b_,":",s(f(a_,b_)),"| 2016-21",s(f(a_,b_)[y>=2016]))
print("BOND: a real fund's NAV on the same days (SSGA; NAV before distributions)")
r=B.run(R+"/dev"); bd,bond,bill=r["dates"],r["bond"],r["bill"]; n=pl.read_parquet(R+"/ext/part2/clean/dev/etf_nav_ssga_other.parquet",columns=["symbol","date","ret_nav"])
for sym in ("SPTI","SPTL"):
    q=n.filter(pl.col("symbol")==sym).sort("date"); nd=q["date"].to_numpy().astype("datetime64[D]"); nr=q["ret_nav"].to_numpy()*1e4
    c,ia,ib=np.intersect1d(nd,bd,return_indices=True); u,v=nr[ia],bond[ib]; k=np.isfinite(u)&np.isfinite(v)&(np.abs(u)<1500); beta=np.polyfit(v[k],u[k],1)[0]; cor=np.corrcoef(v[k],u[k])[0,1]
    F,P,O=[],[],[]
    for t in r["trades"]:
        i0,i1=np.datetime64(t["entry"]),np.datetime64(t["exit"])
        if i0<nd[1]: continue
        w=(nd>i0)&(nd<=i1); F.append(np.prod(1+nr[w]/1e4)*1e4-1e4-t["bill"]); P.append(t["bond"]-t["bill"]); O.append(t["exit"][:4])
    F,P,O=np.array(F),np.array(P),np.array(O).astype(int)
    print(" ",sym,nd[0],"daily corr with the par bond",round(cor,3),"beta",round(beta,2),"| fund, 3 sessions, less bills:",s(F),"| par bond same months",s(P),"| ratio",round(F.mean()/P.mean(),2),"| 2010-21 fund",s(F[O>=2010]),"par",s(P[O>=2010]),"| 2016-21 fund",s(F[O>=2016]),"par",s(P[O>=2016]))
