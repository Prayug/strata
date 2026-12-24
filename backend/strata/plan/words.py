"""A short title for a result, and its conclusion in one or two sentences, both written from what was executed.

`title(plan)` names a result by its plan: the instrument, what was counted or traded, and when. The question somebody typed is
kept with the result and shown as "You asked", but it never names it: a plan changed from "no commission" to $1 a contract
would otherwise still be called "no commission". A label an author gave to a group or a position is used only when it states
no number and no cost, because such a label can be left behind by a change in the same way.

`conclusion(record)` says what happened, against the comparison the plan holds, with the counts in the sentence. It reads the
stored figures and works out nothing but differences of them; a withheld result has no conclusion.

Both take plain JSON (a stored plan of any version) and never raise for one: a title is always a text.
"""
from __future__ import annotations

import re
from typing import Any

STALE_IN_LABEL = re.compile(r"\d|%|\$|commission|slippage|\bcosts?\b|\bfees?\b|\bfree\b", re.I)
ALWAYS = re.compile(r"\balways\b|\bevery (day|session|time)\b|\bbaseline\b|\bbenchmark\b|\bcoin ?flip\b", re.I)
DAYS = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday", "fri": "Friday"}
SESSION_NAMES = {"asia": "Asia", "london": "London", "ny_morning": "New York morning", "ny_afternoon": "New York afternoon", "rth": "regular hours", "eth": "the whole day"}
MAX = 118


# ----------------------------------------------------------------------------- numbers
def money(x: float, cents: bool | None = None) -> str:
    """Whole dollars from $1,000 up, cents below, a real minus sign."""
    cents = abs(x) < 1000 if cents is None else cents
    text = f"{abs(x):,.2f}" if cents else f"{abs(x):,.0f}"
    return ("\u2212" if x < 0 and text.strip("0.,") else "") + "$" + text


def plain(x: float) -> str:
    return f"{x:,.2f}".rstrip("0").rstrip(".") if x != int(x) else f"{int(x):,}"


def percent(x: float) -> str:
    return f"{x:.1f}%"


def _n(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def _cut(s: str, most: int = MAX) -> str:
    s = " ".join(s.split())
    if len(s) <= most:
        return s
    return s[:most - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "\u2026"


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _label(text: Any) -> str:
    """An author's label when it can be trusted to still describe the plan, else ""."""
    t = str(text or "").strip()
    return "" if not t or STALE_IN_LABEL.search(t) or re.fullmatch(r"(plan|group|position|strategy)\s*\w?", t, re.I) else t


# ----------------------------------------------------------------------------- moments
def _clock(at: Any) -> str:
    """"09:35" in New York time, or the words of an anchor."""
    if isinstance(at, str):
        return at
    if not isinstance(at, dict):
        return ""
    if at.get("clock"):
        zone = at.get("zone") or "America/New_York"
        if zone != "America/New_York":
            from datetime import datetime
            from zoneinfo import ZoneInfo
            try:
                h, m = (int(x) for x in str(at["clock"]).split(":")[:2])
                # the two zones of the United States keep the same distance all year; for another zone the winter distance is used
                t = datetime(2024, 1, 10, h, m, tzinfo=ZoneInfo(zone)).astimezone(ZoneInfo("America/New_York"))
                if zone.startswith("America/"):
                    return f"{t:%H:%M}"
                return f"{at['clock']} {zone.split('/')[-1].replace('_', ' ')}"
            except Exception:  # noqa: BLE001  (a zone this computer does not know: the time as it was written)
                return f"{at['clock']} {zone}"
        return str(at["clock"])
    m = int(at.get("minutes") or 0)
    name = {"open": "the open", "close": "the close", "entry": "entry"}.get(str(at.get("anchor")), "")
    return name if not m else f"{abs(m)} min {'after' if m > 0 else 'before'} {name}"


# ----------------------------------------------------------------------------- options
def structure(legs: list[dict], shares: int = 0) -> str:
    """What a set of legs is called: "ATM call", "call spread", "iron condor"."""
    legs = [l for l in legs or [] if isinstance(l, dict)]
    if not legs:
        return f"{abs(shares):,} shares" if shares else "nothing"
    rights, sides = [l.get("right") for l in legs], [l.get("side") for l in legs]
    if len(legs) == 1:
        l = legs[0]
        if shares and l.get("side") == "sell" and l.get("right") == "call" and shares > 0:
            return "covered call"
        if shares and l.get("side") == "buy" and l.get("right") == "put" and shares > 0:
            return "protective put"
        st = l.get("strike") or {}
        kind = st.get("type")
        at = "ATM" if kind == "atm" and not st.get("points") and not st.get("strikes") else (
            f"{plain(float(st['delta']) if float(st['delta']) > 1 else float(st['delta']) * 100)}-delta" if kind == "delta" and st.get("delta") else
            f"{plain(abs(float(st['percent'])))}% {'OTM' if float(st['percent']) > 0 else 'ITM'}" if kind == "percent_otm" and st.get("percent") else "")
        return f"{at} {l.get('right')}".strip()
    if len(legs) == 2:
        if len(set(rights)) == 1 and len(set(sides)) == 2:
            exp = [str(l.get("expiration")) for l in legs]
            return f"{rights[0]} calendar" if exp[0] != exp[1] else f"{rights[0]} spread"
        if len(set(rights)) == 2 and len(set(sides)) == 1:
            atm = all((l.get("strike") or {}).get("type") == "atm" and not (l["strike"].get("points") or l["strike"].get("strikes")) for l in legs)
            return "straddle" if atm else "strangle"
        return "two-leg position"
    if len(legs) == 3 and len(set(rights)) == 1:
        return f"{rights[0]} butterfly"
    if len(legs) == 4 and sorted(rights) == ["call", "call", "put", "put"] and sides.count("buy") == 2:
        short = [l for l in legs if l.get("side") == "sell"]
        same = len(short) == 2 and all((l.get("strike") or {}).get("type") == "atm" and not (l["strike"].get("points") or l["strike"].get("strikes")) for l in short)
        return "iron butterfly" if same else "iron condor"
    return f"{len(legs)}-leg position"


def _verb(legs: list[dict], shares: int) -> str:
    """"Sold" for a position that is sold to open. Buying is not said: a title is short, and a position is bought unless it says so."""
    sides = {l.get("side") for l in legs or []}
    if not legs:
        return "Buy" if shares > 0 else "Short"
    return "Sold" if sides == {"sell"} and not (shares > 0 and len(legs) == 1) else ""


def _expiry(legs: list[dict]) -> str:
    e = (legs[0].get("expiration") or {}) if legs else {}
    days = e.get("days") if e.get("days") is not None else e.get("sessions")
    if days == 0:
        return "same-day"
    if days is not None:
        return f"{days}-day"
    if e.get("weekday"):
        return f"{DAYS.get(e['weekday'], '')} expiry".strip()
    return ""


def _candle(when: list[dict]) -> str:
    """"after a green candle" for the one condition that says the price at a time is above or below the open."""
    if len(when or []) != 1 or not isinstance(when[0], dict) or when[0].get("type") != "compare":
        return ""
    c = when[0]
    left, right, op = c.get("left") or {}, c.get("right") or {}, c.get("op")
    if left.get("type") == "price" and right.get("type") == "open" and not left.get("day") and not right.get("day") and op in (">", "<"):
        return f"after a {'green' if op == '>' else 'red'} candle"
    return ""


def _move(c: Any) -> str:
    """"moves of at least 0.25% only" for the size of a change between two moments, whichever way it went."""
    c = c if isinstance(c, dict) else {}
    left, right = c.get("left") or {}, c.get("right") or {}
    if c.get("type") == "compare" and left.get("type") == "math" and left.get("op") == "abs" and right.get("type") == "number" and c.get("op") in (">=", ">", "<", "<="):
        inner = (left.get("of") or [{}])[0]
        if inner.get("type") == "change":
            unit = "%" if (inner.get("unit") or "percent") == "percent" else " points"
            return f"moves of {'at least' if c['op'] == '>=' else 'more than' if c['op'] == '>' else 'less than' if c['op'] == '<' else 'at most'} {plain(float(right['value']))}{unit} only"
    return ""


def _named(v: Any) -> str:
    """"prev_close", "close", "open", "next_close" for the four prices of a day that common questions are about, else ""."""
    v = v if isinstance(v, dict) else {}
    kind, day = v.get("type"), int(v.get("day") or 0)
    return {("close", -1): "prev_close", ("close", 0): "close", ("open", 0): "open", ("close", 1): "next_close", ("open", 1): "next_open"}.get((kind, day), "")


def _after(c: Any) -> str:
    """"after a fall of 1% or more" / "after a gap down of 0.5% or more" for a day's change or gap against a size, else ""."""
    c = c if isinstance(c, dict) else {}
    left, right = c.get("left") or {}, c.get("right") or {}
    if c.get("type") != "compare" or c.get("op") not in ("<=", ">=", "<", ">") or left.get("type") != "change" or right.get("type") != "number" or (left.get("unit") or "percent") != "percent":
        return ""
    ends, x, down = (_named(left.get("from")), _named(left.get("to"))), float(right["value"]), c["op"].startswith("<")
    what = {("prev_close", "open"): "gap", ("prev_close", "close"): "day"}.get(ends)
    if not what or (x >= 0 if down else x <= 0):
        return ""
    size = f"{plain(abs(x))}% or more" if c["op"].endswith("=") else f"more than {plain(abs(x))}%"
    return f"after a gap {'down' if down else 'up'} of {size}" if what == "gap" else f"after a {'fall' if down else 'rise'} of {size}"


_OUTCOMES = {("close", ">", "open"): "it closes above its open", ("close", "<", "open"): "it closes below its open", ("next_close", ">", "close"): "the next day is up",
             ("next_close", "<", "close"): "the next day is down", ("close", ">", "prev_close"): "it closes up on the day", ("close", "<", "prev_close"): "it closes down on the day",
             ("next_open", ">", "close"): "it opens higher the next day", ("next_open", "<", "close"): "it opens lower the next day"}


def _outcome(c: Any) -> str:
    c = c if isinstance(c, dict) else {}
    return _OUTCOMES.get((_named(c.get("left")), c.get("op"), _named(c.get("right"))), "") if c.get("type") == "compare" else ""


def _exits(x: dict) -> str:
    out = []
    t, s = x.get("profit_target") or {}, x.get("stop_loss") or {}
    if t:
        out.append(f"+{plain(t['percent'])}%" if t.get("percent") else f"+${plain(t['dollars'])}" if t.get("dollars") else f"{plain(t['multiple'])}\u00d7 target" if t.get("multiple") else "target")
    if s:
        out.append(f"\u2212{plain(s['percent'])}%" if s.get("percent") else f"\u2212${plain(s['dollars'])}" if s.get("dollars") else f"{plain(s['multiple'])}\u00d7 stop" if s.get("multiple") else "stop")
    if x.get("underlying_up") or x.get("underlying_down"):
        out.append("price stop")
    late = int(x.get("sessions_later") or 0)
    if x.get("time"):
        at = _clock(x["time"])
        out.append(f"out at {at}" + (f", {_n(late, 'session')} later" if late else " on expiry day" if x.get("on_expiration_day") else ""))
    elif x.get("after_minutes"):
        out.append(f"out after {x['after_minutes']} min")
    elif x.get("hold_to_expiration"):
        out.append("held to expiry")
    return ", ".join(out)


def _when(e: dict, x: dict) -> str:
    """"09:35 to 15:30": when it is opened and, for a plan closed by the clock on the same day, when it is closed."""
    at = [_clock(a) for a in e.get("at") or []]
    first = f"at {at[0]}" if len(at) == 1 else f"{len(at)} times a day" if at else "on a trigger" if e.get("trigger") else ""
    if len(at) == 1 and x.get("time") and not x.get("sessions_later") and not x.get("on_expiration_day"):
        others = _exits({k: v for k, v in x.items() if k != "time"})
        return f"{at[0]} to {_clock(x['time'])}" + (f", {others}" if others else "")
    tail = _exits(x)
    return ", ".join(t for t in (first, tail) if t)


def _where(conds: list) -> str:
    """One short condition in words, or how many there are."""
    if not conds:
        return ""
    if len(conds) == 1:
        c = _candle(conds) or _move(conds[0]) or _after(conds[0])
        if c:
            return c
        try:
            from pydantic import TypeAdapter

            from strata.plan import render as R
            from strata.plan import schema as S
            text = R.condition(TypeAdapter(S.Condition).validate_python(conds[0]))
            if len(text) <= 62:
                return f"when {text}"
        except Exception:  # noqa: BLE001  (an older plan this version does not read: the count says enough)
            pass
        return "on some days"
    return f"under {len(conds)} conditions"


def _backtest(p: dict) -> str:
    sym, positions = p.get("symbol") or "", [x for x in p.get("positions") or [] if isinstance(x, dict)]
    entry = p.get("entry") or {}
    where, when = _where(entry.get("where") or []), _when(entry, p.get("exits") or {})
    if len(positions) >= 2:
        legs = [x.get("legs") or [] for x in positions]
        names = [structure(l, int(x.get("shares") or 0)) for l, x in zip(legs, positions)]
        candles = [_candle(x.get("when")) for x in positions]
        single = all(len(l) == 1 for l in legs) and len({(l[0].get("side"), _expiry(l), n.rsplit(" ", 1)[0]) for l, n in zip(legs, names)}) == 1
        if len(positions) == 2 and all(candles) and single:  # one trade whose direction the candle picks
            first, second = names[0], legs[1][0].get("right")
            what = f"{_verb(legs[0], 0)} {_expiry(legs[0])} {first} {candles[0]}, {second} {candles[1].replace(' candle', ' one')}"
        elif len(positions) == 2 and all(candles):
            what = " or ".join(f"{n} {c}" for n, c in zip(names, candles))
        else:
            named = [_label(x.get("label")) for x in positions]
            what = " or ".join(named) if len(positions) == 2 and all(named) else f"{len(positions)} positions ({', '.join(dict.fromkeys(names))})"
    else:
        one = positions[0] if positions else p
        legs1, shares = one.get("legs") or [], int(one.get("shares") or 0)
        exp = _expiry(legs1) if legs1 else ""
        what = f"{_verb(legs1, shares)} {exp + ' ' if exp else ''}{structure(legs1, shares)}".strip()
        if positions and _where(one.get("when") or []):
            what += f" {_where(one['when'])}"
    text = ", ".join(x for x in (what.strip(), when, where) if x)
    return f"{sym}: {_cap(' '.join(text.split()))}"


# ----------------------------------------------------------------------------- studies
def _study(p: dict) -> str:
    sym, m = p.get("symbol") or "", p.get("measure") or {}
    groups = [g for g in p.get("groups") or [] if isinstance(g, dict)]
    where = p.get("where") or []
    names = [_label(g.get("label")) for g in groups]
    own = [bool(g.get("measure")) for g in groups]
    if len(groups) >= 2 and any(own) and names[0]:  # each group counts a thing of its own: the first is what was asked
        other = next((n for n in names[1:] if n and ALWAYS.search(n)), next((n for n in names[1:] if n), ""))
        return f"{sym}: {_cap(names[0])}" + (f" against {other[:1].lower() + other[1:]}" if other else "")
    try:
        from pydantic import TypeAdapter

        from strata.plan import render as R
        from strata.plan import schema as S
        kind = m.get("type")
        if kind == "frequency":
            what = f"How often {_outcome(m['outcome']) or R.condition(TypeAdapter(S.Condition).validate_python(m['outcome']))}"
        elif kind == "count":
            what = "How many sessions"
        else:
            what = _cap(R.measure(TypeAdapter(S.Measure).validate_python(m)))
    except Exception:  # noqa: BLE001  (an older plan)
        what = "Study"
    c = _where(where)
    split = p.get("split_by") or {}
    by = f", by {split['type']}" if split.get("type") in ("weekday", "month", "quarter", "year") else ", in bands" if split else ""
    return f"{sym}: {what}" + (f" {c}" if c else "") + by


# ----------------------------------------------------------------------------- futures
def _distance(d: Any) -> str:
    d = d if isinstance(d, dict) else {}
    for key, unit in (("points", " points"), ("ticks", " ticks"), ("percent", "%"), ("atr", " ATR")):
        if d.get(key):
            return f"{plain(float(d[key]))}{unit}"
    return ""


def _window(w: Any) -> str:
    w = w if isinstance(w, dict) else {}
    if w.get("session"):
        return SESSION_NAMES.get(w["session"], w["session"])
    a, b = _clock(w.get("start")), _clock(w.get("end"))
    return f"{a} to {b}" if a and b else ""


def _futures_entry(e: dict) -> str:
    kind = e.get("type")
    if kind == "at_time":
        return f"at {_clock(e.get('at'))}"
    if kind == "every":
        w = _window(e.get("window"))
        return f"every {e.get('minutes')} min" + (f" in {w}" if w else "")
    if kind == "on_move":
        return f"after a move of {_distance(e.get('move'))}"
    if kind == "on_break":
        side = {"high": "high", "low": "low"}.get(str(e.get("side")), "range")
        return f"on a break of the {_window(e.get('of'))} {side}"
    return ""


def _futures(p: dict) -> str:
    sym = p.get("symbol") or ""
    if p.get("kind") == "futures_backtest":
        x = p.get("exits") or {}
        side = {"long": "Buy", "short": "Sell short", "random": "Random long or short", "alternate": "Alternate long and short", "follow": "Follow", "fade": "Fade"}.get(str(p.get("direction")), "Trade")
        targets = [_distance(t.get("distance")) for t in x.get("targets") or []]
        bits = [f"+{t}" for t in targets if t] + ([f"\u2212{_distance(x['stop'])}"] if x.get("stop") else [])
        flat = f"flat by {_clock(x['flat_at'])}" if x.get("flat_at") else ""
        return f"{sym}: {side} {_futures_entry(p.get('entry') or {})}" + (f", {' / '.join(bits)}" if bits else "") + (f", {flat}" if flat else "")
    m = p.get("measure") or {}
    kind = m.get("type")
    if kind == "first_passage":
        side = {"short": " short", "both": " either way", "random": " random side"}.get(str(m.get("side")), "")
        return f"{sym}: +{_distance(m.get('target'))} before \u2212{_distance(m.get('stop'))}{side}, {_futures_entry(m.get('entries') or {})}"
    if kind == "sessions":
        return f"{sym}: {' against '.join(_window(w) for w in m.get('windows') or [])}"
    if kind == "level_break":
        return f"{sym}: After a break of the {_window(m.get('of'))} range, continue or reverse"
    if kind == "opening_range":
        return f"{sym}: The first {m.get('minutes', 30)} minutes from {_clock(m.get('start') or {'clock': '09:30'})}"
    if kind == "session_conditional":
        return f"{sym}: {_window(m.get('then'))} after a move in {_window(m.get('given'))}"
    if kind == "relationship":
        return f"{sym}: How it moves with {m.get('other')}"
    if kind == "time_profile":
        return f"{sym}: Movement by time of day"
    if kind == "time_to_move":
        return f"{sym}: How long a move takes"
    if kind == "excursion":
        return f"{sym}: How far it goes for and against, {_futures_entry(m.get('entries') or {})}"
    return f"{sym}: Futures study"


def title(plan: Any) -> str:
    """The name of a result, from its plan alone."""
    p = plan if isinstance(plan, dict) else {}
    try:
        kind = str(p.get("kind") or "")
        text = _futures(p) if kind.startswith("futures") else _backtest(p) if kind == "backtest" else _study(p)
    except Exception:  # noqa: BLE001  (a stored plan of another version, or a damaged one)
        text = f"{p.get('symbol') or ''} {str(p.get('kind') or 'result').replace('_', ' ')}".strip()
    return _cut(text)


# ----------------------------------------------------------------------------- the conclusion
def _half(p: float) -> str:
    """A share in the words of a person: "about half the time"."""
    for lo, hi, words in ((48, 52, "about half the time"), (31, 35.5, "about a third of the time"), (64.5, 69, "about two thirds of the time"),
                          (23, 27, "about a quarter of the time"), (73, 77, "about three quarters of the time")):
        if lo <= p <= hi:
            return words
    return f"{percent(p)} of the time"


def _paired(raw: Any, a: str, b: str) -> dict | None:
    """The days two rules disagreed about, from the stored lists of days each was right on. Two rules judged on the same days
    are not two samples: only the days on which one was right and the other wrong say anything about which is better, and if
    neither is, those days split evenly (the exact two-sided sign test)."""
    groups = {str(g.get("label")): (g.get("measure") or {}) for g in ((raw or {}).get("first") or {}).get("groups") or [] if isinstance(g, dict)}
    x, y = groups.get(a) or {}, groups.get(b) or {}
    if x.get("hits") is None or y.get("hits") is None:
        return None
    hx, mx, hy, my = (set(v or []) for v in (x["hits"], x.get("misses"), y["hits"], y.get("misses")))
    if hx | mx != hy | my:
        return None  # not the same days
    only_a, only_b = len(hx & my), len(hy & mx)
    n = only_a + only_b
    if not n:
        return {"only_first": 0, "only_second": 0, "p_value": 1.0}
    from math import comb
    k = min(only_a, only_b)
    p = min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)
    return {"only_first": only_a, "only_second": only_b, "p_value": p}


def _benchmark(groups: list[dict]) -> tuple[dict, dict] | None:
    """(what was asked, what it is compared with) among the groups of a study that each count a share of the same sessions."""
    shares = [g for g in groups if (g.get("figure") or {}).get("type") == "frequency" and (g["figure"].get("n") or 0)]
    if len(shares) < 2:
        return None
    first = next((g for g in shares if not ALWAYS.search(str(g.get("label") or ""))), shares[0])
    base = next((g for g in shares if g is not first and ALWAYS.search(str(g.get("label") or "")) and g["figure"]["n"] == first["figure"]["n"]), None)
    return (first, base) if base else None


def _study_conclusion(record: dict) -> dict | None:
    study = record.get("study") if isinstance(record.get("study"), dict) else record
    ms = study.get("measures") or []
    m = ms[0] if ms and isinstance(ms[0], dict) else {}
    pair = _benchmark(m.get("groups") or [])
    if pair:
        a, b = pair[0]["figure"], pair[1]["figure"]
        name, other = str(pair[0]["label"]), str(pair[1]["label"])
        gap = a["percent"] - b["percent"]
        days = a["k"] - b["k"]
        lead = f"\u201c{_cap(name)}\u201d was right {_half(a['percent'])}: {a['k']:,} of {a['n']:,} days ({percent(a['percent'])})."
        if not days:
            second = f"\u201c{_cap(other)}\u201d was right exactly as often."
        else:
            second = (f"\u201c{_cap(other)}\u201d did {'better' if gap < 0 else 'worse'}: {b['k']:,} days ({percent(b['percent'])}), "
                      f"a difference of {_n(abs(days), 'day')} or {abs(gap):.1f} percentage points.")
        two, why = _paired(record.get("_raw"), name, other), None
        if two and two["only_first"] + two["only_second"]:
            n = two["only_first"] + two["only_second"]
            split = f"They disagreed on {_n(n, 'day')}: the first was right on {two['only_first']:,}, the second on {two['only_second']:,}."
            why = split + (" A split that even is what chance alone would give, so neither is shown to be better." if two["p_value"] > 0.05 else
                           " Chance alone would rarely split them that unevenly. It is still one past period.")
        return {"lead": lead, "second": second, "why": why, "asked": name, "benchmark": other, "gap_points": round(gap, 2), "paired": two}
    f = m.get("figure") or {}
    if f.get("type") == "frequency" and f.get("n") and not m.get("groups"):
        lead = f"It happened {_half(f['percent'])}: {f['k']:,} of {f['n']:,} days ({percent(f['percent'])})."
        b, second, why = f.get("against_other_sessions") or {}, None, None
        if b.get("other_n") and b.get("other_percent") is not None and b["other_n"] >= 20:
            gap = f["percent"] - b["other_percent"]
            second = (f"On all the other days it happened {percent(b['other_percent'])} of the time ({b['other_k']:,} of {b['other_n']:,}), "
                      f"a difference of {abs(gap):.1f} percentage points.")
            if isinstance(b.get("p_value"), (int, float)):
                why = ("A gap this size is what chance alone would often give, so the condition is not shown to matter." if b["p_value"] > 0.05 else
                       "Chance alone would rarely give a gap this size. It is still one test of one past period.")
        return {"lead": lead, "second": second, "why": why, "asked": None, "benchmark": "the other days" if second else None,
                "gap_points": None}
    return None


def _backtest_conclusion(record: dict) -> dict | None:
    bt = record.get("backtest") if isinstance(record.get("backtest"), dict) else record
    f = bt.get("figures") or {}
    n, net = f.get("trades"), f.get("net_pnl")
    if not n or net is None:
        return None
    costs = f.get("total_costs")
    gross = net + costs if costs is not None else None
    did = "broke even" if abs(net) < 0.005 else f"{'made' if net > 0 else 'lost'} {money(abs(net))}"
    lead = f"It {did} after costs on {_n(int(n), 'trade')}."
    second = None
    if gross is not None and costs:
        if net < 0 <= gross:
            second = f"Before costs it was ahead by {money(gross)}: {money(costs)} of commissions and slippage took more than all of it."
        elif net < 0:
            second = f"It was already losing {money(abs(gross))} before any cost; costs added {money(costs)}."
        else:
            second = f"Before costs it made {money(gross)}; costs took {money(costs)}."
    iv = f.get("average_pnl_interval_95") or []
    why = None
    if len(iv) == 2 and None not in iv:
        if iv[0] <= 0 <= iv[1]:
            why = "The average trade is too close to zero, for how much the trades vary, to tell this from luck."
        elif net > 0:
            why = "The average trade is above zero by more than chance usually gives. It is still one test of one past period."
        else:
            why = f"The average trade lost {money(abs(net) / n, True)}, further below zero than chance usually gives."
    return {"lead": lead, "second": second, "why": why, "asked": None, "benchmark": None, "gap_points": None}


def conclusion(record: Any) -> dict | None:
    """{"lead", "second", "why", "asked", "benchmark", "gap_points"}: what happened, against what, and how far to trust it. None
    for a result with no confirmed figures, and for a kind of study that has no share or profit to put in a sentence."""
    r = record if isinstance(record, dict) else {}
    if r.get("status") != "confirmed":
        return None
    try:
        return _backtest_conclusion(r) if r.get("kind") == "backtest" else _study_conclusion(r) if r.get("kind") == "study" else None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None  # a record of another version: its page shows the figures without this sentence
