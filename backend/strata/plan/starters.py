"""V14: ready questions, answered without any assistant.

Each one is an ordinary plan with a few fields that can be changed before it runs (instrument, times, size of a move,
costs, dates). `listing` says which can be answered from what is stored on this computer and, for the others, what is
missing; `build` turns one and its fields into the plan (or plans) and the question they answer; `read` recognises the same
few questions when somebody types them, and nothing else: a number or a condition it does not know makes it answer "not
mine", never a guess. Nothing here calculates anything: the plans run the way every other plan does.
"""
from __future__ import annotations

import re
from datetime import date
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
    return f"{x:g}"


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
    return f"${v['commission']:.2f} a contract each way and {_g(v['slippage'])}% slippage"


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
                      + (f", when it moved at least {_g(v['min_move'])}%" if v["min_move"] else "") + "? Compare with always guessing up."},
    {"id": "gap", "task": "odds", "needs": "daily", "build": _gap_study,
     "fields": [_SIDE("Gap"), _f("percent", "Of at least", "percent", 0.5, min=0.01, max=20), *_DATES],
     "ask": lambda v: f"How often does {v['symbol']} close above its open after a gap {v['side']} of {_g(v['percent'])}% or more?"},
    {"id": "day-after", "task": "odds", "needs": "daily", "build": _after_study,
     "fields": [_SIDE("Day before"), _f("percent", "By at least", "percent", 1.0, min=0.01, max=20), *_DATES],
     "ask": lambda v: f"After {v['symbol']} {'falls' if v['side'] == 'down' else 'rises'} {_g(v['percent'])}% or more in a day, how often is the next day up?"},
    {"id": "candle-options", "task": "strategy", "needs": "options", "build": _candle_options,
     "fields": [_CANDLE, _f("min_move", "Only candles of at least", "percent", 0.0, min=0, max=10, hint="0 takes every candle."), _f("enter", "In at", "time", "09:35"),
                _f("leave", "Out at", "time", "15:30"), *_COSTS, *_DATES],
     "ask": lambda v: f"Buy a same-day {v['symbol']} call after a green opening candle and a put after a red one, in at {v['enter']} and out at {v['leave']}"
                      + (f", only when the candle moved at least {_g(v['min_move'])}%" if v["min_move"] else "") + f". What was left after {_cost_words(v)}?"},
    {"id": "five-ways", "task": "strategy", "needs": "options", "build": _five_ways, "labels": ["Follow the candle", "Always calls", "Always puts", "Opposite of the candle", "Only big candles"],
     "fields": [_CANDLE, _f("min_move", "A big candle moved at least", "percent", 0.25, min=0.01, max=10), _f("enter", "In at", "time", "09:35"), _f("leave", "Out at", "time", "15:30"),
                *_COSTS, *_DATES],
     "ask": lambda v: f"Same-day {v['symbol']} options: follow the opening candle, always calls, always puts, the opposite, or only big candles. Which kept the most?"},
    {"id": "timed-option", "task": "strategy", "needs": "options", "build": _timed_option,
     "fields": [_f("right", "Buy a", "choice", "call", choices=[["call", "call"], ["put", "put"]]), _f("enter", "In at", "time", "10:00"), _f("leave", "Out at", "time", "15:30"),
                *_COSTS, *_DATES],
     "ask": lambda v: f"Buy a same-day {v['symbol']} {v['right']} at the money at {v['enter']} and sell it at {v['leave']}. What was left after {_cost_words(v)}?"},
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
_WORD_N = {"five": 5, "ten": 10, "fifteen": 15, "thirty": 30, "sixty": 60}
# a word that changes what is asked and that these few plans cannot express: with one of them the question is not ours
_BEYOND = re.compile(r"\b(stop|target|trail\w*|hedg\w*|spread|condor|strangle|straddle|vix|vwap|average|(?:mon|tues|wednes|thurs|fri)days?|weekdays?|month\w*|week\w*|quarter\w*|year\w*|"
                     r"fomc|cpi|earnings|except|unless|without|volume|range|high|low|both|versus|vs|if|account|delta|otm|itm|out of the money|in the money|short|sell a|worst|best|why|days in a row|straight|streak)\b", re.I)


def _take(text: str, pattern: str) -> tuple[re.Match | None, str]:
    m = re.search(pattern, text, re.I)
    return m, (text[:m.start()] + " " + text[m.end():]) if m else text


def _symbol(text: str, have: dict) -> tuple[str | None, str]:
    found = {m.upper() for m in re.findall(r"\b([A-Z]{2,5})\b", text) if m in have["symbols"]} | {s for s in have["symbols"] if re.search(rf"\b{re.escape(s)}\b", text, re.I)}
    if len(found) > 1:
        return None, text
    other = re.search(r"\b(QQQ|IWM|SPY|SPX|NDX|DIA|NQ|ES|RTY|YM|TSLA|AAPL|NVDA)\b", text)
    if other and other[1] not in found:
        return None, text
    sym = next(iter(found), "SPY" if "SPY" in have["symbols"] else None)
    return sym, re.sub(rf"\b{sym}\b('s)?", " ", text, flags=re.I) if sym else text


def _candle_minutes(text: str) -> tuple[int | None, str]:
    m, rest = _take(text, r"\b(?:opening|first)\s+(five|ten|fifteen|thirty|5|10|15|30)[\s-]*min(?:ute)?s?\s*(?:candle|bar)?|\b(5|10|15|30|five|ten|fifteen|thirty)[\s-]*min(?:ute)?s?\s+opening\s+(?:candle|bar)")
    if m:
        w = (m[1] or m[2]).lower()
        return _WORD_N.get(w) or int(w), rest
    m, rest = _take(text, r"\bopening candle\b")
    return (5 if m else None), rest


def _no_numbers(text: str) -> bool:
    return not re.search(r"\d", text)


def _ny_time(h: str, m: str, half: str | None, zone: str | None) -> str | None:
    hour = int(h) + (12 if half and half.lower().startswith("p") and int(h) < 12 else 0)
    if zone and re.match(r"p|la|los|west", zone, re.I):
        hour += 3
    elif zone and re.match(r"c(entral|t|st|dt)|chicago", zone, re.I):
        hour += 1
    if 1 <= hour < 9 and not half and not zone:
        return None  # "3:30" alone: morning or afternoon is not ours to guess
    t = f"{hour:02d}:{m}"
    return t if "09:30" <= t <= "16:00" else None


_CLOCK = r"(\d{1,2}):(\d{2})\s*(a\.?m\.?|p\.?m\.?)?\s*(pacific|pt|pst|pdt|la time|los angeles|new york|ny|eastern|et|est|edt|central|ct|chicago)?(?:\s+time)?"


def read(question: str, have: dict) -> dict | None:
    """The ready question this text is, with its fields, or None. Every number in the text must have been used, and no word
    that changes the question beyond these fields may be in it."""
    text = " ".join((question or "").split())
    if not text or len(text) > 400:
        return None
    sym, rest = _symbol(text, have)
    if not sym:
        return None
    v: dict[str, Any] = {"symbol": sym}
    trade = re.search(r"\b(buy|bought|call|put|calls|puts|option|options|backtest)\b", text, re.I)
    if trade:
        return _read_trade(text, rest, v, have)
    if _BEYOND.search(re.sub(r"rest of the day|close[sd]? higher|close[sd]? lower", " ", rest)):
        return None
    minutes, after = _candle_minutes(rest)
    if minutes and re.search(r"\b(predict\w*|rest of the day|same (way|direction)|follow\w*|direction|tell\w*)\b", rest, re.I):
        m, after = _take(after, r"(?:at least|minimum of|more than|bigger than)\s+(\d+(?:\.\d+)?)\s*(?:%|percent)(?:\s+or more)?(?:\s+either way)?|(\d+(?:\.\d+)?)\s*(?:%|percent)\s+or more")
        if m:
            v["min_move"] = float(m[1] or m[2])
        return _done("opening-candle", {**v, "minutes": minutes}, have) if _no_numbers(after) else None
    m, after = _take(rest, r"\bgap(?:s|ped|ping)?\s+(up|down)\s+(?:of\s+|by\s+)?(?:at least\s+)?(\d+(?:\.\d+)?)\s*(?:%|percent)(?:\s+or\s+more)?")
    if m and re.search(r"\babove (?:its|the) open\b|\bclose[sd]? (?:green|up)\b", after, re.I) and _no_numbers(after):
        return _done("gap", {**v, "side": m[1].lower(), "percent": float(m[2])}, have)
    m, after = _take(rest, r"\b(fall|drop|lose|decline|rise|gain|climb|jump)(?:s|es|ped|d|ing)?\s+(?:of\s+|by\s+)?(?:at least\s+)?(\d+(?:\.\d+)?)\s*(?:%|percent)(?:\s+or\s+more)?(?:\s+in (?:a|one) day)?"
                          r"|\b(\d+(?:\.\d+)?)\s*(?:%|percent)(?:\s+or\s+more)?\s+(down|up)\s+day")
    if m and re.search(r"\b(next day|day after|tomorrow)\b", after, re.I) and re.search(r"\b(up|higher|green|rise)\b", after, re.I) and _no_numbers(after):
        down = (m[4] or "").lower() == "down" or bool(re.match(r"fall|drop|lose|decline", m[1] or "", re.I))
        return _done("day-after", {**v, "side": "down" if down else "up", "percent": float(m[2] or m[3])}, have)
    return None


def _read_trade(text: str, rest: str, v: dict, have: dict) -> dict | None:
    if not re.search(r"\b(same[- ]day|0\s?dte|zero[- ]day)\b", text, re.I) or _BEYOND.search(rest):
        return None
    rest = re.sub(r"\b0\s?dte\b", " ", rest, flags=re.I)
    times = []
    while True:
        m, cut = _take(rest, _CLOCK)
        if not m:
            break
        times.append(_ny_time(m[1], m[2], m[3], m[4]))
        rest = cut
    if len(times) != 2 or None in times or times[0] >= times[1]:
        return None
    v["enter"], v["leave"] = times
    m, rest = _take(rest, r"\$\s*(\d+(?:\.\d+)?)\s*(?:per|a)\s+contract(?:\s+(?:per side|each way|each side))?")
    if m:
        v["commission"] = float(m[1])
    m, rest = _take(rest, r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s+(?:adverse\s+)?slippage")
    if m:
        v["slippage"] = float(m[1])
    call, put = re.search(r"\bcalls?\b", rest, re.I), re.search(r"\bputs?\b", rest, re.I)
    if call and put:
        green = re.search(r"\bcalls?\b(?:(?!\bputs?\b).){0,40}\b(green|up)\b|\b(green|up)\b(?:(?!\bputs?\b).){0,40}\bcalls?\b", rest, re.I)
        red = re.search(r"\bputs?\b(?:(?!\bcalls?\b).){0,40}\b(red|down)\b|\b(red|down)\b(?:(?!\bcalls?\b).){0,40}\bputs?\b", rest, re.I)
        minutes, rest = _candle_minutes(rest)
        if not (green and red and minutes):
            return None
        m, rest = _take(rest, r"(?:at least|minimum of)\s+(\d+(?:\.\d+)?)\s*(?:%|percent)")
        if m:
            v["min_move"] = float(m[1])
        return _done("candle-options", {**v, "minutes": minutes}, have) if _no_numbers(rest) else None
    if bool(call) == bool(put) or re.search(r"\b(candle|bar|when|after|only)\b", rest, re.I) or not _no_numbers(rest):
        return None
    return _done("timed-option", {**v, "right": "call" if call else "put"}, have)


def _done(starter: str, values: dict, have: dict) -> dict | None:
    try:
        return build(starter, values, have)
    except (BadField, LookupError):
        return None


BuildFn = Callable[[dict], list[dict]]
