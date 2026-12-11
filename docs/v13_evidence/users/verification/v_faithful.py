"""For each assistant answer: every number in the text, looked up among the numeric values of the stored results it cites
(and the user's earlier results). Prints the numbers with no stored match, for manual review."""
import json, re, os, glob
from vlib import PR
conv = json.load(open("journal_parsed.json"))
def nums(o, out):
    if isinstance(o, dict):
        for v in o.values(): nums(v, out)
    elif isinstance(o, list):
        for v in o: nums(v, out)
    elif isinstance(o, bool): pass
    elif isinstance(o, (int, float)): out.add(float(o))
    elif isinstance(o, str):
        for m in re.findall(r"-?\d[\d,]*\.?\d*", o):
            try: out.add(float(m.replace(",", "")))
            except: pass
def load(rid):
    p = f"{PR}/{rid}.json"
    return json.load(open(p)) if os.path.exists(p) else None
seen = {}
for lab, r in conv:
    if not isinstance(r, dict) or "answer" not in r: continue
    user = lab.split(":")[0]
    ids = list(r.get("result_ids") or [])
    seen.setdefault(user, [])
    vals = set(); missing = []
    for rid in ids + seen[user]:
        d = load(rid)
        if d is None: missing.append(rid); continue
        nums(d, vals)
    seen[user] += ids
    # tool call outputs also count as "returned by the tools"
    tc = json.dumps(r.get("tool_calls", ""))
    nums(tc, vals)
    text = r["answer"]
    found = re.findall(r"(?<![\w.])-?\$?\d[\d,]*\.?\d*%?", text)
    un = []
    for f in found:
        s = f.replace("$", "").replace(",", "").rstrip("%")
        try: x = float(s)
        except: continue
        if x in (0, 1, 2, 3, 4, 5, 10, 20, 95, 100) or (1990 <= abs(x) <= 2030 and x == int(x)): continue
        dec = len(s.split(".")[1]) if "." in s else 0
        ok = any(round(abs(v), dec) == round(abs(x), dec) or round(abs(v) * 100, dec) == round(abs(x), dec) or round(abs(v) / 100, dec) == round(abs(x), dec) for v in vals)
        if not ok: un.append(f)
    print(f"== {lab}: ids {ids} missing_files {missing}\n   unmatched: {sorted(set(un))}")
