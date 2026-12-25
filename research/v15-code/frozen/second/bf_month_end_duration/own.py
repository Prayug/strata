import sys, json, time, hashlib, numpy as np
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_bf_month_end_duration as B, repl_eurusd_moved_fixing as E
def st(x):
    x=np.asarray(x,float); x=x[np.isfinite(x)]
    return {"n":int(x.size),"mean":round(float(x.mean()),4),"sd":round(float(x.std(ddof=1)),3),"t":round(float(x.mean()/x.std(ddof=1)*np.sqrt(x.size)),2),"sum":round(float(x.sum()),1),"hit":round(float((x>0).mean()),3)}
out={"made":time.strftime("%Y-%m-%d %H:%M:%S")}
b=B.run(R+"/dev"); y=b["dates"].astype("datetime64[Y]").astype(int)+1970
tm=np.array([int(t["month"][:4]) for t in b["trades"]]); tn=np.array([t["net"] for t in b["trades"]]); tb=np.array([t["bench"] for t in b["trades"]]); tg=np.array([t["gross"] for t in b["trades"]])
o={"first":str(b["dates"][0]),"last":str(b["dates"][-1]),"days":int(b["dates"].size),"trades":len(b["trades"]),"skipped":b["skipped"],"yield_rows_missing":b["yield_rows_missing"]}
for lo,hi in ((1981,2021),(1982,2021),(1990,2021),(1994,2021),(2000,2021),(2004,2021),(2010,2021),(2016,2021),(1982,1999),(2000,2009),(2010,2015)):
    m=(tm>=lo)&(tm<=hi); k=(y>=lo)&(y<=hi)
    o[f"{lo}-{hi}"]={"per_trade_net":st(tn[m]),"per_trade_gross":st(tg[m]),"per_trade_control":st(tb[m]),"per_trade_net_minus_control":st(tn[m]-tb[m]),"per_day_net_mean":round(float(b["net"][k].mean()),4),"days":int(k.sum())}
o["by_year"]={int(q):[int((tm==q).sum()),round(float(tn[tm==q].mean()),2),round(float(tb[tm==q].mean()),2)] for q in np.unique(tm)}
out["bond"]=o
e=E.run(R+"/dev"); y=e["dates"].astype("datetime64[Y]").astype(int)+1970; ok=e["traded"]
li=np.array([t["late_in"] for t in e["trades"]]); lo_=np.array([t["late_out"] for t in e["trades"]])
o={"first":str(e["dates"][0]),"last":str(e["dates"][-1]),"weekdays":int(e["dates"].size),"trades":int(ok.sum()),"missing":len(e["missing"]),"missing_list":e["missing"],"exposure":e["exposure"],
   "late_fill_in":{int(a):int(c) for a,c in zip(*np.unique(li,return_counts=True))},"late_fill_out":{int(a):int(c) for a,c in zip(*np.unique(lo_,return_counts=True))}}
for lo,hi in ((2010,2021),(2010,2015),(2016,2021),(2012,2021)):
    k=(y>=lo)&(y<=hi); o[f"{lo}-{hi}"]={"net":st(e["net"][k]),"gross":st(e["gross"][k]),"bench":st(e["bench"][k&ok]),"net_minus_bench":st((e["net"]-e["bench"])[k])}
o["by_year"]={int(q):st(e["net"][y==q]) for q in np.unique(y)}
out["euro"]=o
np.savez_compressed(D+"/own_bond.npz",dates=b["dates"],net=b["net"],bench=b["bench"],traded=b["traded"],ex_bond=b["ex_bond"],bond=b["bond"],bill=b["bill"])
np.savez_compressed(D+"/own_euro.npz",dates=e["dates"],net=e["net"],bench=e["bench"],traded=e["traded"],gross=e["gross"])
json.dump(b["trades"],open(D+"/own_bond_trades.json","w")); json.dump(e["trades"],open(D+"/own_euro_trades.json","w"))
out["sha256"]={f:hashlib.sha256(open(f"{D}/{f}","rb").read()).hexdigest()[:16] for f in ("repl_bf_month_end_duration.py","repl_eurusd_moved_fixing.py")}
json.dump(out,open(D+"/own_figures.json","w"),indent=1); print(json.dumps(out,indent=1))
