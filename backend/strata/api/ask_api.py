"""V12 routes: a research conversation answered by the user's own Claude Code.

The website hands a question to the Claude Code command-line program installed on this computer (its documented print mode),
which signs in by itself with the login its owner already made, and which is given Strata's local MCP server and no other
tool. This module never reads, stores or forwards a credential. The work is done by strata.ai.claude_code.

  GET  /api/ask/status          whether the program is found, signed in and ready, and whether it is the chosen engine
                                (?fresh=1: ask the program again instead of using the answer remembered for a minute)
  POST /api/ask                 {"text", "conversation": id | null, "request": id | null} -> {"conversation", "turn"}: starts a turn,
                                returns at once; the same request sent twice is one turn; 409 while another reader is chosen
  GET  /api/ask/{sid}           the conversation and its turns
  GET  /api/ask/{sid}/stream    server-sent events of the running turn (replayed from its start), ending after its "done"
  POST /api/ask/{sid}/stop      stop the running turn
  POST /api/ask/sign-in         (V12.1) open Claude Code's own sign-in in a window of its own; Strata sees none of it
"""
from __future__ import annotations

import asyncio
import json
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from strata.api.research_api import J

router = APIRouter()

KEEP_ALIVE_SECONDS = 15.0
POLL_SECONDS = 0.1


class AskReq(BaseModel):
    text: str = ""
    conversation: Optional[str] = None
    request: Optional[str] = None  # the page's id of this question: sent again after a lost reply, it is the same turn


def _hook() -> None:
    """Learn when the server is stopping (strata.api.shutdown); only effective on the event loop's (main) thread, which is
    where the async routes below run."""
    from strata.api import shutdown
    shutdown.hook()


@router.get("/api/ask/status")
async def ask_status(fresh: bool = False) -> JSONResponse:
    """`fresh=1` forgets the remembered sign-in answer (and version) first, for a page that was told to sign in and has."""
    from strata.ai import claude_code as CC
    from strata.ai.toolagent import SettingsUnread
    _hook()
    if fresh:
        CC.forget_status()
    try:
        return J(await asyncio.to_thread(CC.status))
    except SettingsUnread as e:
        raise HTTPException(503, str(e))  # not known is not "not chosen": the page sends nothing


@router.post("/api/ask/sign-in")
async def ask_sign_in(request: Request) -> JSONResponse:
    """Open the program's own `auth login` for the owner (a Mac only; see claude_code.open_sign_in). It opens a window on
    this computer, so a browser's request is taken only from this server's own page (an Origin equal to the request's own
    scheme, host and port) or from Strata's development page (an origin named in STRATA_CORS_ORIGINS on port 5199). Every
    other origin is refused, also one named in STRATA_CORS_ORIGINS on another port: the default list names port 5173, where
    any other project's development server runs. A request with no Origin does not come from a page in a browser."""
    from strata.ai import claude_code as CC
    origin = request.headers.get("origin")
    if origin is not None and not _sign_in_origin(origin, request):
        raise HTTPException(403, "The sign-in window is only opened for Strata's own page.")
    return J(await asyncio.to_thread(CC.open_sign_in))


DEV_PAGE_PORT = 5199  # frontend/vite.config.ts: the port of Strata's own development page


def _sign_in_origin(origin: str, request: Request) -> bool:
    from urllib.parse import urlsplit

    from strata.config import get_settings
    o = origin.strip().lower()
    if o == f"{request.url.scheme}://{request.headers.get('host') or ''}".lower():
        return True
    try:
        port = urlsplit(o).port
    except ValueError:
        return False
    return port == DEV_PAGE_PORT and o in {c.strip().lower() for c in get_settings().cors_origins}


@router.post("/api/ask")
async def ask_start(req: AskReq) -> JSONResponse:
    from strata.ai import claude_code as CC
    from strata.ai.toolagent import SettingsUnread
    _hook()  # a running turn's program is ended when the server stops, so the server must know when it does
    try:
        return J(await asyncio.to_thread(CC.start, req.text, req.conversation, req.request))
    except (CC.Busy, CC.NotChosen) as e:
        raise HTTPException(409, str(e))
    except SettingsUnread as e:
        raise HTTPException(503, f"{e} The question was not sent.")
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.get("/api/ask/{sid}")
def ask_get(sid: str) -> JSONResponse:
    from strata.ai import claude_code as CC
    try:
        return J(CC.conversation(sid))
    except LookupError as e:
        raise HTTPException(404, str(e))


@router.post("/api/ask/{sid}/stop")
def ask_stop(sid: str) -> JSONResponse:
    from strata.ai import claude_code as CC
    if not CC.is_conversation(sid):
        raise HTTPException(404, "There is no such conversation.")
    return J(CC.stop(sid))


def _sse(ev: dict) -> str:
    return f"data: {json.dumps(ev, default=str)}\n\n"


@router.get("/api/ask/{sid}/stream")
async def ask_stream(sid: str, request: Request) -> StreamingResponse:
    """The running turn's events from its start, then live ones; the stream ends after the turn's "done" event. With no turn
    running here, the last turn is sent once as "done" (nothing, when there is none)."""
    from strata.ai import claude_code as CC
    try:
        view = await asyncio.to_thread(CC.conversation, sid)
    except LookupError as e:
        raise HTTPException(404, str(e))

    from strata.api import shutdown
    shutdown.hook()

    async def gen():
        _, _, run = CC.events_since(sid, 0)
        if run is None:
            if view["turns"]:
                yield _sse({"type": "done", "turn": view["turns"][-1]})
            return
        i, quiet = 0, 0.0
        while True:
            evs, finished = CC.run_events(run, i)  # this turn's run, even if a later turn has started since
            for ev in evs:
                yield _sse(ev)
                if ev.get("type") == "done":
                    return
            i += len(evs)
            if finished and not evs:
                return
            if shutdown.stopping() or await request.is_disconnected():
                return  # the server is stopping (an open stream must not keep it from stopping), or the page has gone
            await asyncio.sleep(POLL_SECONDS)
            quiet = 0.0 if evs else quiet + POLL_SECONDS
            if quiet >= KEEP_ALIVE_SECONDS:
                quiet = 0.0
                yield ": keep-alive\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
