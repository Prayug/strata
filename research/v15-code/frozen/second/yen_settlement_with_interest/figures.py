"""My own figures, written to figures_O.json before the first implementation is opened."""
import importlib.util, json, time, numpy as np
H="@V15_WORK@/work/repl-O/"
s=importlib.util.spec_from_file_location("r",H+"repl_yen_tokyo_fix.py"); r=importlib.util.module_from_spec(s); s.loader.exec_module(r)
_run=r.run; r.run=lambda *a,**k:(lambda q:{**q,"dates":q["dates"].astype("datetime64[D]")})(_run(*a,**k))
R="@V15_WORK@/dev"
tst=lambda x: float(x.mean()/x.std(ddof=1)*len(x)**.5) if len(x)>2 else None
out={"written":time.strftime("%Y-%m-%d %H:%M:%S %Z")}
for f in ("first","second"):
    q=r.run(R,("dev",),form=f); m=q["traded"]; x=q["net"][m]; o=q["gross"][q["other"]]; g=q["gross"][m]
    yr=q["dates"].astype("datetime64[Y]").astype(int)+1970
    se=(g.var(ddof=1)/len(g)+o.var(ddof=1)/len(o))**.5
    d=dict(trades=len(x),skipped=q["skipped"],no_buy_back=q["no_buy_back_quote"],net_mean=float(x.mean()),net_sd=float(x.std(ddof=1)),t_net=tst(x),net_sum=float(x.sum()),hit=float((x>0).mean()),gross_mean=float(g.mean()),t_gross=tst(g),
      median_net=float(np.median(x)),other_days=int(len(o)),other_mean_gross=float(o.mean()),t_other=tst(o),gross_minus_other=float(g.mean()-o.mean()),t_welch=float((g.mean()-o.mean())/se),
      bench_year_mean=float(q["bench"][m].mean()),bench_run_mean=float(q["bench_run"][m].mean()),excess_year=float((x-q["bench"][m]).mean()),t_excess_year=tst(x-q["bench"][m]),excess_all=float((x-q["bench_all"][m]).mean()),excess_run=float((x-q["bench_run"][m]).mean()),t_excess_run=tst(x-q["bench_run"][m]),
      late_entry=int((q["wait_in"][m]>0).sum()),late_exit=int((q["wait_out"][m]>0).sum()),per_year=q["per_year"],
      by_year={int(y):dict(n=int((m&(yr==y)).sum()),net=float(q["net"][m&(yr==y)].mean()),other=float(q["gross"][q["other"]&(yr==y)].mean()),sum=float(q["net"][m&(yr==y)].sum())) for y in np.unique(yr)})
    out[f]=d
    np.savez(H+f"mine_{f}_rerun.npz",dates=q["dates"].astype(np.int64),net=q["net"],bench=q["bench"],bench_run=q["bench_run"],bench_all=q["bench_all"],traded=m,gross=q["gross"],other=q["other"],settle=q["settle"])
json.dump(out,open(H+"figures_O_rerun.json","w"),indent=1)
for f in ("first","second"):
    d=out[f]; print(f,{k:(round(v,3) if isinstance(v,float) else v) for k,v in d.items() if k not in("by_year","per_year","skipped")}); print(" skipped",len(d["skipped"]),d["skipped"])
    for y,v in d["by_year"].items(): print("  ",y,{k:round(z,2) for k,z in v.items()},d["per_year"][y])
