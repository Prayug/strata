import numpy as np
H="@V15_WORK@/work/repl-O/"; S="@V15_WORK@/registry/vec/"
D=lambda k:str(np.datetime64(int(k),"D"))
for f,i in (("first","dev-98aaad92d27efd16-93fa4559"),("second","dev-ec6c46dd223a8a36-37112588")):
    a=np.load(H+f"mine_{f}.npz"); b=np.load(S+i+".npz"); ad=a["dates"]; bd=b["dates"]; k=np.intersect1d(ad[a["traded"]],bd[b["traded"]]); ia=np.searchsorted(ad,k); ib=np.searchsorted(bd,k)
    bench=(b["net"]-b["excess"])[ib]; G=a["gross"]; wa=(ad+3)%7; st=a["settle"]
    for nm,sel0 in (("same weekday, not settlement",a["other"]),("same weekday, all",(wa>=1)&(wa<=4)&np.isfinite(G))):
        r=np.zeros(len(ad)); c=np.zeros(len(ad))
        for w in range(1,5):
            s=sel0&(wa==w); q=np.where(s,np.nan_to_num(G),0); cs=np.cumsum(q)-q; cn=np.cumsum(s)-s; m=wa==w; r[m]=(cs/np.maximum(cn,1))[m]; c[m]=cn[m]
        z=np.abs(r[ia]-bench); nz=bench!=0
        print(f,nm,"mean %.4f"%r[ia].mean(),"| largest distance where theirs is not zero %.4f"%z[nz].max(),"| median %.5f"%np.median(z[nz]),"| theirs zero on",int((~nz).sum()),"trades up to",D(k[~nz].max()),"with at most",int(c[ia][~nz].max()),"earlier days; smallest count when not zero",int(c[ia][nz].min()))
