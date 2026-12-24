"""V12: stored backtests compared and recalculated at other costs (strata.plan.compare), on hand-made records with exact numbers
and against the owner's real results, where the engine ran one strategy at several cost settings (the real-data tests skip
cleanly when those results are absent)."""
from __future__ import annotations

import json
import math

import pytest

from strata.plan import compare as C
from tests.conftest import REAL_DATA_DIR

RESULTS = REAL_DATA_DIR / "plan_results"
real = pytest.mark.skipif(not RESULTS.is_dir(), reason="the owner's stored results are not here")


def _leg(side: str, p_in: float, p_out: float | None, contracts: int = 1, right: str = "C", exit_reason: str = "time_exit", exit_price=None) -> dict:
    return {"id": "leg", "kind": "option", "right": right, "side": side, "contracts": contracts, "multiplier": 100.0, "price_source": "trade_print",
            "entry_print": p_in, "exit_print": p_out, "exit_reason": exit_reason, "exit_price": exit_price, "exit_basis": None}


def _trade(n: int, day: str, pnl: float, legs: list[dict] | None = None, **kw) -> dict:
    t = {"id": n, "strategy": "only", "entry_date": day, "entry_ts": 1705674900 + n * 86400, "exit_ts": 1705696200 + n * 86400, "pnl": pnl,
         "commissions": 0.0, "slippage": 0.0, "max_risk": 100.0, "entry_cash": -100.0, "units": 1, "flags": [],
         "legs": legs or [_leg("buy", 1.0, 1.0 + pnl / 100)]}
    t.update(kw)
    return t


def _record(rid: str, trades: list[dict], **plan) -> dict:
    p = {"kind": "backtest", "symbol": "SPY", "size": {"type": "contracts", "value": 1}, "exits": {"time": {"clock": "15:30"}}, "account": {"capital": 100000.0},
         "costs": {"commission_per_contract": 0.0, "slippage_percent": 0.0, "slippage_dollars": 0.0}}
    p.update(plan)
    return {"result_id": rid, "kind": "backtest", "status": "confirmed", "symbol": "SPY", "question": f"test {rid}", "headline": "", "plan": p,
            "figures": {"net_pnl": sum(t["pnl"] for t in trades)}, "_trades": trades,
            "_raw": {"config": {"capital": {"initial_capital": 100000.0}, "execution": {"slippage_percent_first": True}}}}


# ----------------------------------------------------------------------------- recalculating one trade
def test_a_bought_leg_pays_the_percentage_first_and_then_the_dollars():
    t = _trade(1, "2024-01-19", 0.0, legs=[_leg("buy", 2.00, 3.00, contracts=2)])
    r = C.recost_trade(t, 0.65, 2.0, 0.05)  # in at 2 * 1.02 + 0.05 = 2.09, out at 3 * 0.98 - 0.05 = 2.89
    assert r["pnl"] == pytest.approx(157.4) and r["before_costs"] == pytest.approx(200.0)
    assert r["commissions"] == pytest.approx(2.6) and r["slippage"] == pytest.approx(40.0)


def test_a_sold_leg_receives_less_and_pays_more_to_close():
    t = _trade(1, "2024-01-19", 0.0, legs=[_leg("sell", 1.50, 0.50, right="P")])
    r = C.recost_trade(t, 1.0, 10.0, 0.0)  # sold at 1.35, bought back at 0.55
    assert (round(r["pnl"], 2), round(r["before_costs"], 2), round(r["commissions"], 2), round(r["slippage"], 2)) == (78.0, 100.0, 2.0, 20.0)


def test_a_settled_leg_has_no_slippage_and_no_commission_on_its_settlement():
    t = _trade(1, "2024-01-19", 0.0, legs=[_leg("buy", 1.00, None, exit_reason="cash_settled", exit_price=4.00)])
    r = C.recost_trade(t, 0.7, 3.0, 0.0)  # in at 1.03; settled at 4.00
    assert (round(r["pnl"], 2), round(r["before_costs"], 2), round(r["commissions"], 2), round(r["slippage"], 2)) == (296.3, 300.0, 0.7, 3.0)


def test_a_sale_is_never_filled_below_zero():
    assert C.fill(0.02, -1, 3.0, 0.05) == 0.0
    assert C.fill(0.02, 1, 3.0, 0.05) == pytest.approx(0.0706)


# ----------------------------------------------------------------------------- when costs may be recalculated
def test_a_fixed_size_test_closed_by_time_on_recorded_trades_can_be_recosted():
    ok, why = C.recostable(_record("a", [_trade(1, "2024-01-19", 10.0)]))
    assert ok and "0.1% of the account" in why


@pytest.mark.parametrize("change, words", [
    ({"plan": {"size": {"type": "risk_percent", "value": 1}}}, "budget"),
    # a plan with only a stop is said to have a stop (w4 fix 4: "a profit target or a stop" read as false to users_r1)
    ({"plan": {"exits": {"time": {"clock": "15:30"}, "stop_loss": {"multiple": 2}}}}, "closes positions at a stop, and"),
    ({"plan": {"exits": {"time": {"clock": "15:30"}, "stop_loss": {"multiple": 2}, "profit_target": {"percent": 50}}}}, "a profit target and a stop"),
    ({"plan": {"exits": {"time": {"clock": "15:30"}, "underlying_up": 1.0}}}, "move of the underlying"),
    ({"plan": {"account": {"capital": 100000.0, "daily_loss_limit": 500.0}}}, "daily loss limit"),
    ({"leg": {"price_source": "quote"}}, "quotes or a model"),
    ({"trade": {"max_risk": 30000.0}}, "30.0% of the account"),
])
def test_a_test_whose_trades_costs_could_change_cannot_be_recosted(change, words):
    t = _trade(1, "2024-01-19", 10.0)
    t["legs"][0].update(change.get("leg", {}))
    t.update(change.get("trade", {}))
    rec = _record("a", [t], **change.get("plan", {}))
    ok, why = C.recostable(rec)
    assert not ok and words in why
    with pytest.raises(ValueError):
        C.recost(rec, 0.7, 3.0, 0.0)


# ----------------------------------------------------------------------------- two strategies session by session
def test_the_paired_test_on_known_differences():
    a = {"2024-01-02": 10.0, "2024-01-03": 20.0, "2024-01-04": 30.0, "2024-01-05": 5.0}
    b = {"2024-01-02": 5.0, "2024-01-03": 20.0, "2024-01-04": 10.0, "2024-01-05": 15.0, "2024-01-08": 99.0}
    p = C.paired(a, b, "a", "b")  # differences 5, 0, 20, -10: mean 3.75, standard deviation 12.5, standard error 6.25
    assert p["n"] == 4 and p["mean_difference"] == pytest.approx(3.75) and p["t"] == pytest.approx(0.6)
    half = 3.182446305284263 * 6.25  # Student's t at 97.5% with 3 degrees of freedom
    assert p["interval_95"] == [pytest.approx(3.75 - half), pytest.approx(3.75 + half)]
    assert (p["a_better"], p["b_better"], p["ties"]) == (2, 1, 1) and p["sign_p_value"] == pytest.approx(1.0)
    assert p["verdict"] == "Over the 4 sessions both traded, a made $3.75 a session more than b on average. That is too few sessions to tell the gap from luck."
    assert p["top_sessions"][0] == {"date": "2024-01-04", "a": 30.0, "b": 10.0, "difference": 20.0}


def test_a_clear_difference_is_said_to_be_unlikely_to_be_chance_and_an_identical_pair_has_nothing_to_test():
    a = {f"2024-{m:02d}-{d:02d}": 10.0 + d % 3 for m in (2, 3) for d in range(1, 29)}
    # (V13: the differences vary around $8.00; exactly $8.00 on every session is a fixed amount, not a test: see test_v13_fix_b_compare.py)
    b = {d: v - 8.0 + (0.5 if int(d[-2:]) % 2 else -0.5) for d, v in a.items()}
    p = C.paired(a, b, "a", "b", "Strategy A", "Strategy B")
    assert "unlikely to be chance alone" in p["verdict"] and "Strategy A made $8.00 a session more than Strategy B" in p["verdict"]
    same = C.paired(a, dict(a), "a", "b", "Strategy A", "Strategy B")
    assert "exactly the same on every one" in same["verdict"] and "chance" not in same["verdict"]


def test_each_strategy_is_described_in_a_few_words_from_its_plan():
    def pos(label: str) -> dict:
        return {"label": label, "legs": [{"side": "buy", "right": "call", "quantity": 1}], "when": [{"type": "compare"}]}
    assert C.plan_line({"plan": {"positions": [pos("call on green"), pos("put on red")]}}) == "call on green, put on red"
    assert C.plan_line({"plan": {"positions": [pos("call on green >= 0.25%")]}}) == "call on green of 0.25% or more"
    assert C.plan_line({"plan": {"legs": [{"side": "buy", "right": "call", "quantity": 1}], "positions": []}}) == "a call every session"
    assert C.plan_line({"plan": {"legs": [{"side": "buy", "right": "put", "quantity": 2}], "entry": {"where": [{"type": "compare"}]}}}) == \
        "2 puts on sessions that meet its conditions"
    spread = [{"side": "buy", "right": "call", "quantity": 1}, {"side": "sell", "right": "call", "quantity": 1}]
    assert C.plan_line({"plan": {"legs": spread}}) == "buy a call and sell a call every session"


def test_short_names_follow_the_pages_rule():
    gross = ["Strategy A, gross (no commission, no slippage)", "Strategy B, gross (no commission, no slippage)"]
    assert C.short_names(gross) == ["Strategy A", "Strategy B"]
    assert C.short_names(["Rule, 1% slippage", "Rule, 3% slippage"]) == ["1% slippage", "3% slippage"]
    assert C.short_names(["same", "same"]) == ["same", "same (2)"]
    described = ["Strategy A (follow first 5-min candle), 3% slippage", "Strategy B (call every day), 3% slippage"]
    assert C.short_names(described) == ["Strategy A", "Strategy B"]
    assert C.short_names(["Rule (one)", "Rule (two)"]) == ["Rule (one)", "Rule (two)"]  # the brackets are what tells them apart


def test_the_strategy_that_limits_the_common_sessions_is_named_with_what_the_others_share_without_it():
    days = [f"2024-03-{d:02d}" for d in range(1, 31)]
    a = _record("a", [_trade(i, d, 1.0) for i, d in enumerate(days)])
    b = _record("b", [_trade(i, d, 2.0) for i, d in enumerate(days[:28])])
    e = _record("e", [_trade(i, d, 3.0) for i, d in enumerate(days[:4])])
    v = C.view([a, b, e])
    lim = v["common_limit"]
    assert (lim["id"], lim["own_sessions"], lim["common"], lim["others"], lim["others_count"]) == ("e", 4, 4, 28, 2)
    assert lim["text"] == "test e traded on only 4 sessions; the other two share 28 without it."
    assert [i["sessions"] for i in v["items"]] == [30, 28, 4] and v["scopes"]["common"]["sessions"] == 4
    assert C.view([a, b])["common_limit"] is None  # two strategies: leaving one out leaves nothing to compare
    assert C.common_limit({"a": set(days), "b": set(days[1:]), "c": set(days[2:])}) is None  # nobody limits it much


def test_strategies_with_the_same_result_on_every_common_session_are_said_to_lie_on_one_another():
    # E is A on a few sessions only: over the sessions all of them traded the two are the same line
    days = [f"2024-03-{d:02d}" for d in range(1, 11)]
    pnl = [10.0, -5.0, 7.5, 3.0, -2.0, 1.0, 4.0, -8.0, 6.0, 2.0]
    a = _record("a", [_trade(i, d, x) for i, (d, x) in enumerate(zip(days, pnl))])
    b = _record("b", [_trade(i, d, -x) for i, (d, x) in enumerate(zip(days, pnl))])
    e = _record("e", [_trade(i, d, x) for i, (d, x) in enumerate(zip(days[:4], pnl[:4]))])
    v = C.view([a, b, e])
    assert v["same_on_common"] == [{"ids": ["a", "e"], "names": ["test a", "test e"], "sessions": 4,
                                    "text": "test a and test e had the same result on every one of these 4 sessions, "
                                            "so their lines lie on one another."}]
    assert C.view([a, b])["same_on_common"] == []
    # a cent apart on one session is not the same
    e2 = _record("e", [_trade(i, d, x + (0.01 if i == 2 else 0)) for i, (d, x) in enumerate(zip(days[:4], pnl[:4]))])
    assert C.view([a, b, e2])["same_on_common"] == []
    assert C.same_on({"a": {}, "b": {}}, [], {"a": "A", "b": "B"}) == []


def test_the_cost_grid_also_gives_each_strategy_over_the_common_sessions():
    a = _record("a", [_trade(1, "2024-01-02", 10.0), _trade(2, "2024-01-03", -5.0), _trade(3, "2024-01-04", 7.0)])
    b = _record("b", [_trade(1, "2024-01-03", 4.0), _trade(2, "2024-01-04", 1.0), _trade(3, "2024-01-05", 50.0)])
    g = C.view([a, b])["cost_grid"]
    assert g["common"]["a"][0][0] == pytest.approx(2.0) and g["common"]["b"][0][0] == pytest.approx(5.0)
    assert g["net"]["a"][0][0] == pytest.approx(12.0)
    # at $1.00 a contract each trade pays $2.00 (one buy and one sell): two common trades each
    assert g["common"]["a"][3][0] == pytest.approx(2.0 - 4.0) and g["common"]["b"][3][0] == pytest.approx(5.0 - 4.0)


def test_the_sign_test_is_exact():
    assert C.sign_test(9, 1) == pytest.approx(22 / 1024)  # 2 * (1 + 10) / 2**10
    assert C.sign_test(0, 0) is None


def test_the_comparison_keeps_every_session_apart_from_the_common_sessions():
    a = _record("a", [_trade(1, "2024-01-02", 10.0), _trade(2, "2024-01-03", -5.0), _trade(3, "2024-01-04", 7.0)])
    b = _record("b", [_trade(1, "2024-01-03", 4.0), _trade(2, "2024-01-04", 1.0), _trade(3, "2024-01-05", 50.0)])
    v = C.view([a, b])
    full, common = v["scopes"]["full"], v["scopes"]["common"]
    assert (full["sessions"], common["sessions"], common["first"], common["last"]) == (4, 2, "2024-01-03", "2024-01-04")
    assert full["items"]["a"]["net"] == 12.0 and full["items"]["b"]["net"] == 55.0
    assert common["items"]["a"]["net"] == 2.0 and common["items"]["b"]["net"] == 5.0
    assert common["items"]["a"]["equity"] == [["2024-01-03", -5.0], ["2024-01-04", 2.0]] and common["items"]["a"]["max_drawdown_dollars"] == 5.0
    assert v["pairs"][0]["n"] == 2 and any("did not trade on the same sessions" in n for n in v["notes"])
    assert v["cost_grid"]["net"]["a"][0][0] == pytest.approx(12.0)  # no commission, no slippage: the recorded prices themselves
    assert v["sets"]["strategies"] == []  # the two hand-made tests are one rule


def test_a_comparison_needs_two_to_twelve_confirmed_backtests():
    a = _record("a", [_trade(1, "2024-01-02", 10.0)])
    with pytest.raises(ValueError):
        C.view([a])
    with pytest.raises(ValueError):
        C.view([a, {**_record("b", []), "status": "withheld"}])


# ----------------------------------------------------------------------------- the owner's real results
STRATEGIES = {  # 0% / 1% / 3% slippage with $0.70 a contract, then no costs at all (CONTRACT H)
    "A": ["15ffe88f28b2", "b6af98490e41", "4d18f752f148", "86c630f46065"],
    "B": ["573f04b44c79", "830f87c2f082", "28188161f50b", "155f0c393fc0"],
    "C": ["71be377dbe2a", "9c86c59aa60b", "8a011e379612", "12c6f24bce80"],
    "D": ["055ff3d704f6", "d43d1b2d6296", "83c019ee8086", "c4b95a2c9fb5"],
    "E": ["b44eb810530b", "16f2e8603f8b", "ec0341b52748", "43c08969200c"],
}
SETTINGS = [(0.7, 0.0), (0.7, 1.0), (0.7, 3.0), (0.0, 0.0)]


def _load(rid: str) -> dict:
    return json.loads((RESULTS / f"{rid}.json").read_text())


def _key(t: dict) -> tuple:
    return t["entry_date"], t["strategy"], t["entry_ts"], tuple((l["right"], l["strike"], l["side"]) for l in t["legs"])


@real
@pytest.mark.parametrize("name", sorted(STRATEGIES))
def test_recosting_a_real_strategy_reproduces_the_engines_own_runs_at_other_costs_to_the_cent(name):
    recs = [_load(i) for i in STRATEGIES[name]]
    for r, (comm, slip) in zip(recs, SETTINGS):  # the table is checked against what each record says it was run at
        assert C.costs_setting(r) == {"commission_per_contract": comm, "slippage_percent": slip, "slippage_dollars": 0.0}, r["result_id"]
        assert C.recostable(r)[0], r["result_id"]
    plans = {json.dumps({k: v for k, v in r["plan"].items() if k not in ("costs", "assumptions")}, sort_keys=True) for r in recs}
    assert len(plans) == 1  # one rule
    for src in recs:
        for dst, (comm, slip) in zip(recs, SETTINGS):
            got = C.recost(src, comm, slip, 0.0)
            want = {_key(t): t for t in dst["_trades"]}
            assert sorted(want) == sorted(_key(t) for t in src["_trades"]), (src["result_id"], dst["result_id"])
            for t, g in zip(src["_trades"], got):
                w = want[_key(t)]
                assert round(g["pnl"], 2) == round(w["pnl"], 2), (src["result_id"], dst["result_id"], t["id"])
                assert round(g["commissions"], 2) == round(w["commissions"], 2) and round(g["slippage"], 2) == round(w["slippage"], 2)
            assert round(sum(g["pnl"] for g in got), 2) == round(dst["figures"]["net_pnl"], 2)


@real
def test_the_common_sessions_of_the_real_comparison_match_the_owners_own_common_session_runs():
    v = C.view([_load(i) for i in ("86c630f46065", "155f0c393fc0", "12c6f24bce80", "c4b95a2c9fb5")])
    common = v["scopes"]["common"]
    nets = [round(common["items"][i]["net"], 2) for i in ("86c630f46065", "155f0c393fc0", "12c6f24bce80", "c4b95a2c9fb5")]
    owners = [round(_load(i)["figures"]["net_pnl"], 2) for i in ("42581c8b3156", "e9e6204d25ad", "062080530bb0", "c4d0a176e914")]
    assert nets == owners == [5988.00, 1116.00, 1964.00, -2908.00]
    assert common["sessions"] == 706 and v["scopes"]["full"]["sessions"] == 709
    assert all(not math.isnan(p["p_value"]) for p in v["pairs"]) and len(v["pairs"]) == 6


@real
def test_a_real_comparison_recalculated_at_other_costs_matches_the_engine():
    v = C.view([_load("86c630f46065"), _load("155f0c393fc0")], {"commission_per_contract": 0.7, "slippage_percent": 3.0, "slippage_dollars": 0.0})
    assert all(i["recosted"] for i in v["items"])
    full = v["scopes"]["full"]["items"]
    assert round(full["86c630f46065"]["net"], 2) == round(_load("4d18f752f148")["figures"]["net_pnl"], 2) == -2351.90
    assert round(full["155f0c393fc0"]["net"], 2) == round(_load("28188161f50b")["figures"]["net_pnl"], 2)
    assert round(v["cost_grid"]["net"]["86c630f46065"][2][3], 2) == -2351.90  # $0.70 a contract, 3% slippage


@real
def test_the_five_real_strategies_name_e_as_the_one_that_limits_the_common_sessions():
    ids = ("86c630f46065", "155f0c393fc0", "12c6f24bce80", "c4b95a2c9fb5", "43c08969200c")
    v = C.view([_load(i) for i in ids])
    assert v["scopes"]["common"]["sessions"] == 36
    lim = v["common_limit"]
    assert (lim["id"], lim["own_sessions"], lim["others"]) == ("43c08969200c", 36, 706)
    assert lim["text"] == "Strategy E traded on only 36 sessions; the other four share 706 without it."
    assert [i["what"] for i in v["items"]] == ["call on green, put on red", "a call every session", "a put every session",
                                              "put on green, call on red", "call on green of 0.25% or more, put on red of 0.25% or more"]
    common4 = C.view([_load(i) for i in ids[:4]], {"commission_per_contract": 0.7, "slippage_percent": 3.0})
    grid = common4["cost_grid"]
    assert round(grid["net"]["86c630f46065"][2][3], 2) == -2351.90
    for i in ids[:4]:  # the common-session grid at $0.70 and 3% is the page's own common scope at those costs
        assert round(grid["common"][i][2][3], 2) == round(common4["scopes"]["common"]["items"][i]["net"], 2)


def test_a_group_of_the_same_result_gives_its_names_and_sessions_beside_the_sentence():
    ps = {"x": {"d1": 1.0, "d2": 2.0}, "y": {"d1": 1.0, "d2": 2.0}, "z": {"d1": 1.0, "d2": 2.0}, "w": {"d1": 0.0, "d2": 2.0}}
    out = C.same_on(ps, ["d1", "d2"], {"x": "X", "y": "Y", "z": "Z", "w": "W"})
    assert out == [{"ids": ["x", "y", "z"], "names": ["X", "Y", "Z"], "sessions": 2,
                    "text": "X, Y and Z had the same result on every one of these 2 sessions, so their lines lie on one another."}]
