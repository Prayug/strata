"""Shared by this desk's lead files: turns a frozen spec into the dated series the evaluator wants. No date of any split appears here; the evaluated window comes from the kit."""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, v15kit as K, cr
def series(spec):
    panel, pack = K.load_daily(), K.load_intraday(); d = panel["dates"]; lo, hi = (np.datetime64(x) for x in K.window()); k = (d >= max(lo, pack.dates[0])) & (d <= min(hi, pack.dates[-1])); first = int(np.flatnonzero(k)[0])
    Z, share = cr.run_positions(panel, spec, pack); Z = Z.copy(); Z[:first] = 0; on, cc, px = cr.returns(panel, spec, pack); a = [x[k] for x in (Z, share, on, cc)]; g, n, N, D = cr.pnl(*a)
    lost = ((N != 0) & ~np.isfinite(a[2])).any(1) | ((D != 0) & ~np.isfinite(a[3])).any(1); held = (np.abs(N) + np.abs(D)).sum(1) > 0; ep = int((held[1:] & ~held[:-1]).sum() + held[0])
    dk, c, short = d[k], px[k], pack.nm[np.searchsorted(pack.dates, d[k])] < K.M; when = lambda t: "13:00" if short[t] else "16:00"; tr = []
    for j, f in enumerate(cr.F):
        on_ = a[0][:, j] != 0; t = 0
        while t < on_.size - 1:
            if on_[t]:
                u = t + 1
                while u < on_.size - 1 and on_[u]: u += 1
                w = float(a[1][t, j]); cost = K.COST[f] * w * (1 if on_[u] else 2); tr.append({"open": f"{dk[t]} {when(t)}", "close": f"{dk[u]} {when(u)}" + (" (still open)" if on_[u] else ""), "instrument": f, "side": "long", "size": round(w, 4), "entry": float(c[t, j]), "exit": float(c[u, j]), "cost_bp_of_capital": round(cost, 4), "net_bp_of_capital": round(float(w * np.nansum(a[3][t + 1:u + 1, j]) * 1e4 - cost), 4)}); t = u
            else: t += 1
    return {"dates": dk, "net": np.where(lost, np.nan, n), "bench": cr.bench(*a, np.zeros(n.size, int)), "gross": g, "net2x": cr.pnl(*a, mult=2.)[1], "net4x": cr.pnl(*a, mult=4.)[1], "traded": held, "trades": sorted(tr, key=lambda z: z["open"]), "ann": 252, "bets": ep, "audit": cr.audit_minute(pack, panel, spec)}
def show(family, spec):
    o = series(spec); reg = [r for r in K.rows("prereg.jsonl") if r["family"] == family][0]; assert K.spec_hash(spec) in reg["hashes"], "not a registered rule"
    e = o["net"] - o["bench"]; n, x = K.boot_mean(o["net"], reg["block"]), K.boot_mean(e, reg["block"]); print(f"{family} {o['dates'][0]} to {o['dates'][-1]}: {len(o['dates'])} days, {int(o['traded'].sum())} held, {o['bets']} episodes, {len(o['trades'])} fund trades; net {n['mean']:.5f} bp a day (p {n['p']:.5f}), excess {x['mean']:.5f} (p {x['p']:.5f}), 2x {np.nanmean(o['net2x']):.5f}, 4x {np.nanmean(o['net4x']):.5f}, audit {o['audit']['failed']}/{o['audit']['cuts']}; trades add up to the series within {abs(sum(t['net_bp_of_capital'] for t in o['trades']) - np.nansum(o['net'])):.3f} bp"); return o
