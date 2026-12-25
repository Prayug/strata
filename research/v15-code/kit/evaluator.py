"""The only program that opens sealed years. It takes the frozen slate (slate.json: the lead files with their fingerprints), checks that nothing changed since the freeze, opens each rule once on
the split and stores the result in a separate register. A rule that was already opened is refused. usage: evaluator.py freeze slate.json lead1.py lead2.py ... [--primary primary.json] | evaluator.py open slate.json val|final (then opening.py)"""
import hashlib, importlib.util, json, os, subprocess, sys, traceback
import numpy as np
from datetime import datetime, timezone
from pathlib import Path

W = Path(os.environ["V15_W"])
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
def module(p):
    sp = importlib.util.spec_from_file_location("lead_" + hashlib.sha256(str(p).encode()).hexdigest()[:8], p); m = importlib.util.module_from_spec(sp); sys.path.insert(0, str(Path(p).parent)); sp.loader.exec_module(m); return m
now = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")

KIT = {"kit": "v15kit.py", "evaluator": "evaluator.py", "opening": "opening.py", "second": "second.py"}
def changed_kit(s): return [f for k, f in KIT.items() if s.get(k) != sha(Path(__file__).resolve().parent / f)]      # any of the test programs that is not the one of the freeze

def freeze(slate, files):
    if Path(slate).exists(): sys.exit("this slate is already frozen: a new rule needs new data, not a new slate")
    rows = []; first = {}
    if "--primary" in files:                                                     # {"basket": {"code": path, "spec": path}, "gap_split": {"a": spec hash, "b": spec hash}}
        i = files.index("--primary"); first = json.loads(Path(files[i + 1]).read_text()); files = files[:i] + files[i + 2:]
        if "basket" in first:
            keep = W / "frozen/basket"; keep.mkdir(parents=True, exist_ok=True)
            for f in ("code", "spec"): z = keep / Path(first["basket"][f]).name; z.write_bytes(Path(first["basket"][f]).read_bytes()); first["basket"][f] = str(z); first["basket"][f + "_sha"] = sha(z)
    for f in files:
        m = module(f); mark = hashlib.sha256("".join(f"{g.name}{sha(g)}" for g in sorted(Path(f).parent.glob("*.py"))).encode()).hexdigest()[:8]; keep = W / "frozen" / f"{m.FAMILY}__{mark}"; keep.mkdir(parents=True, exist_ok=True)     # the name carries every helper file, so a later freeze cannot overwrite an earlier copy
        for g in Path(f).parent.glob("*.py"): (keep / g.name).write_bytes(g.read_bytes())   # the rule with everything it imports from its own folder
        rows.append({"family": m.FAMILY, "kind": m.KIND, "spec": m.SPEC, "file": str(keep / Path(f).name), "sha": {g.name: sha(g) for g in sorted(keep.glob("*.py"))}, "says": (m.__doc__ or "").strip()[:900]})
    Path(slate).write_text(json.dumps({"frozen": now(), **{k: sha(Path(__file__).resolve().parent / f) for k, f in KIT.items()}, "primary": first, "rules": rows}, indent=1)); print("frozen", len(rows), "rules", sha(slate)[:16])

def pack_of(m, K):
    """The data an intraday rule trades on: its own pack(), else the 24-hour indexes when it names NQ or ES, else the one-minute bars of SPY, QQQ and IWM."""
    f = getattr(m, "pack", None) or getattr(m, "LOAD", None)
    return f() if callable(f) else K.load_24h(("NQ", "ES")) if str(m.SPEC.get("sym")) in ("NQ", "ES") else K.load_intraday()

def one(slate, split, i):
    """One rule, one look. Runs in a program of its own so that no rule can touch another's data, settings or helper files."""
    os.environ.update(V15_SPLIT=split, V15_OFFICER="1", V15_REG=str(W / f"registry_{split}")); import v15kit as K
    s = json.loads(Path(slate).read_text()); r = s["rules"][i]; h = K.spec_hash(r["spec"]); folder = Path(r["file"]).parent; bad = [g for g, z in r["sha"].items() if not (folder / g).exists() or sha(folder / g) != z]
    if changed_kit(s): return print(r["family"], h, "REFUSED: the test programs changed after the freeze", changed_kit(s))
    if bad: return print(r["family"], h, "REFUSED: changed after the freeze", bad)
    if any((x["family"], x["spec_hash"]) == (r["family"], h) for x in K.rows()): return print(r["family"], h, "REFUSED: already opened once")
    reg = next((x for x in [json.loads(z) for z in (W / "registry/prereg.jsonl").read_text().splitlines()] if x["family"] == r["family"] and h in x["hashes"]), None)
    if reg is None: return print(r["family"], h, "REFUSED: this rule was never registered before its results were known")
    if not [x for x in K.rows("prereg.jsonl") if x["family"] == r["family"]]: K._append("prereg.jsonl", {k: v for k, v in reg.items() if k not in ("seq", "prev")})
    kind = "primary" if h == reg["hashes"][0] else "variation"; note = f"slate {sha(slate)[:12]}"
    try:
        m = module(r["file"])
        if r["kind"] == "intraday": p = pack_of(m, K); row = K.evaluate("evaluator", r["family"], r["spec"], m.fn, p, kind=kind, note=note, bench=m.bench(p, dict(r["spec"])) if hasattr(m, "bench") else None)
        else:
            o = m.run(dict(r["spec"])); row = K.evaluate_series("evaluator", r["family"], r["spec"], o["dates"], o["net"], o.get("bench"), gross=o.get("gross"), net2x=o.get("net2x"), net4x=o.get("net4x"), traded=o.get("traded"), kind=kind, audit_result=o.get("audit"), bets=o.get("bets"), ann=o.get("ann", 252), data=o.get("data"), note=note)
            if o.get("trades"): (W / f"registry_{split}" / f"trades_{r['family']}_{h}.json").write_text(json.dumps(o["trades"], default=str))
        print(K.brief(row))
    except Exception as e: traceback.print_exc(); K._store("evaluator", r["family"], r["spec"], kind, "failed", {"error": f"{type(e).__name__}: {e}"[:300]}, [], [], [], [], "opened once; failed")

def open_split(slate, split):
    s = json.loads(Path(slate).read_text()); n = len(s["rules"])
    if changed_kit(s): sys.exit(f"REFUSED: the test programs changed after the freeze: {changed_kit(s)}")
    me = [sys.executable, "-I", "-c", f"import sys, runpy; sys.path.insert(0, {str(Path(__file__).parent)!r}); sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')", str(Path(__file__).resolve())]
    for i in range(n): subprocess.run([*me, "one", slate, split, str(i)], env=dict(os.environ))
    os.environ.update(V15_SPLIT=split, V15_OFFICER="1", V15_REG=str(W / f"registry_{split}")); import v15kit as K
    x = [r for r in K.rows() if f"slate {sha(slate)[:12]}" == r.get("note") or r["status"] == "failed"]; f = lambda c: 1.0 if c is None or c.get("p") is None else c["p"]
    p = {f"{r['family']}/{r['spec_hash']}": max(f(r["metrics"].get("net")), f(r["metrics"].get("exc"))) if r["status"] == "ok" else 1.0 for r in x}
    for r in s["rules"]: p.setdefault(f"{r['family']}/{K.spec_hash(r['spec'])}", 1.0)                                # a rule that was refused, killed or crashed counts as p = 1, it never helps the others
    q = K.bh(list(p.values())); by = {f"{r['family']}/{r['spec_hash']}": r for r in x}; gate = {}; print("\nBenjamini-Hochberg over every rule of the slate, and the gate of the protocol:")
    for (k, a), b in zip(p.items(), q):
        r = by.get(k); m = r["metrics"] if r and r["status"] == "ok" else {}; y = {}
        if m:
            d, net, exc, _ = K.load_vec(r); yr = d.astype("datetime64[Y]").astype(int) + 1970; y = {int(c): [float(np.nansum(net[yr == c])), float(np.nansum(exc[yr == c]))] for c in sorted(set(yr.tolist()))}      # sums over each calendar year from the stored days; a blank day is a day without a trade
        g = {"net": (m.get("net") or {}).get("mean"), "excess": (m.get("exc") or {}).get("mean"), "p": a, "p_bh": float(b), "years": len(y), "by_year_net_excess_sum": y, "years_net_up": sum(v[0] > 0 for v in y.values()), "years_excess_up": sum(v[1] > 0 for v in y.values())}
        need = 2 if len(y) == 3 else (len(y) + 1) // 2; g["passes"] = bool(g["net"] is not None and g["excess"] is not None and g["net"] > 0 and g["excess"] > 0 and b < .05 and g["years_net_up"] >= need and g["years_excess_up"] >= need); gate[k] = g
        print(f"  {k}: joint p {a:.4f} -> {b:.4f} | years up net {g['years_net_up']}, excess {g['years_excess_up']} of {len(y)} | {'PASSES' if g['passes'] else 'does not pass'}")
    (W / f"registry_{split}/gate.json").write_text(json.dumps(gate, indent=1))

if __name__ == "__main__":
    c = sys.argv[1]
    if c == "freeze": freeze(sys.argv[2], sys.argv[3:])
    elif c == "one": one(sys.argv[2], sys.argv[3], int(sys.argv[4]))
    else: open_split(sys.argv[2], sys.argv[3])
