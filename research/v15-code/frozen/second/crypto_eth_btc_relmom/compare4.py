import sys, json; sys.path.insert(0,"@V15_WORK@/work/repl-I")
import numpy as np, repl_crypto_trend_ensemble as T, repl_crypto_eth_btc_relmom as E
from figures import nw
W="@V15_WORK@"; ROOT=W+"/dev"; D=lambda n: str(np.datetime64(int(n),"D")); Y=lambda a: a.astype("datetime64[D]").astype("datetime64[Y]").astype(int)+1970
def load(tid):
    z=np.load(f"{W}/registry/vec/{tid}.npz"); return z["dates"].astype(int),z["net"].astype(float),z["excess"].astype(float),z["traded"]
PER={"2014-2017":(2014,2017),"2018-2019":(2018,2019),"2020-2021":(2020,2021),"all from 2014":(2014,2021)}; out={}
for nm,mod,tid,al in (("crypto_trend_ensemble",T,"dev-2e293fe0842198bf-cb8710d3",dict(history="own")),("crypto_eth_btc_relmom",E,"dev-1ecdf4e4d426bdfe-e9f1b835",dict(pair_vol="own_beta_end"))):
    d,net,ex,tr=load(tid); ok=~np.isnan(net); y=Y(d); base=mod.run(ROOT); mine=dict(zip(base["dates"].tolist(),base["net"])); print("\n==",nm); out[nm]={}
    for p,(a,b) in PER.items():
        m=(y>=a)&(y<=b)&ok; mm=(Y(base["dates"])>=a)&(Y(base["dates"])<=b); com=[x for x in d[m].tolist() if x in mine]; tt=dict(zip(d.tolist(),net)); g=np.array([tt[x]-mine[x] for x in com])
        xs=base["net"]-base["bench"]; q=dict(theirs_days=int(m.sum()),mine_days=int(mm.sum()),theirs_flag=int(tr[m].sum()),mine_trades=int(base["traded"][mm].sum()),theirs_net=round(net[m].mean(),3),mine_net=round(base["net"][mm].mean(),3),theirs_excess=round(ex[m].mean(),3),mine_excess=round(xs[mm].mean(),3),theirs_t=round(nw(ex[m]),2),mine_t=round(nw(xs[mm]),2),
            common=len(com),over_01=int((np.abs(g)>.1).sum()),largest=round(float(np.abs(g).max()),2),largest_day=D(com[int(np.abs(g).argmax())]),mean_gap=round(float(g.mean()),3),corr=round(float(np.corrcoef([tt[x] for x in com],[mine[x] for x in com])[0,1]),5)); out[nm][p]=q; print("  ",p,q)
    v=mod.run(ROOT,**al); vm=dict(zip(v["dates"].tolist(),v["net"])); left=[(D(x),round(tt[x],2),round(vm[x],2)) for x in d[ok].tolist() if x in vm and abs(tt[x]-vm[x])>.1]; g=np.array([tt[x]-vm[x] for x in d[ok].tolist() if x in vm])
    print("  with",al,": days over 0.1 bp",len(left),"mean net",v["net"].mean().round(3),"typical gap on the other days",np.median(np.abs(g)),"left over (theirs, mine):",left[:20]); out[nm]["after_alignment"]=dict(option=al,over_01=len(left),left=left,mean_net=float(v["net"].mean()))
    print("   records only theirs, from 2014:",[(D(x),round(tt[x],2)) for x in d[ok&(y>=2014)].tolist() if x not in mine])
json.dump(out,open(W+"/work/repl-I/comparison.json","w"),indent=1)
