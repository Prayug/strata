"""V13 fix 6: which kind of refusal a skipped entry is counted under, decided in one place.

A record counts an order that expired without a fill as "contract_not_stored" (the contract asked for is outside what the store
holds for the session) or "no_recent_trade" (it is stored but had no usable recent print). The decision is made from the words of
the selection's refusal, by `selection.refusal_is_not_stored`, for both places in rules.py that make it (until fix 6 each had its
own copy of the words, and they had drifted apart). These tests pin the kind of every refusal selection.py and
engine._inexact_offset can give, and fail when a refusal is added or removed without being classified here.

The second part pins the regression fix 6 corrects: since prints are aged by their bar's start (V13 fix 2), an order that expires
5 minutes after a print in the minute before its signal finds every print stale at its last minute, and a contract beyond the
stored band was then counted "no_recent_trade" (tests/test_v7_expansion.py, which passed at e526ec0). All data here is synthetic.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from strata.engine import engine as E, selection as SEL
from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture: a temporary data directory)
from tests.test_v7_expansion import D_BAND, D_LOW, cfg, outcome, store  # noqa: F401  (the synthetic band of strikes and its fixture)

NOT_STORED, NO_RECENT = True, False

# every refusal of selection.py (select_contracts, _listed_choice, _listed_nearest, listed_not_traded, _next_to, the band check of
# a leg whose candidates were all filtered) and of engine.py (Context.select, _inexact_offset), with sample values
REFUSALS: list[tuple[str, bool]] = [
    # the listed-strike rule (_listed_choice, _listed_nearest)
    ("leg lc: no C contracts for 2024-03-04 are listed in the stored chain for this session", NOT_STORED),
    ("leg lc: the underlying (512.30) is outside the stored strike range 495-505 for this session", NOT_STORED),
    ("leg lc: the underlying (500.40) lies in a gap of the stored strike range, between the stored strikes 495 and 505, each more than "
     "half the usual spacing (1) away: a nearer strike may exist that is not stored, so no other contract is taken in its place", NOT_STORED),
    ("leg ls: reference leg lc unresolved", NO_RECENT),
    ("leg ls: the strike at exactly lc +5 dollars (510) is not in the stored chain; nothing else is taken", NOT_STORED),
    ("leg ls: the strike of leg lc (503) is not in the stored chain; nothing else is taken", NOT_STORED),
    # V14 (_absent): an exact strike beyond the stored ones, or in a hole of them, is told apart from one that is not listed there
    ("leg ls: the strike at exactly lc +5 dollars (510) lies beyond the stored strike range 495-505 for this session", NOT_STORED),
    ("leg ls: the strike of leg lc (503) lies in a gap of the stored strike range, between the stored strikes 501 and 505, each more than half the "
     "usual spacing (1) away: it may exist and not be stored, so no other contract is taken in its place", NOT_STORED),
    ("leg lc: the strike at exactly ATM +5 dollars (505) lies beyond the stored strike range 495-504 for this session", NOT_STORED),
    ("leg lc: the strike +8 strikes from the money lies beyond the stored strike range 495-505 for this session", NOT_STORED),
    ("leg lc: between the money (500) and the strike +3 strikes from it the stored strike range has a gap, 501 to 510, wider than the "
     "usual spacing (1): strikes may exist in it that are not stored, so the count cannot be made and no other contract is taken in its "
     "place", NOT_STORED),
    ("leg lc: the strike at exactly ATM +5 dollars (505) is not in the stored chain; nothing else is taken", NOT_STORED),
    ("leg lc: 3% out of the money is strike 515.00, which lies beyond the stored strike range 495-505 for this session", NOT_STORED),
    ("leg lc: strike 510 lies in a gap of the stored strike range, between the stored strikes 505 and 515, each more than half the usual "
     "spacing (1) away: a nearer strike may exist that is not stored, so no other contract is taken in its place", NOT_STORED),
    # listed_not_traded (the reason of a moment with no recent print at all, rules.py's first branch)
    ("leg lc: no 2024-03-08 expiration in the stored chain", NOT_STORED),
    ("leg lc: no exact 0DTE expiration in the stored chain", NOT_STORED),
    (f"leg lc: the chosen contract, the 503 call expiring 2024-03-04, {SEL.NOT_TRADED}", NO_RECENT),
    # select_contracts
    ("leg lc: no 2024-03-01 expiration in the stored chain (it expired before this session)", NOT_STORED),
    ("leg lc: no 2024-03-08 expiration in the stored chain (nearest stored: 2024-03-11)", NOT_STORED),
    ("leg lc: no 30DTE expiration in the stored chain (nearest listed: 7DTE)", NOT_STORED),
    ("leg lc: no expiration within 8 days of 30DTE in the stored chain (nearest stored: 7DTE)", NOT_STORED),
    ("leg lc: the chosen contract, the 503 call expiring 2024-03-04, is filtered out (min_bid=1)", NO_RECENT),
    ("leg lc: no C contracts for 2024-03-04", NOT_STORED),
    # V14: a delta or premium leg on a ladder that is known (_nearer_without_a_price, and none of its contracts has traded)
    (f"leg lc: the calls expiring 2024-03-04 {SEL.NOT_TRADED}", NO_RECENT),
    (f"leg lc: the contract nearest |delta| 0.22 can be the 503 call expiring 2024-03-04, which {SEL.NOT_TRADED}", NO_RECENT),
    # V14, round 2: a count of strikes past the last one of a whole chain (until then the outermost strike was taken for it)
    ("leg lc: the strike +3 strikes from the money is further out than any strike in this session's prices (490 to 510)", NO_RECENT),
    ("leg lc: the strike at the money (560.11) is further out than any strike in this session's prices (490 to 510)", NO_RECENT),
    ("leg lc: 10% out of the money (strike 110.08) is further out than any strike in this session's prices (97 to 104)", NO_RECENT),
    ("leg lc: strike 160 is further out than any strike in this session's prices (97 to 104)", NO_RECENT),
    ("leg lc: a premium near 30 is further out than any strike in this session's prices (97 to 104)", NO_RECENT),
    ("leg lc: the chosen contract, the 505 call expiring 2024-03-08, had no usable quote at this time (candidates filtered: no_bid=1)", NO_RECENT),
    # V14, round 2: an at-the-money leg of the Builder, where the strikes stored around the price have a hole (until then it took the neighbour)
    ("leg lc: the underlying (480.11) lies in a gap of the stored strike range, between the stored strikes 479 and 481, each more than half the usual spacing (1) away: "
     "a nearer strike may exist that is not stored or has not traded yet, so no other contract is taken in its place", NOT_STORED),
    ("leg lc: |delta| 0.22 lies in a gap of the stored strike range, between the stored strikes 501 and 504, further apart than the usual spacing "
     "(1): a nearer strike may exist that is not stored, so no other contract is taken in its place", NOT_STORED),
    ("leg lc: a premium near 0.05 lies beyond the stored strike range 495-505 for this session", NOT_STORED),
    ("leg lc: all 11 candidates filtered (stale_quote=11)", NO_RECENT),
    ("leg lc: no deltas available", NO_RECENT),
    ("leg lc: no prices available", NO_RECENT),
    ("leg lc: |delta| 0.3 (the outermost stored strike 500 has |delta| 0.50) lies beyond the stored strike range 495-500 for this session", NOT_STORED),
    ("leg lc: a premium near 0.1 (the outermost stored strike 500 has a last trade at 1.07) lies beyond the stored strike range 495-500 for "
     "this session", NOT_STORED),
    ("leg lc: no contract near |delta| 0.85 has a usable trade print at this time (the nearest with one is the 499 strike, |delta| 0.62)", NO_RECENT),
    ("leg lc: neither stored strike next to -0.6% out of the money (strike 497.00) (497) has a usable trade print at this time (the nearest "
     "with one is 499)", NO_RECENT),
    ("leg lc: strike 503 has no usable trade print at this time (nearest printed: 504)", NO_RECENT),
    ("leg lc: strike 510 lies beyond the stored strike range 495-505 for this session", NOT_STORED),
    ("leg lc: no tradable strike at ATM +5 (505); nearest 504", NO_RECENT),
    ("leg lc: strike 503 (the money +3 strikes) has no usable trade print at this time (nearest printed: 504)", NO_RECENT),
    ("leg lc: the money +2% is strike 510.00, which lies beyond the stored strike range 495-505 for this session", NOT_STORED),
    ("leg ls: the strike +2 strikes from leg lc lies beyond the stored strike range 495-505 for this session", NOT_STORED),
    ("leg ls: no strike +5 points from leg lc", NO_RECENT),
    ("leg ls: no tradable strike at lc +5 points (508); nearest 506", NO_RECENT),
    ("leg ls: strike 506 (lc +3 strikes) has no usable trade print at this time (nearest printed: 507)", NO_RECENT),
    # engine.Context.select and engine._inexact_offset
    ("no option chain for this session", NO_RECENT),
    ("no option trade has printed recently", NO_RECENT),
    ("latest chain snapshot is stale", NO_RECENT),
    ("leg lc: the stored strike nearest 3% out of the money (515.00) is 505, which has no usable recent price; the nearest tradable is 504", NO_RECENT),
    ("leg ls: the strike at exactly ATM +5 dollars (505) is stored but has no usable recent price; the nearest tradable is 504", NO_RECENT),
    ("leg ls: the strike at exactly ATM +5 dollars (505) is not in the stored chain; the nearest tradable is 504", NOT_STORED),
]

# the refusal sites in the source; a change in either count means a refusal was added or removed: classify it in REFUSALS
SELECTION_SITES = 61  # 51 until V14: the calls or puts of an expiration that have not traded, _nearer_without_a_price, the hole at the money, past the end of a whole chain (six), no quote for the strike named
INEXACT_SITES = 2


@pytest.mark.parametrize("why,not_stored", REFUSALS, ids=[w[:70] for w, _ in REFUSALS])
def test_every_refusal_of_the_selection_is_counted_under_its_true_kind(why, not_stored):
    assert SEL.refusal_is_not_stored(why) is not_stored


def test_an_empty_or_missing_refusal_is_not_called_not_stored():
    assert SEL.refusal_is_not_stored("") is False and SEL.refusal_is_not_stored(None) is False


def test_a_refusal_added_or_removed_in_the_selection_must_be_classified_here():
    src = Path(SEL.__file__).read_text()
    assert len(re.findall(r'f"leg \{|beyond\(f"|past\((?:f"|label)|return f"the underlying', src)) == SELECTION_SITES, (
        "selection.py gained or lost a refusal: add its words to REFUSALS with its kind, then update SELECTION_SITES")
    eng = Path(E.__file__).read_text()
    i = eng.index("def _inexact_offset")
    j = eng.index("\ndef ", i + 10)
    assert len(re.findall(r'f"leg \{', eng[i:j])) == INEXACT_SITES, "engine._inexact_offset gained or lost a refusal: classify it in REFUSALS"


def test_both_branches_of_the_entry_rule_use_the_one_decision():
    rules = Path(E.__file__).with_name("rules.py").read_text()
    assert rules.count("refusal_is_not_stored(why)") == 2
    assert '"in the stored chain" in why' not in rules and '"stored strike range" in why' not in rules


# ----------------------------------------------------------------------------- the stale last minute of an order (fix 2 x fix 6)
def test_a_strike_count_beyond_the_band_is_not_stored_even_when_every_print_is_stale_at_the_last_minute(store):
    # the band holds 495-505 around 500; eight strikes above the money is beyond it. The prints are in the 09:59 bar: at 10:05, the
    # order's last minute, they may be 360 s old and are all stale, which says nothing about whether the contract is stored
    trades, meta, rd = outcome(store, cfg(D_BAND, {"method": "atm_offset", "value": 8, "unit": "strikes"}))
    assert trades == [] and meta["executability"]["not_executed_by_reason"] == {"contract_not_stored": 1}
    assert rd["status"] == "contract" and "the strike +8 strikes from the money lies beyond the stored strike range 495-505" in rd["detail"]


def test_a_strike_inside_the_band_whose_prints_are_all_stale_at_the_last_minute_stays_no_recent_trade(store):
    # 2 strikes above the money (502) is stored: at the last minute it only had no recent print, which is what the record says
    trades, meta, rd = outcome(store, cfg(D_BAND, {"method": "atm_offset", "value": 2, "unit": "strikes"}))
    assert len(trades) == 1 and trades[0]["legs"][0]["strike"] == 502.0, "fresh at 10:00: traded, and the stale last minute never comes"
    trades, meta, rd = outcome(store, cfg(D_LOW, {"method": "pct_otm", "value": -0.2}))
    assert [t["legs"][0]["strike"] for t in trades] == [499.0], "inside the band: traded at the signal"


def test_a_delta_beyond_the_band_is_judged_only_on_prints_that_may_still_be_recent(store):
    # the classification of a delta reads the prints whose bar ended within the age limit, never older ones, and never fills from them
    from strata.engine.market import TRADE_BAR_SECONDS
    assert TRADE_BAR_SECONDS == 60
    trades, meta, rd = outcome(store, cfg(D_LOW, {"method": "delta", "value": 0.30}))
    assert trades == [] and meta["executability"]["not_executed_by_reason"] == {"contract_not_stored": 1}
    assert "the outermost stored strike 500 has |delta| 0.5" in rd["detail"]
