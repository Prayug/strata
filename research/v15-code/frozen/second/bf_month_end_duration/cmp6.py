import numpy as np, sys, datetime as dt
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_eurusd_moved_fixing as E
ts,op,cl=E.load_minutes(R+"/dev",("dev",)); a=np.load(D+"/own_euro.npz"); b=np.load(f"{R}/registry/vec/dev-f4fb874d4de38b6d-8c74ed16.npz")
db=b["dates"].astype("datetime64[D]"); fb=b["net"]-b["excess"]; tr=b["traded"]; days=[dt.date.fromisoformat(str(x)) for x in db]
def px(hh,mm,shift_prev,use="open",side="after"):
    out=np.full(len(days),np.nan)
    t=np.array([E.utc_minute(x,hh,mm,E.NY) for x in days])
    if side=="after": i=np.minimum(np.searchsorted(ts,t),ts.size-1); ok=ts[i]-t<=60; out=np.where(ok,op[i],np.nan)
    else: i=np.searchsorted(ts,t)-1; ok=(i>=0); i=np.maximum(i,0); ok&=t-ts[i]<=1440; out=np.where(ok,cl[i],np.nan)
    return out
def chain(p):
    r=np.full(p.size,np.nan); last=np.nan
    for q in range(p.size):
        if np.isnan(p[q]): continue
        if not np.isnan(last): r[q]=(p[q]/last-1)*1e4
        last=p[q]
    return r
C={"17:00-17:00 last close before":chain(px(17,0,0,side="before"))}
for h in (0,2,8,9,12,16,17,18): C[f"{h:02d}:00 to {h:02d}:00 (day's own stamp - previous)"]=chain(px(h,0,0))
for h in (2,): C["02:00 to next 02:00"]=np.r_[chain(px(2,0,0))[1:],np.nan]
print("first bench zero on traded days:",int(((fb==0)&tr).sum()),[str(x) for x in db[(fb==0)&tr]][:20]); print("bench nan",int(np.isnan(fb).sum()))
m=tr&np.isfinite(fb)&(fb!=0)
for k,x in C.items():
    q=m&np.isfinite(x); s=np.polyfit(x[q],fb[q],1); print(f"{k:50s} corr {np.corrcoef(x[q],fb[q])[0,1]:.6f} slope {s[0]:.5f} max resid {np.abs(fb[q]-s[0]*x[q]).max():.3f}")
