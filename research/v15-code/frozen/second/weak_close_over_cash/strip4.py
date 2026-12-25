import re,html
B='@V15_WORK@/work/repl-C/web/'
def text(f):
    t=open(B+f,encoding='utf-8',errors='replace').read(); t=re.sub(r'(?is)<(script|style).*?</\1>',' ',t); t=re.sub(r'(?s)<[^>]+>',' ',t); return re.sub(r'\s+',' ',html.unescape(t))
t=text('nq2025_10.htm'); print(t[:700]); seen=0; c=0
for m in re.finditer(r'3:55|3:58|early closing time',t):
    if m.start()<seen or c>10: continue
    a=max(0,m.start()-250); b=min(len(t),m.end()+300); print('...',t[a:b]); seen=b; c+=1
t=text('nq2019.htm'); i=t.find('Market on Close Order'); print('=== 2019:',t[i-20:i+900])
t=text('moomoo.html'); i=t.lower().find('trading hours nyse'); 
raw=open(B+'moomoo.html',encoding='utf-8',errors='replace').read()
for m in list(re.finditer(r'(?i)prior to the close|minutes (?:before|prior)|15:4\d|15:5\d|3:4\d|3:5\d',raw))[:6]: print('moomoo ...',re.sub(r'<[^>]+>',' ',html.unescape(raw[max(0,m.start()-250):m.end()+200])))
t=text('ibkr_moc.html')
for m in re.finditer(r'Summary of (NYSE markets|Nasdaq rules)[^.]*market-on-close',t): print('ibkr ...',t[m.start():m.start()+620]); break
