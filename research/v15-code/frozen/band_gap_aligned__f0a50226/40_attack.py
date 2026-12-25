"""After the look: a second implementation written with plain loops, finer p-values, the simplest rival explanation, the same split on the S&P, overlap with the older rules, the best trades. Everything here was decided AFTER the result was known: diagnostics only."""
import os, sys, json, math; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from measure import *
X = cash_pack(*NEW); F = K.load_intraday(("QQQ",)); el = X.eligible(); D = X.dates[el]; v = np.load(os.path.join(HERE, "new_years.npz")); ta, ra, va = daily(X, fn(X, PRIMARY)); assert np.array_equal(np.nan_to_num(va["net"], nan=-9e9), np.nan_to_num(v["aligned"], nan=-9e9)); rest = daily(X, fn(X, VARIATIONS[4]))[2]
# 1 second implementation: no numpy tricks, no kit simulator
def solo(pack, sym, gap_min=25.0):
    dl = K.load_daily((sym,)); do, dc = dl[f"{sym}.o"], dl[f"{sym}.c"]; row = {str(d): i for i, d in enumerate(dl["dates"])}; b = pack[sym]; O, H, L, C = (np.asarray(b.B[j], float) for j in range(4)); ok = pack.eligible(); out = {}; tr = []; last = float("nan")
    for s in range(pack.S):
        n = int(pack.nm[s]); bars = [m for m in range(n) if math.isfinite(C[s, m])]; pc = last / float(b.split[s]) - float(b.div[s]); i = row.get(str(pack.dates[s])); mv = [abs(dc[j] / do[j] - 1) for j in range(i - 20, i)] if i is not None and i >= 20 else []
        D20 = sum(mv) / 20 if len(mv) == 20 else float("nan"); atr = sum(tr[-14:]) / 14 if len(tr) >= 14 else float("nan"); op = next((float(O[s, m]) for m in range(5) if math.isfinite(O[s, m])), float("nan"))
        if bars and math.isfinite(pc) and math.isfinite(D20) and math.isfinite(atr) and ok[s]:
            for e in range(30, 361, 15):
                if e >= n: break
                seen = [m for m in bars if m < e]
                if not seen: continue
                p = float(C[s, seen[-1]]); w = math.sqrt(e / 390); hi = pc if not op > pc else op; lo = pc if not op < pc else op; g = 1 if p > hi * (1 + D20 * w) else -1 if p < lo * (1 - D20 * w) else 0
                if g == 0: continue
                if not (op / pc - 1) * 1e4 * g >= gap_min - 1e-9: break
                m = next((m for m in range(e, min(n, e + 6)) if math.isfinite(O[s, m])), None)
                if m is None: break
                p0 = float(O[s, m]); stop = p0 - g * .15 * atr / p * p0; px = None; cost = 0
                for t in range(m, n):
                    if not math.isfinite(O[s, t]): continue
                    if (O[s, t] - stop) * g <= 0: px, cost = float(O[s, t]), .5; break
                    if (g > 0 and L[s, t] <= stop) or (g < 0 and H[s, t] >= stop): px, cost = stop, .5; break
                if px is None and bars[-1] >= n - 6: px = float(C[s, bars[-1]])
                if px is not None: out[str(pack.dates[s])] = (e, g, g * (px / p0 - 1) * 1e4 - .5 - .5 * px / p0 - cost * px / p0)
                break
        if bars: h_, l_ = max(float(H[s, m]) for m in bars), min(float(L[s, m]) for m in bars); tr.append((max(h_, pc) if math.isfinite(pc) else h_) - (min(l_, pc) if math.isfinite(pc) else l_)); last = float(C[s, bars[-1]])
        else: tr.append(0.0 if math.isfinite(pc) else float("nan")); last = float("nan")
    return out
same = {}
for nm_, pk in (("proxy 2011-2015", X), ("QQQ 2016-2021", F)):
    t, r, vv = daily(pk, fn(pk, PRIMARY)); a = solo(pk, "QQQ"); b = {str(pk.dates[s]): (int(e), int(g), float(z)) for s, e, g, z in zip(t["s"], t["e"], t["side"], r["net"]) if np.isfinite(z)}; c = sorted(set(a) & set(b)); same[nm_] = {"second implementation": len(a), "kit": len(b), "same day, minute and side": sum(a[k][:2] == b[k][:2] for k in c), "largest difference bp": max(abs(a[k][2] - b[k][2]) for k in c), "mean, second implementation": float(np.mean([z[2] for z in a.values()])), "mean, kit": float(np.mean([z[2] for z in b.values()]))}
# 2 finer p-values (50,000 draws)
p = lambda x, b=5: {k: K.boot_mean(x, b, 50000)[k] for k in ("mean", "ci", "p")}; w = va["net"][np.isfinite(va["net"])]; fine = {"net, blocks of 5": p(va["net"]), "net, blocks of 20": p(va["net"], 20), "excess, blocks of 5": p(va["exc"]), "difference aligned less rest": diff_boot(va["net"], rest["net"], 5, 50000), "t of the mean per trade": float(w.mean() / w.std(ddof=1) * np.sqrt(w.size)), "gross that costs may take, bp a side": float(np.nanmean(va["gross"]) / 2)}
# 3 the simplest rival: distance from the previous close only, the open plays no part
def fromclose(pack, q):
    """First 15-minute check from 10:00 at which the price is at least gap_min bp + the band's width away from the previous close: go with it, same stop, out at the close. The opening price is not used."""
    x = inputs(pack, q["sym"]); px = pack[q["sym"]].px(); done = np.zeros(pack.S, bool); S, E, G = [], [], []
    for e in range(q["first"], q["last"] + 1, q["step"]):
        mv = px[:, e - 1] / x["pc"] - 1; lim = q["gap_min"] / 1e4 + x["move20"] * np.sqrt(e / 390); k = np.flatnonzero(lt(lim, np.abs(mv)) & ~done & (pack.nm > e) & np.isfinite(x["atr14"])); done[k] = True; S.append(k); E.append(np.full(k.size, e)); G.append(np.sign(mv[k]).astype(int))
    s, e, g = map(np.concatenate, (S, E, G)); o = np.argsort(s); s, e, g = s[o], e[o], g[o]; return K.trades(s, e, g, sym=q["sym"], stop=q["stop_atr"] * x["atr14"][s] / px[s, e - 1])
FC = {"rule": "distance from the previous close, open ignored", **{k: PRIMARY[k] for k in ("sym", "first", "last", "step", "stop_atr", "gap_min", "window", "data", "cost")}}; OLDLAB = {"window": ["2016-01-04", "2021-12-31"], "data": "QQQ one-minute, known years"}; rival = {}; rows = {}
def ev(name, q, f, pk): r = K.evaluate(TEAM, FAMILY, q, f, pk, kind="diagnostic", full=False, note="after the look: " + name); rows[name] = r["id"]; print(line(name, r["metrics"]), r["id"], flush=True); return r["metrics"]
for era, pk, l in (("new years", X, {}), ("known years", F, OLDLAB)):
    ev("distance from close, " + era, {**FC, **l}, fromclose, pk); q = daily(pk, fromclose(pk, FC)); a = daily(pk, fn(pk, PRIMARY)); fc, an = q[2]["net"], a[2]["net"]; e2 = pk.eligible(); x = inputs(pk, "QQQ"); sd = np.zeros(pk.S); sd[q[0]["s"]] = q[0]["side"]; al = (x["gap"] * sd)[e2]; on = np.isfinite(an)
    rival[era] = {"all its trades": cell(fc), "on sessions where the aligned break also trades": cell(fc[on]), "aligned break on those sessions": cell(an[on & np.isfinite(fc)]), "other sessions, gap of 25+ bp the same way (price has not left the opening area)": cell(fc[~on & (al >= 25)]), "other sessions, gap below 25 bp or against (moved after the open)": cell(fc[~on & (al < 25)]), "aligned less this rule, per session": paired(an, fc), "aligned less this rule, per trade": diff_boot(an, fc)}
# 4 the same split on the S&P
sp = {}; SX = cash_pack(*NEW, name="SPY", src="ES"); SF = K.load_intraday(("SPY",))
for era, pk, l in (("new years", SX, {"sym": "SPY", "data": "index proxy SPXUSD, cash session"}), ("known years", SF, {"sym": "SPY", **OLDLAB, "data": "SPY one-minute, known years"})):
    for k in ("aligned", "rest"): ev(f"S&P {k}, {era}", {**PRIMARY, **l, "keep": k}, fn, pk)
    a, b = (daily(pk, fn(pk, {**PRIMARY, "sym": "SPY", "keep": k}))[2] for k in ("aligned", "rest")); sp[era] = {"aligned": cell(a["net"]), "rest": cell(b["net"]), "difference": diff_boot(a["net"], b["net"])}
# 5 overlap with the older rules of these years, and the best and worst trades
ov = {}; R = [r for r in K.rows() if r["kind"] == "primary" and r["status"] == "ok" and r["family"] in ("fy_band", "fy_gaporb", "fy_gapfade", "fy_candle", "fy_pdbreak", "fy_morning", "fy_pool")]
for r in R:
    dd, n_, _, tr_ = K.load_vec(r); c, i, j = np.intersect1d(D, dd, return_indices=True); a, b = np.nan_to_num(va["net"])[i], np.nan_to_num(n_)[j]; both = np.isfinite(va["net"][i]) & tr_[j]; ov[r["family"]] = {"correlation of daily results": float(np.corrcoef(a, b)[0, 1]), "sessions with both": int(both.sum()), "aligned on sessions the other does not trade": cell(va["net"][i][~tr_[j]])}
o = np.argsort(np.nan_to_num(va["net"], nan=-1e9))[::-1][:20]; side = np.zeros(X.S); ent = np.zeros(X.S); side[ta["s"]], ent[ta["s"]] = ta["side"], ta["e"]; best = [[str(D[i]), int(side[el][i]), int(ent[el][i]), round(float(va["net"][i]), 1)] for i in o]; mon = D.astype("datetime64[M]"); bym = {str(m): float(np.nansum(va["net"][mon == m])) for m in np.unique(mon)}; q_ = sorted(bym.items(), key=lambda z: -z[1])
days = {"best 20 trades [date, side, minute, net]": best, "best 20 by year": {str(y): int(sum(b[0][:4] == str(y) for b in best)) for y in range(2011, 2016)}, "best months": q_[:5], "worst months": q_[-5:], "months positive": float(np.mean([z > 0 for z in bym.values()])), "months": len(bym), "without the best 3 months": float((np.nansum(va["net"]) - sum(z for _, z in q_[:3])) / (w.size - sum(int(np.isfinite(va["net"][mon == np.datetime64(m)]).sum()) for m, _ in q_[:3])))}
tab = {"second implementation": same, "finer p-values": fine, "rival: distance from the previous close": rival, "the same split on the S&P": sp, "overlap with older rules": ov, "best days": days}; r = store("attack after the look", X, va["net"], va["exc"], tab); rows["table"] = r["id"]
json.dump({"ids": rows, "tables": r["metrics"]["extra"]}, open(os.path.join(HERE, "attack.json"), "w"), indent=1); print(r["id"])
for n, t in r["metrics"]["extra"].items(): print("\n==", n); [print("   ", a, "|", json.dumps(b)) for a, b in t.items()]
