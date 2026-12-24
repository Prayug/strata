"""V14: ready questions, answered without any assistant.

Each one is an ordinary plan with a few fields that can be changed before it runs (instrument, times, size of a move,
costs, dates). `listing` says which can be answered from what is stored on this computer and, for the others, what is
missing; `build` turns one and its fields into the plan (or plans) and the question they answer; `read` recognises the same
few questions when somebody types them, and nothing else: one word or number it does not know makes it answer "not mine",
never a guess. The question shown for a plan says every field that was changed, so that typing it again is the same plan.
Nothing here calculates anything: the plans run the way every other plan does.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Callable

MINUTES = {5: "five-minute", 10: "ten-minute", 15: "fifteen-minute", 30: "thirty-minute", 60: "one-hour"}
ETF = ("SPY", "QQQ", "IWM")


# ------------------------------------------------------------------------------------------------ what is stored
def stored(store, futures_loaded: bool | None = None) -> dict:
    """Per symbol: the first and last day with daily prices, minute bars and recorded option trades (absent = none)."""
    from strata.data.catalog import symbol_coverage
    out: dict[str, dict] = {}
    for sym in store.symbols():
        if store.is_synthetic(sym):
            continue
        c = symbol_coverage(store, sym)
        row = {}
        d, m, t = c.get("daily"), (c.get("intraday") or {}).get("1m"), c.get("option_trades")
        if d:
            row["daily"] = [d["first"], d["last"], d.get("sessions")]
        if m:
            row["minutes"] = [m["first"], m["last"], m.get("sessions")]
        if t and t.get("first"):
            row["options"] = [t["first"], t["last"], t.get("sessions")]
        if row:
            out[sym] = row
    order = {s: i for i, s in enumerate(ETF)}
    return {"symbols": dict(sorted(out.items(), key=lambda kv: (order.get(kv[0], 9), kv[0]))), "futures": bool(futures_loaded)}


# ------------------------------------------------------------------------------------------------ the plans
def _clock(minutes: int) -> str:
    m = 9 * 60 + 30 + minutes
    return f"{m // 60:02d}:{m % 60:02d}"


def _compare(left: Any, op: str, right: Any) -> dict:
    return {"type": "compare", "left": left, "op": op, "right": right}


def _at(clock: str) -> dict:
    return {"type": "price", "at": {"clock": clock}}


def _move(at: dict) -> dict:
    return {"type": "math", "op": "abs", "of": [{"type": "change", "from": "open", "to": at}]}


def _period(v: dict) -> dict:
    return {k: v[k] for k in ("start", "end") if v.get(k)}


def _g(x: float) -> str:
    return f"{x:.10g}"


def _candle_study(v: dict) -> list[dict]:
    p = _at(_clock(v["minutes"]))
    up, down = _compare(p, ">", "open"), _compare(p, "<", "open")
    rest_up, rest_down = _compare("close", ">", p), _compare("close", "<", p)
    where = [_compare(p, "!=", "open")] + ([_compare(_move(p), ">=", v["min_move"])] if v["min_move"] else [])
    follow = {"type": "any", "of": [{"type": "all", "of": [up, rest_up]}, {"type": "all", "of": [down, rest_down]}]}
    freq = lambda outcome: {"type": "frequency", "outcome": outcome}  # noqa: E731
    return [{"kind": "study", "symbol": v["symbol"], "period": _period(v), "where": where, "measure": freq(follow),
             "groups": [{"label": "Follow the opening candle"}, {"label": "Always guess up", "measure": freq(rest_up)},
                        {"label": "Green candle, close higher", "where": [up], "measure": freq(rest_up)},
                        {"label": "Red candle, close lower", "where": [down], "measure": freq(rest_down)}],
             "assumptions": ["A candle that closed exactly at the open is left out; a flat rest of the day counts as a miss."]}]


def _gap_study(v: dict) -> list[dict]:
    down = v["side"] == "down"
    gap = _compare("gap_percent", "<=" if down else ">=", -v["percent"] if down else v["percent"])
    up = {"type": "frequency", "outcome": _compare("close", ">", "open")}
    return [{"kind": "study", "symbol": v["symbol"], "period": _period(v), "where": [gap], "measure": up,
             "assumptions": ["The gap is the open against the previous session's official close."]}]


def _after_study(v: dict) -> list[dict]:
    down = v["side"] == "down"
    moved = _compare("day_change_percent", "<=" if down else ">=", -v["percent"] if down else v["percent"])
    up = {"type": "frequency", "outcome": _compare("next_close", ">", "close")}
    return [{"kind": "study", "symbol": v["symbol"], "period": _period(v), "where": [moved], "measure": up,
             "assumptions": ["Both changes are from one official close to the next."]}]


def _leg(right: str) -> dict:
    return {"id": right[0], "side": "buy", "right": right, "strike": {"type": "atm"}, "expiration": {"days": 0}}


def _option_backtest(v: dict, *, positions=None, legs=None, where=None, note="") -> dict:
    out = {"kind": "backtest", "symbol": v["symbol"], "period": _period(v), "entry": {"at": [v["enter"]], "where": where or []}, "exits": {"time": v["leave"]},
           "costs": {"commission_per_contract": v["commission"], "slippage_percent": v["slippage"]}, "size": {"type": "contracts", "value": v["contracts"]},
           "assumptions": [note] if note else []}
    if positions:
        out["positions"], out["entry"]["max_open"] = positions, 1
    else:
        out["legs"] = legs
    return out


def _sides(at: dict, reverse: bool = False) -> list[dict]:
    up, down = _compare(at, ">", "open"), _compare(at, "<", "open")
    a, b = ("put", "call") if reverse else ("call", "put")
    return [{"label": f"{a.capitalize()} after a green candle", "legs": [_leg(a)], "when": [up]},
            {"label": f"{b.capitalize()} after a red candle", "legs": [_leg(b)], "when": [down]}]


def _candle_options(v: dict) -> list[dict]:
    p = _at(_clock(v["minutes"]))
    where = [_compare(_move(p), ">=", v["min_move"])] if v["min_move"] else []
    return [_option_backtest(v, positions=_sides(p), where=where, note="No trade when the opening candle closed exactly at the open.")]


def _five_ways(v: dict) -> list[dict]:
    p = _at(_clock(v["minutes"]))
    return [_option_backtest(v, positions=_sides(p), note="A: follow the opening candle."),
            _option_backtest(v, legs=[_leg("call")], note="B: buy the call every day."),
            _option_backtest(v, legs=[_leg("put")], note="C: buy the put every day."),
            _option_backtest(v, positions=_sides(p, reverse=True), note="D: do the opposite of the opening candle."),
            _option_backtest(v, positions=_sides(p), where=[_compare(_move(p), ">=", v["min_move"])], note=f"E: follow only a candle of at least {_g(v['min_move'])}%.")]


def _timed_option(v: dict) -> list[dict]:
    return [_option_backtest(v, legs=[_leg(v["right"])])]


def _cost_words(v: dict) -> str:
    c = v["commission"]
    return f"${f'{c:.2f}' if round(c, 2) == c else _g(c)} a contract each way and {_g(v['slippage'])}% slippage"


def _day_words(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%b %Y}"


def _span_words(v: dict) -> str:
    a, b = v.get("start"), v.get("end")
    return f", from {_day_words(a)} to {_day_words(b)}" if a and b else f", since {_day_words(a)}" if a else f", until {_day_words(b)}" if b else ""


def _size_words(v: dict) -> str:
    return f", {v['contracts']} contracts each time" if v["contracts"] != 1 else ""


def _five_words(v: dict) -> str:
    times = f", in at {v['enter']} and out at {v['leave']}" if (v["enter"], v["leave"]) != ("09:35", "15:30") else ""
    big = "big candles" if v["min_move"] == 0.25 else f"candles of at least {_g(v['min_move'])}%"
    after = f" after {_cost_words(v)}" if (v["commission"], v["slippage"]) != (0.70, 3.0) else ""
    return (f"Same-day {v['symbol']} options{_size_words(v)}{times}{_span_words(v)}: follow the {_candle_words(v)}, always calls, always puts, the opposite, or only {big}. "
            f"Which kept the most{after}?")


def _candle_words(v: dict) -> str:
    return "opening candle" if v["minutes"] == 5 else f"{MINUTES[v['minutes']]} opening candle"


# ------------------------------------------------------------------------------------------------ the fields
def _f(key: str, label: str, kind: str, default: Any, **more) -> dict:
    return {"key": key, "label": label, "type": kind, "default": default, **more}


_DATES = [_f("start", "From", "date", None, hint="Left empty: as far back as the stored history goes."), _f("end", "To", "date", None)]
_CANDLE = _f("minutes", "Opening candle", "choice", 5, choices=[[k, f"{k} minutes"] for k in (5, 10, 15, 30, 60)])
_COSTS = [_f("contracts", "Contracts", "int", 1, min=1, max=1000), _f("commission", "Commission, per contract each way", "dollars", 0.70, min=0, max=10),
          _f("slippage", "Slippage, worse than the recorded price", "percent", 3.0, min=0, max=25)]
_SIDE = lambda label: _f("side", label, "choice", "down", choices=[["down", "down"], ["up", "up"]])  # noqa: E731

STARTERS: list[dict] = [
    {"id": "opening-candle", "task": "odds", "needs": "minutes", "build": _candle_study,
     "fields": [_CANDLE, _f("min_move", "Only candles of at least", "percent", 0.0, min=0, max=10, hint="0 takes every candle."), *_DATES],
     "ask": lambda v: f"How often did {v['symbol']}'s opening {MINUTES[v['minutes']]} candle predict the rest of the day"
                      + (f", when it moved at least {_g(v['min_move'])}%" if v["min_move"] else "") + _span_words(v) + "? Compare with always guessing up."},
    {"id": "gap", "task": "odds", "needs": "daily", "build": _gap_study,
     "fields": [_SIDE("Gap"), _f("percent", "Of at least", "percent", 0.5, min=0.01, max=20), *_DATES],
     "ask": lambda v: f"How often does {v['symbol']} close above its open after a gap {v['side']} of {_g(v['percent'])}% or more{_span_words(v)}?"},
    {"id": "day-after", "task": "odds", "needs": "daily", "build": _after_study,
     "fields": [_SIDE("Day before"), _f("percent", "By at least", "percent", 1.0, min=0.01, max=20), *_DATES],
     "ask": lambda v: f"After {v['symbol']} {'falls' if v['side'] == 'down' else 'rises'} {_g(v['percent'])}% or more in a day, how often is the next day up{_span_words(v)}?"},
    {"id": "candle-options", "task": "strategy", "needs": "options", "build": _candle_options,
     "fields": [_CANDLE, _f("min_move", "Only candles of at least", "percent", 0.0, min=0, max=10, hint="0 takes every candle."), _f("enter", "In at", "time", "09:35"),
                _f("leave", "Out at", "time", "15:30"), *_COSTS, *_DATES],
     "ask": lambda v: f"Buy a same-day {v['symbol']} call after a green {_candle_words(v)} and a put after a red one, in at {v['enter']} and out at {v['leave']}"
                      + (f", only when the candle moved at least {_g(v['min_move'])}%" if v["min_move"] else "") + f"{_size_words(v)}{_span_words(v)}. What was left after {_cost_words(v)}?"},
    {"id": "five-ways", "task": "strategy", "needs": "options", "build": _five_ways, "labels": ["Follow the candle", "Always calls", "Always puts", "Opposite of the candle", "Only big candles"],
     "fields": [_CANDLE, _f("min_move", "A big candle moved at least", "percent", 0.25, min=0.01, max=10), _f("enter", "In at", "time", "09:35"), _f("leave", "Out at", "time", "15:30"),
                *_COSTS, *_DATES],
     "ask": _five_words},
    {"id": "timed-option", "task": "strategy", "needs": "options", "build": _timed_option,
     "fields": [_f("right", "Buy a", "choice", "call", choices=[["call", "call"], ["put", "put"]]), _f("enter", "In at", "time", "10:00"), _f("leave", "Out at", "time", "15:30"),
                *_COSTS, *_DATES],
     "ask": lambda v: f"Buy a same-day {v['symbol']} {v['right']} at the money at {v['enter']} and sell it at {v['leave']}{_size_words(v)}{_span_words(v)}. What was left after {_cost_words(v)}?"},
]
_BY_ID = {s["id"]: s for s in STARTERS}
TASKS = [("odds", "Historical odds"), ("strategy", "Test a strategy")]
_MISSING = {"daily": "daily prices", "minutes": "one-minute prices", "options": "recorded option trades"}


def listing(have: dict) -> list[dict]:
    """The ready questions by task, each with its fields, the instruments it can use, and what is missing when it cannot run."""
    groups = []
    for task, label in TASKS:
        items = []
        for s in STARTERS:
            if s["task"] != task:
                continue
            symbols = [sym for sym, h in have["symbols"].items() if h.get(s["needs"]) and (s["needs"] != "options" or h.get("minutes"))]
            symbol = symbols[0] if symbols else "SPY"
            fields = [_f("symbol", "Instrument", "choice", symbol, choices=[[x, x] for x in symbols or [symbol]]), *s["fields"]]
            v = {f["key"]: f["default"] for f in fields}
            span = have["symbols"].get(symbol, {}).get(s["needs"])
            items.append({"id": s["id"], "question": s["ask"](v), "fields": fields, "plans": len(s.get("labels") or [1]), "ready": bool(symbols),
                          "why_not": None if symbols else f"Needs {_MISSING[s['needs']]} for SPY, QQQ or IWM; none are stored on this Mac.",
                          "from": span[0] if span else None, "to": span[1] if span else None, "sessions": span[2] if span else None})
        groups.append({"id": task, "label": label, "items": items})
    return groups


class BadField(ValueError):
    """A field of a ready question that cannot be used as written; says which and why."""


_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _value(f: dict, x: Any) -> Any:
    name, kind = f["label"], f["type"]
    if x in (None, ""):
        return f["default"]
    if kind == "choice":
        for c, _ in f["choices"]:
            if str(c) == str(x):
                return c
        raise BadField(f"{name}: {x} is not one of {', '.join(str(c) for c, _ in f['choices'])}.")
    if kind == "time":
        m = _TIME.match(str(x).strip())
        if not m:
            raise BadField(f"{name}: write a time as HH:MM, New York time.")
        t = f"{int(m[1]):02d}:{m[2]}"
        if not "09:30" <= t <= "16:00":
            raise BadField(f"{name}: {t} is outside the regular session (09:30 to 16:00, New York time).")
        return t
    if kind == "date":
        try:
            return date.fromisoformat(str(x)).isoformat()
        except ValueError:
            raise BadField(f"{name}: {x} is not a date.") from None
    try:
        n = float(x)
    except (TypeError, ValueError):
        raise BadField(f"{name}: {x} is not a number.") from None
    if n != n or n in (float("inf"), float("-inf")):
        raise BadField(f"{name}: {x} is not a number.")
    if kind == "int" and n != int(n):
        raise BadField(f"{name}: a whole number is needed.")
    if n < f["min"] or n > f["max"]:
        raise BadField(f"{name}: between {_g(f['min'])} and {_g(f['max'])}.")
    return int(n) if kind == "int" else n


def build(starter: str, values: dict | None, have: dict) -> dict:
    """The plans of one ready question with these fields, and the question they answer. LookupError for an unknown id."""
    s = _BY_ID.get(starter)
    if s is None:
        raise LookupError(f"There is no ready question called {starter}.")
    item = next(i for g in listing(have) for i in g["items"] if i["id"] == starter)
    values = values or {}
    unknown = set(values) - {f["key"] for f in item["fields"]}
    if unknown:
        raise BadField(f"{', '.join(sorted(unknown))}: not a field of this question.")
    if not item["ready"]:
        raise BadField(item["why_not"])
    v = {f["key"]: _value(f, values.get(f["key"])) for f in item["fields"]}
    if v.get("start") and v.get("end") and v["start"] > v["end"]:
        raise BadField(f"From ({v['start']}) is after To ({v['end']}).")
    if "enter" in v:
        if v["enter"] >= v["leave"]:
            raise BadField(f"Out at {v['leave']} is not after In at {v['enter']}.")
        if "minutes" in v and v["enter"] < _clock(v["minutes"]):
            raise BadField(f"In at {v['enter']} is before the {v['minutes']}-minute opening candle has closed ({_clock(v['minutes'])}): its direction is not known yet.")
    return {"id": starter, "question": s["ask"](v), "plans": s["build"](v), "labels": s.get("labels"), "values": v}


# ------------------------------------------------------------------------------------------------ the same questions, typed
# A typed text is a ready question only when it is made of the phrases below and of nothing else, each word in its place. A list
# of forbidden words let everything through that nobody had thought of ("in August", "not", "two calls"); a list of allowed words
# cannot tell "how often is the next day up after a fall" from "how often does it fall the day after an up day".
# In the text the instrument is written §, the opening candle ¤ and the two times @1 and @2.
_WORDS = {"five": 5, "ten": 10, "fifteen": 15, "thirty": 30, "sixty": 60}
_LENGTH = r"(?:(?P<{0}>five|ten|fifteen|thirty|sixty|5|10|15|30|60) min(?:ute)?s?|(?P<{0}h>(?:one |1 )?hour))"
_BAR = re.compile(rf"\b(?:(?:opening|first) {_LENGTH.format('a')}(?: (?:candle|bar)s?)?|{_LENGTH.format('b')} (?:opening|first) (?:candle|bar)s?|opening (?:candle|bar)s?)(?: of the (?:day|session))?\b")
_ZONE = r"pacific|pt|pst|pdt|la|los angeles|new york|ny|eastern|et|est|edt|central|ct|cst|cdt|chicago"
_CLOCK = re.compile(rf"\b(\d{{1,2}})(?::(\d\d)(?: ?(am|pm)\b)?| ?(am|pm)\b)(?: ({_ZONE})\b(?: time\b)?)?")
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_DAY = rf"\d{{4}}-\d\d-\d\d|\d{{1,2}} (?:{'|'.join(_MONTHS)})[a-z]* \d{{4}}"
_YEAR = rf"(?:(?:{'|'.join(_MONTHS)})[a-z]* )?(?:19|20)\d\d(?![-\d])"  # "2024" or "march 2024"; "until 2024" is not read: with it or without it is not ours to guess
_SPAN = re.compile(rf"\b(?:(?:from|between) ({_DAY}) (?:to|and|until) ({_DAY})|since ({_DAY})|(?:up to|until) ({_DAY})"
                   rf"|(?:from|between) ({_YEAR}) (?:to|and|through) ({_YEAR})|since ({_YEAR})|(?:in|during) ({_YEAR}))\b")

_N = r"(?:\d+(?:\.\d+)?|\.\d+)"
_SIZE = rf"(?:at least |more than |over )?(?P<n>{_N})%(?: or (?:more|greater|bigger|larger))?"
_HOW = (r"(?:how often|how frequently|what (?:percent|percentage|share) of (?:the time|days|sessions)|(?:what (?:is|are|was|were) the )?(?:odds|chances?|probability)(?: that)?)"
        r"(?: (?:does|did|do|is|was|has|will|would))?")
_WHEN, _ANY, _IN_A_DAY = r"(?:after|when|whenever|if|on days when)", r"(?:a|an|any|each|every)", r"(?: (?:in|on) (?:a|one|1) day| today)?"
_CLOSES = r"(?:close|finish|end)(?:e?s|e?d)?"

_GAP = [rf"(?:after|on|following|with) {_ANY} gap (?P<side>up|down) (?:of |by )?{_SIZE}", rf"(?:after|on|following|with) {_ANY} {_SIZE} gap (?P<side>up|down)",
        rf"{_WHEN} (?:§|it) (?:gaps?|gapped|has gapped|opens?|opened) (?P<side>up|down) (?:by )?{_SIZE}", rf"after gapping (?P<side>up|down) (?:by )?{_SIZE}"]
_ABOVE_OPEN = [rf"{_HOW} (?:§|it) {_CLOSES}(?: the day)? (?:above|higher than) (?:(?:its|the|its own) open(?:ing price)?|where it opened)"]

_FALLS = r"falls?|fell|fallen|falling|drops?|dropped|dropping|loses?|lost|losing|loss|declines?|declined|declining|down day"
_RISES = r"rises?|rose|risen|rising|gains?|gained|gaining|climbs?|climbed|climbing|jumps?|jumped|jumping|up day"
_MOVED = [rf"{_WHEN} (?:§|it) (?:has )?(?P<side>{_FALLS}|{_RISES}) (?:by )?{_SIZE}{_IN_A_DAY}", rf"after (?P<side>{_FALLS}|{_RISES}) {_SIZE}{_IN_A_DAY}",
          rf"(?:after|following) {_ANY} (?P<side>{_FALLS}|{_RISES}) of {_SIZE}{_IN_A_DAY}(?: (?:in|for|on) §)?", rf"(?:after|following) {_ANY} {_SIZE} (?P<side>{_FALLS}|{_RISES}){_IN_A_DAY}(?: (?:in|for|on) §)?"]
_NEXT = r"(?:(?:on )?(?:the )?(?:next|following) (?:trading )?(?:day|session)|(?:the )?day after|tomorrow|the day(?= after ))"
_NEXT_UP = [rf"{_HOW} (?:the )?(?:§ )?(?:next|following) (?:trading )?(?:day|session)(?: (?:is|was|{_CLOSES}))? (?:up|higher)",
            rf"(?:{_HOW}|is|was|does|did|will) (?:§|it) (?:(?:is|was|{_CLOSES}) )?(?:up|higher|rise|rises|risen) {_NEXT}"]

_CANDLE_OF = r"(?:the )?(?:direction of (?:the )?)?(?:§ ¤|¤ (?:of|in|on|for) §|¤)"
_REST = r"(?:the )?(?:direction of )?(?:the )?(?:rest|remainder) of the (?:day|session)(?:'s direction)?"
_SAME_WAY = r"(?:predict(?:s|ed)?|tells?|match(?:es|ed)?|gives?|shows?|(?:points?|pointed|goes|go|went|moves?|moved) the same way as|(?:has|have|had) the same direction as)"
_CANDLE = [rf"(?:{_HOW}|how (?:well|reliably) (?:does|did|do)|does|did|do|can|will) {_CANDLE_OF} {_SAME_WAY} {_REST}", rf"{_HOW} {_REST} (?:follows?|followed|{_SAME_WAY}) {_CANDLE_OF}"]
_BIG = rf"(?:only )?(?:(?:when|if|on days when) (?:it|¤|the candle|that candle) (?:moves|moved|has moved)|(?:for|with|taking) (?:only )?candles of) {_SIZE}(?: (?:either way|in either direction))?"
_AGAINST_UP = r"(?:compared?|versus|vs|against)(?: it)?(?: with| to)? always guessing up"

_KIND = r"(?:(?:same day|0 ?dte|zero dte|zero day|§|atm|at the money|options?) )*"
_CALL, _PUT = (rf"(?:(?:an?|one|1|the) )?{_KIND}{x}(?: (?:options?|at the money|atm|on §|in §))*" for x in ("calls?", "puts?"))
_GREEN, _RED = (rf"(?:(?:after|on|with) (?:an? |the )?(?:{x})(?: ¤| candle| bar| one)?|(?:when|if) (?:the )?(?:¤|it|one) (?:is|was|{_CLOSES}) (?:{x}))" for x in ("green|up", "red|down"))
_BUY = r"(?:(?:i |if i |what if i )?(?:buy|buying|bought) )?"
_BOTH_SIDES = [rf"{_BUY}{a} (?:and |but )?(?:buy )?{b}" for a, b in ((f"{_CALL} {_GREEN}", f"{_PUT} {_RED}"), (f"{_PUT} {_RED}", f"{_CALL} {_GREEN}"),
                                                                  (f"{_GREEN} (?:buy )?{_CALL}", f"{_RED} (?:buy )?{_PUT}"), (f"{_RED} (?:buy )?{_PUT}", f"{_GREEN} (?:buy )?{_CALL}"))]
_COMMISSION, _SLIPPAGE = rf"\$ ?(?P<commission>{_N}) (?:per|a) contract(?: (?:each way|per side|each side))?", rf"(?P<slippage>{_N})% (?:adverse )?slippage"
# what a sentence about an option trade is made of, in any order, each at most once; "sell" has a place only at the second time
_TRADE = {
    "start": [r"(?:please )?(?:backtest|test|try|simulate)(?: of)?"],
    "both": _BOTH_SIDES, "one": [rf"{_BUY}(?:(?P<call>{_CALL})|{_PUT})"],
    "in": [r"(?:and )?(?:(?:in|enter|entering|entry|starting|buy|buying|bought)(?: it| them)?(?: at)?|at|from) @1"],
    "out": [r"(?:and |then |and then )?(?:to|until|till|(?:out|sell|selling|sold|exit|exiting|close|closing|closed)(?: it| them)? at|hold(?:ing)?(?: it| them)? (?:to|until|till)) @2"],
    "costs": [rf"(?:(?:and|with|after|less) )?{_COMMISSION}(?: (?:and |with |plus )?{_SLIPPAGE})?"], "slippage": [rf"(?:(?:and|with|after|less) )?{_SLIPPAGE}"],
    "contracts": [r"(?P<contracts>\d+) contracts each time"], "big": [_BIG.replace("<n>", "<min_move>")], "flat": [r"skip flat(?: days| candles)?"], "daily": [r"every (?:trading )?day|each day"],
    "recorded": [r"(?:use |using )?(?:only )?recorded (?:option )?trades(?: only)?"],
    "asked": [r"(?:what (?:was|is|would be) left|how much was left|(?:what|how much) would i have (?:left|kept|made)|(?:what|how much) (?:did|would) (?:i|it|that) (?:actually |really )?(?:keep|make))(?: after costs)?"],
}
_FIVE = (rf"same day § options(?: (?P<contracts>\d+) contracts each time)?(?: in at @1 and out at @2)? follow the ¤ always calls always puts the opposite "
         rf"or only (?:big candles|candles of at least (?P<min_move>{_N})%) which kept the most(?: after {_COMMISSION} and {_SLIPPAGE})?")


def _plain(question: str, have: dict, usual: str = "SPY") -> tuple[str, str] | None:
    """The instrument, and the text in small letters without punctuation. None when it names two instruments, or none that is stored. `usual`: the
    one meant when none is named."""
    usual = usual if usual in have["symbols"] else "SPY"
    t = " ".join((question or "").replace("\u2019", "'").split())
    if not t or len(t) > 400:
        return None
    names = [s for s in have["symbols"] if re.search(rf"\b{re.escape(s)}\b", t)]
    names = names or [s for s in have["symbols"] if len(s) > 2 and re.search(rf"\b{re.escape(s)}\b", t, re.I)]  # in small letters "on" and "a" are words
    if len(names) > 1 or not (names or usual in have["symbols"]):
        return None
    if names:
        t = re.sub(rf"\b{re.escape(names[0])}\b(?:'s)?", "§", t, flags=re.I)
    t = re.sub(r"(?<=\d) ?(?:%|per ?cent\b)", "%", re.sub(r"\b([ap])\.m\b\.?", r"\1m", t.lower()))
    t = re.sub(r"(?<=[a-z§])[-\u2013]|[-\u2013](?=[a-z§])|[?!;,\"\u201c\u201d()]|:(?!\d)|\.(?!\d)", " ", t)
    return names[0] if names else usual, " ".join(t.split())


def _iso(day: str | None) -> str | None:
    if day and (m := re.fullmatch(r"(\d{1,2}) ([a-z]{3})[a-z]* (\d{4})", day)):
        day = f"{m[3]}-{_MONTHS.index(m[2]) + 1:02d}-{int(m[1]):02d}"
    return date.fromisoformat(day).isoformat() if day else None


def _whole(span: str | None) -> tuple[str | None, str | None]:
    """The first and the last day of a year ("2024") or a month ("march 2024")."""
    if not span:
        return None, None
    *month, year = span.split()
    a = date(int(year), _MONTHS.index(month[0][:3]) + 1 if month else 1, 1)
    after = date(a.year + (not month or a.month == 12), a.month % 12 + 1 if month else 1, 1)
    return a.isoformat(), (after - timedelta(days=1)).isoformat()


def _ny_time(hour: int, minute: str, half: str | None, zone: str) -> str | None:
    if half:
        hour = hour % 12 + (12 if half == "pm" else 0)
    elif not zone and 1 <= hour < 9:
        return None  # "3:30" alone: morning or afternoon is not ours to guess
    hour += 3 if re.match(r"p|la|los", zone) else 2 if zone.startswith("m") else 1 if zone.startswith("c") else 0
    t = f"{hour:02d}:{minute}"
    return t if "09:30" <= t <= "16:00" else None


def _in_either_order(text: str, first: list[str], then: list[str]) -> re.Match | None:
    return next((m for a in first for b in then for m in (re.fullmatch(f"{a} {b}", text), re.fullmatch(f"{b} {a}", text)) if m), None)


OWN = {"America/Los_Angeles": "pacific", "America/Denver": "mountain", "America/Chicago": "central"}


def read(question: str, have: dict, clock: str | None = None, symbol: str = "SPY") -> dict | None:
    """The ready question this text is, with its fields, or None: then not every word and number of it was understood. `clock`: the zone of a time
    that names none, when it is not New York's; `symbol`: the instrument meant when none is named (both from Settings)."""
    plain = _plain(question, have, symbol)
    if plain is None:
        return None
    v: dict[str, Any] = {"symbol": plain[0]}
    text = plain[1]
    if m := _SPAN.search(text):
        try:
            v["start"], v["end"] = _iso(m[1] or m[3]) or _whole(m[5] or m[7] or m[8])[0], _iso(m[2] or m[4]) or _whole(m[6] or m[8])[1]
        except ValueError:
            return None  # a day that does not exist
        text = " ".join((text[:m.start()] + text[m.end():]).split())
    lengths = {60 if m["ah"] or m["bh"] else _WORDS.get(w) or int(w) if (w := m["a"] or m["b"]) else 5 for m in _BAR.finditer(text)}
    if len(lengths) > 1:
        return None
    text = _BAR.sub("¤", text)
    if m := _in_either_order(text, _GAP, _ABOVE_OPEN):
        return _done("gap", {**v, "side": m["side"], "percent": float(m["n"])}, have)
    if m := _in_either_order(text, _MOVED, _NEXT_UP):
        return _done("day-after", {**v, "side": "down" if re.fullmatch(_FALLS, m["side"]) else "up", "percent": float(m["n"])}, have)
    if lengths:
        v["minutes"] = lengths.pop()
    if m := next((m for q in _CANDLE if (m := re.fullmatch(rf"{q}(?: {_BIG})?(?: {_AGAINST_UP})?", text))), None):
        return _done("opening-candle", {**v, **({"min_move": float(m["n"])} if m["n"] else {})}, have)
    return _read_trade(text, v, have, OWN.get(clock or "", ""))


def _read_trade(text: str, v: dict, have: dict, own: str = "") -> dict | None:
    clocks = list(_CLOCK.finditer(text))
    zones = {m[5] for m in clocks if m[5]}
    if len(clocks) not in (0, 2) or len(zones) > 1:
        return None
    if clocks:
        a, b = clocks
        v["enter"], v["leave"] = (_ny_time(int(m[1]), m[2] or "00", m[3] or m[4], next(iter(zones), own)) for m in clocks)  # a zone said once is meant for both
        if None in (v["enter"], v["leave"]):
            return None
        text = " ".join(f"{text[:a.start()]} @1 {text[a.end():b.start()]} @2 {text[b.end():]}".split())

    def numbers(m: re.Match) -> dict:
        return {k: float(x) for k, x in m.groupdict().items() if x is not None and k != "call"}
    if "minutes" in v and (m := re.fullmatch(_FIVE, text)):
        return _done("five-ways", {**v, **numbers(m)}, have)
    if not re.search(r"\b(?:same day|0 ?dte|zero dte|zero day)\b", text):
        return None
    said: dict[str, re.Match] = {}
    while text:
        part = max(((m.end(), k, m) for k, ways in _TRADE.items() if k not in said for w in ways if (m := re.match(rf"{w}(?= |$)", text))), key=lambda x: x[0], default=None)
        if part is None:
            return None
        said[part[1]] = part[2]
        v.update(numbers(part[2]))
        text = text[part[0]:].strip()
    if not {"in", "out"} <= set(said) or ("both" in said) == ("one" in said) or ("both" in said) != ("minutes" in v) or ("one" in said and {"big", "flat"} & set(said)):
        return None
    return _done("candle-options", v, have) if "both" in said else _done("timed-option", {**v, "right": "call" if said["one"]["call"] else "put"}, have)


def _done(starter: str, values: dict, have: dict) -> dict | None:
    try:
        return build(starter, values, have)
    except (BadField, LookupError):
        return None


BuildFn = Callable[[dict], list[dict]]
