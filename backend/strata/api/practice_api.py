"""Blind Replay: the routes of the practice pages (strata.practice). Every answer is JSON and none is kept by a browser.

Nothing that goes wrong may say more than a set allows (strata.practice.sets): an unexpected error answers with a fixed sentence, and its text is not logged, only its
kind and its place in the code. The requests are read here and not by FastAPI, whose own refusals would have another shape.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from fastapi import APIRouter, Depends, Request, Response

from strata.api.results import dumps
from strata.practice import account, keep, review, sets
from strata.practice.sets import Refusal

router = APIRouter(prefix="/api/practice", tags=["practice"])
MOST = 64 * 1024  # bytes of a request


def _refuse(constant: str) -> None:
    raise ValueError(constant)


async def _sent(request: Request) -> Any:
    """The request's JSON; None when it is none."""
    raw = b""
    async for part in request.stream():
        raw += part
        if len(raw) > MOST:
            return None
    try:
        return json.loads(raw, parse_constant=_refuse)
    except (ValueError, RecursionError):
        return None


def _answer(work: Callable[[], dict], status: int = 200) -> Response:
    try:
        out = work()
    except Refusal as e:
        status, out = e.status, {"detail": {"kind": e.kind, "message": str(e), **e.more}}
    except keep.NotSaved as e:
        sets.fault(e)
        status, out = 500, {"detail": {"kind": "not_saved", "message": "This could not be written to the disk, so nothing was revealed. Check that the disk has room, then try again."}}
    except Exception as e:  # noqa: BLE001 - see above
        sets.fault(e)
        status, out = 500, {"detail": {"kind": "fault", "message": "Something went wrong here and nothing was revealed. What you have decided is kept. Try again."}}
    return Response(dumps(out), status_code=status, media_type="application/json", headers={"Cache-Control": "no-store"})


@router.get("/options")
def options(symbol: str | None = None) -> Response:
    return _answer(lambda: sets.options(symbol))


@router.post("/check")
def check(body: Any = Depends(_sent)) -> Response:
    return _answer(lambda: sets.check(body))


@router.post("/sets")
def create(body: Any = Depends(_sent)) -> Response:
    return _answer(lambda: sets.create(body), 201)


@router.get("/sets")
def journal() -> Response:
    return _answer(lambda: sets.journal())


@router.get("/sets/{id_}")
def one(id_: str) -> Response:
    return _answer(lambda: sets.view(sets.get(id_)))


@router.post("/sets/{id_}/stop")
def stop(id_: str) -> Response:
    return _answer(lambda: sets.stop(id_))


@router.get("/sets/{id_}/rounds/{n}")
def show(id_: str, n: str) -> Response:
    return _answer(lambda: sets.show(id_, n))


@router.post("/sets/{id_}/rounds/{n}/decision")
def decide(id_: str, n: str, body: Any = Depends(_sent)) -> Response:
    return _answer(lambda: sets.decide(id_, n, body))


@router.post("/sets/{id_}/rounds/{n}/note")
def note(id_: str, n: str, body: Any = Depends(_sent)) -> Response:
    return _answer(lambda: sets.note(id_, n, body))


@router.get("/sets/{id_}/review")
def reviewed(id_: str) -> Response:
    return _answer(lambda: review.review(id_))


@router.post("/sets/{id_}/account")
def account_answer(id_: str, body: Any = Depends(_sent)) -> Response:
    return _answer(lambda: account.answer(id_, body))
