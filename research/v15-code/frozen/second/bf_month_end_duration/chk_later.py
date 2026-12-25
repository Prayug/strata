import numpy as np, polars as pl, sys
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_bf_month_end_duration as B
n=pl.read_parquet(R+"/ext/part2/clean/nyse_sessions_2010_2026.parquet"); nd=n["date"].to_numpy().astype("datetime64[D]"); s=B.scheduled_sessions(2010,2026)
bad=[]
for m in np.unique(nd.astype("datetime64[M]")):
    a=nd[nd.astype("datetime64[M]")==m]; b=s[s.astype("datetime64[M]")==m]
    if a[-1]!=b[-1] or a[-4]!=b[-4]: bad.append((str(m),str(a[-4]),str(a[-1]),str(b[-4]),str(b[-1])))
print("months 2010-2026 where exchange and scheduled bond calendar give other entry or exit days:",bad)
q=pl.read_parquet(R+"/ext/part2/clean/quality_EURUSD.parquet"); print(q.columns); print(q.tail(2))
