"""V13 fix 3, review E2: a waiting exit that reaches the close of a leg's LAST session is that leg's settlement (ruling R1, amendment
A1), even when every leg printed in the session's last one-minute bar. The audit's scan for the first minute with a recent price for
every leg used to include the closing minute itself, expected a "delayed" exit at 16:00 priced from the 15:59 bars, and withheld a
correct run (found on SPY 2025-01-06: a 0DTE call spread, exit 15:59, the wing silent from 15:52).

SYNTHETIC fixture (tests/fix_a_fixture.py), every price chosen by hand. SPY flat at 499.90 all day; the index lists the calls 495..510
expiring that day. Sell the call at the money (500), buy the call 3 listed strikes above it (503). Entry 10:00, exit 15:59.
  500 call: bars ending 10:00 (1.00), 15:59 (0.10) and 16:00 (0.05)
  503 call: bars ending 10:00 (0.20), 15:52 (0.02) and 16:00 (0.01)
At 15:59 the 503 call's last trade is in the bar that started 15:51, 480 s old (over 300): the exit waits. The next minute is the close
of the session on which both legs expire, so both are settled against the close, 499.90: worthless. P&L by hand, no costs: sold for
1.00, bought for 0.20, a credit of 0.80 a unit, kept whole: +80.00.
"""
from __future__ import annotations

from datetime import date

import pytest

from tests import fix_a_fixture as fx

MON = date(2024, 3, 4)


def store(tmp_path):
    prints = [(MON, "10:00", 500, "C", MON, 1.00), (MON, "15:59", 500, "C", MON, 0.10), (MON, "16:00", 500, "C", MON, 0.05),
              (MON, "10:00", 503, "C", MON, 0.20), (MON, "15:52", 503, "C", MON, 0.02), (MON, "16:00", 503, "C", MON, 0.01)]
    listed = [(MON, k, "C", MON) for k in range(495, 511) if k not in (500, 503)]
    return fx.build(tmp_path, [MON], lambda d, i: 499.90, prints, listed=listed)


@pytest.mark.parametrize("plain", [False, True], ids=["fast_path", "plain_loop"])
def test_a_waiting_exit_that_reaches_the_close_of_the_expiration_is_settled_and_the_run_confirmed(tmp_path, monkeypatch, plain):
    if plain:
        monkeypatch.setenv("STRATA_ENGINE_PLAIN_LOOP", "1")
    else:
        monkeypatch.delenv("STRATA_ENGINE_PLAIN_LOOP", raising=False)
    legs = [{"id": "x", "side": "sell", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}},
            {"id": "w", "side": "buy", "right": "call", "strike": {"type": "from_leg", "leg": "x", "strikes": 3}, "expiration": {"days": 0}}]
    rec = fx.run(store(tmp_path), fx.plan(legs=legs, entry={"at": ["10:00"]}, exits={"time": "15:59"}), real_audit=True)
    (t,) = rec["_trades"]
    assert [l["strike"] for l in t["legs"]] == [500.0, 503.0]
    assert t["exit_kind"] == "settlement"
    assert t["exit_time"].endswith("T16:00:00-05:00")
    assert [l["exit_price"] for l in t["legs"]] == [0.0, 0.0]
    assert t["pnl"] == pytest.approx(80.0)
    assert rec["status"] == "confirmed", [(c["name"], c["examples"][:1]) for c in rec["check"]["checks"] if not c["ok"]]
