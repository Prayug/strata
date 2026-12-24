"""One account followed over a trade path, in the order things happen.

THE TRADE PATH (plain dicts, see docs/ACCOUNT.md): each trade has `entry_time`, `exit_time` (ISO-8601, UTC), `trade_date`
(the trading day it counts toward), `pnl` (net dollars, realised at the exit), `costs`, `contracts`, and as much of its life
as is known: `marks` (one per bar while it was open: the worst, the best and the last unrealised dollars of the bar), or only
`mae`/`mfe` (the worst and best unrealised dollars of the whole trade), or nothing (the exit alone).

THE EVENT ORDER
  1. An account is opened on a day on which a trade was entered (`Path.starts`). It takes only trades entered on that day or
     later, never one that was already open, and its calendar days are counted from that day.
  2. Days in date order; inside a day, trades in the order they were CLOSED, because a result joins the balance when its trade
     closes; inside a trade, its marks in time order, then its exit. A trade belongs wholly to its `trade_date`. A trade whose
     `entry_trade_date` (optional; the trading day of its entry under the account's own definition of a day) is an earlier day,
     or that was held more than 24 hours, spans days: its unrealised path is not split between the days, so the daily loss limit
     of the day it was entered never sees the part of that path before the day ended, and an end-of-day trailing threshold that
     moved when that day ended is applied to the whole path. Under a daily loss limit or an end-of-day trailing drawdown an
     account that took such a trade is therefore reported as not decided. (A static or intraday trailing threshold does not
     depend on the day, and trades open together are reported apart, below.)
  3. Which trades are taken is decided in the order they were ENTERED, over all days: no trade is taken on a day the daily loss
     limit has stopped, and a trade that would put more contracts on, beside those open at that moment, than the position limit
     allows is not taken (or ends the account at that entry, as the rule says).
  4. While a trade is open, at every mark: equity = closed balance + unrealised. An INTRADAY trailing threshold follows the
     highest equity, unrealised profit included, the moment it is made. The drawdown threshold and the daily loss limit
     (the day's closed result plus the unrealised result) are both looked at on that equity. A breach ends the account, or
     stops the day, AT THAT MOMENT: what the trade did afterwards does not count. When one fall crosses both levels, the
     higher level was reached first and is the one that acts. Whatever the rules say, an account has no money left at $0: equity
     at or under $0 ends it (`no_money`), unless a drawdown threshold at or above $0 was reached first.
  5. At the exit: the trade's result joins the closed balance; the threshold and the daily limit are looked at again on it
     (a closed balance at or under the threshold ends the account even when the daily limit, the higher level, stopped the
     day first); then the profit target, on the closed balance only, and it counts only when the minimum trading days and the
     consistency rule hold at that moment. An account that passes stops trading.
  6. At the end of the day: an END-OF-DAY trailing threshold moves to the day's closing balance minus the amount when that
     is a new high (it never moves during the day); payouts are made (a withdrawal does not lower the threshold, so one that
     leaves the balance at or under it ends the account); the maximum trading days are looked at.
  7. An account that has not passed by the end of its last allowed calendar day fails on that day, whether or not anything was
     traded later: the path carries the day its data end (`data_end`), which can be long after its last trade.

WHAT IS NOT KNOWN IS NOT GUESSED. Inside one bar the order of its low and its high is unknown, and with `mae`/`mfe` only
the same is true of the whole trade. Every account is therefore followed twice:
  conservative  the favourable extreme first (it raises an intraday trailing threshold), then the adverse extreme; a forced
                close by the daily loss limit is filled at the worst unrealised value of the bar
  optimistic    the adverse extreme first, then the favourable one, then the bar's last value against the threshold its
                own high set; a forced close by the daily loss limit is filled exactly at the limit. A trade that ended inside its last
                bar (`exit_inside`, at a stop or a target) saw nothing of that bar but its exit: the rest of the bar can have come after it
and the result is `decided` only when both end the same way on the same day. Without a daily loss limit that stops the day
the two are true bounds (the threshold of any real order lies between theirs at every moment). With one, the fill of the
forced close is itself unknown and the two runs may go on to take different trades: they are then two scenarios, the worst
fill and the best fill, and still only their agreement is reported as decided.
A trade with neither marks nor `mae`/`mfe` has an unknown path: with a drawdown or a daily loss limit in force only a
failure on the closed balance is certain (the path could only have made it earlier), and not even that when a daily loss
limit stops the day (an earlier stop could have spared the account later trades), nor when trades were open together or held past
the end of a day; anything else is not decided.
Trades open at the same time: the closed balance is followed exactly, but their unrealised results are never added together,
so an account that held two at once under a drawdown or a daily loss limit is reported as not decided (`together`). With
neither rule only $0 is looked at while a trade is open (a trade with no record of its ups and downs is taken never to have gone
beyond its own result, which the output notes), and the account is not decided only when the worst of the open trades together could
have reached it. A day the daily limit stopped closes every trade open at that moment at a value nobody
recorded: the conservative run takes the worst of that trade's life, the optimistic run the best.
Each reason an account is not decided has a code (`WHY`): the two readings bound the truth only for `order` and
`forced_close`; for `together` and `held` the truth can lie outside both, worse or better. (Under payout rules `forced_close` does not bound it either:
a kinder fill can set off a payout, and the account then ends sooner than with a less kind one.)
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from operator import attrgetter
from typing import Any

from strata.account.rules import Rules, parse_rules

LEVELS = ("marks", "mae_mfe", "exit_only")
RANK = {"failed": 0, "unresolved": 1, "passed": 2}  # for comparing two outcomes of one start: a failure is the worst
EPS = 1e-9
# why an account is not decided. order: the best and the worst moment inside a bar (or a trade) end it differently. forced_close: so does the
# price at which the daily limit closed a trade. together: trades were open at the same time. held: a trade was held past the end of a day, or
# past the day the account ended. no_path: trades with no record of their ups and downs.
WHY = ("order", "forced_close", "together", "held", "no_path")
_BY_ENTRY = attrgetter("entry", "exit")
# When in its day a rule acted: (a clock time, the bar inside the trade that closed then). A trade is refused before its first bar and a target is reached at the exit, after
# the last one; a payout comes after every trade of its day, and what ends an account with the day after that.
_AT_ENTRY, _AT_EXIT, _AT_PAYOUT, _AT_DAYS_END = -1, math.inf, (math.inf, 0), (math.inf, 1)


class PathError(ValueError):
    """A trade path that cannot be read. `problems` name each trade and say what is wrong with it."""

    def __init__(self, problems: list[dict]):
        super().__init__("; ".join(f"{p['path']}: {p['message']}" for p in problems[:5]))
        self.problems = problems


@dataclass(frozen=True, slots=True)
class Trade:
    day: date
    entry: float      # seconds since 1970, UTC
    exit: float
    pnl: float        # net dollars realised at the exit
    contracts: float
    lo: float         # the worst unrealised dollars of its whole life, never above 0 or its own result
    hi: float         # the best, never below 0 or its own result
    bars: tuple | None  # ((low, high, close), ...) when marks were given
    level: str        # marks | mae_mfe | exit_only
    spans: bool = False  # entered on an earlier trading day than its trade_date (or held more than 24 hours)
    opened: date | None = None  # the trading day it was entered on; None for a made-up trade
    n: int = -1       # its place in the list the path was read from
    inside: bool = False  # it ended inside its last bar, whose high and low can have come after the exit


@dataclass(frozen=True)
class Path:
    days: list          # [(date, ordinal, (Trade, ...)), ...] in date order, the trades of a day in the order they were closed
    trades: int
    levels: dict        # how many trades came at each level of detail
    overlapping: int    # trades entered before an earlier trade was closed
    longer_than_a_day: int  # trades held more than 24 hours (counted wholly on their trade_date)
    spanning_days: int = 0  # trades entered on an earlier trading day than their trade_date, or held more than 24 hours
    entries: tuple = ()     # the same trades in the order they were entered
    # one account can be opened on each day a trade was entered: (that day, the first of `days` that closes a trade entered on it or
    # later, the first of `entries` that was)
    starts: tuple = ()
    data_end: date | None = None  # the last day the data cover (a backtest's tested period can go on after its last trade)

    def level(self) -> str:
        """The level every trade reaches: the coarsest one present."""
        return next((l for l in reversed(LEVELS) if self.levels.get(l)), "marks")


def _when(v: Any) -> float:
    if not isinstance(v, str):
        raise ValueError("a time is an ISO-8601 string, for example 2025-03-04T14:35:00Z")
    d = datetime.fromisoformat(v.strip())
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()  # a time without a zone is read as UTC


def _number(v: Any, name: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"`{name}` is a number")
    return float(v)


def compile_path(trades: Any, size: float = 1.0, commission_per_contract: float = 0.0, data_end: Any = None) -> Path:
    """Read and order a trade path. `size` multiplies every trade (its contracts, result, costs and unrealised values: the
    assumption is that a result scales with the number of contracts, with no effect on the fills). `commission_per_contract`
    is a round-turn cost the trades do not already include: it is taken off the result and off every unrealised value.
    `data_end` (YYYY-MM-DD) is the last day the data behind the trades cover; without it they end with the last trade."""
    if not isinstance(trades, (list, tuple)):
        raise PathError([{"path": "trades", "message": "the trades are a list of objects"}])
    # the multiplier is checked once, as itself: a negative size used to be reported once per trade, as if each trade were wrong (users r1 #15)
    if isinstance(size, bool) or not isinstance(size, (int, float)) or not math.isfinite(size) or size <= 0:
        raise PathError([{"path": "size", "message": "the size multiplies every trade's contracts, so it must be a number more than 0"}])
    problems: list[dict] = []
    out: list[Trade] = []
    levels = dict.fromkeys(LEVELS, 0)
    for n, t in enumerate(trades):
        try:
            if not isinstance(t, dict):
                raise ValueError("a trade is an object")
            entry, exit_ = _when(t.get("entry_time")), _when(t.get("exit_time"))
            if exit_ < entry:
                raise ValueError("`exit_time` is before `entry_time`")
            day = date.fromisoformat(str(t.get("trade_date")))
            entry_day = t.get("entry_trade_date")
            entry_day = None if entry_day is None else date.fromisoformat(str(entry_day))
            if entry_day is not None and entry_day > day:
                raise ValueError("`entry_trade_date` is after `trade_date` (the trading day of the exit)")
            contracts = _number(t.get("contracts", 1), "contracts") * size
            if contracts <= 0:
                raise ValueError("`contracts` must be more than zero")
            fee = commission_per_contract * contracts
            pnl = _number(t.get("pnl"), "pnl") * size - fee
            marks, mae, mfe = t.get("marks"), t.get("mae"), t.get("mfe")
            bars = None
            if marks:
                rows = sorted(((_when(m.get("time")), _number(m.get("low"), "low"), _number(m.get("high"), "high"), _number(m.get("close"), "close")) for m in marks), key=lambda r: r[0])
                if any(not lo <= c <= hi for _, lo, hi, c in rows):
                    raise ValueError("in a mark, `low` <= `close` <= `high`")
                bars = tuple((lo * size - fee, hi * size - fee, c * size - fee) for _, lo, hi, c in rows)
                lo, hi, level = min(b[0] for b in bars), max(b[1] for b in bars), "marks"
            elif mae is not None and mfe is not None:
                lo, hi, level = _number(mae, "mae") * size - fee, _number(mfe, "mfe") * size - fee, "mae_mfe"
                if mae > 0 or mfe < 0:
                    raise ValueError("`mae` is zero or below and `mfe` is zero or above (dollars of unrealised result)")
            else:
                lo, hi, level = 0.0, 0.0, "exit_only"
            levels[level] += 1
            # a trade starts at zero and ends at its result, so its range holds both whatever the marks said
            # a trade spans days when its entry is on an earlier trading day, or when it was open longer than any day is long
            long = exit_ - entry > 86400
            spans = (entry_day is not None and entry_day < day) or long
            opened = entry_day or (min(day, datetime.fromtimestamp(entry, timezone.utc).date()) if long else day)
            if t.get("exit_inside") not in (None, True, False):
                raise ValueError("`exit_inside` is true or false")
            out.append(Trade(day, entry, exit_, pnl, contracts, min(lo, pnl, 0.0), max(hi, pnl, 0.0), bars, level, spans, opened, n, bool(t.get("exit_inside") and bars)))
        except (ValueError, TypeError, AttributeError) as e:
            if len(problems) < 20:
                problems.append({"path": f"trades[{n}]", "message": str(e)})
    if problems:
        raise PathError(problems)
    out.sort(key=lambda x: (x.day, x.exit, x.entry))
    days: list = []
    for t in out:
        if not days or days[-1][0] != t.day:
            days.append((t.day, t.day.toordinal(), []))
        days[-1][2].append(t)
    entries = sorted(out, key=_BY_ENTRY)
    overlapping, last_exit = 0, -math.inf
    for t in entries:
        overlapping += t.entry < last_exit
        last_exit = max(last_exit, t.exit)
    starts, i, k = [], 0, 0
    for opened in sorted({t.opened for t in out}):
        while not any(t.opened >= opened for t in days[i][2]):
            i += 1
        while entries[k].opened < opened:
            k += 1
        starts.append((opened, i, k))
    end = None if data_end is None else date.fromisoformat(str(data_end)[:10])
    return Path([(d, o, tuple(ts)) for d, o, ts in days], len(out), levels, overlapping, sum(t.exit - t.entry > 86400 for t in out),
                sum(t.spans for t in out), tuple(entries), tuple(starts), end)


class _R:
    """The rules as plain numbers for the loop."""
    __slots__ = ("start", "target", "kind", "dd", "cap", "dll", "dll_fail", "pos", "pos_fail", "cons", "min_days", "max_days", "max_cal", "payout", "path_rules")

    def __init__(self, r: Rules):
        self.start, self.target = r.starting_balance, r.profit_target
        d = r.drawdown
        self.kind = 0 if d is None else {"static": 1, "trailing_end_of_day": 2, "trailing_intraday": 3}[d.kind]
        self.dd = d.amount if d else None
        self.cap = r.starting_balance + d.stops_rising_at if d is not None and d.stops_rising_at is not None else math.inf
        self.dll = r.daily_loss_limit.amount if r.daily_loss_limit else None
        self.dll_fail = bool(r.daily_loss_limit and r.daily_loss_limit.on_breach == "fail")
        self.pos = r.position_limit.contracts if r.position_limit else None
        self.pos_fail = bool(r.position_limit and r.position_limit.over_limit == "fail")
        self.cons = r.consistency.max_day_percent / 100.0 if r.consistency else None
        self.min_days, self.max_days, self.max_cal, self.payout = r.min_trading_days, r.max_trading_days, r.max_calendar_days, r.payout
        self.path_rules = self.kind != 0 or self.dll is not None  # rules that look at equity while a trade is open

    def ends_at(self, peak: float) -> tuple[float, str]:
        """The equity that ends the account and the rule it ends by: the drawdown threshold below `peak`, but never less than $0, where there
        is no money left to trade with whatever the rules say."""
        threshold = min(peak - self.dd, self.cap) if self.kind else -math.inf
        return (threshold, "drawdown") if threshold >= 0 else (0.0, "no_money")


class _Entries:
    """Which trades an account takes, decided in the order they were ENTERED while `_run` books their results in the order they were
    CLOSED. Used only where the two orders can differ: trades open at the same time, or one held across days under a position limit."""
    __slots__ = ("R", "trades", "k", "opened", "acts", "open", "left_out", "stop", "skipped", "rejected", "together", "to_zero")

    def __init__(self, R: _R, trades: tuple = (), k: int = 0, opened: date | None = None, acts: list | None = None):
        self.R, self.trades, self.k, self.opened, self.acts = R, trades, k, opened, acts
        self.open: list = []               # taken, and not closed when the last of them was entered
        self.left_out: set = set()         # id() of the trades not taken
        self.stop: tuple | None = None     # the day the daily limit stopped last, and the close of the trade that stopped it
        self.skipped = self.rejected = self.together = 0
        self.to_zero = False               # the worst of the trades open together, added up, reaches $0

    def next_day(self, trades: tuple) -> None:
        """A simulated day stands alone: it is one historical day, whose own clock times order its trades."""
        self.trades, self.k, self.open, self.left_out, self.stop = sorted(trades, key=_BY_ENTRY), 0, [], set(), None

    def decide(self, bal: float, before: float = math.inf, through: date | None = None) -> Trade | None:
        """Decide the trades entered before the moment `before` (or up to the end of the day `through`); `bal` is the closed balance until
        then. Returns the trade that broke a position limit which ends the account, if one did: the account was over at that entry."""
        R = self.R
        while self.k < len(self.trades):
            x = self.trades[self.k]
            if x.opened > through if through is not None else (x.entry >= before and x.exit > before):
                break
            self.k += 1
            if self.opened is not None and x.opened < self.opened:
                continue
            if self.stop is not None and x.entry >= self.stop[1] and (self.opened is None or x.opened == self.stop[0]):
                self.left_out.add(id(x))
                self.skipped += 1
                continue
            self.open = [o for o in self.open if o.exit > x.entry]
            if R.pos is not None and x.contracts + sum(o.contracts for o in self.open) > R.pos + EPS:
                if R.pos_fail:
                    return x
                self.left_out.add(id(x))
                self.rejected += 1
                if self.acts is not None:
                    self.acts.append((x.opened, (x.entry, _AT_ENTRY), "position_limit", "refused_a_trade"))
                continue
            self.open.append(x)
            if len(self.open) > 1:
                self.together += 1
                self.to_zero |= bal + sum(o.lo for o in self.open) <= EPS
        return None


def _run(days: Any, i0: int, R: _R, worst: bool, log: list | None = None, daily: list | None = None, overlap: bool = False, acts: list | None = None, which: list | None = None, whole: bool = False) -> dict:
    """Follow one account to its end. On a Path it is the account opened on start number `i0`; on a list of simulated days, the one opened on
    day `i0`. `worst` picks the conservative order inside a bar (see the module's text). `overlap`: a simulated day may hold trades that were
    open at the same time (a Path knows it of itself). `acts`, on a Path: filled with everything a rule did to the account, as (day, when in it, rule, what it did). `which`: filled with the places
    (`Trade.n`) of the trades taken, one list for every row of `daily`. `whole`: the optimistic order, with the last bar of a trade that ended inside it read whole
    all the same, its low before its exit (see `judge`)."""
    real = isinstance(days, Path)
    entries = _Entries(R) if overlap else None
    held_over, opened, data_end = False, None, None
    if real:
        path, (opened, i0, k) = days, days.starts[i0]
        days, held_over, data_end = path.days, path.spanning_days > 0, path.data_end
        if path.overlapping or (held_over and R.pos is not None):
            entries = _Entries(R, path.entries, k, opened, acts)
    ord0 = opened.toordinal() if real else days[i0][1]
    last = math.inf if R.max_cal is None else ord0 + R.max_cal - 1  # the last calendar day on which the account can still pass
    start = R.start
    bal = peak = start
    kind, dd, cap, target = R.kind, R.dd, R.cap, R.target
    floor, ends_by = R.ends_at(peak)
    limit = -math.inf        # the equity at which the daily loss limit acts on the day being followed
    limit_before = limit     # and on the day followed before it
    best_day = 0.0
    days_traded = taken = stops = skipped = rejected = unknown = blocked = since_payout = spanned = inside = 0
    stop_day = None          # the last day the daily loss limit stopped
    closest = math.inf       # the smallest distance between equity and the threshold
    payouts: list = []
    own_payout = False       # the account's own payout took its balance to the threshold
    status = rule = None
    when = _AT_DAYS_END      # the moment of its last day at which the account ended
    still_open: list = []    # trades open when something other than their own prices ended the account
    end_day = followed = opened or days[i0][0]  # the last day of the account so far, and the day followed before it
    last_result = 0.0        # the trading result of the last day followed (before any payout that day): the failing day's, for a failure

    def left_on(i: int, night: date) -> list:
        """The trades still open at the end of the day `night`; `i` is the next day of the path."""
        if not real:
            return []
        if entries is not None:
            return [o for o in entries.open if o.opened <= night < o.day]
        after = next((t for t in days[i][2] if t.opened >= opened), None) if i < len(days) else None  # one at a time: only the next can be
        return [after] if after is not None and after.opened <= night else []

    for i in range(i0, len(days)):
        day, ordinal, trades = days[i]
        if held_over:
            trades = [t for t in trades if t.opened >= opened]
            if not trades:
                continue
        if R.dll is not None:
            limit_before, limit = limit, bal - R.dll
        followed = end_day
        if real and entries is not None:  # a position limit broken on a day nothing was closed, before this one
            x = entries.decide(bal, through=date.fromordinal(int(min(ordinal - 1, last))))
            if x is not None:
                status, rule, end_day, still_open, when = "failed", "position_limit", x.opened, entries.open, (x.entry, _AT_ENTRY)
                break
        if ordinal > last:
            status, rule, end_day = "failed", "max_calendar_days", date.fromordinal(last)
            still_open = left_on(i, end_day)
            break
        end_day = day
        day_start, day_real, halted, stopper, traded, taken0 = bal, 0.0, False, None, False, taken
        if which is not None:
            which.append([])
        if overlap:
            entries.next_day(trades)
        for t in trades:
            if entries is not None:
                if (x := entries.decide(bal, before=t.exit)) is not None:
                    status, rule, still_open, when = "failed", "position_limit", entries.open, (x.entry, _AT_ENTRY)
                    break
                if id(t) in entries.left_out:
                    continue
            elif halted or (stop_day is not None and t.opened == stop_day):
                skipped += 1
                continue
            elif R.pos is not None and t.contracts > R.pos + EPS:
                if R.pos_fail:
                    status, rule, when = "failed", "position_limit", (t.entry, _AT_ENTRY)
                    break
                rejected += 1
                if acts is not None:
                    acts.append((t.opened, (t.entry, _AT_ENTRY), "position_limit", "refused_a_trade"))
                continue
            unknown += t.level == "exit_only"
            spanned += t.spans
            taken += 1
            if which is not None:
                which[-1].append(t.n)
            if not traded:
                traded, days_traded = True, days_traded + 1
            base, realised, closed_by_limit, k = bal, t.pnl, False, 0
            if halted:  # it was open when the day was stopped, so it was closed then, at a value nobody recorded: its worst, or its best
                realised, closed_by_limit = (t.lo if worst else t.hi), True
            its_end = len(t.bars) - 1 if t.inside and not worst and not whole else -1
            inside += t.inside
            for k, (lo, hi, close) in enumerate(() if halted else (t.bars or ((t.lo, t.hi, t.pnl),))):
                if k == its_end:  # optimistic: it was closed before the bar went anywhere else
                    lo = hi = close = t.pnl
                e_lo, e_hi = base + lo, base + hi
                if worst and kind == 3 and e_hi > peak:  # conservative: the high came first and raised the threshold
                    peak = e_hi
                    floor, ends_by = R.ends_at(peak)
                if e_lo <= floor + EPS or e_lo <= limit + EPS:
                    if floor >= limit:  # the threshold is the higher level: it was reached first
                        status, rule, bal = "failed", ends_by, floor
                    elif R.dll_fail:
                        status, rule, bal = "failed", "daily_loss_limit", limit
                    else:  # the day is stopped and the trade closed: at the worst value of the bar, or exactly at the limit
                        realised, closed_by_limit, halted, stops = (lo if worst else limit - base), True, True, stops + 1
                        if worst and e_lo <= floor + EPS:
                            status, rule, bal = "failed", ends_by, e_lo
                    break
                closest = min(closest, e_lo - floor)
                if not worst:
                    if kind == 3 and e_hi > peak:  # optimistic: the high came after the low
                        peak = e_hi
                        floor, ends_by = R.ends_at(peak)
                    if base + close <= floor + EPS:  # the bar ended at or under the threshold its own high set
                        status, rule, bal = "failed", ends_by, base + close
                        break
            if status:
                when = (t.exit, k)
                if log is not None:
                    log.append({"day": day.isoformat(), "event": "failed", "rule": rule, "equity": round(bal, 2), "threshold": round(floor, 2),
                                "trade_entered": datetime.fromtimestamp(t.entry, timezone.utc).isoformat(), "trade_result_had_it_run_on": round(t.pnl, 2)})
                break
            bal = base + realised
            if closed_by_limit:
                if log is not None:
                    log.append({"day": day.isoformat(), "event": "daily_loss_limit_stopped_the_day", "closed_at": round(realised, 2), "trade_result_had_it_run_on": round(t.pnl, 2)})
                if bal <= floor + EPS:  # a trade the stop closed at its worst
                    status, rule = "failed", ends_by
            elif bal <= floor + EPS or bal <= limit + EPS:  # the exit itself (its costs, or a path that was not given)
                if floor >= limit:
                    status, rule = "failed", ends_by
                elif R.dll_fail:
                    status, rule = "failed", "daily_loss_limit"
                else:
                    halted, stops = True, stops + 1
                    if bal <= floor + EPS:  # the day's limit came first, but the closed balance is at the threshold all the same
                        status, rule = "failed", ends_by
            when = (t.exit, k if closed_by_limit else _AT_EXIT)
            if status:
                if log is not None:
                    log.append({"day": day.isoformat(), "event": "failed", "rule": rule, "equity": round(bal, 2), "threshold": round(floor, 2)})
                break
            if halted and stopper is None:  # this is the trade whose loss stopped the day
                stopper = t
                if real:
                    stop_day = day
                if acts is not None:
                    acts.append((day, when, "daily_loss_limit", "stopped_the_day"))
                if entries is not None:
                    entries.stop = (day, t.exit)
            if kind:
                closest = min(closest, bal - floor)
                if kind == 3 and bal > peak:
                    peak = bal
                    floor, ends_by = R.ends_at(peak)
            day_real += realised
            if target is not None and bal - start >= target - EPS:
                if acts is not None:
                    acts.append((day, (t.exit, _AT_EXIT), "profit_target", "was_reached"))
                if days_traded >= R.min_days and (R.cons is None or max(best_day, day_real) <= R.cons * (bal - start) + EPS):
                    status = "passed"
                    break
                blocked += 1
                if acts is not None:  # after the reaching of the target, which an account with a farther one has not done
                    acts.append((day, (t.exit, _AT_EXIT, 1), "min_trading_days" if days_traded < R.min_days else "consistency", "held_back_the_target"))
        if status is None and real and entries is not None and (x := entries.decide(bal, through=day)) is not None:
            status, rule, still_open, when = "failed", "position_limit", entries.open, (x.entry, _AT_ENTRY)  # entered after the day's last close
        if traded:
            best_day = max(best_day, day_real)
            since_payout += 1
        last_result = bal - day_start
        if daily is not None:
            daily.append({"day": day.isoformat(), "trades_taken": taken - taken0, "day_result": round(bal - day_start, 2),
                          "closing_balance": round(bal, 2), "threshold": None if not kind else round(floor, 2), "stopped_by_daily_limit": halted})
        if status:
            break
        when = _AT_DAYS_END
        if kind == 2 and bal > peak:  # the end-of-day threshold moves only here, on the closing balance
            peak = bal
            floor, ends_by = R.ends_at(peak)
        p = R.payout
        if p is not None and traded and since_payout >= p.min_trading_days_between and bal - start - p.buffer >= max(p.threshold, EPS):
            amount = bal - start - p.buffer
            bal -= amount
            since_payout = 0
            payouts.append({"day": day.isoformat(), "withdrawn": round(amount, 2), "to_trader": round(amount * p.profit_split_percent / 100.0, 2)})
            if acts is not None:
                acts.append((day, _AT_PAYOUT, "payout", "took_money_out"))
            if kind:
                closest = min(closest, bal - floor)
                if bal <= floor + EPS:  # the withdrawal does not lower the threshold, so it can leave the balance on or under it
                    status, rule, still_open, own_payout = "failed", ends_by, left_on(i + 1, day), True
                    if log is not None:
                        log.append({"day": day.isoformat(), "event": "failed", "rule": rule, "equity": round(bal, 2), "threshold": round(floor, 2),
                                    "cause": "the payout left the balance at or under the drawdown threshold (a payout does not lower it; a larger `buffer` keeps the balance above it)"})
                    break
        if R.max_days is not None and days_traded >= R.max_days:
            status, rule, still_open = "failed", "max_trading_days", left_on(i + 1, day)
            break
    if status is None and last <= max(days[len(days) - 1][0], data_end or date.min).toordinal():  # its last day is in the data, traded or not
        status, rule, end_day = "failed", "max_calendar_days", date.fromordinal(last)
    if acts is not None and status == "failed":
        acts.append((end_day, when, rule, "ended_the_account"))
    # an account ended while a trade was open, and not by it, may have been ended or stopped before that by the trade's open loss (measured,
    # under an intraday trailing drawdown, from the highest equity the same trade can have made)
    if any(o.opened <= followed for o in still_open):  # it was open on that day too, whose limit counts from that day's first balance
        limit = max(limit, limit_before)
    top = R.ends_at(max(peak, bal + sum(o.hi for o in still_open)))[0] if kind == 3 else floor
    unseen = bool(still_open) and bal + sum(o.lo for o in still_open) <= max(top, limit) + EPS
    if entries is not None:
        skipped, rejected = entries.skipped, entries.rejected
    until = max(end_day, data_end) if status is None and data_end else end_day  # an account still open lives to the end of the data, traded or not
    out = {"status": status or "unresolved", "rule": rule, "day": end_day.isoformat(), "trading_days": days_traded, "calendar_days": until.toordinal() - ord0 + 1,
           "trades_taken": taken, "balance": round(bal, 2), "threshold": round(floor, 2) if kind else None,
           "closest_to_threshold": round(closest, 2) if kind and closest < math.inf else None,
           "daily_limit_stops": stops, "trades_not_taken_after_a_stop": skipped, "trades_over_position_limit": rejected,
           "target_reached_but_not_counted": blocked,
           # users r1 #12: was it one big day or a slow bleed? Only for the rules a day's trading ends (not the day or calendar limits)
           "failing_day_result": round(last_result, 2) if status == "failed" and rule in ("drawdown", "no_money", "daily_loss_limit") else None,
           "_unknown": unknown, "_together": entries.together if entries is not None else 0, "_to_zero": entries is not None and entries.to_zero,
           "_spanned": spanned, "_unseen": unseen, "_inside": inside}
    if R.payout is not None:
        out["payouts"], out["ended_by_its_own_payout"] = payouts, own_payout
        out["paid_to_trader"] = round(sum(x["to_trader"] for x in payouts), 2)
    return out


def _fees(r: Rules, o: dict) -> dict:
    """What this account cost outside its balance. Nothing here is a forecast: it is the fees of this one run."""
    f = r.fees
    ev = 0.0
    if f.evaluation is not None:
        ev = f.evaluation.amount * (1 if f.evaluation.billing == "one_time" else 1 + (o["calendar_days"] - 1) // 30)
    out = {"evaluation": round(ev, 2), "activation": round(f.activation, 2) if o["status"] == "passed" else 0.0}
    out["total_paid"] = round(out["evaluation"] + out["activation"], 2)
    if o["status"] == "failed" and f.reset:
        out["to_start_again"] = round(f.reset, 2)
    return out


def _public(o: dict | None) -> dict | None:
    return None if o is None else {k: v for k, v in o.items() if not k.startswith("_")}


def _outside(R: _R, *runs: dict) -> list[tuple[str, str]]:
    """What no run settles, however each trade went inside: trades open at the same time, and trades held past the end of a day."""
    why = []
    if n := max(o["_together"] for o in runs):
        why.append(("together", f"{n} of the trades taken were open at the same time as another: each joins the balance when it closes, "
                                "but their unrealised results were never added together, so neither run tests their combined open result."))
    if (R.dll is not None or R.kind == 2) and (n := max(o["_spanned"] for o in runs)):
        # the path inside each day is not recorded per day: where the unrealised loss fell (before or after the day ended) is not
        # known, so the entry day's daily limit, and the balance the trade started from, are not settled by either run
        why.append(("held", f"{n} of the trades taken were entered on an earlier trading day than the one they count toward "
                            "(held overnight, or longer than 24 hours): both runs put the whole trade on its exit day, so the daily loss limit of the day it was "
                            "entered never saw its unrealised result, and an end-of-day trailing threshold that moved when that day ended was applied to its "
                            "whole path. Where its unrealised result stood when the day ended is not recorded, so the two runs do not bound this."))
    return why


_ORDER = "The order of the best and worst unrealised values inside a bar (or, with mae/mfe only, inside a trade) is not known, and the two orders end differently."


def judge(days: Any, i0: int, R: _R, overlap: bool = False) -> tuple[dict | None, dict, list[tuple[str, str]]]:
    """Both runs of one account (see `_run`), and why they do not settle it: (code of WHY, sentence) pairs, none when they do. The
    conservative run is None when it cannot be given at all: trades whose path is unknown were taken under rules that look at the path."""
    opt = _run(days, i0, R, worst=False, overlap=overlap)
    unseen = ("held", "A trade was still open when the account ended, and how far it was down before then is not recorded: its open loss may have ended the account earlier.")
    if not R.path_rules:  # only $0 is looked at inside a trade, and it does not depend on the order of the extremes: one run is the answer
        why = [("together", "Trades were open at the same time, and their worst open losses added together could have taken the account to $0.")] if opt["_to_zero"] else []
        return opt, opt, why + ([unseen] if opt["_unseen"] else [])
    if opt["_unknown"]:
        # certain on the closed balance alone, since the unknown path could only have ended it earlier; but not when a daily
        # limit stops the day, because a stop the path would have caused could have closed a losing trade early and spared
        # the account the trades after it; and not when another trade was open beside the one that closed, or when a trade counts
        # wholly on its last day: the open profit of the other can have held the account up, and the loss can have fallen on two days
        beside = _outside(R, opt)
        if opt["status"] == "failed" and not beside and not (R.dll is not None and not R.dll_fail):
            return opt, opt, []
        return None, opt, [("no_path", f"{opt['_unknown']} of the trades taken have no marks and no mae/mfe: the drawdown and the daily loss limit look at unrealised equity, "
                                       "which is not known inside them. The optimistic run counts each as if it never went beyond its own result."), *beside]
    con = _run(days, i0, R, worst=True, overlap=overlap)
    why = _outside(R, con, opt)
    if (con["_unseen"] or opt["_unseen"]) and "held" not in [c for c, _ in why]:
        why.append(unseen)
    if R.dll is not None and not R.dll_fail and opt["_inside"] and ending(con) == ending(opt):
        # A limit that stops the day can spare the account what came after it: a trade that first fell to the limit, and only would have reached its target later in the same
        # minute, ends the day, and the loss of the next trade never comes. So this order has to end the same way too (V14, fifth reading: such an account was called failed)
        third = _run(days, i0, R, worst=False, overlap=overlap, whole=True)
        if ending(third) != ending(con):
            return con, third, [*why, ("order", _ORDER)]
    if ending(con) != ending(opt):
        if R.dll is not None and not R.dll_fail and max(con["daily_limit_stops"], opt["daily_limit_stops"]):
            # users r1 #5: the page said "the order of prices" when what differs is where the daily limit's forced close was filled; with a
            # large size the best fill (at the limit) and the worst (the bar's worst value) can be very far apart
            why.append(("forced_close", "The daily loss limit closed a trade, and where that forced close was filled is not known: anywhere from the limit itself (the kinder "
                                        "reading) to the worst value of its bar (the stricter one). The two fills end differently."))
        else:
            why.append(("order", _ORDER))
    return con, opt, why


def ending(o: dict) -> tuple:
    """How a run ended: two runs end the same way when the outcome, the rule and the day agree."""
    return o["status"], o["rule"], o["day"]


def simulate(rules: Any, trades: Any, start_day: str | None = None, size: float = 1.0, data_end: Any = None, which: list | None = None) -> dict:
    """One account over a trade path, opened on `start_day` (the first day a trade was entered when omitted; else the first such
    day on or after it). Returns what was decided, the conservative and the optimistic run, a day-by-day record and the events.
    `which` is filled with the trades the account took: for every row of the day-by-day record, their places in `trades`."""
    r = parse_rules(rules)
    path = trades if isinstance(trades, Path) else compile_path(trades, size, r.fees.commission_per_contract, data_end)
    if not path.days:
        return {"status": "no_trades", "decided": True, "reading": reading_of(r), "note": "There are no trades, so nothing was simulated."}
    n = 0
    if start_day is not None:
        d0 = date.fromisoformat(str(start_day))
        n = next((i for i, (d, _, _) in enumerate(path.starts) if d >= d0), None)
        if n is None:
            raise PathError([{"path": "start_day", "message": f"no trade was entered on or after {d0.isoformat()} (the last was entered on {path.starts[-1][0].isoformat()})"}])
    R = _R(r)
    con, opt, why = judge(path, n, R)
    log: list = []
    daily: list = []
    # the day-by-day record is the conservative run's when there is one; when the trades have no path the conservative run is
    # not given (judge returns the optimistic run in its place), and its record must not be shown under that name
    has_con = con is not None and con is not opt and R.path_rules
    shown = _run(path, n, R, worst=has_con, log=log, daily=daily, which=which)
    decided = not why
    out = {"reading": reading_of(r), "start_day": path.starts[n][0].isoformat(), "level_of_detail": path.level(), "trades_by_level": {k: v for k, v in path.levels.items() if v},
           "decided": decided, "status": opt["status"] if decided else "not_decided"}
    if decided:
        main = con if con is not None else opt  # the same ending in both; where a forced close was filled differs, so the balance may
        out.update({k: v for k, v in _public(main).items() if k != "status"})
        if opt["balance"] != main["balance"] and main["daily_limit_stops"]:
            out["balance_if_forced_closes_filled_at_the_limit"] = opt["balance"]
        out["fees"] = _fees(r, main)
        if opt["status"] == "unresolved":
            out["note"] = "The trades ended before the account passed or failed: this run is unresolved, neither a pass nor a failure."
        if opt["_unknown"] and R.path_rules:
            out["note"] = "Failed on the closed balance alone. The trades' paths are not known, so the failure may have come earlier than this day, never later."
    else:
        out["why_not_decided"], out["why_codes"] = [w for _, w in why], [c for c, _ in why]
        out["conservative"] = None if con is None else {**_public(con), "fees": _fees(r, con)}
        out["optimistic"] = {**_public(opt), "fees": _fees(r, opt)}
    out["daily"] = daily
    out["events"] = log
    out["daily_is_of"] = "the conservative run" if has_con else "the optimistic run (the only one that can be given)" if R.path_rules else "the run"
    notes = []
    if path.spanning_days:
        notes.append(f"{path.spanning_days} trades span trading days (entered on an earlier trading day than their trade_date, or held longer than 24 hours): "
                     "each is counted wholly on its trade_date, so the daily rules see its whole life on that one day."
                     + (" Under a daily loss limit or an end-of-day trailing drawdown an account that took one is not decided." if R.dll is not None or R.kind == 2 else ""))
    if path.levels["mae_mfe"]:
        notes.append("Trades with mae/mfe only: whether the best or the worst unrealised value came first is not known, so two orders are followed.")
    if opt["_unknown"] and not R.path_rules:
        notes.append(f"{opt['_unknown']} of the trades taken have no record of their ups and downs: whether an open loss ever took the account to $0 is not known.")
    out["notes"] = notes
    return out


def reading_of(r: Rules) -> str:
    from strata.account.rules import reading
    return reading(r)


def weekdays(n: int, first: date = date(2001, 1, 1)) -> list[date]:
    """`n` consecutive weekdays from a Monday, for simulated paths: five trading days span seven calendar days."""
    out, d = [], first
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out
