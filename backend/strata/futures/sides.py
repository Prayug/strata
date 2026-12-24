"""A backtest's entries, both sides (FU19): was it the side that made the result?

Two backtests of one rule, one long and one short, do not trade at the same moments when one trade is open at a time, so to compare them is to
compare their entries too. Here every entry a stored backtest took is made again on the same bar, with the same contracts, exits and costs, once
long and once short, and each is followed on its own. A coin flip takes one of the two at every entry, so on average it makes exactly half of
their sum. The seeded flips draw as the engine does for direction "random", so any of them can be had as a backtest too. Every trade is
calculated twice, by the engine and by its reference: no figure when the two do not agree, or when the backtest's own trades are not found again.

    cannot(rec) -> str | None      why it cannot be given, as far as the record tells
    of(rec, fs) -> dict            {"given": False, "why": sentence} or {"given": True, "lead", "words", "entries", "trade_dates", "rows", "flips"}
"""
from __future__ import annotations

import hashlib

import numpy as np

from strata.futures import types as T
from strata.futures.run import _finer, _usd

SEEDS = range(1, 201)
_NO_LIMITS = {"max_open_trades": 10**9, "max_contracts": None, "max_trades_per_day": None}  # they chose which entries were taken; here those are given
_NOT_FOUND = ("The trades of this result cannot be made again as they are stored: it was made by an earlier version of Strata, or its stored bars have changed since. "
              "Run it again, then its entries can be compared.")


def cannot(rec: dict) -> str | None:
    if rec.get("kind") != "backtest":
        return "This is a study: it has no trades, so there is no side to compare."
    if rec.get("status") == "withheld":
        return "This result was withheld because its two calculations did not agree, so there are no trades to compare."
    if not rec.get("_trades"):
        return "This backtest made no trade, so there are no entries to compare."
    if ((rec.get("plan") or {}).get("account") or {}).get("daily_loss_limit") is not None:
        return ("This plan has a daily loss limit, which closes a trade because of what the other trades of the day lost. A trade of the other side cannot be followed on "
                "its own then, so the two sides cannot be compared on the same entries.")
    return None


def _entries(trades: list[dict]) -> list[dict]:
    """The entries among `trades` in order, each with all it led to: a position opened again after a roll belongs to the entry it continues."""
    by_id = {t["id"]: t for t in trades}
    out: dict[int, dict] = {}
    for t in trades:
        first = t
        while first["entry_reason"] == "roll_reopen":
            first = by_id[first["linked_to"]]
        e = out.setdefault(first["id"], {"time": first["entry_time"], "date": first["entry_trade_date"], "side": first["side"], "contracts": first["fills"][0]["contracts"],
                                         "pnl": 0.0, "costs": 0.0, "exits": [], "both_in_a_bar": False})
        e["pnl"] += t["pnl"]
        e["costs"] += t["costs"]
        e["exits"].append(t["exit_time"])
        e["both_in_a_bar"] = e["both_in_a_bar"] or bool(t["ambiguous"])
    return list(out.values())


def _sides(node, own: list[dict], frame, info, spec, finer) -> tuple[list, list] | None:
    """Every entry of `own` held long, and held short (None for one the engine does not make). None when the two calculations do not agree."""
    from strata.futures import engine, engine_ref
    # a position closed in parts, or added to, splits its contracts in whole numbers, so it is made at every size traded; another is one contract times its size
    split = bool(node.adds) or any(t.fraction < 1 for t in node.exits.targets)
    got: dict[str, list] = {"long": [None] * len(own), "short": [None] * len(own)}
    for size in sorted({e["contracts"] for e in own}) if split else [1]:
        times = {e["time"] for e in own if not split or e["contracts"] == size}
        for side, held in got.items():
            plan = node.model_copy(update={"direction": side, "size": T.Size(contracts=size), "account": node.account.model_copy(update=_NO_LIMITS)})
            out = engine.simulate(frame, info, spec, plan, "conservative", finer, times)
            if not engine.compare(out, engine_ref.simulate(frame, info, spec, plan, "conservative", finer, times))["agree"]:
                return None
            made = {e["time"]: e for e in _entries(out["trades"])}
            for i, e in enumerate(own):
                if e["time"] in made and (not split or e["contracts"] == size):
                    m, n = made[e["time"]], 1 if split else e["contracts"]
                    held[i] = {**m, "pnl": n * m["pnl"], "costs": n * m["costs"]}
    return got["long"], got["short"]


def _row(key: str, name: str, *sides: list[dict]) -> dict:
    """One row of figures; of two sides, half of what both make together."""
    n, k = len(sides[0]), len(sides)
    pnl, costs = (sum(e[what] for s in sides for e in s) / k for what in ("pnl", "costs"))
    return {"key": key, "name": name, "trades": n, "net_pnl": round(pnl, 2), "average_trade": round(pnl / n, 2), "total_costs": round(costs, 2),
            "win_rate_percent": 100.0 * sum(e["pnl"] > 0 for s in sides for e in s) / (k * n)}


def _long(seed: int, time: str) -> bool:
    """The engine's draw for direction "random" (rule 4)."""
    return hashlib.sha256(f"{seed}|{time}".encode()).digest()[0] % 2 == 0


def compared(node, trades: list[dict], frame, info, spec, finer) -> dict:
    """The comparison for the plan `node` and the trades it made on these bars."""
    own = _entries(trades)
    both = _sides(node, own, frame, info, spec, finer)
    if both is None:
        return {"given": False, "why": "The two independent calculations of these trades did not agree, so no comparison is given."}
    long, short = both
    if None in long or None in short:
        return {"given": False, "why": _NOT_FOUND}
    plan = [a if e["side"] == "long" else b for e, a, b in zip(own, long, short)]
    if any(abs(p["pnl"] - e["pnl"]) > 0.005 or p["exits"] != e["exits"] for p, e in zip(plan, own)):
        return {"given": False, "why": _NOT_FOUND}
    rows = [_row("plan", "Your plan", plan), _row("long", "Always long", long), _row("short", "Always short", short), _row("average", "Coin flip, on average", long, short)]
    up, down = (np.array([e["pnl"] for e in side]) for side in (long, short))
    flips = np.array([np.where([_long(s, e["time"]) for e in own], up, down).sum() for s in SEEDS])
    n, mine = len(own), rows[0]["net_pnl"]
    as_good = int((flips >= mine - 0.005).sum())
    words = [f"Of {len(SEEDS)} coin flips on these entries, {as_good} made as much as your plan or more.",
             "Every row opens at the same moments, with the same contracts, exits and costs. Only the side differs. Each trade is followed on its own, so one may still be open "
             "when the next one starts.",
             "This compares the side alone. It does not say whether these were good moments to trade."]
    if node.direction in ("long", "short"):
        words.insert(0, f"Your plan is always {node.direction}, so it has the same figures as that row.")
    elif node.direction == "random":
        words.insert(0, f"The side of your plan is a coin flip itself, with seed {node.seed}.")
    if any(e["both_in_a_bar"] for side in both for e in side):
        words.append("Where one bar reached both the stop and the target, the stop counts as first, as in the result.")
    return {"given": True, "entries": n, "trade_dates": len({e["date"] for e in own}), "rows": rows,
            "lead": f"On the same {n:,} entr{'ies' if n != 1 else 'y'}, your plan made {_usd(mine)}, always long {_usd(rows[1]['net_pnl'])}, always short "
                    f"{_usd(rows[2]['net_pnl'])}, and a coin flip makes {_usd(rows[3]['net_pnl'])} on average.",
            "words": words,
            "flips": {"seeds": [SEEDS[0], SEEDS[-1]], "count": len(SEEDS), "as_good_or_better": as_good, "lowest": round(float(flips.min()), 2),
                      **{k: round(float(np.percentile(flips, p)), 2) for k, p in (("low_5_percent", 5), ("middle", 50), ("high_5_percent", 95))},
                      "highest": round(float(flips.max()), 2), "net_pnl": [round(float(x), 2) for x in flips]}}


def of(rec: dict, fs) -> dict:
    why = cannot(rec)
    if why:
        return {"given": False, "why": why}
    try:
        node = T.FuturesBacktest.model_validate(rec["plan"])
        dates = T.Period(start=rec["period"]["first"], end=rec["period"]["last"])  # those it covers: of bars stored since, only changed ones matter
        frame, info, spec = fs.load_plan(node.symbol, node.series, node.bar_minutes, dates)
        return compared(node, rec["_trades"], frame, info, spec, _finer(node, frame, info, fs)[0])
    except (LookupError, ValueError):  # its bars are gone, or its plan is refused now
        return {"given": False, "why": _NOT_FOUND}
