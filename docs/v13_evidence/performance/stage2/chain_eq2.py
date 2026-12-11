"""perf2: a session's chain built three ways from the sandbox's real trade bars: through the data frame (the plain path), from
_expand_trade_core's arrays, and from _trade_chain_arrays (new). Every attribute of the chain and the statistics (order included)
must be identical. Then made-up files that the new reading must hand back (None) or treat the same."""
import os, sys, time
S = "<scratch>"
os.environ.update(STRATA_DATA_DIR=f"{S}/sandbox/perf2", STRATA_NO_DOTENV="1", STRATA_OFFLINE="1", POLARS_MAX_THREADS="2")
sys.path.insert(0, f"{S}/perf2/{sys.argv[1] if len(sys.argv) > 1 else 'tree'}")
from datetime import timedelta, date, datetime, timezone
from pathlib import Path
import numpy as np, polars as pl
from strata.core import calendar as cal
from strata.data.store import MarketStore
from strata.engine import market as M
st = MarketStore(Path(f"{S}/sandbox/perf2/market"))
step = int(sys.argv[2]) if len(sys.argv) > 2 else 9
COLS = ["ts", "occ", "expiration", "strike", "right", "close", "volume"]

def same_chain(c1, c2, where):
    assert set(c1.__dict__) == set(c2.__dict__), set(c1.__dict__) ^ set(c2.__dict__)
    for k, v in c1.__dict__.items():
        w = c2.__dict__[k]
        if isinstance(v, np.ndarray):
            assert v.dtype == w.dtype and v.shape == w.shape and np.array_equal(v, w, equal_nan=v.dtype.kind == "f"), (where, k, v.dtype, w.dtype)
        else:
            assert v == w and type(v) is type(w), (where, k)

def same_stats(s1, s2, where):
    assert list(s1.items()) == list(s2.items()), (where, "stats")
    for a, b in zip(s1.items(), s2.items()):
        assert type(a[0]) is type(b[0]) and all(type(a[1][k]) is type(b[1][k]) for k in a[1]), (where, "stats types")

def three_ways(bars, ticks, ser, d, where, must_take=None):
    df, s1 = M.expand_trade_bars(bars, ticks, ser, d)
    a, s2 = M._expand_trade_core(bars, ticks, ser, d)
    got = M._trade_chain_arrays(bars, ticks, ser, d)
    if must_take is not None:
        assert (got is not None) == must_take, (where, "taken" if got is not None else "handed back")
    same_stats(s1, s2, where)
    if got is None:
        return "handed back"
    b, s3 = got
    same_stats(s1, s3, where)
    if df.is_empty():
        assert a is None and b is None, where
        return "empty"
    c1, c2, c3 = M.DayChain(df, 0.04), M.DayChain.from_trade_arrays(a, 0.04), M.DayChain.from_trade_arrays(b, 0.04)
    same_chain(c1, c2, where); same_chain(c1, c3, where)
    for i in np.linspace(0, len(c1.ts) - 1, 7).astype(int):
        for g in ("iv", "delta", "gamma", "theta", "vega"):
            x, y = float(getattr(c1, g)[int(i)]), float(getattr(c3, g)[int(i)])
            assert x == y or (x != x and y != y), (where, g)
    return "taken"

n = {"taken": 0, "handed back": 0, "empty": 0}
t0 = time.time()
for sym in ("SPY", "QQQ", "IWM"):
    ds = st.option_dataset(sym, "trade")
    days = sorted(st.option_bar_index(sym, dataset=ds)["date"].unique().to_list())
    ser = M.UnderlyingSeries(st.read_best_bars(sym, days[0] - timedelta(days=5), days[-1]), official=st.official_closes(sym, days[0] - timedelta(days=5), days[-1]))
    for k, d in enumerate(days[::step]):
        o, c = cal.session_bounds(d)
        ticks = list(range(int(o.timestamp()), int(c.timestamp()) + 1, 60))
        whole = st.read_option_bars(sym, d, dataset=ds, columns=COLS)
        n[three_ways(whole, ticks, ser, d, (sym, d, "whole"))] += 1
        n[three_ways(whole.filter(pl.col("expiration") == d), ticks, ser, d, (sym, d, "same day"))] += 1
        if k % 3 == 0:  # coarser clocks and a clock that starts late
            n[three_ways(whole, ticks[::5], ser, d, (sym, d, "5 min"))] += 1
            n[three_ways(whole.filter(pl.col("expiration") > d), ticks[37:], ser, d, (sym, d, "later"))] += 1
print("real sessions:", n, f"{time.time() - t0:.0f}s")
assert n["handed back"] == 0, "a real session was handed back: the sandbox store has a file the new reading does not take"

# made-up files (SYNTHETIC): each is one real session's rows, damaged in one way
sym = "SPY"; ds = st.option_dataset(sym, "trade")
days = sorted(st.option_bar_index(sym, dataset=ds)["date"].unique().to_list())
d = days[len(days) // 2]
ser = M.UnderlyingSeries(st.read_best_bars(sym, d - timedelta(days=5), d), official=st.official_closes(sym, d - timedelta(days=5), d))
o, c = cal.session_bounds(d)
ticks = list(range(int(o.timestamp()), int(c.timestamp()) + 1, 60))
base = st.read_option_bars(sym, d, dataset=ds, columns=COLS).filter(pl.col("expiration") == d)
occs = base["occ"].unique().sort().to_list()
cases = {
    "as stored": (base, True),
    "rows shuffled": (base.sample(fraction=1.0, shuffle=True, seed=7), True),
    "rows reversed": (base.reverse(), True),
    "two bars of one contract at one time": (pl.concat([base, base.head(40).with_columns(pl.col("close") + 0.5)]), False),
    "one symbol, two strikes": (base.with_columns(pl.when(pl.col("occ") == occs[3]).then(pl.col("strike") + (pl.col("ts").dt.minute() % 2)).otherwise(pl.col("strike")).alias("strike")), False),
    "two symbols, one set of numbers": (base.with_columns(pl.when((pl.col("occ") == occs[5]) & (pl.col("ts").dt.minute() % 2 == 0)).then(pl.lit(occs[5] + "X")).otherwise(pl.col("occ")).alias("occ")), False),
    "a missing strike": (base.with_columns(pl.when(pl.int_range(pl.len()) == 17).then(None).otherwise(pl.col("strike")).alias("strike")), False),
    "a missing symbol": (base.with_columns(pl.when(pl.int_range(pl.len()) == 23).then(None).otherwise(pl.col("occ")).alias("occ")), False),
    "a missing close and volume": (base.with_columns(pl.when(pl.int_range(pl.len()) % 50 == 3).then(None).otherwise(pl.col("close")).alias("close"), pl.when(pl.int_range(pl.len()) % 40 == 1).then(None).otherwise(pl.col("volume")).alias("volume")), True),
    "bars before the open and after the close": (pl.concat([base, base.head(30).with_columns(pl.col("ts") - pl.duration(hours=9)), base.tail(30).with_columns(pl.col("ts") + pl.duration(hours=7))]), True),
    "symbols whose order is not the numbers' order": (base.with_columns(pl.col("occ").str.reverse().alias("occ")), True),
    "one contract only": (base.filter(pl.col("occ") == occs[0]), True),
    "nothing inside the session": (base.with_columns(pl.col("ts") + pl.duration(hours=12)), None),
    "times a fraction of a second apart": (pl.concat([base, base.head(60).with_columns(pl.col("ts") + pl.duration(milliseconds=250), pl.col("close") + 0.25)]), True),
}
for name, (frame, must) in cases.items():
    r = three_ways(frame, ticks, ser, d, name, must_take=must)
    print(f"  {name}: {r}")
print("made-up files:", len(cases), "as expected")
