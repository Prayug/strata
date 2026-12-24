"""Two settings of one account on the same historical starts: which starts changed their result, and the first rule that made the difference.

Both settings (a rule set and a size) are followed by the same simulation (strata.account.simulate) over the same trades, so they have the
same starts. A start is compared when it has a result both ways. With a profit target an account still running when the data ended has
none: it is left out, and counted. Without a target it survived to the end of the data, and that is its result. Both settings are read the
same way: under the stricter reading when both have one on every start, else under the kinder.

THE FIRST RULE. The rules act on an account while it is followed: the daily loss limit stops a day, the position limit refuses a trade, the minimum
days or the consistency rule hold back the profit target, a payout takes money out, the profit target is reached (also when it does not count yet), and
one of them ends the account.
The first rule to make a difference is the first of these acts that only one of the two accounts had, by day and then by its moment in the day. It can
come before the rule that ended the account: a drawdown may be reached only because the daily limit had closed a trade that recovered, and an account
may have passed long before the other one failed. It is what the record shows came first, not a proof that the result would have been the same without it.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from strata.account.passrate import _starts, share
from strata.account.rules import Rules, RulesError, parse_rules, reading
from strata.account.simulate import Path, _R, _run, compile_path

RULE = {"drawdown": "the drawdown limit", "no_money": "the money running out", "daily_loss_limit": "the daily loss limit", "position_limit": "the position limit",
        "max_trading_days": "the maximum trading days", "max_calendar_days": "the maximum calendar days", "min_trading_days": "the minimum trading days",
        "consistency": "the consistency rule", "profit_target": "the profit target", "payout": "a payout"}


def _second(rules: Rules, size: float, other: Any) -> tuple[Rules, float]:
    """The second setting: what `other` does not name stays as in the first."""
    if not isinstance(other, dict) or not other or set(other) - {"rules", "size"}:
        raise ValueError("`compare_with` is an object with another `rules`, another `size`, or both")
    k = other.get("size", size)
    if isinstance(k, bool) or not isinstance(k, (int, float)):
        raise ValueError("`compare_with.size` is a number")
    if other.get("rules") is None:
        return rules, float(k)
    try:
        return parse_rules(other["rules"]), float(k)
    except RulesError as e:
        raise RulesError([{**p, "path": f"compare_with.{p['path']}"} for p in e.problems]) from None


def _result(o: tuple, survival: bool) -> dict:
    """What one start came to: passed or failed, by which rule and on which day; still running at the end of the data, or, with no target, survived."""
    if o[0] == "unresolved":
        return {"result": "survived" if survival else "still_running", "rule": None, "day": None}
    return {"result": o[0], "rule": o[1], "day": o[2]}


def _ends(o: dict) -> tuple:
    return o["status"], o["rule"], o["day"]


def _acts(path: Path, n: int, R: _R, worst: bool, end: tuple) -> dict[tuple, tuple]:
    """Everything the rules did to the account opened on start `n`: (day, rule, what it did), and when in that day it did so first."""
    acts: list = []
    # the same reading; or the other one, where the trades have no record of their ups and downs and `judge` gives one run as both; or the third order it looks at
    for kw in ({"worst": worst}, {"worst": not worst}, {"worst": False, "whole": True}):
        acts = []
        if _ends(_run(path, n, R, acts=acts, **kw)) == end:
            break
    first: dict = {}
    for day, when, rule, did in acts:
        first[(day, rule, did)] = min(when, first.get((day, rule, did), when))
    return first


def _first_rule(now: dict, acts: dict[tuple, tuple], acts2: dict[tuple, tuple]) -> dict:
    """The first act that only one of the two accounts had. Of two at the same moment, what happened to the account that failed is named."""
    sides = [("after", acts2, acts), ("before", acts, acts2)]
    if now["result"] != "failed":
        sides.reverse()
    day, when, _, side, rule, did = min((a[0], when, n, side, a[1], a[2]) for n, (side, own, others) in enumerate(sides) for a, when in own.items() if a not in others)
    own = acts if side == "before" else acts2
    if did == "was_reached" and any(own.get((day, x, "held_back_the_target"), ())[:2] == when for x in ("min_trading_days", "consistency")):
        did = "was_reached_but_did_not_count"
    return {"rule": rule, "did": did, "day": day.isoformat(), "in": side}


def compare(rules: Rules, trades: Any, size: float, path: Path, rows: list[dict], other: Any, data_end: Any = None) -> dict:
    """`rows` are the first setting's starts (passrate._starts) over `path`; `other` is the second setting, {"rules", "size"}."""
    rules2, size2 = _second(rules, size, other)
    if not isinstance(trades, Path):
        path2 = compile_path(trades, size2, rules2.fees.commission_per_contract, data_end)
    elif (size2, rules2.fees.commission_per_contract) == (size, rules.fees.commission_per_contract):
        path2 = path
    else:
        raise ValueError("another size or commission needs the trades themselves, not a path already read")
    R, R2 = _R(rules), _R(rules2)
    rows2 = _starts(path2, R2)
    strict = all(x["con"] is not None for x in rows + rows2)
    key = "con" if strict else "opt"
    survival, survival2 = rules.profit_target is None, rules2.profit_target is None
    pairs = [(_result(a[key], survival), _result(b[key], survival2)) for a, b in zip(rows, rows2, strict=True)]
    switched = []
    for n, (was, now) in enumerate(pairs):
        if was["result"] == now["result"] or "still_running" in (was["result"], now["result"]):
            continue
        acts = _acts(path, n, R, strict and R.path_rules, rows[n][key][:3])
        acts2 = _acts(path2, n, R2, strict and R2.path_rules, rows2[n][key][:3])
        switched.append({"start": rows[n]["start"], "before": was, "after": now, "first_rule": _first_rule(now, acts, acts2),
                         "certain": rows[n]["decided"] and rows2[n]["decided"]})
    kinds = Counter((was["result"], now["result"]) for was, now in pairs)
    left = sum(n for kind, n in kinds.items() if "still_running" in kind)
    out = {"with": {"size": size2, "reading": reading(rules2)}, "reading": "conservative" if strict else "optimistic", "starts": len(pairs), "compared": len(pairs) - left, "left_out": left,
           "counts": {f"{a}_to_{b}": n for (a, b), n in kinds.items()}, "first_rules": dict(Counter(x["first_rule"]["rule"] for x in switched).most_common()),
           "not_certain": sum(not x["certain"] for x in switched)}
    out["answer"] = " ".join([_both_ways([b["result"] for _, b in pairs], [a["result"] for a, _ in pairs], survival2, survival), *_changes(out, kinds)])
    out["first_rule_is"] = ("`first_rule` is the first thing a rule did to only one of the two accounts (`in`: before or after the change), on the way or at the end, a payout and reaching the profit target included; the rule that ended an "
                            "account is in `before` and `after`. It is what came first, not a proof that the result would have been the same without it.")
    out["switched"] = switched
    return out


def _both_ways(now: list[str], was: list[str], survival2: bool, survival: bool) -> str:
    """The figures with the change and without it, each a share of its own starts, as the answer about one setting gives them."""
    def words(results: list[str], fails_only: bool, short: bool) -> str:
        c = Counter(results)
        done = c["passed"] + c["failed"]
        if fails_only and len(results) == 1:
            return f"the one start {'failed' if c['failed'] else 'did not fail'}"
        if fails_only:
            return str(c["failed"]) if short else f"{c['failed']} of the {len(results)} starts failed"
        if done == 1:
            return f"the one start that finished {'passed' if c['passed'] else 'failed'}"
        return "no start finished" if not done else f"{c['passed']} of the {done}{'' if short else ' starts that finished passed'}, {share(c['passed'], done)}"
    new = words(now, survival2, False)
    return f"With the change, {new}; without it, {words(was, survival, survival == survival2 and not new.startswith('no start'))}."


def _changes(c: dict, kinds: Counter) -> list[str]:
    """How many starts changed and which way, the first rule in each, what is left out and what is not certain."""
    went = [(n, f"from {a} to {b}") for (a, b), n in kinds.most_common() if a != b and "still_running" not in (a, b)]
    n, of, said = sum(k for k, _ in went), f"Of the {c['compared']} starts" + (" with a result both ways" if c["left_out"] else ""), []
    if not c["compared"]:
        said.append("No start has a result both ways.")
    elif c["compared"] == 1:
        said.append(f"The one start{' with a result both ways' if c['left_out'] else ''} {f'changed {went[0][1]}' if n else 'did not change its result'}.")
        said += [f"The first rule to make a difference was {RULE[next(iter(c['first_rules']))]}."] if n else []
    elif not n:
        said.append(f"{of}, none changed its result.")
    else:
        said.append(f"{of}, {n} changed" + (f": {', '.join(f'{k} {way}' for k, way in went[:-1])} and {went[-1][0]} {went[-1][1]}." if len(went) > 1 else f", {'all ' if n > 1 else ''}{went[0][1]}."))
        first = [f"{RULE[r]} in {k}" for r, k in c["first_rules"].items()]
        said.append("The first rule to make a difference was " + (f"{', '.join(first[:-1])} and {first[-1]}." if len(first) > 1 else f"{RULE[next(iter(c['first_rules']))]}{f' in all {n}' if n > 1 else ''}."))
    if c["left_out"]:
        said.append(f"{'The other' if c['compared'] else 'All'} {c['left_out']} {'was' if c['left_out'] == 1 else 'were'} still running when the data ended, with the change or without it, so there is nothing to compare.")
    if c["not_certain"]:
        said.append(f"{c['not_certain']} of the changes {'is' if c['not_certain'] == 1 else 'are'} not certain: what happened inside the trades is only partly known.")
    return said
