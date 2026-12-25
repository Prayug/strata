import numpy as np, json, sys
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_bf_month_end_duration as B
r=B.run(R+"/dev"); d,y10,m3,_=B.load_yields(R+"/dev",("dev",)); b=np.load(f"{R}/registry/vec/dev-7656cc83daae04ed-539cf9a4.npz")
db=b["dates"].astype("datetime64[D]"); ib=np.searchsorted(d,db); assert (d[ib]==db).all()
fn=np.full(d.size,np.nan); fn[ib]=b["net"]; ft=np.zeros(d.size,bool); ft[ib]=b["traded"]; fe=np.full(d.size,np.nan); fe[ib]=b["excess"]; fb=fn-fe
ex,bond,bill=r["ex_bond"],r["bond"],r["bill"]; yr=d.astype("datetime64[Y]").astype(int)+1970
# 1. cost booking: position of the held day inside its trade
print("first implementation, nonzero net on days not held:",int(((np.abs(fn)>1e-9)&~ft).sum()),[str(x) for x in d[(np.abs(np.nan_to_num(fn))>1e-9)&~ft]][:5])
sdate={t["entry"]:t for t in r["trades"]}
rows=[]
for t in r["trades"]:
    i,j=np.searchsorted(d,np.datetime64(t["entry"])),np.searchsorted(d,np.datetime64(t["exit"]))
    rows.append((int(t["month"][:4]),*(fn[i+1:j+1]-ex[i+1:j+1]),t["net"],fn[i:j+1].sum(),t["month"]))
a=np.array([q[:4] for q in rows]); 
for lo,hi in ((1981,1989),(1990,1999),(2000,2009),(2010,2021)):
    m=(a[:,0]>=lo)&(a[:,0]<=hi); print(lo,hi,"first minus my excess bond return on held day 1,2,3: median",np.round(np.nanmedian(a[m,1:],0),4),"max abs dev from (-1.5,0,-1.5):",np.round(np.nanmax(np.abs(a[m,1:]-np.array([-1.5,0,-1.5])),0),3))
s=np.array([(q[4],q[5]) for q in rows]); ds=s[:,0]-s[:,1]; o=np.argsort(-np.abs(ds))[:8]
print("per trade sum: mine",s[:,0].mean().round(4),"first",s[:,1].mean().round(4),"largest",[(rows[k][6],round(ds[k],3)) for k in o]); print("trades that differ by >0.1 bp",int((np.abs(ds)>0.1).sum()),"since 2000",int(sum(abs(q[4]-q[5])>0.1 for q in rows if q[0]>=2000)),"since 2010",int(sum(abs(q[4]-q[5])>0.1 for q in rows if q[0]>=2010)))
# 2. their carry convention: try simple coupon accrual + clean price
n=np.r_[0,(d[1:]-d[:-1]).astype(int)]; k=np.arange(1,21)
def clean(c,y,n,basis,shift):
    h=y/200; w=n/basis; tt=(k[None,:]-w[:,None]*shift); return (c/2*((1+h)[:,None]**-tt).sum(1)+100*(1+h)**-(20-w*shift))
c=np.r_[np.nan,y10[:-1]]; prevm=np.r_[np.nan,m3[:-1]]
mid=ft&np.r_[False,ft[:-1]]&np.r_[ft[1:],False]          # second of three held days: no cost
v={"mine (dirty, compounded)":ex}
flat=(clean(c,y10,n*0,182.625,0)/100-1)*1e4
v["price of a fresh ten-year + simple coupon n/365"]=flat+c/100*n/365*1e4-prevm/100*n/365*1e4
v["price of a fresh ten-year + simple coupon n/365, bill n/360"]=flat+c/100*n/365*1e4-prevm/100*n/360*1e4
w=n/182.625; cl=(clean(c,y10,n,182.625,1)-c/2*w); v["aged clean price + simple coupon"]=((cl+c/2*w)/100-1)*1e4-prevm/100*n/365*1e4
v["fresh + coupon n/365.25"]=flat+c/100*n/365.25*1e4-prevm/100*n/365.25*1e4
for name,x in v.items():
    q=fn[mid]-x[mid]; print(f"{name:60s} mean {np.nanmean(q):.5f} max abs {np.nanmax(np.abs(q)):.5f}")
np.savez_compressed(D+"/cmp_bond_tmp.npz",fn=fn,fe=fe,fb=fb,ft=ft)
print([ (str(d[q]),m3[q]) for q in range(d.size) if str(d[q]) in ("1981-12-08","1981-12-09","1981-12-10","1981-12-11")])
