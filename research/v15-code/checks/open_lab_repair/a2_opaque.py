"""What the count and the identity of a signal see of a table in a polars frame, a pyarrow table and a fitted sklearn model. SYNTHETIC noise."""
from lib import *
import polars as pl, pyarrow as pa
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier, GradientBoostingClassifier
S = 1540
g = np.random.default_rng(3)
ret = g.normal(0, 4e-4, (S, M))
m = D.from_arrays(days(S, "2016-01-04"), {"SPY": bars_from(ret, g.normal(0, .004, S), 3)}, vix_prev=15 + 5 * g.random(S), label="SYNTHETIC noise 3")
b = m.symbols["SPY"]
def features(d, sym):
    b = d.symbols[sym]; o = b.open[:, 0]
    x = np.stack([b.close[:, 59] / o - 1, b.close[:, 29] / o - 1, np.nanmax(b.high[:, :60], axis=1) / o - 1, np.nanmin(b.low[:, :60], axis=1) / o - 1, o / b.prev_close_adj - 1, d.vix_prev], axis=1)
    return np.nan_to_num(x)
X = features(m, "SPY"); y = (b.open[:, 330] > b.open[:, 61]).astype(int)
def described(name, fn):
    w = St.Signal(fn).describe(); print(f"{name}: values {w['values']} sha {w['sha']} carries { {k: v[0] for k, v in w['carries'].items()} }", flush=True)
    return w["sha"]
if __name__ == "__main__":
    for name, mk in (("tree", lambda k: DecisionTreeClassifier(max_depth=None, random_state=0).fit(X[:k], y[:k])), ("forest", lambda k: RandomForestClassifier(30, random_state=0).fit(X[:k], y[:k])),
                     ("hist", lambda k: HistGradientBoostingClassifier(max_iter=100, random_state=0).fit(X[:k], y[:k])), ("gb", lambda k: GradientBoostingClassifier(n_estimators=50, random_state=0).fit(X[:k], y[:k]))):
        a, c = mk(700), mk(1500)
        def make(model):
            def f(d, sym, p):
                return np.full(len(d), 61), np.where(model.predict(features(d, sym)) == 1, 1, -1)
            return f
        same = described(name + " on 700", make(a)) == described(name + " on 1500", make(c))
        print("   same identity:", same)
    def table(frame):
        def f(d, sym, p):
            t = dict(zip(frame["date"].to_list(), frame["side"].to_list()))
            return np.full(len(d), 61), np.array([t.get(str(x), 0) for x in d.dates])
        return f
    dd = m.dates.astype(str).tolist()
    p1, p2 = pl.DataFrame({"date": dd, "side": np.where(y == 1, 1, -1)}), pl.DataFrame({"date": dd, "side": np.where(y == 1, -1, 1)})
    print("   same identity polars:", described("polars up", table(p1)) == described("polars down", table(p2)))
    print("   same identity arrow:", described("arrow up", table(p1.to_arrow())) == described("arrow down", table(p2.to_arrow())))
    # does the lab give a changed table the old answers?
    rule = {"symbol": "SPY", "entry": {"type": "custom", "name": "from_frame"}, "exit": {"at": "15:00"}}
    for name, p in (("p1", p1), ("p2", p2)):
        St.register_signal("from_frame")(table(p))
        one(rule, m, f"a2_{name}", full=False)
