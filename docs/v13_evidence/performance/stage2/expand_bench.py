import sys, os, time, collections
S = "<scratch>"
tree = sys.argv[1]
os.environ.update(STRATA_DATA_DIR=f"{S}/sandbox/perf2", STRATA_NO_DOTENV="1", STRATA_OFFLINE="1", STRATA_SECRET_STORE="file", POLARS_MAX_THREADS="2")
sys.path.insert(0, f"{S}/perf2/{tree}"); sys.path.insert(1, f"{S}/perf2")
import diff2, numpy as np, polars as pl
from pathlib import Path
from strata.data.store import MarketStore
from strata.plan import backtest as B, schema as SC
from strata.engine import engine as E, market as M
from strata.engine.market import contract_key
from strata.core import calendar as cal
st = MarketStore(Path(f"{S}/sandbox/perf2") / "market")
plan = SC.Backtest.model_validate(diff2.plans()["prof_0935"])
grab = []
orig = E._expand_trade_core
def spy(bars, ticks, ser, d):
    grab.append((bars, ticks, ser, d)); return orig(bars, ticks, ser, d)
E._expand_trade_core = spy
B.run(plan, st)
print("sessions", len(grab), "rows/session", np.mean([g[0].height for g in grab]), "ticks", np.mean([len(g[1]) for g in grab]))
acc = collections.defaultdict(float)
def T(label, t0):
    t = time.perf_counter(); acc[label] += t - t0; return t
rows = []
for bars, ticks, ser, d in grab:
    t = time.perf_counter()
    Tk = np.asarray(sorted(ticks), np.int64)
    open_dt, close_dt = cal.session_bounds(d)
    open_t, close_t = int(open_dt.timestamp()), int(close_dt.timestamp())
    t = T("a bounds", t)
    t0 = bars["ts"].dt.epoch("s")
    b = bars.filter((t0 >= open_t) & (t0 < close_t))
    t = T("b filter", t)
    b = b.sort(["occ", "ts"])
    t = T("c sort", t)
    occ = b["occ"].to_numpy()
    t = T("d occ to_numpy", t)
    end = np.minimum(b["ts"].dt.epoch("s").to_numpy().astype(np.int64) + 60, close_t)
    px = b["close"].to_numpy().astype(float)
    vol = b["volume"].fill_null(0).to_numpy().astype(np.int64)
    e_all = b["expiration"].cast(pl.Int32).to_numpy().astype(np.int32)
    k_all = b["strike"].to_numpy().astype(float)
    t = T("e numeric to_numpy", t)
    r_all = b["right"].to_numpy()
    t = T("f right to_numpy", t)
    n = end.size
    start = np.flatnonzero(np.r_[True, occ[1:] != occ[:-1]])
    stop = np.r_[start[1:], n]
    C, nt = start.size, Tk.size
    t = T("g start/stop (occ compare)", t)
    BIG = np.int64(1) << 40
    cid = np.repeat(np.arange(C, dtype=np.int64), stop - start)
    idx = np.searchsorted(cid * BIG + end, (np.arange(C, dtype=np.int64)[:, None] * BIG + Tk[None, :]).ravel(), side="right").reshape(C, nt) - 1
    t = T("h searchsorted", t)
    ok = idx >= start[:, None]
    cum_all = np.cumsum(vol)
    base = np.r_[0, cum_all][start]
    ci, ti = np.nonzero(ok)
    ii = idx[ci, ti]
    t = T("i nonzero/index", t)
    ui = np.searchsorted(ser.end, end[ii], side="right") - 1
    und = np.where(ui >= 0, ser.c[np.maximum(ui, 0)], np.nan)
    t = T("j underlying search", t)
    cols = {"ts": [Tk[ti]], "expiration": [e_all[start][ci]], "strike": [k_all[start][ci]], "right": [r_all[start][ci]], "last": [px[ii]], "volume": [cum_all[ii] - base[ci]], "underlying_price": [und], "quote_ts": [end[ii]]}
    t = T("k cols gather", t)
    keys = contract_key(e_all[start], r_all[start] == "C", k_all[start])
    tot = cum_all[stop - 1] - base
    stats = {int(keys[j]): {"occ": occ[start[j]], "bars": int(stop[j] - start[j]), "volume": int(tot[j]), "first_print": int(end[start[j]]), "last_print": int(end[stop[j] - 1])} for j in range(C)}
    t = T("l stats dict", t)
    out = {k: np.concatenate(v) for k, v in cols.items()}
    t = T("m concatenate", t)
    ch = M.DayChain.from_trade_arrays(out, 0.0)
    t = T("n from_trade_arrays", t)
    rows.append((n, C, ci.size))
print("mean bars rows, contracts, chain rows:", np.mean(rows, axis=0), " ser.end size", ser.end.size, "occ dtype", occ.dtype, "right dtype", r_all.dtype)
tot = sum(acc.values())
for k, v in sorted(acc.items()): print(f"{k:32s} {v:.3f}s  {v/len(grab)*1000:.3f} ms/session")
print("total", tot)
