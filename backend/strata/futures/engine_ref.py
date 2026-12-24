"""The futures execution engine, recalculated by plain loops (design section 5): the independent check of engine.py.

Written to the conventions of the design in words, not from engine.py: one pass over the rows (`frame.iter_rows(named=True)`), every
open trade advanced bar by bar, clock times worked out here with zoneinfo. It imports nothing from engine.py or sessions.py. It is slow
on purpose: every step is a statement a reader can check against the conventions.
"""
from __future__ import annotations

import hashlib
import math
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from strata.futures import types as T

UTC = timezone.utc
NYZ = ZoneInfo("America/New_York")
TIME_EXIT_ORDER = ("max_minutes", "flat_at", "session_end", "roll", "end_of_data")  # the reason named when several fall on one close


def _tick(price: float, tick: float) -> float:
    q = (Decimal(repr(price)) / Decimal(repr(tick))).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return float(q * Decimal(repr(tick)))


def _iso(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime(T.ISO_FORMAT)


def _moment_on(clock: str, zone: str, d: date) -> datetime:
    """The UTC instant of `clock` in `zone` inside [18:00 New York on the day before d, 18:00 New York on d)."""
    lo = datetime.combine(d - timedelta(days=1), time(18, 0), NYZ).astimezone(UTC)
    hi = datetime.combine(d, time(18, 0), NYZ).astimezone(UTC)
    hh, mm = (int(x) for x in clock.split(":"))
    for k in (-1, 0, 1):
        cand = datetime.combine(d + timedelta(days=k), time(hh, mm), ZoneInfo(zone)).astimezone(UTC)
        if lo <= cand < hi:
            return cand
    raise ValueError(f"{clock} {zone} does not fall inside trade date {d}")


def _closing_before(m: datetime) -> datetime:
    """`m` when the market is open at it, else the 17:00 New York time at which it last closed before m (rule 9: a holding time that ends while
    nothing trades ended with the last session). Walks back day by day: a session runs from 18:00 to 17:00 New York time, Sunday to Friday."""
    here = m.astimezone(NYZ)
    is_open = (here.weekday() in (0, 1, 2, 3) and here.time() < time(17, 0)) or (here.weekday() in (6, 0, 1, 2, 3) and here.time() >= time(18, 0)) \
        or (here.weekday() == 4 and here.time() < time(17, 0))
    if is_open:
        return m
    day = here.date()
    while day.weekday() > 4 or datetime.combine(day, time(17, 0), NYZ) > here:
        day -= timedelta(days=1)
    return datetime.combine(day, time(17, 0), NYZ).astimezone(UTC)


def _window_on(window: T.Window, d: date) -> tuple[datetime, datetime] | None:
    if window.session:
        s_clock, s_zone, e_clock, e_zone, _ = T.SESSION_DEFS[window.session]
    else:
        s_clock = s_zone = e_clock = e_zone = None
    if window.start is not None:
        s_clock, s_zone = window.start.clock, window.start.zone
    if window.end is not None:
        e_clock, e_zone = window.end.clock, window.end.zone
    a, b = _moment_on(s_clock, s_zone, d), _moment_on(e_clock, e_zone, d)
    return (a, b) if b > a else None


# ----------------------------------------------------------------------------- what this build executes
def features_of(plan: T.FuturesBacktest) -> set[str]:
    e, f = plan.exits, set()
    if e.stop is not None:
        f.add("stop")
    if e.targets:
        f.add("targets")
        if len(e.targets) > 1 or any(t.fraction < 1 for t in e.targets):
            f.add("partial_exits")
    for name in ("trail", "break_even", "max_minutes", "flat_at"):
        if getattr(e, name) is not None:
            f.add(name)
    if e.overnight:
        f.add("overnight")
    if plan.size.risk_dollars is not None or plan.size.risk_percent is not None:
        f.add("risk_sizing")
    a = plan.account
    if a.daily_loss_limit is not None:
        f.add("daily_loss_limit")
    if a.max_contracts is not None:
        f.add("max_contracts")
    if a.max_open_trades > 1:
        f.add("max_open_trades")
    if a.max_trades_per_day is not None:
        f.add("max_trades_per_day")
    if plan.entry.type in ("on_move", "on_break"):
        f.add(plan.entry.type)
    f.add("roll_reopen" if plan.roll == "reopen" else "roll_flat")
    if plan.adds:
        f.add("adds")
    if plan.finer_bars:
        f.add("finer_bars")
    return f


SUPPORTED: frozenset[str] = frozenset({"stop", "targets", "partial_exits", "trail", "break_even", "max_minutes", "flat_at", "overnight", "risk_sizing",
                                       "daily_loss_limit", "max_contracts", "max_open_trades", "max_trades_per_day", "roll_flat", "finer_bars",
                                       "on_move", "on_break", "adds", "roll_reopen"})
_NOT_BUILT = {
}


def refusals(plan: T.FuturesBacktest, info: T.SeriesInfo, spec) -> list[dict]:
    out: list[dict] = []
    for feat in sorted(features_of(plan) - SUPPORTED):
        out.append({"path": feat, "message": _NOT_BUILT.get(feat, f"{feat} is not built in this engine yet")})
    if info.bar_seconds >= 86400:
        out.append({"path": "bar_minutes", "message": "the engine works inside a trade date and needs intraday bars; daily bars cannot place an entry, a stop or a time exit in time"})
    if plan.direction in ("follow", "fade") and plan.entry.type not in ("on_move", "on_break"):
        out.append({"path": "direction", "message": f'direction "{plan.direction}" means with or against a move or a break: it needs an on_move or on_break entry'})
    if plan.entry.type == "on_move" and (plan.entry.move.points is None and plan.entry.move.ticks is None):
        out.append({"path": "entry.move", "message": "a move that triggers an entry is given in points or ticks in this engine (percent and atr are not built for it)"})
    if plan.entry.type == "on_move" and (plan.entry.within_minutes * 60) % info.bar_seconds:
        out.append({"path": "entry.within_minutes", "message": f"within {plan.entry.within_minutes} minutes is not a whole number of {info.bar_seconds // 60}-minute bars"})
    if plan.size.risk_dollars is not None or plan.size.risk_percent is not None:
        if plan.exits.stop is None:
            out.append({"path": "size", "message": "sizing by risk needs a stop: without one the loss of a contract has no limit"})
    if plan.roll == "reopen" and info.kind == "provider_continuous" and info.rolls != "declared":
        out.append({"path": "roll", "message": 'roll "reopen" needs rolls that are known or declared: on a provider\'s series whose rolls were found by '
                                               'their size (or not found) a reopened position could straddle two contracts; use "flat"'})
    if plan.adds and plan.account.max_contracts is not None:
        out.append({"path": "adds", "message": "scaling in together with account.max_contracts is not built in this engine yet: use one or the other"})
    if sum(t.fraction for t in plan.exits.targets) > 1 + 1e-9:
        out.append({"path": "exits.targets", "message": "the targets' fractions add up to more than 1"})
    if plan.entry.type == "every" and (plan.entry.minutes * 60) % info.bar_seconds:
        out.append({"path": "entry.minutes", "message": f"every {plan.entry.minutes} minutes is not a whole number of {info.bar_seconds // 60}-minute bars"})
    return out


# ----------------------------------------------------------------------------- the simulation
def _points(dist: T.Distance, rows: list[dict], i: int, spec) -> float | None:
    """Rule 3: a distance in points, fixed at the entry, rounded to the tick, at least one tick. None: not enough history."""
    tick = spec.tick_size
    if dist.points is not None:
        raw = dist.points
    elif dist.ticks is not None:
        raw = dist.ticks * tick
    elif dist.percent is not None:
        raw = rows[i]["open"] * dist.percent / 100.0
    else:
        seg = rows[i]["segment"]
        if dist.atr_of == "bar":
            if i - dist.atr_bars < 0:
                return None
            trs = []
            for j in range(i - dist.atr_bars, i):
                r = rows[j]
                if r["segment"] != seg:
                    return None
                tr = r["high"] - r["low"]
                if j > 0 and rows[j - 1]["segment"] == r["segment"]:
                    pc = rows[j - 1]["close"]
                    tr = max(tr, abs(r["high"] - pc), abs(r["low"] - pc))
                trs.append(tr)
            raw = dist.atr * (sum(trs) / len(trs))
        else:
            days: list[dict] = []  # trade dates before the entry's, in order, within its segment
            for j in range(0, i):
                r = rows[j]
                if r["trade_date"] == rows[i]["trade_date"]:
                    break
                if days and days[-1]["d"] == r["trade_date"] and days[-1]["seg"] == r["segment"]:
                    dd = days[-1]
                    dd["h"], dd["l"], dd["c"] = max(dd["h"], r["high"]), min(dd["l"], r["low"]), r["close"]
                else:
                    days.append({"d": r["trade_date"], "seg": r["segment"], "h": r["high"], "l": r["low"], "c": r["close"]})
            use = days[-dist.atr_bars:]
            if len(use) < dist.atr_bars or any(x["seg"] != seg for x in use):
                return None
            trs = []
            for k, x in enumerate(use):
                tr = x["h"] - x["l"]
                idx = len(days) - len(use) + k
                if idx > 0 and days[idx - 1]["seg"] == x["seg"]:
                    pc = days[idx - 1]["c"]
                    tr = max(tr, abs(x["h"] - pc), abs(x["l"] - pc))
                trs.append(tr)
            raw = dist.atr * (sum(trs) / len(trs))
    return max(tick, _tick(raw, tick))


class _Pos:
    pass


def simulate(frame, info, spec, plan, convention: str = "conservative", finer=None, only: set[str] | None = None) -> T.EngineResult:
    """`only`: the times of the bars at which an entry may be made; an entry due at another bar is as if it had not been due."""
    if convention not in ("conservative", "optimistic"):
        raise ValueError("convention is conservative or optimistic")
    probs = refusals(plan, info, spec)
    if probs:
        raise ValueError("; ".join(p["message"] for p in probs))
    rows = list(frame.iter_rows(named=True))
    n = len(rows)
    bar = timedelta(seconds=info.bar_seconds)
    tick, mult = spec.tick_size, spec.multiplier
    tv = mult * tick
    comm = plan.costs.commission_per_side if plan.costs.commission_per_side is not None else spec.commission_per_side
    slip, slip_t = plan.costs.slippage_ticks, plan.costs.slippage_ticks_target
    ex, acct = plan.exits, plan.account
    grace = max(timedelta(minutes=T.ENTRY_GRACE_MINUTES), bar)
    five = timedelta(minutes=T.ENTRY_GRACE_MINUTES)  # an entry is made in the bar of its moment or not at all: none that begins five minutes later or more
    weekdays = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4}
    want_days = {weekdays[w] for w in plan.weekdays}

    has_fine = finer is not None and plan.finer_bars and finer[0].height > 0
    fine_step = timedelta(seconds=finer[1].bar_seconds) if has_fine else bar
    fine_of: dict[date, dict[datetime, dict]] = {}  # the finer bars of a trade date by the moment each begins, read once a bar of it needs them

    # Where each trade date's bars are, and which bar ends a trade date / a segment.
    first_of: dict[date, int] = {}
    last_of: dict[date, int] = {}
    for i, r in enumerate(rows):
        first_of.setdefault(r["trade_date"], i)
        last_of[r["trade_date"]] = i

    # Entries due: bar index -> [(the moment the entry was due, the side of the move or break)], and the skipped no_bar.
    due: dict[int, list[tuple[datetime, int]]] = {}
    skipped: list[dict] = []
    edge = max(timedelta(minutes=T.WINDOW_EDGE_MINUTES), bar)

    def in_window(i: int, w) -> bool:
        return rows[i]["ts"] >= w[0] and rows[i]["ts"] + bar <= w[1]

    def in_time(i: int, m: datetime) -> bool:
        """Whether bar i had a price within five minutes of the moment m. One made here from smaller bars can start on the hour and hold nothing
        before twenty to: its row says when its first price came."""
        began = rows[i].get("opens")
        return rows[i]["ts"] - m < five and (began is None or began - m < five)

    def signal_fill(k: int, d: date, side_hint: int) -> None:
        """A signal seen at the close of bar k: filled at the next bar's open, same trade date and segment, else segment_end. That bar must
        begin within the same five minutes a timed entry waits, else no_bar: later is another price."""
        m = rows[k]["ts"] + bar
        follows = rows[k + 1] if k + 1 < n and rows[k + 1]["trade_date"] == d and rows[k + 1]["segment"] == rows[k]["segment"] else None
        if follows is None:
            skipped.append({"time": _iso(m), "trade_date": d.isoformat(), "reason": "segment_end", "detail": "no next bar on the same trade date and contract"})
        elif in_time(k + 1, m):
            due.setdefault(k + 1, []).append((m, side_hint))
        else:
            skipped.append({"time": _iso(m), "trade_date": d.isoformat(), "reason": "no_bar", "detail": "the next bar comes too late after the signal"})

    def backwards(d: date, *windows: T.Window) -> bool:
        """A window whose end does not come after its start on this date is an entry that was due and could not be: incomplete_window."""
        for w in windows:
            if _window_on(w, d) is None:
                clock, zone = (w.start.clock, w.start.zone) if w.start is not None else T.SESSION_DEFS[w.session][:2]
                skipped.append({"time": _iso(_moment_on(clock, zone, d)), "trade_date": d.isoformat(), "reason": "incomplete_window",
                                "detail": "the window ends before it starts on this date"})
                return True
        return False

    for d, i0 in first_of.items():
        if want_days and d.weekday() not in want_days:
            continue
        i1 = last_of[d]
        et = plan.entry.type
        if et == "on_break":
            if backwards(d, plan.entry.of, plan.entry.watch):
                continue
            w_of = _window_on(plan.entry.of, d)
            w_watch = _window_on(plan.entry.watch, d)
            inside = [i for i in range(i0, i1 + 1) if in_window(i, w_of)]
            expected = (w_of[1] - w_of[0]) / bar
            complete = (bool(inside) and rows[inside[0]]["ts"] - w_of[0] <= edge and w_of[1] - (rows[inside[-1]]["ts"] + bar) <= edge
                        and len(inside) >= T.WINDOW_MIN_COVERAGE * expected and len({rows[i]["segment"] for i in inside}) == 1
                        # a bar that runs across either end of the window is not in it: what is left is then a shorter window than the one asked
                        and (rows[inside[0]]["ts"] - w_of[0]) % bar < five and (w_of[1] - rows[inside[-1]]["ts"]) % bar < five)
            if not complete:
                skipped.append({"time": _iso(w_of[1]), "trade_date": d.isoformat(), "reason": "incomplete_window",
                                "detail": "the window whose high and low are watched is missing, incomplete or spans a roll"})
                continue
            hi_lvl = max(rows[i]["high"] for i in inside)
            lo_lvl = min(rows[i]["low"] for i in inside)
            seg = rows[inside[0]]["segment"]
            sides = {"high": [1], "low": [-1], "either": [1, -1]}[plan.entry.side]
            found = {}
            for i in range(i0, i1 + 1):
                if not in_window(i, w_watch) or rows[i]["ts"] < w_of[1] or rows[i]["segment"] != seg:
                    continue
                for sd in sides:
                    if sd not in found and ((sd > 0 and rows[i]["high"] > hi_lvl) or (sd < 0 and rows[i]["low"] < lo_lvl)):
                        found[sd] = i
            for k, sd in sorted((k, -sd) for sd, k in found.items()):
                signal_fill(k, d, -sd)
            continue
        if et == "on_move":
            if backwards(d, plan.entry.window):
                continue
            w = _window_on(plan.entry.window, d)
            mv = plan.entry.move.points if plan.entry.move.points is not None else plan.entry.move.ticks * tick
            back = timedelta(minutes=plan.entry.within_minutes)
            armed = True
            at = {rows[j]["ts"]: j for j in range(i0, i1 + 1)}  # the bars of this trade date by their start
            for k in range(i0, i1 + 1):
                if not in_window(k, w):
                    continue
                prev = at.get(rows[k]["ts"] - back)
                cond = (prev is not None and in_window(prev, w) and rows[prev]["segment"] == rows[k]["segment"]
                        and abs(rows[k]["close"] - rows[prev]["close"]) >= mv - 1e-9)
                if cond and armed:
                    signal_fill(k, d, 1 if rows[k]["close"] > rows[prev]["close"] else -1)
                    armed = False  # the next signal needs a bar where the condition was false
                elif not cond:
                    armed = True
            continue
        if et == "at_time":
            moments, wend = [_moment_on(plan.entry.at.clock, plan.entry.at.zone, d)], None
        else:
            if backwards(d, plan.entry.window):
                continue
            w = _window_on(plan.entry.window, d)
            moments, t, wend = [], w[0], w[1]
            while t < w[1]:
                moments.append(t)
                t += timedelta(minutes=plan.entry.minutes)
        taken: set[int] = set()
        for m in moments:
            hit = None
            for i in range(i0, i1 + 1):
                ts = rows[i]["ts"]
                if m <= ts < m + five and (wend is None or ts < wend):
                    hit = i if in_time(i, m) else None
                    break
            if hit is None and time(17, 0) <= m.astimezone(NYZ).time() < time(18, 0):
                skipped.append({"time": _iso(m), "trade_date": d.isoformat(), "reason": "market_closed", "detail": "the moment is in the daily halt"})
                continue
            if hit is None or hit in taken:
                skipped.append({"time": _iso(m), "trade_date": d.isoformat(), "reason": "no_bar", "detail": "no bar starts at this moment" if hit is None else "its bar was taken by an earlier entry"})
                continue
            taken.add(hit)
            due.setdefault(hit, []).append((m, 0))

    trades: list[dict] = []
    open_pos: list[_Pos] = []
    realised_total = 0.0
    day_closed: dict[date, float] = {}
    day_hit: set[date] = set()
    day_count: dict[date, int] = {}
    last_side = None
    amb_bars = resolved = not_this_bar = adds_too_late = 0

    def full_stop_loss(stop_points: float) -> float:
        """Rule 5, a contract's risk: entered at p.avg (its slippage is in that price), stopped stop_points away from p.avg with one stop
        fill's slippage, and a commission each way."""
        return stop_points * mult + slip * tick * mult + comm + comm

    def running(p: _Pos, price: float) -> float:
        return p.realised + p.qty * (price - p.avg) * p.side * mult - p.comm_paid

    def tq(p: _Pos, tg: list) -> int:
        """Rule 8: a target closes round(fraction x the contracts entered so far, adds included), at least 1, never more than is open."""
        return max(1, min(p.qty, int(math.floor(tg[1] * (p.entry_q + p.added) + 0.5))))

    def exit_fill(p: _Pos, i: int, price: float, q: int, reason: str, s_ticks: int) -> None:
        price = _tick(price, tick)
        p.fills.append({"time": _iso(rows[i]["ts"] + bar), "price": price, "contracts": q, "reason": reason,
                        "slippage": s_ticks * tv * q, "commission": comm * q})
        p.realised += (price - p.avg) * p.side * mult * q
        p.comm_paid += comm * q
        p.slip_paid += s_ticks * tv * q
        p.qty -= q
        p.exited_here.append(price)
        p.last_reason = reason

    def levels_in(p: _Pos, i: int, o: float, h: float, l: float) -> str:
        """Rule 7 on one bar (or one finer bar): returns "done", "none" or "ambiguous" (both reached after the open)."""
        s = p.side
        if p.stop is not None and (o - p.stop) * s <= 0:  # opened at or beyond the stop
            exit_fill(p, i, o - s * slip * tick, p.qty, p.stop_kind, slip)
            return "done"
        for tg in list(p.targets):  # targets the open is already past fill first, at the open
            if (o - tg[0]) * s >= 0 and p.qty > 0:
                exit_fill(p, i, o - s * slip_t * tick, tq(p, tg), "target", slip_t)
                p.targets.remove(tg)
        if p.qty == 0:
            return "done"
        stop_hit = p.stop is not None and ((l <= p.stop) if s > 0 else (h >= p.stop))
        tg_hit = [tg for tg in p.targets if ((h >= tg[0]) if s > 0 else (l <= tg[0]))]
        if stop_hit and tg_hit:
            return "ambiguous"
        if tg_hit:
            for tg in tg_hit:
                if p.qty > 0:
                    exit_fill(p, i, tg[0] - s * slip_t * tick, tq(p, tg), "target", slip_t)
                p.targets.remove(tg)
        elif stop_hit:
            exit_fill(p, i, p.stop - s * slip * tick, p.qty, p.stop_kind, slip)
        return "done" if p.qty == 0 else "none"

    def settle_by_convention(p: _Pos, i: int, h: float, l: float) -> None:
        s = p.side
        if convention == "optimistic":
            for tg in [tg for tg in p.targets if ((h >= tg[0]) if s > 0 else (l <= tg[0]))]:
                if p.qty > 0:
                    exit_fill(p, i, tg[0] - s * slip_t * tick, tq(p, tg), "target", slip_t)
                p.targets.remove(tg)
            if p.qty > 0:
                exit_fill(p, i, p.stop - s * slip * tick, p.qty, p.stop_kind, slip)
        else:
            exit_fill(p, i, p.stop - s * slip * tick, p.qty, p.stop_kind, slip)

    def mark_for(p: _Pos, i: int) -> dict:
        """Rule 12 for bar i: contracts open at the bar's end valued at the bar's worst and best price for the trade, held inside a
        stop or target standing at the bar's start; contracts that left in the bar valued no worse and no better than their fill."""
        r = rows[i]
        s = p.side
        stand_stop, stand_tmin = p.stand
        lo_p, hi_p = (r["low"], r["high"]) if s > 0 else (r["high"], r["low"])
        if stand_stop is not None:
            lo_p = max(lo_p, stand_stop) if s > 0 else min(lo_p, stand_stop)
        if stand_tmin is not None:
            hi_p = min(hi_p, stand_tmin) if s > 0 else max(hi_p, stand_tmin)
        here = [f for f in p.fills[1:] if f["time"] == _iso(r["ts"] + bar) and f["reason"] != "add"]
        r_before = p.realised - sum((f["price"] - p.avg) * s * mult * f["contracts"] for f in here)
        lo_v = r_before + p.qty * (lo_p - p.avg) * s * mult - p.comm_paid
        hi_v = r_before + p.qty * (hi_p - p.avg) * s * mult - p.comm_paid
        for f in here:
            lo_v += min((lo_p - p.avg) * s, (f["price"] - p.avg) * s) * mult * f["contracts"]
            hi_v += max((hi_p - p.avg) * s, (f["price"] - p.avg) * s) * mult * f["contracts"]
        return {"time": _iso(r["ts"] + bar), "low": lo_v, "high": hi_v, "close": running(p, r["close"])}

    def entries_of(p: _Pos) -> list[dict]:
        return [p.fills[0]] + [f for f in p.fills[1:] if f["reason"] == "add"]

    def best_while_open(p: _Pos, pnl: float) -> float:
        """Rule 12, mfe: the best result the trade is known to have had while open. Every bar before the exit bar was wholly inside the
        trade, and so was the exit bar when the trade left at its close (time exits and the loss limit); after a stop or target inside
        the exit bar only the result the trade left with is known to come before the exit. Never below zero."""
        best = max(0.0, pnl)
        whole_last_bar = p.last_reason in ("max_minutes", "flat_at", "session_end", "roll", "end_of_data", "data_end_early", "daily_loss_limit")
        for m in (p.marks if whole_last_bar else p.marks[:len(p.marks) - 1]):
            if m["high"] > best:
                best = m["high"]
        return best

    def close_trade(p: _Pos, i: int) -> None:
        nonlocal realised_total
        gross = p.realised
        pnl = gross - p.comm_paid
        p.marks[-1]["close"] = pnl
        exits = [f for f in p.fills[1:] if f["reason"] != "add"]
        xq = sum(f["contracts"] for f in exits)
        t: dict = {
            "entry_time": p.fills[0]["time"], "exit_time": _iso(rows[i]["ts"] + bar), "trade_date": rows[i]["trade_date"].isoformat(),
            "pnl": pnl, "costs": p.comm_paid + p.slip_paid, "contracts": p.max_q,
            "mfe": best_while_open(p, pnl), "mfe_upper": max(0.0, max(m["high"] for m in p.marks)),
            "mae": min(0.0, min(m["low"] for m in p.marks)), "marks": p.marks,
            "id": p.id, "root": spec.root, "series": rows[p.i0]["series"], "contract": rows[p.i0]["contract"], "segment": rows[p.i0]["segment"],
            "side": "long" if p.side > 0 else "short", "entry_trade_date": rows[p.i0]["trade_date"].isoformat(),
            "entry_price": sum(f["price"] * f["contracts"] for f in entries_of(p)) / sum(f["contracts"] for f in entries_of(p)), "exit_price": sum(f["price"] * f["contracts"] for f in exits) / xq,
            "entry_reason": p.reason, "exit_reason": p.last_reason, "fills": p.fills,
            "stop_price": p.first_stop, "target_prices": p.target_prices, "risk": p.risk, "r": (pnl / p.risk) if p.risk else None,
            "gross": gross, "commission": p.comm_paid, "slippage": p.slip_paid, "points": gross / (mult * p.entry_q),
            "bars": i - p.i0 + 1, "minutes": (rows[i]["ts"] + bar - rows[p.i0]["ts"]).total_seconds() / 60.0,
            "ambiguous": p.ambiguous, "linked_to": p.link,
        }
        if p.last_reason == "roll" and plan.roll == "reopen" and i + 1 < n and rows[i + 1]["trade_date"] != rows[i]["trade_date"]:
            reopen_at.setdefault(i + 1, []).append((p, p.fills[-1]["contracts"]))
        trades.append(t)
        realised_total += pnl
        d = rows[i]["trade_date"]
        day_closed[d] = day_closed.get(d, 0.0) + pnl - p.day_base  # only what the trade made or lost during this trade date
        open_pos.remove(p)

    next_id = 1
    reopen_at: dict[int, list] = {}

    def make(i: int, side: int, q: int, dists: dict, tpts: list, reason: str, with_adds: bool, link) -> None:
        nonlocal next_id
        p = _Pos()
        p.id, p.i0, p.side, p.qty, p.entry_q = next_id, i, side, q, q
        next_id += 1
        p.avg = _tick(rows[i]["open"] + side * slip * tick, tick)
        p.realised, p.comm_paid, p.slip_paid = 0.0, comm * q, slip * tv * q
        p.fills = [{"time": _iso(rows[i]["ts"]), "price": p.avg, "contracts": q, "reason": reason, "slippage": slip * tv * q, "commission": comm * q}]
        p.stop = _tick(p.avg - side * dists["stop"], tick) if "stop" in dists else None
        p.stop_kind = "stop"
        p.first_stop = p.stop
        p.targets = []
        for tg, pts in zip(ex.targets, tpts):
            p.targets.append([_tick(p.avg + side * pts, tick), tg.fraction])
        p.targets.sort(key=lambda x: x[0] * side)
        p.target_prices = [x[0] for x in p.targets]
        p.trail_d, p.trail_after = dists.get("trail"), dists.get("trail_after")
        p.trail_on = ex.trail is not None and ex.trail.after is None
        p.be_after = dists.get("be")
        p.best = None
        p.risk = full_stop_loss(dists["stop"]) * q if "stop" in dists else None
        p.marks, p.ambiguous, p.last_reason = [], False, ""
        p.added, p.max_q, p.first_price, p.pending = 0, q, p.avg, []
        p.adds = [[dists[f"add{k}"], a.when, a.contracts, False] for k, a in enumerate(plan.adds)] if with_adds else []
        entry_ts = rows[i]["ts"]
        p.max_end = entry_ts + timedelta(minutes=ex.max_minutes) if ex.max_minutes else None
        p.dists, p.tpts, p.reason, p.link = dists, tpts, reason, link
        p.day_base = 0.0  # its running result when the current trade date began (zero: it was opened during this date)
        open_pos.append(p)

    for i, r in enumerate(rows):
        d, ts = r["trade_date"], r["ts"]
        o, h, l, c = r["open"], r["high"], r["low"], r["close"]
        # ---- rule 10: a position carried into a new trade date counts for this date from its result at the previous bar's close
        if i > 0 and i == first_of[d]:
            for p in open_pos:
                p.day_base = running(p, rows[i - 1]["close"])
        # ---- a position closed at the roll is opened again on the new contract, before anything else at this open
        for old, q_old in reopen_at.get(i, []):
            make(i, old.side, q_old, {k: v for k, v in old.dists.items() if not k.startswith("add")}, old.tpts, "roll_reopen", False, old.id)
            for t in trades:
                if t["id"] == old.id and t["linked_to"] is None:
                    t["linked_to"] = next_id - 1
        # ---- entries at this bar's open
        for m, hint in due.get(i, []) if only is None or _iso(ts) in only else []:
            def skip(reason: str, detail: str = "") -> None:
                skipped.append({"time": _iso(m), "trade_date": d.isoformat(), "reason": reason, "detail": detail})
            if ex.flat_at is not None and not ex.overnight and _moment_on(ex.flat_at.clock, ex.flat_at.zone, d) < ts + bar:
                skip("after_flat", "its first bar ends after the flat time of this trade date")
                continue
            if d in day_hit:
                skip("daily_loss_limit", "the daily loss limit was reached earlier this trade date")
                continue
            if acct.max_trades_per_day is not None and day_count.get(d, 0) >= acct.max_trades_per_day:
                skip("max_trades_per_day")
                continue
            if len(open_pos) >= acct.max_open_trades:
                skip("max_open_trades")
                continue
            dists = {}
            bad = False
            for key, dist in (("stop", ex.stop), ("trail", ex.trail.distance if ex.trail else None), ("trail_after", ex.trail.after if ex.trail else None),
                              ("be", ex.break_even.after if ex.break_even else None)) + tuple((f"add{k}", a.after) for k, a in enumerate(plan.adds)):
                if dist is not None:
                    dists[key] = _points(dist, rows, i, spec)
                    bad = bad or dists[key] is None
            tpts = [_points(tg.distance, rows, i, spec) for tg in ex.targets]
            if bad or any(x is None for x in tpts):
                skip("distance_unavailable", "not enough bars before the entry, inside its segment, for the average true range")
                continue
            if plan.size.contracts is not None:
                q = plan.size.contracts
            else:
                R = plan.size.risk_dollars if plan.size.risk_dollars is not None else plan.size.risk_percent / 100.0 * (acct.equity + sum(
                    t["pnl"] for t in trades if t["exit_time"] <= _iso(ts)))
                per = full_stop_loss(dists["stop"])
                q = int(math.floor(R / per + 1e-9))
                if q < 1:
                    skip("risk_too_small", f"one contract risks {per:.2f} dollars, more than {R:.2f}")
                    continue
            if acct.max_contracts is not None and sum(p.qty for p in open_pos) + q > acct.max_contracts:
                skip("max_contracts")
                continue
            # side
            if plan.direction == "long":
                side = 1
            elif plan.direction == "short":
                side = -1
            elif plan.direction == "random":
                side = 1 if hashlib.sha256(f"{plan.seed}|{_iso(ts)}".encode()).digest()[0] % 2 == 0 else -1
            elif plan.direction == "follow":
                side = hint
            elif plan.direction == "fade":
                side = -hint
            else:  # alternate
                side = 1 if last_side is None else -last_side
            last_side = side
            make(i, side, q, dists, tpts, plan.entry.type, True, None)
            day_count[d] = day_count.get(d, 0) + 1
        # ---- adds signalled at the last close: at this bar's open, same trade date and segment (rule 8)
        for p in open_pos:
            for sig_i, q_add in p.pending:
                if rows[sig_i]["trade_date"] == d and rows[sig_i]["segment"] == r["segment"]:
                    if not in_time(i, rows[sig_i]["ts"] + bar):
                        adds_too_late += 1
                        continue
                    price = _tick(o + p.side * slip * tick, tick)
                    p.avg = (p.avg * p.qty + price * q_add) / (p.qty + q_add)
                    p.qty += q_add
                    p.added += q_add
                    p.max_q = max(p.max_q, p.qty)
                    p.comm_paid += comm * q_add
                    p.slip_paid += slip * tv * q_add
                    p.fills.append({"time": _iso(ts), "price": price, "contracts": q_add, "reason": "add", "slippage": slip * tv * q_add, "commission": comm * q_add})
            p.pending = []
        # ---- price levels inside the bar, then time exits at its close
        end = ts + bar
        for p in list(open_pos):
            p.exited_here = []
            stand_stop = p.stop
            stand_tmin = p.targets[0][0] if p.targets else None
            res = levels_in(p, i, o, h, l)
            if res == "ambiguous":
                amb_bars += 1
                # rule 7: the finer bars are read in order until one is missing or cannot say itself; the order is known when they close the
                # whole trade before that happens
                known = has_fine
                if known and d not in fine_of:
                    fine_of[d] = {fr["ts"]: fr for fr in finer[0].filter(finer[0]["trade_date"] == d).iter_rows(named=True)}
                # and first of all they must be this bar: those stored between its start and its end reach its high and its low, neither short of
                # them nor past them by as much as half a tick. If not they are told apart from "none stored" and nothing is read from them
                parts = [fr for t0, fr in fine_of[d].items() if ts <= t0 < end] if known else []
                if parts:
                    top, bottom = max(fr["high"] for fr in parts), min(fr["low"] for fr in parts)
                    if 2 * abs(top - h) >= tick or 2 * abs(bottom - l) >= tick:
                        known = False
                        not_this_bar += 1
                for k in range(int(bar / fine_step)) if known else ():
                    fr = fine_of[d].get(ts + k * fine_step)
                    if fr is None:
                        known = False
                        break
                    if levels_in(p, i, fr["open"], fr["high"], fr["low"]) == "ambiguous":
                        settle_by_convention(p, i, fr["high"], fr["low"])
                        known = False
                    if p.qty == 0:
                        break
                settled = known and p.qty == 0
                if settled:
                    resolved += 1
                else:
                    p.ambiguous = True
                    if p.qty > 0:
                        settle_by_convention(p, i, h, l)
            if p.qty > 0:
                reasons = []
                if p.max_end is not None:
                    if end > p.max_end or i == n - 1 or rows[i + 1]["ts"] + bar > p.max_end:
                        reasons.append("max_minutes")  # the last bar that ends within the limit (the entry bar when it alone is longer)
                if ex.flat_at is not None:
                    fm = _moment_on(ex.flat_at.clock, ex.flat_at.zone, d)
                    if end <= fm and (i == last_of[d] or rows[i + 1]["ts"] + bar > fm):
                        reasons.append("flat_at")
                if not ex.overnight and i == last_of[d]:
                    reasons.append("session_end")
                if i + 1 < n and rows[i + 1]["segment"] != r["segment"]:
                    reasons.append("roll")
                if i == n - 1:
                    reasons.append("end_of_data")
                if reasons:
                    why = next(x for x in TIME_EXIT_ORDER if x in reasons)
                    # rule 9: if the time this exit was for is still ahead, the bars simply stop: for good at the data's last bar (more than a bar
                    # ahead), for this trade date (an early close) or for a while (missing bars) at any other, where a few minutes without a
                    # trade are ordinary
                    meant = {"max_minutes": p.max_end, "session_end": _moment_on("17:00", "America/New_York", d),
                             "flat_at": _moment_on(ex.flat_at.clock, ex.flat_at.zone, d) if ex.flat_at is not None else None}.get(why)
                    if i == n - 1 and meant is not None and meant - end > bar:
                        why = "end_of_data"
                    elif why in ("max_minutes", "flat_at") and _closing_before(meant) - end > grace:
                        why = "data_end_early"
                    exit_fill(p, i, c - p.side * slip * tick, p.qty, why, slip)
            p.stand = (stand_stop, stand_tmin)
            p.marks.append(mark_for(p, i))
            if p.qty == 0:
                close_trade(p, i)
        # ---- the daily loss limit at this close
        if acct.daily_loss_limit is not None and d not in day_hit:
            total = day_closed.get(d, 0.0) + sum(running(p, c) - p.day_base for p in open_pos)
            if total <= -acct.daily_loss_limit + 1e-9:
                day_hit.add(d)
                for p in list(open_pos):
                    exit_fill(p, i, c - p.side * slip * tick, p.qty, "daily_loss_limit", slip)
                    p.marks[-1] = mark_for(p, i)  # the bar's mark again, now with the exit at its close
                    close_trade(p, i)
        # ---- moving stops change at the close and act from the next bar (rule 6)
        for p in open_pos:
            s = p.side
            for ad in p.adds:  # an add's condition is seen at the close; it is filled at the next bar's open
                if not ad[3]:
                    reached = ((h if s > 0 else l) - p.first_price) * s >= ad[0] - 1e-9 if ad[1] == "favourable" else \
                        ((l if s > 0 else h) - p.first_price) * s <= -ad[0] + 1e-9
                    if reached:
                        ad[3] = True
                        p.pending.append((i, ad[2]))
            fav = h if s > 0 else l
            p.best = fav if p.best is None else (max(p.best, fav) if s > 0 else min(p.best, fav))
            if p.be_after is not None and (fav - p.avg) * s >= p.be_after - 1e-9:
                be = _tick(p.avg + s * plan.exits.break_even.offset_ticks * tick, tick)
                if p.stop is None or (be - p.stop) * s > 1e-12:
                    p.stop, p.stop_kind = be, "break_even"
            if p.trail_d is not None:
                if not p.trail_on and (fav - p.avg) * s >= p.trail_after - 1e-9:
                    p.trail_on = True
                if p.trail_on:
                    tr = _tick(p.best - s * p.trail_d, tick)
                    if p.stop is None or (tr - p.stop) * s > 1e-12:
                        p.stop, p.stop_kind = tr, "trail"

    for p in list(open_pos):  # cannot happen (end_of_data closes everything); kept as a guard
        raise AssertionError(f"trade {p.id} still open after the last bar")

    trades.sort(key=lambda t: t["id"])
    skipped.sort(key=lambda s: (s["time"], s["reason"]))
    counts: dict[str, int] = {}
    for s in skipped:
        counts[s["reason"]] = counts.get(s["reason"], 0) + 1
    equity, run_eq = [], acct.equity
    for d in first_of:
        day = [t for t in trades if t["trade_date"] == d.isoformat()]
        realised = sum(t["pnl"] for t in day)
        run_eq += realised
        equity.append({"trade_date": d.isoformat(), "equity": run_eq, "realised": realised, "trades": len(day)})
    notes = []
    if any(t["exit_reason"] == "end_of_data" for t in trades):
        notes.append("a trade was still open at the last bar of the data and was closed there (end_of_data)")
    if plan.costs.commission_per_side is None:
        notes.append(f"commission {comm:.2f} dollars a contract a side is the specification's assumption, not a broker's quote")
    if adds_too_late:
        notes.append(f"{adds_too_late} additions of contracts were not made: the next bar came too late")
    return {"convention": convention, "trades": trades, "skipped": skipped, "skipped_counts": counts, "entries_due": len(trades) + len(skipped),
            "ambiguous": {"bars": amb_bars, "trades": sum(1 for t in trades if t["ambiguous"]), "resolved_with_finer_bars": resolved,
                          "finer_differ": not_this_bar},
            "equity": equity, "notes": notes}
