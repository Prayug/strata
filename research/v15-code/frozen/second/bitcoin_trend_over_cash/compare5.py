import sys; sys.path.insert(0,"@V15_WORK@/work/repl-I")
import numpy as np, repl_crypto_trend_ensemble as T, repl_crypto_eth_btc_relmom as E
W="@V15_WORK@"; ROOT=W+"/dev"
for mod,tid,size in ((T,"dev-2e293fe0842198bf-cb8710d3","weight"),(E,"dev-1ecdf4e4d426bdfe-e9f1b835","size")):
    z=np.load(f"{W}/registry/vec/{tid}.npz"); r=mod.run(ROOT); f=dict(zip(z["dates"].astype(int).tolist(),z["traded"].tolist())); t=np.array([f[int(x)] for x in r["dates"]]); hold=np.abs(r[size])>1e-12
    print(mod.__name__,"common days",len(t),"their flag",int(t.sum()),"I hold a position",int(hold.sum()),"flag equals holding on",int((t==hold).sum()),"| I place an order",int(r["traded"].sum()))
n,d=z["net"],z["dates"]; g=lambda a,b:round(float(n[(d>=a)&(d<=b)].sum()),2); r=E.run(ROOT,pair_vol="own_beta_end"); q=r["dates"]; print("pair, 11 to 13 Jan 2018 summed: theirs",g(17542,17544),"mine aligned",round(float(r["net"][(q>=17542)&(q<=17544)].sum()),2))
