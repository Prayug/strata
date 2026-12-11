"""The comparison of stored backtests (strata.plan.compare) and the costs a result states (strata.plan.insight).

Hand-made, synthetic records. Pins down: the cost grid leaves a cell empty where the account, walked at THOSE costs, could not
have taken every recorded trade; a run that itself skipped entries for buying power is not recalculated; positions open together
count together; the pairs of one page are Holm-adjusted; a fixed difference on every session is not a test; the full scope's
largest fall is the result's own; one slippage definition for quote-priced trades; no "worst three" clause with three trades."""
from __future__ import annotations

import numpy as np
import pytest

from strata.plan import compare as C
from strata.plan import insight as I
from tests.test_v12_compare import _leg, _record, _trade


def _small_account(n: int = 20, capital: float = 1000.0) -> dict:
    """n losing trades on a $1,000 account, one contract bought at 2.00 and sold at 1.90 (-$10 each at no costs), $200 of
    buying power each: at its own costs the share stays under 25%; at $1.00 and 5% each loses about $31.50."""
    trades = [_trade(i + 1, f"2024-{1 + i // 28:02d}-{1 + i % 28:02d}", -10.0, legs=[_leg("buy", 2.00, 1.90)], max_risk=200.0, entry_cash=-200.0)
              for i in range(n)]
    rec = _record("small", trades, account={"capital": capital})
    rec["_raw"]["config"]["capital"]["initial_capital"] = capital
    return rec


def test_a_grid_cell_the_account_could_not_have_afforded_is_left_empty():
    rec = _small_account()
    assert C.recostable(rec)[0]
    g = C.cost_grid([rec])
    assert g["net"]["small"][0][0] == pytest.approx(-200.0)          # its own costs: the recorded trades
    assert g["net"]["small"][-1][-1] is None                        # $1.00 and 5%: the account falls under 4x the trade's buying power
    assert "new run" in g["empty"]["small"] and "empty" in g["how"]
    with pytest.raises(ValueError):
        C.recost(rec, 1.0, 5.0, 0.0)
    v = C.view([rec, _record("big", [_trade(1, "2024-01-01", 5.0)])], {"commission_per_contract": 1.0, "slippage_percent": 5.0})
    item = next(i for i in v["items"] if i["id"] == "small")
    assert not item["recosted"] and any("shown at its own costs" in n and "new run" in n for n in v["notes"])


def test_a_run_that_skipped_entries_for_buying_power_is_not_recalculated():
    rec = _record("a", [_trade(1, "2024-01-19", 10.0)])
    rec["entries"] = {"skipped": [{"reason": "the account did not have the buying power for it", "count": 3, "examples": []}]}
    ok, why = C.recostable(rec)
    assert not ok and "buying power" in why


def test_positions_open_together_count_together():
    # ten positions entered the same morning, each $3,000 of buying power on a $100,000 account: 30% together, 3% each
    trades = [_trade(1, "2024-01-19", 1.0, max_risk=3000.0, entry_ts=1705674900 + k, exit_ts=1705696200) for k in range(10)]
    ok, why = C.recostable(_record("a", trades))
    assert not ok and "positions open at one entry" in why


def test_pairs_of_twelve_noise_strategies_are_adjusted_for_the_number_of_pairs():
    rng = np.random.default_rng(12)
    days = [f"2024-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(250)]
    recs = []
    for k in range(12):
        trades = [_trade(i + 1, d, float(rng.normal(0, 100))) for i, d in enumerate(days)]
        recs.append(_record(f"r{k:02d}", trades))
    v = C.view(recs)
    assert len(v["pairs"]) == 66 and all("p_adjusted" in p for p in v["pairs"])
    raw = sum(1 for p in v["pairs"] if p["p_value"] < 0.05)
    called = sum(1 for p in v["pairs"] if "unlikely to be chance alone" in p["verdict"])
    assert called <= 1 and called <= raw
    assert any("66 pairs were tested" in n for n in v["notes"])
    lowest = min(v["pairs"], key=lambda p: p["p_value"])
    assert lowest["p_adjusted"] == pytest.approx(min(1.0, 66 * lowest["p_value"]))


def test_holm_matches_its_definition():
    assert C.holm([0.01, 0.04, None, 0.03]) == [pytest.approx(0.03), pytest.approx(0.06), None, pytest.approx(0.06)]


def test_a_difference_of_the_same_amount_every_session_is_not_a_chance_statement():
    a = {f"2024-02-{d:02d}": 10.0 + d % 3 for d in range(1, 29)}
    b = {d: v - 1.40 for d, v in a.items()}
    p = C.paired(a, b, "a", "b", "At $0.00", "At $0.70")
    assert p["t"] is None and p["p_value"] is None and p["same_every_session"]
    assert "fixed difference" in p["verdict"] and "chance alone" not in p["verdict"] and "unknown" not in p["verdict"]


def test_the_full_scope_shows_the_results_own_largest_fall():
    t1 = _trade(1, "2024-01-19", -300.0, exit_time="2024-01-22T10:00:00-05:00")
    t2 = _trade(2, "2024-01-22", 100.0)
    rec = _record("a", [t1, t2])
    rec["figures"]["max_drawdown_dollars"] = 345.0      # the account's own, day by day
    v = C.view([rec, _record("b", [_trade(1, "2024-01-19", 5.0)])])
    assert v["scopes"]["full"]["items"]["a"]["max_drawdown_dollars"] == 345.0
    assert v["scopes"]["full"]["items"]["a"]["drawdown_basis"] == "account"
    assert v["scopes"]["common"]["items"]["a"]["drawdown_basis"] == "entry_date"
    assert any("held past the session" in n for n in v["notes"])


def test_a_quote_priced_trade_has_one_cost_total():
    leg = {"id": "leg", "kind": "option", "right": "P", "side": "sell", "contracts": 1, "multiplier": 100.0, "price_source": "quote",
           "entry_bid": 1.00, "entry_ask": 1.10, "entry_price": 0.97, "exit_bid": 0.40, "exit_ask": 0.50, "exit_price": 0.515,
           "exit_reason": "time_exit"}
    # from the price taken: sold 0.03 under the bid, bought back 0.015 over the ask -> $4.50; from the middle: $8.00 + $6.50 = $14.50
    t = _trade(1, "2024-01-19", 44.1, legs=[leg], commissions=1.4, slippage=14.5)
    assert I.trade_slippage(t) == pytest.approx(4.5)
    assert I.costs([t])["slippage"] == pytest.approx(4.5)
    assert C.trade_row(t)["slippage"] == pytest.approx(4.5) and C.trade_row(t)["before_costs"] == pytest.approx(44.1 + 1.4 + 4.5)


def test_a_trade_whose_legs_carry_no_fills_keeps_its_stored_slippage():
    t = _trade(1, "2024-01-19", 10.0, slippage=3.0)
    assert I.trade_slippage(t) == 3.0


def test_three_trades_or_fewer_get_no_worst_three_clause():
    from tests.test_v12_insight import _backtest, _trade as _itrade
    for k in (2, 3):
        trades = [_itrade(i + 1, f"2024-01-{19 + i}", p) for i, p in enumerate([-100.0, 30.0, -20.0][:k])]
        texts = " ".join(f["text"] for f in I.backtest(_backtest(trades))["findings"])
        assert "three" not in texts.split("Of the summed")[0]
    trades = [_itrade(i + 1, f"2024-01-{19 + i}", p) for i, p in enumerate([-100.0, 30.0, -20.0, 5.0])]
    assert "without its worst three" in " ".join(f["text"] for f in I.backtest(_backtest(trades))["findings"])
