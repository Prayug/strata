"""V14, second review, the Library: a figure is found as it is shown, a second line says only what the name does not, and the price of a position that
holds shares is a price a share. Hand-made records only."""
import copy
import json

import pytest

from strata.plan import library as L
from tests.test_v12_library import backtest_record, save, study_record


@pytest.fixture
def lib(tmp_path, monkeypatch):
    from strata.config import get_settings, override_settings
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    for memo in (L._facts_of_file, L._subs):
        memo.clear()
    monkeypatch.setattr(L, "stale_of", lambda rid, rec=None: None)
    monkeypatch.setattr(L, "_db_entries", lambda: [])
    monkeypatch.setattr(L, "_practice_entries", lambda: [])
    yield L.results_dir()
    override_settings(data_dir=old)


def ids(q):
    return [e["ref"].split(":")[1] for e in L.entries(q)["entries"]]


def test_a_figure_is_found_the_way_it_is_shown_and_the_way_it_is_typed(lib, monkeypatch):
    a, b = backtest_record("aaaaaaaaaaaa"), backtest_record("bbbbbbbbbbbb", created="2026-12-07T21:00:00+00:00")
    a["headline"], b["headline"] = "SPY: 474 trades, net loss of $13,974.92 after $4,776.92 of costs.", "SPY: 12 trades, net -$1,397.40."
    save(lib, a), save(lib, b)
    shown = {"aaaaaaaaaaaa": "It lost $13,975 after costs on 474 trades.", "bbbbbbbbbbbb": "It lost $1,397 after costs on 12 trades."}
    monkeypatch.setattr(L, "_figure_of", shown.get)
    a["figures"]["net_pnl"] = -13974.92
    assert L._net_of(a) == "\u2212$13,974.92 \u2212$13,975" and L._net_of(study_record("cccccccccccc")) == ""
    save(lib, a)
    for q in ("13,975", "$13,975", "13975", "lost $13,975", "13,974.92", "$4,776.92", "-$13,975", "\u2212$13,974.92", "$13,975.00"):
        assert ids(q) == ["aaaaaaaaaaaa"], q
    assert ids("-$1,397.40") == ids("−1,397.40") == ["bbbbbbbbbbbb"]
    assert ids("999,999") == []


def test_words_that_do_not_stand_together_are_looked_for_one_by_one(lib, monkeypatch):
    save(lib, backtest_record("aaaaaaaaaaaa", question="Follow the first candle on SPY")), save(lib, study_record("cccccccccccc"))
    assert ids("candle first follow") == ["aaaaaaaaaaaa"]                       # apart
    assert ids("the first candle") == ["aaaaaaaaaaaa"]                          # together
    assert ids("candle nonsense") == []
    save(lib, backtest_record("bbbbbbbbbbbb", question="The first candle to follow", created="2026-12-09T10:00:00+00:00"))
    assert ids("follow the first candle") == ["aaaaaaaaaaaa", "bbbbbbbbbbbb"]   # one exact hit no longer hides the others; it only comes first


def test_a_second_line_stands_beside_another_result_of_the_same_name_only(lib):
    a, b, c = backtest_record("aaaaaaaaaaaa"), backtest_record("bbbbbbbbbbbb", created="2026-12-07T21:00:00+00:00"), backtest_record("cccccccccccc", created="2026-12-07T22:00:00+00:00")
    b["plan"]["costs"] = {**b["plan"].get("costs", {}), "commission_per_contract": 1.0}          # a commission is in the name
    c["plan"]["account"] = {"capital": 50_000}                                                   # what an account began with is not
    c["parts"] = [{**p, "text": "$50,000 at the start"} if p["path"] == "account" else p for p in c["parts"]] + ([] if any(p["path"] == "account" for p in c["parts"]) else [{"path": "account", "text": "$50,000 at the start"}])
    for r in (a, b, c):
        save(lib, r)
    e = {x["ref"].split(":")[1]: x for x in L.entries()["entries"]}
    assert e["bbbbbbbbbbbb"]["title"] != e["aaaaaaaaaaaa"]["title"] == e["cccccccccccc"]["title"]
    assert e["bbbbbbbbbbbb"]["subtitle"] == "" and "$50,000" in e["cccccccccccc"]["subtitle"]


def test_a_period_is_the_days_that_were_tested_not_the_ones_asked_for():
    me = {"id": "a", "parts": {"period": "since 2020", "size": "1 contract"}, "tested": ["2025-01-02", "2026-12-04"], "costs": {}}
    other = {"id": "b", "parts": {"period": "from 2025-06-02 to 2025-12-31", "size": "1 contract"}, "tested": ["2025-06-02", "2025-12-31"], "costs": {}}
    assert L.subtitle_between(me, other) == "2 Jan 2025 to 4 Dec 2026"
    whole = {**other, "parts": {**other["parts"], "period": "over the whole stored history"}, "tested": me["tested"]}
    assert L.subtitle_between(me, whole) == "2 Jan 2025 to 4 Dec 2026, all that is stored of what was asked"


def test_one_moment_in_two_zones_is_no_difference_and_a_long_part_says_where_it_differs():
    side = lambda i, **p: {"id": i, "parts": p, "costs": {}, "created": f"2026-12-0{i}T10:00:00+00:00", "kind": "backtest", "symbol": "NQ"}  # noqa: E731
    a, b = side("1", entry="every trade date at 09:30 New York time", size="1 contract"), side("2", entry="every trade date at 06:30 Los Angeles time", size="1 contract")
    assert L.subtitle_between(b, a) == "the same plan as 1, run again"
    assert L._sibling(b, [a, b]) is a and L._sibling(a, [a, b]) is None                          # only the later one says so
    assert L.subtitle_between(side("3", **{"entry.at[0]": "at 07:00 Los Angeles time (10:00 New York time)"}), side("4", **{"entry.at[0]": "at 09:35 New York time"})) == "entry 10:00"
    long = "whether the high or low of 09:30 to 10:00 New York time is traded beyond during 10:00 to 16:00 New York time, and from that bar which comes first: {} further beyond it, or the window's {}"
    c, d = side("5", measure=long.format("20 points", "opposite extreme")), side("6", measure=long.format("5 points", "midpoint"))
    assert L.subtitle_between(c, d) == "20 points further beyond it, or the window's opposite extreme"
    assert L.subtitle_between(d, c) == "5 points further beyond it, or the window's midpoint"


def test_a_coin_flip_of_the_same_seed_is_the_same_plan_and_of_another_is_said_with_it():
    flip = lambda i, seed: {"id": i, "parts": {"direction": "random", "size": "1 contract"}, "costs": {}, "random_seed": seed}  # noqa: E731
    assert L.subtitle_between(flip("b", 1), flip("a", 1)) == "the same plan as a, run again"
    assert L.subtitle_between(flip("b", 5), flip("a", 1)) == "random direction (seed 5): a baseline, not a rule"


def test_the_tested_days_are_read_from_every_kind_of_record():
    assert L._tested(backtest_record("aaaaaaaaaaaa")) == ["2024-02-01", "2024-02-05"]
    assert L._tested(study_record("cccccccccccc")) == ["2023-01-03", "2024-01-05"]
    assert L._tested({"period": {"first": "2026-09-10", "last": "2026-12-11"}}) == ["2026-09-10", "2026-12-11"]
    assert L._tested({}) is None and L._tested({"period": None, "sessions": 5}) is None


def test_the_price_of_shares_with_a_call_sold_on_them_is_a_price_a_share():
    share = {"kind": "stock", "side": "buy", "ratio": 100, "multiplier": 1.0, "entry_price": 336.23, "exit_price": 336.46}
    call = {"kind": "option", "side": "sell", "ratio": -1, "multiplier": 100.0, "entry_price": 1.25, "exit_price": 0.47}
    t = {"legs": [call, share]}
    assert L._unit_price(t, "entry_price") == pytest.approx(334.98) and L._unit_price(t, "exit_price") == pytest.approx(335.99)
    spread = {"legs": [{**call, "side": "buy", "ratio": 1, "entry_price": 3.0}, {**call, "ratio": -2, "entry_price": 1.0}]}
    assert L._unit_price(spread, "entry_price") == pytest.approx(1.0)
    old = copy.deepcopy(spread)                                                                  # a record without the contract's size: 100 shares a contract
    for leg in old["legs"]:
        del leg["multiplier"]
    assert L._unit_price(old, "entry_price") == pytest.approx(1.0)


def _none(kind="study", **more):
    return {"result_id": "dddddddddddd", "kind": kind, "asset_class": "future", "status": "empty", "symbol": "NQ", "check": {"agree": True}, "created": "2026-12-24T14:37:38+00:00",
            "headline": "Target first on n/a of the 0 entries decided by one level first.", "question": "From 09:30, does NQ go 40 points up before 20 down?", "plan": {},
            "trade_dates": {"in_period": 1, "used": 0}, "left_out": {"path_incomplete": 1}, "figures": {}, "notes": [], "_rows": [], "period": {"first": "2026-11-26", "last": "2026-11-26"}, **more}


def test_a_futures_question_no_day_could_answer_is_not_said_to_be_withheld():
    v = L._base_view(_none())
    assert v["status"] == "confirmed" and v["empty"] is True
    assert v["conclusion"]["lead"] == "No trading day could be measured."
    assert v["conclusion"]["second"] == "1 trading day was left out: the stored bars stop before the end of the time measured."
    assert v["futures"]["empty_lead"] == "Change the dates, the times or the rule, and run it again."


def test_the_reasons_are_counted_the_most_frequent_first_and_in_the_singular():
    many = L._none_counted(_none(left_out={"path_incomplete": 2, "holiday": 1, "no_bars": 4}))
    assert many["second"] == ("7 trading days were left out: 4 because no bars are stored for it; 2 because the stored bars stop before the end of the time measured; "
                              "1 because it is a holiday or short session.")
    one = L._none_counted(_none("backtest", entries={"trades": 0, "skipped": {"no_bar": 1}}))
    assert one == {**one, "lead": "No trade was made.", "second": "1 entry was not made: no bar starts within five minutes of it."}
    assert L._none_counted(_none(left_out={}))["second"] is None


def test_the_lists_say_none_in_words_and_never_a_headline_of_nothing():
    assert L._lead_of(_none()) == "No trading day could be measured."
    assert L._lead_of({**_none(), "check": {"agree": False}}) == ""


def test_days_of_a_futures_test_are_dates_in_words():
    me = {"id": "a", "parts": {"instrument": "NQ (E-mini Nasdaq-100, 1-minute bars, trade dates 2026-11-26 to 2026-11-26)"}, "tested": ["2026-11-26", "2026-11-26"], "costs": {}}
    other = {"id": "b", "parts": {"instrument": "NQ (E-mini Nasdaq-100, 1-minute bars, trade dates 2026-09-10 to 2026-12-11)"}, "tested": ["2026-09-10", "2026-12-11"], "costs": {}}
    assert L.subtitle_between(other, me) == "10 Sep 2026 to 11 Dec 2026"
    assert L.subtitle_between(me, other) == "26 Nov 2026 only"


def test_only_the_latest_look_at_a_followed_idea_is_listed_and_the_earlier_ones_are_counted_and_found_by_id(lib):
    page = lambda **more: {"via": "website", "conversation": None, "session": None, "seq": None, "consulted": [], "uses": [], "batch": None, **more}  # noqa: E731
    save(lib, backtest_record("aaaaaaaaaaaa", created="2026-12-01T10:00:00+00:00", origin=page(by="page")))
    save(lib, backtest_record("bbbbbbbbbbbb", created="2026-12-02T10:00:00+00:00", origin=page(by="page")))
    for i, (rid, source) in enumerate([("c00000000001", "aaaaaaaaaaaa"), ("c00000000002", "aaaaaaaaaaaa"), ("d00000000001", "bbbbbbbbbbbb"), ("c00000000003", "aaaaaaaaaaaa")]):
        save(lib, backtest_record(rid, created=f"2026-12-0{3 + i}T10:00:00+00:00", origin=page(by="follow", run_again_from=source)))
    listed = lambda d: [e["ref"][7:] for e in d["entries"]]  # noqa: E731
    got = L.entries()
    assert listed(got) == ["c00000000003", "d00000000001", "bbbbbbbbbbbb", "aaaaaaaaaaaa"] and got["total"] == got["found"] == 4 and got["earlier_looks"] == 2
    counts = {g["id"]: g["count"] for g in got["groups"]}
    assert counts == {"raaaaaaaaaaaa": 2, "rbbbbbbbbbbbb": 2}
    assert listed(L.group("raaaaaaaaaaaa")) == ["aaaaaaaaaaaa", "c00000000003"]
    assert ids("c00000000001") == ["c00000000001"], "an id that was typed is found whatever made it"
    assert listed(L.entries(recent=True)) == ["bbbbbbbbbbbb", "aaaaaaaaaaaa"]
    # its own page still finds its way: the result before it in the group is the one it was made from
    assert L._neighbours("c00000000001")["group"]["count"] == 3 and L._neighbours("c00000000001")["run_again_from"]["ref"] == "result:aaaaaaaaaaaa"


def _look(**more) -> dict:
    return {"via": "website", "conversation": None, "session": None, "seq": None, "consulted": [], "uses": [], "batch": None, **more}


def test_two_ideas_frozen_from_one_result_each_keep_their_latest_look_in_the_list(lib, monkeypatch):
    from strata.plan import follow
    save(lib, backtest_record("aaaaaaaaaaaa", created="2026-12-01T10:00:00+00:00", origin=_look(by="page")))
    for i, rid in enumerate(["c00000000001", "d00000000001", "c00000000002", "c00000000003"]):
        save(lib, backtest_record(rid, created=f"2026-12-0{3 + i}T10:00:00+00:00", origin=_look(by="follow", run_again_from="aaaaaaaaaaaa")))
    monkeypatch.setattr(follow, "_all", lambda: [{"latest": {"result": "c00000000003"}}, {"latest": {"result": "d00000000001"}}, {"latest": None}])
    assert ids(None) == ["c00000000003", "d00000000001", "aaaaaaaaaaaa"]
    monkeypatch.setattr(follow, "_all", lambda: 1 / 0)                                          # a database that cannot be read hides no source's newest look
    assert ids(None) == ["c00000000003", "aaaaaaaaaaaa"]


def test_what_a_look_calculated_is_the_owners_answer_once_the_owner_asks_it(lib):
    from strata.plan.toolkit import ResultStore
    save(lib, backtest_record("aaaaaaaaaaaa", created="2026-12-01T10:00:00+00:00", origin=_look(by="page")))
    for i, rid in enumerate(["c00000000001", "c00000000002"]):
        save(lib, backtest_record(rid, created=f"2026-12-0{3 + i}T10:00:00+00:00", question="The same as aaaaaaaaaaaa, to 3 Dec", origin=_look(by="follow", run_again_from="aaaaaaaaaaaa")))
    assert ids(None) == ["c00000000002", "aaaaaaaaaaaa"]
    store = ResultStore(lib)
    store.note_asked_again("c00000000001", {"created": "2026-12-04T09:00:00+00:00", "question": "a look again", "origin": _look(by="follow")})
    assert ids(None) == ["c00000000002", "aaaaaaaaaaaa"], "another look at the idea is not the owner's question"
    store.note_asked_again("c00000000001", {"created": "2026-12-05T09:00:00+00:00", "question": "What did my candle trade make until the third?", "origin": _look(by="page")})
    e = {x["ref"][7:]: x for x in L.entries()["entries"]}["c00000000001"]
    assert e["question"] == "What did my candle trade make until the third?" and not e["check"] and e["made_by"] == "page"
    assert ids("until the third") == ["c00000000001"] and "c00000000001" in [x["ref"][7:] for x in L.entries(recent=True)["entries"]]
    # another result asked for again is found by those words too, and keeps its own
    store.note_asked_again("aaaaaaaaaaaa", {"created": "2026-12-05T09:00:00+00:00", "question": "And with my usual fees?", "origin": _look(by="page")})
    assert ids("usual fees") == ["aaaaaaaaaaaa"] and {x["ref"][7:]: x for x in L.entries()["entries"]}["aaaaaaaaaaaa"]["question"] != "And with my usual fees?"


def test_what_can_stand_beside_a_result_is_chosen_before_the_list_is_cut(lib):
    """The page that picks a second question read the newest 80 studies and then left out those that count no days: "There is no other question of how often yet"."""
    save(lib, study_record("aaaaaaaaaaaa", created="2026-12-01T10:00:00+00:00"))
    for i in range(6):                                                                          # newer, and they measure something else
        r = study_record(f"b0000000000{i}", created=f"2026-12-0{2 + i}T10:00:00+00:00")
        r["_raw"]["first"]["measure"] = {"type": "statistics", "n": 3, "values": [["2024-03-01", 1.0]]}
        save(lib, r)
    save(lib, backtest_record("cccccccccccc", created="2026-12-08T10:00:00+00:00")), save(lib, {**backtest_record("dddddddddddd", created="2026-12-08T11:00:00+00:00"), "status": "withheld"})
    only = lambda **kw: [e["ref"][7:] for e in L.entries(**kw)["entries"]]
    assert "aaaaaaaaaaaa" not in only(kind="study", limit=4) and only(kind="study", limit=4, beside="days") == ["aaaaaaaaaaaa"]
    assert only(beside="options") == ["cccccccccccc"] and only(beside="futures") == []
    assert only(q="nothing of the sort", beside="days") == []
    with pytest.raises(L.LibraryError):
        L.entries(beside="weather")


def test_three_runs_of_one_plan_say_so_and_a_part_told_on_another_clock_says_what_differs():
    f = lambda rid, at, **parts: {"id": rid, "kind": "study", "symbol": "NQ", "created": f"2026-12-0{at}T10:00:00+00:00", "parts": {"instrument": "NQ", "measure": "x", **parts}, "same": str(parts), "costs": {}, "size": {}, "random_seed": None, "tested": None}  # noqa: E731
    race = "from the open of the bar at {}, taken long: whether a target of 40 points is reached before a stop of 20 points, followed until {}:00 New York time"
    a, b, c, d = f("a", 1, measure=race.format("09:30 New York time", 13)), *(f(x, i, measure=race.format("06:30 Los Angeles time", 16)) for x, i in (("b", 2), ("c", 3), ("d", 4)))
    pool = [a, b, c, d]
    said = [L.subtitle_between(x, L._sibling(x, pool)) for x in pool]
    assert said == ["followed until 13:00 New York time", "followed until 16:00 New York time", "the same plan as b, run again", "the same plan as c, run again"]


def test_an_older_notebook_or_run_is_named_by_words_that_were_not_cut_in_the_middle():
    """Strata 13 cut its titles at 70, 80 or 90 characters and wrote the number of the notebook's draft before a run's."""
    assert L._whole("v3 - Backtest buying a 0DTE SPY call at the money at 10:00 and selling it at 15:30.") == "Backtest buying a 0DTE SPY call at the money at 10:00 and selling it at 15:30."
    stored = "v2 - On SPY, when it opened 0.5% or more below the previous close: how often it closed higher"[:90]
    assert len(stored) == 90 and stored.endswith("closed hig")
    assert L._whole(stored) == "On SPY, when it opened 0.5% or more below the previous close: how often it closed\u2026"
    assert L._whole("v1 first 5 min up: close is above the 09:35 price") == "v1 first 5 min up: close is above the 09:35 price" and L._whole(None) == ""


def test_a_study_whose_outcome_never_happened_says_so_in_words():
    assert L._run_headline("study", json.dumps({"probability": 0.0, "qualifying_sessions": 979})) == "979 qualifying sessions; it happened on none of them."
    assert L._run_headline("study", json.dumps({"probability": 0.518, "qualifying_sessions": 139})) == "139 qualifying sessions; it happened on 51.8% of them."
