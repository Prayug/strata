import re,sys,html
for f,pats in (('nyse_auctions.html',['3:59','offsetting','MOC','Arca']),('fr_2018_23277.htm',['3:50 p.m','3:55 p.m','3:58 p.m','perative','ffective']),('eta2018_82.html',['3:55','3:58','3:50','October 29'])):
    t=open('@V15_WORK@/work/repl-C/web/'+f,encoding='utf-8',errors='replace').read()
    t=re.sub(r'(?is)<(script|style).*?</\1>',' ',t); t=re.sub(r'(?s)<[^>]+>',' ',t); t=html.unescape(t); t=re.sub(r'\s+',' ',t)
    open('@V15_WORK@/work/repl-C/web/'+f+'.txt','w').write(t)
    print('=====',f,len(t))
    seen=0
    for m in re.finditer('|'.join(map(re.escape,pats)),t):
        if m.start()<seen: continue
        a=max(0,m.start()-160); b=min(len(t),m.end()+260); print('...',t[a:b]); seen=b
