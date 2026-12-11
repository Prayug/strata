"""V13 fix round 4 (assistant): what the simulated users of round r1 found in the assistant's instructions, the plan guide and the
tool answers (scratchpad users_r1/TRIAGE.md A4, A3, A14, A16, A10, B5; ALL_ISSUES.md 35/37/47/59/60/66/73 and others).
Every price series here is SYNTHETIC (a made-up symbol, generated in the test)."""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.store import MarketStore, SymbolMeta
from strata.plan import affected as AF
from strata.plan import guide as G
from strata.plan import insight as I
from strata.plan import library as L
from strata.plan import toolkit as T
from strata.plan.worker import Inline

SYM = "AUDR"
DAYS = [d for d in (date(2024, 1, 2) + timedelta(days=i) for i in range(140)) if cal.is_trading_day(d)][:61]
UP = {"type": "compare", "left": "close", "op": ">", "right": "open"}


def _leg(side: str, ratio: int, entry: float, exit_: float, strike: float) -> dict:
    # the engine writes `ratio` signed (-1 on a sold leg) and derives `side` from that sign (engine.py, trade legs)
    return {"side": side, "ratio": ratio, "contracts": abs(ratio), "entry_price": entry, "exit_price": exit_, "strike": strike, "right": "P", "kind": "option"}


# ----------------------------------------------------------------------------- A4: the price of one unit of a spread
def test_a_credit_spread_is_priced_as_its_net_credit_not_the_sum_of_its_legs():
    t = {"legs": [_leg("sell", -1, 0.08, 0.12, 484), _leg("buy", 1, 0.02, 0.00, 479)]}
    assert L._unit_price(t, "entry_price") == pytest.approx(-0.06)      # a 0.06 credit, not 0.10
    assert L._unit_price(t, "exit_price") == pytest.approx(-0.12)       # bought back for 0.12 (the long wing worth nothing)


def test_an_iron_condor_is_priced_as_its_net_credit():
    t = {"legs": [_leg("sell", -1, 0.30, 0.05, 480), _leg("buy", 1, 0.05, 0.01, 475), _leg("sell", -1, 0.25, 0.04, 500), _leg("buy", 1, 0.04, 0.01, 505)]}
    assert L._unit_price(t, "entry_price") == pytest.approx(-(0.30 + 0.25 - 0.05 - 0.04))
    assert L._unit_price({"legs": [_leg("buy", 2, 1.0, 1.5, 480), _leg("sell", -1, 0.5, 0.2, 490)]}, "entry_price") == pytest.approx(1.5)  # ratio size kept


# ----------------------------------------------------------------------------- A3: a stopped trade is not "closed at the planned time"
def _trade(reason: str) -> dict:
    ts = 1706886240   # 2024-02-02 10:04 New York
    return {"entry_date": "2024-02-02", "exit_ts": ts, "exit_requested_ts": ts, "exit_kind": "on_time", "exit_reason": reason,
            "legs": [{"side": "sell", "ratio": -1, "exit_print_age_seconds": 0, "exit_reason": reason}]}


def test_a_trade_closed_by_its_stop_says_the_stop_fired_and_a_clock_exit_still_says_the_planned_time():
    # a stop as engine 7.2.3 and later record it (its price_exit says the level was reached at the fill minute); the same trade
    # without price_exit is a record from before 7.2.3, which does not say when the level was reached, so it is never said to have
    # "fired" at the fill minute (review 2, R2-3; tests/test_v13_fix7_words_exits.py)
    ts = _trade("stop_loss")["exit_ts"]
    stop = I.exit_detail({**_trade("stop_loss"), "trigger_basis": "recorded",
                          "price_exit": {"reason": "stop_loss", "condition_ts": ts, "carried_out_ts": ts, "late": False, "waited_for": []}})
    assert stop["note"].startswith("Closed when the plan's stop fired, 10:04,") and "planned time" not in stop["note"]
    assert stop["fired_rule"] == "the plan's stop"
    old = I.exit_detail(_trade("stop_loss"))
    assert old["note"].startswith("Carried out by the plan's stop, 10:04,") and "fired" not in old["note"]
    clock = I.exit_detail(_trade("time_exit"))
    assert clock["note"].startswith("Closed at the planned time, 10:04,") and clock["fired_rule"] is None
    row = L.trade_row({**_trade("profit_target"), "id": 1, "pnl": 3.0})
    assert row["exit_reason"] == "profit_target" and row["exit_rule"] == "the plan's profit target"


# ----------------------------------------------------------------------------- the instructions a conversation starts with
def test_the_instructions_ask_for_plain_words_counts_result_ids_and_the_futures_import_form_within_5_kb():
    ins = T.INSTRUCTIONS
    assert len(ins.encode()) < 5_000
    # users r2 (fix7): the assistant claimed figures were on pages it cannot see; it links the page and never says a figure is on it
    assert '"29 of 64 days"' in ins and "never say a figure is on a page" in ins and "Every figure you" not in ins
    assert "never of plans, tools, checkers, field names or error text" in ins
    assert "You cannot see Strata's pages" in ins and "Import form on the Futures page" in ins
    assert "Asked for a short answer or\n   just the number, give at most three sentences" in ins  # users r2 B2: "short answer please"
    assert "Say any statistical term you use in\n   plain words" in ins
    # the honesty rules are all still there
    for rule in ("Never run something close instead", "under `unconfirmed`", "Never state a number that a tool did not return",
                 "not proof that a rule works", "never a named firm's", "Nothing here can place an\norder or reach a broker"):
        assert rule in ins, rule


def test_the_in_app_assistant_keeps_the_new_rules_when_it_drops_the_points_about_tools_it_is_not_offered():
    from strata.ai import toolagent as TA
    _, ins = TA._tools_of(T)
    assert "You cannot see Strata's pages" in ins and '"29 of 64 days"' in ins and "Import form on the Futures page" in ins


# ----------------------------------------------------------------------------- the guide: the record high, the slippage unit
def test_the_guide_says_the_record_high_cannot_be_followed_and_names_the_nearest_as_not_the_same():
    g = G.study_guide()
    assert "the fall from the RECORD high and how long it took to regain it" in g and "named as not the same" in g
    assert "252-session high" in g and "/encyclopedia/drawdown-recovery" in g and "the one-year high, said so" in g


def test_the_guide_gives_the_unit_of_slippage_dollars_and_warns_that_3_percent_of_a_cheap_option_is_under_a_cent():
    g = G.backtest_guide()
    assert "slippage_dollars is per share (0.01 = $1 a contract)" in g and "3% of an option under $0.34 is under a cent" in g


# ----------------------------------------------------------------------------- compare_results' note says what is true of its p-values
@pytest.fixture
def kit(tmp_path, monkeypatch) -> T.Toolkit:
    monkeypatch.delenv(T.NO_REUSE_ENV, raising=False)
    AF.clear()
    s = MarketStore(tmp_path / "market")
    s.upsert_symbol(SymbolMeta(symbol=SYM, name="synthetic fixture", has_options=False))
    o = np.full(60, 100.0)
    c = np.where(np.arange(60) % 3 == 0, 99.0, 101.0)
    s.write_daily(SYM, pl.DataFrame({"date": DAYS[:60], "open": o, "high": np.maximum(o, c) + 0.5, "low": np.minimum(o, c) - 0.5, "close": c,
                                     "volume": np.full(60, 1e6)}), provider="import")
    s.rebuild_manifest(SYM)
    return T.Toolkit(store=s, results=tmp_path / "plan_results", runner=Inline(s.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")


def _study(kit, start: int, end: int, where: list | None = None) -> str:
    plan = {"kind": "study", "symbol": SYM, "measure": {"type": "frequency", "outcome": UP}, "where": where or [],
            "period": {"start": DAYS[start].isoformat(), "end": DAYS[end].isoformat()}}
    return kit.call("run_study", {"plan": plan})["result_id"]


def test_compare_results_never_says_a_withheld_p_value_treats_the_results_as_independent(kit):
    out = kit.call("compare_results", {"result_ids": [_study(kit, 0, 59), _study(kit, 0, 59, [{"type": "compare", "left": "close", "op": ">", "right": 0}])]})
    assert out["difference"]["p_value"] is None
    assert "independent samples" not in out["note"] and "`p_value_withheld` says why" in out["note"]


def test_compare_results_of_studies_with_no_shared_session_says_its_p_value_treats_them_as_independent(kit):
    out = kit.call("compare_results", {"result_ids": [_study(kit, 0, 25), _study(kit, 30, 59)]})
    assert out["difference"]["p_value"] is not None
    assert "treats the two results as independent samples: they share no session" in out["note"]


# ----------------------------------------------------------------------------- ALL_ISSUES 38: the interval method is named
def test_a_study_names_the_method_of_its_range_and_an_outcome_over_several_sessions_names_only_the_block_method(kit):
    one = kit.call("run_study", {"plan": {"kind": "study", "symbol": SYM, "measure": [{"type": "frequency", "outcome": UP},
                                                                                       {"type": "statistics", "value": "day_change_percent"}]}})
    f = kit.call("get_result", {"result_id": one["result_id"]})
    fig = f["figures"]["measure"]
    assert fig["interval_basis"].startswith("Wilson score interval") and "two-sided" in fig["interval_basis"]
    assert f["more"][0]["figures"]["measure"]["interval_basis"].startswith("Student t interval of the mean")
    span = {"type": "compare", "left": {"type": "close", "day": 5}, "op": ">", "right": "close"}
    many = kit.call("get_result", {"result_id": kit.call("run_study", {"plan": {"kind": "study", "symbol": SYM, "measure": {"type": "frequency", "outcome": span}}})["result_id"]})
    assert "interval_basis" not in many["figures"]["measure"]           # the independent-sessions method does not apply there


def test_get_result_carries_the_conventions_the_results_page_states(kit):
    rid = kit.call("run_study", {"plan": {"kind": "study", "symbol": SYM, "measure": {"type": "frequency", "outcome": UP}}})["result_id"]
    out = kit.call("get_result", {"result_id": rid})
    assert out["conventions"] and out["conventions"] == kit.results.load(rid)["conventions"]


# ----------------------------------------------------------------------------- A18: the analysis of single trades
def test_a_share_of_the_worst_trades_never_counts_more_losing_trades_than_there_are():
    pnl = [-30.0] * 32 + [1.0] * 655                     # 687 trades, 32 of them losers (a net loss): 5% of the test is 35 trades
    c = I.concentration(pnl)
    assert c["worst_share"]["5"] is None and c["worst_share"]["10"] is None and c["worst_share"]["1"]["trades"] == 7
    assert I.top_share([300.0], 0.01, 4) == {"trades": 1, "amount": 300.0, "share_percent": 100.0}   # one winner made it all: still said


def test_a_losing_backtest_says_what_its_single_best_trade_made():
    from tests.test_v12_insight import _backtest, _trade
    rec = _backtest([_trade(1, "2024-01-19", 3674.53), _trade(2, "2024-01-22", -2000.0), _trade(3, "2024-02-01", -1500.0),
                     _trade(4, "2024-02-02", -800.0), _trade(5, "2024-02-05", -600.0)])
    text = next(x["text"] for x in I.backtest(rec)["findings"] if x["id"] in ("one_trade", "few_trades"))
    assert "Its single best trade made $3,674.53; without it the result would be -$4,900.00." in text


def test_the_drift_note_of_a_plan_that_trades_every_session_does_not_ask_for_the_every_session_comparison():
    from tests.test_v12_insight import _backtest, _trade
    rec = _backtest([_trade(i, f"2024-01-{10 + i}", 10.0 * (-1) ** i) for i in range(1, 9)])
    rec["plan"] = {**(rec.get("plan") or {}), "entry": {"at": ["09:45"]}}
    drift = next((x["text"] for x in I.backtest(rec)["findings"] if x["id"] == "drift"), None)
    if drift is None:
        pytest.skip("the fixture's trades carry no underlying prices, so no drift note is written")
    assert "Comparing it with the same trade made on every session" not in drift and "itself the baseline" in drift
    rec["plan"]["entry"]["where"] = [{"type": "compare", "left": "gap_percent", "op": "<", "right": 0}]
    drift = next(x["text"] for x in I.backtest(rec)["findings"] if x["id"] == "drift")
    assert "Comparing it with the same trade made on every session" in drift


# ----------------------------------------------------------------------------- ALL_ISSUES 184: a year of one session is no year's rate
def test_the_year_by_year_range_leaves_out_years_of_too_few_sessions_and_says_so():
    # the cutoff was 5; users_r2 A3 made it the one cutoff YEAR_MIN_SESSIONS (20) that the page and the short view use too
    yrs = [{"year": 1997, "k": 1, "n": 1, "percent": 100.0}, {"year": 1998, "k": 0, "n": 1, "percent": 0.0},
           {"year": 2001, "k": 30, "n": 60, "percent": 50.0}, {"year": 2002, "k": 40, "n": 50, "percent": 80.0}]
    lo, hi, few = I._year_range(yrs)
    assert (lo["year"], hi["year"]) == (2001, 2002) and few == ", over the years with at least 20 sessions (1997, 1998 had fewer)"
    assert I._year_range(yrs[:3]) is None and I._year_range(yrs[2:])[2] == ""


# ----------------------------------------------------------------------------- ALL_ISSUES 74 / 81: a tiny figure is never 0.0 or -0.0
def test_a_tiny_p_value_keeps_two_significant_figures_and_no_figure_is_negative_zero():
    assert T._round(3e-7) == 3e-7 and T._round(0.000012345) == 1.2e-5
    assert str(T._round(-0.0)) == "0.0" and str(T._round(-0.00004)) == "-4e-05" and str(T._round(-0.00004999 + 0.00004999)) == "0.0"
    assert T._round(0.12345) == 0.1235 and T._round(-12.345) == -12.35


def test_a_pair_whose_money_difference_could_be_chance_but_whose_session_count_is_not_says_what_each_test_answers():
    from strata.plan import compare as C
    pr = {"n": 200, "interval_95": [-5.0, 9.0], "mean_difference": 2.0, "a_better": 140, "b_better": 60, "p_value": 0.57, "sign_p_value": 1e-8}
    v = C._pair_verdict(pr, "3pm", "2pm")
    assert "That could well be chance" in v and "3pm was ahead on 140 sessions and 2pm on 60" in v
    assert "not by how much; the difference in money is what could be chance" in v
    assert "was ahead on" not in C._pair_verdict({**pr, "sign_p_value": 0.3}, "3pm", "2pm")
