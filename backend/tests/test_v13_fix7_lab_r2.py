"""Users r2 on the /discover page's routes (strata.api.lab_api, strata.lab.investigate), on SYNTHETIC records:
- A15: a record merged from a team's registry stores no session calendar for its validation; its running total was drawn against
  session numbers read as Unix seconds ("31 Dec 1969"). The lab's data cache of the same fingerprint gives the split's dates.
- A16: an investigation started on a merged program record (read, never written) showed "not concluded yet"; a family asked for
  there is refused before any calculation, recorded with its pre-registration and the reason, and the routes say so.
- C1: the summary, the list and a finding are kept per state of the lab's files and calculated again when a file changes."""
from __future__ import annotations

import json
import os

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strata.api import lab_api
from strata.lab import investigate as I
from strata.lab import protocol as P
from strata.lab import tools as T
from tests.test_v13_lab_app_investigation import GAP, GAP_GRID, WORDS, synthetic_data


def _client(monkeypatch, lab) -> TestClient:
    monkeypatch.setattr(lab_api, "_lab", lambda: lab)
    app = FastAPI()
    app.include_router(lab_api.router)
    return TestClient(app)


# ----------------------------------------------------------------------------- A15: dates of a split without a stored calendar
def _cache_calendar(data_dir, fp: str, dates: np.ndarray) -> None:
    folder = data_dir / "cache" / "lab" / fp
    folder.mkdir(parents=True)
    np.savez(folder / "calendar.npz", dates=dates.astype("datetime64[D]").astype(np.int64), n_minutes=np.full(dates.size, 390), vix_prev=np.zeros(dates.size))


def test_a_split_without_a_stored_calendar_takes_its_dates_from_the_lab_data_cache_with_the_embargo(tmp_path):
    days = np.arange(np.datetime64("2021-12-01"), np.datetime64("2022-03-01"))
    days = days[np.is_busday(days)]  # synthetic weekday calendar
    _cache_calendar(tmp_path, "abc123", days)
    lab = I.Lab(tmp_path / "lab")
    got = lab.calendar("abc123", "validation")
    want = [str(d) for d in days[P.split_mask(days, "validation")]]
    assert got == want and got[0] > "2022-01-03"  # the first sessions of validation are the embargo
    assert len([d for d in days if np.datetime64("2022-01-03") <= d]) - len(got) == P.EMBARGO_SESSIONS
    assert lab.calendar("abc123", "development") == [str(d) for d in days if d <= np.datetime64("2021-12-31")]
    assert lab.calendar("other", "validation") is None and lab.calendar("", "validation") is None
    # a calendar the lab stored for the split wins over the cache
    (lab.root / "calendars").mkdir(parents=True)
    (lab.root / "calendars" / "abc123-validation.json").write_text(json.dumps(["2022-02-01"]))
    assert lab.calendar("abc123", "validation") == ["2022-02-01"]


# ----------------------------------------------------------------------------- A16: a record that cannot be added to
@pytest.fixture()
def merged(tmp_path):
    lab = I.Lab(tmp_path / "lab", data=synthetic_data())
    inv = T.call(lab, "lab_start", {"question": "Does SPY give back a strong first hour late in the day?", "title": "giveback"})["investigation"]
    (lab.root / "program.json").write_text(json.dumps({"merged": "synthetic test", "sources": []}))  # what `python -m strata.lab merge` writes
    lab.inv = inv
    return lab


def test_an_investigation_on_a_merged_record_with_no_family_is_reported_refused_not_pending(monkeypatch, merged):
    c = _client(monkeypatch, merged)
    d = c.get(f"/api/lab/investigations/{merged.inv}").json()
    assert d["conclusion"] is None and d["families"] == []
    assert d["refused"] and "can be read but not added to" in d["refused"]["reason"] and d["read_only"] == d["refused"]["reason"]
    row = next(r for r in c.get("/api/lab/investigations").json()["investigations"] if r["id"] == merged.inv)
    assert row["refused"] == d["refused"]["reason"] and row["concluded"] is False
    assert c.get("/api/lab/summary").json()["read_only"] == d["read_only"]


def test_a_family_asked_for_on_a_merged_record_is_refused_before_any_calculation_and_recorded_with_its_preregistration(monkeypatch, merged):
    rows_before = (merged.root / "registry.jsonl").read_bytes() if (merged.root / "registry.jsonl").exists() else b""
    out = T.call(merged, "lab_run_family", {"investigation": merged.inv, "name": "gap-down", "base": GAP, "grid": GAP_GRID, **WORDS})
    assert out["error"]["kind"] == "refused" and "can be read but not added to" in out["error"]["message"]
    after = (merged.root / "registry.jsonl").read_bytes() if (merged.root / "registry.jsonl").exists() else b""
    assert after == rows_before  # nothing was evaluated
    ev = merged.events(merged.inv)
    assert ev[-1]["event"] == "refused" and ev[-1]["name"] == "gap-down" and ev[-1]["hypothesis"] == WORDS["hypothesis"]
    assert ev[-1]["refutation"] == WORDS["refutation"] and ev[-1]["base"] == GAP and ev[-1]["time"]
    assert merged.verify(merged.inv)["intact"] is True  # the refusal is a chained line of the investigation's own record
    d = _client(monkeypatch, merged).get(f"/api/lab/investigations/{merged.inv}").json()
    assert d["refused"]["time"] == ev[-1]["time"] and [f["name"] for f in d["refused"]["families"]] == ["gap-down"]
    assert d["refused"]["families"][0]["mechanism"] == WORDS["mechanism"]
    assert json.loads((merged.folder(merged.inv) / "state.json").read_text())["refused"][0]["family"] == "gap-down"


def test_a_writable_record_is_not_read_only_and_nothing_is_called_refused(monkeypatch, tmp_path):
    lab = I.Lab(tmp_path / "lab", data=synthetic_data())
    inv = T.call(lab, "lab_start", {"question": "q", "title": "t"})["investigation"]
    c = _client(monkeypatch, lab)
    assert c.get("/api/lab/summary").json()["read_only"] is None
    d = c.get(f"/api/lab/investigations/{inv}").json()
    assert d["refused"] is None and d["read_only"] is None


# ----------------------------------------------------------------------------- C1: kept per state of the lab's files
def test_the_summary_and_the_list_are_calculated_once_per_state_of_the_lab_files(monkeypatch, tmp_path):
    lab = I.Lab(tmp_path / "lab")
    (lab.root / "findings").mkdir(parents=True)
    f = lab.root / "findings" / "x.json"
    f.write_text("{}")
    calls = {"summary": 0, "listing": 0}

    def fake_summary(lab):
        calls["summary"] += 1
        return {"n": calls["summary"]}

    def fake_listing(lab, cls=None, search=None, limit=200):
        calls["listing"] += 1
        return {"findings": [], "total": calls["listing"]}

    monkeypatch.setattr(lab_api, "summary", fake_summary)
    monkeypatch.setattr(lab_api, "listing", fake_listing)
    c = _client(monkeypatch, lab)
    assert c.get("/api/lab/summary").json() == {"n": 1} and c.get("/api/lab/summary").json() == {"n": 1}
    assert c.get("/api/lab/findings").json()["total"] == 1 and c.get("/api/lab/findings").json()["total"] == 1
    assert calls == {"summary": 1, "listing": 1}
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))  # a finding rewritten
    assert c.get("/api/lab/summary").json() == {"n": 2} and c.get("/api/lab/findings").json()["total"] == 2
    (lab.root / "registry.jsonl").write_text("\n")  # an evaluation recorded
    assert c.get("/api/lab/summary").json() == {"n": 3}
    assert c.get("/api/lab/findings?class=Rejected").json()["total"] == 3  # other arguments are another answer
