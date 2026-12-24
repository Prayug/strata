"""V11 routes: research plans.

In a notebook: run, discard or import the plan waiting for the user's go-ahead (strata.ai.toolagent). Outside one: the
tools of `strata.plan.toolkit` as plain routes, so that a plan written by hand or by another program can be checked and run
the same way the research agent does it. A route never runs a plan that is not exactly the one given or stored.
"""
from __future__ import annotations

import contextlib
import threading
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse  # noqa: F401  (the type of what J returns)
from pydantic import BaseModel

from strata.api import refusals as RF
from strata.api.research_api import J

router = APIRouter()

STATUS = {"not_found": 404, "invalid_plan": 422, "invalid_arguments": 422, "unknown_tool": 422, "unsupported": 422, "unconfirmed": 409, "data_changed": 409, "busy": 503,
          "timeout": 504, "memory": 507, "disk": 507, "not_saved": 507, "limit": 422, "code_changed": 409, "stopped": 409}  # a worker whose code is not the server's refuses (review 2, R2-2)


def _store():
    from strata.data.store import MarketStore
    return MarketStore()


def _kit():
    from strata.ai.toolagent import toolkit
    return toolkit(_store())


def _agent():
    from strata.ai.toolagent import ToolAgent
    return ToolAgent(_store())


def _ai(fn):
    try:
        return J(fn())
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


def _tool(out: dict) -> JSONResponse:
    """A tool's answer as it is; a failure keeps its body and gets the status that says what kind of failure it is."""
    r = J(out)
    err = out.get("error") if isinstance(out, dict) else None
    if isinstance(err, dict):
        r.status_code = STATUS.get(str(err.get("kind")), 400)
    return r


# ----------------------------------------------------------------------------- the waiting plan of a notebook
class MessageRef(BaseModel):
    message_id: int


class ImportReq(BaseModel):
    plan: Any


@router.post("/api/ai/sessions/{sid}/plan/confirm")
def plan_confirm(sid: str, req: MessageRef):
    """Run exactly the stored JSON of the waiting plan. No model call decides anything here."""
    return _ai(lambda: {"messages": _agent().confirm(sid, req.message_id)})


@router.post("/api/ai/sessions/{sid}/plan/discard")
def plan_discard(sid: str, req: MessageRef):
    return _ai(lambda: {"messages": _agent().discard(sid, req.message_id)})


@router.post("/api/ai/sessions/{sid}/plan/import")
def plan_import(sid: str, req: ImportReq):
    """A plan written elsewhere (an object, or its JSON text) is checked; if valid it waits for the user's go-ahead."""
    return _ai(lambda: {"messages": _agent().import_plan(sid, req.plan)})


# ----------------------------------------------------------------------------- the toolkit as routes
class PlanReq(BaseModel):
    plan: Any
    question: Optional[str] = None


class RunReq(PlanReq):
    # V13 (users r1, "change and run again"): the stored result this plan was changed from, so that the new result names it in
    # its origin (`run_again_from`) and each one's page links to the other; the stored result itself is never changed
    run_again_from: Optional[str] = None
    # V14: what was changed in that result's plan, in a few short texts, kept beside the question and never in it (`origin.changes`)
    changes: Optional[list[str]] = None


@router.post("/api/plan/check")
def plan_check(req: PlanReq):
    return _tool(RF.page(_kit().call("check_plan", {"plan": req.plan})))


def _run_from(kit, plan: Any, question: Optional[str], source: str, changes: Optional[list[str]] = None, who: str = "page") -> Optional[dict]:
    """Run a plan (a study, a backtest, or either on futures) that was changed from the stored result `source`, so that the new
    result names it in its origin (`run_again_from`, with what was changed), as the toolkit's own run_again does after missing
    prices are fetched; when `source` cannot be named, the answer's `not_linked` says why and the plan is run all the same. A new
    result is stored beside any other, never over it. V13 fix9 (contract C-E): when an identical current record is stored (the
    same plan on the same data by the same engine version and code), that record is returned (`reused`) instead of
    calculating for seconds and storing a copy at a new address (the final walk: /r/f33b51e694ad, then /r/923a6edf7263, equal but
    for id and time); its own link is not rewritten, and a record made on data that changed during its run is never reused.
    None for something that is not a plan of any kind: the caller then lets the tool itself say what is wrong with it."""
    from strata.plan import toolkit as TK
    run, safely = getattr(kit, "_run", None), getattr(kit, "_safely", None)
    if run is None or safely is None or not isinstance(plan, dict) or plan.get("kind") not in ("study", "backtest", *TK.FUTURES_KINDS):
        return None

    def go():
        node, how = kit.parse(plan), {"again": source, "changes": TK._changes(changes)}
        if node.kind in TK.FUTURES_KINDS:
            return kit._run_futures(node, question, TK._uses_of(plan), **how)
        return run(node, node.kind, question, TK._uses_of(plan), reuse=True, **how)
    by = getattr(kit, "made_by", None)  # a person's button on a page, not the website's assistant (users r2 A9)
    with (by(who) if by else contextlib.nullcontext()):
        out = safely(go)
    return kit._answer(out["record"]) if "record" in out else out


def _page_answer(out: dict) -> dict:
    """The answer of a run asked from a page (contract C-E): `reused` is true when a stored identical record is returned in place
    of a new calculation, with the toolkit's sentence (`reused_note`) and when that record was made (`reused_created`). A refusal is said in
    the page's words (strata.api.refusals), not in those meant for the assistant."""
    if isinstance(out, dict) and out.get("reused") and out.get("reused") is not True:
        out = {**out, "reused": True, "reused_note": out["reused"]}
    return RF.page(out)


@router.post("/api/plan/run")
def plan_run(req: RunReq):
    plan = req.plan
    if isinstance(plan, str):
        import json
        try:
            plan = json.loads(plan)
        except ValueError:
            pass  # the tool itself says what is wrong with the text
    source = (req.run_again_from or "").strip()
    if source:
        out = _run_from(_kit(), plan, req.question, source, req.changes)
        if out is not None:
            return _tool(_page_answer(out))
    name = "run_backtest" if isinstance(plan, dict) and plan.get("kind") in ("backtest", "futures_backtest") else "run_study"
    args: dict = {"plan": plan}
    if req.question:
        args["question"] = req.question
    kit = _kit()
    with kit.made_by("page"):  # a person's button on a page, not the website's assistant (users r2 A9)
        return _tool(_page_answer(kit.call(name, args)))


# ----------------------------------------------------------------------------- V14: ready questions, without an assistant
_STORED: dict = {}  # the last answer of `starters.stored` and the state of the store it was worked out from


def _have() -> dict:
    from strata.plan import starters as ST
    store = _store()
    symbols = store.symbols()
    key = tuple((s, store.dataset_version(s)) for s in symbols)
    if _STORED.get("key") != key:
        _STORED.update(key=key, have=ST.stored(store))
    return _STORED["have"]


class ValuesReq(BaseModel):
    values: dict = {}


class QuestionReq(BaseModel):
    question: str


class BatchReq(BaseModel):
    plans: list
    labels: Optional[list[str]] = None
    question: Optional[str] = None


@router.get("/api/plan/starters")
def plan_starters():
    """The questions that can be answered as they are, from what is stored here, without any assistant."""
    from strata.plan import starters as ST
    have = _have()
    return J({"groups": ST.listing(have), "stored": have["symbols"]})


@router.post("/api/plan/starters/{starter}")
def plan_starter(starter: str, req: ValuesReq):
    """The plan (or plans) of one ready question with these fields, and the question they answer. Nothing is run."""
    from strata.plan import starters as ST
    try:
        return J(ST.build(starter, req.values, _have()))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ST.BadField as e:
        raise HTTPException(422, str(e))


@router.post("/api/plan/read")
def plan_read(req: QuestionReq):
    """The ready question a typed text is, or {"id": null}: nothing is guessed, and no assistant is asked."""
    from strata.plan import starters as ST
    from strata.api.settings import get_setting, own_clock
    return J(ST.read(req.question, _have(), own_clock(), str(get_setting("data.default_symbol") or "SPY").upper()) or {"id": None})


@router.post("/api/plan/batch")
def plan_batch(req: BatchReq):
    """Several backtests at once (what the assistant's run_backtests does), asked from a page."""
    args: dict = {"plans": req.plans, **({"labels": req.labels} if req.labels else {}), **({"question": req.question} if req.question else {})}
    kit = _kit()
    with kit.made_by("page"):
        return _tool(RF.page(kit.call("run_backtests", args)))


@router.get("/api/plan/guide")
def plan_guide(topic: Optional[str] = None):
    out = _kit().call("plan_guide", {"topic": topic} if topic else {})
    if "error" in out:
        return _tool(out)
    return J({"guide": out.get("guide", "")})


@router.get("/api/plan/tools")
def plan_tools():
    from strata.plan import toolkit as TK
    return J({"tools": TK.TOOLS, "instructions": TK.INSTRUCTIONS})


@router.get("/api/plan/results/{result_id}")
def plan_result(result_id: str):
    return _tool(_kit().call("get_result", {"result_id": result_id}))


# ----------------------------------------------------------------------------- V12: fetch what a stored backtest is missing
FILL_STATUS = {"not_backtest": 422, "nothing_missing": 409, "offline": 409, "unavailable": 409}
_FILLING: dict[str, str] = {}  # result id -> the job fetching its missing contract-days
_FILL_LOCK = threading.Lock()  # "is one running?" and "start one" are one step: two requests at once start one job


def _fill_state(result_id: str):
    """(record, standing, estimate) of a stored backtest that has contract-days missing, or that had some when it was
    calculated and has none now (the estimate is None then: nothing is left to fetch); an HTTP error with a plain sentence
    otherwise. Nothing is downloaded here."""
    from strata.data import fill as F
    try:
        rec = F.load_record(result_id)
    except LookupError as e:
        raise HTTPException(404, str(e))
    store = _store()
    try:
        s = F.standing(rec, store)
    except F.FillRefused as e:
        raise HTTPException(FILL_STATUS.get(e.kind, 409), str(e))
    est = None if s["stored_since"] else F.estimate(store, s["symbol"], [(F._day(d), o) for d, o in s["missing"]])
    return rec, s, est


def _fill_body(result_id: str, s: dict, est: dict | None) -> dict:
    from strata.data import fill as F
    return {"result_id": result_id, "symbol": s["symbol"], "pairs_needed": s["pairs_needed"], "pairs_missing": s["pairs_missing"],
            "trades_affected": s["trades_affected"], "sessions": s["sessions"], "contracts": s["contracts"], "first": s["first"], "last": s["last"],
            "missing": s["missing"][:200], "missing_listed": min(200, len(s["missing"])), "estimate": est,
            "what": F.what(s, est) if est is not None else F.what_stored(s),
            # the prices were stored after this result was calculated: the result it was run again as, or that it can be run again
            "stored_since": bool(s["stored_since"]), "run_again_as": s["run_again_as"],
            "can_run_again": bool(s["stored_since"]) and not s["run_again_as"],
            "job": _running_fill(result_id)}


def _running_fill(result_id: str) -> str | None:
    """The job fetching this result's missing prices, while it is queued or running."""
    from strata.api import app as appmod
    held = _FILLING.get(result_id)
    jobs = appmod.jobs
    if held and jobs is not None and (jobs.snapshot(held) or {}).get("status") in ("queued", "running"):
        return held
    return None


def _start_fill_job(result_id: str, title: str) -> str:
    """Start the fetch as an ordinary job of the application's job manager (kind `result_fill` in strata.api.tasks): it has
    a run record, waits its turn when other jobs are running, reports progress on /api/jobs/{id}/stream and is cancelled
    with /api/jobs/{id}/cancel like any other job."""
    from strata.api import app as appmod
    from strata.api import db
    from strata.data import fill as F
    jobs = appmod.jobs
    if jobs is None:
        raise HTTPException(503, "The job runner is not running (the server is on standby or still starting), so nothing was started.")
    with _FILL_LOCK:
        held = _running_fill(result_id)
        if held:
            raise HTTPException(409, f"The missing prices of result {result_id} are already being fetched (job {held}).")
        payload = {"result_id": result_id}
        rid = db.create_run(F.JOB_KIND, title, payload)
        jobs.submit(rid, F.JOB_KIND, payload)
        _FILLING[result_id] = rid
    return rid


@router.get("/api/plan/results/{result_id}/missing")
def plan_result_missing(result_id: str):
    """The (session, contract) pairs a stored backtest's trades were held through that are not stored, and what fetching them
    would take. Nothing is downloaded."""
    _rec, s, est = _fill_state(result_id)
    return J(_fill_body(result_id, s, est))


@router.post("/api/plan/results/{result_id}/fill")
def plan_result_fill(result_id: str):
    """Start a job that fetches exactly the missing pairs (adding to the store, never replacing), then runs the stored plan
    again with the stored question through the toolkit. The job finishes with {"fetched", "result_id", "status"}."""
    from strata.plan.words import title
    rec, s, est = _fill_state(result_id)
    if s["stored_since"]:
        # nothing is left to fetch; the plan is run again only when it has not been since the prices were stored
        if s["run_again_as"]:
            raise HTTPException(409, _fill_body(result_id, s, est)["what"])
        jid = _launch_fill(result_id, f"Run again with the prices it was missing: {title(rec.get('plan'))}")
        return J({**_fill_body(result_id, s, est), "id": jid, "job": jid})
    if not est["possible"]:
        raise HTTPException(409, _fill_body(result_id, s, est)["what"])
    n = s["pairs_missing"]
    jid = _launch_fill(result_id, f"Fetch {n:,} missing contract-day{'s' if n != 1 else ''}, then run again: {title(rec.get('plan'))}")
    return J({**_fill_body(result_id, s, est), "id": jid, "job": jid})


def _launch_fill(result_id: str, title: str) -> str:
    return _start_fill_job(result_id, title)
