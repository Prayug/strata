"""V13 fix 3, review E1: a hole in the LISTED strike ladder (strikes the index names for the session, expiration and right) is never
filled with the nearest stored strike. The usual spacing of a ladder is the median distance between neighbouring listed strikes; the
money, a fixed strike and a percentage out of the money need a listed strike within half of it, and a count of strikes may not cross
two neighbours further apart than it. Otherwise the moment is skipped (STRIKE_IN_GAP since fix 4), never traded at a strike
far from the one asked for. The audit applies the same written rule on its own (it must reject such a trade made by an engine without
the rule), on every trade.

SYNTHETIC fixture (tests/fix_a_fixture.py): every price chosen by hand. The index lists the calls 500..510 and 515 for the session, a
hole at 511-514, the shape the real index has (SPY 2025-04-10: calls 490-496 then 524-566). Usual spacing 1, so half of it is 0.50.
"""
from __future__ import annotations

from datetime import date

import pytest

from strata.engine import selection as SEL
from strata.plan import audit as A
from strata.plan.backtest import STRIKE_IN_GAP
from tests import fix_a_fixture as fx

MON = date(2024, 3, 4)
LADDER = list(range(500, 511)) + [515]


def store(tmp_path, spot: float):
    # every listed call prints at 09:35 and at 15:00 (bars ending then), so a chosen contract always has a recent price: the only
    # reason a moment can be skipped is the ladder itself. Entry 09:35, exit 15:00; the underlying is flat at `spot`
    prints = [(MON, "09:35", k, "C", MON, 1.00) for k in LADDER] + [(MON, "15:00", k, "C", MON, 1.10) for k in LADDER]
    return fx.build(tmp_path, [MON], lambda d, i: spot, prints)


def run(tmp_path, spot, legs, plain, monkeypatch):
    if plain:
        monkeypatch.setenv("STRATA_ENGINE_PLAIN_LOOP", "1")
    else:
        monkeypatch.delenv("STRATA_ENGINE_PLAIN_LOOP", raising=False)
    return fx.run(store(tmp_path, spot), fx.plan(legs=legs, entry={"at": ["09:35"]}, exits={"time": "15:00"}), real_audit=True)


def leg(strike, id_="c"):
    return {"id": id_, "side": "buy", "right": "call", "strike": strike, "expiration": {"days": 0}}


# (label, underlying, legs). Hand-worked: what the old rule took is in the comment; the right answer is no trade
IN_HOLE = [
    # the money 512.60: nearest listed 515 (2.40 away) and 510 (2.60 away), both further than 0.50: the 513 call is the money (old: 515)
    ("at the money", 512.60, [leg({"type": "atm"})]),
    ("fixed 512", 500.0, [leg({"type": "fixed", "strike": 512})]),          # old: 510 (2.00 away; 515 is 3.00)
    ("fixed 513", 500.0, [leg({"type": "fixed", "strike": 513})]),          # old: 515 (2.00 away; 510 is 3.00)
    ("2.4% out of the money", 500.0, [leg({"type": "percent_otm", "percent": 2.4})]),  # target 512.00; old: 510
    # the money 505; +6 listed strikes counts 506 507 508 509 510 515 across the 510-515 gap (old: 515, which is 10 strikes up)
    ("the money +6 strikes", 505.0, [leg({"type": "atm", "strikes": 6})]),
    # leg x at the money 508; w is x +3 strikes: 509 510 515 across the gap (old: 515)
    ("leg +3 strikes", 508.0, [leg({"type": "atm"}, "x"), leg({"type": "from_leg", "leg": "x", "strikes": 3}, "w")]),
]

# controls on the same ladder: the strike asked for is listed (or within half the usual spacing of the target)
LISTED = [
    ("at the money", 510.40, [leg({"type": "atm"})], [510.0]),              # 510 is 0.40 away
    ("at the money on a tie", 500.50, [leg({"type": "atm"})], [500.0]),     # 0.50 from 500 and 501: the lower one, as before
    ("fixed 510", 500.0, [leg({"type": "fixed", "strike": 510})], [510.0]),
    ("2% out of the money", 500.0, [leg({"type": "percent_otm", "percent": 2})], [510.0]),  # target 510.00
    ("the money +5 strikes", 505.0, [leg({"type": "atm", "strikes": 5})], [510.0]),
    ("strikes above the hole", 515.20, [leg({"type": "atm"})], [515.0]),    # 515 is 0.20 away: the gap lies below it, not crossed
    ("leg +2 strikes", 508.0, [leg({"type": "atm"}, "x"), leg({"type": "from_leg", "leg": "x", "strikes": 2}, "w")], [508.0, 510.0]),
]


@pytest.mark.parametrize("plain", [False, True], ids=["fast_path", "plain_loop"])
@pytest.mark.parametrize("label,spot,legs", IN_HOLE, ids=[c[0] for c in IN_HOLE])
def test_a_strike_inside_a_hole_of_the_listed_ladder_is_not_stored_and_no_neighbour_is_traded(tmp_path, monkeypatch, plain, label, spot, legs):
    rec = run(tmp_path, spot, legs, plain, monkeypatch)
    assert not rec.get("_trades"), [(t["legs"][0]["strike"], t["entry_spot"]) for t in rec["_trades"]]
    assert rec["status"] == "empty"
    # V13 fix 4 (the lead's ruling): a hole has its own reason, which says a nearer strike may exist that is not stored
    assert [(s["reason"], s["count"]) for s in rec["entries"]["skipped"]] == [(STRIKE_IN_GAP, 1)]
    assert rec["coverage"]["entries_strike_not_stored"] == 1


@pytest.mark.parametrize("plain", [False, True], ids=["fast_path", "plain_loop"])
@pytest.mark.parametrize("label,spot,legs,strikes", LISTED, ids=[c[0] for c in LISTED])
def test_a_strike_the_ladder_shows_is_still_traded_and_confirmed(tmp_path, monkeypatch, plain, label, spot, legs, strikes):
    rec = run(tmp_path, spot, legs, plain, monkeypatch)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    (t,) = rec["_trades"]
    assert [l["strike"] for l in t["legs"]] == strikes


@pytest.mark.parametrize("label,spot,legs", IN_HOLE, ids=[c[0] for c in IN_HOLE])
def test_the_audit_rejects_a_trade_taken_inside_a_hole_by_an_engine_without_the_rule(tmp_path, monkeypatch, label, spot, legs):
    # the engine's half of the rule switched off (the engine before this fix): the audit's own half must find the trade on its own
    monkeypatch.setattr(SEL, "_in_hole", lambda *a: None)
    monkeypatch.setattr(SEL, "_gap_between", lambda *a: None)
    rec = run(tmp_path, spot, legs, False, monkeypatch)
    assert rec.get("_trades"), "the engine without the rule should have traded the neighbour"
    assert rec["status"] == "withheld"
    bad = {c["name"]: c for c in rec["check"]["checks"] if not c["ok"]}
    assert "strikes" in bad and "review E1" in " ".join(bad["strikes"]["examples"]), bad


def test_the_audit_checks_the_hole_on_trades_outside_its_price_sample(tmp_path, monkeypatch):
    # no trade is in the price sample: the hole is still found (it needs the index and the underlying only)
    monkeypatch.setattr(SEL, "_in_hole", lambda *a: None)
    monkeypatch.setattr(A, "SAMPLE", 0)
    rec = run(tmp_path, 512.60, [leg({"type": "atm"})], False, monkeypatch)
    (t,) = rec["_trades"]
    assert t["legs"][0]["strike"] == 515.0  # the old rule's neighbour
    assert rec["status"] == "withheld"
    bad = {c["name"]: c for c in rec["check"]["checks"] if not c["ok"]}
    assert "strikes" in bad and "the strike at the money is not stored" in " ".join(bad["strikes"]["examples"])


def test_the_usual_spacing_and_the_hole_by_hand():
    import numpy as np
    lk = np.array(LADDER, dtype=float)
    assert SEL._ladder_step(lk) == 1.0                       # eleven gaps of 1 and one of 5: the median is 1
    assert SEL._in_hole(lk, 512.6, 1.0) == (510.0, 515.0)
    assert SEL._in_hole(lk, 514.4, 1.0) == (510.0, 515.0)    # 0.60 from 515, 4.40 from 510
    assert SEL._in_hole(lk, 514.5, 1.0) is None               # 0.50 from 515: the 515 call is the strike asked for
    assert SEL._in_hole(lk, 510.5, 1.0) is None               # exactly half the spacing from 510: a tie, as on a full ladder
    assert SEL._gap_between(lk, 5, 11, 1.0) == (510.0, 515.0)
    assert SEL._gap_between(lk, 5, 10, 1.0) is None
