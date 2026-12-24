"""What Strata is doing right now, for the one list the application shows (V14).

  GET  /api/work             {"active": [...], "recent": [...]}: every calculation under way (whoever asked: a page, Claude Code's own
                             tool server, the command line), the application's jobs and the questions being answered, oldest first;
                             and what ended in the last quarter of an hour, with how it ended
  POST /api/work/{id}/stop   stop one of them. {"stopped": false} when it had already ended, or cannot be stopped (`can_stop`).

An entry: {"id", "kind", "title", "by", "status", "started" (seconds), "ended", "done", "total", "now", "results", "href", "error",
"can_stop"}. `status` of an active one is "queued", "running" or "stopping"; of a recent one "finished", "stopped", "failed" or
"lost" (the process that was doing it has gone; nothing of it was saved).
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException

from strata.api.research_api import J

router = APIRouter()

JOB_ENDED = {"done": "finished", "cancelled": "stopped", "error": "failed", "interrupted": "lost"}


def _came_of(r: dict) -> dict:
    """How a job that has ended ended. A fill (fetch the missing prices, then run the plan again) is done when its job is, and has failed when
    its plan could not be run again: it says why, and otherwise leads to the new result."""
    got = r.get("summary") if r.get("kind") == "result_fill" and r["status"] == "done" and isinstance(r.get("summary"), dict) else {}
    rid = str(got.get("result_id") or "")
    if got and not rid:
        return {"status": "failed", "error": got.get("message") or "The plan was not run again.", "results": [], "href": None}
    return {"status": JOB_ENDED[r["status"]], "error": r.get("error"), "results": [rid] if rid else [], "href": f"/r/{rid}" if rid else None}


def _seconds(iso: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _jobs() -> tuple[list[dict], list[dict]]:
    from strata.api import app as appmod
    from strata.api import db
    jobs = appmod.jobs
    if jobs is None:
        return [], []
    known = {r["id"]: r for r in db.list_runs(limit=30)}
    active = []
    for j in jobs.active():
        r = known.get(j["id"]) or {}
        part = j.get("progress") if isinstance(j.get("progress"), (int, float)) else 0
        note = j.get("message") or ""
        active.append({"id": f"job:{j['id']}", "kind": j.get("kind") or r.get("kind") or "job", "title": r.get("name") or j.get("kind") or "A job", "by": "page",
                       "status": "queued" if j.get("status") == "queued" else "running", "started": _seconds(r.get("started_at") or r.get("created_at")), "ended": None,
                       "done": round(100 * part), "total": 100, "unit": "%", "now": "" if note in ("queued", "running", j.get("status")) else note, "results": [], "href": None,
                       "error": None, "can_stop": True})
    recent = []
    for r in known.values():
        ended = _seconds(r.get("finished_at"))
        if r.get("status") in JOB_ENDED and ended is not None and time.time() - ended < 15 * 60:
            recent.append({"id": f"job:{r['id']}", "kind": r.get("kind") or "job", "title": r.get("name") or "A job", "by": "page", "done": 0, "total": 0, "now": "",
                           "started": _seconds(r.get("started_at") or r.get("created_at")), "ended": ended, "can_stop": False, **_came_of(r)})
    return active, recent


def _questions() -> list[dict]:
    from strata.ai import claude_code as CC
    return [{"id": f"ask:{q['conversation']}", "kind": "question", "title": q["text"], "by": "claude", "status": "running", "started": q["started"], "ended": None,
             "done": 0, "total": 0, "now": q["now"], "results": q["results"], "href": f"/c/{q['conversation']}", "error": None, "can_stop": True} for q in CC.running()]


@router.get("/api/work")
def work_list():
    from strata.plan import work
    active, recent = _jobs()
    for w in work.listing():
        entry = {k: w.get(k) for k in ("id", "kind", "title", "by", "status", "started", "ended", "done", "total", "now", "results", "href", "error")}
        entry["can_stop"] = w["status"] == "running" and not w.get("stopping") and w.get("can_stop", True)
        if w["status"] == "running":
            entry["status"] = "stopping" if w.get("stopping") else "running"
            active.append(entry)
        else:
            recent.append(entry)
    active += _questions()
    active.sort(key=lambda w: w.get("started") or 0)
    recent.sort(key=lambda w: -(w.get("ended") or 0))
    return J({"active": active, "recent": recent[:20], "at": time.time()})


@router.post("/api/work/{work_id:path}/stop")
def work_stop(work_id: str):
    from strata.plan import work
    kind, _, rest = work_id.partition(":")
    if kind == "job" and rest:
        from strata.api import app as appmod
        return J({"stopped": bool(appmod.jobs and appmod.jobs.cancel(rest))})
    if kind == "ask" and rest:
        from strata.ai import claude_code as CC
        if not CC.is_conversation(rest):
            raise HTTPException(404, "There is no such question.")
        return J({"stopped": bool(CC.stop(rest).get("stopped"))})
    if not work.WORK_ID.match(work_id):
        raise HTTPException(404, "There is no such work.")
    return J({"stopped": work.stop(work_id)})
