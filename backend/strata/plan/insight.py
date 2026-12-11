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
from collections import defaultdict
from datetime import date, datetime
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
SETTLED = ("expired_worthless", "cash_settled", "exercised", "assigned")
EXIT_LABELS = {"on_time": "at the planned time", "older_trade": "from an earlier trade", "delayed": "later than planned",
               "settlement": "settled at expiration", "unavailable": "no exit price"}
EXIT_ORDER = ("unavailable", "settlement", "delayed", "older_trade", "on_time")
SMALL_SAMPLE = 30
OTHER_ENOUGH = 100     # a comparison group smaller than this is called small, and no conclusion is drawn from it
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
    totals. A trade whose legs do not carry their fills (older records) keeps its stored figure; for trade prints the two agree."""
    legs = [l for l in trade.get("legs") or [] if isinstance(l, dict)]
    opts = [l for l in legs if l.get("kind") == "option"]
    if not opts or any(l.get("entry_price") is None for l in opts) or len(opts) != len(legs):
        return float(trade.get("slippage") or 0)
    from strata.plan.backtest import _leg_slippage
    return sum(_leg_slippage(l) for l in opts)


def before_costs(trade: dict) -> float:
    """What a trade made at the recorded prices: its net profit with its commissions and slippage added back."""
    return float(trade.get("pnl") or 0) + float(trade.get("commissions") or 0) + trade_slippage(trade)


def exit_kind(trade: dict) -> tuple[str, str]:
    """How a trade was closed (CONTRACT E): unavailable, settlement, delayed, older_trade or on_time, with its plain label.
    A kind the trade carries itself (later engine versions) is used as it is."""
    own = trade.get("exit_kind")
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
        k = "on_time"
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
    if kind == "on_time":
        if recorded or age is not None:
            note = f"Closed at the planned time{when} at a trade recorded in that minute."
        else:
            note = (f"Closed at the planned time{when} at the contract's last trade of the five minutes before. "
                    "This result was made before Strata recorded how old each price was, so its exact age is not known.")
    elif kind == "older_trade":
        if closed_late(trade):
            note = (f"{wanted}No recent trade was recorded {'then' if wanted else 'at the planned time'} or in any later minute of that "
                    f"session, so it was closed at the session's close{f' ({filled_short})' if filled_short else ''} at the contract's last "
                    f"trade of the day{old}.")
        else:
            note = (f"Closed at the planned time{when} at the contract's last trade"
                    + (f", which was {_span(age)} old." if age else ", made in the five minutes before."))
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
            note = (f"The plan asked to close at {asked_at}, but the contract did not trade again before it expired, so it was settled "
                    "at expiration at its value against the underlying's official close.")
        elif asked is not None and recorded and trade.get("exit_requested_ts") is not None:
            # the exit is due at the close of the contract's last session: that IS its settlement, never a trade
            note = (f"The exit was due at {asked_at}, the moment this contract expired, so it was settled at expiration at its value "
                    "against the underlying's official close, not at a recorded trade.")
        elif not recorded and not settled_as_planned(trade):
            note = ("The contract did not trade again after the planned time and before it expired, so it was settled at expiration at "
                    "the option's value against the underlying's official close, not at a recorded trade.")
        else:
            note = "Settled at expiration at the option's value against the underlying's official close, not at a recorded trade."
    elif filled is None:
        note = "No exit price exists: the stored prices end before this position could be closed. It is in none of the figures."
    else:
        note = "No exit price existed; this older result closed the position at its last known price and counted it."
    return {"kind": kind, "label": label, "requested_time": asked_at, "filled_time": filled_at,
            "delay_seconds": int(delay) if delay else 0, "price_age_seconds": int(age) if age is not None else None,
            "sessions_late": late, "age_recorded": bool(recorded or age is not None), "note": note}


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
    edges = [lo + i * w for i in range(k)] + [hi]
    counts = [0] * k
    for x in xs:
        counts[min(k - 1, int((x - lo) / w))] += 1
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
    out = {"trades": len(pnl), "net": net,
           "without_best": net - srt[-1], "without_best_three": net - sum(srt[-3:]),
           "without_worst": net - srt[0], "without_worst_three": net - sum(srt[:3]),
           "best_share": {str(int(f * 100)): top_share(wins, f, len(pnl)) for f in (0.01, 0.05, 0.10)},
           "worst_share": ({str(int(f * 100)): top_share(losses, f, len(pnl)) for f in (0.01, 0.05, 0.10)} if net < 0 else None)}
    return out


def _trades_word(n: int) -> str:
    return f"{n:,} trade{'s' if n != 1 else ''}"


def _sign(x: float) -> int:
    x = round(x, 2)
    return (x > 0) - (x < 0)


def _trades(record: dict) -> list[dict]:
    return [t for t in record.get("_trades") or [] if isinstance(t, dict)]


def by_month(trades: list[dict]) -> list[dict]:
    m: dict = {}
    for t in trades:
        k = str(t.get("entry_date") or "")[:7]
        r = m.setdefault(k, {"month": k, "pnl": 0.0, "trades": 0, "wins": 0})
        r["pnl"] += float(t.get("pnl") or 0)
        r["trades"] += 1
        r["wins"] += float(t.get("pnl") or 0) > 0
    return [m[k] for k in sorted(m)]


def by_year(trades: list[dict]) -> list[dict]:
    y: dict = {}
    for t in trades:
        k = int(str(t.get("entry_date") or "0")[:4] or 0)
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


def trade_test(trades: list[dict], fig: dict) -> dict:
    """The 95% range and chance figure of the average trade, and what limits them.

    Trades that do not overlap use the record's own figures. Trades that move together (several entries in a session, or a
    position open at a later entry) are tested on their per-session sums (plan.stats.trade_mean_interval); a record stored
    before that was done carries the plain t-test over trades, so for it the figure is worked out again here from its trades.
    `tail` is a caution when the profits are strongly left-skewed with fewer than 10 losing trades (a seller of options that
    has not yet met a full-size loss): a t range is then narrowest exactly when the average is most flattering (with a true
    average of zero it sat wholly above zero in 7-14% of histories, not 2.5%), so neither the range nor a chance figure is
    stated as a conclusion."""
    from strata.plan import stats as st
    pnl = [float(t.get("pnl") or 0) for t in trades]
    ov = st.overlap(trades)
    out = {"method": "trades", "dependence": None, "withheld": None, "tail": None, "skew": _skew(pnl),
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
    losers = sum(1 for x in pnl if x < 0)
    sk, worst, mx = out["skew"], min(pnl) if pnl else 0.0, _num(fig.get("largest_max_loss"))
    if len(pnl) >= 3 and losers < 10 and ((sk is not None and sk < -1) or (losers == 0 and mx is not None and mx > 10 * abs(sum(pnl) / len(pnl)))):
        out["tail"] = (f"Most trades won small amounts and only {losers:,} lost, the worst {money(worst)}"
                       + (f", against a largest possible loss of {money(abs(mx))} a trade" if mx is not None else "") +
                       ". A rule like this makes its money until a rare large loss arrives; a sample with too few of them shows a "
                       "high average with a small spread, so its 95% range and any chance figure overstate how sure the result is.")
    return out


def backtest(record: dict) -> dict:
    """The findings of a backtest (CONTRACT D). A withheld record gets one finding saying so, with no number."""
    if not confirmed(record):
        return _withheld_insight(record)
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
        out.append(_finding("costs", "caution" if flipped or took > abs(c["before_costs"]) else "plain",
                            "Costs turned a profit into a loss" if flipped else "What costs took", text,
                            {**c, "costs": took}))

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
                + f"Of the summed {what}, {shares}.")
        if flips1:
            text += " Removing one trade changes whether the test made or lost money."
        elif flips3:
            text += " Removing three trades changes whether the test made or lost money."
        out.append(_finding("one_trade" if flips1 else "few_trades", "caution" if (flips1 or flips3) else "plain",
                            "One trade decides the result" if flips1 else
                            ("Three trades decide the result" if flips3 else "How much the largest trades matter"),
                            text, {"without_one": one, "without_three": three, "which": which, "shares": sh}))

    # years
    if len(years) > 1:
        s = _sign(net)
        bits = "; ".join(f"{y['year']}: {money(y['pnl'])} over {_trades_word(y['trades'])} ({pct(y['win_rate_percent'])} profitable)"
                         for y in years)
        same = all(_sign(y["pnl"]) == s for y in years)
        odd = [str(y["year"]) for y in years if _sign(y["pnl"]) != s]
        tail = (" Every year went the same way as the whole." if same else
                f" Not every year went the same way as the whole: {', '.join(odd)} went the other way.")
        out.append(_finding("years", "plain" if same else "caution", "Year by year", bits + "." + tail,
                            {"years": years, "every_year_same_sign": same}))

    # sample
    test = trade_test(trades, fig)
    iv, tail = test["interval_95"], test["tail"]
    avg = net / n
    sample = {"trades": n, "average": avg, "interval_95": iv, "contains_zero": None, "too_few": n < SMALL_SAMPLE,
              "method": test["method"]}
    text = f"{n:,} trade{'s' if n != 1 else ''}, {money(avg)} a trade on average."
    if test["dependence"]:
        text += f" {test['dependence']}"
    if isinstance(iv, list) and len(iv) == 2 and all(_num(x) is not None for x in iv):
        zero = iv[0] <= 0 <= iv[1]
        sample["contains_zero"] = zero
        text += f" The 95% range for the average trade is {money(iv[0])} to {money(iv[1])}"
        if zero:
            text += "; it includes zero, so the test cannot tell a gain from a loss."
        elif tail:
            text += ", but it assumes the losses in the sample are typical of the rule, which the sample cannot show (see below)."
        else:
            text += "; it does not include zero."
    elif test["withheld"]:
        text += f" No range is given for the average trade: {test['withheld']}."
    if n < SMALL_SAMPLE:
        text += f" Fewer than {SMALL_SAMPLE} trades are too few to say much."
    out.append(_finding("sample", "caution" if (n < SMALL_SAMPLE or sample["contains_zero"] or tail or test["dependence"])
                        else "plain", "How many trades", text, sample))
    if tail:
        out.append(_finding("tail", "caution", "Rare large losses may be missing from the sample", tail,
                            {"losers": sum(1 for x in pnl if x < 0), "skew": test["skew"],
                             "worst_pnl": min(pnl), "largest_max_loss": _num(fig.get("largest_max_loss"))}))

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
        if only == "calls":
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
    p = test["p_value"]
    if p is not None and not tail:
        text = (f"If the true average trade were zero, an average this far from zero or further would come up {times_in_100(p)} by chance.")
        if test["method"] == "sessions":
            text += " The trades overlap, so this treats each session's trades together as one draw."
        out.append(_finding("chance", "plain" if p < 0.05 else "caution", "Could chance alone give this", text,
                            {"p_value": p, "t_stat": test["t_stat"], "method": test["method"]}))
    elif test["withheld"] and not tail:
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

    def was(k: int) -> str:
        return f"{k:,} {'was' if k == 1 else 'were'}"
    bits = []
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
        text = f"{head}. {'; '.join(bits)[:1].upper()}{'; '.join(bits)[1:]}."
        out.append(_finding("exits", "caution" if (late + waited + none + at_close) * 20 > n or older * 5 > n else "plain", "How the exits were made", text,
                            {"kinds": kinds, "settled_as_planned": as_planned, "closed_at_the_close_later_than_planned": at_close}))

    # one setting of the rule: nothing here says whether a neighbouring choice would have done the same
    chosen = _choices(record)
    if chosen:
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
    first_raw = ((record.get("_raw") or {}).get("first") or {}).get("measure") or {}
    head = str(record.get("headline") or "")
    more = [m for m in record.get("more") or [] if isinstance(m, dict)]
    for m in reversed(more):  # the record's headline is the first measure's followed by the others' (result.run_study)
        tail = _strip_symbol(str(m.get("headline") or ""), record)
        if tail and head.endswith(" " + tail):
            head = head[:-len(tail) - 1]
    parts = [{"figure": (record.get("figures") or {}).get("measure") or {}, "raw": first_raw, "status": record.get("status"),
              "headline": head}]
    for m in more:
        parts.append({"figure": (m.get("figures") or {}).get("measure") or {},
                      "raw": ((m.get("_raw") or {}).get("first") or {}).get("measure") or {},
                      "status": m.get("status"), "headline": m.get("headline")})
    return parts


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
    words = _measure_words(record)
    out = []
    for i, p in enumerate(_measure_parts(record)):
        fig, raw = p["figure"], p["raw"]
        t = fig.get("type") or raw.get("type")
        by_y = by_w = values = None
        if t == "frequency" and ("hits" in raw or "misses" in raw):
            by_y, by_w = split_by_date(raw.get("hits") or [], raw.get("misses") or [])
        if t == "statistics":
            vs = [float(v) for _, v in raw.get("values") or [] if _num(v) is not None]
            values = {"n": len(vs), "histogram": histogram(vs)} if vs else None
        label = words[i]["label"] if i < len(words) and words[i]["label"] else _strip_symbol(str(p["headline"] or ""), record)
        out.append({"index": i, "label": label, "type": t, "status": p["status"], "headline": p["headline"], "figure": fig,
                    "by_year": by_y, "by_weekday": by_w, "values": values,
                    "value_kind": _value_kind(record, i) if t == "statistics" else None})
    return out


def _value_kind(record: dict, index: int) -> str | None:
    """What sort of number a statistics measure's value is ("percent", "price", "points", "time", "count", "volume", "vix",
    "number"), so that a page writes each session's value in its unit. None when the plan cannot be read."""
    plan = _plan(record)
    try:
        from strata.plan import validate as V
        return V.kind(plan.measures()[index].value)
    except Exception:  # noqa: BLE001
        return None


def _value_text(record: dict, index: int, x) -> str:
    """A value of a statistics measure in the measure's own unit (percent, dollars, points...)."""
    if _num(x) is None:
        return "n/a"
    plan = _plan(record)
    try:
        return _fmt_measure(plan.measures()[index], x)
    except Exception:  # noqa: BLE001
        return f"{float(x):,.4g}"


def _fmt_measure(m, x) -> str:
    """A value of the statistics measure `m` (a plan node) in its own unit."""
    from strata.plan import result as RS, validate as V
    return RS.fmt(x, V.kind(m.value), RS._signed(m.value))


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
    return (f"the outcome spans {span} sessions, so neighbouring sessions share most of it and are not independent draws; "
            "a test that takes them as independent would overstate the certainty several times over")


def _overlaps(fig: dict, span: int) -> bool:
    return bool(fig.get("interval_method") or fig.get("interval_withheld") or _overlap_why(span))


def _range_words(fig: dict, iv, span: int, say, what: str) -> str:
    if fig.get("interval_withheld"):
        return f" No 95% range is given for the {what}: {fig['interval_withheld']}."
    if not (isinstance(iv, list) and len(iv) == 2 and all(_num(x) is not None for x in iv)):
        return ""
    text = f" The 95% range for the {what} is {say(iv[0])} to {say(iv[1])}"
    if fig.get("interval_method"):
        return text + f"; it allows for neighbouring sessions sharing the outcome ({fig['interval_method'].split(', because')[0]})."
    if _overlap_why(span):  # stored before V13: the range takes overlapping sessions as independent
        return text + (f", but it takes each session as independent although the outcome spans {span} sessions and neighbouring "
                       "sessions share it, so the real range is wider.")
    return text + "."


def study(record: dict) -> dict:
    """The findings of a study (CONTRACT D). A withheld record gets one finding saying so, with no number."""
    if not confirmed(record):
        return _withheld_insight(record)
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
            text = (f"On the {other_n:,} other sessions with a value it was {pct(other['other_percent'])}, "
                    f"{abs(other['difference_points']):.1f} points {'lower' if other['difference_points'] > 0 else 'higher'} "
                    f"than {pct(fig.get('percent'))}.")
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
        if len(yrs) > 1:
            lo = min(yrs, key=lambda y: (y["percent"], y["year"]))
            hi = max(yrs, key=lambda y: (y["percent"], -y["year"]))
            out.append(_finding("years", "plain", "Year by year",
                                f"By calendar year it ranged from {pct(lo['percent'])} in {lo['year']} ({lo['k']:,} of {lo['n']:,}) to "
                                f"{pct(hi['percent'])} in {hi['year']} ({hi['k']:,} of {hi['n']:,}).",
                                {"years": yrs, "lowest": lo, "highest": hi}))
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
                d = fig["percent"] - m["figure"]["percent"]
                rel = "higher than" if round(d, 1) > 0 else "lower than" if round(d, 1) < 0 else "the same as"
                gap = f" {abs(d):.1f} points" if round(d, 1) else ""
                bits.append(f"{pct(fig['percent'])} is{gap} {rel} the {pct(m['figure']['percent'])} of the other measure, {m['label']}")
            out.append(_finding("measures", "plain", "Against the other measures", "; ".join(bits) + ".",
                                {"first": fig.get("percent"), "others": [m["figure"]["percent"] for m in cmp]}))
    # groups
    rows = study_groups(record)
    gf = [g for g in rows if g["type"] == "frequency" and g["n"]]
    if len(gf) > 1:
        word = "groups" if allf.get("groups") else "bands"
        said, lo, hi = _range_sentences(gf, word)
        text = " ".join(said)
        small = [g for g in gf if g["small"]]
        diff = allf.get("difference") or {}
        dwhy = diff.get("p_value_withheld") or (_overlap_why(span) if diff else None)
        if (_num(diff.get("p_value")) is not None or dwhy) and len(gf) == 2:
            if min(g["n"] for g in gf) < OTHER_ENOUGH:
                text += f" With fewer than {OTHER_ENOUGH} sessions in a group, no conclusion is drawn from the difference."
            elif dwhy:
                text += f" No chance figure is given for the difference: {dwhy}."
            else:
                text += (f" If both groups had one underlying rate, a difference of {abs(diff['difference_points']):.1f} points "
                         f"or more would come up "
                         f"{times_in_100(diff['p_value'])} by chance.")
        out.append(_finding("groups", "caution" if small else "plain", "Group by group", text,
                            {"lowest": lo["label"], "highest": hi["label"]}))
    out.append(NOT_A_PROMISE_STUDY)
    return {"findings": out, "concentration": None, "by_year": (first.get("by_year") or []) if ms else [], "sample": sample or None,
            "groups": study_groups(record)}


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
               "interval_95": m.get("interval_95"), "value": None, "small": (m.get("n") or 0) < SMALL_SAMPLE}
        if t == "statistics" and m.get("n"):
            own = plan.groups[i].measure if plan is not None and allf.get("groups") and i < len(plan.groups) else None
            try:
                row["value"] = _fmt_measure(own, m.get("mean")) if own is not None else _value_text(record, 0, m.get("mean"))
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
    if not trades:
        return {"lead": f"The rule made no trade {span}.", "points": []}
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
    wins = sum(1 for t in trades if float(t.get("pnl") or 0) > 0)
    points = [f"{wins:,} of {n:,} trades ({pct(100 * wins / n)}) made money."]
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
                         (", but the sample has too few large losses to rely on it." if test["tail"] else "."))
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
        yrs = [y for y in first.get("by_year") or [] if y["n"]]
        if len(yrs) > 1:
            lo = min(yrs, key=lambda y: (y["percent"], y["year"]))
            hi = max(yrs, key=lambda y: (y["percent"], -y["year"]))
            points.append(f"By calendar year it ranged from {pct(lo['percent'])} in {lo['year']} to {pct(hi['percent'])} in {hi['year']}.")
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
    sessions when there are two or more of them; the smaller ones are named as too few to say much."""
    big = [g for g in freq if not g["small"]]
    pool = big if len(big) >= 2 else freq
    lo = min(pool, key=lambda g: g["percent"])
    hi = max(pool, key=lambda g: g["percent"])
    rng = (f"from {pct(lo['percent'])} ({lo['label']}, {_of(lo['k'], lo['n'])}) "
           f"to {pct(hi['percent'])} ({hi['label']}, {_of(hi['k'], hi['n'])})")
    left = len(freq) - len(pool)
    if left:
        said = [f"Across the {len(pool)} {word} with {SMALL_SAMPLE} sessions or more, the share ran {rng}.",
                f"The other {left} have fewer than {SMALL_SAMPLE} sessions each, too few to say much."]
    else:
        said = [f"Across {len(freq)} {word} the share ran {rng}."]
        n_small = sum(1 for g in freq if g["small"])
        if n_small:
            said.append(f"{n_small} of them {'has' if n_small == 1 else 'have'} fewer than {SMALL_SAMPLE} sessions, too few to say much.")
    return said, lo, hi


def _group_short(record: dict) -> list[str]:
    """The groups (or bands) of a study, side by side, in one to three short sentences."""
    rows = study_groups(record)
    split = not (record.get("figures") or {}).get("groups")
    word = "bands" if split else "groups"
    freq = [g for g in rows if g["type"] == "frequency" and g["n"]]
    stats = [g for g in rows if g["type"] == "statistics" and g["n"]]
    if freq and len(freq) <= 4:
        out = [" ".join(f"{g['label']}: {pct(g['percent'])} ({_of(g['k'], g['n'])})." for g in freq)]
        if len(freq) == 2:
            a, b = freq
            diff = (record.get("figures") or {}).get("difference") or {}
            d = _num(diff.get("difference_points"))
            d = abs(d) if d is not None else abs(a["percent"] - b["percent"])
            s = f"The difference is {d:.1f} points"
            p = _num(diff.get("p_value"))
            if min(a["n"], b["n"]) < OTHER_ENOUGH:
                s += f"; with fewer than {OTHER_ENOUGH} sessions in a group it is too small a sample to draw a conclusion"
            elif p is not None:
                s += f", which chance alone would give {times_in_100(p)}"
            out.append(s + ".")
        small = [g for g in freq if g["small"]]
        if small:
            out.append(f"{len(small)} of the {word} {'has' if len(small) == 1 else 'have'} fewer than {SMALL_SAMPLE} sessions, "
                       "too few to say much.")
        return out
    if freq:
        return _range_sentences(freq, word)[0]
    if stats:
        return [" ".join(f"{g['label']}: an average of {g['value']} ({int(g['n']):,} sessions)." for g in stats[:4])]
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
            d = round(g["percent"] - fig["percent"], 1)
            name = f"A {ORDINALS[m['index']] if m['index'] < len(ORDINALS) else 'further'} measure"
            where = "on the same sessions" if int(g["n"]) == n else f"on {int(g['n']):,} sessions"
            gap = f"{abs(d):.1f} points {'higher' if d > 0 else 'lower'}" if d else "the same to one decimal"
            short.append(f"{name} {where} came to {pct(g['percent'])} ({_of(g['k'], g['n'])}): {gap}.")
        if not others:
            other = fig.get("against_other_sessions") or {}
            on = int(_num(other.get("other_n")) or 0)
            iv = fig.get("interval_95")
            span = _study_span(record)
            # both sides must be large enough (a handful of qualifying sessions makes a z-test meaningless), and an outcome
            # spanning several sessions gets no chance figure at all
            if min(on, n) >= OTHER_ENOUGH and _num(other.get("p_value")) is not None and not _overlap_why(span):
                d = fig["percent"] - other["other_percent"]
                short.append(f"On the {on:,} sessions the conditions left out it was {pct(other['other_percent'])}, "
                             f"{abs(d):.1f} points {'lower' if d > 0 else 'higher'}; chance alone would give a gap this large "
                             f"{times_in_100(other['p_value'])}.")
            else:
                said = _range_words(fig, iv, span, lambda x: pct(x), "share").strip()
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
