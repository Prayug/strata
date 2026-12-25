"""Family crypto_trend_ensemble: primary first, then the registered variations, then the family table. usage: 20_trend.py [primary|variations|table]"""
import sys, json; sys.path.insert(0, "@V15_WORK@/work/crypto-direction")
import numpy as np, v15kit as K, cryptodir_lib as L
from cryptodir_specs import *
FAM, BLOCK = "crypto_trend_ensemble", 60


def one(coin, spec):
    """Dated weights, returns and account of one coin."""
    p = L.panel(coin, spec["delay_h"], spec["early"], spec.get("shift_h", 0), spec.get("venue", "kraken")); p["dnum"] = p["dates"].astype(int); pa = {k: v for k, v in p.items() if k not in ("ret", "dates")}; w = L.trend_weights(pa, spec)
    return p["dates"], w, p["ret"], pa


def build(spec):
    if spec["coin"] != "BTC+ETH":
        d, w, r, pa = one(spec["coin"], spec); ok = np.isfinite(w) & (d >= np.datetime64(spec.get("start", "1970-01-01"))); i0 = int(np.argmax(ok)); d, w, r = d[i0:], w[i0:], r[i0:]; miss = ~np.isfinite(r)
        acc = {m: L.account(w, r, spec["cost_bp"] * m) for m in (1, 2, 4)}; net, gross, turn, bad = acc[1]; return {"d": d, "w": np.where(bad, 0, w), "r": np.where(bad, 0, r), "net": net, "gross": gross, "turn": turn, "miss": miss, "n2": acc[2][0], "n4": acc[4][0], "audit": [(pa, spec)]}
    a, b = build({**spec, "coin": "BTC"}), build({**spec, "coin": "ETH"}); d = b["d"]; k = np.isin(a["d"], d); f = lambda q: (a[q][k] + b[q]) / 2
    r = f("r"); w = np.where(np.abs(r) > 1e-12, f("w"), f("w")); return {"d": d, "w": w, "r": r, "net": f("net"), "gross": f("gross"), "turn": f("turn"), "miss": a["miss"][k] | b["miss"], "n2": f("n2"), "n4": f("n4"), "audit": a["audit"] + b["audit"], "legs": (a["w"][k], a["r"][k], b["w"], b["r"])}


def audit(o):
    rs = [K.audit_weights(lambda q, s: L.trend_weights(q, s), pa, s, n=40, known=-1, start=300, ahead=("era", "dnum")) for pa, s in o["audit"]]; return {"cuts": sum(x["cuts"] for x in rs), "failed": sum(x["failed"] for x in rs), "passed": all(x["passed"] for x in rs), "known": -1}


def run(spec, kind, note="", family=FAM):
    o = build(spec); k = L.in_window(o["d"]) & ~o["miss"]
    if "legs" in o: wa, ra, wb, rb = o["legs"]; bench = (wa[k].mean() * ra + wb[k].mean() * rb) / 2        # each coin at its own average exposure
    else: bench = o["w"][k].mean() * o["r"]
    if spec.get("bench") == "volatility target alone, same average exposure":
        q = one(spec["coin"], {**spec, "signal": "always"}); v = L._put(np.arange(q[0][0], q[0][-1] + np.timedelta64(1, "D"), dtype="datetime64[D]"), q[0], q[1])[(o["d"] - q[0][0]).astype(int)]; v = np.nan_to_num(v); bench = v * (o["w"][k].mean() / v[k].mean()) * o["r"]
    ex = L.describe(o["d"][k], o["net"][k], o["w"][k], o["r"][k], spec["cost_bp"], o["turn"][k], BLOCK); xd = np.sort((o["net"][k] - bench[k]) * 1e4)[::-1]; ex["excess_without_best_days_bp"] = {str(z): round(float(xd[z:].sum() / xd.size), 3) for z in (0, 1, 3, 5, int(.01 * xd.size), int(.05 * xd.size))}; ex["excess_by_half"] = [round(float(z.mean()) * 1e4, 3) for z in np.array_split(o["net"][k] - bench[k], 2)]; nan = lambda a: np.where(o["miss"], np.nan, a) * 1e4
    row = K.evaluate_series(TEAM, family, spec, o["d"], nan(o["net"]), bench * 1e4, gross=nan(o["gross"]), net2x=nan(o["n2"]), net4x=nan(o["n4"]), traded=np.abs(o["w"]) > 1e-9, kind=kind, bets=int((np.diff((np.abs(o["w"]) > 1e-9).astype(int)) == 1).sum()), audit_result=audit(o), extra=ex, ann=365, note=note)
    return row


def show(row):
    m = row["metrics"]; e = m["extra"]; print("\n###", row["kind"], json.dumps(row["spec"])); print("id", row["id"], "| days", m["days_total"], "| net bp/day", m["per_day"], "p", m["net"]["p"], "| gross", m["gross"], "| x2", m["x2"], "| x4 (40 bp)", m["x4"], "| bench", m["bench"], "| EXCESS", m["excess"], "ci", m["exc"]["ci"], "p", m["exc"]["p"], "| audit", m["audit"], "| spells", m["bets"])
    print("  sharpe", m["path"]["sharpe"], "hold", m["bench_path"]["sharpe"], "maxdd bp", m["path"]["maxdd"], "hold", m["bench_path"]["maxdd"], "| years net>0:", sum(v[1] > 0 for v in m["by_year"].values()), "exc>0:", sum(v[2] > 0 for v in m["by_year"].values()), "of", len(m["by_year"])); print("  by year [days, net, excess]", m["by_year"])
    for a in e: print("   ", a, json.dumps(e[a]))


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "primary": show(run(TREND[0], "primary", sys.argv[2] if len(sys.argv) > 2 else ""))
    if what == "variations":
        for s in TREND[1:]: show(run(s, "variation"))
    if what == "table":
        for use in ("excess", "net"):
            print("\nfamily table on", use)
            for z in K.family_table(FAM, use=use): print(z["kind"], z["family_p"], "| p_net", z["p"], "p_exc", z["p_exc"], "| per_day", z["per_day"], "excess", z["excess"], "x2", z["x2"], json.dumps({a: b for a, b in z["spec"].items() if b != TREND[0][a]}))
