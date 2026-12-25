"""The two primary tests of the opening (PROTOCOL.md, addendum) and the joined unseen years. Reads only the stored daily records of the rules that were opened and the frozen slate: no prices here.
usage: opening.py primary slate.json val | opening.py joined slate.json"""
import hashlib, importlib.util, json, os, sys
from pathlib import Path
import numpy as np

W = Path(os.environ["V15_W"]); DRAWS = 10000
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()

def records(split):
    """{spec hash: record} of every rule opened on that split."""
    f = W / f"registry_{split}/trials.jsonl"; out = {}
    for r in [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []:
        z = np.load(W / f"registry_{split}/vec" / f"{r['id']}.npz"); out[r["spec_hash"]] = {**r, "dates": z["dates"].astype("datetime64[D]"), "net": z["net"], "exc": z["excess"], "traded": z["traded"]}
    return out

def draws_idx(K, T, block, seed):
    rng = np.random.default_rng(seed)
    for a in range(0, DRAWS, 500): yield K._idx(T, block, min(500, DRAWS - a), rng)

def gap_split(K, a, b, block=5, seed=41):
    """Mean net per trade of rule a less that of rule b, days resampled in blocks so that both keep their own calendar; one-sided p for a > b."""
    if a is None or b is None or a["status"] != "ok" or b["status"] != "ok": return {"p": 1.0, "why": "one of the two rules has no record"}
    if not np.array_equal(a["dates"], b["dates"]): return {"p": 1.0, "why": "the two records do not share their days"}
    if (a["traded"] & b["traded"]).any(): return {"p": 1.0, "why": "a day counted in both groups"}
    fa, fb = a["traded"], b["traded"]; A, B = np.where(fa, np.nan_to_num(a["net"]), 0), np.where(fb, np.nan_to_num(b["net"]), 0); est = A.sum() / fa.sum() - B.sum() / fb.sum(); m = []
    for ix in draws_idx(K, A.size, block, seed): m.append(A[ix].sum(1) / np.maximum(1, fa[ix].sum(1)) - B[ix].sum(1) / np.maximum(1, fb[ix].sum(1)))
    m = np.concatenate(m); yr = a["dates"].astype("datetime64[Y]").astype(int) + 1970
    return {"with_gap": float(A.sum() / fa.sum()), "trades_with": int(fa.sum()), "rest": float(B.sum() / fb.sum()), "trades_rest": int(fb.sum()), "difference": float(est), "ci95": [float(q) for q in np.quantile(m, [.025, .975])], "se": float(m.std(ddof=1)), "p": float((1 + np.sum(m - est >= est)) / (1 + m.size)),
            "by_year": {str(y): [float(A[yr == y].sum() / max(1, fa[yr == y].sum())), float(B[yr == y].sum() / max(1, fb[yr == y].sum()))] for y in np.unique(yr)}}

def basket(K, slate, rec, lo=None, hi=None):
    q = slate["primary"]["basket"]
    for f in ("code", "spec"):
        if sha(q[f]) != q[f + "_sha"]: raise SystemExit(f"the basket's {f} changed after the freeze")
    sp = importlib.util.spec_from_file_location("frozen_basket", q["code"]); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); spec = json.loads(Path(q["spec"]).read_text()); by = {x["id"]: x["id"].split("-")[1] for x in spec["members"]}
    miss = [i for i, h in by.items() if h not in rec or rec[h]["status"] != "ok"]; r = {i: (rec[h]["dates"], rec[h]["net"], rec[h]["exc"]) for i, h in by.items() if i not in miss}; o = m.combine(r, spec); d = np.asarray(o["dates"], "datetime64[D]"); k = np.ones(d.size, bool)
    if lo: k &= (d >= np.datetime64(lo)) & (d <= np.datetime64(hi))
    net, exc = np.nan_to_num(np.asarray(o["net"], float))[k], np.nan_to_num(np.asarray(o["excess"], float))[k]; d = d[k]; a, b = K.boot_mean(net, 20, DRAWS), K.boot_mean(exc, 20, DRAWS); yr = d.astype("datetime64[Y]").astype(int) + 1970; u = lambda x: float(x.mean() / x.std(ddof=1) * np.sqrt(252))
    return {"window": [str(d[0]), str(d[-1])], "days": int(d.size), "members": len(by), "missing_members": miss, "net": a, "excess": b, "sharpe_net": u(net), "sharpe_excess": u(exc), "p": 1.0 if miss else max(a["p"], b["p"]), "by_year": {str(y): [float(net[yr == y].sum() / 100), float(exc[yr == y].sum() / 100)] for y in np.unique(yr)}, "path": K.path_stats(net, 252)}, (d, net, exc, o.get("contributions"))

def primary(slate, split):
    import v15kit as K
    s = json.loads(Path(slate).read_text()); rec = records(split); q = s["primary"]; out = {}
    if "basket" in q: out["basket"], v = basket(K, s, rec); np.savez_compressed(W / f"registry_{split}/basket.npz", dates=v[0].astype(np.int64), net=v[1], excess=v[2])
    if "gap_split" in q: out["gap_split"] = gap_split(K, rec.get(q["gap_split"]["a"]), rec.get(q["gap_split"]["b"]))
    n = sorted(out, key=lambda k: out[k]["p"]); worst = 0.0
    for i, k in enumerate(n): worst = max(worst, min(1.0, out[k]["p"] * (len(n) - i))); out[k]["p_holm"] = worst; out[k]["passes"] = bool(worst < .05)
    (W / f"registry_{split}/primary.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))

def joined(slate):
    """Rules opened on both blocks: all unseen years as one record."""
    import v15kit as K
    v, f = records("val"), records("final"); out = {}
    for h in v:
        if h not in f or v[h]["status"] != "ok" or f[h]["status"] != "ok": continue
        net, exc = (np.concatenate([np.nan_to_num(v[h][c]), np.nan_to_num(f[h][c])]) for c in ("net", "exc")); reg = next(r for r in K.rows("prereg.jsonl") if r["family"] == v[h]["family"]) if K.rows("prereg.jsonl") else {"block": 20}; a, b = K.boot_mean(net, reg["block"], DRAWS), K.boot_mean(exc, reg["block"], DRAWS)
        out[f"{v[h]['family']}/{h}"] = {"days": int(net.size), "net": a, "excess": b, "p": max(a["p"], b["p"]), "final_net": float(np.nan_to_num(f[h]["net"]).mean()), "final_excess": float(np.nan_to_num(f[h]["exc"]).mean())}
    for q in json.loads(Path(slate).read_text())["rules"]: out.setdefault(f"{q['family']}/{K.spec_hash(q['spec'])}", {"days": 0, "net": {"mean": 0.0, "p": 1.0}, "excess": {"mean": 0.0, "p": 1.0}, "p": 1.0, "final_net": 0.0, "final_excess": 0.0})      # without a result on both blocks: p = 1
    if out:
        for (k, r), z in zip(out.items(), K.bh([r["p"] for r in out.values()])): r["p_bh"] = float(z); r["confirmed"] = bool(z < .05 and r["final_net"] > 0 and r["final_excess"] > 0)
    (W / "registry_final/joined.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))

if __name__ == "__main__":
    os.environ["V15_OFFICER"] = "1"; z = json.loads(Path(sys.argv[2]).read_text()); bad = [f for k, f in (("kit", "v15kit.py"), ("evaluator", "evaluator.py"), ("opening", "opening.py"), ("second", "second.py")) if z.get(k) != sha(Path(__file__).resolve().parent / f)]
    if bad: raise SystemExit(f"REFUSED: the test programs changed after the freeze: {bad}")
    if sys.argv[1] == "primary": os.environ.update(V15_SPLIT=sys.argv[3], V15_REG=str(W / f"registry_{sys.argv[3]}")); primary(sys.argv[2], sys.argv[3])
    else: os.environ.update(V15_SPLIT="final", V15_REG=str(W / "registry_final")); joined(sys.argv[2])
