"""V14: what the comparison page says about several backtests, on top of `compare.view`.

compare.view sets two strategies side by side on the days both traded. That answers "which was better when both acted" and says
nothing about a rule whose whole idea is to stay out: "follow the candle, but only when it is large" and "follow the candle"
make the same on every day both trade. So this module adds the other question, over every day both were tested on, with $0 on a
day a rule chose not to trade, or on which a limit of its own kept it out: an earlier position still open, an account that could
not pay. A day on which it could not trade for want of a price or an open market is neither a trade nor a choice: nobody knows
what it would have made, so that day is left out of the comparison and counted.

It also gives each strategy a short name taken from its plan, the plain conclusion the page opens with, the list of days, and
the same comparison without chosen days ("what if 9 April 2025 had not happened"). Arithmetic on stored trades: no test is run.
"""
from __future__ import annotations

import json
import math
import re
from bisect import bisect_right
from datetime import date, datetime, time
from typing import Any, Callable

from strata.core import calendar as cal
from strata.plan import compare as CP
from strata.plan import insight as I
from strata.plan import stats, whatif
from strata.plan import words as W
from strata.plan.insight import day_words

COUNT = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"]
ENOUGH = 0.05
# notes of compare.view about the days two strategies both traded; this page says the same of every day, in its own words
REPLACED = re.compile(r"\d+ pairs were tested|The tests did not trade on the same sessions|The paired tests treat sessions as independent|Where positions stayed open across")
GENERIC = re.compile(r"(plan|group|position|strategy|backtest|test|variant)\s*#?\s*\w{0,2}", re.I)


def _count(n: int) -> str:
    return COUNT[n] if n < len(COUNT) else f"{n:,}"


def _days(n: int) -> str:
    return f"{n:,} day{'' if n == 1 else 's'}"


def _money(x: float, cents: bool | None = None) -> str:
    return W.money(x + 0.0, cents).replace("\u2212", "-")  # one minus sign on the page: the one its tables use


# ----------------------------------------------------------------------------- names
def _settings(rec: dict) -> dict[str, str]:
    """The settings two runs of one rule can differ in, each in a few words."""
    p, c = rec.get("plan") or {}, CP.costs_setting(rec)
    size, account, period = p.get("size") or {}, p.get("account") or {}, p.get("period") or {}
    out = {}
    if c["commission_per_contract"] is not None:
        out["commission"] = f"${c['commission_per_contract']:.2f} commission" if c["commission_per_contract"] else "no commission"
    if c["slippage_percent"] is not None:
        out["slippage"] = f"{c['slippage_percent']:g}% slippage" if c["slippage_percent"] else "no slippage"
    if c["slippage_dollars"]:
        out["slippage_dollars"] = f"${c['slippage_dollars']:.2f} a share slippage"
    if c.get("slippage_ticks") is not None:  # a futures backtest: strata.plan.compare.costs_setting
        n = c["slippage_ticks"]
        out["slippage"] = f"{n:g} tick{'' if n == 1 else 's'} slippage" if n else "no slippage"
    if (size.get("value") is not None or size.get("contracts") is not None) and (s := CP.sized(rec)):
        out["size"] = s["name"]
    if p.get("direction") == "random":
        out["seed"] = f"draw {p.get('seed', 0)}"
    if p.get("bar_minutes"):
        out["bars"] = f"{p['bar_minutes']}-minute bars"
    if account.get("capital") is not None:
        out["capital"] = f"${account['capital']:,.0f} account"
    if period.get("start") or period.get("end"):
        a, b = period.get("start"), period.get("end")
        out["period"] = f"{day_words(a)} to {day_words(b)}" if a and b else f"from {day_words(a)}" if a else f"to {day_words(b)}"
    else:
        out["period"] = "every stored day"
    out["prices"] = {"modeled": "modeled prices", "end_of_day": "end-of-day quotes", "intraday": "recorded trades"}.get(str((rec.get("prices") or {}).get("used")), "")
    return out


_UP, _DOWN = re.compile(r"\b(green|gap up|above|rose|up days?)\b"), re.compile(r"\b(red|gap down|below|fell|down days?)\b")
SAID = ((r"calls?", "call"), (r"puts?", "put"), (r"buy|buying|bought|long", "buy"), (r"sell|selling|sold|short", "sell"), (r"always|every|each|baseline", "always"), (r"only", "some"),
        (r"big|large", "size"), (r"candles?", "candle"), (r"follow|following", "follow"), (r"opposite|against|fade|fading|reverse", "opposite"), (r"a|an|the|of|and|or|on|in|with|days?", ""))


def _bears_out(label: str, plan: dict) -> bool:
    """Whether a label can be the name of what this plan does. A label is written when a run is asked for: it can be wrong, and it stays when the plan is
    changed. So a number, a word about the trade that the plan does not bear out, or a word nobody checks here means the plan's own words are used."""
    if not W._label(label):
        return False
    positions = [x for x in plan.get("positions") or [] if isinstance(x, dict)] or [plan]
    entry = plan.get("entry") or {}
    conds = [(x.get("when") or []) + (entry.get("where") or []) for x in positions]
    legs = [l for x in positions for l in x.get("legs") or []]
    one = legs[0] if len(legs) == 1 and not any(x.get("shares") for x in positions) else {}  # of several options, a word does not tell which it means

    def way(x: dict, when: str) -> int:
        """1: a trade that gains when the price goes on the way its condition looks, -1: the other way, 0: it cannot be told."""
        own = x.get("legs") or []
        if len(own) != 1 or x.get("shares") or bool(_UP.search(when)) == bool(_DOWN.search(when)):
            return 0
        return (1 if (own[0].get("side") == "buy") == (own[0].get("right") == "call") else -1) * (1 if _UP.search(when) else -1)
    future = str(plan.get("kind")).startswith("futures")
    ways = {{"follow": 1, "fade": -1}.get(str(plan.get("direction")), 0)} if future else {way(x, W._where(c)[0]) for x, c in zip(positions, conds)}
    text = json.dumps(conds)
    true = {"": True, "call": one.get("right") == "call", "put": one.get("right") == "put", "buy": one.get("side") == "buy" or future and plan.get("direction") == "long",
            "sell": one.get("side") == "sell" or future and plan.get("direction") == "short", "always": not any(conds) and not plan.get("weekdays") and entry.get("type") not in ("on_move", "on_break"),
            "some": all(conds), "size": all(conds) and any(float(x) for x in re.findall(r'"value": (-?[\d.]+)', text)), "candle": all(conds) and '"price"' in text and '"open"' in text,
            "follow": ways == {1}, "opposite": ways == {-1}}
    told = {k for word in re.findall(r"[^\W_]+", label.lower()) for k in [next((k for form, k in SAID if re.fullmatch(form, word)), None)]}
    return None not in told and told != {""} and all(true[k] for k in told)


# what may be left out of a name because every strategy shares it: a time, an exit, an expiry or a strike; never a side, shares or a condition
_KEEP = re.compile(r"\b(shares|sold|bought|buy|sell|short|after|when|on|in|except|if|both|all|each|only|conditions?|days|positions|move|break)\b", re.I)
_COMMON = re.compile(r"Same-day|Next-session|\d+-(day|session)|ATM|OTM|ITM|[\d.]+%|[\d./]+-delta", re.I)


def _with(name: str, more: str) -> str:
    return f"{name[:-1]}, {more})" if name.endswith(")") else f"{name} ({more})"


def names(recs: list[dict]) -> dict[str, str]:
    """A short distinct name for each result: the label it was given when several were run together, when its plan bears it out; else what its plan
    does, without the times, strikes and exits all of them share. Costs are not part of what it does: two results of one rule at two prices are told
    apart by `_settings`."""
    ids = [r["result_id"] for r in recs]
    given, titles = {}, {}
    for r in recs:
        label = str((((r.get("origin") or {}).get("batch") or {}).get("label")) or "").strip()
        given[r["result_id"]] = "" if not label or len(label) > 60 or GENERIC.fullmatch(label) or not _bears_out(label, r.get("plan") or {}) else label
        titles[r["result_id"]] = W.title({**r["plan"], "costs": None}) if (r.get("plan") or {}).get("legs") or (r.get("plan") or {}).get("positions") or r.get("asset_class") == "future" else ""
    twice = {i for i in ids if given[i] and any(given[j] == given[i] and titles[j] != titles[i] for j in ids)}  # one label on two rules tells neither apart
    given = {i: "" if i in twice else x for i, x in given.items()}
    one_symbol = len({str(r.get("symbol") or (r.get("plan") or {}).get("symbol")) for r in recs}) == 1
    own = [i for i in ids if not given[i]]
    base = dict(given)
    if own:
        rest = {i: re.sub(r"^[A-Z0-9.]+: ", "", titles[i]) for i in own}
        texts = [rest[i] if one_symbol or not titles[i] else f"{titles[i][:-len(rest[i]) or None].rstrip(': ')} {W._low(rest[i])}" for i in own]
        parts = [CP._top_parts(t) for t in texts]
        shared = [x for x in parts[0] if all(x in p for p in parts) and not _KEEP.search(x)] if len(own) > 1 else []
        for i, p, t in zip(own, parts, texts):
            base[i] = ", ".join(x for x in p if x not in shared) or t
        firsts = [base[i].split() for i in own]
        side = firsts[0][0] if len(own) > 1 and firsts[0] and firsts[0][0] in ("Sold", "Bought") and len({w[0] if w else "" for w in firsts}) == 1 else ""
        k = 1 if side else 0  # words every name starts with say nothing here ("Same-day ATM call", "Same-day ATM put"); a side is said all the same
        several = any({"or", "and"} & set(w) for w in firsts)  # what is said of the first of two options and not of the second would tell them apart
        while len(own) > 1 and not several and all(len(w) > k + 1 for w in firsts) and len({w[k] for w in firsts}) == 1 and _COMMON.fullmatch(firsts[0][k]):
            k += 1
        for i, w in zip(own, firsts):
            base[i] = " ".join(([side] if side else []) + w[k:])
        if any(re.search(r"\bafter\b|\bwhen\b|\bon some days\b|\bconditions\b|\bonly\b|\bon (Mon|Tues|Wednes|Thurs|Fri)days\b", base[i]) for i in own):
            for r in recs:
                i, p = r["result_id"], r.get("plan") or {}
                entry = p.get("entry") or {}
                if i in own and not entry.get("where") and not any(x.get("when") for x in p.get("positions") or []) and not p.get("weekdays") and entry.get("type") not in ("on_move", "on_break"):
                    base[i] += " every day"
    for r in recs:  # a plan with nothing to say (an old or a made-up record): the question it was run for
        base[r["result_id"]] = W._cap(base[r["result_id"]] or str(r.get("question") or r["result_id"]))
    out = dict(base)
    for text in {t for t in base.values() if list(base.values()).count(t) > 1}:
        same = [r for r in recs if base[r["result_id"]] == text]
        rows = [_settings(r) for r in same]
        keys = [k for k in dict.fromkeys(k for s in rows for k in s) if len({s.get(k) for s in rows}) > 1]
        for r, s in zip(same, rows):
            tell = ", ".join(s[k] for k in keys if s.get(k))
            alone = len(same) == len(recs) and tell
            out[r["result_id"]] = W._cap(tell) if alone else f"{text} ({tell})" if tell else text
    sizes = {r["result_id"]: s for r in recs if (s := CP.sized(r))}
    if len({s["key"] for s in sizes.values()}) > 1:   # dollars of different sizes: each name says its own
        for r in recs:
            s, i = sizes.get(r["result_id"]), r["result_id"]
            if s and s["name"].lower() not in out[i].lower():
                one = len({x["name"] for x in sizes.values()}) == 1 and "account" in _settings(r).get("capital", "")   # one share of accounts that differ
                out[i] = _with(out[i], f"{s['name']}, {_settings(r)['capital']}" if one and _settings(r)["capital"] not in out[i] else s["name"])
    for r in recs:  # no name hides that nobody traded at its prices
        if I.modeled(r) and "modeled prices" not in out[r["result_id"]].lower():
            out[r["result_id"]] = _with(out[r["result_id"]], "modeled prices")
    seen: dict[str, int] = {}
    for i in ids:
        seen[out[i]] = seen.get(out[i], 0) + 1
        if seen[out[i]] > 1:
            out[i] = f"{out[i]} ({seen[out[i]]})"
    return out


def letters(ids: list[str]) -> dict[str, str]:
    """A, B, C ... by the order they were chosen in: what a sentence calls each of them."""
    return {i: W.LETTERS[k] for k, i in enumerate(ids)}


# ----------------------------------------------------------------------------- each day of each strategy
def _tested(rec: dict) -> dict:
    t = (rec.get("period") or {}).get("tested") or {}
    return {"start": t.get("start"), "end": t.get("end"), "sessions": t.get("sessions")}


# What kept a plan out of a day on which it asked for a trade. A limit of its own: the day went by with nothing made, and counts so.
# Anything else is the market or the stored prices.
STILL = (("a position was already open", "still in an earlier position"), ("an earlier trade was still open", "still in an earlier trade"))
OWN = (*STILL, ("did not have the buying power", "the account could not pay for it"), ("the daily loss limit was reached", "its daily loss limit was reached"), ("came to less than one unit", "its size came to less than one contract"),
       ("the size is set by premium spent", "its size rule gave no number"), ("almost nothing at risk", "its size rule gave no number"), ("on the same minute of that session", "two of its entry times fell together"),
       ("gave no credit", "the prices gave no credit"), ("gave no debit", "the prices gave no debit"), ("the flat time had come", "its flat time had come"))
FUTURES_OWN = {"daily_loss_limit": "its daily loss limit was reached", "max_trades_per_day": "its trades of the day were used up", "max_contracts": "its largest position was reached",
               "risk_too_small": "one contract risked more than its size allows"}   # a futures record names their dates; `as_compared` leaves them out of what it could not do
NO_MOMENT = "the entry time does not exist"  # an early close: no moment of that day is kept


# why an entry could not be made, in a few words (docs/PLAN_BACKTEST.md, section 4); the first that fits
REASONS = ((NO_MOMENT, "early close, no such entry time"), ('"skip_day"', "early close, which the plan leaves out"), ("closes early", "early close, no such exit time"), ("outside the strikes stored", "strike not in your data"),
           ("gap of the strikes stored", "strike may be missing from your data"), ("had not traded in the five minutes", "no trade of the option in the five minutes before"),
           ("had not traded by the entry", "the option had not traded yet"), ("no usable recorded price", "no usable quote"), ("no recorded price", "no recorded trade near the time"),
           ("still be open when the stored", "your data ends before it could close"), ("further out than any strike", "no strike that far out was quoted"),
           ("no strike near enough", "no strike near enough"), ("no contract with that expiration", "no option expires on that day"), ("expiration's weekday had already passed", "that week's expiration had passed"),
           ("expiration date had already passed", "its expiration date had passed"), ("no option trades are stored for an expiration", "that expiration is not in your data"),
           ("stored only in part", "that day's option prices are stored only in part"), ("no option data", "no option prices stored for that day"), ("after the session's close", "its exit would come after the close"),
           ("outside the regular session", "its exit time is outside trading hours"), ("not after the entry time", "its exit time is not after its entry"),
           ("a price no order could have had", "the last trades added up to an impossible price"), ("never reached this moment", "no share price at that minute"))


def own_limit(reason: Any) -> str | None:
    """The plan's own limit in a few words, when that is what an entry was refused for."""
    return next((words for part, words in OWN if part in str(reason)), None)


def _skipped(rec: dict) -> list[dict]:
    return [s for s in (rec.get("entries") or {}).get("skipped") or [] if isinstance(s, dict) and int(s.get("count") or 0)]


def _named(ss: list[dict]) -> dict[str, dict]:
    return {str(d): s for s in ss for d in s.get("examples") or []}


def _whole(ss: list[dict]) -> bool:
    """Whether every day of these reasons is named: a record names the first few and counts the rest."""
    return all(int(s["count"]) <= len(s.get("examples") or []) for s in ss)


def _full(rec: dict, asked: dict[str, list[int]]) -> tuple[dict[str, set[str]], int]:
    """({day: the days on which the trades that were open at every moment of it were entered}, at how many moments the plan already held as many
    positions as it allows). From the times of its own trades: a run looks for a price first, so a day inside a position can carry either reason."""
    most = int(((rec.get("plan") or {}).get("entry") or {}).get("max_open") or 1)
    trades = sorted((t["entry_ts"], t["exit_ts"], str(t.get("entry_date"))) for t in CP._trades(rec) if all(isinstance(t.get(k), (int, float)) for k in ("entry_ts", "exit_ts")))
    begin = {d: datetime.combine(date.fromisoformat(d), time(0), tzinfo=cal.ET).timestamp() for d in asked}
    n, k, open_now, inside, free = 0, 0, [], {}, set()
    for at, d in sorted((begin[d] + 60 * m, d) for d, ms in asked.items() for m in ms):
        while k < len(trades) and trades[k][0] < at:
            open_now.append(trades[k])
            k += 1
        open_now = [t for t in open_now if t[1] > at]
        if len(open_now) >= most:
            n += 1
            inside.setdefault(d, set()).update(t[2] for t in open_now)
        else:
            free.add(d)
    return {d: e for d, e in inside.items() if d not in free}, n


def kept_out(rec: dict) -> dict:
    """The days on which a plan asked for a trade and made none. "could": there was no price or no market for it. "own": {day: the limit of its own that kept
    it out}, on which it made nothing. "from": {such a day inside a trade: the days on which the trades open through it were entered}. "unsure": the days its
    record does not tell apart. "known": whether a day in none of these is one on which it asked for nothing."""
    done = {str(t.get("entry_date")) for t in CP._trades(rec)}
    skipped = _skipped(rec)
    limits, market = [s for s in skipped if own_limit(s.get("reason"))], [s for s in skipped if not own_limit(s.get("reason"))]
    words = lambda d, ss: own_limit((_named(ss).get(d) or max(ss, key=lambda s: int(s["count"])))["reason"])  # noqa: E731
    could, own, entered, unsure, known = set(), {}, {}, set(), True
    for name, said in FUTURES_OWN.items():
        own.update({str(d): said for d in (rec.get("skipped_dates") or {}).get(name) or [] if str(d) not in done})
    asked: dict[str, list[int]] = {}
    for m in (rec.get("_raw") or {}).get("moments") or []:
        if isinstance(m, dict) and m.get("date"):
            asked.setdefault(str(m["date"]), []).append(int(m.get("minute") or 0))
    if not asked:
        could = set(_named(market)) - done
        own.update({d: words(d, limits) for d in _named(limits) if d not in done and d not in could})
        for d in [d for d in own if any(part in str((_named(limits).get(d) or {}).get("reason")) for part, _ in STILL)]:
            entered[d] = {str(t.get("entry_date")) for t in CP._trades(rec) if str(t.get("entry_date")) < d <= (stats._day(t.get("exit_time")) or stats._day(t.get("exit_date")) or "")}
        return {"could": could, "own": own, "from": entered, "unsure": set(), "known": _whole(skipped)}
    early = [s for s in market if NO_MOMENT in str(s.get("reason"))]
    market = [s for s in market if s not in early]
    short = set(_named(early))
    if early and not _whole(early):  # more than it names: every early close it was tested on, when their number agrees
        t = _tested(rec)
        days = [d.isoformat() for y in range(int(t["start"][:4]), int(t["end"][:4]) + 1) for d in cal.early_closes(y) if t["start"] <= d.isoformat() <= t["end"]] if t["start"] and t["end"] else []
        if days and sum(int(s["count"]) for s in early) % len(days) == 0:
            short |= set(days)
    rest = set(asked) | short
    inside, moments = _full(rec, asked)
    inside.update(_full(rec, {d: [780] for d in short - set(asked)})[0])  # a position held through an early close was as open on it
    entered = {d: inside[d] for d in rest - done if d in inside}
    could |= short - done - set(entered)
    rest -= done | could
    still = [s for s in limits if any(part in str(s.get("reason")) for part, _ in STILL)]
    own.update({d: words(d, still) if still else STILL[0][1] for d in entered})
    rest -= set(entered)
    loose = [s for s in limits if s not in still or sum(int(x["count"]) for x in still) > moments]  # its own reasons that the trades do not explain
    if not loose:
        could |= rest
    elif not market:
        own.update({d: words(d, loose) for d in rest})
    elif _whole(market):
        could |= rest & set(_named(market))
        own.update({d: words(d, loose) for d in rest - could})
    else:
        could |= rest & set(_named(market))
        own.update({d: words(d, loose) for d in rest & set(_named(loose)) - could})
        if _whole(loose):
            could |= rest - set(own)
        unsure = rest - could - set(own)
    return {"could": could, "own": own, "from": entered, "unsure": unsure, "known": known and not unsure}


def _reason(text: str) -> str:
    """The engine's reason for an entry that could not be made, in a few words."""
    t = str(text)
    if words := own_limit(t):
        return words
    for part, words in REASONS:
        if part in t:
            return words
    return re.split(r"[:;(]| \(", t.removeprefix("not taken by the engine: "))[0].strip()   # one nobody has put in a few words yet: its first clause, whole


def _reasons(rec: dict, own: bool) -> dict:
    """{"count", "reasons": [{"words", "count"}]} of the entries the plan's own limits refused, or of the ones that could not be made."""
    by: dict[str, int] = {}
    for s in _skipped(rec):
        if bool(own_limit(s.get("reason"))) == own:
            by[_reason(s["reason"])] = by.get(_reason(s["reason"]), 0) + int(s["count"])
    for name, said in FUTURES_OWN.items() if own else ():
        if on := (rec.get("skipped_dates") or {}).get(name):
            by[said] = by.get(said, 0) + len(on)
    return {"count": sum(by.values()), "reasons": [{"words": w, "count": n} for w, n in sorted(by.items(), key=lambda x: -x[1])[:4]]}


def _own_days(rec: dict) -> list[str] | None:
    """The days this was tested on as its own record lists them (its account day by day), when their number is the one it states."""
    kept = (rec.get("_raw") or {}).get("equity") or rec.get("equity") or []
    try:
        days = [str(x["trade_date"] if isinstance(x, dict) else x[0])[:10] for x in kept]
    except (KeyError, IndexError, TypeError):
        return None
    return days if days and len(set(days)) == len(days) == _tested(rec)["sessions"] else None


def _span(recs: list[dict], calendar: Callable[[str], list[str]] | None, drop: set[str]) -> tuple[list[str] | None, int | None]:
    """(the days every one of these was tested on, how many), without the ones left out: the days each record lists itself, else those of the
    stored prices when their number still agrees with it, else only the number when all were tested on the same stretch, else nothing."""
    ts = [_tested(r) for r in recs]
    if any(not t["start"] or not t["end"] for t in ts):
        return None, None
    a, b = max(t["start"] for t in ts), min(t["end"] for t in ts)
    if a > b:
        return [], 0
    lists = []
    for r, t in zip(recs, ts):
        days = _own_days(r)
        if days is None:
            try:
                days = [d for d in (calendar(str(r.get("symbol") or (r.get("plan") or {}).get("symbol"))) if calendar else []) if t["start"] <= d <= t["end"]]
            except Exception:  # noqa: BLE001  (prices that cannot be read now: the results still hold their counts)
                days = []
        if len(days) != t["sessions"]:  # days were added or replaced inside the stretch since this was calculated
            lists = None
            break
        lists.append({d for d in days if a <= d <= b and d not in drop})
    if lists:
        both = sorted(set.intersection(*lists))
        return both, len(both)
    same = {(t["start"], t["end"], t["sessions"], str(r.get("symbol"))) for r, t in zip(recs, ts)}
    if len(same) != 1 or ts[0]["sessions"] is None:
        return None, None
    return None, ts[0]["sessions"] - sum(a <= d <= b and cal.is_trading_day(date.fromisoformat(d)) for d in drop)


def _lag(a: list[dict], b: list[dict]) -> int:
    """How many trading days later a trade of either was still open when one of the two entered again. A trade's whole result is booked on the day it was
    entered, so the results of that many neighbouring days share market moves."""
    trades, first = [*a, *b], {}
    for t in trades:
        d, ts = stats._day(t.get("entry_date")), t.get("entry_ts")
        if d:
            first[d] = min(first.get(d, math.inf), ts if isinstance(ts, (int, float)) else -math.inf)
    days, spans = sorted(first), set()
    for t in trades:
        d0, d1, out = stats._day(t.get("entry_date")), stats._day(t.get("exit_time")) or stats._day(t.get("exit_date")), t.get("exit_ts")
        if not d0 or not d1 or d1 <= d0:
            continue
        k = bisect_right(days, d1)
        while k and days[k - 1] > d0 and isinstance(out, (int, float)) and first[days[k - 1]] >= out:  # closed before anything was entered on that day
            k -= 1
        if k and days[k - 1] > d0:
            spans.add((d0, days[k - 1]))
    return max((cal.trading_days_between(date.fromisoformat(x), date.fromisoformat(y)) for x, y in spans), default=0)


def _interval(diffs: list[float], dates: list[str] | None, lag: int) -> dict:
    """The mean of day by day differences with the wider of two ranges: days as independent draws, and weeks (or longer, when
    positions stay open) as the independent draws, so that neighbouring days that move together are not counted as news twice."""
    n = len(diffs)
    mean = sum(diffs) / n if n else None
    out = {"mean_difference": mean, "interval_95": None, "p_value": None}
    if n < 2 or len({round(x, 2) for x in diffs}) == 1:
        return out
    from scipy import stats as _st
    found = []
    m = stats.mean_interval(diffs) if not lag else None
    if m and m["low"] is not None:
        found.append((m["high"] - m["low"], [m["low"], m["high"]], m["p_value"]))
    if dates:
        b = stats.block_mean_interval(diffs, dates, lag + 1)
        if b["low"] is not None:
            half, df = (b["high"] - b["low"]) / 2, b["blocks"] - 1
            se = half / float(_st.t.ppf(0.975, df))
            if se > 0:
                found.append((2 * half, [b["low"], b["high"]], float(2 * _st.t.sf(abs(mean) / se, df))))
    if found:
        _, out["interval_95"], out["p_value"] = max(found, key=lambda x: x[0])
    return out


def _left_out(ka: dict, kb: dict, drop: set[str]) -> set[str]:
    """The days on which either could not trade. A trade entered on such a day (or on one the page leaves out) takes the days it was held through along:
    its result is gone with the first, so on the others it would seem to have made nothing."""
    out = ka["could"] | kb["could"]
    while more := {d for k in (ka, kb) for d, on in k["from"].items() if d not in out and on & (out | drop)}:
        out |= more
    return out


def every_day(ka: dict, kb: dict, a: dict[str, float], b: dict[str, float], days: list[str] | None, count: int | None, lag: int, drop: set[str]) -> dict | None:
    """Two strategies over every day both were tested on: $0 on a day a rule chose not to trade or a limit of its own kept it out, and a day either
    could not trade left out (`kept_out`). None when it cannot be told which days those were."""
    if not count or not (ka["known"] and kb["known"]):
        return None
    inside = set(days) if days is not None else None
    out = {d for d in _left_out(ka, kb, drop) - drop if inside is None or d in inside}
    union = {d for d in set(a) | set(b) if d not in out and (inside is None or d in inside)}
    n = count - len(out)
    if n < len(union) or n <= 0:
        return None
    if days is not None:
        at = [d for d in days if d not in out]
        diffs = [a.get(d, 0.0) - b.get(d, 0.0) for d in at]
    else:
        at, diffs = None, [a.get(d, 0.0) - b.get(d, 0.0) for d in sorted(union)] + [0.0] * (n - len(union))
    total = sum(diffs)
    top = max(union, key=lambda d: (abs(a.get(d, 0.0) - b.get(d, 0.0)), d), default=None)
    t = _interval(diffs, at, lag)
    if n < I.RANGE_FROM:
        t["interval_95"] = None
    return {"gaps": diffs, "days": n, "total_difference": total, **t, "lag": lag, "left_out": len(out), "left_out_dates": sorted(out), "a_only": len(set(a) & union - set(b)), "b_only": len(set(b) & union - set(a)), "both": len(set(a) & set(b) & union),
            "neither": n - len(union), "largest": None if top is None else {"date": top, "difference": a.get(top, 0.0) - b.get(top, 0.0), "without": total - (a.get(top, 0.0) - b.get(top, 0.0))}}


def _no_every(ka: dict, kb: dict, count: int | None, na: str, nb: str) -> str:
    """Why two strategies are not set against each other over every day."""
    if count == 0:
        return "There is no day on which both were tested, so they cannot be set against each other day by day."
    only = "so the two are compared only on the days both traded."
    if count is None:
        return f"It is not recorded on which days each was tested, {only}"
    if ka["known"] and kb["known"]:
        return "No day is left on which both could trade."
    who = [n for k, n in ((ka, na), (kb, nb)) if not k["known"]]
    its, it = ("its", "it") if len(who) == 1 else ("their", "them")
    limits = f" and on which {its} own limits kept {it} out" if any(k["own"] for k in (ka, kb) if not k["known"]) else ""
    return f"It is not recorded on which days {_list(who)} could not trade{limits}, {only}"


def _bare(trades: list[dict]) -> list[tuple]:
    """Each trade as its days and what it made before any cost: equal for two runs that made the same trades."""
    return sorted((str(t.get("entry_date")), int(t.get("entry_ts") or 0), round(float(t.get("pnl") or 0) + float(t.get("commissions") or 0) + float(t.get("slippage") or 0), 2)) for t in trades)


def _made(rows: list[dict], rec: dict, days: set[str] | None, gone: set[str]) -> tuple[list[float], float | None, bool]:
    """What each trade opened on the compared days made, the most one can lose, and whether its options were all bought."""
    inside = lambda d: d not in gone and (days is None or d in days)  # noqa: E731
    on = [t for t in CP._trades(rec) if inside(str(t.get("entry_date")))]
    lose = [CP._num(t.get("max_loss")) for t in on]
    whole = CP._num((rec.get("figures") or {}).get("largest_max_loss"))
    return [float(r["pnl"] or 0) for r in rows if inside(str(r["date"]))], whole if whole is not None else max(lose) if lose and None not in lose else None, I.only_bought(on)


def _pair_words(e: dict | None, na: str, nb: str) -> str | None:
    if not e or e["mean_difference"] is None:
        return None
    mean, iv, p = e["mean_difference"], e["interval_95"], e.get("p_adjusted", e["p_value"])
    over = f"Over the {_days(e['days'])} on which both could trade" if e["left_out"] else f"Over all {_days(e['days'])} both were tested on"  # some days are left out: these are not all of them
    up, down = (na, nb) if mean >= 0 else (nb, na)
    if abs(mean) < 0.005:   # under half a cent a day: the same, or a few dollars over many days
        total = abs(e.get("total_difference") or 0.0)
        if total >= 0.005 and e.get("same_trades"):
            return f"{na} and {nb} make the same trades at different costs. {down} pays {_money(total)} more for them in all, so the gap is certain: it is cost, not luck."
        if iv and not e.get("luck"):
            return f"{over}, {na} and {nb} made the same on average (likely range of the gap {_money(min(iv), True)} to {_money(max(iv), True)} a day)."
        if total >= 0.005:
            return f"{over}, {up} ended {_money(total)} ahead of {down} in all, which is less than a cent a day." + (f" {e['luck']}" if e.get("luck") else "")
        return f"{over.replace('Over all', 'Over the')}, {na} and {nb} made the same."
    if e.get("same_trades"):
        return f"{na} and {nb} make the same trades at different costs. {down} pays {_money(abs(mean), True)} a day more for them, so the gap is certain: it is cost, not luck."
    if e["days"] == 1:
        return f"On the one day {'on which both could trade' if e['left_out'] else 'both were tested on'}, {up} ended {_money(abs(mean), True)} ahead of {down}."
    s = f"{over}, {up} ended {_money(abs(mean), True)} a day ahead of {down} on average"
    if iv:
        lo, hi = sorted(x if mean >= 0 else -x for x in iv)
        s += f" (likely range {_money(lo, True)} to {_money(hi, True)})"
    if e.get("luck"):
        return f"{s}. {e['luck']}"
    if p is not None:
        s += ". Chance alone often gives a gap this size" if p >= ENOUGH else ". Chance alone rarely gives a gap this size"
    elif e["lag"]:
        s += f". Trades stay open for up to {e['lag']:,} more day{'' if e['lag'] == 1 else 's'} here, which leaves too few separate stretches to say how often chance alone gives this"
    return s + "."


def _day_words(e: dict | None, na: str, nb: str) -> str | None:
    """What the single day with the largest gap did to the totals."""
    top = (e or {}).get("largest")
    if not top or abs(top["difference"]) < 0.005 or e.get("same_trades"):
        return None
    day, ahead, total, rest = day_words(top["date"]), na if top["difference"] > 0 else nb, e["total_difference"], top["without"]
    if abs(total) < 0.005 <= abs(rest):
        return f"The largest single day was {day}, {_money(abs(top['difference']))} in favour of {ahead}. Without it {na if rest > 0 else nb} would be ahead, by {_money(abs(rest))} in all."
    if total * rest < 0 and abs(rest) >= 0.005:
        return f"One day decides it: without {day}, {na if rest > 0 else nb} would be ahead instead, by {_money(abs(rest))} in all."
    return f"The largest single day was {day}, {_money(abs(top['difference']))} in favour of {ahead}. Without it {na if rest > 0 else nb} is still ahead, by {_money(abs(rest))} in all." if abs(rest) >= 0.005 else f"All of it comes from one day, {day}."


# ----------------------------------------------------------------------------- the conclusion
def conclusion(items: list[dict], pairs: list[dict], common: dict, days: int | None, same: bool = True, dropped: bool = False, sizes: str = "") -> dict:
    """{"lead", "second", "why"}: who made what, whether the gap says anything, and what makes the totals hard to compare. `days`: how many days all
    were tested on; each item's `inside` counts its own days among them, so a count never stands beside another stretch than its own. `sizes`: how the
    sizes of those that traded differ (compare.sizes_apart); that is said before any amount. Only a strategy
    that traded is ranked; one that did not is named with the reason."""
    name = {i["id"]: i["letter"] for i in items}
    full = lambda i: f"{i['letter']}, {W._low(i['name'])}," if len(i["name"]) <= 34 else i["letter"]  # noqa: E731
    ranked = sorted((i for i in items if i["net"] is not None), key=lambda i: -i["net"])
    none = " ".join(f"{i['letter']} made no trade: {i['none']}." for i in items if i["net"] is None and i.get("none"))
    if not ranked:
        return {"lead": "None of these made a trade.", "second": None, "why": none or None}
    n, acting = len(ranked), [i for i in items if i["net"] is not None]
    best, trades = ranked[0], lambda i: f"{i['trades']:,} trade{'' if i['trades'] == 1 else 's'}"  # noqa: E731
    free = [i for i in ranked if not W.after_costs(i.get("costs"))]   # "after costs" is said when it is true of all of them
    after = "" if free else " after costs"
    level = [i for i in ranked if abs(i["net"] - best["net"]) < 0.005]
    top = lambda did: (f"{full(best)} {did}: {_money(abs(best['net']))} on {trades(best)}." if len(level) == 1  # noqa: E731
                       else f"{_list([i['letter'] for i in level])} {did}: {_money(abs(best['net']))} each.")
    won = [i for i in ranked if i["net"] > 0]
    of = f"{_count(n)} that traded" if len(items) > n else _count(n)
    if n == 1:
        made = "came out at exactly nothing" if abs(best["net"]) < 0.005 else f"{'made' if best['net'] > 0 else 'lost'} {_money(abs(best['net']))}"
        lead = f"Only {full(best)} traded{' on these days' if dropped else ''}: it {made}{after} on {trades(best)}."
    elif n == 2:
        a, b = ranked[0], ranked[-1]
        usd = lambda i: W.alike(a["net"], b["net"])(abs(i["net"]))  # noqa: E731
        if abs(a["net"] - b["net"]) < 0.005:
            who = "Both" if len(items) == 2 else _list([i["letter"] for i in acting])
            lead = f"{who} {'made' if a['net'] >= 0 else 'lost'} the same: {usd(a)}{after}." if round(a["net"], 2) else f"{who} came out at exactly nothing{after}."
        elif len(won) == 1:
            lead = f"{full(a)} made {usd(a)}{after}; {full(b)} " + (f"lost {usd(b)}." if round(b["net"], 2) else "came out at exactly nothing.")
        elif not won and not round(a["net"], 2):
            lead = f"{full(a)} came out at exactly nothing{after}; {full(b)} lost {usd(b)}."
        else:
            lead = f"{full(a)} {'made more' if won else 'lost less'}: {usd(a)}{after}, against {usd(b)}."
    elif len(level) == n:
        lead = f"All {of} " + (f"{'made' if best['net'] > 0 else 'lost'} the same{after}: {_money(abs(best['net']))} each." if round(best["net"], 2) else f"came out at exactly nothing{after}.")
    elif not won and not round(best["net"], 2):
        lead = f"None of the {of} made money{after}. {full(best) if len(level) == 1 else _list([i['letter'] for i in level])} came out at exactly nothing."
    elif not won:
        lead = f"All {of} lost money{after}. {top('lost least')}"
    elif len(won) == 1:
        lead = f"Only one of the {of} made money{after}. {full(best)} made {_money(best['net'])} on {trades(best)}."
    else:
        lead = f"{'All' if len(won) == n else W._cap(_count(len(won))) + ' of the'} {of} made money{after}. {top('made most')}"

    guess = [i for i in ranked if i.get("modeled")]
    if len(guess) == n:
        lead = f"{I.MODELED}: {W._low(lead)}"   # "A, ..." keeps its letter: a capital alone is not lowered
    elif guess:
        lead += " " + _list([i["letter"] for i in guess]) + (" is" if len(guess) == 1 else " are") + " on modeled prices, an estimate."
    if sizes and n > 1:
        lead = f"{sizes}: the dollars are not like for like. {lead}"
    second = pairs[0]["every"]["words"] if n == 2 and pairs and pairs[0].get("every") else _gaps(pairs, best["id"], name) if n > 2 else None

    why = [none] if none else []
    short = [i for i in items if i.get("unpaid")]
    if short:   # a total that stops where the money did is no measure of the rule
        why.append(f"{_list([i['letter'] for i in short])} could not pay for every entry ({_list([format(i['unpaid'], ',') for i in short])} left out), so "
                   f"{'its total stops' if len(short) == 1 else 'their totals stop'} short.")
    gone = [i for i in items if i.get("wiped")]
    if gone:    # trades after the account was at zero are in its total, and could not have been placed
        late = sum(i["wiped"]["later"] for i in gone)
        why.append(f"The {'account' if len(gone) == 1 else 'accounts'} of {_list([i['letter'] for i in gone])} {'was' if len(gone) == 1 else 'were'} wiped out on the way ({_list([day_words(i['wiped']['on']) for i in gone])})"
                   + (f"; {'its total counts' if len(gone) == 1 else 'their totals count'} {W._n(late, 'later trade')} that could not have been placed." if late else "."))
    if n > 1:
        why += _totals(acting, ranked, name, common, days, same, len(items) > n)
    if len(free) == n:
        why.append(f"No commission and no slippage were counted for {'any of them' if n > 1 else 'it'}, so real accounts would have done worse.")
    elif free:
        why.append(f"No commission and no slippage were counted for {_list(sorted(i['letter'] for i in free))}, so {'its total looks' if len(free) == 1 else 'their totals look'} better beside the others than "
                   f"{'it is' if len(free) == 1 else 'they are'}.")
    return {"lead": lead, "second": second, "why": " ".join(why) or None}


def _gaps(pairs: list[dict], best: str, name: dict[str, str]) -> str | None:
    """Of three or more: which gaps are larger than chance alone often gives, which are not, and which cannot be told from luck, each pair by
    name. The same trades at two costs are left out: what parts them is a price and no draw."""
    every = [p for p in pairs if (p.get("every") or {}).get("mean_difference") is not None]
    draws = [p for p in every if not p["every"].get("same_trades") and not p["every"].get("sizes")]   # dollars of two sizes are no gap to judge
    told = [p for p in draws if p["every"].get("p_adjusted") is not None]
    clear = [p for p in told if p["every"]["p_adjusted"] < ENOUGH]
    close, thin = [p for p in told if p not in clear], [p for p in draws if p not in told]
    between = lambda ps: ("the gap " if len(ps) == 1 else "the gaps ") + _list(["between " + name[p["a"]] + " and " + name[p["b"]] for p in ps])  # noqa: E731
    if every and all(p["every"].get("same_trades") for p in every):
        if all(abs(p["every"].get("total_difference") or 0.0) < 0.005 for p in every):
            return "They make the same trades at the same costs."
        return "They make the same trades at different costs, so the gaps between them are certain: they are cost, not luck."
    if not draws:
        return None
    if not told:
        few = {p["every"]["days"] for p in draws if p["every"]["days"] < I.SMALL_SAMPLE}
        if len(few) == 1 and all(p["every"]["days"] in few for p in draws):
            k = few.pop()
            return f"Day by day, {_days(k)} {'is' if k == 1 else 'are'} too few to tell {'any of the gaps' if len(draws) > 1 else between(draws)} from luck."
        return f"Day by day, there is too little to tell {'any of the gaps' if len(draws) > 1 else between(draws)} from luck; each pair below says why."
    rest = f" There is too little to tell {between(thin) if len(thin) <= 3 else f'the other {len(thin)} gaps'} from luck." if thin else ""
    if not clear:
        if len(told) == len(pairs):
            return "Day by day, none is ahead of another by more than chance alone often gives."
        return f"Day by day, {between(close) if len(close) <= 3 else f'the {len(close)} gaps that can be judged'} {'is' if len(close) == 1 else 'are'} no larger than chance alone often gives." + rest
    over = [(p["a"], p["b"]) if p["every"]["mean_difference"] >= 0 else (p["b"], p["a"]) for p in clear]
    over.sort(key=lambda x: (x[1] != best, x[0] != best))   # who is ahead of the one that made most comes first
    beaten, others = [name[b] for a, b in over if a == best and over[0][1] != best], [i for i in name if i != best and any(best in (p["a"], p["b"]) and i in (p["a"], p["b"]) for p in pairs)]
    if beaten and len(beaten) == len(others):
        return f"Day by day, {name[best]} is ahead of every other by more than chance alone often gives."
    if beaten:
        level = [name[p["b"] if p["a"] == best else p["a"]] for p in close if best in (p["a"], p["b"])]
        thin = [p for p in thin if best in (p["a"], p["b"])]
        return (f"Day by day, {name[best]} is ahead of {_list(beaten)} by more than chance alone often gives" + (f", and not clearly ahead of {_list(level)}." if level else ".")
                + (f" There is too little to tell {between(thin)} from luck." if thin else ""))
    who = _list([f"{name[a]} is ahead of {name[b]}" for a, b in over[:3]])
    return (f"Day by day, {who} by more than chance alone often gives" + (f", and so {'is one more gap' if len(over) == 4 else f'are {len(over) - 3} more gaps'}" if len(over) > 3 else "")
            + (f"; {between(close) if len(close) <= 3 else f'the {len(close)} other gaps that can be judged'} {'is' if len(close) == 1 else 'are'} not that large." if close else ".") + rest)


def _totals(acting: list[dict], ranked: list[dict], name: dict[str, str], common: dict, days: int | None, same: bool, others: bool) -> list[str]:
    """What makes the totals of those that traded hard to compare: other stretches, or other days within one."""
    n, best, out = len(acting), ranked[0], []
    together = "both" if n == 2 else "all of them"
    who = f"{_list([i['letter'] for i in acting])} {'both' if n == 2 else 'all'}" if others else together
    if days == 0:
        out.append(f"There is no day on which {who.replace(' all', ' were all').replace(' both', ' were both') if others else together + ' were'} tested, so their totals come from different days.")
    elif not same:
        each = ", ".join(f"{i['letter']} on {i['tested_on']:,}" for i in acting) if all(i.get("tested_on") for i in acting) else ""
        out.append(f"They were not tested on the same days{f': {each}' if each else ''}{f', and {together} on {days:,}' if each and days else ''}.")
    if common["sessions"] and max(i["sessions"] for i in acting) > common["sessions"]:
        nets = {k: v["net"] for k, v in common["items"].items() if k in {i["id"] for i in acting}}
        up = [k for k, x in nets.items() if x > 0]
        first, write = max(nets, key=lambda k: nets[k]), W.alike(*nets.values())
        usd = lambda x: write(x + 0.0).replace("\u2212", "-")  # noqa: E731
        tail = (f"all {_count(n)} made money" if len(up) == n else f"all {_count(n)} lost money" if not up else f"{_list([name[k] for k in up])} made money" if len(up) <= 2 else f"{_count(len(up))} of the {_count(n)} made money") if n > 2 else (
            f"{name[first]} is ahead, {usd(nets[first])} against {usd(min(nets.values()))}" if abs(max(nets.values()) - min(nets.values())) >= 0.005 else f"both {'made' if nets[first] >= 0 else 'lost'} {usd(abs(nets[first]))}")
        few, more = min(acting, key=lambda i: i["inside"]), max(acting, key=lambda i: i["inside"])
        extra = more["inside"] - common["sessions"]
        if days and few["inside"] < 0.6 * more["inside"]:
            held = few["kept_out"]
            stretch = _days(days) if same else f"the {_days(days)} {together} were tested on"
            if held["days"] and not (few.get("unpaid") and len(held["words"]) == 1):
                out.append(f"{name[few['id']]} traded on {few['inside']:,} of {stretch}; on {held['days']:,} more its own limits kept it out ({', or '.join(held['words'][:2])}).")
            else:
                out.append(f"{name[few['id']]} traded on only {few['inside']:,} of {stretch}.")
        elif n == 2 and extra > 0 and few["inside"] == common["sessions"]:
            out.append(f"{name[more['id']]} also traded on {_days(extra)} when {name[few['id']]} did not.")
        elif same:
            out.append("They did not trade on the same days.")
        out.append(f"On the {_days(common['sessions'])} {who} traded, {tail}" + ("" if n == 2 or first == best["id"] or len(up) not in (0, n) else f", and {name[first]} did best") + ".")
    elif not common["sessions"] and days != 0:
        out.append(f"There is no day on which {who} traded, so their totals come from different days.")
    return out


def _list(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


# ----------------------------------------------------------------------------- the page
def _without(rec: dict, drop: set[str]) -> dict:
    """The record without the trades opened on these days (and without its own totals, when they counted one of them)."""
    if not drop:
        return rec
    raw = rec.get("_raw") or {}
    asked, made = [str(m.get("date")) for m in raw.get("moments") or [] if isinstance(m, dict)], [str(t.get("entry_date")) for t in CP._trades(rec)]
    skipped = [dict(s) for s in _skipped(rec)]
    named = _named(skipped)
    for d in drop:   # the entries of that day that became no trade are no longer counted, each under its own reason where the record names the day
        n = asked.count(d) - made.count(d)
        s = named.get(d) or max((s for s in skipped if int(s["count"]) > len(s.get("examples") or [])), key=lambda s: int(s["count"]), default=None) if n > 0 or d in named else None
        if s:
            s["count"] = max(int(s["count"]) - max(n, 1), 0)
    dated = {k: [x for x in v if str(x) not in drop] if isinstance(v, list) else v for k, v in (rec.get("skipped_dates") or {}).items()}
    if isinstance(raw.get("moments"), list):
        raw = {**raw, "moments": [m for m in raw["moments"] if not (isinstance(m, dict) and str(m.get("date")) in drop)]}
    more = {**({"entries": {**rec["entries"], "skipped": skipped}} if skipped else {}), **({"skipped_dates": dated} if dated else {})}
    left = [t for t in CP._trades(rec) if str(t.get("entry_date")) not in drop]
    return {**rec, **more, "figures": {} if len(left) < len(CP._trades(rec)) else rec.get("figures") or {}, "_raw": raw, "_trades": left}


def _none(rec: dict) -> str:
    """Why a strategy has no trade on the days that are looked at, from its whole record."""
    if CP._trades(rec):
        return "all its trades were on the days left out"
    if rec.get("_unresolved"):
        return "what it opened was still open when the stored prices end"
    kept = [_reasons(rec, own) for own in (False, True)]
    n, words = sum(k["count"] for k in kept), [r["words"] for r in sorted((r for k in kept for r in k["reasons"]), key=lambda r: -r["count"])]
    if not n:
        return "no day met its conditions"
    return f"{'its only entry could not be made' if n == 1 else f'none of its {n:,} entries could be made'} ({', or '.join(words[:2])})"


def page(records: list[dict], costs: dict | None = None, without: list[str] | None = None, calendar: Callable[[str], list[str]] | None = None, off: list[str] | None = None) -> dict:
    """compare.view with each strategy named from its plan, every pair also over every day both were tested on, the list of days,
    each strategy without its best trades and at other slippage, and the conclusion. `without`: days left out of everything;
    `off`: results that keep their letter and name in the list and are left out of every figure. A strategy without a trade on the days that are
    looked at stays in the table with the reason, and is in no pair and no ranking."""
    if len({CP._is_future(r) for r in records}) > 1:  # compare.view says the same, and is only given those that traded
        raise ValueError("A futures backtest and an options or shares backtest cannot be set side by side: compare futures backtests with futures backtests.")
    drop, away = {str(d) for d in without or []}, set(off or [])
    named, called = names(records), letters([r["result_id"] for r in records])
    whole = {r["result_id"]: r for r in records if r["result_id"] not in away}
    by = {i: _without(r, drop) for i, r in whole.items()}
    ids = list(by)
    everyone = [{"id": r["result_id"], "letter": called[r["result_id"]], "name": named[r["result_id"]], "title": W.title(r.get("plan") or {}), "on": r["result_id"] not in away,
                 "symbol": r.get("symbol") or (r.get("plan") or {}).get("symbol"), "asset_class": r.get("asset_class"), "costs_setting": CP.costs_setting(r), "tested": _tested(r)} for r in records]
    if len(ids) < 2:
        return {"all": everyone, "items": [], "without": sorted(drop)}
    act = [i for i in ids if CP._trades(by[i])]
    v = CP.view([by[i] for i in act] if len(act) > 1 else [{**r, "status": "confirmed"} for r in by.values()], costs, called)
    have = {it["id"]: it for it in v["items"]}
    for i in ids:  # one that made no trade: nothing to work out, and still one of those that were chosen
        if i not in have:
            have[i] = {"id": i, "label": named[i], "what": CP.plan_line(by[i]), "sessions": 0, "headline": by[i].get("headline"), "costs_setting": CP.costs_setting(by[i]), "recost": {"ok": False, "why": "It made no trade."}, "recosted": False}
            for scope in ("full", "common"):
                v["scopes"][scope]["items"][i] = {**CP.scope_figures([]), "drawdown_basis": "entry_date"}
    v["items"], v["all"] = [have[i] for i in ids], everyone
    v["pairs"] = [p for p in v["pairs"] if p["a"] in act and p["b"] in act]
    rows = {i: CP.rows_of(by[i], costs)[0] for i in ids}
    pnl = {i: CP.per_session(rows[i]) for i in ids}
    trades = {i: CP._trades(by[i]) for i in ids}
    kept = {i: kept_out(whole[i]) for i in ids}
    for p in v["pairs"]:
        a, b = p["a"], p["b"]
        days, count = _span([by[a], by[b]], calendar, drop)
        p["every"] = every_day(kept[a], kept[b], pnl[a], pnl[b], days, count, _lag(trades[a], trades[b]), drop)
        p["no_every"] = None if p["every"] else _no_every(kept[a], kept[b], count, called[a], called[b])
        if p["every"] and CP._strategy_key(by[a]) == CP._strategy_key(by[b]) and _bare(trades[a]) == _bare(trades[b]):  # one rule at two costs: the gap is a price, not a draw
            p["every"].update({"same_trades": True, "p_value": None, "interval_95": None})
        if p["every"]:
            gaps, gone = p["every"].pop("gaps"), drop | set(p["every"]["left_out_dates"])
            on = lambda i: (called[i], *_made(rows[i], by[i], None if days is None else set(days), gone))  # noqa: E731
            apart = CP.sizes_apart([by[a], by[b]], called)
            p["every"]["luck"] = None if p["every"].get("same_trades") else CP.UNLIKE if apart else I.gap_luck(gaps, on(a), on(b))
            if p["every"]["luck"]:
                p["every"]["p_value"] = None
            if apart and not p["every"].get("same_trades"):
                p["every"].update(sizes=apart, interval_95=None)
    told = [p["every"] for p in v["pairs"] if p["every"] and p["every"]["p_value"] is not None]
    for e, adjusted in zip(told, CP.holm([e["p_value"] for e in told])):
        e["p_adjusted"] = adjusted
    for p in v["pairs"]:
        if p["every"]:
            p["every"]["words"] = _pair_words(p["every"], called[p["a"]], called[p["b"]])
            p["every"]["day_words"] = _day_words(p["every"], called[p["a"]], called[p["b"]])
    shared = set.intersection(*(set(pnl[i]) for i in act)) if len(act) > 1 else set()
    for it in v["items"]:
        r, i = by[it["id"]], it["id"]
        f = v["scopes"]["full"]["items"][i]
        it.update({"modeled": I.modeled(r), "unpaid": W.unpaid(r.get("entries")), "wiped": CP.wiped(r, rows[i]), "letter": called[i], "name": named[i], "title": W.title(r.get("plan") or {}), "symbol": r.get("symbol") or (r.get("plan") or {}).get("symbol"), "tested": _tested(r), "net": f["net"] if f["trades"] else None, "costs": f.get("costs") if f["trades"] else None,
                   "trades": f["trades"], "none": None if f["trades"] else _none(whole[i]), "could_not": _reasons(r, False), "held": _reasons(r, True), "what_if": whatif.rows(r, costs)})
        for scope, on in (("full", None), ("common", shared)):  # the same trades with fewer of them, and at other costs, for the days that are looked at
            v["scopes"][scope]["items"][i]["what_if"] = it["what_if"] if on is None else whatif.rows(r, costs, on)
    could = {i: kept[i]["could"] - drop for i in ids}
    union = sorted(set().union(*[set(pnl[i]) | could[i] for i in act]))
    on = {i: (_span([by[i]], calendar, drop)[0], _tested(by[i])) for i in ids}   # the days each was tested on: listed, or from and to
    off_test = lambda i, d: d not in on[i][0] if on[i][0] is not None else not (on[i][1]["start"] or d) <= d <= (on[i][1]["end"] or d)  # noqa: E731
    on = {i: (None if x is None else set(x), t) for i, (x, t) in on.items()}
    mark = lambda i, d: "t" if d in pnl[i] else "o" if off_test(i, d) else "x" if d in could[i] else "l" if d in kept[i]["own"] else "n" if kept[i]["known"] or (kept[i]["unsure"] and d not in kept[i]["unsure"]) else "u"  # noqa: E731
    v["days"] = {"dates": union, "pnl": {i: [None if d not in pnl[i] else round(pnl[i][d], 2) for d in union] for i in ids}, "state": {i: "".join(mark(i, d) for d in union) for i in ids}}
    of = [by[i] for i in act or ids]
    days, count = _span(of, calendar, drop)
    ts = [_tested(r) for r in of]
    start, end = (max(t["start"] for t in ts), min(t["end"] for t in ts)) if all(t["start"] and t["end"] for t in ts) and count != 0 else (None, None)
    v["tested"] = {"start": start, "end": end, "sessions": count, "same": len({tuple(t.values()) for t in ts}) == 1}
    v["without"] = sorted(drop)
    in_all = set(days) if days is not None else None
    counted = lambda ds: len(ds) if in_all is None else len(set(ds) & in_all)  # noqa: E731
    v["conclusion"] = conclusion([{**it, "sessions": len(pnl[it["id"]]), "inside": counted(pnl[it["id"]]), "tested_on": _span([by[it["id"]]], calendar, drop)[1],
                                   "kept_out": {"days": counted(set(kept[it["id"]]["own"]) - drop), "words": [r["words"] for r in it["held"]["reasons"]]}} for it in v["items"]],
                                 v["pairs"], v["scopes"]["common"], count, v["tested"]["same"], bool(drop), CP.sizes_apart([by[i] for i in act], called))
    if held := next((n for n in v["notes"] if FALL.search(n)), None):   # said below the table instead, when its figures are such ones
        v["notes"].remove(held)
        for s in v["scopes"].values():
            if any(f["trades"] and f.get("drawdown_basis") == "entry_date" for f in s["items"].values()):
                s["fall"] = "Some positions were held overnight. Each trade counts here on the day it was opened, so the largest fall is not the one the account went through day by day."
    v["notes"] = _notes(v, len(told))
    return v


FALL = re.compile("held past the session they were entered on")


def _notes(v: dict, told: int) -> list[str]:
    out = ["On a day a rule chose not to trade, or its own limits kept it out, it made $0. Days on which one of the two could not trade, for want of a price or an open market, are left out."] if any(p["every"] for p in v["pairs"]) else []
    out += list(dict.fromkeys(p["no_every"] for p in v["pairs"] if p["no_every"]))[:3]
    if any(p["every"] and p["every"]["interval_95"] for p in v["pairs"]):
        out.append("A likely range is the wider of two: one takes the days one by one, the other allows for quiet and wild days coming in runs.")
    if told > 1:
        out.append(f"{told} pairs are looked at here. The more pairs, the more often one stands out by luck, so the chances given allow for that (Holm's adjustment).")
    return out + [n for n in v["notes"] if not REPLACED.match(n)]


def finite(x: Any) -> Any:
    """The same answer with no number that JSON cannot hold."""
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: finite(y) for k, y in x.items()}
    if isinstance(x, (list, tuple)):
        return [finite(y) for y in x]
    return x

