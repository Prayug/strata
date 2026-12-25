import numpy as np
H="@V15_WORK@/work/repl-O/"; S="@V15_WORK@/registry/vec/"
D=lambda k:str(np.datetime64(int(k),"D"))
a=np.load(H+"mine_first.npz"); b=np.load(S+"dev-98aaad92d27efd16-93fa4559.npz"); ad=a["dates"]; bd=b["dates"]; k=np.intersect1d(ad[a["traded"]],bd[b["traded"]]); ia=np.searchsorted(ad,k); ib=np.searchsorted(bd,k)
bench=(b["net"]-b["excess"])[ib]; G=a["gross"]; wa=(ad+3)%7
def run(sel0,byw=True):
    r=np.zeros(len(ad)); c=np.zeros(len(ad)); P=0
    for w in range(1,5):
        s=sel0&(wa==w) if byw else sel0; q=np.where(s,np.nan_to_num(G),0); cs=np.cumsum(q)-q; cn=np.cumsum(s)-s; m=wa==w; r[m]=(cs/np.maximum(cn,1))[m]; c[m]=cn[m]
    return r[ia],c[ia]
r,c=run(a["other"]); r2,c2=run(a["other"],False); z=np.abs(r-bench); far=z>1e-3
print("agree within 0.001 on",int((~far).sum()),"of",len(k),"| the others by year",dict(zip(*[x.tolist() for x in np.unique(np.array([int(D(x)[:4]) for x in k[far]]),return_counts=True)])))
print("last far",D(k[far].max())," counts of earlier days when far: min",c[far].min(),"max",c[far].max(),"| when near: min",c[~far].min())
for j in np.flatnonzero(far)[:45:4]: print(D(k[j]),"wd",int(wa[ia][j]),"theirs %.3f same weekday %.3f (%d) all weekdays %.3f (%d)"%(bench[j],r[j],c[j],r2[j],c2[j]))
z2=np.abs(r2-bench); print("in the far group, distance to the all-weekday mean: median %.4f max %.4f"%(np.median(z2[far]),z2[far].max()))
