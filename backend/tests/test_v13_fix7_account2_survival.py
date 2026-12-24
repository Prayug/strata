"""V13 fix7, held-out users r2: A4 (an account with no profit target is answered as survival, never as a pass rate) and A6 (the page's
failing-day figure, -$239.51, and the assistant's, -$222.76, for "the same moment": both were right, for different starts, and nothing said so).

Synthetic one-bar trades, made up for these tests (not market data). Worked by hand below each test."""
from __future__ import annotations

from strata.account.passrate import pass_rate
from strata.account.simulate import simulate, weekdays
from strata.account.tools import account_pass_rate

NO_TARGET = {"starting_balance": 10000, "drawdown": {"kind": "trailing_intraday", "amount": 500}}
WITH_TARGET = {**NO_TARGET, "profit_target": 300}
# (low, high, close) of the position in dollars, one bar per trade, one trade a day
KIND = {"D": (-50, 200, -50),   # up 200 inside the day, closed at -50: the peak is set by the bar's high, not by a closing balance
        "W": (0, 100, 100),     # a clean +100
        "L": (-600, 0, -600)}   # falls 600: past any 500 allowance


def path(seq: str) -> list[dict]:
    days = [d.isoformat() for d in weekdays(len(seq))]
    return [{"entry_time": f"{d}T15:00:00Z", "exit_time": f"{d}T16:00:00Z", "trade_date": d, "pnl": KIND[k][2], "costs": 0, "contracts": 1,
             "marks": [{"time": f"{d}T16:00:00Z", "low": KIND[k][0], "high": KIND[k][1], "close": KIND[k][2]}]} for d, k in zip(days, seq)]


def test_with_no_profit_target_the_answer_is_survival_and_no_pass_rate_is_given_anywhere():
    # "DWWLWW" (1-6 Jan 2001 weekdays: Mon 1 to Mon 8), trailing intraday $500, no target:
    #  starts 1-4 fail on day 4 (the L); starts 5 and 6 (W, W) are still running when the data ends
    out = pass_rate(NO_TARGET, path("DWWLWW"), n_boot=100, per_start=True)
    assert out["answer_kind"] == "survival"
    h = out["pass_rate"]
    assert (h["answer_kind"], h["starts"], h["failed"], h["survived_to_end_of_data"]) == ("survival", 6, 4, 2)
    assert h["all_failed_on"] == "2001-01-04" and h["failed_by_rule"] == {"drawdown": 4}
    # no rate, no interval on one, no best case "if every one had passed": not in the headline, not in either reading, not in the words
    for gone in ("pass_rate_percent", "bounds_percent", "if_still_running_all_failed_or_all_passed_percent", "denominator"):
        assert gone not in h
    for reading in ("conservative", "optimistic"):
        assert "pass_rate_percent" not in out[reading] and "pass_rate_range_over_censored_percent" not in out[reading]
    assert out["interval_95"] is None and "no pass rate" in out["interval_is"]
    assert "trading_days_to_pass" not in out
    # V14: an account is started on each day a trade was ENTERED, so the sentence says so ("trading days" read as sessions of the exchange)
    assert out["answer"].startswith("Under the stricter (conservative) reading, the account, started on each of the 6 days a trade was entered, survived to the "
                                    "end of the data 2 times and failed 4 times (4 by the drawdown limit; all 4 failed on 4 Jan 2001)")
    assert "%" not in out["answer"] and "%" not in out["censoring"]
    assert "not a pass" in out["censoring"]


def test_with_a_profit_target_the_pass_rate_answer_is_unchanged():
    out = pass_rate(WITH_TARGET, path("DWWLWW"), n_boot=100)
    assert out["answer_kind"] == "pass_rate"
    assert out["pass_rate"]["pass_rate_percent"] is not None and out["interval_95"] is not None
    assert "pass_rate_percent" in out["conservative"]


def test_the_assistants_tool_leads_with_the_survival_sentence_and_carries_no_rate():
    out = account_pass_rate(None, NO_TARGET, trades=path("DWWLWW"))
    head = out["headline"]
    assert head["say_first"].startswith("Under the stricter (conservative) reading, the account, started on each of the 6 days a trade was entered, survived")
    assert "pass_rate_percent" not in head and out["interval_95"] is None


def test_the_failing_day_result_is_listed_start_by_start_and_matches_the_single_account_of_that_start():
    # "DWWLWW", stricter reading (the high of a bar first), each account closed at its threshold when the rule ends it:
    #  start 1 Jan: D peaks 10,200 (threshold 9,700), closes 9,950; W 10,050; W 10,150; L from 10,150 touches 9,550: closed at 9,700, a day of -450
    #  start 2 Jan: W 10,100; W 10,200 (threshold 9,700); L from 10,200: closed at 9,700, -500
    #  start 3 Jan: W 10,100 (threshold 9,600); L: closed at 9,600, -500;   start 4 Jan: L from 10,000: closed at 9,500, -500
    out = pass_rate(NO_TARGET, path("DWWLWW"), n_boot=100)
    f = out["failing_day_result"]
    assert (f["median"], f["worst"], f["best"], f["failures"]) == (-500.0, -500.0, -450.0, 4)
    assert f["values"] == [{"result": -500.0, "starts": 3, "start_days": ["2001-01-02", "2001-01-03", "2001-01-04"]},
                           {"result": -450.0, "starts": 1, "start_days": ["2001-01-01"]}]
    assert f["all_on_one_day"] == "2001-01-04"
    assert f["words"].startswith("All 4 failures fell on 4 Jan 2001: that day's trading came to -$500.00 for 3 of them and -$450.00 for the start of 1 Jan 2001.")
    assert "Each start is a different account" in f["words"]
    # ONE function gives both figures: the single account followed from 1 Jan (the assistant's account_simulate) is the -450 listed for that start
    one = simulate(NO_TARGET, path("DWWLWW"), start_day="2001-01-01")
    assert one["status"] == "failed" and one["failing_day_result"] == -450.0
    assert simulate(NO_TARGET, path("DWWLWW"), start_day="2001-01-03")["failing_day_result"] == -500.0


def test_one_failing_day_value_for_every_start_is_said_once():
    out = pass_rate(NO_TARGET, path("WLWW"), n_boot=100)  # start 1: W 10,100 then L: -500; start 2: L: -500
    assert out["failing_day_result"]["words"] == "All 2 failures fell on 2 Jan 2001: that day's trading came to -$500.00 for every one of them."


def test_the_interval_sentence_carries_the_number_of_independent_pieces_never_a_placeholder():
    out = pass_rate(WITH_TARGET, path("DWWLWW" * 6), n_boot=100)
    assert "`effective_blocks`" not in out["interval_is"]
    assert f"only about {out['interval_95']['effective_blocks']:g} independent pieces" in out["interval_is"]


def test_a_monte_carlo_on_fewer_than_30_trades_says_so_in_words():
    from strata.account.montecarlo import monte_carlo
    few = monte_carlo(WITH_TARGET, path("WWLWWWWWWWWW"), method="block_days", n_sims=100, horizon_days=20, block_days=2)
    assert few["few_trades"].startswith("Only 12 trades are resampled")
    many = monte_carlo(WITH_TARGET, path("WWLWWWWWWW" * 3), method="block_days", n_sims=100, horizon_days=20, block_days=2)
    assert "few_trades" not in many


def test_the_drawdown_basis_is_said_against_the_backtest_pages_closed_trade_end_of_day_figure():
    out = pass_rate(NO_TARGET, path("DWWLWW"), n_boot=100)
    assert "open profit and loss included" in out["drawdown_basis"] and "closed trades at the end of each day" in out["drawdown_basis"]
    eod = pass_rate({**NO_TARGET, "drawdown": {"kind": "trailing_end_of_day", "amount": 500}}, path("DWWLWW"), n_boot=100)
    assert eod["drawdown_basis"].startswith("This page's end-of-day drawdown follows the closing balance")
    assert "drawdown_basis" not in pass_rate({"starting_balance": 10000, "profit_target": 300}, path("DWWLWW"), n_boot=100)
