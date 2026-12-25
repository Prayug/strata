"""band-gap desk: V13's locked QQQ noise band, traded only when the session opened with a gap in the direction of the break.
Rule code copied from work/fresh-years/lead_fy_band.py and fy.py (same inputs, same clock); new here: the gap condition, the exit clock and the plain gap rule without a band.
Clock: a decision at minute e reads bars 0..e-1 and is filled at the open of bar e. The gap is known at 09:35 at the latest (first printed price of the first five minutes); the first decision is at 10:00."""
import os, numpy as np, v15kit as K
HERE = os.path.dirname(os.path.abspath(__file__)); TEAM, FAMILY = "band-gap", "band_gap_aligned"; NEW = ("2010-11-15", "2015-12-31", "2011-01-03", "2015-12-31"); OLD = ("2016-01-04", "2021-12-31", "2016-01-04", "2021-12-31")
BASE = {"rule": "band", "sym": "QQQ", "look": 20, "k": 1.0, "first": 30, "last": 360, "step": 15, "atr": 14, "stop_atr": 0.15, "src": "pack", "gap_unit": "bp", "gap_min": 25.0, "keep": "aligned", "window": ["2011-01-03", "2015-12-31"], "data": "index proxy NSXUSD, cash session", "cost": "0.5 bp a side"}
PRIMARY = dict(BASE)
VARIATIONS = [{**BASE, "gap_min": 0.0}, {**BASE, "gap_min": 15.0}, {**BASE, "gap_min": 40.0}, {**BASE, "gap_unit": "daily move", "gap_min": 0.3}, {**BASE, "keep": "rest"}]
NAMES = ["gap 25 bp (primary)", "gap 0 bp", "gap 15 bp", "gap 40 bp", "gap 0.3 daily moves", "the rest (against or below 25)"]
FUND = {"QQQ": "QQQ", "NQ": "QQQ", "SPY": "SPY"}

class CashPack(K.Pack):
    def eligible(self): return (self.dates >= np.datetime64(self.meta["trade_from"])) & (self.dates <= np.datetime64(self.meta["trade_to"])) & self.meta["ok"][:self.S]

def cash_pack(first, last, trade_from, trade_to, name="QQQ", all_sessions=False, src="NQ"):
    """09:30-16:00 of the 24-hour Nasdaq proxy on New York sessions. name "QQQ": 0.5 bp a side; "NQ": the future's tick and commission in points. all_sessions: also those the pack's own outage flags drop."""
    q = K.load_24h((src,)); K.M, K.TOL = 390, 5; s = K.load_daily(("SPY",))["dates"]; s = s[(s >= np.datetime64(first)) & (s <= np.datetime64(last))]; i = np.minimum(np.searchsorted(q.dates, s), q.S - 1); have = q.dates[i] == s
    cash = np.where(have, q.meta["cash"][i], 390); nm = np.where(cash == 210, 210, 390); ok = have & (cash > 0) & (True if all_sessions else q.meta["ok24"][i] & q.meta["ok_es"][i]); B = np.full((5, s.size, 390), np.nan); k = np.flatnonzero(have)
    for j in range(4): B[j][k] = np.asarray(q[src].B[j][:, 930:1320])[i[k]]
    B[:, np.arange(390)[None] >= nm[:, None]] = np.nan; B[4] = np.where(np.isfinite(B[3]), 1.0, np.nan); v = K.load_daily(("SPY", "VIX")); vp = K.prev(v["VIX.c"])[np.searchsorted(v["dates"], s)]
    return CashPack(s, nm, vp, {name: K.Sym(B, np.zeros(s.size), np.ones(s.size))}, {"trade_from": trade_from, "trade_to": trade_to, "ok": ok})

_D = {}
def official(dates, sym):
    """The fund's official daily bars turned into values known before the open of each date (today's open excepted)."""
    y = FUND[sym]
    if y not in _D:
        p = K.load_daily((y,)); o, h, l, c, dv = (p[f"{y}.{z}"] for z in ("o", "h", "l", "c", "div")); pc = K.prev(c) - dv
        with np.errstate(all="ignore"): _D[y] = p["dates"], {"open": o, "pc": pc, "move20": K.trail_mean(np.abs(c / o - 1), 20)}
    d, v = _D[y]; i = np.minimum(np.searchsorted(d, dates), d.size - 1); ok = d[i] == dates; return {k: np.where(ok, a[i], np.nan) for k, a in v.items()}

def opn(b, k=5):
    """First printed price of the session, looked for in the first k minutes only (k is never above the decision minute)."""
    O = b.O[:, :k]; f = np.isfinite(O); return np.where(f.any(1), O[np.arange(O.shape[0]), f.argmax(1)], np.nan)

def inputs(pack, sym):
    """Open, previous close less today's dividend, ATR(14) from the pack's minutes, 20-day mean |close/open-1| from the official daily bars, and the gap in bp: all known before 10:00."""
    b = pack[sym]; d = b.daily(); pc = d["prev_close"]; o = opn(b)
    return {"open": o, "pc": pc, "atr14": K.trail_mean(np.fmax(d["high"], pc) - np.fmin(d["low"], pc), 14), "move20": official(pack.dates, sym)["move20"], "gap": (o / pc - 1) * 1e4}

def lt(a, c):
    with np.errstate(invalid="ignore"): return a < c                         # a comparison with NaN is False

def band(pack, q, x):
    """The locked rule, unchanged: every 15 minutes from 10:00 to 15:30, first close beyond max/min(open, previous close) moved by D x sqrt(share of the day gone); go with it, stop 0.15 ATR, out at the close."""
    b = pack[q["sym"]]; D, px = x["move20"], b.px(); up0, lo0 = np.fmax(x["open"], x["pc"]), np.fmin(x["open"], x["pc"]); done = np.zeros(pack.S, bool); S, E, G = [], [], []
    for e in range(q["first"], q["last"] + 1, q["step"]):
        w = np.sqrt(e / 390); up, dn = lt(up0 * (1 + q["k"] * D * w), px[:, e - 1]), lt(px[:, e - 1], lo0 * (1 - q["k"] * D * w)); g = np.where(np.isfinite(x["pc"]) & (e < pack.nm), up.astype(int) - dn.astype(int), 0)
        k = np.flatnonzero((g != 0) & ~done); done[k] = True; S.append(k); E.append(np.full(k.size, e)); G.append(g[k])
    s, e, g = map(np.concatenate, (S, E, G)); o = np.argsort(s); s, e, g = s[o], e[o].astype(int), g[o].astype(int); st = q["stop_atr"] * x["atr14"][s] / px[s, e - 1]; k = np.isfinite(st); return K.trades(s[k], e[k], g[k], sym=q["sym"], stop=st[k])

def fn(pack, q):
    """The day's one trade of the locked band is kept only if gap x side >= the threshold ("aligned"), or only if not ("rest"); "all" keeps every trade. "x_at": out at that minute, entries before it only."""
    x = inputs(pack, q["sym"]); t = band(pack, q, x); a = x["gap"][t["s"]] * t["side"]; lim = q["gap_min"] * (x["move20"][t["s"]] * 1e4 if q["gap_unit"] == "daily move" else 1.0); k = lt(lim - 1e-9, a)
    k = {"aligned": k, "rest": ~k, "all": np.ones(k.size, bool)}[q["keep"]]; t = K.take(t, k)
    if "x_at" in q: t = K.take(t, t["e"] < q["x_at"]); t["x"] = np.full(t["s"].size, q["x_at"], np.int64)
    return t

def gapdir(pack, q):
    """No band: a session that opened at least gap_min bp away from the previous close is traded in the direction of the gap at minute `at`; stop 0.15 ATR (stop_atr None: none), out at the close."""
    x = inputs(pack, q["sym"]); px = pack[q["sym"]].px(); e = q["at"]; s = np.flatnonzero(lt(q["gap_min"] - 1e-9, np.abs(x["gap"])) & np.isfinite(x["atr14"]) & np.isfinite(x["move20"]) & (pack.nm > e) & np.isfinite(px[:, e - 1]))
    return K.trades(s, e, np.sign(x["gap"][s]).astype(int), sym=q["sym"], stop=None if q["stop_atr"] is None else q["stop_atr"] * x["atr14"][s] / px[s, e - 1])
GAPDIR = {"rule": "gap direction at 10:00, no band", "sym": "QQQ", "at": 30, "gap_min": 25.0, "stop_atr": 0.15, "window": BASE["window"], "data": BASE["data"], "cost": BASE["cost"]}

# ---------------------------------------------------------------- small statistics
def cell(x):
    x = np.asarray(x, float); x = x[np.isfinite(x)]; n = x.size
    return {"n": int(n), "mean": float(x.mean()) if n else None, "t": float(x.mean() / x.std(ddof=1) * np.sqrt(n)) if n > 2 and x.std() > 0 else None, "sum": float(x.sum())}
def draws_idx(T, block=5, draws=10000, seed=41):
    rng = np.random.default_rng(seed)
    for a in range(0, draws, 500): yield K._idx(T, block, min(500, draws - a), rng)
def diff_boot(a, b, block=5, draws=10000, seed=41):
    """Mean per trade of a less mean per trade of b (daily vectors, NaN = no trade), days resampled in blocks so that both groups keep their own calendar; p one-sided for a > b."""
    fa, fb = np.isfinite(a), np.isfinite(b); A, B = np.nan_to_num(a), np.nan_to_num(b); est = A.sum() / fa.sum() - B.sum() / fb.sum(); m = []
    for ix in draws_idx(A.size, block, draws, seed): m.append(A[ix].sum(1) / fa[ix].sum(1) - B[ix].sum(1) / fb[ix].sum(1))
    m = np.concatenate(m); return {"difference": float(est), "ci95": [float(q) for q in np.quantile(m, [.025, .975])], "se": float(m.std(ddof=1)), "p_one_sided": float((1 + np.sum(m - est >= est)) / (1 + m.size))}
def paired(a, b, block=5):
    """Same days, a less b, per day of the vector given (idle = 0 in either)."""
    d = np.nan_to_num(a) - np.nan_to_num(b); z = K.boot_mean(d, block, 10000); lo = K.boot_mean(-d, block, 10000)["p"]; return {"days": int(d.size), "mean": z["mean"], "ci95": z["ci"], "p_a_better": z["p"], "p_b_better": lo}
def daily(pack, t):
    """Eligible trades only, simulated; per-session vectors on eligible days."""
    el = pack.eligible(); t = K.take(t, el[t["s"]]); r = K.simulate(pack, t); by = lambda v: K.by_session(pack, t, v)[el]; return t, r, {"net": by(r["net"]), "gross": by(r["gross"]), "exc": by(K.drift_excess(pack, t, r))}
def value_at(pack, t, r, m):
    """Mark of every trade at the open of minute m (last price known then); entry price before the fill, exit price after the exit."""
    px = pack[str(t["sym"][0])].px(); v = px[t["s"], min(m, 390) - 1]; v = np.where((m > r["xm"]) | ((r["why"] == 1) & (m >= r["xm"])), r["xpx"], v); return np.where(m <= r["fill"], r["epx"], v)   # corrected 16:55: before, a trade stopped inside its entry minute lost its loss when that minute was a mark
MARKS = [30, 60, 90, 150, 210, 270, 330, 360, 390]; hh = lambda m: f"{(570 + m) // 60}:{(570 + m) % 60:02d}"
def clock(pack, t, r):
    """Gross bp earned between clock marks, per trade of the whole group; the parts add up to the gross result."""
    ok = r["clean"]; seg = lambda a, z: np.where(ok, t["side"] * (value_at(pack, t, r, z) - value_at(pack, t, r, a)) / r["epx"] * 1e4, np.nan); out = {f"{hh(a)}-{hh(z)}": cell(seg(a, z)) for a, z in zip(MARKS[:-1], MARKS[1:])}
    e, l = seg(30, 270), seg(270, 390); out["10:00-14:00"], out["14:00-16:00"], out["gross"] = cell(e), cell(l), cell(np.where(ok, r["gross"], np.nan)); return out, e, l
AUD = {"passed": True, "note": "tables over trades audited in the primary and variation rows"}
def store(name, pack, v, exc, table, note=""):
    d = pack.dates[pack.eligible()]; v = np.asarray(v, float); return K.evaluate_series(TEAM, FAMILY, {"table": name}, d, np.nan_to_num(v), np.nan_to_num(v) - np.nan_to_num(exc), traded=np.isfinite(v), kind="diagnostic", unit="bp of gross notional per session", audit_result=AUD, extra=K._r(table, 4), note=note or name)
def line(n, m):
    f = lambda v, w=6, k=2: f"{v:{w}.{k}f}" if v is not None else " " * w
    return f"{n:32s} trades {m['trades']:4d} gross {f(m['gross'])} net {f(m['per_day_traded'])} x2 {f(m['x2'])} x4 {f(m['x4'])} exc {f(m['excess'])} p net {m['net']['p']:.4f} p exc {m['exc']['p']:.4f} d1 {f(m.get('delay1'))} d2 {f(m.get('delay2'))} win {f(m['win'])} | " + " ".join(f"{y}:{v[1]:.1f}({v[0]})" for y, v in m["by_year"].items() if v[1] is not None)
