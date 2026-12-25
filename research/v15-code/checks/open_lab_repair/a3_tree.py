"""An ordinary machine-learning slip on pure noise: a decision tree fitted on the whole history before it is registered; and one fitted again before validation. SYNTHETIC."""
from lib import *
from sklearn.tree import DecisionTreeClassifier
n = int(np.busday_count("2016-01-04", "2026-12-11")); g = np.random.default_rng(8)
ret = g.normal(0, 4e-4, (n, M))
m = D.from_arrays(days(n, "2016-01-04"), {"SPY": bars_from(ret, g.normal(0, .004, n), 8)}, vix_prev=15 + 5 * g.random(n), label="SYNTHETIC noise 8")
b = m.symbols["SPY"]
def features(d, sym):
    b = d.symbols[sym]; o = b.open[:, 0]
    return np.nan_to_num(np.stack([b.close[:, 59] / o - 1, b.close[:, 29] / o - 1, np.nanmax(b.high[:, :60], axis=1) / o - 1, np.nanmin(b.low[:, :60], axis=1) / o - 1, o / b.prev_close_adj - 1, d.vix_prev], axis=1))
X, y = features(m, "SPY"), (b.open[:, 330] > b.open[:, 61]).astype(int)
upto = lambda day: int(np.searchsorted(m.dates, np.datetime64(day)))
def register(last):
    model = DecisionTreeClassifier(random_state=0).fit(X[:upto(last)], y[:upto(last)])
    @St.register_signal("ml_tree")
    def f(d, sym, p):
        return np.full(len(d), 61), np.where(model.predict(features(d, sym)) == 1, 1, -1)
RULE = {"symbol": "SPY", "entry": {"type": "custom", "name": "ml_tree"}, "exit": {"at": "15:00"}}
def through(name, fits):
    r = reg(name); register(fits[0])
    dev = St.evaluate(RULE, m, registry=r, team="T", family="f")
    c = r.register_candidate("f", St.normalise(RULE), "T")
    ids = {}
    for split, last in zip(("validation", "holdout"), fits[1:]):
        register(last)
        if split == "holdout":
            r.freeze(c["candidate"], by="officer", review="review 1")
        row = St.evaluate(RULE, m, split, registry=r, team="T", family="f", role="evaluation_officer" if split == "holdout" else "research")
        ids[split] = row["id"]
        print(f"   {split}: mean {row['metrics']['mean_bp']:.1f} bp of {row['metrics']['trades']} trades")
    f = LB.build(r, hypothesis="h", mechanism="m", family="f", team="T", evidence=LB.Evidence(stable=True), development_id=dev["id"], validation_id=ids.get("validation"), holdout_id=ids.get("holdout"))
    k = dev["lookahead_check"]
    print(f"{name}: dev mean {dev['metrics']['mean_bp']:.1f} bp; values counted {k['signal']['values']}, fixed_pattern {k['fixed_pattern']}, knows_the_days {k['knows_the_days']}, agreement {k['agreement_on_other_prices']}\n   CLASS {f.classification} | {f.classification_reasons}\n   VERDICT {f.evidence_15['verdict']} | {f.evidence_15['reasons'][:2]}", flush=True)
through("a3_all_history", ("2026-12-11", "2026-12-11", "2026-12-11"))
St._audits.clear()  # as in a new process
r = reg("a3_refit"); register("2022-01-01")
dev = St.evaluate(RULE, m, registry=r, team="T", family="f"); r.register_candidate("f", St.normalise(RULE), "T")
St._audits.clear(); register("2025-01-01")
try:
    v = St.evaluate(RULE, m, "validation", registry=r, team="T", family="f")
    print("a3_refit: a tree fitted again on 2016-2024 was accepted on validation as the program developed on 2016-2021: mean", round(v["metrics"]["mean_bp"], 1), "bp, same sha", v["signal_sha"] == dev["signal_sha"])
except P.ProtocolError as err:
    print("a3_refit refused:", str(err)[:300])
