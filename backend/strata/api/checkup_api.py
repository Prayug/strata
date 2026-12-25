"""The page "Check the numbers" (V14): earlier answers and known ones, calculated again (strata.plan.checkup).

  GET  /api/checkup                              {"running", "older", "known"}: what is out of date, what was calculated again and what came
                                                 out differently, and the questions with a known answer
  POST /api/checkup/run                          {"what": "older" | "known", "scope": "can_change" | "all"}: calculate them again in the background
  GET  /api/lib/results/{id}/drift/{earlier}     what came out differently between two results of one plan, day by day or trade by trade
"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from strata.api.lib_api import _answer

router = APIRouter()


class RunReq(BaseModel):
    what: str
    scope: str = "can_change"


def _futures() -> list[dict]:
    from strata.futures import web
    store = web._fs()  # not inside: until V15 a name that does not exist was asked for here, and the error was read as "no bars"
    try:
        return store.series()
    except Exception:  # noqa: BLE001  (bars that cannot be read: the question says what it needs)
        return []


@router.get("/api/checkup")
def checkup():
    from strata.api import plan_api
    from strata.plan import checkup as C
    return _answer(lambda: C.report(plan_api._have(), _futures))


@router.post("/api/checkup/run")
def checkup_run(req: RunReq):
    from strata.api import plan_api
    from strata.plan import checkup as C
    again = lambda kit, plan, question, source: plan_api._run_from(kit, plan, question, source, who="check")  # noqa: E731
    return _answer(lambda: C.start(req.what, req.scope, plan_api._have(), _futures, plan_api._kit, again))


@router.get("/api/lib/results/{rid}/drift/{than}")
def drift(rid: str, than: str):
    from strata.plan import checkup as C
    return _answer(lambda: C.difference(rid, than))
