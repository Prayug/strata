import numpy as np, json
R="@V15_WORK@"; D=R+"/work/repl-A"
def al(own,first):
    a=np.load(own); b=np.load(f"{R}/registry/vec/{first}.npz")
    da=a["dates"].astype("datetime64[D]").astype(int); db=b["dates"].astype(int)
    print("days mine",da.size,"first",db.size,"common",np.intersect1d(da,db).size,"only mine",[str(np.datetime64(int(x),"D")) for x in np.setdiff1d(da,db)][:30],"only first",[str(np.datetime64(int(x),"D")) for x in np.setdiff1d(db,da)][:30])
    c,ia,ib=np.intersect1d(da,db,return_indices=True)
    return a,b,c.astype("datetime64[D]"),ia,ib
def rep(name,m,f):
    d=m-f; ok=np.isfinite(d); print(f"  {name}: common finite {ok.sum()}, mean mine {m[ok].mean():.5f} first {f[ok].mean():.5f}; max abs diff {np.abs(d[ok]).max():.5f}; days >0.1 bp {(np.abs(d[ok])>0.1).sum()}, >0.01 {(np.abs(d[ok])>0.01).sum()}; NaN mine only {(np.isnan(m)&~np.isnan(f)).sum()}, first only {(~np.isnan(m)&np.isnan(f)).sum()}")
    return d
print("== BOND"); a,b,c,ia,ib=al(D+"/own_bond.npz","dev-7656cc83daae04ed-539cf9a4")
mn,fn=a["net"][ia],b["net"][ib]; mt,ft=a["traded"][ia],b["traded"][ib]; me=mn-a["bench"][ia]; fe=b["excess"][ib]
print("  traded flags mine",mt.sum(),"first",ft.sum(),"differ",(mt!=ft).sum(),[str(x) for x in c[mt!=ft]][:20])
d=rep("net",mn,fn); e=rep("excess",me,fe)
i=np.argsort(-np.abs(np.nan_to_num(d)))[:25]
for q in i: print("   ",c[q],"mine",round(mn[q],3),"first",round(fn[q],3),"d",round(d[q],3),"tr",mt[q],ft[q],"mine gross ex",round(a["ex_bond"][ia][q],3))
print("  first NaN on",[str(x) for x in c[np.isnan(fn)]])
print("== EURO"); a,b,c,ia,ib=al(D+"/own_euro.npz","dev-f4fb874d4de38b6d-8c74ed16")
mn,fn=a["net"][ia],b["net"][ib]; mt,ft=a["traded"][ia],b["traded"][ib]; me=mn-a["bench"][ia]; fe=b["excess"][ib]
print("  traded flags mine",mt.sum(),"first",ft.sum(),"differ",(mt!=ft).sum(),[str(x) for x in c[mt!=ft]][:20])
d=rep("net",mn,fn); e=rep("excess",me,fe)
i=np.argsort(-np.abs(np.nan_to_num(d)))[:12]
for q in i: print("   ",c[q],"mine",round(mn[q],4),"first",round(fn[q],4),"d",round(d[q],4),"tr",mt[q],ft[q])
i=np.argsort(-np.abs(np.nan_to_num(e)))[:12]
for q in i: print("   excess",c[q],"mine",round(me[q],3),"first",round(fe[q],3),"net",round(mn[q],3),round(fn[q],3))
