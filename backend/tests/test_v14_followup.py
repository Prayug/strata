"""V14: what a follow-up changed is said in full, by the engine and by the page in the same words.

plan_changes.json holds pairs of plans with what is to be said of them, written by hand. The page's own comparison
(frontend/src/app/plan/edit.ts, `changesBetween`) is held to the same pairs by e2e/zz_v14_conversation.spec.ts. Where a pair has `page`,
that is what the page's comparison says instead today: it does not see a rule of another kind, one of two conditions that read the same
minute, or half a cent. The conversation shows the engine's words, which are stored with the turn."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from strata.plan import followup as FU
from strata.plan import toolkit as T

DATA = json.loads((Path(__file__).parent / "plan_changes.json").read_text())


def put(plan: dict, path: list, value) -> dict:
    """The plan with one place changed; None takes it out."""
    plan = json.loads(json.dumps(plan))
    at = plan
    for k in path[:-1]:
        at = at[k]
    if isinstance(at, list) and path[-1] == len(at):
        at.append(value)
    elif value is None:
        at.pop(path[-1])
    else:
        at[path[-1]] = value
    return plan


def pair(p: dict) -> tuple[dict, dict]:
    before = after = DATA["plans"][p["plan"]]
    for path, value in p["set"]:
        after = put(after, path, value)
    return before, after


@pytest.mark.parametrize("p", DATA["pairs"], ids=lambda p: p["name"])
def test_every_part_that_differs_is_named_and_no_other(p):
    before, after = pair(p)
    assert FU.changes(before, after) == p["says"]


def leaves(x, path=()):
    if isinstance(x, (dict, list)):
        for k, v in x.items() if isinstance(x, dict) else enumerate(x):
            yield from leaves(v, (*path, k))
    else:
        yield path, x


@pytest.mark.parametrize("name", DATA["plans"])
def test_an_empty_list_is_the_proof_that_nothing_differs(name):
    """Every single value of a plan, changed by itself, is noticed; a plan beside itself says nothing."""
    plan = DATA["plans"][name]
    assert FU.changes(plan, json.loads(json.dumps(plan))) == []
    seen = 0
    for path, x in leaves(plan):
        if path == ("kind",):
            continue
        other = (not x) if isinstance(x, bool) else x + 1 if isinstance(x, (int, float)) else "11:11" if FU._clock(x) else f"{x}x"
        assert FU.changes(plan, put(plan, list(path), other)), f"{path} changed from {x} to {other} without a word"
        seen += 1
    assert seen >= 9


def test_what_is_no_field_is_said_by_the_plans_own_sentences():
    before, after = pair(next(p for p in DATA["pairs"] if p["name"] == "a condition more"))
    said = [{"path": "entry.where[0]", "text": "SPY at 09:35 is above its open"}, {"path": "entry.where[1]", "text": "SPY is up more than 0.25% at 09:35"}]
    assert FU.changes(before, after, said, [*said, {"path": "entry.where[2]", "text": "SPY at 09:31 is above its open"}]) == ["with the condition \u201cSPY at 09:31 is above its open\u201d"]
    assert FU.changes(after, before, [*said, {"path": "entry.where[2]", "text": "SPY at 09:31 is above its open"}], said) == ["without the condition \u201cSPY at 09:31 is above its open\u201d"]


def test_what_a_plan_leaves_unsaid_is_compared_as_what_it_means():
    """A breakout counts from the bar that breaks the level unless its plan says otherwise. Said or unsaid, that is the same plan."""
    unsaid = DATA["plans"]["breakout"]
    said, later = put(unsaid, ["measure", "start"], "break_bar"), put(unsaid, ["measure", "start"], "after_break_bar")
    assert FU.changes(unsaid, said) == FU.changes(said, unsaid) == []
    assert FU.changes(said, later) == ["counting from the bar that breaks it → the bar after it"]
    assert FU.changes(later, unsaid) == ["counting from the bar after it → the bar that breaks it"]
    # another study that has a "start" of its own, a time of day, is not told as a new value of this one
    other = put(later, ["measure"], {"type": "opening_range", "start": {"clock": "09:30", "zone": "America/New_York"}, "minutes": 30, "until": {"clock": "16:00", "zone": "America/New_York"}})
    assert not any(x.startswith("counting from") for x in FU.changes(later, other)) and FU.changes(later, other)


# ----------------------------------------------------------------------------- the results of a conversation
def record(rid: str, plan: dict, **more) -> dict:
    return {"result_id": rid, "kind": "study" if plan["kind"].endswith("study") else "backtest", "status": "confirmed", "headline": f"headline of {rid}", "plan": plan, "parts": [],
            "created": f"2026-12-24T07:00:0{int(rid[0], 16) % 10}+00:00", **more}


CALL, STUDY = DATA["plans"]["call"], DATA["plans"]["study"]
AT_11 = put(CALL, ["exits", "time", "clock"], "11:00")
A = record("1" * 12, CALL)
B = record("2" * 12, put(put(AT_11, ["costs", "commission_per_contract"], 0.35), ["costs", "slippage_percent"], 1.0))
C = record("3" * 12, STUDY)
D = record("4" * 12, put(CALL, ["symbol"], "QQQ"))
KNOWN = {r["result_id"]: FU.facts(r) for r in (A, B, C, D)}


def test_each_result_of_a_turn_is_compared_with_the_one_of_its_kind_before_it():
    """The reader's case: "Same trade, but exit at 11:00" came back with the commission and the slippage changed too, and nothing said so."""
    a, b, c, d = KNOWN
    assert FU.turn_changes([a], [b], KNOWN.get) == [{"id": b, "from": a, "changes": ["close at 15:30 → 11:00", "commission $0.70 → $0.35 a contract", "slippage 3% → 1% of each price"], "also": []}]
    # a study in between is not what a backtest is compared with, and a first of its kind has nothing before it
    assert FU.turn_changes([a, c], [d], KNOWN.get) == [{"id": d, "from": a, "changes": ["symbol SPY → QQQ"], "also": []}]
    assert FU.turn_changes([a], [c], KNOWN.get) == []
    # several in one turn: each beside the one before it; the same result again is not compared with itself
    assert [(x["id"], x["from"], x["changes"][0]) for x in FU.turn_changes([], [a, b, d], KNOWN.get)] == [(b, a, "close at 15:30 → 11:00"), (d, b, "symbol SPY → QQQ")]
    assert FU.turn_changes([a], [a], KNOWN.get) == []
    # a result whose file is gone is passed over
    assert FU.turn_changes(["f" * 12, a], ["e" * 12, d], KNOWN.get) == [{"id": d, "from": a, "changes": ["symbol SPY → QQQ"], "also": []}]


def test_what_differs_between_two_results_although_no_plan_says_so_is_said_too():
    old = FU.facts(record("a" * 12, put(CALL, ["period"], {}), period={"tested": {"start": "2025-01-02", "end": "2026-12-04"}}, prices={"used": "intraday"}, data_fingerprint="x", engine_version="7.2.3"))
    new = FU.facts(record("b" * 12, put(CALL, ["period"], {}), period={"tested": {"start": "2025-06-02", "end": "2026-12-04"}}, prices={"used": "end_of_day"}, data_fingerprint="y", engine_version="7.2.4"))
    assert FU.between(old, new) == {"from": "a" * 12, "changes": [], "also": [
        "tested on 2 Jan 2025 to 4 Dec 2026 → 2 Jun 2025 to 4 Dec 2026, the days stored for each", "option prices from recorded intraday trades → end-of-day quotes",
        "calculated on stored data that has changed since", "calculated by another version of Strata's engine"]}


def test_the_assistant_is_told_the_conversations_results_in_a_few_lines():
    a, b, c, d = KNOWN
    text = FU.listing([(1, [a]), (2, [b]), (3, []), (4, [c, d]), (5, [a])], KNOWN.get)
    lines = text.splitlines()
    assert lines[0].startswith("[From Strata, not from the user] The results of this conversation so far, oldest first.") and "nothing listed here needs to be run again" in lines[0]
    assert lines[1] == f"1. {a}, question 1, backtest: {KNOWN[a]['title']}. headline of {a}"
    assert lines[2].startswith(f"2. {b}, question 2, backtest: ")
    assert lines[2].endswith(" Changed from result 1: close at 15:30 → 11:00; commission $0.70 → $0.35 a contract; slippage 3% → 1% of each price; nothing else.")
    assert lines[3] == f"3. {c}, question 4, study: {KNOWN[c]['title']}. headline of {c}"
    assert lines[4].endswith(" Changed from result 2: symbol SPY → QQQ; close at 11:00 → 15:30; commission $0.35 → $0.70 a contract; slippage 1% → 3% of each price; nothing else.")
    assert lines[5] == f"- result 1 ({a}) again, question 5" and len(lines) == 6
    assert FU.listing([(1, []), (2, [])], KNOWN.get) == "", "no results, nothing to say"
    assert f"1. {'9' * 12}, question 1: its file cannot be read any more" in FU.listing([(1, ["9" * 12])], KNOWN.get)


def test_a_long_conversations_list_stays_short_and_keeps_the_first_and_the_last():
    many = {f"{i:012x}": FU.facts(record(f"{i:012x}", put(CALL, ["costs", "commission_per_contract"], round(0.01 * i, 2)))) for i in range(1, 61)}
    text = FU.listing([(i, [rid]) for i, rid in enumerate(many, 1)], many.get)
    assert len(text) < FU.LIST_CHARS + 600
    assert f"1. {1:012x}, question 1" in text and f"60. {60:012x}, question 60" in text and "in between are left out: list_research has them" in text


def test_a_withheld_results_headline_is_not_given_as_an_answer():
    w = FU.facts(record("5" * 12, CALL, status="unconfirmed", headline="net profit of $1"))
    assert "withheld" in FU.listing([(1, ["5" * 12])], lambda rid: w) and "$1" not in FU.listing([(1, ["5" * 12])], lambda rid: w)


def _stored(tmp_path, *recs) -> T.ResultStore:
    store = T.ResultStore(tmp_path / "plan_results")
    for r in recs:
        store.save(r["result_id"], r, {k: r.get(k) for k in ("result_id", "kind", "created", "status", "headline", "origin")})
    return store


def test_a_run_tells_the_assistant_what_it_changed_from_the_conversations_result_before_it(tmp_path):
    here, there = {"via": "mcp", "conversation": "c" * 12}, {"via": "mcp", "conversation": "d" * 12}
    store = _stored(tmp_path, {**A, "origin": {**here, "seq": 1}}, {**C, "origin": {**here, "seq": 2}}, {**D, "origin": {**there, "seq": 1}})
    said = FU.note(store, here, B)["changed_from_previous"]
    assert said["previous_result"] == A["result_id"] and said["changed"] == ["close at 15:30 → 11:00", "commission $0.70 → $0.35 a contract", "slippage 3% → 1% of each price"]
    assert "If it names a part the user did not ask to change, correct the plan and run it again" in said["check"] and "also_different" not in said
    assert FU.note(store, here, C) == {}, "the first study of the conversation; the backtests are not its kind"
    assert FU.note(store, None, B) == {} and FU.note(store, {"via": "mcp", "conversation": None}, B) == {}, "no conversation of the website"
    assert FU.note(store, here, B, but=(A["result_id"],)) == {}, "a batch is not compared with itself"


def test_a_stored_result_given_again_counts_as_the_one_before(tmp_path):
    """An identical plan is not calculated again, so "the same as my first run, but at 11:00" can follow a result made in another conversation."""
    here, there = {"via": "mcp", "conversation": "c" * 12}, {"via": "mcp", "conversation": "d" * 12}
    store = _stored(tmp_path, {**D, "origin": {**here, "seq": 1}}, {**A, "created": "2026-12-01T07:00:00+00:00", "origin": {**there, "seq": 1}})
    assert FU.note(store, here, B)["changed_from_previous"]["previous_result"] == D["result_id"]
    store.note_asked_again(A["result_id"], {"created": "2026-12-24T09:00:00+00:00", "question": "again", "origin": here})
    assert FU.note(store, here, B)["changed_from_previous"]["previous_result"] == A["result_id"]


def test_a_conversation_begun_about_a_stored_result_compares_with_that_one(tmp_path):
    here = {"via": "mcp", "conversation": "c" * 12, "consulted": [A["result_id"], C["result_id"]]}
    store = _stored(tmp_path, {**A, "origin": {"via": "page", "conversation": None}}, {**C, "origin": {"via": "page", "conversation": None}})
    assert FU.note(store, here, D)["changed_from_previous"]["changed"] == ["symbol SPY → QQQ"]
