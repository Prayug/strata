"""Do two calculations of the same plan agree?

`strata.plan.study` and `strata.plan.recheck` are written by different hands from the same definition
(docs/PLAN_CALCULATION.md) and return the same shape. `compare(a, b)` sets them side by side, field by field and session by
session. A figure is reported as reliable only when nothing differs; otherwise the result is withheld and the differences
(with the sessions behind them) are what is shown.

This is a check of the arithmetic and of the data handling. It cannot tell whether the plan says what the user meant: both
calculations are given the same plan.
"""
from __future__ import annotations

import math

REL, ABS = 1e-9, 1e-9
MAX_DATES = 25


def same_number(x, y) -> bool:
    """The same figure from both calculations. Not-a-number and infinity are never the same as anything, themselves
    included: where the definition says "no value" a calculation returns null, so a NaN on both sides is two mistakes, not
    an agreement. A yes/no is the same only as a yes/no (True is not 1)."""
    if x is None or y is None:
        return x is None and y is None
    if isinstance(x, bool) or isinstance(y, bool):
        return isinstance(x, bool) and isinstance(y, bool) and x == y
    try:
        fx, fy = float(x), float(y)
    except (TypeError, ValueError):
        return x == y
    if not (math.isfinite(fx) and math.isfinite(fy)):
        return False
    return abs(fx - fy) <= max(ABS, REL * max(abs(fx), abs(fy)))


def _dates(path: str, a, b, out: list) -> None:
    la, lb = list(a or []), list(b or [])
    sa, sb = set(la), set(lb)
    if sa != sb:
        out.append({"where": path, "what": "the two calculations pick different sessions", "first": len(sa), "second": len(sb),
                    "only_first": sorted(sa - sb)[:MAX_DATES], "only_second": sorted(sb - sa)[:MAX_DATES], "differing": len(sa ^ sb)})
    elif la != lb:  # the same sessions, but one list repeats a session or orders them differently
        out.append({"where": path, "what": "the two calculations list the same sessions differently (a session repeated, or another order)",
                    "first": len(la), "second": len(lb)})


def _num(path: str, a, b, out: list) -> None:
    if not same_number(a, b):
        out.append({"where": path, "what": "the two calculations give different figures", "first": a, "second": b})


def _pairs(path: str, a, b, out: list) -> None:
    """[[date, value], ...] lists: the same dates, and the same value on each."""
    da, db = {r[0]: r[1] for r in (a or [])}, {r[0]: r[1] for r in (b or [])}
    _dates(path, list(da), list(db), out)
    bad = sorted(d for d in set(da) & set(db) if not same_number(da[d], db[d]))
    if bad:
        out.append({"where": path, "what": "the two calculations give different values on the same sessions", "differing": len(bad),
                    "examples": [{"date": d, "first": da[d], "second": db[d]} for d in bad[:MAX_DATES]]})


def _measure(path: str, a: dict, b: dict, out: list) -> None:
    if (a or {}).get("type") != (b or {}).get("type"):
        out.append({"where": path, "what": "the two calculations measured different things", "first": (a or {}).get("type"), "second": (b or {}).get("type")})
        return
    t = (a or {}).get("type")  # None when neither says what it measured: nothing to set side by side here (the whole-result net still runs)
    if t == "frequency":
        for k in ("k", "n", "percent"):
            _num(f"{path}.{k}", a.get(k), b.get(k), out)
        for k in ("hits", "misses", "unknown"):
            _dates(f"{path}.{k}", a.get(k), b.get(k), out)
        for k in ("k", "n", "percent"):
            _num(f"{path}.baseline.{k}", (a.get("baseline") or {}).get(k), (b.get("baseline") or {}).get(k), out)
    elif t == "statistics":
        for k in ("n", "mean", "median", "std", "min", "max", "share_positive", "share_negative", "share_zero", "no_value"):
            _num(f"{path}.{k}", a.get(k), b.get(k), out)
        pa, pb = a.get("percentiles") or {}, b.get("percentiles") or {}
        if set(pa) != set(pb):
            out.append({"where": f"{path}.percentiles", "what": "different percentiles were reported", "first": sorted(pa), "second": sorted(pb)})
        for k in set(pa) & set(pb):
            _num(f"{path}.percentiles.{k}", pa[k], pb[k], out)
        _pairs(f"{path}.values", a.get("values"), b.get("values"), out)
        for k in ("n", "mean", "median"):
            _num(f"{path}.baseline.{k}", (a.get("baseline") or {}).get(k), (b.get("baseline") or {}).get(k), out)
    elif t == "time_distribution":
        for k in ("n", "no_value"):
            _num(f"{path}.{k}", a.get(k), b.get(k), out)
        ba, bb = a.get("buckets") or [], b.get("buckets") or []
        if [(x.get("start"), x.get("end")) for x in ba] != [(x.get("start"), x.get("end")) for x in bb]:
            out.append({"where": f"{path}.buckets", "what": "the parts of the day are cut differently", "first": len(ba), "second": len(bb)})
        else:
            for x, y in zip(ba, bb):
                _num(f"{path}.buckets[{x.get('start')}].count", x.get("count"), y.get("count"), out)
                _num(f"{path}.buckets[{x.get('start')}].share", x.get("share"), y.get("share"), out)
        _pairs(f"{path}.values", a.get("values"), b.get("values"), out)
    elif t == "path":
        for k in ("n", "left_out", "length_minutes"):
            _num(f"{path}.{k}", a.get(k), b.get(k), out)
        sa, sb = a.get("steps") or [], b.get("steps") or []
        if [x.get("offset_minutes") for x in sa] != [x.get("offset_minutes") for x in sb]:
            out.append({"where": f"{path}.steps", "what": "the steps of the path differ", "first": len(sa), "second": len(sb)})
        else:
            for x, y in zip(sa, sb):
                if x.get("label") != y.get("label"):
                    out.append({"where": f"{path}.steps[{x.get('offset_minutes')}].label", "what": "the clock time of a step differs", "first": x.get("label"), "second": y.get("label")})
                for k in ("n", "mean", "median", "p10", "p25", "p75", "p90"):
                    _num(f"{path}.steps[{x.get('offset_minutes')}].{k}", x.get(k), y.get(k), out)
    elif t == "race":
        for k in ("n", "a_first", "b_first", "same_minute", "neither", "not_evaluable"):
            _num(f"{path}.{k}", a.get(k), b.get(k), out)
        for k in ("a_first", "b_first", "same_minute", "neither"):
            _dates(f"{path}.dates.{k}", (a.get("dates") or {}).get(k), (b.get("dates") or {}).get(k), out)
    elif t == "rows":
        _num(f"{path}.total", a.get("total"), b.get("total"), out)
        if list(a.get("columns") or []) != list(b.get("columns") or []):
            out.append({"where": f"{path}.columns", "what": "the columns differ", "first": a.get("columns"), "second": b.get("columns")})
        ra, rb = a.get("rows") or [], b.get("rows") or []
        if [r.get("date") for r in ra] != [r.get("date") for r in rb]:
            _dates(f"{path}.rows", [r.get("date") for r in ra], [r.get("date") for r in rb], out)
            if set(r.get("date") for r in ra) == set(r.get("date") for r in rb):
                out.append({"where": f"{path}.rows", "what": "the same sessions are listed in a different order"})
        else:
            bad = [x.get("date") for x, y in zip(ra, rb) if len(x.get("values") or []) != len(y.get("values") or []) or not all(same_number(u, v) for u, v in zip(x.get("values") or [], y.get("values") or []))]
            if bad:
                rows_b = {r.get("date"): r.get("values") for r in rb}
                out.append({"where": f"{path}.rows", "what": "the two calculations give different values on the same sessions", "differing": len(bad),
                            "examples": [{"date": r.get("date"), "first": r.get("values"), "second": rows_b.get(r.get("date"))} for r in ra if r.get("date") in set(bad[:MAX_DATES])]})
    elif t == "count":
        for k in ("selected", "in_period", "not_evaluable", "evaluable", "percent"):
            _num(f"{path}.{k}", a.get(k), b.get(k), out)
    else:
        out.append({"where": path, "what": f"no rule for comparing a measure of type {t!r}"})


def _block(path: str, a: dict, b: dict, out: list) -> None:
    sa, sb = a.get("sessions") or {}, b.get("sessions") or {}
    for k in ("in_period", "with_minute_bars"):
        _num(f"{path}sessions.{k}", sa.get(k), sb.get(k), out)
    for k in ("first", "last"):
        if sa.get(k) != sb.get(k):
            out.append({"where": f"{path}sessions.{k}", "what": "the period covered differs", "first": sa.get(k), "second": sb.get(k)})
    ca, cb = a.get("conditions") or [], b.get("conditions") or []
    if len(ca) != len(cb):
        out.append({"where": f"{path}conditions", "what": "a different number of conditions was counted", "first": len(ca), "second": len(cb)})
    for i, (x, y) in enumerate(zip(ca, cb)):
        for k in ("true", "false", "unknown", "cumulative_true"):
            _num(f"{path}conditions[{i}].{k}", x.get(k), y.get(k), out)
    _dates(f"{path}selected", a.get("selected"), b.get("selected"), out)
    _dates(f"{path}not_evaluable", a.get("not_evaluable"), b.get("not_evaluable"), out)
    _measure(f"{path}measure", a.get("measure") or {}, b.get("measure") or {}, out)


def compare(a: dict, b: dict) -> dict:
    """{"agree": bool, "differences": [...]}: every place where two results of the shape of PLAN_CALCULATION.md section 8 differ."""
    out: list = []
    _block("", a, b, out)
    for key in ("split", "groups"):
        xa, xb = a.get(key), b.get(key)
        if (xa is None) != (xb is None):
            out.append({"where": key, "what": f"only one calculation reported `{key}`"})
            continue
        if xa is None:
            continue
        name = "group" if key == "split" else "label"
        la, lb = [x.get(name) for x in xa], [x.get(name) for x in xb]
        if la != lb:
            out.append({"where": key, "what": "the groups differ", "first": la, "second": lb})
            continue
        for x, y in zip(xa, xb):
            tag = f"{key}[{x.get(name)}]."
            if key == "split":
                _num(f"{tag}selected", x.get("selected"), y.get("selected"), out)
                _dates(f"{tag}dates", x.get("dates"), y.get("dates"), out)
                _measure(f"{tag}measure", x.get("measure") or {}, y.get("measure") or {}, out)
            else:
                _block(tag, x, y, out)
    if "split_no_value" in a or "split_no_value" in b:
        _num("split_no_value", a.get("split_no_value"), b.get("split_no_value"), out)
    if not out:
        _everything("", a, b, out)
    return {"agree": not out, "differences": out}


def _same_leaf(x, y) -> bool:
    if isinstance(x, str) or isinstance(y, str):
        return x == y
    return same_number(x, y)


def _everything(path: str, a, b, out: list) -> None:
    """The net under the field-by-field comparison: every field of both results, whatever its name. A field added to the
    result shape later is compared from the day it appears, and a field only one calculation reports is a difference."""
    if len(out) >= MAX_DATES:
        return
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            where = f"{path}.{k}" if path else str(k)
            if k not in a or k not in b:
                out.append({"where": where, "what": "only one calculation reported this field"})
            else:
                _everything(where, a[k], b[k], out)
    elif isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            out.append({"where": path, "what": "the two calculations give lists of different lengths", "first": len(a), "second": len(b)})
        else:
            for i, (x, y) in enumerate(zip(a, b)):
                _everything(f"{path}[{i}]", x, y, out)
    elif isinstance(a, (dict, list, tuple)) or isinstance(b, (dict, list, tuple)):
        out.append({"where": path, "what": "the two calculations give values of different shapes"})
    elif not _same_leaf(a, b):
        out.append({"where": path, "what": "the two calculations give different values", "first": a, "second": b})
