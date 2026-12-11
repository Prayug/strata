"""One account followed over a trade path, in the order things happen.

THE TRADE PATH (plain dicts, see docs/ACCOUNT.md): each trade has `entry_time`, `exit_time` (ISO-8601, UTC), `trade_date`
(the trading day it counts toward), `pnl` (net dollars, realised at the exit), `costs`, `contracts`, and as much of its life
as is known: `marks` (one per bar while it was open: the worst, the best and the last unrealised dollars of the bar), or only
`mae`/`mfe` (the worst and best unrealised dollars of the whole trade), or nothing (the exit alone).

THE EVENT ORDER
  1. Days in date order; inside a day, trades in the order they were entered; inside a trade, its marks in time order, then
     its exit. A trade belongs wholly to its `trade_date`. A trade whose `entry_trade_date` (optional; the trading day of
     its entry under the account's own definition of a day) is an earlier day, or that was held more than 24 hours, spans
     days: its unrealised path is not split between the days, so the daily loss limit of the day it was entered never sees
     the part of that path before the day ended, and an end-of-day trailing threshold that moved when that day ended is
     applied to the whole path. Under a daily loss limit or an end-of-day trailing drawdown an account that took such a
     trade is therefore reported as not decided. (A static or intraday trailing threshold does not depend on the day, and
     trades open together are reported apart, below.)
  2. Before a trade is taken: no trade is taken on a day the daily loss limit has stopped, and a trade that would put more
     contracts on than the position limit allows is not taken (or ends the account, as the rule says).
  3. While a trade is open, at every mark: equity = closed balance + unrealised. An INTRADAY trailing threshold follows the
     highest equity, unrealised profit included, the moment it is made. The drawdown threshold and the daily loss limit
     (the day's closed result plus the unrealised result) are both looked at on that equity. A breach ends the account, or
     stops the day, AT THAT MOMENT: what the trade did afterwards does not count. When one fall crosses both levels, the
     higher level was reached first and is the one that acts.
  4. At the exit: the trade's result joins the closed balance; the threshold and the daily limit are looked at again on it
     (a closed balance at or under the threshold ends the account even when the daily limit, the higher level, stopped the
     day first); then the profit target, on the closed balance only, and it counts only when the minimum trading days and the
     consistency rule hold at that moment. An account that passes stops trading.
  5. At the end of the day: an END-OF-DAY trailing threshold moves to the day's closing balance minus the amount when that
     is a new high (it never moves during the day); payouts are made (a withdrawal does not lower the threshold, so one that
     leaves the balance at or under it ends the account); the maximum trading days are looked at.

WHAT IS NOT KNOWN IS NOT GUESSED. Inside one bar the order of its low and its high is unknown, and with `mae`/`mfe` only
the same is true of the whole trade. Every account is therefore followed twice:
  conservative  the favourable extreme first (it raises an intraday trailing threshold), then the adverse extreme; a forced
                close by the daily loss limit is filled at the worst unrealised value of the bar
  optimistic    the adverse extreme first, then the favourable one, then the bar's last value against the threshold its
                own high set; a forced close by the daily loss limit is filled exactly at the limit
and the result is `decided` only when both end the same way on the same day. Without a daily loss limit that stops the day
the two are true bounds (the threshold of any real order lies between theirs at every moment). With one, the fill of the
forced close is itself unknown and the two runs may go on to take different trades: they are then two scenarios, the worst
fill and the best fill, and still only their agreement is reported as decided.
A trade with neither marks nor `mae`/`mfe` has an unknown path: with a drawdown or a daily loss limit in force only a
failure on the closed balance is certain (the path could only have made it earlier), and not even that when a daily loss
limit stops the day (an earlier stop could have spared the account later trades); anything else is not decided.
Trades open at the same time are followed one after another (their unrealised results are not added together), so an
account that took such trades under a drawdown or a daily loss limit is reported as not decided.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

from strata.account.rules import Rules, parse_rules

LEVELS = ("marks", "mae_mfe", "exit_only")
RANK = {"failed": 0, "unresolved": 1, "passed": 2}  # for comparing two outcomes of one start: a failure is the worst
EPS = 1e-9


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


@dataclass(frozen=True)
class Path:
    days: list          # [(date, ordinal, (Trade, ...)), ...] in date order
    trades: int
    levels: dict        # how many trades came at each level of detail
    overlapping: int    # trades entered before an earlier trade was closed
    longer_than_a_day: int  # trades held more than 24 hours (counted wholly on their trade_date)
    spanning_days: int = 0  # trades entered on an earlier trading day than their trade_date, or held more than 24 hours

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


def compile_path(trades: Any, size: float = 1.0, commission_per_contract: float = 0.0) -> Path:
    """Read and order a trade path. `size` multiplies every trade (its contracts, result, costs and unrealised values: the
    assumption is that a result scales with the number of contracts, with no effect on the fills). `commission_per_contract`
    is a round-turn cost the trades do not already include: it is taken off the result and off every unrealised value."""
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
            spans = (entry_day is not None and entry_day < day) or exit_ - entry > 86400
            out.append(Trade(day, entry, exit_, pnl, contracts, min(lo, pnl, 0.0), max(hi, pnl, 0.0), bars, level, spans))
        except (ValueError, TypeError, AttributeError) as e:
            if len(problems) < 20:
                problems.append({"path": f"trades[{n}]", "message": str(e)})
    if problems:
        raise PathError(problems)
    out.sort(key=lambda x: (x.day, x.entry, x.exit))
    days: list = []
    overlapping = long = spanning = 0
    last_exit = -math.inf
    for t in out:
        if not days or days[-1][0] != t.day:
            days.append((t.day, t.day.toordinal(), []))
        days[-1][2].append(t)
        overlapping += t.entry < last_exit - 1e-6
        long += t.exit - t.entry > 86400
        spanning += t.spans
        last_exit = max(last_exit, t.exit)
    return Path([(d, o, tuple(ts)) for d, o, ts in days], len(out), levels, overlapping, long, spanning)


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


def _run(days: list, i0: int, R: _R, worst: bool, log: list | None = None, daily: list | None = None, overlap: int = 2) -> dict:
    """Follow one account from days[i0] to its end. `worst` picks the conservative order inside a bar (see the module's text).
    `overlap`: 2 = trades may be open together, across days too (a real path); 1 = only inside one day (simulated days built
    from whole historical days); 0 = never (simulated days built from single trades): the simulations say which they use."""
    start = R.start
    bal = peak = start
    kind, dd, cap, target = R.kind, R.dd, R.cap, R.target
    floor = start - dd if kind else -math.inf
    best_day = 0.0
    days_traded = taken = stops = skipped = rejected = unknown = overlapped = blocked = since_payout = spanned = 0
    held: list = []          # (exit, contracts) of the trades taken, for the position limit
    last_exit = -math.inf
    closest = math.inf       # the smallest distance between equity and the threshold
    payouts: list = []
    status = rule = None
    end_day = days[i0][0]
    ord0 = days[i0][1]
    last_result = 0.0        # the trading result of the last day followed (before any payout that day): the failing day's, for a failure
    for i in range(i0, len(days)):
        day, ordinal, trades = days[i]
        if R.max_cal is not None and ordinal - ord0 >= R.max_cal:
            status, rule, end_day = "failed", "max_calendar_days", date.fromordinal(ord0 + R.max_cal - 1)
            break
        end_day = day
        day_start, day_real, halted, traded, taken0 = bal, 0.0, False, False, taken
        if overlap < 2:
            held, last_exit = [], -math.inf
        limit = day_start - R.dll if R.dll is not None else -math.inf
        for t in trades:
            if halted:
                skipped += 1
                continue
            if R.pos is not None:
                held = [h for h in held if h[0] > t.entry]  # trades closed by now no longer count (and the list stays short)
                on = t.contracts + (sum(c for _, c in held) if overlap else 0.0)
                if on > R.pos + EPS:
                    if R.pos_fail:
                        status, rule = "failed", "position_limit"
                        break
                    rejected += 1
                    continue
            overlapped += overlap > 0 and t.entry < last_exit - 1e-6
            unknown += t.level == "exit_only"
            spanned += t.spans
            taken += 1
            if not traded:
                traded, days_traded = True, days_traded + 1
            base, realised, closed_by_limit = bal, t.pnl, False
            for lo, hi, close in (t.bars if t.bars is not None else ((t.lo, t.hi, t.pnl),)):
                e_lo, e_hi = base + lo, base + hi
                if worst and kind == 3 and e_hi > peak:  # conservative: the high came first and raised the threshold
                    peak = e_hi
                    floor = min(peak - dd, cap)
                if e_lo <= floor + EPS or e_lo <= limit + EPS:
                    if floor >= limit:  # the threshold is the higher level: it was reached first
                        status, rule, bal = "failed", "drawdown", floor
                    elif R.dll_fail:
                        status, rule, bal = "failed", "daily_loss_limit", limit
                    else:  # the day is stopped and the trade closed: at the worst value of the bar, or exactly at the limit
                        realised, closed_by_limit, halted, stops = (lo if worst else limit - base), True, True, stops + 1
                        if worst and e_lo <= floor + EPS:
                            status, rule, bal = "failed", "drawdown", e_lo
                    break
                closest = min(closest, e_lo - floor)
                if not worst:
                    if kind == 3 and e_hi > peak:  # optimistic: the high came after the low
                        peak = e_hi
                        floor = min(peak - dd, cap)
                    if base + close <= floor + EPS:  # the bar ended at or under the threshold its own high set
                        status, rule, bal = "failed", "drawdown", base + close
                        break
            if status:
                if log is not None:
                    log.append({"day": day.isoformat(), "event": "failed", "rule": rule, "equity": round(bal, 2), "threshold": round(floor, 2),
                                "trade_entered": datetime.fromtimestamp(t.entry, timezone.utc).isoformat(), "trade_result_had_it_run_on": round(t.pnl, 2)})
                break
            bal = base + realised
            if closed_by_limit:
                if log is not None:
                    log.append({"day": day.isoformat(), "event": "daily_loss_limit_stopped_the_day", "closed_at": round(realised, 2), "trade_result_had_it_run_on": round(t.pnl, 2)})
            elif bal <= floor + EPS or bal <= limit + EPS:  # the exit itself (its costs, or a path that was not given)
                if floor >= limit:
                    status, rule = "failed", "drawdown"
                elif R.dll_fail:
                    status, rule = "failed", "daily_loss_limit"
                else:
                    halted, stops = True, stops + 1
                    if bal <= floor + EPS:  # the day's limit came first, but the closed balance is at the threshold all the same
                        status, rule = "failed", "drawdown"
                if status:
                    if log is not None:
                        log.append({"day": day.isoformat(), "event": "failed", "rule": rule, "equity": round(bal, 2), "threshold": round(floor, 2)})
                    break
            if kind:
                closest = min(closest, bal - floor)
                if kind == 3 and bal > peak:
                    peak = bal
                    floor = min(peak - dd, cap)
            day_real += realised
            held.append((t.exit, t.contracts))
            last_exit = max(last_exit, t.exit)
            if target is not None and bal - start >= target - EPS:
                if days_traded >= R.min_days and (R.cons is None or max(best_day, day_real) <= R.cons * (bal - start) + EPS):
                    status = "passed"
                    break
                blocked += 1
        if traded:
            best_day = max(best_day, day_real)
            since_payout += 1
        last_result = bal - day_start
        if daily is not None:
            daily.append({"day": day.isoformat(), "trades_taken": taken - taken0, "day_result": round(bal - day_start, 2),
                          "closing_balance": round(bal, 2), "threshold": None if not kind else round(floor, 2), "stopped_by_daily_limit": halted})
        if status:
            break
        if kind == 2 and bal > peak:  # the end-of-day threshold moves only here, on the closing balance
            peak = bal
            floor = min(peak - dd, cap)
        p = R.payout
        if p is not None and traded and since_payout >= p.min_trading_days_between and bal - start - p.buffer >= max(p.threshold, EPS):
            amount = bal - start - p.buffer
            bal -= amount
            since_payout = 0
            payouts.append({"day": day.isoformat(), "withdrawn": round(amount, 2), "to_trader": round(amount * p.profit_split_percent / 100.0, 2)})
            if kind:
                closest = min(closest, bal - floor)
                if bal <= floor + EPS:  # the withdrawal does not lower the threshold, so it can leave the balance on or under it
                    status, rule = "failed", "drawdown"
                    if log is not None:
                        log.append({"day": day.isoformat(), "event": "failed", "rule": rule, "equity": round(bal, 2), "threshold": round(floor, 2),
                                    "cause": "the payout left the balance at or under the drawdown threshold (a payout does not lower it; a larger `buffer` keeps the balance above it)"})
                    break
        if R.max_days is not None and days_traded >= R.max_days:
            status, rule = "failed", "max_trading_days"
            break
    out = {"status": status or "unresolved", "rule": rule, "day": end_day.isoformat(), "trading_days": days_traded, "calendar_days": end_day.toordinal() - ord0 + 1,
           "trades_taken": taken, "balance": round(bal, 2), "threshold": round(floor, 2) if kind else None,
           "closest_to_threshold": round(closest, 2) if kind and closest < math.inf else None,
           "daily_limit_stops": stops, "trades_not_taken_after_a_stop": skipped, "trades_over_position_limit": rejected,
           "target_reached_but_not_counted": blocked,
           # users r1 #12: was it one big day or a slow bleed? Only for the rules a day's trading ends (not the day or calendar limits)
           "failing_day_result": round(last_result, 2) if status == "failed" and rule in ("drawdown", "daily_loss_limit") else None, "_unknown": unknown, "_overlapped": overlapped, "_spanned": spanned}
    if R.payout is not None:
        out["payouts"] = payouts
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


def judge(days: list, i0: int, R: _R, overlap: int = 2) -> tuple[dict | None, dict, list[str]]:
    """Both runs of one account, and why they do not settle it (an empty list when they do). The conservative run is None
    when it cannot be given at all: trades whose path is unknown were taken under rules that look at the path."""
    opt = _run(days, i0, R, worst=False, overlap=overlap)
    if not R.path_rules:  # nothing looks inside a trade: one run is the answer
        return opt, opt, []
    why: list[str] = []
    if opt["_unknown"]:
        # certain on the closed balance alone, since the unknown path could only have ended it earlier; but not when a daily
        # limit stops the day, because a stop the path would have caused could have closed a losing trade early and spared
        # the account the trades after it
        if opt["status"] == "failed" and not (R.dll is not None and not R.dll_fail):
            return opt, opt, []
        return None, opt, [f"{opt['_unknown']} of the trades taken have no marks and no mae/mfe: the drawdown and the daily loss limit look at unrealised equity, "
                           "which is not known inside them. The optimistic run counts each as if it never went beyond its own result."]
    con = _run(days, i0, R, worst=True, overlap=overlap)
    if max(con["_overlapped"], opt["_overlapped"]):
        why.append(f"{max(con['_overlapped'], opt['_overlapped'])} of the trades taken were open at the same time as another: they were followed one after another, "
                   "so their unrealised results were never added together.")
    if (R.dll is not None or R.kind == 2) and max(con["_spanned"], opt["_spanned"]):
        # the path inside each day is not recorded per day: where the unrealised loss fell (before or after the day ended) is not
        # known, so the entry day's daily limit, and the balance the trade started from, are not settled by either run
        why.append(f"{max(con['_spanned'], opt['_spanned'])} of the trades taken were entered on an earlier trading day than the one they count toward "
                   "(held overnight, or longer than 24 hours): both runs put the whole trade on its exit day, so the daily loss limit of the day it was "
                   "entered never saw its unrealised result, and an end-of-day trailing threshold that moved when that day ended was applied to its "
                   "whole path. Where its unrealised result stood when the day ended is not recorded, so the two runs do not bound this.")
    if (con["status"], con["rule"], con["day"]) != (opt["status"], opt["rule"], opt["day"]):
        if R.dll is not None and not R.dll_fail and max(con["daily_limit_stops"], opt["daily_limit_stops"]):
            # users r1 #5: the page said "the order of prices" when what differs is where the daily limit's forced close was filled; with a
            # large size the best fill (at the limit) and the worst (the bar's worst value) can be very far apart
            why.append("The daily loss limit closed a trade, and where that forced close was filled is not known: anywhere from the limit itself (the kinder "
                       "reading) to the worst value of its bar (the stricter one). The two fills end differently.")
        else:
            why.append("The order of the best and worst unrealised values inside a bar (or, with mae/mfe only, inside a trade) is not known, and the two orders end differently.")
    return con, opt, why


def simulate(rules: Any, trades: Any, start_day: str | None = None, size: float = 1.0) -> dict:
    """One account over a trade path, from `start_day` (the first day of the path when omitted; else the first trading day
    on or after it). Returns what was decided, the conservative and the optimistic run, a day-by-day record and the events."""
    r = parse_rules(rules)
    path = trades if isinstance(trades, Path) else compile_path(trades, size, r.fees.commission_per_contract)
    if not path.days:
        return {"status": "no_trades", "decided": True, "reading": reading_of(r), "note": "The path has no trades: nothing was simulated."}
    i0 = 0
    if start_day is not None:
        d0 = date.fromisoformat(str(start_day))
        i0 = next((i for i, d in enumerate(path.days) if d[0] >= d0), None)
        if i0 is None:
            raise PathError([{"path": "start_day", "message": f"the path has no trade on or after {d0.isoformat()} (its last day is {path.days[-1][0].isoformat()})"}])
    R = _R(r)
    con, opt, why = judge(path.days, i0, R)
    log: list = []
    daily: list = []
    # the day-by-day record is the conservative run's when there is one; when the trades have no path the conservative run is
    # not given (judge returns the optimistic run in its place), and its record must not be shown under that name
    has_con = con is not None and con is not opt and R.path_rules
    shown = _run(path.days, i0, R, worst=has_con, log=log, daily=daily)
    decided = not why
    out = {"reading": reading_of(r), "start_day": path.days[i0][0].isoformat(), "level_of_detail": path.level(), "trades_by_level": {k: v for k, v in path.levels.items() if v},
           "decided": decided, "status": opt["status"] if decided else "not_decided"}
    if decided:
        main = con if con is not None else opt  # the same ending in both; where a forced close was filled differs, so the balance may
        out.update({k: v for k, v in _public(main).items() if k != "status"})
        if opt["balance"] != main["balance"]:
            out["balance_if_forced_closes_filled_at_the_limit"] = opt["balance"]
        out["fees"] = _fees(r, main)
        if opt["status"] == "unresolved":
            out["note"] = "The trades ended before the account passed or failed: this run is unresolved, neither a pass nor a failure."
        if opt["_unknown"] and R.path_rules:
            out["note"] = "Failed on the closed balance alone. The trades' paths are not known, so the failure may have come earlier than this day, never later."
    else:
        out["why_not_decided"] = why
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
