"""V14, account rules. Every trade and every backtest here is SYNTHETIC. Each expected figure is worked out by hand in the comment
beside it, or by separate code in this file, never by the function under test."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from strata.account.passrate import pass_rate
from strata.account.rules import parse_rules, reading
from strata.account.simulate import simulate

S = 50000


def trade(entered: str, closed: str, pnl: float, worst: float | None = None, best: float | None = None, contracts: float = 1, **more) -> dict:
    """One trade, its times written "2024-01-01 10:00" (UTC). It counts toward the day it closed, and names the day it was entered."""
    t = {"entry_time": entered.replace(" ", "T") + ":00Z", "exit_time": closed.replace(" ", "T") + ":00Z", "trade_date": closed[:10],
         "entry_trade_date": entered[:10], "pnl": float(pnl), "costs": 0.0, "contracts": contracts, **more}
    if worst is not None:
        t["mae"], t["mfe"] = float(worst), float(best if best is not None else max(pnl, 0.0))
    return t


def day_trade(day: str, pnl: float, worst: float | None = None, best: float | None = None, **more) -> dict:
    return trade(f"{day} 15:00", f"{day} 16:00", pnl, min(pnl, 0.0) if worst is None else worst, best, **more)


def weekdays_from(first: str, n: int) -> list[str]:
    out, d = [], date.fromisoformat(first)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def static(amount: float) -> dict:
    return {"kind": "static", "amount": amount}


# ----------------------------------------------------------------------------- A5: an account with no money left is over
def test_an_account_whose_money_is_gone_is_over_even_with_no_drawdown_rule():
    # $5,000; -6,000 on Monday leaves -1,000, so the account is over that day; the +7,500 of Tuesday is never earned.
    # An account opened on Tuesday makes 7,500 and passes: 1 of 2.
    path = [day_trade("2024-01-01", -6000), day_trade("2024-01-02", 7500)]
    rules = {"starting_balance": 5000, "profit_target": 1000}
    o = simulate(rules, path)
    assert (o["status"], o["rule"], o["day"], o["decided"]) == ("failed", "no_money", "2024-01-01", True)
    r = pass_rate(rules, path, per_start=True)
    assert [(x["start"], x["status"], x["rule"]) for x in r["starts_by_day"]] == [("2024-01-01", "failed", "no_money"), ("2024-01-02", "passed", None)]
    assert (r["conservative"]["passed"], r["conservative"]["failed"]) == (1, 1)
    # and in words, for an account with no target: Monday's start is over, Tuesday's is alive with 12,500
    assert "survived to the end of the data 1 times and failed 1 times (1 with no money left; it failed on 1 Jan 2024)" in pass_rate({"starting_balance": 5000}, path)["answer"]


def test_an_open_loss_that_takes_the_account_to_zero_ends_it_although_the_trade_recovered():
    # worst open result -5,000 on a $5,000 account: equity touched $0 at that moment, whatever the trade made afterwards
    o = simulate({"starting_balance": 5000, "profit_target": 1000}, [day_trade("2024-01-01", 2000, worst=-5000, best=2000)])
    assert (o["status"], o["rule"], o["balance"]) == ("failed", "no_money", 0.0)
    kept = simulate({"starting_balance": 5000, "profit_target": 1000}, [day_trade("2024-01-01", 2000, worst=-4999.99, best=2000)])
    assert (kept["status"], kept["balance"]) == ("passed", 7000.0)


def test_a_drawdown_larger_than_the_balance_ends_the_account_at_zero_and_says_so():
    rules = {"starting_balance": 5000, "profit_target": 1000, "drawdown": static(20000)}
    o = simulate(rules, [day_trade("2024-01-01", -6000), day_trade("2024-01-02", 7500)])
    assert (o["status"], o["rule"], o["day"]) == ("failed", "no_money", "2024-01-01")
    said = reading(parse_rules(rules))
    assert "$-" not in said and "$0" in said
    # with a drawdown exactly as large as the balance the threshold is $0: it is the drawdown rule that ends the account
    even = simulate({**rules, "drawdown": static(5000)}, [day_trade("2024-01-01", -6000)])
    assert (even["status"], even["rule"]) == ("failed", "drawdown")


def test_the_rules_say_what_ends_an_account_that_has_no_drawdown_rule():
    said = reading(parse_rules({"starting_balance": 5000, "profit_target": 1000}))
    assert "no drawdown rule" in said and "$0" in said


def test_a_trailing_drawdown_below_zero_at_first_ends_the_account_at_zero_until_it_has_risen_above_it():
    # $5,000 with a $6,000 end-of-day trailing drawdown: the threshold starts at -1,000. +3,000 on Monday lifts it to 8,000 - 6,000 = 2,000.
    trail = {"starting_balance": 5000, "drawdown": {"kind": "trailing_end_of_day", "amount": 6000}}
    first = simulate(trail, [day_trade("2024-01-01", -5000)])
    assert (first["status"], first["rule"]) == ("failed", "no_money")
    later = simulate(trail, [day_trade("2024-01-01", 3000), day_trade("2024-01-02", -6000)])
    assert (later["status"], later["rule"], later["day"], later["balance"]) == ("failed", "drawdown", "2024-01-02", 2000.0)


# ----------------------------------------------------------------------------- A2: a result joins the balance when its trade closes
# A: 10:00 to 15:00, +500. B: 10:30 to 11:00, -300. The closed balance goes 49,700 at 11:00 and 50,200 at 15:00: never 50,500.
A_B = [trade("2024-01-01 10:00", "2024-01-01 15:00", 500, -50, 500), trade("2024-01-01 10:30", "2024-01-01 11:00", -300, -300, 0)]


def test_a_trades_result_joins_the_balance_when_it_closes_not_when_it_was_entered():
    o = simulate({"starting_balance": S, "profit_target": 500}, A_B)
    assert (o["status"], o["balance"], o["decided"]) == ("unresolved", 50200.0, True)
    # the same with a drawdown rule: neither reading may pass an account whose closed balance never reached the target
    d = simulate({"starting_balance": S, "profit_target": 500, "drawdown": static(2000)}, A_B)
    assert d["decided"] is False and (d["conservative"]["status"], d["optimistic"]["status"]) == ("unresolved", "unresolved")
    assert d["conservative"]["balance"] == d["optimistic"]["balance"] == 50200.0


def test_rules_with_only_a_target_agree_with_an_account_followed_trade_by_trade_as_they_close():
    import random
    rng = random.Random(8)

    def by_hand(rules: dict, trades: list[dict]) -> tuple:
        balance, days, by_day = 0.0, [], {}
        for t in sorted(trades, key=lambda t: (t["exit_time"], t["entry_time"])):
            d = t["trade_date"]
            days = days if d in days else days + [d]
            by_day[d] = by_day.get(d, 0.0) + t["pnl"]
            balance += t["pnl"]
            even = "consistency" not in rules or max(by_day.values()) <= rules["consistency"]["max_day_percent"] / 100 * balance + 1e-9
            if balance >= rules["profit_target"] and len(days) >= rules.get("min_trading_days", 0) and even:
                return "passed", d, len(days), S + balance
        return "unresolved", days[-1], len(days), S + balance

    seen = set()
    for _ in range(400):
        path = []
        for d in weekdays_from("2024-01-01", 12):
            for _k in range(rng.choice([1, 2, 2, 3])):
                a, x = rng.randint(14, 17), rng.choice([-300, -200, -100, 100, 200, 300, 400])
                path.append(trade(f"{d} {a}:{rng.randint(0, 59):02d}", f"{d} {rng.randint(a + 1, 20)}:{rng.randint(0, 59):02d}", x, min(x, 0) - 50, max(x, 0) + 50))
        rules = {"starting_balance": S, "profit_target": rng.choice([400, 700, 1000])}
        if rng.random() < 0.4:
            rules["min_trading_days"] = rng.choice([3, 5])
        if rng.random() < 0.4:
            rules["consistency"] = {"max_day_percent": rng.choice([40, 60])}
        o = simulate(rules, path)
        assert o["decided"] and (o["status"], o["day"], o["trading_days"], o["balance"]) == by_hand(rules, path)
        seen.add(o["status"])
    assert seen == {"passed", "unresolved"}


# ----------------------------------------------------------------------------- A6: the position limit looks at what is open at each entry
HELD_WEEK = [trade("2024-01-01 15:00", "2024-01-05 16:00", 1000, -100, 1000), trade("2024-01-02 15:00", "2024-01-02 16:00", -200, -200, 0)]


def test_a_position_limit_keeps_the_trade_that_was_on_first_even_when_it_closes_last():
    # Monday's contract is on until Friday, so Tuesday's would be the second: it is not taken. 50,000 + 1,000 = 51,000
    o = simulate({"starting_balance": S, "position_limit": {"contracts": 1}}, HELD_WEEK)
    assert (o["balance"], o["trades_over_position_limit"], o["trades_taken"], o["decided"]) == (51000.0, 1, 1, True)
    two = simulate({"starting_balance": S, "position_limit": {"contracts": 2}}, HELD_WEEK)
    assert (two["balance"], two["trades_over_position_limit"]) == (50800.0, 0)


def test_a_position_limit_that_ends_the_account_ends_it_on_the_day_of_the_entry_that_broke_it():
    o = simulate({"starting_balance": S, "position_limit": {"contracts": 1, "over_limit": "fail"}}, HELD_WEEK)
    assert (o["status"], o["rule"], o["day"], o["balance"]) == ("failed", "position_limit", "2024-01-02", 50000.0)


def test_a_position_limit_broken_while_a_trade_is_open_ends_the_account_before_that_trade_can_reach_the_target():
    # A is open 10:00 to 15:00 and would make +500; the second contract goes on at 10:30, so the account is over at 10:30
    o = simulate({"starting_balance": S, "profit_target": 500, "position_limit": {"contracts": 1, "over_limit": "fail"}}, A_B)
    assert (o["status"], o["rule"], o["trades_taken"]) == ("failed", "position_limit", 0)


# ----------------------------------------------------------------------------- A4: the calendar limit
FRIDAYS = [(date(2024, 1, 5) + timedelta(days=7 * i)).isoformat() for i in range(8)]
MONTH = {"starting_balance": S, "profit_target": 1000, "drawdown": static(2000), "max_calendar_days": 30}


def test_a_calendar_limit_that_ran_out_after_the_last_trade_fails_the_start():
    # +$10 on each of eight Fridays; the backtest went on to 27 December without another trade. Every start's 30 days were over long
    # before then: 8 failed, none is still running, the last one on 23 Feb + 29 days = 23 March 2024
    path = [day_trade(d, 10) for d in FRIDAYS]
    r = pass_rate(MONTH, path, data_end="2024-12-27", per_start=True)
    assert (r["conservative"]["passed"], r["conservative"]["failed"], r["conservative"]["unresolved_censored"]) == (0, 8, 0)
    assert r["failed_by_rule"] == {"max_calendar_days": 8}
    assert [f["day"] for f in r["failures"]][-1] == "2024-03-23"
    # the same trades with data that stop on the last Friday, 23 February: the start of 19 January had until 17 February and failed, the start
    # of 26 January had until 24 February, so it and the four after it are still running
    short = pass_rate(MONTH, path)
    assert (short["conservative"]["failed"], short["conservative"]["unresolved_censored"]) == (3, 5)


def test_an_account_whose_last_allowed_day_is_the_last_day_of_the_data_has_failed():
    # opened Friday 5 January with 8 calendar days: its last one is Friday 12 January, the last day of the data, and it has not passed
    path = [day_trade("2024-01-05", 10), day_trade("2024-01-12", 10)]
    o = simulate({"starting_balance": S, "profit_target": 1000, "max_calendar_days": 8}, path)
    assert (o["status"], o["rule"], o["day"]) == ("failed", "max_calendar_days", "2024-01-12")
    one_more = simulate({"starting_balance": S, "profit_target": 1000, "max_calendar_days": 9}, path)
    assert one_more["status"] == "unresolved"


HELD_LONG = [trade("2024-01-02 15:00", "2024-01-22 16:00", 600, -100, 600), trade("2024-01-23 15:00", "2024-02-12 16:00", 600, -100, 600)]


def test_the_calendar_starts_on_the_day_the_first_trade_was_entered():
    # the account must exist on 2 January to hold the first trade; its 30th day is 31 January, with +600 of the 1,000
    rules = {"starting_balance": S, "profit_target": 1000, "drawdown": static(5000), "max_calendar_days": 30}
    o = simulate(rules, HELD_LONG)
    assert (o["start_day"], o["status"], o["rule"], o["day"], o["calendar_days"], o["decided"]) == ("2024-01-02", "failed", "max_calendar_days", "2024-01-31", 30, True)
    # with no limit it passes on 12 February: 30 days of January from the 2nd, and 12 of February = day 42
    free = simulate({k: v for k, v in rules.items() if k != "max_calendar_days"}, HELD_LONG)
    assert (free["status"], free["day"], free["calendar_days"]) == ("passed", "2024-02-12", 42)


def test_monthly_fees_are_counted_from_the_day_the_account_was_opened():
    # 42 calendar days: paid at the start and once more after 30 days
    fees = {"evaluation": {"amount": 100, "billing": "monthly"}}
    o = simulate({"starting_balance": S, "profit_target": 1000, "fees": fees}, HELD_LONG)
    assert (o["status"], o["fees"]["evaluation"]) == ("passed", 200.0)


def test_an_account_never_takes_a_trade_entered_before_it_was_opened():
    # the first trade was entered on 1 January and lost 1,500; an account opened on 3 January never held it. It has the second one's +100
    path = [trade("2024-01-01 15:00", "2024-01-05 16:00", -1500, -1500, 0), trade("2024-01-08 15:00", "2024-01-12 16:00", 100, 0, 100)]
    rules = {"starting_balance": S, "drawdown": static(1500)}
    o = simulate(rules, path, start_day="2024-01-03")
    assert (o["status"], o["balance"], o["start_day"], o["trades_taken"]) == ("unresolved", 50100.0, "2024-01-08", 1)
    r = pass_rate({**rules, "profit_target": 100}, path, per_start=True)
    assert [(x["start"], x["status"]) for x in r["starts_by_day"]] == [("2024-01-01", "failed"), ("2024-01-08", "passed")]


def test_a_start_inside_a_held_trade_leaves_that_trade_out_and_keeps_the_days_after_it():
    # A held Monday to Friday loses 1,000: with Tuesday's +50 the balance is 49,050 at its close, under 49,100, so Monday's account fails.
    # An account opened on Tuesday takes Tuesday's +50 and the next Monday's +70, never A
    path = [trade("2024-01-01 15:00", "2024-01-05 16:00", -1000, -1000, 0), day_trade("2024-01-02", 50), day_trade("2024-01-08", 70)]
    r = pass_rate({"starting_balance": S, "drawdown": static(900)}, path, per_start=True)
    assert [(x["start"], x["status"]) for x in r["starts_by_day"]] == [("2024-01-01", "failed"), ("2024-01-02", "unresolved"), ("2024-01-08", "unresolved")]
    o = simulate({"starting_balance": S, "drawdown": static(900)}, path, start_day="2024-01-02")
    assert (o["balance"], o["trades_taken"], [d["day"] for d in o["daily"]]) == (50120.0, 2, ["2024-01-02", "2024-01-08"])


def test_every_start_of_the_pass_rate_is_the_account_the_simulator_follows_from_that_day():
    import random
    rng = random.Random(3)
    for _ in range(40):
        path, days = [], weekdays_from("2024-01-01", 40)
        for i in range(0, 34):
            if rng.random() < 0.5:
                j, x = i + rng.choice([0, 0, 1, 3, 5]), rng.choice([300, -250, 500, -400])
                path.append(trade(f"{days[i]} {rng.randint(14, 16)}:{rng.randint(0, 59):02d}", f"{days[j]} {rng.randint(17, 19)}:00", x, min(x, 0) - 50, max(x, 0) + 50))
        rules = {"starting_balance": S, "profit_target": 900, "drawdown": static(900), **({"max_calendar_days": 20} if rng.random() < 0.5 else {})}
        for x in pass_rate(rules, path, per_start=True, data_end="2024-03-29")["starts_by_day"]:
            o = simulate(rules, path, start_day=x["start"], data_end="2024-03-29")
            c = o if o["decided"] else o["conservative"]
            assert (o["start_day"], c["status"], c["rule"], c["trading_days"]) == (x["start"], x["status"], x["rule"], x["trading_days"])


# ----------------------------------------------------------------------------- A1: why a start is not settled, in true words
def overnight(n: int) -> list[dict]:
    """A trade every weekday, entered in the afternoon and closed the next morning; no two are open together."""
    days = weekdays_from("2023-01-02", n + 1)
    return [trade(f"{days[i]} 20:30", f"{days[i + 1]} 15:00", x, min(x, 0) - 50, max(x, 0) + 40)
            for i, x in enumerate([260, 240, -220, 180, -260, 260, 240, 180, -220][k % 9] for k in range(n))]


def test_trades_held_overnight_are_not_said_to_end_differently_or_to_be_bounded():
    # one trade at a time, never two orders that end apart: the two readings end the same way on the same day for every start
    r = pass_rate({"starting_balance": S, "profit_target": 3000, "drawdown": {"kind": "trailing_end_of_day", "amount": 2000}}, overnight(200))
    assert r["decided_starts"] == 0 and r["ends_differently"] == 0
    assert r["not_decided_by"] == {"held": 200}
    said = r["not_decided"]
    assert "differently" not in said and "bound" not in said and "between" not in said
    assert "200 starts" in said and "held" in said and "worse than" in said


def test_two_trades_open_together_are_said_to_be_untested_for_their_combined_loss():
    # each is $600 down at some moment while both are open: together 1,200 under a $1,000 drawdown, which neither reading adds up
    path = [trade("2024-01-01 15:00", "2024-01-01 20:00", 600, -600, 600), trade("2024-01-01 15:01", "2024-01-01 20:00", 600, -600, 600)]
    rules = {"starting_balance": S, "profit_target": 1000, "drawdown": static(1000)}
    r = pass_rate(rules, path)
    assert (r["conservative"]["passed"], r["optimistic"]["passed"], r["ends_differently"]) == (1, 1, 0)
    assert r["not_decided_by"] == {"together": 1}
    said = r["not_decided"]
    assert "neither reading tests their combined loss" in said and "worse than" in said
    assert "differently" not in said and "bound" not in said
    assert "together" in simulate(rules, path)["why_codes"]


def test_starts_that_do_end_differently_are_counted_and_only_those():
    # one bar with a low of -900 and a high of +600 under a $1,000 intraday trailing drawdown: high first fails, low first does not
    path = [day_trade("2024-01-01", 0, worst=-900, best=600), day_trade("2024-01-02", 100, worst=0, best=100)]
    r = pass_rate({"starting_balance": S, "profit_target": 100, "drawdown": {"kind": "trailing_intraday", "amount": 1000}}, path)
    assert r["starts"] == 2 and r["ends_differently"] == 1 and r["not_decided_by"] == {"order": 1}
    assert "1 start ends differently" in r["not_decided"] and "between" in r["not_decided"]


def test_a_position_limit_that_leaves_one_trade_at_a_time_settles_the_account():
    # B is not taken, so no two trades of the account were ever open together: nothing is left untested
    o = simulate({"starting_balance": S, "drawdown": static(2000), "position_limit": {"contracts": 1}}, A_B)
    assert (o["decided"], o["status"], o["balance"]) == (True, "unresolved", 50500.0)


def test_a_trade_still_open_when_the_account_passes_is_not_forgotten():
    # B closes at 14:00 with +1,000 and reaches the target while A, entered first, is open and may be 1,900 down: with B's own open loss
    # that could have ended the account before 14:00, and the balance alone cannot tell
    path = [trade("2024-01-01 10:00", "2024-01-01 15:00", 100, -1900, 100), trade("2024-01-01 10:30", "2024-01-01 14:00", 1000, -200, 1000)]
    o = simulate({"starting_balance": S, "profit_target": 1000, "drawdown": static(2000)}, path)
    assert o["decided"] is False and "together" in o["why_codes"]


def test_a_trade_still_open_when_the_last_allowed_day_ends_can_have_ended_the_account_before():
    # Tuesday's first trade loses 150; the second is entered at 15:00 and still open when that day, the only one allowed, ends. At its worst,
    # -1,900, equity was 50,000 - 150 - 1,900 = 47,950, under the 48,000 of the drawdown; whether that was on Tuesday is not recorded
    def one_day(worst: float) -> dict:
        path = [trade("2024-01-02 09:00", "2024-01-02 10:00", -150, -150, 0), trade("2024-01-02 15:00", "2024-01-05 16:00", 100, worst, 100)]
        return simulate({"starting_balance": S, "profit_target": 5000, "drawdown": static(2000), "max_trading_days": 1}, path)
    o = one_day(-1900)
    assert (o["decided"], o["why_codes"], o["conservative"]["rule"], o["conservative"]["day"]) == (False, ["held"], "max_trading_days", "2024-01-02")
    near = one_day(-1800)  # 48,050: it cannot have ended it
    assert (near["decided"], near["rule"], near["day"]) == (True, "max_trading_days", "2024-01-02")


def test_the_warning_that_the_truth_can_be_worse_travels_with_the_answer():
    target = {"starting_balance": S, "profit_target": 3000, "drawdown": {"kind": "trailing_end_of_day", "amount": 2000}}
    for rules in (target, {k: v for k, v in target.items() if k != "profit_target"}):
        assert pass_rate(rules, overnight(60))["answer"].endswith("60 starts held a trade past the end of a day. How far it was down at that moment is not recorded, "
                                                                  "so neither reading tests it fully: the true result can be worse than both.")
    # nothing of the kind when only the order inside a trade is open: there the truth lies between the two readings, which the answer already gives
    path = [day_trade("2024-01-01", 0, worst=-900, best=600), day_trade("2024-01-02", 100, worst=0, best=100)]
    assert "worse than both" not in pass_rate({"starting_balance": S, "profit_target": 100, "drawdown": {"kind": "trailing_intraday", "amount": 1000}}, path)["answer"]


def test_simulated_accounts_are_said_to_differ_only_when_they_end_differently():
    from strata.account.montecarlo import monte_carlo
    m = monte_carlo({"starting_balance": S, "profit_target": 1500, "drawdown": {"kind": "trailing_end_of_day", "amount": 1500}}, overnight(60), n_sims=200, horizon_days=60)
    assert m["accounts_where_the_two_readings_differ"] == 0 and m["accounts_not_decided_by"] == {"held": 200}


# ----------------------------------------------------------------------------- the stored backtests behind the page and the assistant's tools
def stored(trades: list[dict], **more) -> dict:
    """A SYNTHETIC options backtest as the engine keeps one, from the trades above (their clock times taken as New York's)."""
    rows = [{"id": n + 1, "entry_time": t["entry_time"][:-1], "exit_time": t["exit_time"][:-1], "pnl": t["pnl"], "mae": t.get("mae"), "mfe": t.get("mfe"), "commissions": 1.0,
             "slippage": 1.0, "legs": [{"kind": "option", "contracts": t["contracts"]}]} for n, t in enumerate(trades)]
    return {"kind": "backtest", "status": "confirmed", "question": "SYNTHETIC", "plan": {"symbol": "SPY"}, "_trades": rows, **more}


class Kept:
    """What the account tools use of the toolkit: reading stored results."""

    def __init__(self, **records):
        self.records = records
        self.results = self

    def load(self, rid: str) -> dict:
        from strata.plan.toolkit import ToolError
        if rid not in self.records:
            raise ToolError("not_found", f"No result {rid!r} is stored.")
        return self.records[rid]

    def _trades(self, rid: str):
        return self.load(rid)["_trades"], self.load(rid)


@pytest.fixture()
def page(tmp_path, monkeypatch):
    """The account page's routes over the records put in `page.kept`, with its own rule sets file."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from strata.api import account_api as A
    tk = Kept()
    monkeypatch.setattr(A, "_toolkit", lambda: tk)
    monkeypatch.setattr(A, "_store", lambda: tmp_path / "account" / "rule_sets.json")
    app = FastAPI()
    app.include_router(A.router)
    c = TestClient(app)
    c.kept = tk.records
    c.file = tmp_path / "account" / "rule_sets.json"
    return c


def test_the_page_and_the_tools_know_how_far_the_backtest_looked_after_its_last_trade(page):
    from strata.account import tools as AT
    page.kept["options00001"] = stored([day_trade(d, 10) for d in FRIDAYS], period={"tested": {"start": "2024-01-02", "end": "2024-12-27", "sessions": 249}})
    page.kept["futures00001"] = {"kind": "backtest", "status": "confirmed", "asset_class": "future", "plan": {"symbol": "NQ"}, "period": {"first": "2024-01-02", "last": "2024-12-27"},
                                 "_trades": [day_trade(d, 10) for d in FRIDAYS]}
    for rid in ("options00001", "futures00001"):
        r = page.post("/api/account/pass-rate", json={"result_id": rid, "rules": MONTH}).json()
        assert r["input"]["data_end"] == "2024-12-27" and r["failed_by_rule"] == {"max_calendar_days": 8}
        # the accounts shown day by day are the same accounts
        assert {(x["status"], x["rule"]) for x in r["example_accounts"]} == {("failed", "max_calendar_days")}
        tool = AT.account_pass_rate(Kept(**page.kept), MONTH, result_id=rid)
        assert tool["headline"]["failed"] == 8
        assert AT.account_simulate(Kept(**page.kept), MONTH, result_id=rid, start_day=FRIDAYS[-1])["rule"] == "max_calendar_days"
