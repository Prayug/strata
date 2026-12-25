import re,html,os
B='@V15_WORK@/work/repl-C/web/'
for f in ('nq_rule4.html','nq2025_10.htm','nq2025_11.htm','nq2025_12.htm','nq2019.htm'):
    p=B+f
    if not os.path.exists(p): continue
    t=open(p,encoding='utf-8',errors='replace').read(); t=re.sub(r'(?is)<(script|style).*?</\1>',' ',t); t=re.sub(r'(?s)<[^>]+>',' ',t); t=re.sub(r'\s+',' ',html.unescape(t))
    print('=====',f,len(t)); seen=0; c=0
    for m in re.finditer(r'(?i)early clos|closes early|MOC Orders? (?:may be entered|entered)|Market On Close Order',t):
        if m.start()<seen or c>8: continue
        a=max(0,m.start()-220); b=min(len(t),m.end()+420); print('...',t[a:b]); seen=b; c+=1
