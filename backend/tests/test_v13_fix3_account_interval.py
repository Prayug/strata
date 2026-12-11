"""V13 fix3 (review lab-account L1, L2). L1: when every resolved start ends the same way the pass-rate interval is a one-sided
bound from the number of independent blocks, not a point. L2: dependence in the SIZE of results is measured before
independent resampling. Every path here is SYNTHETIC."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest

from strata.account.montecarlo import dependence, monte_carlo
from strata.account.passrate import pass_rate
from strata.account.simulate import compile_path

S = 50000


def path_of(pnls: list[float], first: date = date(2023, 1, 2)) -> list[dict]:
    out = []
    for i, x in enumerate(pnls):
        d = first + timedelta(days=i)
        out.append({"entry_time": datetime(d.year, d.month, d.day, 14, tzinfo=timezone.utc).isoformat(),
                    "exit_time": datetime(d.year, d.month, d.day, 15, tzinfo=timezone.utc).isoformat(),
                    "trade_date": d.isoformat(), "pnl": float(x), "contracts": 1, "mae": min(0.0, float(x)), "mfe": max(0.0, float(x))})
    return out


def test_all_passed_gives_a_one_sided_lower_bound_from_the_blocks():
    # synthetic: +1,000 every day, target 1,000: each of the 30 starts passes on its first day. Blocks of 5 -> 30 / 5 = 6 pieces;
    # by hand 0.05 ** (1/6) = exp(ln 0.05 / 6) = exp(-0.49929) = 0.60696 -> [60.70, 100]. The old code gave [100, 100].
    h = pass_rate({"starting_balance": S, "profit_target": 1000}, path_of([1000.0] * 30), block_days=5)
    iv = h["interval_95"]
    assert h["conservative"]["pass_rate_percent"] == 100.0
    assert iv["low_percent"] == pytest.approx(60.70, abs=0.005) and iv["high_percent"] == 100.0
    assert "one-sided" in iv["method"]


def test_all_failed_gives_a_one_sided_upper_bound_from_the_blocks():
    # synthetic: -3,000 every day under a static drawdown of 2,000: each start fails on its first day -> [0, 100 - 60.70] = [0, 39.30]
    h = pass_rate({"starting_balance": S, "profit_target": 1000, "drawdown": {"kind": "static", "amount": 2000}}, path_of([-3000.0] * 30), block_days=5)
    iv = h["interval_95"]
    assert h["conservative"]["pass_rate_percent"] == 0.0
    assert iv["low_percent"] == 0.0 and iv["high_percent"] == pytest.approx(39.30, abs=0.005)


def regime(seed: int, n: int = 500) -> list[float]:
    """The reviewer's generator (synthetic): independent signs (55% wins), sizes 80 in calm spells and 900 in wild ones."""
    rng = np.random.default_rng(seed)
    wild, out = False, []
    for _ in range(n):
        if rng.random() < (0.10 if wild else 0.03):
            wild = not wild
        out.append(float((1 if rng.random() < 0.55 else -1) * (900 if wild else 80)))
    return out


@pytest.mark.parametrize("seed", [4, 5, 9, 11])
def test_spells_of_large_results_are_material_and_refuse_iid(seed):
    # seeds the old four measurements called "not material" (iid_appropriate True); |pnl| lag-1 autocorrelation 0.82 to 0.91
    pn = regime(seed)
    d = dependence(compile_path(path_of(pn)))
    a = np.abs(np.array(pn))
    a = a - a.mean()
    by_hand = float(a[:-1] @ a[1:] / (a @ a))  # one trade a day: |daily P&L| is |trade P&L|
    assert by_hand > 0.8
    assert d["abs_daily_pnl_autocorrelation"][0] == pytest.approx(by_hand, abs=1e-4)
    assert d["abs_trade_pnl_autocorrelation_lag1"] == pytest.approx(by_hand, abs=1e-4)
    assert d["material"] is True
    assert not [f for f in d["findings"] if "|" not in f and "trades-per-day" not in f]  # only the size measurements flag it
    m = monte_carlo({"starting_balance": S, "profit_target": 1500, "drawdown": {"kind": "static", "amount": 2000}}, path_of(pn),
                    method="iid_trades", n_sims=50, horizon_days=60, seed=3)
    assert m["iid_appropriate"] is False and m["status"] == "not_run"


def test_spells_in_the_number_of_trades_a_day_are_material():
    # synthetic: 40 days alternating in spells of 10 days with 1 trade and 10 days with 3 trades, every trade +/-100 in a fixed
    # alternation so the sign measurements stay quiet. By hand, counts c = 1 x10, 3 x10, 1 x10, 3 x10: mean 2, deviations -1/+1;
    # lag-1 products are +1 except at the 3 spell changes (-1): (39 - 2*3) / 40 = 33 / 40 = 0.825 > 1.96 / sqrt(40) = 0.310
    trades = []
    k = 0
    for i in range(40):
        d = date(2023, 1, 2) + timedelta(days=i)
        for j in range(1 if (i // 10) % 2 == 0 else 3):
            x = 100.0 if k % 2 == 0 else -100.0
            k += 1
            trades.append({"entry_time": datetime(d.year, d.month, d.day, 14, j, tzinfo=timezone.utc).isoformat(),
                           "exit_time": datetime(d.year, d.month, d.day, 14, j, 30, tzinfo=timezone.utc).isoformat(),
                           "trade_date": d.isoformat(), "pnl": x, "contracts": 1, "mae": min(0.0, x), "mfe": max(0.0, x)})
    d = dependence(compile_path(trades))
    assert d["trades_per_day_autocorrelation_lag1"] == pytest.approx(0.825, abs=1e-4)
    assert any("trades-per-day" in f for f in d["findings"]) and d["material"] is True
