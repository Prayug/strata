"""How far the official close stands from the last minute price, and what other fills would have given. My own figures only."""
import json, importlib.util
import numpy as np, polars as pl
W='@V15_WORK@/'; ROOT=W+'dev'; OUT=W+'work/repl-C/'
s=importlib.util.spec_from_file_location('r',OUT+'repl_close_reversal_long_1550.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
cal=np.load(ROOT+'/us_1m/cal.npz'); d=cal['dates'].astype(np.int64); nm=cal['nm'].astype(int); n=len(d); yr=d.astype('datetime64[D]').astype('datetime64[Y]').astype(int)+1970
vix=m.vix_of_session_before(ROOT,d); D=lambda k:str(np.datetime64(int(k),'D'))
base=m.run(ROOT); sig=base['signal']; order=base['orders']
res={}; keep={}
def desc(x):
    x=x[np.isfinite(x)]; a=np.abs(x)
    return {'n':len(x),'mean_signed':round(float(x.mean()),3),'t_signed':round(float(x.mean()/x.std(ddof=1)*np.sqrt(len(x))),2),'median_abs':round(float(np.median(a)),3),'mean_abs':round(float(a.mean()),3),'p95_abs':round(float(np.quantile(a,.95)),2),'p99_abs':round(float(np.quantile(a,.99)),2),'max_abs':round(float(a.max()),2)}
for j,f in enumerate(m.FUNDS):
    a=np.load(ROOT+f'/us_1m/{f}.npy',mmap_mode='r'); day,(px,dv)=m._daily(ROOT,f,['close','div']); off=m._on(d,day,px); div=np.nan_to_num(m._on(d,day,dv,0.0))
    hi,lo,last,age=m.decision_state(ROOT,f,nm)
    i=np.arange(n); cl=np.asarray(a[3]); fin=np.isfinite(cl); inside=np.arange(390)[None,:]<nm[:,None]
    kk=389-np.argmax((fin&inside)[:,::-1],axis=1); lastmin=cl[i,kk]
    # first price that can be traded after the decision: the open of the first bar at or after the decision minute
    after=fin&inside&(np.arange(390)[None,:]>=(nm-10)[:,None]); k1=np.argmax(after,axis=1); nxt=np.asarray(a[0])[i,k1]
    lm_hi=np.asarray(a[1])[i,kk]; lm_lo=np.asarray(a[2])[i,kk]
    g=1e4*(off/lastmin-1); h=1e4*(off/last-1); q=1e4*(nxt/last-1)
    keep[f]=dict(off=off,lastmin=lastmin,last=last,nxt=nxt,div=div,g=g,h=h)
    r={'official_minus_last_minute_close_bp':{'all days':desc(g),'signal days':desc(g[sig[:,j]]),'days with an order':desc(g[order[:,j]]),'vix>=20 before':desc(g[vix>=20]),'vix<20 before':desc(g[vix<20])},
       'official_minus_price_at_15:50_bp':{'all days':desc(h),'signal days':desc(h[sig[:,j]]),'signal days vix>=20':desc(h[sig[:,j]&(vix>=20)])},
       'first_price_after_15:50_minus_price_at_15:50_bp':desc(q),
       'by_year_median_abs_and_p99':{int(y):[round(float(np.median(np.abs(g[yr==y]))),2),round(float(np.quantile(np.abs(g[yr==y]),.99)),2)] for y in np.unique(yr)},
       'share_official_outside_range_of_last_minute':round(float(((off>lm_hi+1e-6)|(off<lm_lo-1e-6)).mean()),4),
       'official_equal_to_last_minute_close_to_half_a_cent':round(float((np.abs(off-lastmin)<0.005).mean()),4),
       'largest':[(D(d[k]),int(nm[k]),round(float(off[k]),3),round(float(lastmin[k]),3),round(float(g[k]),1),bool(sig[k,j]),bool(order[k,j])) for k in np.argsort(-np.abs(g))[:10]],
       'last_minute_missing':[D(d[k]) for k in np.where(kk<nm-1)[0]]}
    res[f]=r
json.dump(res,open(OUT+'fill_study.json','w'),indent=1)
np.savez(OUT+'fills.npz',**{f'{f}_{k}':v for f in keep for k,v in keep[f].items()},vix=vix,dates=d,nm=nm)
print(json.dumps(res,indent=1))
