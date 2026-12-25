"""Both implementations share the same raw prices, so an error in them would be replicated. Checks of the official close and of the minute range.
1. the close of us_daily against the index move implied by the official values of 2x funds (ProShares, outside table), at the days where official close and last minute differ most
2. minute high/low so far against the day's high/low of us_daily, and how often the signal would change
3. what is left if the decision has to be made earlier (broker cut-offs): 15 and 20 minutes before the end. Not a search: nothing is chosen from it."""
import json, importlib.util
import numpy as np, polars as pl
W='@V15_WORK@/'; ROOT=W+'dev'; OUT=W+'work/repl-C/'
F=np.load(OUT+'fills.npz'); d=F['dates']; D=d.astype('datetime64[D]'); n=len(d); vix=F['vix']; nm=F['nm']
def load(name):
    s=importlib.util.spec_from_file_location(name,OUT+name+'.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
m=load('repl_close_reversal_long_1550'); mv=load('repl_close_reversal_high_vix'); A=m.run(ROOT); res={}
def t(x): x=np.asarray(x,float); return round(float(x.mean()/x.std(ddof=1)*np.sqrt(len(x))),2)
p=pl.read_parquet(W+'ext/part2/clean/dev/etf_nav_proshares.parquet'); print(p.columns, p.head(2))
tick=[c for c in p.columns if c.lower() in ('symbol','ticker','fund')][0]
import collections
for f,lev,cand in (('SPY',2,'SSO'),('QQQ',2,'QLD'),('IWM',2,'UWM')):
    q=p.filter(pl.col(tick)==cand).sort('date'); qd=q['date'].cast(pl.Date).cast(pl.Int32).to_numpy(); r=q['ret_nav'].to_numpy()
    k=np.searchsorted(qd,d); k=np.minimum(k,len(qd)-1); rr=np.where(qd[k]==d,r[k],np.nan)
    if np.nanmax(np.abs(rr))>1.5: rr=rr/100
    off,lm,div=F[f+'_off'],F[f+'_lastmin'],F[f+'_div']
    ro=np.r_[np.nan,(off[1:]+div[1:])/off[:-1]-1]; imp=rr/lev
    e=1e4*(ro-imp); g=1e4*(off/lm-1); ok=np.isfinite(e)&(np.abs(e)<400)
    med=np.median(e[ok]); e=e-med
    # the gap of the day before enters today's return with the other sign
    gl=np.r_[np.nan,g[:-1]]; X=np.c_[g,-gl]; o=ok&np.isfinite(X).all(1); b,*_=np.linalg.lstsq(X[o],e[o],rcond=None)
    big=np.argsort(-np.abs(g))[:6]
    res['index check '+f]={'fund':cand,'days':int(o.sum()),'median abs difference close-to-close bp':round(float(np.median(np.abs(e[o]))),2),'p99':round(float(np.quantile(np.abs(e[o]),.99)),1),
        'slope of the difference on the gap of the day and of the day before (0 = the official close follows the index, 1 = the last minute price does)':[round(float(x),2) for x in b],
        'largest gaps: date, gap official-last minute, error with official close, error with last minute price':[(str(D[i]),round(float(g[i]),1),round(float(e[i]),1),round(float(e[i]-g[i]),1)) for i in big]}
u=pl.read_parquet(ROOT+'/us_daily.parquet')
for j,f in enumerate(('SPY','QQQ','IWM')):
    x=u.filter(pl.col('symbol')==f).sort('date'); xd=x['date'].cast(pl.Int32).to_numpy(); k=np.searchsorted(xd,d); dh,dl=x['high'].to_numpy()[k],x['low'].to_numpy()[k]
    hi,lo,last,age=m.decision_state(ROOT,f,nm)
    over=1e4*(hi/dh-1); under=1e4*(lo/dl-1); H=np.minimum(hi,dh); L=np.maximum(lo,dl); s2=(last-L)<=0.3*(H-L)+1e-9; s1=A['signal'][:,j]
    share=(last-lo)/(hi-lo)
    res['range check '+f]={'minute high above the daily high by >2 bp':int((over>2).sum()),'minute low below the daily low by >2 bp':int((under<-2).sum()),'worst':[round(float(over.max()),1),round(float(under.min()),1)],'signals that change if cut to the daily range':int((s1!=s2).sum()),'signal days':int(s1.sum()),'days with position in range between .29 and .31':int(((share>.29)&(share<.31)).sum())}
for name,mod in (('long_1550',m),('high_vix',mv)):
    for b in (10,15,20):
        mod.BEFORE_END=b; o=mod.run(ROOT); ex=o['net']-o['bench']; res[f'{name} decided {b} minutes before the end']={'trades':len(o['trades']),'net':round(float(o['net'].mean()),3),'t_net':t(o['net']),'excess':round(float(ex.mean()),3),'t_excess':t(ex)}
    mod.BEFORE_END=10
json.dump(res,open(OUT+'inputs_check.json','w'),indent=1); print(json.dumps(res,indent=1))
