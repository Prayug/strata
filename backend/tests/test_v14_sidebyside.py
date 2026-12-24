"""V14: several backtests side by side over every day both were tested on (strata.plan.sidebyside).

Hand-made records with numbers worked out by hand. Pins down: $0 on a day a rule chose not to trade; a day it wanted to trade and
could not is neither; which single day decides a comparison; leaving a day out changes every figure of the page; one rule at two
costs is a price and not a draw; short names that state the difference; letters that stay while others are switched off."""
from __future__ import annotations

import pytest

from strata.plan import sidebyside as S
from strata.plan import stats
from tests.test_v12_compare import _leg, _record, _trade

DAYS = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11", "2024-01-12", "2024-01-16"]
A = dict(zip(DAYS, [10.0, -5.0, 20.0, -15.0, 5.0, -10.0, 30.0, -25.0, 15.0, -20.0]))  # +5 in all, a trade every day
B = {"2024-01-04": 8.0, "2024-01-10": 12.0, "2024-01-16": -4.0}                         # +16 in all, three trades
ASKED_B = [*B, "2024-01-08"]                                                            # and one day it wanted to trade and could not
CALENDAR = lambda _symbol: ["2023-12-29", *DAYS, "2024-01-17"]  # noqa: E731


def _run(rid: str, made: dict[str, float], asked: list[str] | None = None, days: list[str] = DAYS, fee: float = 0.0, **plan) -> dict:
    r = _record(rid, [_trade(k + 1, d, x, commissions=fee) for k, (d, x) in enumerate(made.items())], **plan)
    r["period"] = {"tested": {"start": days[0], "end": days[-1], "sessions": len(days)}}
    r["entries"] = {"skipped": [{"reason": "no recorded trade near the entry", "count": len(asked or made) - len(made), "examples": []}] if len(asked or made) > len(made) else []}
    r["_raw"]["moments"] = [{"position": "only", "date": d, "minute": 575} for d in asked or made]
    return r


def _pair(**kw) -> dict:
    v = S.page([_run("a", A), _run("b", B, ASKED_B)], calendar=CALENDAR, **kw)
    return v["pairs"][0]["every"]


def test_a_day_a_rule_sat_out_counts_as_nothing_and_a_day_it_could_not_trade_is_left_out():
    e = _pair()
    # without 8 January: 10, -5, 20-8, -15, -10, 30-12, -25, 15, -20+4
    assert e["days"] == 9 and e["left_out"] == 1
    assert (e["both"], e["a_only"], e["b_only"], e["neither"]) == (3, 6, 0, 0)
    assert e["total_difference"] == pytest.approx(-16.0) and e["mean_difference"] == pytest.approx(-16 / 9)


def test_the_day_that_decides_it_is_named():
    e = _pair()
    assert e["largest"] == {"date": "2024-01-11", "difference": -25.0, "without": 9.0}
    assert e["day_words"] == "One day decides it: without 11 Jan 2024, A would be ahead instead, by $9.00 in all."


def test_the_range_is_the_wider_of_days_and_weeks():
    diffs = [10, -5, 12, -15, -10, 18, -25, 15, -16]
    plain = stats.mean_interval([float(x) for x in diffs])
    t, e = S._interval([float(x) for x in diffs], [d for d in DAYS if d != "2024-01-08"], 0), _pair()
    lo, hi = t["interval_95"]
    assert hi - lo >= plain["high"] - plain["low"] - 1e-9 and t["p_value"] >= plain["p_value"] - 1e-9
    # nine days are too few for a range, and to say anything about chance
    assert e["interval_95"] is None and e["p_value"] is None
    assert e["words"] == "Over the 9 days on which both could trade, B ended $1.78 a day ahead of A on average. That is too few days to tell the gap from luck."


def test_days_that_were_not_recorded_are_not_guessed():
    old = _run("b", B, ASKED_B)
    old["_raw"].pop("moments")
    old["entries"] = {"skipped": [{"reason": "no recorded trade near the entry", "count": 1, "examples": []}]}  # which day is not known
    v = S.page([_run("a", A), old], calendar=CALENDAR)
    assert v["pairs"][0]["every"] is None and "u" in v["days"]["state"]["b"]
    assert "not recorded on which days" in v["notes"][0]
    named = _run("b", B, ASKED_B)
    named["_raw"].pop("moments")
    named["entries"] = {"skipped": [{"reason": "no recorded trade near the entry", "count": 1, "examples": ["2024-01-08"]}]}
    assert S.page([_run("a", A), named], calendar=CALENDAR)["pairs"][0]["every"]["days"] == 9


def test_prices_added_since_do_not_change_the_number_of_days_tested():
    more = S.page([_run("a", A), _run("b", B, ASKED_B)], calendar=lambda _s: [*DAYS, "2024-01-06"])  # a day that was not there when these ran
    e = more["pairs"][0]["every"]
    assert e["days"] == 9 and e["total_difference"] == pytest.approx(-16.0)


def test_every_day_of_the_list_says_what_each_did():
    d = S.page([_run("a", A), _run("b", B, ASKED_B)], calendar=CALENDAR)["days"]
    assert d["dates"] == DAYS and d["state"] == {"a": "t" * 10, "b": "nntnxntnnt"}
    assert d["pnl"]["b"] == [None, None, 8.0, None, None, None, 12.0, None, None, -4.0]


def test_leaving_a_day_out_changes_the_whole_page():
    v = S.page([_run("a", A), _run("b", B, ASKED_B)], without=["2024-01-11"], calendar=CALENDAR)
    a = next(i for i in v["items"] if i["id"] == "a")
    assert v["without"] == ["2024-01-11"] and a["net"] == pytest.approx(30.0) and a["trades"] == 9
    assert "2024-01-11" not in v["days"]["dates"]
    e = v["pairs"][0]["every"]
    assert e["days"] == 8 and e["total_difference"] == pytest.approx(9.0) and e["neither"] == 0
    assert v["conclusion"]["lead"].endswith("made more: $30.00, against $16.00.")


def test_a_day_nobody_traded_can_be_left_out_too():
    quiet = {d: x for d, x in A.items() if d != "2024-01-03"}
    v = S.page([_run("a", quiet), _run("b", B, ASKED_B)], without=["2024-01-03"], calendar=CALENDAR)
    assert v["pairs"][0]["every"]["days"] == 8 and v["pairs"][0]["every"]["neither"] == 0


def test_one_rule_at_two_costs_is_a_price_and_not_a_draw():
    def at(rid: str, commission: float) -> dict:  # bought at 1.00 and sold at 1.10 on ten days
        r = _run(rid, {d: 10.0 - 2 * commission for d in DAYS}, legs=[_leg_plan("call")], entry={"at": [{"clock": "09:35"}]}, costs={"commission_per_contract": commission, "slippage_percent": 0.0, "slippage_dollars": 0.0})
        for t in r["_trades"]:
            t["legs"], t["commissions"] = [_leg("buy", 1.0, 1.1)], 2 * commission
        return r
    v = S.page([at("a", 0.70), at("b", 1.00)], calendar=CALENDAR)
    e = v["pairs"][0]["every"]
    assert e["same_trades"] and e["p_value"] is None and e["interval_95"] is None and e["mean_difference"] == pytest.approx(0.60)
    assert "B pays $0.60 a day more" in e["words"] and "hance" not in e["words"] and e["day_words"] is None
    assert [i["name"] for i in v["items"]] == ["$0.70 commission", "$1.00 commission"]


def test_one_rule_run_twice_with_different_trades_is_not_called_a_price():
    later = {**A, "2024-01-11": 40.0}  # prices corrected since: the same plan, another trade
    e = S.page([_run("a", A), _run("b", later)], calendar=CALENDAR)["pairs"][0]["every"]
    assert not e.get("same_trades") and "cost" not in e["words"] and e["total_difference"] == pytest.approx(-65.0)


def test_letters_and_names_stay_while_others_are_switched_off():
    three = [_run("a", A), _run("b", B, ASKED_B), _run("c", {d: 1.0 for d in DAYS})]
    v = S.page(three, calendar=CALENDAR, off=["b"])
    assert [(x["id"], x["letter"], x["on"]) for x in v["all"]] == [("a", "A", True), ("b", "B", False), ("c", "C", True)]
    assert [i["letter"] for i in v["items"]] == ["A", "C"] and v["pairs"][0]["every"]["words"].startswith("Over all 10 days both were tested on, C ended $0.50 a day ahead of A")
    alone = S.page(three, calendar=CALENDAR, off=["a", "b"])
    assert alone["items"] == [] and len(alone["all"]) == 3


OPENING = {"left": {"get": "price", "at": "09:35"}, "op": ">", "right": {"get": "open", "of": "today"}}
FALLING = {**OPENING, "op": "<"}


def _leg_plan(right: str) -> dict:
    return {"side": "buy", "right": right, "strike": {"by": "atm"}, "expiration": {"dte": 0}}


def test_a_name_says_what_is_different_and_a_label_that_says_nothing_is_not_used():
    entry = {"at": [{"clock": "09:35"}]}
    follow = {"positions": [{"label": "Call after a green candle", "legs": [_leg_plan("call")], "when": [OPENING]}, {"label": "Put after a red candle", "legs": [_leg_plan("put")], "when": [FALLING]}], "entry": entry}
    call, put = {"legs": [_leg_plan("call")], "entry": entry}, {"legs": [_leg_plan("put")], "entry": entry}
    recs = [_run(r, A, **p) for r, p in (("a", follow), ("b", call), ("c", put))]
    for k, r in enumerate(recs):
        r["origin"] = {"batch": {"label": f"plan {k + 1}"}}
    named = S.names(recs)
    assert named["b"] == "Call every day" and named["c"] == "Put every day" and "green" in named["a"]
    recs[1]["origin"]["batch"]["label"] = "Always calls"
    assert S.names(recs)["b"] == "Always calls"


@pytest.mark.parametrize("nets, said", [
    ([-10.0, -20.0, -30.0], "All three lost money"), ([10.0, -20.0, -30.0], "Only one of the three made money"),
    ([10.0, 20.0, -30.0], "Two of the three made money"), ([10.0, 20.0, 30.0], "All three made money"),
])
def test_the_lead_counts_who_made_money_and_says_after_costs_only_when_all_had_any(nets, said):
    none = "No commission and no slippage were counted for any of them, so real accounts would have done worse."
    paid = S.page([_run(f"r{k}", {DAYS[0]: x}, fee=1.5) for k, x in enumerate(nets)], calendar=CALENDAR)["conclusion"]
    assert paid["lead"].startswith(said + " after costs.") and none not in (paid["why"] or "")
    one = S.page([_run(f"r{k}", {DAYS[0]: x}, fee=1.5 if k else 0.0) for k, x in enumerate(nets)], calendar=CALENDAR)["conclusion"]  # A paid none: not "after costs"
    assert one["lead"].startswith(said + ".") and "were counted for A, so its total looks better beside the others than it is." in one["why"]
    free = S.page([_run(f"r{k}", {DAYS[0]: x}) for k, x in enumerate(nets)], calendar=CALENDAR)["conclusion"]
    assert free["lead"].startswith(said + ".") and free["why"].endswith(none)


def test_a_strategy_whose_account_ran_out_is_named_beside_the_totals():
    broke, fine = _run("a", A), _run("b", B)
    broke["entries"] = {"skipped": [{"reason": "the account did not have the buying power for it", "count": 1250, "examples": []}]}
    assert S.page([broke, fine], calendar=CALENDAR)["conclusion"]["why"].startswith("A could not pay for every entry (1,250 left out), so its total stops short.")
    fine["entries"] = {"skipped": [{"reason": "the account did not have the buying power for it", "count": 2, "examples": []}]}
    assert "A and B could not pay for every entry (1,250 and 2 left out), so their totals stop short." in S.page([broke, fine], calendar=CALENDAR)["conclusion"]["why"]
    assert "pay for" not in (S.page([_run("a", A), _run("b", B)], calendar=CALENDAR)["conclusion"]["why"] or "")


def test_the_notes_speak_of_this_page_and_not_of_the_older_test():
    days = [f"2024-{m:02d}-{d:02d}" for m in (4, 5) for d in range(1, 21)]
    made = lambda f: {d: f(k) for k, d in enumerate(days)}  # noqa: E731
    v = S.page([_run("a", made(lambda k: 10.0 * (-1) ** k), days=days), _run("b", made(lambda k: float(k % 7 - 3)), days=days), _run("c", made(lambda k: float(k % 5 - 1)), days=days)], calendar=lambda _s: days)
    text = " ".join(v["notes"])
    assert "3 pairs are looked at here" in text and "$0" in text and "treat sessions as independent" not in text and "not evidence that it will continue" in text


def test_nothing_that_json_cannot_hold_is_sent():
    assert S.finite({"a": [float("nan"), 1.0, float("inf")], "b": (2,)}) == {"a": [None, 1.0, None], "b": [2]}
