"""V13 fix round 4 (users r1, account page): hostile and impossible inputs are refused before any calculation, in plain words that
say what is allowed; the headline, the strip and the table are read from one computation; saved rules are not called an example.

The trades are SYNTHETIC (tests/test_v13_account_api.py makes them up), never market data."""
from __future__ import annotations

import math

import pytest

from strata.account.passrate import pass_rate
from strata.account.rules import RulesError, parse_rules
from strata.account.simulate import PathError, compile_path
from tests.test_v13_account_api import RULES, client  # noqa: F401  (the fixture)


def _detail(r) -> str:
    assert r.status_code == 422, r.text
    d = r.json()["detail"]
    assert isinstance(d, str), d  # one sentence, never pydantic's list
    return d


@pytest.mark.parametrize("size", [-3, 0, 1_000_000, "1e400", "abc", None])
def test_a_size_that_cannot_be_simulated_is_refused_once_in_plain_words(client, size):  # noqa: F811
    d = _detail(client.post("/api/account/pass-rate", json={"result_id": "synthetic001", "rules": RULES, "size": size}))
    assert "size must be a number more than 0 and at most 1,000" in d
    assert "trades[" not in d and "`contracts`" not in d  # users r1 #15: the same phrase once per trade, in code notation


def test_impossible_rule_values_are_all_named_at_once_before_anything_is_run(client):  # noqa: F811
    # users r1 #7, #8, #20: 1e400 (read as infinity) was accepted; only one error was shown, in validator words
    rules = {"starting_balance": "1e400", "profit_target": 0, "min_trading_days": -7, "drawdown": {"kind": "static", "amount": -2000}}
    d = _detail(client.post("/api/account/pass-rate", json={"result_id": "synthetic001", "rules": rules, "size": -1}))
    for part in ("starting balance: must be an ordinary number", "profit target: must be more than 0", "min trading days: must be 0 or more",
                 "drawdown amount: must be more than 0", "size must be"):
        assert part in d, (part, d)
    assert "Input should" not in d


def test_a_profit_target_beyond_a_billion_dollars_is_refused(client):  # noqa: F811
    d = _detail(client.post("/api/account/pass-rate", json={"result_id": "synthetic001", "rules": {**RULES, "profit_target": 999999999999999999}}))
    assert "profit target: must be at most 1,000,000,000" in d


def test_rules_refuse_infinity_and_nan_in_every_number():
    for bad in ({"starting_balance": math.inf}, {"starting_balance": 50000, "profit_target": math.nan},
                {"starting_balance": 50000, "drawdown": {"kind": "trailing_intraday", "amount": 1000, "stops_rising_at": math.inf}}):
        with pytest.raises(RulesError):
            parse_rules(bad)


def test_monte_carlo_numbers_are_checked_with_what_is_allowed(client):  # noqa: F811
    d = _detail(client.post("/api/account/monte-carlo", json={"result_id": "synthetic001", "rules": RULES, "horizon_days": -5, "block_days": 1e9, "size": 0}))
    assert "trading days followed: a whole number from 1 to 2,520" in d and "days in a block" in d and "size must be" in d


def test_an_unknown_backtest_is_named_without_internal_tool_names(client):  # noqa: F811
    r = client.post("/api/account/pass-rate", json={"result_id": "deadbeef0000", "rules": RULES})
    assert r.status_code == 404 and "There is no stored backtest" in r.json()["detail"] and "list_research" not in r.json()["detail"]


def test_compile_path_reports_a_bad_size_once_not_per_trade():
    trades = [{"entry_time": "2024-01-02T15:00:00Z", "exit_time": "2024-01-02T16:00:00Z", "trade_date": "2024-01-02", "pnl": 10, "contracts": 1}] * 5
    with pytest.raises(PathError) as e:
        compile_path(trades, size=-3)
    assert len(e.value.problems) == 1 and e.value.problems[0]["path"] == "size"


def test_the_strip_and_table_rows_come_from_the_same_computation_as_the_headline(client):  # noqa: F811
    # users r1 #1: the headline said 3 passes and the table by year 1; both must be one computation
    rules = {"starting_balance": 50000, "profit_target": 1500, "drawdown": {"kind": "trailing_intraday", "amount": 1000, "stops_rising_at": 0},
             "daily_loss_limit": {"amount": 300, "on_breach": "fail"}}
    d = client.post("/api/account/pass-rate", json={"result_id": "synthetic001", "rules": rules}).json()
    main = d["conservative"] or d["optimistic"]
    rows = d["starts_by_day"]
    assert sum(r["status"] == "passed" for r in rows) == main["passed"]
    assert sum(r["status"] == "failed" for r in rows) == main["failed"] == sum(d["failed_by_rule"].values())
    assert sum(r["status"] == "unresolved" for r in rows) == main["unresolved_censored"]
    assert sum(not r["decided"] for r in rows) == d["starts"] - d["decided_starts"]


def test_the_assistants_pass_rate_does_not_carry_every_start():
    trades = [{"entry_time": f"2024-01-{d:02d}T15:00:00Z", "exit_time": f"2024-01-{d:02d}T16:00:00Z", "trade_date": f"2024-01-{d:02d}", "pnl": 100,
               "contracts": 1, "mae": -20, "mfe": 120} for d in range(2, 12)]
    out = pass_rate({"starting_balance": 10000, "profit_target": 300}, trades, n_boot=50)
    assert "starts_by_day" not in out
    assert len(pass_rate({"starting_balance": 10000, "profit_target": 300}, trades, n_boot=50, per_start=True)["starts_by_day"]) == 10


def test_failed_attempts_report_how_long_they_lasted():
    # SYNTHETIC: -400 every day against a 1,000 static drawdown: every start fails on its third trading day
    trades = [{"entry_time": f"2024-01-{d:02d}T15:00:00Z", "exit_time": f"2024-01-{d:02d}T16:00:00Z", "trade_date": f"2024-01-{d:02d}", "pnl": -400,
               "contracts": 1, "mae": -400, "mfe": 0} for d in range(2, 12)]
    out = pass_rate({"starting_balance": 10000, "profit_target": 3000, "drawdown": {"kind": "static", "amount": 1000}}, trades, n_boot=50)
    assert out["trading_days_to_fail"]["median"] == 3 and out["trading_days_to_fail"]["min"] == 3


def test_a_saved_rule_set_that_began_as_an_example_is_named_as_the_users_own(client):  # noqa: F811
    from strata.api.account_api import EXAMPLES
    ex = EXAMPLES[0]["rules"]
    saved = client.put("/api/account/rule-sets/My 50K eval", json={"rules": ex}).json()
    assert saved["rules"]["source"].startswith("your saved rule set “My 50K eval”, started from a Strata example")
    assert "source: your saved rule set" in saved["reading"]
    listed = client.get("/api/account/rule-sets").json()["saved"][0]
    assert listed["rules"]["source"].startswith("your saved rule set")


def test_an_undecided_start_under_a_daily_stop_names_the_forced_close_fill_not_the_price_order():
    # SYNTHETIC: each day's trade dips $2,000 before closing -$100; a $500 daily limit stops the day. The stricter reading fills the
    # forced close at the dip (and the $1,500 drawdown ends the account), the kinder one at the limit. users r1 #5
    from strata.account.simulate import simulate
    trades = [{"entry_time": f"2024-01-{d:02d}T15:00:00Z", "exit_time": f"2024-01-{d:02d}T16:00:00Z", "trade_date": f"2024-01-{d:02d}", "pnl": -100,
               "contracts": 1, "mae": -2000, "mfe": 0} for d in range(2, 6)]
    rules = {"starting_balance": 10000, "drawdown": {"kind": "static", "amount": 1500}, "daily_loss_limit": {"amount": 500, "on_breach": "stop_for_day"}}
    out = simulate(rules, trades)
    assert out["decided"] is False
    assert any("forced close was filled is not known" in w for w in out["why_not_decided"])
    assert not any("order of the best and worst" in w for w in out["why_not_decided"])


def test_the_pass_rate_says_in_one_sentence_the_figures_the_page_leads_with():
    trades = [{"entry_time": f"2024-01-{d:02d}T15:00:00Z", "exit_time": f"2024-01-{d:02d}T16:00:00Z", "trade_date": f"2024-01-{d:02d}", "pnl": 100,
               "contracts": 1, "mae": -20, "mfe": 120} for d in range(2, 12)]
    out = pass_rate({"starting_balance": 10000, "profit_target": 300, "drawdown": {"kind": "static", "amount": 1000}}, trades, n_boot=50)
    main = out["conservative"]
    assert f"passed {main['passed']} times, failed {main['failed']} times" in out["answer"] and "the account page leads with" in out["answer"]
