"""V13 fix5 (second pass): what the account answer says about its failures and its Monte Carlo assumptions, in words a trader reads.
users r1 #12 ("one line, no detail: one big day or a slow bleed?") and #13/#23/#26 ("marks or mae/mfe", "censored"). Synthetic paths."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_v13_fix4_account_denominator import RULES, path  # noqa: E402  (the same hand-made one-bar trades)

from strata.account.montecarlo import monte_carlo  # noqa: E402
from strata.account.passrate import pass_rate  # noqa: E402
from strata.account.simulate import simulate  # noqa: E402


def test_the_day_each_failed_attempt_ended_is_summarised_by_its_trading_result():
    # "TLTWWWWWW", stricter reading, trailing intraday $500, the account closed at its threshold when the rule ends it:
    #  start 1: T peaks +300 (threshold 9,800) and falls to -300: closed at 9,800, a day of -200
    #  start 2: L from 10,000 (threshold 9,500): closed at 9,500, -500;  start 3: T again, -200
    out = pass_rate(RULES, path("TLTWWWWWW"), n_boot=100)
    f = out["failing_day_result"]
    assert (f["failures"], f["median"], f["worst"], f["best"]) == (3, -200.0, -500.0, -200.0)
    assert out["failed_by_rule"] == {"drawdown": 3}
    # one account: the failing day's result is given, and only for a failure
    one = simulate(RULES, path("WWLW"))
    assert one["status"] == "failed" and one["failing_day_result"] == -500.0  # decided: 10,200 peak, threshold 9,700, closed there
    assert simulate(RULES, path("WWWW"))["failing_day_result"] is None


def test_a_history_without_failures_has_no_failing_day_summary():
    assert "failing_day_result" not in pass_rate(RULES, path("WWWWWW"), n_boot=100)


def test_monte_carlo_assumptions_are_in_plain_words():
    out = monte_carlo(RULES, path("TLTWWWWWWWLWWWTWWWWWW"), method="block_days", n_sims=200, horizon_days=20, block_days=3)
    text = " ".join(out["assumptions"])
    assert "mae/mfe" not in text and "censored" not in text
    assert "reported as still open (counted apart, never as a pass or a failure)" in text


def test_the_answer_says_how_many_contracts_a_trade_of_the_backtest_holds_before_the_size_multiple():
    trades = path("WWWW")
    for t, c in zip(trades, (2, 2, 3, 1)):
        t["contracts"] = c
    out = pass_rate(RULES, trades, size=0.5, n_boot=100)
    assert out["path"]["contracts_per_trade_before_size"] == {"min": 1, "median": 2.0, "max": 3}
