"""The protocol as enforced by the lab: splits and embargo, the registry recording every evaluation (failed ones too), the
candidate limit, the holdout lock, the chained files, custom signals checked by perturbation, the data cache key, and the
leaderboard's classes. All bars here are synthetic."""
from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pytest

from strata.lab import data as D
from strata.lab import leaderboard as LB
from strata.lab import protocol as P
from strata.lab import robust as LR
from strata.lab import strategy as St
from strata.lab.registry import Registry


def _calendar() -> list[str]:
    """Weekdays from 2021-11-01 to 2025-02-28: the end of development, all of validation, the start of holdout."""
    return [str(d) for d in np.arange(np.datetime64("2021-11-01"), np.datetime64("2025-03-01")) if np.is_busday(d)]


@pytest.fixture(scope="module")
def data():
    dates = _calendar()
    S = len(dates)
    rng = np.random.default_rng(5)
    c = 100 * np.exp(np.cumsum(rng.normal(0.00002, 0.0007, (S, D.MINUTES)), axis=1))
    o = np.concatenate([c[:, :1], c[:, :-1]], axis=1)
    b = np.stack([o, np.maximum(o, c) * 1.0003, np.minimum(o, c) * 0.9997, c, np.full_like(c, 1000.0)])
    return D.from_arrays(dates, {"SPY": b, "QQQ": b * 3.0}, label="synthetic registry fixture")


SPEC = {"symbol": "SPY", "entry": {"type": "time", "at": "10:00"}, "direction": "long", "exit": {"at": "15:00"}}


def test_split_masks_follow_the_protocol_dates_and_drop_the_first_five_sessions_of_validation_and_holdout(data):
    dev = P.split_mask(data.dates, "development")
    val = P.split_mask(data.dates, "validation")
    ho = P.split_mask(data.dates, "holdout")
    assert str(data.dates[dev][-1]) == "2021-12-31"
    val_all = (data.dates >= np.datetime64("2022-01-03")) & (data.dates <= np.datetime64("2024-12-31"))
    assert val.sum() == val_all.sum() - 5 and str(data.dates[val][0]) == str(data.dates[val_all][5])
    assert not (dev & val).any() and not (val & ho).any()


def test_a_research_view_of_development_holds_no_session_after_development(data):
    v, mask = P.view(data, "development")
    assert str(v.dates[-1]) <= "2021-12-31" and len(v) == mask.size
    assert v.symbols["SPY"].bars.shape[1] == len(v)
    with pytest.raises(P.ProtocolError):
        P.view(data, "holdout", "research")


def test_every_evaluation_is_recorded_with_its_vector_including_failures(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    out = St.evaluate(SPEC, data, registry=reg, team="A", family="f1", full=False)
    assert reg.count() == 1 and out["status"] == "ok"
    vec = reg.vector(out["id"])
    assert vec.shape == (2, out["metrics"]["sessions"]) and np.isfinite(vec[0]).sum() == out["metrics"]["trades"]
    with pytest.raises(St.SpecError):
        St.evaluate({**SPEC, "exit": {"at": "09:40"}}, data, registry=reg, team="A", family="f1")
    assert reg.count() == 1  # a spec that cannot be normalised is refused before anything is evaluated
    g = St.evaluate_grid(SPEC, {"exit.at": ["09:45", "12:00", "15:00"]}, data, registry=reg, team="A", family="f1")
    assert [r["status"] for r in g["rows"]] == ["invalid", "ok", "ok"] and reg.count("f1") == 4
    assert reg.grids("f1")[0]["ids"] == [r["id"] for r in g["rows"]]
    assert reg.verify()["intact"]


def test_a_custom_signal_that_reads_later_bars_is_refused_and_recorded_as_failed(data, tmp_path):
    @St.register_signal("peeks_at_the_close")
    def peek(d, sym, params):
        b = d.symbols[sym]
        up = b.close[:, 389] > b.open[:, 0]  # the day's own close: not known at 10:00
        return np.where(up, 30, -1), np.ones(len(d), int)

    @St.register_signal("first_half_hour")
    def honest(d, sym, params):
        b = d.symbols[sym]
        up = b.close[:, 29] > b.open[:, 0]
        return np.where(up, 30, -1), np.ones(len(d), int)

    reg = Registry(tmp_path / "lab")
    with pytest.raises(P.ProtocolError, match="reads the future"):
        St.evaluate({**SPEC, "entry": {"type": "custom", "name": "peeks_at_the_close"}}, data, registry=reg, team="F", family="ml", full=False)
    assert reg.rows()[-1]["status"] == "failed" and not reg.rows()[-1]["lookahead_check"]["passed"]
    out = St.evaluate({**SPEC, "entry": {"type": "custom", "name": "first_half_hour"}}, data, registry=reg, team="F", family="ml", full=False)
    assert out["status"] == "ok" and out["lookahead_check"]["passed"] and reg.count() == 2


def test_validation_needs_a_registered_candidate_and_a_family_holds_at_most_three(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    with pytest.raises(P.ProtocolError, match="registered candidate"):
        St.evaluate(SPEC, data, "validation", registry=reg, team="A", family="f")
    assert reg.accesses()[-1]["outcome"] == "refused"
    with pytest.raises(P.ProtocolError, match="development evidence"):
        reg.register_candidate("f", SPEC, "A")
    specs = [{**SPEC, "exit": {"at": t}} for t in ("12:00", "13:00", "14:00", "15:00")]
    for s in specs:
        St.evaluate(s, data, registry=reg, team="A", family="f", full=False)
    for s in specs[:3]:
        reg.register_candidate("f", s, "A")
    with pytest.raises(P.ProtocolError, match="already has 3"):
        reg.register_candidate("f", specs[3], "A")
    out = St.evaluate(specs[0], data, "validation", registry=reg, team="A", family="f", full=False)
    assert out["candidate"] and out["split"] == "validation" and reg.accesses()[-1]["outcome"] == "allowed"


def test_holdout_is_refused_to_research_and_allowed_once_per_frozen_candidate_for_the_officer(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    St.evaluate(SPEC, data, registry=reg, team="A", family="f", full=False)
    c = reg.register_candidate("f", SPEC, "A")
    with pytest.raises(P.ProtocolError, match="research role"):
        St.evaluate(SPEC, data, "holdout", registry=reg, team="A", family="f")
    with pytest.raises(P.ProtocolError, match="frozen"):
        St.evaluate(SPEC, data, "holdout", registry=reg, team="officer", family="f", role="evaluation_officer")
    with pytest.raises(P.ProtocolError, match="validation"):
        reg.freeze(c["candidate"], by="officer", review="skeptics review 1")
    St.evaluate(SPEC, data, "validation", registry=reg, team="A", family="f", full=False)
    with pytest.raises(P.ProtocolError, match="review"):
        reg.freeze(c["candidate"], by="officer", review="")
    reg.freeze(c["candidate"], by="officer", review="skeptics review 1")
    out = St.evaluate(SPEC, data, "holdout", registry=reg, team="officer", family="f", role="evaluation_officer", full=False)
    assert out["split"] == "holdout" and out["metrics"]["trades"] > 0
    with pytest.raises(P.ProtocolError, match="already been evaluated once"):
        St.evaluate(SPEC, data, "holdout", registry=reg, team="officer", family="f", role="evaluation_officer")
    outcomes = [(a["split"], a["role"], a["outcome"]) for a in reg.accesses()]
    assert outcomes.count(("holdout", "research", "refused")) == 1 and outcomes.count(("holdout", "evaluation_officer", "allowed")) == 1
    assert outcomes.count(("holdout", "evaluation_officer", "refused")) == 2
    assert reg.candidates("f")[0]["holdout_seen"]
    # a candidate registered after a holdout of its family was seen has its holdout spent
    other = {**SPEC, "exit": {"at": "14:00"}}
    St.evaluate(other, data, registry=reg, team="A", family="f", full=False)
    assert reg.register_candidate("f", other, "A")["holdout_spent"]


def test_a_fourth_candidate_of_one_parameter_grid_is_refused_under_another_family_name(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    for i, at in enumerate(("14:00", "14:30", "15:00", "15:30")):
        sp = {**SPEC, "exit": {"at": at}}
        fam = "f" if i < 2 else f"f-{i}"
        St.evaluate(sp, data, registry=reg, team="A", family=fam, full=False)
        if i < 3:
            reg.register_candidate(fam, sp, "A")
        else:
            with pytest.raises(P.ProtocolError, match="only in parameter values"):
                reg.register_candidate(fam, sp, "A")
    assert len(reg.candidates()) == 3


def test_a_frozen_candidate_changed_and_put_forward_under_another_family_name_has_its_holdout_spent(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    St.evaluate(SPEC, data, registry=reg, team="A", family="f", full=False)
    c = reg.register_candidate("f", SPEC, "A")
    St.evaluate(SPEC, data, "validation", registry=reg, team="A", family="f", full=False)
    reg.freeze(c["candidate"], by="officer", review="skeptics review 1")
    St.evaluate(SPEC, data, "holdout", registry=reg, team="officer", family="f", role="evaluation_officer", full=False)
    changed = {**SPEC, "exit": {"at": "14:30"}}  # one parameter moved after the holdout was seen
    St.evaluate(changed, data, registry=reg, team="A", family="f-renamed", full=False)
    c2 = reg.register_candidate("f-renamed", changed, "A")
    assert c2["holdout_spent"]
    St.evaluate(changed, data, "validation", registry=reg, team="A", family="f-renamed", full=False)
    reg.freeze(c2["candidate"], by="officer", review="skeptics review 2")
    with pytest.raises(P.ProtocolError, match="spent"):
        St.evaluate(changed, data, "holdout", registry=reg, team="officer", family="f-renamed", role="evaluation_officer")
    assert reg.accesses()[-1]["outcome"] == "refused"
    # a different structure (another entry type) in another family is a new hypothesis: its holdout is not spent
    # V15: this rule went long on a break upwards, and on these prices held the first rule's position on 45 of its 45 sessions (correlation 0.98): another
    # structure in name only, whose holdout the first one's has shown. It now follows the break to either side, which is another strategy.
    new = {**SPEC, "entry": {"type": "or_break", "minutes": 30}, "direction": "follow"}
    St.evaluate(new, data, registry=reg, team="A", family="g", full=False)
    assert not reg.register_candidate("g", new, "A")["holdout_spent"]
    same = {**SPEC, "entry": {"type": "or_break", "minutes": 30}}
    St.evaluate(same, data, registry=reg, team="A", family="h", full=False)
    assert reg.register_candidate("h", same, "A")["holdout_spent"]


def test_an_edited_registry_line_breaks_the_chain(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    for t in ("12:00", "13:00"):
        St.evaluate({**SPEC, "exit": {"at": t}}, data, registry=reg, team="A", family="f", full=False)
    f = reg.path / "registry.jsonl"
    lines = f.read_text().splitlines()
    row = json.loads(lines[0])
    row["metrics"]["mean_bp"] = 99.0
    f.write_text("\n".join([json.dumps(row, sort_keys=True, separators=(",", ":"))] + lines[1:]) + "\n")
    v = Registry(reg.path).verify()
    assert not v["intact"] and v["registry.jsonl"]["first_broken_line"] == 2


def test_the_cache_key_changes_when_a_store_file_changes(tmp_path):
    base = tmp_path / "market"
    ds = base / "datasets" / "x"
    (ds / "data").mkdir(parents=True)
    (ds / "data" / "2020.parquet").write_bytes(b"abc")
    (ds / "HEAD").write_text("v1")
    store = SimpleNamespace(root=base, datasets=lambda sym, dtype, res=None: ["k"], dataset_dir=lambda k: ds)
    a = D.fingerprint(store, ("SPY",))
    assert D.fingerprint(store, ("SPY",)) == a
    (ds / "data" / "2020.parquet").write_bytes(b"abcd")
    b = D.fingerprint(store, ("SPY",))
    (ds / "HEAD").write_text("v2")
    assert len({a, b, D.fingerprint(store, ("SPY",))}) == 3


def test_vix_is_read_from_the_previous_session_only():
    dates = ["2020-01-02", "2020-01-03", "2020-01-06"]
    d = D.from_arrays(dates, {"SPY": np.full((5, 3, D.MINUTES), 100.0)}, vix_prev=[np.nan, 12.0, 13.0])
    s = St.normalise({**SPEC, "filters": [{"feature": "vix_prev", "max": 12.5}]})
    r = St.run(s, d, np.ones(3, bool))
    assert r["ex"]["entry_min"].tolist() == [-1, 30, -1]


def test_neighbourhood_rule_on_a_recorded_grid(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    axes = {"exit.at": ["11:00", "12:00", "13:00", "14:00", "15:00"]}
    St.evaluate_grid(SPEC, axes, data, registry=reg, team="A", family="f")
    st = LR.stability(reg, "f", {**SPEC, "exit": {"at": "13:00"}})
    assert st["neighbours"] == 2 and st["stable"] in (True, False)
    means = {r["spec"]["exit"]["at"]: r["metrics"]["mean_bp"] for r in reg.rows()}
    nb = [means[St.clock("12:00")], means[St.clock("14:00")]]
    expect = np.mean(np.array(nb) > 0) >= 0.6 and np.median(nb) > 0 and means[St.clock("13:00")] <= 2 * np.median(nb)
    assert st["stable"] == bool(expect)


def test_heat_map_reads_a_two_axis_grid(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    axes = {"exit.at": ["12:00", "15:00"], "entry.at": ["10:00", "10:30", "11:00"]}
    St.evaluate_grid(SPEC, axes, data, registry=reg, team="A", family="f")
    hm = LR.heatmap(reg, "f", reg.grids("f")[0], "entry.at", "exit.at")
    assert len(hm["z"]) == 2 and len(hm["z"][0]) == 3
    r = next(r for r in reg.rows() if r["spec"]["entry"]["at"] == St.clock("10:30") and r["spec"]["exit"]["at"] == St.clock("15:00"))
    assert hm["z"][1][1] == round(r["metrics"]["mean_bp"], 3)


def test_classification_follows_the_protocol_in_order():
    # V15: `lookahead_ok=True` is now said. The test left it out and relied on a missing look-ahead check counting as a passed one, which was wrong.
    good = dict(dev_mean_bp=3.0, dev_trades=500, dev_p=0.001, dev_excess_p=0.01, placebo_p=0.01, lookahead_ok=True, family_p=0.01, stable=True, dev_mean_bp_2x=1.5)
    assert LB.classify(LB.Evidence(**{**good, "dev_mean_bp": -1.0}))[0] == "Rejected"
    assert LB.classify(LB.Evidence(**{**good, "dev_trades": 80}))[0] == "Inconclusive"
    assert LB.classify(LB.Evidence(**{**good, "dev_excess_p": 0.2}))[0] == "Rejected"
    assert LB.classify(LB.Evidence(**{**good, "family_p": 0.2}))[0] == "Inconclusive"
    assert LB.classify(LB.Evidence(**good))[0] == "Exploratory"  # not taken to validation
    assert LB.classify(LB.Evidence(**{**good, "dev_mean_bp_2x": -0.1, "val_mean_bp": 2.0}))[0] == "Exploratory"
    v = {**good, "val_mean_bp": 2.0, "val_p_bh": 0.2, "val_years_positive": 2}
    assert LB.classify(LB.Evidence(**v))[0] == "Promising but unvalidated"
    v.update(val_p_bh=0.01, val_trades=200, holdout_trades=120)  # above the minimum evidence (P.MIN_TRADES_VALIDATION / MIN_TRADES_HOLDOUT)
    assert LB.classify(LB.Evidence(**v))[0] == "Promising but unvalidated"  # holdout not evaluated
    assert LB.classify(LB.Evidence(**{**v, "holdout_mean_bp": 1.5, "holdout_ci": [0.2, 2.5]}))[0] == "Survived historical validation"
    assert LB.classify(LB.Evidence(**{**v, "holdout_mean_bp": 1.5, "holdout_ci": [0.2, 1.8]}))[0] == "Promising but unvalidated"
    assert LB.classify(LB.Evidence(**{**v, "holdout_mean_bp": 1.5, "holdout_ci": [0.2, 2.5], "frozen": True, "prospective": True}))[0] == "Awaiting prospective validation"
    assert LB.classify(LB.Evidence(**{**v, "lookahead_ok": False}))[0] == "Rejected"


def test_a_configuration_whose_placebo_was_never_run_cannot_pass_beyond_inconclusive():
    good = dict(dev_mean_bp=3.0, dev_trades=500, dev_p=0.001, dev_excess_p=0.01, placebo_p=None, family_p=0.01, stable=True, dev_mean_bp_2x=1.5,
                val_mean_bp=2.0, val_p_bh=0.01, val_years_positive=3, holdout_mean_bp=1.5, holdout_ci=[0.2, 2.5])
    cls, why = LB.classify(LB.Evidence(**good))
    assert cls == "Inconclusive" and "placebo" in why[0]


def test_a_finding_carries_the_registry_counts_and_is_stored_beside_it(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    St.evaluate_grid(SPEC, {"exit.at": ["12:00", "15:00"]}, data, registry=reg, team="A", family="f")
    St.evaluate(SPEC, data, registry=reg, team="B", family="g", full=False)
    dev = reg.rows(family="f")[0]
    f = LB.build(reg, hypothesis="h", mechanism="m", family="f", team="A", evidence=LB.Evidence(dev_mean_bp=-1.0), development_id=dev["id"])
    # 3 rows, but SPEC (exit 15:00) is also the grid's second configuration: one configuration evaluated twice is one trial
    assert reg.count() == 3 and reg.trials() == 2
    assert f.configurations_tested_family == 2 and f.configurations_tested_program == 2
    # V15: the class is read from the registry; the figures handed in (-1 bp, "Rejected") are nobody's
    assert f.classification == LB.classify(LB.evidence_from(reg, "f", dev["id"]))[0] and f.evidence["dev_mean_bp"] == dev["metrics"]["mean_bp"]
    assert f.adjustment["rows_program"] == 3 and f.adjustment["trials_program"] == 2 and f.adjustment["scope"] == "this registry only"
    LB.save(reg, f)
    assert LB.load(reg, f.id)["rules"] == dev["spec"] and LB.listing(reg)[0]["class"] == f.classification


def test_options_plans_run_on_the_split_period_after_the_embargo_and_are_recorded(tmp_path):
    from datetime import date

    from strata.lab import options as LO
    assert LO.split_period("development") == (date(2024, 1, 18), date(2024, 12, 31))
    assert LO.split_period("validation")[0] == date(2025, 1, 10)  # 2025-01-09 was a market closure: the 6th session is the 10th

    class FakeToolkit:  # stands in for the plan engine: returns one synthetic trade
        def __init__(self):
            self.plans = []
            # V15: dated inside the period it was asked for. The fake gave a trade of 2024 for the validation of 2025, which was dropped without a word;
            # a trade outside the split is now refused.
            self.results = SimpleNamespace(load=lambda rid: {"_trades": [{"entry_date": {"2024": "2024-03-01", "2025": "2025-03-03"}[self.plans[-1]["period"]["start"][:4]], "pnl": 12.5}]})

        def tool_run_backtest(self, plan):
            self.plans.append(plan)
            return {"result_id": "r1", "status": "confirmed", "figures": {"net_pnl": 12.5}}

    reg = Registry(tmp_path / "lab")
    tk = FakeToolkit()
    plan = {"kind": "backtest", "symbol": "SPY", "legs": [], "entry": {"at": ["09:45"]}, "exits": {"time": "11:00"}}
    row = LO.run_plan(plan, "development", registry=reg, team="E", family="o", toolkit=tk)
    assert tk.plans[0]["period"] == {"start": "2024-01-18", "end": "2024-12-31"} and row["metrics"]["trades"] == 1
    # V15: the test halved the sum because the dollars were stored twice, the second time under the name of an excess over drift. They are stored once.
    assert float(np.nansum(reg.vector(row)[0])) == pytest.approx(12.5) and not np.isfinite(reg.vector(row)[1]).any()
    LO.run_plan(plan, "development", registry=reg, team="E", family="o", toolkit=tk, slippage_mult=2.0)
    assert tk.plans[1]["costs"]["slippage_percent"] == pytest.approx(6.0)
    with pytest.raises(P.ProtocolError):
        LO.run_plan(plan, "holdout", registry=reg, team="E", family="o", toolkit=tk)
    assert len(tk.plans) == 2 and reg.count("o") == 2 and reg.accesses()[-1]["outcome"] == "refused"
    c = reg.register_candidate("o", LO.candidate_spec(plan), "E")  # registered on its recorded development evaluation
    assert c["development_evaluation"] == row["id"]
    assert LO.run_plan(plan, "validation", registry=reg, team="E", family="o", toolkit=tk)["candidate"] == c["candidate"]
    assert tk.plans[-1]["period"]["start"] == "2025-01-10"


def test_prospective_sessions_need_a_frozen_candidate_registered_for_paper_tracking(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    St.evaluate(SPEC, data, registry=reg, team="A", family="f", full=False)
    c = reg.register_candidate("f", SPEC, "A")
    with pytest.raises(P.ProtocolError, match="paper tracking"):
        St.evaluate(SPEC, data, "prospective", registry=reg, team="A", family="f")
    with pytest.raises(P.ProtocolError, match="frozen"):
        LB.register_prospective(reg, c["candidate"], by="officer")
    St.evaluate(SPEC, data, "validation", registry=reg, team="A", family="f", full=False)
    reg.freeze(c["candidate"], by="officer", review="review 1")
    assert LB.register_prospective(reg, c["candidate"], by="officer")["prospective"]["first_session"] == "2026-12-11"
    out = St.evaluate(SPEC, data, "prospective", registry=reg, team="A", family="f", full=False)
    assert out["metrics"]["trades"] == 0 and out["split"] == "prospective"  # this fixture holds no session after 2026-12-10


def test_the_loader_builds_dense_arrays_drops_prints_after_an_early_close_and_takes_dividends_out_of_the_gap(tmp_path):
    import polars as pl

    # two sessions: 2019-11-29 (closes at 13:00) and 2019-12-02, synthetic prices; a 3.00 dividend goes ex on 2019-12-02
    rows = []
    for d, n in (("2019-11-29", 211), ("2019-12-02", 390)):
        for m in range(n):
            rows.append({"d": d, "m": m, "px": 100.0 if d == "2019-11-29" else 97.5})
    df = pl.DataFrame(rows).with_columns((pl.col("d").str.to_datetime("%Y-%m-%d").dt.replace_time_zone("America/New_York") + pl.duration(minutes=9 * 60 + 30) +
                                          pl.duration(minutes=pl.col("m"))).dt.convert_time_zone("UTC").alias("ts"))
    df = df.select("ts", *(pl.col("px").alias(c) for c in ("open", "high", "low", "close")), pl.lit(10.0).alias("volume"))
    ca = pl.DataFrame({"ex_date": [np.datetime64("2019-12-02")], "action": ["dividend"], "amount": [3.0], "ratio": [None]}).with_columns(pl.col("ex_date").cast(pl.Date),
                                                                                                                                            pl.col("ratio").cast(pl.Float64))
    root = tmp_path / "market"
    root.mkdir()
    store = SimpleNamespace(root=root, datasets=lambda sym, dtype, res=None: [], dataset_dir=lambda k: root, read_bars=lambda sym, res: df if sym == "SPY" else df.clear(),
                            read_corporate_actions=lambda sym: ca, price_adjustment=lambda sym: "split", has_daily=lambda sym: False, manifest=lambda sym: {})
    d = D.build(store, ("SPY",))
    b = d.symbols["SPY"]
    assert d.n_minutes.tolist() == [210, 390] and d.source["bars_after_early_close_dropped"]["SPY"] == 1
    assert b.last_bar.tolist() == [209, 389] and np.isnan(b.close[0, 210:]).all()
    assert b.prev_close_adj[1] == pytest.approx(97.0)  # 100 less the dividend: the 97.5 open is a +51.5 bp gap, not -250 bp
    gap = St.feature(d, "SPY", {"feature": "gap_bp"})
    assert gap[1] == pytest.approx((97.5 / 97.0 - 1) * 1e4)
    loaded = D.load(("SPY",), store=store, cache_dir=tmp_path / "cache")
    assert np.array_equal(np.nan_to_num(np.asarray(loaded.symbols["SPY"].bars)), np.nan_to_num(b.bars)) and (tmp_path / "cache" / d.fingerprint / "meta.json").exists()


def test_evidence_is_read_from_the_registry_and_classified(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    out = St.evaluate(SPEC, data, registry=reg, team="A", family="f")
    reg.register_candidate("f", SPEC, "A")
    St.evaluate(SPEC, data, "validation", registry=reg, team="A", family="f", full=False)
    e = LB.evidence_from(reg, "f", out["id"])
    assert e.dev_trades == out["metrics"]["trades"] and e.dev_p == out["metrics"]["report"]["net"]["p_one_sided"]
    assert e.val_mean_bp is not None and e.val_p_bh is not None and e.family_p is not None
    cls, why = LB.classify(e)
    assert cls in LB.P.CLASSES and why
    from strata.lab import stats as LS
    dsr = LS.program_deflated(reg, out["id"])
    assert reg.count() == 2 and dsr["n_trials"] == reg.trials() == 1  # development and validation of one configuration: one trial


def test_cross_symbol_transfer_is_recorded_as_trials_of_the_family(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    out = LR.transfer(SPEC, data, reg, "A", "f", symbols=("SPY", "QQQ", "IWM"))
    assert set(out) == {"SPY", "QQQ", "IWM"} and reg.count("f") == 3
    assert out["SPY"]["trades"] == out["QQQ"]["trades"] > 0
    assert [r["status"] for r in reg.rows()] == ["ok", "ok", "failed"]  # the fixture has no IWM bars: a failed trial, recorded


def test_running_the_kernel_directly_on_the_stored_history_is_refused_and_evaluate_returns_the_trades(data, tmp_path):
    stored = D.LabData(data.dates, data.n_minutes, data.vix_prev, data.symbols, "006073c4ed9624c4", {})  # not synthetic: as load() gives it
    s = St.normalise(SPEC)
    with pytest.raises(P.ProtocolError, match="record every evaluation"):
        St.run(s, stored, P.split_mask(stored.dates, "development"))
    reg = Registry(tmp_path / "lab")
    out = St.evaluate(SPEC, stored, registry=reg, team="A", family="f", full=False, trades=True)
    assert reg.count() == 1 and len(out["trades"]) == out["metrics"]["trades"] > 0
    t = out["trades"][0]
    assert t["entry_min"] == t["signal_min"] == 30 and t["exit_min"] == 330 and t["reason"] == "time"
    assert t["net_bp"] == pytest.approx(reg.vector(out["id"])[0][np.isfinite(reg.vector(out["id"])[0])][0], abs=1e-3)
    assert "trades" not in reg.get(out["id"])  # the registry keeps the vector, not the list


def test_running_the_kernel_directly_on_sessions_after_development_is_refused(data):
    s = St.normalise(SPEC)
    dev = P.split_mask(data.dates, "development")
    assert np.isfinite(St.run(s, data, dev)["net"][1.0]).sum() > 0
    with pytest.raises(P.ProtocolError, match="strategy.evaluate"):
        St.run(s, data, P.split_mask(data.dates, "validation"))
