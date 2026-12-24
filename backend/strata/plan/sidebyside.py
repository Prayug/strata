"""V14: what the comparison page says about several backtests, on top of `compare.view`.

compare.view sets two strategies side by side on the days both traded. That answers "which was better when both acted" and says
nothing about a rule whose whole idea is to stay out: "follow the candle, but only when it is large" and "follow the candle"
make the same on every day both trade. So this module adds the other question, over every day both were tested on, with $0 on a
day a rule chose not to trade. A day on which a rule wanted to trade and could not (no recorded price near the time, an early
close) is neither a trade nor a choice: it is left out of that comparison and counted.

It also gives each strategy a short name taken from its plan, the plain conclusion the page opens with, the list of days, and
the same comparison without chosen days ("what if 9 April 2025 had not happened"). Arithmetic on stored trades: no test is run.
"""
from __future__ import annotations

import math
import re
from typing import Any, Callable

from strata.plan import compare as CP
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
    if size.get("contracts") is not None:
        out["size"] = f"{size['contracts']} contract{'' if size['contracts'] == 1 else 's'}"
    if p.get("direction") == "random":
        out["seed"] = f"draw {p.get('seed', 0)}"
    if p.get("bar_minutes"):
        out["bars"] = f"{p['bar_minutes']}-minute bars"
    if size.get("value") is not None:
        out["size"] = f"{size['value']:g} {str(size.get('type') or 'contracts').replace('_', ' ')}"
    if account.get("capital") is not None:
        out["capital"] = f"${account['capital']:,.0f} account"
    if period.get("start") or period.get("end"):
        a, b = period.get("start"), period.get("end")
        out["period"] = f"{day_words(a)} to {day_words(b)}" if a and b else f"from {day_words(a)}" if a else f"to {day_words(b)}"
    else:
        out["period"] = "every stored day"
    return out


def names(recs: list[dict]) -> dict[str, str]:
    """A short distinct name for each result: the label it was given when several were run together, when that label says
    something and states no number that could have been left behind; else what its plan does, without the parts all share. Costs
    are not part of what it does: two results of one rule at two prices are told apart by `_settings`."""
    ids = [r["result_id"] for r in recs]
    given, titles = {}, {}
    for r in recs:
        label = str((((r.get("origin") or {}).get("batch") or {}).get("label")) or "").strip()
        given[r["result_id"]] = "" if not label or len(label) > 60 or GENERIC.fullmatch(label) else label
        titles[r["result_id"]] = W.title({**r["plan"], "costs": None}) if (r.get("plan") or {}).get("legs") or (r.get("plan") or {}).get("positions") or r.get("asset_class") == "future" else ""
    one_symbol = len({str(r.get("symbol") or (r.get("plan") or {}).get("symbol")) for r in recs}) == 1
    own = [i for i in ids if not given[i]]
    base = dict(given)
    if own:
        texts = [re.sub(r"^[A-Z.]+: ", "", titles[i]) if one_symbol else titles[i].replace(": ", " ", 1) for i in own]
        parts = [CP._top_parts(t) for t in texts]
        shared = [x for x in parts[0] if all(x in p for p in parts)] if len(own) > 1 else []
        for i, p, t in zip(own, parts, texts):
            base[i] = ", ".join(x for x in p if x not in shared) or t
        firsts = [base[i].split() for i in own]
        k = 0  # words every name starts with say nothing here ("Same-day ATM call", "Same-day ATM put"), as long as one is left
        while len(own) > 1 and all(len(w) > k + 1 for w in firsts) and len({w[k] for w in firsts}) == 1:
            k += 1
        for i, w in zip(own, firsts):
            base[i] = " ".join(w[k:])
        if any(re.search(r"\bafter\b|\bwhen\b|\bon some days\b|\bconditions\b|\bonly\b", base[i]) for i in own):
            for r in recs:
                i, p = r["result_id"], r.get("plan") or {}
                if i in own and not (p.get("entry") or {}).get("where") and not any(x.get("when") for x in p.get("positions") or []):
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
    seen: dict[str, int] = {}
    for i in ids:
        seen[out[i]] = seen.get(out[i], 0) + 1
        if seen[out[i]] > 1:
            out[i] = f"{out[i]} ({seen[out[i]]})"
    return out


def letters(ids: list[str]) -> dict[str, str]:
    """A, B, C ... by the order they were chosen in: what a sentence calls each of them."""
    return {i: "ABCDEFGHIJKL"[k] for k, i in enumerate(ids)}


# ----------------------------------------------------------------------------- each day of each strategy
def _tested(rec: dict) -> dict:
    t = (rec.get("period") or {}).get("tested") or {}
    return {"start": t.get("start"), "end": t.get("end"), "sessions": t.get("sessions")}


def missed(rec: dict, traded: dict[str, float]) -> tuple[set[str], bool]:
    """(the days on which the plan asked for a trade and none could be made, whether all of them are known). From the entry
    moments kept with the result; for a record without them, from the dates its skipped entries name."""
    moments = (rec.get("_raw") or {}).get("moments")
    if isinstance(moments, list) and moments:
        return {str(m.get("date")) for m in moments if isinstance(m, dict) and m.get("date")} - set(traded), True
    skipped = [s for s in (rec.get("entries") or {}).get("skipped") or [] if isinstance(s, dict)]
    known = all(int(s.get("count") or 0) <= len(s.get("examples") or []) for s in skipped)
    return {str(d) for s in skipped for d in s.get("examples") or []} - set(traded), known


def _reason(text: str) -> str:
    """The engine's reason for an entry that could not be made, in a few words."""
    t = str(text)
    for part, words in (("closes early", "early close, no such exit time"), ("already open", "an earlier position was still open"), ("outside the strikes stored", "strike not in your data"),
                        ("gap of the strikes stored", "strike may be missing from your data"), ("had not traded by the entry", "the option had not traded yet"), ("no recorded", "no recorded trade near the time")):
        if part in t:
            return words
    return t if len(t) <= 60 else t[:59].rsplit(" ", 1)[0] + "\u2026"


def _span(recs: list[dict], calendar: Callable[[str], list[str]] | None) -> tuple[list[str] | None, int | None]:
    """(the days every one of these was tested on, how many): the days from the stored prices when their number still agrees with
    the results, else only the number when all were tested on the same stretch, else nothing."""
    ts = [_tested(r) for r in recs]
    if any(not t["start"] or not t["end"] for t in ts):
        return None, None
    a, b = max(t["start"] for t in ts), min(t["end"] for t in ts)
    if a > b:
        return [], 0
    lists = []
    for r, t in zip(recs, ts):
        try:
            days = [d for d in (calendar(str(r.get("symbol") or (r.get("plan") or {}).get("symbol"))) if calendar else []) if t["start"] <= d <= t["end"]]
        except Exception:  # noqa: BLE001  (prices that cannot be read now: the results still hold their counts)
            days = []
        if len(days) != t["sessions"]:  # days were added or replaced inside the stretch since this was calculated
            lists = None
            break
        lists.append({d for d in days if a <= d <= b})
    if lists:
        both = sorted(set.intersection(*lists))
        return both, len(both)
    same = {(t["start"], t["end"], t["sessions"], str(r.get("symbol"))) for r, t in zip(recs, ts)}
    return None, ts[0]["sessions"] if len(same) == 1 else None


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


def every_day(ra: dict, rb: dict, a: dict[str, float], b: dict[str, float], days: list[str] | None, count: int | None, lag: int) -> dict | None:
    """Two strategies over every day both were tested on: $0 on a day a rule chose not to trade, and a day either wanted to
    trade and could not left out. None when it cannot be told which days those were."""
    if count is None:
        return None
    (ma, ka), (mb, kb) = missed(ra, a), missed(rb, b)
    if not (ka and kb):
        return None
    inside = set(days) if days is not None else None
    out = {d for d in ma | mb if inside is None or d in inside}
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
    return {"days": n, "total_difference": total, **t, "left_out": len(out), "a_only": len(set(a) & union - set(b)), "b_only": len(set(b) & union - set(a)), "both": len(set(a) & set(b) & union),
            "neither": n - len(union), "largest": None if top is None else {"date": top, "difference": a.get(top, 0.0) - b.get(top, 0.0), "without": total - (a.get(top, 0.0) - b.get(top, 0.0))}}


def _bare(trades: list[dict]) -> list[tuple]:
    """Each trade as its days and what it made before any cost: equal for two runs that made the same trades."""
    return sorted((str(t.get("entry_date")), int(t.get("entry_ts") or 0), round(float(t.get("pnl") or 0) + float(t.get("commissions") or 0) + float(t.get("slippage") or 0), 2)) for t in trades)


def _pair_words(e: dict | None, na: str, nb: str) -> str | None:
    if not e or e["mean_difference"] is None:
        return None
    mean, iv, p = e["mean_difference"], e["interval_95"], e.get("p_adjusted", e["p_value"])
    if abs(mean) < 0.005 and not iv:
        return f"Over the {_days(e['days'])} both were tested on, {na} and {nb} made the same."
    up, down = (na, nb) if mean >= 0 else (nb, na)
    if e.get("same_trades"):
        return f"{na} and {nb} make the same trades at different costs. {down} pays {_money(abs(mean), True)} a day more for them, so the gap is certain: it is cost, not luck."
    s = f"Over all {_days(e['days'])} both were tested on, {up} ended {_money(abs(mean), True)} a day ahead of {down} on average"
    if iv:
        lo, hi = sorted(x if mean >= 0 else -x for x in iv)
        s += f" (likely range {_money(lo, True)} to {_money(hi, True)})"
    if p is not None:
        s += ". Chance alone often gives a gap this size" if p >= ENOUGH else ". Chance alone rarely gives a gap this size"
    return s + "."


def _day_words(e: dict | None, na: str, nb: str) -> str | None:
    """What the single day with the largest gap did to the totals."""
    top = (e or {}).get("largest")
    if not top or abs(top["difference"]) < 0.005 or e.get("same_trades"):
        return None
    day, ahead, total, rest = day_words(top["date"]), na if top["difference"] > 0 else nb, e["total_difference"], top["without"]
    if total * rest < 0 and abs(rest) >= 0.005:
        return f"One day decides it: without {day}, {na if rest > 0 else nb} would be ahead instead, by {_money(abs(rest))} in all."
    return f"The largest single day was {day}, {_money(abs(top['difference']))} in favour of {ahead}. Without it {na if rest > 0 else nb} is still ahead, by {_money(abs(rest))} in all." if abs(rest) >= 0.005 else f"All of it comes from one day, {day}."


# ----------------------------------------------------------------------------- the conclusion
def conclusion(items: list[dict], pairs: list[dict], common: dict, days: int | None) -> dict:
    """{"lead", "second", "why"}: who made what, whether the gap says anything, and what makes the totals hard to compare."""
    n, name = len(items), {i["id"]: i["letter"] for i in items}
    full = lambda i: f"{i['letter']}, {i['name'][:1].lower() + i['name'][1:]}," if len(i["name"]) <= 34 else i["letter"]  # noqa: E731
    ranked = sorted((i for i in items if i["net"] is not None), key=lambda i: -i["net"])
    if not ranked:
        return {"lead": "None of these made a trade.", "second": None, "why": None}
    best, trades = ranked[0], lambda i: f"{i['trades']:,} trade{'' if i['trades'] == 1 else 's'}"  # noqa: E731
    after = " after costs" if any(W.after_costs(i.get("costs")) for i in ranked) else ""
    won = [i for i in ranked if i["net"] > 0]
    if n == 2:
        a, b = ranked[0], ranked[-1]
        if abs(a["net"] - b["net"]) < 0.005:
            lead = f"Both made the same: {_money(a['net'])}{after}."
        elif len(won) == 1:
            lead = f"{full(a)} made {_money(a['net'])}{after}; {full(b)} lost {_money(abs(b['net']))}."
        else:
            lead = f"{full(a)} {'made more' if won else 'lost less'}: {_money(a['net'])}{after}, against {_money(b['net'])}."
    elif not won:
        lead = f"All {_count(n)} lost money{after}. {full(best)} lost least: {_money(abs(best['net']))} on {trades(best)}."
    elif len(won) == 1:
        lead = f"Only one of the {_count(n)} made money{after}. {full(best)} made {_money(best['net'])} on {trades(best)}."
    else:
        lead = f"{'All' if len(won) == n else W._cap(_count(len(won))) + ' of the'} {_count(n)} made money{after}. {full(best)} made most: {_money(best['net'])} on {trades(best)}."

    told = [p for p in pairs if (p.get("every") or {}).get("p_adjusted") is not None]
    clear = [p for p in told if p["every"]["p_adjusted"] < ENOUGH]
    ahead = lambda p: (p["a"], p["b"]) if p["every"]["mean_difference"] >= 0 else (p["b"], p["a"])  # noqa: E731
    second = None
    if n == 2 and pairs[0].get("every"):
        second = pairs[0]["every"]["words"]
    elif told and not clear:
        second = f"Day by day, none is ahead of another by more than chance alone often gives ({len(told)} pairs compared)."
    elif clear:
        over = [ahead(p) for p in clear]
        beaten = [name[b] for a, b in over if a == best["id"]]
        if len(beaten) == n - 1:
            second = f"Day by day, {name[best['id']]} is ahead of every other by more than chance alone often gives."
        elif beaten:
            second = f"Day by day, {name[best['id']]} is ahead of {_list(beaten)} by more than chance alone often gives, and not clearly ahead of {_list([name[i['id']] for i in ranked if i['id'] != best['id'] and name[i['id']] not in beaten])}."
        else:
            a, b = over[0]
            second = f"Day by day, {name[a]} is ahead of {name[b]} by more than chance alone often gives" + (f"; so are {_count(len(over) - 1)} more of the {len(told)} pairs." if len(over) > 1 else f"; the other {len(told) - 1} pairs are not that far apart." if len(told) > 1 else ".")

    why = None
    acted = {i["id"]: i["sessions"] for i in items}
    few = min(items, key=lambda i: i["sessions"])
    if common["sessions"] and max(acted.values()) > common["sessions"]:
        nets = {k: v["net"] for k, v in common["items"].items()}
        same = _days(common["sessions"])
        up = [k for k, x in nets.items() if x > 0]
        first = max(nets, key=lambda k: nets[k])
        tail = (f"all {_count(n)} made money" if len(up) == n else f"all {_count(n)} lost money" if not up else f"{_list([name[k] for k in up])} made money" if len(up) <= 2 else f"{_count(len(up))} of the {_count(n)} made money") if n > 2 else (
            f"{name[first]} is ahead, {_money(nets[first])} against {_money(min(nets.values()))}" if abs(max(nets.values()) - min(nets.values())) >= 0.005 else f"both made {_money(nets[first])}")
        more = max(items, key=lambda i: i["sessions"])
        extra = more["sessions"] - common["sessions"]
        lead_days = (f"{name[few['id']]} traded on only {few['sessions']:,} of {_days(days)}" if days and few["sessions"] < 0.6 * max(acted.values()) else
                     f"{name[more['id']]} also traded on {_days(extra)} when {name[few['id']]} did not" if n == 2 and few["sessions"] == common["sessions"] else "They did not trade on the same days")
        why = f"{lead_days}. On the {same} {'both' if n == 2 else 'all of them'} traded, {tail}" + ("" if n == 2 or first == best["id"] or len(up) not in (0, n) else f", and {name[first]} did best") + "."
    elif not common["sessions"]:
        why = "There is no day on which all of them traded, so their totals come from different days."
    if not after:
        why = " ".join(x for x in (why, "No commission and no slippage were counted for any of them, so real accounts would have done worse.") if x)
    short = [i for i in items if i.get("unpaid")]
    if short:   # a total that stops where the money did is no measure of the rule
        why = " ".join(x for x in (f"{_list([i['letter'] for i in short])} could not pay for every entry ({_list([format(i['unpaid'], ',') for i in short])} left out), so "
                                   f"{'its total stops' if len(short) == 1 else 'their totals stop'} short.", why) if x)
    return {"lead": lead, "second": second, "why": why}


def _list(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


# ----------------------------------------------------------------------------- the page
def _without(rec: dict, drop: set[str]) -> dict:
    """The record without the trades opened on these days (and without its own totals, which counted them)."""
    if not drop:
        return rec
    raw = rec.get("_raw") or {}
    if isinstance(raw.get("moments"), list):
        raw = {**raw, "moments": [m for m in raw["moments"] if not (isinstance(m, dict) and str(m.get("date")) in drop)]}
    return {**rec, "figures": {}, "_raw": raw, "_trades": [t for t in CP._trades(rec) if str(t.get("entry_date")) not in drop]}


def page(records: list[dict], costs: dict | None = None, without: list[str] | None = None, calendar: Callable[[str], list[str]] | None = None, off: list[str] | None = None) -> dict:
    """compare.view with each strategy named from its plan, every pair also over every day both were tested on, the list of days,
    each strategy without its best trades and at other slippage, and the conclusion. `without`: days left out of everything;
    `off`: results that keep their letter and name in the list and are left out of every figure."""
    drop, away = {str(d) for d in without or []}, set(off or [])
    named, called = names(records), letters([r["result_id"] for r in records])
    recs = [_without(r, drop) for r in records if r["result_id"] not in away]
    everyone = [{"id": r["result_id"], "letter": called[r["result_id"]], "name": named[r["result_id"]], "title": W.title(r.get("plan") or {}), "on": r["result_id"] not in away,
                 "symbol": r.get("symbol") or (r.get("plan") or {}).get("symbol"), "asset_class": r.get("asset_class"), "costs_setting": CP.costs_setting(r), "tested": _tested(r)} for r in records]
    if len(recs) < 2:
        return {"all": everyone, "items": [], "without": sorted(drop)}
    v = CP.view(recs, costs, called)
    v["all"] = everyone
    ids = [r["result_id"] for r in recs]
    by = dict(zip(ids, recs))
    pnl = {i: CP.per_session(CP.rows_of(by[i], costs)[0]) for i in ids}
    trades = {i: CP._trades(by[i]) for i in ids}
    could_not = {i: missed(by[i], pnl[i]) for i in ids}
    for p in v["pairs"]:
        a, b = p["a"], p["b"]
        days, count = _span([by[a], by[b]], calendar)
        if days is not None and drop:
            days = [d for d in days if d not in drop]
        if count is not None and drop:
            count = len(days) if days is not None else count - len([d for d in drop if d in could_not[a][0] | could_not[b][0] or _tested(by[a])["start"] <= d <= _tested(by[a])["end"]])
        p["every"] = every_day(by[a], by[b], pnl[a], pnl[b], days, count, CP.pair_lag(trades[a], trades[b]))
        if p["every"] and CP._strategy_key(by[a]) == CP._strategy_key(by[b]) and _bare(trades[a]) == _bare(trades[b]):  # one rule at two costs: the gap is a price, not a draw
            p["every"].update({"same_trades": True, "p_value": None, "interval_95": None})
    told = [p["every"] for p in v["pairs"] if p["every"] and p["every"]["p_value"] is not None]
    for e, adjusted in zip(told, CP.holm([e["p_value"] for e in told])):
        e["p_adjusted"] = adjusted
    for p in v["pairs"]:
        if p["every"]:
            p["every"]["words"] = _pair_words(p["every"], called[p["a"]], called[p["b"]])
            p["every"]["day_words"] = _day_words(p["every"], called[p["a"]], called[p["b"]])
    shared = set.intersection(*(set(pnl[i]) for i in ids))
    for it in v["items"]:
        r = by[it["id"]]
        skipped = [s for s in (r.get("entries") or {}).get("skipped") or [] if isinstance(s, dict)]
        f = v["scopes"]["full"]["items"][it["id"]]
        it.update({"unpaid": W.unpaid(r.get("entries")), "letter": called[it["id"]], "name": named[it["id"]], "title": W.title(r.get("plan") or {}), "symbol": r.get("symbol") or (r.get("plan") or {}).get("symbol"), "tested": _tested(r), "net": f["net"] if f["trades"] else None, "costs": f.get("costs") if f["trades"] else None,
                   "trades": f["trades"], "could_not": {"count": sum(int(s.get("count") or 0) for s in skipped), "reasons": [{"words": _reason(s.get("reason") or ""), "count": s.get("count")} for s in skipped[:4]]},
                   "what_if": whatif.rows(r, costs)})
        for scope, days in (("full", None), ("common", shared)):  # the same trades with fewer of them, and at other costs, for the days that are looked at
            v["scopes"][scope]["items"][it["id"]]["what_if"] = it["what_if"] if days is None else whatif.rows(r, costs, days)
    union = sorted(set().union(*[set(pnl[i]) | could_not[i][0] for i in ids]))
    mark = lambda i, d: "t" if d in pnl[i] else "x" if d in could_not[i][0] else "n" if could_not[i][1] else "u"  # noqa: E731
    v["days"] = {"dates": union, "pnl": {i: [None if d not in pnl[i] else round(pnl[i][d], 2) for d in union] for i in ids}, "state": {i: "".join(mark(i, d) for d in union) for i in ids}}
    all_days, count = _span(recs, calendar)
    v["tested"] = {"start": max((_tested(r)["start"] or "" for r in recs), default="") or None, "end": min((_tested(r)["end"] or "9999" for r in recs), default="") or None, "sessions": count,
                   "same": len({tuple(_tested(r).values()) for r in recs}) == 1}
    v["without"] = sorted(drop)
    v["conclusion"] = conclusion([{**it, "sessions": len(pnl[it["id"]])} for it in v["items"]], v["pairs"], v["scopes"]["common"], count)
    v["notes"] = _notes(v, len(told))
    return v


def _notes(v: dict, told: int) -> list[str]:
    out = ["On a day a rule chose not to trade it made $0. Days on which one of the two wanted to trade and could not are left out."
           if any(p["every"] for p in v["pairs"]) else "It is not recorded on which days each of these could not trade, so they are compared only on the days both traded."]
    if told:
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

