"""The third answer of a set: what the decisions would have done to an account with the owner's rules, followed by strata.account.simulate through every bar of every trade.

Days in a row are one account, opened on the first day offered, skipped or not: a day without a trade is a day of its life, and calendar limits count it. Days in random
order lie weeks apart and are nobody's account, so for them each day is only held against the limits that look at one day.
"""
from __future__ import annotations

import math
from datetime import date, timedelta, timezone
from typing import Any

from strata.account.rules import Rules, RulesError, parse_rules
from strata.account.simulate import compile_path, simulate
from strata.practice import sets
from strata.practice.sets import Refusal
from strata.practice.settings import moments, number
from strata.practice.words import capital, day, few, many, money

MOST_SIZE = 1000
ENDED = {"drawdown": "its drawdown limit was reached", "no_money": "no money was left in it", "daily_loss_limit": "the daily loss limit was broken",
         "position_limit": "a trade was larger than the position limit", "max_trading_days": "its trading days were used up", "max_calendar_days": "its time had run out"}
OPEN = {"order": "Whether the best or the worst price inside a bar came first is not known, and the two orders end differently.",
        "forced_close": "The daily loss limit closed a trade inside a bar, and at which price is not known: the best and the worst one end differently."}


def answer(id_: str, body: Any) -> dict:
    sets.only(body, ("rules", "size"), "an account question")
    problems: list[dict] = []
    size = 1 if body.get("size") is None else body["size"]
    if not number(size) or not 0 < size <= MOST_SIZE:
        problems.append({"field": "size", "path": "size", "message": f"Write a number above 0 and up to {MOST_SIZE:,}. It multiplies the contracts of every trade."})
    try:
        rules = parse_rules(body.get("rules"))
    except RulesError as e:
        problems += [{"field": p["path"], **p} for p in e.problems]
    if problems:
        raise Refusal(422, "bad_rules", "These account rules cannot be used yet. Each field that needs a change says why.", problems=problems)
    k = sets.get(id_)
    if not k.decisions:
        raise Refusal(409, "nothing_yet", "There is nothing to review before the first decision.")
    return (_in_a_row if k.meta["order"] == "in_a_row" else _apart)(k, rules, float(size))


def _trades(k: sets.Kept, other_order: bool = False) -> list[dict]:
    """The traded rounds in date order, as the account simulator reads trades: net of their costs, with a mark for every bar. `other_order`: where stop and target
    lie in one bar, the target came first."""
    out = []
    for r in sets.facts(k):
        if r["status"] == "no_result" or r["choice"] == "skip":
            continue
        side = sets.full_outcome(k, r["n"])[r["choice"]]
        side = side["other_order"] or side if other_order else side
        at, _ = moments(k.meta["settings"], date.fromisoformat(r["date"]))
        out.append({"entry_time": side["entry"]["time"], "exit_time": side["exit"]["time"], "trade_date": r["date"], "entry_trade_date": r["date"], "pnl": side["net"],
                    "costs": round(side["commission"] + side["slippage"], 2), "contracts": k.meta["settings"]["contracts"], "exit_inside": side["exit"]["reason"] in ("stop", "target"),
                    "marks": [{"time": (at + timedelta(minutes=m)).astimezone(timezone.utc).isoformat(), "low": lo, "high": hi, "close": c} for m, lo, hi, c in side["marks"]]})
    return sorted(out, key=lambda t: t["trade_date"])


def _notes(k: sets.Kept, rules: Rules) -> list[str]:
    none, out = sum(r["status"] == "no_result" for r in sets.facts(k)), []
    if none:
        out.append(f"{capital(few(none))} {'day has' if none == 1 else 'days have'} no result and count{'s' if none == 1 else ''} as {'a day' if none == 1 else 'days'} without a trade.")
    if rules.fees.commission_per_contract:
        out.append(f"These rules take another {money(rules.fees.commission_per_contract)} a contract off every trade, on top of the commission already in your results.")
    return out


# ----------------------------------------------------------------------------- days in a row: one account
def _follow(rules: Rules, trades: list[dict], size: float, first: date, last: date) -> dict:
    """The account from the first day offered to the last one decided. The simulator opens an account on its first trade, so the calendar days before that are taken off its limit."""
    start, most = {"decided": True, "rule": None, "balance": rules.starting_balance, "daily": []}, rules.max_calendar_days
    ends = first + timedelta(days=most - 1) if most else date.max
    if not trades or date.fromisoformat(trades[0]["trade_date"]) > ends:
        return {**start, "status": "failed", "rule": "max_calendar_days", "day": str(ends)} if ends <= last else {**start, "status": "unresolved"}
    if most:
        rules = rules.model_copy(update={"max_calendar_days": most - (date.fromisoformat(trades[0]["trade_date"]) - first).days})
    return simulate(rules, trades, size=size, data_end=str(last))


def _in_a_row(k: sets.Kept, rules: Rules, size: float) -> dict:
    decided = [k.dates[n - 1] for n in sorted(k.decisions)]
    first, last = k.dates[0], decided[-1]
    inside = [date.fromisoformat(d) for d, _ in k.meta["left_out"] if str(first) < d < str(last)]
    trades = _trades(k)
    got = _follow(rules, trades, size, first, last)
    outcome, notes = got["status"], _notes(k, rules)
    ended = date.fromisoformat(got["day"]) if outcome in ("passed", "failed") else None
    strict = got if got["decided"] else got["conservative"]  # the days are shown as the stricter reading saw them
    path = _path(rules, got["daily"], {p["day"]: p["withdrawn"] for p in strict.get("payouts") or []}, sorted({*decided, *inside}), ended)
    second, ways = None, None
    if outcome == "passed":
        lead = f"With these rules the account would have passed on {day(ended)}, at {money(got['balance'])}."
    elif outcome == "failed":
        lead = f"With these rules the account would have ended on {day(ended)}: {_why(got)}. It held {money(got['balance'])}."
    elif outcome == "unresolved":
        lead = f"After {'this day' if len(decided) == 1 else f'these {few(len(decided))} days'} the account would still be open, at {money(got['balance'])}."
        lead += " It has not reached its target and has broken no rule." if rules.profit_target else " It has broken no rule."
    else:
        ways = [{"outcome": w["status"], "rule": w["rule"], "day": w["day"] if w["status"] != "unresolved" else None, "balance": w["balance"],
                 "ended_by_its_own_payout": bool(w.get("ended_by_its_own_payout"))} for w in (got["conservative"], got["optimistic"])]
        same = ways[0]["outcome"] == ways[1]["outcome"] != "unresolved"  # it ends either way: only the day, or the rule, depends on the order
        lead = "Whether this account would have lived cannot be told from these prices." if not same else \
            f"With these rules the account would have {'passed' if ways[0]['outcome'] == 'passed' else 'ended'} either way, but on which day cannot be told from these prices."
        second = " ".join(OPEN[c] for c in got["why_codes"] if c in OPEN) + f" Read strictly it {_ending(ways[0])}; read kindly it {_ending(ways[1])}."
    late = sum(date.fromisoformat(t["trade_date"]) > ended for t in trades) if ended else 0
    if outcome in ("passed", "unresolved") and got.get("closest_to_threshold") is not None:
        second = f"It came within {money(got['closest_to_threshold'])} of the level that ends it."
    if late:
        second = f"{second + ' ' if second else ''}{capital(few(late))} later trade{' is' if late == 1 else 's are'} not in it."
    if strict.get("trades_over_position_limit"):
        notes.insert(0, f"{capital(many(strict['trades_over_position_limit'], 'trade'))} would not have been taken: more contracts than the position limit.")
    if strict.get("daily_limit_stops"):
        notes.insert(0, f"The daily loss limit closed your trade on {many(strict['daily_limit_stops'], 'day')}.")
    if any(r["status"] == "order_unknown" and r["choice"] != "skip" for r in sets.facts(k)):
        other = _follow(rules, _trades(k, other_order=True), size, first, last)
        told = "how it ends cannot be told" if other["status"] == "not_decided" else f"it {_ending({'outcome': other['status'], **other})}"
        notes.insert(0, f"On some days stop and target lie inside one bar, and the stop is counted. With the target first, {told}.")
    limits = " ".join([f"This is one account over one stretch of {many(len(decided), 'day')}. "
                       "Another stretch can end differently, so it does not say how often these rules can be kept.", *notes])
    return {"continuous": True, "complete": k.state == "finished", "outcome": outcome, "rule": got.get("rule"), "day": str(ended) if ended else None, "balance": got.get("balance"),
            "starting_balance": rules.starting_balance, "two_ways": ways, "path": path, "lead": lead, "second": second, "limits": limits,
            "trades_taken": strict.get("trades_taken", 0), "closest_to_threshold": strict.get("closest_to_threshold"), "daily_limit_stops": strict.get("daily_limit_stops", 0),
            "reading": got.get("reading"), "size": size}


def _why(w: dict) -> str:
    """What ended the account. A payout can: it takes money out and does not lower the level that ends the account."""
    return "its own payout left the balance at or under its drawdown limit, which a payout does not lower" if w.get("ended_by_its_own_payout") else ENDED[w["rule"]]


def _ending(w: dict) -> str:
    if w["outcome"] == "unresolved":
        return f"would still be open, at {money(w['balance'])}"
    on = day(date.fromisoformat(w["day"]))
    return f"would have passed on {on}, at {money(w['balance'])}" if w["outcome"] == "passed" else f"would have ended on {on}, because {_why(w)}"


def _path(rules: Rules, daily: list[dict], paid: dict[str, float], days: list[date], ended: date | None) -> list[dict]:
    """The balance at the end of each day, and the level that would have ended the account on that day (None without a drawdown rule). A day without a trade changes neither."""
    d, by, out = rules.drawdown, {x["day"]: x for x in daily}, []
    cap = rules.starting_balance + d.stops_rising_at if d and d.stops_rising_at is not None else math.inf

    def level(high: float) -> float | None:
        return round(max(0.0, min(high - d.amount, cap)), 2) if d else None
    balance = high = rules.starting_balance
    threshold = level(high)
    for x in days:
        if ended and x > ended:
            break
        row = by.get(str(x))
        if row:
            balance, threshold = row["closing_balance"], row["threshold"]
        out.append({"date": str(x), "balance": round(balance - paid.get(str(x), 0.0), 2), "threshold": threshold, "traded": bool(row and row["trades_taken"])})
        if row and d and d.kind == "trailing_end_of_day":  # it moves when the day is over, and a payout does not lower it
            high = max(high, balance)
            threshold = level(high)
        balance = out[-1]["balance"]
    return out


# ----------------------------------------------------------------------------- days weeks apart: each alone
def _apart(k: sets.Kept, rules: Rules, size: float) -> dict:
    trades = _trades(k)
    limit, room = rules.daily_loss_limit.amount if rules.daily_loss_limit else None, rules.drawdown.amount if rules.drawdown else None
    alone = rules.model_copy(update={"profit_target": None, "consistency": None, "daily_loss_limit": None, "position_limit": None, "min_trading_days": 0, "max_trading_days": None,
                                     "max_calendar_days": None, "payout": None})  # a new account each day with the drawdown and nothing else

    def used_up(t: dict) -> tuple[bool | None, bool]:
        """Whether this trade alone uses the drawdown up, and whether that cannot be told because the two orders inside a bar end differently."""
        if room is None:
            return None, False
        got = simulate(alone, [t], size=size)
        ends = {w["status"] == "failed" for w in ((got,) if got["decided"] else (got["conservative"], got["optimistic"]))}
        return (ends.pop(), False) if len(ends) == 1 else (None, True)
    days, number = [], {str(k.dates[n - 1]): n for n in k.decisions}
    for t in trades:
        x, (gone, unclear) = compile_path([t], size, rules.fees.commission_per_contract).entries[0], used_up(t)
        days.append({"n": number[t["trade_date"]], "date": t["trade_date"], "net": round(x.pnl, 2), "worst_open": round(x.lo, 2),
                     "would_break_daily_limit": None if limit is None else x.lo <= -limit + 1e-9, "would_use_up_drawdown": gone, "drawdown_cannot_be_told": unclear})
    n = len(days)

    def where(times: int) -> str:
        return "the day" if n == 1 else f"any of the {few(n)} days" if not times else f"all {few(n)} days" if times == n else f"{few(times)} of the {few(n)} days"

    def on(field: str, what: str, did: str) -> str:
        times, unclear = sum(bool(x[field]) for x in days), sum(x["drawdown_cannot_be_told"] for x in days) if field == "would_use_up_drawdown" else 0
        if unclear and not times:
            return f"On {where(unclear)} you traded it cannot be told whether {what[0].lower() + what[1:]} would have {did}. {OPEN['order']}"
        return f"{what} would {'' if times else 'not '}have {did} on {where(times)} you traded" + (f"; on {few(unclear)} more it cannot be told. {OPEN['order']}" if unclear else ".")
    said = [] if limit is None else [on("would_break_daily_limit", "The open loss", f"reached the daily loss limit of {money(limit)}")]
    said += [] if room is None else [on("would_use_up_drawdown", "One trade alone", f"used up the drawdown of {money(room)}")]
    second = "You have not traded on any of them." if not n else " ".join(said) or "These rules hold no limit that looks at one day."
    notes, unknown = _notes(k, rules), sum(r["status"] == "order_unknown" and r["choice"] != "skip" for r in sets.facts(k))
    if unknown:
        notes.insert(0, f"On {many(unknown, 'day')} stop and target lie inside one bar, and which came first is not known. The stop is counted.")
    if n and rules.position_limit and k.meta["settings"]["contracts"] * size > rules.position_limit.contracts:
        notes.insert(0, f"{'This trade has' if n == 1 else 'These trades have'} more contracts than the position limit allows.")
    return {"continuous": False, "complete": k.state == "finished", "days": days, "starting_balance": rules.starting_balance, "daily_loss_limit": limit, "drawdown": room, "size": size,
            "lead": f"{'This day stands' if len(k.decisions) == 1 else f'These {few(len(k.decisions))} days stand'} alone: "
                    "days in random order are often weeks apart, so together they are not the life of an account.",
            "second": second, "limits": " ".join(["To see an account live through your decisions, practise days in a row.", *notes])}
