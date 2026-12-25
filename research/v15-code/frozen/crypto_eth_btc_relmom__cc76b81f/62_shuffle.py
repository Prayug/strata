"""Shuffled-days test of the whole pipeline: the real daily returns (both coins of one day kept together) in random order. Any order that a trend or momentum rule could use is destroyed, fat tails, drift and the
link between the coins stay. If the machinery itself made money (rounding, costs, volatility scaling, hedge ratio), it would show here. Signal and fill both at the 01:00 price. Stored as diagnostics."""
import sys, importlib.util; D = "@V15_WORK@/work/crypto-direction"; sys.path.insert(0, D)
import numpy as np, v15kit as K, cryptodir_lib as L
from cryptodir_specs import *
def mod(f): sp = importlib.util.spec_from_file_location(f[3:-3], f"{D}/{f}"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
T, P = mod("20_trend.py"), mod("50_relmom.py"); V = RELMOM[7]; rng = np.random.default_rng(41); N = 1000
p = P.pair_panel(); ok = np.isfinite(p["rE"]) & np.isfinite(p["rB"]) & (p["dates"] >= np.datetime64("2015-09-20")); d = p["dates"][ok]; rE, rB = p["rE"][ok], p["rB"][ok]; n = d.size; warm = 103
path = lambda r: np.cumprod(np.concatenate([[1.0], 1 + r]))[:-1]                       # price at 01:00 of day t: product of all earlier days


def pair(a, b, spec):
    q = {"cE": np.concatenate([path(a)[1:], [np.prod(1 + a)]]), "cB": np.concatenate([path(b)[1:], [np.prod(1 + b)]]), "dnum": np.arange(n)}       # row t-1 of the panel holds the price at 01:00 of day t, which weights() reads for row t
    w = P.weights(q, spec)[warm:]; h = L.lag(P.state(q, spec)[1])[warm:]; R = np.stack([a, b], 1)[warm:]; net = L.account(w, R, 10)[0]; s = np.sign(w[:, 0]) * np.abs(w).sum(1); return net, net - s.mean() * (R[:, 0] - h * R[:, 1]) / (1 + h)


def trend(r, spec):
    q = {"c_late": np.concatenate([path(r)[1:], [np.prod(1 + r)]]), "c_early": np.full(n, np.nan), "era": np.ones(n, bool), "dnum": np.arange(n)}; w = L.trend_weights(q, spec)[warm:]; net = L.account(w, r[warm:], 10)[0]; return net, net - w.mean() * r[warm:]


for fam, spec, f in (("crypto_eth_btc_relmom", V, lambda i: pair(rE[i], rB[i], V)), ("crypto_eth_btc_relmom", R0, lambda i: pair(rE[i], rB[i], R0)), ("crypto_trend_ensemble", TREND[1], lambda i: trend(rE[i], TREND[1])), ("crypto_trend_ensemble", {**T0, "start": "2016-01-01"}, lambda i: trend(rB[i], T0))):
    net, ex = f(np.arange(n)); out = {}
    for block in (1, 3):
        z = []
        for _ in range(N): st = rng.permutation(np.arange(0, n, block)); i = (st[:, None] + np.arange(block)).ravel(); i = i[i < n]; a, e = f(i); z.append((a.mean(), e.mean()))
        z = np.array(z) * 1e4; out[f"blocks_of_{block}"] = {"shuffled_net_mean": round(float(z[:, 0].mean()), 3), "shuffled_excess_mean": round(float(z[:, 1].mean()), 3), "shuffled_excess_sd": round(float(z[:, 1].std()), 3), "p_net": round(float((1 + (z[:, 0] >= net.mean() * 1e4).sum()) / (N + 1)), 4), "p_excess": round(float((1 + (z[:, 1] >= ex.mean() * 1e4).sum()) / (N + 1)), 4)}
    row = K.evaluate_series(TEAM, fam, {**spec, "test": "shuffled days", "timing": "signal and fill at 01:00"}, d[warm:], net * 1e4, (net - ex) * 1e4, kind="diagnostic", audit_result={"passed": True, "note": "weights use prices up to the fill; the shuffle is the test"}, extra=out, ann=365, note="randomisation test on real daily returns"); m = row["metrics"]
    print(fam, spec.get("coin", spec.get("vol_target")), "| real order: net", m["per_day"], "excess", m["excess"], "|", out, flush=True)
