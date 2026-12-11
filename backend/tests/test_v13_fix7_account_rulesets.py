"""V13 fix 7 (review 2 S2-1): a saved rule sets file that cannot be read is never written over.

One stray comma in account/rule_sets.json (a hand edit, a sync conflict) once made the list read as "nothing saved", and the next
save replaced the whole file with the one new set: every other saved set was lost. Now the list says the file cannot be read and
names it, and saving and deleting refuse and leave the file byte for byte as it was. The rule sets here are SYNTHETIC."""
from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strata.api import account_api as A

RULES = {"starting_balance": 25000, "drawdown": {"kind": "static", "amount": 1000}}

# two saved sets and one trailing comma: not valid JSON
DAMAGED = ('{"My 50K": {"rules": {"starting_balance": 50000, "drawdown": {"kind": "static", "amount": 2000}}, "saved": "2026-12-01T00:00:00+00:00"},\n'
           ' "My 100K": {"rules": {"starting_balance": 100000, "drawdown": {"kind": "static", "amount": 3000}}, "saved": "2026-12-01T00:00:00+00:00"},}\n')


@pytest.fixture()
def store(tmp_path, monkeypatch):
    p = tmp_path / "account" / "rule_sets.json"
    monkeypatch.setattr(A, "_store", lambda: p)
    app = FastAPI()
    app.include_router(A.router)
    return TestClient(app), p


@pytest.mark.parametrize("content", [DAMAGED, "[1, 2]\n", '{"My 50K": "not a rule set"}\n', b"\xff\xfe\x00garbage"])
def test_saving_into_an_unreadable_rule_sets_file_is_refused_and_the_file_is_left_untouched(store, content):
    c, p = store
    p.parent.mkdir(parents=True)
    p.write_bytes(content.encode() if isinstance(content, str) else content)
    before = p.read_bytes()
    r = c.put("/api/account/rule-sets/New", json={"rules": RULES})
    assert r.status_code == 409
    assert r.json()["detail"].startswith("Nothing was saved") and str(p) in r.json()["detail"]
    assert p.read_bytes() == before
    assert sorted(x.name for x in p.parent.iterdir()) == ["rule_sets.json"]  # no temporary file left behind either


def test_deleting_from_an_unreadable_rule_sets_file_is_refused_and_the_file_is_left_untouched(store):
    c, p = store
    p.parent.mkdir(parents=True)
    p.write_text(DAMAGED)
    r = c.delete("/api/account/rule-sets/My 50K")
    assert r.status_code == 409
    assert r.json()["detail"].startswith("Nothing was deleted") and str(p) in r.json()["detail"]
    assert p.read_text() == DAMAGED


def test_the_list_says_the_rule_sets_file_cannot_be_read_instead_of_listing_nothing(store):
    c, p = store
    p.parent.mkdir(parents=True)
    p.write_text(DAMAGED)
    got = c.get("/api/account/rule-sets").json()
    assert got["saved"] == []
    assert str(p) in got["unreadable"] and "cannot be read" in got["unreadable"] and "line 2" in got["unreadable"]
    assert len(got["examples"]) == 3  # the examples are still offered


def test_a_missing_or_empty_file_holds_no_rule_sets_and_saving_starts_it(store):
    c, p = store
    got = c.get("/api/account/rule-sets").json()
    assert got["saved"] == [] and got["unreadable"] is None
    p.parent.mkdir(parents=True)
    p.write_text("  \n")
    assert c.put("/api/account/rule-sets/First", json={"rules": RULES}).status_code == 200
    assert list(json.loads(p.read_text())) == ["First"]
    assert c.get("/api/account/rule-sets").json()["unreadable"] is None


def test_a_readable_file_keeps_every_other_set_when_one_is_saved(store):
    c, p = store
    p.parent.mkdir(parents=True)
    p.write_text(DAMAGED.replace("},}", "}}"))  # the same two sets, valid JSON
    assert c.put("/api/account/rule-sets/New", json={"rules": RULES}).status_code == 200
    assert sorted(json.loads(p.read_text())) == ["My 100K", "My 50K", "New"]
