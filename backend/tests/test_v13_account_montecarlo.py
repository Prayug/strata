"""V13 account Monte Carlo: simple cases agree with closed forms, the dependence is measured before IID resampling, and every
simulation is seeded. The walks are synthetic (parametric trades)."""
from __future__ import annotations

import json
import math

import pytest

from strata.account.analytic import fixed_payoff_walk, unit_walk
from strata.account.montecarlo import dependence, monte_carlo
from strata.account.simulate import compile_path

N = 4000


def walk_rules(target: float, drawdown: float) -> dict:
    return {"starting_balance": 10000, "profit_target": target, "drawdown": {"kind": "static", "amount": drawdown}}


@pytest.mark.parametrize("p,a,b", [(0.5, 5, 5), (0.5, 3, 7), (0.55, 4, 6), (0.4, 6, 3)])
def test_recurrence_matches_the_textbook_unit_walk(p, a, b):
    exact = unit_walk(p, a, b)
    solved = fixed_payoff_walk(p, 100, 100, 100 * a, 100 * b)
    assert solved["reach_target"] == pytest.approx(exact["reach_target"], abs=1e-9)
    assert solved["expected_trades"] == pytest.approx(exact["expected_steps"], rel=1e-9)


def test_unequal_win_and_loss_by_hand():
    # win 2 with p, lose 1; up 2 before down 1 from 0: from 0 either +2 (pass) or -1 (fail): exactly p, in one trade
    out = fixed_payoff_walk(0.3, 2, 1, 2, 1)
    assert out["reach_target"] == pytest.approx(0.3) and out["expected_trades"] == pytest.approx(1.0)
    # up 2 before down 2: from 0, win -> pass; lose -> -1, then win -> +1 (then win pass / lose 0 ...) : solved by the recurrence
    p = 0.4
    out = fixed_payoff_walk(p, 2, 1, 2, 2)
    # h0 = p + q h_{-1}; h_{-1} = p h1; h1 = p + q h0  =>  h0 = p + q p (p + q h0)
    q = 1 - p
    h0 = (p + q * p * p) / (1 - q * p * q)
    assert out["reach_target"] == pytest.approx(h0, abs=1e-12)


@pytest.mark.parametrize("p,win,loss,target,dd", [(0.5, 100, 100, 500, 500), (0.45, 100, 50, 300, 200), (0.35, 300, 100, 600, 400)])
def test_simulated_pass_rate_and_duration_match_the_closed_form(p, win, loss, target, dd):
    exact = fixed_payoff_walk(p, win, loss, target, dd)
    out = monte_carlo(walk_rules(target, dd), method="parametric", n_sims=N, horizon_days=1000, win_rate=p, avg_win=win, avg_loss=loss, seed=11)
    c = out["conservative"]
    assert out["optimistic"]["pass_percent"] == c["pass_percent"]  # a trade straight to its result has one reading
    assert c["censored_percent"] == 0
    se = math.sqrt(exact["reach_target"] * (1 - exact["reach_target"]) / N) * 100
    assert abs(c["pass_percent"] - 100 * exact["reach_target"]) < 4 * se
    assert c["mean_trading_days_to_resolve"] == pytest.approx(exact["expected_trades"], rel=0.07)
    assert c["risk_of_ruin_percent"] == c["fail_percent"]


def test_simulations_are_reproducible_from_the_seed():
    kw = dict(method="parametric", n_sims=300, horizon_days=200, win_rate=0.5, avg_win=100, avg_loss=100)
    a, b = monte_carlo(walk_rules(500, 500), seed=3, **kw), monte_carlo(walk_rules(500, 500), seed=3, **kw)
    assert a == b
    assert monte_carlo(walk_rules(500, 500), seed=4, **kw) != a


def synthetic_path(pnls: list[float], per_day: int = 1) -> list[dict]:
    """Synthetic trades (labelled so) on consecutive weekdays from 2025-01-06, with mae/mfe at their own result."""
    from strata.account.simulate import weekdays
    days = weekdays(len(pnls) // per_day + 1)
    out = []
    for i, x in enumerate(pnls):
        d = days[i // per_day].isoformat()
        h = 14 + i % per_day
        out.append({"entry_time": f"{d}T{h:02d}:00:00Z", "exit_time": f"{d}T{h:02d}:30:00Z", "trade_date": d, "pnl": x, "costs": 0, "contracts": 1,
                    "mae": min(0, x), "mfe": max(0, x), "synthetic": True})
    return out


def test_dependence_flags_streaky_trades_and_iid_is_refused():
    streaky = synthetic_path(([100.0] * 10 + [-100.0] * 10) * 6)
    dep = dependence(compile_path(streaky))
    assert dep["material"] and dep["runs_test"]["p_value"] < 0.01
    out = monte_carlo(walk_rules(500, 500), streaky, method="iid_trades", n_sims=100)
    assert out["status"] == "not_run" and out["iid_appropriate"] is False and "dependence" in out
    forced = monte_carlo(walk_rules(500, 500), streaky, method="iid_trades", n_sims=100, allow_iid_with_dependence=True)
    assert forced["status"] == "ok" and forced["iid_appropriate"] is False and "iid_warning" in forced


def test_iid_runs_on_trades_without_measured_dependence_and_states_its_assumptions():
    import random
    rng = random.Random(5)
    plain = synthetic_path([rng.choice([150.0, -100.0]) for _ in range(200)])
    out = monte_carlo(walk_rules(600, 500), plain, method="iid_trades", n_sims=300)
    if out["dependence"]["material"]:
        pytest.skip("this synthetic draw happened to look dependent")
    assert out["status"] == "ok" and out["iid_appropriate"] is True
    assert any("IID" in a for a in out["assumptions"])


def test_block_resampling_keeps_whole_days_and_reports_dependence():
    path = synthetic_path([120.0, -80.0, 60.0, -150.0] * 40, per_day=2)
    out = monte_carlo(walk_rules(800, 600), path, method="block_days", n_sims=300, block_days=4)
    assert out["status"] == "ok" and "dependence" in out and out["history"]["trading_days"] == 80
    assert any("blocks of 4" in a for a in out["assumptions"])
    total = out["conservative"]["pass_percent"] + out["conservative"]["fail_percent"] + out["conservative"]["censored_percent"]
    assert total == pytest.approx(100)
    json.dumps(out)


def test_horizon_censors_accounts_still_running():
    out = monte_carlo(walk_rules(100000, 100000), method="parametric", n_sims=50, horizon_days=10, win_rate=0.5, avg_win=10, avg_loss=10)
    assert out["conservative"]["censored_percent"] == 100 and out["conservative"]["pass_percent_of_resolved"] is None
