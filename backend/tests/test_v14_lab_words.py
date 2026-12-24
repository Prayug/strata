"""The lab's record in plain words (strata.api.lab_words): every published verdict gets a reason a reader can understand, an idea is
found by the name the research report uses for it, and nothing in the record or in the lab's own code changes for it."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from strata.api import lab_words as W
from tests.test_v13_lab_app_api import _client, lab  # noqa: F401  (the fixture: one investigation on made-up bars)

PUBLISHED = Path(__file__).resolve().parents[2] / "docs" / "v13_evidence" / "lab" / "LEADERBOARD.json"


def _published() -> list[dict]:
    d = json.loads(PUBLISHED.read_text())
    return [{**r, "classification": r["class"], "classification_reasons": [r["why"]]} for r in d["findings"]]


def test_every_published_idea_has_a_plain_reason_and_a_verdict():
    rows = _published()
    assert len(rows) == 190
    for r in rows:
        said = W.said(r)
        assert said["why"], r["id"]
        assert all(w["key"] != "other" for w in said["why"]), (r["id"], said["why"])
        assert said["verdict_words"] and said["verdict"] in {"failed", "open", "lead", "promising", "held"}
        # the record's own sentence is kept beside the plain one, letter for letter
        assert [w["written"] for w in said["why"]] == [str(x) for x in r["classification_reasons"]]


@pytest.mark.parametrize("query, wanted", [("QQQ noise band", "qqq-noise-band"), ("relative volume pair", "relvol"), ("iron fly", "ironfly"), ("first candle", "firstcandle"), ("0dte", "0dte")])
def test_an_idea_is_found_by_the_name_the_research_report_uses(query, wanted):
    hits = [r["id"].lower() for r in _published() if W.found(query, W.haystack(r))]
    assert any(wanted in h for h in hits), hits
    assert len(hits) <= 10, hits  # of 190: it narrows the list, it does not just return it


def test_a_short_code_is_read_in_a_name_and_not_in_a_sentence():
    d = {"id": "fam-X-gap-down", "family": "gap-down", "hypothesis": "Overnight sellers are absorbed by the close or fail."}
    hay = W.haystack(d)
    assert W.found("gap down", hay) and W.found("overnight gap", hay)
    assert not W.found("orb", hay)            # "absorbed" holds the letters, not the word
    assert not W.found("opening range", hay)  # the "or" of the sentence is not the code of an opening range


def test_a_chance_is_said_as_a_count():
    # worked by hand: 0.24 is 24 in 100; 0.004 is 4 in 1,000; 0.0004 rounds to nothing in 1,000, so it is "less than 1"
    assert W._often(0.24) == "about 24 times in 100"
    assert W._often(0.01) == "about 1 time in 100"
    assert W._often(0.004) == "about 4 times in 1,000"
    assert W._often(0.0004) == "less than 1 time in 1,000"


@pytest.mark.parametrize("written, key, piece", [
    ("indistinguishable from zero on development (one-sided bootstrap p = 0.24)", "luck", "about 24 times in 100"),
    ("not significant after the family-wise correction (SPA p = 0.0400)", "search", "about 4 times in 100"),
    ("12 trades on development (fewer than 100)", "few", "only 12 trades"),
    ("1 trades on development (fewer than 100)", "few", "only 1 trade in"),
    ("not positive on development after costs", "loss", "lost money after costs"),
    ("validation has the opposite sign", "later", "lost money in the later ones"),
    ("a sentence nobody has written before", "other", "a sentence nobody has written before"),
])
def test_each_written_reason_says_the_same_thing_plainly(written, key, piece):
    (got,) = W.why([written])
    assert got["key"] == key and piece in got["text"] and got["written"] == written


def test_an_old_engine_is_named_and_nothing_is_claimed_about_it():
    s = "OFFICER JUDGMENT: PROVISIONAL: run on the options engine 7.2.1; not run again"
    assert W.old_engine([s]) == "7.2.1" and W.old_engine(["not positive on development after costs"]) is None
    (got,) = W.why([s])
    assert "7.2.1" in got["text"] and "nothing is decided" in got["text"]


def test_the_list_is_searched_by_everyday_words_and_each_row_carries_them(monkeypatch, lab):  # noqa: F811
    c = _client(monkeypatch, lab)
    both = c.get("/api/lab/findings").json()["findings"]
    assert len(both) == 2 and all(f["why"] and f["verdict_words"] and f["find"] for f in both)
    # "orb" is how the record writes it; "opening range breakout" is what a person types
    for typed in ("opening range breakout", "OPENING range", "orb"):
        got = c.get("/api/lab/findings", params={"search": typed}).json()["findings"]
        assert [f["id"] for f in got] == [f"{lab.inv}-orb"], typed
    assert c.get("/api/lab/findings", params={"search": "iron condor"}).json()["findings"] == []


def test_the_page_is_told_the_years_of_each_step(monkeypatch, lab):  # noqa: F811
    years = _client(monkeypatch, lab).get("/api/lab/summary").json()["years"]
    assert list(years) == ["development", "validation", "holdout"]
    assert years["development"][1] < years["validation"][0] <= years["validation"][1] < years["holdout"][0]


def test_the_words_live_outside_the_labs_fingerprinted_folder():
    # lab/registry.py stamps every evaluation with a hash over strata/lab/*.py: a change of words must not look like a change of the lab
    assert Path(W.__file__).parent.name == "api"


def test_an_ideas_verdict_is_said_in_words_and_an_untested_one_has_none():
    assert W.verdict("Rejected") == ("failed", "Did not hold up")
    assert W.verdict("Promising but unvalidated")[0] == "promising"
    assert W.verdict(None) == (None, "Written down, not tested")
    assert W.verdict("A class of a later version") == ("open", "A class of a later version")
