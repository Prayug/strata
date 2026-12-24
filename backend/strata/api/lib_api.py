"""V12 routes: the research library.

One list over every piece of saved research (results made through the MCP server by an outside assistant, results made in
the website, older notebooks and runs), and what a page needs to draw one result: its answer, its charts, its sessions or
trades, one trade with the prices around it, and several results side by side. These routes only read; everything they
return is built by `strata.plan.library` (CONTRACT C).

A withheld result is shown only as the toolkit's withheld brief gives it; its trades, one trade, its sessions and a
comparison that includes it are refused with 409 and a plain sentence.

V14: a result's trades, its sessions and the one-minute bars of a day can be kept as tables (.csv), and `about.txt` beside them
says what was calculated on which stored data and holds the exact plan (strata.api.csvout). A futures result has them too.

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

from strata.api import csvout
from strata.api.research_api import J
from strata.plan import library as L

router = APIRouter()

STATUS = {"not_found": 404, "withheld": 409, "invalid": 422}


def _answer(fn, form=J):
    """The library's answer as JSON; a LibraryError becomes its status with {"detail": <its sentence>}."""
    try:
        return form(fn())
    except L.LibraryError as e:
        raise HTTPException(STATUS.get(e.kind, 400), e.message) from None


def _file(fn):
    """The same for a file to keep (strata.api.csvout)."""
    return _answer(fn, lambda made: made)


def _future(rid: str) -> Optional[dict]:
    """The stored record of a futures result, or None for any other id (V13). Reads the listing entry first, one small file; a record whose
    entry was never written says itself what it is (V14: its trades were served as an option strategy's)."""
    from strata.plan.toolkit import RESULT_ID
    if not isinstance(rid, str) or not RESULT_ID.match(rid):
        return None
    folder = L.results_dir()
    try:
        if json.loads((folder / f"{rid}.head.json").read_text()).get("asset_class") != "future":
            return None
    except (OSError, ValueError):
        pass
    try:
        rec = json.loads((folder / f"{rid}.json").read_text())
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) and rec.get("asset_class") == "future" else None


def _futures_view(rid: str, rec: dict, fn):
    """The library's view of a futures result when it can make one, always with the futures block; else the futures block alone."""
    from strata.futures import tools as FT
    from strata.plan.compare import costs_setting
    from strata.plan.words import title
    # V13 staleness contract: every result view carries `stale`, the futures ones too (worked out now, never stored)
    extra = {"asset_class": "future", "futures": FT.library_view(rec), "futures_page": f"/api/futures/results/{rid}", "stale": L.stale_of(rid, rec),
             "costs_setting": costs_setting(rec) if rec.get("kind") == "backtest" else None}
    try:
        base = fn()
    except Exception:  # noqa: BLE001  (the library has no layout for a futures record yet: hook P11)
        base = {"id": rid, "kind": rec.get("kind"), "title": title(rec.get("plan")), "question": rec.get("question"), "created": rec.get("created"), "symbol": rec.get("symbol"),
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
def lib_entries(q: Optional[str] = None, kind: Optional[str] = None, limit: int = 200, offset: int = 0,
                symbol: Optional[str] = None, by: Optional[str] = None, state: Optional[str] = None, recent: bool = False,
                beside: Optional[str] = None):
    from strata.plan.toolkit import ResultStore
    ResultStore(L.results_dir()).heads(None)  # writes the listing entry of a result whose program ended before that, or whose entry is damaged (V14)
    return _answer(lambda: L.entries(q, kind, limit, offset, symbol=symbol, by=by, state=state, recent=recent, beside=beside))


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


@router.get("/api/lib/results/{rid}/trades.csv")
def lib_trades_table(rid: str, only: Optional[str] = None):
    """The trades the page lists. `only` holds the numbers of those it shows under its filters ("3,7-12"); without it, all of them."""
    rec = _future(rid)
    return _file(lambda: csvout.trades(rid, only) if rec is None else csvout.futures_trades(rid, rec, only))


@router.get("/api/lib/results/{rid}/sessions.csv")
def lib_sessions_table(rid: str, measure: int = 0, outcome: str = "all", group: Optional[str] = None, only: Optional[str] = None):
    """The sessions the page lists: those of one measure, of one outcome (hit, miss, unknown), of one group (its label) and of the days in `only`
    (of a futures study: the places of its rows, from 1)."""
    rec = _future(rid)
    if rec is None:
        return _file(lambda: csvout.sessions(rid, measure, outcome, group, only))
    if measure or group is not None:
        raise HTTPException(422, "A futures study has one measure and no groups: only `outcome` chooses among its rows.")
    return _file(lambda: csvout.futures_rows(rid, rec, outcome, only))


@router.get("/api/lib/results/{rid}/about.txt")
def lib_about(rid: str):
    """The file beside a table: what was calculated in words, the version of the stored data, and the exact plan."""
    rec = _future(rid)
    return _file(lambda: csvout.about(rid, rec))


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


@router.get("/api/lib/bars.csv")
def lib_bars_table(symbol: str, date: str):
    return _file(lambda: csvout.minutes(symbol, date))


@router.get("/api/lib/compare")
def lib_compare(ids: str, commission: Optional[float] = None, slippage_percent: Optional[float] = None, slippage_dollars: Optional[float] = None,
                without: Optional[str] = None, off: Optional[str] = None):
    """`without`: days (YYYY-MM-DD, separated by commas) left out of every figure, at most twenty; `off`: ids that keep their place
    in the list and are left out of every figure."""
    from strata.api.plan_api import _kit
    costs = {"commission_per_contract": _cost(commission, "commission"), "slippage_percent": _cost(slippage_percent, "slippage_percent"),
             "slippage_dollars": _cost(slippage_dollars, "slippage_dollars")}
    given = {k: v for k, v in costs.items() if v is not None}
    futures = [_future(rid.strip()) is not None for rid in ids.split(",")]
    if any(futures) and not all(futures):
        for rid in (r.strip() for r, yes in zip(ids.split(","), futures) if not yes):
            _answer(lambda: {"stored": bool(L.record(L.check_id(rid)))})  # one that is not stored is said to be that, not to be of another kind
        raise HTTPException(422, "A futures backtest and an options or shares backtest cannot be set side by side: compare futures backtests with futures backtests.")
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
