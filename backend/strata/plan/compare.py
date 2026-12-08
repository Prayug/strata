"""Several stored backtests set side by side, and one backtest recalculated at other costs without running it again.

Pure functions over stored records (the plain dicts of `<id>.json`): nothing here opens the market store, the database or a
file. Every figure comes from the records' own trades.

  recostable(record)   whether costs can be recalculated from the recorded prices: only when other costs cannot change which
                       trades happen or how they are managed
  recost(record, commission_per_contract, slippage_percent, slippage_dollars)   each trade again at those costs, filled the way
                       the engine fills (strata.engine.engine.fill_price with `slippage_percent_first`)
  per_session(...)     net profit by entry date
  paired(a, b)         a paired t-test and an exact sign test over the sessions two strategies share
  view(records, costs) the comparison page (CONTRACT C CompareView): every session each traded, and the sessions all traded
  plan_line(record)    what a strategy does, in a few plain words built from its plan's positions (their own labels) or legs
  common_limit(...)    which strategy limits the sessions all of them traded, and how many the others share without it
"""
from __future__ import annotations

import json
import math
import re
import statistics
from itertools import combinations

from strata.plan import stats
from strata.plan.insight import SETTLED, confirmed, day_words, drawdown_dollars, histogram, money, pct, times_in_100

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


def costs_setting(record: dict) -> dict:
    c = (record.get("plan") or {}).get("costs") or {}
    return {"commission_per_contract": _num(c.get("commission_per_contract")), "slippage_percent": _num(c.get("slippage_percent")),
            "slippage_dollars": _num(c.get("slippage_dollars"))}


# ----------------------------------------------------------------------------- can costs be recalculated
def recostable(record: dict) -> tuple[bool, str]:
    """(True, why) only when other costs cannot change which trades happen or how they are managed; else (False, the reason)."""
    if not confirmed(record):
        return False, "The result is withheld, so its trades are not used."
    if record.get("kind") != "backtest":
        return False, "Only a backtest has trades whose costs can be recalculated."
    plan = record.get("plan") or {}
    size = (plan.get("size") or {}).get("type", "contracts")
    if size != "contracts":
        return False, "The size of each trade is worked out from a budget, so other costs would change how many contracts each trade takes."
    ex = plan.get("exits") or {}
    if any(ex.get(k) is not None for k in ("profit_target", "stop_loss")):
        return False, "The plan closes positions at a profit target or a stop, and other fill prices would change when those are reached."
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
    cap = _num((((record.get("_raw") or {}).get("config") or {}).get("capital") or {}).get("initial_capital"))
    if cap is None:
        cap = _num((plan.get("account") or {}).get("capital"))
    used, booked, j = 0.0, 0.0, 0
    closed = sorted(trades, key=lambda t: (_num(t.get("exit_ts")) or 0))
    for t in sorted(trades, key=lambda t: (_num(t.get("entry_ts")) or 0)):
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
        risk = _num(t.get("max_risk"))
        if risk is None:
            risk = abs(_num(t.get("entry_cash")) or 0) or None
        if risk is None or cap is None:
            return False, "The buying power the trades used is not recorded, so it cannot be shown that costs would not change them."
        start = _num(t.get("entry_ts")) or 0
        while j < len(closed) and (_num(closed[j].get("exit_ts")) or 0) <= start:  # the account before this entry: capital + closed trades
            booked += float(closed[j].get("pnl") or 0)
            j += 1
        account = cap + booked
        if account <= 0:
            return False, "The account ran out of money, so other costs would change which trades happen."
        used = max(used, 100 * risk / account)
    if used >= BUYING_POWER_SHARE:
        return False, (f"A trade used {pct(used)} of the account; above {BUYING_POWER_SHARE:.0f}% other costs could change which trades the account "
                       "can afford.")
    return True, (f"Every trade is a fixed number of contracts priced from recorded trades, closed by time or at expiration, and no trade used more "
                  f"than {pct(used)} of the account, so the costs can be recalculated from the recorded prices without a new run.")


# ----------------------------------------------------------------------------- recalculating
def fill(price: float, side: int, slippage_percent: float, slippage_dollars: float) -> float:
    """The engine's fill with the percentage first: a buy (side +1) pays print * (1 + pct/100) + dollars, a sell receives
    max(0, print * (1 - pct/100) - dollars)."""
    return max(0.0, price * (1 + side * slippage_percent / 100.0) + side * slippage_dollars)


def trade_row(t: dict) -> dict:
    """A stored trade in the shape `recost` returns."""
    pnl, comm, slip = float(t.get("pnl") or 0), float(t.get("commissions") or 0), float(t.get("slippage") or 0)
    return {"n": t.get("id"), "date": t.get("entry_date"), "position": t.get("strategy"), "pnl": pnl, "before_costs": pnl + comm + slip,
            "commissions": comm, "slippage": slip}


def recost_trade(t: dict, commission_per_contract: float, slippage_percent: float, slippage_dollars: float) -> dict:
    """One trade again at other costs, booked the way the engine books it: cash out at the entry fills, cash in at the exit
    fills (a settled leg at its settlement value, with no slippage and no commission), commission per contract on every buy
    and sell; net = entry cash + exit cash - commissions."""
    entry_cash = exit_cash = comm = slip = before = 0.0
    for l in t.get("legs") or []:
        sign = 1 if l.get("side") == "buy" else -1
        q = abs(float(l.get("contracts") or 0))
        mult = float(l.get("multiplier") or 100)
        p_in = float(l["entry_print"])
        f_in = fill(p_in, sign, slippage_percent, slippage_dollars)
        entry_cash -= sign * q * mult * f_in
        slip += abs(f_in - p_in) * q * mult
        comm += q * commission_per_contract
        if (l.get("exit_reason") or "") in SETTLED:
            p_out = f_out = float(l.get("exit_price") or 0)
        else:
            p_out = float(l["exit_print"])
            f_out = fill(p_out, -sign, slippage_percent, slippage_dollars)
            slip += abs(f_out - p_out) * q * mult
            comm += q * commission_per_contract
        exit_cash += sign * q * mult * f_out
        before += sign * q * mult * (p_out - p_in)
    return {"n": t.get("id"), "date": t.get("entry_date"), "position": t.get("strategy"), "pnl": entry_cash + exit_cash - comm,
            "before_costs": before, "commissions": comm, "slippage": slip}


def recost(record: dict, commission_per_contract: float, slippage_percent: float, slippage_dollars: float) -> list[dict]:
    """Every trade of a backtest recalculated at other costs from its recorded prices. Raises ValueError when the record is
    not recostable (see `recostable`)."""
    ok, why = recostable(record)
    if not ok:
        raise ValueError(why)
    return [recost_trade(t, float(commission_per_contract), float(slippage_percent), float(slippage_dollars)) for t in _trades(record)]


def rows_of(record: dict, costs: dict | None = None) -> tuple[list[dict], bool]:
    """The trades of a record as rows, recalculated at `costs` when given and possible: (rows, recosted)."""
    if costs:
        ok, _ = recostable(record)
        if ok:
            c = {**costs_setting(record), **{k: v for k, v in costs.items() if v is not None}}
            return recost(record, c["commission_per_contract"] or 0, c["slippage_percent"] or 0, c["slippage_dollars"] or 0), True
    return [trade_row(t) for t in _trades(record)], False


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


def paired(a: dict[str, float], b: dict[str, float], a_id: str = "a", b_id: str = "b", a_label: str | None = None, b_label: str | None = None) -> dict:
    """Pair (CONTRACT C): `a` and `b` are {date: net profit} (see `per_session`); only the sessions both traded are used."""
    common = sorted(set(a) & set(b))
    diffs = [a[d] - b[d] for d in common]
    rounded = [round(x, 2) for x in diffs]
    a_better = sum(1 for x in rounded if x > 0)
    b_better = sum(1 for x in rounded if x < 0)
    ties = len(rounded) - a_better - b_better
    mi = stats.mean_interval(diffs)
    na, nb = a_label or a_id, b_label or b_id
    n = len(common)
    if not n:
        verdict = f"{na} and {nb} have no session in common, so they cannot be compared session by session."
    elif not a_better and not b_better:
        verdict = (f"Over the {n:,} session{'s' if n != 1 else ''} both traded, {na} and {nb} made exactly the same on every one, "
                   "so there is no difference to test.")
    elif mi is None:
        verdict = f"{na} and {nb} share only {n} session{'s' if n != 1 else ''}, too few to compare."
    else:
        m = mi["mean"]
        lead = (f"Over the {n:,} sessions both traded, {na} made {money(abs(m))} a session {'more' if m >= 0 else 'less'} than {nb} "
                "on average."
                if round(m, 2) else f"Over the {n:,} sessions both traded, {na} and {nb} made the same on average.")
        if mi["low"] <= 0 <= mi["high"]:
            verdict = (f"{lead} That could well be chance: the difference is within what chance alone gives (its 95% range, "
                       f"{money(mi['low'])} to {money(mi['high'])} a session, includes zero).")
        else:
            verdict = (f"{lead} That is unlikely to be chance alone: with no real difference, one this large would come up "
                       f"{times_in_100(mi['p_value'])} (its 95% range, {money(mi['low'])} to {money(mi['high'])} a session, "
                       "does not include zero).")
        if n < 30:
            verdict += " Fewer than 30 sessions are too few to say much."
    top = sorted(common, key=lambda d: (-abs(a[d] - b[d]), d))[:10]
    return {"a": a_id, "b": b_id, "n": n, "mean_difference": mi["mean"] if mi else (diffs[0] if n == 1 else None),
            "interval_95": [mi["low"], mi["high"]] if mi else None, "t": mi["t"] if mi else None, "p_value": mi["p_value"] if mi else None,
            "a_better": a_better, "b_better": b_better, "ties": ties, "sign_p_value": sign_test(a_better, b_better), "verdict": verdict,
            "top_sessions": [{"date": d, "a": a[d], "b": b[d], "difference": a[d] - b[d]} for d in top]}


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
    months: dict = {}
    for d, v in sess.items():
        months[d[:7]] = months.get(d[:7], 0.0) + v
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
def _strategy_key(record: dict) -> str:
    plan = {k: v for k, v in (record.get("plan") or {}).items() if k not in ("costs", "assumptions")}
    return json.dumps(plan, sort_keys=True)


def _cost_words(c: dict) -> str:
    return (f"${(c.get('commission_per_contract') or 0):.2f} a contract and {(c.get('slippage_percent') or 0):g}% slippage"
            + (f" plus ${c['slippage_dollars']:.2f} a share" if c.get("slippage_dollars") else ""))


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
    net, shared = {}, {}
    keep = {str(d) for d in common} if common is not None else None
    for r in ok:
        dollars = costs_setting(r)["slippage_dollars"] or 0.0
        ts = _trades(r)
        inside = [keep is not None and str(t.get("entry_date")) in keep for t in ts]
        cells_all, cells_common = [], []
        for c in GRID_COMMISSION:
            row_all, row_common = [], []
            for s in GRID_SLIPPAGE:
                pnl = [recost_trade(t, c, s, dollars)["pnl"] for t in ts]
                row_all.append(sum(pnl))
                row_common.append(sum(x for x, k in zip(pnl, inside) if k))
            cells_all.append(row_all)
            cells_common.append(row_common)
        net[r["result_id"]] = cells_all
        shared[r["result_id"]] = cells_common
    extra = any(costs_setting(r)["slippage_dollars"] for r in ok)
    out = {"slippage_percent": list(GRID_SLIPPAGE), "commission": list(GRID_COMMISSION), "net": net,
            "how": ("Recalculated from the recorded prices of each trade at each commission and slippage, without running the tests again"
                    + (", keeping each test's own slippage in dollars a share." if extra else "."))}
    if keep is not None:
        out["common"] = shared
    return out


def view(records: list[dict], costs: dict | None = None) -> dict:
    """CompareView (CONTRACT C) of 2 to 12 confirmed backtests. `costs` = {commission_per_contract, slippage_percent,
    slippage_dollars} (any may be left out: the test's own value is kept) recalculates every test that allows it."""
    recs = [r for r in records if isinstance(r, dict)]
    if not 2 <= len(recs) <= 12:
        raise ValueError("A comparison takes 2 to 12 backtests.")
    bad = [r.get("result_id") for r in recs if r.get("kind") != "backtest" or not confirmed(r)]
    if bad:
        raise ValueError(f"Only confirmed backtests can be compared; not: {', '.join(str(b) for b in bad)}.")
    ids = [r["result_id"] for r in recs]
    if len(set(ids)) != len(ids):
        raise ValueError("A result is named twice.")
    # a result of one `run_backtests` call shares the call's question with the others; its own label is what tells it apart
    labels = {r["result_id"]: str((((r.get("origin") or {}).get("batch") or {}).get("label")) or r.get("question") or r["result_id"])
              for r in recs}
    names = dict(zip(ids, short_names([labels[i] for i in ids])))
    items, rows, notes = [], {}, []
    oks = {r["result_id"]: recostable(r) for r in recs}
    for r in recs:
        ok, why = oks[r["result_id"]]
        rs, done = rows_of(r, costs)
        rows[r["result_id"]] = rs
        items.append({"id": r["result_id"], "label": labels[r["result_id"]], "name": names[r["result_id"]], "what": plan_line(r),
                      "sessions": len({str(x["date"]) for x in rs}), "headline": r.get("headline"), "costs_setting": costs_setting(r),
                      "recost": {"ok": ok, "why": why}, "recosted": done})
        if costs and not done:
            notes.append(f"{names[r['result_id']]} is shown at its own costs: {why[0].lower()}{why[1:]}")
    every = sorted({str(x["date"]) for rs in rows.values() for x in rs})
    sets_of = [{str(x["date"]) for x in rs} for rs in rows.values()]
    common = sorted(set.intersection(*sets_of)) if sets_of else []
    full = _scope(rows, every, f"Each test over every session it traded ({len(every):,} sessions in all"
                               + (f", from {day_words(every[0])} to {day_words(every[-1])})." if every else ")."))
    com = _scope(rows, common, (f"Only the {len(common):,} sessions on which every compared test made a trade"
                                + (f", from {day_words(common[0])} to {day_words(common[-1])}." if common else ".")))
    ps = {i: per_session(rs) for i, rs in rows.items()}
    pairs = [paired(ps[a], ps[b], a, b, names[a], names[b]) for a, b in combinations(ids, 2)]
    if any(s != sets_of[0] for s in sets_of[1:]):
        notes.append(f"The tests did not trade on the same sessions; on the {len(common):,} sessions all of them traded the comparison is like for like.")
    if len({str(r.get("symbol") or (r.get("plan") or {}).get("symbol")) for r in recs}) > 1:
        notes.append("The tests are on different instruments.")
    if not costs and len({json.dumps(costs_setting(r), sort_keys=True) for r in recs}) > 1:
        notes.append("The tests were run at different costs; the cost grid shows each at the same costs where they can be recalculated.")
    if any(len(rs) < 30 for rs in rows.values()):
        notes.append("Some tests have fewer than 30 trades, too few to say much.")
    notes.append("The paired tests treat sessions as independent; volatile days cluster, so the real uncertainty is larger.")
    notes.append("A past difference between rules is not evidence that it will continue.")
    limit = common_limit({i: set(per_session(rs)) for i, rs in rows.items()}, names)
    return {"items": items, "scopes": {"full": full, "common": com}, "pairs": pairs, "cost_grid": cost_grid(recs, oks, common),
            "notes": notes, "sets": _sets(recs), "common_limit": limit, "same_on_common": same_on(ps, common, names)}
