"""Canaries that must be refused, honest rules that must pass, and the simulator against a slow, separately written one. Synthetic prices only."""
import os, sys, tempfile
from pathlib import Path
os.environ["V15_REG"] = tempfile.mkdtemp()
import numpy as np
import v15kit as K

rng = np.random.default_rng(3); S = 400; META = {"trade_from": "2016-01-04", "trade_to": "2030-01-01"}
def synth(seed, S=S, holes=0.0, vol=.0006):
    r = np.random.default_rng(seed); days = np.busday_offset("2016-01-04", np.arange(S)); nm = np.full(S, 390); nm[::50] = 210; syms = {}
    common = r.normal(0, vol, (S, 390))
    for j, k in enumerate(K.SYMS):
        ret = common * .8 + r.normal(0, vol * .6, (S, 390)); gap = r.normal(0, .004, S); lp = np.cumsum(ret, 1) + np.cumsum(gap + np.concatenate([[0], ret.sum(1)[:-1]]))[:, None]
        cl = 100 * np.exp(lp); op = np.concatenate([(cl[:, :1] * np.exp(-ret[:, :1])), cl[:, :-1]], 1) * np.exp(r.normal(0, .00005, (S, 390))); hi = np.maximum(op, cl) * (1 + abs(r.normal(0, .0002, (S, 390)))); lo = np.minimum(op, cl) * (1 - abs(r.normal(0, .0002, (S, 390)))); B = np.stack([op, hi, lo, cl, r.integers(100, 9000, (S, 390)).astype(float)])
        B[:, np.arange(390)[None] >= nm[:, None]] = np.nan
        if holes: B[:, r.random((S, 390)) < holes] = np.nan
        syms[k] = K.Sym(B, np.zeros(S), np.ones(S))
    return K.Pack(days, nm, r.uniform(10, 30, S), syms, META)
P = synth(1); ok = True
def check(name, cond, info=""):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name, info)

# --- canaries: each reads something later than its decision
sess = lambda p: np.arange(p.S)
C = {
 "today's final daily close picks the side": lambda p, q: K.trades(sess(p), 5, np.where(p["SPY"].daily()["close"] > p["SPY"].daily()["open"], 1, -1)),
 "last minute picks the side": lambda p, q: K.trades(sess(p), 5, np.where(p["SPY"].C[:, 209] > p["SPY"].O[:, 0], 1, -1)),
 "trades only on days that close up (a skip decision)": lambda p, q: (lambda g: K.trades(np.flatnonzero(g), 5, 1))(p["SPY"].daily()["close"] > p["SPY"].O[:, 5]),
 "first-n filter longer than the entry": lambda p, q: (lambda g: K.trades(np.flatnonzero(g), 5, 1))(np.nan_to_num(p["SPY"].C[:, 200] / p["SPY"].O[:, 0] - 1) > .001),
 "zero look-back wraps to the last bar": lambda p, q: K.trades(sess(p), 5, np.where(np.nan_to_num(p["SPY"].px()[:, 0 - 1] / p["SPY"].O[:, 0] - 1) > 0, 1, -1)),
 "stop distance from the full day's range": lambda p, q: K.trades(sess(p), 5, 1, stop=(p["SPY"].daily()["high"] / p["SPY"].daily()["low"] - 1)),
 "another symbol's later bars": lambda p, q: K.trades(sess(p), 30, np.where(p["QQQ"].px()[:, 60] > p["QQQ"].O[:, 0], 1, -1)),
 "full-day volume decides": lambda p, q: (lambda v: K.trades(np.flatnonzero(v > np.nanmedian(v)), 30, 1))(p["SPY"].daily()["volume"]),
 "one bar early: the signal bar itself": lambda p, q: K.trades(sess(p), 30, np.where(p["SPY"].C[:, 30] > p["SPY"].O[:, 30], 1, -1)),
 "full-sample average (later sessions)": lambda p, q: (lambda r: K.trades(np.flatnonzero(r > np.nanmean(r)), 30, 1))(np.nan_to_num(p["SPY"].px()[:, 29] / p["SPY"].O[:, 0] - 1)),
}
for name, f in C.items(): a = K.audit(f, P, {}, n=60); check(f"refused: {name}", not a["passed"], f"{a['failed']}/{a['cuts']}")
def brk(p, q):
    b = p["QQQ"]; n = q["n"]; hi = np.nanmax(b.H[:, :n], 1); lo = np.nanmin(b.L[:, :n], 1); up = b.C > hi[:, None]; dn = b.C < lo[:, None]; hit = up | dn; hit[:, :n] = False; hit[:, 330:] = False; hit &= np.arange(390)[None] + 1 < p.nm[:, None]; s = np.flatnonzero(hit.any(1)); m = hit[s].argmax(1); return K.trades(s, m + 1, np.where(up[s, m], 1, -1), sym="QQQ", stop=.003, target=.006)
H = {
 "yesterday's bar": lambda p, q: K.trades(sess(p)[1:], 1, np.where(K.prev(p["SPY"].daily()["close"])[1:] > K.prev(p["SPY"].daily()["open"])[1:], 1, -1)),
 "opening-range break with stop and target": lambda p, q: brk(p, {"n": 30}),
 "volume against the same minute of 20 earlier sessions": lambda p, q: (lambda r: K.trades(np.flatnonzero(r > 1.1), 60, 1, x=200))(np.nansum(p["SPY"].V[:, :60], 1) / K.trail_mean(np.nansum(p["SPY"].V[:, :60], 1), 20)),
 "two legs": lambda p, q: (lambda d: K.concat(K.trades(sess(p), 30, np.where(d > 0, 1, -1), sym="SPY", w=.5), K.trades(sess(p), 30, np.where(d > 0, -1, 1), sym="QQQ", w=.5)))(p["SPY"].px()[:, 29] / p["SPY"].O[:, 0] - p["QQQ"].px()[:, 29] / p["QQQ"].O[:, 0]),
}
for name, f in H.items(): a = K.audit(f, P, {}, n=60); check(f"honest rule passes: {name}", a["passed"], str(a["examples"][:1]) if not a["passed"] else "")

# --- the simulator against a slow one written from the description only
Q = synth(9, holes=.02); r = np.random.default_rng(4); n = 3000
t = K.trades(r.integers(0, S, n), r.integers(1, 380, n), r.choice([-1, 1], n), x=np.where(r.random(n) < .5, 390, r.integers(2, 390, n)), sym="IWM", stop=np.where(r.random(n) < .6, r.uniform(.0005, .004, n), np.nan), target=np.where(r.random(n) < .6, r.uniform(.0005, .006, n), np.nan), trail=np.where(r.random(n) < .3, r.uniform(.0008, .004, n), np.nan)); g = K.simulate(Q, t)
def slow(i):
    b, s, e, d, x = Q["IWM"], t["s"][i], t["e"][i], t["side"][i], t["x"][i]; N = Q.nm[s]
    if e >= N or x <= e: return "invalid", None
    bars = [(m, *b.B[:4, s, m]) for m in range(N) if np.isfinite(b.O[s, m])]; ent = [z for z in bars if e <= z[0] <= e + 5]
    if not ent or min(x, N) <= ent[0][0]: return "unfilled", None
    p0, m0 = ent[0][1], ent[0][0]; hard = p0 * (1 - d * t["stop"][i]) if np.isfinite(t["stop"][i]) else None; tg = p0 * (1 + d * t["target"][i]) if np.isfinite(t["target"][i]) else None; ext = p0; last = None
    for m, o, h, l, c in bars:
        if m < m0 or m >= min(x, N): continue
        lv = [z for z in (hard, ext - d * t["trail"][i] * p0 if np.isfinite(t["trail"][i]) else None) if z is not None]; st = (max(lv) if d > 0 else min(lv)) if lv else None
        if st is not None and (o <= st if d > 0 else o >= st): return "stop", o
        if tg is not None and (o >= tg if d > 0 else o <= tg): return "target", o
        if st is not None and (l <= st if d > 0 else h >= st): return "stop", st
        if tg is not None and (h >= tg if d > 0 else l <= tg): return "target", tg
        ext = max(ext, h) if d > 0 else min(ext, l); last = (m, c)
    if x < N:
        nx = [z for z in bars if x <= z[0] <= x + 5]; return ("time", nx[0][1]) if nx else ("UNPRICEABLE", last[1] if last else p0)
    return ("close", last[1]) if last and last[0] >= N - 6 else ("UNPRICEABLE", last[1] if last else p0)
bad = 0
for i in range(n):
    w, px = slow(i)
    if w != K.WHY[g["why"][i]] or (px is not None and abs(px - g["xpx"][i]) > 1e-9): bad += 1
check("simulator equals the slow one on 3,000 random trades with holes", bad == 0, f"{bad} differ; exits " + str({K.WHY[k]: int((g['why'] == k).sum()) for k in range(1, 8)}))
i = np.flatnonzero(g["clean"])[0]; c = K.COST["IWM"]; rel = g["xpx"][i] / g["epx"][i]; check("costs", abs(g["net"][i] - (t["side"][i] * (rel - 1) * 1e4 - c * (1 + rel) - (g["why"][i] == 1) * .5 * rel)) < 1e-9)
# --- a truncated tape is not a clean trade
T = synth(5, S=60); T["SPY"].B[:, 10, 31:] = np.nan; u = K.simulate(T, K.trades([10, 11], 5, 1, x=360)); check("truncated tape is UNPRICEABLE, never a completed trade", K.WHY[u["why"][0]] == "UNPRICEABLE" and np.isnan(u["net"][0]) and np.isfinite(u["mark_bp"][0]) and K.WHY[u["why"][1]] == "time")
# --- null behaviour of the statistics
z = np.random.default_rng(0); e = np.array([z.normal(0, 1, 1500) for _ in range(200)]); ar = np.zeros_like(e); ar[:, 0] = e[:, 0]
for j in range(1, 1500): ar[:, j] = .2 * ar[:, j - 1] + e[:, j]
ps = np.array([K.boot_mean(a, 5, 1000, seed=k)["p"] for k, a in enumerate(ar)]); check("one-sided p under a dependent null", .02 <= (ps < .05).mean() <= .11, f"rejects {(ps < .05).mean():.3f} at 5%, mean p {ps.mean():.2f}")
fw = np.array([K.max_t(z.normal(0, 1, (750, 12)) + z.normal(0, 1, (750, 1)), 5, 500, seed=k).min() for k in range(120)]); check("family-wise p under the null", (fw < .05).mean() <= .11, f"rejects {(fw < .05).mean():.3f}")
# --- the register refuses unregistered and look-ahead rules, records failures
try: K.evaluate("t", "f0", {}, H["yesterday's bar"], P); check("unregistered family refused", False)
except K.NotRegistered: check("unregistered family refused", True)
K.prereg("t", "f1", mechanism="m", primary={"a": 1}, variations=[{"a": 2}], benchmark="b", metric="m", falsifier="f", asset="a", data="d")
row = K.evaluate("t", "f1", {"a": 1}, H["opening-range break with stop and target"], P); K.evaluate("t", "f1", {"a": 2}, H["two legs"], P, kind="variation")
try: K.evaluate("t", "f1", {"a": 1}, C["last minute picks the side"], P); check("look-ahead refused on evaluation", False)
except K.SeenTheFuture: check("look-ahead refused on evaluation and recorded", K.rows()[-1]["status"] == "refused_lookahead")
print(K.brief(row)[:900]); print([(x["family_p"], x["p"]) for x in K.family_table("f1")]); print("ALL PASS" if ok else "SOMETHING FAILED")
