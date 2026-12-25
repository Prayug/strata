"""Family crypto_weekend_fade: fade a large weekend move from Sunday 23:00 UTC, matched with equally large midweek moves. usage: 40_weekend.py [primary|variations|table]"""
import sys, json; sys.path.insert(0, "@V15_WORK@/work/crypto-direction")
import numpy as np, v15kit as K, cryptodir_lib as L
from cryptodir_specs import *
FAM, BLOCK, SPAN = "crypto_weekend_fade", 14, 50     # the window is 50 hours long and ends at 23:00


def events(coin, spec, window, all_sizes=False):
    """One row per window that ended at 23:00 UTC of a Sunday (or a Wednesday and a Thursday). Size threshold from earlier windows of the same kind only; entry at the first trade from 23:00."""
    g = L.grid(coin, 60); D = np.arange(g["day0"] + 3, g["day0"] + g["days"] - 3); wd = (D + 3) % 7; D = D[wd == 6] if window == "weekend" else D[(wd == 2) | (wd == 3)]
    end = L.slot(g, D, 23 * 60); a, b = L.at(g["last_close"], end - SPAN), L.at(g["last_close"], end); mv = np.log(b / a); n, lo = spec["sd_events"], spec["min_events"]; sd = np.array([np.std(mv[max(0, i - n):i], ddof=1) if i >= lo else np.nan for i in range(D.size)])
    cv = np.concatenate([[0.0], np.cumsum(g["volume"])]); vol = (cv[end] - cv[end - SPAN]) / SPAN; before = (cv[end - SPAN] - cv[np.maximum(end - SPAN - 118, 0)]) / 118; ratio = vol / np.where(before > 0, before, np.nan); med = np.array([np.nanmedian(ratio[max(0, i - n):i]) if i >= lo else np.nan for i in range(D.size)])
    e, x = L.at(g["next_open"], end), L.at(g["next_open"], end + spec["exit_h"]); side = -np.sign(mv); ok = np.isfinite(sd) & np.isfinite(e) & np.isfinite(x) & (L.DAY0 + D >= L.SPLICE) & (side != 0); big = np.abs(mv) > spec["thr_sd"] * sd
    if spec["thin_only"]: big &= ratio < med
    k = ok if all_sizes else ok & big; rel = x / e; c = spec["cost_bp"] / 1e4
    return {"D": D[k] + 1, "mv": mv[k], "side": side[k], "long": rel[k] - 1, "gross": (side * (rel - 1))[k], **{f"n{m}": (side * (rel - 1) - m * c * (1 + rel))[k] for m in (1, 2, 4)}, "sd": sd[k], "e": e[k], "x": x[k], "all_long": float(np.nanmean((rel - 1)[ok])), "windows": int(ok.sum())}


def vectors(coin, spec):
    """Dated vectors (booked on the day after the entry evening) and the matched control: for every trade the mean net result of fading the five midweek moves nearest in absolute size."""
    t = events(coin, spec, spec["window"]); c = events(coin, spec, "midweek" if spec["window"] == "weekend" else "weekend", all_sizes=True); kc = L.in_window(L.DAY0 + c["D"]); g = L.grid(coin, 60); d = np.arange(int(L.SPLICE.astype(int)), g["day0"] + g["days"]); near = [np.argsort(np.abs(np.abs(c["mv"][kc]) - abs(m)))[:5] for m in t["mv"]]
    b = np.array([c["n1"][kc][i].mean() for i in near]) if len(near) else np.zeros(0); f = lambda v: np.bincount(t["D"] - d[0], weights=v, minlength=d.size)[:d.size]; return L.DAY0 + d, {"net": f(t["n1"]), "gross": f(t["gross"]), "n2": f(t["n2"]), "n4": f(t["n4"]), "bench": f(b), "on": f(np.ones(b.size)) > 0}, t, (c["n1"][kc][np.unique(np.concatenate(near))] if near else np.zeros(0)), b


def run(spec, kind, note="", family=FAM):
    coins = ["BTC", "ETH"] if spec["coin"] == "BTC+ETH" else [spec["coin"]]; P = [vectors(c, spec) for c in coins]; d = P[-1][0]; f = lambda q: np.mean([p[1][q][np.isin(p[0], d)] for p in P], 0); tr = np.max([p[1]["on"][np.isin(p[0], d)] for p in P], 0); extra = {}
    for c, (_, v, t, ctrl, b) in zip(coins, P):
        k = L.in_window(L.DAY0 + t["D"]); n = t["n1"][k]; se = n.std(ddof=1) / np.sqrt(n.size); yr = (L.DAY0 + t["D"]).astype("datetime64[Y]").astype(int) + 1970; q = lambda a: round(float(a) * 1e4, 1)
        extra[c] = {"windows": t["windows"], "trades": int(n.size), "median_move_bp": q(np.median(np.abs(t["mv"][k]))), "gross_bp": q(t["gross"][k].mean()), "net_bp": q(n.mean()), "se_bp": q(se), "t_net": round(float(n.mean() / se), 2), "smallest_effect_seen_with_80pct_power_bp": q(2.49 * se), "win": round(float((n > 0).mean()), 3), "after_falls_long": [int((t["side"][k] > 0).sum()), q(n[t["side"][k] > 0].mean())], "after_rises_short": [int((t["side"][k] < 0).sum()), q(n[t["side"][k] < 0].mean())], "always_long_same_hours_bp": q(t["all_long"]),
                    "matched_control_net_bp": q(b[k].mean()), "against_control": L.two_sample(n, ctrl), "correlation_move_next": round(float(np.corrcoef(t["mv"][k], t["long"][k])[0, 1]), 3), "by_year": {str(y): [int((yr[k] == y).sum()), q(n[yr[k] == y].mean())] for y in np.unique(yr[k])}}
    return K.evaluate_series(TEAM, family, spec, d, f("net") * 1e4, f("bench") * 1e4, gross=f("gross") * 1e4, net2x=f("n2") * 1e4, net4x=f("n4") * 1e4, traded=tr, kind=kind, bets=int(tr.sum()), audit_result=audit(spec, coins), extra=extra, ann=365, note=note)


def audit(spec, coins, n=30, seed=5):
    """Replay on changed history: every price from the hour of the decision on is replaced by noise; the side (or no trade) decided at that hour must not move."""
    rng = np.random.default_rng(seed); bad = cuts = 0
    for c in coins:
        g0 = dict(L.grid(c, 60)); base = events(c, spec, spec["window"]); pick = rng.choice(np.arange(base["D"].size), size=min(n, base["D"].size), replace=False)
        for i in pick:
            h = int(L.slot(g0, base["D"][i] - 1, 23 * 60)); g = dict(g0); m = g["next_open"].size - h
            for q in ("next_open", "last_close"): a = g[q].copy(); s = h if q == "next_open" else h + 1; a[s:] = a[s:] * np.exp(rng.normal(0, .1, a[s:].size)); g[q] = a
            v = g["volume"].copy(); v[h:] = v[h:] * rng.random(v[h:].size) * 5; g["volume"] = v; L._C[(c, 60)] = g; z = events(c, spec, spec["window"]); L._C[(c, 60)] = g0; cuts += 1
            j = np.flatnonzero(z["D"] <= base["D"][i]); jb = np.flatnonzero(base["D"] <= base["D"][i])
            if j.size != jb.size or not np.array_equal(z["D"][j], base["D"][jb]) or not np.array_equal(z["side"][j], base["side"][jb]): bad += 1
    return {"cuts": cuts, "failed": bad, "passed": bad == 0, "note": "prices from the decision hour on replaced"}


def show(row):
    m = row["metrics"]; print("\n###", row["kind"], json.dumps(row["spec"])); print("id", row["id"], "| trades", m["days"], "| net bp/day", m["per_day"], "p", m["net"]["p"], "| gross", m["gross"], "| x2", m["x2"], "x4", m["x4"], "| bench", m["bench"], "| EXCESS", m["excess"], "ci", m["exc"]["ci"], "p", m["exc"]["p"], "| audit", m["audit"]["failed"], "of", m["audit"]["cuts"]); [print("  ", a, json.dumps(b)) for a, b in m["extra"].items()]


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "primary": show(run(WEEKEND[0], "primary"))
    if what == "variations":
        for s in WEEKEND[1:]: show(run(s, "variation"))
    if what == "table":
        for use in ("excess", "net"):
            print("\nfamily table on", use)
            for z in K.family_table(FAM, use=use): print(z["kind"], z["family_p"], "| p_net", z["p"], "p_exc", z["p_exc"], "| per_day", z["per_day"], "excess", z["excess"], "x2", z["x2"], json.dumps({a: b for a, b in z["spec"].items() if b != WEEKEND[0][a]}))
