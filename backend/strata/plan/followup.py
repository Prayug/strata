"""What a follow-up changed (V14).

"Same trade, but exit at 11:00" is answered with a plan the assistant writes anew, so nothing but a comparison of the two plans
shows that only the exit was changed. `changes` makes it, from the plans as they were executed (every default written out):
it names each part that differs, and an empty list is the proof that nothing does.

The words are those of the page (frontend/src/app/plan/edit.ts, `changesBetween`): the same fields under the same names, "close at
15:30 → 11:00". backend/tests/plan_changes.json holds pairs of plans with what is to be said of them, and both are tested against it.
What is no field there is said here by the plan's own sentences (the record's `parts`), where the page says "other parts".

`note` puts it into a run's answer to the assistant, `turn_changes` on the conversation's turn for the page, and `listing` is what the
assistant is told of the conversation's results before every later question. Read-time only: no figure is made here."""
from __future__ import annotations

import json
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Callable

Place = tuple  # of keys and positions: ("exits", "time", "clock")

RESULT_ID = re.compile(r"\b[0-9a-f]{12}\b")
_CLOCK = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_SKIP = ("symbol", "period", "assumptions", "kind", "series")
_CONDITION = re.compile(r"^(?:entry\.where|entry\.trigger|where|groups|positions\[\d+\]\.when|measure|more_measures|split_by)")
_NUMBERS = re.compile(r"^(?:exits|costs|account|size|entry|legs|positions|adds)")
_THRESHOLD = ("value", "percent", "points", "low", "high")
_SECTIONS = ("When", "Trade", "Study", "Conditions", "Exits", "Size and costs")
_PRICE_RULE = {"percent": (None, "%"), "multiple": (None, "× the entry price"), "dollars": ("$", "")}
_OP = {">=": "at least", "<=": "at most", ">": "more than", "<": "less than", "==": "exactly", "!=": "not"}


# ----------------------------------------------------------------------------- a place in a plan
def _get(obj: Any, place: Place) -> Any:
    for k in place:
        if isinstance(obj, dict):
            obj = obj.get(k)
        elif isinstance(obj, list) and isinstance(k, int) and 0 <= k < len(obj):
            obj = obj[k]
        else:
            return None
    return obj


def _with(obj: Any, place: Place, value: Any) -> Any:
    """A copy with the value at `place` replaced, where that place exists."""
    if not place:
        return value
    k, rest = place[0], place[1:]
    if isinstance(obj, dict) and k in obj:
        return {**obj, k: _with(obj[k], rest, value)}
    if isinstance(obj, list) and isinstance(k, int) and 0 <= k < len(obj):
        return [*obj[:k], _with(obj[k], rest, value), *obj[k + 1:]]
    return obj


def _same(a: Any, b: Any) -> bool:
    return _canon(a) == _canon(b)


def _canon(x: Any) -> Any:
    """A value as it is compared: 3 and 3.0 are one number, true and 1 are not."""
    if isinstance(x, dict):
        return tuple(sorted((str(k), _canon(v)) for k, v in x.items()))
    if isinstance(x, (list, tuple)):
        return tuple(_canon(v) for v in x)
    return (type(x).__name__, x) if isinstance(x, (bool, str)) or x is None else ("number", float(x))


def _flat(place: Place) -> str:
    return "".join(f"[{k}]" if isinstance(k, int) else f".{k}" for k in place).lstrip(".")


def _number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _clock(x: Any) -> bool:
    return isinstance(x, str) and bool(_CLOCK.match(x))


# ----------------------------------------------------------------------------- the fields, as the page names them
def _zone(z: Any) -> str:
    return str(z or "America/New_York").split("/")[-1].replace("_", " ")


def _nth(n: Any, items: Any) -> str:
    return f" {n + 1}" if isinstance(items, list) and len(items) > 1 else ""


def _point(p: Any) -> str:
    if not isinstance(p, dict):
        return "a price"
    d = p.get("day") or 0
    day = "" if d == 0 else "previous " if d == -1 else f"{-d} days earlier " if d < 0 else "next " if d == 1 else f"{d} days later "
    if p.get("type") in ("open", "close", "high", "low"):
        return f"{day}{p['type']}"
    if p.get("type") == "price":
        at = p.get("at") if isinstance(p.get("at"), dict) else {}
        return f"{day}{at.get('clock') or at.get('anchor') or 'price'}"
    return str(p.get("type") or "a value").replace("_", " ")


def _left(x: Any) -> str:
    x = x if isinstance(x, dict) else {}
    if x.get("type") == "change":
        return f"Move, {_point(x.get('from'))} to {_point(x.get('to'))}"
    of = _get(x, ("of", 0))
    if x.get("type") == "math" and x.get("op") == "abs" and isinstance(of, dict) and of.get("type") == "change":
        return f"Size of the move, {_point(of.get('from'))} to {_point(of.get('to'))}"
    return _capital(_point(x) if x.get("type") in ("open", "close", "high", "low", "price") else str(x.get("type") or "Value").replace("_", " "))


def _left_unit(x: Any) -> str | None:
    c = _get(x, ("of", 0)) if _get(x, ("type",)) == "math" else x
    return "%" if isinstance(c, dict) and c.get("type") == "change" and (c.get("unit") or "percent") == "percent" else None


def _capital(s: str) -> str:
    return s[:1].upper() + s[1:]


SIDES = {"long": "long", "short": "short", "random": "random (a coin flip)"}


def _leg_field(p: dict, place: Place, x: Any) -> dict:
    i = place.index("legs")
    leg, legs = _get(p, place[:i + 2]) or {}, _get(p, place[:i + 1]) or []
    label = (_get(p, place[:2]) or {}).get("label") if i else None
    part = ".".join(str(k) for k in place[i + 2:])
    who = ", ".join(w for w in (label, "" if len(legs) == 1 else f"{'sold' if leg.get('side') == 'sell' else 'bought'} {leg.get('right')}") if w)

    def say(text: str, **more) -> dict:
        return {"label": f"{who}: {text.lower()}" if who else text, "section": "Trade", **({"of": (*place[:i + 2], "strike", "type")} if part.startswith("strike.") else {}), **more}
    if part == "side":
        return say("Buy or sell", kind="choice", options={"buy": "buy", "sell": "sell"})
    if part == "right":
        return say("Call or put", kind="choice", options={"call": "call", "put": "put"})
    fixed = {"quantity": "Contracts in one unit", "expiration.days": "Days to expiration", "expiration.weeks_ahead": "Weeks further out"}
    if part in fixed:
        return say(fixed[part])
    kind, unit = (leg.get("strike") or {}).get("type"), "strikes" if part.endswith("strikes") else "points"
    return {"percent_otm": lambda: say("Strike, out of the money", after="%"), "delta": lambda: say("Strike, delta"), "fixed": lambda: say("Strike", before="$"),
            "premium": lambda: say("Strike, by price", before="$"), "from_leg": lambda: say("Width from the other leg", after=unit),
            "atm": lambda: say("Strike, away from the money", after=unit)}.get(kind, lambda: say(f"Strike, {part.replace('strike.', '')}"))()


def _size_field(p: dict, place: Place, x: Any) -> dict:
    t = str((p.get("size") or {}).get("type") or "contracts")
    if t == "contracts":
        return {"label": "Contracts a trade", "section": "Size and costs", "of": ("size", "type")}
    return {"label": "Risk a trade" if t.startswith("risk") else "Spend a trade", "section": "Size and costs", "of": ("size", "type"), **({"after": "% of the account"} if "percent" in t else {"before": "$"})}


def _price_rule(p: dict, place: Place, x: Any) -> dict:
    before, after = _PRICE_RULE[place[2]]
    target = place[1] == "profit_target"
    return {"label": "Take profit at" if target else "Stop at", "section": "Exits", "before": before, "rule": place[:2],
            "after": after if place[2] == "multiple" else f"{after} {'gain' if target else 'loss'}".strip()}


def _side_field(p: dict, place: Place, x: Any) -> dict:
    moved = (_get(p, ("entry", "type")) or "") in ("on_move", "on_break")
    return {"label": "Side", "section": "Trade", "kind": "choice",
            "options": {"follow": "with the move", "fade": "against the move", **SIDES} if moved else {**SIDES, "alternate": "alternate"}}


def _said(label: str, section: str, **more) -> Callable:
    return lambda p, place, x: {"label": label, "section": section, **more}


def _anchored(label: str, holder: Callable) -> Callable:
    def make(p: dict, place: Place, x: Any) -> dict | None:
        anchor = _get(p, (*place[:-1], "anchor"))
        return {"label": label + holder(p, place), "section": "When", "after": f"min after the {anchor}"} if anchor else None
    return make


_LEAST = {"label": "Least slippage", "section": "Size and costs", "before": "$", "after": "a share"}

_RULES: list[tuple[re.Pattern, Callable]] = [(re.compile(r), f) for r, f in (
    (r"^entry\.at\[(\d+)\]\.clock$", lambda p, place, x: {"label": f"Enter at{_nth(place[2], _get(p, ('entry', 'at')))}", "section": "When", "zone": _get(p, (*place[:-1], "zone"))}),
    (r"^entry\.at\[(\d+)\]\.minutes$", _anchored("Enter", lambda p, place: _nth(place[2], _get(p, ("entry", "at"))))),
    (r"^exits\.time\.clock$", lambda p, place, x: {"label": "Close at", "section": "When", "zone": _get(p, ("exits", "time", "zone"))}),
    (r"^exits\.time\.minutes$", _anchored("Close", lambda p, place: "")),
    (r"^exits\.after_minutes$", _said("Close after", "When", after="min")),
    (r"^exits\.sessions_later$", _said("Trading days held", "When")),
    (r"^exits\.(profit_target|stop_loss)\.(percent|multiple|dollars)$", _price_rule),
    (r"^exits\.underlying_(up|down)$", lambda p, place, x: {"label": f"Close if {p.get('symbol') or 'it'} {'rises' if place[1] == 'underlying_up' else 'falls'}", "section": "Exits", "after": "%"}),
    (r"^exits\.stop$", _said("Stop", "Exits", after="points")),
    (r"^exits\.targets\[(\d+)\]\.distance$", lambda p, place, x: {"label": f"Target{_nth(place[2], _get(p, ('exits', 'targets')))}", "section": "Exits", "after": "points"}),
    (r"^exits\.targets\[(\d+)\]\.(contracts|fraction|share)$", lambda p, place, x: {"label": f"Target {place[2] + 1}, {place[3]}", "section": "Exits"}),
    (r"^exits\.flat_at(\.clock)?$", _said("Flat by", "When")),
    (r"^entry\.at(\.clock)?$", _said("Enter at", "When")),
    (r"^direction$", _side_field),
    (r"^seed$", _said("Seed of the coin flip", "Trade")),
    (r"^size\.contracts$", _said("Contracts", "Size and costs")),
    (r"^costs\.commission_per_side$", _said("Commission", "Size and costs", before="$", after="a side")),
    (r"^costs\.slippage_ticks$", _said("Slippage", "Size and costs", after="ticks a side")),
    (r"^bar_minutes$", _said("Bar size", "Study", after="min")),
    (r"^measure\.(target|stop)$", lambda p, place, x: {"label": "Reaches" if place[1] == "target" else "Before it goes the other way", "section": "Study", "after": "points"}),
    (r"^measure\.side$", _said("Side", "Study", kind="choice", options={"long": "long", "short": "short", "both": "both, apart", "random": "random (a coin flip)"})),
    (r"^measure\.entries\.at(\.clock)?$", _said("Starting at", "When")),
    (r"^measure\.horizon\.until(\.clock)?$", _said("Followed until", "When")),
    (r"^measure\.horizon\.minutes$", _said("Followed for", "When", after="min")),
    (r"^size\.value$", _size_field),
    (r"^account\.capital$", _said("Account", "Size and costs", before="$")),
    (r"^costs\.commission_per_contract$", _said("Commission", "Size and costs", before="$", after="a contract")),
    (r"^costs\.slippage_percent$", _said("Slippage", "Size and costs", after="% of each price")),
    (r"^costs\.slippage_dollars$", _said("Slippage, fixed", "Size and costs", before="$", after="a share")),
    (r"^costs\.slippage_at_least$", lambda p, place, x: {**_LEAST, "rule": place}),
    (r"^entry\.max_open$", _said("Open at the same time", "Size and costs")),
    (r"^(positions\[\d+\]\.)?legs\[\d+\]\.(right|side|quantity|strike\..+|expiration\..+)$", _leg_field),
    (r"^(positions\[\d+\]\.)?shares$", lambda p, place, x: {"label": f"{(_get(p, place[:2]) or {}).get('label') or 'Position'}: shares" if len(place) > 1 else "Shares", "section": "Trade"}),
)]


# A futures distance as it is stored: {points | ticks | percent | atr, atr_bars}; the bars mean something only beside "atr".
_UNITS = r"\.(points|ticks|percent|atr|atr_bars)$"
_DISTANCE = {"points": "points", "ticks": "ticks", "percent": "%", "atr": "× the average range"}
_LATER = object()  # not this rule's case after all: a later one names it


def _distance(label: str | Callable, section: str) -> Callable:
    def make(p: dict, place: Place, x: Any) -> dict | None:
        name = label if isinstance(label, str) else label(p, place)
        if place[-1] == "atr_bars":
            return None if (_get(p, place[:-1]) or {}).get("atr") is None else {"label": f"{name}: bars in the average range", "section": section}
        return {"label": name, "section": section, "after": _DISTANCE[place[-1]]}
    return make


def _first_stretch(p: dict, place: Place, x: Any) -> dict:
    up = _get(p, ("measure", "move", "op")) == ">="
    way = ("rises at least" if up else "falls at least") if (_number(x) and x >= 0) == up else "falls at most" if up else "rises at most"
    return {"label": f"First stretch {way}", "of_what": "First stretch", "op": way, "section": "Study", "after": {"percent": "%", "sigma": "× its usual move"}.get(place[2], "points")}


_FUTURES: list[tuple[re.Pattern, Callable]] = [(re.compile(r), f) for r, f in (
    (r"^exits\.stop" + _UNITS, _distance("Stop", "Exits")),
    (r"^exits\.targets\[(\d+)\]\.distance" + _UNITS, _distance(lambda p, place: f"Target{_nth(place[2], _get(p, ('exits', 'targets')))}", "Exits")),
    (r"^measure\.(target|stop|continuation|reversal)" + _UNITS,
     _distance(lambda p, place: {"target": "Reaches", "stop": "Before it goes the other way", "continuation": "Goes on by", "reversal": "Turns back by"}[place[1]], "Study")),
    (r"^entry\.move" + _UNITS, _distance("After a move of", "When")),
    (r"^entry\.within_minutes$", _said("Within", "When", after="min")),
    (r"^(entry|measure\.entries)\.minutes$", _said("Enter every", "When", after="min")),
    (r"^measure\.moves\[(\d+)\]$", lambda p, place, x: {"label": f"Move{_nth(place[2], _get(p, ('measure', 'moves')))}", "section": "Study", "after": "points"}),
    (r"^measure\.move\.(points|percent|sigma)$", _first_stretch),
    (r"^measure\.minutes$", _said("Opening range of the first", "Study", after="min")),
    (r"^measure\.bucket_minutes$", _said("Each part of the day", "Study", after="min")),
    (r"^exits\.max_minutes$", _said("Close after", "When", after="min")),
    (r"^measure\.watch\.(start|end)(\.clock)?$", lambda p, place, x: {"label": "Watched from" if place[2] == "start" else "Watched until", "section": "When"}),
    (r"^measure\.of\.(start|end)(\.clock)?$", lambda p, place, x: {"label": "The range from" if place[2] == "start" else "The range until", "section": "When"}),
    (r"^measure\.(given|then)\.(start|end)(\.clock)?$",
     lambda p, place, x: {"label": f"{'First' if place[1] == 'given' else 'Second'} stretch {'from' if place[2] == 'start' else 'until'}", "section": "When"}),
    (r"^measure\.side$", lambda p, place, x: _LATER if _get(p, ("measure", "type")) != "level_break" else
     {"label": "Broken at", "section": "Study", "kind": "choice", "options": {"either": "either end", "high": "its high", "low": "its low"}}),
    (r"^seed$", lambda p, place, x: {"label": "Seed of the coin flip", "section": "Trade"} if "random" in (p.get("direction"), _get(p, ("measure", "side"))) else None),
    (r"^exits\.targets\[(\d+)\]\.fraction$", lambda p, place, x: None if len(_get(p, ("exits", "targets")) or []) < 2 else
     {"label": f"Target {place[2] + 1}: share of the contracts", "section": "Exits"}),
    (r"^(account|size)\.equity$", _said("Account", "Size and costs", before="$")),
    (r"^(account|entry|size)\.max_open_trades$", _said("Open at the same time", "Size and costs")),
    (r"^costs\.slippage_ticks_target$", _said("Slippage on a target", "Size and costs", after="ticks")),
    (r"^measure\.(start|until)(\.clock)?$", lambda p, place, x: {"label": "Starting at" if place[1] == "start" else "Followed until", "section": "When"}),
)]


def fields(plan: Any) -> list[dict]:
    """The values of a plan that have a name of their own: {"places" (a time of day read by several conditions is one field), "label",
    "section", "kind" (number, clock or choice), "value", and as it applies "before", "after", "options", "zone", "rule" (the place of the
    target or stop it is the one number of), "unsaid" (what holds when the plan says nothing there), "of_what" and "op" (the two halves of the
    label of a threshold: what is compared, and how)}."""
    out: list[dict] = []
    clocks: dict[tuple, dict] = {}
    rules = [*_FUTURES, *_RULES] if str((plan or {}).get("kind") if isinstance(plan, dict) else "").startswith("futures_") else _RULES

    def put(place: Place, x: Any, label: str, section: str, **more) -> dict:
        f = {"places": [place], "label": label, "section": section, "kind": "clock" if _clock(x) else "number", "value": x, **more}
        out.append(f)
        return f

    def walk(x: Any, place: Place) -> None:
        if place and place[0] in _SKIP:
            return
        if isinstance(x, (dict, list)):
            for k, v in (x.items() if isinstance(x, dict) else enumerate(x)):
                walk(v, (*place, k))
            return
        flat = _flat(place)
        for pattern, make in rules:
            s = make(plan, place, x) if pattern.search(flat) else _LATER
            if s is _LATER:
                continue
            if s and (s.get("kind") == "choice" or _clock(x) or _number(x)):
                put(place, x, **{**({"zone": _get(plan, (*place[:-1], "zone"))} if _clock(x) and place[-1] == "clock" else {}), **s})
            return
        last, parent = str(place[-1]) if place else "", _get(plan, place[:-1])
        parent = parent if isinstance(parent, dict) else {}
        if _CONDITION.search(flat):
            if _clock(x):
                had = clocks.get((x, parent.get("zone")))
                if had:
                    had["places"].append(place)
                else:
                    clocks[(x, parent.get("zone"))] = put(place, x, "Price read at", "Conditions", zone=parent.get("zone"))
            elif _number(x) and last == "minutes" and parent.get("anchor"):
                put(place, x, "Price read", "Conditions", after=f"min after the {parent['anchor']}")
            elif _number(x) and last in _THRESHOLD:
                cmp = _get(plan, place[:-2]) if len(place) > 1 and place[-2] == "right" else None
                op = cmp.get("op") if isinstance(cmp, dict) else None
                left = f"{_left(cmp.get('left'))}," if op else ""
                put(place, x, f"{left} {_OP.get(op, op)}" if op else _capital(last.replace("_", " ")), "Conditions", after=_left_unit(cmp.get("left")) if isinstance(cmp, dict) else "%" if last == "percent" else None,
                    **({"of_what": left, "op": _OP.get(op, op)} if op else {}))
        elif _number(x) and _NUMBERS.search(flat) and last not in ("day", "minutes"):
            words = ", ".join(str(k + 1) if isinstance(k, int) else k.replace("_", " ") for k in place[1:])
            put(place, x, _capital(words), "Exits" if place[0] == "exits" else "Size and costs")
    if isinstance(plan, dict):
        walk(plan, ())
        if plan.get("kind") == "backtest" and isinstance(plan.get("exits"), dict) and (plan.get("legs") or any(b.get("legs") for b in plan.get("positions") or [])):
            for k, label, w in (("profit_target", "Take profit at", "gain"), ("stop_loss", "Stop at", "loss")):
                if not plan["exits"].get(k):  # a rule the plan does without: "stop at none → 50% loss" when the other has one
                    out.append({"places": [("exits", k, "percent")], "label": label, "section": "Exits", "kind": "number", "value": None, "after": f"% {w}", "rule": ("exits", k)})
            if plan.get("costs") and not plan["costs"].get("slippage_at_least"):
                out.append({**_LEAST, "places": [("costs", "slippage_at_least")], "kind": "number", "value": None, "rule": ("costs", "slippage_at_least")})
        if rules is not _RULES and _get(plan, ("measure", "type")) == "level_break":  # left unsaid in a plan while the bar that breaks the level counts
            out.append({"places": [("measure", "start")], "label": "Counting from", "section": "Study", "kind": "choice", "value": _get(plan, ("measure", "start")) or "break_bar", "unsaid": "break_bar",
                        "of": ("measure", "type"), "options": {"break_bar": "the bar that breaks it", "after_break_bar": "the bar after it"}})
    return sorted(out, key=lambda f: _SECTIONS.index(f["section"]))


# ----------------------------------------------------------------------------- words
def _plain(x: float) -> str:
    q = f"{Decimal(repr(x)).quantize(Decimal('0.000001'), ROUND_HALF_UP):,f}"
    return q.rstrip("0").rstrip(".") if "." in q else q


def _bare(f: dict, x: Any) -> str:
    """The number with only its sign of kind: "$0.70", "3%"."""
    if not _number(x):
        s = str(x)
    elif f.get("before") == "$" and abs(x) < 1000 and round(x, 2) == round(x, 6):
        s = f"{x:.2f}"
    else:
        s = _plain(x)
    return f"{f.get('before') or ''}{s}{'%' if (f.get('after') or '').startswith('%') else ''}"


def _told(f: dict, x: Any) -> tuple[dict, Any]:
    """The field and its number as they are told: minutes after a moment that are fewer than none are minutes before it."""
    after = f.get("after") or ""
    return ({**f, "after": after.replace(" after ", " before ", 1)}, -x) if _number(x) and x < 0 and after.startswith("min after the ") else (f, x)


def _say(f: dict, x: Any) -> str:
    if x is None:
        return "none"
    if f["kind"] == "choice":
        return (f.get("options") or {}).get(x) or str(x)
    if f["kind"] == "clock":
        return f"{x} {_zone(f['zone'])}" if f.get("zone") and f["zone"] != "America/New_York" else str(x)
    f, x = _told(f, x)
    after = f.get("after") or ""
    return _bare(f, x) + (after[1:] if after.startswith("%") else f" {after}" if after else "")


def _beside(f: dict, place: Place) -> list[Place]:
    """The places next to a value that say what it means: the zone of a time of day, the moment minutes are counted from, how a threshold
    is compared. Changed with it or without it, they are told with the value."""
    if f["kind"] == "clock":
        return [(*place[:-1], "zone")] if place[-1] == "clock" else []
    if (f.get("after") or "").startswith("min after the "):
        return [(*place[:-1], "anchor")]
    return [(*place[:-1], "op") if f["of_what"] == "First stretch" else (*place[:-2], "op")] if f.get("op") else []


def _named(f: dict) -> tuple[str, str]:
    """What a number is a number of: what a threshold is compared with (a time of day in that name is a field of its own), and its unit. Minutes are
    minutes whatever they are counted from: that is said."""
    unit = f.get("after") or ""
    return re.sub(r"\d\d:\d\d", "", f.get("of_what") or ""), "min" if unit.startswith("min after the ") else unit


def _change(f: dict, x: Any, g: dict, y: Any) -> str:
    """"commission $0.70 → $1.00 a contract": one value before, called `f` in its plan, and after, called `g`. What means the same in both is
    said once; a zone, a moment or a comparison that changed is said on both sides ("close at 15:30 New York → 12:30 Los Angeles")."""
    name = f["label"]
    if f["kind"] == "clock" and _zone(f.get("zone")) != _zone(g.get("zone")):
        was, now = f"{x} {_zone(f.get('zone'))}", f"{y} {_zone(g.get('zone'))}"
    elif f.get("op") != g.get("op"):
        name, was, now = f["of_what"], f"{f['op']} {_say(f, x)}", f"{g['op']} {_say(g, y)}"
    else:
        (f1, a), (g1, b) = _told(f, x), _told(g, y)
        once = f["kind"] == g["kind"] == "number" and a is not None and b is not None and all((f1.get(k) or "") == (g1.get(k) or "") for k in ("before", "after"))
        was, now = _bare(f1, a) if once else _say(f, x), _say(g, y)
    return f"{name[:1].lower() + name[1:]} {was} → {now}"


def _day(iso: str) -> str:
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{d.day} {d:%b} {d.year}"


def _period(p: Any) -> tuple[str, str]:
    p = p.get("period") if isinstance(p, dict) and isinstance(p.get("period"), dict) else {}
    return tuple(p.get(k) if isinstance(p.get(k), str) else "" for k in ("start", "end"))


def _dates(p: tuple[str, str]) -> str:
    a, b = p
    if not a and not b:
        return "every stored day"
    return f"{_day(a)} to {_day(b)}" if a and b else f"from {_day(a)} on" if a else f"up to {_day(b)}"


def _rest(plan: dict, known: list[dict]) -> dict:
    """What is left of a plan once its symbol, its dates and every field that was compared by itself are set aside. What was assumed is
    left out too: it is a note in words beside the plan, and changes nothing that is calculated."""
    q = {k: v for k, v in plan.items() if k not in ("symbol", "period", "series", "assumptions")}
    for f in known:
        if gone := f.get("rule") or (f["places"][0] if f.get("unsaid") else None):  # there in one of the plans only
            q = _with(q, gone[:1], {k: v for k, v in (_get(q, gone[:1]) or {}).items() if k != gone[1]})
        else:
            for place in f["places"]:
                q = _with(q, place, None)
    return q


def _candle(x: Any) -> dict | None:
    """The price of the day that a plan compares with the day's open (the end of the opening candle), or None."""
    if isinstance(x, dict) and x.get("type") == "compare":
        for a, b in ((x.get("left"), x.get("right")), (x.get("right"), x.get("left"))):
            if _get(a, ("type",)) == "price" and not _get(a, ("day",)) and _get(a, ("at", "clock")) and _get(b, ("type",)) == "open" and not _get(b, ("day",)):
                return a
    return next((c for v in (x.values() if isinstance(x, dict) else x if isinstance(x, list) else ()) if (c := _candle(v))), None)


def _smallest(plan: dict) -> tuple[Place, float | None, dict] | None:
    """The smallest move from the open that a day needs to count: where it stands among the plan's conditions (or would), its percent (None:
    the plan does without it) and the price it is measured to. None for a plan that is not about the opening candle."""
    where: Place = {"study": ("where",), "backtest": ("entry", "where")}.get(str(plan.get("kind")), ())
    to = _candle(plan) if where else None
    if to is None:
        return None
    listed = _get(plan, where) or []
    for i, x in enumerate(listed):
        value, unit = _get(x, ("right", "value")), _get(x, ("left", "of", 0, "unit")) or "percent"
        rule = {"type": "compare", "left": {"type": "math", "op": "abs", "of": [{"type": "change", "from": {"type": "open", "day": 0}, "to": to, "unit": "percent"}]}, "op": ">=", "right": {"type": "number", "value": value}}
        if _number(value) and _same(_with(x, ("left", "of", 0), {**(_get(x, ("left", "of", 0)) or {}), "unit": unit}), rule):
            return (*where, i), value, to
    return (*where, len(listed)), None, to


def _without(plan: dict, place: Place) -> dict:
    listed = _get(plan, place[:-1])
    return _with(plan, place[:-1], [x for i, x in enumerate(listed) if i != place[-1]]) if listed else plan


def _differing(a: Any, b: Any, place: Place = ()) -> list[Place]:
    """The places at which two values differ, each as far down as both still have the same shape."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [x for k in dict.fromkeys([*a, *b]) for x in ([(*place, k)] if (k in a) != (k in b) else _differing(a[k], b[k], (*place, k)))]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [x for i, (u, v) in enumerate(zip(a, b)) for x in _differing(u, v, (*place, i))]
    return [] if _same(a, b) else [place]


# a part of a plan in words: one of them, and all of them together
_PART = {"clock": ("a time", "times"), "legs": ("option", "options"), "positions": ("position", "positions"), "where": ("condition", "conditions"), "when": ("condition", "conditions"), "trigger": ("entry", "entry"),
         "entry": ("entry", "entry"), "at": ("entry", "entry times"), "exits": ("exit", "exits"), "time": ("exit", "exits"), "after_minutes": ("exit", "exits"),
         "hold_to_expiration": ("exit", "exits"), "underlying_up": ("exit", "exits"), "underlying_down": ("exit", "exits"), "groups": ("group", "groups"), "measure": ("measure", "measure"),
         "more_measures": ("second measure", "other measures"), "split_by": ("split", "split"), "size": ("size", "size"), "costs": ("costs", "costs"), "account": ("account", "account"),
         "prices": ("option prices", "option prices"), "adds": ("addition", "additions to the position"), "weekdays": ("days of the week", "days of the week")}


def _name(keys: list[str]) -> tuple[str, str]:
    known = next((_PART[k] for k in reversed(keys) if k in _PART), None)
    word = (keys[-1] if keys else "plan").replace("_", " ")
    return known or (word, word)


def _texts(parts: Any) -> dict[str, str]:
    return {str(x.get("path") or x.get("part")): " ".join(str(x.get("text") or "").split()) for x in parts or [] if isinstance(x, dict) and (x.get("path") or x.get("part"))}


def _pair(u: str, v: str, keep: int = 4, most: int = 110) -> tuple[str, str]:
    """Two sentences of a plan that differ. Long ones are cut to the words that do, with a few on each side."""
    if max(len(u), len(v)) <= most:
        return u, v
    a, b = u.split(" "), v.split(" ")
    n = min(len(a), len(b))
    i = next((k for k in range(n) if a[k] != b[k]), n)
    j = next((k for k in range(n - i) if a[-1 - k] != b[-1 - k]), n - i)
    i, j = max(0, i - keep), max(0, j - keep)
    return tuple(_ends("… " * bool(i) + " ".join(w[i:len(w) - j]) + " …" * bool(j)) for w in (a, b))


def _ends(text: str, most: int = 240) -> str:
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + " …"


def _other(before: dict, after: dict, places: list[Place], parts_a: Any, parts_b: Any) -> list[str]:
    """What differs at `places` of the two plans, by the plans' own sentences where they have one for it."""
    ta, tb, out = _texts(parts_a), _texts(parts_b), []
    for place in places:
        at = next((p for n in range(len(place), 0, -1) if (p := _flat(place[:n])) in ta or p in tb), None)
        one, all_ = _name([k for k in place if isinstance(k, str)] if at is None else re.findall(r"[a-z_]+", at))
        if at is not None:
            mine, its = [ta[at]] if at in ta else [], [tb[at]] if at in tb else []
        else:  # a list only one of the two has, or with another number of entries: its sentences, one by one
            mine, its = ([t for p, t in ts.items() if p.startswith(_flat(place))] for ts in (ta, tb))
        less, more = [t for t in mine if t not in its], [t for t in its if t not in mine]
        if len(less) == len(more) == 1:
            u, v = _pair(less[0], more[0])
            out.append(f"{one} \u201c{u}\u201d → \u201c{v}\u201d")
        elif less or more:
            out += [f"without the {one} \u201c{_ends(t)}\u201d" for t in less] + [f"with the {one} \u201c{_ends(t)}\u201d" for t in more]
        else:
            u, v = _get(before, place), _get(after, place)
            if any(isinstance(x, (dict, list)) for x in (u, v)):
                out.append(f"the {all_}")
            else:
                u, v = ("none" if x is None else "yes" if x is True else "no" if x is False else str(x).replace("_", " ") for x in (u, v))
                out.append(f"{_name([k for k in place if isinstance(k, str)][-1:])[0]} {u} → {v}")
    return list(dict.fromkeys(out))


def changes(before: Any, after: Any, parts_before: Any = None, parts_after: Any = None) -> list[str]:
    """Every part in which two plans differ, in words, in the order of the page. Empty: the plans are the same."""
    before, after = (p if isinstance(p, dict) else {} for p in (before, after))
    out = []
    s0, s1 = str(before.get("symbol") or ""), str(after.get("symbol") or "")
    if s0 != s1:
        out.append(f"symbol {s0 or 'none'} → {s1 or 'none'}")
    if _period(before) != _period(after):
        out.append(f"dates {_dates(_period(before))} → {_dates(_period(after))}")
    least = _smallest(before), _smallest(after)
    if all(least):  # wherever in the list of conditions it stands
        (at0, x, to0), (at1, y, to1) = least
        if not _same(x, y):
            named = [{"label": f"Smallest move from the open to {_get(to, ('at', 'clock'))}", "kind": "number", "after": "%"} for to in (to0, to1)]
            out.append(_change(named[0], x, named[1], y))
        before, after = _without(before, at0), _without(after, at1)
    known, there = [], {place: g for g in fields(after) for place in g["places"]}
    for f in fields(before):
        if f.get("rule"):  # a target or stop is one number of one of three kinds: said by the kind it has now
            now = _get(after, f["rule"])  # the least slippage is a plain number
            now = next(((k, v) for k, v in now.items() if k in _PRICE_RULE and v is not None), None) if isinstance(now, dict) else now and (f["places"][0][-1], now)
            known.append(f)
            g = f if now is None or now[0] == f["places"][0][-1] else {"kind": "number", "value": now[1], **_price_rule(after, (*f["rule"], now[0]), now[1])}
            to = now[1] if now else None
            if g is f and _same(to, f["value"]):
                continue
            out.append(_change(f, f["value"], g, to))
            continue
        here = [x if (x := _get(after, place)) is not None else f.get("unsaid") for place in f["places"]]
        to, g, beside = here[0], there.get(f["places"][0], f), [_beside(f, place) for place in f["places"]]
        if (to is None or any(not _same(x, to) for x in here) or not _same(_get(before, f.get("of", ())) if f.get("of") else 0, _get(after, f["of"]) if f.get("of") else 0)
                or len({str([_get(after, p) for p in places]) for places in beside}) > 1 or _named(f) != _named(g)):
            continue  # not there any more, changed in one of several places, or a number of another kind now: said by the plans' sentences
        beside = [p for places in beside for p in places]
        known.append({**f, "places": [*f["places"], *beside]})
        if not _same(to, f["value"]) or any(not _same(*(_zone(_get(q, p)) if p[-1] == "zone" else _get(q, p) for q in (before, after))) for p in beside):
            out.append(_change(f, f["value"], g, to))
    if s0 == s1 and not _same(before.get("series"), after.get("series")):
        out.append("the futures series")
    return out + _other(before, after, _differing(_rest(before, known), _rest(after, known)), parts_before, parts_after)


# ----------------------------------------------------------------------------- two results
USED = {"intraday": "recorded intraday trades", "end_of_day": "end-of-day quotes", "modeled": "modeled prices"}


def facts(record: Any) -> dict | None:
    """What a comparison and a listing need of a stored result (a record holds every trade, and is a hundred times as large)."""
    r = record if isinstance(record, dict) else {}
    if r.get("kind") not in ("study", "backtest") or not r.get("result_id"):
        return None
    from strata.plan import affected, words
    plan = r.get("plan") if isinstance(r.get("plan"), dict) else {}
    future = r.get("asset_class") == "future"
    tested = (r.get("period") or {}).get("tested") if isinstance(r.get("period"), dict) else None
    days = r.get("period" if future else "sessions") if isinstance(r.get("period" if future else "sessions"), dict) else {}
    span = (tested.get("start"), tested.get("end")) if isinstance(tested, dict) else (days.get("first"), days.get("last"))
    return {"id": r["result_id"], "kind": r["kind"], "status": r.get("status"), "symbol": str(plan.get("symbol") or r.get("symbol") or ""), "title": words.title(plan) if plan else str(r.get("question") or ""),
            "headline": str(r.get("headline") or ""), "plan": plan, "parts": [{"path": x.get("path") or x.get("part"), "text": x.get("text")} for x in r.get("parts") or [] if isinstance(x, dict)],
            "days": tuple(str(d) for d in span) if all(span) else None, "used": (r.get("prices") or {}).get("used") if isinstance(r.get("prices"), dict) else None,
            "data": r.get("data_fingerprint"), "bars": _bars(r) if future else None, "set": affected.instrument_used(r), "engine": r.get("engine_version")}


def _bars(r: dict) -> dict:
    """What a futures result was calculated from: "read": the version of every stored dataset it read, by what it was read for (its own bars, the
    finer ones inside them, the other instrument's), None for a result of an older Strata, which does not say it; "series": the marks of its series."""
    own = r.get("series") if isinstance(r.get("series"), dict) else {}
    series = [(x.get("provider"), x.get("id"), x.get("res"), x.get("fingerprint")) for x in (own, own.get("other")) if isinstance(x, dict)]
    read = r.get("bars_read")
    return {"read": {(x["for"], x["dataset"]): x["version"] for x in read} if isinstance(read, list) else None, "series": series}


def _moved(old: dict, new: dict, alike: bool) -> bool:
    """Was the second of two results on one symbol calculated on stored data that had changed since the first? An options or shares result is marked
    with everything stored for its symbol. A futures one reads only the bars its plan names: two results of one plan (`alike`) must have read the
    same, and of two plans only the bars both read are compared, because a plan for other dates or bars reads others without any change."""
    if old["symbol"] != new["symbol"]:
        return False
    a, b = old.get("bars"), new.get("bars")
    if not (a and b) or (alike and old["data"] and new["data"]):
        return bool(old["data"] and new["data"] and old["data"] != new["data"])
    if a["read"] is not None and b["read"] is not None:
        return a["read"] != b["read"] if alike else any(b["read"].get(k, v) != v for k, v in a["read"].items())
    same = len(a["series"]) == len(b["series"]) and all(x[:3] == y[:3] for x, y in zip(a["series"], b["series"]))
    return (alike or same) and a["series"] != b["series"]


_KEPT: dict[str, tuple[tuple[int, int], dict | None]] = {}


def stored(root: Path, rid: str) -> dict | None:
    """The facts of the result stored under this id, kept until its file changes. None when there is no such file, or it cannot be read."""
    p = Path(root) / f"{rid}.json"
    try:
        at = p.stat()
        sig = (at.st_size, at.st_mtime_ns)
        hit = _KEPT.get(str(p))
        if hit is None or hit[0] != sig:
            hit = _KEPT[str(p)] = (sig, facts(json.loads(p.read_text())))
        return hit[1]
    except (OSError, ValueError):
        return None


def between(old: dict, new: dict) -> dict:
    """{"from", "changes", "also"}: every part in which the plan of `new` differs from that of `old`, and what else is not alike in the
    two results although neither plan says so: the days there were to test on, the kind of option prices, the data, the engine."""
    from strata.plan.affected import instrument_differs
    said, also = changes(old["plan"], new["plan"], old["parts"], new["parts"]), []
    if old["days"] and new["days"] and old["days"] != new["days"] and _period(old["plan"]) == _period(new["plan"]):
        also.append(f"tested on {_dates(old['days'])} → {_dates(new['days'])}, the days stored for each")
    if old["used"] and new["used"] and old["used"] != new["used"]:
        also.append(f"option prices from {USED.get(old['used'], old['used'])} → {USED.get(new['used'], new['used'])}")
    if _moved(old, new, not said):
        also.append("calculated on stored data that has changed since")
    if old["symbol"] == new["symbol"] and (otherwise := instrument_differs(old.get("set"), new.get("set"))):
        also.append(f"calculated after {new['symbol']} was set otherwise: {'; '.join(otherwise)}")
    if old["engine"] and new["engine"] and old["engine"] != new["engine"]:
        also.append("calculated by another version of Strata's engine")
    return {"from": old["id"], "changes": said, "also": also}


def turn_changes(before: list[str], now: list[str], get: Callable[[str], dict | None]) -> list[dict]:
    """For each result of a turn that has one of its kind before it in the conversation: {"id", "from", "changes", "also"}. `before` are the
    ids of the earlier turns' results, oldest first; `get` gives a result's facts (see `stored`)."""
    out, seen = [], [f for f in map(get, before) if f]
    for new in [f for f in map(get, now) if f]:
        old = next((f for f in reversed(seen) if f["kind"] == new["kind"] and f["id"] != new["id"]), None)
        if old:
            out.append({"id": new["id"], **between(old, new)})
        seen.append(new)
    return out


# ----------------------------------------------------------------------------- what the assistant is told
def note(store: Any, origin: Any, rec: dict, batch: str | None = None) -> dict:
    """For a run's answer to the assistant: {"changed_from_previous": ...}, the differences from the last result of its kind in the same
    conversation of the website, so that a part of the plan that was changed without being asked for does not go unseen. A conversation
    that begins with a question about a stored result has none of its own yet: then the last one it read (`origin["consulted"]`). {} when
    there is none. `batch`: the id of the batch this result is answered in: its results are compared with the one before the batch, not with
    one another, and the advice is left out of each."""
    conversation = (origin or {}).get("conversation")
    new = facts(rec) if conversation else None
    if new is None:
        return {}
    def before(o: Any) -> bool:
        return isinstance(o, dict) and o.get("conversation") == conversation and not (batch and (o.get("batch") or {}).get("id") == batch)

    def place(o: dict, created: Any, rid: str) -> tuple:
        """Where a result stands in the conversation: this assistant's own in the order it made them (a clock can be set back), after those of the questions before."""
        mine = bool(o.get("session")) and o.get("session") == origin.get("session")
        return (mine, (o.get("seq") or 0) if mine else 0, str(created or ""), o.get("seq") or 0, rid)

    # every result this conversation made or was given again, in order
    made = [place(h["origin"], h.get("created"), str(h.get("result_id"))) for h in store.heads(limit=None) if h.get("kind") == new["kind"] and before(h.get("origin"))]
    for p in store.root.glob("*.asked.jsonl"):
        rid = p.name.split(".")[0]
        made += [place(a["origin"], a.get("created"), rid) for a in store.asked_again(rid) if before(a.get("origin"))]
    for rid in [*(x[-1] for x in sorted(made, reverse=True)), *reversed((origin or {}).get("consulted") or [])]:
        old = stored(store.root, rid) if rid != new["id"] else None
        if old and old["kind"] == new["kind"]:
            d = between(old, new)
            return {"changed_from_previous": {"previous_result": old["id"], "previous": old["title"], "changed": d["changes"] or ["nothing: the plan is the same"],
                                              **({"also_different": d["also"]} if d["also"] else {}),
                                              **({} if batch else {"check": "This list is complete. If it names a part the user did not ask to change, correct the plan and run it again; then say what changed."})}}
    return {}


LISTED, LIST_CHARS = 12, 3_600


def listing(turns: list[tuple[int, list[str]]], get: Callable[[str], dict | None]) -> str:
    """The results of a conversation, oldest first, for the assistant before a later question: (number of the question, ids of its results)
    for each turn. The first result is always there, and as many of the last as there is room for."""
    order = [(n, rid) for n, ids in turns for rid in ids]
    number: dict[str, int] = {}
    lines, seen = [], []
    for n, rid in order:
        if rid in number:
            lines.append(f"- result {number[rid]} ({rid}) again, question {n}")
            continue
        number[rid] = k = len(number) + 1
        f = get(rid)
        if f is None:
            lines.append(f"{k}. {rid}, question {n}: its file cannot be read any more")
            continue
        told = f["headline"] if f["status"] in ("confirmed", "empty") else "withheld: its two calculations did not confirm it, so it has no figures"
        old = next((x for x in reversed(seen) if x["kind"] == f["kind"]), None)
        diff = ""
        if old:
            d = between(old, f)
            what = [*(d["changes"] or ["nothing in the plan"]), *d["also"], *(["nothing else"] if d["changes"] else [])]
            diff = f" Changed from result {number[old['id']]}: {'; '.join(what)}."
        lines.append(f"{k}. {rid}, question {n}, {f['kind']}: {_shorten(f['title'], 160)}. {_shorten(told, 260)}{_shorten(diff, 420)}")
        seen.append(f)
    if not lines:
        return ""
    tail, room = [], LIST_CHARS - len(lines[0])
    for line in reversed(lines[1:]):
        room -= len(line) + 1
        if room < 0 or len(tail) >= LISTED - 1:
            break
        tail.insert(0, line)
    left = len(lines) - 1 - len(tail)
    return "\n".join(["[From Strata, not from the user] The results of this conversation so far, oldest first. `get_result` reads one again, with its plan; nothing listed here needs to be run again.",
                      lines[0], *([f"({left} in between are left out: list_research has them.)"] if left else []), *tail])


def _shorten(text: str, most: int) -> str:
    t = " ".join(str(text or "").split())
    t = t if len(t) <= most else t[:most].rsplit(" ", 1)[0] + " …"
    return f" {t}" if str(text or "").startswith(" ") and t else t
