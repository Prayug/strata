"""Family crypto_eth_btc_relmom: momentum of ETH against its beta to BTC over one to four weeks, beta-neutral. usage: 50_relmom.py [primary|variations|table]"""
import sys, json; sys.path.insert(0, "@V15_WORK@/work/crypto-direction")
import numpy as np, v15kit as K, cryptodir_lib as L
from cryptodir_specs import *
FAM, BLOCK = "crypto_eth_btc_relmom", 40


def pair_panel(delay_h=1, shift_h=0, venue="kraken"):
    de, ce, e0, e1 = L.kraken_daily("ETH", delay_h, shift_h, venue); db, cb, b0, b1 = L.kraken_daily("BTC", delay_h, shift_h, venue); d = de; f = lambda a: L._put(np.arange(min(db[0], de[0]), max(db[-1], de[-1]) + np.timedelta64(1, "D"), dtype="datetime64[D]"), db, a)[(d - min(db[0], de[0])).astype(int)]
    return {"dates": d, "dnum": d.astype(int), "cE": ce, "cB": f(cb), "rE": e1 / e0 - 1, "rB": f(b1 / b0 - 1)}


def state(p, spec):
    """Signal and hedge ratio known at the end of each row's day."""
    with np.errstate(all="ignore"):
        cE, cB = p["cE"], p["cB"]; a, b = np.log(cE / L.lag(cE)), np.log(cB / L.lag(cB)); n = spec["beta_days"]; beta = np.clip((L.sma(a * b, n) - L.sma(a, n) * L.sma(b, n)) / (L.sma(b * b, n) - L.sma(b, n) ** 2), 0.2, 3.0)
        bs = beta if spec["signal"] == "beta_adjusted" else 1.0; s = np.mean([np.sign(np.log(cE / L.lag(cE, k)) - bs * np.log(cB / L.lag(cB, k))) for k in spec["days"]], axis=0); h = beta if spec["neutral"] == "beta" else np.where(np.isfinite(beta), 1.0, np.nan)
        if spec["vol_target"]: v = L.roll_std((a - h * b) / (1 + h), 30) * np.sqrt(365); s = s * np.minimum(1, spec["vol_target"] / v)
    return s, h


def weights(p, spec):
    s, h = (L.lag(z) for z in state(p, spec))
    if spec["every"] == "Monday": m = (p["dnum"] + 3) % 7 == 0; s, h = L.hold(np.where(m, s, np.nan), p["dnum"]), L.hold(np.where(m, h, np.nan), p["dnum"])
    w = np.stack([s / (1 + h), -s * h / (1 + h)], 1)
    if spec.get("legs") == "ETH only": w[:, 1] = 0 * w[:, 1]
    if spec.get("legs") == "BTC only": w[:, 0] = 0 * w[:, 0]
    if spec.get("legs") == "own momentum of ETH": w = np.stack([own(p["cE"], p, spec), 0 * s], 1)
    if spec.get("legs") == "own momentum of BTC": w = np.stack([0 * s, own(p["cB"], p, spec)], 1)
    return w


def own(c, p, spec):
    """The simplest rival: each coin follows its own past returns over the same look-backs, long or short, scaled to the same volatility target."""
    with np.errstate(all="ignore"): s = np.mean([np.sign(np.log(c / L.lag(c, k))) for k in spec["days"]], axis=0); v = L.roll_std(np.log(c / L.lag(c)), 30) * np.sqrt(365); return L.lag(s * np.minimum(1, (spec["vol_target"] or 9.0) / v))


def run(spec, kind, note="", family=FAM):
    p = pair_panel(spec.get("delay_h", 1), spec.get("shift_h", 0), spec.get("venue", "kraken")); w = weights(p, spec); i = (p["dates"] >= max(L.SPLICE, np.datetime64(spec.get("start", "1970-01-01")))) & (np.isfinite(w).all(1).cumsum() > 0); d = p["dates"][i]; w = w[i]; R = np.stack([p["rE"], p["rB"]], 1)[i]; miss = ~np.isfinite(R).all(1) | ~np.isfinite(w).all(1); acc = {m: L.account(w, R, spec["cost_bp"] * m) for m in (1, 2, 4)}
    hh = L.lag(state(p, spec)[1])[i]
    with np.errstate(all="ignore"): h = np.where((np.abs(w[:, 0]) > 1e-12) & (np.abs(w[:, 1]) > 1e-12), -w[:, 1] / w[:, 0], hh)
    s = np.where(np.abs(w[:, 0]) > 1e-12, np.sign(w[:, 0]), -np.sign(w[:, 1])) * np.abs(w).sum(1); rp = (R[:, 0] - h * R[:, 1]) / (1 + h); k = L.in_window(d) & ~miss; net, gross, turn, _ = acc[1]; bench = s[k].mean() * rp
    ex = L.describe(d[k], net[k], s[k], rp[k], spec["cost_bp"], turn[k], BLOCK); ex["mean_beta"] = round(float(hh[k].mean()), 3); ex["corr_net_with_btc"] = round(float(np.corrcoef(net[k], R[k, 1])[0, 1]), 3); ex["corr_net_with_eth"] = round(float(np.corrcoef(net[k], R[k, 0])[0, 1]), 3); half = (d >= np.datetime64("2017-01-01")) & (d < np.datetime64("2017-07-01")); ex["without_first_half_2017_ann_net"] = L.ann(net[k & ~half]); sh = np.minimum(w[k], 0).sum(1); ex["average_short_notional"] = round(float(-sh.mean()), 4); ex["net_if_shorts_pay_10pct_a_year_bp"] = round(float(np.mean(net[k] + sh * .10 / 365)) * 1e4, 3); late = d[k] >= np.datetime64("2020-08-01"); q = K.boot_mean(net[k][late] * 1e4, BLOCK); ex["after_the_paper_2020-08_on"] = {"days": int(late.sum()), "mean_bp": round(q["mean"], 3), "p": q["p"]}
    xd = np.sort(net[k] * 1e4)[::-1]; ex["net_without_best_days_bp"] = {str(z): round(float(xd[z:].sum() / xd.size), 3) for z in (0, 1, 3, 5, int(.01 * xd.size), int(.05 * xd.size))}; ex["leg_gross_bp"] = {"ETH": round(float((w[k, 0] * R[k, 0]).mean()) * 1e4, 2), "BTC": round(float((w[k, 1] * R[k, 1]).mean()) * 1e4, 2)}; ex["side"] = {"long ETH": [int((s[k] > 0).sum()), round(float(gross[k][s[k] > 0].mean()) * 1e4, 2)], "short ETH": [int((s[k] < 0).sum()), round(float(gross[k][s[k] < 0].mean()) * 1e4, 2)]}
    q = K.boot_mean(gross[k] * 1e4, BLOCK); ex["gross"] = {"mean_bp": round(q["mean"], 3), "p": q["p"]}
    nan = lambda a: np.where(miss, np.nan, a) * 1e4; pa = {a: p[a] for a in ("cE", "cB", "dnum")}
    return K.evaluate_series(TEAM, family, spec, d, nan(net), bench * 1e4, gross=nan(gross), net2x=nan(acc[2][0]), net4x=nan(acc[4][0]), traded=np.abs(s) > 1e-9, kind=kind, bets=int((np.abs(np.diff(np.sign(s[k]))) > 0).sum()), audit_result=K.audit_weights(weights, pa, spec, n=40, known=-1, start=300, ahead=("dnum",)), extra=ex, ann=365, note=note)


def show(row):
    m = row["metrics"]; e = m["extra"]; print("\n###", row["kind"], json.dumps(row["spec"])); print("id", row["id"], "| days", m["days_total"], "| net bp/day", m["per_day"], "p", m["net"]["p"], "| gross", m["gross"], "| x2", m["x2"], "x4", m["x4"], "| bench", m["bench"], "| EXCESS", m["excess"], "ci", m["exc"]["ci"], "p", m["exc"]["p"], "| audit", m["audit"]["failed"], "of", m["audit"]["cuts"], "| sign changes", m["bets"]); print("  years", m["by_year"])
    print("  ", json.dumps({a: b for a, b in e.items() if not a.startswith(("bear", "crash", "fall", "without_all", "without_best"))}))


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "primary": show(run(RELMOM[0], "primary"))
    if what == "variations":
        for s in RELMOM[1:]: show(run(s, "variation"))
    if what == "table":
        for use in ("excess", "net"):
            print("\nfamily table on", use)
            for z in K.family_table(FAM, use=use): print(z["kind"], z["family_p"], "| p_net", z["p"], "p_exc", z["p_exc"], "| per_day", z["per_day"], "excess", z["excess"], "x2", z["x2"], json.dumps({a: b for a, b in z["spec"].items() if b != RELMOM[0][a]}))
