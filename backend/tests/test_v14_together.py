"""V14: studies held against each other on the days all of them counted (strata.plan.together), counted by hand."""
from __future__ import annotations

import copy
import json

import pytest

from strata.plan import together as TG
from tests.test_v12_lib_api import api  # noqa: F401
from tests.test_v12_library import save, study_record
from tests.test_v13_fix4_assistant_r1 import DAYS, UP, _study, kit  # noqa: F401

D = [f"2024-03-{d:02d}" for d in range(1, 29)]


def rec(rid: str, right: list[str], wrong: list[str], symbol: str = "SPY", base: tuple[list[str], list[str]] | None = None, name: str = "Follow the opening candle") -> dict:
    """A stored study; `base`: the days a simpler rule on the same days was right and wrong on."""
    r = {**study_record(rid, hits=right, misses=wrong), "symbol": symbol}
    r["plan"] = {**r["plan"], "symbol": symbol}
    if base:
        part = lambda label, hits, misses: {"label": label, "measure": {"type": "frequency", "k": len(hits), "n": len(hits) + len(misses), "percent": 100 * len(hits) / (len(hits) + len(misses)), "hits": hits, "misses": misses}}  # noqa: E731
        r["_raw"]["first"]["groups"] = [part(name, right, wrong), part("Always guess up", *base)]
    return r


def test_only_the_days_both_counted_are_held_against_each_other():
    # days 0..9: SPY counts 0..7, QQQ 2..9; both have 2..7. SPY right on 0,1,2,3,4; QQQ on 3,4,5,8
    spy = rec("a" * 12, D[0:5], D[5:8], "SPY", (D[0:2] + D[6:8], D[2:6]))
    qqq = rec("b" * 12, [D[3], D[4], D[5], D[8]], [D[2], D[6], D[7], D[9]], "QQQ", (D[2:4], D[4:10]))
    v = TG.view([spy, qqq])
    a, b = v["items"]
    assert (a["who"], b["who"]) == ("SPY", "QQQ") and v["common"] == {"days": 6, "first": D[2], "last": D[7]}
    assert (a["counts"][0]["own"]["k"], a["counts"][0]["own"]["n"]) == (5, 8) and (a["counts"][0]["common"]["k"], a["counts"][0]["common"]["n"]) == (3, 6)
    assert (b["counts"][0]["own"]["k"], b["counts"][0]["own"]["n"]) == (4, 8) and (b["counts"][0]["common"]["k"], b["counts"][0]["common"]["n"]) == (3, 6)
    assert (a["counts"][1]["common"]["k"], b["counts"][1]["common"]["k"]) == (2, 2) and (a["only_here"], b["only_here"]) == (2, 2)
    # 2: SPY alone; 3 and 4: both; 5: QQQ alone; 6 and 7: neither
    assert v["pair"] == {"both": 2, "neither": 2, "only_first": 1, "only_second": 1, "p_value": 1.0, "left_out": None}
    assert v["rows"] == [[D[7], 0, 0], [D[6], 0, 0], [D[5], 0, 1], [D[4], 1, 1], [D[3], 1, 1], [D[2], 1, 0]]
    assert v["conclusion"] == {
        "lead": "On the 6 days both counted, \u201cFollow the opening candle\u201d was right on 3 for SPY (50.0%) and on 3 for QQQ (50.0%).",
        "second": "\u201cAlways guess up\u201d was right there on 2 for SPY (33.3%) and on 2 for QQQ (33.3%).",
        "why": "They parted on 2 days: SPY alone was right on 1, QQQ alone on 1. A split that even is what chance alone would give, so neither is shown to be better."}


def test_a_split_that_chance_rarely_makes_is_said_so_with_the_exact_sign_test():
    v = TG.view([rec("a" * 12, D[0:12], D[12:20], "SPY"), rec("b" * 12, D[0:1] + D[12:13], D[1:12] + D[13:20], "QQQ")])
    assert (v["pair"]["only_first"], v["pair"]["only_second"]) == (11, 1)
    assert v["pair"]["p_value"] == pytest.approx(2 * (1 + 12) / 2 ** 12)              # 0 or 1 of 12 heads, either side
    assert v["conclusion"]["lead"] == "On the 20 days both counted, it happened on 12 for SPY (60.0%) and on 2 for QQQ (10.0%)."
    assert v["conclusion"]["second"] is None
    assert v["conclusion"]["why"] == "They parted on 12 days: SPY alone had it on 11, QQQ alone on 1. Chance alone would rarely split them that unevenly. It is still one past period."


def test_two_rules_on_one_symbol_go_by_their_letters_and_three_studies_have_no_pair():
    base = (D[0:4], D[4:8])
    a, b = rec("a" * 12, D[0:4], D[4:8], base=base), rec("b" * 12, D[4:8], D[0:4], base=base, name="Bet against the candle")
    v = TG.view([a, b])
    assert [i["who"] for i in v["items"]] == ["A", "B"]
    assert v["conclusion"]["lead"] == ("On the 8 days both counted, A (\u201cFollow the opening candle\u201d) was right on 4 (50.0%) and "
                                       "B (\u201cBet against the candle\u201d) was right on 4 (50.0%).")
    three = TG.view([a, b, rec("c" * 12, D[0:2], D[2:6])])
    assert three["pair"] is None and three["conclusion"]["why"] is None and three["common"]["days"] == 6 and three["conclusion"]["lead"].startswith("On the 6 days all of them counted, ")
    # one of the two has no rule with a name: on its days it happened, nobody was right (V14 said "was right" of both)
    plain = TG.view([a, rec("e" * 12, D[1:6], D[6:8] + D[0:1])])["conclusion"]
    assert "was right on 4 (50.0%) and B (" in plain["lead"] and plain["lead"].endswith(") happened on 5 (62.5%).")
    assert plain["why"].startswith("They parted on 3 days: A alone said yes on 1, B alone on 2.")
    same = TG.view([a, rec("d" * 12, D[0:4], D[4:8], base=base)])
    assert same["conclusion"]["why"] == "Day by day, the two came out the same."


def test_a_question_beside_itself_with_a_condition_added_is_told_by_the_days_the_condition_left_out():
    """On the days both counted the two can only agree; V14's first version led with that and said nothing of what the condition does."""
    every = rec("a" * 12, D[0:12], D[12:24], base=(D[6:20], D[0:6] + D[20:24]))                 # right on 12 of 24; up on 14
    some = rec("b" * 12, D[4:10], D[12:14], base=(D[6:10] + D[12:14], D[4:6]))                  # kept 8 of them: right on 6; up on 6
    v = TG.view([every, some])
    left = v["pair"]["left_out"]
    assert (left["kept_by"], left["days"]) == (1, 16) and [(s["name"], s["k"], s["n"]) for s in left["shares"]] == [("Follow the opening candle", 6, 16), ("Always guess up", 8, 16)]
    from scipy.stats import fisher_exact
    assert left["p_value"] == pytest.approx(fisher_exact([[6, 2], [6, 10]])[1])                  # the kept against the left out, which share no day
    assert v["conclusion"] == {
        "lead": "\u201cFollow the opening candle\u201d was right on 6 of the 8 days B counted (75.0%) and on 12 of the 24 A counted (50.0%).",
        "second": "\u201cAlways guess up\u201d was right on 6 of the 8 days B counted (75.0%) and on 14 of the 24 A counted (58.3%).",
        "why": "B counted only some of A's days, and both came out the same on them. On the 16 days it left out, the rule was right on 6 (37.5%). "
               "Chance alone gives a gap like that about 19 times in 100, so it is not shown to matter which days are left out."}
    assert TG.view([some, every])["pair"]["left_out"]["kept_by"] == 0                            # whichever comes first
    bare = TG.view([rec("c" * 12, D[0:1], D[12:24]), rec("d" * 12, D[0:12], D[12:24])])["conclusion"]
    assert bare["lead"] == "It happened on 1 of the 13 days A counted (7.7%) and on 12 of the 24 B counted (50.0%)."
    assert bare["why"].endswith("On the 11 days it left out, it happened on 11 (100.0%). Chance alone would rarely give a gap that wide. It is still one past period.")
    part = TG.view([every, rec("e" * 12, D[4:9], D[9:10] + D[12:14])])                          # one common day came out another way: like for like again
    assert part["pair"]["left_out"] is None and part["conclusion"]["lead"].startswith("On the 8 days both counted, ")
    # another question of fewer days that happens to agree on all of them: a higher close than the day before, beside a close above the open
    other = rec("f" * 12, D[4:10], D[12:14], base=(D[6:10] + D[12:14], D[4:6]))
    other["plan"]["measure"] = {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "prev_close"}}
    two = TG.view([every, other])
    assert two["pair"]["left_out"] is None and two["conclusion"]["why"] == "Day by day, the two came out the same."
    assert two["conclusion"]["lead"].startswith("On the 8 days both counted, ")


def test_what_cannot_be_held_against_each_other_says_so():
    v = TG.view([rec("a" * 12, D[0:4], D[4:8]), rec("b" * 12, D[10:14], D[14:18])])
    assert v["conclusion"] == {"lead": "These two counted no day in common, so there is nothing to hold against each other.", "second": None, "why": None}
    assert v["rows"] == [] and v["items"][0]["counts"][0]["common"] == {"k": 0, "n": 0, "percent": None, "range": None}
    mean = rec("c" * 12, D[0:4], D[4:8])
    mean["_raw"]["first"]["measure"] = {"type": "statistics", "n": 8, "values": [[d, 1.0] for d in D[:8]]}
    with pytest.raises(ValueError, match="one of these measures something else"):
        TG.view([rec("a" * 12, D[0:4], D[4:8]), mean])
    bare = rec("d" * 12, D[0:4], D[4:8])                                              # a record that kept its counts and not its days
    del bare["_raw"]["first"]["measure"]["hits"]
    with pytest.raises(ValueError, match="does not hold the days it counted"):
        TG.view([rec("a" * 12, D[0:4], D[4:8]), bare])


def test_an_outcome_several_days_long_gets_no_chance_figure():
    long = [rec(x * 12, D[0:12], D[12:20]) for x in "ab"]
    long[1]["_raw"]["first"]["measure"].update(hits=D[1:2], misses=D[0:1] + D[2:20], k=1, n=20)
    for r in long:
        r["plan"] = copy.deepcopy(r["plan"])
        r["plan"]["measure"]["outcome"] = {"type": "compare", "left": {"type": "close", "day": 5}, "op": ">", "right": {"type": "close", "day": 0}}
    v = TG.view(long)
    assert v["pair"]["p_value"] is None and v["conclusion"]["why"] == "They parted on 11 days: A alone had it on 11, B alone on 0."


def test_the_range_of_an_outcome_several_days_long_is_the_one_its_own_page_gives():
    """Wilson's range takes days as independent draws; here each day's outcome reaches over the next four (found by review: 52.1 to 58.3 beside 49.8 to 60.6)."""
    from datetime import date, timedelta

    from strata.plan import schema as S
    from strata.plan.result import figures
    from strata.plan.stats import allow_for_overlap, horizon, wilson
    days = [d.isoformat() for d in (date(2023, 1, 2) + timedelta(i) for i in range(420)) if d.weekday() < 5]
    right, wrong = [d for i, d in enumerate(days) if i // 25 % 2 == 0 or i % 11 == 0], [d for i, d in enumerate(days) if not (i // 25 % 2 == 0 or i % 11 == 0)]
    r = rec("a" * 12, right, wrong)
    r["plan"] = {**copy.deepcopy(r["plan"]), "measure": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 5}, "op": ">", "right": {"type": "close", "day": 0}}}}
    span = horizon(r["plan"]["measure"])
    raw = r["_raw"]["first"]["measure"]
    own = allow_for_overlap(figures({**raw, "type": "frequency", "percent": 100 * len(right) / len(days)}, None), raw, span)["interval_95"]
    v = TG.view([r, {**r, "result_id": "b" * 12}])
    got = v["items"][0]["counts"][0]
    assert span == 5 and got["own"]["range"] == pytest.approx(own, abs=1e-3) and got["common"]["range"] == got["own"]["range"]
    assert got["own"]["range"][1] - got["own"]["range"][0] > 1.3 * (wilson(len(right), len(days))[1] - wilson(len(right), len(days))[0])
    few = rec("c" * 12, days[:6], days[6:12])                                                    # too few weeks for a range: none, not a narrow one
    few["plan"] = r["plan"]
    assert TG.view([few, {**few, "result_id": "d" * 12}])["items"][0]["counts"][0]["own"]["range"] is None


def test_the_comparison_page_takes_two_studies_and_refuses_a_study_beside_a_backtest(api):  # noqa: F811
    from strata.plan import library as L
    root = L.results_dir()
    save(root, rec("bbbbbbbbbbb2", ["2023-01-03", "2024-01-04"], ["2023-01-04", "2024-01-08"], "QQQ"))
    v = api.get("/api/lib/compare", params={"ids": "bbbbbbbbbbb1,bbbbbbbbbbb2"}).json()
    assert v["kind"] == "study" and v["common"]["days"] == 3 and [i["counts"][0]["common"]["k"] for i in v["items"]] == [2, 2]
    assert v["items"][0]["question"] == "How often does SPY close above its open?" and "stale" in v["items"][0]
    r = api.get("/api/lib/compare", params={"ids": "aaaaaaaaaaa1,bbbbbbbbbbb1"})
    assert r.status_code == 422 and r.json()["detail"] == "A backtest and a study cannot be held against each other: one counts dollars, the other days."
    future = {**rec("bbbbbbbbbbb3", D[0:4], D[4:8]), "asset_class": "future"}
    save(root, future)
    save(root, {**future, "result_id": "bbbbbbbbbbb4"})
    r = api.get("/api/lib/compare", params={"ids": "bbbbbbbbbbb3,bbbbbbbbbbb4"})
    assert r.status_code == 422 and "open each one by itself" in r.json()["detail"]


def test_the_assistant_is_given_the_same_figures_and_the_page_that_shows_them(kit):  # noqa: F811
    a, b = _study(kit, 0, 39), _study(kit, 20, 59)
    out = kit.call("compare_results", {"result_ids": [a, b]})
    days = out["on_common_days"]
    assert out["page"] == f"/compare?ids={a},{b}" and (days["days"], days["first"], days["last"]) == (20, DAYS[20].isoformat(), DAYS[39].isoformat())
    up = sum(i % 3 != 0 for i in range(20, 40))                                       # two days in three close higher
    assert [r["shares"][0]["k"] for r in days["results"]] == [up, up] and [r["days_only_here"] for r in days["results"]] == [20, 20]
    assert days["right_and_wrong"]["only_first"] == days["right_and_wrong"]["only_second"] == 0 and days["words"].startswith("On the 20 days both counted, ")
    mean = kit.call("run_study", {"plan": {"kind": "study", "symbol": "SPY", "measure": {"type": "statistics", "value": {"type": "change_percent", "from": "open", "to": "close"}}}})
    path = kit.results.root / f"{a}.json"                                             # one that kept its counts and not its days: the rest of the answer stands
    rec = json.loads(path.read_text())
    del rec["_raw"]["first"]["measure"]["hits"]
    path.write_text(json.dumps(rec))
    less = kit.call("compare_results", {"result_ids": [a, b]})
    assert less["on_common_days"] is None and "does not hold the days it counted" in less["note_on_common_days"] and less["page"] is None and less["figures"], less
    if "result_id" in mean:                                                           # a study that counts no share: as before, each one's own page
        none = kit.call("compare_results", {"result_ids": [a, mean["result_id"]]})
        assert "on_common_days" not in none and none["page"] is None
