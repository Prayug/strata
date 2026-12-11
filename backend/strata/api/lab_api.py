"""V13 routes: the research lab's leaderboard, investigations, and the user's holdout.

What a page needs to show the lab's research: the findings (one per hypothesis family, rejected ones included) with their
class and headline figures, one finding in full with the data of its charts (per-year bars, the cumulative net return,
the neighbourhood heat map of its family, cost stress), the investigations, program-wide counts, a rerun that says whether
every figure reproduced, and the one route that spends a holdout.

The read-only routes create nothing: when `<data>/lab` does not exist yet they answer with empty lists and zero counts.
The holdout is spent only here, by the user, with an explicit confirmation (`investigate.CONFIRM`): the candidate is frozen,
evaluated once through the evaluation-officer role, the access recorded by the registry, and the finding classified again.
"""
from __future__ import annotations

import json
import math
from typing import Any, Optional

import numpy as np
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from strata.lab import investigate as I
from strata.lab import protocol as P

router = APIRouter(prefix="/api/lab")

STATUS = {"not_found": 404, "refused": 409, "limit": 409, "concluded": 409, "confirmation": 422, "invalid_arguments": 422, "invalid_spec": 422}
MAX_POINTS = 500


def _lab() -> I.Lab:
    """The lab the routes read: `<data>/lab` of Strata's data folder (tests replace this function)."""
    return I.Lab()


def _clean(o: Any) -> Any:
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return f if math.isfinite(f) else None
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def _answer(fn):
    try:
        return JSONResponse(content=_clean(fn()))
    except I.LabError as e:
        raise HTTPException(STATUS.get(e.kind, 400), e.message) from None


# ----------------------------------------------------------------------------- charts of one finding
def _cumulative(lab: I.Lab, row: dict | None) -> dict | None:
    """The cumulative net return (bp, sessions without a trade add 0) of one evaluation, at most 500 points."""
    if not row or row.get("status") != "ok":
        return None
    v = np.nan_to_num(np.asarray(lab.registry.vector(row)[0], float))
    if v.size == 0:
        return None
    cum = np.cumsum(v)
    idx = np.unique(np.linspace(0, v.size - 1, min(v.size, MAX_POINTS)).round().astype(int))
    cal = lab.calendar(row.get("data_fingerprint", ""), row["split"])
    dates = [cal[i] for i in idx] if cal and len(cal) == v.size else None
    return {"split": row["split"], "evaluation": row["id"], "sessions": int(v.size), "x": dates if dates else [int(i) for i in idx], "x_kind": "date" if dates else "session_index",
            "y_bp": [round(float(cum[i]), 2) for i in idx]}


def _per_year(record: dict) -> list[dict]:
    out = []
    for split in ("development", "validation", "holdout"):
        m = (record.get(split) or {}).get("metrics") or {}
        for y, v in (m.get("by_year") or {}).items():
            out.append({"year": y, "split": split, "trades": v.get("trades"), "mean_bp": v.get("mean_bp")})
    return out


def _heatmap(lab: I.Lab, record: dict) -> dict | None:
    from strata.lab.registry import spec_hash
    from strata.lab.robust import _get, _grid_of, heatmap
    fam, rules = record.get("family"), record.get("rules")
    if not fam or not isinstance(rules, dict):
        return None
    g = _grid_of(lab.registry, fam, spec_hash(rules))
    if g is None:
        return None
    axes = [k for k, v in g["axes"].items() if len(v) > 1]
    if not axes:
        return None
    x, y = axes[0], (axes[1] if len(axes) > 1 else None)
    if y is None:  # one axis: a single row
        rows = {r["spec_hash"]: r for r in lab.registry.rows(family=fam) if r["id"] in set(g["ids"]) and r.get("status") == "ok"}
        from strata.lab.robust import _normal_values
        from strata.lab.strategy import normalise
        base = normalise(g["base"])
        vals = _normal_values(base, x, g["axes"][x])
        z = []
        for v in vals:
            hit = next((r for r in rows.values() if _get(r["spec"], x) == v and all(_get(r["spec"], k) == _get(rules, k) for k in g["axes"] if k != x)), None)
            z.append(None if hit is None else round(float(hit["metrics"].get("mean_bp")), 3))
        return {"x": x, "y": None, "x_values": g["axes"][x], "y_values": [None], "z": [z], "metric": "mean_bp", "marked": _get(rules, x)}
    fix = {}
    for k in g["axes"]:
        if k not in (x, y):
            try:
                fix[k] = _get(rules, k)
            except (KeyError, IndexError, TypeError):
                pass
    out = heatmap(lab.registry, fam, g, x, y, fix)
    try:
        out["marked"] = {"x": _get(rules, x), "y": _get(rules, y)}
    except (KeyError, IndexError, TypeError):
        pass
    return out


def finding_full(lab: I.Lab, fid: str) -> dict:
    from strata.lab.robust import cost_stress
    from strata.lab.tools import finding_brief
    finding_brief(lab, fid)  # checks the id and that the record exists (LabError otherwise)
    d = json.loads((lab.root / "findings" / f"{fid}.json").read_text())
    reg = lab.registry
    rows = {}
    for split in ("development", "validation", "holdout"):
        rid = (d.get(split) or {}).get("id")
        try:
            rows[split] = reg.get(rid) if rid else None
        except KeyError:
            rows[split] = None
    charts = {"per_year": _per_year(d), "cumulative": [c for c in (_cumulative(lab, rows[s]) for s in rows) if c],
              "heatmap": _heatmap(lab, d), "cost_stress": cost_stress(rows["development"]) if rows["development"] else None}
    can_spend = bool(d.get("candidate")) and not d.get("holdout") and d.get("classification") in I.HOLDOUT_CLASSES
    return {"record": d, "charts": charts, "holdout": {"available": can_spend, "confirm": I.CONFIRM if can_spend else None,
                                                       "status": d.get("holdout_status")}}


def summary(lab: I.Lab) -> dict:
    out = {"families": 0, "configurations": 0, "candidates": 0, "holdouts_spent": 0, "findings": 0, "by_class": {c: 0 for c in P.CLASSES}, "investigations": 0}
    if not lab.exists():
        return out
    reg = lab.registry
    out["families"] = len(reg.families())
    out["configurations"] = reg.count()
    out["candidates"] = len(reg.candidates())
    out["holdouts_spent"] = sum(1 for a in reg.accesses() if a["split"] == "holdout" and a["outcome"] == "allowed")
    out["investigations"] = len(lab.investigations())
    from strata.lab.tools import findings_list
    fl = findings_list(lab, limit=10_000)
    out["findings"] = fl["total"]
    for f in fl["findings"]:
        out["by_class"][f["class"]] = out["by_class"].get(f["class"], 0) + 1
    return out


def investigations(lab: I.Lab) -> dict:
    out = []
    for inv in lab.investigations():
        f = lab.folder(inv) / "state.json"
        try:
            if not f.exists():
                I._write_state(lab, inv)
            s = json.loads(f.read_text())
        except (OSError, ValueError, I.LabError):
            continue
        out.append({k: s.get(k) for k in ("id", "title", "question", "symbols", "started", "configurations_used", "seconds_used", "concluded", "classes", "synthetic", "holdouts")}
                   | {"families": len(s.get("families") or []), "candidates": len(s.get("candidates") or []), "findings": s.get("findings") or []})
    return {"investigations": out}


def investigation(lab: I.Lab, inv: str) -> dict:
    st = I.state(lab, inv)
    fams = [{k: f.get(k) for k in ("name", "family", "hypothesis", "mechanism", "refutation", "base", "axes", "configurations", "valid", "invalid", "positive_after_costs",
                                   "family_p", "regions", "stable_configurations", "centre", "seconds", "time")} for f in st["families"].values()]
    return {"id": inv, "question": st["question"], "title": st["title"], "symbols": st["symbols"], "limits": st["limits"], "started": st["started"],
            "data_fingerprint": st["data_fingerprint"], "synthetic": st["synthetic"], "budget": I.budget(st), "families": fams,
            "candidates": [{k: c.get(k) for k in ("name", "candidate", "spec_hash", "development_id", "validation_id", "stable", "time")} for c in st["candidates"]],
            "conclusion": {k: (st["conclusion"] or {}).get(k) for k in ("summary", "findings", "classes", "time")} if st["conclusion"] else None,
            "holdouts": [{k: h.get(k) for k in ("finding", "candidate", "evaluation", "class", "time")} for h in st["holdouts"]], "record": lab.verify(inv)}


# ----------------------------------------------------------------------------- routes
@router.get("/findings")
def lab_findings(cls: Optional[str] = Query(None, alias="class"), search: Optional[str] = None, limit: int = 200):
    from strata.lab.tools import findings_list
    return _answer(lambda: findings_list(_lab(), cls, search, max(1, min(limit, 1000))))


@router.get("/findings/{fid}")
def lab_finding(fid: str):
    return _answer(lambda: finding_full(_lab(), fid))


@router.get("/investigations")
def lab_investigations():
    return _answer(lambda: investigations(_lab()))


@router.get("/investigations/{inv}")
def lab_investigation(inv: str):
    return _answer(lambda: investigation(_lab(), inv))


@router.get("/summary")
def lab_summary():
    return _answer(lambda: summary(_lab()))


class HoldoutBody(BaseModel):
    confirm: str = ""
    review: Optional[str] = None
    token: Optional[str] = None


@router.post("/findings/{fid}/holdout")
def lab_holdout(fid: str, body: HoldoutBody):
    """Spend the holdout of this finding's validated candidate, once. Needs confirm = investigate.CONFIRM."""
    def run():
        lab = _lab()
        from strata.lab.tools import finding_brief
        finding_brief(lab, fid)
        return I.spend_holdout(lab, fid, body.confirm, body.review, body.token)
    return _answer(run)


@router.post("/rerun/{evaluation_id}")
def lab_rerun(evaluation_id: str):
    def run():
        lab = _lab()
        if not lab.exists():
            raise I.LabError("not_found", "The lab has no recorded evaluations yet.")
        return I.rerun(lab, evaluation_id)
    return _answer(run)
