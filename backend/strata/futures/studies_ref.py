"""The second calculation of a futures path or session study: the one that checks `strata.futures.studies`.

Written to be read beside docs/FUTURES_DESIGN.md section 6 and nothing else: plain loops over the bars one at a time, its
own trade dates (worked out from each bar's start in New York time, not read from the frame's column) and its own clock
arithmetic (a moment is found by stepping minute by minute through the trade date until the clock in its zone reads that
time). It imports nothing from `studies.py` or `sessions.py`, so that an error in either shows as a disagreement.

    calculate(frame, info, spec, plan, other=None, finer=None) -> dict      the envelope of section 6
"""
from __future__ import annotations

import hashlib
import math
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from strata.futures import types as T

NEW_YORK = ZoneInfo("America/New_York")
UTC = timezone.utc
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
NAMED_FOR_RELATIONSHIP = ("asia", "london", "ny_morning", "ny_afternoon", "rth")
# Design section 6: the driftless baseline is given only when at most this percent of the paths reached neither level.
NEITHER_LIMIT_FOR_BASELINE = 2.0


# ============================================================================ small arithmetic, written out
def _iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime(T.ISO_FORMAT)


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def _quantile(xs, q):
    """Linear interpolation between the two nearest ranks (numpy's default), written out."""
    if not xs:
        return None
    v = sorted(xs)
    pos = q * (len(v) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def _median(xs):
    return _quantile(xs, 0.5)


def _pct(k, n):
    return 100.0 * k / n if n else None


def _corr(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(sxx * syy)


def _beta(ys, xs):
    """Change of y for one unit of x."""
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


def _std(xs):
    n = len(xs)
    if n < 2:
        return None
    m = sum(xs) / n
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))


def _to_tick(points: float, tick: float) -> float:
    """Nearest tick, halves away from zero, at least one tick (section 5, convention 3)."""
    q = (Decimal(repr(points)) / Decimal(repr(tick))).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return float(max(q, Decimal(1)) * Decimal(repr(tick)))


# ============================================================================ trade dates and clocks
def _trade_date(ts: datetime) -> date:
    ny = ts.astimezone(NEW_YORK)
    return ny.date() + timedelta(days=1) if ny.hour >= 18 else ny.date()


def _span(d: date) -> tuple[datetime, datetime]:
    a = datetime((d - timedelta(days=1)).year, (d - timedelta(days=1)).month, (d - timedelta(days=1)).day, 18, 0, tzinfo=NEW_YORK)
    b = datetime(d.year, d.month, d.day, 18, 0, tzinfo=NEW_YORK)
    return a.astimezone(UTC), b.astimezone(UTC)


class Clock:
    """Finds the instant of a clock time in a zone inside trade date d by stepping through the trade date minute by minute."""

    def __init__(self):
        self.cache: dict = {}

    def find(self, clock: str, zone: str, d: date):
        key = (clock, zone, d)
        if key not in self.cache:
            z = ZoneInfo(zone)
            a, b = _span(d)
            found = None
            t = a
            while t < b:
                if t.astimezone(z).strftime("%H:%M") == clock:
                    found = t
                    break
                t += timedelta(minutes=1)
            self.cache[key] = found
        return self.cache[key]


def _window_ends(window: T.Window):
    if window.session:
        sc, sz, ec, ez, _ = T.SESSION_DEFS[window.session]
    else:
        sc = sz = ec = ez = None
    if window.start is not None:
        sc, sz = window.start.clock, window.start.zone
    if window.end is not None:
        ec, ez = window.end.clock, window.end.zone
    return sc, sz, ec, ez


def _window_label(window: T.Window) -> str:
    if window.label:
        return window.label
    if window.session and window.start is None and window.end is None:
        return window.session
    sc, sz, ec, ez = _window_ends(window)
    return f"{sc} {sz} to {ec} {ez}"


# ============================================================================ the bars
class Day:
    def __init__(self, d):
        self.d = d
        self.bars: list[dict] = []


class Data:
    def __init__(self, frame, plan_period=None, weekdays=None):
        self.bars = []
        for i, r in enumerate(frame.iter_rows(named=True)):
            ts = r["ts"]
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            b = {"i": i, "ts": ts, "open": r["open"], "high": r["high"], "low": r["low"], "close": r["close"], "volume": r["volume"],
                 "segment": r["segment"], "td": _trade_date(ts), "sec": int(r["bar_seconds"])}
            traded = r.get("opens") or ts  # a bar made here from smaller ones: when the first of them starts
            b["late"] = traded - ts >= timedelta(minutes=T.ENTRY_GRACE_MINUTES)
            self.bars.append(b)
        self.bar_seconds = self.bars[0]["sec"] if self.bars else 0
        self.days: dict[date, Day] = {}
        for b in self.bars:
            self.days.setdefault(b["td"], Day(b["td"])).bars.append(b)
        self.dates = sorted(self.days)
        self.last_ts = max((b["ts"] for b in self.bars), default=None)
        # where the bars of a trade date usually stop, as a New York clock time (at the latest 17:00): the middle date when they are put in order
        order = []
        for d in self.dates:
            stop = max(b["ts"] for b in self.days[d].bars) + timedelta(seconds=self.bar_seconds)
            order.append(min(stop, datetime(d.year, d.month, d.day, 17, 0, tzinfo=NEW_YORK)).astimezone(NEW_YORK))
        order.sort(key=lambda t: (t.hour < 18, t.hour, t.minute))  # the evening of a trade date comes before its morning
        self.usual_end = order[len(order) // 2].strftime("%H:%M") if order else None
        start = getattr(plan_period, "start", None) if plan_period is not None else None
        end = getattr(plan_period, "end", None) if plan_period is not None else None
        self.in_period = [d for d in self.dates if (start is None or d >= start) and (end is None or d <= end)
                          and (not weekdays or WEEKDAYS[d.weekday()] in weekdays)]


class Ctx:
    def __init__(self, data: Data, spec, plan, finer=None):
        self.data, self.spec, self.plan = data, spec, plan
        self.clock = Clock()
        self.bar = timedelta(seconds=data.bar_seconds)
        self.fine = finer
        self.fine_bar = timedelta(seconds=int(finer["bar_seconds"][0])) if finer is not None else self.bar
        self.edge = max(timedelta(minutes=T.WINDOW_EDGE_MINUTES), self.bar)
        self.five = timedelta(minutes=T.ENTRY_GRACE_MINUTES)
        self.left: dict[str, int] = {}
        self.examples: dict[str, list[str]] = {}
        self.used: set = set()

    def leave(self, reason: str, d: date) -> None:
        self.left[reason] = self.left.get(reason, 0) + 1
        ex = self.examples.setdefault(reason, [])
        if str(d) not in ex and len(ex) < 5:
            ex.append(str(d))

    def bounds(self, window: T.Window, d: date):
        sc, sz, ec, ez = _window_ends(window)
        s = self.clock.find(sc, sz, d)
        e = self.clock.find(ec, ez, d)
        if s is None or e is None or e <= s:
            return None
        return s, e

    def window_bars(self, window: T.Window, d: date):
        """(status, bars, start, end) of a window on trade date d, by section 3's rules."""
        be = self.bounds(window, d)
        if be is None:
            return "window_missing", [], None, None
        s, e = be
        day = self.data.days.get(d)
        bars = [b for b in (day.bars if day else []) if b["ts"] >= s and b["ts"] + self.bar <= e]
        return self._status(bars, s, e), bars, s, e

    def _status(self, bars, s, e):
        if not bars:
            return "window_missing"
        if len({b["segment"] for b in bars}) > 1:
            return "spans_roll"
        # step through the clock from the window's start by whole bars: its first bar must begin on one of those steps (within five minutes), and in the
        # same way its end must be a whole number of bars after the last one began. Otherwise a stored bar lies across the start or the end
        step, last = s, bars[-1]["ts"]
        while step + self.bar <= bars[0]["ts"]:
            step += self.bar
        while last + self.bar <= e:
            last += self.bar
        if bars[0]["ts"] - step >= self.five or e - last >= self.five:
            return "window_between_bars"
        expected = (e - s) / self.bar
        if bars[0]["ts"] - s > self.edge or e - (bars[-1]["ts"] + self.bar) > self.edge or len(bars) < T.WINDOW_MIN_COVERAGE * expected:
            return "window_incomplete"
        return "ok"

    def points(self, dist: T.Distance, ref_price: float, anchor: dict):
        """A distance in points (section 5, convention 3); None when it cannot be worked out."""
        if dist.points is not None:
            p = dist.points
        elif dist.ticks is not None:
            p = dist.ticks * self.spec.tick_size
        elif dist.percent is not None:
            p = ref_price * dist.percent / 100.0
        else:
            if dist.atr_of == "day":
                raise ValueError("a distance in daily average true range is not available in futures studies yet; use atr_of 'bar'")
            k = anchor["i"]
            seg = anchor["segment"]
            trs = []
            j = k - 1
            while j >= 0 and len(trs) < dist.atr_bars:
                b = self.data.bars[j]
                if b["segment"] != seg:
                    break
                prev = self.data.bars[j - 1] if j - 1 >= 0 and self.data.bars[j - 1]["segment"] == seg else None
                tr = b["high"] - b["low"]
                if prev is not None:
                    tr = max(tr, abs(b["high"] - prev["close"]), abs(b["low"] - prev["close"]))
                trs.append(tr)
                j -= 1
            if len(trs) < dist.atr_bars:
                return None
            p = dist.atr * (sum(reversed(trs)) / len(trs))
        return _to_tick(p, self.spec.tick_size)

    # ------------------------------------------------------------------ entry moments and paths
    def moments(self, entries, d: date):
        """[(moment, window end or None)] of one trade date, or None when the entry window cannot be placed."""
        if entries.type == "at_time":
            t = self.clock.find(entries.at.clock, entries.at.zone, d)
            return [(t, None)] if t is not None else []
        be = self.bounds(entries.window, d)
        if be is None:
            return None
        s, e = be
        out = []
        t = s
        while t < e:
            out.append((t, e))
            t += timedelta(minutes=entries.minutes)
        return out

    def entry_bar(self, t, wend, d):
        day = self.data.days.get(d)
        for b in (day.bars if day else []):
            if t <= b["ts"] < t + self.five and (wend is None or b["ts"] + self.bar <= wend):
                return None if b["late"] else b  # its first price is not one of the moment asked
        return None

    def horizon_end(self, horizon: T.Horizon, entry: dict, d: date):
        day_end = _span(d)[1]
        if horizon.minutes is not None:
            return min(entry["ts"] + timedelta(minutes=horizon.minutes), day_end)
        if horizon.until is not None:
            u = self.clock.find(horizon.until.clock, horizon.until.zone, d)
            return u if u is not None else day_end
        return day_end

    def path(self, entry: dict, end: datetime, d: date):
        """The bars from the entry bar through the last bar ending by `end`, same trade date; 'spans_roll' when the segment changes."""
        out = []
        for b in self.data.days[d].bars:
            if b["ts"] >= entry["ts"] and b["ts"] + self.bar <= end:
                if b["segment"] != entry["segment"]:
                    return "spans_roll"
                out.append(b)
        return out

    def entry_items(self, entries, horizon, also_cut_short=False):
        """Every usable (trade date, entry bar, path, horizon end); left-out moments counted by reason. A path whose bars stop too soon is left
        out, or, when asked for and not on the last date of the data, given with None for its horizon end."""
        items = []
        for d in self.data.in_period:
            ms = self.moments(entries, d)
            if ms is None:
                self.leave("window_missing", d)
                continue
            if not ms:
                self.leave("no_bar", d)
                continue
            for t, wend in ms:
                if t.astimezone(NEW_YORK).hour == 17:  # the hour the market is closed every day
                    self.leave("market_closed", d)
                    continue
                b = self.entry_bar(t, wend, d)
                if b is None:
                    self.leave("no_bar", d)
                    continue
                end = self.horizon_end(horizon, b, d)
                p = self.path(b, end, d)
                if p == "spans_roll":
                    self.leave("spans_roll", d)
                    continue
                if not p:
                    self.leave("path_too_short", d)
                    continue
                close = datetime(d.year, d.month, d.day, 17, 0, tzinfo=NEW_YORK).astimezone(UTC)  # the trade date's normal close
                should_end = min(end, close)
                let_by = self.bar  # section 6: how much of the path's end may be without bars
                if p[-1]["ts"] != self.data.last_ts:  # inside the data a few minutes without a trade are ordinary, up to a fifth of the path
                    if horizon.until is None and horizon.minutes is None:
                        should_end = self.clock.find(self.data.usual_end, "America/New_York", d) or should_end
                    let_by = max(let_by, min(self.five, (should_end - b["ts"]) / 5))
                if should_end - (p[-1]["ts"] + self.bar) > let_by:
                    if also_cut_short and p[-1]["ts"] != self.data.last_ts:
                        items.append((d, b, p, None))
                    else:
                        self.leave("path_incomplete", d)  # the bars stop before this path's horizon, so how it ended is not known
                    continue
                items.append((d, b, p, end))
        return items


def _side_of(seed: int, when: str) -> str:
    return "long" if hashlib.sha256(f"{seed}|{when}".encode()).digest()[0] % 2 == 0 else "short"


def _race(path, up_level, down_level, up_name, down_name):
    """Which of two levels (one above, one below) a path reaches first: (name, bar) or ('both_in_one_bar', bar) or ('neither', None).
    A level the bar's open is already past is reached first, at the open: that order is known."""
    for b in path:
        if b["open"] >= up_level:
            return up_name, b
        if b["open"] <= down_level:
            return down_name, b
        hu = b["high"] >= up_level
        hd = b["low"] <= down_level
        if hu and hd:
            return "both_in_one_bar", b
        if hu:
            return up_name, b
        if hd:
            return down_name, b
    return "neither", None


def _stored_inside(c: Ctx, bar: dict) -> list[dict]:
    """Every finer bar that begins inside one bar of the plan, in order; none when no finer bars were given."""
    if c.fine is None:
        return []
    return list(c.fine.filter((c.fine["ts"] >= bar["ts"]) & (c.fine["ts"] < bar["ts"] + c.bar)).iter_rows(named=True))


def _another_bar(c: Ctx, bar: dict) -> bool:
    """Finer bars are stored inside this bar and are not it: the highest or the lowest price among them is another one, by half a tick or more."""
    parts = _stored_inside(c, bar)
    if not parts:
        return False
    top, bottom = parts[0]["high"], parts[0]["low"]
    for f in parts[1:]:
        top, bottom = max(top, f["high"]), min(bottom, f["low"])
    half = c.spec.tick_size / 2
    return not (-half < top - bar["high"] < half and -half < bottom - bar["low"] < half)


def _inside(c: Ctx, bar: dict):
    """The finer bars of one bar of the plan in order, up to the first that is missing, and whether none is. Nothing when together they are not this bar."""
    out, t = [], bar["ts"]
    for f in [] if _another_bar(c, bar) else _stored_inside(c, bar):
        if f["ts"] != t:
            break
        out.append(f)
        t += c.fine_bar
    return out, t == bar["ts"] + c.bar


def _after_the_break(c: Ctx, bar: dict, side: str, level: float, cont: float, rev: float):
    """A bar that broke the level after its open and touched the reversal level too, told again by its finer bars: which came first after the
    break ("continuation", "reversal"), "neither" when the touch came before the break and nothing after it in this bar, None when unknown."""
    parts, whole = _inside(c, bar)
    broken = False
    for f in parts:
        if side == "high":
            breaks, opens_past = f["high"] > level, f["open"] > level
            opens_far, opens_back, goes_far, comes_back = f["open"] >= cont, f["open"] <= rev, f["high"] >= cont, f["low"] <= rev
        else:
            breaks, opens_past = f["low"] < level, f["open"] < level
            opens_far, opens_back, goes_far, comes_back = f["open"] <= cont, f["open"] >= rev, f["low"] <= cont, f["high"] >= rev
        if not broken and not breaks:
            continue
        if not broken and not opens_past:  # the break is somewhere inside this finer bar
            broken = True
            if comes_back:
                return None
            if goes_far:
                return "continuation"
            continue
        broken = True  # this finer bar lies wholly after the break
        if opens_far or opens_back:
            return "continuation" if opens_far else "reversal"
        if goes_far and comes_back:
            return None
        if goes_far or comes_back:
            return "continuation" if goes_far else "reversal"
    return "neither" if broken and whole else None  # nothing after the break, and every finer bar is there: the touch was before it


def _minutes(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 60.0


# ============================================================================ the measures
def _first_passage(c: Ctx, m: T.FirstPassage):
    rows = []
    for d, b, path, whole in c.entry_items(m.entries, m.horizon, also_cut_short=True):
        entry = b["open"]
        tp = c.points(m.target, entry, b)
        sp = c.points(m.stop, entry, b)
        if tp is None or sp is None:
            c.leave("distance_unavailable", d)
            continue
        when = _iso(b["ts"])
        sides = ["long", "short"] if m.side == "both" else [_side_of(c.plan.seed, when)] if m.side == "random" else [m.side]
        for side in sides:
            if side == "long":
                tgt, stp = entry + tp, entry - sp
                out, hit = _race(path, tgt, stp, "target", "stop")
            else:
                tgt, stp = entry - tp, entry + sp
                out, hit = _race(path, stp, tgt, "stop", "target")
            if hit is None and whole is None:  # neither level by the time the bars stopped, and the time asked was not over
                c.leave("path_incomplete", d)
                continue
            rows.append({"time": when, "trade_date": str(d), "side": side, "entry": entry, "target_price": tgt, "stop_price": stp,
                         "target_points": tp, "stop_points": sp, "outcome": out,
                         "minutes": _minutes(b["ts"], hit["ts"] + c.bar) if hit is not None else None})
            c.used.add(d)
    figures = {}
    groups = (["long", "short"] if m.side in ("both", "random") else [m.side]) + ["all"]
    for g in groups:
        rs = [r for r in rows if g == "all" or r["side"] == g]
        n = len(rs)
        t = sum(1 for r in rs if r["outcome"] == "target")
        s = sum(1 for r in rs if r["outcome"] == "stop")
        bb = sum(1 for r in rs if r["outcome"] == "both_in_one_bar")
        ne = sum(1 for r in rs if r["outcome"] == "neither")
        dec = t + s + bb
        figures[g] = {"entries": n, "target_first": t, "stop_first": s, "both_in_one_bar": bb, "neither": ne,
                      "target_first_percent": _pct(t, t + s), "target_first_percent_low": _pct(t, dec), "target_first_percent_high": _pct(t + bb, dec),
                      "neither_percent": _pct(ne, n),
                      "median_minutes_to_target": _median([r["minutes"] for r in rs if r["outcome"] == "target"]),
                      "median_minutes_to_stop": _median([r["minutes"] for r in rs if r["outcome"] == "stop"]),
                      "break_even_percent": _mean([100.0 * r["stop_points"] / (r["stop_points"] + r["target_points"]) for r in rs])}
    undecided = sum(1 for r in rows if r["outcome"] == "neither")
    if not rows or 100.0 * undecided / len(rows) <= NEITHER_LIMIT_FOR_BASELINE:
        baseline = {"break_even_percent": figures["all"]["break_even_percent"],
                    "words": "the share of decided entries a path without drift reaches the target first: stop / (stop + target)"}
    else:
        baseline = {"break_even_percent": None,
                    "words": f"not given: stop / (stop + target) holds only when every entry is decided, and more than "
                             f"{NEITHER_LIMIT_FOR_BASELINE:g}% of the entries reached neither level within the horizon"}
    return rows, figures, baseline


def _excursion(c: Ctx, m: T.Excursion):
    rows = []
    for d, b, path, _end in c.entry_items(m.entries, m.horizon):
        entry = b["open"]
        hi = max(x["high"] for x in path)
        lo = min(x["low"] for x in path)
        rows.append({"time": _iso(b["ts"]), "trade_date": str(d), "entry_clock": b["ts"].astimezone(NEW_YORK).strftime("%H:%M"), "entry": entry,
                     "up_points": max(0.0, hi - entry), "down_points": max(0.0, entry - lo), "end_points": path[-1]["close"] - entry,
                     "minutes": _minutes(b["ts"], path[-1]["ts"] + c.bar)})
        c.used.add(d)

    def summary(rs):
        ups = [r["up_points"] for r in rs]
        downs = [r["down_points"] for r in rs]
        return {"entries": len(rs), "up_mean": _mean(ups), "up_median": _median(ups), "up_p75": _quantile(ups, 0.75), "up_p90": _quantile(ups, 0.9),
                "down_mean": _mean(downs), "down_median": _median(downs), "down_p75": _quantile(downs, 0.75), "down_p90": _quantile(downs, 0.9),
                "ending_above_percent": _pct(sum(1 for r in rs if r["end_points"] > 0), len(rs))}
    figures = {"all": summary(rows), "by_entry_time": {}}
    for clock in sorted({r["entry_clock"] for r in rows}):
        figures["by_entry_time"][clock] = summary([r for r in rows if r["entry_clock"] == clock])
    return rows, figures, None


def _time_to_move(c: Ctx, m: T.TimeToMove):
    rows = []
    bounded = m.horizon.minutes is not None or m.horizon.until is not None
    for d, b, path, end in c.entry_items(m.entries, m.horizon):
        entry = b["open"]
        for mv in m.moves:
            hit = None
            for x in path:
                up = x["high"] - entry >= mv
                dn = entry - x["low"] >= mv
                if (m.direction == "up" and up) or (m.direction == "down" and dn) or (m.direction == "either" and (up or dn)):
                    hit = x
                    break
            censored = None
            if hit is None:
                censored = "horizon" if bounded and path[-1]["ts"] + c.bar >= end - c.bar else "session_end"
            rows.append({"time": _iso(b["ts"]), "trade_date": str(d), "entry": entry, "move": float(mv), "reached": hit is not None,
                         "minutes": _minutes(b["ts"], hit["ts"] + c.bar) if hit is not None else None, "censored": censored})
        c.used.add(d)
    figures = {}
    for mv in m.moves:
        rs = [r for r in rows if r["move"] == float(mv)]
        mins = [r["minutes"] for r in rs if r["reached"]]
        figures[f"{float(mv):g}"] = {"entries": len(rs), "reached": len(mins), "reached_percent": _pct(len(mins), len(rs)),
                                     "median_minutes": _median(mins), "q25_minutes": _quantile(mins, 0.25), "q75_minutes": _quantile(mins, 0.75),
                                     "censored": sum(1 for r in rs if r["censored"]),
                                     "censored_horizon": sum(1 for r in rs if r["censored"] == "horizon"),
                                     "censored_session_end": sum(1 for r in rs if r["censored"] == "session_end")}
    return rows, figures, None


def _window_row(c: Ctx, bars, d):
    o, cl = bars[0]["open"], bars[-1]["close"]
    hi = max(b["high"] for b in bars)
    lo = min(b["low"] for b in bars)
    vols = [b["volume"] for b in bars]
    vol = None if any(v is None for v in vols) else sum(vols)
    day = c.data.days[d].bars
    if len({b["segment"] for b in day}) == 1:
        dr = max(b["high"] for b in day) - min(b["low"] for b in day)
        dvs = [b["volume"] for b in day]
        dv = None if any(v is None for v in dvs) else sum(dvs)
    else:
        dr, dv = None, None
    return {"open": o, "close": cl, "high": hi, "low": lo, "change_points": cl - o, "change_percent": 100.0 * (cl - o) / o if o else None,
            "range_points": hi - lo, "up_points": hi - o, "down_points": o - lo, "volume": vol,
            "share_of_day_range": (hi - lo) / dr if dr else None,
            "share_of_day_volume": vol / dv if (vol is not None and dv) else None}


def _sessions(c: Ctx, m: T.SessionStats):
    rows = []
    labels = [_window_label(w) for w in m.windows]
    for d in c.data.in_period:
        for w, lab in zip(m.windows, labels):
            st, bars, _s, _e = c.window_bars(w, d)
            if st != "ok":
                c.leave(st, d)
                continue
            rows.append({"trade_date": str(d), "window": lab, **_window_row(c, bars, d)})
            c.used.add(d)
    figures = {}
    for lab in labels:
        rs = [r for r in rows if r["window"] == lab]
        f = {"dates": len(rs)}
        for k in ("change_points", "change_percent", "range_points", "up_points", "down_points"):
            f[f"mean_{k}"] = _mean([r[k] for r in rs if r[k] is not None])
            f[f"median_{k}"] = _median([r[k] for r in rs if r[k] is not None])
        f["up_days_percent"] = _pct(sum(1 for r in rs if r["change_points"] > 0), len(rs))
        f["mean_share_of_day_range"] = _mean([r["share_of_day_range"] for r in rs if r["share_of_day_range"] is not None])
        f["mean_share_of_day_volume"] = _mean([r["share_of_day_volume"] for r in rs if r["share_of_day_volume"] is not None])
        figures[lab] = f
    ranked = sorted(labels, key=lambda lab: (figures[lab]["mean_up_points"] is None, -(figures[lab]["mean_up_points"] or 0.0), lab))
    figures["ranked_by_mean_up_points"] = ranked
    by_range = sorted(labels, key=lambda lab: (figures[lab]["mean_range_points"] is None, -(figures[lab]["mean_range_points"] or 0.0), lab))
    figures["ranked_by_mean_range_points"] = by_range
    return rows, figures, None


def _session_conditional(c: Ctx, m: T.SessionConditional):
    change_of = {}
    for d in c.data.dates:  # the given window's change on every stored trade date, for the sigma history
        st, bars, _s, _e = c.window_bars(m.given, d)
        if st == "ok":
            change_of[d] = bars[-1]["close"] - bars[0]["open"]
    rows = []
    for d in c.data.in_period:
        g = c.bounds(m.given, d)
        t = c.bounds(m.then, d)
        if g is None or t is None:
            c.leave("window_missing", d)
            continue
        if g[1] > t[0]:
            c.leave("windows_overlap", d)
            continue
        gst, gbars, _a, _b = c.window_bars(m.given, d)
        if gst != "ok":
            c.leave(gst, d)
            continue
        tst, tbars, _a, _b = c.window_bars(m.then, d)
        if tst != "ok":
            c.leave(tst, d)
            continue
        if gbars[0]["segment"] != tbars[0]["segment"]:
            c.leave("spans_roll", d)
            continue
        gc = gbars[-1]["close"] - gbars[0]["open"]
        gp = 100.0 * gc / gbars[0]["open"]
        if m.move.points is not None:
            thr, val = m.move.points, gc
        elif m.move.percent is not None:
            thr, val = m.move.percent, gp
        else:
            k = c.data.dates.index(d)
            hist = [change_of[x] for x in c.data.dates[max(0, k - 60):k] if x in change_of]
            if len(hist) < 20:
                c.leave("not_enough_history", d)
                continue
            thr, val = m.move.sigma * _std(hist), gc
        q = val >= thr if m.move.op == ">=" else val <= thr
        tr = _window_row(c, tbars, d)
        rows.append({"trade_date": str(d), "given_change_points": gc, "given_change_percent": gp, "threshold": thr, "qualifies": q,
                     "then_change_points": tr["change_points"], "then_change_percent": tr["change_percent"], "then_range": tr["range_points"],
                     "then_up": tr["change_points"] > 0})
        c.used.add(d)

    def summary(rs):
        return {"dates": len(rs), "then_up_percent": _pct(sum(1 for r in rs if r["then_up"]), len(rs)),
                "then_mean_change": _mean([r["then_change_points"] for r in rs]), "then_median_change": _median([r["then_change_points"] for r in rs]),
                "then_mean_change_percent": _mean([r["then_change_percent"] for r in rs]), "then_mean_range": _mean([r["then_range"] for r in rs])}
    return rows, summary([r for r in rows if r["qualifies"]]), summary(rows)


def _level_break(c: Ctx, m: T.LevelBreak):
    rows = []
    sides = ["high", "low"] if m.side == "either" else [m.side]
    for d in c.data.in_period:
        ob = c.bounds(m.of, d)
        wb = c.bounds(m.watch, d)
        if ob is None or wb is None:
            c.leave("window_missing", d)
            continue
        if wb[0] < ob[1]:
            c.leave("windows_overlap", d)
            continue
        ost, obars, _a, _b = c.window_bars(m.of, d)
        if ost != "ok":
            c.leave(ost, d)
            continue
        wst, wbars, _a, _b = c.window_bars(m.watch, d)
        if wst != "ok":
            c.leave(wst, d)
            continue
        if obars[0]["segment"] != wbars[0]["segment"]:
            c.leave("spans_roll", d)
            continue
        H = max(b["high"] for b in obars)
        L = min(b["low"] for b in obars)
        # Watched from later than the range's end, an end that the price stands on or past at the first bar of the watch was not broken in the watch:
        # the date says nothing about that end, neither yes nor no.
        gone_by = {"high": wbars[0]["open"] >= H, "low": wbars[0]["open"] <= L} if ob[1] < wb[0] else {}
        for side in sides:
            if gone_by.get(side):
                c.leave("already_beyond_high" if side == "high" else "already_beyond_low", d)
                continue
            level = H if side == "high" else L
            brk = None
            for k, b in enumerate(wbars):
                if (side == "high" and b["high"] > level) or (side == "low" and b["low"] < level):
                    brk = k
                    break
            row = {"trade_date": str(d), "side": side, "level": level, "other_level": None, "continuation_level": None, "broken": brk is not None,
                   "break_time": None, "outcome": None, "minutes": None, "closed_back_inside": None, "driftless_continuation_percent": None,
                   "ordered_with_finer_bars": False, "finer_bars_differ": False}
            if brk is not None:
                bb = wbars[brk]
                dc = c.points(m.continuation, level, bb)
                if m.reversal_to == "opposite_extreme":
                    rev = L if side == "high" else H
                elif m.reversal_to == "midpoint":
                    rev = (H + L) / 2.0
                else:
                    if m.reversal is None:
                        raise ValueError("reversal_to 'distance' needs `reversal`")
                    dr = c.points(m.reversal, level, bb)
                    rev = None if dr is None else (level - dr if side == "high" else level + dr)
                if dc is None or rev is None:
                    c.leave("distance_unavailable", d)
                    continue
                cont = level + dc if side == "high" else level - dc
                # The break bar (design section 6): if it opened past the level the break was at its open and the whole bar is after it.
                # If not, its low (high, for a low break) may have come before the break, so by itself it cannot decide a reversal.
                if side == "high":
                    opened_past = bb["open"] > level
                    reached_cont, reached_rev = bb["high"] >= cont, bb["low"] <= rev
                else:
                    opened_past = bb["open"] < level
                    reached_cont, reached_rev = bb["low"] <= cont, bb["high"] >= rev
                rest, by_finer = wbars[brk + 1:], False
                out = hit = None
                driftless = 100.0 * abs(level - rev) / (dc + abs(level - rev))
                if m.start == "after_break_bar":
                    # the break bar is not looked at: a path without drift starts where the next bar opens, somewhere between the two levels
                    driftless = None
                    if rest:
                        way = (rest[0]["open"] - rev) / (cont - rev)
                        driftless = 0.0 if way < 0 else 100.0 if way > 1 else 100.0 * way
                elif opened_past:
                    rest = wbars[brk:]
                elif reached_rev:
                    told = _after_the_break(c, bb, side, level, cont, rev)
                    if told is None:
                        out = "undecided_in_break_bar"
                    else:
                        by_finer = True
                        if told != "neither":
                            out, hit = told, bb
                elif reached_cont:
                    out, hit = "continuation", bb
                if out is None:
                    levels = (cont, rev, "continuation", "reversal") if side == "high" else (rev, cont, "reversal", "continuation")
                    out, hit = _race(rest, *levels)
                    if out == "both_in_one_bar":
                        closer, _f = _race(_inside(c, hit)[0], *levels)
                        by_finer = closer in ("continuation", "reversal")
                        if by_finer:
                            out = closer
                last = wbars[-1]["close"]
                row.update({"other_level": rev, "continuation_level": cont, "break_time": _iso(bb["ts"]), "outcome": out,
                            "minutes": _minutes(bb["ts"], hit["ts"] + c.bar) if hit is not None else None,
                            "closed_back_inside": (last < level) if side == "high" else (last > level),
                            "driftless_continuation_percent": driftless, "ordered_with_finer_bars": by_finer,
                            "finer_bars_differ": (out == "both_in_one_bar" and _another_bar(c, hit)) or (out == "undecided_in_break_bar" and _another_bar(c, bb))})
            rows.append(row)
            c.used.add(d)
    figures = {}
    for g in sides + ["all"]:
        rs = [r for r in rows if g == "all" or r["side"] == g]
        br = [r for r in rs if r["broken"]]
        co = sum(1 for r in br if r["outcome"] == "continuation")
        rv = sum(1 for r in br if r["outcome"] == "reversal")
        bo = sum(1 for r in br if r["outcome"] == "both_in_one_bar")
        ne = sum(1 for r in br if r["outcome"] == "neither")
        un = sum(1 for r in br if r["outcome"] == "undecided_in_break_bar")
        dec = co + rv + bo + un  # bounds: every unknown order counted as the one outcome, then as the other
        figures[g] = {"dates": len(rs), "broken": len(br), "broken_percent": _pct(len(br), len(rs)),
                      "continuation_first": co, "reversal_first": rv, "both_in_one_bar": bo, "undecided_in_break_bar": un, "neither": ne,
                      "ordered_with_finer_bars": sum(1 for r in br if r["ordered_with_finer_bars"]),
                      "finer_bars_differ": sum(1 for r in br if r["finer_bars_differ"]),
                      "continuation_percent": _pct(co, co + rv), "continuation_percent_low": _pct(co, dec), "continuation_percent_high": _pct(co + bo + un, dec),
                      "reversal_percent": _pct(rv, co + rv), "reversal_percent_low": _pct(rv, dec), "reversal_percent_high": _pct(rv + bo + un, dec),
                      "closed_back_inside_percent": _pct(sum(1 for r in br if r["closed_back_inside"]), len(br)),
                      "median_minutes_to_decision": _median([r["minutes"] for r in br if r["minutes"] is not None])}
    broken = [r for r in rows if r["broken"]]
    if not broken or 100.0 * sum(1 for r in broken if r["outcome"] == "neither") / len(broken) <= NEITHER_LIMIT_FOR_BASELINE:
        given = [r["driftless_continuation_percent"] for r in broken if r["driftless_continuation_percent"] is not None]
        baseline = {"driftless_continuation_percent": _mean(given),
                    "words": "the share of decided breaks a path without drift would continue first: reversal distance / (both distances)"
                             + (", from the open of the bar after the break bar" if m.start == "after_break_bar" else "")}
    else:
        baseline = {"driftless_continuation_percent": None,
                    "words": f"not given: reversal distance / (both distances) holds only when every break is decided, and more than "
                             f"{NEITHER_LIMIT_FOR_BASELINE:g}% of the breaks reached neither level before the watch window ended"}
    return rows, figures, baseline


def _opening_range(c: Ctx, m: T.OpeningRange):
    rows = []
    for d in c.data.in_period:
        s = c.clock.find(m.start.clock, m.start.zone, d)
        u = c.clock.find(m.until.clock, m.until.zone, d)
        if s is None or u is None:
            c.leave("window_missing", d)
            continue
        e = s + timedelta(minutes=m.minutes)
        if u <= e:
            c.leave("window_missing", d)
            continue
        day = c.data.days[d].bars
        rbars = [b for b in day if b["ts"] >= s and b["ts"] + c.bar <= e]
        wbars = [b for b in day if b["ts"] >= e and b["ts"] + c.bar <= u]
        st = c._status(rbars, s, e)
        if st != "ok":
            c.leave(st, d)
            continue
        st = c._status(wbars, e, u)
        if st != "ok":
            c.leave(st, d)
            continue
        if rbars[0]["segment"] != wbars[0]["segment"]:
            c.leave("spans_roll", d)
            continue
        H = max(b["high"] for b in rbars)
        L = min(b["low"] for b in rbars)
        ub = next((b for b in wbars if b["high"] > H), None)
        db = next((b for b in wbars if b["low"] < L), None)
        if ub is None and db is None:
            first = None
        elif db is None or (ub is not None and ub["ts"] < db["ts"]):
            first = "high"
        elif ub is None or db["ts"] < ub["ts"]:
            first = "low"
        else:
            first = "same_bar"
        last = wbars[-1]["close"]
        rows.append({"trade_date": str(d), "high": H, "low": L, "range_points": H - L,
                     "up_break_time": _iso(ub["ts"]) if ub else None, "down_break_time": _iso(db["ts"]) if db else None, "first": first,
                     "close_vs_range": "above" if last > H else "below" if last < L else "inside",
                     "minutes_between": abs(_minutes(ub["ts"], db["ts"])) if (ub and db and first != "same_bar") else None})
        c.used.add(d)
    n = len(rows)
    both = sum(1 for r in rows if r["up_break_time"] and r["down_break_time"])
    oh = sum(1 for r in rows if r["up_break_time"] and not r["down_break_time"])
    ol = sum(1 for r in rows if r["down_break_time"] and not r["up_break_time"])
    fh = sum(1 for r in rows if r["first"] == "high")
    fl = sum(1 for r in rows if r["first"] == "low")
    figures = {"dates": n, "neither": n - both - oh - ol, "only_high": oh, "only_low": ol, "both": both, "both_percent": _pct(both, n),
               "any_break_percent": _pct(both + oh + ol, n), "first_high": fh, "first_low": fl,
               "first_same_bar": sum(1 for r in rows if r["first"] == "same_bar"), "first_high_percent": _pct(fh, fh + fl),
               "median_minutes_between": _median([r["minutes_between"] for r in rows if r["minutes_between"] is not None]),
               "median_range_points": _median([r["range_points"] for r in rows]),
               "close_above_percent": _pct(sum(1 for r in rows if r["close_vs_range"] == "above"), n),
               "close_inside_percent": _pct(sum(1 for r in rows if r["close_vs_range"] == "inside"), n),
               "close_below_percent": _pct(sum(1 for r in rows if r["close_vs_range"] == "below"), n)}
    return rows, figures, None


def _time_profile(c: Ctx, m: T.TimeProfile):
    if (m.bucket_minutes * 60) % c.data.bar_seconds:
        raise ValueError("bucket_minutes must be a whole number of bars")
    per = m.bucket_minutes * 60 // c.data.bar_seconds
    zone = ZoneInfo(_window_ends(m.window)[1])  # the zone the window is written in: its stretches are named and grouped in it
    rows = []
    incomplete = 0
    for d in c.data.in_period:
        st, bars, s, e = c.window_bars(m.window, d)
        if st != "ok":
            c.leave(st, d)
            continue
        k = 0
        while s + timedelta(minutes=m.bucket_minutes * (k + 1)) <= e:
            a = s + timedelta(minutes=m.bucket_minutes * k)
            z = a + timedelta(minutes=m.bucket_minutes)
            bb = [b for b in bars if b["ts"] >= a and b["ts"] + c.bar <= z]
            if len(bb) == per:
                ch = bb[-1]["close"] - bb[0]["open"]
                vs = [b["volume"] for b in bb]
                rows.append({"trade_date": str(d), "bucket": k, "start": a.astimezone(NEW_YORK).strftime("%H:%M"),
                             "start_window_zone": a.astimezone(zone).strftime("%H:%M"), "change": ch, "abs_change": abs(ch),
                             "range": max(b["high"] for b in bb) - min(b["low"] for b in bb), "volume": None if any(v is None for v in vs) else sum(vs)})
                c.used.add(d)
            else:
                incomplete += 1
            k += 1
    by = {}
    for r in rows:
        by[(r["trade_date"], r["bucket"])] = r
    buckets = []
    for k in sorted({r["bucket"] for r in rows}):  # the k-th stretch of the window on every date
        rs = [r for r in rows if r["bucket"] == k]
        xs, ys = [], []
        for r in rs:
            nx = by.get((r["trade_date"], r["bucket"] + 1))
            if nx is not None:
                xs.append(r["change"])
                ys.append(nx["change"])
        rev = [1 for x, y in zip(xs, ys) if x * y < 0]
        nz = [1 for x, y in zip(xs, ys) if x != 0 and y != 0]
        vols = [r["volume"] for r in rs if r["volume"] is not None]
        local = sorted(set(r["start_window_zone"] for r in rs))
        ny = sorted(set(r["start"] for r in rs))
        buckets.append({"bucket": k, "start": " / ".join(local) + " " + str(zone.key), "start_new_york": " / ".join(ny), "dates": len(rs),
                        "mean_abs_change": _mean([r["abs_change"] for r in rs]), "mean_range": _mean([r["range"] for r in rs]),
                        "mean_volume": _mean(vols), "pairs": len(xs), "next_bucket_correlation": _corr(xs, ys), "reversal_percent": _pct(len(rev), len(nz))})
    buckets.sort(key=lambda b: (b["next_bucket_correlation"] is None, b["next_bucket_correlation"] or 0.0, b["bucket"]))
    return rows, {"buckets": buckets, "buckets_looked_at": len(buckets), "buckets_incomplete": incomplete}, None


def _relationship(c: Ctx, m: T.Relationship, other):
    if other is None:
        raise ValueError("the relationship study needs the other instrument's bars (`other`)")
    oframe = other[0]
    od = Data(oframe)
    if od.bar_seconds != c.data.bar_seconds:
        raise ValueError("both instruments must be at the same bar size")
    in_p = set(c.data.in_period)

    def inside(b, d):
        if m.window is None:
            return True
        be = c.bounds(m.window, d)
        return be is not None and b["ts"] >= be[0] and b["ts"] + c.bar <= be[1]
    first = {b["ts"]: b for b in c.data.bars if b["td"] in in_p and inside(b, b["td"])}
    second = {b["ts"]: b for b in od.bars if b["td"] in in_p and inside(b, b["td"])}
    aligned = sorted(t for t in first if t in second)
    only_first = sum(1 for t in first if t not in second)
    only_second = sum(1 for t in second if t not in first)
    for t in sorted(first):
        if t not in second:
            c.leave("not_aligned", first[t]["td"])
    for t in sorted(second):
        if t not in first:
            c.leave("not_aligned", second[t]["td"])
    aset = set(aligned)
    rows = []
    gap = across = 0
    for t in aligned:
        p = t - c.bar
        if p not in aset:
            gap += 1
            continue
        a0, a1, b0, b1 = first[p], first[t], second[p], second[t]
        if a0["td"] != a1["td"] or b0["td"] != b1["td"]:
            across += 1
            continue
        if a0["segment"] != a1["segment"] or b0["segment"] != b1["segment"]:
            c.leave("spans_roll", a1["td"])
            continue
        rows.append({"time": _iso(t), "trade_date": str(a1["td"]), "first_change": 100.0 * (a1["close"] / a0["close"] - 1.0),
                     "second_change": 100.0 * (b1["close"] / b0["close"] - 1.0)})
        c.used.add(a1["td"])
    xs = [r["first_change"] for r in rows]
    ys = [r["second_change"] for r in rows]
    by_t = {r["time"]: r for r in rows}
    lags = {}
    for k in range(1, m.lags + 1):
        for name, lead in (("first_leads", "first"), ("second_leads", "second")):
            px, py = [], []
            for r in rows:
                t = datetime.strptime(r["time"], T.ISO_FORMAT).replace(tzinfo=UTC)
                q = by_t.get(_iso(t - k * c.bar))
                if q is None:
                    continue
                if lead == "first":
                    px.append(q["first_change"])
                    py.append(r["second_change"])
                else:
                    px.append(r["first_change"])
                    py.append(q["second_change"])
            lags[f"{name}_{k}"] = {"pairs": len(px), "correlation": _corr(px, py)}
    by_window = {}
    for name in NAMED_FOR_RELATIONSHIP:
        w = T.Window(session=name)
        px, py = [], []
        for r in rows:
            t = datetime.strptime(r["time"], T.ISO_FORMAT).replace(tzinfo=UTC)
            be = c.bounds(w, date.fromisoformat(r["trade_date"]))
            if be is not None and t >= be[0] and t + c.bar <= be[1]:
                px.append(r["first_change"])
                py.append(r["second_change"])
        by_window[name] = {"pairs": len(px), "correlation": _corr(px, py)}
    dates = sorted({r["trade_date"] for r in rows})
    R = m.rolling_dates
    roll = []
    for i in range(0, len(dates) - R + 1):
        ds = set(dates[i:i + R])
        rr = [r for r in rows if r["trade_date"] in ds]
        v = _corr([r["first_change"] for r in rr], [r["second_change"] for r in rr])
        if v is not None:
            roll.append(v)
    figures = {"bars_aligned": len(aligned), "bars_only_first": only_first, "bars_only_second": only_second, "pairs": len(rows),
               "pairs_not_consecutive": gap, "pairs_across_trade_date": across, "correlation": _corr(xs, ys), "beta": _beta(xs, ys),
               "lags": lags, "by_window": by_window,
               "rolling": {"dates": R, "runs": len(roll), "min": min(roll) if roll else None, "median": _median(roll), "max": max(roll) if roll else None}}
    return rows, figures, None


MEASURES = {"first_passage": _first_passage, "excursion": _excursion, "time_to_move": _time_to_move, "sessions": _sessions,
            "session_conditional": _session_conditional, "level_break": _level_break, "opening_range": _opening_range, "time_profile": _time_profile}


# ============================================================================ the exact range of a share
def _at_least(k: int, n: int, p: float) -> float:
    """The chance of k or more hits in n tries of chance p, for k at or above the likeliest number: the terms fall from k on and are added one by one."""
    term = math.exp(math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1) + k * math.log(p) + (n - k) * math.log1p(-p))
    total = 0.0
    while term > 1e-18 and k <= n:
        total += term
        term *= (n - k) / (k + 1) * p / (1.0 - p)
        k += 1
    return total


def _smallest(k: int, n: int) -> float:
    """The smallest chance of a hit that gives k or more of them in n tries at least 25 times in 1,000, found by halving. It lies below k / n."""
    if k <= 0:
        return 0.0
    lo, hi = 0.0, k / n if k < n else 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if mid <= 0.0 or (mid < 1.0 and _at_least(k, n, mid) < 0.025):
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _exact(cases: list[tuple[str, bool]]) -> list[float] | None:
    """The exact 95% range, in percent, of the share of hits among `cases` of (trade date, hit). The cases of one day are not independent: they
    count for as many independent ones as would make the days differ as much as they do (no more than there are, and one a day where all came out
    alike). Broken numbers of cases and hits are rounded so that the range gets wider."""
    if not cases:
        return None
    days: dict[str, list[int]] = {}
    for d, hit in cases:
        t = days.setdefault(d, [0, 0])
        t[0] += 1 if hit else 0
        t[1] += 1
    n = len(cases)
    k = sum(t[0] for t in days.values())
    if k == 0 or k == n:
        worth = len(days)
    else:
        between = sum((n * t[0] - k * t[1]) ** 2 for t in days.values())  # n squared times the squares of what each day has over its part
        worth = n if between * n <= k * (n - k) * n * n else int(k * (n - k) * n * n / between + 1e-6)
        worth = max(1, worth)
    few, many = math.floor(k * worth / n + 1e-6), math.ceil(k * worth / n - 1e-6)
    return [100.0 * _smallest(few, worth), 100.0 * (1.0 - _smallest(worth - many, worth))]


def exact_ranges(rows: list[dict], plan) -> dict[str, list[float] | None]:
    """The exact range of each share that the page gives a range for. Which rows decide a share, and which of them are hits, is written out here again."""
    m = plan.measure
    of: dict[str, list[tuple[str, bool]]] = {}
    if m.type == "first_passage":
        for name, sides in [("target_first_percent", ("long", "short"))] + ([("target_first_percent:long", ("long",)), ("target_first_percent:short", ("short",))] if m.side == "both" else []):
            of[name] = [(r["trade_date"], r["outcome"] == "target") for r in rows if r["side"] in sides and r["outcome"] not in ("neither", "both_in_one_bar")]
    elif m.type == "time_to_move":
        for x in m.moves:
            of[f"reached_percent:{float(x):g}"] = [(r["trade_date"], bool(r["reached"])) for r in rows if r["move"] == float(x)]
    elif m.type == "session_conditional":
        of["then_up_percent"] = [(r["trade_date"], bool(r["then_up"])) for r in rows if r["qualifies"]]
    elif m.type == "level_break":
        of["broken_percent"] = [(r["trade_date"], bool(r["broken"])) for r in rows]
        decided = [r for r in rows if r["outcome"] == "continuation" or r["outcome"] == "reversal"]
        of["continuation_percent"] = [(r["trade_date"], r["outcome"] == "continuation") for r in decided]
        of["reversal_percent"] = [(r["trade_date"], r["outcome"] == "reversal") for r in decided]
    elif m.type == "opening_range":
        of["both_percent"] = [(r["trade_date"], r["up_break_time"] is not None and r["down_break_time"] is not None) for r in rows]
    return {name: _exact(cases) for name, cases in of.items()}


def calculate(frame, info, spec, plan, other=None, finer=None) -> dict:
    data = Data(frame, plan.period, plan.weekdays)
    if data.bar_seconds >= 86400:
        raise ValueError("futures studies look inside the trade date: daily bars are refused")
    c = Ctx(data, spec, plan, finer[0] if finer is not None and finer[0].height else None)
    m = plan.measure
    if m.type == "relationship":
        rows, figures, baseline = _relationship(c, m, other)
    else:
        rows, figures, baseline = MEASURES[m.type](c, m)
    return {"type": m.type, "trade_dates": {"in_period": len(data.in_period), "used": len(c.used)},
            "left_out": dict(sorted(c.left.items())), "left_out_examples": {k: c.examples[k] for k in sorted(c.examples)},
            "rows": rows, "figures": figures, "baseline": baseline, "exact_ranges": exact_ranges(rows, plan), "notes": []}
