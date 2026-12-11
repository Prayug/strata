"""Stored V12 studies (library SNAPSHOT, read-only): which measure an outcome several sessions ahead (a `day` offset of 2 or
more somewhere in the plan) and carry a p-value or interval that treats sessions as independent?"""
import json
import sys
from pathlib import Path

D = Path(sys.argv[1])


def offsets(node, out):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "day" and isinstance(v, int):
                out.append(v)
            else:
                offsets(v, out)
    elif isinstance(node, list):
        for v in node:
            offsets(v, out)


n = 0
rows = []
for p in sorted((D / "plan_results").glob("*.json")):
    if p.name.endswith(".head.json"):
        continue
    try:
        r = json.loads(p.read_text())
    except Exception:  # noqa: BLE001
        continue
    if r.get("kind") != "study":
        continue
    n += 1
    offs = []
    offsets(r.get("plan") or {}, offs)
    f = (r.get("figures") or {})
    m = f.get("measure") or {}
    pv = (m.get("against_other_sessions") or {}).get("p_value")
    dv = (f.get("difference") or {}).get("p_value")
    span = max(offs) - min(min(offs), 0) if offs else 0
    if offs and max(abs(o) for o in offs) >= 2:
        rows.append((p.stem, r.get("status"), sorted(set(offs)), m.get("type"), m.get("n"), pv, dv, (r.get("question") or "")[:90]))
print(f"stored studies: {n}; with a day offset of 2 or more sessions in the plan: {len(rows)}")
for row in rows:
    print("  ", row)
