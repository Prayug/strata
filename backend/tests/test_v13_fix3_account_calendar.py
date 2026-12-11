"""V13 fix3 (review lab-account M3): with max_calendar_days in the rules the Monte Carlo methods keep calendar time, so the
days without trades are drawn too. Every path here is SYNTHETIC: +$300 on every Monday from 2024-01-01, nothing else."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from strata.account.montecarlo import monte_carlo
from strata.account.passrate import pass_rate

S = 50000
MONDAYS = [date(2024, 1, 1) + timedelta(days=7 * i) for i in range(100)]  # synthetic: 100 Mondays, the last 2025-11-24


def trade(d: date, pnl: float) -> dict:
    return {"entry_time": datetime(d.year, d.month, d.day, 14, tzinfo=timezone.utc).isoformat(),
            "exit_time": datetime(d.year, d.month, d.day, 15, tzinfo=timezone.utc).isoformat(),
            "trade_date": d.isoformat(), "pnl": pnl, "costs": 0, "contracts": 1, "mae": 0.0, "mfe": pnl}


WEEKLY = [trade(d, 300.0) for d in MONDAYS]
CAL = {"starting_balance": S, "profit_target": 3000, "max_calendar_days": 30, "drawdown": {"kind": "static", "amount": 2000}}


def test_history_says_no_start_can_pass_within_30_calendar_days():
    # by hand: 10 winning Mondays are needed, and ten consecutive Mondays span 63 days after the first: more than 30
    h = pass_rate(CAL, WEEKLY)
    assert h["conservative"]["pass_rate_percent"] == 0.0
    assert set(h["failed_by_rule"]) == {"max_calendar_days"}


def test_block_days_draws_the_days_without_trades_so_the_calendar_limit_bites():
    # the old code drew only the 100 traded days as consecutive weekdays and passed every account (pass 100.0)
    m = monte_carlo(CAL, WEEKLY, method="block_days", block_days=5, n_sims=400, horizon_days=120, seed=3)
    # by hand: weekdays from 2024-01-01 to 2025-11-24 = 99 weeks x 5 + 1 = 496; 396 of them without a trade. Any 5 consecutive weekdays of
    # that history hold exactly one Monday, and 30 calendar days from a Monday hold 22 weekdays, so at most 5 trades = $1,500 < $3,000
    assert m["history"]["sessions_drawn_from"] == 496
    assert m["history"]["sessions_without_trades"] == 396
    assert m["conservative"]["pass_percent"] == 0.0
    assert m["conservative"]["failed_by_rule"] == {"max_calendar_days": 400}
    assert any("without trades included" in a for a in m["assumptions"])


def test_iid_trades_draws_zero_counts_for_the_days_without_trades():
    m = monte_carlo(CAL, WEEKLY, method="iid_trades", n_sims=2000, horizon_days=120, seed=3)
    assert m["status"] == "ok" and m["iid_appropriate"] is True  # identical trades: nothing to measure as dependence
    # by hand: a day trades with probability 100/496; passing needs 10 trades in 22 weekdays: P(Bin(22, 0.2016) >= 10) is about 0.0006,
    # so of 2,000 accounts about 1 passes (the old code drew a trade every day and passed all of them)
    assert m["conservative"]["pass_percent"] < 1.0
    assert any("days without trades (0) included" in a for a in m["assumptions"])


def test_without_a_calendar_rule_the_days_without_trades_are_still_left_out():
    rules = {k: v for k, v in CAL.items() if k != "max_calendar_days"}
    m = monte_carlo(rules, WEEKLY, method="block_days", block_days=5, n_sims=200, horizon_days=60, seed=3)
    assert "sessions_drawn_from" not in m["history"]
    # 10 consecutive winning trades on consecutive simulated days: every account passes on its 10th trading day
    assert m["conservative"]["pass_percent"] == 100.0
    assert m["conservative"]["trading_days_to_pass"]["p50"] == 10.0


def test_parametric_under_a_calendar_rule_states_that_it_trades_every_weekday():
    m = monte_carlo(CAL, method="parametric", win_rate=0.6, avg_win=300, avg_loss=300, n_sims=100, horizon_days=60, seed=3)
    assert any("trades on every weekday" in a for a in m["assumptions"])
