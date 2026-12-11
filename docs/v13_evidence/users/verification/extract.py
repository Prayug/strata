import json, ast, sys
J=sys.argv[1]
labels={}; out=[]
for l in open(J):
    o=json.loads(l)
    if o['type']=='started': labels[o['agentId']]=o['label']
    elif o['type']=='result':
        r=o['result']
        if isinstance(r,str):
            try: r=json.loads(r)
            except Exception:
                try: r=ast.literal_eval(r)
                except Exception: r={'raw':r}
        out.append((labels.get(o['agentId']),r))
json.dump(out,open('journal_parsed.json','w'),indent=1,default=str)
for lab,r in out:
    if not isinstance(r,dict): print(lab, str(r)[:200]); continue
    print('=====',lab, list(r.keys()))
    if 'ask' in r: print('ASK:',r['ask'])
    if 'answer' in r:
        print('ANSWER:',r['answer'])
        print('RESULT_IDS:',r.get('result_ids'))
