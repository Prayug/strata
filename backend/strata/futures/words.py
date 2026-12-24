"""What a futures result says, in the sentences a trader would use: the count and what it is out of, what it is compared with, and
how far the bars can be trusted to know. Read from the stored record and its days; no price is read and no figure calculated again here.

`conclusion(record)` has the shape of strata.plan.words.conclusion: {"lead", "second", "why", "asked", "benchmark", "gap_points"},
or None for a record without confirmed figures and for a study whose own headline says it as well as a sentence could."""
from __future__ import annotations

import re
from typing import Any

from strata.futures import types as T
from strata.plan.insight import day_words
from strata.plan.stats import wilson
from strata.plan.words import after_costs, alike, money, none_counted

SESSION = {"asia": "Asia", "london": "London", "ny_morning": "the New York morning", "ny_afternoon": "the New York afternoon", "rth": "regular hours", "eth": "the full trading day"}


def _pct(x: float) -> str:
    return f"{x:.1f}%"


def _n(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def _num(x: float) -> str:
    return f"{x:,.2f}".rstrip("0").rstrip(".")


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _pair(iv: Any) -> tuple[float, float] | None:
    return (float(iv[0]), float(iv[1])) if isinstance(iv, (list, tuple)) and len(iv) == 2 and None not in iv else None


NOT_SAID = "These days are too few to say whether the difference is more than chance."  # no 95% range is given (strata.futures.intervals)


def _against(value: float, iv: tuple[float, float], base: float, low: float | None = None, high: float | None = None) -> str | None:
    """"more often than", "less often than" or "about as often as": what the 95% range allows to be said of a share. `low` and `high` are the share with
    what the bars leave open counted one way and the other. A bar that also touched the level behind is left open, one that touched only the level ahead
    is counted, so the share leans one way: nothing is said (None) where what is open could turn the answer round, "about" into "more" or "less" too.
    The answer has to be the same for the range as measured and for the range either count would have: it moves with the share, more cases make it
    narrower, and a share nearer to 50% makes it wider."""
    low, high = min(value, value if low is None else low), max(value, value if high is None else high)
    told = low / value if value else (100.0 - high) / (100.0 - value)  # the part of all cases that the bars could tell

    def ends(share: float) -> tuple[float, float]:
        k = (told * share * (100.0 - share) / (value * (100.0 - value))) ** .5 if 0.0 < value < 100.0 else 1.0
        return share - (value - iv[0]) * k, share + (iv[1] - value) * k
    ranges = [iv, ends(low), ends(high)]
    if all(a > base for a, _ in ranges):
        return "more often than"
    if all(z < base for _, z in ranges):
        return "less often than"
    return "about as often as" if all(a <= base <= z for a, z in ranges) else None


def _too_open(n: int, minutes: Any, finer: str | None = None) -> str:
    """Why a share is not compared with chance while `n` cases are open, and what would settle them; finer bars that are stored are named by the sentence after it."""
    return f"{'It' if n == 1 else 'They'} could turn the answer round, so the share cannot be compared with chance" + (
        "." if finer else ": distances wider than a one-minute bar would leave fewer open." if minutes == 1 else f": finer bars would settle {'it' if n == 1 else 'more of them'}.")


def not_these_bars(r: dict) -> str | None:
    """Why stored finer bars left bars open that reached two levels: together they are other bars than those, so nothing was read from them."""
    n, open_ = (r.get("ambiguous") or {}).get("finer_differ"), (r.get("ambiguous") or {}).get("bars", 0) - (r.get("ambiguous") or {}).get("resolved_with_finer_bars", 0)
    if r.get("kind") == "study":
        g = (r.get("figures") or {}).get("all") or {}
        n, open_ = g.get("finer_bars_differ"), (g.get("both_in_one_bar") or 0) + (g.get("undecided_in_break_bar") or 0)
    if not n:
        return None
    size = T.BAR_SIZES[r["finer"]["res"]] // 60
    which = ("this bar" if n == 1 else "these bars") if n >= open_ else f"{n:,} of these bars"
    return (f"the stored {size}-minute bars show another high or low than {which}, so they were not used "
            "(a minute is missing there, or that file holds other prices: another contract month, or adjusted ones)")


def _distance(d: Any) -> str:
    d = d if isinstance(d, dict) else {"points": d} if isinstance(d, (int, float)) else {}
    for key, unit in (("points", "point"), ("ticks", "tick"), ("percent", "%"), ("atr", " average range")):
        if d.get(key):
            x = float(d[key])
            return f"{_num(x)}{unit}" if unit.startswith(("%", " ")) else f"{_num(x)} {unit}{'' if x == 1 else 's'}"
    return ""


def _times(k: int) -> str:
    return "once" if k == 1 else f"{k:,} times"


def _session(w: Any) -> str:
    w = w if isinstance(w, dict) else {"session": w}
    if w.get("session"):
        return SESSION.get(w["session"], str(w["session"]))
    a, b = ((w.get(k) or {}).get("clock") if isinstance(w.get(k), dict) else w.get(k) for k in ("start", "end"))
    return f"{a} to {b}" if a and b else "that window"


# ----------------------------------------------------------------------------- the kinds of study
def not_compared(r: dict) -> float | None:
    """The driftless share of a stored study that its measured one must not be held against, because what single bars leave open could turn the answer round."""
    base = next((v for k, v in (r.get("baseline") or {}).items() if k in ("break_even_percent", "driftless_continuation_percent") and v is not None), None)
    said = conclusion(r) if base is not None else None
    return base if said is not None and said["benchmark"] is None else None


def _undecided(r: dict, entries: int, neither: int, both: int) -> dict | None:
    """What is said of target or stop when not one entry was decided."""
    if not entries or neither + both != entries:
        return None
    minutes, finer = (r.get("plan") or {}).get("bar_minutes"), r.get("finer_stored")
    ask = f"{T.BAR_SIZES[finer] // 60}-minute bars are stored: choose them to settle {'it' if both == 1 else 'most of these'}." if finer and both else None
    if not both:
        return _said("Neither level was reached in time after " + ("the one entry." if entries == 1 else f"any of the {entries:,} entries."), None, None, None, None)
    held = f"{minutes}-minute bars cannot say" if finer else "the bars do not say"
    if not neither:
        return _said(("After the one entry" if both == 1 else f"After each of the {both:,} entries") + f" one bar held both levels, and {held} which came first.", None, ask, None, None)
    return _said(f"No entry was decided: {neither:,} reached neither level in time, and in {both:,} one bar held both levels, where {held} which came first.", None, ask, None, None)


def _first_passage(r: dict, f: dict, m: dict) -> dict | None:
    side = m.get("side") or "long"
    g = f.get("all") or f.get(side) or {}
    if side == "both" and isinstance(f.get("long"), dict) and isinstance(f.get("short"), dict):
        lo, sh = f["long"], f["short"]
        base, minutes = (r.get("baseline") or {}).get("break_even_percent"), (r.get("plan") or {}).get("bar_minutes")
        if lo.get("target_first_percent") is None or sh.get("target_first_percent") is None:
            return _undecided(r, *(lo.get(k, 0) + sh.get(k, 0) for k in ("entries", "neither", "both_in_one_bar")))
        ivs = [(x, _pair((r.get("intervals") or {}).get(f"target_first_percent:{side}"))) for side, x in (("long", lo), ("short", sh))]
        turns = base is not None and any(iv and _against(x["target_first_percent"], iv, base, x.get("target_first_percent_low"), x.get("target_first_percent_high")) is None for x, iv in ivs)
        why = _unknown(lo.get("both_in_one_bar", 0) + sh.get("both_in_one_bar", 0), lo.get("entries", 0) + sh.get("entries", 0), None, None, minutes, r.get("finer_stored"), turns)
        base = None if turns else base
        of = lambda x: f"in {x.get('target_first') or 0:,} of {(x.get('target_first') or 0) + (x.get('stop_first') or 0):,}"  # noqa: E731
        lead = f"The target came first {of(lo)} longs ({_pct(lo['target_first_percent'])}) and {of(sh)} shorts ({_pct(sh['target_first_percent'])})."
        second = f"A price without drift would reach it first {_pct(base)} of the time." if base is not None else None
        return _said(lead, second, why, None, base)
    p, k, stopped = g.get("target_first_percent"), g.get("target_first"), g.get("stop_first")
    if p is None or k is None:
        return _undecided(r, *(g.get(k) or 0 for k in ("entries", "neither", "both_in_one_bar")))
    base = (r.get("baseline") or {}).get("break_even_percent")
    iv = _pair((r.get("intervals") or {}).get("target_first_percent"))
    n = k + (stopped or 0)
    low, high, minutes = g.get("target_first_percent_low"), g.get("target_first_percent_high"), (r.get("plan") or {}).get("bar_minutes")
    than = _against(p, iv, base, low, high) if base is not None and iv else None
    turns = base is not None and iv is not None and than is None
    why = _unknown(g.get("both_in_one_bar") or 0, g.get("entries") or n, low, high, minutes, r.get("finer_stored"), turns)
    base = None if turns else base
    lead = f"The target came first {_times(k)} in {n:,} ({_pct(p)})"
    lead += f", {than} a price without any drift would do it." if than else "."
    second = (f"Without drift it would be {_pct(base)}. " if base is not None else "") + (f"The 95% range of what was measured is {_pct(iv[0])} to {_pct(iv[1])}." if iv else "")
    neither = g.get("neither") or 0
    if neither:
        why = " ".join(x for x in (why, f"{_n(neither, 'entry', 'entries')} reached neither level in time.") if x)
    if base is not None and not iv:
        why = " ".join(x for x in (NOT_SAID, why) if x)
    return _said(lead, second.strip() or None, why, p, base)


def _unknown(both: int, entries: int, low: float | None, high: float | None, minutes: Any = None, finer: str | None = None, turns: bool = False) -> str | None:
    """`finer`: the size of finer bars of the same series that are stored; this study reads the bars it is given only. `turns`: what is open could turn the answer round."""
    if not both:
        return None
    which = f"{minutes}-minute bars cannot say" if finer else "the bars do not say"
    out = f"In {both:,} of {entries:,} entries one bar held both levels, and {which} which came first, so {'it is' if both == 1 else 'they are'} left out of that share."
    if low is not None and high is not None:
        out += f" Counting it as a stop the share is {_pct(low)}, as a target {_pct(high)}." if both == 1 else f" Counting all of them as stops it is {_pct(low)}, all as targets {_pct(high)}."
    if turns:
        out += f" {_too_open(both, minutes, finer)}"
    if finer:
        out += f" {T.BAR_SIZES[finer] // 60}-minute bars are stored: choose them to settle {'it' if both == 1 else 'most of these'}."
    return out


IN_A_DAY = ("asia", "london", "ny_morning", "ny_afternoon")  # one after the other in a trading day, none inside another
FEW_TURNS = 15  # days; under it a share is not held against a coin


def turns(r: dict) -> list[dict]:
    """How often each session asked for went against the one asked for before it, counted from the study's own days: those on which both are stored
    and neither ended exactly where it began. `range` is the 95% range of the share, on the days taken as independent of each other."""
    if ((r.get("plan") or {}).get("measure") or {}).get("type") != "sessions" or r.get("status") != "confirmed":
        return []
    moved: dict[str, dict[str, float]] = {}
    for x in r.get("_rows") or []:
        if x.get("window") in IN_A_DAY and x.get("change_points"):
            moved.setdefault(x["window"], {})[x["trade_date"]] = x["change_points"]
    out, asked = [], [k for k in IN_A_DAY if k in moved]
    for a, b in zip(asked, asked[1:]):
        both = moved[a].keys() & moved[b].keys()
        if both:
            k, n = sum((moved[a][d] > 0) != (moved[b][d] > 0) for d in both), len(both)
            out.append({"before": a, "session": b, "against": k, "days": n, "percent": 100 * k / n, "range": list(wilson(k, n)) if n >= FEW_TURNS else None})
    return out


def _turn_words(t: dict) -> str:
    than = _against(t["percent"], tuple(t["range"]), 50.0) if t["range"] else None
    return (f"{_cap(SESSION[t['session']])} went against {SESSION[t['before']]} on {t['against']:,} of {_n(t['days'], 'day')} ({_pct(t['percent'])})"
            + (f", {than} a coin would." if than else "."))


def _few_days(r: dict, unsure: bool = False) -> str:
    """"On these 13 days ", for a first sentence that names no number of days: where they are too few for a range, or too few of them have both of what
    is compared (`unsure`), it says what was, on how few days, and not what the price does."""
    from strata.futures.intervals import LEAST_DATES
    n = (r.get("trade_dates") or {}).get("used")
    return "" if not isinstance(n, int) or n <= 0 or (n >= LEAST_DATES and not unsure) else "On this one day " if n == 1 else f"On these {n:,} days "


def _ahead(r: dict, part: str, size: str, top: Any) -> dict[Any, bool | None]:
    """Whether the part of the day that moved furthest on average moved further than each other one by more than chance, held against each other day by
    day (strata.futures.intervals.ahead). None: too few days with both. Empty: there is no other, or the record carries no days."""
    import numpy as np

    from strata.futures import intervals
    by: dict[Any, dict[str, float]] = {}
    for x in r.get("_rows") or []:
        if x.get(size) is not None:
            by.setdefault(x.get(part), {})[x["trade_date"]] = x[size]
    others = [k for k in by if k != top]
    if top not in by or not others:
        return {}
    days = sorted(by[top])
    found = intervals.ahead(np.array([by[top][d] for d in days], float), np.array([[by[k].get(d, np.nan) for k in others] for d in days], float))
    return {k: None if x is None else x[0] > 0 for k, x in zip(others, found)}


def during(window: str) -> str:
    """A part of the day as it stands in a sentence: "in Asia", "from 10:00 to 11:00 New York time" (a window of one's own is kept as its two clocks)."""
    own = None if window in SESSION else re.fullmatch(r"(\d\d:\d\d) (\S+) to (\d\d:\d\d) (\S+)", window)
    if not own:
        return f"in {SESSION.get(window, window)}"
    a, from_, b, to = own.groups()
    clock = lambda zone: f" {zone.rsplit('/', 1)[-1].replace('_', ' ')} time"  # noqa: E731
    return f"from {a}{'' if from_ == to else clock(from_)} to {b}{clock(to)}"


def _by_range(f: dict) -> list[tuple[str, dict]]:
    return sorted(((k, v) for k, v in f.items() if isinstance(v, dict) and v.get("mean_range_points") is not None), key=lambda kv: -kv[1]["mean_range_points"])


def not_told_apart(r: dict) -> str | None:
    """Of a study of sessions: that its days do not settle which of them moves most, or that they are too few to say."""
    rows = _by_range(r.get("figures") or {})
    ahead = _ahead(r, "window", "range_points", rows[0][0]) if len(rows) > 1 else {}
    close = sum(x is False for x in ahead.values())
    if close:
        return f"Which of {'the two moves more' if close == 1 else 'these moves most'} is not certain from these {rows[0][1]['dates']:,} days."
    return NOT_SAID if None in ahead.values() else None


def _sessions(r: dict, f: dict, m: dict) -> dict | None:
    rows = _by_range(f)
    if not rows:
        return None
    sym = r.get("symbol") or "It"
    top, low = rows[0][0], rows[-1]
    of = lambda kv: f"{kv[1]['mean_range_points']:,.0f}"  # noqa: E731
    where = lambda kv: during(kv[0])  # noqa: E731
    ahead = _ahead(r, "window", "range_points", top)
    close = [kv for kv in rows[1:] if ahead.get(kv[0]) is False]
    few = _few_days(r, not close and None in ahead.values())
    if close or len(rows) == 1:  # how far each one moved is what was measured; that one of them moves most is not said
        lead = f"{few or 'On an average day '}{sym} moved {of(rows[0])} points from high to low{' on average' if few else ''} {where(rows[0])}"
        lead += "".join(f"{' and' if i == len(close) - 1 else ','} {of(kv)} {where(kv)}" for i, kv in enumerate(close))
        lead += f", against {of(low)} {where(low)}." if ahead.get(low[0]) else "."
    else:
        lead = (f"{few}{sym} {'moved' if few else 'moves'} most {where(rows[0])}: {of(rows[0])} points from high to low on {'average' if few else 'an average day'}, "
                f"against {of(low)} {where(low)}.")
    ups = [(k, x["up_days_percent"], x.get("dates") or 0) for k, x in rows if x.get("up_days_percent") is not None]
    second, turned = None, turns(r)
    if len(turned) == 1 and len(rows) == 2:  # two sessions held against each other: whether the later one turns round; how often each ended higher is in the chart
        second = _turn_words(turned[0])
    elif ups:
        second = "It ended higher than it began on " + ", ".join(f"{_pct(p)} of days {during(k)}" for k, p, _ in ups) + "."
    # a session asked for that has no bars at all is said beside the figures: a list of two would pass for the answer about four
    gone = [("the time " if during(k).startswith("from ") else "") + during(k).removeprefix("in ") for k, v in f.items() if isinstance(v, dict) and v.get("dates") == 0]
    if gone:
        second = " ".join(x for x in (f"{' and '.join(gone) if len(gone) < 3 else ', '.join(gone[:-1]) + ' and ' + gone[-1]} could not be compared: no complete session of {'it is' if len(gone) == 1 else 'them is'} stored.", second) if x)
        second = second[0].upper() + second[1:]
    iv = r.get("intervals") or {}
    flat = [k for k, _, _ in ups if (p := _pair(iv.get(f"mean_change_points:{k}"))) and p[0] <= 0 <= p[1]]
    why = [not_told_apart(r)]
    if ups and len(flat) == len(ups):
        differ = len(ahead) == len(rows) - 1 and all(ahead.values())
        why.append("It leans neither up nor down by more than chance." if len(ups) == 1 else
                   "None of these sessions leans up or down by more than chance" + (": the size of the move differs, not its direction." if differ else "."))
    return _said(lead, second, " ".join(x for x in why if x) or None, None, None)


def already_beyond(r: dict) -> str | None:
    """The days a level was already passed when the watch began, which is no break of it: "On 2 more days the price was already beyond the high …"."""
    left = r.get("left_out") or {}
    n = [(end, left[f"already_beyond_{end}"]) for end in ("high", "low") if left.get(f"already_beyond_{end}")]
    if not n:
        return None
    one = sum(k for _, k in n) == 1
    return (f"On {_n(n[0][1], 'more day')} the price was already beyond the {n[0][0]} when the watch began" + (f" and on {n[1][1]:,} beyond the {n[1][0]}" if len(n) > 1 else "")
            + (": not a break, so not counted." if one else ": not breaks, so not counted."))


def _no_break(r: dict, f: dict, m: dict, g: dict) -> dict | None:
    """What is said when a level was never broken, or what followed was settled after no break."""
    ends = [(k, f[k]) for k in ("high", "low") if isinstance(f.get(k), dict) and f[k].get("dates")]
    if not ends or not m.get("of"):
        return None
    days = ends[0][1]["dates"]
    if not g.get("broken"):
        lead = (f"The {ends[0][0]} of {_session(m['of'])} was not broken on" if len(ends) == 1 else f"Neither the high nor the low of {_session(m['of'])} was broken on") + (
            " the one day." if days == 1 else f" any of the {days:,} days.")
        return _said(lead, already_beyond(r), None, None, None)
    broken, neither, held = g["broken"], g.get("neither") or 0, (g.get("both_in_one_bar") or 0) + (g.get("undecided_in_break_bar") or 0)
    if neither + held != broken:
        return None
    if held:
        lead = f"None of the {broken:,} breaks was settled: " if broken > 1 else "The one break was not settled: "
        lead += " and ".join(x for x in (f"after {neither:,} the price neither went on nor turned back far enough in time" if neither else "", f"{'one bar' if held == 1 else f'in {held:,} one bar'} held both what goes on and what turns back") if x) + "."
    else:
        lead = "After " + ("the one break" if broken == 1 else f"none of the {broken:,} breaks") + (" the price neither went on nor turned back far enough in time." if broken == 1 else " did the price go on or turn back far enough in time.")
    return _said(lead, already_beyond(r), None, None, None)


def _level_break(r: dict, f: dict, m: dict) -> dict | None:
    g = f.get("all") or f.get("high") or f.get("low") or {}
    p, broken = g.get("continuation_percent"), g.get("broken")
    if p is None or not broken:
        return _no_break(r, f, m, g)
    k, n = g.get("continuation_first") or 0, (g.get("continuation_first") or 0) + (g.get("reversal_first") or 0)
    base = (r.get("baseline") or {}).get("driftless_continuation_percent")
    iv = _pair((r.get("intervals") or {}).get("continuation_percent"))
    if not iv and (rv := _pair((r.get("intervals") or {}).get("reversal_percent"))):
        iv = (100 - rv[1], 100 - rv[0])
    ran, minutes = _distance(m.get("continuation")), (r.get("plan") or {}).get("bar_minutes")
    lost = (g.get("both_in_one_bar") or 0) + (g.get("undecided_in_break_bar") or 0)
    why = f"{lost:,} of {_n(broken, 'break')} could not be told apart inside one bar and {'is' if lost == 1 else 'are'} left out of that share." if lost else None
    than = _against(p, iv, base, g.get("continuation_percent_low"), g.get("continuation_percent_high")) if base is not None and iv else None
    other = not_these_bars(r)
    if base is not None and iv and than is None:
        base, why = None, f"{why} {_too_open(lost, minutes, other)}"
    if other:
        why = f"{why} {_cap(other)}."
    lead = f"After a break it went {ran + ' ' if ran else ''}further before it turned back {_times(k)} in {n:,} ({_pct(p)})"
    lead += f", {than} a price without any drift would do it." if than else "."
    # each end by itself: with both watched a day counts twice in "all", and "89% of 130" is no share of days
    ends = [(k, f[k]) for k in ("high", "low") if isinstance(f.get(k), dict) and f[k].get("dates")]
    second = (f"The {ends[0][0]} of {_session(m['of'])} was broken on " + " and its low on ".join(f"{e['broken']:,} of {_n(e['dates'], 'day') if i == 0 else format(e['dates'], ',')} ({_pct(e['broken_percent'])})"
              for i, (_, e) in enumerate(ends)) + ".") if ends and m.get("of") else None
    second = " ".join(x for x in (second, already_beyond(r)) if x) or None
    if base is not None:
        second = " ".join(x for x in (second, f"Without drift it would go on {_pct(base)} of the time.") if x)
    if base is not None and not iv:
        why = " ".join(x for x in (NOT_SAID, why) if x)
    return _said(lead, second, why, p, base)


def _opening_range(r: dict, f: dict, m: dict) -> dict | None:
    days, both, any_ = f.get("dates"), f.get("both"), f.get("any_break_percent")
    if not days or both is None or any_ is None:
        return None
    lead = f"{r.get('symbol') or 'It'} left the range of its first {m.get('minutes', 30)} minutes on {_pct(any_)} of {_n(int(days), 'day')}, and passed both ends of it on {_pct(100 * both / days)}."
    second = f"Only the high on {_n(f.get('only_high') or 0, 'day')}, only the low on {f.get('only_low') or 0:,}, both on {both:,}, neither on {f.get('neither') or 0:,}."
    mid = f.get("median_minutes_between")
    why = f"When both were passed, the second came {_num(mid)} minutes after the first in the middle case." if mid else None
    return _said(lead, second, why, None, None)


def _excursion(r: dict, f: dict, m: dict) -> dict | None:
    g = f.get("all") or {}
    if g.get("up_mean") is None or g.get("down_mean") is None:
        return None
    lead = f"{_few_days(r)}{r.get('symbol') or 'It'} went {g['up_mean']:,.0f} points above the entry and {g['down_mean']:,.0f} below it before the end, on average."
    second = None
    if g.get("up_median") is not None and g.get("ending_above_percent") is not None:
        second = f"In the middle case {g['up_median']:,.0f} above and {g['down_median']:,.0f} below. It ended higher on {_pct(g['ending_above_percent'])} of {_n(int(g['entries']), 'entry', 'entries')}."
    return _said(lead, second, None, g.get("ending_above_percent"), None)


def _time_to_move(r: dict, f: dict, m: dict) -> dict | None:
    rows = sorted(((float(k), v) for k, v in f.items() if isinstance(v, dict) and v.get("median_minutes") is not None), key=lambda kv: kv[0])
    if not rows:
        return None
    ways = {"up": " up", "down": " down"}.get(str(m.get("direction")), "")
    lead = f"{_few_days(r)}{r.get('symbol') or 'It'} moved {_num(rows[0][0])} points{ways} within {_minutes(rows[0][1]['median_minutes'])} in the middle case"
    lead += "".join(f"{' and' if i == len(rows) - 2 else ','} {_num(x)} within {_minutes(v['median_minutes'])}" for i, (x, v) in enumerate(rows[1:])) + "."
    n = rows[0][1].get("entries") or 0
    if all(v.get("reached") == v.get("entries") for _, v in rows):
        second = f"All {_n(int(n), 'entry', 'entries')} got that far." if len(rows) == 1 else f"All {_n(int(n), 'entry', 'entries')} got as far as each of these."
    else:
        second = "It got " + ", ".join(f"{_num(x)} points on {_pct(v['reached_percent'])}" for x, v in rows if v.get("reached_percent") is not None) + f" of {_n(int(n), 'entry', 'entries')}."
    return _said(lead, second, "The middle case is of the entries that got there." if any(v.get("reached") != v.get("entries") for _, v in rows) else None, None, None)


def _minutes(x: float) -> str:
    return f"{_num(x)} minute{'' if x == 1 else 's'}" if x < 120 else f"{x / 60:.1f} hours"


def _time_profile(r: dict, f: dict, m: dict) -> dict | None:
    rows = [b for b in f.get("buckets") or [] if b.get("mean_range") is not None]
    if not rows:
        return None
    top, low = max(rows, key=lambda b: b["mean_range"]), min(rows, key=lambda b: b["mean_range"])
    size = m.get("bucket_minutes") or 60
    part = "hour" if size == 60 else f"{size} minutes"
    begins, ahead = {b["bucket"]: b["start_new_york"] for b in rows}, _ahead(r, "bucket", "range", top["bucket"])
    close, sym = [k for k in sorted(begins) if ahead.get(k) is False], r.get("symbol") or "It"
    few = _few_days(r, not close and None in ahead.values())
    points, the = f"{top['mean_range']:,.0f} points from high to low", f"the {part} from {top['start_new_york']} New York"
    far = f"{points} on {'average' if few else 'an average day'}"
    if close:
        n = len(close)
        others = f"{'one' if n == 1 else n} other {part if size == 60 else 'stretch'}{'' if n == 1 else 's' if size == 60 else 'es'}"
        lead = f"{few}{sym} moved furthest in {the}, {far}, but {others} may move as far."
        named = " and ".join(x for x in (", ".join(begins[k] for k in close[:-1]), begins[close[-1]]) if x)
        named = f"{'That is the hour' if n == 1 else 'Those are the hours'} from {named}: w" if size == 60 and n <= 4 else "W"
        why = f"{named}hich of {'the two moves more' if n == 1 else 'them moves most'} is not certain from these {top['dates']:,} days."
    else:
        lead = (f"{few}{sym} {'moved' if few else 'moves'} most in {the}: {far}." if low is not top else
                f"{few or 'On an average day '}{sym} moved {points}{' on average' if few else ''} in {the}.")
        why = NOT_SAID if None in ahead.values() else None
    second = f"The quietest {'was' if size == 60 else 'were'} the one{'' if size == 60 else 's'} from {low['start_new_york']}: {low['mean_range']:,.0f} points." if low is not top and low["bucket"] not in close else None
    return _said(lead, second, why, None, None)


def _relationship(r: dict, f: dict, m: dict) -> dict | None:
    c = f.get("correlation")
    if c is None:
        return None
    a, b = r.get("symbol") or "It", (m.get("other") or {}).get("symbol") if isinstance(m.get("other"), dict) else m.get("other") or "the other"
    how = "almost exactly" if abs(c) >= 0.98 else "closely" if abs(c) >= 0.8 else "to some degree" if abs(c) >= 0.4 else "only loosely"
    few = _few_days(r)
    lead = f"{few}{a} and {b} {'moved' if few else 'move'} {'together' if c >= 0 else 'against each other'} {how}: a correlation of {c:.2f}, where {'1 is exactly together' if c >= 0 else '−1 is exactly opposite'} and 0 is not at all."
    second = f"For each 1% {b} moved, {a} moved {f['beta']:.2f}%." if f.get("beta") is not None else None
    lags = {k: v.get("correlation") for k, v in (f.get("lags") or {}).items() if isinstance(v, dict) and v.get("correlation") is not None}
    why = None
    if lags:
        k, x = max(lags.items(), key=lambda kv: abs(kv[1]))
        why = "Neither moves ahead of the other: a bar or more apart there is next to no connection." if abs(x) < 0.1 else \
              f"The strongest link with a delay is {x:.2f}, {a if k.startswith('first') else b} first by {_n(int(k.rsplit('_', 1)[1]), 'bar')}."
    return _said(lead, second, why, None, None)


def _moved(w: dict) -> str:
    """"rose 0.5% or more", "fell by its usual day's move or more"."""
    kind, x = next(((k, float(w[k])) for k in ("points", "percent", "sigma") if w.get(k) is not None), ("points", 0.0))
    up = w.get("op") == ">="
    size = {"points": f"{_num(abs(x))} points", "percent": f"{_num(abs(x))}%", "sigma": f"{_num(abs(x))} times its usual move"}[kind]
    if kind == "sigma" and abs(x) == 1:
        size = "by its usual move"
    if (x >= 0) == up:
        return f"{'rose' if up else 'fell'} {size} or more"
    return f"did not {'fall' if up else 'rise'} more than {size}"


def _session_conditional(r: dict, f: dict, m: dict) -> dict | None:
    days, up = f.get("dates"), f.get("then_up_percent")
    if not days or up is None:
        return None
    rest = r.get("baseline") or {}   # every day that could be judged, the qualifying ones among them
    then, given = _session(m.get("then")), _session(m.get("given"))
    lead = f"On the {_n(int(days), 'day')} {given} {_moved(m.get('move') or {})}, {then} ended higher {_pct(up)} of the time"
    lead += f", against {_pct(rest['then_up_percent'])} on all {rest['dates']:,} days." if rest.get("then_up_percent") is not None and rest.get("dates") else "."
    a, b = f.get("then_mean_change"), rest.get("then_mean_change")
    second = f"Its average change was {a:+,.0f} points on those days" + (f", {b:+,.0f} over all of them." if b is not None else ".") if a is not None else None
    p = ((r.get("difference") or {}).get("up_percent") or {}).get("p_value")
    why = None if p is None else ("The gap to the days that did not qualify is no more than chance gives on so few days." if p > 0.05 else "The gap to the days that did not qualify is more than chance usually gives; it is still one test of one period.")
    return _said(lead, second and second.replace("-", "\u2212"), why, up, rest.get("then_up_percent"))


STUDIES = {"first_passage": _first_passage, "sessions": _sessions, "level_break": _level_break, "opening_range": _opening_range, "session_conditional": _session_conditional,
           "excursion": _excursion, "time_to_move": _time_to_move, "time_profile": _time_profile, "relationship": _relationship}


def _said(lead: str, second: str | None, why: str | None, asked: float | None, base: float | None) -> dict:
    return {"lead": lead, "second": second, "why": why, "asked": asked, "benchmark": base, "gap_points": None if asked is None or base is None else asked - base}


# ----------------------------------------------------------------------------- a backtest
def _wiped_out(r: dict, n: int, net: float, did: str, costs: Any) -> tuple[str, str] | None:
    """The two sentences of a test whose account closed trades took to zero: that comes before any total, because trades after it are in the total
    and could not have been placed (strata.futures.run.account_state, which the page's own note is made of)."""
    from strata.futures.run import account_state
    acct = account_state(r) or {}
    gone = acct.get("wiped_out")
    if not gone:
        return None
    start, later = money(acct["start"]).removesuffix(".00"), acct["later_trades"]
    who = f"The account, {start} by assumption," if acct.get("start_is_default") else f"The {start} account"
    lead = f"{who} was wiped out on {day_words(gone['date'])}."
    if later:
        return lead, f"Counted as if it could have gone on, it {did}{after_costs(costs)} on {_n(n, 'trade')}; {'the one' if later == 1 else f'the {later:,}'} placed after that could not have been."
    return lead, f"It {did}{after_costs(costs)} on {_n(n, 'trade')}{', more than the account held' if -net > acct['start'] else ''}."


def _backtest(r: dict, f: dict) -> dict | None:
    n, net = f.get("trades"), f.get("net_pnl")
    if not n or net is None:
        return None
    before, costs = f.get("before_costs", f.get("gross_pnl_before_slippage")), f.get("total_costs")
    say = alike(net, before, costs)
    did = "broke even" if abs(net) < 0.005 else f"{'made' if net > 0 else 'lost'} {say(abs(net))}"
    who = "A coin flip" if (r.get("plan") or {}).get("direction") == "random" else "It"
    lead = f"{who} {did}{after_costs(costs)} on {_n(int(n), 'trade')}."
    empty = _wiped_out(r, int(n), net, did, costs)
    second = None if after_costs(costs) else none_counted(net)
    if empty:
        lead, second = empty
    elif before is not None and costs:
        if net < 0 <= before:
            second = f"Before costs it was ahead by {say(before)}: {say(costs)} of commissions and slippage took more than all of it."
        elif net < 0:
            second = f"It was already losing {say(abs(before))} before any cost; costs added {say(costs)}."
        else:
            second = f"Before costs it made {say(before)}; costs took {say(costs)}."
    other, both = f.get("net_pnl_optimistic"), f.get("ambiguous_trades") or 0
    open_bars, turned = "", 0.0  # what the bars leave open, and by how much a trade it could lift the average
    if both and other is not None and abs(other - net) >= 0.5:
        flips, turned = (other > 0) != (net > 0), (other - net) / n
        open_bars = (f"In {_n(both, 'trade')} one bar held both the stop and the target. {'It counts' if both == 1 else 'They count'} here as "
                     f"{'a stop' if both == 1 else 'stops'}; the other way round the result is {say(other)}"
                     + (", so these bars cannot say whether it makes or loses money." if flips else ".")
                     + (f" {_cap(x)}." if (x := not_these_bars(r)) else ""))
    from strata.futures.run import no_range, trade_days
    iv, none = _pair((r.get("intervals") or {}).get("average_trade")), no_range(r)
    if none == "trades":
        k = trade_days(r)
        luck = f"{_n(k, 'day')} with a trade {'is' if k == 1 else 'are'} too few to tell this from luck."
    elif none == "alike":
        luck = "Its trades came out alike, so they do not show how much such a result can vary."
    elif not iv:
        luck = "It covers too few days to tell this from luck."
    elif iv[0] <= 0 <= iv[1]:
        luck = "The average trade is too close to zero, for how much the trades vary, to tell this from luck."
    else:
        far = "above zero by more than chance usually gives" if net > 0 else f"lost {money(abs(net) / n, True)}, further below zero than chance usually gives"
        if (iv[0] + turned if net > 0 else -iv[1] - turned) > 0:
            luck = f"The average trade {'is ' if net > 0 else ''}{far}{', in one short stretch of one market' if net > 0 else ''}."
        else:
            luck = f"As counted here the average trade {'is ' if net > 0 else ''}{far}; the other way round it {'is' if net > 0 else 'did'} not."
    return _said(lead, second, " ".join(x for x in (open_bars, luck) if x), None, None)


def conclusion(record: Any) -> dict | None:
    r = record if isinstance(record, dict) else {}
    if r.get("status") != "confirmed":
        return None
    f = r.get("figures") if isinstance(r.get("figures"), dict) else {}
    try:
        if r.get("kind") == "backtest":
            return _backtest(r, f)
        m = (r.get("plan") or {}).get("measure") or {}
        make = STUDIES.get(str(m.get("type")))
        return make(r, f, m) if make else None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None   # a record of another version: its page shows the headline it was stored with
