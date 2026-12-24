"""The historical pass rate: an account started on every historical start day of a trade path, each followed to its end.

Every day on which a trade was entered is a start. From it the account is followed (both readings, see strata.account.simulate) to
one of: passed (with the days it took, those with a trade and those on the calendar), failed (the rule and the day), or unresolved: the data ended first. An
unresolved start is censored: it is reported apart and counted neither as a pass nor as a failure. Leaving it out is not
neutral either (the starts near the end of the data can only resolve if they resolve quickly), which is why its count is
always given, its start days are named, and the rate if every one of them had failed or passed is given beside it.

THE DENOMINATOR, defined once (`pass_rate`): every start of the path, less only the starts still running when the data ended,
which are named and counted. No other start is ever left out. The headline is the stricter (conservative) reading's rate and
its bounds are the two readings' rates, so it lies inside its own bounds by construction. (Bounds of the two readings, not always of the
truth: `not_decided_by` counts the starts that can have ended outside both.) A rate over the "decided" starts
alone (both readings agreeing, and nothing unrecorded that could change it) is NOT given: the starts where the readings differ in anything (the day of the failure, a
daily-limit stop) are mostly failures under both, and leaving them out once put that rate above both readings (users r1,
21.62% against 20.28% to 20.42%). `decided` carries counts only.

The starts are NOT independent: two starts a day apart share almost all their trades. A binomial interval would treat 700
starts as 700 independent trials and be far too narrow. The interval given is a moving-block bootstrap over the start days:
blocks of consecutive starts are drawn with replacement, so starts that share trades are kept together. The block length
defaults to the longer of two spans over which outcomes are dependent: the 90th percentile of the trading days a resolved
start took, and twice the lag at which the pass/fail series of the starts stops being autocorrelated (at least 5). With so
long a block there are few independent blocks in a history, and a percentile interval from few blocks is too narrow, so the
bootstrap standard error is widened by Student's t on (blocks - 1) degrees of freedom. The interval is made on the scale of the
odds, ln(p / (1 - p)), so it never reaches a rate that the counted starts rule out: estimate plus or minus t standard errors, cut
at 0 and 100, once printed 0.0% to 44.9% for a history in which 130 starts had passed (V14 A8).
Measured on synthetic dependent histories with a known truth, at rates of 18%, 32% and 49% and 250 to 1,500 starts: it covered
the truth 87% to 95% of the time for a nominal 95%, and the interval cut at 0 and 100 77% to 92%, less often in every one of those
settings. With few blocks it can still be too narrow: `effective_blocks` says how many the starts that finished make up (a start still
running when the data ended tells nothing about the rate, so it is no part of that number).
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

import numpy as np

from strata.account.rules import parse_rules, reading
from strata.account.simulate import WHY, Path, _R, compile_path, ending, judge

# plain words first (users r1 #14: the page read as written for a statistician); the method's names follow for whoever checks it
INDEPENDENCE_NOTE = ("Starts on neighbouring days share most of their trades, so they are not independent tries: counting them as separate tries would make the "
                     "interval far too narrow (a binomial interval does that; this is not a binomial interval). Strata instead redraws whole stretches of consecutive start days many times and widens the interval for how few "
                     "such stretches the history holds (a moving-block bootstrap, widened by Student's t on the number of blocks). A history holds only "
                     "`effective_blocks` independent pieces: with fewer than about 10 the interval may still be too narrow (on made-up histories of 250 to 1,500 "
                     "starts with a known answer it held the true rate 87% to 95% of the time, against the 95% it claims).")


def _row(o: dict) -> tuple:
    return (o["status"], o["rule"], o["day"], o["trading_days"], o["daily_limit_stops"], o["failing_day_result"], o["calendar_days"], o.get("ended_by_its_own_payout", False))


def _starts(path: Path, R: _R) -> list[dict]:
    """One row per start day: whether it is settled, why not (codes of simulate.WHY), whether the two readings end it differently, and
    each reading's own outcome."""
    rows = []
    for n, (opened, _, _) in enumerate(path.starts):
        con, opt, why = judge(path, n, R)
        rows.append({"start": opened.isoformat(), "decided": not why, "why": [c for c, _ in why], "differs": con is not None and ending(con) != ending(opt),
                     "con": None if con is None else _row(con), "opt": _row(opt)})
    return rows


def share(k: int, n: int) -> str:
    """k of n in percent, for every sentence here and calculated once, from the counts: one decimal, halves up, as the page writes it (`share` in
    app/account/words.ts). It never reads 0.0% when some did or 100.0% when not all did."""
    tenths = (2000 * k + n) // (2 * n)
    return "under 0.1%" if k and not tenths else "over 99.9%" if k < n and tenths == 1000 else f"{tenths // 10}.{tenths % 10}%"


def _rate(outcomes: list) -> dict:
    """Passes among the resolved starts of one reading; the censored are counted apart."""
    p = sum(o[0] == "passed" for o in outcomes)
    f = sum(o[0] == "failed" for o in outcomes)
    u = sum(o[0] == "unresolved" for o in outcomes)
    n = p + f + u
    # what the censored starts could change: the rate if every one of them had failed, and if every one had passed
    return {"passed": p, "failed": f, "unresolved_censored": u, "pass_rate_percent": round(100.0 * p / (p + f), 2) if p + f else None,
            "pass_rate_range_over_censored_percent": [round(100.0 * p / n, 2), round(100.0 * (p + u) / n, 2)] if n else None}


def _decided_counts(rows: list[dict]) -> dict:
    """Counts only (no rate: see the module's note on the denominator): the starts the record settles, and of the others, how many still
    have the same ending (passed, failed or still running) under both readings."""
    dec = [r["opt"] for r in rows if r["decided"]]
    other = [r for r in rows if not r["decided"]]
    return {"passed": sum(o[0] == "passed" for o in dec), "failed": sum(o[0] == "failed" for o in dec),
            "unresolved_censored": sum(o[0] == "unresolved" for o in dec), "not_decided": len(other),
            "not_decided_with_the_same_ending_under_both": sum(r["con"] is not None and r["con"][0] == r["opt"][0] for r in other),
            "is": ("counts only: the starts that both readings end the same way on the same day and where nothing that could change this is missing from the "
                   "record (`not_decided` says what is, for the others). No rate is given over them alone, because leaving out the not-decided starts would drop "
                   "starts that end the same way under both readings and can put such a rate outside the two readings' rates. The rate is `pass_rate`'s.")}


def undecided_words(by: dict[str, int], what: str = "start", payout: bool = False) -> str:
    """Why accounts are not settled, one sentence per reason, from the counts of each reason. Only the order of a trade's extremes and the price of
    a forced close leave the truth between the two readings; trades open together or held past a day can end worse than both, or better. With `payout`
    rules the price of a forced close does not bound it either: a slightly better one can set off a payout that later ends the account."""
    def some(code: str) -> str:
        return f"{by[code]} {what}{'' if by[code] == 1 else 's'}"
    said = []
    for code, on in (("order", "which came first inside a trade, its best or its worst moment, and that order is not recorded"),
                     ("forced_close", "the price at which the daily loss limit closed a trade, and that price is not recorded")):
        if by.get(code):
            said.append(f"{some(code)} {'ends' if by[code] == 1 else 'end'} differently depending on {on}.")
    if said and not by.get("together") and not by.get("held"):
        said.append("The truth usually lies between the stricter and the kinder reading; with payouts it can lie outside both." if payout and by.get("forced_close") else
                    "The truth lies between the stricter and the kinder reading.")
    if by.get("together"):
        said.append(f"{some('together')} had trades open at the same time. Their open results were never added together, so neither reading tests them combined: "
                    "the true result can lie outside both, worse or better.")
    if by.get("held"):
        said.append(f"{some('held')} held a trade past the end of a day. Where it stood at that moment is not recorded, so neither reading tests it fully: "
                    "the true result can lie outside both, worse or better.")
    if by.get("no_path"):
        said.append(f"{some('no_path')} took a trade with no record of its ups and downs while it was open. Only the kinder reading can be given: it counts such a "
                    "trade as if it never went beyond its own result.")
    return " ".join(said)


def _headline(rows: list[dict], con_ok: bool, con: dict | None, opt: dict) -> dict:
    """The one pass rate to lead with, with its denominator spelled out: every start less those still running when the data ended
    (named here). The stricter reading's rate when it can be given; its bounds are the two readings' rates, so it lies inside them."""
    key = "con" if con_ok else "opt"
    main = con if con_ok else opt
    running = [r["start"] for r in rows if r[key][0] == "unresolved"]
    p, f, u = main["passed"], main["failed"], main["unresolved_censored"]
    rates = [x["pass_rate_percent"] for x in (con, opt) if x is not None and x["pass_rate_percent"] is not None] if con_ok else []
    return {"reading": "conservative" if con_ok else "optimistic", "starts": len(rows), "passed": p, "failed": f, "still_running": u,
            "still_running_starts": running[:60], "still_running_starts_all_listed": len(running) <= 60,
            "denominator": p + f, "pass_rate_percent": main["pass_rate_percent"],
            "denominator_is": (f"every start ({len(rows)}) less the {u} still running when the data ended (named in `still_running_starts`); "
                               "no other start is left out" if u else f"every start ({len(rows)}): none was still running when the data ended"),
            "bounds_percent": [min(rates), max(rates)] if len(rates) == 2 else None,
            "bounds_are": ("the stricter and the kinder reading's rates, each over the starts that finished under that reading; the headline is the stricter one, "
                           "so it is one of the two" if con_ok else "not given: the stricter reading cannot be computed (trades without a path), so this is the kinder reading alone"),
            "if_still_running_all_failed_or_all_passed_percent": main["pass_rate_range_over_censored_percent"]}


def _spread(xs: list[float]) -> dict | None:
    """The smallest, middle and largest of a list of numbers (None when empty)."""
    if not xs:
        return None
    xs = sorted(xs)
    return {"min": round(xs[0], 4), "median": round(float(np.median(xs)), 4), "max": round(xs[-1], 4)}


def _dependence_span(outcome: np.ndarray) -> int:
    """Twice the smallest lag at which the autocorrelation of the pass (1) / fail (0) series falls inside +/-2/sqrt(n)."""
    x = outcome - outcome.mean()
    d, n = float(x @ x), len(x)
    if d == 0 or n < 4:
        return 1
    for k in range(1, n // 2):
        if float(x[:-k] @ x[k:]) / d < 2.0 / math.sqrt(n):
            return 2 * k
    return n // 2


def _limits(rate: float, half: float) -> tuple[float, float]:
    """The interval of a rate strictly between 0 and 100 whose error is `half` points either way: that error put on the scale of the odds,
    where the limits come near 0 and 100 but never reach them."""
    p = rate / 100.0
    odds, h = math.log(p / (1 - p)), half / 100.0 / (p * (1 - p))
    return tuple(100.0 / (1.0 + math.exp(min(700.0, -x))) for x in (odds - h, odds + h))


def _block_interval(passed: np.ndarray, resolved: np.ndarray, block: int, n_boot: int, seed: int) -> dict | None:
    """95% interval of passes / resolved over the start days, in percent: the moving-block bootstrap standard error, widened
    by Student's t on (blocks - 1) degrees of freedom because a history holds few independent blocks, on the scale of the odds."""
    n = len(passed)
    if n == 0 or resolved.sum() == 0:
        return None
    block = max(1, min(block, n))
    rng = np.random.default_rng(seed)
    k = math.ceil(n / block)
    starts = rng.integers(0, n - block + 1, size=(n_boot, k))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n_boot, -1)[:, :n]
    p, r = passed[idx].sum(axis=1), resolved[idx].sum(axis=1)
    rates = np.where(r > 0, p / np.maximum(r, 1), np.nan) * 100.0
    rates = rates[~np.isnan(rates)]
    from scipy.stats import t as student
    est = 100.0 * passed.sum() / resolved.sum()
    pieces = max(1.0, float(resolved.sum()) / block)
    if passed.sum() == 0 or passed.sum() == resolved.sum():
        # every resolved start ended the same way: every resample does too, so the bootstrap spread is 0 and says nothing. The
        # history holds only about resolved / block independent pieces; if the true rate were p, all of them would pass with
        # probability p^pieces, so the one-sided 95% bound is the p at which that is 0.05 (for 6 pieces 0.05^(1/6) = 60.7%)
        bound = 100.0 * 0.05 ** (1.0 / pieces)
        low, high = (bound, 100.0) if passed.sum() else (0.0, 100.0 - bound)
        return {"low_percent": round(low, 2), "high_percent": round(high, 2), "block_days": block, "effective_blocks": round(pieces, 1),
                "resamples": 0, "seed": seed,
                "method": (f"every resolved start {'passed' if passed.sum() else 'failed'}, so the bootstrap has no spread: a one-sided 95% bound from the "
                           f"{round(pieces, 1):g} independent blocks of resolved starts (the rate at which all of them would end this way with probability 0.05)")}
    blocks = max(2.0, n / block)
    low, high = _limits(float(est), float(student.ppf(0.975, blocks - 1)) * float(rates.std()) * math.sqrt(blocks / (blocks - 1)))
    # rounded, but never onto the 0 or the 100 that the counted starts rule out
    return {"low_percent": max(0.01, round(low, 2)), "high_percent": min(99.99, round(high, 2)), "block_days": block,
            "effective_blocks": round(pieces, 1), "resamples": int(n_boot), "seed": seed,
            "method": "estimate +/- Student t(blocks - 1) x moving-block bootstrap standard error, on the scale of the odds"}


NO_INTERVAL_WITHOUT_TARGET = ("No interval is given: the rules have no profit target, so no start can pass and there is no pass rate to put an "
                              "interval on. The counts above are of what happened: failed, or still running when the data ended.")
_RATE_KEYS = ("pass_rate_percent", "pass_rate_range_over_censored_percent")


def _times(n: int) -> str:
    return f"{n} time{'' if n == 1 else 's'}"


def _started(n: int) -> str:
    return f"started on {'the one day' if n == 1 else f'each of the {n} days'} a trade was entered"


def _money(x: float) -> str:
    return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%b %Y}"


KINDER_ONLY = "the kinder (optimistic) reading alone (the stricter one cannot be given: some trades have no record of their ups and downs)"


def _survival(rows: list[dict], con_ok: bool, con: dict | None, opt: dict) -> dict:
    """users r2 A4: the headline of an account with no profit target. It can never pass, so the answer is how many starts failed and how
    many survived to the end of the data; no pass rate, no interval on one, no best case 'if every one had passed'. Surviving to the end of
    the data is not a pass: the late starts had only a few days in which to fail, which the sentence says."""
    key = "con" if con_ok else "opt"
    main = con if con_ok else opt
    f, u = main["failed"], main["unresolved_censored"]
    running = [r["start"] for r in rows if r[key][0] == "unresolved"]
    ended = sorted({r[key][2] for r in rows if r[key][0] == "failed"})
    by_rule: dict[str, int] = {}
    for r in rows:
        if r[key][0] == "failed":
            by_rule[r[key][1]] = by_rule.get(r[key][1], 0) + 1
    rule_words = {"drawdown": "by the drawdown limit", "no_money": "with no money left", "daily_loss_limit": "by the daily loss limit",
                  "position_limit": "by the position limit", "max_trading_days": "by the maximum trading days", "max_calendar_days": "by the maximum calendar days"}
    which = "Under the stricter (conservative) reading" if con_ok else "Under " + KINDER_ONLY
    words = f"{which}, the account, {_started(len(rows))}, survived to the end of the data {_times(u)} and failed {_times(f)}"
    if f:
        words += " (" + "; ".join(f"{v} {rule_words.get(k, 'by ' + k.replace('_', ' '))}" for k, v in sorted(by_rule.items(), key=lambda kv: -kv[1]))
        words += (f"; {'all ' + str(f) if f > 1 else 'it'} failed on {_day(ended[0])})" if len(ended) == 1 else ")")
    words += (". The rules have no profit target, so no start can pass and no pass rate is given. Surviving to the end of the data is not "
              "passing: the late starts had only a few days left in which to fail.")
    if con_ok and opt["failed"] != f:
        words += f" The kinder reading of what happened inside the trades counts {opt['failed']} failures."
    return {"answer_kind": "survival", "reading": "conservative" if con_ok else "optimistic", "starts": len(rows), "failed": f,
            "survived_to_end_of_data": u, "still_running": u, "still_running_starts": running[:60], "still_running_starts_all_listed": len(running) <= 60,
            "failed_by_rule": by_rule, "all_failed_on": ended[0] if len(ended) == 1 and f > 1 else None,
            "kinder_reading_failed": opt["failed"] if con_ok else None, "words": words}


def _drop_rates(block: dict | None) -> None:
    """With no profit target a pass rate is always 0 and says nothing: it is not given at all (users r2 A4)."""
    if isinstance(block, dict):
        for k in _RATE_KEYS:
            block.pop(k, None)


def _failing_day_words(fday_by_start: list[tuple[str, str, float]]) -> dict:
    """users r2 A6: the failing day's result start by start, said plainly. The page gave the median of 12 failures (-$239.51) and the
    assistant the day-one start's own figure (-$222.76) for 'the same moment': both are right, for different starts (each start reaches its
    own highest equity, so its threshold, and the distance left to it on the last day, differ). So the values are listed with their starts
    when there are few, and one sentence says when every failure fell on the same day."""
    groups: dict[float, list[str]] = {}
    for start, _day_, v in fday_by_start:
        groups.setdefault(v, []).append(start)
    values = [{"result": v, "starts": len(s), "start_days": s[:10]} for v, s in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    days = sorted({d for _s, d, _v in fday_by_start})
    n = len(fday_by_start)
    lead = (f"All {n} failures fell on {_day(days[0])}" if n > 1 and len(days) == 1 else f"The failure fell on {_day(days[0])}" if n == 1 else "")
    if len(values) <= 4:
        parts = []
        for g in values:
            who = ("every one of them" if g["starts"] == n and n > 1 else "the start of " + _day(g["start_days"][0]) if g["starts"] == 1
                   else f"{g['starts']} of them")
            parts.append(f"{_money(g['result'])} for {who}")
        said = "that day's trading came to " + ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
        words = (lead + ": " + said if lead else said[0].upper() + said[1:]) + "."
    else:
        xs = sorted(v for _s, _d, v in fday_by_start)
        words = (lead + ". " if lead else "") + (f"That day's trading came to {_money(float(np.median(xs)))} in the middle case, from {_money(xs[0])} at the worst to {_money(xs[-1])} at the best.")
    if len(values) > 1:
        words += (" Each start is a different account: it reaches its own highest equity, so its drawdown threshold, and the distance left to it "
                  "on the failing day, differ from start to start. A single start followed day by day, as in the assistant's answer about one account, gives "
                  "that start's own figure.")
    return {"values": values[:20], "all_on_one_day": days[0] if n > 1 and len(days) == 1 else None, "words": words.strip()}


def _summary(rows: list[dict], block: int | None, n_boot: int, seed: int, survival: bool = False) -> dict:
    con_ok = all(r["con"] is not None for r in rows)
    out: dict[str, Any] = {"starts": len(rows), "decided_starts": sum(r["decided"] for r in rows)}
    out["decided"] = _decided_counts(rows)
    out["not_decided_by"] = {c: n for c in WHY if (n := sum(c in r["why"] for r in rows))}  # a start can have more than one reason
    out["ends_differently"] = sum(r["differs"] for r in rows)
    out["conservative"] = _rate([r["con"] for r in rows]) if con_ok else None
    out["optimistic"] = _rate([r["opt"] for r in rows])
    out["pass_rate"] = (_survival(rows, con_ok, out["conservative"], out["optimistic"]) if survival
                        else _headline(rows, con_ok, out["conservative"], out["optimistic"]))
    main = [r["con"] for r in rows] if con_ok else [r["opt"] for r in rows]
    out["figures_below_are_of"] = "the conservative reading" if con_ok else "the optimistic reading (the conservative one cannot be given: trades without a path)"
    days = sorted(o[3] for o in main if o[0] == "passed")
    if days:
        q = np.quantile(days, [0.1, 0.25, 0.5, 0.75, 0.9])
        out["trading_days_to_pass"] = {"median": float(q[2]), "p10": float(q[0]), "p25": float(q[1]), "p75": float(q[3]), "p90": float(q[4]),
                                       "min": days[0], "max": days[-1], "counts": {str(d): days.count(d) for d in sorted(set(days))}}
    # how long the failed attempts lasted, alongside the time to pass (users r1 #24: "how long until it blows up")
    fdays = sorted(o[3] for o in main if o[0] == "failed")
    if fdays:
        q = np.quantile(fdays, [0.25, 0.5, 0.75])
        out["trading_days_to_fail"] = {"median": float(q[1]), "p25": float(q[0]), "p75": float(q[2]), "min": fdays[0], "max": fdays[-1],
                                       "counts": {str(d): fdays.count(d) for d in sorted(set(fdays))}}
    # the same on the calendar: 19 days with a trade are 127 days for a strategy that trades on Fridays (V14 A3)
    for name, status in (("calendar_days_to_pass", "passed"), ("calendar_days_to_fail", "failed")):
        cal = sorted(o[6] for o in main if o[0] == status)
        if cal:
            q = np.quantile(cal, [0.25, 0.5, 0.75])
            out[name] = {"median": float(q[1]), "p25": float(q[0]), "p75": float(q[2]), "min": cal[0], "max": cal[-1]}
    # users r1 #12: "one big day or a slow bleed?": the trading result of the day each failed attempt ended (drawdown and daily limit only)
    fday = sorted(o[5] for o in main if o[0] == "failed" and o[5] is not None)
    if fday:
        q = np.quantile(fday, [0.25, 0.5, 0.75])
        out["failing_day_result"] = {"median": round(float(q[1]), 2), "p25": round(float(q[0]), 2), "p75": round(float(q[2]), 2), "worst": fday[0], "best": fday[-1],
                                     "failures": len(fday), "is": "the trading result in dollars of the day each failed attempt ended (the drawdown or the daily loss "
                                     "limit), after costs. The simulator closes an account the drawdown rule ends at its threshold, so that day's loss is at most the distance "
                                     "left to the threshold: a day near the whole allowance is one big day, a small one ends a slow bleed",
                                     **_failing_day_words([(r["start"], o[2], o[5]) for r, o in zip(rows, main) if o[0] == "failed" and o[5] is not None])}
    fails: dict[str, int] = {}
    for o in main:
        if o[0] == "failed":
            fails[o[1]] = fails.get(o[1], 0) + 1
    out["failed_by_rule"] = fails
    if own := sum(o[7] for o in main):  # counted above as ended by the drawdown limit, which alone does not say that no loss did it
        out["ended_by_their_own_payout"] = own
    out["failures"] = [{"start": r["start"], "rule": o[1], "day": o[2]} for r, o in zip(rows, main) if o[0] == "failed"][:400]
    out["starts_where_daily_limit_stopped_trading"] = sum(o[4] > 0 for o in main)
    out["daily_limit_stops_total"] = int(sum(o[4] for o in main))
    resolved_days = [o[3] for o in main if o[0] != "unresolved"]
    if block is not None:
        blk = block
    elif resolved_days:  # the longer of the two spans over which the outcomes of neighbouring starts depend on each other
        span = _dependence_span(np.array([o[0] == "passed" for o in main if o[0] != "unresolved"], dtype=float))
        blk = max(5, int(np.quantile(resolved_days, 0.9)), span)
    else:
        blk = 5
    blk = max(1, min(blk, len(main) // 2))
    passed = np.array([o[0] == "passed" for o in main], dtype=float)
    resolved = np.array([o[0] != "unresolved" for o in main], dtype=float)
    if survival:  # no start can pass: no rate, and no interval on one (users r2 A4: "0.0% to 85.3%" for an account that never passes)
        _drop_rates(out["conservative"])
        _drop_rates(out["optimistic"])
        out["interval_95"], out["interval_is"] = None, NO_INTERVAL_WITHOUT_TARGET
        return out
    iv = out["interval_95"] = _block_interval(passed, resolved, blk, n_boot, seed)
    # users r2 A4: the number itself, never a placeholder a page has to fill (it printed "about — independent pieces" when there was none)
    out["interval_is"] = INDEPENDENCE_NOTE.replace("only `effective_blocks` independent pieces",
                                                   f"only about {iv['effective_blocks']:g} independent pieces" if iv else "only a few independent pieces")
    return out


def weekdays_in(first: date, last: date) -> int:
    """How many weekdays there are from one day to another, both included: how long a history is, whatever the number of days it traded on."""
    return int(np.busday_count(first, last + timedelta(days=1)))


def pass_rate(rules: Any, trades: Any, size: float = 1.0, commissions: list[float] | None = None, sizes: list[float] | None = None,
              control: Any = None, block_days: int | None = None, n_boot: int = 2000, seed: int = 7, per_start: bool = False,
              data_end: Any = None, control_data_end: Any = None, compare_with: Any = None) -> dict:
    """The historical pass rate of `rules` over the trade path `trades`, with its block-bootstrap interval, the days to pass,
    the failures by rule, how often the daily loss limit stopped trading, and optionally: the same at other commissions per
    contract (`commissions`, each REPLACING the rules' commission), at other sizes (`sizes`, multiplying every trade), and on a
    random-entry control path (`control`, a second trade path under the same rules). `data_end` (and `control_data_end`): the last day
    the data behind the trades cover, which can be after the last trade (a calendar limit runs out all the same). `per_start` adds `starts_by_day`: every start's
    outcome, from the same computation as the counts (the page's strip and table read it; the assistant's tool leaves it out). `compare_with`, another setting
    ({"rules", "size"}, either left out when it stays the same), adds `comparison`: the starts whose result it changes (strata.account.compare)."""
    r = parse_rules(rules)
    R = _R(r)
    path = trades if isinstance(trades, Path) else compile_path(trades, size, r.fees.commission_per_contract, data_end)
    if not path.days:
        return {"status": "no_trades", "reading": reading(r), "note": "There are no trades, so nothing was simulated."}
    rows = _starts(path, R)
    survival = r.profit_target is None  # users r2 A4: no target, no pass: the answer is survival, and the page follows `answer_kind`
    out = {"reading": reading(r), "answer_kind": "survival" if survival else "pass_rate", "what_this_is": "Historical: an account started on every day a trade was entered and followed over the trades that really came after it. "
           "Not a Monte Carlo simulation and not a forecast.",
           "path": {"first_day": path.starts[0][0].isoformat(), "last_day": path.days[-1][0].isoformat(), "trading_days": len(path.days),
                    "weekdays_in_span": weekdays_in(path.starts[0][0], path.days[-1][0]), "trades": path.trades,
                    "level_of_detail": path.level(), "trades_by_level": {k: v for k, v in path.levels.items() if v}, "trades_open_together": path.overlapping,
                    # trades entered on an earlier trading day than their trade_date, or held over 24 hours (review M4): the page says so
                    "trades_spanning_days": path.spanning_days,
                    # users r1 #17: what one trade holds, so the size multiple can be chosen knowing it (the backtest's own contracts, before `size`)
                    "contracts_per_trade_before_size": _spread([t.contracts / (1.0 if isinstance(trades, Path) else size) for d in path.days for t in d[2]])},
           "days_are": "trading_days count only days on which the account took a trade, and so do the minimum and the maximum trading days of the rules; calendar_days count every day.",
           "size": size, **_summary(rows, block_days, n_boot, seed, survival)}
    # every start's outcome, from the SAME rows the counts above come from (the page's strip and table by year read these, and a
    # second computation of them once disagreed with the headline: users r1 #1)
    con_ok = all(x["con"] is not None for x in rows)
    if per_start:
        out["starts_by_day"] = [{"start": x["start"], "decided": x["decided"], "why": x["why"], "ends_differently": x["differs"],
                                 "status": (x["con"] if con_ok else x["opt"])[0],
                                 "rule": (x["con"] if con_ok else x["opt"])[1], "day": (x["con"] if con_ok else x["opt"])[2], "trading_days": (x["con"] if con_ok else x["opt"])[3],
                                 "calendar_days": (x["con"] if con_ok else x["opt"])[6],
                                 "optimistic_status": x["opt"][0]} for x in rows]
    # the figures the account page leads with, in one sentence, so the assistant quotes the same numbers the page shows (users r1 #9:
    # the answer led with the rate over decided starts only, 144 passed / 522 failed = 21.62%, above both readings' 20.28% and 20.42%)
    if r.drawdown is not None:
        # users r2 A6: a $9,663 trailing intraday limit failed here on a backtest whose page gave its largest fall as $9,662.68, and neither page
        # said its basis. The backtest page measures closed trades at the end of each day; this one follows equity with open results included
        out["drawdown_basis"] = (("This page's drawdown follows equity with open profit and loss included (" + ("at mid prices, for a stored options backtest"
                                  if path.level() == "mae_mfe" else "the trades' own marks") + "), so its highest equity, and a trailing threshold with it, can "
                                  "run higher than the backtest page's largest fall from a peak, which is measured on closed trades at the end of each day. "
                                  "The same dollar figure can survive there and fail here.") if r.drawdown.kind == "trailing_intraday" else
                                 ("This page's static drawdown is a fixed level below the starting balance, touched by equity with open profit and loss included; "
                                  "the backtest page's largest fall from a peak is another measure (from the highest closing balance, on closed trades at the end of each day).")
                                 if r.drawdown.kind == "static" else
                                 ("This page's end-of-day drawdown follows the closing balance at the end of each trading day, the basis of the backtest page's "
                                  "largest fall from a peak; it also ends an account whose open loss touches the threshold during the day."))
    h = out["pass_rate"]
    if survival:
        _survival_words(out, h)
    else:
        _pass_rate_words(out, h)
    if out["not_decided_by"]:
        out["not_decided"] = undecided_words(out["not_decided_by"], payout=r.payout is not None)
        outside = {c: n for c, n in out["not_decided_by"].items() if c in ("together", "held")}  # the truth can lie outside both readings: said with the figures
        if outside:
            out["answer"] += " " + undecided_words(outside)
    sens = {}
    if commissions:
        rows_c = []
        for c in commissions:
            rr = r.model_copy(update={"fees": r.fees.model_copy(update={"commission_per_contract": float(c)})})
            p = compile_path(trades, size, float(c), data_end) if not isinstance(trades, Path) else None
            if p is None:
                break
            s = _summary(_starts(p, _R(rr)), block_days, max(200, n_boot // 4), seed, survival)
            rows_c.append({"commission_per_contract": c, "conservative": s["conservative"], "optimistic": s["optimistic"], "interval_95": s["interval_95"]})
        sens["commission"] = rows_c
    if sizes:
        rows_s = []
        for k in sizes:
            p = compile_path(trades, size * float(k), r.fees.commission_per_contract, data_end) if not isinstance(trades, Path) else None
            if p is None:
                break
            s = _summary(_starts(p, R), block_days, max(200, n_boot // 4), seed, survival)
            rows_s.append({"size_multiple": k, "conservative": s["conservative"], "optimistic": s["optimistic"], "interval_95": s["interval_95"],
                           "median_trading_days_to_pass": (s.get("trading_days_to_pass") or {}).get("median")})
        sens["size"] = rows_s
        sens["size_assumes"] = "every trade's result, costs and unrealised values scale with its contracts and the fills do not change; fractional multiples are not whole contracts"
    if sens:
        out["sensitivity"] = sens
    if control is not None:
        cp = control if isinstance(control, Path) else compile_path(control, size, r.fees.commission_per_contract, control_data_end)
        if cp.days:
            cs = _summary(_starts(cp, R), block_days, n_boot, seed, survival)
            out["control"] = {"path": {"first_day": cp.starts[0][0].isoformat(), "last_day": cp.days[-1][0].isoformat(), "trades": cp.trades},
                              **{k: cs[k] for k in ("starts", "pass_rate", "decided", "conservative", "optimistic", "interval_95", "failed_by_rule")},
                              "trading_days_to_pass": cs.get("trading_days_to_pass")}
            a = (out["conservative"] or out["optimistic"]).get("pass_rate_percent")
            b = (cs["conservative"] or cs["optimistic"]).get("pass_rate_percent")
            out["control"]["difference_percent_points"] = None if a is None or b is None else round(a - b, 2)
            out["control"]["note"] = ("The two rates come from different paths, each with its own block-bootstrap interval; overlapping intervals mean the "
                                      "difference is within what these data can tell apart." if not survival else
                                      "The rules have no profit target: the two paths are compared by their failures and their starts still running, not by a rate.")
    if compare_with is not None:
        from strata.account.compare import compare  # it follows its second setting with this module's own starts
        out["comparison"] = compare(r, trades, size, path, rows, compare_with, data_end)
    return out


def _survival_words(out: dict, h: dict) -> None:
    """The sentences of an account with no profit target (users r2 A4): survival counts, no rate."""
    out["answer"] = h["words"] + " These are the figures the account page leads with."
    u = h["still_running"]
    out["censoring"] = (f"{u} starts were still running when the data ended: they survived to the end of the data, which is not a pass (the rules have no "
                        "profit target). They are mostly the late starts, which had only a few days in which to fail.")


def _pass_rate_words(out: dict, h: dict) -> None:
    """The sentences of an account with a profit target: the pass rate the page leads with."""
    which = "the stricter (conservative) reading" if h["reading"] == "conservative" else KINDER_ONLY
    rate_of = lambda x: share(x["passed"], x["passed"] + x["failed"])
    named = ""
    if h["still_running"]:
        days = ", ".join(h["still_running_starts"]) + ("" if h["still_running_starts_all_listed"] else ", ...")
        named = f" (started {days})" if h["still_running"] <= 10 else f" (the starts from {h['still_running_starts'][0]} on)" if h["still_running_starts_all_listed"] else ""
    rate = ("no start ended within the data" if not h["denominator"]
            else f"{h['passed']} of the {h['denominator']} starts that ended within the data passed, {rate_of(h)}")
    bounds = ""
    if h["bounds_percent"]:
        two = [rate_of(x) for x in sorted((out["conservative"], out["optimistic"]), key=lambda x: x["pass_rate_percent"])]
        bounds = "; the kinder reading gives the same rate" if two[0] == two[1] else f"; the two readings put the rate between {two[0]} and {two[1]}"
    n = h["starts"]
    cens = (f". Counting the {h['still_running']} still running as all failed or all passed: {share(h['passed'], n)} to {share(h['passed'] + h['still_running'], n)}"
            if h["still_running"] else "")
    out["answer"] = (f"Under {which}, the account, {_started(h['starts'])}, passed {_times(h['passed'])}, failed {_times(h['failed'])} "
                     f"and was still running when the data ended {_times(h['still_running'])}{named}: {rate}{bounds}{cens}. These are the figures the account page "
                     "leads with; `decided` counts only the starts with nothing in doubt and gives no rate of its own.")
    out["censoring"] = (f"{(out['conservative'] or out['optimistic'])['unresolved_censored']} starts were still running when the data ended (censored): they are reported apart and not "
                        "counted as passes or failures. They are mostly the late starts, so the rate is of starts that resolved within the data; "
                        "`pass_rate_range_over_censored_percent` gives the rate if every censored start had failed and if every one had passed.")
