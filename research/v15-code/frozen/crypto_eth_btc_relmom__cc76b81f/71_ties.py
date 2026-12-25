"""Why does the independent lead differ by 0.01 bp a day from the register? Compares WEIGHTS only, day by day."""
import sys, importlib.util; D = "@V15_WORK@/work/crypto-direction"; sys.path.insert(0, D)
import numpy as np, v15kit as K, cryptodir_lib as L
from cryptodir_specs import *
def mod(f, n): sp = importlib.util.spec_from_file_location(n, f"{D}/{f}"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
T, Z = mod("20_trend.py", "t"), mod("lead_crypto_trend_ensemble.py", "z")
d, w, r, pa = T.one("BTC", T0); o = Z.run(T0); lead = {}
for t in o["trades"]: lead[t["open"][:10]] = t["size"]
c = pa["c_early"]; n = 0
for i in np.flatnonzero(np.isfinite(w)):
    late = d[i] >= L.SPLICE; key = str(d[i] if late else d[i] + np.timedelta64(1, "D")); a = lead.get(key, 0.0)
    if abs(a - w[i]) > 1e-9:
        n += 1; q = (pa["c_late"] if late else c)[:i]; print(str(d[i]), "register", round(float(w[i]), 4), "lead", round(a, 4), "price", q[-1], "minus averages", [float(q[-1] - q[-k:].mean()) for k in T0["days"]]) if n <= 12 else None
print("days that differ:", n)
