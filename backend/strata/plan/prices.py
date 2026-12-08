"""Which recorded option prices a backtest plan is tested on, decided from the plan and from what the store's option-bar
index holds (docs/PLAN_BACKTEST.md section 2; the V12 execution convention, section 7).

Two sources exist (`describe_data` gives their dates): one-minute bars of option TRADES, for the (session, contract) pairs the
store's option-bar index lists (`MarketStore.option_bar_index`: one row per pair downloaded to completion, "ok" or "empty");
and END-OF-DAY bid/ask quotes of the whole chain, one snapshot a session at the 16:00 close. They are never mixed inside one
result, and neither is ever swapped for the other after a plan has been accepted.

`"auto"`: a plan that enters or exits during the session (an exit on the underlying's move included) is tested on the
recorded trades, the only prices that exist then. A plan whose every entry and exit is at the close is tested on the
recorded trades when the index holds its expirations on at least half (`AUTO_SHARE`) of the period's sessions that could
have them (`auto_sessions`), or on at least as many of those sessions as the end-of-day quotes are stored for; otherwise on
the end-of-day quotes: where the trades of an expiration are stored on a few sessions only, they would price those few and
skip the rest. Until V12 the choice was a fixed rule of 7 calendar days.

Which stored expiration is "the one a leg asks for" is decided here too (`taken`), and strictly: the trades are stored
selectively, so the stored expiration nearest the days asked need not be the nearest LISTED one, and a leg is never filled
with another contract than the plan's.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from strata.plan import schema as S

# V12: no longer decides anything. It was the fixed reach of the recorded trades until V12 (expirations 0 to 7 days out); the
# reach is now read from the store's index (`stored`). Kept for readers of records made before V12.
INTRADAY_MAX_DAYS = 7
# a days-to-expiration value counts as part of the usual reach of the stored trades (in the refusal's words) when it is stored
# on at least this share of the sessions that have any; the rest are said as "only on a few sessions"
USUAL_SHARE = 0.25
# an "auto" plan whose every entry and exit is at the close is tested on the recorded trades only when the index holds its
# expirations on at least this share of the period's sessions that could have them (see `auto_sessions`, `price_mode`)
AUTO_SHARE = 0.5


def max_days(e: S.Expiration, period_start: date | None = None) -> int | None:
    """The most calendar days there can be from an entry to this expiration, or None when the plan alone does not bound it
    (one exact date, in a period with no first day). Sessions are counted with the longest gap a weekend and a holiday can
    make; one exact date is counted from the first day of the plan's period, before which there is no entry."""
    if e.days is not None:
        return e.days
    if e.sessions is not None:
        return 0 if e.sessions == 0 else e.sessions + 2 * ((e.sessions + 4) // 5) + 1  # 1 -> 4 (Friday to Tuesday after a Monday holiday), 5 -> 8
    if e.weekday is not None:
        return 7 * e.weeks_ahead + 4  # a Monday entry and the Friday of that week
    if e.date is not None and period_start is not None:
        return max(0, (e.date - period_start).days)
    return None


def far(e: S.Expiration, period_start: date | None = None) -> bool:
    """Can this expiration be more than 7 days after an entry (or is that not bounded)? (Before V12 this decided the prices.)"""
    m = max_days(e, period_start)
    return m is None or m > INTRADAY_MAX_DAYS


def at_close(a: S.At) -> bool:
    return a.anchor == "close" and a.minutes == 0


def all_at_close(plan: S.Backtest) -> bool:
    """Every entry and the exit are at the session's close (or the position is held to expiration)."""
    x = plan.exits
    return (plan.entry.trigger is None and all(at_close(a) for a in plan.entry.at) and x.after_minutes is None
            and (x.hold_to_expiration or (x.time is not None and at_close(x.time))))


def underlying_exit(plan: S.Backtest) -> bool:
    """Whether the position is closed on the underlying's move (`underlying_up` / `underlying_down`), which is looked at every
    minute of the session: an exit during the session, which only the recorded intraday trades can price. (It is kept out of
    `all_at_close`, whose callers say what to move to the close, and an underlying rule has no time to move.)"""
    x = plan.exits
    return x.underlying_up is not None or x.underlying_down is not None


# ----------------------------------------------------------------------------- what the index holds
@dataclass
class Stored:
    """What the option-bar index of one instrument holds: for each session, the days from the session to each expiration
    with at least one (session, contract) row in the index (any status), counted to the session the contract really ends on;
    and, for the refusal's words, the same counted over the rows with stored trades (status "ok")."""
    symbol: str
    dataset: str | None
    by_session: dict = field(default_factory=dict)       # date -> frozenset of days to expiration (any row)
    traded: dict = field(default_factory=dict)           # days to expiration -> (first session, number of sessions) with an "ok" row

    def sessions(self) -> list[date]:
        return sorted(self.by_session)


_CACHE: dict = {}


def _effective(e: date) -> date:
    """The session on which a contract dated `e` really ends (the session before it when the market is closed that day), as
    the engine counts it (strata.engine.selection.effective_expiration)."""
    from strata.core import calendar as cal
    return e if cal.is_trading_day(e) else cal.prev_trading_day(e)


def stored(store, symbol: str, dataset=None) -> Stored:
    """The index of `symbol`'s recorded option trades, summarised (read once and kept while the index file is unchanged)."""
    import polars as pl
    ds = dataset if dataset is not None else store.option_dataset(symbol, "trade", res="1m")
    if ds is None:
        return Stored(symbol, None)
    ip = store.dataset_dir(ds) / "index.parquet"
    try:
        stamp = ip.stat().st_mtime_ns
    except OSError:
        return Stored(symbol, ds.id)
    key = (str(store.root), ds.id)
    hit = _CACHE.get(key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    idx = store.option_bar_index(symbol, dataset=ds)
    out = Stored(symbol, ds.id)
    if not idx.is_empty():
        pairs = idx.select("date", "expiration", (pl.col("status") == "ok").alias("ok")).group_by("date", "expiration").agg(pl.col("ok").any())
        eff: dict = {}
        by: dict = {}
        first: dict = {}
        count: dict = {}
        for d, e, ok in pairs.iter_rows():
            if e is None or d is None:
                continue
            if e not in eff:
                eff[e] = _effective(e)
            n = (eff[e] - d).days
            if n < 0:
                continue
            by.setdefault(d, set()).add(n)
            if ok:
                first[n] = min(first.get(n, d), d)
                count[n] = count.get(n, 0) + 1
        out.by_session = {d: frozenset(v) for d, v in by.items()}
        out.traded = {n: (first[n], count[n]) for n in first}
    if len(_CACHE) > 16:
        _CACHE.clear()
    _CACHE[key] = (stamp, out)
    return out


def tolerance(days: int) -> int:
    """How far the engine lets a chosen expiration be from the days a leg asks for on selectively stored trades
    (strata.engine.selection.dte_tolerance)."""
    from strata.engine.selection import dte_tolerance
    return dte_tolerance(days)


def _trading(d: date, k: int) -> bool:
    """Whether the day `k` days after session `d` is a trading day (only then can a contract end on it)."""
    from datetime import timedelta

    from strata.core import calendar as cal
    return cal.is_trading_day(d + timedelta(days=k))


def taken(have: frozenset | set, days: int, pick: str, d: date) -> int | None:
    """The stored expiration (in days from session `d`) that the leg's rule takes, when the store shows it to be the one the
    leg asks for: `days` away with the engine's `pick` ("exact", "nearest", "at_least", "at_most"). None otherwise.

    `have` holds only what was downloaded. So for a pick other than "exact", the stored expiration the engine would take counts
    only when no trading day lies nearer to the days asked ("at_least" / "at_most": between the days asked and it): on such a
    day an expiration may have been listed that the store does not hold, and whether one was is not recorded. A leg is never
    filled with another contract than the one the plan asks for, so that session gives no trade. (Until this rule the
    engine's own tolerance decided, and a leg asking for 10 days counted as stored wherever a 7-day expiration was.) The
    engine's tolerance (`tolerance`) stays an upper bound, as the engine applies it."""
    if not have:
        return None
    if pick == "exact" or (pick == "nearest" and days == 0):
        return days if days in have else None
    tol = tolerance(days) if days else None
    if pick == "at_least":
        c = [n for n in have if n >= days]
        if not c or (tol is not None and min(c) - days > tol):
            return None
        return None if any(_trading(d, k) for k in range(days, min(c))) else min(c)
    if pick == "at_most":
        c = [n for n in have if n <= days]
        if not c or (tol is not None and days - max(c) > tol):
            return None
        return None if any(_trading(d, k) for k in range(max(c) + 1, days + 1)) else max(c)
    best = min(have, key=lambda n: (abs(n - days) * 2 + (n < days)))  # the engine's own order: the nearest, a tie to the longer
    gap = abs(best - days)
    if tol is not None and gap > tol:
        return None
    for k in range(max(0, days - gap), days + gap + 1):
        if k == best or k in have:
            continue
        if (abs(k - days) < gap or (abs(k - days) == gap and k > best)) and _trading(d, k):
            return None
    return best


def nearest_stored(have: frozenset | set, days: int) -> int | None:
    """The stored expiration (days out) nearest the days asked, whatever its distance: for the words of a skipped moment."""
    return min(have, key=lambda n: (abs(n - days) * 2 + (n < days))) if have else None


def leg_served(have: frozenset | set, days: int, pick: str, d: date) -> bool:
    """Whether the expirations stored on session `d` (`have`: days to expiration) hold the one the leg asks for (`taken`)."""
    return taken(have, days, pick, d) is not None


def missing_leg(st: Stored, d: date, legs: list[tuple[int, str]], only_inexact: bool = False) -> int | None:
    """The index of the first leg ((days, pick)) whose expiration the index does not hold on session `d`, or None when it holds
    every leg's. A session with no row at all is left to the run ("the session has no option data"): None. With `only_inexact`,
    legs that ask for an exact expiration are not looked at (the engine takes that expiration or nothing by itself)."""
    have = st.by_session.get(d)
    if not have:
        return None
    for i, (n, p) in enumerate(legs):
        if only_inexact and p == "exact":
            continue
        if not leg_served(have, n, p, d):
            return i
    return None


def _can_exist(plan: S.Backtest, d: date) -> list[list[tuple[int, str]]]:
    """The legs' (days, engine pick) of each of the plan's positions that can exist on session `d` by the calendar: every
    position unless a leg wants an expiration EXACTLY so many days away, when the day that many days later must be a trading
    day (a Wednesday has no contract exactly 3 days out)."""
    from strata.plan import backtest as B
    out = []
    for pos in plan.alternatives():
        legs = []
        for leg in pos.legs:
            n = B.leg_days(leg.expiration, d)[0]
            legs.append((n, B.engine_pick(leg.expiration, n) if n is not None else None))
        if any(n is None or (p == "exact" and not _trading(d, n)) for n, p in legs):
            continue
        out.append(legs)
    return out


def served_counts(plan: S.Backtest, st: Stored, start: date | None, end: date | None, sessions: list[date] | None = None) -> tuple[int, int, int]:
    """(some, every, possible) over the sessions of the period the index covers (it has a row for them), or over `sessions`
    when given (a session without any row then counts as holding nothing). `possible`: the sessions on which one of the
    plan's positions can exist at all (`_can_exist`). `some`: those on which the index holds every leg's expiration for at
    least one position; `every`: for every position that can exist on the session (a plan of several positions is priced
    whole only there)."""
    some = every = possible = 0
    for d in (st.sessions() if sessions is None else sessions):
        if (start is not None and d < start) or (end is not None and d > end):
            continue
        have = st.by_session.get(d) or frozenset()
        if not have and sessions is None:
            continue
        can = held = 0
        for legs in _can_exist(plan, d):
            can += 1
            held += all(leg_served(have, n, p, d) for n, p in legs)
        possible += can > 0
        some += held > 0
        every += can > 0 and held == can
    return some, every, possible


def auto_sessions(plan: S.Backtest, st: Stored, quote_days: list[date]) -> list[date]:
    """The sessions "auto" decides from for a plan whose every entry and exit is at the close: the trading sessions from the
    later of the period's start and the first session either source holds (the index, the end-of-day quotes) to the earlier
    of the period's end and the last session either source holds, on which one of the plan's positions can exist by the
    calendar (`_can_exist`). Every such session is counted, whether or not either source holds it, so that the share is
    the plan's own and not that of the sessions the index happens to have rows for."""
    from strata.core import calendar as cal
    held = st.sessions()
    ends = [x for x in (held[0] if held else None, quote_days[0] if quote_days else None) if x is not None]
    lasts = [x for x in (held[-1] if held else None, quote_days[-1] if quote_days else None) if x is not None]
    if not ends:
        return []
    a, b = plan.period.start, plan.period.end
    lo, hi = max([min(ends)] + ([a] if a is not None else [])), min([max(lasts)] + ([b] if b is not None else []))
    if lo > hi:
        return []
    return [d for d in cal.trading_days(lo, hi) if _can_exist(plan, d)]


def served_sessions(plan: S.Backtest, st: Stored, start: date | None, end: date | None) -> tuple[int, int]:
    """(served, possible): the sessions of the period on which the index holds the expirations of every position of the plan
    that can exist there, and those on which a position can exist at all (`served_counts`)."""
    _, every, possible = served_counts(plan, st, start, end)
    return every, possible


def served_somewhere(plan: S.Backtest, st: Stored, start: date | None, end: date | None) -> bool:
    """Whether, on at least one session of the period, the index holds every leg's expiration for at least one position."""
    return served_counts(plan, st, start, end)[0] > 0


def _runs(values: list[int]) -> str:
    """Days-to-expiration values in words, runs of consecutive values joined: "8 to 12, 23 to 32 and 87 to 94 days"."""
    runs: list[list[int]] = []
    for n in sorted(values):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    parts = [f"{a} to {b}" if a != b else f"{a}" for a, b in runs]
    said = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return f"{said} day{'s' if (len(values) != 1 or values[0] != 1) else ''}"


def reach_words(st: Stored) -> str:
    """What the index holds, in words: the usual range of days to expiration with stored trades and from when, and the rest."""
    if not st.traded:
        return f"no recorded one-minute option trades are stored for {st.symbol}"
    sessions = sum(1 for d, v in st.by_session.items() if v)
    usual = sorted(n for n, (_, k) in st.traded.items() if k >= USUAL_SHARE * sessions)
    rest = sorted(n for n in st.traded if n not in usual)
    if usual:
        # as runs of days, never as one span from the least to the most: days between the runs are not stored
        since = min(st.traded[n][0] for n in usual)
        out = f"the recorded one-minute option trades of {st.symbol} are of expirations {_runs(usual)} out, stored from {since}"
    else:
        out = f"the recorded one-minute option trades of {st.symbol} are stored on a few sessions only"
    if rest:
        k = len({d for d, v in st.by_session.items() if any(n in v for n in rest)})
        out += f"; other expirations ({_runs(rest)} out) only on {k} session{'s' if k != 1 else ''}"
    return out


def reach_brief(st: Stored) -> str:
    """The same in a few words, for describe_data: "expirations 0 to 7 days out (from 2024-01-18); 8 to 12, 23 to 32 and 87
    to 94 days out on 141 sessions only"."""
    if not st.traded:
        return "none"
    sessions = sum(1 for d, v in st.by_session.items() if v)
    usual = sorted(n for n, (_, k) in st.traded.items() if k >= USUAL_SHARE * sessions)
    rest = sorted(n for n in st.traded if n not in usual)
    parts = []
    if usual:
        parts.append(f"expirations {_runs(usual)} out (from {min(st.traded[n][0] for n in usual)})")
    if rest:
        k = len({d for d, v in st.by_session.items() if any(n in v for n in rest)})
        span = f"{_runs(rest)} out"
        parts.append(f"{span} on {k:,} session{'s' if k != 1 else ''} only" if usual else f"expirations {span}, on {k:,} session{'s' if k != 1 else ''} only")
    return "; ".join(parts)


def collect_words(st: Stored) -> str:
    """How longer expirations are added to the store, in one sentence."""
    src = st.dataset.split("/", 1)[0] if st.dataset else "<source>"
    return (f"Longer expirations can be collected with the application's collector (on the command line: `strata download {src} option_trades "
            f"{st.symbol} --max-dte <days>`; the Data page offers the same download), and the plan run again.")


# ----------------------------------------------------------------------------- the choice
def price_mode(plan: S.Backtest, store=None) -> tuple[str, str]:
    """("intraday" | "end_of_day" | "modeled", why).

    "auto": a plan that enters or exits during the session (an exit on the underlying's move included) can only be priced
    by the recorded intraday trades, so it uses them (and is refused before it runs when no session of its period has its
    expirations: `strata.plan.backtest.scope`). A plan whose every entry and exit is at the close uses the recorded trades
    when the index holds its expirations on at least `AUTO_SHARE` of the period's sessions that could have them
    (`auto_sessions`, whether or not either source holds them), or on at least as many of those sessions as end-of-day quotes
    are stored for (none included); otherwise the end-of-day quotes. The entry conditions are not looked at: every session
    of the period counts. Only that case reads the store (`store`, or the application's own store when None). The reason
    says the counts the choice was made from."""
    if plan.prices != "auto":
        return plan.prices, {"intraday": "the plan asks for the recorded intraday option trades",
                             "end_of_day": "the plan asks for the end-of-day option quotes",
                             "modeled": "the plan asks for modeled (theoretical) option prices: an estimate, not recorded prices"}[plan.prices]
    if not all_at_close(plan) or underlying_exit(plan):
        return "intraday", ("the plan enters or exits during the session, which only the recorded intraday option trades can price, so the "
                            "recorded intraday option trades are used")
    if store is None:
        from strata.data.store import MarketStore
        store = MarketStore()
    from strata.plan import backtest as B
    st = stored(store, plan.symbol)
    qdays = B.option_sessions(store, plan.symbol, "end_of_day")[1]
    days = auto_sessions(plan, st, qdays)
    some, served, possible = served_counts(plan, st, None, None, days)
    if some == 0:
        return "end_of_day", ("every entry and exit is at the close and no recorded intraday trade is stored for the plan's expirations, so the "
                              "end-of-day option quotes are used")
    quoted = len(set(qdays) & set(days))
    held = (f"recorded intraday trades of the plan's expirations are stored on {'only ' if served < AUTO_SHARE * possible else ''}{served:,} of the "
            f"period's {possible:,} sessions that could have them")
    if quoted == 0:
        return "intraday", (f"every entry and exit is at the close; {held}, and no end-of-day option quotes are stored for the period, so the "
                            "recorded intraday option trades are used")
    if served >= AUTO_SHARE * possible:
        return "intraday", f"every entry and exit is at the close, and {held}, so the recorded intraday option trades are used"
    q = f"end-of-day option quotes are stored for {quoted:,} session{'s' if quoted != 1 else ''} of the period"
    if served >= quoted:
        return "intraday", f"every entry and exit is at the close; {held}, and {q}, which is no more, so the recorded intraday option trades are used"
    return "end_of_day", f"every entry and exit is at the close; {held}, while {q}, so the end-of-day option quotes are used"


def quote_sessions(store, plan: S.Backtest) -> int:
    """How many sessions of the plan's period have end-of-day option quotes stored."""
    from strata.plan import backtest as B
    days = B.option_sessions(store, plan.symbol, "end_of_day")[1]
    a, b = plan.period.start, plan.period.end
    return sum(1 for d in days if (a is None or d >= a) and (b is None or d <= b))


def mode_of(plan: S.Backtest, store=None) -> str:
    return price_mode(plan, store)[0]
