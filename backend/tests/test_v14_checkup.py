"""V14: the page "Check the numbers" (strata.plan.checkup, strata.api.checkup_api): earlier answers and known ones, calculated again."""
from __future__ import annotations

import json
import re
import time

import pytest

from strata.config import REPO_ROOT
from strata.plan import checkup as C
from strata.plan import library as L
from strata.plan import work
from tests.test_v12_lib_api import api  # noqa: F401  (the test client over a throw-away data folder)
from tests.test_v12_library import save, study_record

DAILY = {"kind": "study", "symbol": "SPY", "period": {"start": "2024-01-31", "end": "2024-02-05"},
         "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "prev_close"}}}


# ------------------------------------------------------------------------------------------------ the list of known answers
def test_every_known_figure_stands_in_the_document_it_names():
    for a in C.known_answers()["answers"]:
        text = " ".join((REPO_ROOT / w).read_text() for w in a["where"]).replace(",", "").replace("$", "").replace("−", "-")
        for name, value in a["expect"].items():
            if value == 0:
                continue  # "neither: 0" is not written out
            said = [f"{value:.2f}", f"{value:g}"] if name == "net" else [str(value)]
            assert any(re.search(rf"(?<![\d.]){re.escape(s)}(?![\d])", text) for s in said), (a["id"], name, value)


def test_every_known_question_can_be_asked_and_says_what_it_needs():
    from strata.futures.plan import _PLAN as FUTURES_PLAN
    from strata.plan import validate as V
    from strata.plan.toolkit import PLAN
    ids = [a["id"] for a in C.known_answers()["answers"]]
    assert len(ids) == len(set(ids)) == 17
    for a in C.known_answers()["answers"]:
        if a["group"] == "futures":
            assert FUTURES_PLAN.validate_python(a["plan"]).symbol == "NQ"
        else:
            assert V.check(PLAN.validate_python(a["plan"])) == [] and a["group"] in ("odds", "options")
        assert C._filled(a["says"], a["expect"]) and "{" not in C._filled(a["says"], a["expect"])
        assert C._lacks(a, {"symbols": {}}, list), "with nothing stored, each says what it needs"


def test_the_counts_are_read_off_a_result_by_the_names_the_list_gives_them():
    race = study_record("a" * 12)
    race["figures"]["measure"] = {"type": "race", "n": 10, "a_first": 3, "b_first": 5, "same_minute": 1, "neither": 1}
    assert C.got(race) == {"first": 3, "second": 5, "same_minute": 1, "neither": 1}
    assert C.got(study_record("a" * 12)) == {"k1": 5, "n1": 7}
    fut = {"kind": "study", "asset_class": "future", "figures": {"long": {"entries": 66, "target_first": 17, "stop_first": 45, "both_in_one_bar": 4, "neither": 0}}}
    assert C.got(fut) == C.known_answers()["answers"][14]["expect"]
    bt = {"kind": "backtest", "asset_class": "future", "figures": {"trades": 66, "net_pnl": -7747.0, "by_exit_reason": {"stop": {"trades": 50}, "target": {"trades": 16}}}}
    assert C.got(bt) == C.known_answers()["answers"][16]["expect"]


def test_prices_of_another_period_cannot_answer_a_known_question():
    [up] = [a for a in C.known_answers()["answers"] if a["id"] == "spy-up-days"]
    have = lambda first, last: {"symbols": {"SPY": {"daily": [first, last, 1]}}}  # noqa: E731
    assert C._lacks(up, have("2016-01-04", "2026-12-10"), list) is None
    assert C._lacks(up, have("1993-01-29", "2027-03-01"), list) is None, "more than is needed is no hindrance: the question names its days"
    assert C._lacks(up, have("2016-01-08", "2026-12-10"), list) is None, "a history that starts within a week of the period starts with it"
    assert "3 Jan 2023 to 4 Dec 2026 are stored" in C._lacks(up, have("2023-01-03", "2026-12-04"), list)
    assert C._lacks(up, have("2016-01-04", "2026-12-09"), list), "one day short is short"
    nq = C.known_answers()["answers"][14]
    row = {"root": "NQ", "res": "1m", "first_trade_date": "2026-09-10", "last_trade_date": "2026-12-11", "trade_dates": 66, "synthetic": False}
    assert C._lacks(nq, {}, lambda: [row]) is None
    assert C._lacks(nq, {}, lambda: [{**row, "synthetic": True}]) and C._lacks(nq, {}, lambda: [{**row, "res": "5m"}]) and C._lacks(nq, {}, lambda: [{**row, "last_trade_date": "2026-12-10"}])


# ------------------------------------------------------------------------------------------------ the owner's earlier answers
@pytest.fixture
def old(api, monkeypatch):  # noqa: F811
    """One saved study of the three stored days, made by an earlier version that counted one day otherwise."""
    from strata.config import get_settings
    root = get_settings().data_dir / "plan_results"
    for f in root.glob("*.json"):
        f.unlink()
    rec = study_record("bbbbbbbbbbb1", created="2026-10-07T20:20:00+00:00", hits=["2024-02-01"], misses=["2024-02-02", "2024-02-05"])
    rec.update(plan=DAILY, engine_version="7.2.4", seconds={"first": 1.25, "second": 0.5}, question="How often is SPY up on the day before?",
               origin={"session": "s1", "via": "mcp", "by": None, "uses": [], "consulted": [], "seq": 1})
    save(root, rec)
    L.clear_cache()
    C._said.clear()
    C._failed.clear()
    yield api
    if C._thread is not None:
        C._thread.join(30)


def _report(client) -> dict:
    r = client.get("/api/checkup")
    assert r.status_code == 200, r.text
    return r.json()


def _finished(client) -> dict:
    end = time.monotonic() + 60
    while time.monotonic() < end:
        got = _report(client)
        if got["running"] is None:
            C._thread.join(30)
            return _report(client)
        time.sleep(0.05)
    raise AssertionError("the check did not end")


def test_an_old_answer_is_listed_run_again_and_compared_day_by_day(old):
    before = _report(old)["older"]
    [row] = before["rows"]
    assert (row["id"], row["state"], row["said"], row["can_rerun"]) == ("bbbbbbbbbbb1", "open", "1 of 3 days (33.3%)", True)
    assert before["saved"] == 1 and before["open"] == 1 and before["seconds"] == 1.8
    stored = L.record("bbbbbbbbbbb1")
    text = (L.results_dir() / "bbbbbbbbbbb1.json").read_text()

    r = old.post("/api/checkup/run", json={"what": "older", "scope": "all"})
    assert r.status_code == 200 and r.json()["started"] == 1
    after = _finished(old)["older"]
    [row] = after["rows"]
    assert row["state"] == "done" and row["id"] == "bbbbbbbbbbb1" and after["open"] == 0
    assert row["differs"] is True and row["now"]["id"] != "bbbbbbbbbbb1" and row["now"]["said"] == "3 of 3 days (100.0%)"
    assert "came out differently (2 Feb 2024 and 5 Feb 2024)" in row["words"], row["words"]
    # the old record is untouched, and the new one names it and says who asked for it
    assert (L.results_dir() / "bbbbbbbbbbb1.json").read_text() == text and L.record("bbbbbbbbbbb1") == stored
    new = L.record(row["now"]["id"])
    assert new["origin"]["by"] == "check" and new["origin"]["run_again_from"] == "bbbbbbbbbbb1" and new["question"] == stored["question"]
    # it is filed with the answer it came from, and is not among the latest questions
    [group] = L.entries()["groups"]
    assert group["count"] == 2
    assert [e["ref"] for e in L.entries(recent=True)["entries"]] == ["result:bbbbbbbbbbb1"]
    assert old.get("/api/lib/entries", params={"recent": True}).json()["total"] == 1
    # the difference of the two, for the page of either result
    d = old.get(f"/api/lib/results/{row['now']['id']}/drift/bbbbbbbbbbb1").json()
    assert d["differs"] is True and [r["date"] for r in d["rows"] if r["was"]] == ["2024-02-02", "2024-02-05"]
    assert {(r["was"], r["now"]) for r in d["rows"] if r["was"]} == {("it did not", "it did")}
    # nothing is left to do, and a second press says so
    r = old.post("/api/checkup/run", json={"what": "older", "scope": "all"})
    assert r.status_code == 400 and r.json()["detail"] == "There is nothing to calculate again."
    [seen] = [w for w in work.listing() if w["kind"] == "check"]
    assert (seen["status"], seen["done"], seen["total"], seen["href"], seen["results"]) == ("finished", 1, 1, "/check", [row["now"]["id"]])


def test_only_those_that_can_have_changed_are_run_unless_all_are_asked_for(old, monkeypatch):
    assert _report(old)["older"]["can_change"] == 1, "its prices are not those of today"
    monkeypatch.setattr(L, "stale_of", lambda rid, rec=None: {"level": "older", "reasons": ["Made by an earlier version."], "can_rerun": True})
    [row] = _report(old)["older"]["rows"]
    assert row["level"] == "older"
    r = old.post("/api/checkup/run", json={"what": "older"})
    assert r.status_code == 400 and _report(old)["older"]["can_change"] == 0


def test_what_cannot_be_calculated_is_said_and_the_rest_goes_on(old, monkeypatch):
    from strata.api import plan_api
    save(L.results_dir(), {**study_record("bbbbbbbbbbb2", created="2026-10-08T20:20:00+00:00"), "plan": {**DAILY, "symbol": "QQQ"}, "engine_version": "7.2.4"})
    L.clear_cache()
    assert old.post("/api/checkup/run", json={"what": "older", "scope": "all"}).json()["started"] == 2
    rows = {r["id"]: r for r in _finished(old)["older"]["rows"]}
    assert rows["bbbbbbbbbbb1"]["state"] == "done"
    assert rows["bbbbbbbbbbb2"]["state"] == "open" and "QQQ" in rows["bbbbbbbbbbb2"]["failed"]
    [seen] = [w for w in work.listing() if w["kind"] == "check"]
    assert seen["status"] == "finished" and seen["error"] == "1 answer could not be calculated again."
    assert plan_api is not None


def test_a_check_can_be_stopped_and_goes_on_later(old, monkeypatch):
    for i in range(2, 5):
        save(L.results_dir(), {**study_record(f"bbbbbbbbbbb{i}", created=f"2026-10-0{i}T20:20:00+00:00"), "plan": {**DAILY, "period": {"start": "2024-01-31", "end": f"2024-02-0{i}"}}, "engine_version": "7.2.4"})
    L.clear_cache()
    from strata.api import plan_api
    real, seen = plan_api._run_from, []

    def slow(*a, **k):
        seen.append(a[3])
        if len(seen) == 2:
            [w] = [w for w in work.listing() if w["kind"] == "check" and w["status"] == "running"]
            assert old.post("/api/checkup/run", json={"what": "known"}).status_code == 400, "one check at a time"
            assert work.stop(w["id"])
        return real(*a, **k)
    monkeypatch.setattr(plan_api, "_run_from", slow)
    assert old.post("/api/checkup/run", json={"what": "older", "scope": "all"}).json()["started"] == 4
    after = _finished(old)["older"]
    [w] = [w for w in work.listing() if w["kind"] == "check"]
    assert w["status"] == "stopped" and 1 <= len([r for r in after["rows"] if r["state"] == "done"]) < 4
    left = after["open"]
    monkeypatch.setattr(plan_api, "_run_from", real)
    assert old.post("/api/checkup/run", json={"what": "older", "scope": "all"}).json()["started"] == left
    assert _finished(old)["older"]["open"] == 0


def test_two_different_plans_are_not_laid_side_by_side(old):
    save(L.results_dir(), {**study_record("bbbbbbbbbbb3"), "plan": {**DAILY, "period": {"start": "2024-02-01", "end": "2024-02-05"}}})
    L.clear_cache()
    assert old.get("/api/lib/results/bbbbbbbbbbb3/drift/bbbbbbbbbbb1").status_code == 422
    assert old.get("/api/lib/results/bbbbbbbbbbb1/drift/ffffffffffff").status_code == 404 and old.get("/api/lib/results/bbbbbbbbbbb1/drift/..%2F..").status_code == 404


# ------------------------------------------------------------------------------------------------ the known questions
def test_a_known_question_is_asked_and_its_answer_judged(old, monkeypatch, tmp_path):
    doc = {"recorded": "2026-12-11", "about": "", "answers": [
        {"id": "right", "group": "odds", "question": "Up on the day before?", "plan": {**DAILY, "period": {"start": "2024-02-01", "end": "2024-02-05"}}, "says": "{k1} of {n1} days",
         "expect": {"k1": 3, "n1": 3}, "where": [], "needs": ["daily"]},
        {"id": "wrong", "group": "odds", "question": "The same, on fewer days", "plan": {**DAILY, "period": {"start": "2024-02-02", "end": "2024-02-05"}}, "says": "{k1} of {n1} days",
         "expect": {"k1": 1, "n1": 2}, "where": [], "needs": ["daily"]},
        {"id": "far", "group": "odds", "question": "In other years", "plan": {**DAILY, "period": {"start": "2016-01-04", "end": "2024-02-05"}}, "says": "{k1} of {n1} days",
         "expect": {"k1": 1, "n1": 2}, "where": [], "needs": ["daily"]}]}
    f = tmp_path / "known.json"
    f.write_text(json.dumps(doc))
    monkeypatch.setattr(C, "KNOWN", f)
    monkeypatch.setattr(C, "_known", {})
    got = _report(old)["known"]
    assert (got["open"], got["lacking"], got["same"]) == (2, 1, 0) and got["rows"][2]["lacks"].startswith("It needs SPY daily prices")
    assert old.post("/api/checkup/run", json={"what": "known"}).json()["started"] == 2
    got = _finished(old)["known"]
    rows = {r["id"]: r for r in got["rows"]}
    assert (rows["right"]["state"], rows["right"]["is"], rows["right"]["should"]) == ("same", "3 of 3 days", "3 of 3 days")
    assert (rows["wrong"]["state"], rows["wrong"]["is"]) == ("differs", "2 of 2 days") and rows["far"]["state"] == "lacking"
    # its results are filed together under what they are, apart from the owner's own questions
    [group] = [g for g in L.entries()["groups"] if g["id"].startswith("k")]
    assert group["count"] == 2 and group["title"].startswith("Questions with a known answer, asked on")
    assert old.get(f"/api/lib/groups/{group['id']}").status_code == 200
    assert old.post("/api/checkup/run", json={"what": "known"}).status_code == 400, "an answer that is there is not asked for again"
