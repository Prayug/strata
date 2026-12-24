"""Studies that count how often something was right, held against each other on the days all of them counted (V14).

SPY's opening candle was right on 497 of 978 days and QQQ's on 494 of 974: two shares of two sets of days, and a day that only one of
them counts can move only one of them. Like for like is the share of each on the days both counted. Those days, and which of them each
was right on, are in the stored records: nothing is calculated again and no price is read.

A question held against itself with a condition added counts the same days the same way, so on the common days nothing can differ. What
there is to see then is each one's own share, and what came of the days the condition left out (`left_out`).

`view(records)` is what the comparison page shows and what the assistant is given (`compare_results`)."""
from __future__ import annotations

from math import comb
from typing import Any

from strata.plan import stats as ST
from strata.plan import words as W


def counts(rec: dict) -> list[dict]:
    """What a study counts a share of its days for: [{"name", "n", "right", "wrong", "span", "asks"}], what was asked first, then the simpler rule it
    is held against on the same days ("Always guess up"); `span`: how many sessions the outcome of one day reaches over; `asks`: what is asked of a
    day, without the conditions that choose the days. [] for a study that counts no share."""
    first = (rec.get("_raw") or {}).get("first") or {}
    if (first.get("measure") or {}).get("type") != "frequency":
        return []
    groups = [{"label": g.get("label"), "figure": g.get("measure") or {}} for g in first.get("groups") or [] if isinstance(g, dict)]
    pair = W._benchmark(groups)
    rows = [(str(g["label"]), g["figure"]) for g in pair] if pair else [(None, first["measure"])]
    plan = rec.get("plan") or {}
    asked = {str(g.get("label")): g.get("measure") or plan.get("measure") for g in plan.get("groups") or [] if isinstance(g, dict)}
    of = [asked.get(name) or plan.get("measure") for name, _ in rows]
    return [{"name": name, "n": m.get("n"), "right": set(m.get("hits") or []), "wrong": set(m.get("misses") or []), "span": ST.horizon(asks),
             "asks": [name, plan.get("symbol"), asks]} for (name, m), asks in zip(rows, of)]


def _range(right: set, days: set, span: int) -> list | None:
    """The 95% range of a share as the study's own page gives it (`stats.allow_for_overlap`): days whose outcomes reach over their neighbours'
    are no independent draws, so whole blocks of weeks are; None where those are too few."""
    if not days or span < ST.OVERLAP_SPAN:
        return list(ST.wilson(len(right & days), len(days))) if days else None
    xs = sorted(days)
    r = ST.block_mean_interval([1.0 if d in right else 0.0 for d in xs], xs, span)
    return None if r["low"] is None else [100 * max(0.0, r["low"]), 100 * min(1.0, r["high"])]


def _share(count: dict, days: set) -> dict:
    k, n = len(count["right"] & days), len(days)
    return {"k": k, "n": n, "percent": 100 * k / n if n else None, "range": _range(count["right"], days, count["span"])}


def _parted(only_a: int, only_b: int, span: int) -> dict:
    """The days on which one was right and the other wrong: if neither rule is the better one they split evenly (the exact two-sided sign test). An
    outcome that spans several days is shared by its neighbours, so those days are no independent draws and no chance is given."""
    n = only_a + only_b
    p = None if span >= ST.OVERLAP_SPAN else min(1.0, 2 * sum(comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2 ** n) if n else 1.0
    return {"only_first": only_a, "only_second": only_b, "p_value": p}


def _left_out(own: list[set], counted: list[list[dict]], span: int) -> dict | None:
    """For two that ask the same of a day, one of which counts only some of the other's days: the shares on the days it leaves out, and how often chance
    alone would part the kept from the left out that far. The two sets share no day. Two different questions that happen to agree on every common day
    are no question with a condition added."""
    if [c["asks"] for c in counted[0]] != [c["asks"] for c in counted[1]]:
        return None
    for kept, every in ((0, 1), (1, 0)):
        if own[kept] and own[kept] < own[every]:
            rest = own[every] - own[kept]
            shares = [{"name": c["name"], **_share(c, rest)} for c in counted[every]]
            test = ST.two_proportions(len(counted[kept][0]["right"]), len(own[kept]), shares[0]["k"], shares[0]["n"]) if span < ST.OVERLAP_SPAN else None
            return {"kept_by": kept, "days": len(rest), "shares": shares, "p_value": test["p_value"] if test else None}
    return None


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
    who = symbols if len(set(symbols)) == len(symbols) else list(W.LETTERS[:len(recs)])
    own = [c[0]["right"] | c[0]["wrong"] for c in counted]
    both = set.intersection(*own)
    days = sorted(both, reverse=True)
    items = [{"id": r.get("result_id"), "letter": W.LETTERS[i], "who": who[i], "symbol": symbols[i], "title": W.title(r.get("plan")),
              "counts": [{"name": c["name"], "own": _share(c, c["right"] | c["wrong"]), "common": _share(c, both)} for c in counted[i]],
              "only_here": len(own[i] - both)} for i, r in enumerate(recs)]
    out = {"kind": "study", "items": items, "common": {"days": len(both), "first": days[-1] if days else None, "last": days[0] if days else None}, "pair": None}
    if len(recs) == 2:
        x, y = (c[0]["right"] & both for c in counted)
        span = max(_span(r) for r in recs)
        out["pair"] = {"both": len(x & y), "neither": len(both - x - y), **_parted(len(x - y), len(y - x), span), "left_out": _left_out(own, counted, span) if x == y else None}
    out["conclusion"] = _said(out)
    out["rows"] = [[d, *(1 if d in c[0]["right"] else 0 for c in counted)] for d in days]
    return out


def _did(item: dict, at: int) -> str:
    """What a count of days says: a rule with a name was right on them, anything else happened on them."""
    return "was right" if item["counts"][at]["name"] else "happened"


def _said(v: dict) -> dict:
    items, n = v["items"], v["common"]["days"]
    if not n:
        return {"lead": f"{'These two' if len(items) == 2 else 'These'} counted no day in common, so there is nothing to hold against each other.", "second": None, "why": None}

    if v["pair"] and v["pair"]["left_out"]:
        return _filtered(items, v["pair"]["left_out"])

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
        return W._and([f"{i['who']} (\u201c{W._cap(i['counts'][at]['name'] or i['title'])}\u201d) {_did(i, at)}{there} on {s['k']:,} ({W.percent(s['percent'])})" for i, s in zip(items, shares)])
    lead = f"On the {W._n(n, 'day')} {'both' if len(items) == 2 else 'all of them'} counted, {line(0)}."
    second, two, why = line(1, " there"), v["pair"], None
    if two:
        a, b = (i["who"] for i in items)
        parted = two["only_first"] + two["only_second"]
        if not parted:
            why = "Day by day, the two came out the same."
        else:
            does = {_did(i, 0) for i in items}
            did = {"was right": "was right", "happened": "had it"}[does.pop()] if len(does) == 1 else "said yes"
            why = f"They parted on {W._n(parted, 'day')}: {a} alone {did} on {two['only_first']:,}, {b} alone on {two['only_second']:,}."
            if two["p_value"] is not None:
                why += W.split_by_chance(two["p_value"])
    return {"lead": lead, "second": f"{second}." if second else None, "why": why}


def _filtered(items: list[dict], left: dict) -> dict:
    """The words for a question beside itself with a condition added: each one's own share, then the days the condition left out."""
    kept, every = items[left["kept_by"]], items[1 - left["kept_by"]]

    def line(at: int) -> str | None:
        if any(len(i["counts"]) <= at for i in items):
            return None
        a, b = kept["counts"][at], every["counts"][at]
        did = f"\u201c{W._cap(a['name'])}\u201d was right" if a["name"] else "It happened"
        return (f"{did} on {a['own']['k']:,} of the {W._n(a['own']['n'], 'day')} {kept['who']} counted ({W.percent(a['own']['percent'])}) "
                f"and on {b['own']['k']:,} of the {b['own']['n']:,} {every['who']} counted ({W.percent(b['own']['percent'])}).")
    rest, named = left["shares"][0], bool(kept["counts"][0]["name"])
    why = (f"{kept['who']} counted only some of {every['who']}'s days, and both came out the same on them. On the {W._n(left['days'], 'day')} it left out, "
           f"{'the rule was right' if named else 'it happened'} on {rest['k']:,} ({W.percent(rest['percent'])}).")
    if left["p_value"] is not None:
        why += (f" {W.gap_by_chance(left['p_value'], 'a gap like that').removesuffix(', so it could be chance')}, so it is not shown to matter which days are left out." if left["p_value"] > 0.05 else
                " Chance alone would rarely give a gap that wide. It is still one past period.")
    return {"lead": line(0), "second": line(1), "why": why}
