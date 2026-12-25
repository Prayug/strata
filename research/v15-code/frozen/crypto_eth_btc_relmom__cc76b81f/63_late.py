"""The later part of development on its own, each with its own average exposure as benchmark (diagnostics)."""
import sys, json, importlib.util; D = "@V15_WORK@/work/crypto-direction"; sys.path.insert(0, D)
import numpy as np, v15kit as K, cryptodir_lib as L
from cryptodir_specs import *
def mod(f): sp = importlib.util.spec_from_file_location(f[3:-3], f"{D}/{f}"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
T, P = mod("20_trend.py"), mod("50_relmom.py"); V = RELMOM[7]
for f, s, n in ((P.run, V | {"start": "2018-01-01"}, "2018-2021 alone"), (P.run, V | {"start": "2019-01-01"}, "2019-2021 alone"), (T.run, T0 | {"start": "2018-07-01"}, "after the sample of Detzel et al., from memory mid 2018"), (T.run, TREND[1] | {"start": "2018-07-01"}, "after the sample of Detzel et al., from memory mid 2018")):
    m = f(s, "diagnostic", n)["metrics"]; e = m["extra"]; print(n, s.get("coin", "ETH/BTC"), s["start"], "| net", m["per_day"], "p", m["net"]["p"], "| excess", m["excess"], "se", m["exc"]["se"], "p", m["exc"]["p"], "| x4", m["x4"], "| sharpe", e["sharpe_net"], "hold", e["sharpe_hold"], "| volm", e["volmatched"], "| timing", e["timing"], "| cost40 exc", e["cost40_excess"], "| side", e.get("side"), "| legs", e.get("leg_gross_bp"), "| best days out", e.get("net_without_best_days_bp") or e.get("excess_without_best_days_bp"), flush=True)
