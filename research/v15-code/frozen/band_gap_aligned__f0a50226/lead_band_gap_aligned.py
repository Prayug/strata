"""QQQ, one trade a day at most. V13's locked noise band, taken only when the session opened with a gap of at least 25 bp in the direction of the break.
Let D be the mean of |close/open - 1| over the 20 previous sessions (official daily bars of QQQ), A the mean true range of the 14 previous sessions (from minutes), and
    gap = open / (previous close less today's dividend) - 1        (open: first printed price of 09:30-09:34).
Every 15 minutes from 10:00 to 15:30 (decision minute e, bars 0..e-1 known) compare the last one-minute close with
    up   = max(open, previous close less dividend) x (1 + D x sqrt(e/390))        down = min(open, previous close less dividend) x (1 - D x sqrt(e/390)).
The FIRST check outside the band decides the day: above `up` the side is long, below `down` short. If gap x side is at least 25 bp: enter at the open of the next minute; if not, no trade that day (a later break is not taken either).
Stop 0.15 x A from the entry, else out at the session's last price. Costs 0.5 bp a side, 0.5 bp more on a stop.
Development figure: 2011-2015 on the index proxy, registered before the look. QQQ 2016-2021 is where the split was FOUND, so it is not evidence. SPEC's "window", "data" and "cost" are labels the code never reads: the pack decides.
CONTROL is the registered complement (all other breaks). It must be worse: the claim is the difference, because the whole band was already known to be positive."""
import os, sys, numpy as np, v15kit as K
FAMILY = "band_gap_aligned"; KIND = "intraday"
SPEC = {"rule": "band", "sym": "QQQ", "look": 20, "k": 1.0, "first": 30, "last": 360, "step": 15, "atr": 14, "stop_atr": 0.15, "src": "pack", "gap_unit": "bp", "gap_min": 25.0, "keep": "aligned", "window": ["2011-01-03", "2015-12-31"], "data": "index proxy NSXUSD, cash session", "cost": "0.5 bp a side"}
CONTROL = {**SPEC, "keep": "rest"}

_D = {}
def move20(dates, sym):
    """Mean |close/open - 1| of the 20 previous sessions from the fund's official daily bars, on the row of each date: known the evening before."""
    if sym not in _D: p = K.load_daily((sym,)); _D[sym] = p["dates"], K.trail_mean(np.abs(p[f"{sym}.c"] / p[f"{sym}.o"] - 1), 20)
    d, v = _D[sym]; i = np.minimum(np.searchsorted(d, dates), d.size - 1); return np.where(d[i] == dates, v[i], np.nan)

def opn(b, k=5):
    """First printed price of the session, looked for in the first k minutes only."""
    O = b.O[:, :k]; f = np.isfinite(O); return np.where(f.any(1), O[np.arange(O.shape[0]), f.argmax(1)], np.nan)

def lt(a, c):
    with np.errstate(invalid="ignore"): return a < c                         # a comparison with NaN is False

def fn(pack, spec):
    q = spec; b = pack[q["sym"]]; d = b.daily(); px = b.px(); pc = d["prev_close"]; o = opn(b); D = move20(pack.dates, q["sym"]); atr = K.trail_mean(np.fmax(d["high"], pc) - np.fmin(d["low"], pc), q["atr"]); gap = (o / pc - 1) * 1e4
    up0, lo0 = np.fmax(o, pc), np.fmin(o, pc); done = np.zeros(pack.S, bool); S, E, G = [], [], []
    for e in range(q["first"], q["last"] + 1, q["step"]):
        w = np.sqrt(e / 390); up, dn = lt(up0 * (1 + q["k"] * D * w), px[:, e - 1]), lt(px[:, e - 1], lo0 * (1 - q["k"] * D * w)); g = np.where(np.isfinite(pc) & (e < pack.nm), up.astype(int) - dn.astype(int), 0)
        k = np.flatnonzero((g != 0) & ~done); done[k] = True; S.append(k); E.append(np.full(k.size, e)); G.append(g[k])
    s, e, g = map(np.concatenate, (S, E, G)); i = np.argsort(s); s, e, g = s[i], e[i].astype(int), g[i].astype(int); st = q["stop_atr"] * atr[s] / px[s, e - 1]
    ok = lt((q["gap_min"] if q["gap_unit"] == "bp" else q["gap_min"] * D[s] * 1e4) - 1e-9, gap[s] * g); k = np.isfinite(st) & (ok if q["keep"] == "aligned" else ~ok); return K.trades(s[k], e[k], g[k], sym=q["sym"], stop=st[k])


if __name__ == "__main__":                                                   # writes nothing: prints the register's development figure again, then the same code on the QQQ minutes of the known years
    sys.path.insert(0, "@V15_WORK@/work/band-gap"); import bg
    X = bg.cash_pack(*bg.NEW)
    for name, P in (("index proxy 2011-2015 (register)", X), ("QQQ 2016-2021 (known years)", K.load_intraday(("QQQ",)))):
        el = P.eligible(); out = {}
        for part, spec in (("aligned", SPEC), ("rest", CONTROL)):
            t = fn(P, spec); t = K.take(t, el[t["s"]]); r = K.simulate(P, t); v = K.by_session(P, t, r["net"])[el]; x = K.by_session(P, t, K.drift_excess(P, t, r))[el]; out[part] = v
            print(FAMILY, name, part, "trades", int(r["clean"].sum()), "net bp a trade", round(float(np.nanmean(v)), 4), "excess", round(float(np.nanmean(x)), 4), "p net", round(K.boot_mean(v, 5)["p"], 4), "p excess", round(K.boot_mean(x, 5)["p"], 4))
        a = K.audit(fn, P, SPEC); print(FAMILY, name, "aligned less rest", round(float(np.nanmean(out["aligned"]) - np.nanmean(out["rest"])), 4), "| audit", {k: a[k] for k in ("cuts", "with_trades", "failed", "outside", "passed")})
