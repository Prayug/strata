import sys, os, time, collections
S = "<scratch>"
os.environ.update(STRATA_DATA_DIR=f"{S}/sandbox/perf2", STRATA_NO_DOTENV="1", STRATA_OFFLINE="1", STRATA_SECRET_STORE="file", POLARS_MAX_THREADS="2")
sys.path.insert(0, f"{S}/perf2/tree"); sys.path.insert(1, f"{S}/perf2")
import diff2, numpy as np, polars as pl
from pathlib import Path
from strata.data.store import MarketStore
from strata.plan import backtest as B, schema as SC
from strata.engine import engine as E, market as M
from strata.engine.market import contract_key, TRADE_BAR_SECONDS
st = MarketStore(Path(f"{S}/sandbox/perf2") / "market")
plan = SC.Backtest.model_validate(diff2.plans()["prof_0935"])
grab = []
orig = M.DayChain.from_trade_arrays.__func__
def spy(cls, a, r=0.04):
    grab.append(a); return orig(cls, a, r)
M.DayChain.from_trade_arrays = classmethod(spy)
B.run(plan, st)
acc = collections.defaultdict(float)
def T(label, t0):
    t = time.perf_counter(); acc[label] += t - t0; return t
class X: pass
for a in grab:
    self = X()
    t = time.perf_counter()
    t_raw = np.asarray(a["ts"], np.int64); e = np.asarray(a["expiration"]); strike_raw = np.asarray(a["strike"])
    is_call = np.asarray(a["is_call"], bool)
    t = T("a asarray", t)
    key = contract_key(e, is_call, strike_raw)
    t = T("b contract_key", t)
    dt, dk = np.diff(t_raw), np.diff(key)
    okk = np.all((dt > 0) | ((dt == 0) & (dk > 0)))
    assert okk
    order = slice(None)
    t = T("c sorted check", t)
    n = len(key)
    self.ts = t_raw[order].astype(np.int64); self.exp = e[order].astype(np.int64); self.strike = strike_raw[order].astype(float); self.is_call = is_call[order]; self.key = key[order]
    t = T("d ts/exp/strike copies", t)
    nan = np.full(n, np.nan)
    last = np.asarray(a["last"]).astype(float)[order]
    self.trade_based = (~np.isfinite(nan) | ~np.isfinite(nan)) & np.isfinite(last)
    self.bid, self.ask = nan, nan.copy()
    if self.trade_based.any():
        self.bid = np.where(self.trade_based, last, self.bid)
        self.ask = np.where(self.trade_based, last, self.ask)
    t = T("e bid/ask", t)
    self.bid_size = np.full(n, -1, np.int64); self.ask_size = np.full(n, -1, np.int64)
    self.volume = np.asarray(a["volume"])[order].astype(np.int64)
    self.oi = np.full(n, -1, np.int64)
    self.quote_ts = np.asarray(a["quote_ts"], np.int64)[order].astype(np.int64)
    self.print_start = self.quote_ts - np.where(self.trade_based, TRADE_BAR_SECONDS, 0)
    self.under = np.asarray(a["underlying_price"])[order].astype(float)
    self.mid = (self.bid + self.ask) / 2
    t = T("f sizes..mid", t)
    self._iv, self._delta, self._gamma, self._theta, self._vega = (np.full(n, np.nan) for _ in range(5))
    t = T("g greeks nan", t)
    self.snap_start = np.flatnonzero(np.r_[True, self.ts[1:] != self.ts[:-1]]) if n else np.zeros(0, np.intp)
    self.snap_ts = self.ts[self.snap_start]
    self.snap_end = np.r_[self.snap_start[1:], len(self.ts)]
    self._ss, self._se = self.snap_start.tolist(), self.snap_end.tolist()
    t = T("h snaps", t)
    self._filled = np.isfinite(self._iv) & np.isfinite(self._delta)
    self._unfilled = int(self._filled.size - self._filled.sum())
    t = T("i filled", t)
for k, v in sorted(acc.items()): print(f"{k:32s} {v:.3f}s  {v/len(grab)*1000:.3f} ms/session")
print("total", sum(acc.values()), "rows", np.mean([len(a['ts']) for a in grab]))
