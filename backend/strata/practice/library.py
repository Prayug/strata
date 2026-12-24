"""The practice sets as entries of the Library, in the shape strata.plan.library gives its own. An open round is only counted, never described."""
from __future__ import annotations

from strata.practice import sets
from strata.practice.words import many, money


def entries() -> list[dict]:
    return [_entry(sets.row(k)) for k in sets.all_sets()]


def _entry(r: dict) -> dict:
    words = {"in_progress": f"{r['decided']} of {many(r['count'], 'round')} decided", "finished": many(r["count"], "round"),
             "stopped": f"Ended after {r['decided']} of {many(r['count'], 'round')}"}[r["state"]]
    if r["traded"]:
        words += f". {money(r['net'], plus=True)} over {many(r['traded'], 'trade')}, a coin flip {money(r['coin_net'], plus=True)}"
    return {"ref": f"practice:{r['id']}", "kind": "practice", "stale": None, "title": r["title"], "question": "", "headline": words + ".", "figure": words + ".",
            "symbol": r["symbol"], "status": r["state"], "created": r["created"], "source": "practice", "source_label": "Practice", "href": f"/practice/{r['id']}",
            "group": "", "seq": None, "uses": [], "consulted": [], "_id": r["id"], "_reading": "", "_origin": None}  # the last three are for its list alone
