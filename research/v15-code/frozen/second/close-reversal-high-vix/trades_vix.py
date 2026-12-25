"""Trade by trade: the VIX variation against the first rule, both from my own replication; and the border of the VIX condition."""
import json
import numpy as np
OUT='@V15_WORK@/work/repl-C/'
A=json.load(open(OUT+'my_repl_close_reversal_long_1550_trades.json')); V=json.load(open(OUT+'my_repl_close_reversal_high_vix_trades.json'))
a=np.load(OUT+'my_repl_close_reversal_long_1550_thirds.npz'); v=np.load(OUT+'my_repl_close_reversal_high_vix_thirds.npz'); F=np.load(OUT+'fills.npz'); vix=F['vix']
D=a['dates'].astype('datetime64[D]')
key=lambda t:(t['fund'],t['entry_day'],t['exit_day'])
ka={key(t):t for t in A}; kv={key(t):t for t in V}
same=[k for k in kv if k in ka]; print('first',len(A),'vix',len(V),'identical entry and exit',len(same),'their bp equal',max(abs(ka[k]['bp']-kv[k]['bp']) for k in same))
# held nights
ha=a['held_into']>0; hv=v['held_into']>0
print('fund nights first',int(ha.sum()),'vix',int(hv.sum()),'vix nights not in first',int((hv&~ha).sum()))
gate=np.r_[False,(vix>=20)[:-1]][:,None]
print('nights of the first with the gate open',int((ha&gate).sum()),'equal to the vix nights',bool(((ha&gate)==hv).all()))
rest=[t for k,t in kv.items() if k not in ka]; print('vix trades with other dates',len(rest))
idx={str(x):i for i,x in enumerate(D)}
for t in rest:
    i=idx[t['entry_day']]; e=idx[t['exit_day']]
    o=[x for x in A if x['fund']==t['fund'] and x['entry_day']<=t['entry_day'] and (x['exit_day'] is None or x['exit_day']>=t['exit_day'])]
    print('  ',key(t),round(t['bp'],2),'inside first trade',[(x['entry_day'],x['exit_day'],round(x['bp'],2)) for x in o],'VIX before entry',vix[i],'the day before',vix[i-1],'before exit',vix[e])
part=ha&~gate; gr=np.where(ha,a['fund_return'],0)/3
print('gross bp of capital: first',round(float(gr.sum()),1),'of it nights with the gate open',round(float((gr*(ha&gate)).sum()),1),'gate shut',round(float((gr*part).sum()),1),'nights shut',int(part.sum()),'mean per night open/shut',round(float(3*gr[ha&gate].mean()),1),round(float(3*gr[part].mean()),1))
near=np.where(np.abs(vix-20)<0.05)[0]; print('sessions with VIX before within 0.05 of 20',[(str(D[i]),round(float(vix[i]),4)) for i in near])
print('sessions with the gate open',int((vix>=20).sum()),'of',len(vix))
cal=np.load('@V15_WORK@/dev/us_1m/cal.npz'); w=cal['vix_prev']; print('my vix against cal vix_prev: differ',int((np.abs(w-vix)>1e-9)[1:].sum()),'first session mine',vix[0],'cal',w[0])
