"""The settings of a practice set: completed, checked, and said in money.

At most one problem a field, in words the page prints. What a clock time can and cannot do is judged on three fixed dates (one in winter, one in
summer, one in the weeks in which New York and London are an hour nearer to each other), never on the stored dates: no refusal here depends on them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Callable
from zoneinfo import ZoneInfo

from strata.futures import sessions
from strata.futures import types as T
from strata.practice.words import many, money, plain

FIELDS = ("symbol", "bar_minutes", "session", "at", "warmup_minutes", "contracts", "stop_points", "target_points", "flat_at", "commission_per_side", "slippage_ticks")
SIZES = (1, 5)  # bar sizes that make a chart to practise on, and on whose grid the usual decision times lie
SHORTEST, LONGEST = 10, 600  # minutes of warm-up
MOST_POINTS, MOST_COMMISSION, MOST_TICKS, MOST_CONTRACTS = 10_000, 100, 50, 100
PROBES = (date(2026, 1, 14), date(2026, 7, 15), date(2026, 10, 28))


class NoPrices(Exception):
    """Nothing can be practised with this symbol or bar size, in words that never name a stored contract. `field`: the setting to change."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


@dataclass(frozen=True)
class Session:
    id: str
    name: str
    city: str
    zone: str
    at: str       # the usual decision time, warm-up and flat time, in its own zone
    warmup: int
    flat_at: str
    opens: str    # its usual hours, as strata.futures names them
    closes: str

    @property
    def zone_name(self) -> str:
        return f"{self.city} time"


def _session(id_: str, name: str, city: str, hours: str, at: str, warmup: int, flat_at: str) -> Session:
    opens, zone, closes, _, _ = T.SESSION_DEFS[hours]
    return Session(id_, name, city, zone, at, warmup, flat_at, opens, closes)


SESSIONS = {s.id: s for s in (_session("new_york", "New York", "New York", "rth", "09:35", 90, "16:00"), _session("london", "London", "London", "london", "08:15", 60, "13:00"),
                              _session("asia", "Asia", "Tokyo", "asia", "09:15", 60, "15:00"))}


def moments(s: dict, d: date) -> tuple[datetime, datetime]:
    """The decision and the flat time of these settings on trade date d, in UTC."""
    zone = SESSIONS[s["session"]].zone
    return sessions.resolve(T.Moment(clock=s["at"], zone=zone), d), sessions.resolve(T.Moment(clock=s["flat_at"], zone=zone), d)


def number(v: Any) -> bool:
    """An ordinary number: no text, no yes or no, not infinite, and not one of hundreds of digits."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e12


def clock(t: datetime, zone: str) -> str:
    return t.astimezone(ZoneInfo(zone)).strftime("%H:%M")


def read(raw: Any, find: Callable) -> tuple[dict, list[dict], Any, int | None]:
    """(the settings complete, the problems, the prices they read, the longest warm-up possible). `find(symbol, bar_minutes)` gives the prices or
    raises NoPrices. A setting that is refused is given back as it was written, so that the page keeps what was typed."""
    bad: dict[str, str] = {}
    given = raw if isinstance(raw, dict) else {}
    if raw is not None and not isinstance(raw, dict):
        bad["settings"] = "The settings could not be read."
    for k in given:
        if k not in FIELDS:
            bad[str(k)[:40]] = "This is not a setting of a practice set."

    def whole(field: str, default: int, lo: int, hi: int, words: str) -> Any:
        v = given.get(field)
        if v is None:
            return default
        if not number(v) or v != int(v) or not lo <= v <= hi:
            bad[field] = words
            return v if isinstance(v, (int, float, str)) else None
        return int(v)

    s: dict[str, Any] = {}
    symbol = given.get("symbol")
    symbol = "NQ" if symbol is None else symbol.strip().upper() if isinstance(symbol, str) else ""
    s["symbol"] = symbol
    if not re.fullmatch(r"[A-Z0-9]{1,8}", symbol):
        bad["symbol"] = "Write a futures symbol, for example NQ."
    s["bar_minutes"] = given.get("bar_minutes")
    if s["bar_minutes"] is not None and s["bar_minutes"] not in SIZES or isinstance(s["bar_minutes"], bool):
        bad["bar_minutes"] = "Choose bars of 1 or 5 minutes."
        s["bar_minutes"] = s["bar_minutes"] if isinstance(s["bar_minutes"], (int, float, str)) else None
    prices = None
    if not {"symbol", "bar_minutes"} & set(bad):
        why = None
        for size in SIZES if s["bar_minutes"] is None else (int(s["bar_minutes"]),):
            try:
                prices = find(symbol, size)
                s["bar_minutes"] = size
                break
            except NoPrices as e:
                why = why or e
        if prices is None:
            bad[why.field] = str(why)
    s["bar_minutes"] = SIZES[0] if s["bar_minutes"] is None else s["bar_minutes"]

    name = given.get("session")
    place = SESSIONS.get("new_york" if name is None else name if isinstance(name, str) else "")
    if place is None:
        bad["session"] = "Choose New York, London or Asia."
    s["session"] = place.id if place else name if isinstance(name, str) else None
    usual = place or SESSIONS["new_york"]
    s["at"] = _time(given.get("at"), usual.at, "at", bad)
    s["warmup_minutes"] = whole("warmup_minutes", usual.warmup, SHORTEST, LONGEST, f"Write a warm-up from {SHORTEST} to {LONGEST} minutes.")
    s["contracts"] = whole("contracts", 1, 1, MOST_CONTRACTS, f"Write a whole number of contracts from 1 to {MOST_CONTRACTS}.")
    s["stop_points"] = _points(given.get("stop_points"), 20, "stop", prices, bad)
    s["target_points"] = _points(given.get("target_points"), 40, "target", prices, bad)
    s["flat_at"] = _time(given.get("flat_at"), usual.flat_at, "flat_at", bad)
    fee = given.get("commission_per_side")
    if fee is None:
        fee = prices.commission if prices else None
    elif not number(fee) or not 0 <= fee <= MOST_COMMISSION:
        bad["commission_per_side"] = "Costs cannot be below zero." if isinstance(fee, (int, float)) and fee < 0 else \
            f"Write dollars for one contract and one side, from 0 to {MOST_COMMISSION}."
        fee = fee if isinstance(fee, (int, float, str)) else None
    s["commission_per_side"] = fee
    ticks = given.get("slippage_ticks")
    s["slippage_ticks"] = whole("slippage_ticks", T.Costs().slippage_ticks, 0, MOST_TICKS,
                                "Costs cannot be below zero." if isinstance(ticks, (int, float)) and ticks < 0 else f"Write a whole number of ticks from 0 to {MOST_TICKS}.")
    longest = _clock_check(s, bad) if place and not {"at", "bar_minutes"} & set(bad) else None
    order = {f: k for k, f in enumerate(FIELDS)}
    return s, [{"field": f, "message": bad[f]} for f in sorted(bad, key=lambda f: order.get(f, -1))], prices, longest


def _time(v: Any, default: str, field: str, bad: dict) -> Any:
    if v is None:
        return default
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", v) if isinstance(v, str) else None
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        bad[field] = f"Write a time from 00:00 to 23:59, for example {default}."
        return v if isinstance(v, (int, float, str)) else None
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def _points(v: Any, default: float, what: str, prices, bad: dict) -> Any:
    field = f"{what}_points"
    v = default if v is None else v
    if not number(v):
        bad[field] = f"Write the {what} in points, for example {default}."
        return v if isinstance(v, str) else None
    if v <= 0:
        bad[field] = f"The {what} must be above zero."
    elif v > MOST_POINTS:
        bad[field] = f"Write a {what} of at most {MOST_POINTS:,} points."
    elif prices is not None:
        tick, step = Decimal(repr(prices.tick)), Decimal(repr(float(v))) / Decimal(repr(prices.tick))
        if step != step.to_integral_value():
            below = int(step) * tick
            near = f"{plain(below)} or {plain(below + tick)}" if below else plain(tick)
            bad[field] = f"{prices.symbol} moves in steps of {plain(tick)} points. Write {near}."
    return v


def _clock_check(s: dict, bad: dict) -> int | None:
    """What these clock times cannot do, and the longest warm-up that fits before the decision on every kind of date the time can be used on."""
    place, bar = SESSIONS[s["session"]], timedelta(minutes=s["bar_minutes"])
    if bar > timedelta(minutes=1):
        for field in ("at", "flat_at"):
            if field not in bad and not sessions.on_grid(T.Moment(clock=s[field], zone=place.zone), int(bar.total_seconds())):
                bad[field] = f"With {s['bar_minutes']}-minute bars write a time on a full {s['bar_minutes']} minutes."
        if "warmup_minutes" not in bad and s["warmup_minutes"] % s["bar_minutes"]:
            bad["warmup_minutes"] = f"With {s['bar_minutes']}-minute bars write a multiple of {s['bar_minutes']}."
        if "at" in bad:
            return None
    flat_ok = "flat_at" not in bad
    days = []
    for d in PROBES:
        at, flat = moments(s if flat_ok else {**s, "flat_at": s["at"]}, d)
        days.append((at, flat, *sessions.session_span(d)))
    usable = [x for x in days if x[0] - x[2] >= timedelta(minutes=SHORTEST) and x[0] + bar <= x[3]]
    ny = "" if place.zone == T.NY else f" ({clock(days[0][0], T.NY)} in New York)"
    if not usable:
        if days[0][0] + bar > days[0][3]:
            bad["at"] = f"Nothing trades at {s['at']} in {place.city}{ny}: the market rests from 17:00 to 18:00 New York time."
        else:
            bad["at"] = f"At {s['at']} in {place.city}{ny} the trading day has only begun. It begins at 18:00 New York time: choose a time at least {SHORTEST} minutes later."
        return None
    if flat_ok and not any(at + bar <= flat <= close for at, flat, _, close in usable):
        at, flat, _, close = usable[0]
        if flat > close:
            bad["flat_at"] = f"The market rests from 17:00 to 18:00 New York time. Write {clock(close, place.zone)} in {place.city} or earlier."
        else:
            bad["flat_at"] = f"The flat time must come after the decision and before the trading day ends, at {clock(close, place.zone)} in {place.city}."
    longest = min(int((at - opens).total_seconds()) // 60 for at, _, opens, _ in usable)
    longest = min(LONGEST, longest - longest % s["bar_minutes"])
    if "warmup_minutes" not in bad and s["warmup_minutes"] > longest:
        bad["warmup_minutes"] = f"The trading day begins at 18:00 New York time the evening before, so the longest warm-up before {s['at']} in {place.city} is {longest} minutes."
    return longest


def in_money(s: dict, prices) -> dict:
    """What one trade of a set can lose and make. The stop is measured from the fill, so the loss at the stop adds the slippage of the stop's own fill and both
    commissions; a target is filled at its price."""
    q, ticks = s["contracts"], s["slippage_ticks"]
    risk, target = s["stop_points"] * prices.point_value * q, s["target_points"] * prices.point_value * q
    fees, slip = 2 * s["commission_per_side"] * q, ticks * prices.tick * prices.point_value * q
    lose, make = risk + fees + slip, target - fees
    words = f"If the stop is hit you lose {money(lose)}" + (f": {money(risk)} to the stop and {money(fees + slip)} in costs." if fees + slip else ".")
    if make > 0:
        words += f" If the target is hit you make {money(make)}" + (f" after {money(fees)} in commission." if fees else ".")
    else:
        words += f" The target does not cover the commission: if it is hit you still come out at {money(make)}."
    words += " You are filled at the next open" + (f", {many(ticks, 'tick')} worse." if ticks else ".")
    return {"risk": round(risk, 2), "target": round(target, 2), "costs": round(fees + slip, 2), "risk_with_costs": round(lose, 2), "target_after_costs": round(make, 2), "words": words}


def title(s: dict, count: int, order: str) -> str:
    return f"{s['symbol']}, {SESSIONS[s['session']].name} {s['at']}, {many(count, 'day')} {'in a row' if order == 'in_a_row' else 'in random order'}"

