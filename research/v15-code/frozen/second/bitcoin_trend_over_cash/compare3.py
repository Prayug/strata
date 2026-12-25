import sys; sys.path.insert(0,"@V15_WORK@/work/repl-I")
import numpy as np, repl_crypto_trend_ensemble as T, repl_crypto_eth_btc_relmom as E
W="@V15_WORK@"; ROOT=W+"/dev"; D=lambda n: str(np.datetime64(int(n),"D")); sw=np.lib.stride_tricks.sliding_window_view
def load(tid):
    z=np.load(f"{W}/registry/vec/{tid}.npz"); return z["dates"].astype(int),z["net"].astype(float),z["excess"].astype(float),z["traded"]
d,net,ex,tr=load("dev-2e293fe0842198bf-cb8710d3"); i=np.flatnonzero((d>=16438)&(d<=16447)); print("rule 1 around the Bitstamp outage, theirs:",[(D(d[k]),round(net[k],2),bool(tr[k])) for k in i])
r=T.run(ROOT); p={int(x):k for k,x in enumerate(r["signal"]["d"])}; print("my decided weights there",[(D(x),round(r["signal"]["w"][p[x]],3)) for x in range(16438,16448)]); m={int(a):b for a,b in zip(r["dates"],r["net"])}; print("mine",[(D(x),round(m[x],2) if x in m else "missing") for x in range(16438,16448)])
print("their last rows",[(D(a),b) for a,b in zip(d[-3:],net[-3:])])
d,net,ex,tr=load("dev-1ecdf4e4d426bdfe-e9f1b835"); r=E.run(ROOT); S=r["signal"]; pos={int(x):k for k,x in enumerate(d)}; i=np.array([pos[int(x)] for x in r["dates"]]); n0,t0=net[i],tr[i]
print("rule 2 traded flags: mine only",int((r["traded"]&~t0).sum()),"theirs only",int((~r["traded"]&t0).sum()),"turnover on days only mine is flagged: median",np.median(r["turn"][r["traded"]&~t0]) if (r["traded"]&~t0).any() else None, "size there", np.round(r["size"][r["traded"]&~t0][:6],3))
print("around the outage theirs",[(D(d[k]),round(net[k],2),bool(tr[k])) for k in range(pos[17541],pos[17546])],"mine",[(D(a),round(b,2)) for a,b in zip(r["dates"],r["net"]) if 17541<=a<=17546])
# implied size of theirs from the profit, days with a big pair move
P=S["P"]; dd=S["d"]; L=np.log(P); R=np.diff(L,axis=1); beta,s=S["beta"],S["s"]; k=np.searchsorted(dd,r["dates"]); big=np.abs(r["pair"])>300; imp=(n0+0.0)/r["pair"]
sm=np.expm1(R); n=len(dd); bt=beta
def size(u,first): # u[t] = pair return ending at midnight t+1
    v=np.full(n,np.nan); v[30:]=sw(u,30).std(axis=1,ddof=1)*np.sqrt(365); return s*np.minimum(1,.2/v)
F=S["fill"].copy()
for q in range(2):
    for a in range(n-2,-1,-1):
        if np.isnan(F[q,a]): F[q,a]=F[q,a+1]
RF=F[:,1:]/F[:,:-1]-1   # fill to fill, RF[:,t] runs from fill t to fill t+1
c={}
cur=lambda X:(lambda e,b:(lambda x:s*np.minimum(1,.2/np.r_[np.full(30,np.nan),x.std(axis=1,ddof=1)*np.sqrt(365)]))((e-bt[30:,None]*b)/(1+bt[30:,None])))(sw(X[0],30),sw(X[1],30))
c["today's beta, log (mine)"]=cur(R); c["today's beta, simple"]=cur(sm)
for nm,X in (("log",R),("simple",sm)):
    c[f"each day's beta at its end, {nm}"]=size((X[0]-bt[1:]*X[1])/(1+bt[1:]),0); c[f"each day's beta at its start, {nm}"]=size((X[0]-bt[:-1]*X[1])/(1+bt[:-1]),0)
u=(RF[0]-bt[:-1]*RF[1])/(1+bt[:-1]); c["held pair fill to fill, start beta, ending with the fill before midnight-23h"]=size(np.r_[np.nan,u[:-1]],0)
for nm,z in c.items():
    zz=z[k]; e=np.abs(imp-zz)[big]; print("  %-78s median gap of size on big days %.4f, 90%% %.4f"%(nm,np.nanmedian(e),np.nanquantile(e,.9)))
