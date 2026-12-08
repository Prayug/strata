"""V12: fetching exactly the (session, contract) pairs a stored backtest is missing (strata.data.fill), its two routes and the
`strata fill-result` command.

The source used here is a fake one (no network): it answers every request with one made-up bar per contract and records
what it was asked. It checks the plumbing only (which pairs are asked for, that nothing stored is asked for again or
replaced, that offline mode refuses, what the routes and the job return), never what a real provider returns. The real
source's own `acquire` is used unchanged, so the index is written exactly as a real download writes it.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import polars as pl
import pytest

from strata.core import calendar as cal

M4, M5, M6, M7, M8 = date(2024, 3, 4), date(2024, 3, 5), date(2024, 3, 6), date(2024, 3, 7), date(2024, 3, 8)
RID = "0123456789ab"


def _ts(d: date, hh: int, mm: int) -> int:
    return int(datetime(d.year, d.month, d.day, hh, mm, tzinfo=cal.ET).timestamp())


def _occ(exp: date, right: str, strike: float) -> str:
    from strata.data.providers.sources import occ_symbol
    return occ_symbol("SPY", exp, right, strike)


PUT = _occ(date(2024, 3, 15), "P", 510.0)
CALL = _occ(M8, "C", 515.0)


def _trade(entry: date, exit_: date | None, exp: date, right: str, strike: float, basis: str | None = None, tid: int = 1) -> dict:
    ex = _ts(exit_, 15, 0) if exit_ else None
    return {"id": tid, "symbol": "SPY", "entry_date": entry.isoformat(), "entry_ts": _ts(entry, 10, 0), "exit_ts": ex,
            "legs": [{"id": "leg", "kind": "option", "right": right, "strike": strike, "expiration": exp.isoformat(), "side": "buy", "contracts": 1,
                      "price_source": "trade_print", "exit_ts": ex, "exit_basis": basis}]}


def _record(trades: list[dict], unresolved: list[dict] | None = None, **kw) -> dict:
    return {"result_id": RID, "kind": "backtest", "symbol": "SPY", "status": "withheld", "question": "puts held three days",
            "plan": {"kind": "backtest", "symbol": "SPY"}, "_trades": trades, "_unresolved": unresolved or [], **kw}


def _bar(d: date, occ: str) -> dict:
    from strata.data.providers.sources import parse_occ
    _, exp, right, strike = parse_occ(occ)
    return {"ts": datetime.fromtimestamp(_ts(d, 10, 0), timezone.utc), "occ": occ, "expiration": exp, "strike": strike, "right": right,
            "open": 1.0, "high": 1.1, "low": 0.9, "close": 1.05, "volume": 3, "trade_count": 1, "vwap": 1.0}


def _seed(store, provider: str, pairs: list[tuple[date, str]]) -> None:
    """Pairs stored the way a download stores them: bars and index rows."""
    from strata.data.providers.sources import parse_occ
    from strata.data.store import TRADE_SCHEMA
    bars = pl.DataFrame([_bar(d, o) for d, o in pairs], schema=TRADE_SCHEMA)
    rows = []
    for d, o in pairs:
        _, exp, right, strike = parse_occ(o)
        rows.append({"date": d, "occ": o, "expiration": exp, "strike": strike, "right": right, "bars": 1, "status": "ok", "pages": 1,
                     "fetched_at": datetime(2024, 1, 1, tzinfo=timezone.utc), "window": "09:30-16:00 ET"})
    store.write_option_bars("SPY", provider, bars, rows, None, source="seeded by the test")


def _fake_class():
    from strata.data.providers import sources as S
    from strata.data.store import TRADE_SCHEMA

    class FakeSource(S.OptionBarSource):
        name, label, tier = "fakeprov", "Fake option trades (no network)", "free_key"
        rate = 1000.0

        def __init__(self, store, ok: bool = True):
            super().__init__(store)
            self.ok, self.asked = ok, []

        def available(self):
            return (self.ok, "key configured" if self.ok else "connect an account first")

        def bars_window(self, today=None):
            return date(2024, 1, 2), date(2024, 12, 31)

        def fetch_batch(self, client, sym, contracts, sessions):
            d = sessions[0]
            self.asked += [(d, c.occ) for c in contracts]
            return pl.DataFrame([_bar(d, c.occ) for c in contracts], schema=TRADE_SCHEMA), {(d, c.occ): "ok" for c in contracts}, 1
    return FakeSource


@pytest.fixture
def store(tmp_path, monkeypatch):
    from strata.config import get_settings, override_settings
    from strata.data.store import MarketStore
    monkeypatch.delenv("STRATA_OFFLINE", raising=False)
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    st = MarketStore()
    yield st
    override_settings(data_dir=old)


# ----------------------------------------------------------------------------- the pairs
def test_a_trade_held_over_three_sessions_needs_its_contract_on_each_of_them(store):
    from strata.data import fill as F
    rec = _record([_trade(M4, M6, date(2024, 3, 15), "P", 510.0)])
    assert F.needed_pairs(rec) == [(M4, PUT), (M5, PUT), (M6, PUT)]
    _seed(store, "fakeprov", [(M4, PUT)])
    assert F.missing_pairs(rec, store) == [(M5, PUT), (M6, PUT)]
    s = F.summary(rec, store)
    assert (s["pairs_needed"], s["pairs_missing"], s["trades_affected"], s["sessions"], s["contracts"]) == (3, 2, 1, 2, 1)
    assert s["missing"] == [["2024-03-05", PUT], ["2024-03-06", PUT]]


def test_a_settled_leg_runs_to_its_expiration_and_a_trade_without_an_exit_stops_where_the_index_ends(store):
    from strata.data import fill as F
    settled = _trade(M6, M8, M8, "C", 515.0, basis="expiration_value")
    open_ = _trade(M4, None, M8, "C", 515.0, tid=2)
    rec = _record([settled], [open_])
    _seed(store, "fakeprov", [(M4, CALL), (M5, CALL), (M6, CALL)])
    idx = store.option_bar_index("SPY")
    assert F.trade_pairs(settled, "SPY", None) == [(M6, CALL), (M7, CALL), (M8, CALL)]
    assert F.trade_pairs(open_, "SPY", idx["date"].max()) == [(M4, CALL), (M5, CALL), (M6, CALL)], "not past the last stored session"
    assert F.needed_pairs(rec, idx) == [(M4, CALL), (M5, CALL), (M6, CALL), (M7, CALL), (M8, CALL)]
    assert F.missing_pairs(rec, store) == [(M7, CALL), (M8, CALL)]
    assert F.summary(rec, store)["trades_affected"] == 1


def test_the_records_own_list_is_used_when_whole_and_still_checked_against_the_index(store):
    from strata.data import fill as F
    other = _occ(date(2024, 3, 15), "C", 520.0)
    rec = _record([_trade(M4, M6, date(2024, 3, 15), "P", 510.0)],
                  coverage={"pairs_needed": 4, "pairs_missing": 2, "trades_affected": 1, "missing": [["2024-03-05", PUT], ["2024-03-05", other]], "truncated": False})
    _seed(store, "fakeprov", [(M5, other)])
    assert F.missing_pairs(rec, store) == [(M5, PUT)], "the engine's list, less what is stored now"
    rec["coverage"]["truncated"] = True
    assert F.missing_pairs(rec, store) == [(M4, PUT), (M5, PUT), (M6, PUT)], "a truncated list is not trusted: recomputed"


# ----------------------------------------------------------------------------- the fetch
def test_only_missing_pairs_are_fetched_and_a_stored_pair_is_neither_asked_for_nor_rewritten(store):
    from strata.data import fill as F
    fake = _fake_class()(store)
    _seed(store, "fakeprov", [(M4, PUT)])
    before = store.option_bar_index("SPY").filter(pl.col("date") == M4).to_dicts()
    rec = _record([_trade(M4, M6, date(2024, 3, 15), "P", 510.0)])
    est = F.estimate(store, "SPY", F.needed_pairs(rec), source=fake)
    assert est["possible"] and est["why_not"] is None and est["pairs"] == 3 and est["pairs_to_fetch"] == 2 and est["requests"] == 2 and fake.asked == []
    rep = F.fill(store, "SPY", F.needed_pairs(rec), source=fake)
    assert sorted(fake.asked) == [(M5, PUT), (M6, PUT)], "the stored pair is never asked for"
    assert (rep["pairs_ok"], rep["pairs_already_stored"], rep["pairs_failed"]) == (2, 1, 0)
    idx = store.option_bar_index("SPY")
    assert idx.height == 3 and idx.filter(pl.col("date") == M4).to_dicts() == before, "the stored pair's row is untouched"
    assert F.missing_pairs(rec, store) == []
    fake.asked.clear()
    again = F.fill(store, "SPY", F.needed_pairs(rec), source=fake)
    assert fake.asked == [] and again["pairs_already_stored"] == 3 and again["requests"] == 0


def test_offline_mode_refuses_with_a_plain_sentence_and_asks_nothing(store, monkeypatch):
    from strata.data import fill as F
    fake = _fake_class()(store)
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    est = F.estimate(store, "SPY", [(M5, PUT)], source=fake)
    assert not est["possible"] and "offline mode" in est["why_not"]
    with pytest.raises(F.FillRefused, match="offline mode") as e:
        F.fill(store, "SPY", [(M5, PUT)], source=fake)
    assert e.value.kind == "offline" and fake.asked == [] and store.option_bar_index("SPY").is_empty()


def test_no_credentials_or_a_session_outside_the_window_is_not_possible(store):
    from strata.data import fill as F
    fake = _fake_class()(store, ok=False)
    est = F.estimate(store, "SPY", [(M5, PUT)], source=fake)
    assert not est["possible"] and "connect an account first" in est["why_not"]
    with pytest.raises(F.FillRefused, match="connect an account first"):
        F.fill(store, "SPY", [(M5, PUT)], source=fake)
    old = F.estimate(store, "SPY", [(date(2023, 6, 1), PUT)], source=_fake_class()(store))
    assert not old["possible"] and old["outside_window"] == 1 and "2024-01-02" in old["why_not"]


def test_the_stored_symbols_source_is_chosen_and_an_unknown_one_is_refused(store):
    from strata.data import fill as F
    _seed(store, "import", [(M4, PUT)])
    src, why = F.choose_source(store, "SPY")
    assert src is None and "'import'" in why


# ----------------------------------------------------------------------------- what is stored
def test_stored_expirations_groups_the_index_by_days_to_expiration(store):
    from strata.data import fill as F
    assert F.stored_expirations(store, "SPY")["days_to_expiration"] == []
    _seed(store, "fakeprov", [(M8, CALL), (M7, CALL), (M4, CALL), (M8, _occ(M8, "P", 515.0)), (M4, PUT), (M5, PUT)])
    se = F.stored_expirations(store, "spy")
    assert (se["first_session"], se["last_session"], se["pairs"]) == ("2024-03-04", "2024-03-08", 6)
    assert [(r["days"], r["sessions"], r["contracts"]) for r in se["days_to_expiration"]] == [(0, 1, 2), (1, 1, 1), (4, 1, 1), (10, 1, 1), (11, 1, 1)]


# ----------------------------------------------------------------------------- the routes and the job
@pytest.fixture
def api(store, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from strata.api import db
    from strata.api import plan_api as PA
    from strata.api.app import app
    from strata.data import fill as F
    db.init_db()
    fake = _fake_class()(store)
    monkeypatch.setattr(F, "choose_source", lambda st, sym: (fake, None))
    _seed(store, "fakeprov", [(M4, PUT)])
    res = tmp_path / "plan_results"
    res.mkdir()
    (res / f"{RID}.json").write_text(json.dumps(_record([_trade(M4, M6, date(2024, 3, 15), "P", 510.0)])))
    (res / "aaaaaaaaaaaa.json").write_text(json.dumps({"result_id": "aaaaaaaaaaaa", "kind": "study", "plan": {"kind": "study"}}))
    (res / "bbbbbbbbbbbb.json").write_text(json.dumps({**_record([_trade(M4, M4, date(2024, 3, 15), "P", 510.0)]), "result_id": "bbbbbbbbbbbb"}))
    reruns, jobs = [], []

    def rerun(rec, st):
        reruns.append({"plan": rec["plan"], "question": rec.get("question")})
        return {"result_id": "fedcba987654", "status": "confirmed"}

    def launch(result_id, title):
        jobs.append(F.run_job({"result_id": result_id}, None, None, store))  # inline here; a worker process of the job manager in the application
        return "job000000001"
    monkeypatch.setattr(F, "rerun", rerun)
    monkeypatch.setattr(PA, "_launch_fill", launch)
    c = TestClient(app)
    c.fake, c.reruns, c.jobs, c.app_store = fake, reruns, jobs, store
    return c


def test_the_missing_route_says_what_is_missing_and_downloads_nothing(api):
    r = api.get(f"/api/plan/results/{RID}/missing")
    assert r.status_code == 200, r.text
    b = r.json()
    assert (b["pairs_missing"], b["trades_affected"], b["pairs_needed"]) == (2, 1, 3)
    assert b["estimate"]["possible"] and b["estimate"]["requests"] == 2 and b["estimate"]["source"] == "fakeprov"
    assert b["what"].startswith("Recorded prices are missing for 2 contract-days (one option contract on one trading day): 1 contract over "
                                "2 sessions, which 1 trade of this backtest was held through.")
    assert b["job"] is None
    assert api.fake.asked == []


def test_the_routes_refuse_a_study_a_result_with_nothing_missing_and_an_unknown_id(api):
    for path in ("missing", "fill"):
        call = api.get if path == "missing" else api.post
        r = call(f"/api/plan/results/aaaaaaaaaaaa/{path}")
        assert r.status_code == 422 and "not a backtest" in r.json()["detail"]
        r = call(f"/api/plan/results/bbbbbbbbbbbb/{path}")
        assert r.status_code == 409 and r.json()["detail"].startswith("Nothing is missing for result bbbbbbbbbbbb")
        assert call(f"/api/plan/results/cccccccccccc/{path}").status_code == 404
    assert api.fake.asked == [] and api.jobs == []


def test_the_fill_route_starts_a_job_that_fetches_then_runs_the_stored_plan_again(api):
    r = api.post(f"/api/plan/results/{RID}/fill")
    assert r.status_code == 200, r.text
    assert r.json()["id"] == "job000000001" and r.json()["pairs_missing"] == 2
    (out,) = api.jobs
    assert sorted(api.fake.asked) == [(M5, PUT), (M6, PUT)]
    assert out["fetched"]["pairs_ok"] == 2 and out["fetched"]["pairs_already_stored"] == 0 and out["pairs_missing_after"] == 0
    assert (out["result_id"], out["status"]) == ("fedcba987654", "confirmed")
    assert api.reruns == [{"plan": {"kind": "backtest", "symbol": "SPY"}, "question": "puts held three days"}]
    assert "secret" not in json.dumps(out["fetched"]).lower()
    assert api.post(f"/api/plan/results/{RID}/fill").status_code == 409, "nothing is missing any more"


def test_the_fill_route_refuses_in_offline_mode_before_any_job_starts(api, monkeypatch):
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    r = api.post(f"/api/plan/results/{RID}/fill")
    assert r.status_code == 409 and "offline mode" in r.json()["detail"] and api.jobs == [] and api.fake.asked == []
    g = api.get(f"/api/plan/results/{RID}/missing").json()
    assert not g["estimate"]["possible"] and "offline mode" in g["what"]


def test_another_machine_is_refused_by_the_new_routes(api, monkeypatch):
    from fastapi.testclient import TestClient

    from strata.api.app import app
    monkeypatch.delenv("STRATA_API_TOKEN", raising=False)
    remote = TestClient(app, client=("203.0.113.9", 50000))
    assert remote.get(f"/api/plan/results/{RID}/missing").status_code == 403
    assert remote.post(f"/api/plan/results/{RID}/fill").status_code == 403 and api.jobs == []


def test_the_run_again_is_the_toolkits_own_with_the_stored_record(store, monkeypatch):
    from strata.ai import toolagent as TA
    from strata.data import fill as F
    calls = []

    class Kit:
        def run_again(self, record):
            calls.append(record)
            return {"result_id": "111111111111", "status": "withheld"}
    monkeypatch.setattr(TA, "toolkit", lambda st=None: Kit())
    rec = _record([])
    assert F.rerun(rec, store) == {"result_id": "111111111111", "status": "withheld"}
    assert calls == [rec], "the stored plan and question, and the id the new result will name"


# ----------------------------------------------------------------------------- one fetch at a time
class _Jobs:
    """A stand-in for the application's job manager: it only remembers what was submitted."""

    def __init__(self):
        self.state, self.submitted = {}, []

    def submit(self, rid, kind, payload):
        self.state[rid] = {"status": "queued"}
        self.submitted.append(rid)

    def snapshot(self, rid):
        return self.state.get(rid)


def test_two_requests_at_once_start_one_job_and_no_job_starts_without_a_runner(store, monkeypatch):
    """`_start_fill_job` itself (the route tests above replace it): "is one running?" and "start one" are one step."""
    import threading
    import time

    from fastapi import HTTPException

    from strata.api import app as appmod, db
    from strata.api import plan_api as PA
    db.init_db()
    jobs = _Jobs()
    monkeypatch.setattr(appmod, "jobs", jobs)
    monkeypatch.setattr(PA, "_FILLING", {})
    real = db.create_run

    def slow(kind, title, payload):
        time.sleep(0.2)  # widen the window between the check and the start
        return real(kind, title, payload)
    monkeypatch.setattr(db, "create_run", slow)
    out = []

    def go():
        try:
            out.append(PA._start_fill_job(RID, "fetch"))
        except HTTPException as e:
            out.append(e)
    ts = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    started = [x for x in out if isinstance(x, str)]
    refused = [x for x in out if isinstance(x, HTTPException)]
    assert len(started) == 1 and jobs.submitted == started, "one job, whichever request came first"
    assert len(refused) == 1 and refused[0].status_code == 409 and "already being fetched" in refused[0].detail
    with pytest.raises(HTTPException) as e:
        PA._start_fill_job(RID, "fetch")
    assert e.value.status_code == 409
    jobs.state[started[0]]["status"] = "done"
    assert PA._start_fill_job(RID, "fetch") != started[0] and len(jobs.submitted) == 2, "a finished job is no longer in the way"
    monkeypatch.setattr(appmod, "jobs", None)
    with pytest.raises(HTTPException) as e:
        PA._start_fill_job("bbbbbbbbbbbb", "fetch")
    assert e.value.status_code == 503 and len(jobs.submitted) == 2


def test_the_job_and_the_command_cannot_fetch_for_the_same_result_at_once(store, tmp_path, monkeypatch):
    """The lock that holds across processes: while one fetch for a result is under way, another is refused with a sentence."""
    from strata.data import fill as F
    fake = _fake_class()(store)
    monkeypatch.setattr(F, "choose_source", lambda st, sym: (fake, None))
    (tmp_path / "plan_results").mkdir()
    (tmp_path / "plan_results" / f"{RID}.json").write_text(json.dumps(_record([_trade(M4, M5, date(2024, 3, 15), "P", 510.0)])))
    with F.one_at_a_time(RID):
        with pytest.raises(F.FillRefused, match="already being fetched by another job") as e:
            F.run_job({"result_id": RID}, None, None, store)
        assert e.value.kind == "busy" and fake.asked == []
        with F.one_at_a_time("bbbbbbbbbbbb"):
            pass  # another result is not held up
    monkeypatch.setattr(F, "rerun", lambda rec, st: {"result_id": "fedcba987654", "status": "confirmed"})
    assert F.run_job({"result_id": RID}, None, None, store)["result_id"] == "fedcba987654", "free again once the first has ended"


# ----------------------------------------------------------------------------- a fetch that is stopped part-way
def test_a_fetch_stopped_part_way_judges_and_commits_what_it_wrote(store, monkeypatch):
    """Stop arrives after the first of two requests: the first session's pair is stored, and its session is judged and the
    manifest committed as for a download that finished (before, both were skipped, and no later fetch judged that session)."""
    from strata.data import fill as F
    from strata.data import quality as Q
    from strata.data.providers import sources as S
    fake = _fake_class()(store)
    judged, commits = [], []
    real_assess, real_finish = Q.assess_trade_sessions, S._finish
    monkeypatch.setattr(Q, "assess_trade_sessions", lambda st, key, days=None: (judged.append(list(days)), real_assess(st, key, days))[1])
    monkeypatch.setattr(S, "_finish", lambda st, sym: (commits.append(sym), real_finish(st, sym))[1])
    with pytest.raises(S.Cancelled):
        F.fill(store, "SPY", [(M5, PUT), (M6, PUT)], should_cancel=lambda: len(fake.asked) >= 1, source=fake)
    assert fake.asked == [(M5, PUT)], "the second request was never made"
    assert store.option_bar_index("SPY")["date"].to_list() == [M5]
    assert judged == [[M5]] and commits == ["SPY"], "what was written is judged and committed, and only that"
    # a download that finishes still judges every session it set out to fetch, once
    judged.clear(), commits.clear()
    rep = F.fill(store, "SPY", [(M5, PUT), (M6, PUT)], source=fake)
    assert rep["pairs_ok"] == 1 and rep["pairs_already_stored"] == 1 and judged == [[M6]] and commits == ["SPY"]


# ----------------------------------------------------------------------------- when the prices are stored already
STORED = "dddddddddddd"


def _stored_since(api, tmp_path) -> None:
    """A result that was calculated with a contract-day missing, which is stored now (fetched since)."""
    rec = {**_record([_trade(M4, M4, date(2024, 3, 15), "P", 510.0)]), "result_id": STORED,
           "coverage": {"pairs_needed": 1, "pairs_missing": 1, "trades_affected": 1, "missing": [["2024-03-04", PUT]], "truncated": False}}
    (tmp_path / "plan_results" / f"{STORED}.json").write_text(json.dumps(rec))


def test_prices_stored_since_offer_the_run_again_and_then_lead_to_the_new_result(api, tmp_path):
    """After a fetch whose re-run failed (or prices that arrived another way) nothing is missing any more. Before, both routes
    answered "nothing is missing" and the plan could not be run again from the result's page or the command."""
    from strata.data import fill as F
    _stored_since(api, tmp_path)
    b = api.get(f"/api/plan/results/{STORED}/missing")
    assert b.status_code == 200, b.text
    b = b.json()
    assert (b["pairs_missing"], b["stored_since"], b["run_again_as"], b["can_run_again"], b["estimate"]) == (0, True, None, True, None)
    assert b["what"] == "The prices this result was missing are stored now, but the plan has not been run again since."
    r = api.post(f"/api/plan/results/{STORED}/fill")
    assert r.status_code == 200, r.text
    assert api.jobs[-1] == {"fetched": {}, "pairs_missing_before": 0, "pairs_missing_after": 0, "result_id": "fedcba987654", "status": "confirmed"}
    assert api.fake.asked == [], "nothing is asked of the provider: the plan alone runs again"
    # the new result names this one (the real toolkit writes this; the stand-in re-run of this fixture does not)
    (tmp_path / "plan_results" / "fedcba987654.head.json").write_text(json.dumps(
        {"result_id": "fedcba987654", "kind": "backtest", "status": "confirmed", "created": "2026-12-07T10:00:00+00:00",
         "origin": {"via": "website", "conversation": None, "run_again_from": STORED}}))
    b = api.get(f"/api/plan/results/{STORED}/missing").json()
    assert b["run_again_as"] == {"result_id": "fedcba987654", "status": "confirmed", "created": "2026-12-07T10:00:00+00:00"}
    assert b["can_run_again"] is False and "was run again" in b["what"] and "fedcba987654" in b["what"]
    n = len(api.jobs)
    r = api.post(f"/api/plan/results/{STORED}/fill")
    assert r.status_code == 409 and "fedcba987654" in r.json()["detail"] and len(api.jobs) == n, "it is not run a second time from here"
    with pytest.raises(F.FillRefused) as e:
        F.run_job({"result_id": STORED}, None, None, api.app_store)
    assert e.value.kind == "run_again"


def test_a_run_again_that_fails_says_so_and_can_be_tried_again(api, tmp_path, monkeypatch):
    from strata.data import fill as F
    _stored_since(api, tmp_path)
    monkeypatch.setattr(F, "rerun", lambda rec, st: {"error": {"kind": "limit", "message": "The folder of results is full."}})
    assert api.post(f"/api/plan/results/{STORED}/fill").status_code == 200
    assert api.jobs[-1]["status"] == "error" and api.jobs[-1]["message"] == "The plan could not be run again: The folder of results is full."
    assert api.get(f"/api/plan/results/{STORED}/missing").json()["can_run_again"] is True, "still offered"


def test_the_command_runs_a_result_again_when_its_prices_are_stored_and_says_which_result_it_became(store, tmp_path, monkeypatch, capsys):
    from strata import cli
    from strata.ai import toolagent as TA
    from strata.data import fill as F
    monkeypatch.setenv("STRATA_INSTANCE_GUARD", "0")
    _seed(store, "fakeprov", [(M4, PUT)])
    (tmp_path / "plan_results").mkdir()

    class Kit:
        origin = {"via": "website", "conversation": None}

        def run_again(self, record):
            return {"result_id": "fedcba987654", "status": "confirmed"}
    kit = Kit()
    monkeypatch.setattr(TA, "toolkit", lambda st=None: kit)
    _stored_since(None, tmp_path)
    with pytest.raises(SystemExit) as e:
        cli.main(["--data-dir", str(tmp_path), "fill-result", STORED])
    out = capsys.readouterr().out
    assert e.value.code == 0 and out.startswith("The prices this result was missing are stored now, but the plan has not been run again since.")
    assert '"result_id": "fedcba987654"' in out and kit.origin == {"via": "command_line", "conversation": None}
    (tmp_path / "plan_results" / "fedcba987654.head.json").write_text(json.dumps(
        {"result_id": "fedcba987654", "status": "withheld", "created": "2026-12-07T10:00:00+00:00", "origin": {"run_again_from": STORED}}))
    cli.main(["--data-dir", str(tmp_path), "fill-result", STORED])
    out = capsys.readouterr().out
    assert "the plan was run again: its result is withheld again, under the id fedcba987654" in out and "report:" not in out


def test_the_applications_task_table_runs_the_fetch_and_closes_its_toolkit(monkeypatch):
    """The fetch is an ordinary job kind of the application (`strata.api.tasks.execute`): it is routed to `run_job`, and the
    toolkit the re-run built in the job's process is closed whether the job ends well or not."""
    from strata.ai import toolagent as TA
    from strata.api import tasks as T
    from strata.data import fill as F
    closed = []
    monkeypatch.setattr(TA, "close_toolkit", lambda: closed.append(1))
    monkeypatch.setattr(F, "run_job", lambda p, progress, should_cancel: {"ran": p})
    assert T.execute("r1", F.JOB_KIND, {"result_id": RID}, lambda *a: None, lambda: False) == {"ran": {"result_id": RID}}
    assert closed == [1]

    def boom(p, progress, should_cancel):
        raise RuntimeError("the source failed")
    monkeypatch.setattr(F, "run_job", boom)
    with pytest.raises(RuntimeError, match="the source failed"):
        T.execute("r2", F.JOB_KIND, {"result_id": RID}, lambda *a: None, lambda: False)
    assert closed == [1, 1]
    with pytest.raises(ValueError, match="unknown job kind"):
        T.execute("r3", "no_such_kind", {}, lambda *a: None, lambda: False)


def test_the_cli_prints_the_estimate_and_stops_with_estimate_only(store, tmp_path, monkeypatch, capsys):
    from strata import cli
    from strata.data import fill as F
    monkeypatch.setenv("STRATA_INSTANCE_GUARD", "0")
    monkeypatch.setattr(F, "choose_source", lambda st, sym: (_fake_class()(st), None))
    _seed(store, "fakeprov", [(M4, PUT)])
    (tmp_path / "plan_results").mkdir()
    (tmp_path / "plan_results" / f"{RID}.json").write_text(json.dumps(_record([_trade(M4, M6, date(2024, 3, 15), "P", 510.0)])))
    cli.main(["--data-dir", str(tmp_path), "fill-result", RID, "--estimate-only"])
    out = capsys.readouterr().out
    assert out.startswith("Recorded prices are missing for 2 contract-days") and '"possible": true' in out
    assert store.option_bar_index("SPY").height == 1, "nothing fetched"



# ----------------------------------------------------------------------------- end to end, with the real toolkit
def test_a_real_fetch_and_run_again_makes_a_new_result_that_names_the_old_one_and_leaves_it_as_it_was(tmp_path, monkeypatch):
    """On a small made-up store, with the real toolkit, engine and checks (only the provider is a stand-in, which serves the
    very bars the store was built from): a backtest withheld for one contract-day never downloaded is fetched and run again.
    The old result's two files are byte for byte what they were, the new result has its own id and names the old one, and
    each one's page leads to the other."""
    pytest.importorskip("strata.plan.audit")
    from strata.ai import toolagent as TA
    from strata.config import get_settings, override_settings
    from strata.data import fill as F
    from strata.data.providers import sources as S
    from strata.plan import library as L
    from strata.plan.result import plan_json
    from strata.plan.worker import Inline
    from tests import test_v11_backtest as TB
    from tests.test_v12_plan_execution import _held_a_session, _unindex
    monkeypatch.delenv("STRATA_OFFLINE", raising=False)
    old_dir = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    monkeypatch.setattr(TA, "make_runner", lambda root: Inline(root))
    try:
        st = TB.make_store(get_settings().market_dir)
        tue, wed = TB.DAYS[1], TB.DAYS[2]
        occ = S.occ_symbol("SPY", wed, "C", 500.0)
        _unindex(st, tue, occ)

        class Feed(S.OptionBarSource):
            """Serves a pair with the prints the store's own fixture gives it."""
            name, label, tier, rate = "testfeed", "The test feed (no network)", "free_key", 1000.0
            asked: list = []

            def available(self):
                return True, "no key needed"

            def bars_window(self, today=None):
                return TB.DAYS[0], TB.DAYS[-1]

            def fetch_batch(self, client, sym, contracts, sessions):
                d = sessions[0]
                Feed.asked += [(d, c.occ) for c in contracts]
                rows = [{"ts": datetime.fromtimestamp(TB.et_epoch(d, f"{(m - 1) // 60:02d}:{(m - 1) % 60:02d}"), tz=timezone.utc), "occ": c.occ,
                         "expiration": c.expiration, "strike": c.strike, "right": c.right, "volume": 10,
                         **{k: TB.option_price(d, m, c.strike, c.right, c.expiration) for k in ("open", "high", "low", "close")}}
                        for c in contracts for m in TB.PRINTS]
                return pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))), {(d, c.occ): "ok" for c in contracts}, 1
        monkeypatch.setattr(F, "choose_source", lambda store, sym: (Feed(store), None))
        first = TA.toolkit(st).call("run_backtest", {"plan": plan_json(_held_a_session()), "question": "a call held over one session"})
        old = first["result_id"]
        assert first["status"] == "withheld" and first["missing_prices"]["contract_days"] == 1, first
        folder = tmp_path / "plan_results"
        before = {f.name: f.read_bytes() for f in folder.glob(f"{old}*")}
        assert sorted(before) == [f"{old}.head.json", f"{old}.json"]
        out = F.run_job({"result_id": old}, None, None, st)
        assert Feed.asked == [(tue, occ)], "exactly the pair that was missing"
        new = out["result_id"]
        assert new and new != old and out["pairs_missing_after"] == 0 and out["status"] == "confirmed", out
        assert {f.name: f.read_bytes() for f in folder.glob(f"{old}*")} == before, "the old result is not touched"
        head, rec = json.loads((folder / f"{new}.head.json").read_text()), json.loads((folder / f"{new}.json").read_text())
        assert head["origin"]["run_again_from"] == old and rec["origin"]["run_again_from"] == old
        assert rec["question"] == "a call held over one session" and rec["coverage"]["pairs_missing"] == 0
        assert F.standing(json.loads(before[f"{old}.json"]), st)["run_again_as"]["result_id"] == new
        assert [e["ref"] for e in L._neighbours(old)["run_again_as"]] == [f"result:{new}"] and L._neighbours(old)["run_again_from"] is None
        assert L._neighbours(new)["run_again_from"]["ref"] == f"result:{old}" and L._neighbours(new)["run_again_as"] == []
        with pytest.raises(F.FillRefused) as e:
            F.run_job({"result_id": old}, None, None, st)
        assert e.value.kind == "run_again" and Feed.asked == [(tue, occ)]
    finally:
        TA.close_toolkit()
        override_settings(data_dir=old_dir)
