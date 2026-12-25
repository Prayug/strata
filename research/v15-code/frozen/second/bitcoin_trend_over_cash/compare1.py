import numpy as np
W="@V15_WORK@"; O=W+"/work/repl-I/"
D=lambda n: str(np.datetime64(int(n),"D"))
for nm,tid in (("crypto_trend_ensemble","dev-2e293fe0842198bf-cb8710d3"),("crypto_eth_btc_relmom","dev-1ecdf4e4d426bdfe-e9f1b835")):
    z=np.load(f"{W}/registry/vec/{tid}.npz",allow_pickle=False); print("\n==",nm,{k:(z[k].shape,z[k].dtype) for k in z.files})
    d=z["dates"]; d=d.astype("datetime64[D]").astype(int) if d.dtype.kind=="M" else d.astype(int); net=z["net"].astype(float); ex=z["excess"].astype(float); tr=z["traded"]
    m=np.load(O+f"mine_{nm}.npz"); md,mn=m["dates"].astype(int),m["net"]
    print("theirs",D(d[0]),D(d[-1]),len(d),"traded",int((tr!=0).sum()),"mean net",net.mean().round(3),"mean excess",ex.mean().round(3),"| mine",D(md[0]),D(md[-1]),len(md),"traded",int(m["traded"].sum()),"mean net",mn.mean().round(3))
    print("holes in their dates",int((np.diff(d)!=1).sum()),"nan net",int(np.isnan(net).sum()),"zeros",int((net==0).sum()),"first rows",[(D(a),round(b,2)) for a,b in zip(d[:4],net[:4])])
    a=dict(zip(d,net)); b=dict(zip(md,mn))
    for lag in (-2,-1,0,1,2):
        for lab,lo,hi in (("before 2016",0,16801),("from 2016",16801,10**6)):
            c=[x for x in md if lo<=x<hi and x+lag in a]
            if len(c)>50: u=np.array([a[x+lag] for x in c]); v=np.array([b[x] for x in c]); print(f"   shift {lag:+d} {lab}: n {len(c)} corr {np.corrcoef(u,v)[0,1]:.4f} mean gap {np.mean(u-v):+.3f} max gap {np.abs(u-v).max():.1f} days over 0.1 bp {(np.abs(u-v)>.1).sum()} over 1 bp {(np.abs(u-v)>1).sum()}")
    print("   dates only theirs",[D(x) for x in d if x not in b][:12],"count",sum(x not in b for x in d),"| only mine",[D(x) for x in md if x not in a][:12],"count",sum(x not in a for x in md))
