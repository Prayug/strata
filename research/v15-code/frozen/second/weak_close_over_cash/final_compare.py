"""Final state of both files: made-up arithmetic is in test_made_up.py; here the development record against the first implementation, and the window argument."""
import json, hashlib, importlib.util, time
import numpy as np
W='@V15_WORK@/'; ROOT=W+'dev'; OUT=W+'work/repl-C/'
def load(name):
    s=importlib.util.spec_from_file_location(name,OUT+name+'.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
D=lambda k:str(np.datetime64(int(k),'D')); res={'written':time.strftime('%Y-%m-%d %H:%M:%S %Z')}
for name,tid in (('repl_close_reversal_long_1550','dev-c66c260483f1cee3-db187ede'),('repl_close_reversal_high_vix','dev-a556eb0ddef13d2d-81f888fd')):
    m=load(name); Z=np.load(W+f'registry/vec/{tid}.npz'); r={'sha256':hashlib.sha256(open(OUT+name+'.py','rb').read()).hexdigest(),'first':tid}
    before=np.load(OUT+f'my_{name}_thirds.npz')
    for acc in ('thirds','shares'):
        o=m.run(ROOT,('dev',),accounting=acc); assert np.array_equal(o['dates'],Z['dates'])
        dn=o['net']-Z['net']; de=(o['net']-o['bench'])-Z['excess']
        if acc=='thirds': r['unchanged since my figures were written']=bool(np.allclose(o['net'],before['net'],atol=1e-12) and np.allclose(o['bench'],before['bench'],atol=1e-12))
        r[acc]={'days':[len(Z['net']),len(o['net'])],'traded days first/mine':[int(Z['traded'].sum()),int(o['traded'].sum())],'traded flags equal':bool(np.array_equal(Z['traded'],o['traded'])),'trades mine':len(o['trades']),
            'mean net first/mine':[float(Z['net'].mean()),float(o['net'].mean())],'mean excess first/mine':[float(Z['excess'].mean()),float((o['net']-o['bench']).mean())],
            'largest daily difference net':float(np.abs(dn).max()),'on':D(o['dates'][np.argmax(np.abs(dn))]),'days over 0.1 bp net':int((np.abs(dn)>.1).sum()),'largest daily difference excess':float(np.abs(de).max()),'days over 0.1 bp excess':int((np.abs(de)>.1).sum())}
    w=m.run(ROOT,window=('2020-01-01','2021-12-31')); full=m.run(ROOT); k=full['dates']>=np.datetime64('2020-01-01').astype(int)
    r['window 2020-2021']={'sessions':len(w['net']),'net same as cut from the whole':bool(np.allclose(w['net'],full['net'][k])),'trades touching it':len(w['trades']),'counts':w['counts'],'mean net':float(w['net'].mean()),'mean excess':float((w['net']-w['bench']).mean())}
    res[name]=r
json.dump(res,open(OUT+'comparison.json','w'),indent=1); print(json.dumps(res,indent=1))
