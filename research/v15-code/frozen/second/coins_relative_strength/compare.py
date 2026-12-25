import numpy as np, json
B="@V15_WORK@/"; W=B+"work/repl-Q/"
f=np.load(B+"registry/vec/dev-1d8c06846903a3fa-acf98588.npz",allow_pickle=False)
for k in f.files: print(k,f[k].dtype,f[k].shape,f[k][:4],f[k][-2:])
o=np.load(W+"own_daily.npz")
fd=f["dates"]; fd=fd.astype("datetime64[D]") if fd.dtype.kind=="M" else fd.astype(int).astype("datetime64[D]")
net,exc=f["net"].astype(float),f["excess"].astype(float); ben=net-exc
print("first:",len(net),fd[0],fd[-1],"mean net",net.mean(),"excess",exc.mean(),"bench",ben.mean(),"traded",f["traded"].sum(),"t net",net.mean()/net.std(ddof=1)*len(net)**.5,"t exc",exc.mean()/exc.std(ddof=1)*len(net)**.5)
print("mine :",len(o["net"]),o["dates"][0],o["dates"][-1],"mean net",o["net"].mean(),"excess",(o["net"]-o["bench"]).mean(),"bench",o["bench"].mean(),"traded",o["traded"].sum())
print("first record, first rows",[(str(d),round(a,3),round(b,3),t) for d,a,b,t in zip(fd[:10],net[:10],ben[:10],f["traded"][:10])])
print("mine first rows",[(str(d),round(a,3),round(b,3),bool(t)) for d,a,b,t in zip(o["dates"][:10],o["net"][:10],o["bench"][:10],o["traded"][:10])])
c,i,j=np.intersect1d(fd,o["dates"],return_indices=True)
print("common days",len(c),"only first",[str(x) for x in np.setdiff1d(fd,o["dates"])][:5],"only mine",[str(x) for x in np.setdiff1d(o["dates"],fd)][:5])
for nm,x,y in (("net",net[i],o["net"][j]),("bench",ben[i],o["bench"][j]),("excess",exc[i],(o["net"]-o["bench"])[j])):
    d=x-y; k=np.argsort(-np.abs(d))[:12]
    wd=(c.astype(int)+3)%7
    print(nm,"corr",np.corrcoef(x,y)[0,1],"mean first-mine",d.mean(),"max abs",np.abs(d).max(),"days >0.1bp",(np.abs(d)>.1).sum(),">1bp",(np.abs(d)>1).sum(),">10bp",(np.abs(d)>10).sum(),"by weekday Mon..Sun",[int((np.abs(d[wd==q])>.1).sum()) for q in range(7)])
    print("   ",[(str(c[q]),"MonTueWedThuFriSatSun"[3*wd[q]:3*wd[q]+3],round(x[q],2),round(y[q],2),round(d[q],2)) for q in k])
