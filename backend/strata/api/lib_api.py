"""V12 routes: the research library.

One list over every piece of saved research (results made through the MCP server by an outside assistant, results made in
the website, older notebooks and runs), and what a page needs to draw one result: its answer, its charts, its sessions or
trades, one trade with the prices around it, and several results side by side. These routes only read; everything they
return is built by `strata.plan.library` (CONTRACT C).

A withheld result is shown only as the toolkit's withheld brief gives it; its trades, one trade, its sessions and a
comparison that includes it are refused with 409 and a plain sentence.

V13: a futures result (`asset_class` "future") is listed with the rest, but `strata.plan.library` lays out only option and
share results (hook P11 is not applied yet). So its view and card carry a `futures` block from strata.futures.tools and the
address of its own page (/api/futures/results/<id>); its trades, sessions and comparisons are refused with 422 and that
address, rather than drawn with option fields that it does not have.
"""
from __future__ import annotations

import json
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


def _future(rid: str) -> Optional[dict]:
    """The stored record of a futures result, or None for any other id (V13). Reads the listing entry first: one small file."""
    from strata.config import get_settings
    from strata.plan.toolkit import RESULT_ID
    if not isinstance(rid, str) or not RESULT_ID.match(rid):
        return None
    folder = get_settings().data_dir / "plan_results"
    try:
        if json.loads((folder / f"{rid}.head.json").read_text()).get("asset_class") != "future":
            return None
        return json.loads((folder / f"{rid}.json").read_text())
    except (OSError, ValueError):
        return None


def _futures_view(rid: str, rec: dict, fn):
    """The library's view of a futures result when it can make one, always with the futures block; else the futures block alone."""
    from strata.futures import tools as FT
    # V13 staleness contract: every result view carries `stale`, the futures ones too (worked out now, never stored)
    extra = {"asset_class": "future", "futures": FT.library_view(rec), "futures_page": f"/api/futures/results/{rid}", "stale": L.stale_of(rid, rec)}
    try:
        base = fn()
    except Exception:  # noqa: BLE001  (the library has no layout for a futures record yet: hook P11)
        base = {"id": rid, "kind": rec.get("kind"), "question": rec.get("question"), "created": rec.get("created"), "symbol": rec.get("symbol"),
                "status": rec.get("status")}
    return J({**(base if isinstance(base, dict) else {}), **extra})


def _no_futures(rid: str) -> None:
    if _future(rid) is not None:
        raise HTTPException(422, f"This is a futures result: its trades and rows are on its own page, /api/futures/results/{rid}.")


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
    rec = _future(rid)
    if rec is not None:
        return _futures_view(rid, rec, lambda: L.result_view(rid))
    return _answer(lambda: L.result_view(rid))


@router.get("/api/lib/results/{rid}/card")
def lib_result_card(rid: str):
    rec = _future(rid)
    if rec is not None:
        return _futures_view(rid, rec, lambda: L.result_card(rid))
    return _answer(lambda: L.result_card(rid))


@router.get("/api/lib/results/{rid}/trades")
def lib_trades(rid: str):
    _no_futures(rid)
    return _answer(lambda: L.trade_rows(rid))


@router.get("/api/lib/results/{rid}/trades/{n}")
def lib_trade(rid: str, n: str):
    _no_futures(rid)
    return _answer(lambda: L.trade_view(rid, n))


@router.get("/api/lib/results/{rid}/sessions")
def lib_sessions(rid: str, measure: int = 0, outcome: str = "all", offset: int = 0, limit: int = 500):
    _no_futures(rid)
    return _answer(lambda: L.session_rows(rid, measure, outcome, offset, limit))


@router.get("/api/lib/results/{rid}/moves")
def lib_moves(rid: str):
    from strata.api.plan_api import _kit
    _no_futures(rid)
    return _answer(lambda: L.session_moves(rid, _kit()))


@router.get("/api/lib/bars")
def lib_bars(symbol: str, date: str):
    return _answer(lambda: L.bars(symbol, date))


@router.get("/api/lib/compare")
def lib_compare(ids: str, commission: Optional[float] = None, slippage_percent: Optional[float] = None, slippage_dollars: Optional[float] = None,
                without: Optional[str] = None, off: Optional[str] = None):
    """`without`: days (YYYY-MM-DD, separated by commas) left out of every figure, at most twenty; `off`: ids that keep their place
    in the list and are left out of every figure."""
    from strata.api.plan_api import _kit
    costs = {"commission_per_contract": _cost(commission, "commission"), "slippage_percent": _cost(slippage_percent, "slippage_percent"),
             "slippage_dollars": _cost(slippage_dollars, "slippage_dollars")}
    given = {k: v for k, v in costs.items() if v is not None}
    if any(_future(rid.strip()) is not None for rid in ids.split(",")):
        raise HTTPException(422, "One of these is a futures backtest. This page compares option and share backtests; a futures result is opened on its own page.")
    days = [d.strip() for d in (without or "").split(",") if d.strip()][:20]
    store = lambda sym: [str(d)[:10] for d in _kit().store.read_daily(sym)["date"].to_list()]  # noqa: E731
    return _answer(lambda: L.compare_view(ids.split(","), given or None, days, store, [i.strip() for i in (off or "").split(",") if i.strip()]))


@router.get("/api/lib/stream")
async def lib_stream(request: Request):
    """Server-sent events: a head each time a result is stored or changed (the folder is looked at every second). Ends when
    the client goes away, when the server is asked to stop, and after 45 seconds at the latest (the page connects again)."""
    from strata.api import shutdown
    shutdown.hook()
    return StreamingResponse(L.stream_events(request.is_disconnected, stopping=shutdown.stopping), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
