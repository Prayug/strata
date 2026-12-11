"""A custom signal that is honest on development must also be evaluable on validation (and holdout).

Defect fixed 2026-12-11: `strategy.check_custom` compared the signal rerun on a cut history (unmasked) with the TRADED signal,
which the split mask had set to "no trade" on every earlier session the validation view keeps for trailing windows. Every
custom signal that traded at all before the split was therefore refused as "reads the future" on validation, and six
candidates of the V13 programme lost their validation that way. The data here are SYNTHETIC (a seeded random walk).
"""
from __future__ import annotations

import numpy as np
import pytest

from strata.lab import data as D
from strata.lab import protocol as P
from strata.lab import strategy as St
from strata.lab.registry import Registry


def _calendar() -> list[str]:
    """Weekdays from 2021-11-01 to 2025-02-28: the end of development, all of validation, the start of holdout."""
    return [str(d) for d in np.arange(np.datetime64("2021-11-01"), np.datetime64("2025-03-01")) if np.is_busday(d)]


@pytest.fixture(scope="module")
def data():
    dates = _calendar()
    rng = np.random.default_rng(17)
    c = 100 * np.exp(np.cumsum(rng.normal(0.00002, 0.0007, (len(dates), D.MINUTES)), axis=1))
    o = np.concatenate([c[:, :1], c[:, :-1]], axis=1)
    b = np.stack([o, np.maximum(o, c) * 1.0003, np.minimum(o, c) * 0.9997, c, np.full_like(c, 1000.0)])
    return D.from_arrays(dates, {"SPY": b, "QQQ": b * 3.0}, label="synthetic fix4 custom-validation fixture")


@St.register_signal("fix4_first_half_hour")
def _honest(d, sym, params):
    b = d.symbols[sym]
    up = b.close[:, 29] > b.open[:, 0]  # known at 10:00
    return np.where(up, 30, -1), np.ones(len(d), int)


@St.register_signal("fix4_peeks_at_the_close")
def _peek(d, sym, params):
    b = d.symbols[sym]
    up = b.close[:, 389] > b.open[:, 0]  # the session's own close: not known at 10:00
    return np.where(up, 30, -1), np.ones(len(d), int)


HONEST = {"symbol": "SPY", "entry": {"type": "custom", "name": "fix4_first_half_hour"}, "direction": "long", "exit": {"at": "15:00"}}
PEEK = {**HONEST, "entry": {"type": "custom", "name": "fix4_peeks_at_the_close"}}


def test_an_honest_custom_signal_registered_on_development_is_evaluated_on_validation(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    dev = St.evaluate(HONEST, data, registry=reg, team="T", family="f", full=False)
    assert dev["status"] == "ok" and dev["lookahead_check"]["passed"]
    reg.register_candidate("f", HONEST, "T")
    val = St.evaluate(HONEST, data, "validation", registry=reg, team="T", family="f", full=False)
    assert val["status"] == "ok" and val["lookahead_check"]["passed"] and val["metrics"]["trades"] > 0
    assert val["lookahead_check"]["changed_after_cut"] == [] and reg.accesses()[-1]["outcome"] == "allowed"


def test_the_check_ignores_sessions_the_split_mask_removed_but_still_catches_a_signal_that_reads_the_future(data):
    v, mask = P.view(data, "validation")
    ent, dirn = (np.asarray(a) for a in St.CUSTOM["fix4_first_half_hour"](v, "SPY", {}))
    traded = np.where(mask, ent, -1)  # what `evaluate` passes: no trade on the earlier sessions kept for trailing windows
    assert (ent[~mask] >= 0).any()  # the old comparison failed exactly on these sessions
    assert St.check_custom(HONEST, v, traded, np.where(traded >= 0, dirn, 0))["passed"]
    pe, pd = (np.asarray(a) for a in St.CUSTOM["fix4_peeks_at_the_close"](v, "SPY", {}))
    pt = np.where(mask, pe, -1)
    assert not St.check_custom(PEEK, v, pt, np.where(pt >= 0, pd, 0))["passed"]


def test_a_custom_signal_that_reads_the_future_is_still_refused_on_validation(data, tmp_path):
    reg = Registry(tmp_path / "lab")
    # registered on development through the grid path, which does not run the check; validation must still refuse it
    reg.record([{"team": "T", "family": "g", "role": "research", "split": "development", "asset": "underlying", "spec": St.normalise(PEEK),
                 "spec_hash": __import__("strata.lab.registry", fromlist=["spec_hash"]).spec_hash(St.normalise(PEEK)), "candidate": None,
                 "data_fingerprint": data.fingerprint, "protocol": P.fingerprint(), "code": "test", "note": "", "kind": "single", "status": "ok",
                 "metrics": {"trades": 200, "mean_bp": 1.0}}], np.zeros((1, 2, 3)))
    reg.register_candidate("g", PEEK, "T")
    with pytest.raises(P.ProtocolError, match="reads the future"):
        St.evaluate(PEEK, data, "validation", registry=reg, team="T", family="g", full=False)
    assert reg.rows()[-1]["status"] == "failed" and reg.accesses()[-1]["outcome"] == "aborted"
