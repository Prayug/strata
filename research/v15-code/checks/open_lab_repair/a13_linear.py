"""A linear model with 40 coefficients fitted on the whole history before it is registered, on pure noise: 'up to 64 values need no statement'. SYNTHETIC."""
from lib import *
n = int(np.busday_count("2016-01-04", "2026-12-11")); K = int(sys.argv[1]) if len(sys.argv) > 1 else 40
for seed in (8, 9, 10):
    g = np.random.default_rng(seed); ret = g.normal(0, 4e-4, (n, M))
    m = D.from_arrays(days(n, "2016-01-04"), {"SPY": bars_from(ret, g.normal(0, .004, n), seed)}, vix_prev=15 + 5 * g.random(n), label=f"SYNTHETIC noise {seed}")
    def features(d, sym, k=K):  # the returns of the first k minutes, each in units of 4 bp
        b = d.symbols[sym]; return np.nan_to_num(np.log(b.close[:, :k] / b.open[:, :k]) / 4e-4)
    b = m.symbols["SPY"]; y = b.open[:, 330] / b.open[:, 61] - 1
    coef = np.linalg.lstsq(features(m, "SPY"), y, rcond=None)[0].round(7)  # the slip: every year of the record, not only development
    @St.register_signal("ml_linear")
    def f(d, sym, p):
        return np.full(len(d), 61), np.where(features(d, sym) @ coef > 0, 1, -1)
    RULE = {"symbol": "SPY", "entry": {"type": "custom", "name": "ml_linear"}, "exit": {"at": "15:00"}}
    r = reg(f"a13_{seed}"); ids = {}
    dev = St.evaluate(RULE, m, registry=r, team="T", family="f"); c = r.register_candidate("f", St.normalise(RULE), "T")
    means = [dev["metrics"]["mean_bp"]]
    for split in ("validation", "holdout"):
        if split == "holdout": r.freeze(c["candidate"], by="officer", review="review 1")
        row = St.evaluate(RULE, m, split, registry=r, team="T", family="f", role="evaluation_officer" if split == "holdout" else "research"); ids[split] = row["id"]; means.append(row["metrics"]["mean_bp"])
    F = LB.build(r, hypothesis="h", mechanism="m", family="f", team="T", evidence=LB.Evidence(stable=True), development_id=dev["id"], validation_id=ids["validation"], holdout_id=ids["holdout"])
    print(f"seed {seed}: {K} coefficients, counted {dev['lookahead_check']['signal']['values']}; means {[round(x, 1) for x in means]} | CLASS {F.classification} | VERDICT {F.evidence_15['verdict']}", flush=True)
