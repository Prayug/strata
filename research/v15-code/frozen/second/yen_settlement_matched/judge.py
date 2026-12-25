"""Stress and concentration, development years only. Nothing here changes the rule."""
import importlib.util, json, numpy as np, polars as pl
H="@V15_WORK@/work/repl-O/"; S="@V15_WORK@"
s=importlib.util.spec_from_file_location("r",H+"repl_yen_tokyo_fix.py"); r=importlib.util.module_from_spec(s); s.loader.exec_module(r)
_run=r.run; r.run=lambda *a,**k:(lambda q:{**q,"dates":q["dates"].astype("datetime64[D]")})(_run(*a,**k))
R=S+"/dev"; T=lambda x: x.mean()/x.std(ddof=1)*len(x)**.5
t,px=r._table(R,("dev",)); r._table=lambda *a,**k:(t,px)          # read the table once
q=r.run(R); m=q["traded"]; x=q["net"][m]; dd=q["dates"][m]; wd=r._wd(dd); yr=dd.astype("datetime64[Y]").astype(int)+1970
o=q["other"]; og=q["gross"][o]; oy=q["dates"][o].astype("datetime64[Y]").astype(int)+1970
p=lambda *a:print(*a)
p("== late fills (min late: net mean first form, trades | second form)")
for a,b in ((0,0),(1,0),(2,0),(3,0),(5,0),(0,1),(0,2),(0,3),(0,5),(1,1),(2,2),(5,5)):
    u=r.run(R,shift_in=a,shift_out=b); z=u["net"][u["traded"]]; v=r.run(R,form="second",shift_in=a,shift_out=b); w=v["net"][v["traded"]]
    p(f"entry +{a} exit +{b}: {z.mean():.2f} (n {len(z)}, t {T(z):.2f}) | second {w.mean():.2f} (n {len(w)})")
p("== allowed wait for a first quote"); 
for l in (0,1,2,5,10,30):
    u=r.run(R,late=l); z=u["net"][u["traded"]]; v=r.run(R,form="second",late=l); p(f"late<={l}: n {len(z)} net {z.mean():.3f} skipped {len(u['skipped'])} | second net {v['net'][v['traded']].mean():.3f} without buy-back quote {len(v['no_buy_back_quote'])}")
p("== eras"); 
for a,b in ((2010,2013),(2014,2017),(2018,2021),(2019,2021),(2016,2021)):
    k=(yr>=a)&(yr<=b); g=x[k]+1.2; h=og[(oy>=a)&(oy<=b)]; p(a,b,"n",k.sum(),"net %.2f t %.2f"%(x[k].mean(),T(x[k])),"other gross %.2f"%h.mean(),"gross diff %.2f t %.2f"%(g.mean()-h.mean(),(g.mean()-h.mean())/(g.var(ddof=1)/len(g)+h.var(ddof=1)/len(h))**.5),"net at 1.0 bp a side %.2f, 1.5: %.2f"%(x[k].mean()-.8,x[k].mean()-1.8))
p("== biggest days"); i=np.argsort(x)
p("best",[(str(dd[j]),round(float(x[j]),1)) for j in i[::-1][:12]]); p("worst",[(str(dd[j]),round(float(x[j]),1)) for j in i[:12]])
for k in (5,10,20,39): p(f"without the best {k}: {np.sort(x)[:-k].mean():.2f}, without the best and worst {k}: {np.sort(x)[k:-k].mean():.2f}")
p("share of the sum from the best 10: %.2f"%(np.sort(x)[-10:].sum()/x.sum()))
p("== weekday (Tue..Fri)",[(int(w),int((wd==w).sum()),round(float(x[wd==w].mean()),2),"other",round(float(og[r._wd(q['dates'][o])==w].mean()),2)) for w in (1,2,3,4)])
lab=np.array([z["nominal"] for z in q["trades"]])
p("== nominal date"); 
for l in ("5","10","15","20","25","30","EOM"):
    k=np.array([l in z.split("+") for z in lab]); p(l,int(k.sum()),"net %.2f t %.2f"%(x[k].mean(),T(x[k])))
roll=np.array([str(d)[8:].lstrip("0") not in z.split("+") and not ("EOM" in z.split("+") and (d+np.timedelta64(1,"D")).astype("datetime64[M]")!=d.astype("datetime64[M]")) for d,z in zip(dd,lab)])
p("moved from a holiday or weekend: n",int(roll.sum()),"net %.2f; on the date itself n %d net %.2f"%(x[roll].mean(),(~roll).sum(),x[~roll].mean()))
# New York season and FOMC
start=dd.astype(np.int64)*1440-540
d=pl.DataFrame({"m":(start+180)*60}).select(pl.from_epoch("m",time_unit="s").dt.replace_time_zone("UTC").dt.convert_time_zone("America/New_York").dt.hour().alias("h"))["h"].to_numpy()
p("== New York hour of the entry",{int(h):(int((d==h).sum()),round(float(x[d==h].mean()),2),round(float(T(x[d==h])),2)) for h in np.unique(d)})
ev=pl.read_parquet(S+"/ext/part2/clean/events.parquet").filter((pl.col("ts_ny")<pl.datetime(2022,1,1))&pl.col("type").is_in(["fomc_statement","fomc_minutes","fomc_unscheduled_statement"]))
eu=ev.select(((pl.col("ts_ny").dt.replace_time_zone("America/New_York").dt.convert_time_zone("UTC").dt.epoch("s"))//60).alias("u"),"type")
for ty in ("fomc_statement","fomc_minutes"):
    u=np.sort(eu.filter(pl.col("type")==ty)["u"].to_numpy()); a=np.searchsorted(u,start+180); b=np.searchsorted(u,start+595); k=b>a; e=np.isin(start+180,u)
    p("==",ty,"inside 03:00-09:55:",int(k.sum()),"net %.2f"%x[k].mean(),"| exactly at the entry minute",int(e.sum()),"net",(round(float(x[e].mean()),2) if e.any() else None),"| all others %.2f t %.2f"%(x[~k].mean(),T(x[~k])))
# where in the window the gain arises
p("== path: mean gross from 03:00 (bp), settlement days | other days, last quote before the minute")
def at(days_,minute):
    w=days_.astype(np.int64)*1440-540+minute; j=np.searchsorted(t,w); j=np.minimum(j,len(t)-1); ok=(t[j]-w)<=30; return np.where(ok,px[j],np.nan)
od=q["dates"][o]; a0=at(dd,180); b0=at(od,180)
for mi in (240,300,360,420,480,530,540,555,570,585,590,593,594,595,596,597,600,610,630,660,720):
    A=(at(dd,mi)/a0-1)*1e4; B=(at(od,mi)/b0-1)*1e4; l=yr>=2018; lo=oy>=2018
    p("%02d:%02d"%divmod(mi,60),"%.2f | %.2f   2018-21: %.2f | %.2f"%(np.nanmean(A),np.nanmean(B),np.nanmean(A[l]),np.nanmean(B[lo])))
# holes of the feed inside the window
gap=[];cnt=[]
for z in start:
    i0,i1=np.searchsorted(t,[z+180,z+596]); w=np.r_[z+180,t[i0:i1],z+595]; gap.append(np.diff(w).max()); cnt.append(i1-i0)
gap=np.array(gap);cnt=np.array(cnt); p("== longest hole inside the window: >15 min",int((gap>15).sum()),">60 min",[(str(a),int(b),int(c),round(float(e),1)) for a,b,c,e in zip(dd,gap,cnt,x) if b>60])
p("minutes with a quote: median",np.median(cnt),"min",cnt.min(), "thin (<250):",[(str(a),int(c)) for a,c in zip(dd,cnt) if c<250][:20])
# neighbours: is the calendar special?
days,bus,settle,_=r.calendar(q["dates"][0],q["dates"][-1]); bi=np.flatnonzero(bus); st=settle[bi]; G=q["gross"]; mw=q["midweek"]
p("== business days around a settlement day (same hours, gross, not settlement themselves, Tue-Fri)")
for k in (-2,-1,1,2):
    n=np.zeros(len(st),bool); idx=np.flatnonzero(st)+k; idx=idx[(idx>=0)&(idx<len(st))]; n[idx]=True; k2=n&~st&mw&np.isfinite(G); p(k,int(k2.sum()),"%.2f t %.2f"%(G[k2].mean(),T(G[k2])))
mo=(r._wd(q["dates"])==0)&q["settle"]&np.isfinite(G); p("Monday settlement days with quotes at both times:",int(mo.sum()))
# state
vol=np.array([np.nan if i<20 else np.nanstd(G[max(0,i-60):i][mw[max(0,i-60):i]]) for i in range(len(G))])[m]
k=np.isfinite(vol); c=np.quantile(vol[k],[1/3,2/3]); p("== by the spread of the last 60 days' window moves: calm %.2f middle %.2f wild %.2f"%tuple(x[k&w].mean() for w in (vol<=c[0],(vol>c[0])&(vol<=c[1]),vol>c[1])))
P=at(q["dates"],180); tr=np.array([np.nan if i<61 else P[i-1]/P[i-61]-1 for i in range(len(P))])[m]; k=np.isfinite(tr); p("dollar rising over the 60 business days before: n %d net %.2f; falling: n %d net %.2f"%((k&(tr>0)).sum(),x[k&(tr>0)].mean(),(k&(tr<=0)).sum(),x[k&(tr<=0)].mean()))
sec=r.run(R,form="second"); y=sec["net"][m]-x; f=np.array([z["fills"]==4 for z in sec["trades"]]); p("== second leg alone (net of 1.2): n %d mean %.2f t %.2f"%(f.sum(),y[f].mean(),T(y[f])),"eras",[(a,round(float(y[f&(yr>=a)&(yr<=b)].mean()),2)) for a,b in ((2010,2013),(2014,2017),(2018,2021))]); g2=sec["gross"][o]-q["gross"][o]; p("second leg on other days, gross %.2f t %.2f"%(np.nanmean(g2),np.nanmean(g2)/np.nanstd(g2,ddof=1)*len(g2)**.5)); j=np.argsort(y); p("second leg best",[(str(dd[i]),round(float(y[i]),1)) for i in j[::-1][:4]],"worst",[(str(dd[i]),round(float(y[i]),1)) for i in j[:4]])
