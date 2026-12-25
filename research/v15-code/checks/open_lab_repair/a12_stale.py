"""A table in a polars frame, stated as outside knowledge, is corrected and evaluated again under the same name in the same process. SYNTHETIC."""
from lib import *
import polars as pl
S = 1540; g = np.random.default_rng(3); ret = g.normal(0, 4e-4, (S, M))
m = D.from_arrays(days(S, "2016-01-04"), {"SPY": bars_from(ret, g.normal(0, .004, S), 3)}, vix_prev=15 + 5 * g.random(S), label="SYNTHETIC noise 3")
b = m.symbols["SPY"]; right = np.where(b.open[:, 330] > b.open[:, 61], 1, -1); dd = m.dates.astype(str).tolist()
def use(side):
    frame = pl.DataFrame({"date": dd, "side": side})
    @St.register_signal("sentiment", outside="sentiment scores, published the evening before")
    def f(d, sym, p):
        t = dict(zip(frame["date"].to_list(), frame["side"].to_list()))
        return np.full(len(d), 61), np.array([t.get(str(x), 0) for x in d.dates])
RULE = {"symbol": "SPY", "entry": {"type": "custom", "name": "sentiment"}, "exit": {"at": "15:00"}}
r = reg("a12")
ev = lambda: St.evaluate(RULE, m, registry=r, team="T", family="f", full=False)
use(right); x = ev(); use(-right); y = ev(); St._audits.clear(); z = ev()
print("first table", round(x["metrics"]["mean_bp"], 1), "bp | corrected table, every side turned round:", round(y["metrics"]["mean_bp"], 1), "bp recorded | the same in a new process", round(z["metrics"]["mean_bp"], 1), "bp | sha", x["signal_sha"], y["signal_sha"], z["signal_sha"], "| trials counted", r.trials("f"))
