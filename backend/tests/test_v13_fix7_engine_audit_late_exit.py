"""Review2 E2-3 and E2-6 (engine 7.2.4): the audit's recomputation of the minute a late stop's condition was met.

SYNTHETIC: a hand-made trade record and hand-made minute prices (no store). One unit: a bought 495 put (recorded entry 2.00) and 100
shares (recorded entry 500.00), a stop at $30 a unit. The put stops printing at 09:35 (its later prices are its last known one).
"""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from strata.plan import audit as A, schema as S

NY = ZoneInfo("America/New_York")
D = date(2024, 11, 26)


def _ts(h: int, m: int) -> int:
    return int(datetime(D.year, D.month, D.day, h, m, tzinfo=NY).timestamp())


class _Data:
    """Minute prices: the put's last known price and whether it printed in the minutes before; the underlying's last price."""
    prices = "intraday"

    def __init__(self, put: dict[int, float], printed: set[int], spot: dict[int, float]):
        self.put, self.printed, self.spot_ = put, printed, spot

    def last_price(self, d, exp, k, right, minute):
        return self.put.get(minute)

    def price(self, d, exp, k, right, minute):
        return self.put.get(minute) if minute in self.printed else None

    def spot(self, d, minute):
        return self.spot_.get(minute)


def _plan() -> S.Backtest:
    return S.Backtest.model_validate({
        "kind": "backtest", "symbol": "SPY", "period": {"start": D.isoformat(), "end": D.isoformat()},
        "legs": [{"id": "lp", "side": "buy", "right": "put", "expiration": {"days": 0}, "strike": {"type": "atm"}}], "shares": 100,
        "entry": {"at": ["09:31"]}, "exits": {"stop_loss": {"dollars": 30}, "time": "15:30"},
        "costs": {"commission_per_contract": 0.0, "slippage_percent": 0.0, "slippage_dollars": 0.0}})


def _trade(cond: int, decided: int, waited: list[str]) -> dict:
    return {"id": 1, "units": 1, "trigger_basis": "recorded", "exit_reason": "stop_loss", "entry_ts": _ts(9, 31), "exit_ts": decided,
            "exit_requested_ts": cond,
            "price_exit": {"reason": "stop_loss", "condition_ts": cond, "decided_ts": decided, "late": True, "waited_for": waited},
            "legs": [{"id": "lp", "kind": "option", "side": "buy", "ratio": 1, "right": "P", "strike": 495.0, "expiration": D.isoformat(),
                      "price_source": "trade_print", "entry_print": 2.00, "entry_mid": 2.00, "entry_price": 2.00},
                     {"id": "_stock", "kind": "stock", "side": "buy", "ratio": 100, "entry_mid": 500.00, "entry_price": 500.00}]}


def test_the_shares_count_in_the_minute_a_late_stop_was_met():
    # 09:39: put 1.60 (-40) and shares 500.30 (+30): -10, not met. 09:40: put 1.40 (-60), shares 500.20 (+20): -40, met.
    # On the options alone 09:39 is already -40: the audit before 7.2.4 failed this right record ("already met at 09:39")
    m39, m40 = 9 * 60 + 39, 9 * 60 + 40
    data = _Data({m39: 1.60, m40: 1.40}, printed=set(), spot={m39: 500.30, m40: 500.20})
    probs, why = A._price_exit_timing(_plan(), _trade(_ts(9, 40), _ts(9, 50), ["495 put"]), data, True)
    assert why == "" and probs == [], probs


def test_a_wrong_minute_is_still_failed_with_the_shares_counted():
    # the record names 09:40, but at 09:39 the position is already -40 with the shares (put 1.50 -50, shares 500.10 +10)
    m39, m40 = 9 * 60 + 39, 9 * 60 + 40
    data = _Data({m39: 1.50, m40: 1.40}, printed=set(), spot={m39: 500.10, m40: 500.20})
    probs, _ = A._price_exit_timing(_plan(), _trade(_ts(9, 40), _ts(9, 50), ["495 put"]), data, True)
    assert any("already met" in p for p in probs), probs


def test_waited_for_may_name_a_leg_that_was_stale_later_in_the_wait_but_not_one_that_never_was():
    m40 = 9 * 60 + 40
    put = {m: 1.40 for m in range(m40 - 1, m40 + 15)}
    put[m40 - 1] = 1.80  # not met the minute before
    spot = {m: 500.00 for m in range(m40 - 1, m40 + 15)}
    data = _Data(put, printed=set(), spot=spot)
    ok, _ = A._price_exit_timing(_plan(), _trade(_ts(9, 40), _ts(9, 50), ["495 put"]), data, True)
    assert ok == [], ok
    bad, _ = A._price_exit_timing(_plan(), _trade(_ts(9, 40), _ts(9, 50), ["495 put", "500 call"]), data, True)
    assert any("500 call" in p and "recent trade at every minute" in p for p in bad), bad
