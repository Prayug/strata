"""Small checks after the comparison: range from minute closes (bad prints), VIX strictly above 20, the Nasdaq gap before 2018-10-29, size of the last-ten-minutes move in the result, power for three more years."""
import json, importlib.util
import numpy as np
W='@V15_WORK@/'; ROOT=W+'dev'; OUT=W+'work/repl-C/'
def load(name):
    s=importlib.util.spec_from_file_location(name,OUT+name+'.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
def t(x): x=np.asarray(x,float); return round(float(x.mean()/x.std(ddof=1)*np.sqrt(len(x))),2)
def closes_only(root,symbol,minutes,before=10):
    b=np.load(f'{root}/us_1m/{symbol}.npy',mmap_mode='r'); n,m=b.shape[1],b.shape[2]; over=np.arange(m)[None,:]<(minutes-before)[:,None]
    c=np.where(over,b[3],np.nan); k=m-1-np.argmax(np.isfinite(c)[:,::-1],axis=1); return np.fmax.reduce(c,axis=1),np.fmin.reduce(c,axis=1),c[np.arange(n),k],(minutes-before)-1-k
res={}
for name in ('repl_close_reversal_long_1550','repl_close_reversal_high_vix'):
    m=load(name); a=m.run(ROOT); m.decision_state=closes_only; c=m.run(ROOT); ex=c['net']-c['bench']; e0=a['net']-a['bench']; yr=a['dates'].astype('datetime64[D]').astype('datetime64[Y]').astype(int)+1970
    res[name]={'range from minute closes only':{'trades':len(c['trades']),'fund days with another signal':int((a['signal']!=c['signal']).sum()),'net':round(float(c['net'].mean()),3),'excess':round(float(ex.mean()),3),'t_excess':t(ex)},
      'sd of the daily excess all years / without 2020':[round(float(e0.std(ddof=1)),1),round(float(e0[yr!=2020].std(ddof=1)),1)],
      'standard error of a mean over 753 sessions':[round(float(e0.std(ddof=1)/np.sqrt(753)),2),round(float(e0[yr!=2020].std(ddof=1)/np.sqrt(753)),2)],
      'sessions':len(e0),'days with no position':int((~a['traded']).sum()),'trades with a gain share':round(float(np.mean([x['bp']>0 for x in a['trades'] if x['exit_day'] is not None])),3)}
F=np.load(OUT+'fills.npz'); A=load('repl_close_reversal_long_1550').run(ROOT); o=A['orders']; s=A['signal']
buy=[];sell=[];qb=0
for j,f in enumerate(('SPY','QQQ','IWM')):
    h=F[f+'_h']; buy.append(h[o[:,j]&s[:,j]]); sell.append(h[o[:,j]&~s[:,j]])
buy=np.concatenate(buy); sell=np.concatenate(sell)
res['move from the decision price to the official close']={'on buys bp':[len(buy),round(float(buy.mean()),2),t(buy)],'on sells bp':[len(sell),round(float(sell.mean()),2),t(sell)]}
late=A['dates'].astype('datetime64[D]')<np.datetime64('2018-10-29'); res['QQQ orders before 2018-10-29']=int(o[late,1].sum()); res['QQQ orders']=int(o[:,1].sum())
res['QQQ share of net / excess earned before 2018-10-29 (bp of capital)']=[round(float(A['by_fund'][late,1].sum()),0),round(float(A['net'].sum()),0)]
nm=np.load(ROOT+'/us_1m/cal.npz')['nm']; sh=nm==210; res['short days']={'n':int(sh.sum()),'signals':int(s[sh].sum()),'net bp of capital of the nights after them':round(float(A['net'][np.r_[False,sh[:-1]]].sum()),1)}
json.dump(res,open(OUT+'last_checks.json','w'),indent=1); print(json.dumps(res,indent=1))
