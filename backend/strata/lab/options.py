"""Options plans in the lab: a plan backtest run by Strata's plan engine (`strata.plan.toolkit`, its recorded option prices,
fill and staleness rules, default commissions and slippage), restricted to one split of the options calendar and recorded in
the lab's registry like any other evaluation. The engine does the work; this file sets the period, asks the registry first,
and writes the row.

The per-session vector is the net profit in dollars of the trades ENTERED each session of the split (0 when none), from
`plan.compare.per_session`. The embargo drops the first 5 trading days of validation and holdout by the exchange calendar;
the protocol's list of incomplete option sessions is applied by the plan engine's own coverage rules, not here.
"""
from __future__ import annotations

import copy
import time
from datetime import date

import numpy as np

from strata.core import calendar as cal
from strata.lab import protocol as P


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


def run_plan(plan: dict, split: str, *, registry, team: str, family: str, role: str = "research", token: str | None = None, toolkit=None, slippage_mult: float = 1.0) -> dict:
    """Run an options backtest plan on one split and record it. `slippage_mult` 2.0 is the protocol's stress: the plan's
    slippage (percent and dollars, the engine's defaults when the plan leaves them out) multiplied."""
    from strata.lab.registry import code_fingerprint, spec_hash
    from strata.plan.compare import per_session
    p = copy.deepcopy(plan)
    p["kind"] = "backtest"
    start, end = split_period(split)
    p["period"] = {"start": start.isoformat(), "end": end.isoformat()}
    if slippage_mult != 1.0:
        from strata.plan.schema import Costs
        costs = dict(p.get("costs") or {})
        for k in ("slippage_percent", "slippage_dollars"):  # the engine's defaults when the plan leaves them out
            costs[k] = float(costs.get(k, Costs.model_fields[k].default)) * slippage_mult
        p["costs"] = costs
    spec = candidate_spec(p)
    h = spec_hash(spec)
    cand = registry.authorize(split, role, family, h, team, token)
    days = [d.isoformat() for d in cal.trading_days(start, end)]
    base = {"team": team, "family": family, "role": role, "split": split, "asset": "options", "spec": spec, "spec_hash": h, "candidate": (cand or {}).get("candidate"),
            "data_fingerprint": None, "protocol": P.fingerprint(), "code": code_fingerprint(), "kind": "single", "period": p["period"]}
    t0 = time.perf_counter()
    try:
        if toolkit is None:
            from strata.plan.toolkit import Toolkit
            toolkit = Toolkit(results=registry.path / "plan_results", listed=False)  # the lab's folder holds the lab's record and nothing else
        brief = toolkit.tool_run_backtest(p)
        rid = brief.get("result_id")
        rec = toolkit.results.load(rid) if rid else {}
        ps = per_session(rec) if rec else {}
        vec = np.array([ps.get(d, 0.0) for d in days], float)
        m = {"status": brief.get("status"), "figures": brief.get("figures"), "headline": brief.get("headline"), "result_id": rid, "trades": int(len(rec.get("_trades") or rec.get("trades") or [])),
             "net_usd": float(vec.sum()), "seconds": round(time.perf_counter() - t0, 3)}
        base["data_fingerprint"] = (rec.get("data") or {}).get("fingerprint") if isinstance(rec.get("data"), dict) else None
        status = "ok" if brief.get("status") == "confirmed" else str(brief.get("status"))
        row = registry.record([{**base, "status": status, "metrics": m}], np.stack([vec, vec])[None])[0]
    except Exception as err:
        registry.record([{**base, "status": "failed", "error": f"{type(err).__name__}: {err}"[:500]}], np.full((1, 2, len(days)), np.nan))
        if split != "development":
            registry.aborted(split, role, family, h, team, (cand or {}).get("candidate"), str(err))
        raise
    return row
