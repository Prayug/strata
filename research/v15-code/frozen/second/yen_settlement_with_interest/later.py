"""Does the replica run on later years? Later years here are MADE UP: development prices of 2018-2021 moved 209 weeks ahead. No sealed file is touched."""
import importlib.util, os, shutil, datetime as dt, numpy as np, polars as pl
H="@V15_WORK@/work/repl-O/"; S="@V15_WORK@"
s=importlib.util.spec_from_file_location("r",H+"repl_yen_tokyo_fix.py"); r=importlib.util.module_from_spec(s); s.loader.exec_module(r)
F=H+"fake/"; shutil.rmtree(F,ignore_errors=True); os.makedirs(F+"dev"); os.makedirs(F+"ext/part2/clean/val"); os.makedirs(F+"ext/part2/clean/dev")
src=S+"/ext/part2/clean/dev/USDJPY_1m.parquet"; os.symlink(src,F+"ext/part2/clean/dev/USDJPY_1m.parquet")
d=pl.scan_parquet(src).select("ts_utc","open").filter(pl.col("ts_utc")>=pl.datetime(2018,1,1,time_zone="UTC")).with_columns(pl.col("ts_utc")+pl.duration(weeks=209)).collect(); d.write_parquet(F+"ext/part2/clean/val/USDJPY_1m.parquet")
for f in ("first","second"):
    a=r.run(S+"/dev",("dev",),form=f); b=r.run(F+"dev",("dev","val"),form=f); c=r.run(F+"dev",("val",),form=f); n=len(a["dates"])
    print(f,"development days unchanged when years are added:",all(np.array_equal(a[k],b[k][:n],equal_nan=a[k].dtype.kind=="f") for k in ("dates","net","bench","bench_run","traded")),"| rows",n,"->",len(b["dates"]),"trades",int(a["traded"].sum()),"->",int(b["traded"].sum()),"| later table alone",int(c["traded"].sum()),"same net as joined:",np.array_equal(c["net"],b["net"][n:n+len(c["net"])],equal_nan=True) if len(b["net"])-n==len(c["net"]) else (len(b["net"])-n,len(c["net"])))
    print("  NaN days",int(np.isnan(a["net"]).sum()),"skipped",len(a["skipped"]), "types",a["dates"].dtype,a["net"].dtype,a["traded"].dtype)
shutil.rmtree(F)
days,bus,st,_=r.calendar(np.datetime64("2022-01-01"),np.datetime64("2026-12-31")); wd=r._wd(days); k=st&(wd>=1)&(wd<=4); y=days.astype("datetime64[Y]").astype(int)+1970
print("settlement days Tue-Fri by the calendar alone:",{int(j):int((k&(y==j)).sum()) for j in np.unique(y)},"| inside the broken feed 2023-02-20..07-28:",int((k&(days>=np.datetime64("2023-02-20"))&(days<=np.datetime64("2023-07-28"))).sum()))
# the five trades without a price, closed (or opened) at the next quote there was
t,px=r._table(S+"/dev",("dev",)); q=r.run(S+"/dev"); x=q["net"][q["traded"]]; add=[]
for z in q["skipped"]:
    u=int(np.datetime64(z["date"],"D").astype(np.int64))*1440-540; i=np.searchsorted(t,[u+180,u+595]); g=(px[i[1]]/px[i[0]]-1)*1e4-1.2; add.append(g); print(" skipped",z["date"],"next quotes",[str(np.datetime64(int(t[j])+540,"m")) for j in i],"net %.1f"%g)
print("mean with these five at the next quote %.3f instead of %.3f"%(np.r_[x,add].mean(),x.mean()))
# same weekday control over the whole table, and the register's fallback rule
G=q["gross"]; w=(q["dates"]+3)%7; m=q["traded"]; o=q["other"]; ctl=np.array([G[o&(w==j)].mean() if j in(1,2,3,4) else 0 for j in range(7)])[w[m]]
print("excess over other days of the same weekday, whole table: %.3f (their mean %.3f)"%((x-ctl).mean(),ctl.mean()))
v=np.load(S+"/registry/vec/dev-98aaad92d27efd16-93fa4559.npz"); ia=np.flatnonzero(m); ib=np.searchsorted(v["dates"],q["dates"][ia]); th=(v["net"]-v["excess"])[ib]
g0=np.where(o,np.nan_to_num(G),0); ca=np.cumsum(o)-o; ra=(np.cumsum(g0)-g0)/np.maximum(ca,1); rr=np.zeros(len(G))
for j in (1,2,3,4):
    sj=o&(w==j); gj=np.where(sj,g0,0); cj=np.cumsum(sj)-sj; mj=w==j; rr[mj]=np.where(cj>=10,(np.cumsum(gj)-gj)/np.maximum(cj,1),np.where(ca>=20,ra,0))[mj]
print("register's benchmark = earlier other days of the same weekday (10 or more), else all earlier other days (20 or more), else 0: largest rest %.6f bp"%np.abs(rr[ia]-th).max())
# clock in the weeks when only New York is on summer time, 2019-21: medians, so one wild week does not decide
z=pl.DataFrame({"u":t*60}).select(pl.from_epoch("u",time_unit="s").dt.replace_time_zone("UTC").alias("u")).select(pl.col("u").dt.convert_time_zone("America/New_York").dt.dst_offset().dt.total_minutes().alias("n"),pl.col("u").dt.convert_time_zone("Europe/London").dt.dst_offset().dt.total_minutes().alias("l"))
mis=z["n"].to_numpy()!=z["l"].to_numpy(); tok=t+540; mod=tok%1440; yy=(tok//1440).astype("datetime64[D]").astype("datetime64[Y]").astype(int)+1970
r1=np.r_[np.abs(np.diff(px)),0]/px*1e4; r1[np.r_[np.diff(t),0]!=1]=np.nan; kk=mis&(yy>=2019)
print("mismatch weeks 2019-21, days",len(np.unique((tok//1440)[kk])),"median one-minute move",{f"{h:02d}:{mi:02d}":round(float(np.nanmedian(r1[kk&(mod==h*60+mi)])),2) for h,mi in ((7,59),(8,0),(8,54),(8,59),(9,0),(9,54),(9,59),(10,0),(10,54))})
