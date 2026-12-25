"""V15 research kit: point-in-time packs, one conservative simulator, matched controls, a look-ahead audit that replays a signal on truncated
history, and a register that every evaluation writes to before its figures are returned. Written independently of strata.lab.

Clock. Column m of a session is the bar that starts at 09:30 + m minutes New York. A decision taken "at minute e" may use bars 0..e-1 and fills at
the open of bar e. nm[s] is the scheduled length (390, or 210 on an early close). Everything daily is computed from bars, so a truncated pack
recomputes it; a session's own daily values are known only after its close: use prev(...) to shift.
"""
from __future__ import annotations
import copy, fcntl, hashlib, json, math, os, time
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
from numba import njit

W = Path(os.environ.get("V15_W", ".")); SPLIT = os.environ.get("V15_SPLIT", "dev")
ROOT = Path(os.environ.get("V15_ROOT", W / ("dev" if SPLIT == "dev" else "sealed/val"))); REG = Path(os.environ.get("V15_REG", W / "registry"))
SYMS = ("SPY", "QQQ", "IWM"); COST = {"SPY": 0.5, "QQQ": 0.5, "IWM": 1.0}; STOP_EXTRA = 0.5; M = 390
COST_PTS = {"NQ": (.25 + 2.25 / 20, .25), "ES": (.25 + 2.25 / 50, .25)}   # futures costs in index points: (one tick plus $2.25 commission a side, one more tick on a stop)
WHY = ("none", "stop", "target", "time", "close", "UNPRICEABLE", "unfilled", "invalid")
TOL = 5            # minutes: a fill or a clock exit may wait this long for the next printed bar; later than that it is not a clean trade
VERSION = "v15kit-1"


class SeenTheFuture(RuntimeError): ...
class NotRegistered(RuntimeError): ...


# ------------------------------------------------------------------------------------------------ intraday pack
class Sym:
    def __init__(self, B, div, split): self.B, self.div, self.split = B, div, split; self._c = {}
    O = property(lambda s: s.B[0]); H = property(lambda s: s.B[1]); L = property(lambda s: s.B[2]); C = property(lambda s: s.B[3]); V = property(lambda s: s.B[4])
    def cached(self, key, fn):
        if key not in self._c: self._c[key] = fn()
        return self._c[key]
    def daily(self):
        """open (09:30 bar's open; NaN when that bar is missing), high, low, close (last bar), volume of each session, and prev_close less today's dividend."""
        def f():
            C, have = self.C, np.isfinite(self.C); S, Mx = C.shape; anyb = have.any(1); last = np.where(anyb, Mx - 1 - np.argmax(have[:, ::-1], 1), 0)
            with np.errstate(all="ignore"):
                hi = np.where(anyb, np.fmax.reduce(self.H, axis=1), np.nan); lo = np.where(anyb, np.fmin.reduce(self.L, axis=1), np.nan)
            cl = np.where(anyb, C[np.arange(S), last], np.nan)
            pc = np.concatenate([[np.nan], cl[:-1]]) / self.split - self.div
            return {"open": self.O[:, 0].copy(), "high": hi, "low": lo, "close": cl, "volume": np.nansum(self.V, 1), "prev_close": pc, "last_bar": np.where(anyb, last, -1)}
        return self.cached("daily", f)
    def vwap(self):
        def f():
            tp = (self.H + self.L + self.C) / 3; v = np.where(np.isfinite(tp) & np.isfinite(self.V), self.V, 0.0); cv = np.cumsum(v, 1)
            with np.errstate(all="ignore"): return np.where(cv > 0, np.cumsum(np.where(v > 0, tp * v, 0.0), 1) / cv, np.nan)
        return self.cached("vwap", f)
    def px(self):
        """Last known price at the close of each bar (bars without a print carry the last one forward)."""
        def f():
            i = np.where(np.isfinite(self.C), np.arange(self.C.shape[1]), 0); np.maximum.accumulate(i, axis=1, out=i); return self.C[np.arange(self.C.shape[0])[:, None], i]
        return self.cached("px", f)


class Pack:
    def __init__(self, dates, nm, vix_prev, syms, meta): self.dates, self.nm, self.vix_prev, self.sym, self.meta = dates, nm, vix_prev, syms, meta; self.S = len(dates)
    def __getitem__(self, k): return self.sym[k]
    def eligible(self):
        if "ok24" in self.meta: return (self.dates >= np.datetime64(self.meta["trade_from"])) & (self.dates <= np.datetime64(self.meta["trade_to"])) & self.meta["ok24"][:self.S]
        return (self.dates >= np.datetime64(self.meta["trade_from"])) & (self.dates <= np.datetime64(self.meta["trade_to"]))
    def year(self): return self.dates.astype("datetime64[Y]").astype(int) + 1970
    def weekday(self): return (self.dates.astype("datetime64[D]").astype(int) + 3) % 7   # Monday 0


def load_intraday(symbols=SYMS) -> Pack:
    c = np.load(ROOT / "us_1m/cal.npz"); meta = json.loads((ROOT / "meta.json").read_text())
    return Pack(c["dates"].astype("datetime64[D]"), c["nm"], c["vix_prev"], {s: Sym(np.load(ROOT / f"us_1m/{s}.npy", mmap_mode="r"), c[f"div_{s}"], c[f"split_{s}"]) for s in symbols}, meta)


def prev(a, k=1):
    """Yesterday's value on today's row."""
    a = np.asarray(a, float); out = np.full_like(a, np.nan); out[k:] = a[:-k]; return out


def trail_mean(a, n, min_n=None):
    """Mean of the n previous rows (today excluded). NaN until min_n (default n) finite values exist."""
    a = np.asarray(a, float); f = np.isfinite(a); cs = np.concatenate([np.zeros((1,) + a.shape[1:]), np.cumsum(np.where(f, a, 0.0), 0)]); cn = np.concatenate([np.zeros((1,) + a.shape[1:]), np.cumsum(f, 0)])
    i = np.arange(a.shape[0]); lo = np.maximum(i - n, 0); k = cn[i] - cn[lo]
    with np.errstate(all="ignore"): return np.where(k >= (min_n or n), (cs[i] - cs[lo]) / k, np.nan)


def trail_std(a, n, min_n=None):
    a = np.asarray(a, float); m = trail_mean(a, n, min_n); m2 = trail_mean(a * a, n, min_n); return np.sqrt(np.maximum(m2 - m * m, 0) * n / max(n - 1, 1))


def trades(s, e, side, x=None, sym="SPY", w=1.0, stop=None, stop_px=None, target=None, trail=None) -> dict:
    """One row per trade. s session row, e entry minute (fill at the open of bar e), side +1/-1, x exit minute (open of bar x; None or >= nm: the close), w weight
    (share of one unit of gross notional), stop/target/trail as a fraction of the entry price, stop_px a price level."""
    s = np.atleast_1d(np.asarray(s, np.int64)); n = s.size
    def full(v, d, t=float): return np.broadcast_to(np.asarray(d if v is None else v, t), (n,)).copy()
    return {"s": s, "e": full(e, 0, np.int64), "side": full(side, 1, np.int64), "x": full(x, M, np.int64), "sym": np.broadcast_to(np.asarray(sym, dtype="U8"), (n,)).copy(), "w": full(w, 1.0), "stop": full(stop, np.nan), "stop_px": full(stop_px, np.nan), "target": full(target, np.nan), "trail": full(trail, np.nan)}


def concat(*ts): return {k: np.concatenate([t[k] for t in ts]) for k in ts[0]}
def take(t, m): return {k: v[m] for k, v in t.items()}


@njit(cache=False)
def _walk(O, H, L, C, nm, s, e, side, x, stop, stop_px, target, trail, tol):
    n = s.size; fill = np.full(n, -1); epx = np.full(n, np.nan); xpx = np.full(n, np.nan); opt = np.full(n, np.nan); xm = np.full(n, -1); why = np.zeros(n, np.int64); hole = np.zeros(n, np.int64); mae = np.zeros(n)
    for i in range(n):
        r = s[i]; N = nm[r]; m = e[i]; d = side[i]
        if m < 0 or m >= N or d == 0 or x[i] <= m: why[i] = 7; continue
        lim = min(N - 1, m + tol)
        while m <= lim and not np.isfinite(O[r, m]): m += 1
        if m > lim: why[i] = 6; continue
        xe = x[i] if x[i] < N else N
        if xe <= m: why[i] = 6; continue
        p0 = O[r, m]; fill[i] = m; epx[i] = p0; st0 = stop_px[i] if np.isfinite(stop_px[i]) else (p0 - d * stop[i] * p0 if np.isfinite(stop[i]) else np.nan)
        tg = p0 + d * target[i] * p0 if np.isfinite(target[i]) else np.nan; best = p0; lastp = p0; lastm = m; run = 0; t = m; done = False
        while t < xe:
            o = O[r, t]
            if not np.isfinite(o):
                run += 1; hole[i] = max(hole[i], run); t += 1; continue
            run = 0; h = H[r, t]; l = L[r, t]; st = st0
            if np.isfinite(trail[i]):
                tr = best - d * trail[i] * p0
                if not np.isfinite(st) or d * (tr - st) > 0: st = tr
            hs = np.isfinite(st) and ((d > 0 and l <= st) or (d < 0 and h >= st)); hg = np.isfinite(tg) and ((d > 0 and h >= tg) or (d < 0 and l <= tg))
            mae[i] = min(mae[i], (d * ((l if d > 0 else h) / p0 - 1)) * 1e4)
            if np.isfinite(st) and d * (o - st) <= 0: xpx[i] = o; opt[i] = o; why[i] = 1; done = True
            elif np.isfinite(tg) and d * (o - tg) >= 0: xpx[i] = o; opt[i] = o; why[i] = 2; done = True
            elif hs: xpx[i] = st; opt[i] = tg if hg else st; why[i] = 1; done = True
            elif hg: xpx[i] = tg; opt[i] = tg; why[i] = 2; done = True
            if done: xm[i] = t; break
            best = max(best, h) if d > 0 else min(best, l); lastp = C[r, t]; lastm = t; t += 1
        if done: continue
        if xe < N:
            t = xe; lim = min(N - 1, xe + tol)
            while t <= lim and not np.isfinite(O[r, t]): t += 1
            if t <= lim: xpx[i] = O[r, t]; xm[i] = t; why[i] = 3
            else: why[i] = 5; xpx[i] = lastp; xm[i] = lastm
        elif lastm >= N - 1 - tol: xpx[i] = lastp; xm[i] = lastm; why[i] = 4
        else: why[i] = 5; xpx[i] = lastp; xm[i] = lastm
        opt[i] = xpx[i]
    return fill, epx, xpx, opt, xm, why, hole, mae


def _use(pack):
    """The pack at hand decides the length of a row and how long a fill may wait. (Loading the 24-hour pack used to leave its settings behind for a stock pack used later in the same program.)"""
    global M, TOL
    w = next(iter(pack.sym.values())).B.shape[2]
    if M != w: M, TOL = w, 15 if w == 1380 else 5


def simulate(pack: Pack, t: dict, mult=1.0, delay=0) -> dict:
    """Each trade walked bar by bar. Stop before target when one bar holds both (opt = the other order). net in bp of the trade's own notional; UNPRICEABLE
    trades (no price within TOL minutes of the exit) carry their last known mark in `mark_bp` and NaN in `net`."""
    _use(pack)
    if t["s"].size and (np.any(np.abs(t["side"]) > 1) or not np.all(t["w"] >= 0) or np.any(t["s"] < 0)): raise ValueError("side is -1, 0 or 1, w >= 0, s >= 0: short a leg with side=-1, never with a negative weight (its costs would be booked as income)")
    n = t["s"].size; r = {k: np.zeros(n) for k in ("fill", "epx", "xpx", "opt", "xm", "why", "hole", "mae")}
    for sym in np.unique(t["sym"]) if n else []:
        k = np.flatnonzero(t["sym"] == sym); b = pack[str(sym)]; B = [np.ascontiguousarray(b.B[j]) for j in range(4)]
        out = _walk(*B, pack.nm.astype(np.int64), t["s"][k], t["e"][k] + delay, t["side"][k], np.where(t["x"][k] < M, t["x"][k] + delay, t["x"][k]), t["stop"][k], t["stop_px"][k], t["target"][k], t["trail"][k], TOL)
        for name, a in zip(("fill", "epx", "xpx", "opt", "xm", "why", "hole", "mae"), out): r[name][k] = a
    why = r["why"].astype(int); pts = np.array([COST_PTS.get(str(y), (np.nan, np.nan)) for y in t["sym"]], float).reshape(-1, 2)
    with np.errstate(all="ignore"):
        c = np.where(np.isfinite(pts[:, 0]), pts[:, 0] / r["epx"] * 1e4, np.array([COST.get(str(y), np.nan) for y in t["sym"]])) * mult; sx = np.where(np.isfinite(pts[:, 1]), pts[:, 1] / r["epx"] * 1e4, STOP_EXTRA)
        rel = r["xpx"] / r["epx"]; gross = t["side"] * (rel - 1) * 1e4; net = gross - c - np.where(np.isfinite(pts[:, 0]), c, c * rel) - (why == 1) * sx * mult * np.where(np.isfinite(pts[:, 0]), 1, rel)
        relo = r["opt"] / r["epx"]; neto = t["side"] * (relo - 1) * 1e4 - c - c * relo
    clean = (why >= 1) & (why <= 4)
    return {**r, "why": why, "gross": np.where(clean, gross, np.nan), "net": np.where(clean, net, np.nan), "net_opt": np.where(clean, neto, np.nan), "mark_bp": np.where(why == 5, net, np.nan), "clean": clean}


def by_session(pack, t, v):
    """Weighted sum per session, in bp of one unit of gross notional; NaN where no clean trade."""
    out = np.zeros(pack.S); has = np.zeros(pack.S, bool); ok = np.isfinite(v); np.add.at(out, t["s"][ok], (t["w"] * v)[ok]); has[t["s"][ok]] = True; return np.where(has, out, np.nan)


# ------------------------------------------------------------------------------------------------ statistics
def _idx(T, block, draws, rng):
    p = 1.0 / max(block, 1); start = rng.integers(0, T, (draws, T)); new = rng.random((draws, T)) < p; new[:, 0] = True
    pos = np.where(new, np.arange(T), 0); np.maximum.accumulate(pos, axis=1, out=pos); return (start[np.arange(draws)[:, None], pos] + np.arange(T) - pos) % T


def boot_mean(x, block=5, draws=4000, seed=7):
    """Mean per eligible day (idle days are 0), stationary-bootstrap 95% range, one-sided p of mean <= 0 with the (1+k)/(1+n) correction."""
    x = np.nan_to_num(np.asarray(x, float)); T = x.size
    if T < 30: return {"mean": float(x.mean()) if T else None, "ci": [None, None], "p": None, "se": None}
    rng = np.random.default_rng(seed); m = []; est = x.mean()
    for a in range(0, draws, 500): m.append(x[_idx(T, block, min(500, draws - a), rng)].mean(1))
    m = np.concatenate(m); return {"mean": float(est), "ci": [float(q) for q in np.quantile(m, [.025, .975])], "p": float((1 + np.sum(m - est >= est)) / (1 + m.size)), "se": float(m.std(ddof=1))}


def max_t(Mx, block=5, draws=2000, seed=17):
    """Own family-wise adjusted one-sided p of each column (days x configurations, idle = 0): studentised max statistic, stationary bootstrap, (1+k)/(1+n)."""
    Mx = np.nan_to_num(np.asarray(Mx, float)); T, K = Mx.shape; rng = np.random.default_rng(seed); mu = Mx.mean(0); bm = np.empty((draws, K)); step = max(1, int(4e7 // (T * K)))
    for a in range(0, draws, step): ix = _idx(T, block, min(step, draws - a), rng); bm[a:a + ix.shape[0]] = Mx[ix].mean(1)
    se = bm.std(0, ddof=1); se = np.where(se > 0, se, np.inf); tstar = ((bm - mu) / se).max(1); return np.array([(1 + np.sum(tstar >= t)) / (1 + draws) for t in mu / se])


def bh(p):
    p = np.asarray(p, float); o = np.argsort(p); q = p[o] * p.size / np.arange(1, p.size + 1); q = np.minimum.accumulate(q[::-1])[::-1]; out = np.empty_like(q); out[o] = np.minimum(q, 1); return out


def path_stats(x, ann=252):
    x = np.nan_to_num(np.asarray(x, float)); eq = np.cumsum(x); pk = np.maximum.accumulate(np.concatenate([[0], eq]))[1:]; dd = pk - eq; under = np.where(dd > 1e-9)[0]; run = best = 0
    for v in dd > 1e-9: run = run + 1 if v else 0; best = max(best, run)
    sd = x.std(ddof=1); return {"sharpe": float(x.mean() / sd * math.sqrt(ann)) if sd > 0 else None, "maxdd": float(dd.max()) if dd.size else 0.0, "underwater_days": int(best), "worst_day": float(x.min()) if x.size else None}


def top_removed(tr):
    v = np.sort(np.asarray(tr, float)); n = v.size; f = lambda k: float(v[:n - k].mean()) if n > k else None
    return {**{f"best{k}": f(k) for k in (1, 3, 5)}, **{f"top{int(q*100)}pct": f(max(1, int(round(q * n)))) for q in (.01, .05, .10)}}


# ------------------------------------------------------------------------------------------------ look-ahead audit
def _changed(pack, s, c, rng, keep_later=False):
    """The pack as of minute c of session s: that session's bars from c on replaced by unrelated noise, everything daily recomputed; later sessions are gone, or
    (keep_later) replaced by wildly different ones, so that an average, rank, fit or threshold taken over the whole sample moves."""
    syms = {}; last = pack.S if keep_later else s + 1
    for k, b in pack.sym.items():
        B = np.array(b.B[:, :last]); N = int(pack.nm[s]); ref = B[3, s, :c][np.isfinite(B[3, s, :c])]; ref = ref[-1] if ref.size else (np.nanmean(B[3, s - 1]) if s else 100.0); n = N - c
        if n > 0:
            w = ref * np.exp(np.cumsum(rng.normal(0, .004, n) + rng.choice([-1, 1]) * .0004)); cl = w * np.exp(rng.normal(0, .002, n))
            B[0, s, c:N], B[3, s, c:N] = w, cl; B[1, s, c:N] = np.maximum(w, cl) * 1.002; B[2, s, c:N] = np.minimum(w, cl) * .998; B[4, s, c:N] = np.nanmedian(B[4]) * rng.choice([.02, 8.0]) * rng.random(n)
            if rng.random() < .5: h = c + int(rng.integers(0, n)); B[:, s, h:min(N, h + int(rng.integers(3, 40)))] = np.nan
        if keep_later and s + 1 < last:
            up = np.exp(np.cumsum(np.full((last - s - 1, B.shape[2]), rng.choice([-1, 1]) * 6e-5), 1)) * np.exp(rng.normal(0, .003, (last - s - 1, B.shape[2]))); B[:4, s + 1:] = B[:4, s + 1:] * up[None]; B[4, s + 1:] *= rng.choice([.1, 10.0])
        syms[k] = Sym(B, b.div[:last], b.split[:last])
    vix = np.array(pack.vix_prev[:last]); vix[s + 1:] = vix[s + 1:] * 3
    return Pack(pack.dates[:last], pack.nm[:last], vix, syms, pack.meta)


def _keys(t, s, c):
    """Every trade decided by minute c of session s, that session and all earlier ones, as comparable rows."""
    i = np.flatnonzero((t["s"] < s) | ((t["s"] == s) & (t["e"] <= c))); num = np.stack([np.nan_to_num(np.round(t[f][i].astype(float), 8), nan=-9e9) for f in ("s", "e", "side", "x", "w", "stop", "stop_px", "target", "trail")] + [np.array([sum(ord(z) * 131 ** j for j, z in enumerate(str(y))) for y in t["sym"][i]], float) if i.size else np.zeros(0)], 1)
    return num[np.lexsort(num.T[::-1])] if i.size else num


def _meta(pack): return hashlib.sha256(repr([(k, v.tobytes() if isinstance(v, np.ndarray) else repr(v)) for k, v in sorted(pack.meta.items())]).encode()).hexdigest()


def _outside(fn, seen=None):
    """Data that fn, or a helper it calls, reads from outside its two arguments: the audit cannot change it, so it proves nothing about it."""
    seen = set() if seen is None else seen; bad = []
    if id(fn) in seen or not hasattr(fn, "__code__"): return bad
    seen.add(id(fn)); cl = {}; codes, names = [fn.__code__], set()
    for k, c in zip(fn.__code__.co_freevars, fn.__closure__ or ()):
        try: cl[k] = c.cell_contents
        except ValueError: pass
    while codes: c = codes.pop(); names |= set(c.co_names) | set(c.co_freevars); codes += [z for z in c.co_consts if hasattr(z, "co_names")]
    for k, v in [(k, cl.get(k, fn.__globals__.get(k))) for k in sorted(names)] + [("default", d) for d in fn.__defaults__ or ()]:
        v = getattr(v, "py_func", v)
        if hasattr(v, "cache_info"): bad.append("cache:" + k)
        elif hasattr(v, "__code__"): bad += _outside(v, seen) if v.__module__ != __name__ and "lib/python" not in v.__code__.co_filename else []
        elif isinstance(v, (np.ndarray, dict, list, set, Pack, Sym)) or type(v).__module__.split(".")[0] in ("polars", "duckdb"): bad.append(k)
    return sorted(set(bad + [k for k in names if k in ("load_daily", "load_intraday", "read_parquet", "scan_parquet", "load", "open")] + (["attributes of " + fn.__name__] if fn.__dict__ else [])))


def audit(fn, pack, spec, n=60, seed=5, base=None) -> dict:
    """Replays fn(pack, spec) on histories changed after a minute of a session (half at real entries, half at random minutes of random sessions, traded or not; four of them
    with the later sessions kept but wildly altered). Every trade decided by then, in that session and in ALL earlier ones, must be identical; none may appear or vanish."""
    _use(pack); fresh = lambda: copy.deepcopy(spec); base = fn(pack, fresh()) if base is None else base; rng = np.random.default_rng(seed); el = np.flatnonzero(pack.eligible()); el = el[el > min(60, pack.S // 3)]; bad = []; cuts = []
    te = np.flatnonzero(np.isin(base["s"], el))
    if te.size: cuts += [(int(base["s"][i]), int(base["e"][i])) for i in rng.choice(te, size=min(n // 2, te.size), replace=False)]
    nt = len(cuts); cuts += [(int(s), int(rng.integers(1, pack.nm[s]))) for s in rng.choice(el, size=n - len(cuts), replace=False)]
    for j, (s, c) in enumerate(cuts):
        a, b = _keys(base, s, c), _keys(fn(_changed(pack, s, c, rng, keep_later=j % max(1, len(cuts) // 4) == 0), fresh()), s, c)
        if a.shape != b.shape or not np.allclose(a, b, rtol=1e-9, atol=1e-7): bad.append({"date": str(pack.dates[s]), "cut": c, "decided": int(a.shape[0]), "replayed": int(b.shape[0])})
    return {"cuts": len(cuts), "with_trades": nt, "failed": len(bad), "examples": bad[:4], "outside": _outside(fn), "passed": not bad}


# ------------------------------------------------------------------------------------------------ matched controls
def controls(pack, t, sim, draws=300, seed=13) -> dict:
    """The rule's own exits replayed: (1) same entry minutes, sides, stops, on random eligible sessions of the same length; (2) same entries, random sides; (3) always long and always short at the same entries."""
    _use(pack); rng = np.random.default_rng(seed); ok = np.flatnonzero(sim["clean"]); t0 = take(t, ok); act = by_session(pack, t0, sim["net"][ok]); actual = np.nansum(act) / max(1, np.isfinite(act).sum()); el = np.flatnonzero(pack.eligible()); full = el[pack.nm[el] == M] if "ok24" not in pack.meta else el
    if ok.size < 20: return {"p_days": None, "p_sides": None}
    rel = np.where(np.isfinite(t0["stop_px"]), t0["side"] * (1 - t0["stop_px"] / sim["epx"][ok]), t0["stop"]); us, inv = np.unique(t0["s"], return_inverse=True); md, ms = [], []
    big = {k: np.concatenate([v] * 50) for k, v in t0.items()}; nT = t0["s"].size; big["stop"] = np.concatenate([np.where(rel > 0, rel, np.nan)] * 50); big["stop_px"] = np.full(nT * 50, np.nan)
    for a in range(0, draws, 50):
        d = dict(big); d["s"] = np.concatenate([rng.choice(full, us.size, replace=us.size > full.size)[inv] for _ in range(50)]); r = simulate(pack, d); w = np.where(np.isfinite(r["net"]), d["w"] * r["net"], 0).reshape(50, nT).sum(1); md += list(w / us.size)
        d = dict(big); flip = np.concatenate([rng.choice([-1, 1], us.size)[inv] for _ in range(50)]); d["side"] = big["side"] * flip; r = simulate(pack, d); w = np.where(np.isfinite(r["net"]), d["w"] * r["net"], 0).reshape(50, nT).sum(1); ms += list(w / us.size)
    L = dict(t0); L["side"] = np.ones(nT, np.int64); L["stop"] = np.where(rel > 0, rel, np.nan); L["stop_px"] = np.full(nT, np.nan); Sh = dict(L); Sh["side"] = -np.ones(nT, np.int64); f = lambda q: float(np.nansum(t0["w"] * simulate(pack, q)["net"]) / us.size)
    md, ms = np.array(md), np.array(ms); return {"p_days": float((1 + (md >= actual).sum()) / (1 + md.size)), "days_mean": float(md.mean()), "p_sides": float((1 + (ms >= actual).sum()) / (1 + ms.size)), "sides_mean": float(ms.mean()), "always_long": f(L), "always_short": f(Sh)}


def drift_excess(pack, t, sim):
    """Net less what the same symbol earned on average over the same minutes in EARLIER sessions (expanding, at least 60), signed by side. Point in time."""
    out = np.full(t["s"].size, np.nan)
    for sym in np.unique(t["sym"]) if t["s"].size else []:
        b = pack[str(sym)]; k = np.flatnonzero((t["sym"] == sym) & sim["clean"]); P = np.concatenate([b.O, b.daily()["close"][:, None]], 1)
        def f():
            with np.errstate(all="ignore"): R = np.log(P / P[:, :1])
            R = np.where((pack.nm == b.O.shape[1])[:, None], R, np.nan); ok = np.isfinite(R); n = np.cumsum(ok, 0); c = np.cumsum(np.where(ok, R, 0), 0); E = np.full_like(R, np.nan); E[1:] = np.where(n[:-1] >= 60, c[:-1] / np.maximum(n[:-1], 1), np.nan); return E
        E = b.cached("drift", f); xm = np.where(sim["why"][k] == 4, b.O.shape[1], sim["xm"][k]).astype(int); base = (np.exp(E[t["s"][k], xm] - E[t["s"][k], sim["fill"][k].astype(int)]) - 1) * 1e4; out[k] = sim["net"][k] - t["side"][k] * np.nan_to_num(base)
    return out


# ------------------------------------------------------------------------------------------------ register
def _now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def canon(o): return json.dumps(o, sort_keys=True, separators=(",", ":"), default=lambda v: v.item() if hasattr(v, "item") else str(v))
def spec_hash(spec): return hashlib.sha256(canon(spec).encode()).hexdigest()[:16]


def _append(name, row):
    REG.mkdir(parents=True, exist_ok=True); f = REG / name
    with open(REG / ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX); lines = f.read_bytes().splitlines() if f.exists() else []; row = {"seq": len(lines) + 1, "prev": hashlib.sha256(lines[-1]).hexdigest()[:16] if lines else "0" * 16, **row}
        with open(f, "ab") as fh: fh.write(canon(row).encode() + b"\n"); fh.flush(); os.fsync(fh.fileno())
    return row


def rows(name="trials.jsonl"):
    f = REG / name; b = f.read_bytes() if f.exists() else b""; b = b[:b.rfind(b"\n") + 1]   # a line another worker is writing right now is not read
    return [json.loads(x) for x in b.splitlines()]


def prereg(team, family, *, mechanism, primary, variations, benchmark, metric, falsifier, asset, data, expected="", source="", block=5, min_trades=100):
    """Written once per family before any result: the primary rule and at most 12 variations, as exact specs. Changing it later makes a new family (say why in `mechanism`)."""
    if len(variations) > 12: raise ValueError("at most 12 variations")
    old = [r for r in rows("prereg.jsonl") if r["family"] == family]
    if old:
        if old[0]["primary"] == json.loads(canon(primary)) and old[0]["variations"] == json.loads(canon(variations)): return old[0]
        raise NotRegistered(f"family {family} is already registered with other specs")
    return _append("prereg.jsonl", {"time": _now(), "team": team, "family": family, "mechanism": mechanism, "primary": primary, "variations": variations, "hashes": [spec_hash(x) for x in [primary, *variations]], "benchmark": benchmark, "metric": metric, "falsifier": falsifier, "asset": asset, "data": data, "expected": expected, "source": source, "block": block, "min_trades": min_trades})


def _registered(family, spec, kind):
    p = [r for r in rows("prereg.jsonl") if r["family"] == family]
    if not p: raise NotRegistered(f"family {family}: call prereg(...) before evaluating")
    if kind != "diagnostic" and spec_hash(spec) not in p[0]["hashes"]: raise NotRegistered("this spec is neither the primary rule nor a registered variation: evaluate it as kind='diagnostic' (it can never be promoted) or register a new family")
    if SPLIT != "dev" and os.environ.get("V15_OFFICER") != "1": raise NotRegistered("only the evaluator opens this split")
    return p[0]


def _store(team, family, spec, kind, status, metrics, dates, net, exc, traded, note):
    h = spec_hash(spec); vid = f"{SPLIT}-{h}-{hashlib.sha256(canon([family, _now(), os.getpid(), time.time()]).encode()).hexdigest()[:8]}"; (REG / "vec").mkdir(parents=True, exist_ok=True)
    np.savez_compressed(REG / "vec" / f"{vid}.npz", dates=np.asarray(dates, "datetime64[D]").astype(np.int64), net=np.asarray(net, np.float64), excess=np.asarray(exc, np.float64), traded=np.asarray(traded, bool))
    return _append("trials.jsonl", {"id": vid, "time": _now(), "team": team, "family": family, "split": SPLIT, "kind": kind, "spec": spec, "spec_hash": h, "status": status, "unit": metrics.get("unit"), "metrics": metrics, "kit": VERSION, "note": note})


def _r(o, k=4):
    if isinstance(o, dict): return {a: _r(b, k) for a, b in o.items()}
    if isinstance(o, (list, tuple)): return [_r(b, k) for b in o]
    if isinstance(o, (float, np.floating)): return None if not np.isfinite(o) else round(float(o), k)
    return o.item() if isinstance(o, np.generic) else o


def evaluate(team, family, spec, fn, pack, kind="primary", full=True, bench=None, note="", bench_days="traded") -> dict:
    """fn(pack, spec) -> trades(...). Audits it, simulates it, records it, then returns the figures. bench: optional per-session net bp of the matched tradable alternative
    ([S], NaN = none), compared on the days the rule trades; bench_days="all" also counts idle days and is right ONLY when the benchmark holds the rule's own average size and pays
    its costs (a benchmark that pays costs every day makes idleness look like skill). By default excess is over the point-in-time clock drift."""
    reg = _registered(family, spec, kind); el = pack.eligible(); block = reg["block"]
    _use(pack); m0 = _meta(pack)
    try: t = fn(pack, copy.deepcopy(spec)); a = audit(fn, pack, spec, n=60 if full else 24, base=t)
    except Exception as err: _store(team, family, spec, kind, "failed", {"error": f"{type(err).__name__}: {err}"[:300]}, pack.dates[el], np.full(el.sum(), np.nan), np.full(el.sum(), np.nan), np.zeros(el.sum(), bool), note); raise
    if _meta(pack) != m0: raise ValueError("the rule changed pack.meta while running: put parameters in spec")
    if not a["passed"]:
        _store(team, family, spec, kind, "refused_lookahead", {"audit": a}, pack.dates[el], np.full(el.sum(), np.nan), np.full(el.sum(), np.nan), np.zeros(el.sum(), bool), note); raise SeenTheFuture(json.dumps(a)[:900])
    dropped = int((~el[t["s"]]).sum()); t = take(t, el[t["s"]]); r = simulate(pack, t); v = by_session(pack, t, r["net"]); d = pack.dates[el]; x = v[el]; tr = np.isfinite(x)
    e = (v - np.nan_to_num(bench))[el] if bench is not None else by_session(pack, t, drift_excess(pack, t, r))[el]; e = np.where(tr | (np.isfinite(bench[el]) if bench is not None and bench_days == "all" else False), np.nan_to_num(x) - np.nan_to_num(bench[el]) if bench is not None and bench_days == "all" else e, np.nan)
    m = {"unit": "bp of gross notional per session", "sessions": int(el.sum()), "window": [str(d[0]), str(d[-1])], "dropped_ineligible": dropped, "trades": int(np.unique(t["s"][r["clean"]] * 10000 + t["e"][r["clean"]]).size), "legs": int(r["clean"].sum()), "days": int(tr.sum()), "unresolved": int((r["why"] == 5).sum()), "unfilled": int((r["why"] == 6).sum()), "invalid": int((r["why"] == 7).sum()), "holes10": int((r["hole"] > 10).sum()), "audit": {k: a[k] for k in ("cuts", "failed", "outside")}}
    if tr.sum() > 1:
        one = lambda q: by_session(pack, t, q)[el]; mean = lambda q: float(np.nanmean(q)) if np.isfinite(q).any() else None; xd = x[tr]; up, dn = xd[xd > 0], xd[xd < 0]; yr = pack.year()[el]; pt = r["net"][r["clean"]] * t["w"][r["clean"]]
        m.update(per_day_traded=mean(x), gross=mean(one(r["gross"])), x2=mean(one(simulate(pack, t, 2.0)["net"])), x4=mean(one(simulate(pack, t, 4.0)["net"])), optimistic=mean(one(r["net_opt"])), excess=mean(e), win=float((xd > 0).mean()), avg_win=float(up.mean()) if up.size else None, avg_loss=float(dn.mean()) if dn.size else None, median=float(np.median(xd)),
                 pf=float(up.sum() / -dn.sum()) if dn.size else None, by_year={str(y): [int((tr & (yr == y)).sum()), mean(x[yr == y])] for y in np.unique(yr)}, exits={WHY[k]: int((r["why"] == k).sum()) for k in range(1, 8) if (r["why"] == k).any()}, net=boot_mean(x, block), exc=boot_mean(e, block), path=path_stats(x))
        if (r["why"] == 5).any(): m["with_unresolved_at_mark"] = mean(by_session(pack, t, np.where(r["why"] == 5, r["mark_bp"], r["net"]))[el]); m["unresolved_dates"] = [str(pack.dates[k]) for k in t["s"][r["why"] == 5][:20]]
        if full: m.update(delay1=mean(one(simulate(pack, t, delay=1)["net"])), delay2=mean(one(simulate(pack, t, delay=2)["net"])), top=top_removed(xd), no2020=mean(x[yr != 2020]) if (yr != 2020).any() else None, controls=controls(pack, t, r))
    row = _store(team, family, spec, kind, "ok", _r(m), d, x, e, tr, note); return row


def evaluate_series(team, family, spec, dates, net, bench=None, *, gross=None, net2x=None, net4x=None, traded=None, kind="primary", unit="bp of capital per day", bets=None, audit_result=None, extra=None, ann=252, note="", data=None) -> dict:
    """data: leave it out for prices; "chains" for the end-of-day option quotes (development runs to 2022-12-30), "prints" for the one-minute option trades (development is 2024).
    For everything that is not a one-day trade in SPY/QQQ/IWM: a dated vector of net returns of ONE portfolio (all legs, costs in), idle days 0, missing days NaN, and the matched
    benchmark on the same dates. audit_result: what audit_weights (or your own replay on truncated data) returned; without it the trial is stored as not audited and cannot be promoted."""
    reg = _registered(family, spec, kind); d = np.asarray(dates, "datetime64[D]"); net = np.asarray(net, float); b = np.zeros_like(net) if bench is None else np.asarray(bench, float); lo, hi = window(data)
    if (d > np.datetime64(hi)).any(): print(f"NOTE: {int((d > np.datetime64(hi)).sum())} rows after {hi} are not counted" + ("" if data else ". Option data have their own years: pass data='chains' (development to 2022-12-30) or data='prints' (development 2024)"))
    if isinstance(audit_result, dict) and audit_result.get("passed") is False: _store(team, family, spec, kind, "refused_lookahead", {"audit": audit_result}, d, np.full(d.size, np.nan), np.full(d.size, np.nan), np.zeros(d.size, bool), note); raise SeenTheFuture(json.dumps(audit_result, default=str)[:900])
    if d.size and (np.diff(d.astype(np.int64)) <= 0).any(): raise ValueError("dates must increase: one row per day, no repeats")
    k = (d >= np.datetime64(lo)) & (d <= np.datetime64(hi)); f = lambda a: None if a is None else np.asarray(a, float)[k]
    if not k.any(): raise ValueError(f"no date inside {lo}..{hi}")
    late, gap = int((d > np.datetime64(hi)).sum()), int(np.busday_count(d[k][0], d[k][-1]) + 1 - np.is_busday(d[k]).sum())
    d, net, b = d[k], net[k], b[k]; miss = ~np.isfinite(net); x = np.where(miss, 0, net); e = np.where(miss | ~np.isfinite(b), 0, net - np.nan_to_num(b)); tr = (np.asarray(traded, bool)[k] if traded is not None else x != 0) & ~miss; yr = d.astype("datetime64[Y]").astype(int) + 1970; mean = lambda a: None if a is None else float(np.nanmean(a))
    m = {"unit": unit, "window": [str(d[0]), str(d[-1])], "rows_after_window": late, "weekdays_absent": gap, "bench_missing": int((~np.isfinite(b) & ~miss).sum()), "days_total": int(d.size), "missing": int(miss.sum()), "days": int(tr.sum()), "bets": bets, "per_day": float(x.mean()), "gross": mean(f(gross)), "x2": mean(f(net2x)), "x4": mean(f(net4x)), "bench": float(np.nanmean(b)), "excess": float(e.mean()), "net": boot_mean(x, reg["block"]), "exc": boot_mean(e, reg["block"]), "path": path_stats(x, ann), "bench_path": path_stats(b, ann),
         "by_year": {str(y): [int((yr == y).sum()), float(x[yr == y].mean()), float(e[yr == y].mean())] for y in np.unique(yr)}, "top_days": top_removed(x[tr]) if tr.any() else None, "audit": audit_result if audit_result is not None else "NOT AUDITED", "extra": extra}
    return _store(team, family, spec, kind, "ok", _r(m, 5), d, np.where(miss, np.nan, net), e, tr, note)


def audit_weights(fn, panel: dict, spec, n=40, known=-1, seed=5, start=300, ahead=()) -> dict:
    """fn(panel, spec) -> weights [T, N] where row t is held over the interval that begins on day t. panel: dict of arrays with days on axis 0. Rows after t are removed, rows not known at the decision
    are replaced by another day's row: no weight up to t may move. known=-1: decided with data through the day before; 0: with that day's own close (same-close execution, say so). ahead: names of columns
    known long in advance (calendar flags). A rule that depends on the same day's row of a whole-number or true/false column passes only with that column named in `same_day_flags`: a reviewer must check it."""
    base = np.asarray(fn(panel, spec), float); T = base.shape[0]; rng = np.random.default_rng(seed); bad = []; free = [k for k, a in panel.items() if np.ndim(a) and np.shape(a)[0] == T and np.asarray(a).dtype.kind != "M" and k not in ahead]
    for k, a in panel.items():
        if T in np.shape(a)[1:] and np.shape(a)[0] != T: raise ValueError(f"{k}: put the {T} days on axis 0, or nothing is cut")
    def moved(t, src, cols):
        q = {}
        for k, a in panel.items():
            a = np.asarray(a); u = t + known + (0 if k.endswith(".oo") else 1)          # first row not known yet; "oo" of a day ends at the NEXT open
            q[k] = a if a.ndim == 0 or a.shape[0] != T else np.array(a[:t + 1])
            if k in cols and u <= t: q[k][u:] = a[int(src * u)]                          # another day's row: the sign, the flag and the count change too
        return not np.allclose(np.nan_to_num(np.asarray(fn(q, spec), float)[:t + 1]), np.nan_to_num(base[:t + 1]), atol=1e-7)
    for t in rng.choice(np.arange(min(start, T // 2), T), size=min(n, T // 2), replace=False):
        src = rng.random()
        if moved(int(t), src, free): bad.append((int(t), src))
    who = [k for k in free if any(moved(t, src, (k,)) for t, src in bad[:6])] if bad else []; flags = [k for k in who if np.asarray(panel[k]).dtype.kind in "bui"]
    ok = not bad or (bool(who) and flags == who and not any(moved(t, src, [k for k in free if k not in flags]) for t, src in bad))
    if bad and ok: print(f"NOTE: the weights depend on the same day's {flags}: allowed only if known in advance (calendar). Name them in ahead=(...); a reviewer will check")
    if not ok: print(f"LOOK-AHEAD: the weights of day t move with {who or 'later rows'}. A column known long in advance must be named in ahead=(...)")
    return {"cuts": int(min(n, T // 2)), "failed": 0 if ok else len(bad), "rows": [t for t, _ in bad[:5]], "columns": who, "same_day_flags": flags if bad and ok else [], "ahead": list(ahead), "outside": _outside(fn), "passed": bool(ok), "known": known}


def load_vec(row_or_id): i = row_or_id if isinstance(row_or_id, str) else row_or_id["id"]; z = np.load(REG / "vec" / f"{i}.npz"); return z["dates"].astype("datetime64[D]"), z["net"], z["excess"], z["traded"]


def family_table(family, split=None, use="net", block=None) -> list[dict]:
    """Every registered configuration of a family (latest evaluation of each spec, diagnostics excluded), with its OWN family-wise p over the family, on common dates."""
    last = {}
    for r in rows():
        if r["family"] == family and r["split"] == (split or SPLIT) and r["status"] == "ok" and r["kind"] != "diagnostic": last[(r["spec_hash"], np.nan_to_num(load_vec(r)[1]).tobytes())] = r
    rs = list(last.values()); newest = {r["spec_hash"]: r["id"] for r in rs}
    if not rs: return []
    vs = [load_vec(r) for r in rs]; days = sorted(set.union(*[set(v[0].tolist()) for v in vs])); pos = {x: i for i, x in enumerate(days)}; Mx = np.zeros((len(days), len(rs)))
    for j, v in enumerate(vs): Mx[[pos[x] for x in v[0].tolist()], j] = np.nan_to_num(v[1] if use == "net" else v[2])
    blk = block or next(p["block"] for p in rows("prereg.jsonl") if p["family"] == family); adj = max_t(Mx, blk)
    return sorted([{"id": r["id"], "spec": r["spec"], "kind": r["kind"], "family_p": round(float(a), 4), **{k: r["metrics"].get(k) for k in ("trades", "days", "per_day_traded", "per_day", "excess", "x2")}, "p": (r["metrics"].get("net") or {}).get("p"), "p_exc": (r["metrics"].get("exc") or {}).get("p")} for r, a in zip(rs, adj) if newest[r["spec_hash"]] == r["id"]], key=lambda z: z["family_p"])


def brief(row) -> str:
    m = row["metrics"]; k = [x for x in ("trades", "days", "unresolved", "per_day_traded", "per_day", "gross", "x2", "x4", "delay1", "delay2", "excess", "win", "pf", "no2020", "by_year", "top", "top_days", "controls", "net", "exc", "path", "audit") if m.get(x) is not None]
    return json.dumps({"id": row["id"], "kind": row["kind"], "spec": row["spec"], **{x: m[x] for x in k}}, default=str)


# ------------------------------------------------------------------------------------------------ daily panel
def load_daily(symbols=("SPY", "QQQ", "IWM", "VIX"), start=None) -> dict:
    """Aligned daily arrays on SPY's calendar: panel["dates"], and per symbol "SPY.o/.h/.l/.c/.v/.div", total returns "SPY.on" (previous close to today's open, dividend added),
    "SPY.id" (open to close), "SPY.cc" (close to close, dividend added), "SPY.oo" (today's open to tomorrow's open, dividend of tomorrow added). Fractions, not bp."""
    import polars as pl
    d = pl.read_parquet(ROOT / "us_daily.parquet"); base = d.filter(pl.col("symbol") == "SPY").select("date").sort("date")
    if start: base = base.filter(pl.col("date") >= pl.lit(start).str.to_date())
    out = {"dates": base["date"].to_numpy().astype("datetime64[D]")}
    for s in symbols:
        q = base.join(d.filter(pl.col("symbol") == s).drop("symbol"), on="date", how="left"); f = {k: q[k].to_numpy().astype(float) for k in ("open", "high", "low", "close", "volume", "div", "split")}
        for a, b in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"), ("v", "volume")): out[f"{s}.{a}"] = f[b]
        div = np.nan_to_num(f["div"]); pc = np.concatenate([[np.nan], f["close"][:-1]]); out[f"{s}.div"] = div
        with np.errstate(all="ignore"):
            out[f"{s}.on"] = (f["open"] + div) / pc - 1; out[f"{s}.id"] = f["close"] / f["open"] - 1; out[f"{s}.cc"] = (f["close"] + div) / pc - 1; out[f"{s}.oo"] = np.concatenate([(f["open"][1:] + div[1:]) / f["open"][:-1] - 1, [np.nan]])
    return out


# ------------------------------------------------------------------------------------------------ outside data
def ext(name: str):
    """A table of outside data, for example ext("part1/binance_perp_BTCUSDT_1h"): only the years this split may see (dev; the evaluator also gets val, then final)."""
    import polars as pl
    part, file = name.split("/", 1); base = W / "ext" / part / "clean"; use = {"dev": ("dev",), "val": ("dev", "val"), "final": ("dev", "val", "final")}[SPLIT]
    if SPLIT != "dev" and os.environ.get("V15_OFFICER") != "1": raise NotRegistered("only the evaluator opens this split")
    fs = [base / u / f"{file}.parquet" for u in use]; fs = [f for f in fs if f.exists()]
    if not fs: raise FileNotFoundError(f"{name}: not in {base}/dev")
    if len(fs) < len(use): print(f"WARNING: {name} has no table for {[u for u in use if not (base / u / (file + '.parquet')).exists()]}: the years of this split are missing")
    return pl.concat([pl.read_parquet(f) for f in fs], how="diagonal_relaxed")


def window(data=None) -> tuple[str, str]:
    """First and last day whose results count in this split (earlier rows are history for look-backs). Option quotes ("chains") and option trades ("prints") have their own years."""
    if data == "chains": return {"dev": ("1900-01-01", "2022-12-30"), "val": ("2023-01-10", "2024-12-31"), "final": ("2025-01-10", "2025-12-12")}[SPLIT]
    if data == "prints": return {"dev": ("1900-01-01", "2024-12-31"), "val": ("2025-01-10", "2025-12-31"), "final": ("2026-01-10", "2026-12-22")}[SPLIT]
    if data is not None: raise ValueError("data is None, 'chains' or 'prints'")
    d = {"dev": ("1900-01-01", "2021-12-31"), "val": ("2022-01-10", "2024-12-31"), "final": ("2025-01-10", "2026-12-23")}[SPLIT]; return os.environ.get("V15_FROM", d[0]), os.environ.get("V15_TO", d[1])


# ------------------------------------------------------------------------------------------------ the 24-hour Nasdaq and S&P index (a PROXY of NQ and ES)
def load_24h(symbols=("NQ", "ES")) -> Pack:
    """One row per futures trade date: column 0 is 18:00 New York the evening before, 360 midnight, 540 is 03:00, 870 08:30, 930 09:30, 1320 16:00, 1380 17:00. Prices are a broker's
    index quote (HistData NSXUSD, SPXUSD), not the future; costs are the future's (COST_PTS). No volume. pack.meta: "london" column of 08:00 in London (540, or 600 in the weeks when the two
    countries' clocks differ), "tokyo" column of 09:00 in Tokyo (60 or 120), "cash" minutes of the New York session that day, "ok24" days without an outage (eligible() applies it), "ok_es" the same for both indices (use it for pairs).
    A minute without a quote change has no bar. Everything in the kit works on this pack with M = 1380 and a fill tolerance of 15 minutes."""
    global M, TOL
    M, TOL = 1380, 15; c = np.load(ROOT / "ix_24h/cal.npz"); z = c["dates"].size; meta = {**json.loads((ROOT / "meta.json").read_text()), "trade_from": str(c["trade_from"]), "london": c["london"], "tokyo": c["tokyo"], "cash": c["cash"], "ok24": c["ok24"], "ok_es": c["ok_es"]}
    return Pack(c["dates"].astype("datetime64[D]"), np.full(z, 1380), c["vix_prev"], {s: Sym(np.load(ROOT / f"ix_24h/{s}.npy", mmap_mode="r"), np.zeros(z), np.ones(z)) for s in symbols}, meta)


def span(pack, sym, a, b) -> dict:
    """Open, high, low, close of columns a..b-1 of every trade date (known only once column b-1 has closed); a and b may be per-session arrays."""
    B = pack[sym].B; m = np.arange(B.shape[2])[None]; k = (m >= np.reshape(a, (-1, 1))) & (m < np.reshape(b, (-1, 1))) & np.isfinite(B[3]); anyb = k.any(1); r = np.arange(k.shape[0]); f, l = k.argmax(1), k.shape[1] - 1 - k[:, ::-1].argmax(1); g = lambda v: np.where(anyb, v, np.nan)
    return {"open": g(B[0][r, f]), "high": g(np.where(k, B[1], -np.inf).max(1)), "low": g(np.where(k, B[2], np.inf).min(1)), "close": g(B[3][r, l]), "bars": k.sum(1)}


# ------------------------------------------------------------------------------------------------ Treasury returns from official yields
def par_bond(y0, y1, years, days):
    """Return of a bond bought at par (coupon = yield y0, paid twice a year, maturity `years`) and revalued `days` calendar days later at yield y1. Yields in percent. Exact price, not duration."""
    c = np.asarray(y0, float) / 100; y = np.asarray(y1, float) / 100; dt = np.asarray(days, float) / 365; n = 2 * (years - dt)
    with np.errstate(all="ignore"): v = (1 + y / 2) ** (-n); ann = np.where(np.abs(y) < 1e-9, n / 2, (1 - v) / np.where(np.abs(y) < 1e-9, 1, y))
    return c * ann + v - 1 + c * dt


def load_bonds(tenors=(2, 5, 7, 10, 20, 30), start=None) -> dict:
    """Daily close-to-close returns (fractions) of constant-maturity par Treasuries built from the Federal Reserve's H.15 yields: panel["dates"], "UST10.cc" total return, "UST10.xs" return over the
    three-month bill (one-month before it exists, else NaN), "UST10.y" the yield, "rf" the bill return for the same days, "days" calendar days since the previous row. A proxy for IEF (7-10 years) and TLT
    (20 years and longer): it has no fee, spread or fund premium. The day's yield is published after the close: a rule that decides at the close may use only yesterday's row (audit_weights known=-1)."""
    import polars as pl
    d = ext("part1/fed_h15_treasury_cmt").sort("date").filter(pl.col("y10").is_not_null())
    if start: d = d.filter(pl.col("date") >= pl.lit(start).str.to_date())
    dt = d["date"].to_numpy().astype("datetime64[D]"); gap = np.concatenate([[np.nan], np.diff(dt).astype(float)]); lag = lambda a: np.concatenate([[np.nan], a[:-1]]); out = {"dates": dt, "days": gap}
    m3, m1 = d["m3"].to_numpy().astype(float), d["m1"].to_numpy().astype(float); r = lag(np.where(np.isfinite(m3), m3, m1)); out["rf"] = r / 100 * gap / 365
    for n in tenors: y = d[f"y{n}"].to_numpy().astype(float); out[f"UST{n}.y"] = y; out[f"UST{n}.cc"] = par_bond(lag(y), y, n, gap); out[f"UST{n}.xs"] = out[f"UST{n}.cc"] - out["rf"]
    return out
