"""Do the class and the verdict of one record ever contradict each other? Random vectors through the registry. SYNTHETIC."""
from lib import *
import time
from tests.test_v15_lab_join import put, spec, exact, REPLAY
g = np.random.default_rng(1); t0 = time.time(); seen = {}; odd = []
i = 0
while time.time() - t0 < 75:
    i += 1; r = reg("a14"); ids = {}
    k = {} ; s = spec(int(g.integers(0, 40)))
    stop = 1 + int(g.integers(0, 3))
    for split in ("development", "validation", "holdout")[:stop]:
        nn = int(g.choice([25, 60, 120, 400])); x = exact(float(g.choice([-4, 0.5, 2, 5, 8])), float(g.choice([5, 20, 60])), n=nn, seed=int(g.integers(1e6))); e = x - float(g.choice([0, 0.2, 3, 6])) + exact(0, 0.5, n=nn, seed=4)
        tape = {"unresolved": {"trades": 0}, **({"delayed_exit": {"trades": int(nn * .2), "dates": []}} if g.random() < .15 else {})}
        row = put(r, "f", s, x, e, trailing=e, split=split, tape=tape, report={"placebo": {"p": float(g.choice([0.001, 0.001, 0.2]))}}, lookahead_check=REPLAY if g.random() < .9 else {"kind": "built-in", "audited": False})
        ids[split] = row["id"]
        if split == "development": r.register_candidate("f", s, "T")
    F = LB.build(r, hypothesis="h", mechanism="m", family="f", team="T", evidence=LB.Evidence(stable=True), development_id=ids["development"], validation_id=ids.get("validation"), holdout_id=ids.get("holdout"))
    pair = (F.classification, F.evidence_15["verdict"]); seen[pair] = seen.get(pair, 0) + 1
print(i, "records")
for p, n in sorted(seen.items()): print(f"  {n:4d} {p}")
