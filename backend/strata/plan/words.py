"""A short title for a result, and its conclusion in one or two sentences, both written from what was executed.

`title(plan)` names a result by its plan: the instrument, what was counted or traded, and when. The question somebody typed is
kept with the result and shown as "You asked", but it never names it: a plan changed from "no commission" to $1 a contract
would otherwise still be called "no commission". A label an author gave to a group is used only when the plan's own words are
too long and it states no number and no cost, because such a label can be left behind by a change in the same way; one given to a
position only where its condition cannot be read here, and only when it names no other option and no other side than the position.
A name never leaves out shares, a sold side, a second position or that there is a condition.
A title is at most MAX characters. What does not fit is said shorter, and a condition that does not fit is counted ("under 2
conditions"): a title cut at its end read as if every day counted.

`conclusion(record)` says what happened, against the comparison the plan holds, with the counts in the sentence. It reads the
stored figures and works out nothing but differences of them; a withheld result has no conclusion.

Both take plain JSON (a stored plan of any version) and never raise for one: a title is always a text.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Callable

from strata.plan.insight import MODELED, SMALL_SAMPLE, few_trades, modeled, times_in_100

LETTERS = "ABCDEFGHJKLM"      # what results side by side are called: without I, because "I made $959 on 79 trades" reads as the reader

STALE_IN_LABEL = re.compile(r"\d|%|\$|commission|slippage|\bcosts?\b|\bfees?\b|\bfree\b", re.I)
ALWAYS = re.compile(r"\balways\b|\bevery (day|session|time)\b|\bbaseline\b|\bbenchmark\b|\bcoin ?flip\b", re.I)
DAYS = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday", "fri": "Friday"}
SESSION_NAMES = {"asia": "Asia", "london": "London", "ny_morning": "New York morning", "ny_afternoon": "New York afternoon", "rth": "regular hours", "eth": "the whole day"}
MAX = 118


# ----------------------------------------------------------------------------- numbers
def money(x: float, cents: bool | None = None) -> str:
    """Whole dollars from $1,000 up, cents below, a real minus sign. An amount is first taken to the cent it is: a sum of prices comes out as
    48.50000000001 as easily as 48.5, and one page must not call it $49 in one place and $48 in the next (moneyWhole of the pages does the same)."""
    x = round(x, 2)
    cents = abs(x) < 1000 if cents is None else cents
    text = f"{abs(x):,.2f}" if cents else f"{abs(x):,.0f}"
    return ("\u2212" if x < 0 and text.strip("0.,") else "") + "$" + text


def alike(*amounts: float | None):
    """One way of writing the amounts of a sentence, so that they can be added up as they are read: with cents when all of them are below $1,000,
    in whole dollars when any is above, unless two different ones would then read the same, or a result (the first of three) would no longer be what
    was made before costs less those costs: "lost $9,362: $8,465 before any cost, costs added $896"."""
    xs = {round(x, 2) for x in amounts if x is not None}
    small = all(abs(x) < 1000 for x in xs) or len({money(x, False) for x in xs}) < len(xs)
    if not small and len(amounts) == 3 and None not in amounts:
        net, before, costs = (round(x, 2) for x in amounts)
        small = abs(net - (before - costs)) < 0.005 and round(net) != round(before) - round(costs)
    return lambda x: money(x, small)


def plain(x: float) -> str:
    """A number of a plan as it was written: 0.125 is not 0.13."""
    return f"{x:,.6f}".rstrip("0").rstrip(".") if x != int(x) else f"{int(x):,}"


def _dollars(x: float) -> str:
    """"$5", "$2.50", "$0.655": an amount of a plan, exactly."""
    s = plain(x)
    return "$" + (s + "0" if "." in s and len(s.split(".")[1]) == 1 else s)


def percent(x: float) -> str:
    return f"{x:.1f}%"


def _n(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def _and(xs: list[str], word: str = "and") -> str:
    xs = [x for x in xs if x]
    return "".join(xs) if len(xs) < 2 else ", ".join(xs[:-1]) + f" {word} {xs[-1]}"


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


def _fit(parts: list[list[str]], order: tuple[int, ...], say: Callable[[list[str]], str]) -> str:
    """One title from parts that each have a fullest form and shorter ones. When the whole is too long the parts are shortened,
    the first of `order` first and no further than needed. The conditions come last in it, and their shortest form still says
    that there are some: a title cut at its end read as if every day counted."""
    at = [0] * len(parts)
    text = lambda: say([forms[i] for forms, i in zip(parts, at)])  # noqa: E731
    while len(text()) > MAX and (k := next((k for k in order if at[k] + 1 < len(parts[k])), None)) is not None:
        at[k] += 1
    for k in reversed(order):  # a part that was shortened before another one made the room is said in full again
        for i in range(at[k]):
            was, at[k] = at[k], i
            if len(text()) <= MAX:
                break
            at[k] = was
    if len(text()) <= MAX:
        return text()
    first = parts[0][at[0]]
    return say([_cut(first, max(24, len(first) - (len(text()) - MAX))), *(forms[i] for forms, i in zip(parts[1:], at[1:]))])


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


def _at(at: Any) -> str:
    """"at 10:00", "at the close", "1 min after the open"."""
    t = _clock(at)
    return t if " min " in t else f"at {t}" if t else ""


# ----------------------------------------------------------------------------- options
def _spot(leg: dict, legs: list[dict], depth: int = 0) -> tuple | None:
    """Where a leg's strike is, as (what it is counted from, dollars above it, strikes above it). Two legs with the same answer
    are at one strike: `from_leg` with 0 points is the strike of that leg. A delta or a premium names another strike for a call
    than for a put, so it is counted from the leg that names it."""
    st = leg.get("strike") or {}
    kind = st.get("type")
    if kind == "from_leg":
        other = next((l for l in legs if str(l.get("id") or "").lower() == str(st.get("leg") or "").lower()), None)
        base = _spot(other, legs, depth + 1) if other is not None and other is not leg and depth < len(legs) else None
        return None if base is None else (base[0], base[1] + float(st.get("points") or 0), base[2] + float(st.get("strikes") or 0))
    if kind == "atm":
        return ("percent", 0.0), float(st.get("points") or 0), float(st.get("strikes") or 0)
    if kind == "percent_otm":
        up = float(st.get("percent") or 0)
        return ("percent", up if leg.get("right") == "call" else -up), 0.0, 0.0
    if kind == "fixed":
        return ("fixed", 0.0), float(st.get("strike") or 0), 0.0
    if kind in ("delta", "premium"):
        size = float(st.get("delta") or st.get("dollars") or 0)
        return (kind, -size if leg.get("right") == "call" else size, id(leg)), 0.0, 0.0
    return None


def _higher(a: dict, b: dict, legs: list[dict]) -> bool | None:
    """Whether leg `a`'s strike is above leg `b`'s, from the plan alone. None when only the prices of the day can tell."""
    x, y = _spot(a, legs), _spot(b, legs)
    if x is None or y is None:
        return None
    if x[0] == y[0]:
        dollars, strikes = x[1] - y[1], x[2] - y[2]
        return None if dollars * strikes < 0 or not (dollars or strikes) else dollars + strikes > 0
    if x[1:] != (0.0, 0.0) or y[1:] != (0.0, 0.0) or "fixed" in (x[0][0], y[0][0]):
        return None
    if x[0][0] == y[0][0]:  # two deltas, two premiums or two percentages of the same right: the size itself orders the strikes
        return None if x[0][1] == y[0][1] or (x[0][0] != "percent" and a.get("right") != b.get("right")) else x[0][1] > y[0][1]
    side = {"percent": lambda v, l: v, "delta": lambda v, l: v + 0.5 if l.get("right") == "call" else v - 0.5}  # above or below the money
    if x[0][0] not in side or y[0][0] not in side:
        return None
    u, v = side[x[0][0]](x[0][1], a), side[y[0][0]](y[0][1], b)
    return None if u * v > 0 or u == v else u > v


def _strike(leg: dict) -> tuple[str, str]:
    """A leg's own strike as the words before and after what it is: "ATM" call, "25-delta" put, "500" call, call "$5 above the
    money", put "near $1.00". ("", "") for a strike counted from another leg."""
    st = leg.get("strike") or {}
    kind = st.get("type")
    if kind == "atm" and (st.get("points") or st.get("strikes")):
        off = float(st.get("points") or st["strikes"])
        size = _dollars(abs(off)) if st.get("points") else _n(int(abs(off)), "strike")
        return "", f"{size} {'above' if off > 0 else 'below'} the money"
    if kind == "atm" or (kind == "percent_otm" and not st.get("percent")):
        return "ATM", ""
    if kind == "delta" and st.get("delta"):
        d = float(st["delta"])
        return f"{plain(round(d if d > 1 else d * 100, 6))}-delta", ""
    if kind == "percent_otm":
        return f"{plain(abs(float(st['percent'])))}% {'OTM' if float(st['percent']) > 0 else 'ITM'}", ""
    if kind == "fixed" and st.get("strike"):
        return plain(float(st["strike"])), ""
    if kind == "premium" and st.get("dollars"):
        x = float(st["dollars"])
        return "", f"near ${x:,.2f}" if round(x, 2) == x else f"near {_dollars(x)}"
    return "", ""


def _around(name: str, strike: tuple[str, str], tail: str = "") -> str:
    return " ".join(x for x in (strike[0], name, strike[1], tail) if x)


def _width(legs: list[dict], pairs: list[tuple[dict, dict]]) -> str:
    """"$5 wide" when every pair of strikes is the same distance apart, else ""."""
    gaps = set()
    for a, b in pairs:
        x, y = _spot(a, legs), _spot(b, legs)
        if x is None or y is None or x[0] != y[0] or x[0][0] == "fixed":
            return ""
        gaps.add((abs(x[1] - y[1]), abs(x[2] - y[2])))
    if len(gaps) != 1:
        return ""
    dollars, strikes = gaps.pop()
    return f"{_dollars(dollars)} wide" if dollars and not strikes else f"{_n(int(strikes), 'strike')} wide" if strikes and not dollars else ""


def _expires(leg: dict) -> dict:
    return {k: v for k, v in (leg.get("expiration") or {}).items() if v is not None and k != "pick"}


def _count_of(leg: dict) -> int:
    return int(leg.get("quantity") or 1)


def _many_of(n: int, rest: str) -> str:
    """"2 same-day ATM calls", and "2 × 7-day ATM calls" where two numbers would run into each other."""
    return rest if n < 2 else f"{n} \u00d7 {rest}" if rest[:1].isdigit() else f"{n} {rest}"


def _ends(leg: dict) -> str:
    """When one option expires: "same-day", "7-day" (calendar days), "5-session" (trading days), "next-week Friday expiry"."""
    e = _expires(leg)
    if e.get("days") is not None:
        return f"{e['days']}-day" if e["days"] else "same-day"
    if e.get("sessions") is not None:
        return {0: "same-day", 1: "next-session"}.get(e["sessions"], f"{e['sessions']}-session")
    if e.get("weekday"):
        ahead = int(e.get("weeks_ahead") or 0)
        return f"{'' if not ahead else 'next-week ' if ahead == 1 else f'{ahead}-weeks-out '}{DAYS.get(e['weekday'], '')} expiry".strip()
    return f"{e['date']} expiry" if e.get("date") else ""


def _expiry(legs: list[dict]) -> str:
    """When a position expires, "" when its options do not expire together: then its name says it of each."""
    return _ends(legs[0]) if legs and all(_expires(l) == _expires(legs[0]) for l in legs) else ""


def _place(leg: dict, legs: list[dict]) -> tuple[str, str] | None:
    """A leg's strike in words: its own, or how far it lies from the one strike the others are counted from ("$5 higher"). None when that cannot be said."""
    roots = [l for l in legs if any(_strike(l))]
    if any(_strike(leg)) or len(roots) != 1:
        return _strike(leg) if any(_strike(leg)) else None
    x, y = _spot(leg, legs), _spot(roots[0], legs)
    if x is None or y is None or x[0] != y[0] or (x[1] != y[1] and x[2] != y[2]):
        return None
    dollars, strikes = x[1] - y[1], x[2] - y[2]
    if not dollars and not strikes:
        return "", "at the same strike"
    return "", f"{_dollars(abs(dollars)) if dollars else _n(int(abs(strikes)), 'strike')} {'higher' if dollars + strikes > 0 else 'lower'}"


def _each(legs: list[dict], expiry: bool, bought: bool) -> str:
    """A position no single word names, option by option: "bought same-day 1% OTM call and sold 1% OTM put". A side is left unsaid only when all
    are bought, as in every title. "" when a strike cannot be told."""
    said, once = [], _expiry(legs)
    for i, l in enumerate(sorted(legs, key=lambda l: not any(_strike(l)))):  # the strike the others are counted from comes first
        side = "sold" if l.get("side") == "sell" else "bought" if bought or any(x.get("side") == "sell" for x in legs) else ""
        n, at = _count_of(l), _place(l, legs)
        if at is None:
            return ""
        ends = (once if expiry and not i else "") if once else _ends(l)
        said.append(f"{side} ".lstrip() + _many_of(n, " ".join(x for x in (ends, at[0], f"{l.get('right')}{'s' if n > 1 else ''}", at[1]) if x)))
    return _and(said)


def _parts(legs: list[dict]) -> tuple[str, str, str] | None:
    """(side, name, what follows it) of a set of options that has a name of its own, else None. The side is "" where the name or what follows says it."""
    rights, sides, counts = [l.get("right") for l in legs], [l.get("side") for l in legs], [_count_of(l) for l in legs]
    side = {"sell": "Sold", "buy": "Bought"}[sides[0]] if len(set(sides)) == 1 and sides[0] in ("sell", "buy") else ""
    if len(legs) == 1:
        return side, _around(str(rights[0]) + ("s" if counts[0] > 1 else ""), _strike(legs[0])), ""
    if len(legs) == 2:
        a, b = legs
        root = next((l for l in legs if (l.get("strike") or {}).get("type") != "from_leg"), a)
        own, other = _strike(root), _strike(b if root is a else a)
        one = _spot(a, legs) is not None and _spot(a, legs) == _spot(b, legs)
        both = own if own == other or not any(other) else ("", "")
        did = {"buy": "bought", "sell": "sold"}
        if len(set(rights)) == 1 and len(set(sides)) == 2:
            if _expires(a) != _expires(b):
                far = [_expires(l).get("days", _expires(l).get("sessions")) for l in legs]
                near = legs[::-1] if None not in far and far[1] < far[0] else legs
                n = lambda l: f"{_count_of(l)} " if counts[0] != counts[1] else ""  # noqa: E731
                if one or (own == other and any(own)):
                    return "", _around(f"{rights[0]} calendar", both), ", " + _and([f"{did[l['side']]} {n(l)}{_ends(l)}" for l in near])
                return "", f"{rights[0]} diagonal", ", " + _and([" ".join(x for x in (did[l["side"]], n(l).strip(), _ends(l), *(_place(l, legs) or ("", ""))) if x) for l in near])
            if counts[0] != counts[1]:
                return "", _around(f"{rights[0]} ratio spread", both, _width(legs, [(a, b)])), f", {counts[0]} {did[sides[0]]} to {counts[1]} {did[sides[1]]}"
            if both != own and own[0] and other[0] and not own[1] + other[1]:  # both strikes named outright: "30/15-delta", "505/510"
                x, y = own[0].split("-delta"), other[0].split("-delta")
                pair = f"{x[0]}/{y[0]}-delta" if len(x) == len(y) == 2 else f"{own[0]}/{other[0]}"
                name = _around(f"{rights[0]} spread", (pair if "ATM" not in pair else "", ""))
            else:
                name = _around(f"{rights[0]} spread", both, _width(legs, [(a, b)]))
            long, short = sorted(legs, key=lambda l: str(l.get("side")))
            up = _higher(long, short, legs)  # a call costs more the lower its strike, a put the higher
            return "" if up is None else "Bought" if up == (rights[0] == "put") else "Sold", name, ""
        if len(set(rights)) == 2 and len(set(sides)) == 1 and _expires(a) == _expires(b):
            call, put = sorted(legs, key=lambda l: str(l.get("right")))
            much = "" if counts[0] == counts[1] else f" of {_n(_count_of(call), 'call')} and {_n(_count_of(put), 'put')}"
            if one or own == other:
                return side, _around("straddle" if one else "strangle", both), much
            at = [(l.get("right"), _place(l, legs)) for l in ((call, put) if root is call or any(other) else (put, call))]
            return side, "strangle", much + ("" if any(x is None for _, x in at) else ", " + _and([_around(r, x) for r, x in at]))
        return None
    if _expires(legs[0]) != _expires(legs[1]) or (len(legs) == 3 and not _expiry(legs)):
        return None
    if len(legs) == 3 and len(set(rights)) == 1 and len(set(sides)) == 2:
        body = next(l for l in legs if sides.count(l.get("side")) == 1)
        wings = [l for l in legs if l is not body]
        at = [_higher(body, w, legs) for w in wings]
        if None in at or at[0] == at[1]:  # the odd one lies outside the other two, or it cannot be told: no butterfly
            return None
        first = wings if at == [True, False] else wings[::-1]
        ratio = [_count_of(x) for x in (first[0], body, first[1])]
        width = _width(legs, [(body, w) for w in wings])
        broken = not width and all((s := _spot(l, legs)) is not None and s[0] == _spot(body, legs)[0] for l in legs)
        name = f"{'' if [x * 2 for x in ratio] == [2 * ratio[0], 4 * ratio[0], 2 * ratio[0]] else '-'.join(map(str, ratio)) + ' '}{'broken-wing ' if broken else ''}{rights[0]} butterfly"
        return "Sold" if sides.count("buy") == 1 else "", _around(name, _strike(body), width), ""  # a butterfly is bought when its wings are
    if len(legs) == 4 and sorted(rights) == ["call", "call", "put", "put"] and sides.count("buy") == 2:
        short = {l.get("right"): l for l in legs if l.get("side") == "sell"}
        long = {l.get("right"): l for l in legs if l.get("side") == "buy"}
        if len(short) == 2 and len(long) == 2 and all(_count_of(short[r]) == _count_of(long[r]) and _expires(short[r]) == _expires(long[r]) for r in short):
            c, q = short["call"], short["put"]
            fly = _spot(c, legs) is not None and _spot(c, legs) == _spot(q, legs)
            reverse = _higher(long["call"], c, legs) is False or _higher(long["put"], q, legs) is True  # the wings inside: the other way round
            own, other = _strike(c), _strike(q)
            words = own if own == other or not any(other) else other if not any(own) else ("", "")
            much = "" if _count_of(c) == _count_of(q) else f" of {_n(_count_of(c), 'call spread')} and {_n(_count_of(q), 'put spread')}"
            ends = "" if _expires(c) == _expires(q) else f", {_ends(c)} calls and {_ends(q)} puts"
            return "", _around(("reverse " if reverse else "") + ("iron butterfly" if fly else "iron condor"), words, _width(legs, [(long["call"], c), (long["put"], q)])), much + ends
    return None


def _many(legs: list[dict]) -> tuple[str, str, str]:
    """A position told by its number of options and their sides: "5-leg position, 2 bought and 3 sold"."""
    sold, ends = sum(l.get("side") == "sell" for l in legs), len({repr(sorted(_expires(l).items())) for l in legs})
    name = f"{len(legs)}-leg position" + (f" with {ends} expirations" if ends > 1 else "")
    return "Sold" if sold == len(legs) else "", name, f", {len(legs) - sold} bought and {sold} sold" if 0 < sold < len(legs) else ""


def _with_shares(legs: list[dict], shares: int) -> tuple[str, str, str] | None:
    """The three positions of shares and options that have a name of their own: the options cover the shares one to one."""
    if shares <= 0 or any(100 * _count_of(l) != shares for l in legs) or not _expiry(legs):
        return None
    by = {(l.get("side"), l.get("right")): l for l in legs}
    if len(legs) == 1 and ("sell", "call") in by:
        return "", _around("covered call", _strike(legs[0])), ""
    if len(legs) == 1 and ("buy", "put") in by:
        return "", _around("protective put", _strike(legs[0])), ""
    if len(legs) == 2 and set(by) == {("sell", "call"), ("buy", "put")}:
        call, put = _strike(by["sell", "call"]), _strike(by["buy", "put"])
        return ("", _around("collar", call), "") if call == put else ("", "collar", f", {_around('put', put)} and {_around('call', call)}" if any(call) and any(put) else "")
    return None


def _low(text: str) -> str:
    """The same words in the middle of a sentence: "Sold" as "sold", "ATM" as it is."""
    return text[:1].lower() + text[1:] if text[1:2].islower() else text


def _opened(legs: list[dict], shares: int, expiry: bool = True, bought: bool = False, brief: bool = False) -> str:
    """One position as a title says it: "Sold same-day 20-delta put spread $5 wide", "100 shares and a sold same-day ATM put". Buying is not said (a position
    is bought unless its name says so), except of a spread, whose name alone does not tell, and beside something that is sold (`bought`). `brief`: a
    position without a name of its own only by its number of options and their sides."""
    legs = [l for l in legs or [] if isinstance(l, dict)]
    if not legs:
        return f"{'Buy' if shares > 0 else 'Short'} {abs(shares):,} shares" if shares else "nothing"
    if shares and not _with_shares(legs, shares):
        parts, held = _parts(legs), f"{abs(shares):,} shares{' short' if shares < 0 else ''}"
        if len(legs) == 1 and _count_of(legs[0]) > 1:
            return f"{held} and {_many_of(_count_of(legs[0]), ' '.join(x for x in (parts[0].lower(), _expiry(legs) if expiry else '', parts[1]) if x))}"
        rest = _low(_opened(legs, 0, expiry, True, brief))
        if not parts and not brief:
            return f"{held}, {rest}"
        return f"{held} and {'an' if re.match(r'[aeiouAEIO]|8|1[18]-', rest) else 'a'} {rest}"
    named = _with_shares(legs, shares) or _parts(legs)
    each = _each(legs, expiry, bought) if named is None and not brief and len(legs) <= 3 else ""
    if each:
        return _cap(each)
    side, name, tail = named or _many(legs)
    plain_buy = side == "Bought" and not bought and not re.search(r"\bspread\b", name)
    n = _count_of(legs[0]) if len(legs) == 1 and not shares else 1  # beside shares that name themselves it is one per 100
    tail = re.sub(r",.*$", "", tail) if brief and name == "strangle" else tail  # its two strikes go before anything else does
    return ("" if plain_buy or not side else f"{side} ") + _many_of(n, " ".join(x for x in (_expiry(legs) if expiry else "", name) if x)) + tail


def _sides(legs: list[dict], shares: int) -> set[str]:
    """Which sides a title has to tell apart in this position: a covered call or a condor says its own."""
    legs = [l for l in legs or [] if isinstance(l, dict)]
    side = "" if not legs or _with_shares(legs, shares) else (_parts(legs) or _many(legs))[0]
    return {side} if side else {"Bought", "Sold"} if len({l.get("side") for l in legs}) == 2 and not _parts(legs) else set()


# ----------------------------------------------------------------------------- conditions
@lru_cache(maxsize=1)
def _reader():
    """The plan's own reading, and what turns stored JSON back into the parts it reads. Loaded when a title first needs it."""
    from types import SimpleNamespace

    from pydantic import TypeAdapter

    from strata.plan import render as R
    from strata.plan import schema as S
    return SimpleNamespace(R=R, S=S, condition=TypeAdapter(S.Condition).validate_python, measure=TypeAdapter(S.Measure).validate_python,
                           period=TypeAdapter(S.Period).validate_python, trigger=TypeAdapter(S.Trigger).validate_python, split=TypeAdapter(S.Buckets).validate_python)


# What the reading says in full, as a trader says it in a title. Each of these keeps the meaning; the reading stands beside the title.
_SHORTER = [(re.compile(a), b) for a, b in (
    (r"(\d\d:\d\d) [A-Z][A-Za-z ]* time \((\d\d:\d\d) New York time\)", r"\2"),
    (r"(\d\d:\d\d) New York time", r"\1"),
    (r" \((?:both included|ignoring its direction)\)", ""),
    (r"(the high-to-low range.*?), as a percentage of the low", r"\1"),
    (r"the average of the close over the (\d+) sessions up to and including (?:this|the|that) session", r"the \1-day average"),
    (r"the average of the close over the (\d+) sessions up to and including the previous session", r"the \1-day average of the day before"),
    (r"the VWAP from the open up to the moment of entry", "the VWAP"),
    (r"the VWAP from the open up to (\d\d:\d\d)", r"the VWAP at \1"),
    (r"the price at the moment of entry", "the price at entry"),
    (r"^the price at entry is ((?:at or )?(?:above|below) (?:the open|the VWAP|the previous close))$", r"it is \1 at entry"),
    (r"(the price (?:never )?trades? [^,;]*?) from the open until (\S+)", r"\1 by \2"),
    (r"at some point (?:in|during) the session, ", ""),
    (r" at some point (?:in|during) the session", ""),
    (r"the previous session's", "the prior day's"),
    (r"this session's", "the"),
    (r"the session's (low|high)", r"the day's \1"),
    (r"percent change", "change"),
)]
_NAMED_DAYS = r"[A-Z]\w+day(?:(?:, or |, | or )[A-Z]\w+day)*"


def _said(text: str) -> str:
    for pattern, by in _SHORTER:
        text = pattern.sub(by, text)
    return text


def _minutes_in(at: Any) -> int | None:
    """How many minutes after the open a moment is, when the plan says it in New York time or from the open."""
    at = at if isinstance(at, dict) else {}
    if at.get("anchor") == "open":
        return int(at.get("minutes") or 0)
    m = re.fullmatch(r"(\d\d):(\d\d)", str(at.get("clock") or ""))
    return int(m[1]) * 60 + int(m[2]) - 570 if m and (at.get("zone") or "America/New_York") == "America/New_York" else None


def _compared(c: Any) -> tuple[dict, str, dict]:
    """(left, operator, right) of a comparison; empty for anything else."""
    c = c if isinstance(c, dict) and c.get("type") == "compare" else {}
    left, right = c.get("left"), c.get("right")
    return left if isinstance(left, dict) else {}, str(c.get("op") or ""), right if isinstance(right, dict) else {}


def _against_open(c: Any) -> tuple[int, str] | None:
    """(minutes after the open, operator) of the one condition that says where the price at a time is against the open."""
    left, op, right = _compared(c)
    if left.get("type") != "price" or right.get("type") != "open" or left.get("day") or right.get("day"):
        return None
    m = _minutes_in(left.get("at"))
    return (m, op) if m else None


def _candle(when: list[dict]) -> str:
    """"after a green 5-minute candle" for the one condition that says the price at a time is above or below the open."""
    x = _against_open(when[0]) if len(when or []) == 1 else None
    return f"after a {'green' if x[1] == '>' else 'red'} {x[0]}-minute candle" if x and x[1] in (">", "<") and x[0] in (1, 2, 3, 5, 10, 15, 20, 30, 45, 60) else ""


def _flat(c: Any) -> str:
    """"days flat at 09:35 left out" for the condition that only leaves out the days on which there is nothing to follow."""
    x = _against_open(c)
    return f"days flat at {_clock(c['left']['at'])} left out" if x and x[1] == "!=" else ""


def _move(c: Any) -> str:
    """"moves of at least 0.25% only" for the size of a change between two moments, whichever way it went."""
    left, op, right = _compared(c)
    size = {">=": "at least", ">": "more than", "<": "less than", "<=": "at most"}.get(op)
    inner = (left.get("of") or [{}])[0] if left.get("type") == "math" and left.get("op") == "abs" and right.get("type") == "number" and size else {}
    to = inner.get("to") or {}
    if inner.get("type") != "change" or _named(inner.get("from")) != "open" or to.get("day") or to.get("type") not in ("price", "close"):
        return ""
    until = "" if to["type"] == "close" else f" by {_clock(to.get('at'))}"
    return f"moves of {size} {plain(float(right['value']))}{'%' if (inner.get('unit') or 'percent') == 'percent' else ' points'}{until} only"


def _named(v: Any) -> str:
    """"prev_close", "close", "open", "next_close" for the few prices of a day that common questions are about, else ""."""
    v = v if isinstance(v, dict) else {}
    kind, day = v.get("type"), int(v.get("day") or 0)
    return {("close", -2): "earlier_close", ("close", -1): "prev_close", ("close", 0): "close", ("open", 0): "open", ("close", 1): "next_close", ("open", 1): "next_open"}.get((kind, day), "")


def _sizes(c: Any) -> tuple[str, str, str, float] | None:
    """(from, to, operator, percent) of a condition on the change between two named prices, written as a change against a size or as
    one price against the other (the close below the previous close is a change below zero)."""
    left, op, right = _compared(c)
    if op not in ("<=", ">=", "<", ">"):
        return None
    if left.get("type") == "change" and right.get("type") == "number" and (left.get("unit") or "percent") == "percent":
        ends, x = (_named(left.get("from")), _named(left.get("to"))), float(right["value"])
    else:
        ends, x = (_named(right), _named(left)), 0.0
    return (*ends, op, x) if all(ends) else None


def _after(c: Any, later: bool = True) -> str:
    """"after a fall of 1% or more", "after a gap down of 0.5% or more", "after an up day" for a day's change or gap, else "". `later`:
    what is measured lies on a later day; otherwise the day itself is meant ("on days down 1% or more")."""
    s = _sizes(c)
    if s is None:
        return ""
    down, x = s[2].startswith("<"), s[3]
    what = {("prev_close", "open"): "gap", ("prev_close", "close"): "day", ("earlier_close", "prev_close"): "before"}.get(s[:2])
    if not what or (x > 0 if down else x < 0) or (x == 0 and s[2].endswith("=")):  # "at most 1% up" is no fall, and "not up" may be flat
        return ""
    size = "" if x == 0 else f"{plain(abs(x))}% or more" if s[2].endswith("=") else f"more than {plain(abs(x))}%"
    if what == "gap":
        return f"after a gap {'down' if down else 'up'}" + (f" of {size}" if size else "")
    if what == "day" and not later:
        return f"on days {'down' if down else 'up'} {size}" if size else f"on {'down' if down else 'up'} days"
    if not size:
        return f"after {'a down' if down else 'an up'} day"
    return f"after a {'fall' if down else 'rise'} of {size}" + (" the day before" if what == "before" else "")


def _streak(c: Any, later: bool) -> str:
    """"after 3 or more down days in a row"."""
    left, op, right = _compared(c)
    if left.get("type") != "streak" or right.get("type") != "number" or op not in (">=", ">"):
        return ""
    s = _sizes(left.get("of"))
    if s is None or s[:2] != ("prev_close", "close") or s[2] not in ("<", ">") or s[3] or not (left.get("ending_day") == -1 or (left.get("ending_day") == 0 and later)):
        return ""
    n = float(right["value"]) + (1 if op == ">" else 0)
    return f"after {int(n)} or more {'down' if s[2] == '<' else 'up'} days in a row" if n == int(n) and n > 1 else ""


def _phrase(c: Any, later: bool = True) -> str:
    """One condition as words that follow what is measured or traded: "on Mondays", "after a gap up", "when the price at 10:00 is
    above the open". "" for one this version cannot read."""
    special = _candle([c]) or _flat(c) or _move(c) or _after(c, later) or _streak(c, later)
    if special:
        return special
    try:
        w = _reader()
        text = _said(w.R.condition(w.condition(c)))
    except Exception:  # noqa: BLE001  (an older plan this version does not read: the count says enough)
        return ""
    if c.get("type") == "dates" and not c.get("day"):
        ds = c.get("dates") or []
        return f"on {ds[0]}" if len(ds) == 1 else f"on {len(ds):,} listed dates"
    if m := re.fullmatch(rf"the session is (not )?an? ({_NAMED_DAYS})", text):
        days = _and([f"{d}s" for d in re.findall(r"[A-Z]\w+day", m[2])])
        return f"except on {days}" if m[1] else f"on {days}"
    if m := re.fullmatch(r"the session is (in .+?|one of .+?|the .+?) of its (month|year)", text):
        return f"{'' if m[1].startswith('in ') else 'on '}{m[1]} of the {m[2]}"
    if m := re.fullmatch(r"the session is (in [A-Z\d].*)", text):
        return m[1]
    return f"when {text}"


def _count(conds: list) -> str:
    return "" if not conds else "on some days" if len(conds) == 1 else f"under {len(conds)} conditions"


def _where(conds: list, later: bool = True) -> list[str]:
    """The conditions in words, then without the moment a move is measured until, and then only how many there are. Never nothing when
    there is one."""
    count = _count(conds)
    if not conds:
        return [""]
    said = [_phrase(c, later) for c in conds]
    if not all(said):
        return [count]
    try:  # the reading says two limits of one value as a range: "is between 15 and 20"
        w = _reader()
        whole, each = w.R.conds([w.condition(c) for c in conds]), [w.R.condition(w.condition(c)) for c in conds]
        if len(whole) < len(conds):
            said = [said[each.index(t)] if t in each else f"when {_said(t)}" for t in whole]
    except Exception:  # noqa: BLE001  (an older plan: each condition on its own)
        pass
    rank = lambda t: 0 if t.startswith(("on ", "in ", "except ")) else 1 if t.startswith("after ") else 2 if t.startswith("when ") else 3  # noqa: E731
    said.sort(key=rank)
    out = said[0]
    for before, t in zip(said, said[1:]):
        same = rank(before) == rank(t)
        out += ", " + t if rank(t) == 3 else " and " + (t.split(" ", 1)[1] if rank(t) in (1, 2) else t) if same else " " + t
    return [*dict.fromkeys([out, re.sub(r"(moves of [^,]+?) by \d\d:\d\d only", r"\1 only", out)]), count]


def _joined(what: str, where: str) -> str:
    """What is measured and its condition, with a comma where the two would run into each other."""
    if not where:
        return what
    comma = "," in what or what.startswith(("The ", "List ")) or re.search(r"(after the open|later|day before)$", what) or where.startswith(("moves of", "days flat"))
    return what + (", " if comma else " ") + where


_OUTCOMES = {("open", ">", "close"): "it closes above its open", ("open", "<", "close"): "it closes below its open", ("close", ">", "next_close"): "the next day is up",
             ("close", "<", "next_close"): "the next day is down", ("prev_close", ">", "close"): "it closes above the day before", ("prev_close", "<", "close"): "it closes below the day before",
             ("close", ">", "next_open"): "it opens higher the next day", ("close", "<", "next_open"): "it opens lower the next day"}


def _outcome(c: Any) -> str:
    s = _sizes(c)
    return _OUTCOMES.get((s[0], s[2], s[1]), "") if s and not s[3] else ""


# ----------------------------------------------------------------------------- a backtest
def _exits(x: dict) -> list[str]:
    out = []
    t, s = x.get("profit_target") or {}, x.get("stop_loss") or {}
    if t:
        out.append(f"+{plain(t['percent'])}%" if t.get("percent") else f"+{_dollars(t['dollars'])}" if t.get("dollars") else f"{plain(t['multiple'])}\u00d7 target" if t.get("multiple") else "target")
    if s:
        out.append(f"\u2212{plain(s['percent'])}%" if s.get("percent") else f"\u2212{_dollars(s['dollars'])}" if s.get("dollars") else f"{plain(s['multiple'])}\u00d7 stop" if s.get("multiple") else "stop")
    up, down = x.get("underlying_up"), x.get("underlying_down")
    if up or down:
        out.append(f"out on a {plain(up)}% move" if up == down else "out if it " + _and([f"rises {plain(up)}%" if up else "", f"falls {plain(down)}%" if down else ""], "or"))
    late = int(x.get("sessions_later") or 0)
    if x.get("time"):
        out.append(f"out {_at(x['time'])}" + (" the next day" if late == 1 else f" {late} sessions later" if late else " on expiry day" if x.get("on_expiration_day") else ""))
    elif x.get("after_minutes"):
        out.append(f"out after {x['after_minutes']} min")
    elif x.get("hold_to_expiration"):
        out.append("held to expiry")
    return out


def _trigger(t: dict) -> list[str]:
    """"when it first reaches 0.3% above the open between 09:45 and 11:00", and then less of it."""
    try:
        w = _reader()
        n = w.trigger(t)
        what = f"when it first {'reaches' if n.event.side.startswith('at_or') else 'passes'} {_said(w.R.priced(n.event.level))}"
        return [what + _said(w.R.window(n.from_, n.to)), what, "on a trigger"]
    except Exception:  # noqa: BLE001  (an older plan)
        return ["on a trigger"]


def _when(e: dict, x: dict) -> list[str]:
    """"09:35 to 15:30, +50%": when it is opened and how it is closed, and then less of it."""
    at, ways = [_clock(a) for a in e.get("at") or []], _exits(x)
    if len(at) == 1 and x.get("time") and not x.get("sessions_later") and not x.get("on_expiration_day"):
        first, ways = [f"{at[0]} to {_clock(x['time'])}"], _exits({k: v for k, v in x.items() if k != "time"})
    elif at:
        first = ([_at(e["at"][0])] if len(at) == 1 else [f"at {_and(at)}"] if len(at) <= 3 else []) + ([f"{len(at)} times a day"] if len(at) > 1 else [])
    else:
        first = _trigger(e["trigger"]) if e.get("trigger") else [""]
    said = [", ".join(y for y in (f, *ways) if y) for f in first]
    return said + ([", ".join(y for y in (first[-1], f"{len(ways)} ways out") if y)] if len(ways) > 1 else [])


def _costs(c: Any) -> list[str]:
    """What it is charged when that is not the usual assumption, which is not said: costs tell two results of one rule apart."""
    from strata.plan.schema import Costs
    c = c if isinstance(c, dict) else {}
    usual = Costs()
    fee, pct, more = (float(c[k]) if c.get(k) is not None else getattr(usual, k) for k in ("commission_per_contract", "slippage_percent", "slippage_dollars"))
    said = []
    if not (fee or pct or more):
        return ["no costs"]
    if fee != usual.commission_per_contract:
        said.append(f"commission {money(fee, True) if round(fee, 2) == fee else _dollars(fee)}" if fee else "no commission")
    if (pct, more) != (usual.slippage_percent, usual.slippage_dollars):
        said.append("slippage " + " + ".join(([f"{plain(pct)}%"] if pct else []) + ([f"{_dollars(more)} a share"] if more else [])) if pct or more else "no slippage")
    if least := c.get("slippage_at_least"):
        said.append(f"slippage at least {_dollars(float(least))} a share")
    return [", ".join(said), "custom costs"] if said else [""]


def _apart(a: list[dict], b: list[dict]) -> bool:
    """Whether two positions can never open on one entry: one condition of the first and one of the second leave out each other (a green candle and a red
    one, a gap above 1% and one below -1%, Mondays and Tuesdays). When it cannot be told, they are taken for two that can."""
    def limits(c: dict) -> tuple | None:
        left, op, right = c.get("left"), str(c.get("op") or ""), c.get("right")
        if c.get("type") != "compare" or op not in (">", ">=", "<", "<="):
            return None
        number = right.get("value") if isinstance(right, dict) and right.get("type") == "number" else None
        return repr(left), None if number is not None else repr(right), op, float(number) if number is not None else 0.0
    for x in a:
        for y in b:
            if x.get("type") == y.get("type") == "weekday" and not x.get("day") and not y.get("day") and not set(x.get("days") or []) & set(y.get("days") or []):
                return True
            u, v = limits(x), limits(y)
            if u is None or v is None or u[:2] != v[:2] or u[2][0] == v[2][0]:
                continue
            low, high = (u, v) if u[2][0] == ">" else (v, u)
            if low[3] > high[3] or (low[3] == high[3] and "=" not in low[2] + high[2]) or (low[3] == high[3] and not (low[2].endswith("=") and high[2].endswith("="))):
                return True
    return False


def _fits(label: str, legs: list[dict], shares: int) -> bool:
    """Whether a label says no other option and no other side than the position it stands on."""
    rights, sides = {l.get("right") for l in legs}, {l.get("side") for l in legs} | ({"buy"} if shares > 0 else {"sell"} if shares < 0 else set())
    said = lambda words: bool(re.search(rf"\b(?:{words})\b", label, re.I))  # noqa: E731
    return not (said("calls?") and "call" not in rights or said("puts?") and "put" not in rights or said("buy|buys|bought|long") and "buy" not in sides or said("sell|sells|sold|short|write|written") and "sell" not in sides)


def _what(p: dict) -> list[str]:
    """What is traded, from the fullest words to the shortest. No form leaves out shares, a sold side, a second position or that there is a condition."""
    positions = [x for x in p.get("positions") or [] if isinstance(x, dict)]
    if len(positions) < 2:
        one = positions[0] if positions else p
        legs, shares, wheres = one.get("legs") or [], int(one.get("shares") or 0), _where(one.get("when") or []) if positions else [""]
        whats = list(dict.fromkeys([_opened(legs, shares), _opened(legs, shares, brief=True)]))
        return [_joined(whats[0], w) for w in wheres] + [_joined(x, wheres[-1]) for x in whats[1:]]
    legs, shares = [[l for l in x.get("legs") or [] if isinstance(l, dict)] for x in positions], [int(x.get("shares") or 0) for x in positions]
    whens = [x.get("when") or [] for x in positions]
    candles, forms = [_candle(w) for w in whens], []
    sides = [_sides(l, s) for l, s in zip(legs, shares)]
    # one is sold and another bought, or one is held with shares and says its side: then each says which
    mixed = len(set().union(*sides)) > 1 or any(l and s and not _with_shares(l, s) for l, s in zip(legs, shares))
    if len(positions) == 2:
        same = all(len(l) == 1 for l in legs) and not any(shares) and len({(l[0].get("side"), _count_of(l[0]), _expiry(l), _strike(l[0])) for l in legs}) == 1
        opposite = all(candles) and candles[0].replace("green", "red") == candles[1].replace("green", "red") and candles[0] != candles[1]
        if same and opposite:  # one trade whose direction the candle picks
            full = f"{_opened(legs[0], 0)} {candles[0]}, {legs[1][0].get('right')} after a {'red' if ' red ' in candles[1] else 'green'} one"
            return [full, re.sub(r" \d+-minute candle", " candle", full)]  # its length goes before a condition does
        said = [_where(w)[0] for w in whens]
        once = _expiry(legs[0]) == _expiry(legs[1])  # one expiry is said once
        blind = [bool(w) and x == _count(w) for w, x in zip(whens, said)]  # a condition that has no words here
        either = " or " if all(whens) and (all(blind) or _apart(*whens)) else " and "

        def told(xs: list[str]) -> str:
            xs = [xs[0], _low(xs[1])]
            if not any(whens):
                return " and ".join(xs) + ", two positions"
            if whens[0] == whens[1] and not blind[0]:
                return _joined(" and ".join(xs), said[0]) if said[0].startswith(("moves of", "days flat")) else f"{' and '.join(xs)}, both {said[0]}"
            return (("," if any(" and " in x for x in xs) else "") + either).join(_joined(x, w) if c else f"{x} at every entry" for x, w, c in zip(xs, said, whens))

        forms.append(told([_opened(l, s, not (i and once), mixed) for i, (l, s) in enumerate(zip(legs, shares))]))
        if all(len(l) == 1 for l in legs) and not any(shares):
            forms.append(told([_cap(f"{'sold ' if l[0].get('side') == 'sell' else 'bought ' if mixed else ''}{l[0].get('right')}s") for l in legs]))
        named = [_label(x.get("label")) for x in positions]
        if any(blind) and all(n and _fits(n, l, s) for n, l, s in zip(named, legs, shares)):  # only where the plan's own words cannot be read: a label can be left behind when its position is changed
            forms.insert(0, f"{named[0]} or " + re.sub(r"^[A-Z](?=[a-z])", lambda m: m[0].lower(), named[1]))
    on, first = sum(map(bool, whens)), _where(whens[0])[0]
    alike = on == len(whens) and all(w == whens[0] for w in whens) and first != _count(whens[0])
    own = "" if not on else f", all {first}" if alike else ", each on its own condition" if on == len(whens) else f", {on} of them on a condition"
    names = "; ".join(dict.fromkeys(_low(_opened(l, s, False, mixed, True)) for l, s in zip(legs, shares)))
    names = names if ", " in names else names.replace("; ", ", ")
    held = _and([w for w, there in (("sold options", any(l.get("side") == "sell" for x in legs for l in x)), ("shares", max(shares) > 0), ("shares short", min(shares) < 0)) if there])
    few = ", all on the same condition" + ("s" if len(whens[0]) > 1 else "") if alike else own
    return forms + [f"{len(positions)} positions ({names}){x}" for x in dict.fromkeys((own, few))] + [f"{len(positions)} positions{' with ' + held if held else ''}{few}"]


def _backtest(p: dict) -> str:
    entry = p.get("entry") or {}
    say = lambda xs: f"{p.get('symbol') or ''}: " + _cap(", ".join(" ".join(x.split()) for x in xs if x))  # noqa: E731
    return _fit([_what(p), _when(entry, p.get("exits") or {}), _where(entry.get("where") or []), _costs(p.get("costs"))], (3, 1, 0, 2), say)


# ----------------------------------------------------------------------------- studies
def _noun(v: Any) -> str:
    """A value as what an average is taken of: "change from the previous close to the close"."""
    text = _said(_reader().R.value(v))
    return text[4:] if text.startswith("the ") else f"of {text}"


def _measure(m: dict) -> list[str]:
    """What is counted or measured, from the fullest words to the shortest."""
    if m.get("type") == "frequency" and _outcome(m.get("outcome")):
        return [f"How often {_outcome(m['outcome'])}"]
    try:
        w = _reader()
        R, n = w.R, w.measure(m)
    except Exception:  # noqa: BLE001  (an older plan)
        return ["Study"]
    if n.type == "frequency":
        return [f"How often {_said(R.condition(n.outcome))}"]
    if n.type == "statistics":
        what = f"Average {_noun(n.value)}"
        return list(dict.fromkeys([what, what.replace("change from the previous close to the close", "close-to-close change")]))
    if n.type == "time_distribution":
        if n.value.type in ("time_of", "first_time"):
            return [f"When {_said(R.event(n.value))}, in {n.bucket_minutes}-minute parts"]
        return [f"In which {n.bucket_minutes}-minute part of the day {_said(R.value(n.value))} falls"]
    if n.type == "path":
        what = f"Typical path of the price from {_said(R.at(n.from_))} to {_said(R.at(n.to))}" + (f" against {_said(R.value(n.relative_to))}" if n.relative_to is not None else "")
        return [what] if n.step_minutes == type(n).model_fields["step_minutes"].default else [f"{what}, in {n.step_minutes}-minute steps", what]
    if n.type == "race":
        a, b = (_said(R.priced(x.level)) for x in (n.a, n.b))
        way = lambda x: "up to" if x.side.endswith("above") else "down to"  # noqa: E731
        during = _said(R.window(n.from_, n.to)).strip()
        return [f"Which comes first{' ' + during if during else ''}, {way(n.a)} {a} or {way(n.b)} {b}", f"Which comes first, {a} or {b}" + (f", {during}" if during else "")]
    if n.type == "rows":
        first = _noun(n.columns[0].value) if n.columns else ""
        if first and n.order.startswith("first_column"):
            most = f"with the {'largest' if n.order.endswith('desc') else 'smallest'} {first}"
            return [f"The day {most}" if n.limit == 1 else f"The {n.limit:,} days {most}"]
        few = n.limit != type(n).model_fields["limit"].default
        what = "List of the " + ((f"latest {_n(n.limit, 'day')}" if n.order == "date_desc" else f"first {_n(n.limit, 'day')}") if few else "days")
        return [f"{what} with the {first}", what] if first else [what]
    return ["How many sessions"]


def _looks_ahead(m: Any) -> bool:
    """Whether a measure reads a later session than the one its conditions are about."""
    if isinstance(m, dict):
        return any(isinstance(m.get(k), int) and m[k] > 0 for k in ("day", "ending_day", "offset")) or any(_looks_ahead(v) for v in m.values())
    return isinstance(m, list) and any(_looks_ahead(v) for v in m)


def _group(g: dict, later: bool) -> str:
    """A group by its own condition and period: "Mondays", "days with a gap up of 0.5% or more", "2016 through 2019". "" when only a count could be said."""
    conds, out = g.get("where") or [], ""
    if conds:
        out = _where(conds, later)[0]
        if out == _where(conds, later)[-1]:
            return ""
        out = re.sub(r"^after (?=a gap|a green|a red)", "with ", out)
        out = out[3:] if out.startswith("on ") else f"days {out}" if not out.startswith("days ") else out
    if g.get("period"):
        try:
            w = _reader()
            out = f"{out} {_said(w.R.period(w.period(g['period'])))}".strip()
        except Exception:  # noqa: BLE001  (an older plan)
            return ""
    return out or "all days"


def _groups(groups: list[dict], later: bool) -> list[str]:
    """", Mondays against Fridays", and then only how many groups there are."""
    if not groups:
        return [""]
    if len(groups) == 1:
        return [f", {_group(groups[0], later) or 'one group'}", ", one group"]
    out = []
    for names in ([_group(g, later) for g in groups], [_label(g.get("label")) for g in groups]):
        if all(names) and len(set(names)) == len(names):
            out.append(", " + (" against ".join(names) if len(names) == 2 else f"{_and(names)} compared"))
    return out + [f", {len(groups)} groups compared"]


def _split(s: Any) -> list[str]:
    s = s if isinstance(s, dict) else {}
    if not s:
        return [""]
    if s.get("type") in ("weekday", "month", "quarter", "year"):
        return [f", by {s['type']}"]
    try:
        w = _reader()
        return [f", by bands of the {_noun(w.split(s).value)}", ", in bands"]
    except Exception:  # noqa: BLE001  (an older plan)
        return [", in bands"]


def _study(p: dict) -> str:
    m, groups = p.get("measure") or {}, [g for g in p.get("groups") or [] if isinstance(g, dict)]
    names, own = [_label(g.get("label")) for g in groups], [g.get("measure") for g in groups]
    later = _looks_ahead([m, *(x for x in own if x)])
    if len(groups) >= 2 and any(own) and names[0]:  # each group counts a thing of its own: the first is what was asked
        other = next((n for n in names[1:] if n and ALWAYS.search(n)), next((n for n in names[1:] if n), ""))
        what, versus = [_cap(names[0]) + (f" against {other[:1].lower() + other[1:]}" if other else "")], [""]
        say = lambda xs: f"{p.get('symbol') or ''}: {xs[0]}" + (f", {xs[1]}" if xs[1] else "") + xs[2] + xs[3]  # noqa: E731
    else:
        what, versus = _measure(own[0] if own and all(own) else m), _groups(groups, later)
        say = lambda xs: f"{p.get('symbol') or ''}: {_joined(_cap(xs[0]), xs[1])}{xs[2]}{xs[3]}"  # noqa: E731
    return _fit([what, _where(p.get("where") or [], later), versus, _split(p.get("split_by"))], (3, 0, 2, 1), say)


# ----------------------------------------------------------------------------- futures
def _distance(d: Any) -> str:
    d = d if isinstance(d, dict) else {}
    for key, unit in (("points", "point"), ("ticks", "tick")):
        if d.get(key):
            return f"{plain(float(d[key]))} {unit}{'' if d[key] == 1 else 's'}"
    if d.get("atr"):
        bars = int(d.get("atr_bars") or 14)
        return f"{plain(float(d['atr']))} {'daily ' if d.get('atr_of') == 'day' else ''}ATR" + (f" of {bars}" if bars != 14 else "")
    return f"{plain(float(d['percent']))}%" if d.get("percent") else ""


def _window(w: Any) -> str:
    """"London", "London until 09:30", "15:00 Tokyo to 16:00"."""
    w = w if isinstance(w, dict) else {}
    a, b = _clock(w.get("start")), _clock(w.get("end"))
    if w.get("session"):
        return SESSION_NAMES.get(w["session"], w["session"]) + (f" from {a}" if a else "") + (f" until {b}" if b else "")
    return f"{a} to {b}" if a and b else ""


def _during(w: Any) -> str:
    text = _window(w)
    return "" if not text else f" in {text}" if (w or {}).get("session") else f" from {text}"


def _futures_entry(e: dict) -> str:
    kind = e.get("type")
    if kind == "at_time":
        return f"at {_clock(e.get('at'))}"
    if kind == "every":
        return f"every {e.get('minutes')} min{_during(e.get('window'))}"
    if kind == "on_move":
        return f"after a move of {_distance(e.get('move'))} within {e.get('within_minutes')} min{_during(e.get('window'))}"
    if kind == "on_break":
        side = {"high": "high", "low": "low"}.get(str(e.get("side")), "range")
        return f"{'once beyond' if _watched_later(e) else 'on a break of'} the {_window(e.get('of'))} {side}{_during(e.get('watch'))}"
    return ""


def _watched_later(e: dict) -> bool:
    """Whether a break is looked for only some time after its range has ended: a price that is beyond the level by then is entered on too, without a break."""
    from strata.futures import render, types
    try:
        return render._later(types.Window.model_validate(e.get("of")), types.Window.model_validate(e.get("watch")))
    except ValueError:
        return False


def _futures_exits(x: dict) -> list[str]:
    targets = [_distance(t.get("distance")) for t in x.get("targets") or []]
    trail, even = x.get("trail") or {}, x.get("break_even") or {}
    ways = [y for y in (" / ".join([f"+{t}" for t in targets if t] + ([f"\u2212{_distance(x['stop'])}"] if x.get("stop") else [])),
                        f"trailing {_distance(trail.get('distance'))}" if trail else "", f"break-even after {_distance(even.get('after'))}" if even else "",
                        f"out after {x['max_minutes']} min" if x.get("max_minutes") else "", f"flat by {_clock(x['flat_at'])}" if x.get("flat_at") else "",
                        "held overnight" if x.get("overnight") else "") if y]
    n = len(ways) + max(0, len(targets) + bool(x.get("stop")) - 1)
    return [", ".join(ways), f"{n} ways out"] if n > 1 else [", ".join(ways)]


def _futures_costs(c: Any) -> list[str]:
    """What it is charged when a plan names it: left out, a futures plan is charged this program's assumption."""
    c = c if isinstance(c, dict) else {}
    fee, ticks, target = c.get("commission_per_side"), c.get("slippage_ticks"), c.get("slippage_ticks_target") or 0
    ticks = 1 if ticks is None else ticks
    if fee == 0 and not ticks and not target:
        return ["no costs"]
    said = ([] if fee is None else [f"commission {money(fee, True) if round(fee, 2) == fee else _dollars(fee)} a side" if fee else "no commission"]) + \
           ([] if ticks == 1 else [f"slippage {_n(ticks, 'tick')}" if ticks else "no slippage"]) + ([f"{_n(target, 'tick')} on targets"] if target else [])
    return [", ".join(said), "custom costs"] if said else [""]


def _moved(m: Any) -> str:
    """"rose 50 points or more" for the size of a window's move."""
    m = m if isinstance(m, dict) else {}
    key = next((k for k in ("points", "percent", "sigma") if m.get(k) is not None), None)
    if key is None:
        return "moved"
    x, up = float(m[key]), m.get("op") == ">="
    size = f"{plain(abs(x))}{'%' if key == 'percent' else ' point' if key == 'points' else ' standard deviation'}{'s' if key != 'percent' and abs(x) != 1 else ''}"
    if x and up == (x > 0):
        return f"{'rose' if up else 'fell'} {size} or more"
    return f"was {'at least' if up else 'at most'} {'up' if x > 0 else 'down'} {size}" if x else f"was {'not down' if up else 'not up'}"


def _futures_measure(m: dict) -> list[str]:
    kind = m.get("type")
    if kind == "first_passage":
        side = {"short": " short", "both": " either way", "random": " random side"}.get(str(m.get("side")), "")
        return [f"+{_distance(m.get('target'))} before \u2212{_distance(m.get('stop'))}{side}, {_futures_entry(m.get('entries') or {})}"]
    if kind == "sessions":
        names = [_window(w) for w in m.get("windows") or []]
        return [" against ".join(names) if len(names) <= 2 else f"{_and(names)} compared", f"{len(names)} parts of the day compared"]
    if kind == "level_break":
        side = {"high": "high", "low": "low"}.get(str(m.get("side")), "range")
        return [f"After a break of the {_window(m.get('of'))} {side}{_during(m.get('watch'))}, continue or reverse", f"After a break of the {_window(m.get('of'))} {side}, continue or reverse"]
    if kind == "opening_range":
        return [f"The first {m.get('minutes', 30)} minutes from {_clock(m.get('start') or {'clock': '09:30'})}"]
    if kind == "session_conditional":
        return [f"{_window(m.get('then'))} after {_window(m.get('given'))} {_moved(m.get('move'))}"]
    if kind == "relationship":
        return [f"How it moves with {m.get('other')}{_during(m.get('window'))}"]
    if kind == "time_profile":
        w = m.get("window") or {"session": "eth"}
        a, b = _clock(w.get("start")), _clock(w.get("end"))
        part = _during(w) if w.get("session") != "eth" else f" from {a} to {b}" if a and b else f" from {a}" if a else f" until {b}" if b else ""  # the whole day needs no word, a part of it does
        return [f"Movement by time of day{part}"]
    if kind == "time_to_move":
        moves = _and([plain(float(x)) for x in m.get("moves") or []], "or")
        way = {"up": " up", "down": " down"}.get(str(m.get("direction")), "")
        return [f"How long a move{way} of {moves} points takes, {_futures_entry(m.get('entries') or {})}"] if moves else ["How long a move takes"]
    if kind == "excursion":
        return [f"How far it goes for and against, {_futures_entry(m.get('entries') or {})}"]
    return ["Futures study"]


_EVENING_OF = {"mon": "Sunday", "tue": "Monday", "wed": "Tuesday", "thu": "Wednesday", "fri": "Thursday"}
_SESSION_START = {"asia": {"clock": "09:00", "zone": "Asia/Tokyo"}, "eth": {"clock": "18:00"}}  # the named sessions that begin in the evening in New York


def _evening(at: Any) -> bool:
    """Whether a clock time falls between 18:00 and midnight in New York, in winter or in summer."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    at = {"clock": at} if isinstance(at, str) else at or {}
    try:
        h, m = (int(x) for x in str(at["clock"]).split(":")[:2])
        zone, here = ZoneInfo(at.get("zone") or "America/New_York"), ZoneInfo("America/New_York")
        return any(datetime(2024, month, 10, h, m, tzinfo=zone).astimezone(here).hour >= 18 for month in (1, 7))
    except Exception:  # noqa: BLE001  (no clock time, or a zone this computer does not know)
        return False


def _trade_days(weekdays: list, rule: dict) -> list[str]:
    """The weekdays of a futures plan. They are trade dates, and a trade date begins at 18:00 New York the evening before: an entry at 18:30 "on
    Mondays" is a Sunday evening, and is called so. `rule`: the plan's entry, or a study's measure."""
    days = [d for d in weekdays or [] if d in DAYS]
    if not days:
        return [""]
    rule = rule.get("entries") or rule
    watch = rule.get("watch") or ({"start": (rule.get("of") or {}).get("end")} if rule.get("of") else None)
    times = [rule["at"]] if rule.get("at") else [rule.get("start") or "09:30"] if rule.get("type") == "opening_range" else []
    spans = [] if times else rule.get("windows") or ([rule["given"], rule["then"]] if rule.get("given") and rule.get("then") else [watch] if rule.get("of") else [rule.get("window") or {"session": "eth"}])
    begins = [(w.get("start") or _SESSION_START.get(str(w.get("session"))), w.get("end")) for w in spans if isinstance(w, dict)]
    own = f"{_and([DAYS[d] + chr(39) + 's' for d in days])} trading day{'s' if len(days) > 1 else ''}"
    abroad = [c for c in (_clock(t) for t in times) if c.endswith((" London", " Tokyo"))]  # written on that city's clock, which can show another day than New York's
    if any(c.endswith(" Tokyo") and c < "08" for c in abroad):  # 05:00 in Tokyo is Tuesday there and still Monday's trading day
        return [f"on {own}"]
    if any(_evening(t) for t in times) or (begins and all(_evening(a) and _evening(b) for a, b in begins)):
        return [f"on {_and([_EVENING_OF[d] for d in days])} evenings{' in New York' if abroad else ''} ({own})", f"on {own}"]
    if any(_evening(a) for a, _ in begins):
        return [f"on {own} (from 18:00 the evening before)", f"on {own}"]
    return ["on " + _and([f"{DAYS[d]}s" for d in days])]


def _futures(p: dict) -> str:
    days = _trade_days(p.get("weekdays") or [], p.get("entry") or p.get("measure") or {})
    say = lambda xs: f"{p.get('symbol') or ''}: " + ", ".join(x for x in xs if x)  # noqa: E731
    if p.get("kind") != "futures_backtest":
        return _fit([_futures_measure(p.get("measure") or {}), days], (0, 1), say)
    side = {"long": "Buy", "short": "Sell short", "random": "Random long or short", "alternate": "Alternate long and short", "follow": "Follow", "fade": "Fade"}.get(str(p.get("direction")), "Trade")
    entry = _futures_entry(p.get("entry") or {})
    if side in ("Follow", "Fade"):
        entry = re.sub(r"^once ", "a move ", re.sub(r"^(after|on) ", "", entry))
    return _fit([[f"{side} {entry}"], _futures_exits(p.get("exits") or {}), days, _futures_costs(p.get("costs"))], (3, 1, 2), say)


def title(plan: Any) -> str:
    """The name of a result, from its plan alone."""
    p = plan if isinstance(plan, dict) else {}
    try:
        kind = str(p.get("kind") or "")
        text = _futures(p) if kind.startswith("futures") else _backtest(p) if kind == "backtest" else _study(p)
    except Exception:  # noqa: BLE001  (a stored plan of another version, or a damaged one)
        entry = p.get("entry")
        conds = p.get("where") or (entry.get("where") if isinstance(entry, dict) else None)
        text = " ".join(x for x in (str(p.get("symbol") or ""), str(p.get("kind") or "result").replace("_", " "), _count(conds) if isinstance(conds, list) else "") if x)
    return _cut(text)


# ----------------------------------------------------------------------------- the conclusion
def _half(p: float) -> str:
    """A share in the words of a person: "about half the time"."""
    for lo, hi, words in ((48, 52, "about half the time"), (31, 35.5, "about a third of the time"), (64.5, 69, "about two thirds of the time"),
                          (23, 27, "about a quarter of the time"), (73, 77, "about three quarters of the time")):
        if lo <= p <= hi:
            return words
    return f"{percent(p)} of the time"


def _often(f: dict, plain_words: str = "") -> str:
    """How often: "about half the time: 497 of 978 days (50.8%)"; where no such words fit, the count and the share alone."""
    words, count = _half(f["percent"]), f"{f['k']:,} of {f['n']:,} days ({percent(f['percent'])})"
    return f"on {count}" if words.endswith("% of the time") else f"{words}: {count}"


def after_costs(costs: float | None) -> str:
    """" after costs", or nothing where none were counted: a profit without costs is not one after them."""
    return "" if costs is not None and abs(costs) < 0.005 else " after costs"


def none_counted(net: float) -> str:
    return f"No commission and no slippage were counted, so a real account would have {'kept less' if net >= 0 else 'lost more'}."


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


def split_by_chance(p: float) -> str:
    """What the days on which two rules part say of either, by how often chance alone parts them at least that unevenly (a sentence, with the space before it)."""
    if p <= 0.05:
        return " Chance alone would rarely split them that unevenly. It is still one past period."
    if p >= 0.5:
        return " A split that even is what chance alone would give, so neither is shown to be better."
    return f" Chance alone splits them at least that unevenly {times_in_100(p)}, so neither is shown to be better."


def gap_by_chance(p: float, gap: str) -> str:
    """The same of a gap between two averages or shares, without its full stop: "often" is said only of what comes up at least every second time."""
    if p < 0.05:
        return f"Chance alone rarely gives {gap}"
    if p >= 0.5:
        return f"Chance alone often gives {gap}"
    return f"Chance alone gives {gap} {times_in_100(p)}, so it could be chance"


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
        lead = f"\u201c{_cap(name)}\u201d was right {_often(a)}."
        if not days:
            second = f"\u201c{_cap(other)}\u201d was right exactly as often."
        else:
            second = (f"\u201c{_cap(other)}\u201d did {'better' if gap < 0 else 'worse'}: {b['k']:,} days ({percent(b['percent'])}), "
                      f"a difference of {_n(abs(days), 'day')} or {abs(gap):.1f} percentage points.")
        two, why = _paired(record.get("_raw"), name, other), None
        if two and two["only_first"] + two["only_second"]:
            n = two["only_first"] + two["only_second"]
            split = f"They disagreed on {_n(n, 'day')}: the first was right on {two['only_first']:,}, the second on {two['only_second']:,}."
            why = split + split_by_chance(two["p_value"])
        return {"lead": lead, "second": second, "why": why, "asked": name, "benchmark": other, "gap_points": round(gap, 2), "paired": two}
    f = m.get("figure") or {}
    if f.get("type") == "frequency" and f.get("n") and not m.get("groups"):
        lead = f"It happened {_often(f)}."
        b, second, why = f.get("against_other_sessions") or {}, None, None
        if b.get("other_n") and b.get("other_percent") is not None and b["other_n"] >= 20:
            gap = f["percent"] - b["other_percent"]
            second = (f"On all the other days it happened {percent(b['other_percent'])} of the time ({b['other_k']:,} of {b['other_n']:,}), "
                      f"a difference of {abs(gap):.1f} percentage points.")
            if isinstance(b.get("p_value"), (int, float)):
                # the chance itself, not only "often" or "rarely": it is what the sentence can be challenged with
                why = f"If the condition made no difference, a gap this large would still turn up {times_in_100(b['p_value'])}" + (
                    ", so it is not shown to matter." if b["p_value"] > 0.05 else ". It is still one test of one past period.")
        return {"lead": lead, "second": second, "why": why, "asked": None, "benchmark": "the other days" if second else None,
                "gap_points": None}
    return None


def unpaid(entries: Any) -> int:
    """How many entries the plan asked for that the account could not pay for."""
    skipped = entries.get("skipped") if isinstance(entries, dict) else None
    return sum(int(s.get("count") or 0) for s in skipped or [] if isinstance(s, dict) and "buying power" in str(s.get("reason")))


def ran_short(entries: Any, account: Any) -> str | None:
    """Said beside a total that stops short: it is that of the trades the account could still pay for, not of the rule."""
    n = unpaid(entries)
    if not n:
        return None
    start, end = (account.get(k) for k in ("start", "end")) if isinstance(account, dict) else (None, None)
    if isinstance(start, (int, float)) and isinstance(end, (int, float)) and end < start / 10:
        return f"That used up the account: {money(end)} of {money(start)} was left, and {_n(n, 'entry', 'entries')} could not be paid for."
    return f"{_n(n, 'entry', 'entries')} {'was' if n == 1 else 'were'} skipped because the account could not pay for {'it' if n == 1 else 'them'}."


def _backtest_conclusion(record: dict) -> dict | None:
    bt = record.get("backtest") if isinstance(record.get("backtest"), dict) else record
    f = bt.get("figures") or {}
    n, net = f.get("trades"), f.get("net_pnl")
    if not n or net is None:
        return None
    costs = f.get("total_costs")
    gross = net + costs if costs is not None else None
    say = alike(net, gross, costs)
    did = "broke even" if abs(net) < 0.005 else f"{'made' if net > 0 else 'lost'} {say(abs(net))}"
    lead = f"{f'{MODELED}: it' if modeled(bt) else 'It'} {did}{after_costs(costs)} on {_n(int(n), 'trade')}."
    second = None if after_costs(costs) else none_counted(net)
    if gross is not None and costs:
        if net < 0 <= gross:
            second = f"Before costs it was ahead by {say(gross)}: {say(costs)} of commissions and slippage took more than all of it."
        elif net < 0:
            second = f"It was already losing {say(abs(gross))} before any cost; costs added {say(costs)}."
        else:
            second = f"Before costs it made {say(gross)}; costs took {say(costs)}."
    second = " ".join(x for x in (ran_short(bt.get("entries"), bt.get("account")), second) if x) or None
    sample = (bt.get("insight") or {}).get("sample") or {}   # what the folds say of the same trades: the line above agrees with them
    iv = (sample["interval_95"] if "interval_95" in sample else f.get("average_pnl_interval_95")) or []
    why = sample.get("luck") or (few_trades(int(n)) if n < SMALL_SAMPLE else None)
    if not why and len(iv) == 2 and None not in iv:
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
