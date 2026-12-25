"""Desk close-reversal: buying a weak close and holding it for one to a few days, nights included.
One implementation serves the daily-bar history (1993 on, decision and fill at the same close) and the executable version (2016 on, decision at 15:50 or
15:55 from one-minute bars, fill in the closing auction). Everything about a rule is in its spec, so a frozen spec plus this file reruns it on any split.

Clock. Row t of W holds what is decided at (or minutes before) the close of day t: W[t, 0:3] is carried over the night t -> t+1, W[t, 3:6] over the session t+1.
Weights are shares of ONE unit of capital; the three funds share it equally among those that exist; idle capital earns nothing (conservative).
"""
import os, sys, json
import numpy as np
import v15kit as K
F = ("SPY", "QQQ", "IWM"); COST = np.array([K.COST[f] for f in F]); TEAM = "close-reversal"; WARM = 10; BLOCK = 10
ERAS = (("1993-2008", "1993-01-01", "2008-12-31"), ("2009-2015", "2009-01-01", "2015-12-31"), ("2016-2021", "2016-01-01", "2021-12-31"))
D64 = np.datetime64


# ------------------------------------------------------------------------------------------- what is known at the decision
def official(p):
    """Official daily bars and returns, [T, 3]. on: previous close to open; cc: close to close; both with the dividend."""
    g = lambda k: np.stack([p[f"{f}.{k}"] for f in F], 1); return {"dates": p["dates"], "o": g("o"), "h": g("h"), "l": g("l"), "c": g("c"), "div": g("div"), "on": g("on"), "cc": g("cc"), "vix": p["VIX.c"]}


def known_daily(q):
    """Decision prices of the daily-bar version: the day's own final high, low and close (same-close execution)."""
    return {"c": q["c"], "h": q["h"], "l": q["l"]}


def known_minute(pack, before_close, start=None, hl=None):
    """Decision prices of the executable version: high and low so far and the last price, from bars that closed `before_close` minutes before the scheduled end."""
    S = pack.S; c, h, l, ref = (np.full((S, 3), np.nan) for _ in range(4)); m = pack.nm - before_close; r = np.arange(S); early = np.arange(K.M)[None] < m[:, None]
    for j, f in enumerate(F):
        b = pack[f]; H = np.where(early, b.C if hl == "closes" else b.H, -np.inf); L = np.where(early, b.C if hl == "closes" else b.L, np.inf); hh, ll = H.max(1, where=np.isfinite(H), initial=-np.inf), L.min(1, where=np.isfinite(L), initial=np.inf)
        h[:, j] = np.where(np.isfinite(hh), hh, np.nan); l[:, j] = np.where(np.isfinite(ll), ll, np.nan); c[:, j] = b.px()[r, m - 1]
        if start is not None: ref[:, j] = b.px()[r, m - 1 - start]
    void = (m - 1 - (start or 0) < 0)[:, None]; return {k: np.where(void, np.nan, v) for k, v in (("c", c), ("h", h), ("l", l), ("ref", ref))}      # a short session may not have such a minute


def signal(q, x, spec):
    """entry [T, 3] bool, stay [T, 3] bool or None. q: official bars (only rows before t are used for day t, plus today's dividend, known in the morning); x: decision prices."""
    C, c, h, l = q["c"], x["c"], x["h"], x["l"]; T = C.shape[0]; pc = np.vstack([np.full((1, 3), np.nan), C[:-1]]); d = c + q["div"] - pc; have = np.cumsum(np.isfinite(C), 0) - np.isfinite(C) >= WARM; s = spec["sig"]
    with np.errstate(all="ignore"):
        ibs = np.where(h > l, (c - l) / (h - l), .5); r1 = d / pc
        lo = spec.get("side", 1) > 0                      # long rules buy weakness; the mirror sells strength
        if s == "ibs": e = ibs < spec["thr"] if lo else ibs > 1 - spec["thr"]
        elif s == "down": e = d < 0 if lo else d > 0
        elif s == "down_firm": e = (d < 0) & (ibs >= spec["thr"])      # diagnostics: a down day that did NOT close weak; a weak close on a down day; a weak close on an up day
        elif s == "down_weak": e = (d < 0) & (ibs < spec["thr"])
        elif s == "up_weak": e = (d >= 0) & (ibs < spec["thr"])
        elif s in ("rsi2", "rsi2_200"):
            od = C + q["div"] - pc; up, dn = np.maximum(np.nan_to_num(od), 0), np.maximum(-np.nan_to_num(od), 0); au, ad = np.zeros_like(up), np.zeros_like(up)
            for t in range(1, T): au[t] = .5 * au[t - 1] + .5 * up[t]; ad[t] = .5 * ad[t - 1] + .5 * dn[t]
            a = .5 * np.vstack([np.zeros((1, 3)), au[:-1]]) + .5 * np.maximum(np.nan_to_num(d), 0); b = .5 * np.vstack([np.zeros((1, 3)), ad[:-1]]) + .5 * np.maximum(-np.nan_to_num(d), 0); rsi = np.where(a + b > 0, 100 * a / (a + b), 50.0); e = rsi < spec["thr"] if lo else rsi > 100 - spec["thr"]
            if s == "rsi2_200":
                m = (K.trail_mean(C, 199) * 199 + c) / 200; e = e & (c > m if lo else c < m)
        elif s == "sigma":                                # yesterday-to-now return beyond k trailing daily deviations (60 days, today excluded)
            sd = K.trail_std(q["cc"], 60); e = r1 < -spec["thr"] * sd if lo else r1 > spec["thr"] * sd
        elif s == "late":                                 # return over the last `win` minutes before the decision, in trailing deviations of the same window
            r = c / x["ref"] - 1; sd = K.trail_std(r, 60); e = (r < -spec["thr"] * sd) if lo else (r > spec["thr"] * sd)
        else: raise ValueError(s)
        stay = None
        if spec.get("exit") == "ma5": m5 = (K.trail_mean(C, 4) * 4 + c) / 5; stay = c <= m5 if lo else c >= m5
    if spec.get("vix"):                                   # VIX close of the day BEFORE the decision (last known one on the three days without a value)
        v = np.concatenate([[np.nan], q["vix"][:-1]]); i = np.where(np.isfinite(v), np.arange(T), 0); v = v[np.maximum.accumulate(i)]
        with np.errstate(all="ignore"): e = e & (v >= spec["vix"])[:, None]
    ok = have & np.isfinite(c); return e & ok, None if stay is None else stay & ok


def positions(q, x, spec):
    """W [T, 6] and the availability share [T, 3]."""
    e, stay = signal(q, x, spec); T = e.shape[0]; h = spec.get("hold", 1); fund = np.array([f in spec.get("funds", F) for f in F])
    if stay is not None:
        z = np.zeros_like(e); cur = np.zeros(3, bool)
        for t in range(T): cur = e[t] | (cur & stay[t]); z[t] = cur
    else:
        z = e.copy()
        for j in range(1, h): z[j:] |= e[:-j]             # one unit, never added to; a new signal restarts the clock
    if spec.get("lag"): z = np.vstack([np.zeros((spec["lag"], 3), bool), z[:-spec["lag"]]])      # diagnostics: the same trade begun that many closes later
    ex = (np.cumsum(np.isfinite(q["c"]), 0) >= 1) & fund; share = np.where(ex, 1.0 / np.maximum(ex.sum(1, keepdims=True), 1), 0.0); z = (z & fund).astype(float); lag = np.vstack([np.zeros((1, 3)), z[:-1]]); o = np.zeros_like(z)
    N, D = {"close": (z, z), "open": (lag, z), "night": (z, o), "day": (o, z)}[spec.get("fill", "close")]
    side = spec.get("side", 1); return np.hstack([side * N, side * D]), share


# ------------------------------------------------------------------------------------------- money
def shift(a): return np.vstack([np.zeros((1, a.shape[1])), a[:-1]])


def pnl(Z, share, on, cc, cost=COST, mult=1.0):
    """bp of capital per day. Cost is booked when the position changes: at the open for night -> day, at the close for day -> next night."""
    W = Z * np.hstack([share, share]); P = shift(W); N, D = P[:, :3], P[:, 3:]; ov, dy = np.nan_to_num(on), np.nan_to_num(cc) - np.nan_to_num(on); g = (N * ov + D * dy).sum(1) * 1e4; c = np.asarray(cost) * mult
    return g, g - (np.abs(D - N) * c).sum(1) - (np.abs(W[:, :3] - D) * c).sum(1), N, D


def bench(Z, share, on, cc, groups):
    """The same funds held all the time at the rule's own average exposure (nights and days matched separately) within each group of days; no cost."""
    P = shift(Z); A = shift(share); ov, dy = np.nan_to_num(on), np.nan_to_num(cc) - np.nan_to_num(on); out = np.zeros(Z.shape[0]); X = np.hstack([ov, dy])
    for g in np.unique(groups):
        k = groups == g; a = np.hstack([A, A])[k] > 0; mean = np.where(a.any(0), (P[k] * a).sum(0) / np.maximum(a.sum(0), 1), 0); out[k] = (np.hstack([A, A])[k] * mean * X[k]).sum(1) * 1e4
    return out


def shuffled(Z, share, on, cc, groups, draws=1000, blk=20, seed=11):
    """Benchmark (a): the same holdings dealt out again in blocks of `blk` days inside each group of days; the mean net of each deal (same costs)."""
    rng = np.random.default_rng(seed); T = Z.shape[0]; out = np.empty(draws); parts = []
    for g in np.unique(groups): i = np.flatnonzero(groups == g); parts.append(i)
    for d in range(draws):
        ix = np.empty(T, np.int64)
        for i in parts:
            r = np.roll(i, int(rng.integers(0, i.size))); b = [r[j:j + blk] for j in range(0, i.size, blk)]; ix[i] = np.concatenate([b[j] for j in rng.permutation(len(b))])
        out[d] = pnl(Z[ix], share, on, cc)[1].mean()
    return out


def risk(q, Z, share, on, cc, k):
    """Against the market at the rule's own risk: alpha and beta on the equal-weight funds, and which days make the money."""
    Zk, Sk = Z[k], share[k]; n = pnl(Zk, Sk, on[k], cc[k])[1]; d = q["dates"][k]; m = (shift(Sk) * np.nan_to_num(cc[k])).sum(1) * 1e4; C = np.cov(n, m); beta = C[0, 1] / C[1, 1]; a = K.boot_mean(n - beta * m, BLOCK); o = np.argsort(n); mon = d.astype("datetime64[M]"); um = np.unique(mon); ms = np.array([n[mon == x].sum() for x in um]); j = np.argsort(ms)
    return {"alpha": [f4(a["mean"]), a["p"]], "beta": f4(beta), "market_sharpe": f4(m.mean() / m.std() * 252 ** .5), "sharpe": f4(n.mean() / n.std() * 252 ** .5), "ann_vol_pct": f4(n.std() * 252 ** .5 / 100), "market_vol_pct": f4(m.std() * 252 ** .5 / 100), "best_days": [[str(d[i]), f4(n[i])] for i in o[::-1][:10]], "worst_days": [[str(d[i]), f4(n[i])] for i in o[:8]], "best_months": [[str(um[i]), f4(ms[i])] for i in j[::-1][:5]], "worst_months": [[str(um[i]), f4(ms[i])] for i in j[:5]], "sum_net_bp": f4(n.sum()), "sum_without_best_10_days": f4(n.sum() - n[o[::-1][:10]].sum())}


def f4(v): return None if v is None or not np.isfinite(v) else round(float(v), 4)


def full(q, Z, share, on, cc, spec, k, entry_px, deep=True, down=None):
    """Everything asked of a rule beyond the register's standard figures. k: the days evaluated."""
    d = q["dates"][k]; Zk, Sk, onk, cck = Z[k], share[k], on[k], cc[k]; g, n, N, D = pnl(Zk, Sk, onk, cck); T = n.size; one = np.zeros(T, int); yr = d.astype("datetime64[Y]").astype(int) + 1970; expo = (np.abs(N).sum(1) + np.abs(D).sum(1)) / 2; inv = expo > 0
    boot = lambda v: K.boot_mean(v, BLOCK, 4000 if deep else 2000); pair = lambda v: (lambda b: [f4(b["mean"]), b["p"] and round(b["p"], 5)])(boot(v))
    b0 = bench(Zk, Sk, onk, cck, one); out = {"nights": f4(np.abs(N).sum(1).mean()), "days": f4(np.abs(D).sum(1).mean()), "entries": int(((np.abs(Zk[1:]) > 0) & (np.abs(Zk[:-1]) == 0))[:, :3].sum()), "episodes": int((inv[1:] & ~inv[:-1]).sum()), "net_per_unit_day_held": f4(n.sum() / max(expo.sum(), 1e-9)), "market_per_unit_day": f4(b0.sum() / max(expo.sum(), 1e-9)), "night_part": f4((N * np.nan_to_num(onk)).sum(1).mean() * 1e4)}
    era = np.array([next(i for i, e in enumerate(ERAS + (("later", "2022-01-01", "2100-01-01"),)) if D64(e[1]) <= x <= D64(e[2])) for x in d]); be = bench(Zk, Sk, onk, cck, era); x2, x4 = pnl(Zk, Sk, onk, cck, mult=2.)[1], pnl(Zk, Sk, onk, cck, mult=4.)[1]
    out["eras"] = {ERAS[i][0] if i < 3 else "later": {"days": int((era == i).sum()), "exposure": f4(expo[era == i].mean()), "net": pair(n[era == i]), "excess": pair((n - be)[era == i]), "x2": f4(x2[era == i].mean()), "x4": f4(x4[era == i].mean()), "per_unit_day": f4(n[era == i].sum() / max(expo[era == i].sum(), 1e-9)), "market_per_unit_day": f4(be[era == i].sum() / max(expo[era == i].sum(), 1e-9)), "maxdd": f4(K.path_stats(n[era == i])["maxdd"])} for i in np.unique(era)}
    ey = n - bench(Zk, Sk, onk, cck, yr); out["excess_year_matched"] = pair(ey)
    if not deep: return n, b0, out
    vp = np.concatenate([[np.nan], q["vix"][:-1]]); vp = np.where(np.isfinite(vp), vp, np.concatenate([[np.nan], vp[:-1]]))[k]; vp = np.concatenate([[np.nan], vp[:-1]])       # VIX close of the day before the decision
    vb = np.where(np.isnan(vp), 0, np.digitize(vp, [15, 20, 30])); ev = n - bench(Zk, Sk, onk, cck, vb); out["excess_vix_matched"] = pair(ev); names = ("under 15", "15-20", "20-30", "30 and over")
    out["vix"] = {names[i]: {"days": int((vb == i).sum()), "exposure": f4(expo[vb == i].mean()), "net_per_unit_day": f4(n[vb == i].sum() / max(expo[vb == i].sum(), 1e-9)), "excess_per_unit_day": f4(ev[vb == i].sum() / max(expo[vb == i].sum(), 1e-9)), "excess_p": pair(np.where(vb == i, ev, 0))[1], "share_of_excess": f4(ev[vb == i].sum() / ev.sum())} for i in np.unique(vb)}
    for name, bad in (("without_2008", yr == 2008), ("without_2020", yr == 2020), ("without_2008_2020", np.isin(yr, (2008, 2020))), ("without_feb_apr_2020", (d >= D64("2020-02-01")) & (d < D64("2020-05-01")))):
        if bad.any(): m = ~bad; out[name] = {"net": pair(n[m]), "excess": pair((n[m] - bench(Zk[m], Sk[m], onk[m], cck[m], one[m])))}
    for name, gr in (("same_year", yr), ("same_era", era * 10 + (Sk > 0).sum(1))):
        s = shuffled(Zk, Sk, onk, cck, gr); out[f"random_blocks_{name}"] = {"mean": f4(s.mean()), "p": round(float((1 + (s >= n.mean()).sum()) / (1 + s.size)), 5)}
    if down is not None:                                  # benchmark (c): long after any down day, same hold and fill, scaled to the same exposure
        nd, _, _ = None, None, None; nd = pnl(down[0][k], down[1][k], onk, cck); ed = (np.abs(nd[2]).sum(1) + np.abs(nd[3]).sum(1)) / 2; r = expo.sum() / ed.sum(); out["against_down_day_rule"] = {"scale": f4(r), "down_net_at_same_exposure": f4(r * nd[1].mean()), "excess": pair(n - r * nd[1]), "by_era": {ERAS[i][0] if i < 3 else "later": pair((n - expo[era == i].sum() / max(ed[era == i].sum(), 1e-9) * nd[1])[era == i]) for i in np.unique(era)}}
    cst = np.where((d < D64("2001-01-01"))[:, None], 5.0, np.where((d < D64("2009-01-01"))[:, None], [2.0, 2.0, 3.0], COST)); W = Zk * np.hstack([Sk, Sk]); P = shift(W); hc = g - (np.abs(P[:, 3:] - P[:, :3]) * cst).sum(1) - (np.abs(W[:, :3] - P[:, 3:]) * cst).sum(1); out["old_spreads"] = {"what": "5 bp a side to 2000, 2 bp (IWM 3) to 2008, base after", "net": pair(hc), "excess": pair(hc - b0)}
    sp = []                                               # the worst path: one unopened-to position per fund, close to close and at the day's worst price
    side = spec.get("side", 1)
    for j in range(3):
        h = np.abs(Zk[:, j]) > 0; t = 0
        while t < T - 1:
            if h[t] and (t == 0 or not h[t - 1]):
                u = t
                while u + 1 < T and h[u]: u += 1
                e0 = entry_px[k][t, j]; path = np.cumprod(1 + side * np.nan_to_num(cck[t + 1:u + 1, j])); wp = (q["l"] if side > 0 else q["h"])[k][t + 1:u + 1, j]; mark = float(np.nanmin(side * (wp / e0 - 1))) if np.isfinite(e0) and u > t else np.nan; sp.append((float(path[-1] - 1), mark, F[j], str(d[t]), str(d[min(u, T - 1)]), u - t)); t = u
            else: t += 1
    if sp:
        a = min(sp, key=lambda z: z[0]); b = min(sp, key=lambda z: z[1] if np.isfinite(z[1]) else 9); i = int(np.argmin(n)); eq = np.cumsum(n); pk = np.maximum.accumulate(np.concatenate([[0], eq]))[1:]; j = int(np.argmax(pk - eq)); i0 = int(np.argmax(eq[:j + 1])) if j else 0
        out["worst"] = {"holding_close_to_close": [f4(a[0] * 100), *a[2:]], "holding_at_worst_price": [f4(b[1] * 100), *b[2:]], "portfolio_day_bp": [f4(n[i]), str(d[i])], "portfolio_night_bp": f4((N * np.nan_to_num(onk)).sum(1).min() * 1e4), "drawdown_bp": [f4((pk - eq).max()), str(d[i0]), str(d[j])], "longest_holding_days": max(z[5] for z in sp), "mean_holding_days": f4(np.mean([z[5] for z in sp])), "holdings_losing_share": f4(np.mean([z[0] < 0 for z in sp]))}
    v = n[inv]; o = np.sort(v)[::-1]; out["ten_best_days_share_of_net"] = f4(o[:10].sum() / n.sum()); return n, b0, out


# ------------------------------------------------------------------------------------------- audits
def audit_minute(pack, panel, spec, n=40, seed=5):
    """Replays the executable signal on histories where every bar from the decision minute on (and that day's official bar) is replaced by noise and later days are gone or, one time in
    four, kept but altered. Rows up to that day must not move."""
    base, share = run_positions(panel, spec, pack); rng = np.random.default_rng(seed); off = int(np.searchsorted(panel["dates"], pack.dates[0])); el = np.flatnonzero(pack.eligible()); bad = []; b4 = spec["at"]
    for j, s in enumerate(rng.choice(el[el > 65], size=min(n, el.size - 66), replace=False)):
        keep = j % 4 == 0; P2 = K._changed(pack, int(s), int(pack.nm[s] - b4), rng, keep_later=keep); t = off + int(s); end = len(panel["dates"]) if keep else t + 1; q2 = {}
        for k, a in panel.items():
            a = np.array(a[:end])
            if a.dtype.kind == "f" and k.split(".")[-1] not in ("div",) : a[t:] = a[t:] * np.exp(rng.normal(0, .05, a[t:].shape))
            q2[k] = a
        w = run_positions(q2, spec, P2)[0]
        if not np.allclose(w[:t + 1], base[:t + 1]): bad.append(str(pack.dates[s]))
    return {"cuts": int(min(n, el.size - 66)), "failed": len(bad), "rows": bad[:5], "passed": not bad, "known": f"bars that closed {b4} minutes before the close"}


def run_positions(panel, spec, pack=None):
    q = official(panel)
    if spec.get("at"):
        off = int(np.searchsorted(panel["dates"], pack.dates[0])); m = known_minute(pack, spec["at"], spec.get("win"), spec.get("hl")); x = {k: np.vstack([np.full((off, 3), np.nan), v])[:len(panel["dates"])] for k, v in m.items()}; Z, s = positions(q, x, spec); Z[:off] = 0; return Z, s
    return positions(q, known_daily(q), spec)


def returns(panel, spec, pack=None):
    """Night and full-day returns at the prices the spec fills at: the official (auction) close, or the last one-minute bar's close."""
    q = official(panel)
    if spec.get("open") == "minute":                      # the night measured to the 09:30 minute bar instead of the daily file's open
        off = int(np.searchsorted(panel["dates"], pack.dates[0])); O = np.vstack([np.full((off, 3), np.nan), np.stack([pack[f].daily()["open"] for f in F], 1)]); return (O + q["div"]) / np.vstack([np.full((1, 3), np.nan), q["c"][:-1]]) - 1, q["cc"], q["c"]
    if spec.get("px") != "lastbar": return q["on"], q["cc"], q["c"]
    off = int(np.searchsorted(panel["dates"], pack.dates[0])); C = np.vstack([np.full((off, 3), np.nan), np.stack([pack[f].daily()["close"] for f in F], 1)]); pc = np.vstack([np.full((1, 3), np.nan), C[:-1]]); return (q["o"] + q["div"]) / pc - 1, (C + q["div"]) / pc - 1, C


def run(family, spec, panel, pack=None, kind="primary", deep=True, note="", frm=None, more=None):
    """One registered evaluation. frm: first day of the evaluated window (the executable version starts with the minutes)."""
    q = official(panel); Z, share = run_positions(panel, spec, pack); on, cc, px = returns(panel, spec, pack); meta = pack.meta if pack is not None else json.loads((K.ROOT / "meta.json").read_text()); d = panel["dates"]; lo = D64(frm or (meta["trade_from"] if spec.get("at") or K.SPLIT != "dev" else "1993-01-29")); k = (d >= lo) & (d <= D64(meta["trade_to"])); first = np.flatnonzero(k)[0]; Z = Z.copy(); Z[:first] = 0
    ds = {"sig": "down", "hold": spec.get("hold", 1), "fill": spec.get("fill", "close"), "side": spec.get("side", 1), "funds": spec.get("funds", F), **({"at": spec["at"]} if spec.get("at") else {})}; down = run_positions(panel, ds, pack) if deep else None
    if down is not None: down[0][:first] = 0
    a = audit_minute(pack, panel, spec) if spec.get("at") else K.audit_weights(lambda p, s: run_positions(p, s)[0], panel, spec, n=40, known=0)
    if not a["passed"]: raise K.SeenTheFuture(json.dumps(a))
    n, b, x = full(q, Z, share, on, cc, spec, k, px, deep, down); g, _, N, D = pnl(Z[k], share[k], on[k], cc[k]); held = np.abs(N).sum(1) + np.abs(D).sum(1) > 0
    miss = ((N != 0) & ~np.isfinite(on[k])).any(1) | ((D != 0) & ~np.isfinite(cc[k])).any(1); n = np.where(miss, np.nan, n)
    if more: x.update(more(q, Z, share, on, cc, k))
    return K.evaluate_series(TEAM, family, spec, d[k], n, b, gross=g, net2x=pnl(Z[k], share[k], on[k], cc[k], mult=2.)[1], net4x=pnl(Z[k], share[k], on[k], cc[k], mult=4.)[1], traded=held, kind=kind, bets=x["episodes"], audit_result=a, extra=x, note=note)


def line(row):
    """One short line for the screen; the register holds the rest."""
    m, x = row["metrics"], row["metrics"]["extra"]; e = " | ".join(f"{k}: exp {v['exposure']:.2f} net {v['net'][0]:+.2f} (p {v['net'][1]}) exc {v['excess'][0]:+.2f} (p {v['excess'][1]})" for k, v in x["eras"].items()); yr = m["by_year"]
    return f"{row['id']} {row['kind']} {json.dumps(row['spec'])}\n   net/day {m['per_day']:+.3f} (p {m['net']['p']}) excess {m['excess']:+.3f} (p {m['exc']['p']}) gross {m['gross']:+.3f} x2 {m['x2']:+.3f} x4 {m['x4']:+.3f} bench {m['bench']:+.3f} | per day held {x['net_per_unit_day_held']} vs market {x['market_per_unit_day']} | episodes {x['episodes']} | years net>0 {sum(v[1] > 0 for v in yr.values())}/{len(yr)} exc>0 {sum(v[2] > 0 for v in yr.values())}/{len(yr)} | Sharpe {m['path']['sharpe']} vs {m['bench_path']['sharpe']} maxDD {m['path']['maxdd']:.0f} vs {m['bench_path']['maxdd']:.0f}\n   {e}\n   year-matched exc {x['excess_year_matched']} audit {m['audit']['failed']}/{m['audit']['cuts']}"
