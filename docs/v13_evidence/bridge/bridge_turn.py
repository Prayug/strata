#!/usr/bin/env python3
"""One real turn through the in-app assistant of a sandbox server: POST /api/ask, poll until done, print a compact summary.
Usage: bridge_turn.py <port> "<question>" [conversation id]   (full conversation JSON saved under $S/bridge/)"""
import json, sys, time, urllib.request, os
port, text = sys.argv[1], sys.argv[2]
conv = sys.argv[3] if len(sys.argv) > 3 else None
S = '<scratch>'
base = f'http://127.0.0.1:{port}'
def call(method, path, body=None, timeout=60):
    req = urllib.request.Request(base + path, method=method, data=(json.dumps(body).encode() if body is not None else None),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())
t0 = time.time()
st = call('POST', '/api/ask', {'text': text, 'conversation': conv})
sid = st.get('conversation') or st.get('id') or st.get('sid')
print('started', {k: (v if not isinstance(v, (dict, list)) else '...') for k, v in st.items()})
last = None
while time.time() - t0 < 600:
    time.sleep(3)
    c = call('GET', f'/api/ask/{sid}')
    running = c.get('running') or c.get('busy') or (c.get('turn') or {}).get('running')
    turns = c.get('turns') or []
    state = (turns[-1].get('status') if turns else None)
    if state != last:
        print(f'  {time.time()-t0:5.0f}s state={state} running={running}'); last = state
    if turns and state in ('done', 'error', 'stopped', 'failed') and not running:
        break
os.makedirs(S + '/bridge', exist_ok=True)
json.dump(c, open(f'{S}/bridge/{sid}.json', 'w'), indent=1, default=str)
print('conversation', sid, 'seconds %.0f' % (time.time() - t0), 'keys', sorted(c.keys()))
t = (c.get('turns') or [{}])[-1]
print('turn keys', sorted(t.keys()))
for k in ('status', 'error', 'problem', 'seconds', 'cost', 'usage', 'model'):
    if t.get(k) is not None: print(' ', k, '=', json.dumps(t.get(k), default=str)[:300])
tools = t.get('tools') or t.get('tool_calls') or t.get('steps') or []
for x in tools:
    if isinstance(x, dict):
        print('  tool:', x.get('name') or x.get('tool'), json.dumps(x.get('input') or x.get('args') or {}, default=str)[:260], '->', str(x.get('summary') or x.get('status') or '')[:120])
ans = t.get('answer') or t.get('text') or t.get('reply') or ''
print('ANSWER (%d chars):' % len(ans)); print(ans[:2600])
for k in ('results', 'result_ids', 'cards', 'pages'):
    if t.get(k): print(k, json.dumps(t.get(k), default=str)[:400])
