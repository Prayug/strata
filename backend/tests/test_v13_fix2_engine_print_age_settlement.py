"""V13 fix wave 2 (recompute-backtests-1 and -2), on SYNTHETIC hand-built stores (tests/fix_a_fixture.py; nothing here is market
data), each run with the plan audit stubbed and with the real one, which recomputes the same thing on its own:

- a one-minute option trade bar is stamped by its END, and its trade may have printed anywhere in the minute before it. "A trade at
  most 300 seconds old" is the bar's START at most 300 s before the moment: the bar that ended exactly 300 s before holds a trade
  301-360 s old and is not a recent price (it used to be accepted and described as 5 minutes old);
- official closes stored as float32 (218.00999450683594 for 218.01) are rounded to the cent: a $0.01 settlement is paid as $0.01,
  not as worthless (it used to settle at 0.00, and the audit then disagreed with the engine).
"""
from __future__ import annotations

from datetime import date

import numpy as np
import polars as pl
import pytest

from tests import fix_a_fixture as fx

MON, TUE = date(2024, 3, 4), date(2024, 3, 5)


def _entry_plan(at: str) -> object:
    leg = {"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"sessions": 1}}
    return fx.plan(legs=[leg], entry={"at": [at], "max_open": 1}, exits={"time": "10:00", "sessions_later": 1},
                   period={"start": "2024-03-04", "end": "2024-03-04"})


@pytest.mark.parametrize("real_audit", [False, True])
def test_an_entry_does_not_use_a_trade_bar_that_started_more_than_300_s_before(tmp_path, real_audit):
    # the 500 call's only print before 10:00 is the bar 09:54-09:55: its trade is 301-360 s old at 10:00
    prints = [(MON, "09:55", 500, "C", TUE, 1.00), (TUE, "10:00", 500, "C", TUE, 2.00)]
    st = fx.build(tmp_path, [MON, TUE], lambda d, i: 500.0, prints)
    rec = fx.run(st, _entry_plan("10:00"), real_audit=real_audit)
    # no trade: the entry had no recent price (before the fix it was filled at 1.00 from that bar, "300 s old")
    assert rec["status"] == "empty" and not rec.get("_trades")


@pytest.mark.parametrize("real_audit", [False, True])
def test_an_entry_uses_the_trade_bar_that_started_300_s_before(tmp_path, real_audit):
    # the bar 09:55-09:56: its trade printed 240-300 s before 10:00, within the limit; the recorded age counts from the bar's end
    prints = [(MON, "09:56", 500, "C", TUE, 1.00), (TUE, "10:00", 500, "C", TUE, 2.00)]
    st = fx.build(tmp_path, [MON, TUE], lambda d, i: 500.0, prints)
    rec = fx.run(st, _entry_plan("10:00"), real_audit=real_audit)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    (t,) = rec["_trades"]
    leg = t["legs"][0]
    assert leg["entry_price"] == pytest.approx(1.00) and leg["entry_print_age_seconds"] == 240


@pytest.mark.parametrize("real_audit", [False, True])
def test_an_exit_waits_for_a_trade_at_most_300_s_old(tmp_path, real_audit):
    # bought at Monday's close at 1.00; Tuesday's exit at 10:00 finds only the bar 09:54-09:55 (a trade 301-360 s old): it waits for
    # the next print, the bar ending 10:20, instead of closing at 10:00 from a trade "5 minutes old"
    prints = [(MON, "16:00", 500, "C", TUE, 1.00), (TUE, "09:55", 500, "C", TUE, 2.00), (TUE, "10:20", 500, "C", TUE, 3.00)]
    st = fx.build(tmp_path, [MON, TUE], lambda d, i: 500.0, prints)
    rec = fx.run(st, _entry_plan("close"), real_audit=real_audit)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    (t,) = rec["_trades"]
    assert t["legs"][0]["exit_price"] == pytest.approx(3.00)
    assert t["exit_kind"] == "delayed"


def _float32_close(st, d: date, close: float) -> None:
    df = st.read_daily("SPY").select("date", "open", "high", "low", "close", "volume")
    noisy = float(np.float32(close))
    assert noisy != close  # the fixture really carries float32 noise (218.01 -> 218.00999450683594)
    df = df.with_columns(pl.when(pl.col("date") == d).then(pl.lit(noisy)).otherwise(pl.col("close")).alias("close"))
    st.write_daily("SPY", df.filter(pl.col("date") == d))


@pytest.mark.parametrize("real_audit", [False, True])
def test_a_one_cent_settlement_against_a_float32_close_is_paid_one_cent(tmp_path, real_audit):
    # a 218 call bought at 15:50 for 0.33 and held to its expiration that day; the official close is 218.01 stored as float32
    st = fx.build(tmp_path, [MON], lambda d, i: 218.0, [(MON, "15:50", 218, "C", MON, 0.33)])
    _float32_close(st, MON, 218.01)
    leg = {"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"sessions": 0}}
    p = fx.plan(legs=[leg], entry={"at": ["15:50"], "max_open": 1}, exits={"hold_to_expiration": True}, period={"start": "2024-03-04", "end": "2024-03-04"})
    rec = fx.run(st, p, real_audit=real_audit)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    (t,) = rec["_trades"]
    assert t["legs"][0]["exit_price"] == pytest.approx(0.01, abs=1e-9)
    assert t["pnl"] == pytest.approx(-32.0)
