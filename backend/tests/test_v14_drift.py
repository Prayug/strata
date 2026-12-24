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
    # that a loss became a profit changes how it reads, so it is said first
    assert d["words"] == ("Before, it lost $1.50; now it made $227.30. 1 trade is not there any more (5 Feb 2024), 1 is new (6 Feb 2024) and 1 came out differently (2 Feb 2024); "
                          "the other 1 is the same.")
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
    assert d["words"] == "Before, it made $89.20; now it lost $1.50. 1 later trade is new, 5 Feb 2024; the 2 trades before it came out the same."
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


# ------------------------------------------------------------------------------------------------ third round: what else can be another
def _grouped(rid: str, up: list[str], down: list[str], hits: list[str], **kw) -> dict:
    rec = study_record(rid, hits=hits, misses=[d for d in sorted([*up, *down]) if d not in hits], **kw)
    rec["_raw"]["first"]["groups"] = [{"label": "after an up day", "selected": up, "measure": {}}, {"label": "after a down day", "selected": down, "measure": {}}]
    return rec


def test_a_day_that_moved_into_another_group_is_not_the_same():
    """Every day came out as before, and yet the two shares are others: the day is named with both of its groups."""
    a = _grouped("a" * 12, ["2023-01-03", "2023-01-04"], ["2023-01-05"], ["2023-01-03"])
    b = _grouped("b" * 12, ["2023-01-03"], ["2023-01-04", "2023-01-05"], ["2023-01-03"])
    d = D.between(a, b)
    assert d["apart"] == ["groups"] and d["words"] == "1 day now falls in another group (4 Jan 2023); the other 2 are the same."
    assert [(r["date"], r["was"], r["now"]) for r in d["rows"]] == [("2023-01-04", "after an up day", "after a down day")]
    split = copy.deepcopy(a), copy.deepcopy(b)
    for r in split:
        r["_raw"]["first"]["split"] = [{"group": g["label"], "dates": g["selected"]} for g in r["_raw"]["first"].pop("groups")]
    assert D.between(*split)["words"] == d["words"]


def test_another_likely_range_is_said_and_one_that_takes_in_zero_first():
    a, b = backtest_record("a" * 12), backtest_record("b" * 12)
    a["figures"]["average_pnl_interval_95"], b["figures"]["average_pnl_interval_95"] = [-250.0, -90.0], [-262.5, -80.0]
    d = D.between(a, b)
    assert d["apart"] == ["ranges"] and d["rows"] == []
    assert d["words"] == "Its likely range is worked out otherwise now: −$262.50 to −$80.00, before −$250.00 to −$90.00. Its 3 trades are the same, to the cent."
    b["figures"]["average_pnl_interval_95"] = [-262.5, 5.0]
    d = D.between(a, b)
    assert d["apart"] == ["conclusion", "ranges"]
    assert d["words"] == ("The likely range of the average trade takes in zero now (−$262.50 to $5.00; before −$250.00 to −$90.00): it is no longer more than luck can give. "
                          "Its 3 trades are the same, to the cent.")
    del b["figures"]["average_pnl_interval_95"]
    assert D.between(a, b)["words"].startswith("Its likely range is no longer given.")
    assert D.between(b, a)["words"] == "All 3 trades came out the same, to the cent.", "of three trades nothing is said about chance, with a range or without one"


def test_a_sentence_about_chance_that_is_new_is_said():
    trades = [{**copy.deepcopy(t), "id": k + 1, "pnl": p} for k, (t, p) in enumerate(zip(three_trades() * 14, [-60.0, 20.0, -40.0] * 14))]
    a, b = backtest_record("a" * 12, trades), backtest_record("b" * 12, copy.deepcopy(trades))
    a["figures"]["average_pnl_interval_95"], b["figures"]["average_pnl_interval_95"] = [-40.0, -12.0], None
    d = D.between(b, a)
    assert d["words"] == "It now says as well: “The average trade lost $26.67, further below zero than chance usually gives.” Its 42 trades are the same, to the cent."


def test_a_gap_that_chance_would_give_now_is_said_first():
    a, b = study_record("a" * 12), study_record("b" * 12)
    for r, p in ((a, 0.03), (b, 0.12)):
        r["figures"]["measure"]["against_other_sessions"] = {"other_k": 40, "other_n": 90, "other_percent": 44.4, "difference_points": 27.0, "p_value": p}
    d = D.between(a, b)
    assert d["apart"][0] == "conclusion" and d["words"].startswith("The gap to the other days is no longer more than chance usually gives: chance alone would give it about 12 times in 100, before about 3 times in 100.")


def _race(rid: str, first: list[str], second: list[str]) -> dict:
    rec = study_record(rid)
    rec["plan"]["measure"] = {"type": "race"}
    rec["figures"] = {"measure": {"type": "race", "n": len(first) + len(second), "a_first": len(first), "b_first": len(second), "same_minute": 0, "neither": 0}}
    rec["_raw"]["first"] = {"selected": sorted([*first, *second]), "measure": {"type": "race", "dates": {"a_first": first, "b_first": second, "same_minute": [], "neither": []}}}
    return rec


def test_studies_without_a_list_of_hits_are_compared_too():
    one = _race("a" * 12, ["2023-01-03", "2023-01-04"], ["2023-01-05"])
    assert D.between(one, copy.deepcopy(one))["words"] == "All 3 days came out the same."
    other = D.between(one, _race("b" * 12, ["2023-01-03"], ["2023-01-04", "2023-01-05"]))
    assert other["words"] == "1 day came out differently (4 Jan 2023); the other 2 are the same." and (other["rows"][0]["was"], other["rows"][0]["now"]) == ("the first came first", "the second came first")
    # the course over the day keeps no outcome of a day: the days that were counted, and its figures
    path = study_record("a" * 12)
    path["figures"], path["_raw"]["first"] = {"measure": {"type": "path", "n": 2, "steps": [{"label": "09:30", "mean": 0.1}]}}, {"selected": ["2023-01-03", "2023-01-04"], "measure": {"type": "path"}}
    assert D.between(path, copy.deepcopy(path))["words"] == "All 2 days came out the same."
    now = copy.deepcopy(path)
    now["figures"]["measure"]["steps"][0]["mean"] = 0.2
    assert D.between(path, now)["words"] == "The course over the day is not the same. Its 2 days are the same." and D.between(path, now)["apart"] == ["figures"]
    # and one that keeps no day at all is compared by its figures
    bare, more = _futures([], {"dates": 5, "both_percent": 20.0}, "opening_range"), _futures([], {"dates": 5, "both_percent": 20.0, "added": 1}, "opening_range")
    assert D.between(bare, more)["words"] == "Every figure came out the same."
    assert D.between(bare, _futures([], {"dates": 5, "both_percent": 40.0}, "opening_range"))["words"] == "The share is not the same."


def test_a_day_with_several_rows_says_which_one_it_was():
    def rows(*moves):
        return [{"time": "2026-11-25T14:30:00Z", "trade_date": "2026-11-25", "move": float(m), "reached": True, "minutes": 1.0} for m in moves]
    d = D.between(_futures(rows(20, 50, 100), measure="time_to_move"), _futures(rows(20), measure="time_to_move"))
    assert d["words"].startswith("2 moves are not there any more (25 Nov 2026)") and [r["what"] for r in d["rows"]] == ["50 points", "100 points"]
    a = [_row("2026-10-01", "target"), _row("2026-10-01", "stop", side="short"), _row("2026-10-02", "stop")]
    b = [a[0], {**a[1], "outcome": "target"}, {**a[2], "outcome": "both"}]
    assert [r["what"] for r in D.between(_futures(a), _futures(b))["rows"]] == ["short", None], "the only one of its day needs no name"


def test_a_likely_range_that_was_worked_out_otherwise_says_what_it_is_of():
    """A session study opened with New York's 376 points and quoted Asia's range beside it, unnamed (V14): the one the page opens with comes first, and each has its name."""
    was, is_ = {"intervals.mean_range_points:asia": (102.3, 124.6), "intervals.mean_range_points:ny_morning": (343.4, 403.3)}, {"intervals.mean_range_points:asia": (102.4, 131.0), "intervals.mean_range_points:ny_morning": (338.7, 411.6)}
    rec = {"kind": "study", "asset_class": "future"}
    lead = "NQ moves most in the New York morning: 376 points from high to low on an average day, against 116 in Asia."
    assert D._others(rec, rec, ({}, was), ({}, is_), lead)[1] == ("Its likely ranges are worked out otherwise now: the average range of the New York morning 338.7 to 411.6 points, before 343.4 to 403.3 points.")
    # the figure the page opens with had no range before: another one is named, so nobody takes it for that of the 78.9%
    was, is_ = {"intervals.broken_percent": (59.2, 72.3)}, {"intervals.broken_percent": (58.0, 75.0), "intervals.continuation_percent": (68.1, 87.5)}
    assert D._others(rec, rec, ({}, was), ({}, is_), "After a break it went 5 points further before it turned back 60 times in 76 (78.9%).")[1] == \
        "Its likely range is worked out otherwise now: the share of days it broke 58.0% to 75.0%, before 59.2% to 72.3%."
