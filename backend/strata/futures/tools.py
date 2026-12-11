"""What the toolkit's hooks call for futures (V13 F4): a thin layer over plan, run and the result store.

The toolkit (`strata/plan/toolkit.py`) adds no tool for futures: its existing tools hand a futures plan or a futures record to the
function of the same name here (hooks P3-P9 of docs/FUTURES_DESIGN.md). Until those hooks are applied, `check_plan`, `run` and
`run_many` below do what the toolkit would, so the tools can be driven from a script. Errors are returned as {"error": ...} with
problems that name their place in the plan, as the toolkit does.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

from strata.futures import plan as P
from strata.futures import render as R
from strata.futures import sessions, specs
from strata.futures import types as T
from strata.plan.validate import PlanError

WITHHELD_NEXT = ("This result is withheld: its two independent calculations did not agree, so it has no figures. Say so and why (`check`); "
                 "the values under `unconfirmed` are not an answer.")


def _fs(store):
    return P._fs(store)


def describe(store) -> dict:
    fs = _fs(store)
    rows = fs.series()
    inst = []
    for root, spec in sorted(specs.all_specs(fs.m).items()):
        if spec.asset_class != "future":
            continue
        mine = [s for s in rows if s["root"] == root]
        if not mine and not spec.mini:
            continue
        priced = spec.mini if not mine and spec.mini and any(s["root"] == spec.mini for s in rows) else None
        if not mine and not priced:
            continue
        inst.append({"root": root, "name": spec.name, "multiplier": spec.multiplier, "tick_size": spec.tick_size, "tick_value": spec.tick_value,
                     "commission_assumed_per_side": spec.commission_per_side, "priced_from": priced,
                     "series": [{k: s[k] for k in ("provider", "series_id", "kind", "res", "first_trade_date", "last_trade_date", "trade_dates", "bars", "synthetic")} for s in mine]})
    spot = [{k: s[k] for k in ("provider", "series_id", "res", "first_trade_date", "last_trade_date", "trade_dates", "bars")} for s in rows if s["series_id"].endswith(".spot")]
    return {"instruments": inst, "spot": spot, "sessions": {k: v[4] for k, v in T.SESSION_DEFS.items()},
            "not_stored": "multi-year intraday futures history (the free source gives months of the current contract), micro contracts' own bars, "
                          "tick data and order books",
            "how": 'Futures plans have "kind": "futures_study" or "futures_backtest"; read plan_guide topic "futures" first.'}


def guide() -> str:
    from strata.futures.guide import GUIDE
    return GUIDE


def _error(kind: str, message: str, problems: list | None = None) -> dict:
    return {"error": {"kind": kind, "message": message, "problems": problems or [], "hint": "Nothing was run."}}


def describe_plan(node, store) -> dict:
    fs = _fs(store)
    spec = specs.get(node.symbol, fs.m)
    try:
        ch = fs.choose(node.symbol, node.series, node.bar_minutes)
    except LookupError:
        ch = {}
    first = str(node.period.start) if node.period.start else ch.get("first")
    last = str(node.period.end) if node.period.end else ch.get("last")
    info = None
    if ch:
        info = P._info_of(fs, ch, node, spec)
        if info.kind == "contract" and not node.period.start and info.front_from:
            first = max(first or "", str(info.front_from))
    return {"kind": node.kind, "reading": R.sentence(node, info, spec, first, last), "parts": R.parts(node, info, spec, first, last),
            "assumptions": list(node.assumptions), "conventions": R.conventions(node, info, spec),
            "series": {k: ch.get(k) for k in ("provider", "id", "res", "kind", "priced_from", "why")}}


def check_plan(plan, store) -> dict:
    try:
        node = P.parse(plan, store)
    except PlanError as e:
        return {"valid": False, "message": "The plan cannot be calculated as written.",
                "problems": [{"path": p.path or "(the plan)", "message": p.message} for p in e.problems], "hint": "Nothing was run."}
    out = {"valid": True, **describe_plan(node, store)}
    out["next"] = ("Compare `reading` with the request word for word. Then run it with "
                   + ("run_study." if node.kind == "futures_study" else "run_backtest."))
    return out


def brief(rec: dict) -> dict:
    keys = ("result_id", "kind", "asset_class", "status", "reading", "assumptions", "headline")
    out = {k: rec.get(k) for k in keys}
    out["series"] = {k: (rec.get("series") or {}).get(k) for k in ("provider", "id", "res", "kind", "priced_from", "other")}
    out["period"] = rec.get("period")
    if rec.get("status") == "withheld":
        out["notes"] = [n for n in rec.get("notes") or [] if not any(c.isdigit() for c in n) or n.startswith("Data:")]
        out["check"] = {"agree": False, "method": (rec.get("check") or {}).get("method"), "differences_total": (rec.get("check") or {}).get("differences_total"),
                        "error": (rec.get("check") or {}).get("error")}
        out["unconfirmed"] = {"what_this_is": "values of a calculation that was not confirmed; not an answer", **(rec.get("unconfirmed") or {})}
        out["next"] = WITHHELD_NEXT
        return out
    out["figures"] = rec.get("figures")
    out["check"] = {"agree": (rec.get("check") or {}).get("agree"), "method": (rec.get("check") or {}).get("method")}
    if rec["kind"] == "study":
        for k in ("trade_dates", "left_out", "baseline", "intervals", "difference"):
            out[k] = rec.get(k)
    else:
        for k in ("entries", "bounds", "ambiguous", "sizing"):
            out[k] = rec.get(k)
    out["notes"] = rec.get("notes")
    out["next"] = ("Check `reading` against the request before answering. Report only figures that appear here, with the trade dates and the notes that limit it. "
                   + ("`get_rows` lists the rows behind it." if rec["kind"] == "study" else "`get_trades` lists the trades."))
    return out


def _page(items: list, offset: int, limit: int) -> dict:
    offset, limit = max(0, int(offset or 0)), max(1, min(int(limit or 50), 500))
    return {"total": len(items), "offset": offset, "items": items[offset:offset + limit]}


def trades(rec: dict, which: str = "all", sort: str = "entry", offset: int = 0, limit: int = 50) -> dict:
    tr = [{k: v for k, v in t.items() if k != "marks"} for t in rec.get("_trades") or []]
    if which == "winners":
        tr = [t for t in tr if t["pnl"] > 0]
    elif which == "losers":
        tr = [t for t in tr if t["pnl"] <= 0]
    elif which == "ambiguous":
        tr = [t for t in tr if t.get("ambiguous")]
    if sort in ("pnl", "-pnl"):
        tr.sort(key=lambda t: t["pnl"], reverse=sort == "-pnl")
    return {"result_id": rec.get("result_id"), **_page(tr, offset, limit)}


def trade(rec: dict, n: int) -> dict:
    for t in rec.get("_trades") or []:
        if t["id"] == n:
            return {"result_id": rec.get("result_id"), "trade": t}
    return _error("not_found", f"trade {n} is not in result {rec.get('result_id')}")


def rows(rec: dict, which: str = "all", sort: str = "time", offset: int = 0, limit: int = 50) -> dict:
    rs = list(rec.get("_rows") or [])
    if which not in (None, "", "all"):
        rs = [r for r in rs if r.get("outcome") == which or r.get("window") == which or r.get("side") == which]
    return {"result_id": rec.get("result_id"), **_page(rs, offset, limit)}


def chart(rec: dict) -> dict:
    if rec.get("kind") == "backtest":
        eq, run = [], 0.0
        for t in sorted(rec.get("_trades") or [], key=lambda t: t["exit_time"]):
            run += t["pnl"]
            eq.append({"x": t["exit_time"], "y": round(run, 2)})
        return {"result_id": rec.get("result_id"), "type": "line", "x": "exit time (UTC)", "y": "cumulative net dollars", "points": eq}
    return {"result_id": rec.get("result_id"), "type": "table", "rows": (rec.get("_rows") or [])[:500]}


def bars(store, symbol: str, date: str, start=None, end=None, step_minutes: int = 5) -> dict:
    from datetime import date as _d
    fs = _fs(store)
    d = _d.fromisoformat(date)
    root = specs.parse_series(symbol)["root"] if "." in symbol or any(c.isdigit() for c in symbol) else symbol.upper()
    s = T.Series(id=symbol) if root != symbol.upper() else T.Series()
    try:
        frame, info, _ = fs.load_plan(root, s, step_minutes, T.Period(start=d, end=d))
    except LookupError as e:
        return _error("not_stored", str(e))
    out = [{"ts": r["ts"].strftime(T.ISO_FORMAT), "open": r["open"], "high": r["high"], "low": r["low"], "close": r["close"], "volume": r["volume"]}
           for r in frame.iter_rows(named=True)]
    return {"symbol": root, "series": info.series_id, "provider": info.provider, "trade_date": date, "bar_minutes": step_minutes, "bars": out[:1500]}


def compare(recs: list[dict]) -> dict:
    """Futures backtests side by side, and each one's result over the trade dates all of them traded."""
    items, common = [], None
    for r in recs:
        days = {t["trade_date"] for t in r.get("_trades") or []}
        common = days if common is None else common & days
    for r in recs:
        f = r.get("figures") or {}
        both = [t for t in r.get("_trades") or [] if t["trade_date"] in (common or set())]
        items.append({"result_id": r.get("result_id"), "symbol": r.get("symbol"), "status": r.get("status"), "reading": r.get("reading"),
                      "trades": f.get("trades"), "net_pnl": f.get("net_pnl"), "win_rate_percent": f.get("win_rate_percent"), "average_trade": f.get("average_trade"),
                      "max_drawdown_dollars": f.get("max_drawdown_dollars"), "sizing": r.get("sizing"),
                      "on_common_dates": {"trades": len(both), "net_pnl": round(sum(t["pnl"] for t in both), 2)}})
    return {"items": items, "common_trade_dates": len(common or ()), "note": "No cost grid for futures; each result's own costs are inside its figures."}


def mark(store) -> str:
    fs = _fs(store)
    h = hashlib.sha256()
    for k in sorted(fs.keys(), key=lambda k: k.id):
        h.update(f"{k.id}:{fs.m.head(k).get('version', '')};".encode())
    return h.hexdigest()[:16]


def library_view(rec: dict) -> dict:
    return {"asset_class": "future", "kind": rec.get("kind"), "status": rec.get("status"), "headline": rec.get("headline"), "reading": rec.get("reading"),
            "series": rec.get("series"), "period": rec.get("period"), "figures": rec.get("figures") if rec.get("status") != "withheld" else None,
            "check": rec.get("check"), "notes": rec.get("notes"), "intervals": rec.get("intervals"), "entries": rec.get("entries")}


def account_path(rec: dict, convention: str = "conservative") -> list[dict]:
    keys = ("entry_time", "exit_time", "trade_date", "pnl", "costs", "contracts", "mfe", "mae", "marks")
    tr = rec.get("_trades") or []
    if convention == "optimistic":
        alt = {t["id"]: t for t in rec.get("_trades_optimistic") or []}
        tr = [alt.get(t["id"], t) for t in tr]
    return [{k: t.get(k) for k in keys} for t in tr]


# ------------------------------------------------------------------ what the toolkit's run tools do, until hooks P2-P6 are applied
def run(plan, store, results: Path | None = None, question: str | None = None, want: str | None = None) -> dict:
    """Check, run inline, store in the plan result store (so the library lists it), and return the brief. {"error": ...} on a refusal."""
    from strata.futures import run as RUN
    try:
        node = P.parse(plan, store)
    except PlanError as e:
        return _error("invalid_plan", "The plan cannot be calculated as written.", [{"path": p.path or "(the plan)", "message": p.message} for p in e.problems])
    if want and node.kind != want:
        tool = "run_study" if node.kind == "futures_study" else "run_backtest"
        return _error("invalid_arguments", f"This is a {node.kind} plan: run it with {tool}.")
    try:
        raw = RUN.job({"plan": P.plan_json(node)}, store)
    except LookupError as e:
        return _error("not_stored", f"{e}. Nothing was calculated.")
    from strata.plan import result as RS
    rec = {"result_id": RS.plan_id(node, raw["series"]["fingerprint"]), "created": datetime.now(timezone.utc).strftime(T.ISO_FORMAT),
           "question": (question or "")[:2000], **raw}
    if results is not None:
        store_record(rec, results)
    return {"brief": brief(rec), "record": rec}


def store_record(rec: dict, results: Path) -> None:
    from strata.config import ENGINE_VERSION
    from strata.plan.toolkit import ResultStore
    rec["engine_version"] = ENGINE_VERSION
    head = {k: rec.get(k) for k in ("result_id", "kind", "created", "question", "symbol", "status", "reading", "headline", "asset_class")}
    head["engine_version"] = ENGINE_VERSION
    ResultStore(Path(results)).save(rec["result_id"], rec, head)


def window_words(w: T.Window) -> str:
    return sessions.window_text(w)
