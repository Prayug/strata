"""SYNTHETIC inputs only. Registry chain, holdout lock, classification on few trades, family p for non-best, stability, options evidence."""
import json, tempfile, numpy as np
from pathlib import Path
from strata.lab.registry import Registry, spec_hash
from strata.lab import protocol as P, stats as LS, leaderboard as LB, robust as RB

tmp = Path(tempfile.mkdtemp(prefix="lab_a_"))
print("== 1. chain: edit / drop the LAST line, change a stored vector")
reg = Registry(tmp / "r1")
spec = {"kind": "options_plan", "plan": {"x": 1}}
h = spec_hash(spec)
T = 300
base = {"team": "t", "family": "famA", "role": "research", "asset": "options", "spec": spec, "spec_hash": h}
reg.record([{**base, "split": "development", "status": "ok", "metrics": {"mean_bp": -5.0, "trades": 150}}], np.full((1, 2, T), -5.0))
reg.record([{**base, "split": "development", "status": "ok", "metrics": {"mean_bp": 1.0, "trades": 150}}], np.full((1, 2, T), 1.0))
print(" verify before:", reg.verify()["intact"])
f = reg.path / "registry.jsonl"
lines = f.read_text().splitlines()
last = json.loads(lines[-1]); last["metrics"]["mean_bp"] = 99.0
f.write_text("\n".join(lines[:-1] + [json.dumps(last, sort_keys=True, separators=(",", ":"))]) + "\n")
print(" last line's mean_bp edited 1.0 -> 99.0; verify intact:", Registry(reg.path).verify()["intact"], "| value read back:", Registry(reg.path).rows()[-1]["metrics"]["mean_bp"])
f.write_text(lines[0] + "\n")
print(" last line DROPPED (a losing/any trial removed); verify intact:", Registry(reg.path).verify()["intact"], "| rows:", len(Registry(reg.path).rows()))
vf = sorted((reg.path / "vectors").glob("*.npy"))[0]
v = np.load(vf); v[:] = 50.0; np.save(vf, v)
print(" vector file of row 1 overwritten (-5 -> +50); verify intact:", Registry(reg.path).verify()["intact"], "| bootstrap mean now:", LS.bootstrap_mean(np.asarray(Registry(reg.path).vector(Registry(reg.path).rows()[0])[0], float), draws=200)["mean"])

print("== 2. holdout lock: aborted() is public; dropping the last access line")
reg = Registry(tmp / "r2")
reg.record([{**base, "split": "development", "status": "ok", "metrics": {}}], np.zeros((1, 2, T)))
c = reg.register_candidate("famA", spec, "t")
reg.record([{**base, "split": "validation", "status": "ok", "metrics": {}}], np.zeros((1, 2, T)))
reg.freeze(c["candidate"], by="x", review="rev")
def ho():
    try:
        reg.authorize("holdout", "evaluation_officer", "famA", h, "t"); return "ALLOWED"
    except P.ProtocolError as e:
        return "refused"
print(" first holdout:", ho(), "| second:", ho())
reg.aborted("holdout", "evaluation_officer", "famA", h, "t", c["candidate"], "pretend crash")
print(" after a caller writes registry.aborted(...): third holdout:", ho())
print(" fourth:", ho())
a = reg.path / "access.jsonl"; L = a.read_text().splitlines()
keep = [l for l in L]
# drop the trailing lines back to before the 3rd 'allowed'
while keep and not (json.loads(keep[-1])["outcome"] == "allowed"): keep.pop()
keep.pop()
a.write_text("\n".join(keep) + "\n")
reg = Registry(reg.path)
print(" access.jsonl tail truncated (", len(L), "->", len(keep), "lines); verify intact:", reg.verify()["access.jsonl"], "| holdout again:", ho())

print("== 3. class on too few validation / holdout trades")
x = np.full(700, np.nan); x[100] = 5.0; x[450] = 6.0
b = LS.bootstrap_mean(x)
print(" validation vector with 2 trades (+5, +6 bp): one-sided p =", b["p_one_sided"], "ci", b["ci"], "trades", b["trades"])
x5 = np.full(700, np.nan); x5[[10, 200, 300, 480, 650]] = [1, 2, 9, 3, 2]
print(" 5 trades (1,2,9,3,2): p =", LS.bootstrap_mean(x5)["p_one_sided"])
hx = np.full(480, np.nan); hx[50] = 1.0; hx[300] = 10.0
hb = LS.bootstrap_mean(hx)
e = LB.Evidence(dev_mean_bp=6.0, dev_trades=120, dev_p=0.01, dev_excess_p=0.01, placebo_p=0.01, family_p=0.01, stable=True, dev_mean_bp_2x=5.0,
                val_mean_bp=b["mean"], val_p_bh=b["p_one_sided"], val_years_positive=2, holdout_mean_bp=hb["mean"], holdout_ci=hb["ci"])
print(" holdout with 2 trades (+1, +10): mean", hb["mean"], "ci", hb["ci"])
print(" classify ->", LB.classify(e))

print("== 4. family-wise p is the BEST's p, applied to every member")
rng = np.random.default_rng(1)
T, K = 1500, 200
M = rng.normal(0, 30, (T, K)); M[:, 0] += 5.0   # SYNTHETIC: column 0 has a true +5 bp/session edge, 199 columns are noise
rc = LS.reality_check(M)
print(" family SPA p:", rc["spa_p"], "best col:", rc["best"])
ps = np.array([LS.bootstrap_mean(M[:, k], draws=2000)["p_one_sided"] for k in range(1, K)])
noise_pass = int((ps < 0.05).sum())
print(f" noise configurations with own unadjusted dev p < 0.05: {noise_pass} of {K-1}; every one of them gets family_p = {rc['spa_p']} < {P.FAMILY_LEVEL} in classify")
# what a per-configuration family-wise p would be (max-statistic over the same bootstrap): share of resampled maxima >= own statistic
from strata.research.robust import stationary_indices
r2 = np.random.default_rng(17); idx = stationary_indices(T, P.BOOT_MEAN_BLOCK, 1000, r2)
bm = M[idx].mean(axis=1); dbar = M.mean(axis=0); om = bm.std(axis=0, ddof=1)
mx = ((bm - dbar) / om).max(axis=1)
adj = np.array([np.mean(mx >= dbar[k] / om[k]) for k in range(K)])
print(" max-statistic adjusted p: true column", adj[0], "| smallest among the noise columns", adj[1:].min(), "| noise columns with adjusted p < 0.05:", int((adj[1:] < 0.05).sum()))
k = 1 + int(np.argmin(ps))
e = LB.Evidence(dev_mean_bp=float(M[:, k].mean()), dev_trades=T, dev_p=float(ps[k - 1]), dev_excess_p=float(ps[k - 1]), placebo_p=0.01, family_p=rc["spa_p"], stable=True, dev_mean_bp_2x=1.0)
print(" classify(best-looking NOISE column):", LB.classify(e))

print("== 5. the same spec as a candidate of two families: candidate ids collide")
reg = Registry(tmp / "r5")
for fam in ("famA", "famB"):
    reg.record([{**base, "family": fam, "split": "development", "status": "ok", "metrics": {}}], np.zeros((1, 2, 300)))
ca = reg.register_candidate("famA", spec, "t")
reg.record([{**base, "family": "famA", "split": "validation", "status": "ok", "metrics": {"mean_bp": 3.0}}], np.ones((1, 2, 300)))
reg.freeze(ca["candidate"], by="x", review="rev")
print(" famA candidates before:", [(c["candidate"], c["frozen"]) for c in reg.candidates("famA")])
cb = reg.register_candidate("famB", spec, "t")
print(" after registering the same spec in famB: famA candidates:", reg.candidates("famA"), "| famB:", [(c["candidate"], c["frozen"]) for c in reg.candidates("famB")])
print(" candidate_of(famA):", reg.candidate_of("famA", h))

print("== 6. stability(): a losing configuration with positive neighbours; a single neighbour")
reg = Registry(tmp / "r6")
from strata.lab.strategy import normalise
b0 = {"symbol": "SPY", "entry": {"type": "time", "at": "09:31"}, "direction": "long", "filters": [{"feature": "gap_bp", "max": -20}], "exit": {"at": "10:30"}}
axes = {"filters.0.max": [-10, -20, -30]}
rows = []
for val, mean in zip(axes["filters.0.max"], [4.0, -3.0, 5.0]):
    s = json.loads(json.dumps(b0)); s["filters"][0]["max"] = val; s = normalise(s)
    rows.append({"team": "t", "family": "f", "split": "development", "asset": "underlying", "spec": s, "spec_hash": spec_hash(s), "status": "ok", "metrics": {"mean_bp": mean, "trades": 200}})
reg.record(rows, np.zeros((3, 2, 10)))
st = RB.stability(reg, "f", b0, axes)
print(" own mean -3.0 bp, neighbours +4, +5 ->", {k: st[k] for k in ("stable", "share_positive", "neighbours", "own_mean_bp", "neighbour_median_bp")})
axes1 = {"filters.0.max": [-10, -20]}
s10 = json.loads(json.dumps(b0)); s10["filters"][0]["max"] = -10
st = RB.stability(reg, "f", s10, axes1)
print(" two-value axis: own +4, ONE neighbour (-3) ->", st["stable"], "; own -20 cfg with one neighbour +4:", RB.stability(reg, "f", b0, axes1)["stable"], "(neighbours:", RB.stability(reg, "f", b0, axes1)["neighbours"], ")")

print("== 7. an options plan row through evidence_from / classify")
reg = Registry(tmp / "r7")
vec = np.zeros(230); vec[::2] = 40.0; vec[1::4] = -10.0   # SYNTHETIC per-session dollars: clearly positive
m = {"status": "confirmed", "figures": {}, "headline": "", "result_id": "x", "trades": 150, "net_usd": float(vec.sum()), "seconds": 1.0}   # the keys options.run_plan writes
row = reg.record([{**base, "family": "opt", "split": "development", "status": "ok", "metrics": m}], np.stack([vec, vec])[None])[0]
ev = LB.evidence_from(reg, "opt", row["id"], {"stable": True})
print(" net_usd", m["net_usd"], "trades", m["trades"], "-> dev_mean_bp", ev.dev_mean_bp, "dev_p", ev.dev_p, "->", LB.classify(ev))
print(" options validation split years:", P.SPLITS["options"]["validation"], "(one year; the class 'survived' needs", P.VALIDATION_YEARS_POSITIVE, "positive years)")
print(" program_deflated callers in the package: none (grep) -> the deflated Sharpe is in no finding")
