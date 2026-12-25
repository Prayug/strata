"""The coordinator's view of the register: intact chain, distinct rules and distinct trade records, every family with its own-family p, and the correction over all primary rules."""
import csv, hashlib, json, sys
import numpy as np
import v15kit as K

def chain(name):
    f = K.REG / name; prev = "0" * 16; n = 0
    for line in (f.read_bytes().splitlines() if f.exists() else []):
        if json.loads(line)["prev"] != prev: return n, False
        prev = hashlib.sha256(line).hexdigest()[:16]; n += 1
    return n, True

def trade_key(row):
    d, net, exc, tr = K.load_vec(row); i = np.flatnonzero(np.isfinite(net) & tr); return hashlib.sha256(d[i].astype(np.int64).tobytes() + np.round(net[i], 5).tobytes()).hexdigest()[:16] if i.size else None

def main(out=None, split="dev"):
    print("chain trials", chain("trials.jsonl"), "prereg", chain("prereg.jsonl")); T = [r for r in K.rows() if r["split"] == split]; P = {p["family"]: p for p in K.rows("prereg.jsonl")}
    ok = [r for r in T if r["status"] == "ok"]; real = [r for r in ok if r["kind"] != "diagnostic"]; keys = {}
    for r in real: keys.setdefault(trade_key(r), []).append(r)
    dup = [v for k, v in keys.items() if k and len({(x["family"], x["spec_hash"]) for x in v}) > 1]
    print(f"evaluations {len(T)} | ok {len(ok)} | failed {sum(r['status'] == 'failed' for r in T)} | refused for look-ahead {sum(r['status'] == 'refused_lookahead' for r in T)} | diagnostics {len(ok) - len(real)}")
    print(f"families registered {len(P)} | evaluated {len({r['family'] for r in real})} | distinct registered rules {len({(r['family'], r['spec_hash']) for r in real})} | distinct trade records {len([k for k in keys if k])} | same trades under two names {len(dup)}")
    tab = []
    for f in sorted({r["family"] for r in real}):
        ft = K.family_table(f, split); prim = next((x for x in ft if K.spec_hash(x["spec"]) == P[f]["hashes"][0]), None); best = ft[0]; q = prim or best
        tab.append({"family": f, "team": P[f]["team"], "asset": P[f]["asset"], "mechanism": P[f]["mechanism"][:160], "configs": len(ft), "primary_id": q["id"], "unit": next(r["unit"] for r in real if r["id"] == q["id"]), "primary_mean": q["per_day_traded"] if q["per_day_traded"] is not None else q["per_day"], "primary_days": q["days"], "primary_p": q["p"], "primary_p_excess": q["p_exc"], "primary_family_p": q["family_p"], "best_id": best["id"], "best_family_p": best["family_p"], "best_p_excess": best["p_exc"], "share_positive": round(float(np.mean([((x["per_day_traded"] if x["per_day_traded"] is not None else x["per_day"]) or 0) > 0 for x in ft])), 2)})
    if tab:
        worst = np.array([max(t["primary_p"] if t["primary_p"] is not None else 1, t["primary_p_excess"] if t["primary_p_excess"] is not None else 1) for t in tab]); q = K.bh(worst)
        for t, a, b in zip(tab, worst, q): t["joint_p"] = round(float(a), 4); t["programme_bh"] = round(float(b), 4)
        for t in sorted(tab, key=lambda z: z["joint_p"])[:40]: print(f"{t['family'][:44]:44s} n={t['configs']:2d} days={t['primary_days']!s:>5} mean={t['primary_mean']!s:>9} p={t['primary_p']!s:>7} pexc={t['primary_p_excess']!s:>7} fam={t['primary_family_p']!s:>6} bestfam={t['best_family_p']!s:>6} BH={t['programme_bh']}")
        if out:
            with open(out, "w", newline="") as fh: w = csv.DictWriter(fh, tab[0].keys()); w.writeheader(); w.writerows(sorted(tab, key=lambda z: z["joint_p"]))
    return tab

if __name__ == "__main__": main(sys.argv[1] if len(sys.argv) > 1 else None, sys.argv[2] if len(sys.argv) > 2 else "dev")
