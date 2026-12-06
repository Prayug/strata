"""V11 routes: research plans.

In a notebook: run, discard or import the plan waiting for the user's go-ahead (strata.ai.toolagent). Outside one: the
tools of `strata.plan.toolkit` as plain routes, so that a plan written by hand or by another program can be checked and run
the same way the research agent does it. A route never runs a plan that is not exactly the one given or stored.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse  # noqa: F401  (the type of what J returns)
from pydantic import BaseModel

from strata.api.research_api import J

router = APIRouter()

STATUS = {"not_found": 404, "invalid_plan": 422, "invalid_arguments": 422, "unknown_tool": 422, "unsupported": 422, "unconfirmed": 409, "busy": 503,
          "timeout": 504, "memory": 507, "limit": 422}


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


@router.post("/api/plan/check")
def plan_check(req: PlanReq):
    return _tool(_kit().call("check_plan", {"plan": req.plan}))


@router.post("/api/plan/run")
def plan_run(req: PlanReq):
    plan = req.plan
    if isinstance(plan, str):
        import json
        try:
            plan = json.loads(plan)
        except ValueError:
            pass  # the tool itself says what is wrong with the text
    name = "run_backtest" if isinstance(plan, dict) and plan.get("kind") == "backtest" else "run_study"
    args: dict = {"plan": plan}
    if req.question:
        args["question"] = req.question
    return _tool(_kit().call(name, args))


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
