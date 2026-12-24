"""What came out differently between two stored results of one plan: day by day for a study, trade by trade for a backtest.

When 1,385 of 2,720 days becomes 1,388 of 2,724, the reason is in the days: some are new, some are gone, some came out otherwise. They
are found by laying the two stored records side by side; nothing is calculated again, and nothing is said that they do not show.

A backtest's trades are matched by the day, the position and the planned time they were entered at, so that a trade whose fill moved by a
minute is the same trade with another result, not one that vanished and one that appeared.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from strata.plan import insight as I
from strata.plan import words as W

MOST = 400        # differences listed; all are counted
NAMED = 3         # dates named in a sentence; more are only counted
ENDS = {"hit": "it did", "miss": "it did not", "unknown": "not known", "target": "target first", "stop": "stop first", "both": "both in one bar",
        "neither": "neither"}
ROW_NAMES = ("trade_date", "window", "bucket", "time", "start", "side", "move", "label")  # what names a row of a futures study
# what one row of a futures study is; a day unless it is named here
ROWS = {"first_passage": "entry", "excursion": "entry", "time_to_move": "move", "sessions": "session", "level_break": "case", "time_profile": "stretch", "relationship": "bar"}
MANY = {"entry": "entries", "stretch": "stretches"}


def _planned(t: dict) -> Any:
    return t.get("signal_ts") or t.get("entry_ts") or t.get("entry_time")


def _trades(rec: dict, by_time: bool) -> dict[tuple, dict]:
    out, seen = {}, Counter()
    for t in I._trades(rec):
        on = str(t.get("trade_date") or t.get("entry_date") or t.get("entry_time") or "")[:10]
        name = (on, str(t.get("strategy") or t.get("side") or ""), str(_planned(t)) if by_time else "")
        seen[name] += 1
        out[(*name, seen[name])] = {"date": on, "value": round(float(t.get("pnl") or 0), 2), "n": t.get("id")}
    return out


def _days(rec: dict) -> dict[tuple, dict]:
    """Each day of a study with what it came to in every measure that keeps a list of days."""
    out: dict[tuple, dict] = {}
    for i, part in enumerate(I._measure_parts(rec)):
        raw = part["raw"] or {}
        for key in ("hits", "misses", "unknown"):
            for d in raw.get(key) or []:
                out.setdefault((str(d)[:10],), {"date": str(d)[:10], "value": {}})["value"][i] = {"hits": "hit", "misses": "miss"}.get(key, key)
        for x in raw.get("values") or []:
            if isinstance(x, (list, tuple)) and len(x) >= 2 and isinstance(x[1], (int, float)):
                out.setdefault((str(x[0])[:10],), {"date": str(x[0])[:10], "value": {}})["value"][i] = round(float(x[1]), 6)
    return out


def _rows(rec: dict) -> dict[tuple, dict]:
    out, seen = {}, Counter()
    for r in rec.get("_rows") or []:
        name = tuple(str(r.get(k)) for k in ROW_NAMES if k in r)
        seen[name] += 1
        rest = {k: round(v, 6) if isinstance(v, float) else v for k, v in r.items() if k not in ROW_NAMES}
        out[(*name, seen[name])] = {"date": str(r.get("trade_date") or "")[:10], "value": rest}
    return out


def _unit(rec: dict) -> str:
    """What one row of a study is: a day, except where a futures study follows several entries of one day or cuts it into parts."""
    return ROWS.get(((rec.get("plan") or {}).get("measure") or {}).get("type"), "day") if rec.get("asset_class") == "future" else "day"


def _n(n: int, one: str, before: str = "") -> str:
    return W._n(n, before + one, before + MANY.get(one, one + "s"))


def figure(rec: dict) -> str:
    """An answer in a few figures, for a table that sets an earlier one beside a later one; "" where only its sentence can say it."""
    if I.no_result(rec):
        return "no trade" if rec.get("kind") == "backtest" else "no day counted"
    if not I.confirmed(rec):
        return "withheld"
    f = rec.get("figures") or {}
    if rec.get("kind") == "backtest":
        n = f.get("trades")
        return f"{W.money(float(f.get('net_pnl') or 0), True)} on {W._n(n, 'trade')}" if isinstance(n, int) else ""
    if rec.get("asset_class") == "future":
        sides = [(s, f[s]) for s in ("long", "short") if isinstance(f.get(s), dict) and "target_first" in f[s]]
        return "; ".join(f"{s + ': ' if len(sides) > 1 else ''}target first {x['target_first']:,}, stop first {x['stop_first']:,}"
                         + (f", both in one bar {x['both_in_one_bar']:,}" if x.get("both_in_one_bar") else "") + f", of {x['entries']:,}" for s, x in sides)
    first = (I.study_measures(rec) or [{}])[0]
    groups = [g for g in first.get("groups") or [] if isinstance(g.get("figure"), dict)]
    if not groups:
        return _one(first.get("figure") or {})
    said = [f"{g['label']}: {_one(g['figure'])}" for g in groups if _one(g["figure"])]
    return "; ".join(said[:2]) + (f"; and {len(said) - 2} more" if len(said) > 2 else "")


def _one(f: dict) -> str:
    n = f.get("n")
    if f.get("type") == "frequency" and isinstance(n, int):
        return f"{f.get('k'):,} of {W._n(n, 'day')}" + (f" ({f['percent']:.1f}%)" if isinstance(f.get("percent"), (int, float)) else "")
    if f.get("type") == "race":
        return ", ".join(f"{w} {f[k]:,}" for k, w in (("a_first", "first"), ("b_first", "second"), ("same_minute", "both in one minute"), ("neither", "neither")) if f.get(k))
    return ""


def _unlike(a: Any, b: Any) -> bool:
    """Whether two outcomes differ. A row of a futures study is compared by what both records say of it: a later version that writes one more
    column has not found another outcome."""
    if isinstance(a, dict) and isinstance(b, dict) and not any(isinstance(k, int) for k in (*a, *b)):
        return any(a[k] != b[k] for k in a if k in b)
    return a != b


def _kind(rec: dict) -> str:
    return f"{rec.get('asset_class') or ''} {rec.get('kind') or ''}".strip()


def _words(rec: dict, x: Any) -> str:
    """One day's or one trade's outcome in words."""
    if isinstance(x, float) and rec.get("kind") == "backtest":
        return ("+" if x > 0 else "") + W.money(x, True)
    if isinstance(x, dict):
        first = next(iter(sorted(x)), None)
        if "outcome" in x:
            return ENDS.get(str(x["outcome"]), str(x["outcome"]).replace("_", " "))
        if first is not None and isinstance(first, int):
            return "; ".join(ENDS.get(v, v) if isinstance(v, str) else I._value_text(rec, i, v) for i, v in sorted(x.items()))
    return ""


def _apart(rec: dict, a: Any, b: Any) -> tuple[str, str]:
    """What two outcomes of one day say, only where they differ."""
    if isinstance(a, dict) and isinstance(b, dict) and a.get("outcome") == b.get("outcome"):
        keys = [k for k in sorted({*a, *b}, key=str) if a.get(k) != b.get(k) and (isinstance(k, int) or (k in a and k in b))]
        if keys and isinstance(keys[0], int):
            return _words(rec, {k: a[k] for k in keys if k in a}) or "not counted", _words(rec, {k: b[k] for k in keys if k in b}) or "not counted"
        k = keys[0]
        return f"{str(k).replace('_', ' ')} {a.get(k)}", f"{str(k).replace('_', ' ')} {b.get(k)}"
    return _words(rec, a), _words(rec, b)


def _on(dates: list[str]) -> str:
    ds = list(dict.fromkeys(dates))
    return f" ({W._and([I.day_words(d) for d in ds])})" if len(ds) <= NAMED else ""


def between(then: dict, now: dict) -> dict | None:
    """The difference between an earlier stored result and a later one of the same plan. None when they cannot be laid side by side: they are not
    results of one kind, or one of them is withheld (its days and trades are not shown as results)."""
    if _kind(then) != _kind(now) or not all(I.confirmed(r) or I.no_result(r) for r in (then, now)):
        return None
    trades = then.get("kind") == "backtest"
    if trades:
        by_time = all(t.get("signal_ts") or r.get("asset_class") for r in (then, now) for t in I._trades(r))
        a, b = _trades(then, by_time), _trades(now, by_time)
    elif then.get("asset_class") == "future":
        a, b = _rows(then), _rows(now)
    else:
        a, b = _days(then), _days(now)
    if not a and not b:
        return None if not trades else {"unit": "trade", "then": 0, "now": 0, "same": 0, "gone": 0, "new": 0, "changed": 0, "rows": [], "money": None,
                                        "words": "Neither made a trade."}
    gone, new = [k for k in a if k not in b], [k for k in b if k not in a]
    changed = [k for k in a if k in b and _unlike(a[k]["value"], b[k]["value"])]
    rows = [{"date": a[k]["date"], "was": _words(then, a[k]["value"]) or "counted", "now": None, "by": -a[k]["value"] if trades else None, "then_n": a[k].get("n"), "now_n": None} for k in gone]
    rows += [{"date": b[k]["date"], "was": None, "now": _words(now, b[k]["value"]) or "counted", "by": b[k]["value"] if trades else None, "then_n": None, "now_n": b[k].get("n")} for k in new]
    for k in changed:
        was, is_ = _apart(now, a[k]["value"], b[k]["value"])
        rows.append({"date": b[k]["date"], "was": was, "now": is_, "by": round(b[k]["value"] - a[k]["value"], 2) if trades else None, "then_n": a[k].get("n"), "now_n": b[k].get("n")})
    rows.sort(key=(lambda r: (-abs(r["by"] or 0), r["date"])) if trades else (lambda r: r["date"]))
    money = None
    if trades and rows:
        money = {"then": round(float((then.get("figures") or {}).get("net_pnl") or 0), 2), "now": round(float((now.get("figures") or {}).get("net_pnl") or 0), 2),
                 "gone": round(-sum(a[k]["value"] for k in gone), 2), "new": round(sum(b[k]["value"] for k in new), 2),
                 "changed": round(sum(b[k]["value"] - a[k]["value"] for k in changed), 2)}
        # said only when it is so: the trades add up to the whole difference between the two totals
        money["explained"] = abs(money["now"] - money["then"] - money["gone"] - money["new"] - money["changed"]) < 0.01
    out = {"unit": "trade" if trades else _unit(now), "then": len(a), "now": len(b),
           "same": len(a) - len(gone) - len(changed), "gone": len(gone), "new": len(new), "changed": len(changed), "rows": rows[:MOST], "money": money}
    out["words"] = _said(out, [a[k]["date"] for k in gone], [b[k]["date"] for k in new], [b[k]["date"] for k in changed], max((x["date"] for x in a.values()), default=""))
    return out


def _said(d: dict, gone: list[str], new: list[str], changed: list[str], last: str) -> str:
    one, n = d["unit"], d["now"]
    if not (gone or new or changed):
        return f"{'The one ' + one if n == 1 else f'All {_n(n, one)}'} came out the same{', to the cent' if one == 'trade' else ''}."
    if new and not gone and not changed and min(new) > last:
        days = sorted(set(new))
        when = f", {I.day_words(days[0])}" + (f" to {I.day_words(days[-1])}" if len(days) > 1 else "")
        return f"{_n(len(new), one, 'later ')} {'is' if len(new) == 1 else 'are'} new{when}; the {_n(d['same'], one)} before {'it' if len(new) == 1 else 'them'} came out the same."
    parts = [f"{_n(len(gone), one)} {'is' if len(gone) == 1 else 'are'} not there any more{_on(gone)}"] if gone else []
    parts += [f"{len(new):,} {'is' if len(new) == 1 else 'are'} new{_on(new)}" if parts else f"{_n(len(new), one)} {'is' if len(new) == 1 else 'are'} new{_on(new)}"] if new else []
    parts += [f"{len(changed):,} came out differently{_on(changed)}" if parts else f"{_n(len(changed), one)} came out differently{_on(changed)}"] if changed else []
    return W._cap(W._and(parts)) + (f"; the other {d['same']:,} {'is' if d['same'] == 1 else 'are'} the same." if d["same"] else ".")
