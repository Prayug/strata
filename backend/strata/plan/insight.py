"""What a stored result says, in plain words, and the figures behind it for the pages.

Pure functions over a stored record (the plain dict of `<id>.json`): nothing here opens the market store, the database or a
file, and nothing here invents a figure. Every number is calculated from the record's own trades, figures and stored lists.

  answer(record)          the answer to the question in one or two sentences, with up to four supporting points
  backtest(record)        the findings a reader needs before trusting a backtest (costs, single trades, years, sample, drift,
                          chance, exits), ending with the reminder that a past result is not evidence about the future
  study(record)           the same for a study (sample, baseline, years, other measures, groups)
  series(record)          the account, equity, drawdown, histogram, months, years and costs of a backtest, for charts
  study_measures(record)  each measure of a study with its by-year and by-weekday split and its histogram of values
  exit_kind(trade), exit_detail(trade)   how one trade was closed

A result whose status is not "confirmed" (a withheld one) yields no figure from any of these: the answer says that the
figures are withheld and why, in words without numbers, and the series and measures are empty.
"""
from __future__ import annotations

import math
import re
import statistics
from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
SETTLED = ("expired_worthless", "cash_settled", "exercised", "assigned")
# "on time": made at the minute it was due, a planned clock time or the minute a price rule fired (a stopped trade labelled "at the
# planned time" read as false: users r1 A3; the page shows the rule from `exit_reasons` / the row's `exit_rule`)
# "reach_not_recorded": a target or stop of a record made before engine 7.2.3, which does not say when its level was reached (V14: these
# were counted, and kept by the page's filter, as "on time")
EXIT_LABELS = {"on_time": "on time", "reach_not_recorded": "by a target or stop (minute reached not recorded)", "older_trade": "from an earlier trade",
               "delayed": "later than planned", "settlement": "settled at expiration", "unavailable": "no exit price"}
EXIT_ORDER = ("unavailable", "settlement", "delayed", "older_trade", "reach_not_recorded", "on_time")
# the rule that closed a trade, when it was a price rule: an exit "on time" is then on the minute the rule fired, not at a planned
# clock time, and the note says which rule it was (users read "Closed at the planned time" on a stopped trade as false: A3)
RULE_EXITS = {"profit_target": "the plan's profit target", "stop_loss": "the plan's stop", "trailing_stop": "the plan's trailing stop",
              "underlying_up": "the plan's exit on a rise of the underlying", "underlying_down": "the plan's exit on a fall of the underlying",
              "daily_loss_limit": "the plan's daily loss limit"}
# the rules of a plan that the engine evaluates as one expression and records as "custom_exit": the label each carries there, and its reason
PLAN_EXITS = {"time": "time_exit", "underlying_up": "underlying_up", "underlying_down": "underlying_down"}
SMALL_SAMPLE = 30
# ONE cutoff for every sentence that names a year's rate (a year range, a best or worst year): the analysis used 5, the page 20 and
# the short view 30, so the same result named three different ranges (users_r2 A3). The page and the result module import this.
YEAR_MIN_SESSIONS = 20
OTHER_ENOUGH = 100    # a comparison group smaller than this is called small, and no conclusion is drawn from it
ORDINALS = ("first", "second", "third", "fourth", "fifth")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
NOT_A_PROMISE = {"id": "not_an_edge", "tone": "plain", "title": "The past is not a promise",
                 "text": "This is what happened over the tested period. "
                         "A past result is not evidence that the rule will make money in future.",
                 "numbers": {}}
NOT_A_PROMISE_STUDY = {"id": "not_an_edge", "tone": "plain", "title": "The past is not a promise",
                       "text": "This is what happened over the sessions counted. "
                               "A share counted in the past is not evidence that it will hold in future.",
                       "numbers": {}}


# ----------------------------------------------------------------------------- words for numbers
def money(x: float) -> str:
    """Dollars to the cent: $1,234.50, -$80.77."""
    x = round(float(x), 2)
    if x == 0:
        return "$0.00"
    return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"


def pct(x: float | None, digits: int = 1) -> str:
    if x is None:
        return "n/a"
    s = f"{float(x):.{digits}f}%"
    return s.lstrip("-") if not any(c in "123456789" for c in s) else s


def day_words(d: str | None) -> str:
    """2024-01-18 as "18 Jan 2024"."""
    if not d:
        return "an unknown day"
    try:
        x = date.fromisoformat(str(d)[:10])
    except ValueError:
        return str(d)
    return f"{x.day} {MONTHS[x.month - 1]} {x.year}"


def times_in_100(p: float | None) -> str:
    """A p-value as "about N times in 100"."""
    if p is None:
        return "an unknown number of times"
    n = round(100 * float(p))
    if n < 1:
        return "fewer than 1 time in 100"
    if n >= 100:
        return "nearly every time"
    return "about once in 100" if n == 1 else f"about {n} times in 100"


def confirmed(record: dict) -> bool:
    return isinstance(record, dict) and record.get("status") == "confirmed"


def no_result(record: dict) -> bool:
    """A run that every check passed in which nothing qualified (status "empty": a backtest with no trade, every entry moment
    skipped with a reason, or a study that selected no session). It is a confirmed answer of "none", not a withheld result: the
    result page and the answer say so, with the reasons the moments were skipped (users r1 #297)."""
    return (isinstance(record, dict) and record.get("status") == "empty"
            and (record.get("check") or {}).get("agree") is not False
            and not any(isinstance(c, dict) and c.get("ok") is False for c in (record.get("check") or {}).get("checks") or []))


def open_positions(record: dict) -> int:
    """How many positions a backtest opened that have no exit price, because the stored prices end before they could be closed: in none of the
    figures. From the record's own list, or from its count where the list was left out."""
    own = record.get("_unresolved")
    if isinstance(own, list):
        return sum(1 for t in own if isinstance(t, dict))
    return int(_num(((record.get("figures") or {}).get("exit_kinds") or {}).get("unavailable")) or 0)


def opened_words(n: int, more: bool = False) -> str:
    """"1 position was opened and has no exit price, because its stored prices end before it could be closed" (`more`: "1 more position ...")."""
    return (f"{n:,}{' more' if more else ''} position{'' if n == 1 else 's'} {'was' if n == 1 else 'were'} opened and {'has' if n == 1 else 'have'} no exit price, because "
            f"{'its' if n == 1 else 'their'} stored prices end before {'it' if n == 1 else 'they'} could be closed")


def open_cash_words(record: dict) -> str:
    """The money that went into or came out of the positions without an exit price at their entry: " To open it, $350.00 was paid.", or ""."""
    cash = [c for c in (_num(t.get("entry_cash")) for t in record.get("_unresolved") or [] if isinstance(t, dict)) if c]
    paid, taken = -sum(c for c in cash if c < 0), sum(c for c in cash if c > 0)
    said = " and ".join(f"{money(x)} was {w}" for x, w in ((paid, "paid"), (taken, "taken in")) if x)
    return f" To open {'it' if len(cash) == 1 else 'them'}, {said}." if said else ""


def open_positions_finding(record: dict) -> dict | None:
    """The positions without an exit price beside the trades of a result (V14, defect A7: neither the headline nor the findings said it)."""
    n = open_positions(record)
    if not n:
        return None
    days = sorted(str(t.get("entry_date"))[:10] for t in record.get("_unresolved") or [] if isinstance(t, dict) and t.get("entry_date"))
    when = "" if not days else f" ({'entered' if n == 1 else 'the first entered'} {day_words(days[0])})"
    return _finding("no_exit_price", "caution", "Positions without an exit price",
                    f"{opened_words(n, more=True)}{when}. {'It is' if n == 1 else 'They are'} in none of the figures: what became of {'it' if n == 1 else 'them'} is not known."
                    + open_cash_words(record), {"positions": n, "first_entry_date": days[0] if days else None})


def skipped_words(record: dict) -> str:
    """Why the entry moments of a backtest gave no trade, from the record's own counts: "all 16 entry moments were skipped:
    16 because the chosen contract had not traded in the five minutes before the entry". "" when nothing was counted. A position that was
    opened and never closed is no skipped moment (V14): it is said first, and the others are counted without it."""
    ent = record.get("entries") or {}
    sk = [s for s in ent.get("skipped") or [] if isinstance(s, dict) and s.get("reason") and int(s.get("count") or 0) > 0]
    n = int(ent.get("moments") or 0)
    if not n:
        return "no session met the entry conditions" if ent.get("sessions_meeting_conditions") == 0 else ""
    opened = open_positions(record)
    left = n - opened
    head = "its only entry moment was skipped" if n == 1 else f"all {n:,} entry moments were skipped"
    if opened:
        if left <= 0:
            return opened_words(opened)
        head = f"{opened_words(opened)}; the other {f'{left:,} entry moments were' if left > 1 else 'entry moment was'} skipped"
    if not sk:
        return head
    sk.sort(key=lambda s: -int(s.get("count") or 0))
    return head + ": " + "; ".join(f"{int(s['count']):,} because {s['reason']}" for s in sk[:3]) + ("; and others" if len(sk) > 3 else "")


def _no_result_insight(record: dict) -> dict:
    if record.get("kind") == "backtest":
        why, opened = skipped_words(record), open_positions(record)
        text = (f"No {'position was closed' if opened else 'trade was made'}, so there is no profit or loss to judge" + (f": {why}." if why else ".")
                + (open_cash_words(record) if opened else ""))
        return {"findings": [_finding("no_trades", "caution", "No position was closed" if opened else "No trade was made", text,
                                      {"trades": 0, "moments": (record.get("entries") or {}).get("moments"), **({"without_an_exit_price": opened} if opened else {})})]}
    return {"findings": [_finding("no_sessions", "caution", "No session was selected",
                                  "No session met the conditions, so there is nothing to measure.", {"selected": 0})]}


def _num(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


# ----------------------------------------------------------------------------- one trade
def trade_slippage(trade: dict) -> float:
    """The slippage of a trade as the record's figures and headline count it (plan.backtest._leg_slippage: each fill's distance
    from the price it was taken from, the print, or the ask when buying and the bid when selling). The engine's own trade
    `slippage` measures a quote leg from the MIDDLE of the quote, half the spread included, which gave one result two cost
    totals. A trade whose legs do not carry their fills (older records) keeps its stored figure; for trade prints the two agree.
    Shares are bought and sold at the price of the minute and add nothing here (V14: they were taken for a leg without its fills, and a
    covered call on end-of-day quotes went back to the engine's figure)."""
    legs = [l for l in trade.get("legs") or [] if isinstance(l, dict) and l.get("kind") != "stock"]
    opts = [l for l in legs if l.get("kind") == "option"]
    if not opts or any(l.get("entry_price") is None for l in opts) or len(opts) != len(legs):
        return float(trade.get("slippage") or 0)
    from strata.plan.backtest import _leg_slippage
    return sum(_leg_slippage(l) for l in opts)


def slippage_per_share(trades: list[dict]) -> float | None:
    """The slippage charged per share of every option fill, averaged over the fills (the same distances as `trade_slippage`:
    each fill against the print, or the ask when buying and the bid when selling). None without a fill that says its price."""
    dollars = shares = 0.0
    for t in trades:
        for l in t.get("legs") or []:
            if not isinstance(l, dict) or l.get("kind") != "option":
                continue
            n, mult, buy = float(l.get("contracts") or 0), float(l.get("multiplier") or 100), l.get("side") == "buy"
            if l.get("price_source") == "trade_print":
                ref_in, ref_out = l.get("entry_print"), l.get("exit_print")
            else:
                ref_in, ref_out = (l.get("entry_ask") if buy else l.get("entry_bid")), (l.get("exit_bid") if buy else l.get("exit_ask"))
            fills = [(l.get("entry_price"), ref_in)]
            if (l.get("exit_reason") or "") not in SETTLED:
                fills.append((l.get("exit_price"), ref_out))
            for got, ref in fills:
                if _num(got) is not None and _num(ref) is not None and n > 0:
                    dollars += abs(float(got) - float(ref)) * n * mult
                    shares += n * mult
    return dollars / shares if shares else None


def slippage_charged(record: dict, trades: list[dict]) -> dict | None:
    """The average slippage charged per option share on the fills: the engine's own figure (`figures.fill_slippage_per_share`,
    engine 7.2.3: entry and exit fills, settlements excluded) when the record holds it, else worked out from the legs (older
    records). {dollars, cents, dollars_a_contract, basis} or None."""
    eng = _num((record.get("figures") or {}).get("fill_slippage_per_share"))
    per, basis = (eng, "engine") if eng is not None else (slippage_per_share(trades), "legs")
    if per is None:
        return None
    return {"dollars": round(per, 6), "cents": round(100 * per, 3), "dollars_a_contract": round(100 * per, 4), "basis": basis}


def sub_tick_slippage(trades: list[dict], record: dict | None = None, break_even_percent: float | None = None) -> dict | None:
    """A finding when the slippage charged averaged more than nothing but less than one cent a share: options trade in steps of
    a cent, so a fill cannot be that close to the recorded price (lead's decision on rank 14: shown, the default unchanged). The
    figure in cents, and the slippage at which the trades would have made nothing beside it when that was worked out."""
    s = slippage_charged(record or {}, trades)
    per = s["dollars"] if s else None
    if per is None or not 0 < per < 0.01:
        return None
    be = (f" The slippage at which these trades would have made nothing is about {break_even_percent:.1f}% of each price." if break_even_percent is not None
          else " See the break-even cost below.")
    return _finding("slippage_under_a_tick", "caution", "Slippage smaller than a tick",
                    f"The slippage charged averaged ${per:.3f} a share (${100 * per:.2f} a contract of 100 shares), less than the one-cent tick "
                    f"these options trade in ({100 * per:.2f} of a cent a share); real fills are usually worse.{be}",
                    {"slippage_per_share": round(per, 5), "slippage_cents_per_share": round(100 * per, 2), "slippage_per_contract": round(100 * per, 4),
                     "slippage_break_even_percent": break_even_percent, "basis": s["basis"]})


def fills_under_a_cent(record: dict, trades: list[dict]) -> dict | None:
    """The fills with less than a cent of slippage, and what the trades make with a cent on each (V15). Read from the trades, so an older result
    says it too; the plan's own arithmetic stays the result."""
    from types import SimpleNamespace

    from strata.plan import backtest as B
    c = (record.get("plan") or {}).get("costs")
    if not isinstance(c, dict) or record.get("asset_class") == "future" or any(_num(t.get("pnl")) is None for t in trades):
        return None
    f = B.thin_fills(SimpleNamespace(slippage_percent=_num(c.get("slippage_percent")), slippage_dollars=_num(c.get("slippage_dollars"))), trades)
    said = B.thin_words({**f, "net_pnl": sum(float(t["pnl"]) for t in trades)}, c)
    return _finding("fills_under_a_cent", "caution", "Fills with less than a cent of slippage", said, f) if said else None


PRICE_RULE_WORDS = {"stop_loss": "stop", "profit_target": "target", "trailing_stop": "trailing stop"}


def late_exit(trade: dict) -> dict | None:
    """A target, stop or trailing stop carried out later than the minute its condition was met on the legs' last known prices,
    because a leg had no recent trade (engine 7.2.3, the trade's `price_exit`). None for every other trade and for records made
    before 7.2.3 (they do not hold it; nothing is guessed). Users r1 A2: such a stop was labelled "at the planned time"."""
    pe = trade.get("price_exit")
    if not isinstance(pe, dict) or not pe.get("late"):
        return None
    on = trade.get("entry_date")
    reached, out = _num(pe.get("condition_ts")), _num(pe.get("carried_out_ts"))
    if out is None:
        out = _num(trade.get("exit_ts"))
    reached_at = _clock(reached, on)
    reached_day = datetime.fromtimestamp(int(reached), NY).date().isoformat() if reached is not None else None
    out_at = _clock(out, reached_day)
    wait = _num(pe.get("late_seconds"))
    if wait is None and reached is not None and out is not None:
        wait = max(0.0, out - reached)
    mins = int(round((wait or 0) / 60))
    legs = [str(x) for x in pe.get("waited_for") or []]
    rule = PRICE_RULE_WORDS.get(str(pe.get("reason") or trade.get("exit_reason") or ""), "price rule")
    who = " and ".join(legs) if legs else "a leg"
    later = (f"{mins} minute{'' if mins == 1 else 's'} later" if out_at and ":" in out_at and " " not in out_at else f"later, {out_at}" if out_at else "later")
    settled = exit_kind(trade)[0] == "settlement"  # the leg never traded again: the position was settled at expiration, not filled
    if settled:
        words = f"reached {reached_at or 'earlier'}; the {who} did not trade again, so it was settled at expiration"
    else:
        words = f"reached {reached_at}, carried out {later}: the {who} had not traded" if reached_at else f"carried out later: the {who} had not traded"
    beyond = _num(pe.get("beyond_level_dollars"))
    return {"reason": pe.get("reason") or trade.get("exit_reason"), "rule": rule, "reached_time": reached_at, "carried_out_time": out_at,
            "minutes_later": mins, "waited_for": legs, "beyond_level_dollars": round(beyond, 2) if beyond is not None and rule == "stop" else None,
            "settled": settled, "words": words}


UNRECORDED_REACH = "whether its level was reached earlier is not recorded before engine 7.2.3"


def reach_not_recorded(trade: dict) -> bool:
    """A target, stop or trailing stop of a record made before engine 7.2.3 (no `price_exit`, no `trigger_basis` "recorded"). Those
    engines also held a price exit while a leg had no recent trade, but did not record the minute its level was reached, so the
    exit is never called "on time" nor said to have "fired" at the fill minute (review 2, R2-3): only when it was carried out."""
    return (str(trade.get("exit_reason") or "") in PRICE_RULE_WORDS and not isinstance(trade.get("price_exit"), dict)
            and trade.get("trigger_basis") != "recorded")


def _when(x) -> float | None:
    """Unix seconds from a number or an ISO time (a naive one is New York time); None when it is neither."""
    v = _num(x)
    if v is not None or not isinstance(x, str) or not x:
        return v
    try:
        d = datetime.fromisoformat(x.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=NY)).timestamp()


def unfilled_exit(trade: dict) -> dict | None:
    """A target, stop or trailing stop whose condition was met on the legs' last known prices but that was never carried out,
    because a leg had no recent trade while the condition stood and the trade ended by another rule or by settlement (engine
    7.2.4, the trade's `price_exit_unfilled`; review 2, E2-4). None when the trade does not hold it (every record made before
    7.2.4: not recorded, nothing is guessed)."""
    pu = trade.get("price_exit_unfilled")
    if not isinstance(pu, dict):
        return None
    reason = str(pu.get("reason") or "")
    rule = PRICE_RULE_WORDS.get(reason, "price rule")
    reached = _clock(_when(pu.get("condition_ts")), trade.get("entry_date"))
    closed = _clock(_num(trade.get("exit_ts")), trade.get("entry_date"))
    legs = [str(x) for x in pu.get("waited_for") or []]
    who = " and ".join(legs) if legs else "a leg"
    beyond = _num(pu.get("beyond_level_dollars")) if rule == "stop" else None
    words = (f"{rule} reached {reached or 'earlier'} on last known prices, never carried out (the {who} had no recent trade while it "
             f"stood)" + (f"; closed at {closed}" if closed else ""))
    return {"reason": reason, "rule": rule, "reached_time": reached, "closed_time": closed, "waited_for": legs,
            "level_pnl": _num(pu.get("level_pnl")), "beyond_level_dollars": round(beyond, 2) if beyond is not None else None, "words": words}


BEYOND_CENT = 0.005   # a fill past the maximum loss by less than half a cent is rounding of the stored prices, not a fill past it


def beyond_max_loss(trade: dict) -> dict | None:
    """A trade closed at prices past its own maximum loss (users_r2 A13): {"beyond_dollars", "max_loss", "exit_debit_per_share",
    "width"} or None. Before commissions, a defined-risk position can lose at most its maximum loss; a close that lost more was
    priced from legs' recorded trades that were not simultaneous (and the slippage charged on each), a price no single order for
    the whole position could have had. The fill is NOT changed or capped here: the trade is said and counted as it was recorded.
    A settlement is left out (it cannot pass the maximum loss; the audit fails a record where it does)."""
    ml, gross = _num(trade.get("max_loss")), _num(trade.get("gross_pnl"))
    if gross is None and _num(trade.get("pnl")) is not None:
        gross = float(trade["pnl"]) + float(_num(trade.get("commissions")) or 0.0)
    if ml is None or ml <= 0 or gross is None or str(trade.get("exit_reason") or "") in SETTLED:
        return None
    beyond = -gross - ml
    if beyond <= BEYOND_CENT:
        return None
    out = {"beyond_dollars": round(beyond, 2), "max_loss": round(ml, 2), "exit_debit_per_share": None, "width": None}
    units, cash_in, cash_out = _num(trade.get("units")) or 1.0, _num(trade.get("entry_cash")), _num(trade.get("exit_cash"))
    mults = {float(l.get("multiplier") or 100) for l in trade.get("legs") or [] if isinstance(l, dict) and l.get("kind", "option") == "option"}
    if trade.get("credit") and cash_in is not None and cash_out is not None and cash_out < 0 and len(mults) == 1:
        per = mults.pop() * units
        # a credit position's maximum loss is its width less the credit: the width per share is (max_loss + credit) / shares
        out["exit_debit_per_share"], out["width"] = round(-cash_out / per, 4), round((ml + cash_in) / per, 2)
    return out


def beyond_max_gain(trade: dict) -> dict | None:
    """The other side of `beyond_max_loss`, by the same rule (V15): a trade closed at prices that add up to more than its position can ever be
    worth. {"beyond_dollars", "max_gain", "counted"}: engine 7.4.0 leaves the rest out of the trade's result (`gain_past_most`); a record made
    before it `counted` it."""
    most, gross, over = _num(trade.get("max_profit")), _num(trade.get("gross_pnl")), _num(trade.get("gain_past_most"))
    if gross is None and _num(trade.get("pnl")) is not None:
        gross = float(trade["pnl"]) + float(_num(trade.get("commissions")) or 0.0)
    legs = [l for l in trade.get("legs") or [] if isinstance(l, dict)]
    if most is None or gross is None or any(str(x.get("exit_reason") or "") in SETTLED for x in (trade, *legs)):
        return None
    counted = over is None
    if counted:  # as the engine does it now: all legs closed at one moment, before their one expiration
        if len({l.get("exit_ts") for l in legs}) > 1 or len({l.get("expiration") for l in legs if l.get("kind", "option") == "option"}) != 1:
            return None
        over = gross - most
    return {"beyond_dollars": round(over, 2), "max_gain": round(most, 2), "counted": counted} if over > BEYOND_CENT else None


def _beyond_gain_words(b: dict) -> str:
    return (f"closed at prices {money(b['beyond_dollars'])} past its maximum gain of {money(b['max_gain'])} before commissions, "
            + ("which are counted here" if b["counted"] else "which are left out"))


BESIDE_SETTLEMENT = "options were settled at the official close and {} shares sold at the last minute's price"


def sold_beside_settlement(trade: dict) -> bool:
    """A position closed "at the close" of its expiration day: the options settled, and the shares sold in the last minute. The official close
    is a few cents away from that price, so the two together can lose a little more than one price at expiration allows."""
    legs = [l for l in trade.get("legs") or [] if isinstance(l, dict)]
    opts = [l for l in legs if l.get("kind", "option") == "option"]
    return bool(opts) and all(l.get("exit_reason") in SETTLED for l in opts) and any(l.get("kind") == "stock" and l.get("exit_reason") not in (*SETTLED, "expiration") for l in legs)


def why_beyond(trades: list[dict], closed_early: str) -> str:
    """Why these trades could lose more than their maximum at expiration: `closed_early`, the sentence for those closed before it, and the one for those
    whose shares were sold beside a settlement."""
    apart = sum(sold_beside_settlement(t) for t in trades)
    if not apart:
        return closed_early
    if apart == len(trades):
        its = "its" if apart == 1 else "their"
        return f"{its} {BESIDE_SETTLEMENT.format(its)}"
    return f"{closed_early}; of {apart:,} of them the {BESIDE_SETTLEMENT.format('the')}"


def _beyond_words(b: dict) -> str:
    """'bought back for $5.12 a share on a $5.00-wide spread, $11.57 past its maximum loss of $278.53 before commissions', or
    'closed $11.57 past its maximum loss of $278.53 before commissions' when the width is not known."""
    if b.get("width") and b.get("exit_debit_per_share") is not None and b["exit_debit_per_share"] > b["width"]:
        return (f"bought back for ${b['exit_debit_per_share']:,.2f} a share on a ${b['width']:,.2f}-wide spread, "
                f"{money(b['beyond_dollars'])} past its maximum loss of {money(b['max_loss'])} before commissions")
    return f"closed {money(b['beyond_dollars'])} past its maximum loss of {money(b['max_loss'])} before commissions"


def exit_rule(trade: dict) -> str:
    """The rule that closed a trade: the `exit_reason` of its record, and for the rules of a plan that the engine evaluates as one expression
    ("custom_exit": a clock time on a later session, a move of the underlying) the one whose condition was met, by the label at the start of
    its text in `exit_explain`. The one place that is read (V14, defect A10: the pages called these exits "custom exit")."""
    r = str(trade.get("exit_reason") or "")
    if r == "custom_exit":
        for e in trade.get("exit_explain") or []:
            label = str(e.get("text") or "").split(":", 1)[0].strip() if isinstance(e, dict) else ""
            if label in PLAN_EXITS:
                return PLAN_EXITS[label]
    return r


def exit_words(trade: dict) -> str:
    """The trade's exit in a few words, the rule first and then how it was carried out: "stop, reached 13:43, carried out 11 minutes
    later: the 575 put had not traded", "profit target, on time". What a trade table prints; the page derives nothing."""
    from strata.plan.library import EXIT_REASON_LABELS  # the labels of exit_reasons, so a row and the filter say the same
    r = exit_rule(trade)
    rule = EXIT_REASON_LABELS.get(r, r.replace("_", " ") or "not recorded")
    le = late_exit(trade)
    if le:  # the price rule whose level was reached names it, also when the position ended in a settlement (exit_reason "expiration")
        return f"{EXIT_REASON_LABELS.get(str(le['reason']), le['rule'])}, {le['words']}"
    kind, label = exit_kind(trade)
    if kind == "reach_not_recorded":
        at = _clock(_num(trade.get("exit_ts")), trade.get("entry_date"))
        words = f"{rule}, carried out{f' {at}' if at else ''} ({UNRECORDED_REACH})"
    elif kind == "settlement" and r in SETTLED:
        words = rule
    else:
        words = f"{rule}, {label}"
    ue = unfilled_exit(trade)  # a stop or target reached and never carried out comes first: the trade then ended another way
    words = f"{ue['words']} ({words})" if ue else words
    b, g = beyond_max_loss(trade), beyond_max_gain(trade)  # said on the row; the loss is never capped (users_r2 A13)
    return f"{words}; {_beyond_words(b)}" if b else f"{words}; {_beyond_gain_words(g)}" if g else words


def late_exits_finding(record: dict) -> dict | None:
    """"What to be careful about": how many targets and stops were carried out later than the minute their level was reached, the
    median and the longest wait, and the loss beyond the stop levels (engine 7.2.3, `figures.late_price_exits`). Nothing for a
    record made before 7.2.3 (`recorded` false means not known, not none) or when none was late."""
    lp = (record.get("figures") or {}).get("late_price_exits")
    never = _num((lp or {}).get("never_carried_out")) if isinstance(lp, dict) else None  # engine 7.2.4; absent before: not recorded
    if not isinstance(lp, dict) or not lp.get("recorded") or not (lp.get("count") or never):
        return None
    if not lp.get("count"):  # none carried out late, but some reached and never carried out
        return _finding("late_price_exits", "caution", "Targets and stops carried out late", _never_words(record, lp, more=False).lstrip(), dict(lp))
    ex = lp.get("example") or {}
    n, of = int(lp["count"]), int(lp.get("price_exits") or 0)
    text = (f"{n:,} of the {of:,} target{'s' if of != 1 else ''} and stops were carried out later than the minute their level was "
            "reached on the legs' last known prices, because a leg had not traded in the five minutes before (a price exit is carried out "
            f"only when every leg has a recent trade): median wait {_num(lp.get('median_wait_minutes')) or 0:g} minutes, longest "
            f"{_num(lp.get('longest_wait_minutes')) or 0:g} minutes"
            + (f"; the longest was the trade entered {day_words(str(ex['entry_date']))}, waiting for the {' and '.join(ex.get('waited_for') or ['a leg'])}"
               if ex.get("entry_date") else "") + ".")
    st = int(lp.get("stops") or 0)
    if st:
        text += (f" The {st:,} late stop{'s' if st != 1 else ''} lost {money(float(lp.get('loss_beyond_stop_dollars') or 0))} more than "
                 f"{'their' if st != 1 else 'its'} stop level{'s' if st != 1 else ''} (at recorded prices).")
    text += " These trades are as the stored prices allow: no price is invented for a leg that did not trade."
    if never:
        text += _never_words(record, lp)
    return _finding("late_price_exits", "caution", "Targets and stops carried out late", text, dict(lp))


def beyond_max_loss_finding(trades: list[dict]) -> dict | None:
    """The trades closed at prices past their maximum loss, counted with their dollars (users_r2 A13). None when there are none.
    The figures include them as recorded: nothing is capped or rounded, and the finding says how much they weigh."""
    hit = [(t, b) for t in trades for b in [beyond_max_loss(t)] if b]
    if not hit:
        return None
    total = sum(b["beyond_dollars"] for _, b in hit)
    worst_t, worst = max(hit, key=lambda x: x[1]["beyond_dollars"])
    wide = sum(1 for _, b in hit if b.get("width") and b.get("exit_debit_per_share") is not None and b["exit_debit_per_share"] > b["width"])
    n = len(hit)
    text = (f"{n:,} of the {len(trades):,} trade{'s' if len(trades) != 1 else ''} {'was' if n == 1 else 'were'} closed at prices past "
            f"{'its' if n == 1 else 'their'} maximum loss, {money(total)} beyond it in all before commissions"
            + (f" ({wide:,} bought back for more than the spread's width)" if wide else "")
            + f"; the largest was the trade entered {day_words(str(worst_t.get('entry_date')))}, {_beyond_words(worst)}. "
            "A defined-risk position cannot lose more than its maximum loss as one order: "
            + why_beyond([t for t, _b in hit], "these closes were priced from the legs' recorded trades, which were not at the same moment, with slippage charged on each leg")
            + ". They are in every figure as recorded (no fill is capped or changed): together they lost that much more than the positions' own maximum losses allow.")
    return _finding("beyond_max_loss", "caution", "Closes priced past the maximum loss", text,
                    {"trades": n, "of": len(trades), "beyond_dollars": round(total, 2), "beyond_width": wide,
                     "largest": {"trade": worst_t.get("id"), "entry_date": worst_t.get("entry_date"), **worst}})


def beyond_max_gain_finding(trades: list[dict]) -> dict | None:
    """The trades closed at prices past the most their position can make, with what that comes to and whether the figures hold it (V15)."""
    hit = [(t, b) for t in trades for b in [beyond_max_gain(t)] if b]
    if not hit:
        return None
    total, n, counted = sum(b["beyond_dollars"] for _, b in hit), len(hit), any(b["counted"] for _, b in hit)
    worst_t, worst = max(hit, key=lambda x: x[1]["beyond_dollars"])
    text = (f"{n:,} of the {len(trades):,} trade{'s' if len(trades) != 1 else ''} {'was' if n == 1 else 'were'} closed at prices past "
            f"{'its' if n == 1 else 'their'} maximum gain, {money(total)} beyond it in all before commissions; the largest was the trade entered "
            f"{day_words(str(worst_t.get('entry_date')))}, {_beyond_gain_words(worst)}. The legs' recorded trades were not made at the same moment, and no order for the whole position "
            "could have had that price. " + ("This older result counts that money as gained; a new run leaves it out." if counted else
                                             "That money is in no figure here. Losses past a maximum loss are counted in full, so of each the less flattering figure is kept."))
    return _finding("beyond_max_gain", "caution", "Closes priced past the maximum gain", text,
                    {"trades": n, "of": len(trades), "beyond_dollars": round(total, 2), "counted": counted, "largest": {"trade": worst_t.get("id"), "entry_date": worst_t.get("entry_date"), **worst}})


FAR_LARGER = 3.0  # times the median number of units of a backtest's trades


def outsized_finding(trades: list[dict]) -> dict | None:
    """The trades whose size was more than FAR_LARGER times the usual one of this backtest (V14, defect A3), what they made, and the
    result without them. A size worked out from the risk of one unit is as large as that risk is small, and the risk is the
    difference of prices recorded at different moments: one such trade can carry the result."""
    sized = [t for t in trades if int(t.get("units") or 0) > 0]
    if len(sized) < 3:
        return None
    usual = statistics.median(int(t["units"]) for t in sized)
    big = [t for t in sized if int(t["units"]) > FAR_LARGER * usual]
    if not big:
        return None
    top = max(big, key=lambda t: int(t["units"]))
    ages = [a for a in (_num(l.get("entry_print_age_seconds")) for l in top.get("legs") or [] if isinstance(l, dict)) if a is not None]
    apart = int(max(ages) - min(ages)) if len(ages) > 1 else 0
    made, k, n = sum(float(t.get("pnl") or 0) for t in big), len(big), len(trades)
    left = sum(float(t.get("pnl") or 0) for t in trades) - made
    head = f"{k:,} of the {n:,} trades {'was' if k == 1 else 'were'} more than three times the usual size of this test ({usual:g} unit{'' if usual == 1 else 's'}, the median)"
    text = head + (f": the one entered {day_words(str(top.get('entry_date')))} had {int(top['units']):,} units." if k == 1 else
                   f"; the largest, entered {day_words(str(top.get('entry_date')))}, had {int(top['units']):,} units.")
    if apart >= 60:
        text += (f" Its options last traded {_span(apart)} apart, so the price its size was worked out from may never have existed.")
    text += f" {'It' if k == 1 else 'Together they'} {'made ' + money(made) if made >= 0 else 'lost ' + money(-made)}; without {'it' if k == 1 else 'them'} the result would be {money(left)}."
    return _finding("outsized_trades", "caution", "One trade far larger than the rest" if k == 1 else "Some trades far larger than the rest", text,
                    {"trades": k, "of": n, "median_units": usual, "largest_units": int(top["units"]), "largest_entry_date": str(top.get("entry_date"))[:10],
                     "largest_trades_apart_seconds": apart, "pnl": round(made, 2), "without_them": round(left, 2)})


def _never_words(record: dict, lp: dict, more: bool = True) -> str:
    """The targets and stops reached on the legs' last known prices and never carried out (engine 7.2.4: `never_carried_out`,
    `never_carried_out_stops`, `never_carried_out_beyond_stop_dollars` of `figures.late_price_exits`, and each trade's
    `price_exit_unfilled`; review 2, E2-4): how many, how many were stops, how those trades ended, the dollars beyond the stop
    levels. Called only when the count is above zero; a record without the keys gets nothing (not recorded is not none)."""
    from strata.plan.library import EXIT_REASON_LABELS
    n = int(_num(lp.get("never_carried_out")) or 0)
    st = int(_num(lp.get("never_carried_out_stops")) or 0)
    other = n - st
    parts = ([f"{st:,} stop{'s' if st != 1 else ''}"] if st else []) + ([f"{other:,} target{'s' if other != 1 else ''} or trailing stop{'s' if other != 1 else ''}"] if other else [])
    text = (f" {n:,}{' more' if more else ''} target{'s' if n != 1 else ''} or stop{'s' if n != 1 else ''} {'was' if n == 1 else 'were'} reached on the legs' last known prices and never carried out ({' and '.join(parts)}), "
            "because a leg had no recent trade while the level stood")
    ended: dict = defaultdict(int)
    for t in _trades(record):
        if isinstance(t.get("price_exit_unfilled"), dict):
            r = exit_rule(t)
            ended[EXIT_REASON_LABELS.get(r, r.replace("_", " ") or "not recorded")] += 1
    if ended:
        text += ": " + ("the trade ended by " if n == 1 else "the trades ended by ") + ", ".join(
            f"{k} ({c:,})" for k, c in sorted(ended.items(), key=lambda kv: (-kv[1], kv[0])))
    text += "."
    if st:
        beyond = _num(lp.get("never_carried_out_beyond_stop_dollars"))
        if beyond is not None:
            text += (f" The {'trade' if st == 1 else 'trades'} whose stop was never carried out ended {money(beyond)} beyond "
                     f"{'its stop level' if st == 1 else 'their stop levels'} (at recorded prices).")
    return text


TRIGGER_BASIS_WORDS = "Targets and stops are checked on recorded prices; slippage is charged on the fills."


def trigger_basis_words(record: dict) -> str | None:
    """The trigger basis a page states (lead's decision on rank 1): from the record's `figures.trigger_basis`; None for a record made
    before engine 7.2.3, which does not say (those checked targets and stops on prices after slippage: plan/affected.py marks them)."""
    tb = (record.get("figures") or {}).get("trigger_basis")
    if tb == "recorded":
        return TRIGGER_BASIS_WORDS.replace("recorded prices", "the modeled prices" if modeled(record) else "recorded prices")
    if tb == "mixed":
        return ("Some trades of this record checked targets and stops on recorded prices and others on prices after slippage; "
                "running it again checks all of them on recorded prices.")
    return None


def other_costs(record: dict) -> tuple[str, str] | None:
    """What other costs would change beside what each fill paid, and why (V14, defect A13): then what the trades made before costs is not what a
    run without costs would make. None when the same trades would be made in the same sizes."""
    from strata.plan.compare import _skipped_for_money  # imported here: compare -> insight
    plan = record.get("plan") or {}
    if ((plan.get("size") or {}).get("type") or "contracts") != "contracts":
        return "the trades would have other sizes, and the budget would pay for more or fewer of them", "the number of contracts is worked out from a budget"
    if (plan.get("account") or {}).get("daily_loss_limit") is not None:
        return "some trades could be different", "the daily loss limit counts money after costs"
    if _skipped_for_money(record):
        return "some trades could be different", "the account could not pay for every entry"
    return None


def before_costs(trade: dict) -> float:
    """What a trade made at the recorded prices: its net profit with its commissions and slippage added back."""
    return float(trade.get("pnl") or 0) + float(trade.get("commissions") or 0) + trade_slippage(trade)


def exit_kind(trade: dict) -> tuple[str, str]:
    """How a trade was closed (CONTRACT E): unavailable, settlement, delayed, older_trade, reach_not_recorded or on_time, with its plain
    label. A kind the trade carries itself (later engine versions) is used as it is, but for one: what an engine before 7.2.3 called on time
    was a target or stop whose level may have been reached earlier (see reach_not_recorded), and then on time is not known."""
    own = trade.get("exit_kind")
    if own == "on_time" and reach_not_recorded(trade):
        own = "reach_not_recorded"
    if own in EXIT_LABELS:
        return own, EXIT_LABELS[own]
    flags = set(trade.get("flags") or [])
    legs = [l for l in trade.get("legs") or [] if isinstance(l, dict)]
    if flags & {"closed_at_last_known_quote", "unfilled_at_end"}:
        k = "unavailable"
    elif any(l.get("exit_basis") or (l.get("exit_reason") or "") in SETTLED for l in legs):
        k = "settlement"
    elif "deferred_exit" in flags or (_num(trade.get("exit_delay_seconds")) or 0) > 0:
        k = "delayed"
    elif "exit_at_last_session_price" in flags:
        k = "older_trade"
    else:
        k = "reach_not_recorded" if reach_not_recorded(trade) else "on_time"
    return k, EXIT_LABELS[k]


def _clock(ts, on: str | None) -> str | None:
    """Unix seconds as HH:MM New York, with the day in front ("5 Feb 2024 09:31") when it is not the day `on`."""
    t = _num(ts)
    if t is None:
        return None
    d = datetime.fromtimestamp(int(t), NY)
    hm = f"{d.hour:02d}:{d.minute:02d}"
    return hm if on and d.date().isoformat() == str(on)[:10] else f"{day_words(d.date().isoformat())} {hm}"


def _span(seconds: float) -> str:
    """A length of time in plain words: "1 minute", "9 minutes", "2 hours 5 minutes"."""
    m = int(round(seconds / 60))
    if m < 60:
        return f"{m} minute{'' if m == 1 else 's'}"
    h, r = divmod(m, 60)
    return f"{h} hour{'' if h == 1 else 's'}" + (f" {r} minute{'' if r == 1 else 's'}" if r else "")


def _sessions_words(n: int) -> str:
    return "the next session" if n == 1 else f"{n} sessions later"


def closed_late(trade: dict) -> bool:
    """An exit "from an earlier trade" that was NOT made at the planned time: no recent trade was recorded then or later in the
    session, so the position was closed at the session's close at the contract's last trade of the day."""
    if exit_kind(trade)[0] != "older_trade":
        return False
    asked, filled = _num(trade.get("exit_requested_ts")), _num(trade.get("exit_ts"))
    delay = max(0.0, filled - asked) if asked is not None and filled is not None else (_num(trade.get("exit_delay_seconds")) or 0)
    return delay > 0 or "exit_at_last_session_price" in set(trade.get("flags") or [])


def settled_as_planned(trade: dict) -> bool:
    """A settlement at expiration that is what the plan says: the position was held to expiration, or its exit was due at the
    very moment its contract expired. Not one whose exit was due earlier and found no trade until the contract expired. (A
    record made before engine 7.1.0 does not hold the time the exit was due: there, one that was deferred or delayed.)"""
    if exit_kind(trade)[0] != "settlement":
        return False
    asked, filled = _num(trade.get("exit_requested_ts")), _num(trade.get("exit_ts"))
    if trade.get("exit_kind") in EXIT_LABELS:
        return asked is None or filled is None or filled - asked <= 0
    return "deferred_exit" not in set(trade.get("flags") or []) and not (_num(trade.get("exit_delay_seconds")) or 0) > 0


MODELED = "On modeled prices, an estimate"


def modeled(record: dict) -> bool:
    """Whether its options were priced by a model: nobody traded at these prices, and every figure is an estimate."""
    return (record.get("prices") or {}).get("used") == "modeled"


# how a sentence about a recorded trade reads where the options were priced from one quote a day, or by a model
_PRICED = {
    "quote": (("a trade recorded in that minute", "that day's end-of-day quote"), ("the contract's last trade of the five minutes before", "that day's end-of-day quote"),
              ("no recent trade was recorded", "no quote was stored"), ("No recent trade was recorded", "No quote was stored"), ("in any later minute of that session", "later that day"),
              ("the contract's last trade", "the contract's last stored quote"), ("the price of an earlier trade", "an earlier quote"), ("the contract had not traded in that minute", "none was stored for that day"),
              ("The contract did not trade again that session", "No quote was stored for it that day"), ("the first recent trade", "the first quote stored after it"),
              ("No trade had been recorded in the five minutes before the planned time", "No quote was stored for the planned time"), ("the first minute with a recent trade", "the first quote stored after it"),
              ("the contract did not trade again", "no quote was stored again"), ("The contract did not trade again", "No quote was stored again"), (", not at a recorded trade", ""), ("at recorded prices", "at the stored quotes")),
    "model": (("a trade recorded in that minute", "the modeled price of that minute"), ("the contract's last trade of the five minutes before", "the modeled price of that minute"),
              ("the first recent trade", "the first minute with a price"), (", not at a recorded trade", ""), ("at recorded prices", "at modeled prices"))}


def priced_as(trades: list[dict]) -> str:
    """What the option prices of these trades were: "trade" (recorded trades), "quote" (one quote a day) or "model"."""
    of = {str(l.get("price_source")) for t in trades for l in t.get("legs") or [] if isinstance(l, dict) and (l.get("kind") or "option") == "option"}
    return {"quote": "quote", "model": "model"}.get(of.pop(), "trade") if len(of) == 1 else "trade"


def in_its_prices(text: str, trades: list[dict]) -> str:
    for said, so in _PRICED.get(priced_as(trades), ()):
        text = text.replace(said, so)
    return text


def exit_detail(trade: dict) -> dict:
    """The "exit" object of a TradeView: the kind, when the rule asked for the exit, when it was filled, how much later that
    was, how old the price used was (only when the record holds it) and one plain note. A record made before engine 7.1.0
    does not say how old a price was (`age_recorded` false): the note then says so and does not guess."""
    kind, label = exit_kind(trade)
    legs = [l for l in trade.get("legs") or [] if isinstance(l, dict)]
    recorded = trade.get("exit_kind") in EXIT_LABELS          # engine 7.1.0 and later write the kind and the ages
    filled = _num(trade.get("exit_ts"))
    asked = _num(trade.get("exit_requested_ts"))
    if asked is None:
        asked = _num(trade.get("exit_signal_ts"))
    delay = _num(trade.get("exit_delay_seconds")) or 0
    if asked is None and filled is not None and not recorded:
        asked = filled - delay
    if asked is not None and filled is not None:
        delay = max(0.0, filled - asked)
    ages = [a for a in (_num(l.get("exit_print_age_seconds")) for l in legs) if a is not None]
    age = max(ages) if ages else None
    late = _num(trade.get("exit_sessions_late"))
    late = int(late) if late is not None else None
    on = trade.get("entry_date")
    asked_at, filled_at = _clock(asked, on), _clock(filled, on)
    asked_day = datetime.fromtimestamp(int(asked), NY).date().isoformat() if asked is not None else None
    filled_short = _clock(filled, asked_day)                  # the fill, without the day when it is the day the rule asked on
    old = f", made {_span(age)} earlier" if age else ""
    # a time the record does not hold is left out of the sentence (never written as "None")
    when = f", {asked_at or filled_at}," if (asked_at or filled_at) else ""
    wanted = f"The plan asked to close at {asked_at}. " if asked_at else ""
    rule = RULE_EXITS.get(exit_rule(trade))
    at_planned = f"Closed when {rule} fired" if rule else "Closed at the planned time"
    unrecorded = reach_not_recorded(trade)
    if unrecorded:  # engine before 7.2.3: when the level was reached is not known, so never "fired" at the fill minute (R2-3)
        at_planned = f"Carried out by {rule}"
    if kind == "reach_not_recorded":
        price = "a trade recorded in that minute" if recorded or age is not None else "the contract's last trade of the five minutes before"
        note = (f"{at_planned}{when} at {price}. This result was made by an engine before 7.2.3, which also held a target or stop while "
                "a leg had no recent trade but did not record the minute its level was reached: whether it was reached earlier is not known.")
    elif kind == "on_time":
        if recorded or age is not None:
            note = f"{at_planned}{when} at a trade recorded in that minute."
        else:
            note = (f"{at_planned}{when} at the contract's last trade of the five minutes before. "
                    "This result was made before Strata recorded how old each price was, so its exact age is not known.")
    elif kind == "older_trade":
        if closed_late(trade):
            note = (f"{wanted}No recent trade was recorded {'then' if wanted else 'at the planned time'} or in any later minute of that "
                    f"session, so it was closed at the session's close{f' ({filled_short})' if filled_short else ''} at the contract's last "
                    f"trade of the day{old}.")
        else:
            note = (f"{at_planned}{when} at the contract's last trade"
                    # the recorded age counts from the END of the one-minute bar the trade was in, so the trade is up to 60 s older
                    # (recompute-backtests-2)
                    + (f", made in the one-minute bar that ended {_span(age)} earlier ({int(age)}-{int(age) + 60} s before)." if age
                       else ", made in the five minutes before."))
    elif kind == "delayed" and late_exit(trade):
        # a price exit that waited for a leg (engine 7.2.3): the minute its level was reached, the leg waited for, and when it was
        # carried out; never the words of an exit made on time (users r1 A2)
        le = late_exit(trade)
        label = "carried out late"
        word = {"stop": "stop", "target": "target", "trailing stop": "trailing stop"}.get(le["rule"], "price rule")
        note = (f"The {word} was reached at {le['reached_time']} on the legs' last known prices; the {' and '.join(le['waited_for']) or 'a leg'} "
                f"had not traded in the five minutes before, so it was carried out {_span(delay)} later"
                f"{f', at {filled_short},' if filled_short else ''} the first minute every leg had a recent trade."
                + (f" It was carried out {money(le['beyond_level_dollars'])} beyond the stop's level (at recorded prices)."
                   if le.get("beyond_level_dollars") else ""))
    elif kind == "delayed":
        if late and late > 0:
            note = (f"{wanted}The contract did not trade again that session, so the exit was carried "
                    f"over and closed on {_sessions_words(late)}{f', {filled_at},' if filled_at else ''} at the first recent trade.")
        else:
            note = (f"The plan asked to close at {asked_at}. No trade had been recorded in the five minutes before, so it waited and "
                    f"closed {_span(delay)} later, at {filled_short}, the first minute with a recent trade." if delay and asked_at else
                    "No trade had been recorded in the five minutes before the planned time, so it closed later, at the first minute "
                    "with a recent trade.")
    elif kind == "settlement":
        if asked is not None and recorded and trade.get("exit_requested_ts") is not None and delay > 0:
            note = (f"The plan asked to close at {asked_at}, but the contract did not trade again before the last minute of its session, so it was settled "
                    "at expiration at its value against the underlying's official close.")
        elif asked is not None and recorded and trade.get("exit_requested_ts") is not None:
            # the exit is due at the close of the contract's last session: that IS its settlement, never a trade
            note = (f"The exit was due at {asked_at}, the moment this contract expired, so it was settled at expiration at its value "
                    "against the underlying's official close, not at a recorded trade.")
        elif not recorded and not settled_as_planned(trade):
            note = ("The contract did not trade again between the planned time and the last minute before it expired, so it was settled at expiration at "
                    "the option's value against the underlying's official close, not at a recorded trade.")
        else:
            note = "Settled at expiration at the option's value against the underlying's official close, not at a recorded trade."
    elif filled is None:
        note = "No exit price exists: the stored prices end before this position could be closed. It is in none of the figures."
    else:
        note = "No exit price existed; this older result closed the position at its last known price and counted it."
    ue = unfilled_exit(trade)
    if ue:  # engine 7.2.4: a stop or target reached on last known prices that was never carried out (review 2, E2-4)
        reached = f" at {ue['reached_time']}" if ue["reached_time"] else ""
        note += (f" Before that, the {ue['rule']} was reached{reached} on the legs' last known prices, but the "
                 f"{' and '.join(ue['waited_for']) or 'a leg'} had no recent trade while it stood, so it was never carried out."
                 + (f" The trade ended {money(ue['beyond_level_dollars'])} beyond the stop's level (at recorded prices)."
                    if ue.get("beyond_level_dollars") else ""))
    bx = beyond_max_loss(trade)
    gx = beyond_max_gain(trade)
    if gx:  # V15: the same, on the other side
        note += (f" It was {_beyond_gain_words(gx)}: the legs' recorded trades were not at the same moment, so no single order for the whole position could have had "
                 "this price.")
    if bx:  # users_r2 A13: said in the trade's own words, the fill left as recorded
        note += (f" It was {_beyond_words(bx)}: the legs' recorded trades were not at the same moment, and slippage is "
                 "charged on each leg, so no single order for the whole position could have filled at this price. The fill is shown "
                 "as recorded and is not capped.")
    return {"kind": kind, "label": label, "requested_time": asked_at, "filled_time": filled_at,
            "delay_seconds": int(delay) if delay else 0, "price_age_seconds": int(age) if age is not None else None,
            "sessions_late": late, "age_recorded": bool(recorded or age is not None), "note": in_its_prices(note, [trade]), "fired_rule": rule,
            "late_price_exit": late_exit(trade), "unfilled_price_exit": ue, "beyond_max_loss": bx, **({"beyond_max_gain": gx} if gx else {})}


def exit_kinds(trades: list[dict]) -> list[dict]:
    """[{kind, label, count}] in the order of CONTRACT E, only the kinds that occur."""
    n: dict = defaultdict(int)
    for t in trades:
        n[exit_kind(t)[0]] += 1
    return [{"kind": k, "label": EXIT_LABELS[k], "count": n[k]} for k in reversed(EXIT_ORDER) if n.get(k)]


# ----------------------------------------------------------------------------- small calculations
def histogram(values: list[float], bins: int | None = None) -> dict:
    """Equal-width bins: {"edges": [...], "counts": [...]} (edges one longer than counts). Empty lists for no values."""
    xs = [float(v) for v in values if _num(v) is not None]
    if not xs:
        return {"edges": [], "counts": []}
    lo, hi = min(xs), max(xs)
    k = bins or min(40, max(5, math.ceil(math.sqrt(len(xs)))))
    if hi == lo:
        return {"edges": [lo - 0.5, hi + 0.5], "counts": [len(xs)]}
    w = (hi - lo) / k
    start = lo
    if lo < 0 < hi:  # zero is an edge: no bin holds losing and winning trades together (users r1 #252, #277)
        start = math.floor(lo / w) * w
        k = math.ceil(round((hi - start) / w, 9))
    edges = [start + i * w for i in range(k)] + [max(hi, start + k * w)]
    counts = [0] * k
    for x in xs:
        counts[min(k - 1, int((x - start) / w))] += 1
    return {"edges": [round(e, 6) for e in edges], "counts": counts}


def drawdown_dollars(points: list[tuple[str, float]], start: float = 0.0) -> float:
    """The largest fall of a running total from its highest value so far (the total starts at `start`)."""
    peak, dd = start, 0.0
    for _, v in points:
        peak = max(peak, v)
        dd = max(dd, peak - v)
    return dd


def top_share(values: list[float], fraction: float, n_all: int) -> dict | None:
    """The share of the sum of `values` (all of one sign) that its largest ceil(fraction * n_all) members make (at least 1)."""
    vs = sorted((abs(v) for v in values), reverse=True)
    total = sum(vs)
    if not vs or total == 0:
        return None
    k = max(1, math.ceil(fraction * n_all - 1e-9))
    if k > len(vs):
        # "the worst 5% of trades (35 trades) account for 100%" claimed more losers than the 32 there are (users_r1 A18): a fraction
        # of the whole test larger than every trade of this sign has no share
        return None
    part = sum(vs[:k])
    return {"trades": k, "amount": round(part, 2), "share_percent": 100 * part / total}


def concentration(pnl: list[float]) -> dict | None:
    """Net profit without the best (worst) one and three trades, and the share of the winning (losing) trades' summed profit
    (loss) that the best (worst) 1%, 5% and 10% of trades made."""
    if not pnl:
        return None
    net = sum(pnl)
    srt = sorted(pnl)
    wins, losses = [p for p in pnl if p > 0], [p for p in pnl if p < 0]
    out = {"trades": len(pnl), "net": net, "best": srt[-1],
           "without_best": net - srt[-1], "without_best_three": net - sum(srt[-3:]),
           "without_worst": net - srt[0], "without_worst_three": net - sum(srt[:3]),
           "best_share": {str(int(f * 100)): top_share(wins, f, len(pnl)) for f in (0.01, 0.05, 0.10)},
           "worst_share": ({str(int(f * 100)): top_share(losses, f, len(pnl)) for f in (0.01, 0.05, 0.10)} if net < 0 else None)}
    return out


# a year with fewer selected sessions is no year's rate: "0.0% in 1998 to 100.0% in 1997" came from one session each (users_r1)
YEAR_MIN = YEAR_MIN_SESSIONS


def _year_range(yrs: list[dict]) -> tuple[dict, dict, str] | None:
    """(lowest, highest, words naming the years left out) over the years with at least YEAR_MIN_SESSIONS sessions; None under two
    such years (one such year is said by _year_sentence on its own)."""
    full = [y for y in yrs if y["n"] >= YEAR_MIN_SESSIONS]
    if len(full) < 2:
        return None
    lo = min(full, key=lambda y: (y["percent"], y["year"]))
    hi = max(full, key=lambda y: (y["percent"], -y["year"]))
    few = [str(y["year"]) for y in yrs if y["n"] < YEAR_MIN_SESSIONS]
    return lo, hi, (f", over the years with at least {YEAR_MIN_SESSIONS} sessions ({', '.join(few)} had fewer)" if few else "")


def _points(a: float, b: float) -> float:
    """a - b in percentage points, worked out from the two figures AS SHOWN (one decimal): "46.1% ... 46.2%: 0.2 points higher"
    came from the unrounded 46.14 and 46.25 (users_r2 A17). The reader can check every difference against the figures beside it."""
    return round(round(a, 1) - round(b, 1), 1)


def _gap_words(a: float, b: float) -> str:
    """'5.2 points higher' / 'lower' / 'the same to one decimal' for a against b, from the figures as shown."""
    d = _points(a, b)
    return f"{abs(d):.1f} points {'higher' if d > 0 else 'lower'}" if d else "the same to one decimal"


def _year_sentence(yrs: list[dict], counts: bool = True) -> str | None:
    """The year-by-year sentence of a frequency, or None. Two or more years with YEAR_MIN_SESSIONS sessions: the range between
    them; exactly one: that year alone, never "from 57.1% in 2008 to 57.1% in 2008" (users_r2 A17); none: nothing."""
    kn = (lambda y: f" ({y['k']:,} of {y['n']:,})") if counts else (lambda y: "")  # noqa: E731
    rng = _year_range(yrs)
    if rng:
        lo, hi, few = rng
        if pct(lo["percent"]) == pct(hi["percent"]):
            return f"By calendar year it was {pct(lo['percent'])} in each year{few}."
        return (f"By calendar year it ranged from {pct(lo['percent'])} in {lo['year']}{kn(lo)} to "
                f"{pct(hi['percent'])} in {hi['year']}{kn(hi)}{few}.")
    full = [y for y in yrs if y["n"] >= YEAR_MIN_SESSIONS]
    if len(full) == 1:
        y, rest = full[0], len(yrs) - 1
        tail = (f"; the other {rest} year{'s' if rest != 1 else ''} had fewer, too few to give a year's rate" if rest else "")
        return f"Only {y['year']} had {YEAR_MIN_SESSIONS} sessions or more: {pct(y['percent'])}{kn(y)}{tail}."
    return None


def _trades_word(n: int) -> str:
    return f"{n:,} trade{'s' if n != 1 else ''}"


def _sign(x: float) -> int:
    x = round(x, 2)
    return (x > 0) - (x < 0)


def _trades(record: dict) -> list[dict]:
    return [t for t in record.get("_trades") or [] if isinstance(t, dict)]


def closed_on(t: dict) -> str:
    """The day a trade was closed (a future's trade date): its money was made or lost by then, and the account has it from then on."""
    return str(t.get("trade_date") or t.get("exit_time") or t.get("exit_date") or t.get("entry_date") or "")[:10]


def by_month(trades: list[dict]) -> list[dict]:
    """The trades of each month they were closed in."""
    m: dict = {}
    for t in trades:
        k = closed_on(t)[:7]
        r = m.setdefault(k, {"month": k, "pnl": 0.0, "trades": 0, "wins": 0})
        r["pnl"] += float(t.get("pnl") or 0)
        r["trades"] += 1
        r["wins"] += float(t.get("pnl") or 0) > 0
    return [m[k] for k in sorted(m)]


def by_year(trades: list[dict]) -> list[dict]:
    """The trades of each year they were closed in."""
    y: dict = {}
    for t in trades:
        k = int(closed_on(t)[:4] or 0)
        r = y.setdefault(k, {"year": k, "pnl": 0.0, "trades": 0, "wins": 0})
        r["pnl"] += float(t.get("pnl") or 0)
        r["trades"] += 1
        r["wins"] += float(t.get("pnl") or 0) > 0
    out = [y[k] for k in sorted(y)]
    for r in out:
        r["win_rate_percent"] = 100 * r["wins"] / r["trades"] if r["trades"] else None
    return out


def costs(trades: list[dict]) -> dict:
    """before_costs - slippage - commissions = net, summed over the trades."""
    net = sum(float(t.get("pnl") or 0) for t in trades)
    comm = sum(float(t.get("commissions") or 0) for t in trades)
    slip = sum(trade_slippage(t) for t in trades)
    before = net + comm + slip
    return {"before_costs": before, "slippage": slip, "commissions": comm, "net": net,
            "profitable_before_costs": round(before, 2) > 0, "profitable_after_costs": round(net, 2) > 0}


def _capital(record: dict) -> float | None:
    cap = ((record.get("_raw") or {}).get("config") or {}).get("capital") or {}
    v = _num(cap.get("initial_capital"))
    if v is None:
        v = _num(((record.get("plan") or {}).get("account") or {}).get("capital"))
    return v


# ----------------------------------------------------------------------------- the charts of a backtest
def series(record: dict) -> dict | None:
    """The charts of a confirmed backtest (CONTRACT C BacktestView): account, equity, drawdown, histogram, monthly, yearly,
    costs. None for a withheld result or a study."""
    if not confirmed(record) or record.get("kind") != "backtest":
        return None
    trades = _trades(record)
    equity = [[str(d), float(v)] for d, v in ((record.get("_raw") or {}).get("equity") or []) if _num(v) is not None]
    cap = _capital(record)
    peak = cap if cap is not None else -math.inf
    dd = []
    for d, v in equity:
        peak = max(peak, v)
        dd.append([d, min(0.0, 100 * (v - peak) / peak) if peak > 0 else 0.0])
    start = cap if cap is not None else (equity[0][1] if equity else None)
    return {"account": {"start": start, "end": equity[-1][1] if equity else start},
            "equity": equity, "drawdown": dd, "histogram": histogram([float(t.get("pnl") or 0) for t in trades]),
            "monthly": by_month(trades), "yearly": by_year(trades), "costs": costs(trades)}


# ----------------------------------------------------------------------------- findings of a backtest
def _choices(record: dict) -> list[str]:
    """The plan's own entry and exit choices in the words of its stored reading (the parts with the role entry or exit that
    name a time, a level or a number), at most four. Empty when the record has no reading by parts."""
    out = []
    for p in record.get("parts") or []:
        if not isinstance(p, dict) or p.get("role") not in ("entry", "exit"):
            continue
        text = " ".join(str(p.get("text") or "").split())
        path = str(p.get("path") or "")
        if text and any(ch.isdigit() for ch in text) and not path.endswith("max_open") and path != "early_close":
            out.append(("enter " if p["role"] == "entry" and not text.startswith("enter") else "") + text)
    return out[:4]


def _finding(id_: str, tone: str, title: str, text: str, numbers: dict | None = None) -> dict:
    return {"id": id_, "tone": tone, "title": title, "text": text, "numbers": numbers or {}}


def _withheld_insight(record: dict) -> dict:
    return {"findings": [_finding("withheld", "caution", "The figures are withheld", withheld_reason(record)),
                         NOT_A_PROMISE if record.get("kind") == "backtest" else NOT_A_PROMISE_STUDY],
            "concentration": None, "by_year": [], "sample": None}


def _only(trades: list[dict]) -> str | None:
    """"calls" when every trade only buys calls, "puts" when every trade only buys puts, else None."""
    rights = set()
    for t in trades:
        for l in t.get("legs") or []:
            if l.get("kind") != "option" or l.get("side") != "buy":
                return None
            rights.add(l.get("right"))
    if rights == {"C"}:
        return "calls"
    if rights == {"P"}:
        return "puts"
    return None


def _skew(xs: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / n)
    return None if sd == 0 else sum((x - m) ** 3 for x in xs) / n / sd ** 3


RANGE_FROM = 10   # an average of fewer trades (or compared days) than this gets no 95% range
FEW_OF_A_KIND = 10  # fewer losing (or winning) trades than this do not show how large they come


def lopsided(pnl: list[float], limit: float | None, bought: bool = False) -> str | None:
    """"loss": nearly all of these won a little, and too few lost to show what a loss brings (or none lost, and one can lose far more than the
    average, or an amount nobody gives). "win": the mirror of it, a little lost most of the time and a large win now and then. None when neither.
    Then a range and a chance figure say how alike the trades in the sample are, not how sure the average is."""
    if len(pnl) < 3:
        return None
    sk, lost, won = _skew(pnl), sum(1 for x in pnl if x < 0), sum(1 for x in pnl if x > 0)
    if lost < FEW_OF_A_KIND and ((sk is not None and sk < -1) or (not lost and (limit is None or abs(limit) > 10 * abs(sum(pnl) / len(pnl))))):
        return "loss"
    if won < FEW_OF_A_KIND and ((sk is not None and sk > 1 and won) or (not won and bought)):
        return "win"
    return None


def only_bought(trades: list[dict]) -> bool:
    """Every option leg of every trade was bought: what a trade can win is not bounded by what was paid for it."""
    sides = [str(l.get("side")) for t in trades for l in t.get("legs") or [] if l.get("kind") == "option"]
    return bool(sides) and all(s == "buy" for s in sides)


def few_trades(n: int) -> str:
    return f"Only {n:,} trade{'' if n == 1 else 's'}: too few to tell this from luck."


def _no_chance(pnl: list[float], side: str | None, limit: float | None, withheld: str | None) -> str | None:
    """Why a result's page says nothing about chance, in one or two sentences. None when it does."""
    n, net = len(pnl), sum(pnl)
    if n < SMALL_SAMPLE:
        return few_trades(n)
    of = lambda k, did: f"{f'Only {k:,}' if k else 'None'} of its {n:,} trades {did}"  # noqa: E731
    more = lambda each, one, many, does: f" {'One' if (k := math.ceil(round(abs(net) / each, 6))) == 1 else f'{k:,}'} {one if k == 1 else many} would {does}."  # noqa: E731
    if side == "loss":
        k = sum(1 for x in pnl if x < 0)
        if net <= 0:
            return f"{of(k, 'lost')}, and they outweigh all it won: too few losses to tell this from luck."
        size = f"of the largest size possible ({money(abs(limit))})" if limit else ""
        return f"{of(k, 'lost')}: too few losses to tell this from luck." + (
            more(abs(limit), f"loss {size}", f"losses {size}", "take back all it made") if limit else " The most one trade can lose is not known here, and one large loss can change this.")
    if side == "win":
        k = sum(1 for x in pnl if x > 0)
        if not k:
            return f"{of(k, 'won')}, so what a win would bring is not in here: too little to tell this from luck."
        if net > 0:
            return f"{of(k, 'won')}, and they carry the result: too few wins to tell this from luck."
        return f"{of(k, 'won')}: too few wins to tell this from luck." + (more(max(pnl), f"more win like its best ({money(max(pnl))})", f"more wins like its best ({money(max(pnl))})", "make up all it lost") if net < 0 else "")
    if withheld:
        return "Its trades overlap, which leaves too few separate stretches to tell this from luck."
    return None


def gap_luck(diffs: list[float], first: tuple, second: tuple, unit: str = "day") -> str | None:
    """Why nothing is said about chance of the gap between two strategies, as one sentence; None when something can be. `diffs`: the first less the
    second, one number a day. `first` and `second`: (name, what each of its trades on those days made, the most one can lose, only bought)."""
    n, total = len(diffs), sum(diffs)
    if n < SMALL_SAMPLE:
        return f"That is too few {unit}s to tell the gap from luck."
    if abs(total) < 0.005:
        return None
    up, down = (first, second) if total > 0 else (second, first)
    some = lambda k, m, did: f"{'None' if not k else f'Only {k:,}'} of {{}}'s {m:,} trades {did}"  # noqa: E731
    if lopsided(*up[1:]) == "loss":   # the one ahead has yet to meet the loss its rule can bring
        return some(sum(1 for x in up[1] if x < 0), len(up[1]), "lost").format(up[0]) + ", and one large loss would change this: too little to tell the gap from luck."
    if lopsided(*down[1:]) == "win":  # the one behind waits for a win that has hardly come
        return some(sum(1 for x in down[1] if x > 0), len(down[1]), "won").format(down[0]) + ", and one large win would change this: too little to tell the gap from luck."
    seen = [x if total > 0 else -x for x in diffs]
    fewer, more, sk = sum(1 for x in seen if x < 0), sum(1 for x in seen if x > 0), _skew(seen) or 0.0
    if fewer < FEW_OF_A_KIND and sk < -1:
        return (f"{up[0]} fell behind on only {fewer:,} of these {unit}s, by large amounts" if fewer else f"{up[0]} fell behind on none of these {unit}s") + ": too little to tell the gap from luck."
    if more < FEW_OF_A_KIND and sk > 1:
        return f"The gap comes from only {more:,} of these {unit}s: too little to tell it from luck."
    return None


def trade_test(trades: list[dict], fig: dict) -> dict:
    """The 95% range and chance figure of the average trade, and what limits them.

    Trades that do not overlap use the record's own figures. Trades that move together (several entries in a session, or a
    position open at a later entry) are tested on their per-session sums (plan.stats.trade_mean_interval); a record stored
    before that was done carries the plain t-test over trades, so for it the figure is worked out again here from its trades.
    `tail` is a caution when the profits are strongly left-skewed with fewer than 10 losing trades (a seller of options that
    has not yet met a full-size loss): a t range is then narrowest exactly when the average is most flattering (with a true
    average of zero it sat wholly above zero in 7-14% of histories, not 2.5%), so neither the range nor a chance figure is
    stated as a conclusion. `lift` is its mirror, a few large wins among many small losses. `luck` says in a sentence why nothing
    is said about chance: too few trades (from 20 trades of the kind above one flat rule in eight was "more than chance"), or
    one of the two. Fewer than ten trades get no range either."""
    from strata.plan import stats as st
    pnl = [float(t.get("pnl") or 0) for t in trades]
    ov = st.overlap(trades)
    out = {"method": "trades", "dependence": None, "withheld": None, "tail": None, "lift": None, "luck": None, "skew": _skew(pnl),
           "interval_95": fig.get("average_pnl_interval_95"), "p_value": _num(fig.get("p_value")), "t_stat": fig.get("t_stat")}
    if not ov["independent"]:
        r = st.trade_mean_interval(trades) or {}
        bits = []
        if ov["crowded"]:
            bits.append(f"{ov['crowded']:,} session{'s' if ov['crowded'] != 1 else ''} had more than one entry")
        if ov["lag"]:
            bits.append(f"positions were still open at up to {ov['lag']:,} later entry session{'s' if ov['lag'] != 1 else ''}")
        out.update(method="sessions", withheld=r.get("withheld"), p_value=r.get("p_value"), t_stat=r.get("t"),
                   interval_95=[r["low"], r["high"]] if r.get("low") is not None else None,
                   dependence=(f"These trades are not independent draws ({' and '.join(bits)}): trades exposed to the same market "
                               "moves rise and fall together, so the range and chance figure below treat each session's trades as "
                               "one draw and allow for positions that overlap."))
    losers, winners = sum(1 for x in pnl if x < 0), sum(1 for x in pnl if x > 0)
    worst, mx = min(pnl) if pnl else 0.0, _num(fig.get("largest_max_loss"))
    side = lopsided(pnl, mx, only_bought(trades))
    if len(pnl) < RANGE_FROM:
        out["interval_95"] = None
    if side == "loss":
        out["tail"] = ((f"Most trades won small amounts and only {losers:,} lost, the worst {money(worst)}" if losers else "Every trade won small amounts and none lost" if winners == len(pnl) else "No trade lost")
                       + (f", against a largest possible loss of {money(abs(mx))} a trade" if mx is not None else "") +
                       ". A rule like this makes its money until a rare large loss arrives; a sample with too few of them shows a "
                       "high average with a small spread, so its 95% range and any chance figure overstate how sure the result is.")
    elif side == "win":
        out["lift"] = ((f"Most trades lost small amounts and only {winners:,} won, the best {money(max(pnl))}" if winners else "No trade won") +
                       ". A rule like this loses a little most of the time and waits for a rare large win; its average rests on how many of them "
                       "happen to be in the sample, so its 95% range and any chance figure overstate how sure the result is.")
    out["luck"] = _no_chance(pnl, side, mx, out["withheld"]) if pnl else None
    return out


def break_even_finding(record: dict) -> dict | None:
    """The `break_even` finding of a backtest: the commission, and the slippage, at which its recorded trades would have made
    nothing (`strata.plan.breakeven`), zero-cost plans included. Where costs cannot be recalculated, the reason and no number."""
    from strata.plan.breakeven import COMMISSION_MAX, break_even  # imported here: breakeven -> compare -> insight

    b = break_even(record)
    if b is None:
        return None
    if not b["recostable"]:
        return _finding("break_even", "plain", "Costs it could bear",
                        f"How much in costs these trades could have paid before losing money is not worked out here. {b['why']}", {})
    pl = b["plan"]
    no_costs = not (pl["commission_per_contract"] or pl["slippage_percent"] or pl["slippage_dollars"])
    lead = "This run assumed no costs at all. " if no_costs else ""
    num = {"before_costs": b["before_costs"], "plan_costs": pl,
           "commission_break_even": b["commission"].get("value"), "slippage_break_even_percent": b["slippage_percent"].get("value"),
           "net_at_guide_costs": (b["guide"] or {}).get("net"),
           "net_at_commission_break_even": b["commission"].get("net_there"), "net_at_slippage_break_even": b["slippage_percent"].get("net_there")}
    guide = ""
    floor = f"${pl['slippage_at_least']:g} a share" if pl.get("slippage_at_least") else ""
    if b["guide"] is not None:
        g = b["guide"]
        kept = f", with the plan's least slippage of {floor}," if floor else ""
        if g["net"] is None:
            guide = (f" At the costs the guide uses when none are given ($0.70 a contract each side and 3% slippage){kept} the result "
                     f"would need a new run: {g['why']}")
        else:
            made = f"made {money(g['net'])}" if round(g["net"], 2) > 0 else (f"lost {money(-g['net'])}" if round(g["net"], 2) < 0 else "made nothing")
            guide = (f" At the costs the guide uses when none are given ($0.70 a contract each side and 3% slippage){kept} the same "
                     f"trades would have {made}.")
    if b["loses_before_costs"]:
        lost = b["before_costs"] < 0
        text = (f"{lead}Before any cost these trades {'lost ' + money(-b['before_costs']) if lost else 'made nothing'}, "
                f"so there is no break-even cost: {'it loses before any cost' if lost else 'any cost at all turns them into a loss'}." + guide)
        return _finding("break_even", "caution", "It loses before any cost" if lost else "It makes nothing before any cost", text, num)
    held_slip = pct(pl["slippage_percent"]) + (f" plus {money(pl['slippage_dollars'])}" if pl["slippage_dollars"] else "") + (f", at least {floor}" if floor else "")
    cm, sl = b["commission"], b["slippage_percent"]
    if cm.get("value") is not None:
        c_words = f"a commission of about ${cm['value']:,.2f} a contract each time one is bought or sold"
    elif cm.get("above_max"):
        c_words = f"a commission of more than ${COMMISSION_MAX:,.0f} a contract each time one is bought or sold"
    else:
        c_words = None
    if sl.get("value") is not None:
        s_words = f"slippage of about {pct(sl['value'])} of every price paid or received"
    elif sl.get("above_max"):
        s_words = "any slippage up to 100% of every price paid or received"
    else:
        s_words = None
    parts = []
    if c_words:
        parts.append(f"{c_words} (with the plan's slippage of {held_slip})")
    if s_words:
        parts.append(f"{s_words} (with the plan's commission of {money(pl['commission_per_contract'])} a contract each side)" + (f" and never less than {floor}" if floor else ""))
    text = f"{lead}Before any cost these trades made {money(b['before_costs'])}."
    parts = [x.replace(" (with the plan's slippage of 0.0%)", " (and no slippage)").replace(
        " (with the plan's commission of $0.00 a contract each side)", " (and no commission)") for x in parts]
    if parts:
        text += " They would still have broken even with " + ", or with ".join(parts) + "."
    held_comm = f"{money(pl['commission_per_contract'])} a contract each side"
    for name, a, other in (("commission", cm, f"the plan's slippage of {held_slip}{',' if floor else ''}"), ("slippage", sl, f"the plan's commission of {held_comm}")):
        if a.get("none"):
            text += f" No break-even {name} is given: {other} alone already takes the whole profit."
        elif a.get("value") is None and not a.get("above_max") and a.get("why"):
            text += f" No break-even {name} is given: {a['why'][0].lower()}{a['why'][1:].rstrip('.')}."
    text += guide
    text += (" Worked out by re-pricing the same recorded trades at other costs, one cost at a time; it assumes the same trades "
             "would have been taken at the same recorded prices.")
    tight = cm.get("value") is not None and cm["value"] < 2 * 0.70
    lost_at_guide = b["guide"] is not None and b["guide"]["net"] is not None and round(b["guide"]["net"], 2) <= 0
    return _finding("break_even", "caution" if no_costs or tight or lost_at_guide else "plain", "Costs it could bear", text, num)


def backtest(record: dict) -> dict:
    """The findings of a backtest (CONTRACT D). A withheld record gets one finding saying so, with no number."""
    if not confirmed(record):
        return _no_result_insight(record) if no_result(record) else _withheld_insight(record)
    trades = _trades(record)
    fig = record.get("figures") or {}
    pnl = [float(t.get("pnl") or 0) for t in trades]
    n = len(pnl)
    out: list[dict] = []
    years = by_year(trades)
    conc = concentration(pnl)
    net = sum(pnl)
    if not trades:
        return {"findings": [_finding("sample", "caution", "No trades",
                                      "The rule made no trade in the tested period, so there is nothing to judge."),
                             NOT_A_PROMISE], "concentration": None, "by_year": [], "sample": {"trades": 0}}

    # costs
    c = costs(trades)
    if round(c["slippage"] + c["commissions"], 2) > 0:
        took = c["slippage"] + c["commissions"]
        made = "made" if c["before_costs"] >= 0 else "lost"
        after = f"a profit of {money(net)}" if round(net, 2) > 0 else (f"a loss of {money(-net)}" if round(net, 2) < 0 else "nothing")
        text = (f"Before costs it {made} {money(abs(c['before_costs']))}. Costs took {money(took)} "
                f"({money(c['commissions'])} in commissions and "
                f"{money(c['slippage'])} in slippage), leaving {after}.")
        flipped = c["profitable_before_costs"] and not c["profitable_after_costs"]
        if flipped:
            text += " It made money before costs and lost money after them."
        if differs := other_costs(record):
            text += f" Before costs means these same trades at their recorded prices: in a run without costs {differs[0]}, because {differs[1]}."
        out.append(_finding("costs", "caution" if flipped or took > abs(c["before_costs"]) else "plain",
                            "Costs turned a profit into a loss" if flipped else "What costs took", text,
                            {**c, "costs": took}))
    be = break_even_finding(record)
    tick = sub_tick_slippage(trades, record, ((be or {}).get("numbers") or {}).get("slippage_break_even_percent"))
    out += [x for x in (tick, fills_under_a_cent(record, trades)) if x is not None]
    if be is not None:
        out.append(be)
    tb = trigger_basis_words(record)
    rules = ((record.get("plan") or {}).get("exits") or {}) if isinstance((record.get("plan") or {}).get("exits"), dict) else {}
    if tb and (any(rules.get(k) is not None for k in ("profit_target", "stop_loss", "trailing_stop"))
               or any(t.get("exit_reason") in PRICE_RULE_WORDS for t in trades)):
        same, differs = (record.get("figures") or {}).get("trigger_basis") == "recorded", other_costs(record)
        more = ("" if not same else " So the same plan at other costs has the same exits; costs change only what each fill paid." if not differs else
                f" So a position closes at the same moment whatever the costs. But at other costs {differs[0]}, because {differs[1]}.")
        out.append(_finding("trigger_basis", "plain", "How targets and stops were checked", tb + more, {"trigger_basis": (record.get("figures") or {}).get("trigger_basis")}))

    # single trades
    if conc and n >= 2:
        s = _sign(net)
        if s > 0:
            one, three, which = conc["without_best"], conc["without_best_three"], "best"
            sh = conc["best_share"]
        else:
            one, three, which = conc["without_worst"], conc["without_worst_three"], "worst"
            sh = conc["worst_share"] or conc["best_share"]
        flips1 = s != 0 and _sign(one) != s
        flips3 = s != 0 and n > 3 and _sign(three) != s
        what = "profit of the winning trades" if s > 0 or not conc["worst_share"] else "loss of the losing trades"
        shares = "; ".join(f"the {which} {k}% of trades ({_trades_word(v['trades'])}) account for {pct(v['share_percent'])}"
                           for k, v in sh.items() if v)
        # with three trades or fewer, leaving out three leaves nothing: that clause would always read $0.00
        text = (f"Without its single {which} trade the result would be {money(one)}"
                + (f"; without its {which} three, {money(three)}. " if n > 3 else ". ")
                + (f"Of the summed {what}, {shares}." if shares else ""))
        if s < 0 and n > 3:
            # a loss can still hide one large winner (users_r1 A18: one day made $3,674.53 of a year's $4,073.73): say what the best did
            text += f" Its single best trade made {money(conc['best'])}; without it the result would be {money(conc['without_best'])}."
        if flips1:
            text += " Removing one trade changes whether the test made or lost money."
        elif flips3:
            text += " Removing three trades changes whether the test made or lost money."
        out.append(_finding("one_trade" if flips1 else "few_trades", "caution" if (flips1 or flips3) else "plain",
                            "One trade decides the result" if flips1 else
                            ("Three trades decide the result" if flips3 else "How much the largest trades matter"),
                            text, {"without_one": one, "without_three": three, "which": which, "shares": sh}))
    large = outsized_finding(trades)
    if large is not None:
        out.append(large)

    # years
    if len(years) > 1:
        s = _sign(net)
        bits = "; ".join(f"{y['year']}: {money(y['pnl'])} over {_trades_word(y['trades'])} ({pct(y['win_rate_percent'])} profitable)"
                         for y in years)
        same = all(_sign(y["pnl"]) == s for y in years)
        odd = [str(y["year"]) for y in years if _sign(y["pnl"]) != s]
        tail = (" Every year went the same way as the whole." if same else
                f" Not every year went the same way as the whole: {', '.join(odd)} went the other way.")
        if any(closed_on(t)[:4] != str(t.get("entry_date") or "")[:4] for t in trades):
            tail += " A trade counts in the year it was closed."
        out.append(_finding("years", "plain" if same else "caution", "Year by year", bits + "." + tail,
                            {"years": years, "every_year_same_sign": same}))

    # sample
    test = trade_test(trades, fig)
    iv, tail, lift = test["interval_95"], test["tail"], test["lift"]
    avg = net / n
    sample = {"trades": n, "average": avg, "interval_95": iv, "contains_zero": None, "too_few": n < SMALL_SAMPLE,
              "method": test["method"], "luck": test["luck"]}
    text = f"{n:,} trade{'s' if n != 1 else ''}, {money(avg)} a trade on average."
    if test["dependence"]:
        text += f" {test['dependence']}"
    if isinstance(iv, list) and len(iv) == 2 and all(_num(x) is not None for x in iv):
        zero = iv[0] <= 0 <= iv[1]
        sample["contains_zero"] = zero
        text += f" The 95% range for the average trade is {money(iv[0])} to {money(iv[1])}"
        if zero:
            text += "; it includes zero, so the test cannot tell a gain from a loss."
        elif tail or lift:
            text += f", but it assumes the {'losses' if tail else 'wins'} in the sample are typical of the rule, which the sample cannot show (see below)."
        elif n < SMALL_SAMPLE:
            text += "; it does not include zero, but from so few trades such a range is often too narrow, so it does not rule out luck."
        else:
            text += "; it does not include zero."
    elif test["withheld"]:
        text += f" No range is given for the average trade: {test['withheld']}."
    if n < SMALL_SAMPLE:
        text += f" Fewer than {SMALL_SAMPLE} trades are too few to say much." + (f" From fewer than {RANGE_FROM} no 95% range is given." if n < RANGE_FROM else "")
    out.append(_finding("sample", "caution" if (n < SMALL_SAMPLE or sample["contains_zero"] or tail or lift or test["dependence"])
                        else "plain", "How many trades", text, sample))
    if tail:
        out.append(_finding("tail", "caution", "Rare large losses may be missing from the sample", tail,
                            {"losers": sum(1 for x in pnl if x < 0), "skew": test["skew"],
                             "worst_pnl": min(pnl), "largest_max_loss": _num(fig.get("largest_max_loss"))}))
    if lift:
        out.append(_finding("lift", "caution", "A few large wins decide this", lift,
                            {"winners": sum(1 for x in pnl if x > 0), "skew": test["skew"], "best_pnl": max(pnl)}))

    # drift
    ch = _num(fig.get("underlying_change_percent"))
    spots = [(float(t["entry_spot"]), float(t["exit_spot"])) for t in trades
             if _num(t.get("entry_spot")) is not None and _num(t.get("exit_spot")) is not None]
    if ch is not None or spots:
        sym = record.get("symbol") or (record.get("plan") or {}).get("symbol") or "The underlying"
        bits = []
        if ch is not None:
            moved = 'rose' if ch > 0 else 'fell' if ch < 0 else 'ended unchanged'
            bits.append(f"{sym} {moved}{'' if ch == 0 else ' ' + pct(abs(ch))} over the tested period.")
        up = sum(1 for a, b in spots if b > a)
        if spots:
            bits.append(f"It rose during {up:,} of {len(spots):,} holding periods ({pct(100 * up / len(spots))}).")
        only = _only(trades)
        entry = (record.get("plan") or {}).get("entry") or {}
        # the plan already trades every session (no condition, no trigger): it IS the comparison the drift note asks for (A18)
        every = not entry.get("where") and not entry.get("trigger") and not any((p or {}).get("when") for p in (record.get("plan") or {}).get("positions") or [])
        control = (" This plan already makes the trade on every session it can, so it is itself the baseline a rule with a condition "
                   "is compared with.")
        if only in ("calls", "puts") and every:
            bits.append(f"This rule only buys {only}, so a {'rising' if only == 'calls' else 'falling'} market alone helps it and a "
                        f"{'falling' if only == 'calls' else 'rising'} one hurts it." + control)
        elif only == "calls":
            bits.append("This rule only buys calls, so a rising market alone helps it and a falling one hurts it. "
                        "Comparing it with the same trade made on every session is what separates the rule's signal from the "
                        "market's drift.")
        elif only == "puts":
            bits.append("This rule only buys puts, so a falling market alone helps it and a rising one hurts it. "
                        "Comparing it with the same trade made on every session is what separates the rule's signal from the "
                        "market's drift.")
        out.append(_finding("drift", "caution" if only else "plain", "What the market did", " ".join(bits),
                            {"underlying_change_percent": ch, "rose": up, "periods": len(spots), "only": only}))

    # chance
    p, silent = test["p_value"], n < SMALL_SAMPLE or tail or lift  # the line at the top says why (`luck`)
    if p is not None and not silent:
        text = (f"If the true average trade were zero, an average this far from zero or further would come up {times_in_100(p)} by chance.")
        if test["method"] == "sessions":
            text += " The trades overlap, so this treats each session's trades together as one draw."
        out.append(_finding("chance", "plain" if p < 0.05 else "caution", "Could chance alone give this", text,
                            {"p_value": p, "t_stat": test["t_stat"], "method": test["method"]}))
    elif test["withheld"] and not silent:
        out.append(_finding("chance", "caution", "Could chance alone give this",
                            f"No chance figure is given: {test['withheld']}.", {"p_value": None, "method": test["method"]}))

    # exits: an exit priced from an earlier trade at the planned time was still made on time; one made later was not, and that
    # includes an exit closed at the session's close because nothing traded at the planned time or after it
    kinds = exit_kinds(trades)
    count = {k["kind"]: k["count"] for k in kinds}
    as_planned = sum(1 for t in trades if settled_as_planned(t))
    waited = count.get("settlement", 0) - as_planned
    at_close = sum(1 for t in trades if closed_late(t))
    older = count.get("older_trade", 0) - at_close
    late, none = count.get("delayed", 0), count.get("unavailable", 0)
    # targets and stops that waited for a leg (engine 7.2.3) are counted apart: their own finding gives the waits (users r1 A2)
    late_px = sum(1 for t in trades if exit_kind(t)[0] == "delayed" and late_exit(t))  # a late one settled stays under the settled ones
    late -= late_px
    # targets and stops of a record made before engine 7.2.3: when their level was reached is not recorded, so they are not counted
    # as made at the planned time (review 2, R2-3)
    unrec = count.get("reach_not_recorded", 0)

    def was(k: int) -> str:
        return f"{k:,} {'was' if k == 1 else 'were'}"
    bits = []
    if unrec:
        bits.append(f"{was(unrec)} {'a target or stop' if unrec == 1 else 'targets or stops'} carried out at the minute shown on the trade; "
                    f"{'whether its level was' if unrec == 1 else 'whether their levels were'} reached earlier is not recorded before engine 7.2.3")
    if late_px:
        bits.append(f"{late_px:,} {'was a target or stop' if late_px == 1 else 'were targets or stops'} carried out later than the minute "
                    "the level was reached, because a leg had not traded (see \"Targets and stops carried out late\")")
    if older:
        bits.append(f"{was(older)} made at the planned time at the price of an earlier trade, because the contract had not traded in that minute")
    if at_close:
        bits.append(f"{was(at_close)} closed at the session's close, later than planned, at the contract's last trade of the day, because "
                    "no recent trade was recorded at the planned time or after it")
    if late:
        bits.append(f"{was(late)} made later than planned, at the first recent trade")
    if waited:
        bits.append(f"{was(waited)} settled at expiration because the contract did not trade again after the planned time")
    if none:
        bits.append(f"{none:,} {'has' if none == 1 else 'have'} no exit price")
    if bits:
        on = count.get("on_time", 0)
        # a record made before each price's age was kept cannot say "in that minute": its on-time exits are within five minutes
        recorded = any(t.get("exit_kind") in EXIT_LABELS for t in trades)
        head = (f"Of {n:,} exits, {was(on)} made at the planned time at "
                + ("a trade recorded in that minute" if recorded else "the contract's last trade of the five minutes before"))
        if as_planned:
            head += (f" and {was(as_planned)} settled at expiration as the plan says (held to expiration, or due to close at the moment "
                     "the contract expired)")
        text = in_its_prices(f"{head}. {'; '.join(bits)[:1].upper()}{'; '.join(bits)[1:]}.", trades)
        out.append(_finding("exits", "caution" if (late + late_px + waited + none + at_close) * 20 > n or older * 5 > n else "plain", "How the exits were made", text,
                            {"kinds": kinds, "settled_as_planned": as_planned, "closed_at_the_close_later_than_planned": at_close,
                             "price_exits_carried_out_late": late_px, "price_exits_reach_not_recorded": unrec}))
    lx = late_exits_finding(record)
    if lx is not None:
        out.append(lx)
    out += [x for x in (beyond_max_loss_finding(trades), beyond_max_gain_finding(trades)) if x is not None]
    still_open = open_positions_finding(record)
    if still_open is not None:
        out.append(still_open)

    # one setting of the rule: nothing here says whether a neighbouring choice would have done the same
    chosen = _choices(record)
    ob = (record.get("origin") or {}).get("batch") if isinstance(record.get("origin"), dict) else None
    of = ob.get("of") if isinstance(ob, dict) and isinstance(ob.get("of"), int) else 0
    if chosen and of > 1:  # run as one of several settings together (users r2 A10, C-6): its neighbours WERE run
        out.append(_finding("choices", "caution", "One of several settings",
                            f"This is one of {of} settings run together ({'; '.join(chosen)}). If it was picked as the best of them after "
                            "seeing the results, part of its result is likely luck: the best of many looks good by chance. Compare them "
                            "all before reading much into this one.", {"choices": chosen, "batch_size": of}))
    elif chosen:
        out.append(_finding("choices", "plain", "One setting of the rule",
                            f"This is the result of one setting: {'; '.join(chosen)}. Neighbouring settings were not run, so it does not show "
                            "whether the outcome depends on these exact choices. Running a few of them and comparing is how to find out.",
                            {"choices": chosen}))

    out.append(NOT_A_PROMISE)
    return {"findings": out, "concentration": conc, "by_year": years, "sample": sample}


# ----------------------------------------------------------------------------- studies
def _plan(record: dict):
    try:
        from strata.plan import schema as S
        return S.Study.model_validate(record.get("plan") or {})
    except Exception:  # noqa: BLE001  (an older or partial plan: the words then come from the stored text)
        return None


def _measure_words(record: dict) -> list[dict]:
    """For each measure (the plan's first, then each of `more`): {"label": "how often ...", "outcome": "<condition>" | None}."""
    plan = _plan(record)
    stored = [record.get("measure")] + [m.get("measure") for m in record.get("more") or [] if isinstance(m, dict)]
    out = []
    ms = plan.measures() if plan is not None else []
    for i, txt in enumerate(stored):
        label, outcome = txt, None
        if i < len(ms):
            try:
                from strata.plan import render
                label = render.measure(ms[i])
                if getattr(ms[i], "type", None) == "frequency":
                    outcome = render.condition(ms[i].outcome)
            except Exception:  # noqa: BLE001
                pass
        if not outcome and isinstance(label, str) and label.startswith("how often "):
            outcome = label[len("how often "):]
        out.append({"label": label, "outcome": outcome})
    return out


def _who(record: dict) -> str:
    plan = record.get("plan") or {}
    return "qualifying sessions" if plan.get("where") else "sessions"


def _strip_symbol(text: str, record: dict) -> str:
    sym = record.get("symbol") or (record.get("plan") or {}).get("symbol") or ""
    return text[len(sym) + 2:] if sym and text.startswith(f"{sym}. ") else text


def _measure_parts(record: dict) -> list[dict]:
    """[(figure, raw measure, status, headline)] for the plan's measure and each of `more`."""
    first = _first(record)
    head = str(record.get("headline") or "")
    more = [m for m in record.get("more") or [] if isinstance(m, dict)]
    for m in reversed(more):  # the record's headline is the first measure's followed by the others' (result.run_study)
        tail = _strip_symbol(str(m.get("headline") or ""), record)
        if tail and head.endswith(" " + tail):
            head = head[:-len(tail) - 1]
    figs = record.get("figures") or {}
    parts = [{"figure": figs.get("measure") or {}, "raw": first.get("measure") or {}, "first": first, "status": record.get("status"), "headline": head,
              "groups": figs.get("groups"), "difference": figs.get("difference")}]
    for m in more:
        mf = m.get("figures") or {}
        parts.append({"figure": mf.get("measure") or {},
                      "raw": _first(m).get("measure") or {}, "first": _first(m),
                      "status": m.get("status"), "headline": m.get("headline"), "groups": mf.get("groups"), "difference": mf.get("difference")})
    return parts


# the words of render.period, in records of every version since Strata 11
_MINUTES_BEGIN = re.compile(r"one-minute prices (?:\(from|start (?:only )?on) (\d{4}-\d\d-\d\d)")


def not_stored(sessions: dict | None) -> int:
    """On how many exchange days between the first and the last day of a study no price is stored. They are in none of its counts, and "the next day" steps over them."""
    from strata.core import calendar as cal
    s = sessions or {}
    try:
        return max(0, len(cal.trading_days(date.fromisoformat(str(s["first"])), date.fromisoformat(str(s["last"])))) - int(s["in_period"]))
    except (KeyError, TypeError, ValueError):
        return 0


def by_minute(record: dict) -> dict | None:
    """{"since", "days", "selected", "unjudged"}: the part of its period a study can count, when it needs prices by the minute and these begin later than the period
    does. With daily prices since 1993 and minutes since 2016, "how often did the opening candle predict the day" rests on the days since 2016, and a page headed
    "1993 to 2026, 8,521 trading days" says something else. None when it needs no minutes, has them for the whole period, or counts a day before them too."""
    s = record.get("sessions") if isinstance(record.get("sessions"), dict) else {}
    m = _MINUTES_BEGIN.search(str(record.get("reading") or "")) if record.get("kind") == "study" else None
    raw = (record.get("_raw") or {}).get("first") if isinstance(record.get("_raw"), dict) else None
    if not m or not raw or not str(s.get("first") or "9") < m[1] <= str(s.get("last") or "") or not s.get("with_minute_bars"):
        return None
    parts = [raw, *(g for g in raw.get("groups") or [] if isinstance(g, dict))]
    for more in record.get("more") or []:
        a = ((more.get("_raw") or {}).get("first") or {}) if isinstance(more, dict) else {}
        parts += [a, *(g for g in a.get("groups") or [] if isinstance(g, dict))]
    if any(str(d) < m[1] for p in parts for d in _days_counted(p)):
        return None
    return {"since": m[1], "days": s["with_minute_bars"], "selected": sum(str(d) >= m[1] for d in raw.get("selected") or []),
            "unjudged": sum(str(d) >= m[1] for d in raw.get("not_evaluable") or [])}


def _without_outcome(record: dict, index: int, raw: dict, by_min: dict | None) -> dict:
    """{"no_outcome", "not_yet"}: how many of the days that meet the conditions have nothing to count, and how many of those only because the outcome is still to come
    (a question about the next day, on the last day stored). The others lack a price for good: the afternoon of an early close, a minute without a trade."""
    from strata.plan import stats as st
    chosen = ((record.get("_raw") or {}).get("first") or {}).get("selected")
    if raw.get("type") not in ("frequency", "statistics", "time_distribution") or not isinstance(chosen, list):
        return {}
    counted = {str(d) for d in _days_counted({"measure": raw})}
    without = [str(d) for d in chosen if str(d) not in counted and str(d) >= (by_min or {}).get("since", "")]
    plan = record.get("plan") or {}
    measure = [plan.get("measure"), *(plan.get("more_measures") or [])][index:index + 1]
    try:
        ahead = st.looks_ahead(measure)
    except (KeyError, TypeError, ValueError):  # a plan of another version
        ahead = 0
    last = max(counted, default="9")
    return {"no_outcome": len(without), "not_yet": min(ahead, sum(d > last for d in without))}


def _days_counted(part: dict) -> list:
    """The days a stored measure counts: those it has an outcome or a value for; of a plain count, the days themselves."""
    m = part.get("measure") or {}
    if m.get("type") == "frequency":
        return [*(m.get("hits") or []), *(m.get("misses") or [])]
    if m.get("type") == "count":
        return part.get("selected") or []
    return [v[0] for v in m.get("values") or [] if isinstance(v, (list, tuple)) and v]


def split_by_date(hits: list, misses: list) -> tuple[list[dict], list[dict]]:
    """By calendar year and by weekday: {k: hits, n: hits + misses, percent}."""
    ys: dict = defaultdict(lambda: [0, 0])
    ws: dict = defaultdict(lambda: [0, 0])
    for dates, hit in ((hits or [], 1), (misses or [], 0)):
        for d in dates:
            try:
                x = date.fromisoformat(str(d)[:10])
            except ValueError:
                continue
            ys[x.year][0] += hit
            ys[x.year][1] += 1
            ws[x.weekday()][0] += hit
            ws[x.weekday()][1] += 1
    year = [{"year": y, "k": k, "n": n, "percent": 100 * k / n if n else None} for y, (k, n) in sorted(ys.items())]
    week = [{"weekday": WEEKDAYS[w], "k": k, "n": n, "percent": 100 * k / n if n else None} for w, (k, n) in sorted(ws.items())]
    return year, week


def study_measures(record: dict) -> list[dict]:
    """The MeasureViews of a confirmed study (CONTRACT C): the plan's measure first, then each of `more`. [] when withheld."""
    if not confirmed(record) or record.get("kind") != "study":
        return []
    words, by_min = _measure_words(record), by_minute(record)
    out = []
    for i, p in enumerate(_measure_parts(record)):
        fig, raw = p["figure"], p["raw"]
        fig = {**fig, **_without_outcome(record, i, raw, by_min)}
        t = fig.get("type") or raw.get("type")
        by_y = by_w = values = None
        if t == "frequency" and ("hits" in raw or "misses" in raw):
            by_y, by_w = split_by_date(raw.get("hits") or [], raw.get("misses") or [])
        if t == "statistics":
            vs = [float(v) for _, v in raw.get("values") or [] if _num(v) is not None]
            values = {"n": len(vs), "histogram": histogram(vs)} if vs else None
        label = words[i]["label"] if i < len(words) and words[i]["label"] else _strip_symbol(str(p["headline"] or ""), record)
        # a study with groups: each group's own figure of this measure (its interval and the interval's method included) and the
        # comparison between the groups, as stored, so that a page shows them instead of the pooled figure alone (users r1, A9)
        groups = [{"label": g.get("label"), "figure": g.get("measure") or {}} for g in p.get("groups") or [] if isinstance(g, dict)]
        out.append({"index": i, "label": label, "type": t, "status": p["status"], "headline": p["headline"], "figure": fig,
                    "by_year": by_y, "by_weekday": by_w, "values": values,
                    **(_value_kind(record, i) if t == "statistics" else {"value_kind": None, "unit_label": None}),
                    "groups": groups or None, "difference": _named_test(_apart(p.get("difference"), p["first"])) if groups else None})
    return out


# the test behind a stored p-value, by the `method` the record keeps (a page prints it beside the chance sentence: #190, #241)
TEST_NAMES = {"z": "two-proportion z-test (two-sided)", "fisher_exact": "Fisher's exact test (two-sided)", "welch": "Welch's t-test (two-sided)",
              "sign_test": "sign test on the days they part on (exact, two-sided)", "shared_days": "t-test on what each day adds to the difference (two-sided)"}
TEST_NAMES |= {f"{k}_outside": f"{TEST_NAMES[k]}, against the days outside the smaller group" for k in ("z", "fisher_exact", "welch")}


# ----------------------------------------------------------------------------- the groups of a study, set against each other
NOT_THE_SAME_DAYS = 0.05   # groups are said to rest on other days when more than this part of a group's days are days another group could not be judged on


def _outcomes(group: dict) -> dict | None:
    """{day: outcome} of a group as calculated: 1 or 0 of a share, the value of an average; None of any other measure."""
    m = group.get("measure") or {}
    if m.get("type") == "frequency" and isinstance(m.get("hits"), list) and isinstance(m.get("misses"), list):
        return {**{str(d): 1 for d in m["hits"]}, **{str(d): 0 for d in m["misses"]}}
    if m.get("type") == "statistics" and isinstance(m.get("values"), list):
        return {str(d): float(v) for d, v in m["values"] if v is not None}
    return None


def same_ground(raw: dict | None) -> dict | None:
    """The groups of a study (as calculated) on the days all of them could be judged on, where that changes what is compared: a condition on prices by the minute has no
    answer on a day whose prices are stored by the day only, so its group begins later than the one beside it. {"unjudged": [(label, days)], "of": the days asked
    about, "days": those all could be judged on, "shares", "rows": [{"label", "k", "n", "percent"} or {"label", "n", "mean"}], "outcomes"}, or None."""
    groups = [g for g in (raw or {}).get("groups") or [] if isinstance(g, dict)]
    own = [_outcomes(g) for g in groups]
    if len(groups) < 2 or any(not isinstance(g.get("not_evaluable"), list) for g in groups) or any(not o for o in own) or len({(g.get("measure") or {}).get("type") for g in groups}) > 1:
        return None
    asked = {str(d) for d in raw.get("selected") or []}   # the days that meet the conditions the groups share; a day outside them is no loss to any group
    unjudged = [asked & {str(d) for d in g["not_evaluable"]} for g in groups]
    blind = set().union(*unjudged)
    kept = [{d: v for d, v in o.items() if d not in blind} for o in own]
    if max(1 - len(k) / len(o) for k, o in zip(kept, own)) <= NOT_THE_SAME_DAYS:
        return None
    shares = groups[0]["measure"]["type"] == "frequency"
    figure = lambda o: {"n": len(o), **({"k": sum(o.values()), "percent": 100 * sum(o.values()) / len(o)} if shares else {"mean": sum(o.values()) / len(o)})}  # noqa: E731
    return {"unjudged": [(str(g.get("label")), len(u)) for g, u in zip(groups, unjudged) if u], "of": len(asked), "days": len(asked - blind), "shares": shares,
            "rows": [{"label": str(g.get("label")), **(figure(o) if o else {"n": 0})} for g, o in zip(groups, kept)], "outcomes": kept}


def ground_words(ground: dict, value: Callable[[int, float], str]) -> str:
    """What `same_ground` found, in two sentences. `value(i, mean)` writes the average of group i in its unit."""
    from strata.plan import words as W
    rows, all_ = ground["rows"], "both" if len(ground["rows"]) == 2 else "all of them"
    by: dict = defaultdict(list)
    for label, n in ground["unjudged"]:
        by[n].append(f"\u201c{label}\u201d")
    said = W._and([f"{W._and(who)} could not be judged on {n:,}" for n, who in by.items()]) + f" of the {ground['of']:,} days, so the groups do not rest on the same days."
    if any(not r["n"] for r in rows):
        return said + f" There is no day on which {all_} could be, so they are not set against each other."
    figures = W._and([f"{r['label']} {pct(r['percent'])} ({_of(r['k'], r['n'])})" if ground["shares"] else f"{r['label']} {value(i, r['mean'])} ({W._n(r['n'], 'day')})" for i, r in enumerate(rows)])
    said += f" On the {W._n(ground['days'], 'day')} on which {all_} could be: {figures}"
    if ground["shares"] and len(rows) == 2:
        said += f", a difference of {abs(_points(rows[0]['percent'], rows[1]['percent'])):.1f} percentage points"
    return said + "."


def groups_apart(raw: dict | None) -> dict | None:
    """The difference of a study's two groups and its test, on the days both could be judged on (stats.two_groups); None for more groups, or measures that differ in kind."""
    from strata.plan import stats as st
    groups = [g for g in (raw or {}).get("groups") or [] if isinstance(g, dict)]
    ground = same_ground(raw)
    own = ground["outcomes"] if ground else [_outcomes(g) for g in groups]
    if len(own) != 2 or not all(own) or len({(g.get("measure") or {}).get("type") for g in groups}) > 1:
        return None
    shares = groups[0]["measure"]["type"] == "frequency"
    t = st.two_groups(own[0], own[1], shares)
    return t and {"difference_points" if shares else "difference_of_means": t["difference"], "p_value": t["p_value"], "method": t["method"], **({"on_days": ground["days"]} if ground else {})}


def _first(part: dict) -> dict:
    """The first calculation of a stored study, or of one of its further measures; {} where none is kept."""
    raw = part.get("_raw") if isinstance(part.get("_raw"), dict) else {}
    return raw.get("first") if isinstance(raw.get("first"), dict) else {}


def _apart(stored: dict | None, first: dict) -> dict:
    """The difference of a stored study's two groups, worked out from the days it keeps (an older version took the days in both for separate draws, and compared groups that
    rest on different days); as stored where it keeps none, or where no chance figure can be given."""
    again = groups_apart(first) if stored else None
    return {**stored, **again, **({"p_value": None} if stored.get("p_value_withheld") else {})} if again else stored or {}


def _in_unit(record: dict, i: int, x: float) -> str:
    """An average of group i in the unit of its measure."""
    plan = _plan(record)
    own = plan.groups[i].measure if plan is not None and i < len(plan.groups or []) else None
    try:
        return _fmt_measure(own, x, record.get("plan")) if own is not None else _value_text(record, 0, x)
    except Exception:  # noqa: BLE001
        return _value_text(record, 0, x)


def _named_test(diff: dict | None) -> dict | None:
    if not isinstance(diff, dict) or not diff:
        return None
    return {**diff, "test": TEST_NAMES.get(str(diff.get("method"))) if diff.get("p_value") is not None else None}


def _value_kind(record: dict, index: int) -> dict:
    """{"value_kind", "unit_label"} of a statistics measure: what sort of number its value is ("percent", "price", "points",
    "time", "count", "volume", "vix", "number") and the unit printed after a plain number ("bp", "$ per $10,000"; None: the bare
    number), so that a page writes each session's value in its unit. A percent change the plan scales by a constant is a
    "number", never a "percent" (contract C-1, users r2 A1; result.measure_unit). Both None when the plan cannot be read."""
    plan = _plan(record)
    try:
        from strata.plan import result as RS
        k, label = RS.measure_unit(plan.measures()[index], record.get("plan"))
        return {"value_kind": k, "unit_label": label}
    except Exception:  # noqa: BLE001
        return {"value_kind": None, "unit_label": None}


def _value_text(record: dict, index: int, x) -> str:
    """A value of a statistics measure in the measure's own unit (percent, dollars, points...)."""
    if _num(x) is None:
        return "n/a"
    plan = _plan(record)
    try:
        return _fmt_measure(plan.measures()[index], x, record.get("plan"))
    except Exception:  # noqa: BLE001
        return f"{float(x):,.4g}"


def _fmt_measure(m, x, plan=None) -> str:
    """A value of the statistics measure `m` (a plan node) in the unit a reader is shown: a percent change the plan scales by a
    constant is a number with its unit ("+14.79 bp"), never a percent (result.fmt_measure; users r2 A1, contract C-1)."""
    from strata.plan import result as RS
    return RS.fmt_measure(x, m, plan)


def _study_span(record: dict) -> int:
    """How many sessions the outcome of a study's measures spans (its own and its groups'), from the stored plan."""
    from strata.plan import stats as st
    plan = record.get("plan") or {}
    return max([st.horizon(plan.get("measure"))] + [st.horizon(g.get("measure")) for g in plan.get("groups") or [] if isinstance(g, dict)])


def _overlap_why(span: int) -> str | None:
    """Why a study whose outcome spans several sessions gets no chance figure. A record stored before V13 still carries the
    z-test that takes those sessions as independent; it is not repeated as a conclusion."""
    from strata.plan import stats as st
    if span < st.OVERLAP_SPAN:
        return None
    return (f"{st.span_words(span)} and they are not independent draws; "
            "a test that takes them as independent would overstate the certainty several times over")


def _overlaps(fig: dict, span: int) -> bool:
    return bool(fig.get("interval_method") or fig.get("interval_withheld") or _overlap_why(span))


def _range_words(fig: dict, iv, span: int, say, what: str, method: bool = True) -> str:
    """The 95% range in a sentence. `method` False (the short view's large sentence) leaves out how the blocks were drawn: the lead
    says the plain meaning, and the method stays in the small print of the "How many sessions" finding (users_r2 B2)."""
    if fig.get("interval_withheld"):
        return f" No 95% range is given for the {what}: {fig['interval_withheld']}."
    if not (isinstance(iv, list) and len(iv) == 2 and all(_num(x) is not None for x in iv)):
        return ""
    text = f" The 95% range for the {what} is {say(iv[0])} to {say(iv[1])}"
    if fig.get("interval_method"):
        if not method:
            return text + "; it allows for neighbouring sessions sharing the outcome."
        return text + f"; it allows for neighbouring sessions sharing the outcome ({fig['interval_method'].split(', because')[0]})."
    if _overlap_why(span):  # stored before V13: the range takes overlapping sessions as independent
        from strata.plan import stats as st
        reach = "the outcome counts a streak with no fixed length" if span >= st.UNBOUNDED_SPAN else f"the outcome spans {span} sessions"
        return text + (f", but it takes each session as independent although {reach} and neighbouring "
                       "sessions share it, so the real range is wider.")
    return text + "."


def study(record: dict) -> dict:
    """The findings of a study (CONTRACT D). A withheld record gets one finding saying so, with no number."""
    if not confirmed(record):
        return _no_result_insight(record) if no_result(record) else _withheld_insight(record)
    out: list[dict] = []
    ms = study_measures(record)
    first = ms[0] if ms else {}
    fig = first.get("figure") or {}
    t = fig.get("type")
    sample: dict = {}
    allf = record.get("figures") or {}
    grouped = bool(allf.get("groups")) or allf.get("split") is not None
    # a study by groups (or split into bands) answers with its groups; the plan's own measure over every session is then not
    # the answer, and its figures are left to the measure views
    span = _study_span(record)
    if t == "frequency" and fig.get("n") is not None and not grouped:
        n = int(fig["n"])
        iv = fig.get("interval_95")
        sample = {"n": n, "k": fig.get("k"), "percent": fig.get("percent"), "interval_95": iv, "too_few": n < SMALL_SAMPLE}
        text = f"Counted on {n:,} session{'s' if n != 1 else ''}."
        text += _range_words(fig, iv, span, lambda v: pct(v), "share")
        if n < SMALL_SAMPLE:
            text += f" Fewer than {SMALL_SAMPLE} sessions are too few to say much."
        out.append(_finding("sample", "caution" if n < SMALL_SAMPLE or _overlaps(fig, span) else "plain", "How many sessions", text, sample))
        b = fig.get("baseline") or {}
        other = fig.get("against_other_sessions")
        other_n = int(_num((other or {}).get("other_n")) or 0)
        smaller = min(n, other_n)
        withheld = (other or {}).get("p_value_withheld") or (_overlap_why(span) if other else None)
        if other and other_n < SMALL_SAMPLE:
            # the sessions the conditions left out are too few to compare with (often the sessions on which the outcome
            # cannot happen at all, such as a flat first candle): no comparison, and none with every session either
            pass
        elif other and (_num(other.get("p_value")) is not None or withheld):
            pv = _num(other.get("p_value"))
            # the selected sessions are the subject: "it was 52.8% of 6,673: 5.2 points lower" was read as the selected days
            # being lower, when the subject was the others (users_r2 A17)
            text = (f"Here it was {pct(fig.get('percent'))}, against {pct(other['other_percent'])} on the {other_n:,} other "
                    f"sessions with a value: {_gap_words(fig['percent'], other['other_percent'])}.")
            # the size of BOTH sides decides whether a chance figure means anything (as for two groups): a pooled z-test on
            # one qualifying session against thousands gave p 1e-08 where the exact chance was 0.03
            if n < SMALL_SAMPLE:
                text += (f" With fewer than {SMALL_SAMPLE} sessions meeting the conditions, the sample is too small to say whether the "
                         "difference is more than chance.")
            elif other_n < OTHER_ENOUGH:
                text += f" Fewer than {OTHER_ENOUGH} other sessions are too few to draw a conclusion from the difference."
            elif withheld:
                text += f" No chance figure is given: {withheld}."
            elif n < OTHER_ENOUGH:
                text += (f" If both had one underlying rate, a difference this large or larger would come up {times_in_100(pv)} by chance; "
                         f"with fewer than {OTHER_ENOUGH} sessions meeting the conditions, take that with caution.")
            else:
                text += f" If both had one underlying rate, a difference this large or larger would come up {times_in_100(pv)} by chance."
            numbers = dict(other)
            if withheld:
                numbers["p_value"], numbers["p_value_withheld"] = None, withheld
            out.append(_finding("baseline", "caution" if smaller < OTHER_ENOUGH or withheld else "plain", "Against the other sessions", text,
                                numbers))
        elif b.get("n") and b.get("n") != n:
            out.append(_finding("baseline", "plain", "Against every session",
                                f"On all {b['n']:,} sessions with a value it was {pct(b.get('percent'))}, "
                                f"against {pct(fig.get('percent'))} here.", dict(b)))
        yrs = [y for y in first.get("by_year") or [] if y["n"]]
        rng = _year_range(yrs)
        said = _year_sentence(yrs)
        if said:
            full = [y for y in yrs if y["n"] >= YEAR_MIN_SESSIONS]
            lo, hi = (rng[0], rng[1]) if rng else (full[0], full[0])
            out.append(_finding("years", "plain", "Year by year", said,
                                {"years": yrs, "lowest": lo, "highest": hi, "min_sessions": YEAR_MIN_SESSIONS}))
    elif t == "statistics" and fig.get("n") is not None and not grouped:
        n = int(fig["n"])
        iv = fig.get("mean_interval_95")
        sample = {"n": n, "mean": fig.get("mean"), "median": fig.get("median"), "interval_95": iv, "too_few": n < SMALL_SAMPLE}
        text = f"Measured on {n:,} session{'s' if n != 1 else ''}."
        text += _range_words(fig, iv, span, lambda v: _value_text(record, 0, v), "average")
        if n < SMALL_SAMPLE:
            text += f" Fewer than {SMALL_SAMPLE} sessions are too few to say much."
        out.append(_finding("sample", "caution" if n < SMALL_SAMPLE or _overlaps(fig, span) else "plain", "How many sessions", text, sample))
    # the other measures
    if len(ms) > 1 and t == "frequency":
        cmp = [m for m in ms[1:] if (m.get("figure") or {}).get("type") == "frequency" and m["figure"].get("percent") is not None]
        if cmp and fig.get("percent") is not None:
            bits = []
            for m in cmp:
                d = _points(fig["percent"], m["figure"]["percent"])
                rel = "higher than" if d > 0 else "lower than" if d < 0 else "the same as"
                gap = f" {abs(d):.1f} points" if d else ""
                bits.append(f"{pct(fig['percent'])} is{gap} {rel} the {pct(m['figure']['percent'])} of the other measure, {m['label']}")
            out.append(_finding("measures", "plain", "Against the other measures", "; ".join(bits) + ".",
                                {"first": fig.get("percent"), "others": [m["figure"]["percent"] for m in cmp]}))
    # groups
    rows = study_groups(record)
    gf = [g for g in rows if g["type"] == "frequency" and g["n"]]
    if len(gf) > 1:
        word = "groups" if allf.get("groups") else "bands"
        split_type = ((record.get("plan") or {}).get("split_by") or {}).get("type") if isinstance((record.get("plan") or {}).get("split_by"), dict) else None
        word = {"weekday": "weekdays", "month": "months", "quarter": "quarters", "year": "years"}.get(split_type, word)
        if split_type in ("month", "quarter"):  # stored as "1".."12" / "1".."4": named, so "(12, 278 of 577)" is not read as a count
            name = (lambda x: _MONTH_NAMES[int(x) - 1]) if split_type == "month" else (lambda x: f"Q{int(x)}")
            gf = [{**g, "label": name(g["label"])} if str(g["label"]).isdigit() else g for g in gf]
        said, lo, hi = _range_sentences(gf, word)
        text = " ".join(said)
        small = [g for g in gf if g["small"]]
        diff, ground = _apart(allf.get("difference"), _first(record)), same_ground(_first(record)) if allf.get("groups") else None
        dwhy, beside = diff.get("p_value_withheld") or (_overlap_why(span) if diff else None), ground["rows"] if ground else gf
        if ground:
            text += " " + ground_words(ground, lambda i, x: _in_unit(record, i, x))
        if (_num(diff.get("p_value")) is not None or dwhy) and len(gf) == 2:
            if min(g["n"] for g in beside) < OTHER_ENOUGH:
                text += f" With fewer than {OTHER_ENOUGH} sessions in a group, no conclusion is drawn from the difference."
            elif dwhy:
                text += f" No chance figure is given for the difference: {dwhy}."
            else:
                # the difference as the two shares above show it (users_r2 A17: differences from the rounded figures shown)
                text += (f" If both groups had one underlying rate, a difference of {abs(_points(beside[0]['percent'], beside[1]['percent'])):.1f} points "
                         f"or more would come up "
                         f"{times_in_100(diff['p_value'])} by chance.")
        nums = {"lowest": lo["label"], "highest": hi["label"]}
        if len(gf) >= 3:
            sentence, nums["spread"] = _spread_test(record, gf, word, span)
            text += sentence
        out.append(_finding("groups", "caution" if small else "plain", "Group by group", text, nums))
    out.append(NOT_A_PROMISE_STUDY)
    return {"findings": out, "concentration": None, "by_year": (first.get("by_year") or []) if ms else [], "sample": sample or None,
            "groups": study_groups(record)}


_MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def _spread_test(record: dict, gf: list[dict], word: str, span: int) -> tuple[str, dict]:
    """One chance figure for three or more frequency groups at once (stats.k_proportions, a chi-square test of equal rates),
    worked out at read time from the stored counts: (the sentence, starting with a space; {"test", "chi2", "df", "p_value",
    "sentence"} or {"withheld": why}). Withheld under the gates of two groups (an outcome spanning several sessions, a group
    under OTHER_ENOUGH sessions) and when groups share sessions or an expected count is under 5. Never a figure for the pair
    of the highest and the lowest group: picked after seeing the table, that gap would look rarer than it is."""
    from strata.plan import stats as st
    allf = record.get("figures") or {}
    plan = record.get("plan") or {}
    by_year = isinstance(plan.get("split_by"), dict) and plan["split_by"].get("type") == "year"
    n = len(gf)
    why = None
    if _overlap_why(span):
        why = _overlap_why(span)
    elif any(_overlaps((g.get("measure") or {}), span) for g in (allf.get("groups") or allf.get("split") or []) if isinstance(g, dict)):
        why = "the sessions' outcomes overlap, so they are not independent draws"
    elif min(g["n"] for g in gf) < OTHER_ENOUGH:
        why = f"a {word[:-1]} has fewer than {OTHER_ENOUGH} sessions"
    elif allf.get("groups"):
        # groups written as conditions can hold the same session; the raw calculation keeps each group's list of sessions
        raw = (((record.get("_raw") or {}).get("first") or {}).get("groups")) or []
        lists = [g.get("selected") for g in raw if isinstance(g, dict)]
        if len(lists) != len(allf["groups"]) or not all(isinstance(x, list) for x in lists):
            why = f"which sessions each {word[:-1]} holds is not stored, so it cannot be shown that no session is in two of them"
        else:
            seen: set = set()
            for sel in map(set, lists):
                if seen & sel:
                    why = f"some sessions are in more than one {word[:-1]}, so the {word} are not separate samples"
                    break
                seen |= sel
    r = None if why else st.k_proportions([int(g["k"]) for g in gf], [int(g["n"]) for g in gf])
    if why is None and r is None:
        why = f"some {word} have too few sessions with the outcome (or without it) for the test to be reliable"
    if why:
        sentence = f" No chance figure is given for the spread across the {n} {word}: {why}."
        return sentence, {"withheld": why, "sentence": sentence.strip()}
    test = (f" The test is Pearson's chi-square test that all {n} {word} share one rate (chi-square {r['chi2']:.2f}, {r['df']} degrees "
            "of freedom); it takes each session as an independent draw.")
    if by_year:
        sentence = (f" If every year had one underlying rate, differences between the years this large would come up "
                    f"{times_in_100(r['p_value'])} by chance, "
                    + ("so the years differed more than chance would explain (at the usual 5% level)." if r["p_value"] < 0.05
                       else "so chance alone could explain how much the years differed.") + test)
    else:
        sentence = (f" If all {n} {word} had one underlying rate, a spread this wide would come up {times_in_100(r['p_value'])} by "
                    "chance. That one figure is for the whole table: the gap between the highest and the lowest alone, picked after "
                    "seeing them, would look rarer than it is." + test)
    return sentence, {"test": "chi_square", "chi2": r["chi2"], "df": r["df"], "p_value": r["p_value"], "sentence": sentence.strip()}


def _band_label(label: str, kind: str | None) -> str:
    """A band of a split as stored ("-1 to -0.5", "1 or more") with its unit when the split value is a percentage."""
    if kind != "percent":
        return label
    return re.sub(r"(?<![\d.])(-?\d+(?:\.\d+)?)(?![\d.%])", r"\1%", label)


def study_groups(record: dict) -> list[dict]:
    """The groups of a confirmed study, side by side, for the page: [{"label", "definition", "type", "k", "n", "percent",
    "interval_95", "value", "small"}]. A study with groups (plan.groups) gives each group's own conditions (and its own
    measure when it has one) as its definition; a study split into bands gives each band in the unit of the split value.
    [] for a study without groups, or a withheld one."""
    if not confirmed(record) or record.get("kind") != "study":
        return []
    allf = record.get("figures") or {}
    plan = _plan(record)
    out: list[dict] = []
    if allf.get("groups"):
        defs: list[str] = []
        try:
            from strata.plan import render
            for g in plan.groups:
                bits = [render.condition(c) for c in g.where]
                d = "sessions on which " + " and ".join(bits) if bits else "every session"
                if g.measure is not None:
                    d += f"; counted: {render.measure(g.measure)}"
                defs.append(d)
        except Exception:  # noqa: BLE001
            defs = []
        rows = [(g.get("label"), g, defs[i] if i < len(defs) else None) for i, g in enumerate(allf["groups"]) if isinstance(g, dict)]
    elif allf.get("split"):
        kind = None
        try:
            from strata.plan import validate as V
            if plan.split_by is not None and getattr(plan.split_by, "type", None) == "buckets":
                kind = V.kind(plan.split_by.value)
        except Exception:  # noqa: BLE001
            kind = None
        rows = [(_band_label(str(g.get("group")), kind), g, None) for g in allf["split"] if isinstance(g, dict)]
    else:
        return []
    for i, (label, g, d) in enumerate(rows):
        m = g.get("measure") or {}
        t = m.get("type")
        row = {"label": str(label), "definition": d, "type": t, "k": m.get("k"), "n": m.get("n"), "percent": m.get("percent"),
               "interval_95": m.get("interval_95"), "value": None, "small": (m.get("n") or 0) < SMALL_SAMPLE, "unjudged": g.get("not_evaluable") or 0}
        if t == "statistics" and m.get("n"):
            own = plan.groups[i].measure if plan is not None and allf.get("groups") and i < len(plan.groups) else None
            try:
                row["value"] = _fmt_measure(own, m.get("mean"), record.get("plan")) if own is not None else _value_text(record, 0, m.get("mean"))
            except Exception:  # noqa: BLE001
                row["value"] = _value_text(record, 0, m.get("mean"))
        out.append(row)
    return out


# ----------------------------------------------------------------------------- the answer
MISSING_PRICES_REASON = ("Withheld: some recorded option prices that these trades were held through were never downloaded, so it is not "
                         "known how those positions could have been closed, and no figure is given.")


def missing_prices_only(record: dict) -> bool:
    """A backtest withheld for one cause alone: recorded prices its trades were held through were never downloaded (every failed
    check is the coverage check). Nothing is wrong with the plan, and fetching them is the way out."""
    if record.get("kind") != "backtest" or record.get("status") != "withheld":
        return False
    checks = (record.get("check") or {}).get("checks") or []
    names = {str(c.get("name")) for c in checks if isinstance(c, dict) and not c.get("ok")}
    return names == {"coverage"}


def withheld_reason(record: dict) -> str:
    """Why a result is withheld, in words without a single number (from the record's own check)."""
    if missing_prices_only(record):
        return MISSING_PRICES_REASON
    try:
        from strata.plan import result as RS
        said = RS.withheld_headline(record)
    except Exception:  # noqa: BLE001
        said = ""
    keep = [s for s in re.split(r"(?<=[.])\s+", said) if s and not re.search(r"\d", s)]
    lead = keep[0] if keep else ""
    if not lead or "withheld" not in lead.lower():
        lead = ("Withheld: a check of this backtest failed, so no figure is given." if record.get("kind") == "backtest" else
                "Withheld: two independent calculations of this plan do not agree, so no figure is given.")
    if record.get("kind") == "backtest" and lead.startswith("Withheld: a check"):
        checks = (record.get("check") or {}).get("checks") or []
        names = [str(c.get("name")) for c in checks if isinstance(c, dict) and not c.get("ok") and c.get("name")]
        names = list(dict.fromkeys(n for n in names if not re.search(r"\d", n)))   # a name once (two checks can share one)
        if names:
            lead = lead[:-1] + f" (failed: {', '.join(names[:3])})."
    return lead


def answer(record: dict) -> dict:
    """{"lead": one or two plain sentences that answer the question, "points": up to four short supporting sentences}."""
    if no_result(record):
        # every check passed and nothing qualified: an answer of "none", with the reasons (never "withheld": users r1 #297)
        if record.get("kind") == "backtest":
            return _answer_backtest(record)
        return {"lead": str(record.get("headline") or "No session met the conditions."), "points": [], "figure": None, "short": [], "counted": None}
    if not confirmed(record):
        if missing_prices_only(record):
            # not a failure of the plan or of a calculation: said as what it is, once, with the way out
            lead = ("This result gives no answer yet: some recorded option prices that its trades were held through were never downloaded, "
                    "so no figure is given. That is a gap in the stored data, not a fault in the plan: once they are fetched, the plan can "
                    "be run again.")
        else:
            lead = "The figures of this result are withheld, so it gives no answer. " + withheld_reason(record)
        out = {"lead": lead, "points": []}
        return {**out, "figure": None, "short": [], "counted": None} if record.get("kind") == "study" else out
    if record.get("kind") == "backtest":
        return _answer_backtest(record)
    return {**_answer_study(record), **_study_short(record)}


def _answer_backtest(record: dict) -> dict:
    trades = _trades(record)
    fig = record.get("figures") or {}
    tested = ((record.get("period") or {}).get("tested") or {})
    start = tested.get("start") or (min(t["entry_date"] for t in trades) if trades else None)
    end = tested.get("end") or (max(t["entry_date"] for t in trades) if trades else None)
    span = f"from {day_words(start)} to {day_words(end)}"
    dated = [str(t["entry_date"]) for t in trades if t.get("entry_date")]
    if dated:
        # "Over N trades from ..." runs from the first trade to the last, not the tested period's first and last sessions: "from 18
        # Jan 2024" read wrong when no trade was made on 18 Jan (users r2 D3)
        span = f"from {day_words(min(dated))} to {day_words(max(dated))}"
    if not trades:
        why = skipped_words(record)
        return {"lead": f"{'No position of the rule was closed' if open_positions(record) else 'The rule made no trade'} {span}" + (f": {why}." if why else "."), "points": []}
    c = costs(trades)
    n, net = len(trades), c["net"]
    took = c["slippage"] + c["commissions"]
    verb = f"made {money(net)}" if round(net, 2) > 0 else (f"lost {money(-net)}" if round(net, 2) < 0 else "broke even")
    lead = f"Over {n:,} trade{'s' if n != 1 else ''} {span} this {verb}"
    if round(took, 2) > 0:
        b = c["before_costs"]
        bverb = f"made {money(b)}" if round(b, 2) > 0 else (f"lost {money(-b)}" if round(b, 2) < 0 else "broke even")
        lead += f" after costs. Before costs it {bverb}; costs took {money(took)}."
    else:
        lead += ", with no costs assumed."
    if modeled(record):
        lead = f"{MODELED}: {lead[:1].lower()}{lead[1:]}"
    wins = sum(1 for t in trades if float(t.get("pnl") or 0) > 0)
    points = [f"{wins:,} of {n:,} trades ({pct(100 * wins / n)}) made money." if n > 1 else f"Its one trade {'made' if wins else 'did not make'} money."]
    dd, ddp = _num(fig.get("max_drawdown_dollars")), _num(fig.get("max_drawdown_percent"))
    if dd is not None:
        points.append(f"The largest fall from a peak was {money(dd)}" + (f" ({pct(ddp)} of the account)." if ddp is not None else "."))
    pnl = [float(t.get("pnl") or 0) for t in trades]
    best, worst = max(pnl), min(pnl)
    bw = f"The best trade {'made' if best >= 0 else 'lost'} {money(abs(best))}"
    bw += f" and the worst {'lost' if worst < 0 else 'made'} {money(abs(worst))}." if n > 1 else "."
    points.append(bw)
    test = trade_test(trades, fig)
    iv = test["interval_95"]
    if isinstance(iv, list) and len(iv) == 2 and all(_num(x) is not None for x in iv):
        points.append(f"The 95% range for the average trade is {money(iv[0])} to {money(iv[1])}"
                      + ("; it includes zero." if iv[0] <= 0 <= iv[1] else
                         (f", but the sample has too few large {'losses' if test['tail'] else 'wins'} to rely on it." if test["tail"] or test["lift"] else
                          f", but {n:,} trades are too few to rely on it." if n < SMALL_SAMPLE else "."))
                      + (" It treats each session's overlapping trades as one draw." if test["method"] == "sessions" else ""))
    return {"lead": lead, "points": points[:4]}


def _answer_study(record: dict) -> dict:
    ms = study_measures(record)
    words = _measure_words(record)
    if not ms:
        return {"lead": str(record.get("headline") or ""), "points": []}
    first = ms[0]
    fig = first.get("figure") or {}
    groups = (record.get("figures") or {}).get("groups")
    split = (record.get("figures") or {}).get("split")
    points: list[str] = []
    if groups or split is not None:
        lead = str(record.get("headline") or "")
        ins = study(record)
        points = [f["text"] for f in ins["findings"] if f["id"] == "groups"]
        return {"lead": lead, "points": points[:4]}
    if fig.get("type") == "frequency" and fig.get("n"):
        outcome = words[0]["outcome"] if words and words[0]["outcome"] else None
        if outcome:
            lead = f"On {fig['k']:,} of {fig['n']:,} {_who(record)} ({pct(fig.get('percent'))}), {outcome}."
        else:
            lead = _strip_symbol(str(first.get("headline") or record.get("headline") or ""), record)
        others = [m for m in ms[1:] if (m.get("figure") or {}).get("type") == "frequency" and m["figure"].get("percent") is not None]
        if others and fig.get("percent") is not None:
            bits = []
            for m in others[:3]:
                d = round(fig["percent"] - m["figure"]["percent"], 1)
                rel = "higher than" if d > 0 else "lower than" if d < 0 else "the same as"
                other = words[m["index"]]["outcome"] if m["index"] < len(words) and words[m["index"]]["outcome"] else None
                bits.append(f"{rel} the {pct(m['figure']['percent'])} of {_who(record)} on which {other}" if other else
                            f"{rel} {pct(m['figure']['percent'])} for {m['label']}")
            lead += " That is " + "; and ".join(bits) + "."
        iv = fig.get("interval_95")
        if isinstance(iv, list) and len(iv) == 2:
            points.append(f"The 95% range for the share is {pct(iv[0])} to {pct(iv[1])}.")
        # the rate on every session with a value, conditions or not, is left out here: when the conditions leave out only
        # sessions on which the outcome cannot happen it reads as a finding and is none (see study(), "baseline")
        said = _year_sentence([y for y in first.get("by_year") or [] if y["n"]], counts=False)
        if said:
            points.append(said)
        if fig["n"] < SMALL_SAMPLE:
            points.append(f"Fewer than {SMALL_SAMPLE} sessions are too few to say much.")
        return {"lead": lead, "points": points[:4]}
    # statistics, time_distribution, path, race, rows, count: the stored sentence states the main figures (result.state)
    lead = _strip_symbol(str(first.get("headline") or record.get("headline") or ""), record)
    if fig.get("type") == "statistics":
        iv = fig.get("mean_interval_95")
        if isinstance(iv, list) and len(iv) == 2:
            points.append(f"The 95% range for the average is {_value_text(record, 0, iv[0])} to {_value_text(record, 0, iv[1])}.")
        if fig.get("n") is not None and fig["n"] < SMALL_SAMPLE:
            points.append(f"Fewer than {SMALL_SAMPLE} sessions are too few to say much.")
    for m in ms[1:3]:
        h = _strip_symbol(str(m.get("headline") or ""), record)
        if h:
            points.append(h)
    return {"lead": lead, "points": points[:4]}


# ----------------------------------------------------------------------------- the short answer of a study
def _conditions_words(record: dict) -> str:
    """The study's conditions in the record's own words, joined with "and" ("" when there are none)."""
    texts = [str(c.get("text")) for c in record.get("conditions") or [] if isinstance(c, dict) and c.get("text")]
    if not texts and (record.get("plan") or {}).get("where"):
        plan = _plan(record)
        try:
            from strata.plan import render
            texts = [render.condition(c) for c in plan.where]
        except Exception:  # noqa: BLE001
            texts = []
    return " and ".join(texts)


def _value_words(record: dict, index: int) -> str | None:
    """What a statistics measure takes on each session, in the plan's own words ("the percent change from ...")."""
    plan = _plan(record)
    try:
        from strata.plan import render
        v = plan.measures()[index].value
        with render._phrase(v):
            return render.value(v)
    except Exception:  # noqa: BLE001
        return None


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def _counted(record: dict, ms: list[dict], words: list[dict]) -> str | None:
    """The exact wording of what was counted, in one sentence."""
    if not ms:
        return None
    first = ms[0]
    conds = _conditions_words(record)
    allf = record.get("figures") or {}
    plan = _plan(record)
    outcome = words[0]["outcome"] if words and words[0].get("outcome") else None
    if first.get("type") == "frequency" and outcome:
        what = f"Sessions on which {outcome}"
    elif first.get("type") == "statistics" and _value_words(record, 0):
        what = f"{_cap(_value_words(record, 0))} on each session" + (f" on which {conds}" if conds else "")
        conds = ""
    else:
        what = _cap(str(first.get("label") or ""))
    if allf.get("groups") and plan is not None and any(g.measure is not None for g in plan.groups):
        try:
            from strata.plan import render
            bits = [f"{g.label}: {render.measure(g.measure) if g.measure is not None else first.get('label')}" for g in plan.groups]
            return "Each group counts its own measure. " + "; ".join(bits) + "."
        except Exception:  # noqa: BLE001
            pass
    if allf.get("groups"):
        what += ", counted separately in each group"
    elif allf.get("split"):
        band = None
        try:
            from strata.plan import render
            with render._phrase(plan.split_by.value):
                band = render.value(plan.split_by.value)
        except Exception:  # noqa: BLE001
            band = None
        what += f", counted separately in each band of {band}" if band else ", counted separately in each band"
    if conds:
        what += f", out of the sessions on which {conds}" if first.get("type") == "frequency" else f", over the sessions on which {conds}"
    return what.rstrip(".") + "."


def _of(k, n) -> str:
    return f"{int(k):,} of {int(n):,}"


def _range_sentences(freq: list[dict], word: str) -> tuple[list[str], dict, dict]:
    """The lowest and highest share among groups (rows of study_groups), over the groups with at least SMALL_SAMPLE
    sessions when there are two or more of them; the smaller ones are named as too few to say much. Calendar years use the one
    year cutoff, YEAR_MIN_SESSIONS (the short view said "years of 30 sessions or more" beside the page's 20: users_r2 A3)."""
    cut = YEAR_MIN_SESSIONS if word == "years" else SMALL_SAMPLE
    small = lambda g: (g["n"] or 0) < cut  # noqa: E731
    big = [g for g in freq if not small(g)]
    if word == "years" and len(big) == 1:
        # one year alone is no range ("from 57.1% in 2008 ... to 57.1% in 2008": users_r2 A17)
        g, left = big[0], len(freq) - 1
        said = [f"Only {g['label']} had {cut} sessions or more: {pct(g['percent'])} ({_of(g['k'], g['n'])})."]
        if left:
            said.append(f"The other {left} have fewer than {cut} sessions each, too few to say much.")
        return said, g, g
    pool = big if len(big) >= 2 else freq
    lo = min(pool, key=lambda g: g["percent"])
    hi = max(pool, key=lambda g: g["percent"])
    rng = (f"from {pct(lo['percent'])} ({lo['label']}, {_of(lo['k'], lo['n'])}) "
           f"to {pct(hi['percent'])} ({hi['label']}, {_of(hi['k'], hi['n'])})")
    left = len(freq) - len(pool)
    if left:
        said = [f"Across the {len(pool)} {word} with {cut} sessions or more, the share ran {rng}.",
                f"The other {left} have fewer than {cut} sessions each, too few to say much."]
    else:
        said = [f"Across {len(freq)} {word} the share ran {rng}."]
        n_small = sum(1 for g in freq if small(g))
        if n_small:
            said.append(f"{n_small} of them {'has' if n_small == 1 else 'have'} fewer than {cut} sessions, too few to say much.")
    return said, lo, hi


def _group_short(record: dict) -> list[str]:
    """The groups (or bands) of a study, side by side, in one to three short sentences."""
    rows = study_groups(record)
    split = not (record.get("figures") or {}).get("groups")
    word = "bands" if split else "groups"
    freq = [g for g in rows if g["type"] == "frequency" and g["n"]]
    stats = [g for g in rows if g["type"] == "statistics" and g["n"]]
    ground = None if split else same_ground(_first(record))
    if freq and len(freq) <= 4:
        out = [" ".join(f"{_cap(g['label'])}: {pct(g['percent'])} ({_of(g['k'], g['n'])})." for g in freq)]
        if len(freq) == 2:
            a, b = ground["rows"] if ground else freq
            p = _num(_apart((record.get("figures") or {}).get("difference"), _first(record)).get("p_value"))
            s = ground_words(ground, lambda i, x: _in_unit(record, i, x))[:-1] if ground else f"The difference is {abs(_points(a['percent'], b['percent'])):.1f} points"  # of the shares as shown
            if min(a["n"], b["n"]) < OTHER_ENOUGH:
                s += f"; with fewer than {OTHER_ENOUGH} sessions in a group it is too small a sample to draw a conclusion"
            elif p is not None:
                s += f", which chance alone would give {times_in_100(p)}"
            out.append(s + ".")
        elif ground:
            out.append(ground_words(ground, lambda i, x: _in_unit(record, i, x)))
        small = [g for g in freq if g["small"]]
        if small:
            out.append(f"{len(small)} of the {word} {'has' if len(small) == 1 else 'have'} fewer than {SMALL_SAMPLE} sessions, "
                       "too few to say much.")
        return out
    if freq:
        return _range_sentences(freq, word)[0]
    if stats:
        return [" ".join(f"{_cap(g['label'])}: an average of {g['value']} ({int(g['n']):,} sessions)." for g in stats[:4]),
                *([ground_words(ground, lambda i, x: _in_unit(record, i, x))] if ground else [])]
    return []


def _study_short(record: dict) -> dict:
    """{"figure": {"value", "caption"} | None, "short": [one or two short sentences], "counted": <what was counted>} for a
    confirmed study (QA1 section 1): the figure the eye lands on, the comparison in plain words (never the condition tree),
    and the exact wording of what was counted, once."""
    ms = study_measures(record)
    words = _measure_words(record)
    if not ms:
        return {"figure": None, "short": [], "counted": None}
    counted = _counted(record, ms, words)
    allf = record.get("figures") or {}
    if allf.get("groups") or allf.get("split"):
        return {"figure": None, "short": _group_short(record), "counted": counted}
    first = ms[0]
    fig = first.get("figure") or {}
    t = first.get("type")
    short: list[str] = []
    figure = None
    if t == "frequency" and fig.get("n"):
        n = int(fig["n"])
        figure = {"value": pct(fig.get("percent")), "caption": f"{_of(fig['k'], n)} sessions"}
        others = [m for m in ms[1:] if (m.get("figure") or {}).get("type") == "frequency" and m["figure"].get("n")]
        for m in others[:2]:
            g = m["figure"]
            name = f"A {ORDINALS[m['index']] if m['index'] < len(ORDINALS) else 'further'} measure"
            # the measure named, not only numbered: "A second measure ... came to 43.1%" left the reader to guess which (#195)
            said = (words[m["index"]].get("outcome") or "") if m["index"] < len(words) else ""
            where = "on the same sessions" if int(g["n"]) == n else f"on {int(g['n']):,} sessions"
            if said and len(said) <= 100:
                where += f", how often {said},"
            # each measure against ITS OWN baseline (every session with a value): "54.3%: 3.7 points higher" was read as better
            # than ordinary days, when it was higher than the first measure (users_r2 A17); without a baseline, the comparison
            # with the first measure says that it is one
            gb = g.get("baseline") or {}
            if _num(gb.get("percent")) is not None and gb.get("n"):
                gap = (f"against {pct(gb['percent'])} on every session with a value ({int(gb['n']):,}): "
                       f"{_gap_words(g['percent'], gb['percent'])}")
            else:
                gap = f"{_gap_words(g['percent'], fig['percent'])} than the first measure's {pct(fig['percent'])}"
                gap = gap.replace("the same to one decimal than", "the same to one decimal as")
            short.append(f"{name} {where} came to {pct(g['percent'])} ({_of(g['k'], g['n'])}), {gap}.")
        if not others:
            other = fig.get("against_other_sessions") or {}
            on = int(_num(other.get("other_n")) or 0)
            iv = fig.get("interval_95")
            span = _study_span(record)
            # both sides must be large enough (a handful of qualifying sessions makes a z-test meaningless), and an outcome
            # spanning several sessions gets no chance figure at all
            if min(on, n) >= OTHER_ENOUGH and _num(other.get("p_value")) is not None and not _overlap_why(span):
                # the selected sessions are the subject of the comparison (users_r2 A17)
                short.append(f"That is {_gap_words(fig['percent'], other['other_percent'])} than the "
                             f"{pct(other['other_percent'])} on the {on:,} sessions the conditions left out; chance alone would give "
                             f"a gap this large {times_in_100(other['p_value'])}.".replace("the same to one decimal than", "the same to one decimal as"))
            else:
                said = _range_words(fig, iv, span, lambda x: pct(x), "share", method=False).strip()
                if said:
                    short.append(said)
        if n < SMALL_SAMPLE:
            short.append(f"Fewer than {SMALL_SAMPLE} sessions are too few to say much.")
    elif t == "statistics" and fig.get("n"):
        n = int(fig["n"])
        v = lambda x: _value_text(record, 0, x)  # noqa: E731
        figure = {"value": v(fig.get("mean")), "caption": f"the average over {n:,} sessions"}
        bits = []
        if _num(fig.get("median")) is not None:
            bits.append(f"The median was {v(fig['median'])}")
        if _num(fig.get("min")) is not None and _num(fig.get("max")) is not None:
            bits.append(f"{'the' if bits else 'The'} values ran from {v(fig['min'])} to {v(fig['max'])}")
        if bits:
            short.append("; ".join(bits) + ".")
        sp = _num(fig.get("share_positive"))
        try:
            from strata.plan import result as RS
            signed = RS._signed(_plan(record).measures()[0].value)
        except Exception:  # noqa: BLE001
            signed = False
        if signed and sp is not None:
            short.append(f"It was above zero on {pct(100 * sp)} of the sessions.")
        if n < SMALL_SAMPLE:
            short.append(f"Fewer than {SMALL_SAMPLE} sessions are too few to say much.")
    else:
        h = _strip_symbol(str(first.get("headline") or record.get("headline") or ""), record)
        short = [h] if h else []
    return {"figure": figure, "short": short[:3], "counted": counted}
