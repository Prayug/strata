"""V13 fix (backtest-engine-5): an option trade bar that STARTS at or after the session close (options trade until 16:15) is not a
price of the session; it used to be clamped to end at the close and used as the price there with an age of 0 s. SYNTHETIC fixture.
"""
from __future__ import annotations

from datetime import date

import pytest

from tests import fix_a_fixture as fx

MON, TUE = date(2024, 3, 4), date(2024, 3, 5)


@pytest.mark.parametrize("real_audit", [False, True])
def test_a_bar_stamped_after_the_close_is_not_the_price_at_the_close(tmp_path, real_audit):
    # the 500 call prints 1.00 in the bar ending 16:00, then 3.00 in a bar stamped 16:05 (after the close); 2.00 at 10:00 on Tuesday
    prints = [(MON, "16:00", 500, "C", TUE, 1.00), (MON, "16:06", 500, "C", TUE, 3.00), (TUE, "10:00", 500, "C", TUE, 2.00)]
    st = fx.build(tmp_path, [MON, TUE], lambda d, i: 500.0, prints)
    leg = {"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"sessions": 1}}
    p = fx.plan(legs=[leg], entry={"at": ["close"], "max_open": 1}, exits={"time": "10:00", "sessions_later": 1}, period={"start": "2024-03-04", "end": "2024-03-04"})
    rec = fx.run(st, p, real_audit=real_audit)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    (t,) = rec["_trades"]
    assert t["legs"][0]["entry_price"] == pytest.approx(1.00) and t["legs"][0]["exit_price"] == pytest.approx(2.00)
    assert t["pnl"] == pytest.approx(100.0)
