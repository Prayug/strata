"""V13 fix (verification-claims-3): an entry whose strike lies outside the strikes downloaded for the session is named as a gap of the
store, counted in the coverage block, and said in a note and in the headline; it used to read "no strike near enough" while the coverage
check said every contract-day was in the index. SYNTHETIC fixture: every price is chosen by hand.
"""
from __future__ import annotations

from datetime import date

from strata.core import calendar as cal
from strata.plan import backtest as B
from tests import fix_a_fixture as fx

DAYS = cal.trading_days(date(2024, 3, 4), date(2024, 3, 6))


def test_a_moment_whose_at_the_money_strike_was_never_downloaded_is_named_as_a_store_gap(tmp_path):
    # SPY stays at 500. Mon and Wed: the 500 call is stored. Tue: only the 510-520 calls were downloaded (a band around an earlier price)
    prints = []
    for d in DAYS:
        strikes = (510, 515, 520) if d == DAYS[1] else (495, 500, 505)
        for k in strikes:
            prints += [(d, "10:00", k, "C", d, 2.00), (d, "15:00", k, "C", d, 2.50)]
    st = fx.build(tmp_path, DAYS, lambda d, i: 500.0, prints)
    leg = {"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}
    p = fx.plan(legs=[leg], entry={"at": ["10:00"]}, exits={"time": "15:00"}, period={"start": DAYS[0].isoformat(), "end": DAYS[-1].isoformat()})
    rec = fx.run(st, p, real_audit=True)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    assert sorted(t["entry_date"] for t in rec["_trades"]) == [DAYS[0].isoformat(), DAYS[2].isoformat()]
    reasons = {s["reason"]: s["examples"] for s in rec["entries"]["skipped"]}
    assert reasons == {B.STRIKE_NOT_STORED: [DAYS[1].isoformat()]}
    assert "no strike near enough" not in reasons
    assert rec["coverage"]["entries_strike_not_stored"] == 1
    cov = next(c for c in rec["check"]["checks"] if c["name"] == "coverage")
    assert "never downloaded" in cov["detail"]
    assert any("outside the strikes stored for that session" in n for n in rec["notes"])
    assert "1 entry moment was left out because the strike asked for was never downloaded" in rec["headline"]


def test_the_engine_reason_of_a_strike_outside_the_stored_range_gets_the_store_gap_words():
    why = "leg c: the underlying (557.30) is outside the stored strike range 558-594 for this session - the required contract is not in the stored trade data"
    assert B.plain_reason("contract_not_stored", why, 1) == B.STRIKE_NOT_STORED
    # a strike that is simply not listed at that distance keeps its words
    assert B.plain_reason("contract_not_stored", "leg c: the strike at exactly ATM +3 dollars (503) is not in the stored chain; nothing else is taken", 1) \
        == "no strike near enough"
