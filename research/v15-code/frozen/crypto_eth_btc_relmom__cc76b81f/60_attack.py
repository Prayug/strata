"""Attack on the two families that passed: every look is stored as a diagnostic. usage: 60_attack.py trend|relmom"""
import sys, json, importlib.util; D = "@V15_WORK@/work/crypto-direction"; sys.path.insert(0, D)
import numpy as np, v15kit as K, cryptodir_lib as L
from cryptodir_specs import *
def mod(f): sp = importlib.util.spec_from_file_location(f[3:-3], f"{D}/{f}"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
def line(row, base):
    m = row["metrics"]; e = m["extra"]; ch = {a: b for a, b in row["spec"].items() if base.get(a, "-") != b}; g = lambda n, q="excess_ann": (e.get(n) or {}).get(q)
    print(row["id"][-8:], json.dumps(ch), "| net", round(m["per_day"], 2), "p", m["net"]["p"], "| exc", round(m["excess"], 2), "p", m["exc"]["p"], "| x4", round(m["x4"], 2), "| sharpe", e["sharpe_net"], "| volm p", e["volmatched"]["p"], "| timing p", e["timing"]["p"], "| 14-17", g("2014-2017"), "18-21", g("2018-2021"), "p", g("2018-2021", "p_excess"), "19-21", g("2019-2021"), "p", g("2019-2021", "p_excess"), "| cost40 exc p", e["cost40_excess"]["p"], "| audit", m["audit"]["failed"], flush=True); return row
if sys.argv[1] == "trend":
    T = mod("20_trend.py"); A = {**T0, "start": "2016-01-01"}; E = {**T0, "coin": "ETH"}
    todo = [T0 | {"signal": "always"}, E | {"signal": "always"}, T0 | {"bench": "volatility target alone, same average exposure"}, E | {"bench": "volatility target alone, same average exposure"}, A, *[A | {"delay_h": h} for h in (2, 3, 7, 25, 49)], *[A | {"shift_h": h} for h in (6, 12, 18)], T0 | {"early": "open"}, T0 | {"venue": "binance", "start": "2017-11-26"}, T0 | {"start": "2017-11-26"}, E | {"venue": "binance", "start": "2017-11-26"}, E | {"start": "2017-11-26"},
            *[T0 | {"vol_target": v} for v in (.2, .6)], *[T0 | {"vol_days": v} for v in (20, 60)], T0 | {"days": [20, 50, 100, 200]}, T0 | {"days": [100]}, T0 | {"days": [5]}, *[E | {"delay_h": h} for h in (2, 3, 25)], *[E | {"shift_h": h} for h in (6, 12, 18)]]
    for s in todo:
        r = line(T.run(s, "diagnostic", "attack"), T0)
        if s in todo[:4] or s == A: print("    ", json.dumps({a: r["metrics"]["extra"][a] for a in ("mean_exposure", "volmatched", "excess_without_best_days_bp", "excess_by_half", "without_best_bear", "without_all_bears", "timing")}))
if sys.argv[1] == "relmom":
    T = mod("50_relmom.py"); V = RELMOM[7]
    todo = [V | {"note": "again with more detail"}, R0 | {"note": "again with more detail"}, *[V | {"delay_h": h} for h in (2, 3, 7, 25, 49)], *[V | {"shift_h": h} for h in (6, 12, 18)], V | {"venue": "binance", "start": "2017-11-26"}, V | {"start": "2017-11-26"}, *[V | {"legs": g} for g in ("ETH only", "BTC only", "own momentum of ETH", "own momentum of BTC")], *[V | {"beta_days": n} for n in (30, 120)],
            *[V | {"days": z} for z in ([7], [14], [28], [3], [42, 56], [84])], V | {"signal": "ratio"}, V | {"signal": "ratio", "neutral": "dollar"}, V | {"every": "Monday"}, V | {"vol_target": .10}, V | {"vol_target": .30}]
    for s in todo:
        r = line(T.run(s, "diagnostic", "attack"), V)
        if "note" in s or "legs" in s: print("    ", json.dumps({a: r["metrics"]["extra"].get(a) for a in ("leg_gross_bp", "side", "average_short_notional", "net_if_shorts_pay_10pct_a_year_bp", "after_the_paper_2020-08_on", "net_without_best_days_bp", "corr_net_with_btc", "corr_net_with_eth", "turnover_per_day", "mean_exposure")}), r["metrics"]["top_days"])
