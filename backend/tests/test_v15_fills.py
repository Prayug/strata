"""V15, engine 7.4.0: a position closed for more than it can ever be worth, and fills made less than a cent worse than the recorded price.
SYNTHETIC stores and hand-made records; every right answer is worked out by hand."""
from __future__ import annotations

import pytest

from strata.engine import engine as E
from strata.plan import affected as AF, breakeven as BE, compare as CP, insight as I, library as L, render, schema as S, validate as V, whatif as WI, words as W
from strata.plan.result import plan_json
from tests import fix_a_fixture as fx
from tests.test_v14_options import D, leg, one_day


def spread(root, buy: float, sell: float, start: tuple, end: tuple, costs: dict | None = None, at: str = "12:00") -> dict:
    """A put bought at `buy` and one sold at `sell`, both ending that day: opened at 10:00 at the two prices of `start`, closed at 12:00 at those of `end`."""
    prints = [(D, t, k, "P", D, p) for t, ps in (("10:00", start), (at, end)) for k, p in zip((buy, sell), ps)]
    st = fx.build(root, [D], lambda d, i: 530.0, prints, listed=[(D, k, "P", D) for k in range(526, 538) if k not in (buy, sell)])
    legs = [leg({"type": "fixed", "strike": buy}, id_="long"), leg({"type": "fixed", "strike": sell}, side="sell", id_="short")]
    return fx.run(st, fx.plan(period=one_day(), legs=legs, entry={"at": ["10:00"]}, exits={"time": "12:00"}, **({"costs": costs} if costs else {})), real_audit=True)


# ------------------------------------------------------------------------------------------------ more than a position can be worth
def test_a_spread_is_never_sold_for_more_than_its_width(tmp_path):
    """The last trades of the two puts, 24.50 and 17.29, make 7.21 of a spread that is worth 5.00 at most (SPY, 10 April 2025). Bought for 3.00, it
    can make $200: the $221 above that are in no figure, and are said."""
    r = spread(tmp_path, 534, 529, (6.0, 3.0), (24.50, 17.29))
    [t], f = r["_trades"], r["figures"]
    assert r["status"] == "confirmed", [c for c in r["check"]["checks"] if not c["ok"]]
    assert (round(t["pnl"], 2), round(t["gain_past_most"], 2), t["max_profit"]) == (200.0, 221.0, 200.0)
    assert (round(f["net_pnl"], 2), f["trades_beyond_max_gain"], f["gain_beyond_max_left_out"], f["trades_beyond_max_loss"]) == (200.0, 1, 221.0, 0)
    assert I.series(r)["equity"][-1][1] == pytest.approx(100_200), "the account does not hold it either"
    [said] = [n for n in r["notes"] if "more than the position can ever be worth" in n]
    assert "$221.00 is left out of every figure, and with it the net result would be $421.00" in said
    assert "past its maximum gain of $200.00 before commissions, which are left out" in I.exit_words(t)
    assert "beyond_max_gain" in [x["id"] for x in I.backtest(r)["findings"]]


def test_a_loss_past_the_maximum_is_kept_and_marked_by_the_same_rule(tmp_path):
    """The other way round, sold for 3.00: buying it back at 7.21 loses $421 where $200 is the most it can lose. Nothing is taken off a loss."""
    r = spread(tmp_path, 529, 534, (3.0, 6.0), (17.29, 24.50))
    [t], f = r["_trades"], r["figures"]
    assert r["status"] == "confirmed" and (round(t["pnl"], 2), t["gain_past_most"], t["max_loss"]) == (-421.0, 0.0, 200.0)
    assert (f["trades_beyond_max_gain"], f["trades_beyond_max_loss"], f["largest_loss_beyond_max"]) == (0, 1, 221.0)


@pytest.mark.parametrize("end,pnl", [((10.0, 5.10), 190.0), ((10.0, 5.0), 200.0)])
def test_a_spread_within_its_width_is_left_alone(tmp_path, end, pnl):
    r = spread(tmp_path, 534, 529, (6.0, 3.0), end)
    assert r["status"] == "confirmed" and round(r["_trades"][0]["pnl"], 2) == pnl
    assert r["figures"]["trades_beyond_max_gain"] == 0 and not any("ever be worth" in n for n in r["notes"])


def test_the_check_finds_such_a_gain_by_itself(tmp_path, monkeypatch):
    monkeypatch.setattr(E.Backtester, "_leave_out_past_the_most", lambda self, pos: None)
    r = spread(tmp_path, 534, 529, (6.0, 3.0), (24.50, 17.29))
    assert r["status"] == "withheld" and "profit_and_loss" in [c["name"] for c in r["check"]["checks"] if not c["ok"]]


def test_an_older_result_is_told_what_it_counted(tmp_path):
    r = spread(tmp_path, 534, 529, (6.0, 3.0), (24.50, 17.29))
    [t] = r["_trades"]
    t.pop("gain_past_most")
    t.update(pnl=421.0, gross_pnl=421.0)
    r["engine_version"] = "7.3.0"
    assert ("affected", ) == tuple({level for level, s in AF.corrections(r) if "ever be worth" in s})
    assert "$221.00 more than any order" in next(s for _, s in AF.corrections(r) if "ever be worth" in s) and "which are counted here" in I.exit_words(t)
    r["engine_version"] = "7.4.0"
    assert AF.corrections(r) == []


# ------------------------------------------------------------------------------------------------ less than a cent
CHEAP = {"commission_per_contract": 0, "slippage_percent": 3}


def call(root, costs: dict, first: float = 0.20, last: float = 0.30) -> dict:
    st = fx.build(root, [D], lambda d, i: 530.0, [(D, "10:00", 530, "C", D, first), (D, "12:00", 530, "C", D, last)], listed=[(D, k, "C", D) for k in (528, 529, 531, 532)])
    return fx.run(st, fx.plan(period=one_day(), legs=[leg({"type": "atm"}, right="call")], entry={"at": ["10:00"]}, exits={"time": "12:00"}, costs=costs), real_audit=True)


def test_fills_under_a_cent_are_counted_and_weighed(tmp_path):
    """3% of 0.20 and of 0.30 are 0.6 and 0.9 of a cent: bought at 0.206 and sold at 0.291, +$8.50. A cent worse each, 0.21 and 0.29, is +$8.00."""
    r = call(tmp_path / "a", CHEAP)
    f = r["figures"]
    assert r["status"] == "confirmed" and round(f["net_pnl"], 4) == 8.5, "the plan's own arithmetic stays the result"
    assert (f["option_fills"], f["fills_under_a_cent"], f["fills_between_cents"], round(f["net_pnl_at_least_a_cent"], 4)) == (2, 2, 2, 8.0)
    [said] = [n for n in r["notes"] if "less than one cent a share" in n]
    assert "On 2 of the 2 option fills" in said and "make $8.00 instead of $8.50" in said and said in [x["text"] for x in I.backtest(r)["findings"]]
    dear = call(tmp_path / "b", CHEAP, 1.00, 2.00)  # 3 and 6 cents
    assert dear["figures"]["fills_under_a_cent"] == 0 and dear["figures"]["net_pnl_at_least_a_cent"] is None and not any("one cent a share" in n for n in dear["notes"])
    free = call(tmp_path / "c", {"commission_per_contract": 0, "slippage_percent": 0})
    assert free["figures"]["fills_under_a_cent"] is None and not any("one cent a share" in n for n in free["notes"]), "no slippage was asked for"


def test_the_box_and_the_button_it_names_are_on_the_page(tmp_path):
    """It sent the reader to "Change it", which no button of a result is called."""
    from pathlib import Path
    pages = Path(__file__).parents[2] / "frontend" / "src" / "app"
    [said] = [n for n in call(tmp_path, CHEAP)["notes"] if "less than one cent a share" in n]
    assert said.endswith('write 0.01 under "Least slippage" in "Change and run again".')
    assert 'but("change", "Change and run again")' in (pages / "result" / "Actions.tsx").read_text() and 'label: "Least slippage"' in (pages / "plan" / "edit.ts").read_text()


def test_a_plan_can_ask_for_at_least_a_cent(tmp_path):
    r = call(tmp_path / "a", {**CHEAP, "slippage_at_least": 0.01})
    [t] = r["_trades"]
    assert r["status"] == "confirmed" and [round(t["legs"][0][k], 6) for k in ("entry_price", "exit_price")] == [0.21, 0.29] and round(r["figures"]["net_pnl"], 4) == 8.0
    assert not any("less than one cent" in n for n in r["notes"])
    assert "never less than $0.01 a share worse" in render.costs(S.Costs(slippage_at_least=0.01)) and "slippage at least $0.01 a share" in W.title(r["plan"])
    assert round(sum(x["pnl"] for x in CP.recost(r, 0, 3, 0)), 4) == 8.0 and round(sum(x["pnl"] for x in CP.recost(r, 0, 0, 0)), 4) == 10.0, "at no slippage there is none"
    dear = call(tmp_path / "b", {**CHEAP, "slippage_at_least": 0.01}, 1.00, 2.00)
    assert round(dear["figures"]["net_pnl"], 4) == 91.0, "1.03 and 1.94: a percentage that comes to more is what counts"


def test_the_check_knows_the_least_slippage_by_itself(tmp_path, monkeypatch):
    fill = E.fill_price
    monkeypatch.setattr(E, "fill_price", lambda b, a, side, ex: fill(b, a, side, ex.model_copy(update={"slippage_at_least": 0.0})))
    r = call(tmp_path, {**CHEAP, "slippage_at_least": 0.01})
    assert r["status"] == "withheld" and "prices" in [c["name"] for c in r["check"]["checks"] if not c["ok"]]


def test_a_saved_plan_stays_the_plan_it_was():
    p = fx.plan(legs=[leg({"type": "atm"})], entry={"at": ["10:00"]}, exits={"time": "12:00"}, costs=CHEAP)
    assert "slippage_at_least" not in plan_json(p)["costs"]
    alone = fx.plan(legs=[leg({"type": "atm"})], entry={"at": ["10:00"]}, exits={"time": "12:00"}, costs={"commission_per_contract": 0, "slippage_percent": 0, "slippage_at_least": 0.01})
    assert "slippage_dollars" in next(x.message for x in V.check(alone) if x.path == "costs.slippage_at_least")


def test_an_older_result_says_how_many_of_its_fills_were_under_a_cent(tmp_path):
    r = call(tmp_path, CHEAP)
    r["engine_version"] = "7.3.0"
    assert [(level, "make $8.00 instead of $8.50" in s) for level, s in AF.corrections(r)][1:] == [("report", True)]


def test_a_least_slippage_is_a_cost_setting_of_its_own():
    """Runs with and without it are not set side by side as if they had cost the same; of two such sets the one nearer to the recorded prices is offered."""
    of = lambda i, rule, costs: {"kind": "backtest", "confirmed": True, "id": i, "rule": rule, "symbol": "SPY", "start": "2024-01-02", "end": "2024-06-28", "costs": costs, "created": i}  # noqa: E731
    plain, least = (0.7, 3.0, 0.0), (0.7, 3.0, 0.0, 0.01)
    got = L.comparison_offer([of("a", "1", least), of("b", "2", least), of("c", "1", plain), of("d", "2", plain)])
    assert got["ids"] == ["c", "d"] and "slippage_at_least" not in got["costs"] and "at 1 other cost setting;" in got["note"]
    got = L.comparison_offer([of("a", "1", least), of("b", "2", least), of("c", "1", plain)])
    assert got["ids"] == ["a", "b"] and got["costs"]["slippage_at_least"] == 0.01 and "at least $0.01 a share" in got["what"]


FLOOR = {"commission_per_contract": 0.7, "slippage_percent": 3, "slippage_at_least": 0.05}


def test_a_least_slippage_is_said_wherever_the_costs_are(tmp_path):
    """Bought at 0.20 and sold at 0.28, each five cents worse: 0.25 and 0.23, and $1.40 in commissions, a loss of $3.40. At 3% alone the trade makes $5.16, so it
    is the five cents that take the profit. The review found every one of these places speaking of the 3% only."""
    r = call(tmp_path, FLOOR, 0.20, 0.28)
    assert round(r["figures"]["net_pnl"], 4) == -3.4 and round(sum(x["pnl"] for x in CP.recost({**r, "_trades": [{**t, "slippage_at_least": 0} for t in r["_trades"]]}, 0.7, 3, 0)), 4) == 5.16
    assert any("every option fill 3% worse than the recorded price and never less than $0.05 a share worse (the price of the last trade" in n for n in r["notes"]), r["notes"]
    said = I.break_even_finding(r)["text"]
    assert "the plan's slippage of 3.0%, at least $0.05 a share, alone already takes the whole profit" in said
    assert "No break-even slippage is given: the plan's least slippage of $0.05 a share already takes what is left of the profit, however low the percentage." in said
    w = WI.rows(r)
    assert [(x["label"], round(x["net"], 2)) for x in w["costs"]] == [("0% slippage", 6.6)] + [(f"{p}% slippage, at least $0.05 a share", -3.4) for p in (1, 3, 5, 10)]
    assert w["asked"]["slippage_at_least"] == 0.05 and WI.sentence(w) == "It would have made money only without slippage."


def test_a_break_even_slippage_with_a_least_one(tmp_path):
    """1.00 and 2.00: 100 - 300x less $1.40 is nothing at 32.87%, far above what the five cents ask for."""
    r = call(tmp_path, FLOOR, 1.00, 2.00)
    b = BE.break_even(r)
    assert b["slippage_percent"]["value"] == pytest.approx(98.6 / 3, abs=0.01) and b["plan"]["slippage_at_least"] == 0.05
    assert "slippage of about 32.9% of every price paid or received (with the plan's commission of $0.70 a contract each side) and never less than $0.05 a share" in I.break_even_finding(r)["text"]


def test_a_comparison_at_one_cost_says_who_keeps_a_least_slippage(tmp_path):
    plain, least = call(tmp_path / "a", {**FLOOR, "slippage_at_least": None}, 0.20, 0.28), call(tmp_path / "b", FLOOR, 0.20, 0.28)
    plain.update(result_id="aaaaaaaaaaa1", question="Plain"), least.update(result_id="bbbbbbbbbbb1", question="Least")
    v = CP.view([plain, least], {"slippage_percent": 1.0})
    assert [round(v["scopes"]["full"]["items"][i]["net"], 2) for i in ("aaaaaaaaaaa1", "bbbbbbbbbbb1")] == [6.12, -3.4]
    assert "Not all of them pay the same at these costs: Plain has no least slippage, Least keeps its own least slippage of $0.05 a share." in v["notes"]
    assert v["cost_grid"]["how"].endswith("without running the tests again, keeping each test's own least slippage.")
    assert not any("least slippage" in n for n in CP.view([plain, {**plain, "result_id": "ccccccccccc1"}], {"slippage_percent": 1.0})["notes"])
