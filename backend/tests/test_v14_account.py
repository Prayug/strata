"""V14, account rules. Every trade and every backtest here is SYNTHETIC. Each expected figure is worked out by hand in the comment
beside it, or by separate code in this file, never by the function under test."""
from __future__ import annotations

import itertools
import math
import random
from collections import Counter
from datetime import date, datetime, timedelta

import pytest

from strata.account.passrate import pass_rate
from strata.account.rules import parse_rules, reading
from strata.account.simulate import _R, compile_path, judge, simulate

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
    assert "survived to the end of the data 1 time and failed 1 time (1 with no money left; it failed on 1 Jan 2024)" in pass_rate({"starting_balance": 5000}, path)["answer"]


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
    assert "200 starts" in said and "held" in said and "can lie outside both, worse or better" in said  # it can be better too (second round, account_practice 9)


def test_two_trades_open_together_are_said_to_be_untested_for_their_combined_loss():
    # each is $600 down at some moment while both are open: together 1,200 under a $1,000 drawdown, which neither reading adds up
    path = [trade("2024-01-01 15:00", "2024-01-01 20:00", 600, -600, 600), trade("2024-01-01 15:01", "2024-01-01 20:00", 600, -600, 600)]
    rules = {"starting_balance": S, "profit_target": 1000, "drawdown": static(1000)}
    r = pass_rate(rules, path)
    assert (r["conservative"]["passed"], r["optimistic"]["passed"], r["ends_differently"]) == (1, 1, 0)
    assert r["not_decided_by"] == {"together": 1}
    said = r["not_decided"]
    assert "neither reading tests them combined" in said and "can lie outside both, worse or better" in said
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


def test_the_high_of_a_trade_still_open_can_have_raised_an_intraday_threshold_over_its_own_low():
    # an intraday trailing $500: the first trade may have stood at +400 and then at -100 before 10:30, when a second contract broke the position
    # limit. 50,400 - 500 = 49,900 = 50,000 - 100: the drawdown may have ended the account first, and the record cannot tell
    rules = {"starting_balance": S, "drawdown": {"kind": "trailing_intraday", "amount": 500}, "position_limit": {"contracts": 1, "over_limit": "fail"}}
    path = [trade("2024-01-01 10:00", "2024-01-01 15:00", 100, -100, 400), trade("2024-01-01 10:30", "2024-01-01 11:00", 50, 0, 50)]
    o = simulate(rules, path)
    assert (o["decided"], o["why_codes"], o["conservative"]["rule"]) == (False, ["held"], "position_limit")
    path[0]["mfe"] = 399.0  # the threshold never passed 49,899, a dollar under the low
    assert simulate(rules, path)["decided"] is True


def test_the_warning_that_the_truth_can_lie_outside_both_readings_travels_with_the_answer():
    target = {"starting_balance": S, "profit_target": 3000, "drawdown": {"kind": "trailing_end_of_day", "amount": 2000}}
    for rules in (target, {k: v for k, v in target.items() if k != "profit_target"}):
        assert pass_rate(rules, overnight(60))["answer"].endswith("60 starts held a trade past the end of a day. Where it stood at that moment is not recorded, "
                                                                  "so neither reading tests it fully: the true result can lie outside both, worse or better.")
    # nothing of the kind when only the order inside a trade is open: there the truth lies between the two readings, which the answer already gives
    path = [day_trade("2024-01-01", 0, worst=-900, best=600), day_trade("2024-01-02", 100, worst=0, best=100)]
    assert "outside both" not in pass_rate({"starting_balance": S, "profit_target": 100, "drawdown": {"kind": "trailing_intraday", "amount": 1000}}, path)["answer"]


def test_simulated_accounts_are_said_to_differ_only_when_they_end_differently():
    from strata.account.montecarlo import monte_carlo
    m = monte_carlo({"starting_balance": S, "profit_target": 1500, "drawdown": {"kind": "trailing_end_of_day", "amount": 1500}}, overnight(60), n_sims=200, horizon_days=60)
    assert m["accounts_where_the_two_readings_differ"] == 0 and m["accounts_not_decided_by"] == {"held": 200}


# what "settled" and "the truth lies between the two readings" claim, tried on accounts whose every price is known
MONDAY, STEP = datetime(2025, 1, 6), timedelta(minutes=10)


def priced(rng: random.Random, held: bool, together: bool) -> list[tuple]:
    """Made-up trades whose open result is known every ten minutes: (the step of the entry, the result after each step since)."""
    book, at = [], 84
    for _ in range(rng.randint(2, 14)):
        at += rng.choice([1, 3, 10, 60, 144])
        n = rng.choice([1, 2, 5, 12] + [150, 300] * held)
        if not held and at % 144 + n >= 143:
            at += 228 - at % 144  # the next day at two in the afternoon
        book.append((at, list(itertools.accumulate(rng.choice([-300, -150, -50, 0, 50, 150, 300]) for _ in range(n)))))
        at += 0 if together else n
    return book


def day_of(step: int) -> str:
    return (MONDAY + step * STEP).date().isoformat()


def kept(rng: random.Random, at: int, values: list[float]) -> dict:
    """What a backtest keeps of such a trade: its result with its worst and best moment, or with bars of a few steps each."""
    when = lambda step: (MONDAY + step * STEP).isoformat()[:16].replace("T", " ")
    if rng.random() < 0.5:
        return trade(when(at), when(at + len(values)), values[-1], min(0, *values, 0), max(0, *values, 0))
    k = rng.choice([1, 2, 4])
    bars = [(i, values[i:i + k]) for i in range(0, len(values), k)]
    return trade(when(at), when(at + len(values)), values[-1],
                 marks=[{"time": when(at + i + len(b)).replace(" ", "T") + ":00Z", "low": min(b), "high": max(b), "close": b[-1]} for i, b in bars])


def real_ending(rules: dict, book: list[tuple], first: str) -> tuple[str, str | None]:
    """How the account opened on `first` ended, and by which rule, followed step by step with the open results of all its trades added up."""
    start, kind, amount, daily = rules["starting_balance"], rules["drawdown"]["kind"], rules["drawdown"]["amount"], rules.get("daily_loss_limit")
    book = [b for b in book if day_of(b[0]) >= first]
    balance = highest = opening = start
    on, today, stopped = [], "", False

    def levels() -> tuple[float, float]:
        return (start if kind == "static" else highest) - amount, opening - daily["amount"] if daily else -math.inf

    def close(result: float) -> tuple | None:
        nonlocal balance, highest, stopped
        balance += result
        floor, limit = levels()
        if balance <= floor and (floor >= limit or daily["on_breach"] == "stop_for_day"):
            return "failed", "drawdown"
        if balance <= limit:
            if daily["on_breach"] == "fail":
                return "failed", "daily_loss_limit"
            stopped = True
        highest = max(highest, balance) if kind == "trailing_intraday" else highest
        return ("passed", None) if balance - start >= rules["profit_target"] else None

    for k in range(min(a for a, _ in book), max(a + len(v) for a, v in book) + 1):
        if day_of(k) != today:
            highest = max(highest, balance) if kind == "trailing_end_of_day" else highest
            today, opening, stopped = day_of(k), balance, False
        floor, limit = levels()
        equity = balance + sum(v[k - a - 1] for a, v in on)
        if on and equity <= max(floor, limit):
            if floor >= limit or daily["on_breach"] == "fail":
                return "failed", "drawdown" if floor >= limit else "daily_loss_limit"
            on = []
            if end := close(equity - balance):
                return end
            stopped = True
        elif kind == "trailing_intraday":
            highest = max(highest, equity)
        while closing := [b for b in on if b[0] + len(b[1]) == k]:
            on.remove(closing[0])
            if end := close(closing[0][1][-1]):
                return end
            if stopped and on:  # that result stopped the day: what is still open is closed now
                rest, on = sum(v[k - a - 1] for a, v in on), []
                if end := close(rest):
                    return end
        if not stopped:
            on += [b for b in book if b[0] == k]
    return "unresolved", None


@pytest.mark.parametrize("held, together", [(False, False), (True, False), (False, True), (True, True)])
def test_a_settled_start_really_ended_that_way_and_the_truth_lies_between_the_readings_where_that_is_said(held, together):
    rank = {"failed": 0, "unresolved": 1, "passed": 2}
    rng, met = random.Random(3), Counter()
    for _ in range(1200):
        rules = {"starting_balance": S, "profit_target": rng.choice([300, 600, 1200]),
                 "drawdown": {"kind": rng.choice(["static", "trailing_end_of_day", "trailing_intraday"]), "amount": rng.choice([400, 800, 1500])}}
        if rng.random() < 0.75:
            rules["daily_loss_limit"] = {"amount": rng.choice([200, 400, 700]), "on_breach": rng.choice(["stop_for_day", "stop_for_day", "fail"])}
        book = priced(rng, held, together)
        path = compile_path([kept(rng, *b) for b in book])
        n = rng.randrange(len(path.starts))
        strict, kind, why = judge(path, n, _R(parse_rules(rules)))
        true, codes = real_ending(rules, book, path.starts[n][0].isoformat()), {c for c, _ in why}
        if not codes:
            met["settled"] += 1
            assert true == (kind["status"], kind["rule"]) == (strict["status"], strict["rule"]), (rules, book)
        elif codes <= {"order", "forced_close"}:
            met["between"] += 1
            assert rank[strict["status"]] <= rank[true[0]] <= rank[kind["status"]], (rules, book)
        else:
            met["worse than both"] += rank[true[0]] < rank[strict["status"]]
    assert met["settled"] > 200 and met["between"] > 5
    assert (met["worse than both"] > 3) == (held or together)  # the warning is no empty one: it comes true for some of the accounts it is given for


# ----------------------------------------------------------------------------- A8: the interval of a pass rate
ONE_DAY_EACH = {"starting_balance": S, "profit_target": 1000, "drawdown": static(1000)}


def one_day_each(outcomes: str) -> list[dict]:
    """A trade a day that ends the account opened that day: P passes it (+1,000), F fails it (-1,000), o leaves it open (+10)."""
    result = {"P": 1000, "F": -1000, "o": 10}
    return [day_trade(d, result[k]) for d, k in zip(weekdays_from("2020-01-01", len(outcomes)), outcomes)]


def test_an_interval_never_reaches_a_rate_that_the_counted_starts_rule_out():
    import math

    import numpy as np
    from scipy.stats import t as student
    # 130 passes and 557 failures, the passes in two long runs: 18.92%. A true rate of 0% is impossible, since 130 starts did pass
    runs = ("F" * 278 + "P" * 65) * 2 + "F"
    assert (runs.count("P"), runs.count("F")) == (130, 557)
    iv = pass_rate(ONE_DAY_EACH, one_day_each(runs), n_boot=1000, seed=7)["interval_95"]
    assert 0 < iv["low_percent"] < 100 * 130 / 687 < iv["high_percent"] < 100
    # the same interval by separate code: the standard error of whole blocks drawn again (sums of blocks, from running totals), put on the scale
    # of the odds, ln(p / (1 - p)), where no limit can reach 0% or 100%
    n, block = 687, iv["block_days"]
    k = math.ceil(n / block)
    first = np.random.default_rng(7).integers(0, n - block + 1, size=(1000, k))
    total = np.concatenate([[0], np.cumsum([c == "P" for c in runs])])
    length = np.array([block] * (k - 1) + [n - block * (k - 1)])
    rates = (total[first + length] - total[first]).sum(axis=1) / n
    p, pieces = 130 / 687, n / block
    half = student.ppf(0.975, pieces - 1) * rates.std() * math.sqrt(pieces / (pieces - 1)) / (p * (1 - p))
    odds = math.log(p / (1 - p))
    assert (iv["low_percent"], iv["high_percent"]) == pytest.approx([100 / (1 + math.exp(-(odds - half))), 100 / (1 + math.exp(-(odds + half)))], abs=0.006)


def test_the_limits_of_an_interval_worked_out_by_hand():
    # the owner's 18.92% was printed as 0.0% to 44.9%: the error is 44.9 - 18.92 = 25.98 points either way. ln(0.1892 / 0.8108) = -1.4550;
    # 0.2598 / (0.1892 x 0.8108) = 1.6933; so -3.1483 and 0.2383, which are 4.1% and 55.9%
    from strata.account.passrate import _limits
    assert _limits(100 * 130 / 687, 44.9 - 100 * 130 / 687) == pytest.approx((4.12, 55.93), abs=0.02)
    # one pass among 687 starts: the low end is small and is not printed as the 0 it cannot be
    iv = pass_rate(ONE_DAY_EACH, one_day_each("F" * 300 + "P" + "F" * 386), n_boot=200)["interval_95"]
    assert 0.01 <= iv["low_percent"] < 100 / 687 < iv["high_percent"] < 5


# ----------------------------------------------------------------------------- A17: a share is calculated once, from its counts
def test_a_share_is_calculated_once_from_its_counts_with_one_decimal():
    from decimal import ROUND_HALF_UP, Decimal

    from strata.account.passrate import share
    assert (share(6, 13), share(145, 715), share(4, 4), share(0, 9)) == ("46.2%", "20.3%", "100.0%", "0.0%")
    for n in range(1, 160):
        for k in range(n + 1):
            assert share(k, n) == f"{(Decimal(100 * k) / Decimal(n)).quantize(Decimal('0.1'), ROUND_HALF_UP)}%"
    # one pass among 3,000 is not "0.0%", and one failure among them is not "100.0%"
    assert (share(1, 3000), share(2999, 3000)) == ("under 0.1%", "over 99.9%")


def test_the_sentences_give_the_share_of_the_counts_they_name():
    six = pass_rate(ONE_DAY_EACH, one_day_each("PPPPPPFFFFFFF"))
    assert "6 of the 13 starts that ended within the data passed, 46.2%" in six["answer"]
    many = pass_rate(ONE_DAY_EACH, one_day_each("P" * 145 + "F" * 570 + "oo"), n_boot=50)
    assert "145 of the 715 starts that ended within the data passed, 20.3%" in many["answer"]
    # the two still running, counted as all failed or all passed: 145 of 717 = 20.22%, 147 of 717 = 20.50%
    assert "all failed or all passed: 20.2% to 20.5%" in many["answer"]


# ----------------------------------------------------------------------------- A18: a simulated share says what it is a share of
def test_the_simulated_share_is_of_the_accounts_that_finished_and_says_so():
    import random
    rng = random.Random(31)
    path = [day_trade(d, x := rng.choice([300, 280, 260, -270, -290]), min(x, 0) - 30, max(x, 0) + 30) for d in weekdays_from("2023-01-02", 420)]
    from strata.account.montecarlo import monte_carlo
    m = monte_carlo({"starting_balance": S, "profit_target": 9000, "drawdown": static(5000)}, path, n_sims=2000, horizon_days=250, block_days=5)
    c = m["conservative"]
    assert (c["passed"] + c["failed"] + c["still_open"], c["finished"]) == (2000, c["passed"] + c["failed"])
    # counted by hand from the counts, not from the tool's own percentages: 99.9% of the 1,908 that finished, 4.6% of all still open
    of_finished, open_ = round(100 * c["passed"] / (c["passed"] + c["failed"]), 1), round(100 * c["still_open"] / 2000, 1)
    assert (of_finished, open_) == (99.9, 4.6)
    assert f"{of_finished}% of the {c['finished']:,} that finished passed" in m["answer"] and f"{c['still_open']} ({open_}% of all)" in m["answer"]
    assert f"{100 * c['passed'] / 2000:.1f}%" not in m["answer"]  # 95.3%, the share of all, is not put beside the history's rate of finished starts


def test_simulated_accounts_with_no_target_are_said_to_fail_or_survive_never_to_pass():
    from strata.account.montecarlo import monte_carlo
    m = monte_carlo({"starting_balance": S, "drawdown": static(1500)}, one_day_each("PFFPFPPFFP" * 5), n_sims=400, horizon_days=20)
    c = m["conservative"]
    assert f"{c['failed']} failed" in m["answer"] and f"{c['still_open']} survived" in m["answer"]
    assert "no profit target" in m["answer"] and "that finished passed" not in m["answer"]
    assert "still running then has survived" in " ".join(m["assumptions"]) and "never as a pass" not in " ".join(m["assumptions"])


def test_with_no_target_no_sentence_of_the_answer_speaks_of_passing_except_to_say_that_nothing_can(page):
    import re
    page.kept["f"] = stored([day_trade(d, x) for d, x in zip(weekdays_from("2024-01-01", 40), (-600, 300, 400, -500, 200) * 8)])
    r = page.post("/api/account/pass-rate", json={"result_id": "f", "rules": {"starting_balance": S, "drawdown": static(1000), "max_trading_days": 20}, "compare_with": {"size": 0.5}}).json()

    def sentences(x) -> list[str]:
        if isinstance(x, dict):
            return [s for k, v in x.items() if k not in ("days_are", "is") for s in sentences(v)]
        return [s for v in x for s in sentences(v)] if isinstance(x, list) else re.split(r"(?<=[.;:]) ", x) if isinstance(x, str) and " " in x else []
    said = [s for s in sentences(r) if re.search(r"\bpass", s, re.I)]
    assert said and all(re.search(r"\bno (start|account) can pass|never passes|not (a )?pass(ing)?\b|no pass rate", s) for s in said), said


# ----------------------------------------------------------------------------- A22: a rate that is only the kinder one says so
def test_a_rate_that_exists_only_in_the_kinder_reading_is_called_that():
    path = one_day_each("PFPFPF")
    del path[2]["mae"], path[2]["mfe"]  # one trade of six with no record of its ups and downs: a win, whose way there could have failed the account
    out = pass_rate(ONE_DAY_EACH, path)
    assert out["conservative"] is None and out["pass_rate"]["reading"] == "optimistic"
    assert "kinder" in out["answer"].split(",")[0] and "cannot be given" in out["answer"].split(":")[0]
    assert "kinder" in pass_rate({k: v for k, v in ONE_DAY_EACH.items() if k != "profit_target"}, path)["answer"].split(",")[0]


def test_the_two_rates_are_not_said_to_be_over_the_same_starts():
    # intraday trailing $1,000. Monday makes a new high of +600 and a low of -900 in one bar and ends at 0; Tuesday +10. High first: Monday's
    # account fails; low first: it is still running. So one reading has 1 finished start and the other none
    path = [day_trade("2024-01-01", 0, worst=-900, best=600), day_trade("2024-01-02", 10, worst=0, best=10)]
    out = pass_rate({"starting_balance": S, "profit_target": 5000, "drawdown": {"kind": "trailing_intraday", "amount": 1000}}, path)
    assert (out["conservative"]["failed"], out["optimistic"]["failed"]) == (1, 0)
    assert "same starts" not in out["pass_rate"]["bounds_are"] and "each over the starts that finished under that reading" in out["pass_rate"]["bounds_are"]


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


# ----------------------------------------------------------------------------- results A2: figures made from an out-of-date backtest say so
@pytest.fixture()
def real(tmp_path):
    """The application's own toolkit over a folder of stored results and an empty market store."""
    import json

    from strata.config import ENGINE_VERSION
    from strata.data.store import MarketStore
    from strata.plan.toolkit import Toolkit
    (tmp_path / "plan_results").mkdir()
    tk = Toolkit(store=MarketStore(tmp_path / "market"), results=tmp_path / "plan_results", runs_dir=tmp_path / "results")

    def keep(rid: str, engine: str | None = None, **more) -> str:
        plan = {"kind": "backtest", "symbol": "SPY", "exits": {"stop_loss": {"percent": 50}}, "costs": {"slippage_percent": 1}}
        rec = stored([day_trade(d, x) for d, x in zip(weekdays_from("2024-01-01", 6), (900, -300, 700, -1200, 400, 800))], plan=plan, result_id=rid,
                     engine_version=engine or ENGINE_VERSION, **more)
        (tmp_path / "plan_results" / f"{rid}.json").write_text(json.dumps(rec))
        return rid
    tk.keep = keep
    return tk


RULES_1500 = {"starting_balance": S, "profit_target": 1500, "drawdown": static(1000)}


def test_every_account_tool_says_that_its_backtest_is_out_of_date_and_the_answer_says_it_first(real):
    # engine 7.2.2 with a stop and slippage: the correction of 7.2.3 (stops looked at recorded prices) applies to it, so its trades may change
    from strata.account import tools as AT
    old, new = real.keep("aaaaaaaaaaaa", "7.2.2"), real.keep("bbbbbbbbbbbb")
    for out in (AT.account_simulate(real, RULES_1500, result_id=old), AT.account_pass_rate(real, RULES_1500, result_id=old), AT.account_monte_carlo(real, RULES_1500, result_id=old, n_sims=50)):
        assert out["input"]["stale"]["level"] == "affected" and any("7.2.3" in r for r in out["input"]["stale"]["reasons"])
    assert "a correction made since applies to the backtest" in AT.account_pass_rate(real, RULES_1500, result_id=old)["headline"]["say_first"]
    assert "a correction made since applies to the backtest" in AT.account_monte_carlo(real, RULES_1500, result_id=old, n_sims=50)["answer"]
    fresh = AT.account_pass_rate(real, RULES_1500, result_id=new)
    assert "stale" not in fresh["input"] and "correction" not in fresh["headline"]["say_first"]


def test_the_page_is_told_that_its_backtest_is_out_of_date(page, real, monkeypatch):
    from strata.api import account_api as A
    monkeypatch.setattr(A, "_toolkit", lambda: real)
    ask = lambda rid: page.post("/api/account/pass-rate", json={"result_id": rid, "rules": RULES_1500}).json()["backtest"]
    assert ask(real.keep("aaaaaaaaaaaa", "7.2.2"))["stale"]["level"] == "affected"
    fresh = ask(real.keep("bbbbbbbbbbbb"))
    from strata.plan import words
    assert fresh["stale"] is None and fresh["title"] == words.title(real.results.load("bbbbbbbbbbbb")["plan"]), "it is named by its plan, not by what somebody typed"


def test_a_withheld_backtest_is_refused_on_the_page_in_words_that_name_no_tool(page, real, monkeypatch):
    from strata.api import account_api as A
    monkeypatch.setattr(A, "_toolkit", lambda: real)
    r = page.post("/api/account/pass-rate", json={"result_id": real.keep("cccccccccccc", status="withheld"), "rules": RULES_1500})
    assert r.status_code == 422 and "withheld" in r.json()["detail"] and "get_research" not in r.json()["detail"] and "deleted" not in r.json()["detail"]


# ----------------------------------------------------------------------------- A7: a saved rule set is never replaced or lost by one click
def test_a_saved_rule_set_is_replaced_only_when_asked_for(page):
    import json
    mine = {"starting_balance": 50000, "drawdown": static(2500), "source": "the firm's page", "checked_on": "2026-12-01"}
    first = page.put("/api/account/rule-sets/My 50K", json={"rules": mine})
    assert first.status_code == 200
    kept = page.file.read_bytes()
    saved = json.loads(kept)["My 50K"]["saved"]
    for name in ("My 50K", "my 50k", "  MY 50K "):  # the same name to a reader, whatever its capitals
        again = page.put(f"/api/account/rule-sets/{name}", json={"rules": {"starting_balance": 25000}})
        assert again.status_code == 409 and again.json()["detail"] == {"kind": "exists", "name": "My 50K", "saved": saved}
        assert page.file.read_bytes() == kept
    yes = page.put("/api/account/rule-sets/my 50k", json={"rules": {"starting_balance": 25000}, "replace": True})
    assert yes.status_code == 200
    # replaced, not kept beside it: one rule set, under the name as it is written now
    assert [(s["name"], s["rules"]["starting_balance"]) for s in page.get("/api/account/rule-sets").json()["saved"]] == [("my 50k", 25000)]
    # another name is saved beside it without a question
    assert page.put("/api/account/rule-sets/My 25K", json={"rules": {"starting_balance": 25000}}).status_code == 200
    assert len(json.loads(page.file.read_text())) == 2


def test_replacing_one_of_two_names_that_differ_only_in_capitals_leaves_the_other(page):
    # V13 could leave both in the file: saving again under one of them touches that one only
    import json
    page.file.parent.mkdir(parents=True)
    page.file.write_text(json.dumps({"My 50K": {"rules": {"starting_balance": 1000}, "saved": "a"}, "my 50k": {"rules": {"starting_balance": 2000}, "saved": "b"}}))
    assert page.put("/api/account/rule-sets/my 50k", json={"rules": {"starting_balance": 3000}}).json()["detail"]["name"] == "my 50k"
    assert page.put("/api/account/rule-sets/my 50k", json={"rules": {"starting_balance": 3000}, "replace": True}).status_code == 200
    assert {k: v["rules"]["starting_balance"] for k, v in json.loads(page.file.read_text()).items()} == {"My 50K": 1000, "my 50k": 3000}


def test_a_damaged_file_of_rule_sets_is_still_refused_in_one_sentence_even_when_replacing(page):
    page.file.parent.mkdir(parents=True)
    page.file.write_text("{ not json")
    r = page.put("/api/account/rule-sets/My 50K", json={"rules": {"starting_balance": 50000}, "replace": True})
    assert r.status_code == 409 and isinstance(r.json()["detail"], str) and page.file.read_text() == "{ not json"


# ----------------------------------------------------------------------------- A3: "trading days" are days with a trade, and the calendar is said beside them
def every_friday() -> list[dict]:
    """One trade every Friday from 3 Jan 2020 to 22 Dec 2023, 208 of them: +400, +400 or -350."""
    import random
    rng = random.Random(2)
    fridays = [d for d in weekdays_from("2020-01-01", 1040) if date.fromisoformat(d).weekday() == 4]
    return [day_trade(d, x := rng.choice([400, 400, -350]), min(x, 0) - 20, max(x, 0) + 20) for d in fridays]


def test_a_strategy_that_trades_on_fridays_is_not_said_to_pass_in_a_fifth_of_the_time(page):
    path, rules = every_friday(), {"starting_balance": S, "profit_target": 3000, "drawdown": {"kind": "trailing_end_of_day", "amount": 2000}, "max_trading_days": 60}

    def followed(i: int) -> tuple[str, int, int] | None:
        """One account by hand, from Friday number i: how it ended, after how many trades and how many calendar days."""
        balance = top = 0.0
        for n, t in enumerate(path[i:], start=1):
            days = (date.fromisoformat(t["trade_date"]) - date.fromisoformat(path[i]["trade_date"])).days + 1
            if balance + t["mae"] <= top - 2000:
                return "failed", n, days
            balance += t["pnl"]
            top = max(top, balance)
            if balance >= 3000:
                return "passed", n, days
            if n == 60:
                return "failed", n, days
        return None

    mine = [followed(i) for i in range(len(path))]
    took = sorted(x[2] for x in mine if x and x[0] == "passed")
    assert len(took) == 160 and took[80] == 127 and took[-1] == 337  # 160 passed; the middle one took 127 calendar days for its 19 trades
    page.kept["f"] = stored(path)
    r = page.post("/api/account/pass-rate", json={"result_id": "f", "rules": rules}).json()
    assert (r["conservative"]["passed"], r["trading_days_to_pass"]["median"]) == (160, 19)
    assert (r["calendar_days_to_pass"]["median"], r["calendar_days_to_pass"]["max"]) == ((took[79] + took[80]) / 2, 337)
    lasted = sorted(x[2] for x in mine if x and x[0] == "failed")
    assert (r["calendar_days_to_fail"]["min"], r["calendar_days_to_fail"]["max"]) == (lasted[0], lasted[-1])
    assert [x["calendar_days"] for x in r["starts_by_day"] if x["status"] != "unresolved"] == [x[2] for x in mine if x]
    # four years of Fridays: 207 weeks and a day, 1,036 weekdays. 208 days with a trade are not a short history
    assert (r["path"]["trading_days"], r["path"]["weekdays_in_span"]) == (208, 1036)
    assert {x["calendar_days"] for x in r["example_accounts"]} <= set(took + lasted)


def test_a_short_sample_is_short_in_time_not_in_days_with_a_trade():
    from strata.account.tools import _path_of
    fridays = every_friday()

    def sample(trades: list[dict]) -> str | None:
        rec = {"kind": "backtest", "status": "confirmed", "asset_class": "future", "_trades": trades}
        tk = type("Tk", (), {"_trades": lambda self, ref: (trades, rec)})()
        return _path_of(tk, None, "x")[1].get("sample")

    import strata.futures.tools as FT
    keep, FT.account_path = FT.account_path, lambda rec: [dict(t) for t in rec["_trades"]]
    try:
        assert sample(fridays) is None  # 208 trade dates over four years
        short = sample(fridays[:49])    # 49 Fridays: 48 weeks and a day, 241 weekdays, under a year
        assert short.startswith("A short sample") and "49 trade dates" in short
        assert sample(fridays[:51]) is None  # 50 weeks and a day, 251 weekdays
    finally:
        FT.account_path = keep


def test_the_rules_are_read_back_saying_that_days_without_a_trade_are_not_counted():
    said = reading(parse_rules({"starting_balance": S, "profit_target": 3000, "max_trading_days": 60}))
    assert "60 days with a trade" in said and "days without a trade are not counted" in said
    # with no target nothing can pass, so the sentence does not speak of passing
    funded = reading(parse_rules({"starting_balance": S, "max_trading_days": 60, "max_calendar_days": 90, "payout": {"profit_split_percent": 80, "min_trading_days_between": 5}}))
    assert "60 days with a trade" in funded and "5 days with a trade" in funded and "not passed" not in funded


# ----------------------------------------------------------------------------- the same starts under a second setting: which changed, and the first rule that made the difference
def compared(rules: dict, trades: list[dict], other: dict, **more) -> dict:
    return pass_rate(rules, trades, compare_with=other, n_boot=50, **more)["comparison"]


def in_words(row: dict) -> tuple:
    f = row["first_rule"]
    return row["start"], tuple(row["before"].values()), tuple(row["after"].values()), (f["rule"], f["did"], f["day"], f["in"])


def test_twice_the_size_turns_a_pass_into_a_failure_and_the_start_and_the_rule_are_named():
    # Mon -600, then +600, +600, +600; target 1,000, fixed drawdown 1,000.
    # Size 1: Monday's account goes -600, 0, 600, 1,200 and passes on Thursday; Tuesday's passes on Wednesday, Wednesday's on Thursday; Thursday's is still at 600.
    # Size 2: Monday's is down 1,200 on the first day and fails; the others make 1,200 on their first day and pass.
    trades = [day_trade(d, x) for d, x in zip(weekdays_from("2024-01-01", 4), (-600, 600, 600, 600))]
    c = compared({"starting_balance": S, "profit_target": 1000, "drawdown": static(1000)}, trades, {"size": 2})
    assert [in_words(x) for x in c["switched"]] == [("2024-01-01", ("passed", None, "2024-01-04"), ("failed", "drawdown", "2024-01-01"),
                                                     ("drawdown", "ended_the_account", "2024-01-01", "after"))]
    assert c["counts"] == {"passed_to_failed": 1, "passed_to_passed": 2, "still_running_to_passed": 1}
    assert (c["starts"], c["compared"], c["left_out"], c["reading"]) == (4, 3, 1, "conservative")
    # without the change 3 of the 3 that finished passed; with it 3 of 4
    assert "With the change, 3 of the 4 starts that finished passed, 75.0%; without it, 3 of the 3, 100.0%." in c["answer"]
    assert "Of the 3 starts with a result both ways, 1 changed, from passed to failed. The first rule to make a difference was the drawdown limit." in c["answer"]
    assert "The other 1 was still running when the data ended" in c["answer"]
    same = compared({"starting_balance": S, "profit_target": 1000, "drawdown": static(1000)}, trades, {"size": 1})
    assert same["switched"] == [] and "none changed its result" in same["answer"]


def test_a_fixed_drawdown_instead_of_a_trailing_one_turns_a_failure_into_a_pass():
    # +900, -1,000, +1,100. Trailing 1,000 below the highest close: after Monday the threshold is -100 and Tuesday touches it. Fixed at -1,000: -100 is alive, and Wednesday makes 1,000.
    trades = [day_trade(d, x) for d, x in zip(weekdays_from("2024-01-01", 3), (900, -1000, 1100))]
    rules = {"starting_balance": S, "profit_target": 1000, "drawdown": {"kind": "trailing_end_of_day", "amount": 1000}}
    c = compared(rules, trades, {"rules": {**rules, "drawdown": static(1000)}})
    assert [in_words(x) for x in c["switched"]] == [("2024-01-01", ("failed", "drawdown", "2024-01-02"), ("passed", None, "2024-01-03"),
                                                     ("drawdown", "ended_the_account", "2024-01-02", "before"))]


def test_the_first_rule_can_be_one_that_did_not_end_the_account():
    target = {"starting_balance": S, "profit_target": 1000, "drawdown": static(1000)}
    # a daily limit of 300: Monday loses 300 and stops, so its +1,300 is never taken; then -300 a day until Thursday reaches -1,000
    path = [trade("2024-01-01 14:00", "2024-01-01 15:00", -300, -300, 0), trade("2024-01-01 16:00", "2024-01-01 17:00", 1300, 0, 1300)]
    path += [day_trade(d, -300) for d in weekdays_from("2024-01-02", 3)]
    c = compared(target, path, {"rules": {**target, "daily_loss_limit": {"amount": 300, "on_breach": "stop_for_day"}}})
    assert in_words(c["switched"][0]) == ("2024-01-01", ("passed", None, "2024-01-01"), ("failed", "drawdown", "2024-01-04"),
                                          ("daily_loss_limit", "stopped_the_day", "2024-01-01", "after"))
    # a consistency rule: +1,000 on one day is the whole profit, so the target does not count; two days of -1,000 later the account is over
    path = [day_trade(d, x) for d, x in zip(weekdays_from("2024-01-01", 3), (1000, -1000, -1000))]
    c = compared(target, path, {"rules": {**target, "consistency": {"max_day_percent": 50}}})
    assert in_words(c["switched"][0]) == ("2024-01-01", ("passed", None, "2024-01-01"), ("failed", "drawdown", "2024-01-03"),
                                          ("consistency", "held_back_the_target", "2024-01-01", "after"))
    c = compared(target, path, {"rules": {**target, "min_trading_days": 2}})
    assert in_words(c["switched"][0])[3] == ("min_trading_days", "held_back_the_target", "2024-01-01", "after")


def test_with_no_target_accounts_fail_or_survive_and_a_refused_trade_is_named():
    # one contract a trade and a limit of one: at size 2 every trade is refused, so nothing is lost and nothing was tested
    funded = {"starting_balance": S, "drawdown": static(1000), "position_limit": {"contracts": 1}}
    trades = [day_trade(d, -600) for d in weekdays_from("2024-01-01", 2)]
    c = compared(funded, trades, {"size": 2})
    assert [in_words(x) for x in c["switched"]] == [("2024-01-01", ("failed", "drawdown", "2024-01-02"), ("survived", None, None),
                                                     ("position_limit", "refused_a_trade", "2024-01-01", "after"))]
    assert c["counts"] == {"failed_to_survived": 1, "survived_to_survived": 1} and c["left_out"] == 0
    assert "%" not in c["answer"] and "pass" not in c["answer"] and "With the change, 0 of the 2 starts failed; without it, 1." in c["answer"]
    # against a rule set with a target, an account that passed and one that went on to the end of the data differ by the target itself
    path = [day_trade(d, 500) for d in weekdays_from("2024-01-01", 2)]
    c = compared({"starting_balance": S, "profit_target": 1000}, path, {"rules": {"starting_balance": S}})
    assert [in_words(x) for x in c["switched"]] == [("2024-01-01", ("passed", None, "2024-01-02"), ("survived", None, None), ("profit_target", "was_reached", "2024-01-02", "before"))]


def sized(trades: list[dict], k: float) -> list[dict]:
    scale = lambda t: {**t, **{f: t[f] * k for f in ("pnl", "contracts", "mae", "mfe") if f in t}}
    return [{**scale(t), **({"marks": [{**m, **{f: m[f] * k for f in ("low", "high", "close")}} for m in t["marks"]]} if "marks" in t else {})} for t in trades]


def test_a_comparison_gives_what_each_setting_gives_when_it_is_followed_alone():
    # against `ref`, the account followed by separate code (test_v13_account_verify.py), and against the product run once for each setting
    import random
    from collections import Counter

    from tests.test_v13_account_verify import entered_on, ref, rnd_held, rnd_path, rnd_rules
    rng, kinds, checked = random.Random(14), Counter(), 0
    for _ in range(420):
        trades = rnd_path(rng, levels=("marks", "mae_mfe")) if rng.random() < 0.6 else rnd_held(rng)
        for t in trades:
            if "marks" not in t and "mae" not in t:
                t["mae"], t["mfe"] = min(0.0, t["pnl"]), max(0.0, t["pnl"])
        starts = sorted({entered_on(t) for t in trades})
        if not starts:
            continue
        a, k, k2 = rnd_rules(rng), rng.choice([1, 1, 2]), rng.choice([0.5, 1, 2, 3])
        b = rng.choice([a, {**a, "drawdown": {"kind": rng.choice(["static", "trailing_end_of_day", "trailing_intraday"]), "amount": rng.choice([300, 800])}}, rnd_rules(rng)])
        c = compared(a, trades, {"rules": b, "size": k2}, size=k)
        assert c["reading"] == "conservative"
        alone = [pass_rate(r, trades, size=z, n_boot=50, per_start=True)["starts_by_day"] for r, z in ((a, k), (b, k2))]
        want, counts = [], Counter()
        for i, start in enumerate(starts):
            side = []
            for r, z, mine in ((a, k, alone[0][i]), (b, k2, alone[1][i])):
                o = ref(r, sized(trades, z), "con", i)
                assert (o["status"], o["rule"]) == (mine["status"], mine["rule"])
                name = o["status"] if o["status"] != "unresolved" else "still_running" if "profit_target" in r else "survived"
                side.append((name, o["rule"], o["day"] if name in ("passed", "failed") else None))
            counts[f"{side[0][0]}_to_{side[1][0]}"] += 1
            if side[0][0] != side[1][0] and "still_running" not in (side[0][0], side[1][0]):
                want.append((start, *side))
        assert [in_words(x)[:3] for x in c["switched"]] == want and c["counts"] == dict(counts)
        assert c["compared"] == sum(n for pair, n in counts.items() if "still_running" not in pair) == c["starts"] - c["left_out"]
        kinds.update(f"{x[1][0]}_to_{x[2][0]}" for x in want)
        checked += len(starts)
    assert checked > 3000 and all(kinds[x] > 20 for x in ("passed_to_failed", "failed_to_passed", "survived_to_failed", "failed_to_survived"))


def by_diary(rules: dict, days: list[tuple], i: int, k: float) -> tuple[str, list]:
    """One account by hand, on one trade a day whose worst moment is its own result: how it ended, and everything a rule did to it on the way, reaching the target included."""
    balance = top = best = 0.0
    traded, acts, dd, target = 0, [], rules["drawdown"], rules.get("profit_target")
    for day, x, contracts in ((d, x * k, c * k) for d, x, c in days[i:]):
        if contracts > rules.get("position_limit", {}).get("contracts", 1e9):
            acts.append((day, "position_limit", "refused_a_trade"))
            continue
        traded, before, balance = traded + 1, balance, balance + x
        if balance <= (top if dd["kind"] == "trailing_end_of_day" else 0.0) - dd["amount"]:
            return "failed", acts + [(day, "drawdown", "ended_the_account")]
        if before - balance >= rules.get("daily_loss_limit", {}).get("amount", 1e9):
            acts.append((day, "daily_loss_limit", "stopped_the_day"))
        if target and balance >= target:
            acts.append((day, "profit_target", "was_reached"))
            if traded < rules.get("min_trading_days", 0):
                acts.append((day, "min_trading_days", "held_back_the_target"))
            elif "consistency" in rules and max(best, x) > rules["consistency"]["max_day_percent"] / 100 * balance:
                acts.append((day, "consistency", "held_back_the_target"))
            else:
                return "passed", acts
        best, top = max(best, x), max(top, balance)
        if traded == rules.get("max_trading_days"):
            return "failed", acts + [(day, "max_trading_days", "ended_the_account")]
    return "still running" if target else "survived", acts


def test_the_first_rule_is_the_first_thing_a_rule_did_to_only_one_of_the_two_accounts():
    import random
    rng, seen, checked = random.Random(41), set(), 0

    def some_rules() -> dict:
        r = {"starting_balance": S, "drawdown": {"kind": rng.choice(["static", "trailing_end_of_day"]), "amount": rng.choice([800, 1200, 2000])}}
        for name, chance, value in (("profit_target", 0.8, rng.choice([1000, 2000])), ("daily_loss_limit", 0.5, {"amount": rng.choice([350, 500, 900]), "on_breach": "stop_for_day"}),
                                    ("position_limit", 0.4, {"contracts": rng.choice([1, 2])}), ("max_trading_days", 0.2, rng.choice([8, 15]))):
            if rng.random() < chance:
                r[name] = value
        if "profit_target" in r:
            r |= rng.choice([{}, {"consistency": {"max_day_percent": rng.choice([30, 50])}}, {"min_trading_days": rng.choice([3, 6])}])
        return r

    for _ in range(300):
        days = [(d, float(rng.choice([-600, -400, -300, 200, 300, 500, 700])), rng.choice([1, 1, 2])) for d in weekdays_from("2024-01-01", 25)]
        a = some_rules()
        b, k = (a, rng.choice([0.5, 2])) if rng.random() < 0.5 else (some_rules(), 1)
        for row in compared(a, [day_trade(d, x, contracts=c) for d, x, c in days], {"rules": b, "size": k})["switched"]:
            i = [d for d, _, _ in days].index(row["start"])
            (was, acts), (now, acts2) = by_diary(a, days, i, 1), by_diary(b, days, i, k)
            assert (row["before"]["result"], row["after"]["result"]) == (was, now)
            mine, other = (("after", acts2), ("before", acts)) if now == "failed" else (("before", acts), ("after", acts2))
            only = [(day, name, rule, did) for name, own, others in ((*mine, other[1]), (*other, mine[1])) for day, rule, did in own if (day, rule, did) not in others]
            # in a day: a trade is refused before it runs, a limit is met while it runs, a target when it is closed, what holds it back after that, and the days run out with the day
            step = lambda x: (x[0], 0 if x[3] == "refused_a_trade" else 4 if x[2] == "max_trading_days" else 3 if x[3] == "held_back_the_target" else 2 if x[3] == "was_reached" else 1)
            first = next(x for x in only if step(x) == min(map(step, only)))
            did = "was_reached_but_did_not_count" if first[3] == "was_reached" and any(x[0] == first[0] and x[2] == "held_back_the_target" for x in dict((mine, other))[first[1]]) else first[3]
            assert in_words(row)[3] == (first[2], did, first[0], first[1])
            seen.add((first[2], did))
            checked += 1
    assert checked > 700 and seen == {("drawdown", "ended_the_account"), ("daily_loss_limit", "stopped_the_day"), ("position_limit", "refused_a_trade"), ("consistency", "held_back_the_target"),
                                      ("min_trading_days", "held_back_the_target"), ("max_trading_days", "ended_the_account"), ("profit_target", "was_reached"), ("profit_target", "was_reached_but_did_not_count")}


def test_a_change_that_the_record_cannot_settle_is_said_not_to_be_certain():
    # +600 with a worst moment of -500: at size 2 that is -1,000, on the fixed drawdown, whatever came first: certain. Under an intraday trailing drawdown of 1,000 at size 1
    # the threshold is at +600 - 1,000 = -400 if the best came first (over), and at -1,000 if the worst did (alive, and 600 is the target): not certain.
    trades = [day_trade("2024-01-01", 600, worst=-500, best=600)]
    rules = {"starting_balance": S, "profit_target": 600, "drawdown": static(1000)}
    sure = compared(rules, trades, {"size": 2})
    assert [x["certain"] for x in sure["switched"]] == [True] and sure["not_certain"] == 0 and "not certain" not in sure["answer"]
    doubt = compared(rules, trades, {"rules": {**rules, "drawdown": {"kind": "trailing_intraday", "amount": 1000}}})
    assert [x["certain"] for x in doubt["switched"]] == [False] and doubt["not_certain"] == 1 and "1 of the changes is not certain" in doubt["answer"]


def test_a_second_setting_that_cannot_be_read_is_refused_and_says_which_one(page):
    rules = {"starting_balance": S, "profit_target": 1000, "drawdown": static(1000)}
    page.kept["f"] = stored([day_trade(d, x) for d, x in zip(weekdays_from("2024-01-01", 4), (-600, 600, 600, 600))])
    ask = lambda other: page.post("/api/account/pass-rate", json={"result_id": "f", "rules": rules, "compare_with": other})
    for other, said in (({"rules": {**rules, "drawdown": {"kind": "static", "amount": -5}}}, "the rules to compare with: drawdown amount: must be more than 0"),
                        ({"size": 0}, "the size to compare with must be a number more than 0"), ({}, "another rule set, another size, or both"), ({"sizes": 2}, "another rule set, another size, or both")):
        r = ask(other)
        assert r.status_code == 422 and r.json()["detail"].startswith("Nothing was run.") and said in r.json()["detail"]
    ok = ask({"size": 2}).json()
    assert [x["start"] for x in ok["comparison"]["switched"]] == ["2024-01-01"] and ok["conservative"]["passed"] == 3
    assert "comparison" not in page.post("/api/account/pass-rate", json={"result_id": "f", "rules": rules}).json()


def test_the_assistants_tool_gives_the_same_comparison_and_says_when_its_list_is_cut():
    from strata.account import tools as AT
    from strata.plan.toolkit import ToolError
    rules, trades = {"starting_balance": S, "drawdown": static(1000)}, [day_trade(d, -600) for d in weekdays_from("2024-01-01", 150)]
    # size 1: the last account is down 600 when the data end, the 149 before it fail. Size 0.001: nobody ever loses 1,000, so all 149 survive
    out = AT.account_pass_rate(None, rules, trades=trades, compare_with={"size": 0.001})
    c = out["comparison"]
    assert c["counts"] == {"failed_to_survived": 149, "survived_to_survived": 1} and len(c["switched"]) == 100 and "first 100 of 149" in c["switched_listed"]
    assert list(out)[:3] == ["input", "headline", "comparison"]
    with pytest.raises(ToolError) as e:
        AT.account_pass_rate(None, rules, trades=trades, compare_with={"rules": {"starting_balance": -1}})
    assert e.value.problems[0]["path"] == "compare_with.rules.starting_balance"


# ----------------------------------------------------------------------------- one start opened on the page
ONE = {"starting_balance": S, "profit_target": 3000, "drawdown": {"kind": "trailing_end_of_day", "amount": 2000}}


def test_one_start_opened_on_the_page_is_the_account_the_list_counts(page):
    # Monday +500, Tuesday -800, Wednesday -1,300. Opened on Monday: 50,500 with the limit at 48,000 that day; the limit then stands at
    # 50,500 - 2,000 = 48,500; Tuesday 49,700; Wednesday would end at 48,400, so the limit is touched on the way down: over at 48,500.
    # Opened on Tuesday: 49,200, the limit stays at 48,000; Wednesday would end at 47,900: over at 48,000.
    page.kept["options00001"] = stored([day_trade("2024-01-01", 500), day_trade("2024-01-02", -800), day_trade("2024-01-03", -1300)])
    ask = lambda day: page.post("/api/account/one", json={"result_id": "options00001", "rules": ONE, "size": 1, "start_day": day}).json()
    monday, tuesday = ask("2024-01-01"), ask("2024-01-02")
    assert [(d["day"], d["closing_balance"], d["threshold"], d["trades"]) for d in monday["daily"]] == [
        ("2024-01-01", 50500, 48000, [1]), ("2024-01-02", 49700, 48500, [2]), ("2024-01-03", 48500, 48500, [3])]
    assert (monday["ended"]["status"], monday["ended"]["rule"], monday["ended"]["day"], monday["ended"]["balance"]) == ("failed", "drawdown", "2024-01-03", 48500)
    assert (monday["starting_balance"], monday["target_balance"]) == (50000, 53000)
    assert [(d["closing_balance"], d["threshold"]) for d in tuesday["daily"]] == [(49200, 48000), (48000, 48000)]
    listed = {x["start"]: x for x in page.post("/api/account/pass-rate", json={"result_id": "options00001", "rules": ONE}).json()["starts_by_day"]}
    for one in (monday, tuesday, ask("2024-01-03")):
        row = listed[one["start_day"]]
        assert (row["status"], row["rule"], row["day"], row["trading_days"]) == tuple(one["ended"][k] for k in ("status", "rule", "day", "trading_days"))


def test_one_start_of_a_futures_backtest_names_the_trades_of_the_day_and_has_no_target_without_one(page):
    page.kept["futures00001"] = {"kind": "backtest", "status": "confirmed", "asset_class": "future", "plan": {"symbol": "NQ"}, "period": {"first": "2024-01-01", "last": "2024-01-02"},
                                 "_trades": [{"id": 11, **trade("2024-01-01 15:00", "2024-01-01 15:30", 100)}, {"id": 12, **trade("2024-01-01 16:00", "2024-01-01 16:30", -40)},
                                             {"id": 13, **trade("2024-01-02 15:00", "2024-01-02 15:30", 10)}]}
    one = page.post("/api/account/one", json={"result_id": "futures00001", "rules": {"starting_balance": S}, "size": 2, "start_day": "2024-01-01"}).json()
    assert [(d["day_result"], d["trades"]) for d in one["daily"]] == [(120, [11, 12]), (20, [13])]  # 2 x (100 - 40), 2 x 10
    assert one["target_balance"] is None and (one["ended"]["status"], one["ended"]["day"]) == ("unresolved", "2024-01-02")  # its last day


def test_a_start_day_that_is_no_date_and_rules_that_cannot_be_read_are_refused(page):
    page.kept["options00001"] = stored([day_trade("2024-01-01", 500)])
    assert page.post("/api/account/one", json={"result_id": "options00001", "rules": ONE, "start_day": "soon"}).status_code == 422
    r = page.post("/api/account/one", json={"result_id": "options00001", "rules": {"starting_balance": "a lot"}, "start_day": "2024-01-01"})
    assert r.status_code == 422 and "starting balance" in str(r.json()["detail"])


def test_many_different_failing_days_are_told_by_their_middle_and_their_ends():
    from strata.account.passrate import _failing_day_words
    # five starts that failed on five days with five results: -100, -250, -300, -900 and -2,000; the third of them in order is -300
    words = _failing_day_words([(f"2024-01-0{n}", f"2024-02-0{n}", v) for n, v in enumerate([-900.0, -100.0, -2000.0, -300.0, -250.0], 1)])["words"]
    assert "came to -$300.00 in the middle case, from -$2,000.00 at the worst to -$100.00 at the best." in words


@pytest.mark.parametrize("inside, ends", [(True, ("not_decided", None)), (False, ("failed", True))])
def test_what_the_minute_of_a_stop_did_besides_may_have_come_after_it(inside, ends):
    """$50,000 that may fall $2,000 below its highest value while a trade is open. The highest before the last minute is $50,500. In that minute the trade is stopped at
    -$1,400, and at some time of it stood at +$900. If the high came first the account ended at $48,600 under its threshold of $48,900; if the stop did, it stands above
    $48,500 and goes on. Strata said "failed" for certain (V14 and before). A trade that is closed with the minute saw all of it."""
    marks = [{"time": "2024-03-04T14:31:00Z", "low": -200.0, "high": 500.0, "close": 300.0}, {"time": "2024-03-04T14:32:00Z", "low": -1400.0, "high": 900.0, "close": -1400.0}]
    trade = {"entry_time": "2024-03-04T14:30:00Z", "exit_time": "2024-03-04T14:32:00Z", "trade_date": "2024-03-04", "pnl": -1400.0, "contracts": 1, "marks": marks, "exit_inside": inside}
    rules = {"starting_balance": 50000, "profit_target": 3000, "drawdown": {"kind": "trailing_intraday", "amount": 2000}}
    got = simulate(rules, [trade])
    assert (got["status"], got["decided"] or None) == ends
    assert not inside or [got[k]["status"] for k in ("conservative", "optimistic")] == ["failed", "unresolved"]


def test_a_target_reached_before_the_low_of_its_minute_is_a_reading_too():
    """The trade ends at its target of +$1,000 in the first minute, which also went to -$700, more than the $600 a day may lose: before the target, or after it."""
    trade = {"entry_time": "2024-03-04T14:30:00Z", "exit_time": "2024-03-04T14:31:00Z", "trade_date": "2024-03-04", "pnl": 1000.0, "contracts": 1, "exit_inside": True,
             "marks": [{"time": "2024-03-04T14:31:00Z", "low": -700.0, "high": 1000.0, "close": 1000.0}]}
    rules = {"starting_balance": 50000, "profit_target": 1000, "daily_loss_limit": {"amount": 600, "on_breach": "fail"}}
    got = simulate(rules, [trade])
    assert [got[k]["status"] for k in ("conservative", "optimistic")] == ["failed", "passed"] and not got["decided"]


def test_a_day_that_the_limit_may_have_stopped_before_the_target_is_not_decided():
    """Fifth reading: the first trade reached its target in a minute that also went 600 down. If the fall came first the daily limit ended the day there, the second trade
    was never taken and the account goes on; if not, the second trade ended it. Both readings said failed, and so did Strata."""
    def trade(hour, marks, pnl):
        at = lambda m: f"2024-01-02T{hour}:{m:02d}:00Z"  # noqa: E731
        return {"entry_time": at(0), "exit_time": at(len(marks)), "trade_date": "2024-01-02", "pnl": pnl, "contracts": 1, "exit_inside": True,
                "marks": [{"time": at(i + 1), "low": a, "high": b, "close": c} for i, (a, b, c) in enumerate(marks)]}
    rules = {"starting_balance": 50000, "profit_target": 3000, "drawdown": {"kind": "trailing_intraday", "amount": 800}, "daily_loss_limit": {"amount": 500, "on_breach": "stop_for_day"}}
    trades = [trade(15, [(-600, 900, 900)], 900.0), trade(16, [(-100, 900, 400), (-300, 900, -300)], -300.0)]
    r = simulate(rules, trades)
    assert (r["decided"], r["why_codes"], r["conservative"]["status"]) == (False, ["order"], "failed")
    assert (r["optimistic"]["status"], r["optimistic"]["balance"], r["optimistic"]["daily_limit_stops"]) == ("unresolved", 49500, 1)
    failing = {**rules, "daily_loss_limit": {"amount": 500, "on_breach": "fail"}}
    assert simulate(failing, trades)["status"] == "failed", "a limit that ends the account spares it nothing"
    assert compared(rules, trades, {"rules": failing})["starts"] == 1, "both accounts can be followed side by side"


def test_a_futures_backtest_says_which_of_its_trades_ended_inside_a_minute():
    from strata.futures import tools as FT
    rec = {"_trades": [{"id": k, "entry_time": "a", "exit_time": "b", "trade_date": "2024-03-04", "pnl": 0.0, "exit_reason": r} for k, r in enumerate(("stop", "target", "flat_at", "data_end_early"))]}
    assert [t["exit_inside"] for t in FT.account_path(rec)] == [True, True, False, False]
