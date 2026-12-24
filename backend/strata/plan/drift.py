"""What came out differently between two stored results of one plan: day by day for a study, trade by trade for a backtest.

When 1,385 of 2,720 days becomes 1,388 of 2,724, the reason is in the days: some are new, some are gone, some came out otherwise. They
are found by laying the two stored records side by side; nothing is calculated again, and nothing is said that they do not show.

A backtest's trades are matched by the day, the position and the planned time they were entered at, so that a trade whose fill moved by a
minute is the same trade with another result, not one that vanished and one that appeared.

The days are not all there is: a corrected price can move a day into another group while it comes out as before, and a range worked out
another way can take in zero. "Came out the same" is said only when the days, the groups they fall in, the figures, the likely ranges and what is
concluded from them are the same; otherwise what changed is named, first what changes the reading (`apart`, in that order). A figure or a range
that only one of the two records holds is no difference, except a range that is no longer given.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterator
from typing import Any

from strata.plan import insight as I
from strata.plan import words as W

MOST = 400        # differences listed; all are counted
NAMED = 3         # dates named in a sentence; more are only counted
ENDS = {"hit": "it did", "miss": "it did not", "unknown": "not known", "target": "target first", "stop": "stop first", "both": "both in one bar",
        "neither": "neither", "a_first": "the first came first", "b_first": "the second came first", "same_minute": "both in one minute", "counted": "counted"}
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


def _come(raw: dict) -> Iterator[tuple[str, str, Any]]:
    """(day, column, what it came to) of one measure, for each kind that keeps its days; the column is "" except in a list of values."""
    for key, word in (("hits", "hit"), ("misses", "miss"), ("unknown", "unknown")):
        yield from ((d, "", word) for d in raw.get(key) or [])
    if isinstance(raw.get("dates"), dict):        # which of two came first
        yield from ((d, "", str(way)) for way, days in raw["dates"].items() for d in days or [])
    for x in raw.get("values") or []:             # a number, or a time of the day
        if isinstance(x, (list, tuple)) and len(x) >= 2 and isinstance(x[1], (int, float, str)):
            yield x[0], "", x[1]
    names = [str(c) for c in raw.get("columns") or []]
    for r in raw.get("rows") or []:               # the days themselves, each with some values
        yield from ((r.get("date"), names[k] if k < len(names) else str(k + 1), v) for k, v in enumerate(r.get("values") or [])) if isinstance(r, dict) else ()


def _days(rec: dict) -> dict[tuple, dict]:
    """Each day of a study with what it came to in every measure that keeps its days; the days that were counted where none does (how many
    days qualified, the course over the day)."""
    out: dict[tuple, dict] = {}
    for i, part in enumerate(I._measure_parts(rec)):
        for d, column, v in _come(part["raw"] or {}):
            out.setdefault((str(d)[:10],), {"date": str(d)[:10], "value": {}})["value"][(i, column)] = round(v, 6) if isinstance(v, float) else v
    first = (rec.get("_raw") or {}).get("first") or {}
    return out or {(str(d)[:10],): {"date": str(d)[:10], "value": {(0, ""): "counted"}} for d in first.get("selected") or []}


def _groups(rec: dict) -> dict[str, tuple[str, ...]]:
    """The groups each day of a study falls in, by their names; {} without any."""
    first, out = (rec.get("_raw") or {}).get("first") or {}, {}
    for g in [*(first.get("groups") or []), *(first.get("split") or [])]:
        for d in (g.get("selected") if "label" in g else g.get("dates")) or []:
            out[str(d)[:10]] = (*out.get(str(d)[:10], ()), str(g.get("label") or g.get("group")))
    return out


def _rows(rec: dict) -> dict[tuple, dict]:
    out, seen = {}, Counter()
    for r in rec.get("_rows") or []:
        name = tuple(str(r.get(k)) for k in ROW_NAMES if k in r)
        seen[name] += 1
        rest = {k: round(v, 6) if isinstance(v, float) else v for k, v in r.items() if k not in ROW_NAMES}
        out[(*name, seen[name])] = {"date": str(r.get("trade_date") or "")[:10], "value": rest, "of": {k: r[k] for k in ROW_NAMES if r.get(k) is not None}}
    _which(list(out.values()))
    return out


def _which(rows: list[dict]) -> None:
    """Where one day has several rows, each says which it is: by what the rows of that day differ in."""
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["date"], []).append(r)
    for same in by.values():
        parts = [k for k in ("time", "start", "window", "side", "move", "label") if len({str(r["of"].get(k)) for r in same}) > 1]
        for r in same:
            r["what"] = ", ".join(_part(k, r["of"][k], r["date"]) for k in parts if k in r["of"]) or None


def _part(name: str, v: Any, on: str) -> str:
    if name == "time":
        from datetime import datetime
        try:
            return I._clock(datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp(), on) or str(v)
        except ValueError:
            return str(v)
    return f"{v:,g} points" if name == "move" and isinstance(v, (int, float)) else str(v).replace("_", " ")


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
    if isinstance(a, dict) and isinstance(b, dict) and not any(isinstance(k, tuple) for k in (*a, *b)):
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
        if first is not None and isinstance(first, tuple):
            return "; ".join((f"{column} " if column else "") + (ENDS.get(v, v) if isinstance(v, str) else "no value" if v is None else f"{v:,g}" if column else I._value_text(rec, i, v))
                             for (i, column), v in sorted(x.items()))
    return ""


def _apart(rec: dict, a: Any, b: Any) -> tuple[str, str]:
    """What two outcomes of one day say, only where they differ."""
    if isinstance(a, dict) and isinstance(b, dict) and a.get("outcome") == b.get("outcome"):
        keys = [k for k in sorted({*a, *b}, key=str) if a.get(k) != b.get(k) and (isinstance(k, tuple) or (k in a and k in b))]
        if keys and isinstance(keys[0], tuple):
            return _words(rec, {k: a[k] for k in keys if k in a}) or "not counted", _words(rec, {k: b[k] for k in keys if k in b}) or "not counted"
        k = keys[0]
        return f"{str(k).replace('_', ' ')} {a.get(k)}", f"{str(k).replace('_', ' ')} {b.get(k)}"
    return _words(rec, a), _words(rec, b)


def _on(dates: list[str]) -> str:
    ds = list(dict.fromkeys(dates))
    return f" ({W._and([I.day_words(d) for d in ds])})" if len(ds) <= NAMED else ""


# ------------------------------------------------------------------------------------------------ figures, ranges, and what is concluded
def _leaves(x: Any, path: str = "") -> Iterator[tuple[str, float]]:
    if isinstance(x, dict):
        for k, v in x.items():
            yield from _leaves(v, f"{path}.{k}" if path else str(k))
    elif isinstance(x, (list, tuple)):
        for k, v in enumerate(x):
            yield from _leaves(v, f"{path}[{k}]")
    elif isinstance(x, (int, float)) and not isinstance(x, bool):
        yield path, float(x)


def _alike(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def _figures(rec: dict) -> tuple[dict[str, float], dict[str, tuple[float, float]]]:
    """(every number of the stored figures by where it stands, every likely range by its name) of all measures."""
    parts = {"figures": rec.get("figures") or {}, **{f"more[{i}]": m.get("figures") or {} for i, m in enumerate(rec.get("more") or []) if isinstance(m, dict)}}
    all_, ends = dict(_leaves(parts)), {}
    for k, v in _leaves({"intervals": rec.get("intervals") or {}}):
        all_[k] = v
    for k in [k for k in all_ if k.startswith("intervals.") or "interval" in k]:
        v, m = all_.pop(k), re.fullmatch(r"(.+)\[([01])\]", k)
        if m:
            ends.setdefault(m[1], [None, None])[int(m[2])] = v
    return all_, {k: (v[0], v[1]) for k, v in ends.items() if None not in v}


NAMED_FIGURES = ((r"\.steps\[", "the course over the day"), (r"\.buckets\[", "the times of the day"), (r"net_pnl$|net$", "the total"), (r"average_(trade|pnl)$", "the average trade"),
                 (r"other_|baseline", "the other days"), (r"drawdown", "the deepest fall"), (r"cost|slippage|commission", "the costs"), (r"percent$|\.k$|_first$", "the share"),
                 (r"\bmean$", "the average"), (r"median", "the middle value"))


def _name(path: str) -> str | None:
    return next((words for pattern, words in NAMED_FIGURES if re.search(pattern, path)), None)


def _range_words(rec: dict, name: str, r: tuple[float, float]) -> str:
    last = name.rsplit(".", 1)[-1]
    if "pnl" in last or "trade" in last:
        return f"{W.money(r[0], abs(r[0]) < 1000)} to {W.money(r[1], abs(r[1]) < 1000)}"
    if "percent" in last or last == "interval_95":
        return f"{r[0]:.1f}% to {r[1]:.1f}%"
    if last == "mean_interval_95":
        i = re.match(r"more\[(\d+)\]", name)
        return " to ".join(I._value_text(rec, int(i[1]) + 1 if i else 0, x) for x in r)
    return (f"{r[0]:,.3f} to {r[1]:,.3f}" if "correlation" in last else f"{r[0]:,.1f} to {r[1]:,.1f}" + (" points" if rec.get("asset_class") == "future" else "")).replace("-", "\u2212")


# what a futures result's ranges are of; ":asia" or ":20" behind the name says of which session or how many points
RANGES = {"broken_percent": "the share of days it broke", "continuation_percent": "the share that went on", "reversal_percent": "the share that turned back", "both_percent": "the share with both sides broken",
          "target_first_percent": "the share with the target first", "reached_percent": "the share that moved", "then_up_percent": "the share that rose afterwards", "then_mean_change": "the average change afterwards",
          "mean_range_points": "the average range", "mean_up_points": "the average rise", "mean_change_points": "the average change", "up_mean": "the average move up", "down_mean": "the average move down"}


def _range_of(rec: dict, name: str) -> str:
    """What a likely range is the range of. A result can hold a dozen, and one said without its name was taken for that of the figure the page opens with (V14)."""
    last, _, of = name.rsplit(".", 1)[-1].partition(":")
    if last in RANGES:
        from strata.futures.words import SESSION
        return RANGES[last] + (f" by {of} points" if last == "reached_percent" and of else f" of {SESSION.get(of, of.replace('_', ' '))}" if of else "")
    what = "the total" if "net_pnl" in last else "the average trade" if "pnl" in last or "trade" in last else "the correlation" if "correlation" in last \
        else "the share" if "percent" in last or last == "interval_95" else "the average"
    if (g := re.search(r"groups\[(\d+)\]", name)) and (label := _label(rec, name, int(g[1]))):
        return f"{what} of \u201c{label}\u201d"
    return f"{what} on the other days" if "baseline" in name or "other" in name else what


def _label(rec: dict, name: str, i: int) -> str | None:
    m = re.match(r"more\[(\d+)\]", name)
    figures = (((rec.get("more") or [])[int(m[1])] if m else rec).get("figures") or {}).get("groups") or []
    return figures[i].get("label") if i < len(figures) and isinstance(figures[i], dict) else None


def _lead_first(names: list[str], ranges: dict, lead: str | None) -> list[str]:
    """The range of the figure the page opens with before the others: of those that hold it, the one it lies nearest the middle of."""
    m = re.search(r"([\d,]+(?:\.\d+)?)%", lead or "") or re.search(r"([\d,]+(?:\.\d+)?) points", lead or "")
    if not m:
        return names
    x = float(m[1].replace(",", ""))
    return sorted(names, key=lambda k: abs(sum(ranges[k]) / 2 - x) if ranges[k][0] <= x <= ranges[k][1] else math.inf)


def _concluded(rec: dict) -> dict:
    """The conclusion the result's page opens with, written from what the record holds; {} where that kind has none."""
    try:
        if rec.get("asset_class") == "future":
            from strata.futures import tools as FT, words as FW
            view = FT.library_view(rec)
            return FW.conclusion({**rec, **{k: view[k] for k in ("figures", "intervals") if view.get(k)}}) or {}
        return W.conclusion({**rec, "measures": I.study_measures(rec)} if rec.get("kind") == "study" else rec) or {}
    except Exception:  # noqa: BLE001  (a record of another version: its figures are compared without it)
        return {}


def _turned(then: dict, now: dict, a: tuple, b: tuple, ca: dict, cb: dict) -> str | None:
    """What reads the other way now, in a sentence: a profit that is a loss, a rule that is no longer the better one, a range that takes in zero, a
    difference that chance alone would give. None when nothing does."""
    side = lambda x: (x > 0) - (x < 0)  # noqa: E731
    (fa, ra), (fb, rb) = a, b
    if then.get("kind") == "backtest" and "figures.net_pnl" in fa and "figures.net_pnl" in fb:
        x, y = fa["figures.net_pnl"], fb["figures.net_pnl"]
        if side(round(x, 2)) != side(round(y, 2)):
            did = lambda v: "broke even" if abs(v) < 0.005 else f"{'made' if v > 0 else 'lost'} {W.money(abs(v), True)}"  # noqa: E731
            return f"Before, it {did(x)}; now it {did(y)}."
    x, y = ca.get("gap_points"), cb.get("gap_points")
    if x is not None and y is not None and side(x) != side(y):
        how = lambda v: "better" if v > 0 else "worse" if v < 0 else "neither better nor worse"  # noqa: E731
        return f"\u201c{W._cap(cb['asked'])}\u201d does {how(y)} than \u201c{W._cap(cb['benchmark'])}\u201d now; before, it did {how(x)}." if side(y) else \
            f"\u201c{W._cap(cb['asked'])}\u201d was right exactly as often as \u201c{W._cap(cb['benchmark'])}\u201d now; before, it did {how(x)}."
    for name in (n for n in ra if n in rb and re.search(r"pnl|trade|mean_change|mean_interval|correlation", n.rsplit(".", 1)[-1])):
        was, is_ = (1 if r[0] > 0 else -1 if r[1] < 0 else 0 for r in (ra[name], rb[name]))
        if was != is_:
            both = f"({_range_words(now, name, rb[name])}; before {_range_words(then, name, ra[name])})"
            return f"The likely range of {_range_of(now, name)} takes in zero now {both}: it is no longer more than luck can give." if is_ == 0 else \
                f"The likely range of {_range_of(now, name)} leaves out zero now {both}: luck alone would rarely give it." if was == 0 else f"The likely range of {_range_of(now, name)} is on the other side of zero now {both}."
    chances = [("figures.measure.against_other_sessions.p_value", "The gap to the other days"), ("figures.difference.p_value", "The difference between the groups")]
    found = [(fa[k], fb[k], who) for k, who in chances if k in fa and k in fb]
    if (ca.get("paired") or {}).get("p_value") is not None and (cb.get("paired") or {}).get("p_value") is not None:
        found.insert(0, (ca["paired"]["p_value"], cb["paired"]["p_value"], "The difference between the two rules"))
    for was, is_, who in found:
        if (was > 0.05) != (is_ > 0.05):
            return f"{who} is {'no longer more' if is_ > 0.05 else 'now more'} than chance usually gives: chance alone would give it {I.times_in_100(is_)}, before {I.times_in_100(was)}."
    return None


def _others(then: dict, now: dict, a: tuple, b: tuple, lead: str | None = None) -> tuple[str | None, str | None]:
    """(what of the figures, what of the ranges is not the same), each in a sentence."""
    (fa, ra), (fb, rb) = a, b
    moved = [k for k in fa if k in fb and not _alike(fa[k], fb[k]) and "p_value" not in k and not k.endswith(("t_against_zero", "t_statistic"))]
    said = None
    if moved:
        names = list(dict.fromkeys(n for n in (_name(k) for k in moved) if n))
        said = f"{W._cap(W._and(names[:3]))} {'are' if len(names) > 1 or names[0].endswith(('days', 'costs')) or names[0].startswith('the times') else 'is'} not the same." if names else \
            f"{W._n(len(moved), 'of its figures is', 'of its figures are')} not the same."
    gone, apart = [k for k in ra if k not in rb], [k for k in ra if k in rb and not all(_alike(x, y) for x, y in zip(ra[k], rb[k]))]
    if gone and not rb:
        return said, "Its likely range is no longer given."
    if not apart:
        return said, None
    k, more = _lead_first(apart, rb, lead)[0], len(apart) > 1
    return said, f"Its likely range{'s are' if more else ' is'} worked out otherwise now: {_range_of(now, k) + ' ' if len(rb) > 1 else ''}{_range_words(now, k, rb[k])}, before {_range_words(then, k, ra[k])}."


def between(then: dict, now: dict) -> dict | None:
    """The difference between an earlier stored result and a later one of the same plan. None when they cannot be laid side by side: they are not
    results of one kind, or one of them is withheld (its days and trades are not shown as results). `apart` names what is not the same, of
    "conclusion", "days", "groups", "figures" and "ranges"; it is empty when they are the same."""
    if _kind(then) != _kind(now) or not all(I.confirmed(r) or I.no_result(r) for r in (then, now)):
        return None
    trades, unit = then.get("kind") == "backtest", _unit(now)
    if trades:
        by_time = all(t.get("signal_ts") or r.get("asset_class") for r in (then, now) for t in I._trades(r))
        a, b, unit = _trades(then, by_time), _trades(now, by_time), "trade"
    elif then.get("asset_class") == "future":
        a, b = _rows(then), _rows(now)
    else:
        a, b = _days(then), _days(now)
    if not a and not b and trades:
        return {"unit": "trade", "then": 0, "now": 0, "same": 0, "gone": 0, "new": 0, "changed": 0, "moved": 0, "rows": [], "money": None, "apart": [], "words": "Neither made a trade."}
    gone, new = [k for k in a if k not in b], [k for k in b if k not in a]
    changed = [k for k in a if k in b and _unlike(a[k]["value"], b[k]["value"])]
    ga, gb = (_groups(then), _groups(now)) if not trades else ({}, {})
    moved = [k for k in a if k in b and k not in changed and ga and gb and ga.get(a[k]["date"], ()) != gb.get(b[k]["date"], ())]
    row = lambda x, **kw: {"date": x["date"], "what": x.get("what"), "by": None, "then_n": None, "now_n": None, **kw}  # noqa: E731
    rows = [row(a[k], was=_words(then, a[k]["value"]) or "counted", now=None, by=-a[k]["value"] if trades else None, then_n=a[k].get("n")) for k in gone]
    rows += [row(b[k], was=None, now=_words(now, b[k]["value"]) or "counted", by=b[k]["value"] if trades else None, now_n=b[k].get("n")) for k in new]
    for k in changed:
        was, is_ = _apart(now, a[k]["value"], b[k]["value"])
        rows.append(row(b[k], was=was, now=is_, by=round(b[k]["value"] - a[k]["value"], 2) if trades else None, then_n=a[k].get("n"), now_n=b[k].get("n")))
    rows += [row(b[k], was=" and ".join(ga.get(a[k]["date"], ())) or "in no group", now=" and ".join(gb.get(b[k]["date"], ())) or "in no group") for k in moved]
    rows.sort(key=(lambda r: (-abs(r["by"] or 0), r["date"])) if trades else (lambda r: r["date"]))
    money = None
    if trades and rows:
        money = {"then": round(float((then.get("figures") or {}).get("net_pnl") or 0), 2), "now": round(float((now.get("figures") or {}).get("net_pnl") or 0), 2),
                 "gone": round(-sum(a[k]["value"] for k in gone), 2), "new": round(sum(b[k]["value"] for k in new), 2),
                 "changed": round(sum(b[k]["value"] - a[k]["value"] for k in changed), 2)}
        # said only when it is so: the trades add up to the whole difference between the two totals
        money["explained"] = abs(money["now"] - money["then"] - money["gone"] - money["new"] - money["changed"]) < 0.01
    out = {"unit": unit, "then": len(a), "now": len(b), "same": len(a) - len(gone) - len(changed) - len(moved), "gone": len(gone), "new": len(new), "changed": len(changed),
           "moved": len(moved), "rows": rows[:MOST], "money": money}
    fa, fb, ca, cb = _figures(then), _figures(now), _concluded(then), _concluded(now)
    turned, (figures, ranges) = _turned(then, now, fa, fb, ca, cb), _others(then, now, fa, fb, cb.get("lead"))
    if not turned and not rows and not figures and not ranges:  # nothing stored says why, so the two sentences are shown
        k = next((k for k in ("lead", "second", "why") if ca.get(k) != cb.get(k)), None) if ca and cb else None
        turned = None if not k else f"It now says as well: \u201c{cb[k]}\u201d" if not ca.get(k) else f"It no longer says: \u201c{ca[k]}\u201d" if not cb.get(k) else \
            f"It now says: \u201c{cb[k]}\u201d Before, it said: \u201c{ca[k]}\u201d"
    out["apart"] = [what for what, is_ in (("conclusion", turned), ("days", gone or new or changed), ("groups", moved), ("figures", figures), ("ranges", ranges)) if is_]
    dates = [a[k]["date"] for k in gone], [b[k]["date"] for k in new], [b[k]["date"] for k in changed], [b[k]["date"] for k in moved]
    if rows:   # other days have other figures and ranges: that is not said a second time
        said = [turned, _said(out, *dates, max((x["date"] for x in a.values()), default=""))]
    elif out["apart"]:
        kept = f"{'Its one ' + unit + ' is' if len(b) == 1 else f'Its {_n(len(b), unit)} are'} the same{', to the cent' if trades else ''}." if b else None
        said = [turned, figures, ranges if not turned or "likely range" not in turned else None, kept]
    else:
        said = [_said(out, *dates, "") if b else "Every figure came out the same."]
    out["words"] = " ".join(x for x in said if x)
    return out


def _said(d: dict, gone: list[str], new: list[str], changed: list[str], moved: list[str], last: str) -> str:
    one, n = d["unit"], d["now"]
    if not (gone or new or changed or moved):
        return f"{'The one ' + one if n == 1 else f'All {_n(n, one)}'} came out the same{', to the cent' if one == 'trade' else ''}."
    if new and not gone and not changed and not moved and min(new) > last:
        days = sorted(set(new))
        when = f", {I.day_words(days[0])}" + (f" to {I.day_words(days[-1])}" if len(days) > 1 else "")
        return f"{_n(len(new), one, 'later ')} {'is' if len(new) == 1 else 'are'} new{when}; the {_n(d['same'], one)} before {'it' if len(new) == 1 else 'them'} came out the same."
    parts = [f"{_n(len(gone), one)} {'is' if len(gone) == 1 else 'are'} not there any more{_on(gone)}"] if gone else []
    parts += [f"{len(new):,} {'is' if len(new) == 1 else 'are'} new{_on(new)}" if parts else f"{_n(len(new), one)} {'is' if len(new) == 1 else 'are'} new{_on(new)}"] if new else []
    parts += [f"{len(changed):,} came out differently{_on(changed)}" if parts else f"{_n(len(changed), one)} came out differently{_on(changed)}"] if changed else []
    parts += [(f"{len(moved):,}" if parts else _n(len(moved), one)) + f" now {'falls' if len(moved) == 1 else 'fall'} in another group{_on(moved)}"] if moved else []
    return W._cap(W._and(parts)) + (f"; the other {d['same']:,} {'is' if d['same'] == 1 else 'are'} the same." if d["same"] else ".")
