import importlib.util, numpy as np
H="@V15_WORK@/work/repl-O/"; S="@V15_WORK@"
s=importlib.util.spec_from_file_location("r",H+"repl_yen_tokyo_fix.py"); r=importlib.util.module_from_spec(s); s.loader.exec_module(r)
for f,g,i in (("first",r.run,"dev-98aaad92d27efd16-93fa4559"),("second",r.run_second,"dev-ec6c46dd223a8a36-37112588")):
    q=g(S+"/dev",ext_splits=("dev",)); a=np.load(H+f"mine_{f}.npz"); b=np.load(S+"/registry/vec/"+i+".npz")
    same=np.array_equal(np.nan_to_num(q["net"]),a["net"]) and np.array_equal(q["traded"],a["traded"]) and np.array_equal(q["bench"],a["bench"])
    m=q["traded"]; x=dict(zip(q["dates"][m].tolist(),q["net"][m])); y=dict(zip(b["dates"][b["traded"]].tolist(),b["net"][b["traded"]])); c=sorted(set(x)&set(y))
    nan_m=set(q["dates"][np.isnan(q["net"])].tolist()); nan_t=set(b["dates"][np.isnan(b["net"])].tolist())
    print(f,"handed-in file equals the figures saved before the comparison:",same,"| trades",len(x),len(y),"common",len(c),"largest gap on common %.4f"%max(abs(x[k]-y[k]) for k in c),"| mean %.4f %.4f"%(np.mean(list(x.values())),np.mean(list(y.values()))),"| per day of own calendar %.4f %.4f"%(np.nanmean(q["net"]),np.nanmean(b["net"])),"| missing days mine",len(nan_m),"theirs",len(nan_t),"same:",nan_m==nan_t,"| trade list",len(q["trades"]),"keys",list(q)[:6])
print(q["trades"][0])
