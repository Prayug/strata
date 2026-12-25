import numpy as np, sys, datetime as dt
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_eurusd_moved_fixing as E
ts,op,cl=E.load_minutes(R+"/dev",("dev",)); b=np.load(f"{R}/registry/vec/dev-f4fb874d4de38b6d-8c74ed16.npz")
db=b["dates"].astype("datetime64[D]"); fb=b["net"]-b["excess"]; tr=b["traded"]; days=[dt.date.fromisoformat(str(x)) for x in db]
def after(hh,mm,tol):
    t=np.array([E.utc_minute(x,hh,mm,E.NY) for x in days]); i=np.minimum(np.searchsorted(ts,t),ts.size-1); return np.where(ts[i]-t<=tol,op[i],np.nan)
def bef(hh,mm,tol):
    t=np.array([E.utc_minute(x,hh,mm,E.NY) for x in days]); i=np.maximum(np.searchsorted(ts,t,side="right")-1,0); return np.where((t-ts[i]>=0)&(t-ts[i]<=tol),op[i],np.nan)
p=after(16,59,0); print("weekdays without a 16:59 bar",int(np.isnan(p).sum()))
r=np.r_[np.nan,(p[1:]/p[:-1]-1)*1e4]; k=tr&np.isfinite(r)&(fb!=0); w=fb[k]/r[k]; w=w[np.isfinite(w)&(np.abs(r[k])>1)]
print("strict 16:59 to 16:59: days",int(k.sum()),"ratio min/max",w.min(),w.max(), "375/1440",375/1440)
z=tr&(fb==0); print("zero-bench traded days",int(z.sum()),"of which strict return missing",int((z&~np.isfinite(r)).sum()))
odd=tr&(fb!=0)&(~np.isfinite(r)|(np.abs(fb+0.2604166667*np.nan_to_num(r))>1e-6)); print("odd days",int(odd.sum()),[(str(db[q]),round(fb[q],3),None if np.isnan(r[q]) else round(-0.26041667*r[q],3)) for q in np.flatnonzero(odd)][:20])
a=after(16,59,30); b2=bef(16,59,60)
for q in np.flatnonzero(odd)[:8]:
    print(days[q],"prev day",days[q-1],"marks",p[q-1],p[q],"after",a[q-1],a[q],"before",b2[q-1],b2[q], "implied ret bp", fb[q]/-0.2604166667)
