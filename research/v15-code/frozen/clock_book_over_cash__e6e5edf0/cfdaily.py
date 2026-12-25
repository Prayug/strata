"""Calendar-flow rules on daily bars: one position path per rule, two sub-periods a day (previous close to open, open to close).
Every weight for a session is decided at or before the previous close, from the rule-based exchange schedule and, where the rule has a signal,
from closes at least one session older than the entry. Fills: closing auction and opening auction."""
import os, sys, json
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, polars as pl, v15kit as K, calnyse as C

TEAM = "calendar-flow"; SHIFTS = [-8, -7, -6, -5, -4, -3, 3, 4, 5, 6, 7, 8]; NS = C.SCHED.size
EXT = Path(os.environ.get("V15_EXT1", K.W / "ext/part1/clean" / ("dev" if K.SPLIT == "dev" else "val")))
WK = (C.SCHED.astype(int) + 3) // 7; WFIRST = np.searchsorted(WK, WK, "left"); WLAST = np.searchsorted(WK, WK, "right") - 1
XR, XM = C.third_friday_rows(); HR = C.before_holiday_rows(); LAG = C.settle_lag(C.SCHED)

def panel():
    p = K.load_daily(("SPY", "QQQ", "IWM")); fs = {EXT / "treasury_par_yields.parquet", K.W / "ext/part1/clean/dev/treasury_par_yields.parquet"}; y = pl.concat([pl.read_parquet(f).select("date", "y10") for f in fs if f.exists()]).drop_nulls().unique("date").sort("date")
    q = pl.DataFrame({"date": p["dates"]}).with_columns(pl.col("date").cast(pl.Date)).sort("date").join_asof(y, on="date", strategy="backward"); p["y10"] = q["y10"].to_numpy().astype(float); return p

def bond_ret(y0, y1, days):
    """Ten-year par bond: carry plus duration and convexity of the yield change (yields in per cent)."""
    y0, y1 = y0 / 100, y1 / 100; h = y0 / 2; D = (1 - (1 + h) ** -20) / y0; dy = y1 - y0; return y0 * days / 365.25 - D * dy + .5 * (D * D * 1.15) * dy * dy

def _off(v, lag): return v if not isinstance(v, str) else {"-L": -lag, "-L-1": -lag - 1}[v]

def plan(p, spec, shift=0):
    """(on, id, event) for every scheduled session: weight held from the previous close to the open, from the open to the close, and which event it belongs to."""
    on, idd, ev = np.zeros(NS), np.zeros(NS), np.full(NS, -1); rule = spec["rule"]; mo = spec.get("months", "all"); q = mo == "q"
    def put(i, a, b, w, w2=None):
        a, b = max(a, 0), min(b, NS - 1)
        if b >= a: on[a:b + 1] = w; idd[a:b + 1] = w if w2 is None else w2; ev[a:b + 1] = i
    if rule in ("tom", "rebal"): A, mon = C.LAST, C.MONTH
    elif rule in ("soq", "xweek"): A, mon = XR, XM
    else: A, mon = HR, np.zeros(HR.size, int)
    if rule == "rebal":
        d = p["dates"]; tr = np.cumprod(1 + np.nan_to_num(p[f"{spec['sym']}.cc"])); have = np.isfinite(p[f"{spec['sym']}.c"]); y = p["y10"]
    for i, a in enumerate(A):
        if q and mon[i] % 3 or mo == "nq" and mon[i] % 3 == 0: continue
        s = 1.0
        if rule == "rebal":                                     # return since the previous month's last close, measured at the close one session before the entry close
            if i == 0: continue
            t0 = np.searchsorted(d, C.SCHED[min(max(A[i - 1] + shift, 0), NS - 1)], "right") - 1; t1 = np.searchsorted(d, C.SCHED[min(max(a + shift - 4 - spec.get("signal_lag", 1), 0), NS - 1)], "right") - 1
            if t0 < 0 or t1 <= t0 or not (have[t0] and have[t1]): continue
            g = tr[t1] / tr[t0] - 1 - (bond_ret(y[t0], y[t1], int((d[t1] - d[t0]).astype(int))) if spec.get("bond", True) else 0.0)
            if spec.get("only") == "ahead" and g <= 0 or spec.get("only") == "behind" and g >= 0: continue
            if "band" in spec and not spec["band"][0] <= abs(g) < spec["band"][1]: continue
            s = float(np.clip(g / spec["scale"], -1, 1)) if spec["mode"] == "prop" else float(np.sign(g)) if spec["mode"] == "sign" else float(np.sign(g) * (abs(g) >= spec["thr"]))
            if s == 0 or not np.isfinite(s): continue
        if rule == "soq": put(i, a + shift, a + shift, spec["on"], spec["id"]); continue
        for lo, hi, w in spec["legs"]:
            if lo == "week": put(i, WFIRST[a] + shift, a + shift, w * s); continue
            if lo == "next": k = WLAST[a] + 1; put(i, k + shift, WLAST[min(k, NS - 1)] + shift, w * s); continue
            put(i, a + _off(lo, LAG[a]) + shift, a + _off(hi, LAG[a]) + shift, w * s)
    return on, idd, ev

def signal(p, spec, shift=0):
    """The month's signal g (share less bond return) per event, for diagnostics."""
    q = {**spec, "mode": "raw"}; d = p["dates"]; s = spec["sym"]; tr = np.cumprod(1 + np.nan_to_num(p[f"{s}.cc"])); y = p["y10"]; out = np.full(C.LAST.size, np.nan)
    for i in range(1, C.LAST.size):
        t0 = np.searchsorted(d, C.SCHED[min(max(C.LAST[i - 1] + shift, 0), NS - 1)], "right") - 1; t1 = np.searchsorted(d, C.SCHED[min(max(C.LAST[i] + shift - 5, 0), NS - 1)], "right") - 1
        if t0 >= 0 and t1 > t0 and np.isfinite(p[f"{s}.c"][t0]): out[i] = tr[t1] / tr[t0] - 1 - bond_ret(y[t0], y[t1], int((d[t1] - d[t0]).astype(int)))
    return out

def stale_open(p, s):
    c = np.r_[np.nan, p[f"{s}.c"][:-1]]; return np.abs(p[f"{s}.o"] / c - 1) < 1e-9

def rows_of(p):
    d = p["dates"]; return np.r_[0, C.next_row(d[:-1])], C.row_of(d)

def weights(p, spec, shift=0):
    if spec["rule"] == "book":                                  # several rules on one account; they are never in the market on the same day
        W = [weights(p, {**x, "sym": spec["sym"]}, shift) for x in spec["parts"]]; w1, w2 = sum(x[0] for x in W), sum(x[1] for x in W); e = np.full(w1.size, -1)
        for i, x in enumerate(W): e = np.where((e < 0) & (x[2] >= 0), x[2] + 1000 * i, e)
    else: on, idd, ev = plan(p, spec, shift); a, b = rows_of(p); w1 = on[a]; w2 = idd[b]; w1[0] = 0.0; w2[0] = 0.0; e = np.where(w1 != 0, ev[a], np.where(w2 != 0, ev[b], -1))
    if "skip_years" in spec: out = np.isin(p["dates"].astype("datetime64[Y]").astype(int) + 1970, spec["skip_years"]); w1 = np.where(out, 0.0, w1); w2 = np.where(out, 0.0, w2); e = np.where(out, -1, e)
    if spec.get("skip_stale_open"): out = stale_open(p, spec["sym"]); w1 = np.where(out, 0.0, w1); w2 = np.where(out, 0.0, w2); e = np.where(out, -1, e)
    if spec.get("fill") == "next_open": e2 = np.r_[-1, e[:-1]]; w1 = np.r_[0.0, w2[:-1]]; e = np.where(w2 != 0, e, np.where(w1 != 0, e2, -1))
    return w1, w2, e

def path(p, spec, shift=0, mult=1.0):
    """Net and gross return in bp of capital for each day of the panel. The cost of opening is charged to the first day held, the cost of closing to the last."""
    s = spec["sym"]; w1, w2, e = weights(p, spec, shift); on, idd, cc = p[f"{s}.on"], p[f"{s}.id"], p[f"{s}.cc"]; ok = np.isfinite(cc)
    w1, w2 = np.where(ok, w1, 0.0), np.where(ok, w2, 0.0); c = K.COST[s] * mult
    if spec.get("costs") == "era": y = p["dates"].astype("datetime64[Y]").astype(int) + 1970; c = np.where(p["dates"] < np.datetime64("2001-02-01"), 5.0, np.where(y <= 2007, 1.5, K.COST[s])) * mult
    with np.errstate(all="ignore"): g = np.where(w1 == w2, w1 * cc, w1 * on + w2 * idd) * 1e4
    cost = c * np.abs(w2 - w1); a, b = np.r_[0.0, w2[:-1]], w1; same = a * b > 0; opening = np.where(same, np.maximum(np.abs(b) - np.abs(a), 0), np.abs(b)); closing = np.abs(b - a) - opening
    c = np.broadcast_to(c, w1.shape); cost = cost + c * opening; cost[:-1] += c[:-1] * closing[1:]; cost[-1] += c[-1] * abs(w2[-1]); g = np.where(ok, g, np.nan); return {"net": g - cost, "gross": g, "w1": w1, "w2": w2, "ev": e, "ok": ok, "cost": cost}

def bench(p, spec, r):
    """Always long (or short) the same fund with the rule's own average exposure in each half of the day, held without trading costs."""
    s = spec["sym"]; k = r["ok"]; f1, f2 = r["w1"][k].mean(), r["w2"][k].mean(); return (f1 * p[f"{s}.cc"] if abs(f1 - f2) < 1e-12 else f1 * p[f"{s}.on"] + f2 * p[f"{s}.id"]) * 1e4, f1, f2

def events(r, col="net"):
    k = r["ok"] & (r["ev"] >= 0); n = int(r["ev"].max()) + 1 if k.any() else 0; s = np.bincount(r["ev"][k], r[col][k], n); c = np.bincount(r["ev"][k], minlength=n); return s, c

def placebo(p, spec, r, block, draws=4000, seed=11):
    P = [path(p, spec, k) for k in SHIFTS]; k0 = r["ok"]; m = np.array([x["net"][k0].mean() for x in P]); avg = np.mean([x["net"] for x in P], 0); d = (r["net"] - avg)[k0]; b = K.boot_mean(d, block)
    s0, c0 = events(r); E = np.stack([np.r_[events(x)[0], np.zeros(max(0, s0.size - events(x)[0].size))][:s0.size] for x in P], 1); use = c0 > 0
    rng = np.random.default_rng(seed); E = E[use]; act = s0[use].mean(); z = np.array([E[np.arange(E.shape[0]), rng.integers(0, E.shape[1], E.shape[0])].mean() for _ in range(draws)])
    return {"placebo_mean_per_event": float(E.mean()), "each_shift_per_event": {str(k): float(v) for k, v in zip(SHIFTS, E.mean(0))}, "beats": int((m < r["net"][k0].mean()).sum()), "of": len(SHIFTS), "p_random_shift_per_event": float((1 + (z >= act).sum()) / (1 + draws)), "excess_per_day": b["mean"], "excess_p": b["p"], "excess_ci": b["ci"]}

def extra(p, spec, r, block):
    s, c = events(r); v = s[c > 0]; k = r["ok"]; d = p["dates"][k]; b, f1, f2 = bench(p, spec, r); x = r["net"][k]; e = x - np.nan_to_num(b[k]); yr = d.astype("datetime64[Y]").astype(int) + 1970; h = d.size // 2; held = (r["w1"] != 0) | (r["w2"] != 0); hk = held[k]
    sub = lambda m: [int((hk & m).sum()), float(x[m].mean()), float(e[m].mean()), float(x[m & hk].mean()) if (m & hk).any() else None]
    out = {"events": int(v.size), "per_event": float(v.mean()), "event_sd": float(v.std(ddof=1)), "event_t": float(v.mean() / v.std(ddof=1) * np.sqrt(v.size)), "event_win": float((v > 0).mean()), "event_top_removed": K.top_removed(v), "exposure_overnight": float(f1), "exposure_intraday": float(f2), "days_held": int(hk.sum()), "per_held_day": float(x[hk].mean()), "same_fund_per_day": float(np.nanmean(p[f"{spec['sym']}.cc"][k]) * 1e4),
           "columns": "days held, net per day, excess per day, net per held day", "first_half": sub(np.arange(d.size) < h), "second_half": sub(np.arange(d.size) >= h), "to_2001": sub(yr <= 2001), "2002_2011": sub((yr > 2001) & (yr <= 2011)), "2012_on": sub(yr >= 2012), "no_2008_2020": sub((yr != 2008) & (yr != 2020)), "years_net_positive": float(np.mean([x[yr == y].mean() > 0 for y in np.unique(yr)])), "years_excess_positive": float(np.mean([e[yr == y].mean() > 0 for y in np.unique(yr)])),
           "one_session_early": float(path(p, spec, -1)["net"][k].mean()), "one_session_late": float(path(p, spec, 1)["net"][k].mean()), "two_sessions_late": float(path(p, spec, 2)["net"][k].mean()), "placebo": placebo(p, spec, r, block)}
    if spec["rule"] == "rebal": out["always_long_same_days_same_size"] = float((np.abs(r["w1"]) * p[f"{spec['sym']}.cc"])[k].mean() * 1e4)
    return out

def profile(p, spec, lo=-10, hi=10):
    """Event time: mean close-to-close bp of the session at each offset from the anchor, times the event's sign for the rebalancing rule (minus the clipped signal, that is the direction in which the flow pushes)."""
    s = spec["sym"]; cc = p[f"{s}.cc"]; a, _ = rows_of(p); r = np.full(NS, np.nan); r[a] = cc * 1e4; A = C.LAST if spec["rule"] in ("tom", "rebal") else XR; w = np.ones(A.size)
    if spec["rule"] == "rebal": w = -np.clip(signal(p, spec) / spec["scale"], -1, 1)
    out = {}
    for o in range(lo, hi + 1):
        j = A + o; ok = (j >= 0) & (j < NS); v = np.full(A.size, np.nan); v[ok] = r[j[ok]] * w[ok]; v = v[np.isfinite(v)]; out[str(o)] = [round(float(v.mean()), 2), round(float(v.mean() / v.std(ddof=1) * np.sqrt(v.size)), 2)]
    return out

def top_events(p, spec, r, k=8):
    v, c = events(r); A = C.LAST if spec["rule"] in ("tom", "rebal") else XR if spec["rule"] in ("soq", "xweek") else HR; o = np.argsort(-v); f = lambda ix: [[str(C.SCHED[A[i]]), round(float(v[i]), 0)] for i in ix if c[i]]; return {"best": f(o[:k]), "worst": f(o[::-1][:k]), "share_of_total_from_best_10": float(v[o[:10]].sum() / v.sum())}

def evaluate(family, spec, p, kind, block, note="", more=None):
    r = path(p, spec); k = r["ok"]; b, _, _ = bench(p, spec, r); fn = lambda q, s: np.stack(weights(q, s)[:2], 1)
    a = K.audit_weights(fn, p, spec, n=400 if kind != "diagnostic" else 30, known=-1); x = extra(p, spec, r, block); held = (r["w1"] != 0) | (r["w2"] != 0); x.update(more or {})
    return K.evaluate_series(TEAM, family, spec, p["dates"][k], r["net"][k], b[k], gross=r["gross"][k], net2x=path(p, spec, 0, 2.0)["net"][k], net4x=path(p, spec, 0, 4.0)["net"][k], traded=held[k], kind=kind, bets=x["events"], audit_result=a, extra=x, note=note)

def lead(spec):
    """What the evaluator needs from a frozen rule: one dated net vector of the whole panel, the matched benchmark sized by the rule's own exposure inside the window being judged, and the replay audit."""
    p = panel(); r = path(p, spec); k = r["ok"]; lo, hi = K.window(); d = p["dates"]; j = k & (d >= np.datetime64(lo)) & (d <= np.datetime64(hi)); s = spec["sym"]; f1, f2 = r["w1"][j].mean(), r["w2"][j].mean()
    b = (f1 * p[f"{s}.cc"] if abs(f1 - f2) < 1e-12 else f1 * p[f"{s}.on"] + f2 * p[f"{s}.id"]) * 1e4; held = (r["w1"] != 0) | (r["w2"] != 0); ev = np.unique(r["ev"][j & held])
    a = K.audit_weights(lambda q, x: np.stack(weights(q, x)[:2], 1), p, spec, n=200, known=-1)
    return {"dates": d[k], "net": r["net"][k], "bench": b[k], "gross": r["gross"][k], "net2x": path(p, spec, 0, 2.0)["net"][k], "net4x": path(p, spec, 0, 4.0)["net"][k], "traded": held[k], "audit": a, "bets": int(ev.size), "ann": 252}
