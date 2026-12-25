import numpy as np, sys, datetime as dt, collections
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_eurusd_moved_fixing as E
ts,op,cl=E.load_minutes(R+"/dev",("dev",)); a=np.load(D+"/own_euro.npz"); b=np.load(f"{R}/registry/vec/dev-f4fb874d4de38b6d-8c74ed16.npz")
db=b["dates"].astype("datetime64[D]"); fb=b["net"]-b["excess"]; tr=b["traded"]; days=[dt.date.fromisoformat(str(x)) for x in db]
def after(hh,mm,tol=15):
    t=np.array([E.utc_minute(x,hh,mm,E.NY) for x in days]); i=np.minimum(np.searchsorted(ts,t),ts.size-1); return np.where(ts[i]-t<=tol,op[i],np.nan)
def before(hh,mm,tol=1440):
    t=np.array([E.utc_minute(x,hh,mm,E.NY) for x in days]); i=np.maximum(np.searchsorted(ts,t)-1,0); return np.where((t-ts[i]>0)&(t-ts[i]<=tol),cl[i],np.nan)
def chain(p,strict=False):
    r=np.full(p.size,np.nan)
    if strict: r[1:]=(p[1:]/p[:-1]-1)*1e4; return r
    last=np.nan
    for q in range(p.size):
        if np.isnan(p[q]): continue
        if not np.isnan(last): r[q]=(p[q]/last-1)*1e4
        last=p[q]
    return r
m=tr&np.isfinite(fb)&(fb!=0)
for hh,mm in ((16,30),(16,40),(16,44),(16,45),(16,50),(16,54),(16,55),(16,56),(16,58),(16,59),(17,0)):
    for nm,f in (("open of first bar at/after",after),("close of last bar before",before)):
        x=chain(f(hh,mm)); q=m&np.isfinite(x)&(np.abs(x)>3); s=np.polyfit(x[q],fb[q],1); rr=fb[q]/x[q]
        print(f"{hh}:{mm:02d} {nm:28s} corr {np.corrcoef(x[q],fb[q])[0,1]:.6f} slope {s[0]:.5f} ratio p5 {np.percentile(rr,5):.5f} p50 {np.percentile(rr,50):.5f} p95 {np.percentile(rr,95):.5f}")
