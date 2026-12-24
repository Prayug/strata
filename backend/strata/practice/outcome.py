"""What long and short would have made on one date: the futures engine's own answer (every trade calculated twice there, and compared), put in minutes from the
decision and in dollars that add up: before costs - commission - slippage = net.

One policy for every figure of a set: when a stop and a target lie inside one bar and no finer bar says which came first, the stop is taken. The other order is kept
beside it, and the round says so.
"""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime

from strata.futures import engine
from strata.futures import plan as FP
from strata.futures import types as T
from strata.practice import bars
from strata.practice.settings import SESSIONS, clock, moments

EXITS = {"stop": "Stop", "target": "Target", "flat_time": "Flat time", "bars_end": "The stored prices end", "both": "Stop and target in one bar"}
NO_RESULT = {
    "no_prices": "The prices of this day are no longer stored, so it has no result.",
    "no_bar_at_the_time": "No price follows the decision within five minutes, so there was no trade and there is no result.",
    "not_calculated": bars.WHY["not_calculated"],
}


def engine_plan(s: dict, series: dict, d: date | None = None) -> dict:
    """The set's settings as a plan of the futures engine, long; for one date, or for the whole history."""
    zone = SESSIONS[s["session"]].zone
    return {"kind": "futures_backtest", "symbol": s["symbol"], "series": series, "bar_minutes": s["bar_minutes"], "period": {"start": str(d), "end": str(d)} if d else {},
            "entry": {"type": "at_time", "at": {"clock": s["at"], "zone": zone}}, "direction": "long",
            "exits": {"stop": s["stop_points"], "targets": [{"distance": s["target_points"]}], "flat_at": {"clock": s["flat_at"], "zone": zone}},
            "size": {"contracts": s["contracts"]}, "costs": {"commission_per_side": s["commission_per_side"], "slippage_ticks": s["slippage_ticks"]}}


def calculate(meta: dict, d: date, day: bars.Day | None) -> dict:
    """Both sides of the date, or why it has none. `day`: its bars as stored now."""
    s, prices = meta["settings"], meta["prices"]
    if day is None:
        return {"result": False, "why": "no_prices"}
    node = FP.parse(engine_plan(s, json.loads(prices["series"]), d), bars.state()[0])
    # the size and the tick are the set's own, as they were when its money was shown: the instrument file can be edited later
    spec = replace(day.spec, multiplier=prices["point_value"], tick_size=prices["tick"])
    at, flat = moments(s, d)
    out: dict = {"result": True, "contract": None}
    for side in ("long", "short"):
        got = engine.run(day.frame, day.info, spec, node.model_copy(update={"direction": side}), day.finer)
        if got["status"] != "confirmed":
            return {"result": False, "why": "not_calculated"}
        strict, other = got["conservative"]["trades"], got["optimistic"]["trades"]
        if len(strict) != 1:
            return {"result": False, "why": "no_bar_at_the_time"}
        out["contract"] = strict[0]["contract"]
        out[side] = _side(strict[0], s, at, flat)
        out[side]["other_order"] = _side(other[0], s, at, flat) if strict[0]["ambiguous"] else None
    return out


def _side(t: dict, s: dict, at: datetime, flat: datetime) -> dict:
    zone = SESSIONS[s["session"]].zone

    def when(iso: str) -> datetime:
        return datetime.fromisoformat(iso.replace("Z", "+00:00"))

    def minute(iso: str) -> int:
        return int((when(iso) - at).total_seconds() // 60)

    def moment(iso: str) -> dict:
        return {"minute": minute(iso), "time": iso, "clock": clock(when(iso), zone)}
    leaves = moment(t["exit_time"])
    reason = t["exit_reason"]
    if reason not in ("stop", "target"):  # closed by the clock: at the flat time, or with the last bar when the prices stop well before it
        early = int((flat - at).total_seconds() // 60) - leaves["minute"]
        reason = "flat_time" if early <= max(bars.EDGE, s["bar_minutes"]) else "bars_end"
    return {"side": t["side"], "entry": {**moment(t["entry_time"]), "price": float(t["entry_price"])}, "stop": float(t["stop_price"]), "target": float(t["target_prices"][0]),
            "exit": {**leaves, "price": float(t["exit_price"]), "reason": reason, "words": EXITS[reason]},
            "decisive": {"minute": leaves["minute"] - s["bar_minutes"], "what": "both" if t["ambiguous"] else reason},
            "points": round(float(t["points"]), 6), "gross": _cents(t["gross"] + t["slippage"]), "commission": _cents(t["commission"]), "slippage": _cents(t["slippage"]),
            "net": _cents(t["pnl"]), "ambiguous": bool(t["ambiguous"]), "other_order": None,
            "marks": [[minute(m["time"]), _cents(m["low"]), _cents(m["high"]), _cents(m["close"])] for m in t["marks"]]}


def _cents(v: float) -> float:
    return round(float(v), 2) + 0.0  # never -0.0
