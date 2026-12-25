"""How much the other readings of the benchmark sentence would move the excess, and the two trades that hang on VIX = 20.00."""
import json
import numpy as np
OUT='@V15_WORK@/work/repl-C/'; res={}
for name in ('repl_close_reversal_long_1550','repl_close_reversal_high_vix'):
    A=np.load(OUT+f'my_{name}_thirds.npz'); r=np.nan_to_num(A['fund_return']).copy(); r[0]=0; net=A['net']; e=A['average_exposure']
    def s(b): x=net-b; return [round(float(x.mean()),3),round(float(x.mean()/x.std(ddof=1)*np.sqrt(len(x))),2)]
    res[name]={'per fund (main)':s(r@e),'pooled exposure, a third each':s(r@np.full(3,e.sum()/3)),'average over all 1511 sessions':s(r@(e*1510/1511))}
T=json.load(open(OUT+'my_repl_close_reversal_high_vix_trades.json')); res['trades that need VIX 20.00 to count as 20 or more']=[(t['fund'],t['entry_day'],t['exit_day'],round(t['bp'],1)) for t in T if t['entry_day']=='2021-10-12']
F=np.load(OUT+'fills.npz'); D=F['dates'].astype('datetime64[D]'); res['largest move 15:50 to official close']={f:(str(D[np.argmax(np.abs(F[f+'_h']))]),round(float(F[f+'_h'][np.argmax(np.abs(F[f+'_h']))]),1)) for f in ('SPY','QQQ','IWM')}
json.dump(res,open(OUT+'bench_readings.json','w'),indent=1); print(json.dumps(res,indent=1))
