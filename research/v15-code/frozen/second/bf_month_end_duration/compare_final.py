import json, numpy as np, sys
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_bf_month_end_duration as B
out={}
# ---------- bond
b=np.load(f"{R}/registry/vec/dev-7656cc83daae04ed-539cf9a4.npz"); r=B.run(R+"/dev"); d=r["dates"]; ib=np.searchsorted(d,b["dates"].astype("datetime64[D]"))
fn=np.full(d.size,np.nan); fn[ib]=b["net"]; fe=np.full(d.size,np.nan); fe[ib]=b["excess"]; ft=np.zeros(d.size,bool); ft[ib]=b["traded"]; q=np.isfinite(fn); me=r["net"]-r["bench"]
shift=np.zeros(d.size); cal=np.zeros(d.size,bool); per=[]
for t in r["trades"]:
    i,j=np.searchsorted(d,np.datetime64(t["entry"])),np.searchsorted(d,np.datetime64(t["exit"])); shift[i]+=B.COST_SIDE; shift[i+1]-=B.COST_SIDE
    k=np.flatnonzero(d.astype("datetime64[M]")==np.datetime64(t["month"])); per.append((t["month"],t["net"],np.nansum(fn[k])))
    if t["month"] in ("1985-09","1994-04"): cal[k]=True
raw=r["net"]-fn; adj=raw+shift
runs=int((ft&~np.r_[False,ft[:-1]]).sum())
o={"days_mine":int(d.size),"days_first":int(b["dates"].size),"held_days_mine":int(r["traded"].sum()),"held_days_first":int(ft.sum()),"trades_mine":len(r["trades"]),"trades_first":runs,"mean_net_per_day_common":[float(r["net"][q].mean()),float(fn[q].mean())],
   "mean_net_per_trade":[float(np.mean([p[1] for p in per])),float(np.mean([p[2] for p in per]))],"mean_excess_per_day":[float(np.nanmean(me[q])),float(fe[q].mean())],"largest_daily_diff":[float(np.nanmax(np.abs(raw))),str(d[np.nanargmax(np.abs(raw))])],
   "days_over_0.1":int((np.abs(raw[q])>0.1).sum()),"class_cost_day":int((q&(np.abs(raw)>0.1)&(shift!=0)&~cal).sum()),"class_calendar":int((q&(np.abs(raw)>0.1)&cal).sum()),"class_pricing_only":int((q&(np.abs(raw)>0.1)&(shift==0)&~cal).sum()),
   "after_moving_cost_and_dropping_calendar_months":{"days_over_0.1":int((np.abs(adj[q&~cal])>0.1).sum()),"max":float(np.nanmax(np.abs(adj[q&~cal]))),"max_since_2000":float(np.nanmax(np.abs(adj[q&~cal&(d>=np.datetime64("2000-01-01"))]))),"max_since_2010":float(np.nanmax(np.abs(adj[q&~cal&(d>=np.datetime64("2010-01-01"))])))}}
for lo in (2000,2010,2016): k=[p for p in per if int(p[0][:4])>=lo]; o[f"per_trade_since_{lo}"]=[len(k),float(np.mean([p[1] for p in k])),float(np.mean([p[2] for p in k])),float(max(abs(p[1]-p[2]) for p in k))]
o["trades_over_0.1"]=[(p[0],round(p[1],2),round(p[2],2)) for p in per if abs(p[1]-p[2])>1]; out["bond"]=o
# ---------- euro
a=np.load(D+"/own_euro.npz"); b=np.load(f"{R}/registry/vec/dev-f4fb874d4de38b6d-8c74ed16.npz"); da=a["dates"].astype("datetime64[D]").astype(int); c,ia,ib=np.intersect1d(da,b["dates"],return_indices=True)
m,f=a["net"][ia],b["net"][ib]; k=np.isfinite(m)&np.isfinite(f); mb,fb=a["bench"][ia],b["net"][ib]-b["excess"][ib]; kb=k&np.isfinite(mb)&np.isfinite(fb)
out["euro"]={"weekdays_mine":int(da.size),"days_first":int(b["dates"].size),"days_only_mine":[str(np.datetime64(int(x),"D")) for x in np.setdiff1d(da,b["dates"])],"trades":[int(a["traded"].sum()),int(b["traded"].sum())],"missing_mine":int(np.isnan(a["net"]).sum()),"missing_first":int(np.isnan(b["net"]).sum()),
   "mean_net":[float(m[k].mean()),float(f[k].mean())],"largest_diff":float(np.abs(m[k]-f[k]).max()),"days_over_0.1":int((np.abs(m[k]-f[k])>0.1).sum()),"mean_excess":[float((m-mb)[kb].mean()),float((f-fb)[kb].mean())],
   "benchmark_days_over_0.1":int((np.abs(mb-fb)[kb]>0.1).sum()),"benchmark_largest_diff":float(np.abs(mb-fb)[kb].max()),"benchmark_zero_on_traded_days_first":int((b["traded"][ib]&(fb==0)).sum()),"benchmark_corr":float(np.corrcoef(mb[kb],fb[kb])[0,1])}
json.dump(out,open(D+"/comparison.json","w"),indent=1); print(json.dumps(out,indent=1))
