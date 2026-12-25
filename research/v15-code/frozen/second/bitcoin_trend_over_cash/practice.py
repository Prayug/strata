import sys; sys.path.insert(0,"@V15_WORK@/work/repl-I")
import numpy as np, polars as pl, repl_crypto_trend_ensemble as T, repl_crypto_eth_btc_relmom as E
from figures import nw
W="@V15_WORK@"; ROOT=W+"/dev"; D=lambda n: str(np.datetime64(int(n),"D")); Y=lambda a: a.astype("datetime64[D]").astype("datetime64[Y]").astype(int)+1970
PER={"2014-2017":(2014,2017),"2018-2019":(2018,2019),"2020-2021":(2020,2021),"all":(2014,2021)}
rt,re_=T.run(ROOT),E.run(ROOT); zt,ze=T.run(ROOT,cost_bp=0.),E.run(ROOT,cost_bp=0.)
for nm,r,z,size,asset in (("TREND",rt,zt,"weight","ret"),("PAIR",re_,ze,"size","pair")):
    y=Y(r["dates"]); x=r["net"]-r["bench"]; print("\n==",nm)
    for q in np.unique(y): m=y==q; print(f"  {q}: net {r['net'][m].mean():+.2f} excess {x[m].mean():+.2f} (t {nw(x[m]):+.2f}) avg size {r[size][m].mean():+.3f} mean |size| {np.abs(r[size][m]).mean():.3f} asset {r[asset][m].mean():+.2f} turnover {r['turn'][m].mean():.3f}")
    for p,(a,b) in PER.items():
        m=(y>=a)&(y<=b); gx=(z["net"]-z["bench"])[m]; be=gx.mean()/r["turn"][m].mean(); top=np.sort(x[m])[::-1]; n=m.sum(); half=next(k for k in range(1,n) if top[k:].sum()<=0)
        print(f"  {p}: break-even cost for the excess {be:.0f} bp a side; excess falls to zero without its best {half} days of {n} ({100*half/n:.1f}%); best 10 days = {100*top[:10].sum()/x[m].sum():.0f}% of the excess; share of days above zero {100*(r['net'][m]>0).mean():.0f}%")
# trend: where does the excess come from
y=Y(rt["dates"]); x=rt["net"]-rt["bench"]; w=rt["weight"]; mb=rt["ret"]
S=rt["signal"]; k=np.searchsorted(S["d"],rt["dates"]); s=S["s"][k]
for p,(a,b) in PER.items():
    m=(y>=a)&(y<=b); print("  trend",p,"excess per day by share s:",{f"{v:.1f}":(int((m&(np.abs(s-v)<.01)).sum()),round(float(x[m&(np.abs(s-v)<.01)].sum()/m.sum()),2)) for v in (0,.2,.4,.6,.8,1.)},"| bitcoin bp/day when s=0:",round(float(mb[m&(s<.01)].mean()),1),"s=1:",round(float(mb[m&(s>.99)].mean()),1))
# pair: sides, legs, exposure to the market
y=Y(re_["dates"]); z=re_["size"]
for p,(a,b) in PER.items():
    m=(y>=a)&(y<=b); up,dn=m&(z>0),m&(z<0); X=np.c_[np.ones(m.sum()),re_["btc"][m],re_["eth"][m]-re_["beta"][m]*re_["btc"][m]]; c=np.linalg.lstsq(X,re_["net"][m],rcond=None)[0]
    print(f"  pair {p}: long ETH days {up.sum()} give {re_['net'][up].sum()/m.sum():+.2f} bp/day, short ETH days {dn.sum()} give {re_['net'][dn].sum()/m.sum():+.2f}; ETH leg {re_['net_eth'][m].mean():+.2f}, BTC leg {re_['net_btc'][m].mean():+.2f}; intercept {c[0]:+.2f}, bitcoin beta {c[1]:+.3f}; average short leg {np.maximum(-np.array([z/(1+re_['beta']),-z*re_['beta']/(1+re_['beta'])]),0).sum(0)[m].mean():.3f} of capital; beta median {np.median(re_['beta'][m]):.2f}, at the 0.2 floor {100*(re_['beta'][m]<=.2).mean():.0f}% of days")
# fills
print("\nFILLS"); 
for nm,sym,res in (("BTC","kraken_spot_BTCUSD_1h",rt),("ETH","kraken_spot_ETHUSD_1h",re_)):
    h,o,c,v=T._kraken(sym,("dev",)); adj=np.diff(h)==1; j=np.abs(o[1:]/c[:-1]-1)[adj]*1e4; yy=(h[1:][adj]*3600).astype("datetime64[s]").astype("datetime64[Y]").astype(int)+1970
    d=np.arange(16801,18992); i=np.searchsorted(h,24*d+1); usd=o[i]*v[i]; dl=h[i]-(24*d+1); dy=Y(d)
    print(nm,"price step between the last trade of an hour and the first of the next, mean bp:",{int(q):round(float(j[yy==q].mean()),1) for q in range(2016,2022)})
    print(nm,"dollars traded in the filled hour, median / 5th percentile:",{int(q):(int(np.median(usd[dy==q])),int(np.quantile(usd[dy==q],.05))) for q in range(2016,2022)},"late fills",{int(q):int((dl[dy==q]>0).sum()) for q in range(2016,2022)})
tr=re_["trades"]; ty=Y(np.array([t["date"] for t in tr])); sh=np.array([abs(t["eth_after"]-t["eth_before"])/max(t["dollars_in_bar"][0],1e-9) for t in tr]); print("pair: account whose ETH order is 5% of the filled hour's volume, median / 5th percentile of days:",{int(q):(int(np.median(.05/np.maximum(sh[ty==q],1e-12))),int(np.quantile(.05/np.maximum(sh[ty==q],1e-12),.05))) for q in range(2016,2022)})
b=np.array([t["late_hours"] for t in tr]); print("pair: trades whose legs' first prices lie in different hours",int((b[:,0]!=b[:,1]).sum()),"of",len(b),"by year",{int(q):int((b[ty==q,0]!=b[ty==q,1]).sum()) for q in range(2016,2022)})
