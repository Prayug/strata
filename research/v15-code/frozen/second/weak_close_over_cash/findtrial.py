import json
R='@V15_WORK@/registry/'
rows=[json.loads(l) for l in open(R+'trials.jsonl') if l.strip()]
print(len(rows)); 
hit=[r for r in rows if 'c66c260483f1cee3' in json.dumps(r)]
print('keys',list(hit[0].keys()) if hit else None)
for r in hit[:3]: print({k:(v if len(json.dumps(v))<400 else str(v)[:400]) for k,v in r.items() if k not in ('summary',)})
def spec(r):
    for k in ('spec','params','config','parameters'):
        if k in r: return r[k]
    return None
n=0
for r in rows:
    s=json.dumps(r)
    if '"vix"' in s and '"ibs"' in s and 'close-reversal' in s:
        sp=spec(r); 
        if sp and sp.get('at')==10 and sp.get('thr')==0.3 and sp.get('hold')==1 and sp.get('fill')=='close' and sp.get('vix')==20:
            n+=1; print({k:(v if len(json.dumps(v))<300 else str(v)[:300]) for k,v in r.items()})
print('matches',n)
