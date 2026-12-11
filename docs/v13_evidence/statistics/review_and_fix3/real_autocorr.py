"""REAL SPY daily record (sandbox clone, read through the store). How alike are neighbouring sessions' outcomes for the measures
that horizon() scores 0 or 1? Lag-1..3 correlation of the 0/1 outcome, and the variance inflation of a mean over a long run
(1 + 2*sum of correlations to lag 30): the factor by which Wilson's variance is too small."""
import os, numpy as np
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
from strata.data.store import MarketStore
d = MarketStore().read_daily("SPY").sort("date")
print("rows", d.height, d["date"][0], d["date"][-1])
op, cl = d["open"].to_numpy().astype(float), d["close"].to_numpy().astype(float); dates = d["date"].to_list()
n = len(cl); mon = np.array([x.year * 12 + x.month for x in dates])
last = np.r_[mon[1:] != mon[:-1], True]; end_close = np.empty(n); prev_end = np.full(n, np.nan)
e = np.nan
for i in range(n - 1, -1, -1):
    if last[i]: e = cl[i]
    end_close[i] = e
pe = np.nan
for i in range(n):
    prev_end[i] = pe
    if last[i]: pe = cl[i]
ma20 = np.array([cl[max(0, i - 19):i + 1].mean() for i in range(n)])
out = {"A month's final close above this close": (end_close > cl)[~last & (mon != mon[-1])], "B close above last month's final close": (cl > prev_end)[~np.isnan(prev_end)],
       "C close above its 20-session average": (cl > ma20)[20:], "D next close above this open": (cl[1:] > op[:-1]), "control: close above the same session's open": cl > op}
for k, o in out.items():
    x = o.astype(float) - o.mean(); v = (x * x).mean()
    r = [float((x[j:] * x[:-j]).mean() / v) for j in range(1, 31)]
    print(f"{k:45s} n={len(o):5d} rate={100*o.mean():.1f}%  corr lag1..3 = {r[0]:+.2f} {r[1]:+.2f} {r[2]:+.2f}   variance inflation (lags to 30) = {1 + 2*sum(r):.1f}  -> a true 95% range is about {math.sqrt(max(1 + 2*sum(r), 0)) if (math:=__import__('math')) else 0:.1f}x Wilson's width")
