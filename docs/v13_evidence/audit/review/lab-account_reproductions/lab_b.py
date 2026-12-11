"""SYNTHETIC data (planted effect: +25 bp in the first hour after a gap down through 2021, +2 bp from 2022 on). The investigation flow:
what the assistant sees of validation and when, and which findings the user may spend a holdout on."""
import json, tempfile, numpy as np
from pathlib import Path
from strata.lab import data as D, investigate as I, leaderboard as LB, stats as LS, protocol as P
from strata.lab.registry import Registry, spec_hash

def synthetic(seed=3):
    dates = [str(d) for d in np.arange(np.datetime64("2019-01-02"), np.datetime64("2026-06-30")) if np.is_busday(d)]
    S = len(dates); rng = np.random.default_rng(seed)
    gaps = rng.normal(0, 0.004, S); ret = rng.normal(0, 0.0004, (S, D.MINUTES))
    late = np.array(dates, "datetime64[D]") > np.datetime64("2021-12-31")
    ret[(gaps < -0.002) & ~late, 1:61] += 25 / 1e4 / 60
    ret[(gaps < -0.002) & late, 1:61] += 2 / 1e4 / 60
    o, c = np.empty((S, D.MINUTES)), np.empty((S, D.MINUTES)); prev = 100.0
    for i in range(S):
        op = prev * (1 + gaps[i]); path = op * np.exp(np.cumsum(ret[i]))
        o[i, 0], o[i, 1:], c[i] = op, path[:-1], path; prev = path[-1]
    b = np.stack([o, np.maximum(o, c) * 1.0002, np.minimum(o, c) * 0.9998, c, np.full_like(c, 1000.0)])
    return D.from_arrays(dates, {"SPY": b}, vix_prev=np.full(S, 15.0), label="SYNTHETIC review fixture: effect fades after 2021")

GAP = {"symbol": "SPY", "entry": {"type": "time", "at": "09:31"}, "direction": "long", "filters": [{"feature": "gap_bp", "max": -20}], "exit": {"at": "10:30"}}
GRID = {"filters.0.max": [-5, -10, -20, -30, -40], "exit.at": ["10:00", "10:15", "10:30", "10:45", "11:00"]}
data = synthetic()
lab = I.Lab(root=Path(tempfile.mkdtemp(prefix="lab_b_")), data=lambda: data)
inv = I.start(lab, "does a gap down revert", "gap", ["SPY"])["investigation"]
fam = I.run_family(lab, inv, "gap-down", "h", "m", "r", GAP, GRID)
print("family spa_p", fam["family_wise"]["spa_p"], "| centre", fam["centre"]["parameters"], "dev mean", fam["centre"]["mean_bp"], "trades", fam["centre"]["trades"])
val = I.validate(lab, inv, "gap-down", fam["centre"]["spec"])
print("lab_validate returned to the assistant BEFORE the investigation is concluded -> validation:", {k: val["validation"][k] for k in ("trades", "mean_bp", "p_one_sided", "by_year")})
# after seeing validation the assistant may still open new families in the same investigation, and put forward more candidates
fam2 = I.run_family(lab, inv, "gap-down-late", "h2 (chosen after reading the validation figures above)", "m", "r", {**GAP, "exit": {"at": "11:30"}}, {"filters.0.max": [-15, -25, -35], "exit.at": ["11:15", "11:30", "11:45"]})
val2 = I.validate(lab, inv, "gap-down-late", fam2["centre"]["spec"])
print("a second family run and validated after the first validation was read: allowed; its validation:", {k: val2["validation"][k] for k in ("trades", "mean_bp", "p_one_sided")})
con = I.conclude(lab, inv)
for f in con["families"]:
    print("conclude:", f["family"], "->", f["class"], f["reasons"])
fid = f"{inv}-gap-down"
d = LB.load(lab.registry, fid)
print("finding", fid, "class", d["classification"], "| evidence val_p_bh", d["evidence"]["val_p_bh"], "val_mean_bp", d["evidence"]["val_mean_bp"], "years+", d["evidence"]["val_years_positive"])
try:
    out = I.spend_holdout(lab, fid, confirm=I.CONFIRM)
    print("spend_holdout on a candidate whose validation was NOT significant: ALLOWED; holdout figures shown:", {k: out["holdout"][k] for k in ("trades", "mean_bp", "ci_95_bp")}, "| class", out["class_before"], "->", out["class"], out["reasons"])
except I.LabError as e:
    print("spend_holdout refused:", e.kind, e.message)
acc = [a for a in lab.registry.accesses() if a["split"] == "holdout"]
print("holdout accesses recorded:", [(a["outcome"], a["candidate"]) for a in acc])

print("\n== Benjamini-Hochberg is taken over the candidates that exist WHEN a finding is concluded")
reg = Registry(Path(tempfile.mkdtemp(prefix="lab_b2_")))
def cand(fam, p, i):
    spec = {"kind": "options_plan", "plan": {f"k{i}": True}}; h = spec_hash(spec)
    base = {"team": "t", "family": fam, "asset": "underlying", "spec": spec, "spec_hash": h, "status": "ok"}
    reg.record([{**base, "split": "development", "metrics": {}}], np.zeros((1, 2, 50)))
    c = reg.register_candidate(fam, spec, "t")
    reg.record([{**base, "split": "validation", "metrics": {"report": {"net": {"p_one_sided": p}}}}], np.zeros((1, 2, 50)))
    return c["candidate"]
first = cand("inv1:a", 0.04, 0)
print(" investigation 1 concludes with one candidate, raw p 0.04 -> p_bh", LS.validation_bh(reg)[first]["p_bh"], "(< 0.05: validated, holdout offered; the saved finding keeps this class)")
for i, p in enumerate([0.5, 0.6, 0.7, 0.8], start=1):
    cand(f"inv{i+1}:a", p, i)
print(" after 4 later investigations put forward candidates with p 0.5-0.8 -> the same candidate's p_bh", LS.validation_bh(reg)[first]["p_bh"], "(the stored finding is not reclassified)")
