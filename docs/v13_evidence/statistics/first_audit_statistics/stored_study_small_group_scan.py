"""Stored confirmed V12 studies (library SNAPSHOT, read-only) whose page gives the chance sentence for the gap to the other
sessions: the size of the qualifying group, the stored pooled-z p-value, Fisher's exact p, and whether the words differ."""
import json
import sys
from pathlib import Path

from scipy import stats as st

from strata.plan.insight import times_in_100, study

D = Path(sys.argv[1])
shown = small = words = 0
for p in sorted((D / "plan_results").glob("*.json")):
    if p.name.endswith(".head.json"):
        continue
    r = json.loads(p.read_text())
    if r.get("kind") != "study" or r.get("status") != "confirmed":
        continue
    f = (r.get("figures") or {}).get("measure") or {}
    a = f.get("against_other_sessions")
    said = next((x for x in study(r)["findings"] if x["id"] == "baseline" and "by chance" in x["text"]), None)
    if not a or not said:
        continue
    shown += 1
    k, n = f["k"], f["n"]
    exact = st.fisher_exact([[k, n - k], [a["other_k"], a["other_n"] - a["other_k"]]]).pvalue
    diff = times_in_100(a["p_value"]) != times_in_100(exact)
    small += n < 30
    words += diff
    if n < 100 or diff:
        print(f"  {p.stem}: {k} of {n} qualifying sessions; stored p {a['p_value']:.3g} ({times_in_100(a['p_value'])}); Fisher exact {exact:.3g} ({times_in_100(exact)})"
              + ("  <- fewer than 30 sessions" if n < 30 else ""))
print(f"stored studies whose page gives the chance sentence: {shown}; with fewer than 30 qualifying sessions: {small}; where the exact test would word it differently: {words}")
