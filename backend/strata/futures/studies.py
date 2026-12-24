"""Price-path and trading-session studies of a futures bar frame (docs/FUTURES_DESIGN.md section 6).

Each measure is calculated here from numpy arrays of the frame (one search per window or entry, not a loop over bars), and
again by `strata.futures.studies_ref` with plain loops and its own clock arithmetic. `run` returns figures only when the two
agree row for row; otherwise the result is withheld and its values are kept under `unconfirmed`.

    calculate(frame, info, spec, plan, other=None, finer=None) -> dict   the envelope of section 6
    compare(a, b) -> dict                                                {"agree", "differences", "differences_total"}
    interval(rows, figure, plan) -> [low, high] | None                   T.INTERVAL, from the agreed rows
    run(frame, info, spec, plan, other=None, finer=None) -> dict         both calculations, the check, intervals, timings

Definitions fixed here (and written the same way in the reference): an entry moment's price is the OPEN of the first bar
starting in [moment, moment + 5 minutes); a level is reached when a bar's high >= it (low <= it); the entry
bar counts; a level the bar's open is already past is reached first, at the open (that order is known); two levels reached
inside one bar after its open are `both_in_one_bar`, counted apart and carried as bounds, never assigned; a level break asks
the stored finer bars (`finer`) first. A path never leaves its trade date or its segment: one that would cross a segment is
left out as `spans_roll`, and one whose bars stop before its end as `path_incomplete`. No study includes costs.
"""
from __future__ import annotations

import hashlib
import math
import time
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

from strata.futures import intervals
from strata.futures import types as T

NEW_YORK = ZoneInfo("America/New_York")
UTC = timezone.utc
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
US = 1_000_000  # microseconds a second
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
NAMED_FOR_RELATIONSHIP = ("asia", "london", "ny_morning", "ny_afternoon", "rth")
TOLERANCE = 1e-9
# A driftless path's chance of reaching one level before another (stop / (stop + target), reversal / (both distances)) is the share
# among paths that reach either; it holds only when (almost) every path is decided. Above this share of undecided paths no baseline.
DRIFTLESS_MAX_NEITHER_PERCENT = 2.0


# ============================================================================ helpers
def _us(t: datetime) -> int:
    return (t - EPOCH) // timedelta(microseconds=1)


def _dt(us: int) -> datetime:
    return EPOCH + timedelta(microseconds=int(us))


def _iso_us(us: int) -> str:
    return _dt(us).strftime(T.ISO_FORMAT)


def _f(x) -> float | None:
    return None if x is None else float(x)


def _mean(a) -> float | None:
    a = np.asarray(a, dtype=float)
    return float(a.mean()) if a.size else None


def _q(a, q) -> float | None:
    a = np.asarray(a, dtype=float)
    return float(np.percentile(a, q * 100)) if a.size else None


def _pct(k, n) -> float | None:
    return 100.0 * k / n if n else None


def _corr(x, y) -> float | None:
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if x.size < 3:
        return None
    dx, dy = x - x.mean(), y - y.mean()
    sxx, syy = float(dx @ dx), float(dy @ dy)
    if sxx == 0 or syy == 0:
        return None
    return float(dx @ dy) / math.sqrt(sxx * syy)


def _beta(y, x) -> float | None:
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if x.size < 3:
        return None
    dx = x - x.mean()
    sxx = float(dx @ dx)
    return float(dx @ (y - y.mean())) / sxx if sxx else None


def _to_tick(points: float, tick: float) -> float:
    q = (Decimal(repr(float(points))) / Decimal(repr(tick))).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return float(max(q, Decimal(1)) * Decimal(repr(tick)))


def _span_us(d: date) -> tuple[int, int]:
    p = d - timedelta(days=1)
    return (_us(datetime(p.year, p.month, p.day, 18, tzinfo=NEW_YORK).astimezone(UTC)),
            _us(datetime(d.year, d.month, d.day, 18, tzinfo=NEW_YORK).astimezone(UTC)))


_RESOLVED: dict = {}


def _resolve_us(clock: str, zone: str, d: date) -> int | None:
    """The one instant with this local clock time inside [18:00 New York the day before d, 18:00 New York on d): built from the
    candidate local dates, keeping one that exists (not skipped by a clock change) and falls inside the span; the earlier of two."""
    key = (clock, zone, d)
    if key in _RESOLVED:
        return _RESOLVED[key]
    z = ZoneInfo(zone)
    hh, mm = int(clock[:2]), int(clock[3:])
    a, b = _span_us(d)
    found = None
    for k in (-2, -1, 0, 1):
        ld = d + timedelta(days=k)
        for fold in (0, 1):
            t = datetime(ld.year, ld.month, ld.day, hh, mm, tzinfo=z, fold=fold)
            if t.astimezone(z).strftime("%H:%M") != clock:
                continue
            u = _us(t.astimezone(UTC))
            if a <= u < b and (found is None or u < found):
                found = u
    _RESOLVED[key] = found
    return found


def _ends(window: T.Window):
    if window.session:
        sc, sz, ec, ez, _ = T.SESSION_DEFS[window.session]
    else:
        sc = sz = ec = ez = None
    if window.start is not None:
        sc, sz = window.start.clock, window.start.zone
    if window.end is not None:
        ec, ez = window.end.clock, window.end.zone
    return sc, sz, ec, ez


def window_label(window: T.Window) -> str:
    if window.label:
        return window.label
    if window.session and window.start is None and window.end is None:
        return window.session
    sc, sz, ec, ez = _ends(window)
    return f"{sc} {sz} to {ec} {ez}"


def _side_of(seed: int, when: str) -> str:
    return "long" if hashlib.sha256(f"{seed}|{when}".encode()).digest()[0] % 2 == 0 else "short"


# ============================================================================ the frame as arrays
class Arrays:
    def __init__(self, frame: pl.DataFrame, period=None, weekdays=None):
        f = frame.sort("ts")
        self.n = f.height
        self.ts = f["ts"].dt.epoch("us").to_numpy().astype(np.int64)
        self.first = f["opens"].dt.epoch("us").to_numpy().astype(np.int64) if "opens" in f.columns else self.ts  # when the open of each bar was a price (store.resample)
        self.o, self.h, self.l, self.c = (f[k].cast(pl.Float64).to_numpy() for k in ("open", "high", "low", "close"))
        self.vol_null = f["volume"].is_null().to_numpy()
        self.v = f["volume"].fill_null(0.0).cast(pl.Float64).to_numpy()
        self.seg = f["segment"].to_numpy().astype(np.int64)
        self.bar_seconds = int(f["bar_seconds"][0]) if self.n else 0
        self.bar = self.bar_seconds * US
        td = f["trade_date"].to_numpy()
        self.td_ord = (td.astype("datetime64[D]").astype(np.int64)) if self.n else np.zeros(0, np.int64)
        uniq, first = np.unique(self.td_ord, return_index=True)
        self.dates = [date(1970, 1, 1) + timedelta(days=int(x)) for x in uniq]
        bounds = list(first) + [self.n]
        self.range = {d: (int(bounds[k]), int(bounds[k + 1])) for k, d in enumerate(self.dates)}
        self.date_pos = {d: k for k, d in enumerate(self.dates)}
        start = getattr(period, "start", None) if period is not None else None
        end = getattr(period, "end", None) if period is not None else None
        self.in_period = [d for d in self.dates if (start is None or d >= start) and (end is None or d <= end)
                          and (not weekdays or WEEKDAYS[d.weekday()] in weekdays)]
        # true range with the previous close only inside one segment (section 5, convention 3)
        pc = np.r_[np.nan, self.c[:-1]] if self.n else np.zeros(0)
        same = np.r_[False, self.seg[1:] == self.seg[:-1]] if self.n else np.zeros(0, bool)
        hl = self.h - self.l
        self.tr = np.where(same, np.maximum(hl, np.maximum(np.abs(self.h - pc), np.abs(self.l - pc))), hl)


def _first(o, h, l, up: float, down: float):
    """The first bar that reaches a level: ("up" | "down" | "both" | "neither", its row). A level its open is already past comes first."""
    hit = np.flatnonzero((o >= up) | (o <= down) | (h >= up) | (l <= down))
    if hit.size == 0:
        return "neither", None
    k = int(hit[0])
    if o[k] >= up:
        return "up", k
    if o[k] <= down:
        return "down", k
    if h[k] >= up and l[k] <= down:
        return "both", k
    return ("up" if h[k] >= up else "down"), k


class Finer:
    """The stored finer bars of the same series, to put in order what happened inside one bar of the plan."""

    def __init__(self, frame: pl.DataFrame):
        f = frame.sort("ts")
        self.ts = f["ts"].dt.epoch("us").to_numpy().astype(np.int64)
        self.o, self.h, self.l = (f[k].cast(pl.Float64).to_numpy() for k in ("open", "high", "low"))
        self.bar = int(f["bar_seconds"][0]) * US

    def inside(self, start: int, bar: int):
        """(open, high, low of the finer bars from the bar's start up to the first one missing, whether none is missing)."""
        i, j = np.searchsorted(self.ts, [start, start + bar], "left")
        there = np.flatnonzero(self.ts[i:j] != start + np.arange(j - i) * self.bar)
        n = int(there[0]) if there.size else int(j - i)
        return self.o[i:i + n], self.h[i:i + n], self.l[i:i + n], n == bar // self.bar

    def make(self, start: int, bar: int, high: float, low: float, tick: float) -> bool | None:
        """Whether the finer bars stored inside this bar are together this bar, its high and its low to the tick; None when none is stored there.
        Where they are not, a minute that made one of the two is missing, or the file is of another price: they say nothing of this bar."""
        i, j = np.searchsorted(self.ts, [start, start + bar], "left")
        return None if i == j else bool(max(abs(float(self.h[i:j].max()) - high), abs(float(self.l[i:j].min()) - low)) < tick / 2)


class Calc:
    def __init__(self, A: Arrays, spec, plan, finer: pl.DataFrame | None = None):
        self.A, self.spec, self.plan = A, spec, plan
        self.finer = Finer(finer) if finer is not None and finer.height else None
        self.edge = max(T.WINDOW_EDGE_MINUTES * 60 * US, A.bar)
        self.wait = T.ENTRY_GRACE_MINUTES * 60 * US  # how long an entry waits for its bar, and how far a window may begin or end from one
        self.left: dict[str, int] = {}
        self.examples: dict[str, list[str]] = {}
        self.used: set = set()
        self._usual: str | None = None

    def leave(self, reason: str, d: date, k: int = 1) -> None:
        self.left[reason] = self.left.get(reason, 0) + k
        ex = self.examples.setdefault(reason, [])
        if str(d) not in ex and len(ex) < 5:
            ex.append(str(d))

    def usual_close(self, d: date) -> int | None:
        """When this series' bars usually stop on a trade date (17:00 New York, 16:00 in a file of regular hours), on date d: the middle one
        of its dates. A path to the end of the session is complete when the bars last until then."""
        if self._usual is None:
            ends = []
            for _i0, i1 in self.A.range.values():
                t = _dt(self.A.ts[i1 - 1] + self.A.bar).astimezone(NEW_YORK)
                ends.append(min((t.hour * 60 + t.minute - 18 * 60) % 1440, 23 * 60))  # minutes after the 18:00 the trade date starts at
            m = (sorted(ends)[len(ends) // 2] + 18 * 60) % 1440
            self._usual = f"{m // 60:02d}:{m % 60:02d}"
        return _resolve_us(self._usual, "America/New_York", d)

    def bounds(self, window: T.Window, d: date):
        sc, sz, ec, ez = _ends(window)
        s, e = _resolve_us(sc, sz, d), _resolve_us(ec, ez, d)
        if s is None or e is None or e <= s:
            return None
        return s, e

    def rows_between(self, s: int, e: int) -> tuple[int, int]:
        """Rows [i0, i1) of the bars that start at or after s and end at or before e."""
        return int(np.searchsorted(self.A.ts, s, "left")), int(np.searchsorted(self.A.ts, e - self.A.bar, "right"))

    def status(self, i0: int, i1: int, s: int, e: int) -> str:
        A = self.A
        if i1 <= i0:
            return "window_missing"
        if A.seg[i0:i1].min() != A.seg[i0:i1].max():
            return "spans_roll"
        if max((A.ts[i0] - s) % A.bar, (e - A.ts[i1 - 1]) % A.bar) >= self.wait:  # a bar runs across an end of the window: what lies inside is another, shorter one
            return "window_between_bars"
        if A.ts[i0] - s > self.edge or e - (A.ts[i1 - 1] + A.bar) > self.edge or (i1 - i0) < T.WINDOW_MIN_COVERAGE * ((e - s) / A.bar):
            return "window_incomplete"
        return "ok"

    def window(self, window: T.Window, d: date):
        be = self.bounds(window, d)
        if be is None:
            return "window_missing", 0, 0, None, None
        i0, i1 = self.rows_between(*be)
        return self.status(i0, i1, *be), i0, i1, be[0], be[1]

    def points(self, dist: T.Distance, ref_price: float, k: int):
        if dist.points is not None:
            p = dist.points
        elif dist.ticks is not None:
            p = dist.ticks * self.spec.tick_size
        elif dist.percent is not None:
            p = ref_price * dist.percent / 100.0
        else:
            if dist.atr_of == "day":
                raise ValueError("a distance in daily average true range is not available in futures studies yet; use atr_of 'bar'")
            n = dist.atr_bars
            if k - n < 0 or np.any(self.A.seg[k - n:k] != self.A.seg[k]):
                return None
            p = dist.atr * (sum(self.A.tr[k - n:k].tolist()) / n)
        return _to_tick(p, self.spec.tick_size)

    def entry_items(self, entries, horizon, cut: bool = False):
        """[(trade date, entry row, path end row (exclusive), horizon end)]; left-out moments counted by reason."""
        A = self.A
        out = []
        for d in A.in_period:
            if entries.type == "at_time":
                t = _resolve_us(entries.at.clock, entries.at.zone, d)
                if t is None:
                    self.leave("no_bar", d)
                    continue
                moments, wend = np.array([t], dtype=np.int64), None
            else:
                be = self.bounds(entries.window, d)
                if be is None:
                    self.leave("window_missing", d)
                    continue
                step = entries.minutes * 60 * US
                moments, wend = np.arange(be[0], be[1], step, dtype=np.int64), be[1]
            r0, r1 = A.range[d]
            idx = np.searchsorted(A.ts, moments, "left")
            day_end = _span_us(d)[1]
            close = _us(datetime(d.year, d.month, d.day, 17, tzinfo=NEW_YORK))  # trading stops at 17:00 New York, the trade date ends at 18:00
            for t, i in zip(moments.tolist(), idx.tolist()):
                if t >= close:
                    self.leave("market_closed", d)
                    continue
                if not (r0 <= i < r1) or A.first[i] >= t + self.wait or (wend is not None and A.ts[i] + A.bar > wend):
                    self.leave("no_bar", d)
                    continue
                if horizon.minutes is not None:
                    end = min(int(A.ts[i]) + horizon.minutes * 60 * US, day_end)
                elif horizon.until is not None:
                    u = _resolve_us(horizon.until.clock, horizon.until.zone, d)
                    end = u if u is not None else day_end
                else:
                    end = day_end
                j = min(int(np.searchsorted(A.ts, end - A.bar, "right")), r1)
                if j <= i:
                    self.leave("path_too_short", d)
                    continue
                if np.any(A.seg[i:j] != A.seg[i]):
                    self.leave("spans_roll", d)
                    continue
                # The bars stop inside this path: at the end of the data, on a date that ends early (an early close), or for a while. What it
                # would have measured in its whole time is not known, so it is left out. A measure whose answer can be known before the bars
                # stop asks for such paths too (`cut`) and is given them marked; those of the unfinished last date never. Trading can pause
                # for minutes without a bar missing, so inside the data up to five minutes are let by, but no more than a fifth of the path.
                last, open_end = j == A.n, horizon.minutes is None and horizon.until is None
                due = (self.usual_close(d) if open_end and not last else None) or min(end, close)
                missing, path = due - (int(A.ts[j - 1]) + A.bar), due - int(A.ts[i])
                stops = missing > (A.bar if last else max(A.bar, min(self.wait, path // 5)))
                if stops and (last or not cut):
                    self.leave("path_incomplete", d)
                    continue
                out.append((d, i, j, end, stops))
        return out

    def race(self, i: int, j: int, up: float, down: float):
        """First row in [i, j) where a level is reached: (code, row). code 'up', 'down', 'both' or 'neither'."""
        A = self.A
        code, k = _first(A.o[i:j], A.h[i:j], A.l[i:j], up, down)
        return code, None if k is None else i + k

    def made(self, k: int) -> bool | None:
        """Whether the finer bars stored for bar k make it: only then may they say what happened inside it. None when there are none."""
        return None if self.finer is None else self.finer.make(int(self.A.ts[k]), self.A.bar, float(self.A.h[k]), float(self.A.l[k]), self.spec.tick_size)

    def order(self, k: int, up: float, down: float) -> str | None:
        """Which of two levels bar k reached first, by its finer bars; None when they do not say."""
        if not self.made(k):
            return None
        o, h, l, _whole = self.finer.inside(int(self.A.ts[k]), self.A.bar)
        code, _k = _first(o, h, l, up, down)
        return code if code in ("up", "down") else None

    def after_break(self, b: int, s: float, level: float, cont: float, rev: float) -> str | None:
        """Bar b broke `level` after its open and also touched `rev`: what came after the break, by its finer bars. 'continuation', 'reversal',
        'neither' (the touch came before the break, and nothing after it inside this bar), or None when they do not say. s = -1 for a low."""
        if not self.made(b):
            return None
        o, h, l, whole = self.finer.inside(int(self.A.ts[b]), self.A.bar)
        if s < 0:  # a break of a low is a break of a high with the prices turned over
            o, h, l, level, cont, rev = -o, -l, -h, -level, -cont, -rev
        hit = np.flatnonzero(h > level)
        if hit.size == 0:
            return None
        k = int(hit[0])
        if o[k] <= level:  # this finer bar broke it after its own open: the same question again, one size smaller
            if l[k] <= rev:
                return None
            if h[k] >= cont:
                return "continuation"
            k += 1
        code, _k = _first(o[k:], h[k:], l[k:], cont, rev)
        if code == "neither":  # only a full set says that nothing came: the touch is then in one of the bars before the break
            return "neither" if whole else None
        return {"up": "continuation", "down": "reversal"}.get(code)

    def minutes(self, i: int, k: int) -> float:
        return (int(self.A.ts[k]) + self.A.bar - int(self.A.ts[i])) / (60 * US)


# ============================================================================ the measures
def _first_passage(C: Calc, m: T.FirstPassage):
    A = C.A
    rows = []
    names = {"long": {"up": "target", "down": "stop", "both": "both_in_one_bar", "neither": "neither"},
             "short": {"up": "stop", "down": "target", "both": "both_in_one_bar", "neither": "neither"}}
    for d, i, j, _end, stops in C.entry_items(m.entries, m.horizon, cut=True):
        entry = float(A.o[i])
        tp, sp = C.points(m.target, entry, i), C.points(m.stop, entry, i)
        if tp is None or sp is None:
            C.leave("distance_unavailable", d)
            continue
        when = _iso_us(A.ts[i])
        sides = ["long", "short"] if m.side == "both" else [_side_of(C.plan.seed, when)] if m.side == "random" else [m.side]
        for side in sides:
            tgt, stp = (entry + tp, entry - sp) if side == "long" else (entry - tp, entry + sp)
            code, k = C.race(i, j, tgt, stp) if side == "long" else C.race(i, j, stp, tgt)
            if stops and code == "neither":  # it had not been decided when that date's bars stopped: not known, which is not "neither"
                C.leave("path_incomplete", d)
                continue
            rows.append({"time": when, "trade_date": str(d), "side": side, "entry": entry, "target_price": tgt, "stop_price": stp,
                         "target_points": tp, "stop_points": sp, "outcome": names[side][code], "minutes": C.minutes(i, k) if k is not None else None})
            C.used.add(d)
    figures = {}
    out = np.array([r["outcome"] for r in rows], dtype=object)
    side = np.array([r["side"] for r in rows], dtype=object)
    mins = np.array([np.nan if r["minutes"] is None else r["minutes"] for r in rows], dtype=float)
    be = np.array([100.0 * r["stop_points"] / (r["stop_points"] + r["target_points"]) for r in rows], dtype=float)
    for g in (["long", "short"] if m.side in ("both", "random") else [m.side]) + ["all"]:
        sel = np.ones(len(rows), bool) if g == "all" else side == g
        cnt = {k: int(np.sum(sel & (out == k))) for k in ("target", "stop", "both_in_one_bar", "neither")}
        t, s, b, n = cnt["target"], cnt["stop"], cnt["both_in_one_bar"], int(sel.sum())
        figures[g] = {"entries": n, "target_first": t, "stop_first": s, "both_in_one_bar": b, "neither": cnt["neither"],
                      "target_first_percent": _pct(t, t + s), "target_first_percent_low": _pct(t, t + s + b), "target_first_percent_high": _pct(t + b, t + s + b),
                      "neither_percent": _pct(cnt["neither"], n),
                      "median_minutes_to_target": _q(mins[sel & (out == "target")], 0.5), "median_minutes_to_stop": _q(mins[sel & (out == "stop")], 0.5),
                      "break_even_percent": _mean(be[sel])}
    neither = figures["all"]["neither_percent"]
    if neither is None or neither <= DRIFTLESS_MAX_NEITHER_PERCENT:
        baseline = {"break_even_percent": figures["all"]["break_even_percent"],
                    "words": "the share of decided entries a path without drift reaches the target first: stop / (stop + target)"}
    else:  # with a horizon most paths can end undecided, and a driftless path decided by the horizon reaches the nearer level more often
        baseline = {"break_even_percent": None,
                    "words": f"not given: stop / (stop + target) holds only when every entry is decided, and more than "
                             f"{DRIFTLESS_MAX_NEITHER_PERCENT:g}% of the entries reached neither level within the horizon"}
    return rows, figures, baseline


def _excursion(C: Calc, m: T.Excursion):
    A = C.A
    rows = []
    for d, i, j, _end, _stops in C.entry_items(m.entries, m.horizon):
        entry = float(A.o[i])
        rows.append({"time": _iso_us(A.ts[i]), "trade_date": str(d), "entry_clock": _dt(A.ts[i]).astimezone(NEW_YORK).strftime("%H:%M"), "entry": entry,
                     "up_points": max(0.0, float(A.h[i:j].max()) - entry), "down_points": max(0.0, entry - float(A.l[i:j].min())),
                     "end_points": float(A.c[j - 1]) - entry, "minutes": C.minutes(i, j - 1)})
        C.used.add(d)

    def summary(rs):
        up = np.array([r["up_points"] for r in rs], float)
        dn = np.array([r["down_points"] for r in rs], float)
        return {"entries": len(rs), "up_mean": _mean(up), "up_median": _q(up, 0.5), "up_p75": _q(up, 0.75), "up_p90": _q(up, 0.9),
                "down_mean": _mean(dn), "down_median": _q(dn, 0.5), "down_p75": _q(dn, 0.75), "down_p90": _q(dn, 0.9),
                "ending_above_percent": _pct(sum(r["end_points"] > 0 for r in rs), len(rs))}
    figures = {"all": summary(rows), "by_entry_time": {k: summary([r for r in rows if r["entry_clock"] == k]) for k in sorted({r["entry_clock"] for r in rows})}}
    return rows, figures, None


def _time_to_move(C: Calc, m: T.TimeToMove):
    A = C.A
    rows = []
    bounded = m.horizon.minutes is not None or m.horizon.until is not None
    for d, i, j, end, _stops in C.entry_items(m.entries, m.horizon):
        entry = float(A.o[i])
        up_run = A.h[i:j] - entry
        dn_run = entry - A.l[i:j]
        for mv in m.moves:
            cond = {"up": up_run >= mv, "down": dn_run >= mv}.get(m.direction)
            if cond is None:
                cond = (up_run >= mv) | (dn_run >= mv)
            hit = np.flatnonzero(cond)
            k = i + int(hit[0]) if hit.size else None
            censored = None
            if k is None:
                censored = "horizon" if bounded and int(A.ts[j - 1]) + A.bar >= end - A.bar else "session_end"
            rows.append({"time": _iso_us(A.ts[i]), "trade_date": str(d), "entry": entry, "move": float(mv), "reached": k is not None,
                         "minutes": C.minutes(i, k) if k is not None else None, "censored": censored})
        C.used.add(d)
    figures = {}
    for mv in m.moves:
        rs = [r for r in rows if r["move"] == float(mv)]
        mins = np.array([r["minutes"] for r in rs if r["reached"]], float)
        cz = [r["censored"] for r in rs]
        figures[f"{float(mv):g}"] = {"entries": len(rs), "reached": int(mins.size), "reached_percent": _pct(mins.size, len(rs)),
                                     "median_minutes": _q(mins, 0.5), "q25_minutes": _q(mins, 0.25), "q75_minutes": _q(mins, 0.75),
                                     "censored": sum(x is not None for x in cz), "censored_horizon": cz.count("horizon"),
                                     "censored_session_end": cz.count("session_end")}
    return rows, figures, None


def _window_row(C: Calc, i0: int, i1: int, d: date) -> dict:
    A = C.A
    o, cl = float(A.o[i0]), float(A.c[i1 - 1])
    hi, lo = float(A.h[i0:i1].max()), float(A.l[i0:i1].min())
    vol = None if A.vol_null[i0:i1].any() else float(A.v[i0:i1].sum())
    r0, r1 = A.range[d]
    if A.seg[r0:r1].min() == A.seg[r0:r1].max():
        dr = float(A.h[r0:r1].max() - A.l[r0:r1].min())
        dv = None if A.vol_null[r0:r1].any() else float(A.v[r0:r1].sum())
    else:
        dr, dv = None, None
    return {"open": o, "close": cl, "high": hi, "low": lo, "change_points": cl - o, "change_percent": 100.0 * (cl - o) / o if o else None,
            "range_points": hi - lo, "up_points": hi - o, "down_points": o - lo, "volume": vol,
            "share_of_day_range": (hi - lo) / dr if dr else None, "share_of_day_volume": vol / dv if (vol is not None and dv) else None}


def _sessions(C: Calc, m: T.SessionStats):
    rows = []
    labels = [window_label(w) for w in m.windows]
    for d in C.A.in_period:
        for w, lab in zip(m.windows, labels):
            st, i0, i1, _s, _e = C.window(w, d)
            if st != "ok":
                C.leave(st, d)
                continue
            rows.append({"trade_date": str(d), "window": lab, **_window_row(C, i0, i1, d)})
            C.used.add(d)
    figures = {}
    for lab in labels:
        rs = [r for r in rows if r["window"] == lab]
        f = {"dates": len(rs)}
        for k in ("change_points", "change_percent", "range_points", "up_points", "down_points"):
            a = np.array([r[k] for r in rs if r[k] is not None], float)
            f[f"mean_{k}"], f[f"median_{k}"] = _mean(a), _q(a, 0.5)
        f["up_days_percent"] = _pct(sum(r["change_points"] > 0 for r in rs), len(rs))
        f["mean_share_of_day_range"] = _mean([r["share_of_day_range"] for r in rs if r["share_of_day_range"] is not None])
        f["mean_share_of_day_volume"] = _mean([r["share_of_day_volume"] for r in rs if r["share_of_day_volume"] is not None])
        figures[lab] = f
    figures["ranked_by_mean_up_points"] = sorted(labels, key=lambda x: (figures[x]["mean_up_points"] is None, -(figures[x]["mean_up_points"] or 0.0), x))
    # the size of a session is its range (high minus low): a question about which session moves most is answered by this ranking,
    # not by the high above the open alone (users r1, triage A17: "ranked by mean up points" answered a range question)
    figures["ranked_by_mean_range_points"] = sorted(labels, key=lambda x: (figures[x]["mean_range_points"] is None, -(figures[x]["mean_range_points"] or 0.0), x))
    return rows, figures, None


def _session_conditional(C: Calc, m: T.SessionConditional):
    A = C.A
    change = {}
    for d in A.dates:
        st, i0, i1, _s, _e = C.window(m.given, d)
        if st == "ok":
            change[d] = float(A.c[i1 - 1] - A.o[i0])
    rows = []
    for d in A.in_period:
        g, t = C.bounds(m.given, d), C.bounds(m.then, d)
        if g is None or t is None:
            C.leave("window_missing", d)
            continue
        if g[1] > t[0]:
            C.leave("windows_overlap", d)
            continue
        gst, g0, g1, _s, _e = C.window(m.given, d)
        if gst != "ok":
            C.leave(gst, d)
            continue
        tst, t0, t1, _s, _e = C.window(m.then, d)
        if tst != "ok":
            C.leave(tst, d)
            continue
        if A.seg[g0] != A.seg[t0]:
            C.leave("spans_roll", d)
            continue
        gc = float(A.c[g1 - 1]) - float(A.o[g0])
        gp = 100.0 * gc / float(A.o[g0])
        if m.move.points is not None:
            thr, val = m.move.points, gc
        elif m.move.percent is not None:
            thr, val = m.move.percent, gp
        else:
            k = A.date_pos[d]
            hist = np.array([change[x] for x in A.dates[max(0, k - 60):k] if x in change], float)
            if hist.size < 20:
                C.leave("not_enough_history", d)
                continue
            thr, val = m.move.sigma * float(hist.std(ddof=1)), gc
        tr = _window_row(C, t0, t1, d)
        rows.append({"trade_date": str(d), "given_change_points": gc, "given_change_percent": gp, "threshold": thr,
                     "qualifies": bool(val >= thr if m.move.op == ">=" else val <= thr),
                     "then_change_points": tr["change_points"], "then_change_percent": tr["change_percent"], "then_range": tr["range_points"],
                     "then_up": tr["change_points"] > 0})
        C.used.add(d)

    def summary(rs):
        ch = np.array([r["then_change_points"] for r in rs], float)
        return {"dates": len(rs), "then_up_percent": _pct(sum(r["then_up"] for r in rs), len(rs)), "then_mean_change": _mean(ch),
                "then_median_change": _q(ch, 0.5), "then_mean_change_percent": _mean([r["then_change_percent"] for r in rs]),
                "then_mean_range": _mean([r["then_range"] for r in rs])}
    return rows, summary([r for r in rows if r["qualifies"]]), summary(rows)


def _level_break(C: Calc, m: T.LevelBreak):
    A = C.A
    rows = []
    sides = ["high", "low"] if m.side == "either" else [m.side]
    for d in A.in_period:
        ob, wb = C.bounds(m.of, d), C.bounds(m.watch, d)
        if ob is None or wb is None:
            C.leave("window_missing", d)
            continue
        if wb[0] < ob[1]:
            C.leave("windows_overlap", d)
            continue
        ost, o0, o1, _s, _e = C.window(m.of, d)
        if ost != "ok":
            C.leave(ost, d)
            continue
        wst, w0, w1, _s, _e = C.window(m.watch, d)
        if wst != "ok":
            C.leave(wst, d)
            continue
        if A.seg[o0] != A.seg[w0]:
            C.leave("spans_roll", d)
            continue
        H, L = float(A.h[o0:o1].max()), float(A.l[o0:o1].min())
        # Design section 6: a watch that begins later than its range ended meets a price that may have passed the level before anybody watched.
        # At or beyond it there, that end is no break of this date and no chance of one. A watch from the range's end misses nothing: a gap counts.
        begins = float(A.o[w0]) if wb[0] > ob[1] else None
        for side in sides:
            level = H if side == "high" else L
            if begins is not None and (begins >= level if side == "high" else begins <= level):
                C.leave(f"already_beyond_{side}", d)
                continue
            hit = np.flatnonzero(A.h[w0:w1] > level) if side == "high" else np.flatnonzero(A.l[w0:w1] < level)
            row = {"trade_date": str(d), "side": side, "level": level, "other_level": None, "continuation_level": None, "broken": bool(hit.size),
                   "break_time": None, "outcome": None, "minutes": None, "closed_back_inside": None, "driftless_continuation_percent": None,
                   "ordered_with_finer_bars": False, "finer_bars_differ": False}
            if hit.size:
                b = w0 + int(hit[0])
                dc = C.points(m.continuation, level, b)
                if m.reversal_to == "opposite_extreme":
                    rev = L if side == "high" else H
                elif m.reversal_to == "midpoint":
                    rev = (H + L) / 2.0
                else:
                    if m.reversal is None:
                        raise ValueError("reversal_to 'distance' needs `reversal`")
                    dr = C.points(m.reversal, level, b)
                    rev = None if dr is None else (level - dr if side == "high" else level + dr)
                if dc is None or rev is None:
                    C.leave("distance_unavailable", d)
                    continue
                cont = level + dc if side == "high" else level - dc
                s = 1.0 if side == "high" else -1.0
                # Design section 6, the break bar: only what came after the break may decide. A bar that opens beyond the level broke it
                # at its open, so the whole bar counts. Otherwise the bar's far extreme on the other side may have come before the break:
                # its finer bars say so, or it stays undecided.
                gapped = (float(A.o[b]) - level) * s > 0
                far = float(A.h[b]) if s > 0 else float(A.l[b])  # the bar's extreme in the direction of the break
                back = float(A.l[b]) if s > 0 else float(A.h[b])  # its extreme the other way
                out, k, fine, start = None, None, False, b + 1
                from_level = abs(level - rev) / (dc + abs(level - rev))
                if m.start == "after_break_bar":  # what the break bar itself did is no answer: the path starts at the next bar's open
                    from_level = None if start >= w1 else min(1.0, max(0.0, (float(A.o[start]) - rev) / (cont - rev)))
                elif gapped:
                    start = b
                elif (back - rev) * s <= 0:
                    got = C.after_break(b, s, level, cont, rev)
                    fine = got is not None
                    if got is None:
                        out = "undecided_in_break_bar"
                    elif got != "neither":
                        out, k = got, b
                elif (far - cont) * s >= 0:
                    out, k = "continuation", b
                if out is None:  # nothing came in the break bar after the break: race on
                    up, down, words = (cont, rev, {"up": "continuation", "down": "reversal"}) if side == "high" else (rev, cont, {"up": "reversal", "down": "continuation"})
                    code, k = C.race(start, w1, up, down)
                    if code == "both":
                        code = C.order(k, up, down) or code
                        fine = code != "both"
                    out = words.get(code, code)
                open_bar = {"both": k, "undecided_in_break_bar": b}.get(out)  # the bar that was left open
                last = float(A.c[w1 - 1])
                row.update({"other_level": rev, "continuation_level": cont, "break_time": _iso_us(A.ts[b]),
                            "outcome": "both_in_one_bar" if out == "both" else out, "minutes": C.minutes(b, k) if k is not None else None,
                            "closed_back_inside": (last < level) if side == "high" else (last > level),
                            "driftless_continuation_percent": None if from_level is None else 100.0 * from_level, "ordered_with_finer_bars": fine,
                            "finer_bars_differ": open_bar is not None and C.made(open_bar) is False})
            rows.append(row)
            C.used.add(d)
    figures = {}
    for g in sides + ["all"]:
        rs = [r for r in rows if g == "all" or r["side"] == g]
        br = [r for r in rs if r["broken"]]
        cnt = {k: sum(r["outcome"] == k for r in br) for k in ("continuation", "reversal", "both_in_one_bar", "undecided_in_break_bar", "neither")}
        co, rv, bo, ud = cnt["continuation"], cnt["reversal"], cnt["both_in_one_bar"], cnt["undecided_in_break_bar"]
        dec = co + rv + bo + ud  # an undecided break bar may be either outcome: it widens both bounds
        figures[g] = {"dates": len(rs), "broken": len(br), "broken_percent": _pct(len(br), len(rs)),
                      "continuation_first": co, "reversal_first": rv, "both_in_one_bar": bo, "undecided_in_break_bar": ud, "neither": cnt["neither"],
                      "ordered_with_finer_bars": sum(r["ordered_with_finer_bars"] for r in br), "finer_bars_differ": sum(r["finer_bars_differ"] for r in br),
                      "continuation_percent": _pct(co, co + rv), "continuation_percent_low": _pct(co, dec), "continuation_percent_high": _pct(co + bo + ud, dec),
                      "reversal_percent": _pct(rv, co + rv), "reversal_percent_low": _pct(rv, dec), "reversal_percent_high": _pct(rv + bo + ud, dec),
                      "closed_back_inside_percent": _pct(sum(bool(r["closed_back_inside"]) for r in br), len(br)),
                      "median_minutes_to_decision": _q([r["minutes"] for r in br if r["minutes"] is not None], 0.5)}
    allb = [r for r in rows if r["broken"]]
    neither_share = _pct(sum(r["outcome"] == "neither" for r in allb), len(allb))
    if neither_share is None or neither_share <= DRIFTLESS_MAX_NEITHER_PERCENT:
        baseline = {"driftless_continuation_percent": _mean([r["driftless_continuation_percent"] for r in allb if r["driftless_continuation_percent"] is not None]),
                    "words": "the share of decided breaks a path without drift would continue first: reversal distance / (both distances)"
                             + (", from the open of the bar after the break bar" if m.start == "after_break_bar" else "")}
    else:
        baseline = {"driftless_continuation_percent": None,
                    "words": f"not given: reversal distance / (both distances) holds only when every break is decided, and more than "
                             f"{DRIFTLESS_MAX_NEITHER_PERCENT:g}% of the breaks reached neither level before the watch window ended"}
    return rows, figures, baseline


def _opening_range(C: Calc, m: T.OpeningRange):
    A = C.A
    rows = []
    for d in A.in_period:
        s, u = _resolve_us(m.start.clock, m.start.zone, d), _resolve_us(m.until.clock, m.until.zone, d)
        if s is None or u is None:
            C.leave("window_missing", d)
            continue
        e = s + m.minutes * 60 * US
        if u <= e:
            C.leave("window_missing", d)
            continue
        r0, r1 = C.rows_between(s, e)
        w0, w1 = C.rows_between(e, u)
        st = C.status(r0, r1, s, e)
        if st == "ok":
            st = C.status(w0, w1, e, u)
        if st != "ok":
            C.leave(st, d)
            continue
        if A.seg[r0] != A.seg[w0]:
            C.leave("spans_roll", d)
            continue
        H, L = float(A.h[r0:r1].max()), float(A.l[r0:r1].min())
        uh, dh = np.flatnonzero(A.h[w0:w1] > H), np.flatnonzero(A.l[w0:w1] < L)
        ub = w0 + int(uh[0]) if uh.size else None
        db = w0 + int(dh[0]) if dh.size else None
        if ub is None and db is None:
            first = None
        elif db is None or (ub is not None and ub < db):
            first = "high"
        elif ub is None or db < ub:
            first = "low"
        else:
            first = "same_bar"
        last = float(A.c[w1 - 1])
        rows.append({"trade_date": str(d), "high": H, "low": L, "range_points": H - L,
                     "up_break_time": _iso_us(A.ts[ub]) if ub is not None else None, "down_break_time": _iso_us(A.ts[db]) if db is not None else None,
                     "first": first, "close_vs_range": "above" if last > H else "below" if last < L else "inside",
                     "minutes_between": abs(int(A.ts[ub]) - int(A.ts[db])) / (60 * US) if (ub is not None and db is not None and ub != db) else None})
        C.used.add(d)
    n = len(rows)
    up = np.array([r["up_break_time"] is not None for r in rows], bool)
    dn = np.array([r["down_break_time"] is not None for r in rows], bool)
    first = [r["first"] for r in rows]
    cv = [r["close_vs_range"] for r in rows]
    both, oh, ol = int((up & dn).sum()), int((up & ~dn).sum()), int((dn & ~up).sum())
    fh, fl = first.count("high"), first.count("low")
    figures = {"dates": n, "neither": n - both - oh - ol, "only_high": oh, "only_low": ol, "both": both, "both_percent": _pct(both, n),
               "any_break_percent": _pct(both + oh + ol, n), "first_high": fh, "first_low": fl, "first_same_bar": first.count("same_bar"),
               "first_high_percent": _pct(fh, fh + fl),
               "median_minutes_between": _q([r["minutes_between"] for r in rows if r["minutes_between"] is not None], 0.5),
               "median_range_points": _q([r["range_points"] for r in rows], 0.5),
               "close_above_percent": _pct(cv.count("above"), n), "close_inside_percent": _pct(cv.count("inside"), n),
               "close_below_percent": _pct(cv.count("below"), n)}
    return rows, figures, None


def _time_profile(C: Calc, m: T.TimeProfile):
    A = C.A
    if (m.bucket_minutes * 60) % A.bar_seconds:
        raise ValueError("bucket_minutes must be a whole number of bars")
    per, b_us = m.bucket_minutes * 60 // A.bar_seconds, m.bucket_minutes * 60 * US
    rows = []
    incomplete = 0
    wz = ZoneInfo(_ends(m.window)[1])  # buckets are named on the clock of the window's own zone (F6): its k-th stretch, every date
    for d in A.in_period:
        st, i0, i1, s, e = C.window(m.window, d)
        if st != "ok":
            C.leave(st, d)
            continue
        nb = (e - s) // b_us
        ts = A.ts[i0:i1]
        k = (ts - s) // b_us
        fits = (ts + A.bar <= s + (k + 1) * b_us) & (k < nb)
        counts = np.bincount(k[fits], minlength=nb)[:nb]
        for kk in range(int(nb)):
            if counts[kk] != per:
                incomplete += 1
                continue
            sel = np.flatnonzero(fits & (k == kk)) + i0
            a, z = int(sel[0]), int(sel[-1])
            ch = float(A.c[z] - A.o[a])
            rows.append({"trade_date": str(d), "bucket": kk, "start": _dt(s + kk * b_us).astimezone(NEW_YORK).strftime("%H:%M"),
                         "start_window_zone": _dt(s + kk * b_us).astimezone(wz).strftime("%H:%M"), "change": ch,
                         "abs_change": abs(ch), "range": float(A.h[a:z + 1].max() - A.l[a:z + 1].min()),
                         "volume": None if A.vol_null[a:z + 1].any() else float(A.v[a:z + 1].sum())})
            C.used.add(d)
    by = {(r["trade_date"], r["bucket"]): r for r in rows}
    buckets = []
    for kk in sorted({r["bucket"] for r in rows}):  # by position in the window, never by New York clock (it moves at a clock change)
        rs = [r for r in rows if r["bucket"] == kk]
        pairs = [(r["change"], by[(r["trade_date"], r["bucket"] + 1)]["change"]) for r in rs if (r["trade_date"], r["bucket"] + 1) in by]
        x = np.array([p[0] for p in pairs], float)
        y = np.array([p[1] for p in pairs], float)
        buckets.append({"bucket": kk, "start": " / ".join(sorted({r["start_window_zone"] for r in rs})) + f" {wz.key}",
                        "start_new_york": " / ".join(sorted({r["start"] for r in rs})), "dates": len(rs), "mean_abs_change": _mean([r["abs_change"] for r in rs]), "mean_range": _mean([r["range"] for r in rs]),
                        "mean_volume": _mean([r["volume"] for r in rs if r["volume"] is not None]), "pairs": len(pairs),
                        "next_bucket_correlation": _corr(x, y), "reversal_percent": _pct(int(np.sum(x * y < 0)), int(np.sum((x != 0) & (y != 0))))})
    buckets.sort(key=lambda b: (b["next_bucket_correlation"] is None, b["next_bucket_correlation"] or 0.0, b["bucket"]))
    return rows, {"buckets": buckets, "buckets_looked_at": len(buckets), "buckets_incomplete": incomplete}, None


def _relationship(C: Calc, m: T.Relationship, other):
    if other is None:
        raise ValueError("the relationship study needs the other instrument's bars (`other`)")
    A = C.A
    B = Arrays(other[0])
    if B.bar_seconds != A.bar_seconds:
        raise ValueError("both instruments must be at the same bar size")
    in_p = np.array([(d - date(1970, 1, 1)).days for d in A.in_period], np.int64)

    def keep(X: Arrays):
        k = np.isin(X.td_ord, in_p)
        if m.window is not None:
            inside = np.zeros(X.n, bool)
            for d in A.in_period:
                be = C.bounds(m.window, d)
                if be is not None:
                    inside |= (X.ts >= be[0]) & (X.ts + X.bar <= be[1]) & (X.td_ord == (d - date(1970, 1, 1)).days)
            k &= inside
        return np.flatnonzero(k)
    ka, kb = keep(A), keep(B)
    ta, tb = A.ts[ka], B.ts[kb]
    common, ia, ib = np.intersect1d(ta, tb, assume_unique=True, return_indices=True)
    only_a = np.setdiff1d(ta, common, assume_unique=True)
    only_b = np.setdiff1d(tb, common, assume_unique=True)
    for ts_set, X in ((only_a, A), (only_b, B)):
        if ts_set.size:
            pos = np.searchsorted(X.ts, ts_set)
            for t_ord in X.td_ord[pos].tolist():
                C.leave("not_aligned", date(1970, 1, 1) + timedelta(days=int(t_ord)))
    ra, rb = ka[ia], kb[ib]  # rows of each frame at the aligned starts, in time order
    prev_ok = np.r_[False, np.diff(common) == A.bar]
    gap = int((~prev_ok[1:]).sum()) if common.size > 1 else 0
    gap += 1 if common.size else 0
    rows = []
    across = 0
    for n in np.flatnonzero(prev_ok).tolist():
        a0, a1, b0, b1 = ra[n - 1], ra[n], rb[n - 1], rb[n]
        if A.td_ord[a0] != A.td_ord[a1] or B.td_ord[b0] != B.td_ord[b1]:
            across += 1
            continue
        d1 = date(1970, 1, 1) + timedelta(days=int(A.td_ord[a1]))
        if A.seg[a0] != A.seg[a1] or B.seg[b0] != B.seg[b1]:
            C.leave("spans_roll", d1)
            continue
        rows.append({"time": _iso_us(common[n]), "trade_date": str(d1), "first_change": 100.0 * (float(A.c[a1]) / float(A.c[a0]) - 1.0),
                     "second_change": 100.0 * (float(B.c[b1]) / float(B.c[b0]) - 1.0)})
        C.used.add(d1)
    t_us = np.array([_us(datetime.strptime(r["time"], T.ISO_FORMAT).replace(tzinfo=UTC)) for r in rows], np.int64)
    x = np.array([r["first_change"] for r in rows], float)
    y = np.array([r["second_change"] for r in rows], float)
    lags = {}
    for k in range(1, m.lags + 1):
        pos = np.searchsorted(t_us, t_us - k * A.bar)
        ok = (pos < t_us.size) & (t_us[np.minimum(pos, max(t_us.size - 1, 0))] == t_us - k * A.bar) if t_us.size else np.zeros(0, bool)
        cur, earlier = np.flatnonzero(ok), pos[ok]
        lags[f"first_leads_{k}"] = {"pairs": int(cur.size), "correlation": _corr(x[earlier], y[cur])}
        lags[f"second_leads_{k}"] = {"pairs": int(cur.size), "correlation": _corr(x[cur], y[earlier])}
    by_window = {}
    tds = [date.fromisoformat(r["trade_date"]) for r in rows]
    for name in NAMED_FOR_RELATIONSHIP:
        w = T.Window(session=name)
        mask = np.zeros(len(rows), bool)
        for n, (t, d) in enumerate(zip(t_us.tolist(), tds)):
            be = C.bounds(w, d)
            mask[n] = be is not None and be[0] <= t and t + A.bar <= be[1]
        by_window[name] = {"pairs": int(mask.sum()), "correlation": _corr(x[mask], y[mask])}
    dates = sorted({r["trade_date"] for r in rows})
    dpos = {d: k for k, d in enumerate(dates)}
    rd = np.array([dpos[r["trade_date"]] for r in rows], np.int64)
    R = m.rolling_dates
    roll = []
    for i in range(0, len(dates) - R + 1):
        sel = (rd >= i) & (rd < i + R)
        v = _corr(x[sel], y[sel])
        if v is not None:
            roll.append(v)
    figures = {"bars_aligned": int(common.size), "bars_only_first": int(only_a.size), "bars_only_second": int(only_b.size), "pairs": len(rows),
               "pairs_not_consecutive": gap, "pairs_across_trade_date": across, "correlation": _corr(x, y), "beta": _beta(x, y),
               "lags": lags, "by_window": by_window,
               "rolling": {"dates": R, "runs": len(roll), "min": min(roll) if roll else None, "median": _q(roll, 0.5), "max": max(roll) if roll else None}}
    return rows, figures, None


MEASURES = {"first_passage": _first_passage, "excursion": _excursion, "time_to_move": _time_to_move, "sessions": _sessions,
            "session_conditional": _session_conditional, "level_break": _level_break, "opening_range": _opening_range, "time_profile": _time_profile}


def calculate(frame, info, spec, plan, other=None, finer=None) -> dict:
    A = Arrays(frame, plan.period, plan.weekdays)
    if A.bar_seconds >= 86400:
        raise ValueError("futures studies look inside the trade date: daily bars are refused")
    C = Calc(A, spec, plan, finer[0] if finer is not None else None)
    m = plan.measure
    rows, figures, baseline = _relationship(C, m, other) if m.type == "relationship" else MEASURES[m.type](C, m)
    return {"type": m.type, "trade_dates": {"in_period": len(A.in_period), "used": len(C.used)},
            "left_out": dict(sorted(C.left.items())), "left_out_examples": {k: C.examples[k] for k in sorted(C.examples)},
            "rows": rows, "figures": figures, "baseline": baseline, "exact_ranges": exact_ranges(rows, plan), "notes": notes(plan, info)}


def notes(plan, info) -> list[str]:
    m = plan.measure
    out = ["No costs are included: these are price paths, not trades."]
    if m.type in ("first_passage", "level_break", "opening_range"):
        out.append("Where one bar reaches both levels after its open the order is not known: it is counted as both_in_one_bar and the percent "
                   "is given with bounds (counted as the one, then as the other); a level the bar opens beyond is reached first, at the open.")
    if m.type == "level_break":
        out.append("Counted only from the bar after the one that breaks the level: what that bar itself did is not looked at." if m.start == "after_break_bar"
                   else "Counted from the break itself: the bar that breaks the level is ordered by the stored finer bars, or left undecided when it also touched "
                        "the reversal level and they do not say which came first.")
    if m.type in ("first_passage", "excursion", "time_to_move"):
        out.append("An entry is the open of the first bar starting within five minutes of its moment; a path never leaves its trade date "
                   "or its contract segment.")
    if m.type == "time_to_move":
        out.append("Minutes are among the entries that reached the move; the others are censored (the horizon or the trade date ended first) "
                   "and counted, so the median of the reached understates the typical time when many are censored.")
    if m.type == "time_profile":
        out.append("Many buckets were looked at; the most negative correlation among many is not by itself a finding.")
    if m.type == "relationship":
        out.append("Bars present in only one series are counted and left out, never filled; changes are close to close of consecutive aligned "
                   "bars inside one trade date and one segment of each instrument.")
    out.append(f"95% intervals: {T.INTERVAL}.")
    out.extend(getattr(info, "limitations", ()) or ())
    return out


# ============================================================================ the check
def compare(a: dict, b: dict) -> dict:
    """Counts identical; rows identical in key and to 1e-9 in value; figures and baseline the same way."""
    diffs: list[dict] = []

    def walk(x, y, path):
        if isinstance(x, dict) and isinstance(y, dict):
            for k in sorted(set(x) | set(y), key=str):
                if k not in x or k not in y:
                    diffs.append({"path": f"{path}.{k}", "first": x.get(k, "<absent>"), "second": y.get(k, "<absent>")})
                else:
                    walk(x[k], y[k], f"{path}.{k}")
        elif isinstance(x, list) and isinstance(y, list):
            if len(x) != len(y):
                diffs.append({"path": f"{path}.length", "first": len(x), "second": len(y)})
            for k, (p, q) in enumerate(zip(x, y)):
                walk(p, q, f"{path}[{k}]")
        elif isinstance(x, bool) or isinstance(y, bool) or x is None or y is None or isinstance(x, str) or isinstance(y, str):
            if x != y:
                diffs.append({"path": path, "first": x, "second": y})
        elif isinstance(x, (int, float)) and isinstance(y, (int, float)):
            if not (abs(float(x) - float(y)) <= TOLERANCE * max(1.0, abs(float(x)))):
                diffs.append({"path": path, "first": x, "second": y})
        elif x != y:
            diffs.append({"path": path, "first": x, "second": y})
    for key in ("type", "trade_dates", "left_out", "left_out_examples", "rows", "figures", "baseline"):
        walk(a.get(key), b.get(key), key)
    p, q = a.get("exact_ranges") or {}, b.get("exact_ranges") or {}  # two ways to solve for the same share: equal to a hundred-thousandth of a point
    diffs += [{"path": f"exact_ranges.{k}", "first": p.get(k), "second": q.get(k)} for k in sorted(set(p) | set(q))
              if (p.get(k) is None) != (q.get(k) is None) or any(abs(x - y) > 1e-5 for x, y in zip(p.get(k) or (), q.get(k) or ()))]
    return {"agree": not diffs, "differences": diffs[:12], "differences_total": len(diffs)}


def _share(measure: str, figure: str):
    """What a share in percent is made of: (is the row a case, is it a hit). `name` or `name:key` (a move, a side)."""
    name, _, key = figure.partition(":")
    of = lambda r: not key or r["side"] == key  # noqa: E731
    if measure == "first_passage" and name == "target_first_percent":
        return lambda r: of(r) and r["outcome"] in ("target", "stop"), lambda r: r["outcome"] == "target"
    if measure == "time_to_move" and name == "reached_percent":
        move = float(key)  # the name of a figure holds six digits: 10,000.25 points is called 10000.2
        return lambda r: math.isclose(r["move"], move, rel_tol=1e-5), lambda r: r["reached"]
    if measure == "session_conditional" and name == "then_up_percent":
        return lambda r: r["qualifies"], lambda r: r["then_up"]
    if measure == "level_break" and name in ("reversal_percent", "continuation_percent"):
        return lambda r: of(r) and r["outcome"] in ("continuation", "reversal"), lambda r: r["outcome"] == name.split("_")[0]
    if measure == "level_break" and name == "broken_percent":
        return of, lambda r: r["broken"]
    if measure == "opening_range" and name == "both_percent":
        return lambda r: True, lambda r: r["up_break_time"] and r["down_break_time"]
    raise ValueError(f"no interval is defined for {measure} {figure}")


def _stat(measure: str, figure: str):
    """rows -> the figure, for the interval. `name` or `name:key` (a move, a window, a side)."""
    name, _, key = figure.partition(":")
    if name.endswith("_percent"):
        case, hit = _share(measure, figure)
        return lambda rs: _pct(sum(1 for r in rs if case(r) and hit(r)), sum(1 for r in rs if case(r)))

    def mean(field, sel=lambda r: True):
        return lambda rs: _mean([r[field] for r in rs if sel(r) and r[field] is not None])
    if measure == "excursion" and name in ("up_mean", "down_mean"):
        return mean("up_points" if name == "up_mean" else "down_points")
    if measure == "sessions" and name in ("mean_change_points", "mean_up_points", "mean_range_points"):
        return mean(name[5:], lambda r: r["window"] == key)
    if measure == "session_conditional" and name == "then_mean_change":
        return mean("then_change_points", lambda r: r["qualifies"])
    if measure == "relationship" and name == "correlation":
        return lambda rs: _corr([r["first_change"] for r in rs], [r["second_change"] for r in rs])
    raise ValueError(f"no interval is defined for {measure} {figure}")


def _by_date(rows: list[dict]) -> list[list[dict]]:
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r["trade_date"], []).append(r)
    return [by[d] for d in sorted(by)]


def exact_ranges(rows: list[dict], plan) -> dict[str, list[float] | None]:
    """The exact 95% range of each share that is given a range, which that range is never narrower than (intervals.exact)."""
    out, days = {}, _by_date(rows)
    for figure in HEADLINE_INTERVALS[plan.measure.type](plan.measure):
        if figure.partition(":")[0].endswith("_percent"):
            case, hit = _share(plan.measure.type, figure)
            cases = [[r for r in rs if case(r)] for rs in days]
            out[figure] = intervals.exact([sum(1 for r in c if hit(r)) for c in cases], [len(c) for c in cases])
    return out


def interval(rows: list[dict], figure: str, plan) -> list[float] | None:
    """T.INTERVAL of a figure, from the rows of its trade dates. None with fewer than 15 of them, or when they are all alike."""
    f, days = _stat(plan.measure.type, figure), _by_date(rows)
    name = figure.partition(":")[0]
    low, high = (0.0, 100.0) if name.endswith("_percent") else (-1.0, 1.0) if name == "correlation" else (0.0, None) if name in _NEVER_BELOW_ZERO else (None, None)
    return intervals.interval(len(days), lambda pick: f([r for k in pick.tolist() for r in days[k]]), low, high,
                              share=exact_ranges(rows, plan).get(figure) if high == 100.0 else None)


_NEVER_BELOW_ZERO = ("up_mean", "down_mean", "mean_up_points", "mean_range_points")
# a first-passage study of both sides gives each side its own interval (a long and a short are different questions; the pooled figure
# mixes them), and a sessions study gives the range of each window its interval first (users r1, triage A17)
HEADLINE_INTERVALS = {"first_passage": lambda m: ["target_first_percent"] + (["target_first_percent:long", "target_first_percent:short"] if m.side == "both" else []),
                      "excursion": lambda m: ["up_mean", "down_mean"],
                      "time_to_move": lambda m: [f"reached_percent:{float(x):g}" for x in m.moves],
                      "sessions": lambda m: ([f"mean_range_points:{window_label(w)}" for w in m.windows] + [f"mean_up_points:{window_label(w)}" for w in m.windows]
                                             + [f"mean_change_points:{window_label(w)}" for w in m.windows]),
                      "session_conditional": lambda m: ["then_mean_change", "then_up_percent"],
                      "level_break": lambda m: ["broken_percent", "continuation_percent", "reversal_percent"], "opening_range": lambda m: ["both_percent"],
                      "time_profile": lambda m: [], "relationship": lambda m: ["correlation"]}


def _difference(result: dict) -> dict | None:
    """session_conditional: the qualifying dates against the others (computed once, from the agreed rows, by strata.plan.stats)."""
    from strata.plan import stats
    q = [r for r in result["rows"] if r["qualifies"]]
    o = [r for r in result["rows"] if not r["qualifies"]]
    return {"against": "the dates that did not qualify",
            "up_percent": stats.two_proportions(sum(r["then_up"] for r in q), len(q), sum(r["then_up"] for r in o), len(o)),
            "mean_change": stats.two_means([r["then_change_points"] for r in q], [r["then_change_points"] for r in o])}


def run(frame, info, spec, plan, other=None, finer=None) -> dict:
    """Both calculations; the figures only when they agree."""
    from strata.futures import studies_ref
    t0 = time.perf_counter()
    a = calculate(frame, info, spec, plan, other, finer)
    t1 = time.perf_counter()
    b = studies_ref.calculate(frame, info, spec, plan, other, finer)
    t2 = time.perf_counter()
    check = compare(a, b)
    check["method"] = "studies.py (numpy over the frame) and studies_ref.py (plain loops, own trade dates and clock arithmetic), row for row"
    seconds = {"calculation": round(t1 - t0, 4), "reference": round(t2 - t1, 4)}
    if not check["agree"]:
        return {"status": "withheld", "result": None, "unconfirmed": a, "intervals": {}, "check": check, "seconds": seconds}
    found = {fig: interval(a["rows"], fig, plan) for fig in HEADLINE_INTERVALS[plan.measure.type](plan.measure)}
    if plan.measure.type == "session_conditional":
        a["difference"] = _difference(a)
    seconds["intervals"] = round(time.perf_counter() - t2, 4)
    status = "confirmed" if a["rows"] else "empty"
    return {"status": status, "result": a, "intervals": found, "check": check, "seconds": seconds}
