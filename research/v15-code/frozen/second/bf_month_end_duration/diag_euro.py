import sys, datetime as dt, numpy as np, polars as pl
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_eurusd_moved_fixing as E
r=E.run(R+"/dev"); ts,op,cl=E.load_minutes(R+"/dev",("dev",)); d=r["dates"]; days=[dt.date.fromisoformat(str(x)) for x in d]; y=d.astype("datetime64[Y]").astype(int)+1970; net=r["net"]; ok=r["traded"]
def s(x): x=np.asarray(x,float); x=x[np.isfinite(x)]; return f"n {x.size:4d} mean {x.mean():6.2f} t {x.mean()/x.std(ddof=1)*x.size**.5:5.2f}"
def px(t,lag=0):
    t=np.asarray(t)+lag; i=np.minimum(np.searchsorted(ts,t),ts.size-1); return np.where(ts[i]-t<=15,op[i],np.nan)
tin=np.array([E.utc_minute(x,2,0,E.NY) for x in days]); f1400=np.array([E.utc_minute(x,14,0,E.FRA) for x in days]); f1415=f1400+15; tout=np.where(d<np.datetime64("2016-07-01"),f1415,f1400)
assert np.nanmax(np.abs(-(px(tout)/px(tin)-1)*1e4-1.2-net))<1e-9
print("net: all",s(net),"| 2010-15",s(net[y<2016]),"| 2016-18",s(net[(y>=2016)&(y<=2018)]),"| 2019-21",s(net[y>=2019]))
x=np.sort(net[ok])[::-1]; print("sum",x.sum().round(0),"best 20 days",x[:20].sum().round(0),"best 1%",x[:31].sum().round(0),"worst 1%",x[-31:].sum().round(0),"mean without best and worst 1%",x[31:-31].mean().round(3),"days that make the whole sum",int(np.argmax(np.cumsum(x)>=x.sum())+1))
print("break-even cost per side (gross/2): all",round(np.nanmean(r["gross"])/2,2),"2016-18",round(np.nanmean(r["gross"][(y>=2016)&(y<=2018)])/2,2),"2019-21",round(np.nanmean(r["gross"][y>=2019])/2,2))
for lag in (1,2,5,10): print("both fills",lag,"minutes later:",s(-(px(tout,lag)/px(tin,lag)-1)*1e4-1.2),"| 2016-21",s((-(px(tout,lag)/px(tin,lag)-1)*1e4-1.2)[y>=2016]))
q=-(px(f1415)/px(f1400)-1)*1e4; a=d<np.datetime64("2016-07-01"); print("short euro 14:00 to 14:15 Frankfurt, gross: to June 2016",s(q[a]),"| from July 2016",s(q[~a]))
for nm,o in (("14:00",f1400),("14:15",f1415)): g=-(px(o)/px(tin)-1)*1e4-1.2; print("exit",nm,"to June 2016",s(g[a]),"| from July 2016",s(g[~a]))
# where in the morning (hours since 02:00 New York), gross short, regular weeks only
reg=(tout-tin)<=380; print("weeks with the usual clock gap",s(net[reg]),"| mismatch weeks",s(net[~reg]))
grid=[0,30,60,120,180,240,300,360]; P=[px(tin,g) for g in grid]
print("gross short by piece after 02:00:",[(f"{grid[k]}-{grid[k+1]}",round(np.nanmean(-(P[k+1]/P[k]-1)[reg])*1e4,2)) for k in range(len(grid)-1)]); print("   2016-21:",[(f"{grid[k]}-{grid[k+1]}",round(np.nanmean(-(P[k+1]/P[k]-1)[reg&(y>=2016)])*1e4,2)) for k in range(len(grid)-1)])
print("by weekday",[(n,s(net[np.array([z.weekday() for z in days])==k])) for k,n in enumerate("Mon Tue Wed Thu Fri".split())])
# state: own 20-day average absolute result (known the day before), terciles
ab=np.abs(np.where(ok,r["gross"],np.nan)); v=np.array([np.nanmean(ab[max(0,k-20):k]) if k>=20 else np.nan for k in range(ab.size)]); c=np.nanpercentile(v,[33,67])
print("quiet / middle / lively (20-day mean move, cuts",c.round(1),"):",s(net[v<=c[0]]),"|",s(net[(v>c[0])&(v<=c[1])]),"|",s(net[v>c[1]]))
# trend of the euro over the 250 days before
m=px(tin); tr=np.array([m[k]/m[k-250]-1 if k>=250 else np.nan for k in range(m.size)]); print("euro lower than 250 days before",s(net[tr<0]),"| higher",s(net[tr>=0]))
# clock check: absolute one-minute move at 08:30 New York on US news days, by season of the clocks
ev=pl.read_parquet(R+"/ext/part2/clean/events.parquet").filter(pl.col("type").is_in(["us_employment","us_cpi"])&(pl.col("date")<=pl.date(2021,12,31)))
ed=ev["date"].to_list(); gap=np.array([(E.utc_minute(x,14,0,E.FRA)-E.utc_minute(x,2,0,E.NY)) for x in ed]); summer=np.array([dt.datetime(x.year,x.month,x.day,12,tzinfo=E.NY).dst()!=dt.timedelta(0) for x in ed])
for nm,k in (("winter",(gap==360)&~summer),("summer",(gap==360)&summer),("mismatch",gap!=360)):
    t0=np.array([E.utc_minute(x,8,30,E.NY) for x,kk in zip(ed,k) if kk]); out=[]
    for off in (-60,-1,0,1,60):
        i=np.searchsorted(ts,t0+off); g=ts[np.minimum(i,ts.size-1)]==t0+off; out.append((off,round(float(np.mean(np.abs(cl[i[g]]/op[i[g]]-1))*1e4),1)))
    print("clock",nm,"events",t0.size,"mean absolute move of the minute at 08:30 + off:",out)
