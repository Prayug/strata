"""V11: the typed research tools on backtests (strata.plan.toolkit), on the hand-written option store of test_v11_backtest.

What a language model relies on here: a backtest plan is run as written or not at all; the trades behind a result can be
listed and looked at one by one; two backtests are set side by side with every part in which their plans differ named;
the entry days of a backtest can become the condition of a study; and the trades of a withheld backtest are never handed
over as a result."""
from __future__ import annotations

import copy

import pytest

from strata.ai import toolagent as TA
from strata.plan import toolkit as T
from strata.plan.worker import Inline
from tests.test_v11_backtest import CALL, DAYS, DOWN, FREE, UP, option_price, store  # noqa: F401 - `store` is the fixture

pytest.importorskip("strata.plan.audit")

BASE = {"kind": "backtest", "symbol": "SPY", "legs": [CALL], "entry": {"at": ["10:00"]}, "exits": {"time": "15:55"}, "costs": FREE}
IN, OUT = 600, 955  # minutes of the day of the entry and of the exit


def bt(**kw) -> dict:
    p = copy.deepcopy(BASE)
    p.update(kw)
    return p


@pytest.fixture
def tk(store, tmp_path):  # noqa: F811
    return T.Toolkit(store=store, results=tmp_path / "plan_results", runner=Inline(store.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")


def call_pnl(d) -> float:
    """One at-the-money call bought at 10:00 and sold at 15:55 on its own session, without costs."""
    return round((option_price(d, OUT, 500, "C", d) - option_price(d, IN, 500, "C", d)) * 100, 2)


# ----------------------------------------------------------------------------- run_backtest
def test_a_backtest_returns_what_was_tested_the_figures_and_the_account_of_every_moment(tk):
    out = tk.call("run_backtest", {"plan": bt(), "question": "buy a call at ten and sell it before the close"})
    assert out["kind"] == "backtest" and out["status"] == "confirmed", out.get("check")
    assert "10:00" in out["reading"] and "15:55" in out["reading"] and "call" in out["reading"]
    assert out["figures"]["trades"] == len(DAYS) and out["entries"]["trades"] == len(DAYS) and out["entries"]["moments"] == len(DAYS)
    assert out["figures"]["net_pnl"] == pytest.approx(sum(call_pnl(d) for d in DAYS))
    assert out["period"]["tested"] and out["check"]["agree"] is True and "failed" not in out["check"]
    assert "get_trades" in out["next"] and "_trades" not in out and "_raw" not in out  # the lists stay behind the result id
    again = tk.call("get_result", {"result_id": out["result_id"]})
    assert again["figures"] == out["figures"] and again["plan"]["legs"][0]["right"] == "call" and again["question"].startswith("buy a call")


def test_a_study_plan_is_not_run_as_a_backtest_and_a_backtest_not_as_a_study(tk):
    study = {"kind": "study", "symbol": "SPY", "measure": {"type": "count"}}
    assert "run_study" in tk.call("run_backtest", {"plan": study})["error"]["message"]
    assert "run_backtest" in tk.call("run_study", {"plan": bt()})["error"]["message"]


def test_what_the_compiler_refuses_is_said_when_the_plan_is_checked_not_first_when_it_is_run(tk):
    """Found by the last review before the freeze: three kinds of plan passed check_plan (a reading was shown, a go-ahead could be
    asked) and were then refused by run_backtest. What the compiler cannot execute whatever the data is part of the check."""
    condor = [{"id": "a", "side": "sell", "right": "put", "quantity": 1, "strike": {"type": "delta", "delta": 0.2}, "expiration": {"days": 0}},
              {"id": "b", "side": "buy", "right": "put", "quantity": 1, "strike": {"type": "from_leg", "leg": "a", "points": -5}, "expiration": {"days": 0}},
              {"id": "c", "side": "sell", "right": "call", "quantity": 1, "strike": {"type": "delta", "delta": 0.2}, "expiration": {"days": 0}},
              {"id": "d", "side": "buy", "right": "call", "quantity": 1, "strike": {"type": "from_leg", "leg": "c", "points": 5}, "expiration": {"days": 0}}]
    cases = [
        (bt(exits={"time": {"clock": "11:30", "zone": "America/Phoenix"}}), "exits.time", "inside the session at more than one New York time"),
        (bt(legs=condor, exits={"profit_target": {"multiple": 2}, "stop_loss": {"multiple": 3}, "time": "15:55"}), "exits", "cannot both hold"),
        # V12: on end-of-day quotes, asked for by name ("auto" prices a plan with an exit on the underlying's move from the
        # recorded intraday trades, which can fill it)
        (bt(legs=[dict(CALL, expiration={"days": 30})], entry={"at": ["close"], "max_open": 40}, exits={"hold_to_expiration": True, "underlying_down": 2.0},
            prices="end_of_day"), "exits", "can only be closed at the close"),
    ]
    for plan, path, words in cases:
        from strata.plan import backtest as B, schema as S, validate as V
        node = S.Backtest.model_validate(plan)
        assert V.check(node) == [], [str(p) for p in V.check(node)]  # the static rules have nothing against it: only the compiler does
        assert [p.path for p in B.refusals(node)] == [path]
        checked = tk.call("check_plan", {"plan": plan})
        assert checked["valid"] is False and "reading" not in checked, checked
        said = [p for p in checked["problems"] if p["path"] == path and words in p["message"]]
        assert said, checked["problems"]
        ran = tk.call("run_backtest", {"plan": plan})
        assert ran["error"]["kind"] == "invalid_plan" and any(words in p["message"] for p in ran["error"]["problems"]), ran
        assert tk.call("list_research", {"kind": "result"}).get("items", []) == []
    assert tk.call("check_plan", {"plan": bt()})["valid"] is True  # and a plan the compiler takes is still accepted


def test_a_position_the_plan_language_cannot_hold_is_refused_and_nothing_is_run(tk):
    out = tk.call("run_backtest", {"plan": bt(legs=[dict(CALL, right="straddle")])})
    assert out["error"]["kind"] == "invalid_plan" and tk.call("list_research", {"kind": "result"}).get("items", []) == []


# ----------------------------------------------------------------------------- get_trades and get_trade
def test_the_trades_behind_a_backtest_can_be_listed_sorted_and_paged(tk):
    rid = tk.call("run_backtest", {"plan": bt()})["result_id"]
    out = tk.call("get_trades", {"result_id": rid})
    assert out["total"] == out["returned"] == len(DAYS) and "status" not in out
    assert [t["entry"][:10] for t in out["trades"]] == [d.isoformat() for d in DAYS]
    first = out["trades"][0]
    assert first["exit_reason"] == "time_exit" and first["pnl"] == pytest.approx(call_pnl(DAYS[0]))
    assert first["legs"] == [f"buy 1 {DAYS[0].isoformat()} 500 call @ {option_price(DAYS[0], IN, 500, 'C', DAYS[0])} -> {option_price(DAYS[0], OUT, 500, 'C', DAYS[0])}"]
    # the one session on which the underlying jumped is the one winner
    win = tk.call("get_trades", {"result_id": rid, "which": "winners"})
    assert win["total"] == 1 and win["trades"][0]["entry"][:10] == UP.isoformat() and win["trades"][0]["pnl"] == pytest.approx(call_pnl(UP))
    assert tk.call("get_trades", {"result_id": rid, "which": "losers"})["total"] == len(DAYS) - 1
    best = tk.call("get_trades", {"result_id": rid, "sort": "best", "limit": 2})
    assert best["trades"][0]["entry"][:10] == UP.isoformat() and best["returned"] == 2 and "offset 2" in best["more"]
    page = tk.call("get_trades", {"result_id": rid, "offset": 7, "limit": 5})
    assert page["returned"] == len(DAYS) - 7 and "more" not in page
    assert tk.call("get_trades", {"result_id": rid, "which": "lucky"})["error"]["kind"] == "invalid_arguments"


def test_one_trade_shows_its_legs_its_cash_and_why_it_ended(tk):
    rid = tk.call("run_backtest", {"plan": bt()})["result_id"]
    n = next(t["trade"] for t in tk.call("get_trades", {"result_id": rid})["trades"] if t["entry"][:10] == UP.isoformat())
    t = tk.call("get_trade", {"result_id": rid, "trade": n})["trade"]
    paid, got = option_price(UP, IN, 500, "C", UP), option_price(UP, OUT, 500, "C", UP)
    assert t["id"] == n and t["exit_reason"] == "time_exit" and t["units"] == 1
    assert t["entry_cash"] == pytest.approx(-paid * 100) and t["exit_cash"] == pytest.approx(got * 100) and t["pnl"] == pytest.approx((got - paid) * 100)
    assert t["max_loss"] == pytest.approx(paid * 100)  # a bought call can lose what was paid for it, and no more
    leg = t["legs"][0]
    assert (leg["side"], leg["right"], leg["strike"], leg["expiration"], leg["contracts"]) == ("buy", "call", 500.0, UP.isoformat(), 1)
    assert leg["entry_price"] == pytest.approx(paid) and leg["exit_price"] == pytest.approx(got) and leg["price_source"] == "trade_print"
    out = tk.call("get_trade", {"result_id": rid, "trade": 999})
    assert out["error"]["kind"] == "not_found" and f"1 to {len(DAYS)}" in out["error"]["message"]


def test_a_backtest_with_no_entry_moment_says_it_has_no_trades_and_that_nothing_was_run(tk):
    """V11, after the evaluation: a backtest no session of which met the entry conditions is not compiled, read back, run or
    audited. Its method says so (it said the engine configuration was read back and every trade checked), and a trade number
    asked of it is answered "it has no trades" (it said "numbered 1 to 0")."""
    never = {"type": "compare", "left": "prev_day_change_percent", "op": ">", "right": 40}
    out = tk.call("run_backtest", {"plan": bt(entry={"at": ["10:00"], "where": [never]})})
    rec = tk.results.load(out["result_id"])
    assert out["status"] == "empty" and rec["check"]["method"] == T._backtest().METHOD_EMPTY == out["check"]["method"], out
    assert [c["name"] for c in rec["check"]["checks"]][0] == "the two calculations of the entry moments agree" and rec["_raw"]["config"] is None
    missing = tk.call("get_trade", {"result_id": out["result_id"], "trade": 1})
    assert missing["error"] == {"kind": "not_found", "message": "This backtest has no trade number 1: it has no trades."}, missing


def test_a_butterfly_stays_a_butterfly_in_its_trades(tk):
    fly = [{"id": "lo", "side": "buy", "right": "call", "strike": {"type": "atm", "points": -5}, "expiration": {"days": 0}},
           {"id": "body", "side": "sell", "right": "call", "quantity": 2, "strike": {"type": "atm"}, "expiration": {"days": 0}},
           {"id": "hi", "side": "buy", "right": "call", "strike": {"type": "atm", "points": 5}, "expiration": {"days": 0}}]
    out = tk.call("run_backtest", {"plan": bt(legs=fly)})
    assert out["status"] == "confirmed", out.get("check")
    t = tk.call("get_trade", {"result_id": out["result_id"], "trade": 1})["trade"]
    assert sorted((l["side"], l["strike"], l["contracts"]) for l in t["legs"]) == [("buy", 495.0, 1), ("buy", 505.0, 1), ("sell", 500.0, 2)]
    # 495/500/505: paid 5.00 less nothing for the time value that cancels; the most it can lose is what was paid
    paid = (option_price(DAYS[0], IN, 495, "C", DAYS[0]) - 2 * option_price(DAYS[0], IN, 500, "C", DAYS[0]) + option_price(DAYS[0], IN, 505, "C", DAYS[0])) * 100
    assert t["entry_cash"] == pytest.approx(-paid) and t["max_loss"] == pytest.approx(paid)


def test_the_trades_of_a_study_are_its_sessions_and_a_result_that_does_not_exist_has_none(tk):
    sid = tk.call("run_study", {"plan": {"kind": "study", "symbol": "SPY", "measure": {"type": "count"}}})["result_id"]
    assert "get_rows" in tk.call("get_trades", {"result_id": sid})["error"]["message"]
    rid = tk.call("run_backtest", {"plan": bt()})["result_id"]
    assert "get_trades" in tk.call("get_rows", {"result_id": rid})["error"]["message"]
    assert tk.call("get_trades", {"result_id": "r0000000000000000"})["error"]["kind"] == "not_found"


# ----------------------------------------------------------------------------- compare_results
def test_two_backtests_side_by_side_name_every_part_in_which_their_plans_differ(tk):
    a = tk.call("run_backtest", {"plan": bt()})
    b = tk.call("run_backtest", {"plan": bt(exits={"time": "12:00"})})
    assert a["status"] == b["status"] == "confirmed" and a["result_id"] != b["result_id"]
    out = tk.call("compare_results", {"result_ids": [a["result_id"], b["result_id"]]})
    assert out["kind"] == "backtest" and [r["result_id"] for r in out["results"]] == [a["result_id"], b["result_id"]]
    assert [d["part"] for d in out["plans_differ_in"]] == ["exits.time"]
    assert "15:55" in out["plans_differ_in"][0]["in_each"][0] and "12:00" in out["plans_differ_in"][0]["in_each"][1]
    assert out["figures"]["trades"] == [len(DAYS), len(DAYS)]
    assert out["figures"]["net_pnl"] == [pytest.approx(a["figures"]["net_pnl"]), pytest.approx(b["figures"]["net_pnl"])]
    # sold at 12:00 the call has kept more of its time value, and the jump of 11:30 is already in its price
    at_noon = sum(round((option_price(d, 720, 500, "C", d) - option_price(d, IN, 500, "C", d)) * 100, 2) for d in DAYS)
    assert out["figures"]["net_pnl"][1] == pytest.approx(at_noon) and len(out["periods_tested"]) == 2
    assert "difference" not in out  # each backtest's own figures side by side: no significance of the difference is claimed


def test_a_study_and_a_backtest_are_not_compared_figure_by_figure(tk):
    sid = tk.call("run_study", {"plan": {"kind": "study", "symbol": "SPY", "measure": {"type": "count"}}})["result_id"]
    rid = tk.call("run_backtest", {"plan": bt()})["result_id"]
    out = tk.call("compare_results", {"result_ids": [sid, rid]})
    assert out["error"]["kind"] == "invalid_arguments" and "same kind" in out["error"]["message"]


# ----------------------------------------------------------------------------- the entry days of a backtest as a condition
def test_the_entry_days_of_a_backtest_can_be_the_condition_of_a_study(tk):
    rid = tk.call("run_backtest", {"plan": bt()})["result_id"]
    study = {"kind": "study", "symbol": "SPY", "where": [{"type": "dates", "from_result": rid, "which": "winners"}], "measure": {"type": "count"}}
    chk = tk.call("check_plan", {"plan": study})
    assert chk["valid"] is True and UP.isoformat() in str(chk["parts"]) and "winning trades" in chk["reading"]
    out = tk.call("run_study", {"plan": study})
    assert out["status"] == "confirmed" and out["selected"] == 1
    assert out["conditions"][0]["text"] == f"the session is dated {UP.isoformat()} (the entry days of the winning trades of result {rid})"
    rows = tk.call("get_rows", {"result_id": out["result_id"]})
    assert [r["date"] for r in rows["rows"]] == [UP.isoformat()]
    losers = tk.call("run_study", {"plan": dict(study, where=[{"type": "dates", "from_result": rid, "which": "losers"}])})
    assert losers["selected"] == len(DAYS) - 1
    bad = tk.call("check_plan", {"plan": dict(study, where=[{"type": "dates", "from_result": rid, "which": "hits"}])})
    assert bad.get("valid") is not True and "winners" in str(bad)


# ----------------------------------------------------------------------------- a withheld backtest
def test_the_trades_of_a_withheld_backtest_are_never_handed_over_as_a_result(tk, monkeypatch):
    from strata.plan import audit as A
    real = A.audit

    def failing(plan, trades, moments, store=None, prices="intraday"):
        out = real(plan, trades, moments, store, prices=prices)
        out["ok"] = False
        out["checks"][0] = dict(out["checks"][0], ok=False, failed=1, examples=["made to fail by the test"])
        return out
    monkeypatch.setattr(A, "audit", failing)
    out = tk.call("run_backtest", {"plan": bt()})
    assert out["status"] == "withheld" and "figures" not in out and "withheld" in out["next"]
    # V11, after the evaluation: the failed check by its name and its words at the top; its examples only under `unconfirmed`
    said = out["check"]["failed"][0]
    assert set(said) == {"name", "in_words"} and said["name"] == out["unconfirmed"]["checks"][0]["name"] and said["in_words"].startswith("1 failed (")
    assert out["unconfirmed"]["checks"][0]["examples"] == ["made to fail by the test"]
    rid = out["result_id"]
    # V11, after the evaluation: the trades, their total and every other value under `unconfirmed`; at the top only what holds no value
    trades = tk.call("get_trades", {"result_id": rid})
    assert trades["status"] == "withheld" and "Do not report" in trades["warning"] and trades["unconfirmed"]["total"] == len(DAYS)
    assert list(trades) == ["result_id", "status", "warning", "which", "sort", "offset", "limit", "unconfirmed"]
    assert list(trades["unconfirmed"])[0] == "what_this_is" and trades["unconfirmed"]["what_this_is"] == T.UNCONFIRMED
    assert len(trades["unconfirmed"]["trades"]) == len(DAYS) and "total" not in trades and "trades" not in trades
    one = tk.call("get_trade", {"result_id": rid, "trade": 1})
    assert one["status"] == "withheld" and "Do not report" in one["warning"]
    assert list(one) == ["result_id", "status", "warning", "trade_number", "unconfirmed"] and one["trade_number"] == 1
    assert list(one["unconfirmed"]) == ["what_this_is", "trade"] and one["unconfirmed"]["trade"]["id"] == 1
    # V11, after the evaluation: a trade number it does not have is answered in the same shape as one it has, the trade null
    # under `unconfirmed`: an error for a missing number told a client that tries numbers its withheld count of trades
    for n in (len(DAYS), len(DAYS) + 1, 9999):
        got = tk.call("get_trade", {"result_id": rid, "trade": n})
        assert list(got) == list(one) and {k: v for k, v in got.items() if k not in ("trade_number", "unconfirmed")} == \
            {k: v for k, v in one.items() if k not in ("trade_number", "unconfirmed")} and got["trade_number"] == n, got
        assert list(got["unconfirmed"]) == ["what_this_is", "trade"] and (got["unconfirmed"]["trade"] is None) == (n > len(DAYS))
        # the model inside the application is given the same reply for every number, but the number it asked
        assert TA.for_the_model({**got, "trade_number": 1}) == TA.for_the_model(one)
    assert one["warning"] == T.TRADES_WITHHELD and not any(ch.isdigit() for ch in T.TRADES_WITHHELD)
    # nor does a page of trades past the end, whatever is asked: the top level is what was asked, the same as on the first page
    for which in ("all", "winners", "losers"):
        first, past = (tk.call("get_trades", {"result_id": rid, "which": which, "offset": o, "limit": 3}) for o in (0, 5000))
        assert list(past) == list(first) and {k: v for k, v in past.items() if k not in ("offset", "unconfirmed")} == \
            {k: v for k, v in first.items() if k not in ("offset", "unconfirmed")} and past["offset"] == 5000
    assert tk.call("chart_data", {"result_id": rid})["error"]["kind"] == "unconfirmed"
    ok = tk.call("run_backtest", {"plan": bt(exits={"time": "12:00"})})  # still failing: nothing reliable to compare
    assert tk.call("compare_results", {"result_ids": [rid, ok["result_id"]]})["error"]["kind"] == "unconfirmed"
    study = {"kind": "study", "symbol": "SPY", "where": [{"type": "dates", "from_result": rid}], "measure": {"type": "count"}}
    assert "withheld" in str(tk.call("check_plan", {"plan": study}))
