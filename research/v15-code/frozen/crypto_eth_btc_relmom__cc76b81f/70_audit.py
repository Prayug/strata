"""Every weight rule of the desk through the kit's stricter audit of 16:20 (unknown rows replaced by another day's row). No performance is computed."""
import sys, importlib.util; D = "@V15_WORK@/work/crypto-direction"; sys.path.insert(0, D)
import v15kit as K, cryptodir_lib as L
from cryptodir_specs import *
def mod(f): sp = importlib.util.spec_from_file_location(f[3:-3], f"{D}/{f}"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
T, P = mod("20_trend.py"), mod("50_relmom.py")
for s in TREND:
    for c in (["BTC", "ETH"] if s["coin"] == "BTC+ETH" else [s["coin"]]): a = K.audit_weights(lambda q, z: L.trend_weights(q, z), T.one(c, s)[3], s, n=60, known=-1, start=300, ahead=("era", "dnum")); print("trend", c, {k: v for k, v in s.items() if v != T0[k]}, "failed", a["failed"], "of", a["cuts"], a["columns"])
p = P.pair_panel()
for s in RELMOM: a = K.audit_weights(P.weights, {k: p[k] for k in ("cE", "cB", "dnum")}, s, n=60, known=-1, start=300, ahead=("dnum",)); print("pair", {k: v for k, v in s.items() if v != R0[k]}, "failed", a["failed"], "of", a["cuts"], a["columns"])
