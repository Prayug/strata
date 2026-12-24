"""The futures execution engine (design section 5).

Bars become numpy arrays once; entry moments are found with one sorted search per trade date; each trade's path is solved on its own
(a vectorised search for the first bar that reaches a level or a time exit, bar by bar only where a stop moves), and trades meet only
in the account rules, which are applied one trade date at a time. engine_ref.py recalculates every trade by plain loops; `run` returns
figures only when the two agree trade for trade under both conventions.
"""
from __future__ import annotations

import hashlib
import math
import time as _time
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

import numpy as np

from strata.futures import sessions
from strata.futures import types as T
from strata.futures.engine_ref import SUPPORTED, features_of, refusals  # one list of what is built: both implementations refuse the same plans

__all__ = ["SUPPORTED", "features_of", "refusals", "simulate", "compare", "summarise", "run"]

UTC = timezone.utc
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_TIME_EXITS = ("max_minutes", "flat_at", "session_end", "roll", "end_of_data")
_AT_CLOSE = frozenset(_TIME_EXITS) | {"daily_loss_limit", "data_end_early"}  # exits filled at the bar's close: the trade was open for the whole bar


def round_to_tick(price: float, tick: float) -> float:
    """Nearest tick, halves away from zero, worked in decimal so that 0.1-tick contracts do not drift."""
    q = (Decimal(repr(float(price))) / Decimal(repr(tick))).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return float(q * Decimal(repr(tick)))


def _us(dt: datetime) -> int:
    return int((dt - _EPOCH) // timedelta(microseconds=1))


def _iso_us(us: int) -> str:
    return (_EPOCH + timedelta(microseconds=int(us))).strftime(T.ISO_FORMAT)


def _resolve(clock: str, zone: str, d: date) -> int:
    """Microseconds since the epoch of `clock` in `zone` on trade date d: sessions.resolve (F1), so that the reference, which works
    the clock out itself, checks it."""
    return _us(sessions.resolve(T.Moment(clock=clock, zone=zone), d))


def _window(window: T.Window, d: date) -> tuple[int, int] | None:
    w = sessions.window_bounds(window, d)
    return None if w is None else (_us(w[0]), _us(w[1]))


def _last_open(us: int) -> int:
    """The moment itself, or the 17:00 New York at which trading last stopped when it falls in the daily halt or a weekend: a holding time that
    runs out then has run out when the market closed."""
    t = _EPOCH + timedelta(microseconds=int(us))
    d = sessions.trade_date_of(t)
    if d.weekday() >= 5:
        return _us(sessions.session_span(d - timedelta(days=d.weekday() - 4))[1])
    return min(int(us), _us(sessions.session_span(d)[1]))


class _Bars:
    """The frame as arrays, and where each trade date and segment ends."""

    def __init__(self, frame, bar_seconds: int):
        self.n = frame.height
        self.ts = frame["ts"].dt.epoch("us").to_numpy().astype(np.int64)
        self.bar = bar_seconds * 1_000_000
        self.end = self.ts + self.bar
        # when each bar's open was a price: its start, but the start of the first smaller bar in a bar made here from smaller ones that begin late
        self.first = frame["opens"].dt.epoch("us").to_numpy().astype(np.int64) if "opens" in frame.columns else self.ts
        self.o, self.h, self.l, self.c = (frame[k].to_numpy().astype(np.float64) for k in ("open", "high", "low", "close"))
        self.seg = frame["segment"].to_numpy()
        td = frame["trade_date"].to_numpy()
        self.td_days = td.astype("datetime64[D]").astype(np.int64)
        self.series = frame["series"][0] if self.n else ""
        self.contract = frame["contract"].to_list() if self.n else []
        change = np.flatnonzero(np.diff(self.td_days)) + 1
        self.day_start = np.concatenate([[0], change]).astype(np.int64)
        self.day_end = np.concatenate([change - 1, [self.n - 1]]).astype(np.int64)
        self.days = [date(1970, 1, 1) + timedelta(days=int(x)) for x in self.td_days[self.day_start]]
        self.day_of = np.repeat(np.arange(len(self.day_start)), self.day_end - self.day_start + 1)
        seg_change = np.flatnonzero(np.diff(self.seg)) + 1
        seg_last = np.concatenate([seg_change - 1, [self.n - 1]])
        seg_id = np.repeat(np.arange(len(seg_last)), np.diff(np.concatenate([[0], seg_last + 1])))
        self.seg_last = seg_last[seg_id]  # for each bar: the last bar of its segment
        prev_c = np.concatenate([[np.nan], self.c[:-1]])
        same = np.concatenate([[False], self.seg[1:] == self.seg[:-1]])
        hl = self.h - self.l
        self.tr = np.where(same, np.maximum(hl, np.maximum(np.abs(self.h - prev_c), np.abs(self.l - prev_c))), hl)
        self.tr_cum = np.concatenate([[0.0], np.cumsum(self.tr)])
        self.seg_first = np.concatenate([[0], seg_change])[seg_id]


def _distance(dist: T.Distance, b: _Bars, i: int, tick: float, daily) -> float | None:
    if dist.points is not None:
        raw = dist.points
    elif dist.ticks is not None:
        raw = dist.ticks * tick
    elif dist.percent is not None:
        raw = b.o[i] * dist.percent / 100.0
    elif dist.atr_of == "bar":
        k = dist.atr_bars
        if i - k < b.seg_first[i]:
            return None
        raw = dist.atr * float(np.mean(b.tr[i - k:i]))
    else:
        raw = daily(i, dist.atr_bars)
        if raw is None:
            return None
        raw *= dist.atr
    return max(tick, round_to_tick(raw, tick))


def _daily_atr_factory(b: _Bars):
    """Mean daily true range of the `k` trade dates before bar i's, all inside bar i's segment (pieces of a date split by a roll
    count as their own day, as in the reference)."""
    # one row per (trade date, segment) piece, in order
    brk = np.flatnonzero((np.diff(b.td_days) != 0) | (np.diff(b.seg) != 0)) + 1
    starts = np.concatenate([[0], brk])
    ends = np.concatenate([brk - 1, [b.n - 1]])
    ph = np.maximum.reduceat(b.h, starts)
    pl_ = np.minimum.reduceat(b.l, starts)
    pc = b.c[ends]
    pseg = b.seg[starts]
    ptd = b.td_days[starts]

    def daily(i: int, k: int) -> float | None:
        j = int(np.searchsorted(ptd, b.td_days[i], side="left"))  # the first piece of i's trade date
        if j < k:
            return None
        use = range(j - k, j)
        if any(pseg[x] != b.seg[i] for x in use):
            return None
        trs = []
        for x in use:
            tr = ph[x] - pl_[x]
            if x > 0 and pseg[x - 1] == pseg[x]:
                tr = max(tr, abs(ph[x] - pc[x - 1]), abs(pl_[x] - pc[x - 1]))
            trs.append(tr)
        return sum(trs) / len(trs)
    return daily


class _Trade:
    __slots__ = ("id", "i0", "side", "q", "avg", "stop0", "targets0", "dist", "tpts", "risk", "moment", "reason", "link", "with_adds")


def _path(b: _Bars, t: _Trade, ctx: dict, forced: int | None = None) -> dict:
    """One trade from its entry bar to its exit, alone. `forced`: closed at that bar's close by the daily loss limit."""
    tick, mult, comm, slip, slip_t, conv = ctx["tick"], ctx["mult"], ctx["comm"], ctx["slip"], ctx["slip_t"], ctx["conv"]
    tv = tick * mult
    s, i0 = t.side, t.i0
    qty = t.q
    stop, kind = t.stop0, "stop"
    targets = [list(x) for x in t.targets0]
    realised, comm_paid, slip_paid = 0.0, comm * t.q, slip * tv * t.q
    avg, entered, max_q = t.avg, t.q, t.q
    fills = [{"time": _iso_us(b.ts[i0]), "price": avg, "contracts": t.q, "reason": t.reason, "slippage": slip * tv * t.q, "commission": comm * t.q}]
    marks: list[dict] = []
    amb = resolved = differ = late_adds = 0
    trade_amb = False
    # the bar at whose close a time exit falls, and its reason
    te, why = ctx["time_exit"](i0)
    if forced is not None and forced < te:
        te, why = forced, "daily_loss_limit"
    adds = [[t.dist[f"add{k}"], a.when, a.contracts, False] for k, a in enumerate(ctx["adds"])] if t.with_adds else []
    pending: list[tuple[int, int]] = []
    moving = ctx["trail"] is not None or ctx["be"] is not None or bool(adds)
    best = None
    trail_on = ctx["trail"] is not None and t.dist.get("trail_after") is None
    finer = ctx["finer"]

    def fill(i, price, q, reason, st):
        nonlocal realised, comm_paid, slip_paid, qty
        price = round_to_tick(price, tick)
        fills.append({"time": _iso_us(b.end[i]), "price": price, "contracts": q, "reason": reason, "slippage": st * tv * q, "commission": comm * q})
        realised += (price - avg) * s * mult * q
        comm_paid += comm * q
        slip_paid += st * tv * q
        qty -= q

    def tqty(tg) -> int:
        return max(1, min(qty, int(math.floor(tg[1] * entered + 0.5))))

    def one_bar(i, o, h, l) -> str:
        nonlocal targets
        if stop is not None and (o - stop) * s <= 0:
            fill(i, o - s * slip * tick, qty, kind, slip)
            return "done"
        keep = []
        for tg in targets:
            if (o - tg[0]) * s >= 0 and qty > 0:
                fill(i, o - s * slip_t * tick, tqty(tg), "target", slip_t)
            elif (o - tg[0]) * s < 0:
                keep.append(tg)
        targets = keep
        if qty == 0:
            return "done"
        sh = stop is not None and (l <= stop if s > 0 else h >= stop)
        th = [tg for tg in targets if (h >= tg[0] if s > 0 else l <= tg[0])]
        if sh and th:
            return "ambiguous"
        if th:
            for tg in th:
                if qty > 0:
                    fill(i, tg[0] - s * slip_t * tick, tqty(tg), "target", slip_t)
            targets = [tg for tg in targets if tg not in th]
        elif sh:
            fill(i, stop - s * slip * tick, qty, kind, slip)
        return "done" if qty == 0 else "none"

    def by_convention(i, h, l):
        nonlocal targets
        if conv == "optimistic":
            th = [tg for tg in targets if (h >= tg[0] if s > 0 else l <= tg[0])]
            for tg in th:
                if qty > 0:
                    fill(i, tg[0] - s * slip_t * tick, tqty(tg), "target", slip_t)
            targets = [tg for tg in targets if tg not in th]
        if qty > 0:
            fill(i, stop - s * slip * tick, qty, kind, slip)

    i = i0
    while True:
        # fast-forward over bars that reach nothing (only when no stop moves)
        if not moving and i < te:
            seg_h, seg_l = b.h[i:te], b.l[i:te]
            seg_o = b.o[i:te]
            hit = np.zeros(te - i, dtype=bool)
            if stop is not None:
                hit |= (seg_l <= stop) if s > 0 else (seg_h >= stop)
                hit |= ((seg_o - stop) * s <= 0)
            if targets:
                tm = targets[0][0]
                hit |= (seg_h >= tm) if s > 0 else (seg_l <= tm)
            k = int(np.argmax(hit)) if hit.any() else te - i
            if k > 0:
                # marks for the quiet bars i .. i+k-1, all at once
                idx = slice(i, i + k)
                lo_p = (b.l[idx] if s > 0 else b.h[idx]).copy()
                hi_p = (b.h[idx] if s > 0 else b.l[idx]).copy()
                if stop is not None:
                    lo_p = np.maximum(lo_p, stop) if s > 0 else np.minimum(lo_p, stop)
                if targets:
                    hi_p = np.minimum(hi_p, targets[0][0]) if s > 0 else np.maximum(hi_p, targets[0][0])
                lo_v = realised + qty * (lo_p - avg) * s * mult - comm_paid
                hi_v = realised + qty * (hi_p - avg) * s * mult - comm_paid
                cl_v = realised + qty * (b.c[idx] - avg) * s * mult - comm_paid
                for j in range(k):
                    marks.append({"time": _iso_us(b.end[i + j]), "low": float(lo_v[j]), "high": float(hi_v[j]), "close": float(cl_v[j])})
                i += k
        for sig, q_add in pending:  # adds seen at the last close, filled at this open when still the same trade date and contract, and in time
            if b.td_days[sig] == b.td_days[i] and b.seg[sig] == b.seg[i] and b.first[i] >= b.end[sig] + ctx["wait"]:
                late_adds += 1
            elif b.td_days[sig] == b.td_days[i] and b.seg[sig] == b.seg[i]:
                price = round_to_tick(b.o[i] + s * slip * tick, tick)
                avg = (avg * qty + price * q_add) / (qty + q_add)
                qty += q_add
                entered += q_add
                max_q = max(max_q, qty)
                comm_paid += comm * q_add
                slip_paid += slip * tv * q_add
                fills.append({"time": _iso_us(b.ts[i]), "price": price, "contracts": q_add, "reason": "add", "slippage": slip * tv * q_add, "commission": comm * q_add})
        pending = []
        stand_stop, stand_t = stop, (targets[0][0] if targets else None)
        n_fills = len(fills)
        r_before = realised
        res = one_bar(i, b.o[i], b.h[i], b.l[i])
        if res == "ambiguous":
            amb += 1
            settled = False
            j, z = (int(x) for x in np.searchsorted(finer.ts, [b.ts[i], b.end[i]], side="left")) if finer is not None else (0, 0)
            if j < z and not (abs(finer.h[j:z].max() - b.h[i]) < tick / 2 and abs(finer.l[j:z].min() - b.l[i]) < tick / 2):
                # together they are another bar: a minute that made its high or its low is missing, or the file is of another price (another contract
                # month, adjusted prices), where the stop and the target of this trade mean nothing
                differ += 1
            elif j < z:
                # finer bars say what came first only while none is missing: from this bar's start on each must follow the one before it, and
                # together they must close the trade, as the bar itself says one of its two levels did
                due_ts, whole = b.ts[i], True
                while whole and qty > 0 and due_ts < b.end[i]:
                    if j >= finer.n or finer.ts[j] != due_ts:
                        whole = False
                    elif one_bar(i, finer.o[j], finer.h[j], finer.l[j]) == "ambiguous":
                        whole = False
                        by_convention(i, finer.h[j], finer.l[j])
                    j, due_ts = j + 1, due_ts + finer.bar
                settled = whole and qty == 0
            if settled:
                resolved += 1
            else:
                trade_amb = True
                if qty > 0:
                    by_convention(i, b.h[i], b.l[i])
        if qty > 0 and i == te:
            fill(i, b.c[i] - s * slip * tick, qty, why, slip)
        # the bar's mark
        lo_p, hi_p = (b.l[i], b.h[i]) if s > 0 else (b.h[i], b.l[i])
        if stand_stop is not None:
            lo_p = max(lo_p, stand_stop) if s > 0 else min(lo_p, stand_stop)
        if stand_t is not None:
            hi_p = min(hi_p, stand_t) if s > 0 else max(hi_p, stand_t)
        here = fills[n_fills:]
        lo_v = r_before + qty * (lo_p - avg) * s * mult - comm_paid
        hi_v = lo_v - qty * (lo_p - avg) * s * mult + qty * (hi_p - avg) * s * mult
        for f in here:
            d_f = (f["price"] - avg) * s
            lo_v += min((lo_p - avg) * s, d_f) * mult * f["contracts"]
            hi_v += max((hi_p - avg) * s, d_f) * mult * f["contracts"]
        cl_v = realised + qty * (b.c[i] - avg) * s * mult - comm_paid
        marks.append({"time": _iso_us(b.end[i]), "low": float(lo_v), "high": float(hi_v), "close": float(cl_v)})
        if qty == 0:
            break
        # moving stops at the close, acting from the next bar
        if moving:
            for ad in adds:
                if not ad[3]:
                    ok = ((b.h[i] if s > 0 else b.l[i]) - t.avg) * s >= ad[0] - 1e-9 if ad[1] == "favourable" else \
                        ((b.l[i] if s > 0 else b.h[i]) - t.avg) * s <= -ad[0] + 1e-9
                    if ok:
                        ad[3] = True
                        pending.append((i, ad[2]))
            fav = b.h[i] if s > 0 else b.l[i]
            best = fav if best is None else (max(best, fav) if s > 0 else min(best, fav))
            if ctx["be"] is not None and (fav - avg) * s >= t.dist["be"] - 1e-9:
                be = round_to_tick(avg + s * ctx["be"].offset_ticks * tick, tick)
                if stop is None or (be - stop) * s > 1e-12:
                    stop, kind = be, "break_even"
            if ctx["trail"] is not None:
                if not trail_on and (fav - avg) * s >= t.dist["trail_after"] - 1e-9:
                    trail_on = True
                if trail_on:
                    tr = round_to_tick(best - s * t.dist["trail"], tick)
                    if stop is None or (tr - stop) * s > 1e-12:
                        stop, kind = tr, "trail"
        i += 1
    gross = realised
    pnl = gross - comm_paid
    marks[-1]["close"] = pnl
    exits = [f for f in fills[1:] if f["reason"] != "add"]
    ins = [fills[0]] + [f for f in fills[1:] if f["reason"] == "add"]
    xq = sum(f["contracts"] for f in exits)
    return {"exit_i": i, "fills": fills, "marks": marks, "gross": gross, "pnl": pnl, "commission": comm_paid, "slippage": slip_paid,
            "exit_reason": exits[-1]["reason"], "exit_price": sum(f["price"] * f["contracts"] for f in exits) / xq,
            "max_q": max_q, "entry_price": sum(f["price"] * f["contracts"] for f in ins) / sum(f["contracts"] for f in ins), "amb_bars": amb, "resolved": resolved, "differ": differ, "ambiguous": trade_amb, "late_adds": late_adds, "close_series": [m["close"] for m in marks]}


def simulate(frame, info, spec, plan, convention: str = "conservative", finer=None, only: set[str] | None = None) -> T.EngineResult:
    """The plan's trades. `only`: just the entries on the bars that begin at these times (as `entry_time` gives them), the others passed over."""
    if convention not in ("conservative", "optimistic"):
        raise ValueError("convention is conservative or optimistic")
    probs = refusals(plan, info, spec)
    if probs:
        raise ValueError("; ".join(p["message"] for p in probs))
    b = _Bars(frame, info.bar_seconds)
    ex, acct, costs = plan.exits, plan.account, plan.costs
    tick, mult = spec.tick_size, spec.multiplier
    tv = tick * mult
    comm = costs.commission_per_side if costs.commission_per_side is not None else spec.commission_per_side
    slip = costs.slippage_ticks
    grace = max(T.ENTRY_GRACE_MINUTES * 60, info.bar_seconds) * 1_000_000  # what may pass without a trade before bars count as missing
    wait = T.ENTRY_GRACE_MINUTES * 60_000_000  # how long an entry waits for its bar: with bars from 09:30, "at 10:00" is not half an hour later
    fb = _Bars(finer[0], finer[1].bar_seconds) if (finer is not None and plan.finer_bars and finer[0].height) else None
    flat_by_day = {}
    if ex.flat_at is not None:
        for di, d in enumerate(b.days):
            fm = _resolve(ex.flat_at.clock, ex.flat_at.zone, d)
            a, z = b.day_start[di], b.day_end[di]
            ok = np.flatnonzero(b.end[a:z + 1] <= fm)
            flat_by_day[di] = (a + int(ok[-1])) if ok.size else -1

    def time_exit(i0: int) -> tuple[int, str]:
        cands = []
        due = {}  # the moment each time exit is for, to tell an exit the plan made from one forced by the data stopping
        if ex.max_minutes is not None:
            lim = b.ts[i0] + ex.max_minutes * 60_000_000
            j = int(np.searchsorted(b.end, lim, side="right")) - 1
            cands.append((max(j, i0), "max_minutes"))
            due["max_minutes"] = lim
        if ex.flat_at is not None:
            for di in range(b.day_of[i0], len(b.days) if ex.overnight else b.day_of[i0] + 1):
                j = flat_by_day[di]
                if j >= i0:
                    cands.append((j, "flat_at"))
                    due["flat_at"] = _resolve(ex.flat_at.clock, ex.flat_at.zone, b.days[di])
                    break
        if not ex.overnight:
            cands.append((int(b.day_end[b.day_of[i0]]), "session_end"))
            due["session_end"] = _resolve(T.BREAK_NY[0], "America/New_York", b.days[b.day_of[i0]])
        if b.seg_last[i0] < b.n - 1:  # the frame's last bar is the end of the data, not a roll
            cands.append((int(b.seg_last[i0]), "roll"))
        cands.append((b.n - 1, "end_of_data"))
        j = min(x[0] for x in cands)
        why = next(r for r in _TIME_EXITS if (j, r) in cands)
        # Design rule 9: a time exit whose moment lies well after the bar it falls on did not happen as planned: the bars stop there. At the
        # data's last bar the trade is cut by the end of the data; before it, by a trade date whose bars end early (an early close) or by
        # bars that are missing, and it is named so. The end of the session is where the bars end, whenever that is.
        if j == b.n - 1 and why in due and due[why] - b.end[j] > b.bar:
            why = "end_of_data"
        elif why in ("max_minutes", "flat_at") and _last_open(due[why]) - b.end[j] > grace:
            why = "data_end_early"
        return j, why

    ctx = {"tick": tick, "mult": mult, "comm": comm, "slip": slip, "slip_t": costs.slippage_ticks_target, "conv": convention,
           "entry_type": plan.entry.type, "time_exit": time_exit, "adds": plan.adds, "trail": ex.trail, "be": ex.break_even, "finer": fb,
           "wait": wait}
    daily = _daily_atr_factory(b) if any(d is not None and d.atr is not None and d.atr_of == "day" for d in
                                         [ex.stop, ex.trail.distance if ex.trail else None, ex.trail.after if ex.trail else None,
                                          ex.break_even.after if ex.break_even else None] + [tg.distance for tg in ex.targets] + [x.after for x in plan.adds]) else None

    # entries due, by trade date
    wd = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4}
    want = {wd[x] for x in plan.weekdays}
    due_by_day: dict[int, list[tuple[int, int, int]]] = {}  # (fill bar, the moment it was due, the side of the move or break)
    skipped: list[dict] = []
    edge = max(T.WINDOW_EDGE_MINUTES * 60, info.bar_seconds) * 1_000_000

    def skip_due(us: int, d: date, reason: str, detail: str) -> None:
        skipped.append({"time": _iso_us(us), "trade_date": d.isoformat(), "reason": reason, "detail": detail})

    def next_bar(di: int, d: date, k: int, hint: int) -> None:
        if k + 1 > b.day_end[di] or b.seg[k + 1] != b.seg[k]:
            skip_due(b.end[k], d, "segment_end", "no next bar on the same trade date and contract")
        elif b.first[k + 1] >= b.end[k] + wait:  # the price has moved on: a signal is not filled when the bars come back, as a timed entry is not
            skip_due(b.end[k], d, "no_bar", "no bar follows the signal within five minutes")
        else:
            due_by_day.setdefault(di, []).append((k + 1, int(b.end[k]), hint))

    def no_window(d: date, windows: tuple) -> bool:
        """A window that ends before it starts on this date (its two cities' clocks are apart by another number of hours): said, not passed over."""
        for w in windows:
            if _window(w, d) is None:
                m = sessions.window_moments(w)[0]
                skip_due(_resolve(m.clock, m.zone, d), d, "incomplete_window", "on this date the window ends before it starts")
                return True
        return False

    for di, d in enumerate(b.days):
        if want and d.weekday() not in want:
            continue
        a, z = int(b.day_start[di]), int(b.day_end[di])
        if plan.entry.type == "on_break":
            if no_window(d, (plan.entry.of, plan.entry.watch)):
                continue
            wo, ww = _window(plan.entry.of, d), _window(plan.entry.watch, d)
            ts, en = b.ts[a:z + 1], b.end[a:z + 1]
            ins = np.flatnonzero((ts >= wo[0]) & (en <= wo[1]))
            ok = (ins.size > 0 and ts[ins[0]] - wo[0] <= edge and wo[1] - en[ins[-1]] <= edge
                  and max((ts[ins[0]] - wo[0]) % b.bar, (wo[1] - en[ins[-1]]) % b.bar) < wait  # its bars begin and end where it does, or a whole one is missing
                  and ins.size >= T.WINDOW_MIN_COVERAGE * (wo[1] - wo[0]) / b.bar and np.all(b.seg[a + ins] == b.seg[a + ins[0]]))
            if not ok:
                skipped.append({"time": _iso_us(wo[1]), "trade_date": d.isoformat(), "reason": "incomplete_window",
                                "detail": "the window whose high and low are watched is missing, incomplete or spans a roll"})
                continue
            hi_lvl, lo_lvl, seg = b.h[a + ins].max(), b.l[a + ins].min(), b.seg[a + ins[0]]
            watch = (ts >= ww[0]) & (en <= ww[1]) & (ts >= wo[1]) & (b.seg[a:z + 1] == seg)
            got = []
            for sd in {"high": [1], "low": [-1], "either": [1, -1]}[plan.entry.side]:
                hit = np.flatnonzero(watch & ((b.h[a:z + 1] > hi_lvl) if sd > 0 else (b.l[a:z + 1] < lo_lvl)))
                if hit.size:
                    got.append((a + int(hit[0]), -sd))
            for k, nsd in sorted(got):
                next_bar(di, d, k, -nsd)
            continue
        if plan.entry.type == "on_move":
            if no_window(d, (plan.entry.window,)):
                continue
            w = _window(plan.entry.window, d)
            mv = plan.entry.move.points if plan.entry.move.points is not None else plan.entry.move.ticks * tick
            ts, en = b.ts[a:z + 1], b.end[a:z + 1]
            inw = (ts >= w[0]) & (en <= w[1])
            back = plan.entry.within_minutes * 60_000_000
            pj = np.searchsorted(ts, ts - back)
            pj_c = np.minimum(pj, ts.size - 1)
            has = (pj < ts.size) & (ts[pj_c] == ts - back) & inw & inw[pj_c] & (b.seg[a:z + 1] == b.seg[a + pj_c])
            diff = b.c[a:z + 1] - b.c[a + pj_c]
            cond = has & (np.abs(diff) >= mv - 1e-9)
            armed = True
            for k in range(ts.size):
                if not inw[k]:
                    continue
                if cond[k] and armed:
                    next_bar(di, d, a + k, 1 if diff[k] > 0 else -1)
                    armed = False
                elif not cond[k]:
                    armed = True
            continue
        if plan.entry.type == "at_time":
            ms, wend = [_resolve(plan.entry.at.clock, plan.entry.at.zone, d)], None
        else:
            if no_window(d, (plan.entry.window,)):
                continue
            w = _window(plan.entry.window, d)
            step = plan.entry.minutes * 60_000_000
            ms, wend = list(range(w[0], w[1], step)), w[1]
        day_ts = b.ts[a:z + 1]
        pos = np.searchsorted(day_ts, np.asarray(ms, dtype=np.int64), side="left")
        used: set[int] = set()
        for m, p in zip(ms, pos):
            j = a + int(p)
            ok = p < day_ts.size and b.first[j] < m + wait and (wend is None or b.ts[j] < wend)
            if not ok and m >= _resolve(T.BREAK_NY[0], T.NY, d):
                skip_due(m, d, "market_closed", "the daily halt: nothing trades from 17:00 to 18:00 New York time")
            elif not ok or j in used:
                skip_due(m, d, "no_bar", "no bar starts at this moment" if not ok else "its bar was taken by an earlier entry")
            else:
                used.add(j)
                due_by_day.setdefault(di, []).append((j, m, 0))

    if only is not None:
        due_by_day = {di: [x for x in dues if _iso_us(b.ts[x[0]]) in only] for di, dues in due_by_day.items()}
    if ex.flat_at is not None and not ex.overnight:  # a trade that could only be closed after its flat time is not opened
        for di, dues in due_by_day.items():
            fm = _resolve(ex.flat_at.clock, ex.flat_at.zone, b.days[di])
            for j, m, _ in dues:
                if b.end[j] > fm:
                    skip_due(m, b.days[di], "after_flat", "the trade could not be closed at its flat time any more")
            due_by_day[di] = [x for x in dues if b.end[x[0]] <= fm]

    trades: list[tuple[_Trade, dict]] = []
    last_side = [None]
    next_id = [1]

    def make(j: int, side: int, q: int, dist: dict, tp: list, reason: str, link, with_adds: bool):
        t = _Trade()
        t.id, t.i0, t.side, t.q, t.dist, t.tpts, t.reason, t.link, t.with_adds = next_id[0], j, side, q, dist, tp, reason, link, with_adds
        next_id[0] += 1
        t.avg = round_to_tick(b.o[j] + side * slip * tick, tick)
        t.stop0 = round_to_tick(t.avg - side * dist["stop"], tick) if "stop" in dist else None
        tg = [(round_to_tick(t.avg + side * p, tick), x.fraction) for x, p in zip(ex.targets, tp)]
        t.targets0 = sorted(tg, key=lambda x: x[0] * side)
        # rule 5: what a full stop costs. The stop is placed from the entry price that already includes the entry's slippage, so only the
        # stop fill's own slippage is added to the distance, with the two commissions.
        t.risk = (dist["stop"] * mult + slip * tv + 2 * comm) * q if "stop" in dist else None
        return (t, _path(b, t, ctx))

    def admit_day(di: int, cutoff: int | None, active: list) -> tuple[list, list]:
        """Admit the day's entries in order; entries filling after `cutoff` are skipped by the daily loss limit. A position closed at
        a roll on the bar before this trade date's first is opened again first (plan.roll "reopen")."""
        new, skips = [], []
        count = 0
        if plan.roll == "reopen":
            a0 = int(b.day_start[di])
            for t, r in sorted((x for x in trades if x[1]["exit_i"] == a0 - 1 and x[1]["exit_reason"] == "roll"), key=lambda x: x[0].id):
                new.append(make(a0, t.side, r["fills"][-1]["contracts"], {k: v for k, v in t.dist.items() if not k.startswith("add")}, t.tpts,
                                "roll_reopen", t.id, False))
        for j, m, hint in due_by_day.get(di, []):
            def skip(reason, detail=""):
                skips.append({"time": _iso_us(m), "trade_date": b.days[di].isoformat(), "reason": reason, "detail": detail})
            if cutoff is not None and j > cutoff:
                skip("daily_loss_limit", "the daily loss limit was reached earlier this trade date")
                continue
            if acct.max_trades_per_day is not None and count >= acct.max_trades_per_day:
                skip("max_trades_per_day")
                continue
            live = [x for x in active + new if b.end[x[1]["exit_i"]] > b.ts[j]]
            if len(live) >= acct.max_open_trades:
                skip("max_open_trades")
                continue
            dist = {}
            bad = False
            for key, dd in (("stop", ex.stop), ("trail", ex.trail.distance if ex.trail else None), ("trail_after", ex.trail.after if ex.trail else None),
                            ("be", ex.break_even.after if ex.break_even else None)) + tuple((f"add{k}", x.after) for k, x in enumerate(plan.adds)):
                if dd is not None:
                    dist[key] = _distance(dd, b, j, tick, daily)
                    bad = bad or dist[key] is None
            tp = [_distance(tg.distance, b, j, tick, daily) for tg in ex.targets]
            if bad or any(x is None for x in tp):
                skip("distance_unavailable", "not enough bars before the entry, inside its segment, for the average true range")
                continue
            per = dist["stop"] * mult + slip * tv + 2 * comm if "stop" in dist else None  # rule 5, as in make()
            if plan.size.contracts is not None:
                q = plan.size.contracts
            else:
                if plan.size.risk_dollars is not None:
                    R = plan.size.risk_dollars
                else:
                    done = sum(r["pnl"] for (_, r) in trades + new if b.end[r["exit_i"]] <= b.ts[j])  # closed before this entry
                    R = plan.size.risk_percent / 100.0 * (acct.equity + done)
                q = int(math.floor(R / per + 1e-9))
                if q < 1:
                    skip("risk_too_small", f"one contract risks {per:.2f} dollars, more than {R:.2f}")
                    continue
            now = _iso_us(b.ts[j])
            held = sum(x[0].q - sum(f["contracts"] for f in x[1]["fills"][1:] if f["time"] <= now) for x in live)  # partial exits already made
            if acct.max_contracts is not None and held + q > acct.max_contracts:
                skip("max_contracts")
                continue
            if plan.direction == "long":
                side = 1
            elif plan.direction == "short":
                side = -1
            elif plan.direction == "random":
                side = 1 if hashlib.sha256(f"{plan.seed}|{_iso_us(b.ts[j])}".encode()).digest()[0] % 2 == 0 else -1
            elif plan.direction == "follow":
                side = hint
            elif plan.direction == "fade":
                side = -hint
            else:
                side = 1 if last_side[0] is None else -last_side[0]
            last_side[0] = side
            new.append(make(j, side, q, dist, tp, plan.entry.type, None, True))
            count += 1
        return new, skips

    carried: list = []  # trades still open at the start of a trade date
    for di in range(len(b.days)):
        a, z = int(b.day_start[di]), int(b.day_end[di])
        saved_side, saved_id = last_side[0], next_id[0]
        new, skips = admit_day(di, None, carried)
        if acct.daily_loss_limit is not None:
            tot = np.zeros(z - a + 1)
            for t, r in carried + new:
                # Rule 10 counts what a trade made or lost during THIS trade date: a trade carried in from an earlier date starts the
                # date at its running result at the last bar before the date's first bar, not at zero.
                base = r["close_series"][a - 1 - t.i0] if t.i0 < a else 0.0
                lo, hi = max(t.i0, a), min(r["exit_i"], z)
                if hi >= lo:
                    cs = np.asarray(r["close_series"][lo - t.i0: hi - t.i0 + 1])
                    tot[lo - a: hi - a + 1] += cs - base
                if a <= r["exit_i"] < z:
                    tot[r["exit_i"] - a + 1:] += r["pnl"] - base
            hit = np.flatnonzero(tot <= -acct.daily_loss_limit + 1e-9)
            if hit.size:
                k = a + int(hit[0])
                last_side[0], next_id[0] = saved_side, saved_id
                new, skips = admit_day(di, k, carried)
                cut = []
                for t, r in carried + new:
                    if t.i0 <= k < r["exit_i"]:
                        r = _path(b, t, ctx, forced=k)
                    cut.append((t, r))
                carried_ids = {id(x[0]) for x in carried}
                carried = [x for x in cut if id(x[0]) in carried_ids]
                new = [x for x in cut if id(x[0]) not in carried_ids]
        # carried trades are already listed in `trades`; replace them with their (possibly cut) paths
        for t, r in carried:
            for n_, (tt, _) in enumerate(trades):
                if tt is t:
                    trades[n_] = (t, r)
        trades.extend(new)
        skipped.extend(skips)
        carried = [(t, r) for (t, r) in carried + new if r["exit_i"] > z]

    out_trades = []
    amb_bars = resolved = differ = 0
    successor = {t.link: t.id for t, _ in trades if t.link is not None}
    for t, r in sorted(trades, key=lambda x: x[0].id):
        amb_bars += r["amb_bars"]
        resolved += r["resolved"]
        differ += r["differ"]
        e = r["exit_i"]
        marks = r["marks"]
        out_trades.append({
            "entry_time": _iso_us(b.ts[t.i0]), "exit_time": _iso_us(b.end[e]), "trade_date": b.days[b.day_of[e]].isoformat(),
            "pnl": r["pnl"], "costs": r["commission"] + r["slippage"], "contracts": r["max_q"],
            # mfe: only prices known to come while the trade was open. An exit at the exit bar's close (a time exit, the loss limit) held
            # through the whole bar; a stop or target inside the bar may come before the bar's best price, so then that bar is in
            # mfe_upper only and mfe has the bars before it and the result the trade left with (rule 12)
            "mfe": max(0.0, max(m["high"] for m in marks)) if r["exit_reason"] in _AT_CLOSE else max([0.0, r["pnl"]] + [m["high"] for m in marks[:-1]]),
            "mfe_upper": max(0.0, max(m["high"] for m in marks)),
            "mae": min(0.0, min(m["low"] for m in marks)), "marks": marks,
            "id": t.id, "root": spec.root, "series": b.series, "contract": b.contract[t.i0], "segment": int(b.seg[t.i0]),
            "side": "long" if t.side > 0 else "short", "entry_trade_date": b.days[b.day_of[t.i0]].isoformat(),
            "entry_price": r["entry_price"], "exit_price": r["exit_price"], "entry_reason": t.reason, "exit_reason": r["exit_reason"],
            "fills": r["fills"], "stop_price": t.stop0, "target_prices": [x[0] for x in t.targets0], "risk": t.risk,
            "r": (r["pnl"] / t.risk) if t.risk else None, "gross": r["gross"], "commission": r["commission"], "slippage": r["slippage"],
            "points": r["gross"] / (mult * t.q), "bars": e - t.i0 + 1, "minutes": (b.end[e] - b.ts[t.i0]) / 60_000_000,
            "ambiguous": r["ambiguous"], "linked_to": t.link if t.link is not None else successor.get(t.id),
        })
    skipped.sort(key=lambda s: (s["time"], s["reason"]))
    counts: dict[str, int] = {}
    for s in skipped:
        counts[s["reason"]] = counts.get(s["reason"], 0) + 1
    by_day: dict[str, list] = {}
    for tr in out_trades:
        by_day.setdefault(tr["trade_date"], []).append(tr["pnl"])
    equity, eq = [], acct.equity
    for d in b.days:
        got = by_day.get(d.isoformat(), [])
        eq += sum(got)
        equity.append({"trade_date": d.isoformat(), "equity": eq, "realised": sum(got), "trades": len(got)})
    notes = ["a trade was still open at the last bar of the data and was closed there (end_of_data)"] if any(
        x["exit_reason"] == "end_of_data" for x in out_trades) else []
    if costs.commission_per_side is None:
        notes.append(f"commission {comm:.2f} dollars a contract a side is the specification's assumption, not a broker's quote")
    late_adds = sum(r["late_adds"] for _, r in trades)
    if late_adds:
        notes.append(f"contracts were not added {late_adds} time{'s' if late_adds != 1 else ''}, because no bar followed the move within five minutes")
    return {"convention": convention, "trades": out_trades, "skipped": skipped, "skipped_counts": counts,
            "entries_due": len(out_trades) + len(skipped),
            "ambiguous": {"bars": amb_bars, "trades": sum(1 for x in out_trades if x["ambiguous"]), "resolved_with_finer_bars": resolved,
                          "finer_differ": differ},  # left open because the finer bars stored there are together another bar
            "equity": equity, "notes": notes}


# ----------------------------------------------------------------------------- the check and the figures
_EXACT = ("entry_time", "exit_time", "trade_date", "side", "contracts", "contract", "segment", "entry_reason", "exit_reason", "linked_to")
_PRICES = ("entry_price", "exit_price", "stop_price")
_MONEY = ("pnl", "costs", "gross", "commission", "slippage", "mfe", "mfe_upper", "mae", "risk")


def compare(a: T.EngineResult, b: T.EngineResult) -> dict:
    diffs: list[dict] = []
    ta, tb = a.get("trades", []), b.get("trades", [])
    if len(ta) != len(tb):
        diffs.append({"trade": None, "field": "trades", "first": len(ta), "second": len(tb)})
    for x, y in zip(ta, tb):
        tid = x.get("id")
        for f in _EXACT:
            if x.get(f) != y.get(f):
                diffs.append({"trade": tid, "field": f, "first": x.get(f), "second": y.get(f)})
        for f in _PRICES:
            u, v = x.get(f), y.get(f)
            if (u is None) != (v is None) or (u is not None and abs(u - v) > 1e-9):
                diffs.append({"trade": tid, "field": f, "first": u, "second": v})
        if [round(p, 9) for p in x.get("target_prices", [])] != [round(p, 9) for p in y.get("target_prices", [])]:
            diffs.append({"trade": tid, "field": "target_prices", "first": x.get("target_prices"), "second": y.get("target_prices")})
        for f in _MONEY:
            u, v = x.get(f), y.get(f)
            if (u is None) != (v is None) or (u is not None and abs(u - v) > 0.005):
                diffs.append({"trade": tid, "field": f, "first": u, "second": v})
        fa, fb = x.get("fills", []), y.get("fills", [])
        if len(fa) != len(fb) or any(p["time"] != q["time"] or p["contracts"] != q["contracts"] or p["reason"] != q["reason"]
                                     or abs(p["price"] - q["price"]) > 1e-9 for p, q in zip(fa, fb)):
            diffs.append({"trade": tid, "field": "fills", "first": fa, "second": fb})
        ma, mb = x.get("marks", []), y.get("marks", [])
        if len(ma) != len(mb) or any(p["time"] != q["time"] or any(abs(p[k] - q[k]) > 0.005 for k in ("low", "high", "close")) for p, q in zip(ma, mb)):
            first_bad = next((n for n, (p, q) in enumerate(zip(ma, mb)) if p != q), None)
            diffs.append({"trade": tid, "field": "marks", "first": ma[first_bad] if first_bad is not None and first_bad < len(ma) else len(ma),
                          "second": mb[first_bad] if first_bad is not None and first_bad < len(mb) else len(mb)})
        if x.get("ambiguous") != y.get("ambiguous"):
            diffs.append({"trade": tid, "field": "ambiguous", "first": x.get("ambiguous"), "second": y.get("ambiguous")})
    sa = [(s["time"], s["reason"]) for s in a.get("skipped", [])]
    sb = [(s["time"], s["reason"]) for s in b.get("skipped", [])]
    if sa != sb:
        diffs.append({"trade": None, "field": "skipped", "first": sa[:12], "second": sb[:12]})
    if a.get("ambiguous") != b.get("ambiguous"):
        diffs.append({"trade": None, "field": "ambiguous", "first": a.get("ambiguous"), "second": b.get("ambiguous")})
    return {"agree": not diffs, "differences": diffs, "differences_total": len(diffs), "trades": len(ta)}


def summarise(result: T.EngineResult, plan, spec) -> dict:
    tr = result.get("trades", [])
    pnl = [t["pnl"] for t in tr]
    win = [p for p in pnl if p > 0]
    loss = [p for p in pnl if p <= 0]
    eq, peak, dd = 0.0, 0.0, 0.0
    for t in sorted(tr, key=lambda t: (t["exit_time"], t["id"])):
        eq += t["pnl"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)

    def group(key):
        out: dict[str, dict] = {}
        for t in tr:
            k = key(t)
            g = out.setdefault(k, {"trades": 0, "net_pnl": 0.0})
            g["trades"] += 1
            g["net_pnl"] += t["pnl"]
        return out
    rs = [t["r"] for t in tr if t.get("r") is not None]
    return {
        "trades": len(tr), "winners": len(win), "losers": len(loss),
        "win_rate_percent": 100.0 * len(win) / len(tr) if tr else None,
        # gross_pnl is after slippage (slippage is inside the fill prices); gross_pnl_before_slippage - total_costs = net_pnl (F9)
        "net_pnl": sum(pnl), "gross_pnl": sum(t["gross"] for t in tr), "total_costs": sum(t["costs"] for t in tr),
        "gross_pnl_before_slippage": sum(t["gross"] + t["slippage"] for t in tr),
        "commission": sum(t["commission"] for t in tr), "slippage": sum(t["slippage"] for t in tr),
        "average_trade": sum(pnl) / len(tr) if tr else None, "average_winner": sum(win) / len(win) if win else None,
        "average_loser": sum(loss) / len(loss) if loss else None,
        "profit_factor": (sum(win) / -sum(loss)) if loss and sum(loss) < 0 else None,
        "average_r": sum(rs) / len(rs) if rs else None, "max_drawdown_dollars": dd,
        "largest_winner": max(pnl) if pnl else None, "largest_loser": min(pnl) if pnl else None,
        "average_minutes": sum(t["minutes"] for t in tr) / len(tr) if tr else None,
        "long_trades": sum(1 for t in tr if t["side"] == "long"), "short_trades": sum(1 for t in tr if t["side"] == "short"),
        "by_exit_reason": group(lambda t: t["exit_reason"]),
        "by_weekday": group(lambda t: ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[date.fromisoformat(t["entry_trade_date"]).weekday()]),
        "by_year": group(lambda t: t["trade_date"][:4]),
        "entries_due": result.get("entries_due", 0), "skipped": dict(result.get("skipped_counts", {})),
        "ambiguous_trades": result.get("ambiguous", {}).get("trades", 0),
        "resolved_with_finer_bars": result.get("ambiguous", {}).get("resolved_with_finer_bars", 0),
    }


def run(frame, info, spec, plan, finer=None) -> dict:
    """Both conventions on both implementations. Figures only when the engine and the reference agree trade for trade."""
    from strata.futures import engine_ref
    t0 = _time.perf_counter()
    cons = simulate(frame, info, spec, plan, "conservative", finer)
    opt = simulate(frame, info, spec, plan, "optimistic", finer)
    t1 = _time.perf_counter()
    rc = engine_ref.simulate(frame, info, spec, plan, "conservative", finer)
    ro = engine_ref.simulate(frame, info, spec, plan, "optimistic", finer)
    t2 = _time.perf_counter()
    c1, c2 = compare(cons, rc), compare(opt, ro)
    diffs = [dict(d, convention="conservative") for d in c1["differences"]] + [dict(d, convention="optimistic") for d in c2["differences"]]
    agree = c1["agree"] and c2["agree"]
    check = {"agree": agree, "method": "every trade calculated twice, by the engine and by a plain-loop reference, under both conventions; "
                                       "compared trade for trade (times, reasons, fills, prices to 1e-9, dollars and marks to 0.005)",
             "differences": diffs[:12], "differences_total": len(diffs), "trades_compared": c1["trades"] + c2["trades"]}
    seconds = {"engine": round(t1 - t0, 4), "reference": round(t2 - t1, 4)}
    if not agree:
        return {"status": "withheld", "unconfirmed": {"conservative": cons, "optimistic": opt}, "check": check, "seconds": seconds}
    figs = summarise(cons, plan, spec)
    so = summarise(opt, plan, spec)
    figs["net_pnl_optimistic"] = so["net_pnl"]
    figs["win_rate_percent_optimistic"] = so["win_rate_percent"]
    return {"status": "confirmed", "conservative": cons, "optimistic": opt, "figures": figs, "check": check, "seconds": seconds}
