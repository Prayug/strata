"""Every stored confirmed V12 study (library SNAPSHOT, read-only): the interval and p-value of its first measure recomputed
with scipy from its own stored counts and values. Prints only disagreements."""
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy import stats as st

D = Path(sys.argv[1])
n = bad = freq = stat = 0
for p in sorted((D / "plan_results").glob("*.json")):
    if p.name.endswith(".head.json"):
        continue
    r = json.loads(p.read_text())
    if r.get("kind") != "study" or r.get("status") != "confirmed":
        continue
    n += 1
    f = (r.get("figures") or {}).get("measure") or {}
    raw = ((r.get("_raw") or {}).get("first") or {}).get("measure") or {}
    if f.get("type") == "frequency" and f.get("n"):
        freq += 1
        k, nn = f["k"], f["n"]
        if "hits" in raw and (len(raw["hits"]) != k or len(raw["hits"]) + len(raw["misses"]) != nn):
            bad += 1
            print(f"  {p.stem}: k/n {k}/{nn} against the stored lists {len(raw['hits'])}/{len(raw['hits']) + len(raw['misses'])}")
        ci = st.binomtest(k, nn).proportion_ci(0.95, method="wilson")
        if f.get("interval_95") and not np.allclose(f["interval_95"], [round(100 * ci.low, 2), round(100 * ci.high, 2)], atol=0.011):
            bad += 1
            print(f"  {p.stem}: interval {f['interval_95']} against Wilson {[100 * ci.low, 100 * ci.high]}")
        a = f.get("against_other_sessions")
        if a:
            ok_, on_ = a["other_k"], a["other_n"]
            tab = [[k, nn - k], [ok_, on_ - ok_]]
            pc = st.chi2_contingency(tab, correction=False)[1] if min(sum(tab[0]), sum(tab[1])) and 0 < (k + ok_) < (nn + on_) else None
            if pc is not None and not math.isclose(a["p_value"], pc, rel_tol=1e-6, abs_tol=1e-12):
                bad += 1
                print(f"  {p.stem}: p {a['p_value']} against chi-square {pc}")
            b = f.get("baseline") or {}
            if b and (b["k"] - k != ok_ or b["n"] - nn != on_):
                bad += 1
                print(f"  {p.stem}: other sessions are not the baseline less the selected")
    elif f.get("type") == "statistics" and f.get("n"):
        stat += 1
        v = np.array([x for _, x in raw.get("values") or []], float)
        if len(v) > 1 and f.get("mean_interval_95"):
            lo, hi = st.t.interval(0.95, len(v) - 1, loc=v.mean(), scale=st.sem(v))
            if not np.allclose(f["mean_interval_95"], [lo, hi], rtol=1e-8, atol=1e-9) or not math.isclose(f["mean"], v.mean(), rel_tol=1e-9, abs_tol=1e-9):
                bad += 1
                print(f"  {p.stem}: mean interval {f['mean_interval_95']} against {[lo, hi]}")
print(f"stored confirmed studies checked: {n} ({freq} frequencies, {stat} statistics); disagreements: {bad}")
