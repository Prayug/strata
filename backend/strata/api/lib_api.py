"""V12 routes: the research library.

One list over every piece of saved research (results made through the MCP server by an outside assistant, results made in
the website, older notebooks and runs), and what a page needs to draw one result: its answer, its charts, its sessions or
trades, one trade with the prices around it, and several results side by side. These routes only read; everything they
return is built by `strata.plan.library` (CONTRACT C).

A withheld result is shown only as the toolkit's withheld brief gives it; its trades, one trade, its sessions and a
comparison that includes it are refused with 409 and a plain sentence.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from strata.api.research_api import J
from strata.plan import library as L

router = APIRouter()

STATUS = {"not_found": 404, "withheld": 409, "invalid": 422}


def _answer(fn):
    """The library's answer as JSON; a LibraryError becomes its status with {"detail": <its sentence>}."""
    try:
        return J(fn())
    except L.LibraryError as e:
        raise HTTPException(STATUS.get(e.kind, 400), e.message) from None


def _cost(v: Optional[float], name: str) -> Optional[float]:
    if v is None:
        return None
    if not 0 <= v <= 100:
        raise HTTPException(422, f"`{name}` must be between 0 and 100.")
    return float(v)


@router.get("/api/lib/entries")
def lib_entries(q: Optional[str] = None, kind: Optional[str] = None, limit: int = 200, offset: int = 0):
    return _answer(lambda: L.entries(q, kind, limit, offset))


@router.get("/api/lib/groups/{gid}")
def lib_group(gid: str):
    return _answer(lambda: L.group(gid))


@router.get("/api/lib/groups/{gid}/cards")
def lib_group_cards(gid: str):
    """The group, its entries, the card of every result in it and the comparison to offer: one request for an investigation."""
    return _answer(lambda: L.group_cards(gid))


@router.get("/api/lib/offer")
def lib_offer(ids: str = ""):
    """Which of these results (ids separated by commas) to offer to compare, or null."""
    return _answer(lambda: L.offer_for([x for x in ids.split(",") if x]))


@router.get("/api/lib/results/{rid}")
def lib_result(rid: str):
    return _answer(lambda: L.result_view(rid))


@router.get("/api/lib/results/{rid}/card")
def lib_result_card(rid: str):
    return _answer(lambda: L.result_card(rid))


@router.get("/api/lib/results/{rid}/trades")
def lib_trades(rid: str):
    return _answer(lambda: L.trade_rows(rid))


@router.get("/api/lib/results/{rid}/trades/{n}")
def lib_trade(rid: str, n: str):
    return _answer(lambda: L.trade_view(rid, n))


@router.get("/api/lib/results/{rid}/sessions")
def lib_sessions(rid: str, measure: int = 0, outcome: str = "all", offset: int = 0, limit: int = 500):
    return _answer(lambda: L.session_rows(rid, measure, outcome, offset, limit))


@router.get("/api/lib/bars")
def lib_bars(symbol: str, date: str):
    return _answer(lambda: L.bars(symbol, date))


@router.get("/api/lib/compare")
def lib_compare(ids: str, commission: Optional[float] = None, slippage_percent: Optional[float] = None, slippage_dollars: Optional[float] = None):
    costs = {"commission_per_contract": _cost(commission, "commission"), "slippage_percent": _cost(slippage_percent, "slippage_percent"),
             "slippage_dollars": _cost(slippage_dollars, "slippage_dollars")}
    given = {k: v for k, v in costs.items() if v is not None}
    return _answer(lambda: L.compare_view(ids.split(","), given or None))


@router.get("/api/lib/stream")
async def lib_stream(request: Request):
    """Server-sent events: a head each time a result is stored or changed (the folder is looked at every second). Ends when
    the client goes away, when the server is asked to stop, and after 45 seconds at the latest (the page connects again)."""
    from strata.api import shutdown
    shutdown.hook()
    return StreamingResponse(L.stream_events(request.is_disconnected, stopping=shutdown.stopping), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
