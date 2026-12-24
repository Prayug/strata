"""V14: what the price did on each day of a study, between the moments its question is about.

"How often did the opening candle predict the rest of the day" compares three prices: the open, 09:35 and the close. The
days a rule got badly wrong are the days on which the price went furthest the other way, so a study's list of days carries
the change between each of those moments, and can be sorted by it. The values are read from the store twice by the study
calculation and its independent check, like every list of observations; when the stored prices are no longer the ones the
result was made from, none are given (they could contradict the outcomes beside them).
"""
from __future__ import annotations

from typing import Any

from strata.plan import affected as AF
from strata.plan.words import _clock

MOST = 3  # columns: the last ones, nearest to what was measured


def _found(x: Any, out: dict) -> None:
    """Every price at one moment of a session that a plan names: {(day, minute): the value as the plan writes it}."""
    if isinstance(x, list):
        for y in x:
            _found(y, out)
        return
    if not isinstance(x, dict):
        return
    kind, day = x.get("type"), x.get("day") or 0
    if kind in ("open", "close") and set(x) <= {"type", "day"}:
        out.setdefault((int(day), 570 if kind == "open" else 960), x)
    elif kind == "price" and x.get("at") is not None:
        t = _clock(x["at"])
        t = {"open": "09:30", "the open": "09:30", "close": "16:00", "the close": "16:00"}.get(t, t)
        if len(t) == 5 and t[2] == ":" and t[:2].isdigit() and t[3:].isdigit():
            out.setdefault((int(day), int(t[:2]) * 60 + int(t[3:])), x)
    for k, y in x.items():
        if k not in ("type", "day", "at"):
            _found(y, out)


def _words(key: tuple[int, int]) -> str:
    day, minute = key
    at = "open" if minute == 570 else "close" if minute == 960 else f"{minute // 60:02d}:{minute % 60:02d}"
    if day == 0:
        return at
    if day in (-1, 1):
        return f"{'prior' if day < 0 else 'next'} {at}"
    return f"{at} {abs(day)} sessions {'before' if day < 0 else 'later'}"


def columns(plan: Any) -> list[dict]:
    """[{"label": "Open to 09:35", "from": value, "to": value}], in the order of the clock; [] when fewer than two moments."""
    p = plan if isinstance(plan, dict) else {}
    seen: dict = {}
    _found([p.get("measure"), p.get("where"), [[g.get("where"), g.get("measure")] for g in p.get("groups") or [] if isinstance(g, dict)]], seen)
    keys = sorted(seen)
    pairs = [(a, b) for a, b in zip(keys, keys[1:])][-MOST:]
    return [{"label": (lambda s: s[:1].upper() + s[1:])(f"{_words(a)} to {_words(b)}"), "from": seen[a], "to": seen[b]} for a, b in pairs]


def groups(rec: dict) -> list[dict]:
    """The days of each group of a study with what its own measure said on each, from the record's stored lists:
    [{"label", "hit": [dates], "miss": [...], "unknown": [...], "years": [{"year", "k", "n"}]}], or with "values" {date: value}
    instead for a measure that is an amount. The groups of one study may count different things (a rule, and always guessing up)."""
    out = []
    for g in ((rec.get("_raw") or {}).get("first") or {}).get("groups") or []:
        m = g.get("measure") if isinstance(g, dict) else None
        if not isinstance(m, dict):
            continue
        if isinstance(m.get("values"), list):
            out.append({"label": str(g.get("label")), "values": {str(x[0]): x[1] for x in m["values"] if isinstance(x, (list, tuple)) and len(x) >= 2}})
            continue
        hit, miss = ([str(d) for d in m.get(k) or []] for k in ("hits", "misses"))
        if not hit and not miss:
            continue
        years: dict[str, list[int]] = {}
        for days, right in ((hit, 1), (miss, 0)):
            for d in days:
                y = years.setdefault(d[:4], [0, 0])
                y[0] += right
                y[1] += 1
        out.append({"label": str(g.get("label")), "hit": hit, "miss": miss, "unknown": [str(d) for d in m.get("unknown") or []],
                    "years": [{"year": int(y), "k": k, "n": n} for y, (k, n) in sorted(years.items())]})
    return out


def moves(rec: dict, kit: Any) -> dict:
    """{"columns": [labels], "rows": {date: [percent, ...]}, "why": a sentence or None, "groups": groups(rec)} of a confirmed study."""
    from strata.plan import schema as S
    none = {"columns": [], "rows": {}, "groups": groups(rec) if rec.get("kind") == "study" else []}
    cols = columns(rec.get("plan"))
    if rec.get("kind") != "study" or not cols:
        return {**none, "why": None}
    plan = S.Study.model_validate(rec["plan"])
    same = AF.same_data(rec, kit.store)
    if same is None:  # a record that keeps no marks of its own period: anything stored for the symbol since counts as a change
        same = not rec.get("data_fingerprint") or rec["data_fingerprint"] == kit._mark(plan.symbol)
    if not same:
        return {**none, "why": "The stored prices have changed since this was calculated, so the size of each day's move is not shown beside its outcome. Run it again to see both."}
    ev = S.Study(symbol=plan.symbol, period=plan.period, measure=S.Rows(order="date", limit=10_000, columns=[
        S.Column.model_validate({"label": c["label"], "value": {"type": "change", "from": c["from"], "to": c["to"]}}) for c in cols]))
    got = kit._evidence(ev)
    if not got.get("agree"):
        return {**none, "why": "The two calculations of each day's move do not agree, so none is shown."}
    rows = {r["date"]: [None if v is None else round(float(v), 4) for v in r["values"]] for r in (got.get("measure") or {}).get("rows") or []}
    return {**none, "columns": [c["label"] for c in cols], "rows": rows, "why": None}
