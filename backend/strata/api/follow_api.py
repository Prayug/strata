"""An answer followed forward (V14, strata.plan.follow): frozen today, judged only on days that had not begun.

  GET  /api/follow/offer/{result}?after=&than=&above=    whether this answer can be followed, what it would be judged on and what that can show
  POST /api/follow                                       {"result", "idea", "after", "than", "above"}: freeze it; {"id", "already", "first"}
  GET  /api/follow                                       every idea that was frozen, the latest first
  GET  /api/follow/{id}                                  one of them, with every day that was counted
  POST /api/follow/{id}/look                             write down the days whose prices have come since; nothing is fetched
  POST /api/follow/{id}/stop                             stop following it; its record is kept
"""
from __future__ import annotations

from typing import Optional, Union

from fastapi import APIRouter
from pydantic import BaseModel

from strata.api.lib_api import _answer

router = APIRouter()


class FollowReq(BaseModel):
    result: str
    idea: Optional[str] = None
    after: Union[int, float, str, None] = None    # what is no number is refused by strata.plan.follow, in the words of the page
    than: Optional[str] = None
    above: Union[int, float, str, None] = None


def _store():
    from strata.api import plan_api
    return plan_api._store()


@router.get("/api/follow/offer/{rid}")
def follow_offer(rid: str, after: Optional[str] = None, than: Optional[str] = None, above: Optional[str] = None):
    from strata.plan import follow as F
    return _answer(lambda: F.offer(rid, after, than, above))


@router.post("/api/follow")
def follow_start(req: FollowReq):
    from strata.plan import follow as F
    return _answer(lambda: F.start(req.result, req.idea, req.after, req.than, req.above))


@router.get("/api/follow")
def follow_list():
    from strata.plan import follow as F
    return _answer(lambda: {"ideas": F.listing()})


@router.get("/api/follow/{eid}")
def follow_one(eid: str):
    from strata.plan import follow as F
    return _answer(lambda: F.one(eid, _store()))


@router.post("/api/follow/{eid}/look")
def follow_look(eid: str):
    from strata.plan import follow as F
    return _answer(lambda: F.look(eid, _store()))


@router.post("/api/follow/{eid}/stop")
def follow_stop(eid: str):
    from strata.plan import follow as F
    return _answer(lambda: F.stop(eid, _store()))
