"""plan/affected.py entries of the 7.2.4 pass (review2 E2-1, LEAD item 7 for users r1 A2) and review2 R2-4 (data stored since: the
sessions of the record's own price source). SYNTHETIC records and a SYNTHETIC store."""
from __future__ import annotations

from datetime import date

import polars as pl

from strata.plan import affected as AF


def _bt(engine: str, size: dict | None = None, costs: dict | None = None, trades: list | None = None, prices: str | None = None) -> dict:
    plan = {"kind": "backtest", "symbol": "SPY", "legs": [], "exits": {"stop_loss": {"percent": 100}}, "period": {}}
    if size:
        plan["size"] = size
    if costs is not None:
        plan["costs"] = costs
    rec = {"kind": "backtest", "symbol": "SPY", "engine_version": engine, "status": "confirmed", "plan": plan, "_trades": trades or []}
    if prices:
        rec["prices"] = {"used": prices}
        rec["period"] = {"tested": {"start": "2025-01-02", "end": "2025-12-12"}}
    return rec


STOP_SIZED = {"type": "risk_dollars", "value": 600, "basis": "stop_loss"}
SLIP = {"commission_per_contract": 0.65, "slippage_percent": 3.0, "slippage_dollars": 0.0}


def test_a_7_2_3_backtest_sized_by_the_loss_at_the_stop_with_slippage_is_told_its_sizes_were_too_large():
    AF.clear()
    said = AF.engine_reasons(_bt("7.2.3", STOP_SIZED, SLIP))
    assert any("its position sizes were too large (the loss at the stop left the slippage out); every dollar figure changes" in s
               for s in said), said


def test_sized_by_the_maximum_loss_or_at_zero_slippage_it_is_not():
    AF.clear()
    for rec in (_bt("7.2.3", {"type": "risk_dollars", "value": 600}, SLIP),
                _bt("7.2.3", STOP_SIZED, {"commission_per_contract": 0.65, "slippage_percent": 0.0, "slippage_dollars": 0.0})):
        assert not any("position sizes were too large" in s for s in AF.engine_reasons(rec))


def test_a_price_exit_without_a_record_of_its_timing_may_be_affected():
    AF.clear()
    rec = _bt("7.2.2", trades=[{"exit_reason": "stop_loss"}])
    said = AF.engine_reasons(rec)
    assert ("May be affected: before engine 7.2.3 a target or stop was held while a leg had no fresh trade, and the record does not say "
            "when its level was reached.") in said, said
    rec_ok = _bt("7.2.2", trades=[{"exit_reason": "time_exit"}])
    assert not any("when its level was reached" in s for s in AF.engine_reasons(rec_ok))


class _Store:
    """End-of-day quotes to 2025-12-12, intraday trades and daily bars to 2026-12-10 (the reviewer's sandbox shape)."""
    root = "synthetic-r2-4"

    def option_days(self, sym, obs=None, dataset=None):
        return [date(2026, 12, 10)] if obs == "trade" else [date(2025, 12, 11), date(2025, 12, 12)]

    def option_dataset(self, sym, obs, res=None):
        return object() if obs == "quote" else None

    def read_daily(self, sym):
        return pl.DataFrame({"date": [date(2025, 12, 12), date(2026, 12, 10)]})


def test_an_end_of_day_backtest_is_measured_against_the_end_of_day_quotes():
    AF.clear()
    rec = _bt("7.2.4", prices="end_of_day")
    assert AF.sessions_after(_Store(), rec, {"last": "2025-12-12", "open": True}) == 0  # before: 1 (the intraday 2026-12-10)
    intraday = _bt("7.2.4", prices="intraday")
    assert AF.sessions_after(_Store(), intraday, {"last": "2025-12-12", "open": True}) == 1
