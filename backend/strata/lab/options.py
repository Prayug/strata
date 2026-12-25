"""Options plans in the lab: a plan backtest run by Strata's plan engine (`strata.plan.toolkit`, its recorded option prices,
fill and staleness rules, default commissions and slippage), restricted to one split of the options calendar and recorded in
the lab's registry like any other evaluation. The engine does the work; this file sets the period, asks the registry first,
and writes the row.

Since evidence version 15 the per-session vector is the net profit in dollars of the trades ENTERED each session of the split
(`plan.compare.per_session`) and NaN on a session that entered none, so that a trade that made exactly 0 is a trade and a session
without one is not a result of 0. The second row is NaN: no benchmark is recorded for an options plan, and its dollars are never
called an excess over anything. Each session is told apart (`session_states`): traded, unresolved (a position that never got an exit
price), rejected (the plan's conditions were met and no position was opened), missing (no option prices are stored for the session) or
idle; the engine keeps a count and no dates of the sessions whose conditions could not be evaluated, so that count stands beside them.

Rows written before (no `vector_rule`) hold 0 on every session without a trade, twice; `Registry.trade_vector` reads them.

The embargo drops the first 5 trading days of validation and holdout by the exchange calendar; the protocol's list of incomplete
option sessions is applied by the plan engine's own coverage rules, not here. How a recorded plan is judged is
`evidence15.OPTIONS`.
"""
from __future__ import annotations

import copy
import time
from datetime import date

import numpy as np

from strata.core import calendar as cal
from strata.lab import protocol as P

# one letter a session, in the order of the split's sessions
STATES = {"T": "traded: at least one position entered this session was closed", "U": "unresolved: a position was entered and never got an exit price",
          "R": "rejected: the plan's conditions were met and no position was opened", "M": "missing: no option prices are stored for this session",
          "N": "idle: the conditions were not met, or could not be evaluated (`not_evaluable` counts those)",
          "?": "no trade; the record does not say why"}


def split_period(split: str) -> tuple[date, date]:
    a, b = P.bounds(split, "options")
    days = cal.trading_days(a, b)
    if split in P.EMBARGOED:
        days = days[P.EMBARGO_SESSIONS:]
    return days[0], days[-1]


def candidate_spec(plan: dict) -> dict:
    """The spec an options plan is recorded (and registered as a candidate) under: the plan without its period, which the
    split sets."""
    p = copy.deepcopy(plan)
    p["kind"] = "backtest"
    p.pop("period", None)
    return {"kind": "options_plan", "plan": p}


def costs_below(plan: dict | None) -> str:
    """The costs a plan sets below the application's standard ones, in words; "" when none is. A plan that names no costs has the standard ones. A least
    slippage (calculation 7.4.0) has no standard amount: the standard is to have none, and one can only make a fill worse."""
    from strata.plan.schema import Costs
    given = (plan or {}).get("costs") if isinstance(plan, dict) else None
    low = []
    for k, f in Costs.model_fields.items():
        v = given.get(k) if isinstance(given, dict) else None
        if f.default is not None and isinstance(v, (int, float)) and v < f.default - 1e-9:
            low.append(f"{k.replace('_', ' ')} {v:g}, the standard is {f.default:g}")
    return "; ".join(low)


def _known(t: dict) -> bool:
    return isinstance(t.get("pnl"), (int, float)) and bool(np.isfinite(t["pnl"]))


def session_vector(rec: dict, days: list[str]) -> np.ndarray:
    """Net dollars of the trades entered each session, NaN where none was: a break-even trade is 0.0. A trade dated outside the sessions
    is refused, never dropped, and one whose result is not known is in no session's sum (it is among the `unresolved`)."""
    from strata.plan.compare import per_session
    ps = per_session({**rec, "_trades": [t for t in rec["_trades"] if not isinstance(t, dict) or _known(t)]} if rec.get("_trades") else rec) if rec else {}
    outside = sorted(set(ps) - set(days))
    if outside:
        raise ValueError(f"{len(outside)} trades of the plan are dated outside the split's sessions (the first {outside[0]})")
    return np.array([ps.get(d, np.nan) for d in days], float)


def stored_sessions(toolkit, plan: dict) -> set[str] | None:
    """The sessions the toolkit's store holds option prices for, of the kind this plan is run on (the index only: no price is read). None when it
    cannot be asked, and then no session is said to be missing."""
    store, parse = getattr(toolkit, "store", None), getattr(toolkit, "parse", None)
    if store is None or parse is None:
        return None
    try:
        from strata.plan.backtest import _read_coverage
        held = _read_coverage(parse(plan), store).get("days")
        return {d.isoformat() for d in held} if held else None
    except Exception:  # noqa: BLE001 - a state that cannot be told apart is left as "idle", with the engine's own count beside it
        return None


def session_states(rec: dict, days: list[str], stored: set[str] | None = None) -> dict:
    """What happened on each session: {"by_session": one letter a session (`STATES`), "counts": {letter: sessions}, "not_evaluable": sessions
    the engine could not evaluate (a count: it keeps no dates), "rejected_because": [{"reason", "count"}] in entry moments}. `stored`: the sessions
    with option prices (`stored_sessions`); without it none is said to be missing (`missing_known` False)."""
    traded = {str(t.get("entry_date")) for t in rec.get("_trades") or [] if isinstance(t, dict) and _known(t)}
    unresolved = {str(t.get("entry_date")) for t in _open(rec)}
    raw = rec.get("_raw") if isinstance(rec.get("_raw"), dict) else {}
    moments = {str(m.get("date")) for m in raw.get("moments") or [] if isinstance(m, dict)} if raw.get("moments") is not None else None
    e = rec.get("entries") if isinstance(rec.get("entries"), dict) else {}

    def of(d: str) -> str:
        if d in traded:
            return "T"
        if d in unresolved:
            return "U"
        if stored is not None and d not in stored:
            return "M"
        if moments is None:
            return "?"
        return "R" if d in moments else "N"
    s = "".join(of(d) for d in days)
    return {"by_session": s, "counts": {k: s.count(k) for k in STATES if k in s}, "missing_known": stored is not None, "not_evaluable": e.get("not_evaluable"),
            "rejected_because": [{"reason": str(x.get("reason"))[:300], "count": x.get("count")} for x in e.get("skipped") or [] if isinstance(x, dict)][:12]}


def trade_table(rec: dict) -> dict:
    """The trades as columns: entry date, net dollars (None when the engine gives no result: not 0), units, and the most the whole trade could lose (None when its risk is not defined)."""
    ts = [t for t in rec.get("_trades") or [] if isinstance(t, dict)]
    num = lambda v: float(v) if isinstance(v, (int, float)) and np.isfinite(v) else None
    return {"date": [str(t.get("entry_date")) for t in ts], "pnl": [num(t.get("pnl")) for t in ts], "units": [num(t.get("units")) for t in ts],
            "max_loss": [num(t.get("max_loss")) for t in ts]}


def _open(rec: dict) -> list[dict]:
    """Positions without a result: those that never got an exit price, and trades the engine reports without a profit or loss."""
    return [t for t in rec.get("_unresolved") or [] if isinstance(t, dict)] + [t for t in rec.get("_trades") or [] if isinstance(t, dict) and not _known(t)]


def unresolved(rec: dict) -> dict:
    """Positions without a result (`_open`): how many, the net dollars if each had lost all it could (None when one's loss is not bounded), and each one's
    entry date, largest loss and units, so that the plan can be judged with them in it (evidence15). They are in no average: a plan whose losing positions
    stop trading would look better for it."""
    num = lambda v: abs(float(v)) if isinstance(v, (int, float)) and np.isfinite(v) else None
    us = _open(rec)
    worst = [num(t.get("max_loss")) for t in us]
    return {"count": len(us), "worst_case_usd": 0.0 if not us else -float(sum(worst)) if all(w is not None for w in worst) else None,
            "positions": [{"date": str(t.get("entry_date")), "max_loss": w, "units": num(t.get("units"))} for t, w in zip(us, worst)]}


def run_plan(plan: dict, split: str, *, registry, team: str, family: str, role: str = "research", token: str | None = None, toolkit=None, slippage_mult: float = 1.0) -> dict:
    """Run an options backtest plan on one split and record it. `slippage_mult` 2.0 is the protocol's stress: the plan's
    slippage (percent, dollars and the least of a fill, the engine's defaults when the plan leaves them out) multiplied. A stress is a diagnostic of the
    plan it stresses (`variant_of` names it): it is recorded, and is neither a trial nor a column of the family's test. That is why nothing else is run
    under the name: 2.0 is the only multiple, and the plan's own evaluation on the split comes first. A plan with costs of its own below the application's
    standard ones is refused: it would be judged against a market nobody trades in."""
    from strata.lab.registry import USD15, code_fingerprint, spec_hash
    if slippage_mult not in (1.0, 2.0):
        raise P.ProtocolError(f"The protocol's cost stress is twice the slippage: 2.0, not {slippage_mult!r}. A plan at other costs is another plan, and is run as one.")
    if (low := costs_below(plan)):
        raise P.ProtocolError(f"The plan sets its costs below the application's standard assumption ({low}). The lab judges a plan at the standard costs or higher.")
    p = copy.deepcopy(plan)
    p["kind"] = "backtest"
    start, end = split_period(split)
    p["period"] = {"start": start.isoformat(), "end": end.isoformat()}
    base_hash = spec_hash(candidate_spec(p))
    variant = {}
    if slippage_mult != 1.0:
        from strata.plan.schema import Costs
        costs = dict(p.get("costs") or {})
        for k, f in Costs.model_fields.items():  # every slippage there is, so that each fill is twice as much worse: where a least slippage decides, the percentage does not
            if k.startswith("slippage") and (v := costs.get(k, f.default)) is not None:  # the engine's default when the plan leaves it out
                costs[k] = float(v) * slippage_mult
        p["costs"] = costs
        variant = {"variant_of": base_hash, "variant": {"kind": "cost_stress", "slippage_mult": slippage_mult}}
    spec = candidate_spec(p)
    h = spec_hash(spec)
    if variant and split == "development" and not any(r.get("status") == "ok" for r in registry.rows(family=family, split=split, spec=base_hash)):
        raise P.ProtocolError("A cost stress is run after the plan's own evaluation with figures on the same split: run the plan itself first.")
    cand = registry.authorize(split, role, family, base_hash, team, token, **({"variant": "cost_stress"} if variant else {}))
    days = [d.isoformat() for d in cal.trading_days(start, end)]
    base = {"team": team, "family": family, "role": role, "split": split, "asset": "options", "spec": spec, "spec_hash": h, "candidate": (cand or {}).get("candidate"),
            "data_fingerprint": None, "protocol": P.fingerprint(), "code": code_fingerprint(), "kind": "single", "period": p["period"], "vector_rule": USD15, "unit": "usd", **variant}
    t0 = time.perf_counter()
    try:
        if toolkit is None:
            from strata.plan.toolkit import Toolkit
            toolkit = Toolkit(results=registry.path / "plan_results", listed=False)  # the lab's folder holds the lab's record and nothing else
        brief = toolkit.tool_run_backtest(p)
        rid = brief.get("result_id")
        rec = toolkit.results.load(rid) if rid else {}
        vec = session_vector(rec, days)
        m = {"status": brief.get("status"), "figures": brief.get("figures"), "headline": brief.get("headline"), "result_id": rid, "calculation": rec.get("engine_version"), "trades": int(len(rec.get("_trades") or rec.get("trades") or [])),
             "sessions_entered": int(np.isfinite(vec).sum()), "net_usd": float(np.nansum(vec)), "session_states": session_states(rec, days, stored_sessions(toolkit, p)), "trade_table": trade_table(rec),
             "unresolved": unresolved(rec), "prices": rec.get("prices") if isinstance(rec.get("prices"), dict) else None, "benchmark": None, "seconds": round(time.perf_counter() - t0, 3)}
        base["data_fingerprint"] = (rec.get("data") or {}).get("fingerprint") if isinstance(rec.get("data"), dict) else None
        status = "ok" if brief.get("status") == "confirmed" else str(brief.get("status"))
        row = registry.record([{**base, "status": status, "metrics": m}], np.stack([vec, np.full(len(days), np.nan)])[None], dates=days)[0]
    except Exception as err:
        registry.record([{**base, "status": "failed", "error": f"{type(err).__name__}: {err}"[:500]}], np.full((1, 2, len(days)), np.nan), dates=days)
        if split != "development":
            registry.aborted(split, role, family, base_hash, team, (cand or {}).get("candidate"), str(err))
        raise
    return row
