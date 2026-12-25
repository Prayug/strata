"""Arithmetic test on made-up prices (never evidence): short day, dividend, missing close, missing minutes, VIX row on a holiday, later years, window."""
import os, sys, importlib.util
import numpy as np, polars as pl
OUT='@V15_WORK@/work/repl-C/'; T=OUT+'made_up'; os.makedirs(T+'/us_1m',exist_ok=True)
def load(n):
    s=importlib.util.spec_from_file_location(n,OUT+n+'.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
day=np.array(['2031-01-06','2031-01-07','2031-01-08','2031-01-10','2031-01-13','2031-01-14','2031-01-15'],'M8[D]').astype(int)     # 01-09 is a holiday
nm=np.array([390,390,210,390,390,390,390]); n=7
#            state at the decision: price as share of the range 100..110; after the decision the bars go to 200, which nobody may see
share=np.array([.10,.20,.90,.05,.30,np.nan,.31]); close=np.array([101.,102.,104.,100.,np.nan,103.,105.]); div=np.array([0,0,1.,0,0,0,0])
for j,f in enumerate(('SPY','QQQ','IWM')):
    b=np.full((5,n,390),np.nan)
    for t in range(n):
        if np.isnan(share[t]): continue
        m=nm[t]-10; p=100+10*share[t]
        b[0:4,t,:m]=p; b[1,t,3]=110; b[2,t,5]=100; b[0:4,t,m:nm[t]]=200.; b[4,t,:nm[t]]=1
        if t==1: b[:,t,m-1]=np.nan            # newest bar missing: the price before it counts
    np.save(T+f'/us_1m/{f}.npy',b)
np.savez(T+'/us_1m/cal.npz',dates=day,nm=nm,vix_prev=np.full(n,np.nan))
rows=[]
for f in ('SPY','QQQ','IWM'):
    rows.append((f,int(day[0])-3,100.,0.))
    rows+= [(f,int(day[t]),float(close[t]),float(div[t])) for t in range(n)]
vx={int(day[0])-3:19.,int(day[0]):20.,int(day[1]):25.,int(day[2]):18.,int(day[2])+1:40.,int(day[3]):22.,int(day[4]):30.,int(day[5]):30.,int(day[6]):30.}   # 40 on the holiday must not count
rows+=[('VIX',k,v,0.) for k,v in vx.items()]
pl.DataFrame({'symbol':[r[0] for r in rows],'date':[r[1] for r in rows],'close':[r[2] for r in rows],'div':[r[3] for r in rows]},strict=False).with_columns(pl.col('date').cast(pl.Int32).cast(pl.Date),pl.col('close').cast(pl.Float64)).write_parquet(T+'/us_daily.parquet')
# by hand, one fund: signals yes yes no yes yes(border .30) unknown no
c=np.array([.5,.5,1.]); third=1/3
def expect(pos,exits):
    pass
A=load('repl_close_reversal_long_1550').run(T)
fees=c.sum()*third
hand=[-fees,3*third*1e4*(102/101-1),3*third*1e4*((104+1)/102-1)-fees,-fees,0.,3*third*1e4*(103/100-1)-fees,0.]
print('first rule', np.allclose(A['net'],hand,atol=1e-9), np.round(A['net'],3).tolist(), A['counts'], [(t['fund'],t['entry'],t['exit'],t['nights'],round(t['bp'],3)) for t in A['trades'] if t['fund']=='SPY'])
V=load('repl_close_reversal_high_vix').run(T)
# VIX before: 19 (no) 20 (yes, border) 25 / no price signal / 18 on 01-10 (the 40 of the holiday must not open the gate) / 22 with signal but no close that day / unknown / no
handv=[0.,-fees,1e4*((104+1)/102-1)-fees,0.,0.,0.,0.]
print('vix rule', np.allclose(V['net'],handv,atol=1e-9), np.round(V['net'],3).tolist(), V['counts'])
W=load('repl_close_reversal_long_1550').run(T,window=('2031-01-08','2031-01-14')); print('window', len(W['net']), np.allclose(W['net'],np.array(hand)[2:6]), 'average exposure', W['average_exposure'].round(4).tolist())
S=load('repl_close_reversal_long_1550').run(T,accounting='shares'); print('shares: trade result equals the price change', np.round([t['bp'] for t in S['trades'] if t['fund']=='SPY'],4).tolist(), 'by hand', round(1e4/3*((104+1)/101-1)-third*.5*(1+104/101),4), round(1e4/3*(103/100-1)-third*.5*(1+103/100),4))
