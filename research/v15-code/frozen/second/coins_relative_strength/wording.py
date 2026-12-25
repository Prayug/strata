import importlib.util, numpy as np
B="@V15_WORK@/"; W=B+"work/repl-Q/"
sp=importlib.util.spec_from_file_location("r",W+"repl_coins_relative_strength.py"); R=importlib.util.module_from_spec(sp); sp.loader.exec_module(R)
f=np.load(B+"registry/vec/dev-1d8c06846903a3fa-acf98588.npz"); fb=f["net"]-f["excess"]
o=np.load(W+"own_daily.npz"); a=R.run(B+"dev"); x=a["net"]-a["bench"]; t=lambda v:v.mean()/v.std(ddof=1)*len(v)**.5
print("file after the added flag gives the frozen figures:",np.array_equal(o["net"],a["net"]),np.array_equal(o["bench"],a["bench"]),"in_coins equals first's traded:",np.array_equal(a["in_coins"],f["traded"]))
print("against first: net max",np.abs(a["net"]-f["net"]).max(),"bench max",np.abs(a["bench"]-fb).max(),"on",str(a["dates"][np.abs(a["bench"]-fb).argmax()]),"mean excess mine",x.mean(),"first",f["excess"].mean())
def show(nm,b): y=b["net"]-b["bench"]; print("%-55s net %.3f bench %.3f excess %.3f | largest day net %.1f"%(nm,b["net"].mean(),b["bench"].mean(),y.mean(),np.abs(b["net"]-a["net"]).max()))
show("mine",a)
base=R.load
def dbl(*z):
    d,n,p,c,r,i=base(*z); c=c.copy(); k=(d>=np.datetime64("2017-07-15"))&(d<=np.datetime64("2019-04-22")); c[k,n.index("bnb")]*=2; return d,n,p,c,r,i
R.load=dbl; show("BNB's two rows added (its value counted twice)",R.run(B+"dev")); R.load=base
dec=R.decide; R.decide=lambda s,P,C: dec(s,R.carry(P),C); show("a coin whose price has ended keeps its place on the list",R.run(B+"dev")); R.decide=dec
tw=np.mean([l["coins"] for l in a["lists"]]); print("amount: daily drifted",a["amount"],"weekly targets",tw)
i0=0; c=a["cost"]/1e4; g=(1+(a["net"]/1e4))/(1-c)-1; print("cost added instead of multiplied: mean change",(c*g).mean()*1e4,"largest day",np.abs(c*g).max()*1e4)
yr=a["dates"].astype("datetime64[Y]").astype(int)+1970
for lo,hi in ((2016,2017),(2018,2021),(2018,2020)):
    k=(yr>=lo)&(yr<=hi); print(lo,hi,"excess %.2f t %.2f share of the sum %.2f"%(x[k].mean(),t(x[k]),x[k].sum()/x.sum()))
