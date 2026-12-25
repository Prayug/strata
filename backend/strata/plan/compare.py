"""Several stored backtests set side by side, and one backtest recalculated at other costs without running it again.

Pure functions over stored records (the plain dicts of `<id>.json`): nothing here opens the market store, the database or a
file. Every figure comes from the records' own trades.

  recostable(record)   whether costs can be recalculated from the recorded prices: only when other costs cannot change which
                       trades happen or how they are managed
  recost(record, commission_per_contract, slippage_percent, slippage_dollars)   each trade again at those costs, filled the way
                       the engine fills (strata.engine.engine.fill_price with `slippage_percent_first`)
  per_session(...)     net profit by entry date
  paired(a, b, lag)    a paired t-test and an exact sign test over the sessions two strategies share; with positions open
                       across later shared sessions (`pair_lag`), a Hansen-Hodrick test and no sign test
  view(records, costs) the comparison page (CONTRACT C CompareView): every session each traded, and the sessions all traded
  plan_line(record)    what a strategy does, in a few plain words built from its plan's positions (their own labels) or legs
  common_limit(...)    which strategy limits the sessions all of them traded, and how many the others share without it
  as_compared(record)  a futures backtest under the names this module and the comparison page read; any other record as it is
"""
from __future__ import annotations

import functools
import json
import math
import re
import statistics
from bisect import bisect_right
from datetime import datetime, timedelta
from itertools import combinations
from zoneinfo import ZoneInfo

from strata.plan import stats
from strata.plan.insight import RANGE_FROM, SETTLED, confirmed, closed_on, day_words, drawdown_dollars, gap_luck, histogram, money, only_bought, pct, times_in_100, trade_slippage

GRID_SLIPPAGE = [0, 1, 2, 3, 5]
GRID_COMMISSION = [0, 0.35, 0.7, 1.0]
BUYING_POWER_SHARE = 25.0
# costs of a run other than the commission per contract and the slippage of the plan: when any is set, a recalculation from
# the recorded prices with the plan's two cost figures would leave it out
OTHER_COSTS = ("fee_per_contract", "commission_per_order", "exercise_fee", "trade_bar_slippage_pct", "multi_leg_extra_pct", "expiry_day_extra_pct",
               "auction_extra_pct", "stock_commission_per_share", "stock_slippage_bps")


def _num(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _trades(record: dict) -> list[dict]:
    return [t for t in record.get("_trades") or [] if isinstance(t, dict)]


def _is_future(record: dict) -> bool:
    return record.get("asset_class") == "future"


# an entry a futures plan asked for and could not have, by the engine's reason; the other reasons are limits the plan itself set
COULD_NOT = {"no_bar": "no bar near the time", "market_closed": "the market was closed at that time", "after_flat": "the flat time had come", "incomplete_window": "too few bars in the window",
             "segment_end": "the contract's bars end there", "distance_unavailable": "too few bars before it to work out the distance", "max_open_trades": "an earlier trade was still open"}


def _seconds(ts) -> float | None:
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def as_compared(record: dict) -> dict:
    """A futures backtest with each trade on the trade date it was entered on, its commission, the stretch it was tested on and the entries that
    could not be made under the names the comparison reads. Its record names them in another way: read as it is, all its trades fell on one session
    called None and their commission was left out (FU9)."""
    period = record.get("period") or {}
    if not _is_future(record) or period.get("tested"):
        return record
    trades = [{**t, "entry_date": t.get("entry_trade_date") or t.get("trade_date"), "exit_date": t.get("trade_date"), "exit_time": None, "entry_ts": _seconds(t.get("entry_time")),
               "exit_ts": _seconds(t.get("exit_time")), "commissions": t.get("commission")} for t in _trades(record)]
    entries, days, overnight = record.get("entries") or {}, record.get("skipped_dates"), ((record.get("plan") or {}).get("exits") or {}).get("overnight")
    skipped = []
    for why, n in (entries.get("skipped") or {}).items():
        if why not in COULD_NOT or (why == "max_open_trades" and not overnight):  # without a trade held overnight, the one still open was opened that date
            continue
        on = (days or {}).get(why) or []
        skipped.append({"reason": COULD_NOT[why], "count": len(on) if on else n, "examples": on})  # an older record has no dates: how many, not when
    return {**record, "_trades": trades, "entries": {**entries, "skipped": skipped},
            "period": {**period, "tested": {"start": period.get("first"), "end": period.get("last"), "sessions": len(record.get("equity") or [])}}}


def wiped(record: dict, rows: list[dict]) -> dict | None:
    """When the account of a futures test (`as_compared`) stood at zero on the trades that are looked at, and how many of them were entered after that and
    could not have been placed. `rows`: those trades, some days left out or at other costs. None: it never did, or this is another kind of test, whose
    account takes no entry it cannot pay."""
    if not _is_future(record):
        return None
    from strata.futures.run import DEFAULT_START
    given, made = _num(((record.get("plan") or {}).get("account") or {}).get("equity")), {r["n"]: float(r["pnl"] or 0) for r in rows}
    left, trades = DEFAULT_START if given is None else given, sorted(_trades(record), key=lambda t: (t.get("exit_ts") or 0, t.get("id") or 0))
    for t in trades:
        left += made.get(t.get("id"), 0.0)
        if left <= 0:
            return {"on": t.get("exit_date"), "later": sum(1 for x in trades if x is not t and (x.get("entry_ts") or 0) >= (t.get("exit_ts") or 0))}
    return None


def _future_costs(record: dict) -> dict:
    """What a contract pays on each side, as its trades were charged when the plan leaves it to the assumption, and the slippage in ticks."""
    c = (record.get("plan") or {}).get("costs") or {}
    paid = _num(c.get("commission_per_side"))
    if paid is None:
        paid = next((round(float(t.get("commission") or 0) / n, 4) for t in _trades(record) if (n := sum(abs(f.get("contracts") or 0) for f in t.get("fills") or []))), None)
    return {"commission_per_contract": paid, "slippage_percent": None, "slippage_dollars": None, "slippage_ticks": _num(c.get("slippage_ticks", 1)),
            "slippage_ticks_target": _num(c.get("slippage_ticks_target", 0))}


def costs_setting(record: dict) -> dict:
    if _is_future(record):
        return _future_costs(record)
    c = (record.get("plan") or {}).get("costs") or {}
    return {"commission_per_contract": _num(c.get("commission_per_contract")), "slippage_percent": _num(c.get("slippage_percent")),
            "slippage_dollars": _num(c.get("slippage_dollars")), **({"slippage_at_least": least} if (least := _num(c.get("slippage_at_least"))) else {})}


# ----------------------------------------------------------------------------- how large each of them trades
def sized(record: dict) -> dict | None:
    """How large a strategy trades, from its plan: {"key" (equal for two that trade alike), "does" ("trades"), "size" ("1 contract"), "name" (what tells
    it apart in a name)}; None when its plan does not say. A budget that is a share of the account is as large as that account."""
    p = record.get("plan") or {}
    size, acc = p.get("size") or {}, p.get("account") or {}
    kind, value = str(size.get("type") or "contracts"), _num(size.get("value"))
    if _is_future(record):
        kind, value = next(((k, _num(size.get(k))) for k in ("contracts", "risk_dollars", "risk_percent") if size.get(k) is not None), ("contracts", None))
    capital = _num(acc.get("capital")) or _num(acc.get("equity")) or 0.0
    if value is None:
        return None
    if kind == "contracts":
        of = [x for x in p.get("positions") or [] if isinstance(x, dict)] or [p]
        many = [math.gcd(*(int(l.get("quantity") or 1) for l in x["legs"])) for x in of if x.get("legs")]
        n = int(value * (many[0] if many and len(set(many)) == 1 else 1))   # two of one option in a plan of one unit are two contracts
        text = f"{n:,} contract{'' if n == 1 else 's'}"
        return {"key": (kind, n), "does": "trades", "size": text, "name": text, "short": f"{n:,}"}
    usd = lambda x: money(x).removesuffix(".00")  # noqa: E731
    does, what = ("risks", "at risk") if kind.startswith("risk") else ("spends", "of premium")
    if kind.endswith("dollars"):
        return {"key": (does, value), "does": does, "size": f"{usd(value)} a trade", "name": f"{usd(value)} {what}", "short": None}
    fixed = acc.get("reinvest") is False
    return {"key": (does, value * capital / 100) if fixed else (does, value, capital), "does": does, "name": f"{value:g}% {what}", "short": None,
            "size": f"{value:g}% of {'the first ' if fixed else 'an account of '}{usd(capital)}"}


def sizes_apart(records: list[dict], called: dict[str, str]) -> str:
    """"A trades 1 contract, B 10" when they do not all trade the same size, else ""."""
    by: dict[tuple, tuple[dict, list[str]]] = {}
    for r in records:
        s = sized(r)
        if s:
            by.setdefault(s["key"], (s, []))[1].append(called[r["result_id"]])
    if len(by) < 2:
        return ""
    out, does = [], None
    for s, who in by.values():
        verb = s["does"] if len(who) == 1 else s["does"][:-1]
        out.append(f"{_and(who)} {(s['short'] or s['size']) if s['does'] == does else verb + ' ' + s['size']}")
        does = s["does"]
    return ", ".join(out)


def _and(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


# ----------------------------------------------------------------------------- can costs be recalculated
def recostable(record: dict) -> tuple[bool, str]:
    """(True, why) only when other costs cannot change which trades happen or how they are managed; else (False, the reason)."""
    if not confirmed(record):
        return False, "The result is withheld, so its trades are not used."
    if record.get("kind") != "backtest":
        return False, "Only a backtest has trades whose costs can be recalculated."
    if _is_future(record):
        x = (record.get("plan") or {}).get("exits") or {}
        if not any(x.get(k) for k in ("stop", "targets", "trail")):
            return False, "Other costs of a futures backtest are not worked out on paper. Change its costs and run it again."
        return False, "The stop and the target of a futures trade are placed from its filled price, which holds the slippage, so other costs need a new run."
    plan = record.get("plan") or {}
    size = (plan.get("size") or {}).get("type", "contracts")
    if size != "contracts":
        return False, "The size of each trade is worked out from a budget, so other costs would change how many contracts each trade takes."
    ex = plan.get("exits") or {}
    has = [w for k, w in (("profit_target", "a profit target"), ("stop_loss", "a stop")) if ex.get(k) is not None]
    # engine 7.2.3 checks targets and stops on recorded prices (each trade's `trigger_basis` "recorded"): other costs cannot move them.
    # A record made before it checked them on prices after slippage, so other costs would change when they are reached
    if has and not (_trades(record) and all(t.get("trigger_basis") == "recorded" for t in _trades(record))):
        # name what the plan has: "a profit target or a stop" on a plan with no target read as false (users_r1 A18)
        return False, (f"The plan closes positions at {' and '.join(has)}, and this result was made before targets and stops were checked on "
                       f"recorded prices (engine 7.2.3): other fill prices would change when {'those are' if len(has) > 1 else 'it is'} "
                       "reached. Run it again to recalculate its costs.")
    # a target or stop in percent (or a multiple) of the premium has no premium to stand on when the recorded prices of the legs cancel: the
    # engine then measures it against the largest loss (Position.trigger_basis), which holds the slippage of the entry
    if any((ex.get(k) or {}).get(w) is not None for k in ("profit_target", "stop_loss") for w in ("percent", "multiple")) \
            and any(abs(_recorded_entry(t)) <= 1e-9 for t in _trades(record)):
        return False, ("In some trades the recorded prices of the legs cancel to a premium of 0.00, so the target or stop was measured against the "
                       "largest loss, which other costs would change. Run it again to recalculate its costs.")
    if any(ex.get(k) is not None for k in ("underlying_up", "underlying_down")):
        return False, "The plan closes positions on a move of the underlying; such exits are not recalculated."
    if (plan.get("account") or {}).get("daily_loss_limit") is not None:
        return False, "The plan has a daily loss limit, and other costs would change on which sessions it stops new trades."
    exe = ((record.get("_raw") or {}).get("config") or {}).get("execution") or {}
    if exe and exe.get("slippage_percent_first") is False:
        return False, "The run applied its slippage in an older way that the recalculation does not follow."
    other = [k for k in OTHER_COSTS if _num(exe.get(k))]
    if other:
        return False, "The run had costs beyond the commission per contract and the slippage, which the recalculation would leave out."
    trades = _trades(record)
    if not trades:
        return False, "The backtest made no trade."
    if _skipped_for_money(record):
        return False, ("The run itself skipped entries because the account did not have the buying power for them, so other costs "
                       "would change which trades the account can afford.")
    for t in trades:
        if t.get("stage_exits"):
            return False, "Some positions were closed in stages, which the recalculation does not follow."
        for l in t.get("legs") or []:
            if l.get("kind") != "option":
                return False, "A position holds shares, whose fills the recalculation does not follow."
            if (l.get("exit_reason") or "") in ("exercised", "assigned"):
                return False, "An option was exercised or assigned into shares, which the recalculation does not follow."
            if l.get("price_source") != "trade_print" or _num(l.get("entry_print")) is None:
                return False, "Some legs were priced from quotes or a model rather than from recorded trades, so their fills cannot be recalculated."
            if (l.get("exit_reason") or "") not in SETTLED and _num(l.get("exit_print")) is None:
                return False, "Some exits have no recorded trade price to recalculate from."
            if (l.get("exit_basis") or "") == "partly_expiration_value":
                return False, "Some legs were closed partly before and partly at expiration, which the recalculation does not follow."
    ok, why, used = _account_use(record, [float(t.get("pnl") or 0) for t in trades])
    if not ok:
        return False, why
    return True, (f"Every trade is a fixed number of contracts priced from recorded trades, closed by time{', at expiration, or at a target or stop checked on the recorded prices, which other costs do not move' if has else ' or at expiration'}, and the positions "
                  f"open at any entry never used more than {pct(used)} of the account, so the costs can be recalculated from the recorded "
                  "prices without a new run.")


def _skipped_for_money(record: dict) -> bool:
    """Whether the run skipped any entry because the account could not afford it (the record's own words for the engine's
    "insufficient buying power", plan.backtest.plain_reason)."""
    for s in ((record.get("entries") or {}).get("skipped") or []):
        why = str((s or {}).get("reason") or "").lower() if isinstance(s, dict) else ""
        if "buying power" in why or "could not afford" in why:
            return True
    return False


def _account_use(record: dict, pnls: list[float]) -> tuple[bool, str, float]:
    """Walk the trades in entry order on the account they leave behind, with each trade's net profit taken from `pnls` (in the
    order of the record's trades: its own, or recalculated at other costs): at each entry, the buying power of EVERY position
    open at that moment (this one included) as a share of the capital plus the profit of the trades closed before it.
    (ok, why, the largest share in percent). Not ok when the account runs out or the share reaches BUYING_POWER_SHARE: other
    costs could then change which trades the account can afford."""
    plan = record.get("plan") or {}
    trades = _trades(record)
    cap = _num((((record.get("_raw") or {}).get("config") or {}).get("capital") or {}).get("initial_capital"))
    if cap is None:
        cap = _num((plan.get("account") or {}).get("capital"))
    risks = []
    for t in trades:
        risk = _num(t.get("max_risk"))
        if risk is None:
            risk = abs(_num(t.get("entry_cash")) or 0) or None
        if risk is None or cap is None:
            return False, "The buying power the trades used is not recorded, so it cannot be shown that costs would not change them.", 0.0
        risks.append(risk)
    ins = [_num(t.get("entry_ts")) or 0 for t in trades]
    outs = [_num(t.get("exit_ts")) or 0 for t in trades]
    order = sorted(range(len(trades)), key=lambda i: ins[i])
    closed = sorted(range(len(trades)), key=lambda i: outs[i])
    in_sorted = [ins[i] for i in order]
    out_sorted = [outs[i] for i in closed]
    cum_in, cum_out = [0.0], [0.0]
    for i in order:
        cum_in.append(cum_in[-1] + risks[i])
    for i in closed:
        cum_out.append(cum_out[-1] + risks[i])
    used, booked, j = 0.0, 0.0, 0
    for i in order:
        start = ins[i]
        while j < len(closed) and outs[closed[j]] <= start:  # capital + the trades closed before it
            booked += pnls[closed[j]]
            j += 1
        account = cap + booked
        if account <= 0:
            return False, "The account ran out of money, so other costs would change which trades happen.", used
        # every position entered by this moment and not yet closed, this one included
        open_risk = cum_in[bisect_right(in_sorted, start)] - cum_out[bisect_right(out_sorted, start)]
        used = max(used, 100 * open_risk / account)
    if used >= BUYING_POWER_SHARE:
        return False, (f"The positions open at one entry used {pct(used)} of the account; above {BUYING_POWER_SHARE:.0f}% other costs could "
                       "change which trades the account can afford."), used
    return True, "", used


def affordable_at(record: dict, commission_per_contract: float, slippage_percent: float, slippage_dollars: float,
                  pnls: list[float] | None = None) -> tuple[bool, str]:
    """Whether the recorded trades would all still have been taken at these costs: the account walked at THESE costs (a small
    account that the record's own costs keep afloat can run out at higher ones). `pnls` = the trades recalculated at these
    costs, when already worked out."""
    if pnls is None:
        pnls = [recost_trade(t, commission_per_contract, slippage_percent, slippage_dollars)["pnl"] for t in _trades(record)]
    ok, why, _ = _account_use(record, pnls)
    if ok:
        return True, ""
    at = {**costs_setting(record), "commission_per_contract": commission_per_contract, "slippage_percent": slippage_percent, "slippage_dollars": slippage_dollars}
    return False, f"At {_cost_words(at)}: {why[0].lower()}{why[1:]}"


# ----------------------------------------------------------------------------- recalculating
def fill(price: float, side: int, slippage_percent: float, slippage_dollars: float, at_least: float = 0.0) -> float:
    """The engine's fill with the percentage first: a buy (side +1) pays print * (1 + pct/100) + dollars, a sell receives
    max(0, print * (1 - pct/100) - dollars); each `at_least` dollars a share worse where the plan says so, unless no slippage is asked for."""
    worse = slippage_percent / 100.0 * price + slippage_dollars
    if at_least and worse < at_least and (slippage_percent or slippage_dollars):
        return max(0.0, price + side * at_least)
    return max(0.0, price * (1 + side * slippage_percent / 100.0) + side * slippage_dollars)


def _most_worth(t: dict) -> float:
    """The most a position can be worth when its options end, for a trade that the engine closed at no more than that (7.4.0); else no limit."""
    legs = t.get("legs") or []
    if "gain_past_most" not in t or _num(t.get("max_profit")) is None or any((l.get("exit_reason") or "") in SETTLED for l in legs) or len({l.get("exit_ts") for l in legs}) > 1:
        return math.inf
    return float(t["max_profit"]) - float(t["entry_cash"])


def trade_row(t: dict) -> dict:
    """A stored trade in the shape `recost` returns."""
    pnl, comm, slip = float(t.get("pnl") or 0), float(t.get("commissions") or 0), trade_slippage(t)  # as the record's figures count it
    return {"n": t.get("id"), "date": t.get("entry_date"), "closed": closed_on(t), "position": t.get("strategy"), "pnl": pnl, "before_costs": pnl + comm + slip,
            "commissions": comm, "slippage": slip}


def _recorded_entry(t: dict) -> float:
    """The cash of a trade's entry at the recorded prices its fills started from (0.0 too when a leg has none: not recostable then)."""
    return sum((-1 if l.get("side") == "buy" else 1) * abs(float(l.get("contracts") or 0)) * float(l.get("multiplier") or 100) * (_num(l.get("entry_print")) or 0.0)
               for l in t.get("legs") or [])


def recost_trade(t: dict, commission_per_contract: float, slippage_percent: float, slippage_dollars: float) -> dict:
    """One trade again at other costs, booked the way the engine books it: cash out at the entry fills, cash in at the exit
    fills (a settled leg at its settlement value, with no slippage and no commission), commission per contract on every buy
    and sell; net = entry cash + exit cash - commissions."""
    entry_cash = exit_cash = comm = slip = before = 0.0
    least = float(t.get("slippage_at_least") or 0)
    for l in t.get("legs") or []:
        sign = 1 if l.get("side") == "buy" else -1
        q = abs(float(l.get("contracts") or 0))
        mult = float(l.get("multiplier") or 100)
        p_in = float(l["entry_print"])
        f_in = fill(p_in, sign, slippage_percent, slippage_dollars, least)
        entry_cash -= sign * q * mult * f_in
        slip += abs(f_in - p_in) * q * mult
        comm += q * commission_per_contract
        if (l.get("exit_reason") or "") in SETTLED:
            p_out = f_out = float(l.get("exit_price") or 0)
        else:
            p_out = float(l["exit_print"])
            f_out = fill(p_out, -sign, slippage_percent, slippage_dollars, least)
            slip += abs(f_out - p_out) * q * mult
            comm += q * commission_per_contract
        exit_cash += sign * q * mult * f_out
        before += sign * q * mult * (p_out - p_in)
    if (over := exit_cash - _most_worth(t)) > 0.005:  # more than the position can ever be worth: left out, as the engine does
        exit_cash, before = exit_cash - over, before - over
    pnl = entry_cash + exit_cash - comm
    return {"n": t.get("id"), "date": t.get("entry_date"), "closed": closed_on(t), "position": t.get("strategy"), "pnl": 0.0 if abs(pnl) < 1e-9 else pnl,  # cash that comes out even is no gain
            "before_costs": before, "commissions": comm, "slippage": slip}


def turned(rec: dict, percent: float, dollars: float) -> int:
    """How many trades would have opened the other way round at this slippage: for a debit where the plan's target or stop is a multiple meant
    for a credit, or the reverse. A run at these costs gives no figure then (strata.plan.backtest withholds it), so none is given here."""
    x = (rec.get("plan") or {}).get("exits") or {}
    target, stop = ((x.get(k) or {}).get("multiple") for k in ("profit_target", "stop_loss"))
    if target is None and stop is None:
        return 0
    credit = target < 1 if target is not None else stop > 1
    n = 0
    for t in _trades(rec):
        cash = sum((-1 if l.get("side") == "buy" else 1) * abs(float(l.get("contracts") or 0)) * float(l.get("multiplier") or 100)
                   * fill(float(l["entry_print"]), 1 if l.get("side") == "buy" else -1, percent, dollars, float(t.get("slippage_at_least") or 0)) for l in t.get("legs") or [])
        n += (cash > 0) != credit
    return n


def recost(record: dict, commission_per_contract: float, slippage_percent: float, slippage_dollars: float) -> list[dict]:
    """Every trade of a backtest recalculated at other costs from its recorded prices. Raises ValueError when the record is
    not recostable (see `recostable`)."""
    ok, why = recostable(record)
    if not ok:
        raise ValueError(why)
    rows = [recost_trade(t, float(commission_per_contract), float(slippage_percent), float(slippage_dollars)) for t in _trades(record)]
    ok, why = affordable_at(record, float(commission_per_contract), float(slippage_percent), float(slippage_dollars), [r["pnl"] for r in rows])
    if not ok:
        raise ValueError(why + " It needs a new run.")
    if n := turned(record, float(slippage_percent), float(slippage_dollars)):
        raise ValueError(f"At this slippage {n:,} of its trades would have opened for a debit where its target or stop is written for a credit (or the reverse). It needs a new run.")
    return rows


def rows_of(record: dict, costs: dict | None = None) -> tuple[list[dict], bool]:
    """The trades of a record as rows, recalculated at `costs` when given and possible: (rows, recosted)."""
    rows, done, _ = _rows_why(record, costs)
    return rows, done


def _rows_why(record: dict, costs: dict | None) -> tuple[list[dict], bool, str]:
    """(rows, recosted, why not) for `rows_of` and the comparison's notes."""
    if costs:
        ok, why = recostable(record)
        if ok:
            c = {**costs_setting(record), **{k: v for k, v in costs.items() if v is not None}}
            try:
                return recost(record, c["commission_per_contract"] or 0, c["slippage_percent"] or 0, c["slippage_dollars"] or 0), True, ""
            except ValueError as e:  # the account at these costs could not have taken every recorded trade
                why = str(e)
        return [trade_row(t) for t in _trades(record)], False, why
    return [trade_row(t) for t in _trades(record)], False, ""


def per_session(x) -> dict[str, float]:
    """{entry date: net profit of the trades entered that day}, from a record or from rows (each with "date" or "entry_date")."""
    rows = [trade_row(t) for t in _trades(x)] if isinstance(x, dict) else list(x or [])
    out: dict[str, float] = {}
    for r in rows:
        d = str(r.get("date") or r.get("entry_date"))
        out[d] = out.get(d, 0.0) + float(r.get("pnl") or 0)
    return dict(sorted(out.items()))


# ----------------------------------------------------------------------------- two strategies, session by session
def sign_test(wins: int, losses: int) -> float | None:
    """Exact two-sided sign test: the chance of a split at least this uneven if each side were equally likely to be ahead."""
    n = wins + losses
    if n == 0:
        return None
    try:
        from scipy import stats as _st
        return float(_st.binomtest(wins, n, 0.5).pvalue)
    except Exception:  # noqa: BLE001  (scipy is a declared dependency; the direct sum is the fallback)
        k = min(wins, losses)
        tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
        return min(1.0, 2 * tail)


def pair_lag(trades_a: list[dict], trades_b: list[dict]) -> int:
    """How many later shared sessions a position of either strategy, entered on a session both traded, was still open on: the
    per-session differences of `paired` share market moves over that many lags (each trade's whole profit is booked on its
    entry date, so a position held five sessions ties five neighbouring differences together)."""
    common = {d for d in (stats._day(t.get("entry_date")) for t in trades_a) if d} & {d for d in (stats._day(t.get("entry_date")) for t in trades_b) if d}
    return int(stats.overlap([t for t in list(trades_a) + list(trades_b) if stats._day(t.get("entry_date")) in common])["lag"])


def day_by_day(diffs: list[float], dates: list[str] | None, lag: int = 0) -> dict | None:
    """The mean of day by day differences with the wider of two ranges, and the chance figure that goes with it: days as independent draws, and
    weeks (or longer, when positions stay open for `lag` days) as the independent draws, so that neighbouring days that move together are not counted
    as news twice. Every place that judges a gap between two strategies reads it here: two ways of working it out called one gap both "unlikely to be
    chance" and one that "chance alone often gives" on one page (V14). None when there is nothing to judge."""
    n = len(diffs)
    if n < 2:
        return None
    found, mean = [], sum(diffs) / n
    m = stats.mean_interval(diffs) if not lag else None
    if m and m["low"] is not None:
        found.append({"mean": m["mean"], "low": m["low"], "high": m["high"], "t": m["t"], "p_value": m["p_value"], "method": "t"})
    if dates and len({round(x, 2) for x in diffs}) > 1:
        from scipy import stats as _st
        b = stats.block_mean_interval(diffs, dates, lag + 1)
        if b["low"] is not None:
            half, df = (b["high"] - b["low"]) / 2, b["blocks"] - 1
            se = half / float(_st.t.ppf(0.975, df))
            if se > 0:
                found.append({"mean": mean, "low": b["low"], "high": b["high"], "t": mean / se, "p_value": float(2 * _st.t.sf(abs(mean) / se, df)), "method": "weeks"})
    return max(found, key=lambda x: x["high"] - x["low"]) if found else None


def paired(a: dict[str, float], b: dict[str, float], a_id: str = "a", b_id: str = "b", a_label: str | None = None, b_label: str | None = None,
           lag: int = 0, first: tuple | None = None, second: tuple | None = None, apart: str = "") -> dict:
    """Pair (CONTRACT C): `a` and `b` are {date: net profit} (see `per_session`); only the sessions both traded are used. `first`, `second`: (what each
    trade of that side made on them, the most one can lose, only bought), for `insight.gap_luck`: `luck` says why nothing is said about chance.
    `apart`: how their sizes differ (`sizes_apart`); then nothing is said about chance either, for the gap is of the sizes as much as of the rules.
    `lag` (see `pair_lag`): when positions stay open across later shared sessions, neighbouring differences are not independent
    and the test is the Hansen-Hodrick one of `stats.session_mean_interval` (none with too few non-overlapping stretches); the
    sign test, which needs independent sessions, is then not given."""
    common = sorted(set(a) & set(b))
    diffs = [a[d] - b[d] for d in common]
    rounded = [round(x, 2) for x in diffs]
    a_better = sum(1 for x in rounded if x > 0)
    b_better = sum(1 for x in rounded if x < 0)
    ties = len(rounded) - a_better - b_better
    lag = max(int(lag or 0), 0)
    withheld = None
    if lag:
        s = stats.session_mean_interval(diffs, lag, f"positions stay open across up to {lag} later shared session{'s' if lag != 1 else ''}, "
                                                    "so neighbouring differences share market moves,")
        withheld = s["withheld"]
        mi = None if len(diffs) < 2 else {"mean": s["mean"], "low": s["low"], "high": s["high"], "t": s["t"], "p_value": s["p_value"],
                                          "standard_error": s["standard_error"]}
    else:
        mi = day_by_day(diffs, common) or stats.mean_interval(diffs)
    na, nb = a_label or a_id, b_label or b_id
    n = len(common)
    fixed = n > 1 and len(set(rounded)) == 1 and rounded[0] != 0  # the same amount on every session: a cost, not chance
    if fixed and mi:
        mi = {**mi, "t": None, "p_value": None, "low": mi["mean"], "high": mi["mean"]}
        withheld = None
    top = sorted(common, key=lambda d: (-abs(a[d] - b[d]), d))[:10]
    iv = [mi["low"], mi["high"]] if mi and mi["low"] is not None else None
    out = {"a": a_id, "b": b_id, "n": n, "mean_difference": mi["mean"] if mi else (diffs[0] if n == 1 else None),
           "interval_95": iv, "t": mi["t"] if mi else None, "p_value": mi["p_value"] if mi else None,
           "a_better": a_better, "b_better": b_better, "ties": ties, "sign_p_value": None if fixed or lag else sign_test(a_better, b_better),
           "same_every_session": fixed, "lag": lag, "method": "hansen_hodrick" if lag else (mi or {}).get("method", "t"),
           "top_sessions": [{"date": d, "a": a[d], "b": b[d], "difference": a[d] - b[d]} for d in top],
           # the sessions only one of the two traded, which the paired test leaves out (users r2 A5: the one session that made the
           # difference between two totals was hidden behind "made exactly the same on every one")
           "alone": {"a": {"sessions": len(set(a) - set(b)), "net": round(sum(a[d] for d in set(a) - set(b)), 2) + 0.0},
                     "b": {"sessions": len(set(b) - set(a)), "net": round(sum(b[d] for d in set(b) - set(a)), 2) + 0.0}}}
    if withheld:
        out["withheld"] = withheld
    if not fixed and any(rounded):
        out["luck"] = UNLIKE if apart else gap_luck(diffs, (na, *(first or ([], 0.0, False))), (nb, *(second or ([], 0.0, False))), "session")
    if apart:
        out["sizes"] = apart
    out["verdict"] = _pair_verdict(out, na, nb)
    return out


UNLIKE = "The two trade different sizes, so that does not say which rule is better."


def _alone_words(pr: dict, na: str, nb: str) -> str:
    """" Their totals differ only on ...": said after "made exactly the same on every one" when one of the two traded sessions the
    other did not (users r2 A5); "" when they traded the same sessions."""
    al = pr.get("alone") or {}
    parts = [f"{nm} on {x['sessions']:,} session{'s' if x['sessions'] != 1 else ''} the other did not trade ({money(x['net'])})"
             for nm, x in ((na, al.get("a") or {}), (nb, al.get("b") or {})) if x.get("sessions")]
    if not parts:
        return ""
    return " Their totals differ only by what was traded alone: " + " and ".join(parts) + "."


def _pair_verdict(pr: dict, na: str, nb: str, p_adjusted: float | None = None, tests: int = 1) -> str:
    """The sentence of a pair. With `tests` pairs on one page, the chance figure is the Holm-adjusted `p_adjusted`: twelve
    strategies make 66 pairs, and an uncorrected 5% test named a winner on three pages in four of pure noise."""
    n, iv, m = pr["n"], pr.get("interval_95"), pr.get("mean_difference")
    if not n:
        return f"{na} and {nb} have no session in common, so they cannot be compared session by session."
    if not pr["a_better"] and not pr["b_better"]:
        return (f"Over the {n:,} session{'s' if n != 1 else ''} both traded, {na} and {nb} made exactly the same on every one, "
                "so there is no difference to test." + _alone_words(pr, na, nb))
    if pr.get("same_every_session"):
        return (f"Over the {n:,} sessions both traded, {na} made exactly {money(abs(m))} a session {'more' if m >= 0 else 'less'} than "
                f"{nb} on every one: a fixed difference (such as a cost), not a matter of chance, so no test is made.")
    if pr.get("luck") and m is not None:
        seen = f"{n:,} sessions" if n != 1 else "one session"
        gap = f"{na} made {money(abs(m))} a session {'more' if m >= 0 else 'less'} than {nb} on average" if round(m, 2) else f"{na} and {nb} made the same on average"
        return f"Over the {seen} both traded, {gap}{f' (its 95% range is {money(iv[0])} to {money(iv[1])} a session)' if iv and n >= RANGE_FROM else ''}. {pr['luck']}"
    if iv is None and pr.get("withheld") and m is not None:
        return (f"Over the {n:,} session{'s' if n != 1 else ''} both traded, {na} made {money(abs(m))} a session "
                f"{'more' if m >= 0 else 'less'} than {nb} on average. No range or chance figure is given: {pr['withheld']}.")
    if iv is None:
        return f"{na} and {nb} share only {n} session{'s' if n != 1 else ''}, too few to compare."
    lead = (f"Over the {n:,} sessions both traded, {na} made {money(abs(m))} a session {'more' if m >= 0 else 'less'} than {nb} "
            "on average."
            if round(m, 2) else f"Over the {n:,} sessions both traded, {na} and {nb} made the same on average.")
    rng = f"its 95% range, {money(iv[0])} to {money(iv[1])} a session"
    if iv[0] <= 0 <= iv[1]:
        verdict = f"{lead} That could well be chance: the difference is within what chance alone gives ({rng}, includes zero)."
        sp = pr.get("sign_p_value")
        if sp is not None and sp < 0.05 and tests == 1:
            # the two tests answer different questions; said side by side without that, "could be chance" and "the sign test rules out
            # chance" read as two opposite verdicts (users_r1 impatient)
            ahead, behind = (na, nb) if pr["a_better"] > pr["b_better"] else (nb, na)
            verdict += (f" {ahead} was ahead on {max(pr['a_better'], pr['b_better']):,} sessions and {behind} on "
                        f"{min(pr['a_better'], pr['b_better']):,}: that count is unlikely to be chance, but it says how often one was ahead, "
                        "not by how much; the difference in money is what could be chance.")
    elif tests > 1 and p_adjusted is not None and p_adjusted >= 0.05:
        verdict = (f"{lead} On its own the difference looks unlikely to be chance ({rng}, does not include zero), but {tests} pairs were "
                   f"compared here, and allowing for that, one this large somewhere among them would come up {times_in_100(p_adjusted)} "
                   "with no real difference: it could be chance.")
    else:
        p = p_adjusted if tests > 1 and p_adjusted is not None else pr.get("p_value")
        verdict = (f"{lead} That is unlikely to be chance alone: with no real difference, one this large would come up "
                   f"{times_in_100(p)}" + (f" allowing for the {tests} pairs compared" if tests > 1 else "") + f" ({rng}, does not include zero).")
    return verdict


def holm(ps: list[float | None]) -> list[float | None]:
    """Holm's step-down adjustment of the p-values of one page (None stays None and is not counted)."""
    idx = sorted((i for i, p in enumerate(ps) if p is not None), key=lambda i: ps[i])
    m = len(idx)
    out: list[float | None] = [None] * len(ps)
    run = 0.0
    for rank, i in enumerate(idx):
        run = max(run, min(1.0, (m - rank) * float(ps[i])))
        out[i] = run
    return out


# ----------------------------------------------------------------------------- the figures of one scope
def scope_figures(rows: list[dict]) -> dict:
    """The figures of one strategy's trades (already limited to the scope's sessions)."""
    pnl = [float(r["pnl"]) for r in rows]
    net = sum(pnl)
    before = sum(float(r["before_costs"]) for r in rows)
    sess = per_session(rows)
    eq, run = [], 0.0
    for d, v in sess.items():
        run += v
        eq.append([d, run])
    dd = drawdown_dollars(eq)
    months: dict = {}   # by the day a trade was closed, as on the page of the result
    for r in rows:
        k = str(r.get("closed") or r.get("date") or r.get("entry_date"))[:7]
        months[k] = months.get(k, 0.0) + float(r["pnl"] or 0)
    return {"trades": len(rows), "net": net, "before_costs": before, "costs": before - net,
            "win_rate_percent": 100 * sum(1 for p in pnl if p > 0) / len(pnl) if pnl else None,
            "average": net / len(pnl) if pnl else None, "median": statistics.median(pnl) if pnl else None,
            "best": max(pnl) if pnl else None, "worst": min(pnl) if pnl else None, "max_drawdown_dollars": dd, "equity": eq,
            "monthly": [{"month": k, "pnl": v} for k, v in sorted(months.items())], "histogram": histogram(pnl)}


def _scope(rows: dict[str, list[dict]], dates: list[str], what: str) -> dict:
    keep = set(dates)
    return {"sessions": len(dates), "first": dates[0] if dates else None, "last": dates[-1] if dates else None, "what": what,
            "items": {i: scope_figures([r for r in rs if str(r["date"]) in keep]) for i, rs in rows.items()}}


# ----------------------------------------------------------------------------- what each strategy does, and its short name
_LIMITS = ((r"\s*>=\s*", " of {} or more"), (r"\s*<=\s*", " of {} or less"), (r"\s*>\s*", " above {}"), (r"\s*<\s*", " below {}"))


def _label_words(label: str) -> str:
    """A position's own label with its comparison signs in words: "call on green >= 0.25%" -> "call on green of 0.25% or more"."""
    out = str(label).strip()
    for sign, words in _LIMITS:
        out = re.sub(sign + r"(-?[\d.,]+%?)", lambda m, w=words: w.format(m.group(1)), out)
    return out


def _legs_words(legs: list, shares: float | int | None = None) -> str:
    """The legs of a plan in a few words: "a call", "2 puts", "buy a call and sell a put", "100 shares"."""
    bits, sold = [], any(isinstance(l, dict) and l.get("side") == "sell" for l in legs or [])
    for l in legs or []:
        if not isinstance(l, dict):
            continue
        q = int(abs(_num(l.get("quantity")) or 1))
        noun = l.get("right") if l.get("right") in ("call", "put") else "option"
        thing = f"a {noun}" if q == 1 else f"{q} {noun}s"
        bits.append((("sell " if l.get("side") == "sell" else "buy ") if sold else "") + thing)
    if shares:
        bits.append(f"{abs(_num(shares) or 0):,.0f} shares")
    return " and ".join(bits) or "a position"


def plan_line(record: dict) -> str:
    """What a strategy does, in one short line built from its plan: the labels of its positions (the words the backtest page
    shows for each position, comparison signs in words), or, for a plan without positions, its legs and when it trades
    ("a call every session")."""
    plan = record.get("plan") or {}
    if _is_future(record):
        from strata.plan import words
        return words.title(plan).split(": ", 1)[-1]
    where = ((plan.get("entry") or {}).get("where") or plan.get("where") or [])
    positions = [p for p in plan.get("positions") or [] if isinstance(p, dict)]
    if positions:
        bits = []
        for p in positions:
            if p.get("label"):
                bits.append(_label_words(p["label"]))
            else:
                when = " when its condition holds" if p.get("when") else " every session"
                bits.append(_legs_words(p.get("legs") or [], p.get("shares")) + when)
        return ", ".join(bits) + ("; only on sessions that meet its other conditions" if where else "")
    legs = _legs_words(plan.get("legs") or [], plan.get("shares"))
    return legs + (" on sessions that meet its conditions" if where else " every session")


def _top_parts(s: str) -> list[str]:
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch in "([":
            depth += 1
        if ch in ")]":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
            continue
        cur += ch
    out.append(cur.strip())
    return [x for x in out if x]


def short_names(labels: list[str]) -> list[str]:
    """Short names for labels that are long questions (the page's own rule): the first part of each when those tell them apart,
    else each label without the parts all share, else the labels; then without a closing bracketed description when the
    names stay distinct (the plan line says what each does). Always distinct (a repeated one gets its position)."""
    parts = [_top_parts(x) for x in labels]
    distinct = lambda xs: all(xs) and len(set(xs)) == len(xs)  # noqa: E731
    out = list(labels)
    firsts = [p[0] if p else "" for p in parts]
    if len(labels) > 1 and distinct(firsts):
        out = firsts
    elif len(labels) > 1:
        shared = [x for x in (parts[0] if parts else []) if all(x in p for p in parts)]
        rest = [", ".join(x for x in p if x not in shared) for p in parts]
        if distinct(rest):
            out = rest
    bare = [re.sub(r"\s*\([^()]*\)$", "", x).strip() for x in out]  # "Strategy A (follow the candle)" -> "Strategy A" when still distinct
    if len(labels) > 1 and distinct(bare):
        out = bare
    seen: dict[str, int] = {}
    named = []
    for i, x in enumerate(out):
        name = x or labels[i] or f"Backtest {i + 1}"
        seen[name] = seen.get(name, 0) + 1
        named.append(f"{name} ({seen[name]})" if seen[name] > 1 else name)
    return named


_COUNT = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven"]


def common_limit(dates: dict[str, set], names: dict[str, str] | None = None) -> dict | None:
    """Which strategy limits the sessions all of them traded. `dates` = {id: the dates it traded}. With three or more
    strategies, the one without which the others share the most sessions, when the others share at least twice as many
    (and at least ten more) without it: {"id", "own_sessions", "common", "others", "others_count", "text"}; else None."""
    ids = list(dates)
    if len(ids) < 3:
        return None
    common = len(set.intersection(*[set(dates[i]) for i in ids]))
    best = None
    for i in ids:
        others = len(set.intersection(*[set(dates[j]) for j in ids if j != i]))
        key = (others, -len(dates[i]))
        if best is None or key > best[0]:
            best = (key, i, others)
    _, i, others = best
    if others < max(2 * common, common + 10):
        return None
    n = (names or {}).get(i, i)
    k = len(ids) - 1
    many = _COUNT[k] if k < len(_COUNT) else f"{k:,}"
    own = len(dates[i])
    return {"id": i, "own_sessions": own, "common": common, "others": others, "others_count": k,
            "text": f"{n} traded on only {own:,} session{'s' if own != 1 else ''}; the other {many} share {others:,} without it."}


def same_on(ps: dict[str, dict[str, float]], dates: list[str], names: dict[str, str]) -> list[dict]:
    """Tests whose result is the same, to the cent, on every one of these sessions: drawn over the same sessions their
    curves lie on one another, and a reader who sees four lines for five strategies should be told why. Each group gives its
    ids, the members' names and the number of sessions beside the sentence, so that a page drawing only some of the members
    can name only those."""
    if not dates:
        return []
    groups: dict[tuple, list[str]] = {}
    for i, per in ps.items():
        groups.setdefault(tuple(round(per.get(d, 0.0), 2) for d in dates), []).append(i)
    out = []
    for ids in groups.values():
        if len(ids) < 2:
            continue
        ns = [names[i] for i in ids]
        who = ", ".join(ns[:-1]) + " and " + ns[-1]
        out.append({"ids": ids, "names": ns, "sessions": len(dates), "text": f"{who} had the same result on every one of these {len(dates):,} "
                                         f"session{'s' if len(dates) != 1 else ''}, so their lines lie on one another."})
    return out


# ----------------------------------------------------------------------------- the comparison
@functools.lru_cache(maxsize=64)
def _behind_new_york(zone: str) -> int | None:
    """How many minutes a clock stands behind New York's all year; None where it is not the same all year, or no such clock is known."""
    try:
        there, ny = ZoneInfo(zone), ZoneInfo("America/New_York")
        off = {(at.replace(tzinfo=ny).utcoffset() - at.replace(tzinfo=there).utcoffset()).total_seconds() // 60
               for at in (datetime(2024, 1, 1, 12) + timedelta(days=k) for k in range(366))}
    except (KeyError, OSError, ValueError, TypeError):
        return None
    return int(off.pop()) if len(off) == 1 else None


def _one_clock(x):
    """A plan with every time of day said in New York time where that is one time all year: 07:00 in Los Angeles is 10:00, one rule and not two."""
    if isinstance(x, list):
        return [_one_clock(y) for y in x]
    if not isinstance(x, dict):
        return x
    at, zone = re.fullmatch(r"(\d\d?):(\d\d)", str(x.get("clock"))), x.get("zone")
    off = _behind_new_york(str(zone)) if at and zone else None
    if off:
        m = int(at[1]) * 60 + int(at[2]) + off
        if 0 <= m < 1440:
            x = {**x, "clock": f"{m // 60:02d}:{m % 60:02d}", "zone": "America/New_York"}
    return {k: _one_clock(v) for k, v in x.items()}


def _strategy_key(record: dict) -> str:
    plan = {k: v for k, v in (record.get("plan") or {}).items() if k not in ("costs", "assumptions")}
    return json.dumps(_one_clock(plan), sort_keys=True)


def _cost_words(c: dict) -> str:
    if c.get("slippage_ticks") is not None:
        n = c["slippage_ticks"]
        return f"${(c.get('commission_per_contract') or 0):.2f} a contract a side and {n:g} tick{'' if n == 1 else 's'} of slippage"
    return (f"${(c.get('commission_per_contract') or 0):.2f} a contract and {(c.get('slippage_percent') or 0):g}% slippage"
            + (f" plus ${c['slippage_dollars']:.2f} a share" if c.get("slippage_dollars") else "")
            + (f", at least ${c['slippage_at_least']:g} a share" if c.get("slippage_at_least") else ""))


def _sets(records: list[dict]) -> dict:
    by_strategy: dict = {}
    by_costs: dict = {}
    for r in records:
        by_strategy.setdefault(_strategy_key(r), []).append(r)
        by_costs.setdefault(json.dumps(costs_setting(r), sort_keys=True), []).append(r)
    strategies = []
    for key, rs in by_costs.items():
        if len({_strategy_key(r) for r in rs}) > 1:
            strategies.append({"ids": [r["result_id"] for r in rs], "costs": json.loads(key),
                               "what": f"Different rules at the same costs ({_cost_words(json.loads(key))})."})
    cost_sets = []
    for rs in by_strategy.values():
        if len({json.dumps(costs_setting(r), sort_keys=True) for r in rs}) > 1:
            cost_sets.append({"ids": [r["result_id"] for r in rs], "settings": [costs_setting(r) for r in rs],
                              "what": "One rule at different costs."})
    return {"strategies": strategies, "costs": cost_sets}


def cost_grid(records: list[dict], oks: dict | None = None, common: list[str] | set[str] | None = None) -> dict | None:
    """Each recostable test's net profit at every commission and slippage of the grid ("net", over every trade) and, when
    `common` (the dates all compared tests traded) is given, over only those sessions ("common"). `oks` = {id:
    recostable(record)} when already worked out."""
    ok = [r for r in records if (oks or {}).get(r.get("result_id"), recostable(r))[0]]
    if not ok:
        return None
    net, shared, empty = {}, {}, {}
    keep = {str(d) for d in common} if common is not None else None
    for r in ok:
        dollars = costs_setting(r)["slippage_dollars"] or 0.0
        ts = _trades(r)
        inside = [keep is not None and str(t.get("entry_date")) in keep for t in ts]
        cells_all, cells_common, why_not = [], [], []
        for c in GRID_COMMISSION:
            row_all, row_common = [], []
            for s in GRID_SLIPPAGE:
                pnl = [recost_trade(t, c, s, dollars)["pnl"] for t in ts]
                fine, why = affordable_at(r, c, s, dollars, pnl)
                if not fine:  # the account at these costs could not have taken every recorded trade: no figure without a new run
                    row_all.append(None)
                    row_common.append(None)
                    why_not.append(why)
                    continue
                row_all.append(sum(pnl))
                row_common.append(sum(x for x, k in zip(pnl, inside) if k))
            cells_all.append(row_all)
            cells_common.append(row_common)
        net[r["result_id"]] = cells_all
        shared[r["result_id"]] = cells_common
        if why_not:
            empty[r["result_id"]] = f"{len(why_not)} of the cells are left empty, because they need a new run. {why_not[0]}"
    own = " and ".join(w for k, w in (("slippage_dollars", "each test's own slippage in dollars a share"), ("slippage_at_least", "each test's own least slippage")) if any(costs_setting(r).get(k) for r in ok))
    out = {"slippage_percent": list(GRID_SLIPPAGE), "commission": list(GRID_COMMISSION), "net": net,
            "how": ("Recalculated from the recorded prices of each trade at each commission and slippage, without running the tests again"
                    + (f", keeping {own}." if own else "."))}
    if keep is not None:
        out["common"] = shared
    if empty:
        out["empty"] = empty
        out["how"] += (" A cell is left empty where the account, walked at those costs, could not have taken every recorded trade"
                       " (it would have run short of buying power or out of money): that needs a new run.")
    return out


def view(records: list[dict], costs: dict | None = None, called: dict[str, str] | None = None) -> dict:
    """CompareView (CONTRACT C) of 2 to 12 confirmed backtests. `costs` = {commission_per_contract, slippage_percent,
    slippage_dollars} (any may be left out: the test's own value is kept) recalculates every test that allows it. `called`: a
    name for each id, when the caller has better ones than the labels and questions (strata.plan.sidebyside)."""
    recs = [as_compared(r) for r in records if isinstance(r, dict)]
    if not 2 <= len(recs) <= 12:
        raise ValueError("A comparison takes 2 to 12 backtests.")
    futures = sum(_is_future(r) for r in recs)
    if futures and futures != len(recs):
        raise ValueError("A futures backtest and an options or shares backtest cannot be set side by side: compare futures backtests with futures backtests.")
    bad = [r.get("result_id") for r in recs if r.get("kind") != "backtest" or not confirmed(r)]
    if bad:
        raise ValueError(f"Only confirmed backtests can be compared; not: {', '.join(str(b) for b in bad)}.")
    ids = [r["result_id"] for r in recs]
    if len(set(ids)) != len(ids):
        raise ValueError("A result is named twice.")
    # a result of one `run_backtests` call shares the call's question with the others; its own label is what tells it apart
    labels = {r["result_id"]: str((((r.get("origin") or {}).get("batch") or {}).get("label")) or r.get("question") or r["result_id"])
              for r in recs}
    names = called or dict(zip(ids, short_names([labels[i] for i in ids])))
    items, rows, notes = [], {}, []
    oks = {r["result_id"]: recostable(r) for r in recs}
    for r in recs:
        ok, why = oks[r["result_id"]]
        rs, done, why_not = _rows_why(r, costs)
        rows[r["result_id"]] = rs
        items.append({"id": r["result_id"], "label": labels[r["result_id"]], "name": names[r["result_id"]], "what": plan_line(r),
                      "sessions": len({str(x["date"]) for x in rs}), "headline": r.get("headline"), "costs_setting": costs_setting(r),
                      "recost": {"ok": ok, "why": why}, "recosted": done})
        if costs and not done:
            why_not = why_not or why
            notes.append(f"{names[r['result_id']]} is shown at its own costs: {why_not[0].lower()}{why_not[1:]}")
    if costs and (least := [(names[it["id"]], it["costs_setting"].get("slippage_at_least")) for it in items if it["recosted"]]) and len({x for _, x in least}) > 1:
        notes.append("Not all of them pay the same at these costs: " + ", ".join(f"{n} keeps its own least slippage of ${x:g} a share" if x else f"{n} has no least slippage" for n, x in least) + ".")
    every = sorted({str(x["date"]) for rs in rows.values() for x in rs})
    sets_of = [{str(x["date"]) for x in rs} for rs in rows.values()]
    common = sorted(set.intersection(*sets_of)) if sets_of else []
    full = _scope(rows, every, f"Each test over every session it traded ({len(every):,} sessions in all"
                               + (f", from {day_words(every[0])} to {day_words(every[-1])})." if every else ")."))
    com = _scope(rows, common, (f"Only the {len(common):,} sessions on which every compared test made a trade"
                                + (f", from {day_words(common[0])} to {day_words(common[-1])}." if common else ".")))
    # The full scope's largest fall is the result's own (from its account, day by day), when the trades are its own: a running
    # total of profit by ENTRY date moves a position held past its entry session to that day and gave another number under
    # the same name. The shared-sessions scope, figures at recalculated costs and a result without some of its trades can only be by entry date, and say so.
    held = False
    for r, it in zip(recs, items):
        own = _num((r.get("figures") or {}).get("max_drawdown_dollars"))
        f = full["items"][it["id"]]
        held = held or any(str(t.get("exit_time") or t.get("exit_date") or "")[:10] > str(t.get("entry_date") or "") for t in _trades(r))
        if own is not None and not it["recosted"]:
            f["max_drawdown_dollars"], f["drawdown_basis"] = own, "account"
        else:
            f["drawdown_basis"] = "entry_date"
        com["items"][it["id"]]["drawdown_basis"] = "entry_date"
    if held:
        notes.append("Some positions were held past the session they were entered on. Over the shared sessions, at recalculated costs and with "
                     "trades left out, each trade's whole profit is booked on its entry date, so the largest fall there is of that running total, "
                     "not of the account day by day.")
    ps = {i: per_session(rs) for i, rs in rows.items()}
    trades = {r["result_id"]: _trades(r) for r in recs}  # recalculated costs keep the same trades, so the same overlap
    limits = {r["result_id"]: _num((r.get("figures") or {}).get("largest_max_loss")) for r in recs}

    def side(i: str, other: str) -> tuple:   # its trades on the sessions the other traded too
        return ([float(x["pnl"] or 0) for x in rows[i] if str(x["date"]) in ps[other]], limits[i], only_bought(trades[i]))
    pairs = [paired(ps[a], ps[b], a, b, names[a], names[b], lag=pair_lag(trades[a], trades[b]), first=side(a, b), second=side(b, a),
                    apart=sizes_apart([r for r in recs if r["result_id"] in (a, b)], names)) for a, b in combinations(ids, 2)]
    for p in pairs:
        if p.get("luck"):   # no chance figure stands where nothing is said about chance, and no range over a few sessions
            p.update(p_value=None, t=None, sign_p_value=None, **({"interval_95": None} if p["n"] < RANGE_FROM or p.get("sizes") else {}))
            if p.get("sizes"):
                p["verdict"] = _pair_verdict(p, names[p["a"]], names[p["b"]])
    tested = [p for p in pairs if p["p_value"] is not None]
    if len(tested) > 1:  # several pairs on one page: each chance figure allows for all of them (Holm)
        for p, adj in zip(tested, holm([p["p_value"] for p in tested])):
            p["p_adjusted"] = adj
            p["verdict"] = _pair_verdict(p, names[p["a"]], names[p["b"]], adj, len(tested))
        notes.append(f"{len(tested)} pairs were tested; the chances given for them allow for that (Holm's adjustment), so a pair is called "
                     "unlikely to be chance only when it stands out among all of them.")
    else:
        for p in tested:
            p["p_adjusted"] = p["p_value"]
    if any(s != sets_of[0] for s in sets_of[1:]):
        notes.append(f"The tests did not trade on the same sessions; on the {len(common):,} sessions all of them traded the comparison is like for like.")
    if futures:
        notes.append("A futures trade counts on the trade date it was entered on, which begins at 18:00 New York time the evening before.")
    if len({str(r.get("symbol") or (r.get("plan") or {}).get("symbol")) for r in recs}) > 1:
        notes.append("The tests are on different instruments.")
    if not costs and len({json.dumps(costs_setting(r), sort_keys=True) for r in recs}) > 1:
        notes.append("The tests were run at different costs; the cost grid shows each at the same costs where they can be recalculated.")
    if any(len(rs) < 30 for rs in rows.values()):
        notes.append("Some tests have fewer than 30 trades, too few to say much.")
    if any(p.get("lag") for p in pairs):
        notes.append("Where positions stayed open across later shared sessions, the paired test allows for neighbouring sessions sharing "
                     "those moves (a Hansen-Hodrick standard error) and gives no sign test; with too few separate stretches it gives no "
                     "chance figure. Volatile days also cluster, so the real uncertainty is somewhat larger.")
    else:
        notes.append("The paired tests treat sessions as independent; volatile days cluster, so the real uncertainty is larger.")
    notes.append("A past difference between rules is not evidence that it will continue.")
    limit = common_limit({i: set(per_session(rs)) for i, rs in rows.items()}, names)
    unc = uncommon(ps, common, names, labels)
    return {"items": items, "scopes": {"full": full, "common": com}, "pairs": pairs, "cost_grid": cost_grid(recs, oks, common),
            "notes": notes, "sets": _sets(recs), "common_limit": limit, "same_on_common": same_on(ps, common, names),
            "uncommon": unc, "uncommon_words": uncommon_words(unc, ps, common, names)}


def uncommon(ps: dict[str, dict[str, float]], common: list[str], names: dict[str, str], labels: dict[str, str]) -> list[dict]:
    """Contract C-4 (users r2 A5): for each compared result that traded sessions outside the ones all of them traded, how many and
    their net profit: [{"id", "label", "sessions", "net"}]. With two results these are the sessions only that one traded. The
    default view is over the shared sessions, and leaves exactly these out."""
    keep = set(common)
    out = []
    for i, per in ps.items():
        own = [d for d in per if d not in keep]
        if own:
            out.append({"id": i, "label": names.get(i) or labels.get(i) or i, "sessions": len(own),
                        "net": round(sum(per[d] for d in own), 2) + 0.0, "dates": sorted(own)[:5]})
    return out


def uncommon_words(unc: list[dict], ps: dict[str, dict[str, float]], common: list[str], names: dict[str, str]) -> str | None:
    """One sentence on the sessions the shared-sessions view leaves out (C-4), or None when every result traded the same sessions.
    It never says that no session made a difference when the totals differ."""
    if not unc:
        return None
    n = len(common)
    who = []
    for u in unc:
        when = ("on " + ", ".join(day_words(d) for d in u["dates"])) if u["sessions"] <= 3 else ""
        who.append(f"{u['label']} traded {u['sessions']:,} session{'s' if u['sessions'] != 1 else ''} that not all the others did"
                   + (f" ({when})" if when else "") + f", for {money(u['net'])}")
    lead = (f"Outside the {n:,} session{'s' if n != 1 else ''} all of them traded, " if n else "No session was traded by all of them: ")
    totals = {i: round(sum(per.values()), 2) for i, per in ps.items()}
    shared = {i: round(sum(per.get(d, 0.0) for d in common), 2) for i, per in ps.items()}
    tail = ""
    if len(set(shared.values())) == 1 and len(set(totals.values())) > 1:
        tail = " On the shared sessions they made the same, so their totals differ only by these."
    elif len(set(totals.values())) > 1:
        tail = " The comparison over the shared sessions leaves these out."
    return lead + "; ".join(who) + "." + tail
