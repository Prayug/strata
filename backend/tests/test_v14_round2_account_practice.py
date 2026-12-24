"""V14, second round: the Account rules page and Practice. Every figure is worked out by hand here, or by a plain loop of its own, never by the function it checks."""
from __future__ import annotations

import math
import random
from datetime import date, timedelta

import pytest

from strata.account.montecarlo import monte_carlo
from strata.account.passrate import pass_rate

S = 50_000


def static(amount: float) -> dict:
    return {"kind": "static", "amount": amount}


def one(day: str | date, pnl: float, at: str = "15:00", until: str = "16:00", **more) -> dict:
    """One trade; without `mae`/`mfe` in `more` it goes straight to its result."""
    return {"entry_time": f"{day}T{at}:00+00:00", "exit_time": f"{day}T{until}:00+00:00", "trade_date": str(day), "pnl": pnl, "costs": 0, "contracts": 1, "mae": min(0, pnl), "mfe": max(0, pnl), **more}


def weekly(first: date, results: list[float]) -> list[dict]:
    return [one(first + timedelta(days=7 * i), x) for i, x in enumerate(results)]


# ----------------------------------------------------------------------------- account_practice 2: accounts opened on days without a trade
FRIDAY, MONDAY = date(2024, 1, 5), date(2024, 1, 8)


def share_of(m: dict) -> tuple[float, int]:
    c = m["conservative"]
    return c["passed"] / c["finished"], c["finished"]


def test_a_simulated_account_is_opened_on_a_day_with_a_trade_and_keeps_the_weekdays():
    """Every Friday +$1,000, target $3,000: an account opened on a Friday passes on its third one, which is its 15th calendar day, whatever is drawn."""
    trades = weekly(FRIDAY, [1000] * 103)
    rules = {"starting_balance": S, "profit_target": 3000, "drawdown": static(2000), "max_calendar_days": 15}
    h = pass_rate(rules, trades, n_boot=50)["conservative"]
    assert (h["passed"], h["failed"], h["unresolved_censored"]) == (101, 0, 2)
    m = monte_carlo(rules, trades, n_sims=300, horizon_days=250, block_days=5)
    assert (m["conservative"]["passed"], m["conservative"]["failed"]) == (300, 0)
    # one calendar day less and the third Friday is out of reach
    short = monte_carlo({**rules, "max_calendar_days": 14}, trades, n_sims=300, horizon_days=250, block_days=5)
    assert (short["conservative"]["passed"], short["conservative"]["failed_by_rule"]) == (0, {"max_calendar_days": 300})
    assert any("opened, as in the history, on a day with a trade" in a for a in m["assumptions"])


@pytest.mark.parametrize("limit, by_hand", [(8, 1 / 2), (15, 5 / 8)])
@pytest.mark.parametrize("method", ["block_days", "iid_trades"])
def test_the_share_that_passes_within_a_calendar_limit_is_the_one_worked_out_by_hand(method, limit, by_hand):
    """Every Monday +$1,000 or -$1,000, as many of each, target $1,000. The first Monday wins with 1/2 and the account has passed. After a loss it needs two wins
    in a row, on day 8 and day 15: with 8 days it cannot, with 15 days it does with 1/2 x 1/4 more."""
    trades = weekly(MONDAY, [1000, -1000] * 60)
    rules = {"starting_balance": S, "profit_target": 1000, "drawdown": static(9000), "max_calendar_days": limit}
    p, n = share_of(monte_carlo(rules, trades, method=method, n_sims=3000, horizon_days=60, block_days=1, allow_iid_with_dependence=True))
    assert n == 3000 and abs(p - by_hand) < 4 * math.sqrt(by_hand * (1 - by_hand) / n)


def test_a_history_shorter_than_a_week_and_one_on_weekends_can_still_be_drawn():
    rules = {"starting_balance": S, "profit_target": 1000, "drawdown": static(9000), "max_calendar_days": 30}
    two = monte_carlo(rules, [one(MONDAY, 400), one(MONDAY + timedelta(days=1), 400)], n_sims=50, horizon_days=40)
    assert two["conservative"]["passed"] == 50                      # 400 a day: the third day passes
    # Saturdays only: +$1,000 each; opened on one, the account passes on it
    sat = monte_carlo({**rules, "max_calendar_days": 8, "profit_target": 2000}, weekly(date(2024, 1, 6), [1000] * 40), n_sims=100, horizon_days=40)
    assert sat["conservative"]["passed"] == 100                     # the second Saturday is day 8


def test_without_a_calendar_limit_the_seeded_figures_are_those_of_before():
    """The draws under the other rules are untouched: 600 accounts, seed 7, counted with the code before the repair (6b4c80a)."""
    r, d, trades = random.Random(11), date(2024, 1, 2), []
    while len(trades) < 60:
        if d.weekday() < 5 and r.random() < 0.6:
            p = round(r.gauss(30, 260), 2)
            trades.append(one(d, p, until="17:00", mae=round(min(0, p) - r.random() * 80, 2), mfe=round(max(0, p) + r.random() * 80, 2)))
        d += timedelta(days=1)
    rules = {"starting_balance": S, "profit_target": 1000, "drawdown": {"kind": "trailing_intraday", "amount": 900}}
    before = {"block_days": (288, 312, 0), "iid_trades": (245, 355, 0)}
    for method, counted in before.items():
        c = monte_carlo(rules, trades, method=method, n_sims=600, horizon_days=120, allow_iid_with_dependence=True)["conservative"]
        assert (c["passed"], c["failed"], c["still_open"]) == counted
