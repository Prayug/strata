"""V14: what came out differently between two stored results of one plan (strata.plan.drift), on hand-made records."""
from __future__ import annotations

import copy

from strata.plan import drift as D
from tests.test_v12_library import DAYS, backtest_record, study_record, three_trades, trade, withheld_backtest, withheld_study


def _futures(rows: list[dict], figures: dict | None = None, measure: str = "first_passage") -> dict:
    return {"kind": "study", "asset_class": "future", "status": "confirmed", "plan": {"measure": {"type": measure}}, "_rows": rows, "figures": figures or {}, "check": {"agree": True}}


def _row(day: str, outcome: str, **more) -> dict:
    return {"time": f"{day}T14:30:00Z", "trade_date": day, "side": "long", "entry": 100.0, "outcome": outcome, **more}


def test_the_same_trades_are_said_to_be_the_same():
    d = D.between(backtest_record("a" * 12), backtest_record("b" * 12))
    assert d["words"] == "All 3 trades came out the same, to the cent." and d["rows"] == [] and d["money"] is None
    assert D.between(study_record("a" * 12), study_record("b" * 12))["words"] == "All 7 days came out the same."


def test_every_trade_that_differs_is_named_and_the_money_adds_up():
    then, now = three_trades(), three_trades()[:2]
    now[1]["pnl"] = then[1]["pnl"] - 12.5                    # one came out otherwise
    now.append(trade(3, "2024-02-06", "C", 495.0, 1.00, 1.50, 494.0) if "2024-02-06" in DAYS else {**copy.deepcopy(then[0]), "id": 3, "entry_date": "2024-02-06", "signal_ts": then[0]["signal_ts"] + 5 * 86400})
    d = D.between(backtest_record("a" * 12, trades=then), backtest_record("b" * 12, trades=now))
    assert (d["same"], d["gone"], d["new"], d["changed"]) == (1, 1, 1, 1)
    assert d["words"] == "1 trade is not there any more (5 Feb 2024), 1 is new (6 Feb 2024) and 1 came out differently (2 Feb 2024); the other 1 is the same."
    m = d["money"]
    assert m["explained"] is True and round(m["now"] - m["then"], 2) == round(m["gone"] + m["new"] + m["changed"], 2)
    assert m["changed"] == -12.5 and {r["date"] for r in d["rows"]} == {"2024-02-02", "2024-02-05", "2024-02-06"}
    # the largest difference comes first, and each row leads to the trade it speaks of in either result
    assert [abs(r["by"]) for r in d["rows"]] == sorted((abs(r["by"]) for r in d["rows"]), reverse=True)
    gone = next(r for r in d["rows"] if r["now"] is None)
    assert gone["then_n"] == 3 and gone["now_n"] is None


def test_a_total_the_trades_do_not_explain_is_not_said_to_be_explained():
    now = backtest_record("b" * 12, trades=three_trades()[:2])
    now["figures"]["net_pnl"] += 50.0
    assert D.between(backtest_record("a" * 12), now)["money"]["explained"] is False


def test_a_fill_that_moved_by_a_minute_is_the_same_trade():
    now = three_trades()
    now[0]["entry_ts"] += 60
    now[0]["pnl"] += 4.0
    d = D.between(backtest_record("a" * 12), backtest_record("b" * 12, trades=now))
    assert (d["gone"], d["new"], d["changed"]) == (0, 0, 1) and d["rows"][0]["by"] == 4.0


def test_trades_of_later_days_only():
    then = three_trades()[:2]
    d = D.between(backtest_record("a" * 12, trades=then), backtest_record("b" * 12))
    assert d["words"] == "1 later trade is new, 5 Feb 2024; the 2 trades before it came out the same."
    empty = backtest_record("c" * 12, trades=[], status="empty")
    empty["figures"] = {}
    assert D.between(empty, copy.deepcopy(empty))["words"] == "Neither made a trade."
    assert D.between(empty, backtest_record("b" * 12))["words"].startswith("3 later trades are new")


def test_the_days_of_a_study():
    then = study_record("a" * 12, hits=["2023-01-03", "2023-01-04"], misses=["2023-01-05"])
    now = study_record("b" * 12, hits=["2023-01-03", "2023-01-06"], misses=["2023-01-04", "2023-01-05"])
    d = D.between(then, now)
    assert d["words"] == "1 day is new (6 Jan 2023) and 1 came out differently (4 Jan 2023); the other 2 are the same."
    assert [(r["date"], r["was"], r["now"]) for r in d["rows"]] == [("2023-01-04", "it did", "it did not"), ("2023-01-06", None, "it did")]
    many = D.between(study_record("a" * 12, hits=[], misses=["2022-01-03"]), study_record("b" * 12))
    assert "are new; " not in many["words"] and many["new"] == 7, many["words"]


def test_a_futures_study_is_compared_by_what_both_say():
    a = _futures([_row("2026-10-01", "target"), _row("2026-10-02", "stop")])
    b = _futures([_row("2026-10-01", "target", first_bar="09:30"), _row("2026-10-02", "stop", first_bar="09:30")])
    assert D.between(a, b)["words"] == "All 2 entries came out the same.", "a column a later version writes is not another outcome"
    c = _futures([_row("2026-10-01", "target"), _row("2026-10-02", "both")])
    d = D.between(a, c)
    assert d["words"] == "1 entry came out differently (2 Oct 2026); the other 1 is the same." and (d["rows"][0]["was"], d["rows"][0]["now"]) == ("stop first", "both in one bar")
    # the same outcome, reached another way: the column that differs is named
    e = _futures([_row("2026-10-01", "target", minutes=4.0), _row("2026-10-02", "stop")])
    f = _futures([_row("2026-10-01", "target", minutes=9.0), _row("2026-10-02", "stop")])
    assert (D.between(e, f)["rows"][0]["was"], D.between(e, f)["rows"][0]["now"]) == ("minutes 4.0", "minutes 9.0")
    assert D.between(_futures([_row("2026-10-01", "x")], measure="sessions"), _futures([_row("2026-10-01", "x")], measure="sessions"))["words"] == "The one session came out the same."


def test_a_withheld_result_shows_no_days():
    assert D.between(withheld_backtest("a" * 12), backtest_record("b" * 12)) is None
    assert D.between(study_record("a" * 12), withheld_study("b" * 12)) is None
    assert D.between(study_record("a" * 12), backtest_record("b" * 12)) is None


def test_an_answer_in_a_few_figures():
    assert D.figure(backtest_record("a" * 12)) == "−$1.50 on 3 trades"
    assert D.figure(study_record("a" * 12)) == "5 of 7 days (71.4%)"
    assert D.figure(withheld_study("a" * 12)) == D.figure(withheld_backtest("a" * 12)) == "withheld"
    empty = backtest_record("c" * 12, trades=[], status="empty")
    assert D.figure({**empty, "figures": {}}) == "no trade"
    side = {"entries": 66, "target_first": 17, "stop_first": 45, "both_in_one_bar": 4, "neither": 0}
    assert D.figure(_futures([], {"long": side})) == "target first 17, stop first 45, both in one bar 4, of 66"
    assert D.figure(_futures([], {"long": side, "short": side})).startswith("long: target first 17") and D.figure(_futures([], {"dates": 5}, "opening_range")) == ""
    race = study_record("a" * 12)
    race["figures"]["measure"] = {"type": "race", "n": 10, "a_first": 3, "b_first": 5, "same_minute": 1, "neither": 1}
    assert D.figure(race) == "first 3, second 5, both in one minute 1, neither 1"
