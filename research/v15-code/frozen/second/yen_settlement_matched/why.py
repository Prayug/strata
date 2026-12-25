import json, numpy as np
H="@V15_WORK@/work/repl-O/"; S="@V15_WORK@/registry/"
D=lambda k:str(np.datetime64(int(k),"D"))
for f,i in (("first","dev-98aaad92d27efd16-93fa4559"),("second","dev-ec6c46dd223a8a36-37112588")):
    a=np.load(H+f"mine_{f}.npz"); b=np.load(S+"vec/"+i+".npz"); ad=a["dates"]; bd=b["dates"]; at=a["traded"]; bt=b["traded"]
    print("=====",f); wd=(bd+3)%7; allw=np.arange(bd[0],bd[-1]+1); allw=allw[(allw+3)%7<5]
    print("their days are every Monday to Friday:",np.array_equal(allw,bd)); print("their NaN days",[D(x) for x in bd[np.isnan(b["net"])]])
    k=np.intersect1d(ad[at],bd[bt]); ia=np.searchsorted(ad,k); ib=np.searchsorted(bd,k)
    if f=="first":
        g=a["gross"][ia]; print("cost of the exit on the exit notional explains the difference: largest rest %.2e bp"%np.abs(g-0.6-0.6*(1+g/1e4)-b["net"][ib]).max())
        bench=(b["net"]-b["excess"])[ib]; print("their bench on trade days: mean %.4f first %s last %s"%(bench.mean(),np.round(bench[:4],3),np.round(bench[-3:],3)))
        G=a["gross"]; wa=(ad+3)%7; mid=(wa>=1)&(wa<=4); st=a["settle"]; ok=np.isfinite(G)
        def running(sel,cost=0.0,excl_self=True,minn=0):
            s=np.where(sel,np.nan_to_num(G)-cost,0); c=np.cumsum(sel)-sel; q=np.cumsum(s)-s; return np.where(c>minn,q/np.maximum(c,1),0)[ia]
        for nm,sel in (("all earlier Tue-Fri business days",mid&ok),("earlier other Tue-Fri business days",mid&ok&~st),("earlier settlement days",mid&ok&st)):
            for c in (0,1.2):
                r=running(sel,c); print("  %-40s cost %.1f mean %.4f  largest distance to theirs %.3f, last 500 trades %.4f"%(nm,c,r.mean(),np.abs(r-bench).max(),np.abs(r-bench)[-500:].max()))
    # their excess on days without a trade
    e=b["excess"]; print("their excess on days without a trade: not zero on",int((np.nan_to_num(e[~bt])!=0).sum()))
for l in open(S+"trials.jsonl"):
    if "dev-98aaad92d27efd16-93fa4559" in l or "dev-ec6c46dd223a8a36-37112588" in l:
        d=json.loads(l)
        if d["id"] in("dev-98aaad92d27efd16-93fa4559","dev-ec6c46dd223a8a36-37112588"): print(json.dumps(d["spec"])); print(json.dumps(d["metrics"])[:3500])
