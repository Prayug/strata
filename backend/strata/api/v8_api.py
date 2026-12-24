"""V8 routes: the observations behind any number, what can be tested in plain words, a selection of days described,
starting questions that run on the stored data, and research history as questions and findings."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from strata.api import db
from strata.api.research_api import J

router = APIRouter()


def _store():
    from strata.data.store import MarketStore
    return MarketStore()


class ExploreReq(BaseModel):
    spec: dict
    limit: int = 5000


PLAN_KINDS = ("plan_rows", "plan_trades")


def _plan_explore(spec: dict, limit: int) -> dict:
    """The rows behind a figure of a research-plan result (V11), read page by page through the toolkit's own tools (get_rows,
    get_trades), so that the rows shown are exactly the ones the tools give a model."""
    from strata.ai.toolagent import toolkit
    kit = toolkit(_store())
    rid = str(spec.get("result_id") or "")
    if not rid:
        raise ValueError("a plan_rows or plan_trades view needs the result_id of a result")
    trades = spec.get("kind") == "plan_trades"
    res = kit.call("get_result", {"result_id": rid})  # an error here (a run:... reference of get_trades) is said by the calls below
    if isinstance(res, dict) and res.get("status") == "withheld":
        # V11, after the evaluation: a withheld result is not an answer, so no table of its trades or sessions is shown as if it
        # held results. Its values are only under the answer's technical details.
        raise ValueError(f"This result is withheld as unconfirmed: a check of it failed, so its {'trades are' if trades else 'sessions are'} not shown "
                         "as a table of results. Its values are under the answer's technical details, and none of them is an answer.")
    args: dict = {"result_id": rid}
    if spec.get("which"):
        args["which"] = str(spec["which"])
    if spec.get("group") and not trades:
        args["group"] = str(spec["group"])
    if spec.get("measure") and not trades:
        args["measure"] = int(spec["measure"])  # a study with several measures: which one (1 = the first)
    rows, total, cols, extra, offset = [], 0, None, {}, 0
    while len(rows) < limit:
        out = kit.call("get_trades" if trades else "get_rows", {**args, "offset": offset, "limit": min(500, limit - len(rows))})
        err = out.get("error")
        if isinstance(err, dict):
            if err.get("kind") == "not_found":
                raise LookupError(err.get("message") or "not found")
            raise ValueError(err.get("message") or "the rows cannot be shown")
        total = int(out.get("total") or 0)
        page = out.get("trades" if trades else "rows") or out.get("items") or []  # `items`: a futures study's, whose values have names of their own
        if cols is None:
            cols, extra = out.get("columns"), {k: out[k] for k in ("outcome_means", "which", "group") if k in out}
        rows += page
        offset += len(page)
        if not page or offset >= total:
            break
    reading = str(res.get("reading") or "") if isinstance(res, dict) else ""
    which = extra.get("which") or args.get("which") or "all"
    if trades:
        columns = [{"key": "id", "label": "Trade"}, {"key": "date", "label": "Entry date"}, {"key": "entry", "label": "Entry"}, {"key": "exit", "label": "Exit"},
                   {"key": "exit_reason", "label": "Why it was closed"}, {"key": "legs", "label": "Legs"}, {"key": "pnl", "label": "Profit or loss after costs", "unit": "$"}]
        out_rows = [{"id": t.get("trade"), "date": str(t.get("entry") or "")[:10], "entry": t.get("entry"), "exit": t.get("exit"), "exit_reason": t.get("exit_reason"),
                     "legs": "; ".join(t.get("legs") or []), "pnl": t.get("pnl")} for t in rows]
        title = {"all": "Every trade", "winners": "Winning trades", "losers": "Losing trades"}.get(which, "Trades")
        caption = (reading + " " if reading else "") + "Profit or loss is in dollars for the whole position, after costs."
    elif rows and "values" not in rows[0] and (rows[0].get("trade_date") or rows[0].get("date")) and "columns" not in out:
        names = [k for k in dict.fromkeys(k for r in rows for k in r) if not any(isinstance(r.get(k), (dict, list)) for r in rows)]
        columns = [{"key": k, "label": k.replace("_", " ").capitalize()} for k in names]
        out_rows, title, caption = [{k: r.get(k) for k in names} for r in rows], "Every trading day of the study", reading
    else:
        columns = [{"key": "date", "label": "Session"}]
        if extra.get("outcome_means") is not None or any("outcome" in r for r in rows):
            columns.append({"key": "outcome", "label": "Outcome"})
        for i, c in enumerate(cols or []):
            unit = str(c.get("unit") or "")
            col = {"key": f"c{i}", "label": str(c.get("label") or c.get("what") or f"value {i + 1}")}
            if unit in ("%", "$"):
                col["unit"] = unit
            elif unit and unit != "count":
                col["label"] += f" ({unit})"
            columns.append(col)
        out_rows = [{"date": r.get("date"), **({"outcome": r["outcome"]} if "outcome" in r else {}), **{f"c{i}": v for i, v in enumerate(r.get("values") or [])}} for r in rows]
        title = {"all": "Every session", "hits": "Sessions where it happened", "misses": "Sessions where it did not", "unknown": "Sessions with an unknown outcome",
                 "not_evaluable": "Sessions that could not be evaluated"}.get(which, "Sessions") + (f": {spec['group']}" if spec.get("group") else "")
        means = extra.get("outcome_means")
        caption = (reading + " " if reading else "") + (f"Outcome: {means}." if isinstance(means, str) else "")
    return {"kind": spec["kind"], "title": title, "count": len(out_rows), "total": total, "columns": columns, "rows": out_rows, "caption": caption.strip(), "result_id": rid}


@router.post("/api/v8/explore")
def explore(req: ExploreReq):
    """The rows behind a number: the days of a study, the trades of a backtest, the classified days of an agreement."""
    from strata.research import explore as X
    if req.spec.get("kind") in PLAN_KINDS:
        try:
            return J(_plan_explore(req.spec, max(1, min(req.limit, 20000))))
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e))
    try:
        out = X.observations(req.spec, _store())
    except LookupError as e:
        raise HTTPException(404, str(e))
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e))
    out["rows"] = out["rows"][: max(1, min(req.limit, 20000))]
    return J(out)


@router.get("/api/v8/scope/{symbol}")
def scope(symbol: str):
    from strata.research import explore as X
    try:
        return J(X.scope(_store(), symbol.upper()))
    except LookupError as e:
        raise HTTPException(404, str(e))


class DaysReq(BaseModel):
    symbol: str
    dates: list[str]


@router.post("/api/v8/days")
def days(req: DaysReq):
    """What a selection of days have in common, against every stored session of the symbol."""
    from strata.research import explore as X
    try:
        return J(X.describe_days(_store(), req.symbol.upper(), req.dates[:5000]))
    except (LookupError, ValueError) as e:
        raise HTTPException(400, str(e))


STARTERS = [
    {"text": "Is the first five-minute candle a good predictor of the day?", "symbol": "SPY", "needs": "minutes", "kind": "agreement",
     "why": "Measured on every SPY session with minute prices."},
    {"text": "What happens after SPY drops 2%?", "symbol": "SPY", "needs": "minutes", "kind": "movement", "why": "Every 2% down day since 2016, minute by minute the next day."},
    {"text": "How often does QQQ recover from a bad morning?", "symbol": "QQQ", "needs": "minutes", "kind": "frequency", "why": "Two meanings of \"recover\", measured side by side."},
    {"text": "When during the day does SPY tend to move the most?", "symbol": "SPY", "needs": "minutes", "kind": "timing", "why": "Each half hour of every whole session."},
    {"text": "Is buying calls every morning profitable historically?", "symbol": "SPY", "needs": "option_trades", "kind": "strategy",
     "why": "Real option trade prices from 2024 onward."},
    {"text": "Compare buying 0DTE and 7DTE SPY calls at the open", "symbol": "SPY", "needs": "option_trades", "kind": "compare", "why": "The same entry, two expirations, side by side."},
    {"text": "Which weekday has the best open-to-close return for IWM?", "symbol": "IWM", "needs": "daily", "kind": "breakdown", "why": "Every IWM session, grouped by weekday, with a test of whether the groups differ."},
    {"text": "How often does SPY fill the gap when it gaps down more than 0.5%?", "symbol": "SPY", "needs": "minutes", "kind": "frequency", "why": "Every gap down, and whether the price came back to the previous close."},
]


@router.get("/api/v8/starters")
def starters():
    """Starting questions, each checked against what is stored: only questions the data can answer are offered."""
    from strata.data.catalog import catalog
    cat = {c["symbol"]: c for c in catalog(_store())}
    out = []
    for s in STARTERS:
        c = cat.get(s["symbol"])
        if c is None or c["meta"].get("synthetic"):
            continue
        ok = {"daily": bool(c.get("daily")), "minutes": "1m" in (c.get("intraday") or {}), "option_trades": bool(c.get("option_trades"))}[s["needs"]]
        if ok:
            out.append(s)
    return J(out)


@router.get("/api/v8/history")
def history(limit: int = 40):
    """Research history as questions and what was found, newest first (no run ids)."""
    out = []
    for s in db.list_sessions(limit):
        msgs = db.list_messages(s["id"])
        qs = [m for m in msgs if m["role"] == "user"]
        if not qs:
            continue
        found = []
        for m in msgs:
            c = m["content"] if isinstance(m["content"], dict) else {}
            if m["kind"] == "result" and c.get("view") not in ("failed",):
                a = c.get("answer") or {}
                head = a.get("headline") or (c.get("text") or "").split(". ")[0]
                if head:
                    found.append({"message_id": m["id"], "headline": head[:280], "kind": a.get("kind") or c.get("view")})
        first = qs[0]["content"]
        out.append({"id": s["id"], "title": s.get("title") or "", "question": (first.get("text") if isinstance(first, dict) else str(first))[:280],
                    "questions": len(qs), "findings": found[-3:], "updated": s.get("updated_at"), "created": s.get("created_at")})
    return J(out)


class SelectionReq(BaseModel):
    session_id: str
    ids: list[str] = []
    what: str = "days"


@router.post("/api/v8/selection")
def selection(req: SelectionReq):
    """Observations picked in the explore sheet, so that the next question can be about them ("what sets them apart?"). A
    selection belongs to the result it was made on and is not used once another result is shown."""
    from strata.api import db
    s = db.get_session(req.session_id)
    if s is None:
        raise HTTPException(404, "session not found")
    st = s.get("state") if isinstance(s.get("state"), dict) else {}
    latest = next((m["id"] for m in reversed(db.list_messages(req.session_id)) if m["kind"] == "result"), None)
    st = {**st, "selection": ({"ids": [str(x) for x in req.ids][:5000], "what": req.what, "result": latest} if req.ids else None)}
    db.update_session(req.session_id, state=st)
    return {"ok": True, "count": len(req.ids)}
