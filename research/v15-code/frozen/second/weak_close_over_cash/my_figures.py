"""Runs both replications on the development tables and writes my own record and figures BEFORE the first implementation is opened."""
import json, sys, time, importlib.util
import numpy as np
W='@V15_WORK@/'; ROOT=W+'dev'; OUT=W+'work/repl-C/'
def load(name):
    s=importlib.util.spec_from_file_location(name,OUT+name+'.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
def tstat(x): x=np.asarray(x,float); return float(x.mean()/x.std(ddof=1)*np.sqrt(len(x))) if len(x)>2 and x.std()>0 else None
def nw(x,L=5):
    x=np.asarray(x,float); n=len(x); e=x-x.mean(); v=(e@e)/n
    for k in range(1,L+1): v+=2*(1-k/(L+1))*(e[k:]@e[:-k])/n
    return float(x.mean()/np.sqrt(v/n))
D=lambda k: str(np.datetime64(int(k),'D'))
res={'written':time.strftime('%Y-%m-%d %H:%M:%S %Z')}
for name in ('repl_close_reversal_long_1550','repl_close_reversal_high_vix'):
    m=load(name); r={}
    for acc in ('thirds','shares'):
        o=m.run(ROOT,('dev',),accounting=acc); net=o['net']; ex=net-o['bench']; tr=o['trades']; done=[t for t in tr if t['exit_day'] is not None]
        yr=(o['dates'].astype('datetime64[D]').astype('datetime64[Y]').astype(int)+1970)
        q={'sessions':len(net),'first':D(o['dates'][0]),'last':D(o['dates'][-1]),'traded_days':int(o['traded'].sum()),'trades':len(tr),'closed_trades':len(done),
           'open_at_end':[t for t in tr if t['exit_day'] is None],
           'trades_by_fund':{f:sum(t['fund']==f for t in tr) for f in m.FUNDS},'mean_nights':float(np.mean([t['nights'] for t in done])),
           'mean_net_bp_day':float(net.mean()),'t_net':tstat(net),'nw5_net':nw(net),'sum_net_bp':float(net.sum()),
           'mean_gross_bp_day':float(o['gross'].mean()),'mean_cost_bp_day':float(o['cost'].mean()),'mean_bench_bp_day':float(o['bench'].mean()),
           'mean_excess_bp_day':float(ex.mean()),'t_excess':tstat(ex),'nw5_excess':nw(ex),
           'sharpe_net_ann':float(net.mean()/net.std(ddof=1)*np.sqrt(252)),'average_exposure_by_fund':o['average_exposure'].tolist(),'exposure_total':float(o['average_exposure'].sum()),
           'mean_net_bp_per_closed_trade_on_the_fund':float(np.mean([3*t['bp'] for t in done])),'t_trade':tstat([3*t['bp'] for t in done]),
           'by_fund_mean_net_bp_day':o['by_fund'].mean(0).tolist(),
           'by_year':{int(y):{'net':float(net[yr==y].mean()),'excess':float(ex[yr==y].mean()),'traded_days':int(o['traded'][yr==y].sum())} for y in np.unique(yr)},
           'counts':o['counts']}
        c=np.cumsum(net); q['max_drawdown_bp']=float((np.maximum.accumulate(np.r_[0,c])[1:]-c).max())
        r[acc]=q
        np.savez(OUT+f'my_{name}_{acc}.npz',dates=o['dates'],net=net,bench=o['bench'],traded=o['traded'],gross=o['gross'],cost=o['cost'],by_fund=o['by_fund'],held_into=o['held_into'],orders=o['orders'],signal=o['signal'],fund_return=o['fund_return'],average_exposure=o['average_exposure'])
        if acc=='thirds': json.dump([dict(t,entry_day=D(t['entry_day']),exit_day=None if t['exit_day'] is None else D(t['exit_day'])) for t in tr],open(OUT+f'my_{name}_trades.json','w'),indent=0)
    res[name]=r
json.dump(res,open(OUT+'my_figures.json','w'),indent=1)
print(json.dumps(res,indent=1))
