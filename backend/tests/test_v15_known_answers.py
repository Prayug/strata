"""V15: "Check the numbers" can come out clean. The futures questions find their stored answers whichever price series was chosen for them, and an
answer that moved with a correction stands beside the earlier one with the reason (docs/V15_KNOWN_ANSWERS.md)."""
from __future__ import annotations

from datetime import date

from strata.plan import checkup as C, library as L
from tests.test_v14_checkup import old  # noqa: F401
from tests.test_v14_futures import put
from tests.test_v12_lib_api import api  # noqa: F401
from tests.test_v12_library import save, study_record


def test_a_futures_answer_is_found_whichever_series_it_was_calculated_on(old):  # noqa: F811
    """The series that was chosen is written into the stored plan. The question names none, so its answer was never found and it was asked for ever."""
    asked = next(a for a in C.known_answers()["answers"] if a["id"] == "nq-40-20")
    stored = {**asked["plan"], "series": {"id": "NQZ2026", "provider": "cnbc", "adjust": "none"}}
    assert L._plan_key(stored, series=False) == asked["same"]
    assert L._plan_key(stored) != asked["same"] and L._plan_key({**stored, "bar_minutes": 5}, series=False) != asked["same"]
    save(L.results_dir(), {**study_record("ccccccccccc1"), "asset_class": "future", "plan": stored})
    L.clear_cache()
    assert [e["_id"] for e in C._by_plan()[asked["same"]]] == ["ccccccccccc1"]
    assert "series" in L.record("ccccccccccc1")["plan"], "the stored plan still names it"


def test_the_page_finds_the_futures_bars_that_are_stored(old):  # noqa: F811
    """The page asked for them by a name that does not exist and took the error for "none are stored", so its three futures questions could be asked
    on no library. The tests before handed the list over themselves. SYNTHETIC bars, of the first and the last day the questions name."""
    from strata.data.store import MarketStore
    from strata.futures.store import FuturesStore

    def states() -> dict:
        r = old.get("/api/checkup")
        assert r.status_code == 200, r.text
        return {x["id"]: x["state"] for x in r.json()["known"]["rows"] if x["group"] == "futures"}
    assert states() == {"nq-40-20": "lacking", "nq-30-20": "lacking", "nq-trade": "lacking"}
    put(FuturesStore(MarketStore()), "cnbc", "NQZ2026", [date(2026, 9, 10), date(2026, 12, 11)], minutes=1)
    assert states() == {"nq-40-20": "open", "nq-30-20": "open", "nq-trade": "open"}


def test_a_known_answer_that_moved_keeps_the_earlier_one_and_says_why(old, monkeypatch):  # noqa: F811
    moved = [a for a in C.known_answers()["answers"] if a.get("was")]
    assert {a["id"] for a in moved} == {"spy-race-10", "spy-call-stop", "qqq-put-hour", "spy-straddle", "qqq-credit-spread"}
    for a in moved:
        assert a["was"] != a["expect"] and set(a["was"]) == set(a["expect"]) and len(a["moved"]) > 40
    monkeypatch.setattr(C, "known_answers", lambda: {"recorded": "2026-12-11", "about": "", "answers": [{**a, "same": ""} for a in moved[:1]]})
    [row] = C.known({}, list)["rows"]
    assert "955" in row["was"] and "954" in row["should"] and row["moved"] == moved[0]["moved"]
