"""SYNTHETIC data. A key the evaluator never reads changes a spec's hash and its skeleton: the same strategy becomes a new candidate with a new holdout."""
import tempfile, numpy as np
from pathlib import Path
from strata.lab import data as D, strategy as St, protocol as P
from strata.lab.registry import Registry, spec_hash, skeleton

dates = [str(d) for d in np.arange(np.datetime64("2020-06-01"), np.datetime64("2025-09-30")) if np.is_busday(d)]
S = len(dates); rng = np.random.default_rng(3)
gaps = rng.normal(0, 0.004, S); ret = rng.normal(0, 0.0004, (S, D.MINUTES)); ret[gaps < -0.002, 1:61] += 25 / 1e4 / 60
o, c = np.empty((S, D.MINUTES)), np.empty((S, D.MINUTES)); prev = 100.0
for i in range(S):
    op = prev * (1 + gaps[i]); path = op * np.exp(np.cumsum(ret[i])); o[i, 0], o[i, 1:], c[i] = op, path[:-1], path; prev = path[-1]
data = D.from_arrays(dates, {"SPY": np.stack([o, np.maximum(o, c) * 1.0002, np.minimum(o, c) * 0.9998, c, np.full_like(c, 1000.0)])}, vix_prev=np.full(S, 15.0), label="SYNTHETIC review fixture d")
A = {"symbol": "SPY", "entry": {"type": "time", "at": "09:31"}, "direction": "long", "filters": [{"feature": "gap_bp", "max": -20}], "exit": {"at": "10:30"}}
B = {**A, "note": "second look"}            # an unknown key: nothing reads it
C = {**A, "signal": "gap"}                   # a known key that a fixed direction never reads
print("normalised hashes:", spec_hash(St.normalise(A)), spec_hash(St.normalise(B)), spec_hash(St.normalise(C)), "| skeletons:", skeleton(St.normalise(A)), skeleton(St.normalise(B)), skeleton(St.normalise(C)))
reg = Registry(Path(tempfile.mkdtemp(prefix="lab_d_")))
out = {}
for fam, spec in (("fam-one", A), ("fam-two", B), ("fam-three", C)):
    St.evaluate(spec, data, "development", registry=reg, team="t", family=fam, full=False)
    cand = reg.register_candidate(fam, spec, "t")
    St.evaluate(spec, data, "validation", registry=reg, team="t", family=fam, full=False)
    reg.freeze(cand["candidate"], by="officer", review="review text")
    try:
        ho = St.evaluate(spec, data, "holdout", registry=reg, team="officer", family=fam, role="evaluation_officer", full=False)
        out[fam] = np.asarray(reg.vector(ho)[0], float)
        print(f" {fam}: candidate {cand['candidate']} holdout_spent_at_registration={cand['holdout_spent']} -> holdout ALLOWED, trades {ho['metrics']['trades']}, mean_bp {ho['metrics']['mean_bp']:.4f}")
    except P.ProtocolError as e:
        print(f" {fam}: holdout refused: {e}")
k = list(out)
print("holdout vectors identical across the 'different' candidates:", all(np.array_equal(np.nan_to_num(out[k[0]], nan=-9e9), np.nan_to_num(out[x], nan=-9e9)) for x in k[1:]))
print("allowed holdout accesses:", sum(1 for a in reg.accesses() if a["split"] == "holdout" and a["outcome"] == "allowed"), "| registry chain intact:", reg.verify()["intact"])
