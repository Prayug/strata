"""Drawdowns, risk per unit, cost per year, the start-of-2022 convention rehearsed on development dates, and the first implementation's `traded` flag."""
import importlib.util, json, numpy as np
W = "@V15_WORK@"; ME = f"{W}/work/repl-P"
def load(name):
    sp = importlib.util.spec_from_file_location(name, f"{ME}/{name}.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
def dd(x): v = np.r_[1, np.cumprod(1 + x / 1e4)]; return round(float((1 - v / np.maximum.accumulate(v)).max()) * 100, 1)
def sh(x): return round(float(x.mean() / x.std(ddof=1) * 365 ** .5), 2)
out = {}
for k, name, i in (("B", "repl_crypto_rotation_defensive", "dev-8ab74cda4aedd05d-72561643"), ("A", "repl_crypto_rotation", "dev-388305def672858b-66b5f624")):
    m = load(name); r = m.run(f"{W}/dev"); n, b, e = r["net"], r["bench"], r["excess"]; y = r["dates"].astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970; f = np.load(f"{W}/registry/vec/{i}.npz")
    o = {"their traded flag true on": [int(f["traded"].sum()), len(n)], "their rows with net exactly 0": int((f["net"] == 0).sum()), "max drawdown % rule / benchmark": [dd(n), dd(b)], "same 2018-2021": [dd(n[y >= 2018]), dd(b[y >= 2018])],
         "yearly Sharpe rule / benchmark, all": [sh(n), sh(b)], "2019-2021": [sh(n[y >= 2019]), sh(b[y >= 2019])], "trades a year": round(len(r["trades"]) / 6, 1), "cost % of the account a year at 40 bp": round(sum(t["cost_bp"] for t in r["trades"]) / 6 / 100, 1)}
    for c in (40.0, 80.0):
        q = m.run(f"{W}/dev", cost_bp=c)["excess"]; o[f"excess mean by year at {c:g} bp"] = {int(a): round(float(q[y == a].mean()), 1) for a in np.unique(y)}
    # a fresh account every January against the account that runs since 2016: what the convention is worth in the excess, bp a day over the following years
    o["excess, fresh start less continued, to the end of 2021"] = {a: round(float(m.run(f"{W}/dev", start=f"{a}-01-01")["excess"].mean() - e[y >= a].mean()), 2) for a in (2017, 2018, 2019, 2020, 2021)}
    out[k] = o; print("=====", k); [print("  ", a, "|", v) for a, v in o.items()]
json.dump(out, open(f"{ME}/last_look.json", "w"), indent=1)
