"""The minute range against the day's range: which days are wrong in the minute table, and what it does to the rule."""
import importlib.util
import numpy as np, polars as pl
W='@V15_WORK@/'; ROOT=W+'dev'; OUT=W+'work/repl-C/'
s=importlib.util.spec_from_file_location('r',OUT+'repl_close_reversal_long_1550.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
A=m.run(ROOT); d=A['dates']; D=d.astype('datetime64[D]'); cal=np.load(ROOT+'/us_1m/cal.npz'); nm=cal['nm'].astype(int); vix=m.vix_of_session_before(ROOT,d)
u=pl.read_parquet(ROOT+'/us_daily.parquet')
for j,f in enumerate(m.FUNDS):
    x=u.filter(pl.col('symbol')==f).sort('date'); xd=x['date'].cast(pl.Int32).to_numpy(); k=np.searchsorted(xd,d); dh,dl,dc=(x[c].to_numpy()[k] for c in ('high','low','close'))
    a=np.load(ROOT+f'/us_1m/{f}.npy',mmap_mode='r'); hi,lo,last,age=m.decision_state(ROOT,f,nm)
    H=np.minimum(hi,dh); L=np.maximum(lo,dl); s2=(last-L)<=.3*(H-L)+1e-9; s1=A['signal'][:,j]
    for i in np.where((1e4*(hi/dh-1)>2)|(1e4*(lo/dl-1)<-2)|(s1!=s2))[0]:
        b=np.asarray(a[:,i]); q=int(np.nanargmax(b[1])); w=int(np.nanargmin(b[2]))
        print(f,str(D[i]),'minute high',round(float(hi[i]),3),'at minute',q,'OHLC there',np.round(b[:4,q],3).tolist(),'before',np.round(b[:4,max(q-1,0)],3).tolist(),'after',np.round(b[:4,min(q+1,389)],3).tolist(),'| daily high',round(float(dh[i]),3),'| minute low',round(float(lo[i]),3),'at',w,'daily low',round(float(dl[i]),3),'| last',round(float(last[i]),3),'close',round(float(dc[i]),3),'| signal',bool(s1[i]),'with the daily range',bool(s2[i]),'VIX before',vix[i],'| fund return next day bp',round(float(A['fund_return'][i+1,j]),1) if i+1<len(d) else None)
    # bars that stick out of their neighbours: a high more than 1% above both neighbouring closes and the bar's own close
    h=np.asarray(a[1]); l=np.asarray(a[2]); c=np.asarray(a[3]); pc=np.roll(c,1,1); nc=np.roll(c,-1,1); pc[:,0]=np.nan
    up=(h>1.01*np.fmax(np.fmax(pc,nc),np.fmax(c,np.asarray(a[0])))); dn=(l<0.99*np.fmin(np.fmin(pc,nc),np.fmin(c,np.asarray(a[0]))))
    print(f,'bars with a spike of more than 1%: up',[(str(D[i]),int(q)) for i,q in zip(*np.where(up))][:12],'down',[(str(D[i]),int(q)) for i,q in zip(*np.where(dn))][:12])
