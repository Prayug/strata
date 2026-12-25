import numpy as np, sys, collections
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_bf_month_end_duration as B
r=B.run(R+"/dev"); d,y10,m3,_=B.load_yields(R+"/dev",("dev",)); z=np.load(D+"/cmp_bond_tmp.npz"); fn,fe,ft=z["fn"],z["fe"],z["ft"]
b=np.load(f"{R}/registry/vec/dev-7656cc83daae04ed-539cf9a4.npz"); raw=np.full(d.size,np.nan); ib=np.searchsorted(d,b["dates"].astype("datetime64[D]")); 
n=np.r_[0,(d[1:]-d[:-1]).astype(int)]; c=np.r_[np.nan,y10[:-1]]/100; y=y10/100; pm=np.r_[np.nan,m3[:-1]]/100; v=(1+y/2)**(-2*(10-n/365)); x=(c/y*(1-v)+v+c*n/365-1-pm*n/365)*1e4
fb=fn-fe; mon=d.astype("datetime64[M]")
# implied weight on non-held days
w=np.where(~ft&(np.abs(x)>1e-6),fb/x,np.nan)
out=[]; mism=[]
for m in np.unique(mon):
    k=np.flatnonzero((mon==m)&~ft); ww=w[k]; ww=ww[np.isfinite(ww)]
    if ww.size==0: continue
    N=int((mon==m).sum()); nh=int(((mon==m)&ft).sum()); imp=3/np.median(ww)
    out.append((str(m),N,nh,np.median(ww),ww.max()-ww.min(),imp))
    if abs(imp-(N-nh))>1e-6: mism.append((str(m),N,nh,round(imp,4),round(float(ww.max()-ww.min()),6)))
print("months",len(out),"months whose implied number of other sessions is not mine",len(mism)); print(mism[:40])
print("weight spread inside a month, max",max(q[4] for q in out))
print(collections.Counter(round(q[5]-(q[1]-q[2]),3) for q in out))
print("held days: bench of first is zero?", np.nanmax(np.abs(fb[ft])), "excess at 1981-12-10", fe[np.flatnonzero(d==np.datetime64('1981-12-10'))])
print("mean per day: mine net-bench", np.nanmean(r["net"]-r["bench"]), "first", np.nanmean(fe), "per month of excess mine", np.nansum(r["net"]-r["bench"])/483,"first",np.nansum(fe)/484)
