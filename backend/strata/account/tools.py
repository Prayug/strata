"""The account tools the application exposes, plain JSON in and out, and the adapter from a stored backtest to a trade path.

Each tool takes a Toolkit (strata.plan.toolkit) for reading stored results, and either `trades` (a trade path, see
docs/ACCOUNT.md) or `result_id` (a stored Strata options backtest). A caller's mistake is raised as the toolkit's ToolError,
which `Toolkit.call` turns into the returned failure.

WHAT A STORED BACKTEST TRADE GIVES. Its entry and exit time, its net result after commissions and slippage (`pnl`), its
costs, its contracts (summed over the legs) and `mfe`/`mae`: the best and worst unrealised result of the whole position at
the engine's mark times, valued at mid prices after the entry commission. There are no per-bar marks. So the level of detail
is mae/mfe: the intraday rules are bounded (a conservative and an optimistic reading) rather than decided, and the mid-price
valuation is kinder than what closing the position would have fetched, so the conservative reading is not a worst case for
the bid/ask actually paid. A result stored before the engine held those values to what options that expire together can be
worth together (V14, round 3) can carry a worst or a best that no position of its strikes can have: such a value is taken here
at the most the position can lose or make, and the answer says of how many trades. The trade counts toward the New York session date of its exit, when its result is realised; the
New York session date of its entry is passed as `entry_trade_date`, so a position held overnight is known to span days (the
simulator then reports an account under a daily loss limit or an end-of-day trailing drawdown that took one as not decided).
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from strata.account.montecarlo import METHODS, monte_carlo
from strata.account.passrate import KINDER_ONLY, pass_rate, share, weekdays_in
from strata.account.rules import RulesError
from strata.account.simulate import PathError, simulate
from strata.engine.margin import stood_between

NY = ZoneInfo("America/New_York")
DETAIL_OF_STORED = ("Stored backtest trades carry mae/mfe only (the best and worst unrealised result of the whole position at the engine's mark times, at mid "
                    "prices after the entry commission), no per-bar marks: rules that look at unrealised equity are given as a conservative and an optimistic "
                    "bound. Each trade counts toward the New York session date of its exit; one held overnight spans two days, and under a daily loss "
                    "limit or an end-of-day trailing drawdown an account that took one is not decided (where its unrealised loss stood at the close is not recorded).")


DETAIL_OF_FUTURES = ("Stored futures backtest trades carry per-bar marks (the worst, best and last unrealised result of each bar, after costs), taken "
                     "from the conservative reading of bars where the stop and the target were both inside one bar. Of the bar in which a stop or a target closed the trade "
                     "it is not known what came before the exit: where that decides, the account is not decided. Each trade counts toward its futures trade date.")


def _err(kind: str, message: str, problems: list | None = None):
    from strata.plan.toolkit import ToolError
    return ToolError(kind, message, problems)


def _utc(v: Any) -> str:
    d = datetime.fromisoformat(str(v))
    return (d if d.tzinfo else d.replace(tzinfo=NY)).astimezone(timezone.utc).isoformat()


def _fee_of(rec: dict) -> float:
    """What the stored backtest paid a contract to enter, in commission."""
    fee = ((rec.get("plan") or {}).get("costs") or {}).get("commission_per_contract") if isinstance(rec.get("plan"), dict) else None
    return float(fee) if isinstance(fee, (int, float)) else 0.0


def _possible(t: dict, fee: float) -> tuple[Any, Any, bool]:
    """(best, worst while open, whether one of them had to be held to what the position can make or lose)."""
    mfe, mae, between = t.get("mfe"), t.get("mae"), stood_between(t, fee)
    if between is None or mfe is None or mae is None:
        return mfe, mae, False
    lo, hi = between
    return min(mfe, hi), max(mae, lo), mae < lo - 0.01 or mfe > hi + 0.01


def _held_words(stored: list[dict], fee: float) -> str:
    n = sum(_possible(t, fee)[2] for t in stored)
    return (f"In {f'{n:,} of its {len(stored):,} trades' if len(stored) > 1 else 'its only trade'} the stored worst or best while open is more than the position could lose or make, because each option "
            "was taken at its own last trade. Here it counts as the most that was possible.") if n else ""


def trades_from_stored(stored: list[dict], fee: float = 0.0) -> list[dict]:
    """The trade path of a stored backtest's trades (`_trades` of a plan result, or a run's trades.json); `fee` is the commission a contract paid to enter."""
    out = []
    for t in stored:
        if t.get("entry_time") is None or t.get("exit_time") is None or t.get("pnl") is None:
            continue
        exit_ny = datetime.fromisoformat(str(t["exit_time"]))
        exit_ny = (exit_ny if exit_ny.tzinfo else exit_ny.replace(tzinfo=NY)).astimezone(NY)
        entry_ny = datetime.fromisoformat(str(t["entry_time"]))
        entry_ny = (entry_ny if entry_ny.tzinfo else entry_ny.replace(tzinfo=NY)).astimezone(NY)
        contracts = sum(abs(float(l.get("contracts") or 0)) for l in t.get("legs") or [] if l.get("kind", "option") == "option") or float(t.get("units") or 1)
        mfe, mae, _ = _possible(t, fee)
        out.append({"entry_time": _utc(t["entry_time"]), "exit_time": _utc(t["exit_time"]), "trade_date": exit_ny.date().isoformat(),
                    "entry_trade_date": entry_ny.date().isoformat(),
                    "pnl": round(float(t["pnl"]), 4), "costs": round(float(t.get("commissions") or 0) + float(t.get("slippage") or 0), 4), "contracts": contracts,
                    "mfe": None if mfe is None else max(0.0, round(float(mfe), 4)), "mae": None if mae is None else min(0.0, round(float(mae), 4)),
                    "source_trade": t.get("id")})
    return out


def _data_end(rec: dict) -> dict:
    """The last day the stored backtest looked at, which can be long after its last trade: a calendar limit that ran out in between
    has run out. Nothing when the record does not say."""
    p = rec.get("period") if isinstance(rec.get("period"), dict) else {}
    tested = p.get("tested") if isinstance(p.get("tested"), dict) else {}
    try:
        return {"data_end": date.fromisoformat(str(tested.get("end") or p.get("last"))[:10]).isoformat()}
    except ValueError:
        return {}


OUT_OF_DATE = {"affected": "These figures may change: a correction made since applies to the backtest they are made from. Running it again and asking on the new result settles it.",
               "data": "The backtest these figures are made from may change: the stored prices have grown or changed since it was made."}


def _stale(tk, rec: dict) -> dict:
    """`stale` of the stored backtest, worked out now (plan/affected.py), with what to do about it; nothing when it is up to date."""
    st = tk._stale(rec) if rec and hasattr(tk, "_stale") else None
    return {} if not st else {"stale": st, "stale_next": ("The backtest these trades come from was calculated by an older engine or before data was added (`stale.reasons` says which "
                                                          "and what may differ). Say so with the figures; running it again stores a new result, and asking on that one answers on up-to-date trades.")}


def _say_stale(src: dict) -> str:
    """One sentence for the answer itself, when the backtest's own trades may change (none for an engine that is only older)."""
    said = OUT_OF_DATE.get((src.get("stale") or {}).get("level"))
    return f" {said}" if said else ""


def _path_of(tk, trades: Any, result_id: Any, what: str = "trades") -> tuple[list[dict], dict]:
    if (trades is None) == (result_id is None):
        raise _err("invalid_arguments", f"Give either `{what}` (a trade path) or `result_id` (a stored backtest), not both and not neither.")
    if trades is not None:
        if not isinstance(trades, list):
            raise _err("invalid_arguments", f"`{what}` is a list of trades, each an object with entry_time, exit_time, trade_date, pnl, costs and contracts.")
        return trades, {"source": "trades given"}
    stored, rec = tk._trades(str(result_id))
    if rec.get("status") == "withheld":
        raise _err("invalid_arguments", "This backtest is withheld as unconfirmed: its trades are not an answer, so no account is simulated on them. get_research says why.")
    if rec.get("asset_class") == "future":
        # V13 integration: a futures backtest's trades carry per-bar marks (the worst, best and last unrealised dollars of each
        # bar), so intraday rules can be decided bar by bar; the conservative fill convention is the one used (strata.futures.tools)
        from strata.futures import tools as FT
        # the engine records each trade's `entry_trade_date` (futures trade dates begin at 18:00 New York the evening before); it is
        # carried so that a position held across a trade date is known to span days (account_path gives the trades in stored order)
        full = FT.account_path(rec)
        for t, src in zip(full, rec.get("_trades") or []):
            if t.get("entry_trade_date") is None and src.get("entry_trade_date") is not None:
                t["entry_trade_date"] = src["entry_trade_date"]
            t["source_trade"] = src.get("id")  # the backtest's own number of the trade, as for every other backtest
        path = [t for t in full if t.get("entry_time") and t.get("exit_time") and t.get("pnl") is not None]
        days = sorted({date.fromisoformat(str(t.get("trade_date"))) for t in path})
        src = {"source": f"stored futures backtest {result_id}", "trades": len(path), **_data_end(rec), **_stale(tk, rec), "level_of_detail": DETAIL_OF_FUTURES,
               **({"backtest_reading": rec.get("reading")} if rec.get("reading") else {})}
        # the stored futures sample is about three months: every account figure on it rests on one short period. Short in time, that is: a
        # strategy that trades once a week has few trade dates in any history
        if not days or weekdays_in(days[0], days[-1]) < 250:
            src["sample"] = (f"A short sample: these trades fall on {len(days)} trade dates in less than a year. Every figure below rests on that one short period; "
                             "report it as a short sample.")
        return path, src
    path, held = trades_from_stored(stored, _fee_of(rec)), _held_words(stored, _fee_of(rec))
    return path, {"source": f"stored backtest {result_id}", "trades": len(path), **_data_end(rec), **_stale(tk, rec),
                  "level_of_detail": " ".join(x for x in (held, DETAIL_OF_STORED) if x), **({"worst_and_best_held": held} if held else {}),
                  **({"backtest_reading": rec.get("reading")} if rec.get("reading") else {})}


def _guard(fn, *a, **k) -> dict:
    """Run one account function; a caller's mistake (rules, trades, or an argument of the wrong type) becomes a ToolError."""
    try:
        return fn(*a, **k)
    except RulesError as e:
        raise _err("invalid_arguments", "The rules cannot be read: " + str(e), e.problems) from None
    except PathError as e:
        raise _err("invalid_arguments", "The trades cannot be read: " + str(e), e.problems) from None
    except (ValueError, TypeError) as e:
        raise _err("invalid_arguments", str(e)) from None


def _num(v: Any, name: str, kind=float):
    try:
        if isinstance(v, bool):
            raise TypeError
        return kind(v)
    except (TypeError, ValueError):
        raise _err("invalid_arguments", f"`{name}` is a number.") from None


def account_page(result_id: Any, rules: Any, size: float) -> str | None:
    """The address that reopens the Account rules page on exactly this question: the stored backtest, these rules and this size
    (V13 fix5: the assistant had no link to give, so the user could not see the page's table and strip for the answer they read).
    Only for a stored backtest: a trade path given inline has no address."""
    if result_id is None:
        return None
    text = rules if isinstance(rules, str) else json.dumps(rules, separators=(",", ":"), ensure_ascii=False)
    return f"/account?backtest={quote(str(result_id), safe='')}&rules={quote(text, safe='')}&size={_exact(size)}"


def _exact(size: float) -> str:
    """The size as it was computed, digit for digit and never in exponent form (V13 fix7, review2 R2-8): `:g` kept 6 significant
    digits (1.2345678 became 1.23457, so the page answered another question) and wrote 2.5e+06. The shortest decimal that reads
    back as the same float, written out in full."""
    from decimal import Decimal
    text = format(Decimal(repr(float(size))), "f")
    return text[:-2] if text.endswith(".0") else text


def account_simulate(tk, rules: Any, trades: Any = None, result_id: Any = None, start_day: Any = None, size: Any = 1.0) -> dict:
    path, src = _path_of(tk, trades, result_id)
    k = _num(size, "size")
    out = {"input": src, **_guard(simulate, rules, path, start_day=start_day, size=k, data_end=src.get("data_end"))}
    page = account_page(result_id, rules, k)
    return {**out, "page": page} if page else out


def account_pass_rate(tk, rules: Any, trades: Any = None, result_id: Any = None, size: Any = 1.0, commissions: Any = None, sizes: Any = None,
                      control_trades: Any = None, control_result_id: Any = None, block_days: Any = None, seed: Any = 7, compare_with: Any = None) -> dict:
    path, src = _path_of(tk, trades, result_id)
    control = None
    if control_trades is not None or control_result_id is not None:
        control, csrc = _path_of(tk, control_trades, control_result_id, "control_trades")
        src["control"] = csrc
    for name, v in (("commissions", commissions), ("sizes", sizes)):
        if v is not None and (not isinstance(v, list) or len(v) > 6 or not all(isinstance(x, (int, float)) and x >= 0 for x in v)):
            raise _err("invalid_arguments", f"`{name}` is a list of at most 6 numbers, zero or above.")
    if sizes and any(x <= 0 for x in sizes):
        raise _err("invalid_arguments", "`sizes` are multiples above zero.")
    k = _num(size, "size")
    out = _guard(pass_rate, rules, path, size=k, commissions=commissions, sizes=sizes, control=control, data_end=src.get("data_end"),
                 control_data_end=src.get("control", {}).get("data_end"),
                 block_days=None if block_days is None else _num(block_days, "block_days", int), seed=_num(seed, "seed", int), per_start=True, compare_with=compare_with)
    # pass_rate gives its own `headline` (every start less the named still-running ones) and the `answer` sentence; the tool puts
    # both first, with the rule for the model. The fallback below covers a pass_rate that gives no headline.
    # (pass_rate's name for it was `headline` and is now `pass_rate`; either is taken)
    given = next((name for name in ("pass_rate", "headline") if isinstance(out.get(name), dict)), None)
    head = out.pop(given) if given else _headline(out)
    _mark_subset(out)
    if head:
        # a short history (the futures sample: about three months) is said in the same breath as the rate, not further down (users r1 #4)
        say = ((out.get("answer") or head.get("say_first") or "") + _say_stale(src) + (" " + src["worst_and_best_held"] if src.get("worst_and_best_held") else "")
               + (" " + src["sample"] if src.get("sample") else ""))
        head = {"say_first": say, **{k: v for k, v in head.items() if k != "say_first"},
                "rule": SURVIVAL_RULE if head.get("answer_kind") == "survival" else SUBSET_RULE}
    if isinstance(out.get("control"), dict):
        _mark_subset(out["control"])
    second = out.pop("comparison", None)
    if second and len(second["switched"]) > LISTED_SWITCHES:
        second["switched_listed"] = f"the first {LISTED_SWITCHES} of {len(second['switched'])}: `counts` and `first_rules` are over all of them"
        second["switched"] = second["switched"][:LISTED_SWITCHES]
    page = account_page(result_id, rules, k)
    return {"input": src, **({"headline": head} if head else {}), **({"comparison": second} if second else {}), **_by_year(out), **({"page": page} if page else {})}


LISTED_SWITCHES = 100  # one row per changed start is too long for a model on a long history; the page lists them all


SUBSET_RULE = ("Lead with `say_first`: its rate is over every start less only the starts still running when the data ended, which it names. Never "
               "quote a rate computed on part of the starts (such as the starts with nothing in doubt, `decided_subset`) as the pass rate; if you "
               "mention one, say which starts it leaves out.")
SURVIVAL_RULE = ("Lead with `say_first`: the rules have no profit target, so no start can pass and no pass rate is given. Say how many starts "
                 "failed and how many survived to the end of the data; never call surviving to the end of the data a pass.")


def _headline(out: dict) -> dict | None:
    """The pass rate to lead with, over every start, with what it is divided by and the still-open starts named. It is the stricter
    reading's rate when there is one, which lies between the stricter and the kinder readings by construction. The verifier of users
    r1 found an answer that led with 21.62%, the rate over the starts both readings agree on only: that subset drops 49 starts that
    nearly all fail under both readings, so it lay ABOVE both bounds (20.28% to 20.42%). The subset rate is never the headline."""
    main = out.get("conservative") or out.get("optimistic")
    if not main or not out.get("starts"):
        return None
    p, f, u, n = main["passed"], main["failed"], main["unresolved_censored"], out["starts"]
    which = "stricter (conservative)" if out.get("conservative") else "optimistic (the stricter reading cannot be given: trades without a path)"
    of = lambda r: share(r["passed"], r["passed"] + r["failed"])
    both = [of(r) for r in sorted((r for r in (out.get("conservative"), out.get("optimistic")) if r and r["passed"] + r["failed"]), key=lambda r: r["passed"] / (r["passed"] + r["failed"]))]
    rate = None if p + f == 0 else round(100.0 * p / (p + f), 2)
    rates = [r["pass_rate_percent"] for r in (out.get("conservative"), out.get("optimistic")) if r and r.get("pass_rate_percent") is not None]
    bounds = [min(rates), max(rates)] if rates else None
    low, high = round(100.0 * p / n, 2), round(100.0 * (p + u) / n, 2)
    still = f"{u} start{'s' if u != 1 else ''} still running when the data ended ({', '.join(_open_starts(out))})" if u else ""
    say = (f"Under {'the stricter reading' if out.get('conservative') else KINDER_ONLY}, of the {n} starts (one on every day a trade was entered) {p} passed, {f} failed and {u} were still running when the "
           + ("data ended: " + (f"{of(main)} of the {p + f} starts that finished passed" if p + f else "no start finished"))
           + (f" ({share(p, n)} if every running start had failed, {share(p + u, n)} if every one had passed)" if u else "")
           + (f"; between the stricter and the kinder reading the rate lies from {both[0]} to {both[-1]}" if both and both[0] != both[-1] else "")
           + ".")
    return {"say_first": say, "reading": which, "starts": n, "passed": p, "failed": f, "still_running": u, "still_running_starts": _open_starts(out) if u else [],
            "denominator": p + f, "pass_rate_percent": rate,
            "denominator_is": (f"every start ({n}) less the {still}; no other start is left out" if u else f"every start ({n}): none was still running when the data ended"),
            "bounds_percent": bounds, "if_still_running_all_failed_or_all_passed_percent": [low, high] if u else None}


def _open_starts(out: dict) -> list[str]:
    """The start days still open at the end of the data, from the same rows as the counts (at most 5 named)."""
    days = [str(x["start"]) for x in out.get("starts_by_day") or [] if x.get("status") not in ("passed", "failed")]
    return days[:5] + ([f"and {len(days) - 5} more"] if len(days) > 5 else []) if days else ["the last starts of the data"]


def _mark_subset(out: dict) -> None:
    """pass_rate's `decided`: only the starts with nothing in doubt. It is renamed and labelled so that a model can
    not take it for the pass rate (users r1 #41, verifier: a rate over them lay above its own bounds)."""
    d = out.pop("decided", None)
    if not isinstance(d, dict):
        return
    d = dict(d)
    sub = d.pop("pass_rate_percent", None)
    left = out.get("starts", 0) - out.get("decided_starts", 0) if isinstance(out.get("starts"), int) and isinstance(out.get("decided_starts"), int) else None
    out["decided_subset"] = {"what_this_is": ("NOT the pass rate: only the starts that the stricter and the kinder reading end the same way, with nothing in doubt"
                                              + (f"; it leaves out {left} starts, which can be mostly failures" if left else "")
                                              + ", so its rate can lie outside the bounds. Use `headline`."),
                             **d, **({"subset_pass_rate_percent": sub} if sub is not None else {})}
    # pass_rate's own sentences name its keys; in the tool's answer they are `decided_subset` and `headline`
    for holder, key in ((out, "answer"), (out["decided_subset"], "is")):
        if isinstance(holder.get(key), str):
            holder[key] = holder[key].replace("`decided`", "`decided_subset`").replace("`pass_rate`", "`headline`")


def _by_year(out: dict) -> dict:
    """The outcomes of the starts year by year and the span of the passing starts, from the same rows as the counts (pass_rate's
    `starts_by_day`, which is then left out: one row per trading day is too long for a model). An answer gave "passed in 2.27%" as a
    rate when every pass came from a few weeks of one year (V13 fix4, users r1 #52); the page's table shows it, the tool now does too."""
    starts = out.pop("starts_by_day", None)
    if not starts:
        return out
    years: dict[str, dict] = {}
    for x in starts:
        y = years.setdefault(str(x["start"])[:4], {"passed": 0, "failed": 0, "censored": 0})
        y[{"passed": "passed", "failed": "failed"}.get(x["status"], "censored")] += 1
    out["by_start_year"] = years
    passes = sorted(str(x["start"]) for x in starts if x["status"] == "passed")
    if passes:
        out["passing_starts"] = {"count": len(passes), "first": passes[0], "last": passes[-1],
                                 "note": "Say when the passes came from: a rate whose passes all come from one short stretch says what happened then, not how often."}
    return out


def account_monte_carlo(tk, rules: Any, trades: Any = None, result_id: Any = None, method: Any = "block_days", n_sims: Any = 2000, horizon_days: Any = 250,
                        block_days: Any = 5, size: Any = 1.0, trades_per_day: Any = None, win_rate: Any = None, avg_win: Any = None, avg_loss: Any = None,
                        payoff_sd: Any = 0.0, seed: Any = 7, allow_iid_with_dependence: Any = False) -> dict:
    if method not in METHODS:
        raise _err("invalid_arguments", f"`method` is one of {', '.join(METHODS)}.")
    src: dict = {"source": "parametric (no trades)"}
    path = None
    if method != "parametric":
        path, src = _path_of(tk, trades, result_id)
    opt = lambda v, n, k=float: None if v is None else _num(v, n, k)
    out = _guard(monte_carlo, rules, path, method=method, n_sims=_num(n_sims, "n_sims", int), horizon_days=_num(horizon_days, "horizon_days", int),
                 block_days=_num(block_days, "block_days", int), size=_num(size, "size"), trades_per_day=opt(trades_per_day, "trades_per_day", int),
                 win_rate=opt(win_rate, "win_rate"), avg_win=opt(avg_win, "avg_win"), avg_loss=opt(avg_loss, "avg_loss"),
                 payoff_sd=_num(payoff_sd, "payoff_sd"), seed=_num(seed, "seed", int), allow_iid_with_dependence=bool(allow_iid_with_dependence))
    if out.get("answer"):
        out["answer"] += _say_stale(src)
    return {"input": src, **out}


_RULES = {"type": "object", "description": "The account's rules, the user's own numbers (plan_guide topic \"account\" lists every field). No firm's rules are built in."}
_TRADES = {"type": "array", "items": {"type": "object"}, "description": "A trade path: entry_time, exit_time (ISO UTC), trade_date, pnl (net dollars), costs, contracts; "
                                                                        "optional entry_trade_date (the trading day of the entry), mfe/mae or marks [{time, low, high, close}]."}
_RESULT = {"type": "string", "description": "A stored backtest's `result_id` (options or futures), instead of `trades`."}
ACCOUNT_TOOLS: list[dict] = [
    {"name": "account_simulate",
     "description": "Follow one account with rules (balance, profit target, static / end-of-day trailing / intraday trailing drawdown, daily loss limit, position limit, consistency, "
                    "trading days, fees, payouts) over a trade path, in the order things happen. Where the order of the best and worst unrealised values is unknown it gives a "
                    "conservative and an optimistic reading; the outcome is decided only when both agree and nothing that could change it is unrecorded (`why_not_decided`). "
                    "Returns the outcome, the rule and day it ended, a day-by-day record and the events.",
     "parameters": {"type": "object", "properties": {"rules": _RULES, "trades": _TRADES, "result_id": _RESULT, "start_day": {"type": "string", "description": "YYYY-MM-DD; the first day a trade was entered on or after it."},
                                                     "size": {"type": "number", "description": "Multiplies every trade (default 1)."}}, "required": ["rules"]}},
    {"name": "account_pass_rate",
     "description": "The historical pass rate: an account started on every day a trade was entered and followed over the later trades: passed, failed (rule, day) or "
                    "censored when the data ended (reported apart). Block-bootstrap interval over start days (overlapping starts share trades). Also days to pass, "
                    "failures by rule, daily-limit stops, and optionally the rate at other commissions or sizes and on a random-entry control, and with `compare_with` which starts "
                    "change their result under another rule set or size (`comparison`: lead with its `answer`).",
     "parameters": {"type": "object", "properties": {"rules": _RULES, "trades": _TRADES, "result_id": _RESULT, "size": {"type": "number"},
                                                     "commissions": {"type": "array", "items": {"type": "number"}, "description": "Round-turn commissions per contract to compare."},
                                                     "sizes": {"type": "array", "items": {"type": "number"}, "description": "Size multiples to compare."},
                                                     "control_trades": _TRADES, "control_result_id": _RESULT, "block_days": {"type": "integer"}, "seed": {"type": "integer"},
                                                     "compare_with": {"type": "object", "description": "{rules, size}: the second setting; leave out what stays the same."}}, "required": ["rules"]}},
    {"name": "account_monte_carlo",
     "description": "Simulated accounts under the rules: block_days (whole historical days in blocks, the default), iid_trades (single trades drawn independently; run only "
                    "after the dependence of the history is measured, and refused when it is material), or parametric (win rate and payoffs). Each output states its assumptions. "
                    "Lead with `answer`: its rate is of the simulated accounts that finished, as in the historical pass rate, and it names the ones still open. Also the shares with "
                    "their Monte Carlo errors, risk of ruin and the trading days to the target. Not a forecast.",
     "parameters": {"type": "object", "properties": {"rules": _RULES, "trades": _TRADES, "result_id": _RESULT, "method": {"type": "string", "enum": list(METHODS)},
                                                     "n_sims": {"type": "integer"}, "horizon_days": {"type": "integer"}, "block_days": {"type": "integer"}, "size": {"type": "number"},
                                                     "trades_per_day": {"type": "integer"}, "win_rate": {"type": "number"}, "avg_win": {"type": "number"},
                                                     "avg_loss": {"type": "number", "description": "Dollars lost on a losing trade, as a positive number."},
                                                     "payoff_sd": {"type": "number"}, "seed": {"type": "integer"},
                                                     "allow_iid_with_dependence": {"type": "boolean", "description": "Run iid_trades even when the history is measurably dependent; "
                                                                                   "the output still says it is not appropriate."}}, "required": ["rules"]}},
]
