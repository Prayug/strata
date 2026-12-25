import sys; sys.path.insert(0,"@V15_WORK@/work/repl-I")
import numpy as np, repl_crypto_trend_ensemble as T, repl_crypto_eth_btc_relmom as E
W="@V15_WORK@"; ROOT=W+"/dev"; D=lambda n: str(np.datetime64(int(n),"D"))
def load(tid):
    z=np.load(f"{W}/registry/vec/{tid}.npz"); return z["dates"].astype(int),z["net"].astype(float),z["excess"].astype(float),z["traded"]
def gap(r,d,net):
    pos={int(x):i for i,x in enumerate(d)}; i=np.array([pos[int(x)] for x in r["dates"]]); return net[i]-r["net"],i
d,net,ex,tr=load("dev-2e293fe0842198bf-cb8710d3"); r=T.run(ROOT); g,i=gap(r,d,net); S=r["signal"]; p={int(x):k for k,x in enumerate(S["d"])}
print("RULE 1: days that differ by more than 0.1 bp"); B=net[i]-ex[i]; ok=np.abs(r["ret"])>50; q=B[ok]/r["ret"][ok]; print("their benchmark weight (benchmark / my bitcoin return): median %.5f, 5-95%% %.5f %.5f; mine %.5f"%(np.median(q),*np.quantile(q,[.05,.95]),r["weight"].mean()))
for k in np.flatnonzero(np.abs(g)>.1): x=int(r["dates"][k]); a=p[x]; print(D(x),"theirs %.2f mine %.2f gap %+.2f"%(net[i][k],r["net"][k],g[k]),"| their implied btc return %.1f mine %.1f"%(B[k]/np.median(q),r["ret"][k]),"| weight %.3f turn %.3f"%(r["weight"][k],r["turn"][k]),"signal age",int(S["age"][a]),"fill delay",int(S["delay"][a]),"next day's delay",int(S["delay"][a+1]))
for nm,kw in {"base":{}, "log":dict(returns="log"),"ddof0":dict(ddof=0),"no drift":dict(drift=False),"own history":dict(history="own"),"stale fill":dict(stale_fill=True)}.items():
    v=T.run(ROOT,**kw); gg,_=gap(v,d,net); print("  variant %-12s days over 0.1 bp %d, over 1 bp %d, max %.2f, sum of gaps %.1f"%(nm,(np.abs(gg)>.1).sum(),(np.abs(gg)>1).sum(),np.abs(gg).max(),gg.sum()))
d,net,ex,tr=load("dev-1ecdf4e4d426bdfe-e9f1b835"); r=E.run(ROOT); g,i=gap(r,d,net); B=net[i]-ex[i]; ok=np.abs(r["pair"])>50; q=B[ok]/r["pair"][ok]
print("\nRULE 2: their benchmark size: median %.5f, 5-95%% %.5f %.5f; mine %.5f"%(np.median(q),*np.quantile(q,[.05,.95]),r["size"].mean()))
for nm,kw in {"base":{}, "ddof0":dict(ddof=0),"no drift":dict(drift=False),"own beta":dict(pair_vol="own_beta"),"spread":dict(pair_vol="spread"),"no intercept":dict(intercept=False),"own beta + no intercept":dict(pair_vol="own_beta",intercept=False),"own beta ddof0":dict(pair_vol="own_beta",ddof=0)}.items():
    v=E.run(ROOT,**kw); gg,_=gap(v,d,net); print("  variant %-24s days over 0.1 bp %d, over 1 bp %d, max %.2f, mean gap %.3f"%(nm,(np.abs(gg)>.1).sum(),(np.abs(gg)>1).sum(),np.abs(gg).max(),gg.mean()))
