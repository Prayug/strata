"""V14, second round: the Account rules page and Practice. Every figure is worked out by hand here, or by a plain loop of its own, never by the function it checks."""
from __future__ import annotations

import math
import random
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from strata.account.montecarlo import monte_carlo
from strata.account.passrate import _block_interval, pass_rate
from strata.account.rules import RulesError, parse_rules
from strata.account.simulate import simulate
from tests.test_v14_practice import API, NY, day_bars, play, start, use, utc, weekdays, write  # noqa: F401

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


# ----------------------------------------------------------------------------- account_practice 5: a comma that is no thousands separator is refused, never dropped
def test_a_decimal_comma_is_refused_with_the_way_to_write_it():
    with pytest.raises(RulesError) as e:
        parse_rules({"starting_balance": S, "fees": {"commission_per_contract": "0,70"}})
    assert e.value.problems == [{"path": "rules.fees.commission_per_contract", "message": "must be a number, written with a point for decimals"}]
    with pytest.raises(RulesError, match="must be a number$"):
        parse_rules({"starting_balance": "fifty"})


# ----------------------------------------------------------------------------- account_practice 4 and 9: results alone do not settle trades that were open together or held
def bare(t: dict) -> dict:
    return {k: v for k, v in t.items() if k not in ("mae", "mfe")}


def points(day: str, rows: list[tuple[str, float]]) -> list[dict]:
    return [{"time": f"{day}T{at}:00+00:00", "low": x, "high": x, "close": x} for at, x in rows]


D = "2024-01-02"
LOSER, WINNER = one(D, -1000), one(D, 2000, "15:05", "17:00")   # when the loser closes at 16:00 the winner stands at +900: equity 49,900, and it goes on to 51,000
SMALL = {"starting_balance": S, "profit_target": 500, "drawdown": static(1000)}


def test_results_alone_do_not_settle_an_account_with_trades_open_together():
    o = simulate(SMALL, [bare(LOSER), bare(WINNER)])
    assert (o["decided"], o["status"], o["why_codes"], o["conservative"]) == (False, "not_decided", ["no_path", "together"], None)
    r = pass_rate(SMALL, [bare(LOSER), bare(WINNER)], n_boot=20)
    assert (r["decided_starts"], r["not_decided_by"], r["pass_rate"]["reading"]) == (0, {"together": 1, "no_path": 1}, "optimistic")
    # one after the other they are settled: the closed balance itself reached the limit, whatever happened on the way there
    after = simulate(SMALL, [bare(LOSER), bare(one(D, 2000, "16:30", "17:00"))])
    assert (after["decided"], after["status"], after["rule"], after["day"]) == (True, "failed", "drawdown", D)


def test_results_alone_do_not_settle_a_trade_held_overnight_under_a_daily_limit():
    """-1,200 over two days is -600 and -600, which breaks no daily limit of 1,000, or -1,200 on one of them, which does."""
    rules = {"starting_balance": S, "profit_target": 500, "drawdown": static(5000), "daily_loss_limit": {"amount": 1000, "on_breach": "fail"}}
    night = {**bare(one("2024-01-03", -1200)), "entry_time": "2024-01-02T20:00:00+00:00", "entry_trade_date": "2024-01-02"}
    o = simulate(rules, [night, bare(one("2024-01-04", 2000))])
    assert (o["decided"], o["why_codes"]) == (False, ["no_path", "held"])
    same_day = simulate(rules, [bare(one("2024-01-03", -1200)), bare(one("2024-01-04", 2000))])
    assert (same_day["decided"], same_day["status"], same_day["rule"]) == (True, "failed", "daily_loss_limit")
    no_daily = simulate({**rules, "daily_loss_limit": None, "drawdown": static(1100)}, [night, bare(one("2024-01-04", 2000))])
    assert (no_daily["decided"], no_daily["status"], no_daily["rule"]) == (True, "failed", "drawdown")   # a fixed floor does not ask on which day it fell


def test_what_is_not_known_can_be_better_as_well_as_worse_and_the_sentence_says_so():
    a = {**LOSER, "marks": points(D, [("15:20", -300), ("15:40", -700), ("16:00", -1000)])}
    b = {**WINNER, "marks": points(D, [("15:20", 300), ("15:40", 650), ("16:00", 900), ("16:30", 1500), ("17:00", 2000)])}
    r = pass_rate(SMALL, [a, b], n_boot=20)
    # by hand the account passed: equity never under 49,900, and 51,000 at the end; both readings have it failed
    assert (r["conservative"]["failed"], r["optimistic"]["failed"], r["not_decided_by"]) == (1, 1, {"together": 1})
    assert "can lie outside both, worse or better" in r["not_decided"] and "worse than both" not in r["not_decided"] + r["answer"]


def followed(rules: dict, book: list[tuple[int, list[float]]], per_day: int) -> str:
    """How an account ends whose trades' open results are known at every step, everything open added up: (the step of the entry, the result after each step since)."""
    start, room, daily = rules["starting_balance"], rules["drawdown"]["amount"], rules.get("daily_loss_limit")
    trailing, balance = rules["drawdown"]["kind"] == "trailing_end_of_day", start
    high = opening = start
    for k in range(max(a + len(v) for a, v in book) + 1):
        if k % per_day == 0:
            high, opening = max(high, balance) if trailing else high, balance
        for a, v in book:
            balance += v[-1] if a + len(v) == k else 0
        equity = balance + sum(v[k - a - 1] for a, v in book if a < k < a + len(v))
        if equity <= high - room or daily and equity <= opening - daily["amount"]:
            return "failed"
        if balance - start >= rules["profit_target"] and any(a + len(v) == k for a, v in book):
            return "passed"
    return "unresolved"


def test_an_account_settled_from_results_alone_really_ended_that_way():
    """2,000 made-up accounts with a price at every step, given to the simulator with their results only. What it calls settled is what really happened."""
    rng, met, per_day = random.Random(5), {"settled": 0, "open": 0}, 48
    for _ in range(2000):
        rules = {"starting_balance": S, "profit_target": rng.choice([300, 600]), "drawdown": {"kind": rng.choice(["static", "trailing_end_of_day"]), "amount": rng.choice([400, 800])}}
        if rng.random() < 0.5:
            rules["daily_loss_limit"] = {"amount": rng.choice([200, 500]), "on_breach": "fail"}
        book, at = [], 0
        for _ in range(rng.randint(2, 8)):
            at += rng.choice([1, 5, 20, 48])
            steps = [rng.choice([-150, -50, 0, 50, 150]) for _ in range(rng.choice([1, 3, 10, 40]))]
            book.append((at, [sum(steps[:i + 1]) for i in range(len(steps))]))
            at += rng.choice([0, len(steps)])
        when = lambda k: f"{MONDAY + timedelta(days=k // per_day)}T{k % per_day // 2:02}:{30 * (k % 2):02}:00+00:00"
        trades = [{"entry_time": when(a), "exit_time": when(a + len(v)), "trade_date": when(a + len(v))[:10], "entry_trade_date": when(a)[:10], "pnl": v[-1], "costs": 0, "contracts": 1} for a, v in book]
        o = simulate(rules, trades)
        met["settled" if o["decided"] else "open"] += 1
        if o["decided"]:
            assert o["status"] == followed(rules, book, per_day), (rules, book)
    assert met["settled"] > 100 and met["open"] > 100, met


# ----------------------------------------------------------------------------- account_practice 10: what never finished tells nothing about the rate
def test_the_number_of_independent_pieces_counts_the_starts_that_finished():
    """40 weekdays of +$1 and then one of +$400 under a target of $400: only the starts it closes finish. By hand: every start passes on the last day, then 25 quiet
    days follow that nobody finishes."""
    days = [MONDAY + timedelta(days=i + 2 * (i // 5)) for i in range(66)]
    trades = [one(d, 400 if i == 40 else 1) for i, d in enumerate(days)]
    iv = pass_rate({"starting_balance": S, "profit_target": 400, "drawdown": static(2000)}, trades, block_days=5, n_boot=50)
    assert (iv["conservative"]["passed"], iv["conservative"]["failed"], iv["conservative"]["unresolved_censored"]) == (41, 0, 25)
    assert iv["interval_95"]["effective_blocks"] == 8.2                                       # 41 finished starts / 5 days, not 66 / 5 = 13.2
    assert iv["interval_95"]["low_percent"] == round(100 * 0.05 ** (1 / 8.2), 2) and "only about 8.2 independent pieces" in iv["interval_is"]


def test_the_interval_itself_is_the_one_of_before():
    """159 passes among the first 715 and among the first 300 starts, the others still open: the limits printed by 6b4c80a. Only the number of pieces said beside them differs."""
    passed = [float(i % 100 < 20 or i % 143 == 0) for i in range(715)]
    for finished, open_, was, pieces in ((715, 2, (14.77, 32.06), 11.9), (300, 400, (9.13, 40.32), 5.0)):
        iv = _block_interval(np.array(passed[:finished] + [0.0] * open_), np.array([1.0] * finished + [0.0] * open_), 60, 400, 7)
        assert ((iv["low_percent"], iv["high_percent"]), iv["effective_blocks"]) == (was, pieces)


# ----------------------------------------------------------------------------- account_practice 3: the stop is also counted on the side that was not taken
def one_minute(d, up: float, down: float):
    """A day at 24,000 whose 09:45 minute goes `up` points above and `down` points below. Stop 20, target 40: with 100 above and 25 below, a long has both in that minute
    and a short only its stop."""
    at, df = utc("09:45", NY, d), day_bars(d)
    flat, here = pl.lit(24_000.0), pl.col("ts") == at
    return df.with_columns(flat.alias("open"), flat.alias("close"), pl.when(here).then(24_000 + up).otherwise(flat).alias("high"), pl.when(here).then(24_000 - down).otherwise(flat).alias("low"))


def practised(use, folder, days: list[tuple[float, float]], choices: list[str]):
    dates = weekdays()[:len(days)]
    write(folder, [one_minute(d, *x) for d, x in zip(dates, days)])
    c = use(folder)
    sid = start(c, count=len(days), order="in_a_row")["id"]
    return c, sid, play(c, sid, choices)


def test_a_stop_counted_on_the_side_not_taken_is_said_in_the_round_and_in_the_answers(use, tmp_path):
    """Every day a long has stop and target in one minute, a short only its stop ($409.50; a target makes $795.50). One day each: short, long, passed on."""
    c, sid, got = practised(use, tmp_path, [(100, 25)] * 3, ["short", "long", "skip"])
    assert [(r["status"], r["unknown"], r["short"]["ambiguous"]) for r in got] == [("settled", ["long"], False), ("order_unknown", ["long"], False), ("order_unknown", ["long"], False)]
    assert [r["words"] for r in got] == [
        "For long, the side you did not take, stop and target lie inside one bar, and no finer prices say which came first. The stop is counted here. With the target first long would have made $795.50.",
        "Stop and target lie inside one bar, and no finer prices say which came first. The stop is counted here. With the target first you would have made $795.50.",
        "For long, stop and target lie inside one bar, and no finer prices say which came first. The stop is counted here. With the target first long would have made $795.50."]
    assert [x["unknown"] for x in c.get(f"{API}/sets/{sid}").json()["rounds"]] == [["long"]] * 3
    r = c.get(f"{API}/sets/{sid}/review").json()
    # yours: two stops, or a stop and a target; the coin on these two days: two stops each, or (795.50 - 409.50) / 2 = 193 each
    assert r["direction"]["totals"] == {"yours": -819, "long": -819, "short": -819, "coin": -819}
    assert ("On 2 days stop and target lie inside one bar, for your side or for the other one, and which came first is not known. The stop is counted. "
            "With the target first your directions would have made up to $386, and a coin flip would average up to $386.") in r["direction"]["limits"]
    assert r["skipping"]["effects"]["selection"] == 409.5 and ("On that day stop and target lie inside one bar, for one side or for both, and which came first is not known. The stop is counted. "
                                                               "With the target first, skipping would have cost you up to $193.") in r["skipping"]["limits"]


def test_days_on_which_only_the_other_side_is_unknown_are_counted_beside_the_coin(use, tmp_path):
    """The reviewer's case: short every day, whose own stop is certain. Only the coin flip could have done better."""
    c, sid, got = practised(use, tmp_path, [(100, 25)] * 2 + [(0, 100)], ["short", "short", "short"])
    r = c.get(f"{API}/sets/{sid}/review").json()["direction"]
    assert r["totals"]["yours"] == -23.5 and r["totals"]["coin"] == -626  # two stops and a target; the coin: two days of -409.50 and one of (795.50 - 409.50) / 2
    assert ("On 2 days stop and target lie inside one bar, for your side or for the other one, and which came first is not known. The stop is counted. "
            "With the target first a coin flip would average up to $579.") in r["limits"]


def test_only_one_side_can_have_reached_its_target_first_unless_the_target_is_nearer_than_the_stop():
    """By a plain walk: every order of the moves in steps of 5 points that reaches both ends, for the target farther than the stop, as far and nearer."""
    from strata.practice.review import _most
    for stop, target in ((20, 40), (20, 20), (40, 20)):
        both = False
        for first in (1, -1):  # the price goes one way for as long as it can before the other
            for far in range(5, 101, 5):
                path = [first * x for x in range(0, far + 1, 5)] + [first * x for x in range(far, -101, -5)]
                hit = {side: next(("target" if m * side >= target else "stop") for m in path if m * side >= target or m * side <= -stop) for side in (1, -1)}
                both |= hit == {1: "target", -1: "target"}
        most = _most({"unknown": ["long", "short"], "l": -100, "s": -100, "long_other": 3.0, "short_other": 5.0}, {"stop_points": stop, "target_points": target})
        assert (most == 800) is both and (both or most == 400)


def test_what_an_order_that_cannot_be_known_does_to_the_two_sides_changes_no_stored_figure(use, tmp_path):
    c, sid, got = practised(use, tmp_path, [(100, 100)], ["skip"])
    assert got[0]["unknown"] == ["long", "short"] and (got[0]["long"]["net"], got[0]["short"]["net"]) == (-409.5, -409.5)
    assert got[0]["words"] == ("Stop and target lie inside one bar for long and for short, and no finer prices say which came first. The stop is counted here. "
                               "With the target first long would have made $795.50, or short would have made $795.50.")
    r = c.get(f"{API}/sets/{sid}/review").json()["skipping"]
    assert r["effects"]["selection"] == 409.5 and "With the target first, skipping would have cost you up to $193." in r["limits"]  # one target and one stop, halved


# ----------------------------------------------------------------------------- account_practice 6: a drawdown that cannot be told is not called used up
def moved(d, *moves: tuple[str, float]):
    """A day at 24,000 with single minutes that go this many points away and come back: up when positive."""
    df = day_bars(d).with_columns(*(pl.lit(24_000.0).alias(c) for c in ("open", "high", "low", "close")))
    for clock, points in moves:
        c = "high" if points > 0 else "low"
        df = df.with_columns(pl.when(pl.col("ts") == utc(clock, NY, d)).then(24_000 + points).otherwise(pl.col(c)).alias(c))
    return df


@pytest.mark.parametrize("kinds, words, table", [
    (["both"] * 5, "On all five days you traded it cannot be told whether one trade alone would have used up the drawdown of $1,000. Whether the best or the worst price inside a bar came first "
                   "is not known, and the two orders end differently.", [(None, True)] * 5),
    (["high first", "low first", "both", "high first", "low first"],
     "One trade alone would have used up the drawdown of $1,000 on two of the five days you traded; on one more it cannot be told. Whether the best or the worst price inside a bar came first "
     "is not known, and the two orders end differently.", [(True, False), (False, False), (None, True), (True, False), (False, False)]),
    (["low first", "low first"], "One trade alone would not have used up the drawdown of $1,000 on any of the two days you traded.", [(False, False)] * 2)])
def test_a_drawdown_that_cannot_be_told_is_said_apart_from_one_that_was_used_up(kinds, words, table, use, tmp_path):
    """Long one NQ ($20 a point), drawdown $1,000 below the best open equity. +25 points and then -30 is a fall of $1,100: used up. -30 first is $600 below the start: not.
    Both in one minute: nobody can tell."""
    moves = {"high first": (("09:45", 25), ("09:50", -30)), "low first": (("09:45", -30), ("09:50", 25)), "both": (("09:45", 25), ("09:45", -30))}
    dates = weekdays()[:len(kinds)]
    write(tmp_path, [moved(d, *moves[x]) for d, x in zip(dates, kinds)])
    c = use(tmp_path)
    sid = start(c, count=len(kinds), stop_points=45, target_points=100, slippage_ticks=0, commission_per_side=0)["id"]
    play(c, sid, ["long"] * len(kinds))
    r = c.post(f"{API}/sets/{sid}/account", json={"rules": {"starting_balance": S, "drawdown": {"kind": "trailing_intraday", "amount": 1000}}, "size": 1}).json()
    assert r["continuous"] is False and r["second"] == words
    assert [(x["date"], x["would_use_up_drawdown"], x["drawdown_cannot_be_told"]) for x in r["days"]] == [(str(d), *y) for d, y in zip(dates, table)]


# ----------------------------------------------------------------------------- account_practice 8: the first rule to make a difference is what came first
def first_rules(rules: dict, trades: list[dict], other: dict) -> list[tuple]:
    c = pass_rate(rules, trades, n_boot=20, compare_with=other)["comparison"]
    return [(x["before"]["result"], x["after"]["result"], *(x["first_rule"][f] for f in ("rule", "did", "day", "in"))) for x in c["switched"]]


def test_an_account_that_had_already_passed_is_what_made_the_difference_and_not_the_later_failure_of_the_other():
    """+1,000 and then -2,500 under a drawdown of 1,400. A target of 1,000 passes on the first day, one of 3,000 fails on the second; so does twice the size against one."""
    base, days = {"starting_balance": S, "drawdown": static(1400)}, [one("2024-01-02", 1000), one("2024-01-03", -2500)]
    assert first_rules({**base, "profit_target": 3000}, days, {"rules": {**base, "profit_target": 1000}}) == [("failed", "passed", "profit_target", "was_reached", "2024-01-02", "after")]
    assert first_rules({**base, "profit_target": 1000}, days, {"rules": {**base, "profit_target": 3000}}) == [("passed", "failed", "profit_target", "was_reached", "2024-01-02", "before")]
    assert first_rules({**base, "profit_target": 2000}, days, {"size": 2}) == [("failed", "passed", "profit_target", "was_reached", "2024-01-02", "after")]


def test_what_came_first_on_one_day_is_named():
    limits = {"starting_balance": S, "profit_target": 500, "daily_loss_limit": {"amount": 1000, "on_breach": "fail"}}
    # the first trade, of three contracts, breaks the daily limit; with a limit of two contracts it is refused before that, and the second trade passes
    day = [one("2024-01-02", -1200, contracts=3), one("2024-01-02", 600, "17:00", "18:00")]
    assert first_rules(limits, day, {"rules": {**limits, "position_limit": {"contracts": 2, "over_limit": "reject_trade"}}}) == [
        ("failed", "passed", "position_limit", "refused_a_trade", "2024-01-02", "after")]
    # one trade, two bars: down 700 and then down 1,100. A daily limit of 600 closes it at -700 in the first bar, before a drawdown of 1,000 is reached in the second; +1,200 follows
    marks = [{"time": f"2024-01-02T15:0{k}:00+00:00", "low": lo, "high": 0, "close": lo} for k, lo in ((1, -700), (2, -1100))]
    day = [one("2024-01-02", -1100, marks=marks), one("2024-01-03", 1200)]
    rules = {"starting_balance": S, "profit_target": 500, "drawdown": static(1000)}
    stop = {"rules": {**rules, "daily_loss_limit": {"amount": 600, "on_breach": "stop_for_day"}}}
    assert first_rules(rules, day, stop) == [("failed", "passed", "daily_loss_limit", "stopped_the_day", "2024-01-02", "after")]
    # both limits are met in the one and only bar: what ended an account is named
    day[0] = one("2024-01-02", -900, marks=[{**marks[0], "low": -1000, "close": -900}])
    kinder = {"rules": {"starting_balance": S, "profit_target": 200, "daily_loss_limit": {"amount": 600, "on_breach": "stop_for_day"}}}
    assert first_rules(rules, day, kinder) == [("failed", "passed", "drawdown", "ended_the_account", "2024-01-02", "before")]


def test_a_payout_that_only_one_account_had_is_what_made_the_difference():
    """+900 and then -200 under a drawdown of 1,000 from the highest close, so the level stands at 49,900: 50,700 is above it, the 49,800 left after a payout of 900 is not."""
    rules = {"starting_balance": S, "drawdown": {"kind": "trailing_end_of_day", "amount": 1000}}
    days = [one("2024-01-02", 900), one("2024-01-03", -200)]
    assert first_rules(rules, days, {"rules": {**rules, "payout": {"profit_split_percent": 80, "threshold": 500}}}) == [
        ("survived", "failed", "payout", "took_money_out", "2024-01-02", "after")]
