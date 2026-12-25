import json, numpy as np
H="@V15_WORK@/work/repl-O/"; V="@V15_WORK@/registry/vec/"
for f,i in (("first","dev-98aaad92d27efd16-93fa4559"),("second","dev-ec6c46dd223a8a36-37112588")):
    a=np.load(H+f"mine_{f}.npz"); b=np.load(V+i+".npz",allow_pickle=False); print("=====",f,i,{k:(b[k].shape,str(b[k].dtype)) for k in b.files})
    bd=b["dates"]; bd=bd.astype("datetime64[D]").astype(np.int64) if bd.dtype.kind=="M" else bd.astype(np.int64)
    ad=a["dates"].astype(np.int64); D=lambda k:str(np.datetime64(int(k),"D"))
    bt=b["traded"].astype(bool); at=a["traded"]; bn=b["net"].astype(float); an=a["net"]
    print("days mine",len(ad),D(ad[0]),D(ad[-1]),"| first",len(bd),D(bd[0]),D(bd[-1])); print("trades mine",at.sum(),"first",bt.sum())
    print("days only in mine",[D(x) for x in np.setdiff1d(ad,bd)][:20],len(np.setdiff1d(ad,bd)),"| only in theirs",[D(x) for x in np.setdiff1d(bd,ad)][:20],len(np.setdiff1d(bd,ad)))
    print("nan in theirs",int(np.isnan(bn).sum()))
    u=np.union1d(ad,bd); x=np.zeros(len(u)); y=x.copy(); tx=np.zeros(len(u),bool); ty=tx.copy(); ex=x.copy(); ey=x.copy()
    ix=np.searchsorted(u,ad); iy=np.searchsorted(u,bd); x[ix]=an; tx[ix]=at; y[iy]=np.nan_to_num(bn); ty[iy]=bt
    ey[iy]=np.nan_to_num(b["excess"].astype(float)); er=np.zeros(len(u)); er[ix]=an-a["bench_run"]; ex[ix]=an-a["bench"]
    print("mean net a trade: mine %.4f theirs %.4f"%(x[tx].mean(),y[ty].mean()),"| a day: mine %.4f theirs %.4f"%(an.mean(),np.nanmean(bn)))
    print("mean excess a trade: theirs %.4f | mine same-year other days %.4f | mine running mean of all earlier days %.4f"%(ey[ty].mean(),ex[tx].mean(),er[tx].mean()))
    d=np.abs(x-y); k=d>0.1; print("days that differ by more than 0.1 bp:",int(k.sum()),"largest %.3f bp"%d.max(),"on",D(u[d.argmax()]))
    print("  traded only by me",[(D(u[j]),round(x[j],2)) for j in np.flatnonzero(tx&~ty)],"\n  traded only by them",[(D(u[j]),round(y[j],2)) for j in np.flatnonzero(ty&~tx)])
    both=tx&ty; z=x[both]-y[both]; print("  both traded",int(both.sum()),"largest difference %.6f"%np.abs(z).max(),"mean %.6f"%z.mean(),"over 0.1:",[(D(u[both][j]),round(x[both][j],3),round(y[both][j],3)) for j in np.flatnonzero(np.abs(z)>0.1)][:40])
    t2=[0.001,0.01,0.05]; print("  differences above",{q:int((np.abs(z)>q).sum()) for q in t2})
