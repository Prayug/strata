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
import re
from typing import Any, Optional

import numpy as np
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from strata.lab import investigate as I
from strata.lab import leaderboard as LB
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


# users r2 C1: /api/lab/summary and /api/lab/findings took about a second each on every request (the whole registry and every
# findings file read again) and a finding page three. The answers depend only on the lab's files, so they are kept per state of
# those files: the size and modification time of every file the answers read. Any write (an evaluation, a rerun, a holdout, a new
# investigation event, a finding rewritten) changes the stamp, and the next request calculates again.
_CACHE: dict[tuple, Any] = {}
_CACHE_MAX = 64


def stamp(lab: I.Lab) -> tuple:
    """The state of the lab's files the read-only answers are calculated from (cheap: stat calls only)."""
    root = lab.root
    out: list = [str(root)]
    for name in ("registry.jsonl", "candidates.jsonl", "access.jsonl", "grids.jsonl", "program.json"):
        try:
            st = (root / name).stat()
            out.append((name, st.st_size, st.st_mtime_ns))
        except OSError:
            out.append((name, None))
    for sub, pattern in (("findings", "*.json"), ("investigations", "*/events.jsonl"), ("calendars", "*.json")):
        n, size, newest = 0, 0, 0
        folder = root / sub
        if folder.exists():
            for f in folder.glob(pattern):
                try:
                    st = f.stat()
                except OSError:
                    continue
                n, size, newest = n + 1, size + st.st_size, max(newest, st.st_mtime_ns)
        out.append((sub, n, size, newest))
    return tuple(out)


def _answer_cached(name: str, args: tuple, fn):
    """`_answer`, kept per `stamp` of the lab's files (a refusal is not kept: it is raised again)."""
    try:
        lab = _lab()
        key = (name, args, stamp(lab))
        if key not in _CACHE:
            content = _clean(fn(lab))
            if len(_CACHE) >= _CACHE_MAX:
                _CACHE.pop(next(iter(_CACHE)))
            _CACHE[key] = content
        return JSONResponse(content=_CACHE[key])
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
        base = normalise(g["base"], require_registered=False)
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


def _split_figures(lab: I.Lab, row: dict | None) -> dict | None:
    """One split's figures side by side with the others (V13 /discover): net per trade with its session-clustered interval, the
    excess over the market's drift with its interval, the placebo where it was run, doubled and quadrupled costs, the period.
    A full evaluation carries its bootstrap; otherwise it is computed from the stored vector with the protocol's draws and seeds
    (the same calculation `leaderboard.evidence_from` makes), and the placebo is reported as not run."""
    if not row or row.get("status") != "ok":
        return None
    from strata.lab import stats as LS
    m = row.get("metrics") or {}
    rep = m.get("report") or {}
    try:
        vec = np.asarray(lab.registry.vector(row), float)
    except (OSError, KeyError, ValueError):
        vec = None
    net = rep.get("net") or (LS.bootstrap_mean(vec[0]) if vec is not None else {})
    exc = rep.get("excess_over_drift") or rep.get("excess") or (LS.bootstrap_mean(vec[1], seed=8) if vec is not None and len(vec) > 1 else {})
    cal = lab.calendar(row.get("data_fingerprint", ""), row["split"]) or []
    if cal and vec is not None and len(cal) != vec.shape[-1]:
        cal = []  # dates that do not index this vector (an options row, a calendar of other data) are not its period
    # a merged team record carries no session calendars: the split's bounds from the protocol then stand for the period, said so
    bounds = P.SPLITS["options" if row.get("asset") == "options" else "underlying"].get(row["split"]) if not cal else None
    pl = rep.get("placebo") or None
    return {"split": row["split"], "evaluation": row["id"], "trades": m.get("trades"), "sessions": m.get("sessions") or (int(vec.shape[-1]) if vec is not None else None),
            "first": cal[0] if cal else (bounds[0].isoformat() if bounds else None), "last": cal[-1] if cal else (bounds[1].isoformat() if bounds else None),
            "period_basis": "sessions" if cal else ("protocol_split" if bounds else None),
            "mean_bp": m.get("mean_bp"), "ci_bp": net.get("ci"), "p_one_sided": net.get("p_one_sided"),
            "excess_mean_bp": m.get("excess_mean_bp"), "excess_ci_bp": exc.get("ci"), "excess_p": exc.get("p_one_sided"),
            "placebo": {"p": pl.get("p"), "mean_bp": pl.get("placebo_mean_bp"), "range_95": pl.get("placebo_95"), "draws": pl.get("draws")} if pl else None,
            "mean_bp_2x": m.get("mean_bp_2x"), "mean_bp_4x": m.get("mean_bp_4x"), "mean_bp_optimistic": m.get("mean_bp_optimistic"),
            "win_rate": m.get("win_rate"), "profit_factor": m.get("profit_factor"), "max_drawdown_bp": m.get("max_drawdown_bp"), "worst_day_bp": m.get("worst_day_bp"),
            "exits": m.get("exits"), "time": row.get("time"), "data_fingerprint": row.get("data_fingerprint")}


def _safe_heatmap(lab: I.Lab, record: dict) -> dict | None:
    """The neighbourhood map of a finding's family, or None when it cannot be drawn here (`_no_map` says why). A research team's
    custom signal is laid out from its recorded specs without its function (`normalise(require_registered=False)`); the
    finding's own figures do not depend on the map."""
    from strata.lab.strategy import SpecError
    try:
        return _heatmap(lab, record)
    except (SpecError, KeyError, ValueError, TypeError):
        return None


def _no_map(lab: I.Lab, record: dict) -> str:
    """Why a finding has no neighbourhood map, in words a reader can act on (V13 fix4: the page showed an empty frame)."""
    from strata.lab.registry import spec_hash
    from strata.lab.robust import _grid_of
    rules = record.get("rules")
    if not isinstance(rules, dict):
        return "no_rules"
    if rules.get("kind", "intraday") != "intraday":
        return "options"
    if (record.get("configurations_tested_family") or 0) <= 1:
        return "single_configuration"
    try:
        g = _grid_of(lab.registry, record.get("family") or "", spec_hash(rules))
    except (KeyError, ValueError, TypeError):
        g = None
    if g is None:
        return "custom_not_in_grid" if (rules.get("entry") or {}).get("type") == "custom" else "not_in_grid"
    return "custom_layout" if (rules.get("entry") or {}).get("type") == "custom" else "layout"


def short_title(text: str | None, limit: int = 200) -> str:
    """A finding's hypothesis as a list title, cut at a word boundary: the lab tools' own function (one copy), at the page's 200."""
    from strata.lab.tools import short_title as cut
    return cut(text, limit)


PAIR_MARK = "OFFICER JUDGMENT: Market-neutral pair"


def _pair(record: dict) -> dict | None:
    """A market-neutral pair finding: its class was applied by hand to the pair, while the development/validation figures attached
    to the finding are one leg's. The pair's own figures, where the record has them (`sensitivity.pair_*`), side by side."""
    reasons = record.get("classification_reasons") or []
    if not (reasons and str(reasons[0]).startswith(PAIR_MARK)):
        return None
    s = record.get("sensitivity") or {}
    dev = s.get("pair_development") if isinstance(s.get("pair_development"), dict) else None
    pl = s.get("pair_placebo") if isinstance(s.get("pair_placebo"), dict) else None
    return {"one_leg": True, "pair": s.get("pair"), "leg_ids": s.get("leg_ids"),
            "development": {k: dev.get(k) for k in ("trades", "mean_bp", "ci", "p", "win", "worst_day_bp", "max_dd_bp", "years")} if dev else None,
            "mean_bp_2x": s.get("pair_2x_mean_bp"), "mean_bp_4x": s.get("pair_4x_mean_bp"),
            "placebo": {"p": pl.get("p"), "mean_bp": pl.get("placebo_mean_bp"), "range_95": pl.get("placebo_95")} if pl else None}


def _stability_now(lab: I.Lab, record: dict, dev_row: dict | None) -> dict | None:
    """The protocol's neighbourhood rule applied by this server to the recorded development rows. A record written in a process
    that lacked a team's custom signal says "corrected stability: None" (the rule could not lay the spec out there); the rule
    reads only recorded rows, so it is applied here again and shown beside the recorded value."""
    from strata.lab.robust import stability
    if not dev_row or dev_row.get("status") != "ok" or not isinstance(dev_row.get("spec"), dict) or dev_row["spec"].get("kind", "intraday") != "intraday":
        return None
    try:
        st = stability(lab.registry, dev_row["family"], dev_row["spec"])
    except (KeyError, ValueError, TypeError):
        return None
    st.pop("detail", None)
    if st.get("reason", "").startswith("this configuration is not part of a recorded grid"):
        st["reason"] = "this configuration is not part of a grid the record holds, so it has no recorded neighbours"
    return st


def _family_wise_now(lab: I.Lab, record: dict, dev_row: dict | None) -> dict | None:
    """The family-wise chance figure over the family's rows as the registry holds them now, from the same registry as the counts
    beside it (users r1 A12: one finding read "154 configurations ... SPA 0.17" in one place and "144 configurations; SPA 0.21" in
    another, each written at a different time). The record's own figures are not rewritten; the page labels them as written then.
    `spa_p` is Hansen's SPA of the family's best configuration; `own_p` this configuration's own max-statistic adjusted p (what the
    protocol's class rule reads); `trials` the evaluations the test ran over."""
    from strata.lab import stats as LS
    fam = record.get("family")
    if not fam or not dev_row or dev_row.get("status") != "ok":
        return None
    try:
        ft = LS.family_test(lab.registry, fam, "development")
        own = LS.own_family_p(ft, lab.registry, fam, dev_row)
    except (KeyError, ValueError, TypeError, OSError):
        return None
    r4 = lambda v: None if v is None else round(float(v), 4)
    return {"spa_p": r4(ft.get("spa_p")), "rc_p": r4(ft.get("rc_p")), "own_p": r4(own), "trials": ft.get("trials"), "level": P.FAMILY_LEVEL,
            "configurations": lab.registry.trials(fam), "error": ft.get("error")}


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
    hm = _safe_heatmap(lab, d)
    charts = {"per_year": _per_year(d), "cumulative": [c for c in (_cumulative(lab, rows[s]) for s in rows) if c],
              "heatmap": hm, "heatmap_missing": None if hm else _no_map(lab, d), "cost_stress": cost_stress(rows["development"]) if rows["development"] else None,
              "stability_now": _stability_now(lab, d, rows["development"])}
    cand = I.candidate_id(reg, d)
    can_spend = bool(cand) and not d.get("holdout") and d.get("classification") in I.HOLDOUT_CLASSES
    if can_spend:
        # review lab-account H2: the class name is not the gate ("Promising but unvalidated" is also the class of a validation that was
        # not significant). Offer the button only when the backend would spend it: the same check as investigate's holdout refusal.
        c = next((x for x in reg.candidates() if x["candidate"] == cand), None)
        dev_id = (d.get("development") or {}).get("id")
        try:
            ev = LB.evidence_from(reg, c["family"], dev_id, None) if c and dev_id else None
        except (KeyError, ValueError, LookupError):
            ev = None
        can_spend = bool(ev) and LB.validation_passed(ev)[0] and not ev.holdout_spent
    splits = [x for x in (_split_figures(lab, rows[s]) for s in ("development", "validation", "holdout")) if x]
    # the counts as the registry holds them now, beside the ones the finding recorded when it was written (a page showed 2,903 on a
    # finding and 2,960 on the headline: both true, at different times, and nothing said so)
    search = {"family_now": reg.trials(d.get("family")) if d.get("family") else None, "program_now": reg.trials(),
              "family_when_written": d.get("configurations_tested_family"), "program_when_written": d.get("configurations_tested_program"),
              "family_wise_now": _family_wise_now(lab, d, rows["development"])}
    rev = reversed_in_validation(((d.get("development") or {}).get("metrics") or {}).get("mean_bp"), ((d.get("validation") or {}).get("metrics") or {}).get("mean_bp"))
    return {"record": d, "charts": charts, "splits": splits, "pair": _pair(d), "search": search, "reversed_in_validation": rev, "holdout": {"available": can_spend, "confirm": I.CONFIRM if can_spend else None,
                                                       "status": d.get("holdout_status"), "candidate": cand}}


def superseded(source: str | None) -> bool:
    """A merged source the merge kept for the record but that a later copy replaced (its folder name says SUPERSEDED)."""
    return bool(source) and "superseded" in str(source).lower()


def family_counts(lab: I.Lab) -> dict:
    """How many hypothesis families the record holds, and what is left out of that count and why (V13 fix4: the page said 180 for
    a record of 168). A family is counted when it was pre-registered and tested: it has a written finding, or it belongs to an
    investigation not yet concluded. Not counted: the families of a superseded copy of a team's registry (each has its current
    copy under the team's own name) and recorded families with no finding and no open investigation (a smoke or probe check of
    the harness). Their configurations still count in the number of things tried."""
    reg = lab.registry
    rows_by: dict[str, set] = {}
    for r in reg.rows():
        rows_by.setdefault(r.get("family", ""), set()).add(r.get("team_registry"))
    with_finding: set[str] = set()
    folder = lab.root / "findings"
    if folder.exists():
        for f in folder.glob("*.json"):
            try:
                with_finding.add(json.loads(f.read_text()).get("family") or "")
            except (OSError, ValueError):
                continue
    open_inv: set[str] = set()
    for inv in lab.investigations():
        try:
            st = I.state(lab, inv)
        except (I.LabError, OSError, ValueError, KeyError):
            continue
        if not st.get("conclusion"):
            open_inv |= {f.get("family") or n for n, f in (st.get("families") or {}).items()}
    counted, left = [], []
    for fam, sources in sorted(rows_by.items()):
        if sources and all(superseded(s) for s in sources):
            left.append({"family": fam, "reason": "superseded"})
        elif fam in with_finding or fam in open_inv:
            counted.append(fam)
        else:
            left.append({"family": fam, "reason": "no_finding", "rows": reg.count(family=fam)})
    return {"hypothesis_families": len(counted), "recorded": len(rows_by), "not_counted": left}


def summary(lab: I.Lab) -> dict:
    out = {"families": 0, "configurations": 0, "candidates": 0, "validated": 0, "holdouts_spent": 0, "findings": 0, "by_class": {c: 0 for c in P.CLASSES}, "investigations": 0,
           # what an investigation may use when the assistant starts one (the page states them before a question is sent)
           "investigation_limits": {"defaults": dict(I.DEFAULTS), "hard_caps": dict(I.HARD_CAPS), "max_grid": I.MAX_GRID},
           # why nothing can be added to this record (the page disables the question box and says so), or None
           "read_only": lab.read_only()}
    if not lab.exists():
        return out
    reg = lab.registry
    fams = family_counts(lab)
    out["families"] = fams["hypothesis_families"]
    out["families_recorded"] = fams["recorded"]
    out["families_not_counted"] = fams["not_counted"]
    # every configuration tried counts against the search, the superseded copy and the checks included: the conservative count
    out["configurations"] = reg.trials()  # distinct configurations: the number of things tried
    out["rows"] = reg.count()  # every recorded evaluation (a configuration evaluated on two splits is two rows)
    out["candidates"] = sum(1 for c in reg.candidates() if not superseded(c.get("team_registry")))
    out["candidates_recorded"] = len(reg.candidates())
    # a candidate counts as validated once an evaluation of it on validation finished (V13 /discover)
    out["validated"] = len({r.get("candidate") for r in reg.rows(split="validation")
                            if r.get("candidate") and r.get("status") == "ok" and not superseded(r.get("team_registry"))})
    out["holdouts_spent"] = sum(1 for a in reg.accesses() if a["split"] == "holdout" and a["outcome"] == "allowed")
    out["investigations"] = len(lab.investigations())
    fl = listing(lab, limit=1_000_000)  # the page's list: findings recording the same evaluations are one
    out["findings"] = fl["total"]
    out["findings_recorded"] = fl.get("total_recorded", fl["total"])
    for f in fl["findings"]:
        out["by_class"][f["class"]] = out["by_class"].get(f["class"], 0) + 1
    return out


def _evaluated(lab: I.Lab, inv: str) -> dict:
    """What an investigation evaluated, from the registry: `evaluations` every recorded row (what its budget counts, the same number
    as `configurations_used`), `configurations` the distinct rule settings among them. A page wrote "1 family, 2 configurations"
    for one configuration evaluated on development and on validation, beside a finding that said its family tried 1 (users r1 #89)."""
    rows = lab.registry.rows(team=I.team_of(inv)) if (lab.root / "registry.jsonl").exists() else []
    return {"evaluations": len(rows), "configurations": len({r.get("spec_hash") for r in rows if r.get("spec_hash")})}


def refusal(lab: I.Lab, st: dict) -> dict | None:
    """Why an investigation was refused, or None (users r2 A16: a refused investigation read "Not concluded yet"). Its own
    record's refusals (each family's pre-registration with the reason, written by `investigate.run_family`); an investigation
    with no family and no conclusion on a record that cannot be added to was refused too, before refusals were recorded."""
    refused = st.get("refused") or []
    if refused:
        return {"reason": refused[-1].get("reason"), "time": refused[-1].get("time"),
                "families": [{k: r.get(k) for k in ("name", "hypothesis", "mechanism", "refutation", "base", "grid", "reason", "time")} for r in refused]}
    ro = lab.read_only()
    if ro and not st.get("conclusion") and not st.get("families"):
        return {"reason": ro, "time": None, "families": []}
    return None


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
        try:
            ref = refusal(lab, I.state(lab, inv))
        except (OSError, ValueError, KeyError, I.LabError):
            ref = None
        out.append({k: s.get(k) for k in ("id", "title", "question", "symbols", "started", "configurations_used", "seconds_used", "concluded", "classes", "synthetic", "holdouts")}
                   | {"families": len(s.get("families") or []), "candidates": len(s.get("candidates") or []), "findings": s.get("findings") or []}
                   | {"refused": (ref or {}).get("reason")}
                   | _evaluated(lab, inv))
    return {"investigations": out}


def investigation(lab: I.Lab, inv: str) -> dict:
    st = I.state(lab, inv)
    fams = [{k: f.get(k) for k in ("name", "family", "hypothesis", "mechanism", "refutation", "base", "axes", "configurations", "valid", "invalid", "positive_after_costs",
                                   "family_p", "regions", "stable_configurations", "centre", "seconds", "time")} for f in st["families"].values()]
    return {"id": inv, "question": st["question"], "title": st["title"], "symbols": st["symbols"], "limits": st["limits"], "started": st["started"],
            "data_fingerprint": st["data_fingerprint"], "synthetic": st["synthetic"], "budget": I.budget(st), "evaluated": _evaluated(lab, inv), "families": fams,
            "candidates": [{k: c.get(k) for k in ("name", "candidate", "spec_hash", "development_id", "validation_id", "stable", "time")} for c in st["candidates"]],
            "conclusion": {k: (st["conclusion"] or {}).get(k) for k in ("summary", "findings", "classes", "time")} if st["conclusion"] else None,
            "holdouts": [{k: h.get(k) for k in ("finding", "candidate", "evaluation", "class", "time")} for h in st["holdouts"]], "record": lab.verify(inv),
            "refused": refusal(lab, st), "read_only": lab.read_only()}


def reversed_in_validation(dev_mean: Any, val_mean: Any) -> bool:
    """Validation went the other way from development (a positive development mean turned negative, or the reverse)."""
    return isinstance(dev_mean, (int, float)) and isinstance(val_mean, (int, float)) and dev_mean * val_mean < 0


def _spec_of(reg, eid: str | None) -> str | None:
    """The configuration (spec hash) an evaluation id recorded, or the id itself when the registry does not hold it."""
    if not eid:
        return None
    try:
        return reg.get(eid).get("spec_hash") or eid
    except KeyError:
        return eid


def listing(lab: I.Lab, cls: Any = None, search: Any = None, limit: int = 200) -> dict:
    """The findings as the Discover page lists them, from the lab's leaderboard (lab.tools.findings_list) with three corrections
    from users r1 (A12, triage rank 13):
    - counts: `trials_family` / `trials_program` are the registry's distinct configurations now, the same source as the page's
      headline; what the finding recorded when it was written is kept as `trials_family_when_written` / `..._program_...`;
    - order: a finding whose validation mean has the opposite sign of its development mean is never above one that did not
      reverse: every reversed row comes after every other, then class in the protocol's order, then rows under the protocol's
      minimum of development trades, then the leaderboard's own order (development mean). `reversed_in_validation` marks them;
    - duplicates: findings of the same family that record the same configuration on each split with the same class and the same
      figures (a candidate's finding and its family's finding) are one row; the other ids are in `also_recorded_as`."""
    from strata.lab.tools import findings_list
    out = findings_list(lab, cls, search, 1_000_000)
    if not out["total"]:
        return out
    reg = lab.registry
    fam_trials: dict[str, int] = {}
    rows: list[dict] = []
    seen: dict[tuple, dict] = {}
    for f in out["findings"]:
        try:
            d = json.loads((lab.root / "findings" / f"{f['id']}.json").read_text())
        except (OSError, ValueError):
            d = {}
        f["title"] = short_title(d.get("hypothesis")) or f.get("title")
        f["reasons"] = d.get("classification_reasons") or []
        f["symbol"] = (d.get("rules") or {}).get("symbol")
        f["rules"] = d.get("rules")  # two findings of one hypothesis are told apart by their configuration
        pair = _pair(d)
        f["one_leg"] = bool(pair)  # the figures in this row are one leg's; the pair's own development figures beside them
        f["pair_dev_mean_bp"] = ((pair or {}).get("development") or {}).get("mean_bp")
        f["pair_dev_trades"] = ((pair or {}).get("development") or {}).get("trades")
        f["trials_family_when_written"], f["trials_program_when_written"] = f.get("trials_family"), f.get("trials_program")
        fam = f.get("family")
        if fam and fam not in fam_trials:
            fam_trials[fam] = reg.trials(fam)
        f["trials_family"] = fam_trials.get(fam) if fam else None
        f["trials_program"] = out.get("trials_program")
        f["reversed_in_validation"] = reversed_in_validation(f.get("dev_mean_bp"), f.get("val_mean_bp"))
        # the same configuration (spec hash) on each split, the same class and the same figures: one row. A configuration evaluated
        # twice on the same data has two evaluation ids and identical figures (cand-D-relvol-pair and its family's finding)
        ids = tuple(_spec_of(reg, (d.get(s) or {}).get("id")) for s in ("development", "validation", "holdout"))
        key = (fam, *ids, f.get("class"), *(f.get(k) for k in ("dev_trades", "dev_mean_bp", "val_trades", "val_mean_bp", "holdout_mean_bp")))
        if ids[0] and key in seen:
            seen[key]["also_recorded_as"].append(f["id"])
            continue
        f["also_recorded_as"] = []
        seen[key] = f
        rows.append(f)
    order = {c: i for i, c in enumerate(reversed(P.CLASSES))}
    rows.sort(key=lambda x: (x["reversed_in_validation"], order.get(x.get("class"), 99),
                             x.get("dev_trades") is not None and x["dev_trades"] < P.MIN_TRADES))
    return {"findings": rows[:limit], "total": len(rows), "total_recorded": out["total"], "merged": out["total"] - len(rows),
            "trials_program": out.get("trials_program"), "rows_program": out.get("rows_program")}


# ----------------------------------------------------------------------------- routes
@router.get("/findings")
def lab_findings(cls: Optional[str] = Query(None, alias="class"), search: Optional[str] = None, limit: int = 200):
    return _answer_cached("findings", (cls, search, max(1, min(limit, 1000))), lambda lab: listing(lab, cls, search, max(1, min(limit, 1000))))


@router.get("/findings/{fid}")
def lab_finding(fid: str):
    def run(lab: I.Lab):
        try:
            return finding_full(lab, fid)
        except I.LabError as e:
            if e.kind != "not_found":
                raise
            # the assistant's tool names itself in its message ("lab_findings lists them"); a page reader needs plain words
            raise I.LabError("not_found", f"There is no finding {fid!r} in the lab's record.") from None
    return _answer_cached("finding", (fid,), run)


def page_of(lab: I.Lab, any_id: str) -> dict:
    """Where a lab id has its page (users r1 A12: `/r/<lab id>` said "There is no saved result" for the ids the assistant quoted).
    A finding id opens its finding, an investigation id its investigation, an evaluation id the finding that records it on one of
    its splits. Reads only; an id the lab does not hold is not_found."""
    from urllib.parse import quote
    k = str(any_id or "")
    if not re.fullmatch(r"[A-Za-z0-9:_/-]{1,160}", k):
        raise I.LabError("not_found", f"There is nothing with the id {k!r} in the lab's record.")
    folder = lab.root / "findings"
    if "/" not in k and (folder / f"{k}.json").exists():
        return {"kind": "finding", "id": k, "page": f"/discover?finding={quote(k, safe='')}"}
    if k in lab.investigations():
        return {"kind": "investigation", "id": k, "page": f"/discover?investigation={quote(k, safe='')}"}
    if folder.exists():
        for f in sorted(folder.glob("*.json")):
            try:
                d = json.loads(f.read_text())
            except (OSError, ValueError):
                continue
            for split in ("development", "validation", "holdout"):
                if (d.get(split) or {}).get("id") == k:
                    return {"kind": "evaluation", "id": k, "split": split, "finding": d["id"], "page": f"/discover?finding={quote(str(d['id']), safe='')}"}
    raise I.LabError("not_found", f"There is nothing with the id {k!r} in the lab's record.")


@router.get("/page-of/{any_id:path}")
def lab_page_of(any_id: str):
    return _answer(lambda: page_of(_lab(), any_id))


@router.get("/investigations")
def lab_investigations():
    return _answer(lambda: investigations(_lab()))


@router.get("/investigations/{inv}")
def lab_investigation(inv: str):
    return _answer(lambda: investigation(_lab(), inv))


@router.get("/summary")
def lab_summary():
    return _answer_cached("summary", (), summary)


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
