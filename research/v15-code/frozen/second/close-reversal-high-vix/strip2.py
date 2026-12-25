import re,html,os
B='@V15_WORK@/work/repl-C/web/'
for f,pats in (('nq2025.htm',['3:55 p.m','early clos','closes early']),('ibkr_moc.html',['3:5','15:5','15:4','3:4','minutes','cutoff','cut-off','deadline']),('moomoo.html',['prior to the close','15 minutes','before the close']),('nq_openclose.html',['3:5','early','12:5']),('finra.html',['minutes before','on-close','close'])):
    p=B+f
    if not os.path.exists(p): continue
    t=open(p,encoding='utf-8',errors='replace').read(); t=re.sub(r'(?is)<(script|style).*?</\1>',' ',t); t=re.sub(r'(?s)<[^>]+>',' ',t); t=re.sub(r'\s+',' ',html.unescape(t))
    print('=====',f,len(t)); seen=0; c=0
    for m in re.finditer('|'.join(map(re.escape,pats)),t):
        if m.start()<seen or c>9: continue
        a=max(0,m.start()-200); b=min(len(t),m.end()+250); print('...',t[a:b]); seen=b; c+=1
