"""READ-ONLY over the registries the nine research teams wrote tonight (scratchpad/lab_run/*/registry): no evaluation is run.
Benjamini-Hochberg and the 'program-wide' trial count as each team's registry gives them, against the same over the whole program."""
import json, numpy as np
from pathlib import Path
from strata.lab.registry import Registry
from strata.lab import stats as LS, protocol as P
root = Path("<scratch>/lab_run")
allc, total = [], 0
for d in sorted(root.iterdir()):
    if not (d / "registry" / "registry.jsonl").exists():
        continue
    reg = Registry(d / "registry"); n = reg.count(); total += n
    bh = LS.validation_bh(reg)
    for c, v in bh.items():
        allc.append((d.name, c, v["p"], v["p_bh"], n))
ps = [a[2] for a in allc]
pooled = LS.benjamini_hochberg(ps)
print("registries:", len({a[0] for a in allc}), "| rows in all of them:", total, "| candidates:", len(allc), "| with a validation p:", sum(p is not None for p in ps))
print(f"{'team':26s} {'candidate':20s} {'raw p':>8s} {'p_bh team':>10s} {'p_bh program':>13s} {'count the finding calls program-wide':>38s}")
for (team, c, p, pb, n), pp in zip(allc, pooled):
    f = lambda x: "    None" if x is None else f"{x:8.4f}"
    flag = "  <-- below 0.05 within the team only" if pb is not None and pp is not None and pb < P.VALIDATION_P <= pp else ""
    print(f"{team:26s} {c:20s} {f(p)} {f(pb):>10s} {f(pp):>13s} {n:>20d} of {total}{flag}")
print("below", P.VALIDATION_P, "by team registry:", sum(1 for a in allc if a[3] is not None and a[3] < P.VALIDATION_P), "| over the whole program:", sum(1 for x in pooled if x is not None and x < P.VALIDATION_P))
