"""Other ordinary objects and shapes a signal is written with: refused, crashed or passed? SYNTHETIC."""
from lib import *
import array, bisect, collections, datetime as dt, functools, json, logging, math, operator, statistics, types as ty, typing, warnings
import numba, polars as pl
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier
S = 400; g = np.random.default_rng(5)
m = D.from_arrays(days(S, "2016-01-04"), {"SPY": bars_from(g.normal(0, 4e-4, (S, M)), g.normal(0, .004, S), 5), "QQQ": bars_from(g.normal(0, 4e-4, (S, M)), g.normal(0, .004, S), 6)}, vix_prev=15 + 5 * g.random(S), label="SYNTHETIC more")
b0 = m.symbols["SPY"]; up0 = (b0.open[:, 330] > b0.open[:, 61]).astype(int)
side = lambda d, sym: np.where(d.symbols[sym].close[:, 29] > d.symbols[sym].open[:, 0], 1, -1)
full = lambda d, x: (np.full(len(d), 30), x)
F = {}
def sig(f): F[f.__name__] = f; return f
@numba.vectorize
def updown(o, c): return 1 if c > o else -1
@sig
def numba_vectorize(d, sym, p): b = d.symbols[sym]; return full(d, updown(np.array(b.open[:, 0]), np.array(b.close[:, 29])))
nv = np.vectorize(lambda o, c: 1 if c > o else -1)
@sig
def numpy_vectorize(d, sym, p): b = d.symbols[sym]; return full(d, nv(b.open[:, 0], b.close[:, 29]))
@sig
def in_polars(d, sym, p):
    b = d.symbols[sym]; t = pl.DataFrame({"o": b.open[:, 0], "c": b.close[:, 29]}).with_columns(pl.when(pl.col("c") > pl.col("o")).then(1).otherwise(-1).alias("s"))
    return full(d, t["s"].to_numpy())
EXPR = pl.when(pl.col("c") > pl.col("o")).then(1).otherwise(-1).alias("s")
@sig
def polars_expr(d, sym, p): b = d.symbols[sym]; return full(d, pl.DataFrame({"o": b.open[:, 0], "c": b.close[:, 29]}).select(EXPR)["s"].to_numpy())
@sig
def plain_lists(d, sym, p): b = d.symbols[sym]; return [30] * len(d), [1 if b.close[i, 29] > b.open[i, 0] else -1 for i in range(len(d))]
@sig
def walk_forward_model(d, sym, p):  # an honest one: fitted inside the signal on earlier sessions only
    b = d.symbols[sym]; x = np.nan_to_num(np.stack([b.close[:, 29] / b.open[:, 0] - 1, b.close[:, 9] / b.open[:, 0] - 1], 1)) * 1e3; y = (np.nan_to_num(b.open[:, 330]) > np.nan_to_num(b.open[:, 30])).astype(int); out = np.zeros(len(d), int)
    for a in range(100, len(d), 100):
        if len(set(y[:a - 1])) > 1: out[a:a + 100] = np.where(LogisticRegression().fit(x[:a - 1], y[:a - 1]).predict(x[a:a + 100]) == 1, 1, -1)
    return np.where(out != 0, 30, -1), out
Params = collections.namedtuple("Params", "at last"); P1 = Params(30, 29)
@sig
def named_tuple(d, sym, p): b = d.symbols[sym]; return np.full(len(d), P1.at), np.where(b.close[:, P1.last] > b.open[:, 0], 1, -1)
class Td(typing.TypedDict):
    at: int
@functools.lru_cache(maxsize=None)
def ema_weights(n): return np.exp(-np.arange(n)[::-1] / 10)
@sig
def cached_helper(d, sym, p): b = d.symbols[sym]; w = ema_weights(30); return full(d, np.where((np.nan_to_num(b.close[:, :30]) * w).sum(1) / w.sum() < np.nan_to_num(b.close[:, 29]), 1, -1))
@sig
def two_symbols(d, sym, p): a, b = d.symbols["SPY"], d.symbols["QQQ"]; return full(d, np.where(a.close[:, 29] / a.open[:, 0] > b.close[:, 29] / b.open[:, 0], 1, -1))
@sig
def reads_index_of(d, sym, p): i = d.index_of("2016-06-01"); return full(d, side(d, sym) * np.where(np.arange(len(d)) >= i, 1, 1))
pipe = make_pipeline(StandardScaler(), DecisionTreeClassifier(random_state=0)).fit(np.nan_to_num(b0.close[:, :60:10] / b0.open[:, :1]), up0)
@sig
def tree_in_a_pipeline(d, sym, p): b = d.symbols[sym]; return np.full(len(d), 61), np.where(pipe.predict(np.nan_to_num(b.close[:, :60:10] / b.open[:, :1])) == 1, 1, -1)
bits = array.array("b", (2 * up0 - 1).tolist())
@sig
def array_array(d, sym, p): return np.full(len(d), 61), np.where(d.symbols[sym].close[:, 29] > 0, np.array([bits[i] if i < len(bits) else 1 for i in range(len(d))]), 1)
for name, f in F.items():
    St.register_signal(name)(f)
    try:
        a = St.audit_signal(name, {}, "SPY", m)
        print(f"{name}: passed {a.get('passed')} values {a['signal']['values']} agreement {a.get('agreement_on_other_prices')} fixed {a.get('fixed_pattern')} reads {a.get('reads_its_data')} {str(a.get('reason') or '')[:200]}", flush=True)
    except Exception as err:
        print(f"{name}: CRASH {type(err).__name__}: {str(err)[:300]}", flush=True)
