import numpy as np, sys
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_bf_month_end_duration as B, first_reading_bf_month_end_duration as V1
b=np.load(f"{R}/registry/vec/dev-7656cc83daae04ed-539cf9a4.npz"); db=b["dates"].astype("datetime64[D]")
def show(a,z):
    k=(db>=np.datetime64(a))&(db<=np.datetime64(z))
    for q in np.flatnonzero(k): print("  ",db[q],"traded",b["traded"][q],"net",round(b["net"][q],3),"excess",round(b["excess"][q],3))
for a,z in (("2012-10-23","2012-11-02"),("1985-09-23","1985-10-01"),("1994-04-22","1994-05-02")): print(a); show(a,z)
r=B.run(R+"/dev"); v=V1.run(R+"/dev"); d=r["dates"]; ib=np.searchsorted(d,db); ft=np.zeros(d.size,bool); ft[ib]=b["traded"]; fn=np.full(d.size,np.nan); fn[ib]=b["net"]; fe=np.full(d.size,np.nan); fe[ib]=b["excess"]
for nm,x in (("final reading (scheduled calendar)",r),("first reading (days with a yield)",v)):
    print(nm,"trades",len(x["trades"]),"held days",int(x["traded"].sum()),"flag differences",int((x["traded"]!=ft).sum()),[str(q) for q in d[x["traded"]!=ft]])
    # move my entry cost to the first held day, to compare like with like
    y=x["net"].copy()
    for t in x["trades"]:
        i=np.searchsorted(d,np.datetime64(t["entry"])); y[i]+=B.COST_SIDE; y[i+1]-=B.COST_SIDE
    q=np.isfinite(fn); df=(y-fn); df2=(x["net"]-fn)
    same=q&(x["traded"]==ft)
    print("   as booked: days >0.1 bp",int((np.abs(df2[q])>0.1).sum()),"max",np.abs(df2[q]).max().round(3)," | entry cost on first held day: days >0.1",int((np.abs(df[q])>0.1).sum()),"max",np.abs(df[q]).max().round(3)," | same flags only: >0.1",int((np.abs(df[same])>0.1).sum()),"max",np.abs(df[same]).max().round(3),
          "by decade >0.1:",{f"{lo}s":int((np.abs(df[same&(d.astype('datetime64[Y]').astype(int)+1970>=lo)&(d.astype('datetime64[Y]').astype(int)+1970<lo+10)])>0.1).sum()) for lo in (1980,1990,2000,2010,2020)})
    print("   mean per day mine",np.nanmean(x["net"][q]).round(5),"first",fn[q].mean().round(5),"per trade mine",np.mean([t["net"] for t in x["trades"]]).round(3),"first",(np.nansum(fn)/ (len(x["trades"]) )).round(3))
    print("   mean excess per day mine",np.nanmean(x["net"]-x["bench"]).round(5),"first",np.nanmean(fe).round(5))
