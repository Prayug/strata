"""V14: what a result is called and what it says (strata.plan.words, strata.futures.words), and the arithmetic a trader asks for first
(strata.plan.whatif). Hand-made records, every number worked out by hand.

A title comes from the plan that ran, never from the question or from a label that can be left behind by a change; a sentence carries its
count and what it is out of; a difference that chance often gives is not called a difference; a withheld result says nothing."""
from __future__ import annotations

import copy
from math import comb

import pytest

from strata.futures import words as FW
from strata.plan import result as RS
from strata.plan import starters, whatif
from strata.plan import words as W
from strata.plan.toolkit import PLAN
from tests.test_v12_compare import _leg, _record, _trade

HAVE = {"symbols": {"SPY": {"daily": ["2016-01-04", "2026-12-04", 2747], "minutes": ["2016-01-04", "2026-12-04", 2747], "options": ["2024-01-02", "2026-12-04", 734]}}, "futures": True}


def plans(starter: str, **values) -> list[dict]:
    """As they are stored: read by the schema, which writes out what a plan says in short."""
    return [RS.plan_json(PLAN.validate_python(p)) for p in starters.build(starter, values, HAVE)["plans"]]


# ----------------------------------------------------------------------------- a title
def test_a_title_says_what_ran():
    assert W.title(plans("candle-options")[0]) == "SPY: Same-day ATM call after a green 5-minute candle, put after a red one, 09:35 to 15:30"
    five = [W.title(p) for p in plans("five-ways")]
    assert five == ["SPY: Same-day ATM call after a green 5-minute candle, put after a red one, 09:35 to 15:30", "SPY: Same-day ATM call, 09:35 to 15:30", "SPY: Same-day ATM put, 09:35 to 15:30",
                    "SPY: Same-day ATM put after a green 5-minute candle, call after a red one, 09:35 to 15:30",
                    "SPY: Same-day ATM call after a green candle, put after a red one, 09:35 to 15:30, moves of at least 0.25% only"]
    assert W.title(plans("opening-candle")[0]) == "SPY: Follow the opening candle against always guess up, days flat at 09:35 left out"


def test_a_label_left_behind_by_a_change_never_becomes_the_title():
    p = copy.deepcopy(plans("candle-options")[0])
    p["positions"][0]["label"] = "Call, no commission"
    p["costs"]["commission_per_contract"] = 1.0
    assert "no commission" not in W.title(p) and W.title(p).endswith("commission $1.00")
    s = copy.deepcopy(plans("opening-candle")[0])
    s["groups"][0]["label"] = "Follow it, 0% slippage"
    assert "slippage" not in W.title(s)


@pytest.mark.parametrize("plan", [None, [], "x", {}, {"kind": "backtest"}, {"kind": "study", "measure": {"type": "of another version"}}, {"kind": "futures_study"}, {"kind": "backtest", "legs": "damaged", "symbol": "SPY"}])
def test_a_title_is_always_a_text(plan):
    assert isinstance(W.title(plan), str) and len(W.title(plan)) <= W.MAX


# ----------------------------------------------------------------------------- what a study says
def study(follow: str, up: str) -> dict:
    """`follow` and `up`: one character a day, h for right and m for wrong."""
    days = [f"2024-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(len(follow))]
    raw = lambda s: {"hits": [d for d, c in zip(days, s) if c == "h"], "misses": [d for d, c in zip(days, s) if c == "m"]}  # noqa: E731
    fig = lambda s: {"type": "frequency", "k": s.count("h"), "n": len(s), "percent": 100 * s.count("h") / len(s)}  # noqa: E731
    return {"status": "confirmed", "kind": "study", "symbol": "SPY",
            "measures": [{"groups": [{"label": "Follow the opening candle", "figure": fig(follow)}, {"label": "Always guess up", "figure": fig(up)}]}],
            "_raw": {"first": {"groups": [{"label": "Follow the opening candle", "measure": raw(follow)}, {"label": "Always guess up", "measure": raw(up)}]}}}


def test_a_study_says_its_count_its_comparison_and_whether_chance_would_do_it():
    #   20 days: following is right on 9, always up on 12; they disagree on 9 days, 3 for the first and 6 for the second
    c = W.conclusion(study("hhhhhh" + "hhh" + "mmmmmm" + "mmmmm", "hhhhhh" + "mmm" + "hhhhhh" + "mmmmm"))
    assert c["lead"] == "“Follow the opening candle” was right 45.0% of the time: 9 of 20 days (45.0%)."
    assert c["second"] == "“Always guess up” did better: 12 days (60.0%), a difference of 3 days or 15.0 percentage points."
    assert c["paired"] == {"only_first": 3, "only_second": 6, "p_value": pytest.approx(2 * sum(comb(9, i) for i in range(4)) / 2 ** 9)}   # 0.508
    assert c["why"].startswith("They disagreed on 9 days: the first was right on 3, the second on 6.") and "neither is shown to be better" in c["why"]


def test_a_split_that_chance_rarely_gives_is_said_to_be_one():
    c = W.conclusion(study("h" * 30 + "m" * 10, "h" * 10 + "m" * 20 + "m" * 10))   # 20 days for the first, none for the second
    assert c["paired"]["p_value"] == pytest.approx(2 / 2 ** 20)
    assert "Chance alone would rarely split them that unevenly. It is still one past period." in c["why"]


def test_the_same_number_of_days_is_no_difference_and_rules_on_other_days_are_not_paired():
    assert W.conclusion(study("hhmm", "mmhh"))["second"] == "“Always guess up” was right exactly as often."
    r = study("hhhm", "hmmm")
    r["_raw"]["first"]["groups"][1]["measure"]["misses"].pop()    # one day the second rule was not judged on
    assert W.conclusion(r)["paired"] is None and W.conclusion(r)["why"] is None


@pytest.mark.parametrize("percent, words", [(48.0, "about half the time"), (52.0, "about half the time"), (52.1, "52.1% of the time"), (33.3, "about a third of the time"), (47.9, "47.9% of the time")])
def test_about_half_is_said_only_of_what_is_about_half(percent, words):
    assert W._half(percent) == words


# ----------------------------------------------------------------------------- what a backtest says
def bt(net: float, costs: float | None, iv=None, n: int = 10) -> dict:
    return {"status": "confirmed", "kind": "backtest", "figures": {"trades": n, "net_pnl": net, "total_costs": costs, "average_pnl_interval_95": iv}}


@pytest.mark.parametrize("net, costs, lead, second", [
    (-13974.92, 3000.0, "It lost $13,975 after costs on 10 trades.", "It was already losing $10,975 before any cost; costs added $3,000."),
    (-50.0, 80.0, "It lost $50.00 after costs on 10 trades.", "Before costs it was ahead by $30.00: $80.00 of commissions and slippage took more than all of it."),
    (959.24, 40.76, "It made $959.24 after costs on 10 trades.", "Before costs it made $1,000; costs took $40.76."),
    (0.001, 0.0, "It broke even after costs on 10 trades.", None),
    (5.0, None, "It made $5.00 after costs on 10 trades.", None),
])
def test_a_backtest_says_what_was_kept_and_what_costs_took(net, costs, lead, second):
    c = W.conclusion(bt(net, costs))
    assert (c["lead"], c["second"]) == (lead, second)


def test_luck_is_named_when_the_range_holds_zero():
    assert "to tell this from luck" in W.conclusion(bt(100, 1, [-4.0, 24.0]))["why"]
    assert "more than chance usually gives" in W.conclusion(bt(100, 1, [2.0, 18.0]))["why"]
    assert W.conclusion(bt(-100, 1, [-18.0, -2.0]))["why"] == "The average trade lost $10.00, further below zero than chance usually gives."
    assert W.conclusion(bt(100, 1, [None, 3.0]))["why"] is None


@pytest.mark.parametrize("record", [None, {}, {**bt(5, 1), "status": "withheld"}, {**bt(5, 1), "figures": {"trades": 0, "net_pnl": 0}}, {"status": "confirmed", "kind": "study", "measures": "damaged"}])
def test_no_confirmed_figure_no_sentence(record):
    assert W.conclusion(record) is None


# ----------------------------------------------------------------------------- without the best trade, at other costs
def one(i: int, day: str, bought: float, sold: float) -> dict:
    return _trade(i, day, 100 * (sold - bought), legs=[_leg("buy", bought, sold)])


def test_without_the_best_trade_and_the_best_three():
    r = _record("a", [one(1, "2024-01-02", 1.0, 4.0), one(2, "2024-01-03", 2.0, 1.0), one(3, "2024-01-04", 2.0, 2.5), one(4, "2024-01-05", 2.0, 1.2)])   # +300, -100, +50, -80
    w = whatif.rows(r)
    assert w["asked"]["net"] == pytest.approx(170) and w["asked"]["trades"] == 4
    assert [(x["id"], round(x["net"], 2), x["dates"]) for x in w["trades"]] == [("best1", -130.0, ["2024-01-02"]), ("best3", -100.0, ["2024-01-02", "2024-01-04", "2024-01-05"])]
    assert whatif.sentence(w) == "One trade makes the difference between a gain and a loss."
    # slippage on prices of 11.7 bought and sold in all... bought 1+2+2+2 = 7.0, sold 4+1+2.5+1.2 = 8.7: 1% costs 15.7 dollars
    nets = {x["slippage_percent"]: x["net"] for x in w["costs"]}
    assert nets == {0.0: pytest.approx(170), 1.0: pytest.approx(154.3), 3.0: pytest.approx(122.9), 5.0: pytest.approx(91.5), 10.0: pytest.approx(13.0)}
    assert [x["slippage_percent"] for x in w["costs"] if x["asked"]] == [0.0]


def test_three_trades_or_worse_fills_that_turn_a_gain_into_a_loss():
    r = _record("a", [one(i, f"2024-01-0{i}", 1.0, 2.0) for i in (2, 3, 4)] + [one(5, "2024-01-05", 4.0, 2.2)])          # 3 x +100 and -180: +120; without one +20
    assert whatif.sentence(whatif.rows(r)) == "Three trades make the difference between a gain and a loss."
    flat = _record("b", [one(i, f"2024-01-{i:02d}", 5.0, 5.2) for i in range(2, 12)])                                       # 10 x +20: +200; 1% costs 102, 3% 306
    assert whatif.sentence(whatif.rows(flat)) == "It would have lost money at 3% slippage."


def test_a_loss_at_every_cost_is_said_and_a_test_that_other_costs_would_change_has_no_cost_rows():
    lost = _record("a", [one(2, "2024-01-02", 2.0, 1.0), one(3, "2024-01-03", 2.0, 1.5)])
    assert whatif.sentence(whatif.rows(lost)) == "It loses at every slippage shown, and also with none."
    budget = _record("a", [one(2, "2024-01-02", 1.0, 2.0)], size={"type": "risk_percent", "value": 1})
    w = whatif.rows(budget)
    assert w["costs"] == [] and "budget" in w["why_not"] and w["trades"] == []       # one trade: nothing is left without it
    assert whatif.rows(_record("a", [])) is None and whatif.sentence(None) is None


# ----------------------------------------------------------------------------- futures
def passage(first: int, stop: int, both: int, neither: int = 0, iv=(16.2, 40.2), **g) -> dict:
    n = first + stop
    return {"status": "confirmed", "kind": "study", "symbol": "NQ", "plan": {"measure": {"type": "first_passage", "side": "long"}}, "baseline": {"break_even_percent": 100 * 20 / 60}, "intervals": {"target_first_percent": iv},
            "figures": {"all": {"target_first": first, "stop_first": stop, "target_first_percent": 100 * first / n, "both_in_one_bar": both, "neither": neither, "entries": n + both + neither, **g}}}


def test_which_came_first_is_said_with_what_could_not_be_known():
    c = FW.conclusion(passage(17, 45, 4, target_first_percent_low=100 * 17 / 66, target_first_percent_high=100 * 21 / 66))    # the owner's own NQ example
    assert c["lead"] == "The target came first 17 times in 62 (27.4%), about as often as a price without any drift would do it."
    assert c["second"] == "Without drift it would be 33.3%. The 95% range of what was measured is 16.2% to 40.2%."
    assert c["why"] == ("In 4 of 66 entries one bar held both levels, and the bars do not say which came first, so they are left out of that share. "
                        "Counting all of them as stops it is 25.8%, all as targets 31.8%.")
    assert "less often than" in FW.conclusion(passage(5, 45, 0, iv=(3.3, 21.4)))["lead"] and "more often than" in FW.conclusion(passage(45, 5, 0, iv=(78.6, 96.7)))["lead"]
    one_bar = FW.conclusion(passage(3, 3, 1, neither=2))["why"]
    assert "In 1 of 9 entries one bar held both levels" in one_bar and "so it is left out" in one_bar and one_bar.endswith("2 entries reached neither level in time.")


def fut(net: float, costs: float = 877.0, both: int = 0, other: float | None = None, **plan) -> dict:
    return {"status": "confirmed", "kind": "backtest", "symbol": "NQ", "plan": plan,
            "figures": {"trades": 66, "net_pnl": net, "before_costs": net + costs, "total_costs": costs, "ambiguous_trades": both, "net_pnl_optimistic": other}}


def test_a_futures_backtest_says_what_the_bars_cannot():
    c = FW.conclusion(fut(-7747.0))                                       # the owner's own: $297 of commissions and $580 of slippage
    assert c["lead"] == "It lost $7,747 after costs on 66 trades." and c["second"] == "It was already losing $6,870 before any cost; costs added $877."
    flips = FW.conclusion(fut(-500.0, both=2, other=700.0))["why"]
    assert flips == "In 2 trades one bar held both the stop and the target. They count here as stops; the other way round the result is $700, so these bars cannot say whether it makes or loses money."
    assert FW.conclusion(fut(-500.0, both=1, other=-100.0))["why"] == "In 1 trade one bar held both the stop and the target. It counts here as a stop; the other way round the result is −$100."
    assert FW.conclusion(fut(10.0, direction="random"))["lead"].startswith("A coin flip made $10")


def test_sessions_are_ranked_and_a_lean_that_is_chance_is_called_chance():
    r = {"status": "confirmed", "kind": "study", "symbol": "NQ", "plan": {"measure": {"type": "sessions"}},
         "figures": {"asia": {"mean_range_points": 120.4, "up_days_percent": 54.5, "dates": 66}, "london": {"mean_range_points": 163.6, "up_days_percent": 48.5, "dates": 66}},
         "intervals": {"mean_change_points:asia": [-9.0, 21.0], "mean_change_points:london": [-20.0, 14.0]}}
    c = FW.conclusion(r)
    assert c["lead"] == "NQ moves most in London: 164 points from high to low on an average day, against 120 in Asia."
    assert c["second"] == "It ended higher than it began on 48.5% of days in London, 54.5% of days in Asia."
    assert c["why"].startswith("None of these sessions leans up or down by more than chance")
    r["intervals"]["mean_change_points:asia"] = [2.0, 21.0]
    assert FW.conclusion(r)["why"] is None


@pytest.mark.parametrize("record", [None, {}, {"status": "withheld", "kind": "backtest", "figures": {"trades": 3, "net_pnl": 1}}, {"status": "confirmed", "kind": "study", "plan": {"measure": {"type": "new"}}},
                                    {"status": "confirmed", "kind": "study", "plan": {"measure": {"type": "sessions"}}, "figures": {"asia": {"mean_range_points": "damaged"}}}])
def test_a_futures_record_without_confirmed_figures_says_nothing(record):
    assert FW.conclusion(record) is None
