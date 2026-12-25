import json
R='@V15_WORK@/registry/'
for l in open(R+'trials.jsonl'):
    if 'dev-c66c260483f1cee3-db187ede' in l or 'dev-a556eb0ddef13d2d-81f888fd' in l:
        r=json.loads(l)
        if r['id'] in ('dev-c66c260483f1cee3-db187ede','dev-a556eb0ddef13d2d-81f888fd'):
            m=r['metrics']; print(r['id'],r['family'],json.dumps({k:v for k,v in m.items() if k not in ('audit',)})[:3500]); print()
