"""Studies that count how often something was right, held against each other on the days all of them counted (V14).

SPY's opening candle was right on 497 of 978 days and QQQ's on 494 of 974: two shares of two sets of days, and a day that only one of
them counts can move only one of them. Like for like is the share of each on the days both counted. Those days, and which of them each
was right on, are in the stored records: nothing is calculated again and no price is read.

`view(records)` is what the comparison page shows and what the assistant is given (`compare_results`)."""
from __future__ import annotations

from math import comb
from typing import Any

from strata.plan import stats as ST
from strata.plan import words as W

LETTERS = "ABCDEFGHIJKL"


def counts(rec: dict) -> list[dict]:
    """What a study counts a share of its days for: [{"name", "n", "right", "wrong"}], what was asked first, then the simpler rule it is held against on
    the same days ("Always guess up"). [] for a study that counts no share."""
    first = (rec.get("_raw") or {}).get("first") or {}
    if (first.get("measure") or {}).get("type") != "frequency":
        return []
    groups = [{"label": g.get("label"), "figure": g.get("measure") or {}} for g in first.get("groups") or [] if isinstance(g, dict)]
    pair = W._benchmark(groups)
    rows = [(str(g["label"]), g["figure"]) for g in pair] if pair else [(None, first["measure"])]
    return [{"name": name, "n": m.get("n"), "right": set(m.get("hits") or []), "wrong": set(m.get("misses") or [])} for name, m in rows]


def _share(right: set, days: set) -> dict:
    k, n = len(right & days), len(days)
    return {"k": k, "n": n, "percent": 100 * k / n if n else None, "range": list(ST.wilson(k, n)) if n else None}


def _parted(only_a: int, only_b: int, span: int) -> dict:
    """The days on which one was right and the other wrong: if neither rule is the better one they split evenly (the exact two-sided sign test). An
    outcome that spans several days is shared by its neighbours, so those days are no independent draws and no chance is given."""
    n = only_a + only_b
    p = None if span >= ST.OVERLAP_SPAN else min(1.0, 2 * sum(comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2 ** n) if n else 1.0
    return {"only_first": only_a, "only_second": only_b, "p_value": p}


def _span(rec: dict) -> int:
    from strata.plan import insight as I
    return I._study_span(rec)


def view(recs: list[dict]) -> dict:
    """The studies side by side. ValueError, in a sentence, for one that counts no share of days."""
    counted = [counts(r) for r in recs]
    if any(not c for c in counted):
        raise ValueError("Two studies can be held against each other day by day only when each counts how often something happened; one of these measures something else.")
    if any(c["n"] != len(c["right"] | c["wrong"]) for cs in counted for c in cs):
        raise ValueError("The record of one of these does not hold the days it counted, so it cannot be held against another day by day. Run it again, then compare the two.")
    symbols = [str(r.get("symbol") or "") for r in recs]
    who = symbols if len(set(symbols)) == len(symbols) else list(LETTERS[:len(recs)])
    own = [c[0]["right"] | c[0]["wrong"] for c in counted]
    both = set.intersection(*own)
    days = sorted(both, reverse=True)
    items = [{"id": r.get("result_id"), "letter": LETTERS[i], "who": who[i], "symbol": symbols[i], "title": W.title(r.get("plan")),
              "counts": [{"name": c["name"], "own": _share(c["right"], c["right"] | c["wrong"]), "common": _share(c["right"], both)} for c in counted[i]],
              "only_here": len(own[i] - both)} for i, r in enumerate(recs)]
    out = {"kind": "study", "items": items, "common": {"days": len(both), "first": days[-1] if days else None, "last": days[0] if days else None}, "pair": None}
    if len(recs) == 2:
        x, y = (c[0]["right"] & both for c in counted)
        out["pair"] = {"both": len(x & y), "neither": len(both - x - y), **_parted(len(x - y), len(y - x), max(_span(r) for r in recs))}
    out["conclusion"] = _said(out)
    out["rows"] = [[d, *(1 if d in c[0]["right"] else 0 for c in counted)] for d in days]
    return out


def _said(v: dict) -> dict:
    items, n = v["items"], v["common"]["days"]
    if not n:
        return {"lead": f"{'These two' if len(items) == 2 else 'These'} counted no day in common, so there is nothing to hold against each other.", "second": None, "why": None}

    def line(at: int, there: str = "") -> str | None:
        """One share of each: "“Always guess up” was right there on 498 for SPY (51.3%) and on 500 for QQQ (51.5%).\""""
        if any(len(i["counts"]) <= at for i in items):
            return None
        names = {i["counts"][at]["name"] for i in items}
        shares = [i["counts"][at]["common"] for i in items]
        if len(names) == 1:
            name = names.pop()
            did = f"\u201c{W._cap(name)}\u201d was right" if name else "it happened"
            return f"{did}{there} " + W._and([f"on {s['k']:,} for {i['who']} ({W.percent(s['percent'])})" for i, s in zip(items, shares)])
        return W._and([f"{i['who']} (\u201c{W._cap(i['counts'][at]['name'] or i['title'])}\u201d) was right{there} on {s['k']:,} ({W.percent(s['percent'])})" for i, s in zip(items, shares)])
    lead = f"On the {W._n(n, 'day')} {'both' if len(items) == 2 else 'all of them'} counted, {line(0)}."
    second, two, why = line(1, " there"), v["pair"], None
    if two:
        a, b = (i["who"] for i in items)
        parted = two["only_first"] + two["only_second"]
        if not parted:
            why = "They were right and wrong on the same days."
        else:
            did = "was right" if items[0]["counts"][0]["name"] else "had it"
            why = f"They parted on {W._n(parted, 'day')}: {a} alone {did} on {two['only_first']:,}, {b} alone on {two['only_second']:,}."
            if two["p_value"] is not None:
                why += (" A split that even is what chance alone would give, so neither is shown to be better." if two["p_value"] > 0.05 else
                        " Chance alone would rarely split them that unevenly. It is still one past period.")
    return {"lead": lead, "second": f"{second}." if second else None, "why": why}
