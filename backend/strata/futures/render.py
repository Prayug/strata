"""The reading of a futures plan (V13 F4): one sentence that says exactly what is calculated, its parts, and the conventions.

The reading is built from the plan and from the series actually read (`info`), so it names the contract or continuous series, the
provider, the bar size and the trade dates; a commission the plan leaves out is the specification's assumption and is said so.
"""
from __future__ import annotations

from datetime import date
from zoneinfo import ZoneInfo

from strata.futures import feasible, sessions
from strata.futures import types as T
from strata.futures.specs import round_to_tick


def _n(x: float) -> str:
    return f"{x:,.2f}".rstrip("0").rstrip(".") if isinstance(x, float) else f"{x:,}"


def _and(names) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def distance(d: T.Distance | None, tick: float | None = None) -> str:
    """In words; with `tick`, points that are no whole number of ticks are said as the price they are rounded to."""
    if d is None:
        return "none"
    if d.points is not None:
        used = max(tick, round_to_tick(d.points, tick)) if tick else d.points
        near = f" (traded as {_n(float(used))}, the nearest tick)" if abs(used - d.points) > 1e-9 else ""
        return f"{_n(float(d.points))} point{'s' if d.points != 1 else ''}{near}"
    if d.ticks is not None:
        return f"{d.ticks} tick{'s' if d.ticks != 1 else ''}"
    if d.percent is not None:
        return f"{_n(float(d.percent))}% of the entry price"
    return f"{_n(float(d.atr))} x the average true range of the {d.atr_bars} {'trade dates' if d.atr_of == 'day' else 'bars'} before the entry"


def _window(w: T.Window) -> str:
    return sessions.window_text(w)


def _series(node, info: T.SeriesInfo | None, spec) -> str:
    bar = f"{node.bar_minutes}-minute bars"
    if info is None:
        what = node.series.id or (f"{node.symbol}.b, built from stored dated contracts" if node.series.roll else "the series the tools choose")
        return f"{node.symbol} ({spec.name}, {what}, {bar})"
    if info.kind == "contract":
        what = f"contract {info.series_id} from {info.provider.upper() if info.provider == 'cnbc' else info.provider}"
    elif info.kind == "built_continuous":
        names = f"{_and(info.contracts)} " if info.contracts else "stored dated contracts "
        src = f"from {'CNBC' if info.provider == 'cnbc' else info.provider} "
        what = f"{info.series_id}, joined from {names}{src}({(info.roll_rule or {}).get('type', 'calendar')} roll)"
    elif info.kind == "provider_continuous":
        what = f"{info.series_id}, a continuous series as {info.provider} rolled it (contract of each bar not known)"
    else:
        what = info.series_id
    pf = f", priced from {info.priced_from} bars" if info.priced_from else ""
    return f"{node.symbol} ({spec.name}, {what}{pf}, {bar}"


def _dates(node, first: str | None, last: str | None) -> str:
    if first and last:
        return f", trade dates {first} to {last})"
    p = node.period
    if p.start or p.end:
        return f", trade dates {p.start or 'the first stored'} to {p.end or 'the last stored'})"
    return ", every stored trade date)"


_DAY = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday", "fri": "Friday"}


def _days(node) -> str:
    """A weekday is that of the trade date: an entry at 18:30 New York time on Monday trade dates is made on Sunday evening, and that is said; so it is
    where the plan's own clock shows another day than the trade date's."""
    if not node.weekdays:
        return "every trade date"
    at, monday = node.entry if node.kind == "futures_backtest" else getattr(node.measure, "entries", None), date(2026, 1, 5)
    eve = at is not None and at.type == "at_time" and any(sessions.resolve(at.at, monday).astimezone(ZoneInfo(z)).date() != monday for z in (T.NY, at.at.zone))
    return f"on {_and(_DAY.get(d, d) for d in node.weekdays)} trade dates{' (which begin at 18:00 New York time the evening before)' if eve else ''}"


def _entry(e) -> str:
    if e.type == "at_time":
        return f"at {sessions.moment_text(e.at)}"
    if e.type == "every":
        return f"every {e.minutes} minutes through {_window(e.window)}"
    if e.type == "on_move":
        return f"after a move of {distance(e.move)} within {e.within_minutes} minutes during {_window(e.window)}, at the next bar's open"
    late = ", also where the price is already beyond it when the watch begins" if _later(e.of, e.watch) else ""
    return f"when a bar of {_window(e.watch)} first trades beyond the {'high or low' if e.side == 'either' else e.side} of {_window(e.of)}{late}, at the next bar's open"


def _later(of: T.Window, watch: T.Window) -> bool:
    """Whether the watch begins later than its range has ended, on a winter or a summer date (two cities may change their clocks in different weeks)."""
    end, start = sessions.window_moments(of)[1], sessions.window_moments(watch)[0]
    return any(sessions.resolve(start, d) > sessions.resolve(end, d) for d in (date(2026, 1, 5), date(2026, 3, 16), date(2026, 7, 6), date(2026, 10, 27)))


def _side(node) -> str:
    d = node.direction
    return {"long": "long", "short": "short", "random": f"long or short by a seeded draw (seed {node.seed})", "alternate": "long first, then alternating",
            "follow": "in the direction of the move", "fade": "against the move"}[d]


def _size(s: T.Size, spec) -> str:
    if s.contracts is not None:
        return f"{s.contracts} contract{'s' if s.contracts != 1 else ''}"
    if s.risk_dollars is not None:
        return f"as many contracts as keep the loss at the stop, costs included, within ${_n(float(s.risk_dollars))}"
    return f"as many contracts as keep the loss at the stop within {_n(float(s.risk_percent))}% of equity"


def _exits(node, spec) -> str:
    e, tick, n = node.exits, spec.tick_size, node.size.contracts
    parts = []
    if e.stop:
        parts.append(f"stop {distance(e.stop, tick)}")
    split = len(e.targets) > 1 or any(t.fraction < 1 for t in e.targets)
    shares = feasible.closes(n, e.targets) if split and n is not None and not node.adds else None  # whole contracts, so not always the share asked
    for i, t in enumerate(e.targets):
        frac = f" ({_n(t.fraction * 100)}% of the contracts{f', {shares[i]} of {n}' if shares else ''})" if split else ""
        parts.append(f"target{' ' + str(i + 1) if len(e.targets) > 1 else ''} {distance(t.distance, tick)}{frac}")
    if e.trail:
        parts.append(f"a trailing stop {distance(e.trail.distance, tick)} behind the best price" + (f" once {distance(e.trail.after, tick)} in favour" if e.trail.after else ""))
    if e.break_even:
        parts.append(f"the stop moved to the entry{f' + {e.break_even.offset_ticks} ticks' if e.break_even.offset_ticks else ''} once {distance(e.break_even.after, tick)} in favour")
    parts += [f"{a.contracts} contract{'s' if a.contracts != 1 else ''} added once {distance(a.after, tick)} {'in favour' if a.when == 'favourable' else 'against it'}" for a in node.adds]
    tail = []
    if e.max_minutes:
        tail.append(f"after {e.max_minutes} minutes")
    if e.flat_at:
        tail.append(f"at {sessions.moment_text(e.flat_at)}")
    if not e.overnight:
        tail.append("at the trade date's last bar")
    last = "else " + (f"closed {' or '.join(tail)}" if tail else "held overnight until an exit comes")
    if e.overnight:
        last += (", held overnight until then" if tail else "") + (", closed at a contract roll and opened again on the new contract" if node.roll == "reopen" else "")
    return "; ".join((*parts, last))


def _costs(node, spec) -> str:
    c = node.costs
    if c.commission_per_side is None:
        comm = f"${_n(spec.commission_per_side)} a contract a side (Strata's assumption)"
    else:
        comm = f"${_n(float(c.commission_per_side))} a contract a side"
    slip = f"{c.slippage_ticks} tick{'s' if c.slippage_ticks != 1 else ''} of slippage on market and stop fills"
    if c.slippage_ticks_target:
        slip += f", {c.slippage_ticks_target} on target fills"
    return f"{slip}, {comm}"


def _account(a: T.Account) -> str:
    parts = []
    if a.daily_loss_limit:
        parts.append(f"a daily loss limit of ${_n(float(a.daily_loss_limit))}")
    if a.max_open_trades != 1:
        parts.append(f"at most {a.max_open_trades} trades open")
    if a.max_contracts:
        parts.append(f"at most {a.max_contracts} contracts")
    if a.max_trades_per_day:
        parts.append(f"at most {a.max_trades_per_day} trades a trade date")
    return ("; " + ", ".join(parts)) if parts else ""


def _horizon(h: T.Horizon) -> str:
    if h.minutes:
        return f"for {h.minutes} minutes (not past the trade date's last bar)"
    if h.until:
        return f"until {sessions.moment_text(h.until)}"
    return "until the trade date's last bar"


def _measure(m, node, spec) -> str:
    t, tick = m.type, spec.tick_size
    if t == "first_passage":
        side = {"long": "long", "short": "short", "both": "once long and once short", "random": f"long or short by a seeded draw (seed {node.seed})"}[m.side]
        return (f"from the open of the bar {_entry(m.entries)}, taken {side}: whether a target of {distance(m.target, tick)} is reached before a stop of "
                f"{distance(m.stop, tick)}, followed {_horizon(m.horizon)}")
    if t == "excursion":
        return f"from the open of the bar {_entry(m.entries)}: the most the price rose and fell, in points, {_horizon(m.horizon)}"
    if t == "time_to_move":
        mv = ", ".join(_n(float(x)) for x in m.moves)
        way = {"either": "either way", "up": "up", "down": "down"}[m.direction]
        return f"from the open of the bar {_entry(m.entries)}: the minutes until the price is first {mv} points away {way}, {_horizon(m.horizon)}"
    if t == "sessions":
        return "for each of " + "; ".join(_window(w) for w in m.windows) + ": the change from its first open to its last close, its range, and the most it rose and fell from that open"
    if t == "session_conditional":
        mv = m.move
        thr = f"{_n(mv.points)} points" if mv.points is not None else (f"{_n(mv.percent)}%" if mv.percent is not None else f"{_n(mv.sigma)} standard deviations of its own change over the 60 trade dates before")
        return f"on the trade dates when {_window(m.given)} moved {mv.op} {thr}: what {_window(m.then)} did, beside every date with both windows"
    if t == "level_break":
        lv = {"high": "high", "low": "low", "either": "high or low"}[m.side]
        rev = {"opposite_extreme": "the window's opposite extreme", "midpoint": "the window's midpoint", "distance": f"{distance(m.reversal, tick)} back through the level"}[m.reversal_to]
        frm = "from the bar after that one" if m.start == "after_break_bar" else "from that bar"
        late = " (a level the price is at or beyond when the watch begins is no break, and that date is counted apart)" if _later(m.of, m.watch) else ""
        return (f"whether the {lv} of {_window(m.of)} is traded beyond during {_window(m.watch)}{late}, and {frm} which comes first: "
                f"{distance(m.continuation, tick)} further beyond it, or {rev}")
    if t == "opening_range":
        return f"the range of the {m.minutes} minutes from {sessions.moment_text(m.start)}: whether its high, its low, both or neither are passed before {sessions.moment_text(m.until)}, and which first"
    if t == "time_profile":
        return f"each {m.bucket_minutes}-minute stretch of {_window(m.window)}: its mean absolute change and range, and how its change relates to the next stretch's"
    w = f" during {_window(m.window)}" if m.window else ""
    return (f"beside {m.other} on the bars both have with the same start{w}: the correlation of bar-to-bar percent changes, the beta, the same at lags up to {m.lags}, "
            f"and over every run of {m.rolling_dates} trade dates")


def sentence(node, info: T.SeriesInfo | None, spec, first: str | None = None, last: str | None = None, cautions=()) -> str:
    """The plan in one sentence, then what is stored and not read, and what the plan does otherwise than it reads (`cautions`)."""
    head = _series(node, info, spec) + _dates(node, first, last)
    rest = "".join(f" {x}" for x in (*(info.left_out if info is not None else ()), *cautions))
    if node.kind == "futures_study":
        return f"{head}: {_days(node)}, {_measure(node.measure, node, spec)}. A price path, no costs; a bar that reaches both levels is counted apart, with bounds.{rest}"
    tie = "a bar that reaches both stop and target counts as the stop (the other order is shown beside it)"
    return (f"{head}: {_days(node)} {_entry(node.entry)}, {_side(node)}, {_size(node.size, spec)} at the bar's open; {_exits(node, spec)}"
            f"{_account(node.account)}; {_costs(node, spec)}; {tie}.{rest}")


def parts(node, info: T.SeriesInfo | None, spec, first: str | None = None, last: str | None = None) -> list[dict]:
    out = [{"part": "instrument", "text": _series(node, info, spec) + _dates(node, first, last)}]
    if node.kind == "futures_study":
        out.append({"part": "measure", "text": _measure(node.measure, node, spec)})
        if node.weekdays:
            out.append({"part": "days", "text": _days(node)})
    else:
        out += [{"part": "entry", "text": f"{_days(node)} {_entry(node.entry)}"}, {"part": "direction", "text": _side(node)},
                {"part": "size", "text": _size(node.size, spec)}, {"part": "exits", "text": _exits(node, spec)},
                {"part": "costs", "text": _costs(node, spec)}]
        if _account(node.account):
            out.append({"part": "account", "text": _account(node.account)[2:]})
    return out


def conventions(node, info: T.SeriesInfo | None, spec) -> list[str]:
    out = ["Times: a moment is a clock time in its own zone, resolved inside each trade date (18:00 New York the evening before to 18:00); "
           "a window is [start, end) and is used only on dates it is complete (first and last bar within five minutes of its ends, whatever the bar size, "
           "at least 80% of its bars, and no bar lying across its start or end)."]
    if node.kind == "futures_backtest":
        out += ["Entries at a moment fill at the open of the first bar starting within five minutes of it; signal entries at the next bar's open.",
                "Stops fill at the stop (or the bar's open when it opens beyond), with slippage; a moved stop acts from the next bar.",
                "Every trade is calculated twice (an engine and a plain-loop reference) under both conventions; figures only when they agree."]
    else:
        out.append("Both calculations (numpy and a plain-loop reference with its own clock arithmetic) must agree row for row. 95% intervals: " + T.INTERVAL + ".")
    if info is not None and info.kind == "provider_continuous" and info.rolls == "detected":
        out.append("Nothing is priced, measured or carried across a change of contract that was found: a path, window or trade that reaches it is left out and counted. "
                   "In this joined history a change can only be found by the size of a price jump at the start of a trading day.")
    else:
        out.append("Nothing is priced, measured or carried across a roll: a path, window or trade that reaches a contract segment's end is left out and counted.")
    if info is not None and info.priced_from:
        out.append(f"{node.symbol}, priced from {info.priced_from} bars: the micro's own prices and liquidity are not stored.")
    return out
