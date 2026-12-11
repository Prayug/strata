"""The account tools the application exposes, plain JSON in and out, and the adapter from a stored backtest to a trade path.

Each tool takes a Toolkit (strata.plan.toolkit) for reading stored results, and either `trades` (a trade path, see
docs/ACCOUNT.md) or `result_id` (a stored Strata options backtest). A caller's mistake is raised as the toolkit's ToolError,
which `Toolkit.call` turns into the returned failure.

WHAT A STORED BACKTEST TRADE GIVES. Its entry and exit time, its net result after commissions and slippage (`pnl`), its
costs, its contracts (summed over the legs) and `mfe`/`mae`: the best and worst unrealised result of the whole position at
the engine's mark times, valued at mid prices after the entry commission. There are no per-bar marks. So the level of detail
is mae/mfe: the intraday rules are bounded (a conservative and an optimistic reading) rather than decided, and the mid-price
valuation is kinder than what closing the position would have fetched, so the conservative reading is not a worst case for
the bid/ask actually paid. The trade counts toward the New York session date of its exit, when its result is realised.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from strata.account.montecarlo import METHODS, monte_carlo
from strata.account.passrate import pass_rate
from strata.account.rules import RulesError
from strata.account.simulate import PathError, simulate

NY = ZoneInfo("America/New_York")
DETAIL_OF_STORED = ("Stored backtest trades carry mae/mfe only (the best and worst unrealised result of the whole position at the engine's mark times, at mid "
                    "prices after the entry commission), no per-bar marks: rules that look at unrealised equity are given as a conservative and an optimistic "
                    "bound. Each trade counts toward the New York session date of its exit.")


def _err(kind: str, message: str, problems: list | None = None):
    from strata.plan.toolkit import ToolError
    return ToolError(kind, message, problems)


def _utc(v: Any) -> str:
    d = datetime.fromisoformat(str(v))
    return (d if d.tzinfo else d.replace(tzinfo=NY)).astimezone(timezone.utc).isoformat()


def trades_from_stored(stored: list[dict]) -> list[dict]:
    """The trade path of a stored backtest's trades (`_trades` of a plan result, or a run's trades.json)."""
    out = []
    for t in stored:
        if t.get("entry_time") is None or t.get("exit_time") is None or t.get("pnl") is None:
            continue
        exit_ny = datetime.fromisoformat(str(t["exit_time"]))
        exit_ny = (exit_ny if exit_ny.tzinfo else exit_ny.replace(tzinfo=NY)).astimezone(NY)
        contracts = sum(abs(float(l.get("contracts") or 0)) for l in t.get("legs") or [] if l.get("kind", "option") == "option") or float(t.get("units") or 1)
        mfe, mae = t.get("mfe"), t.get("mae")
        out.append({"entry_time": _utc(t["entry_time"]), "exit_time": _utc(t["exit_time"]), "trade_date": exit_ny.date().isoformat(),
                    "pnl": round(float(t["pnl"]), 4), "costs": round(float(t.get("commissions") or 0) + float(t.get("slippage") or 0), 4), "contracts": contracts,
                    "mfe": None if mfe is None else max(0.0, round(float(mfe), 4)), "mae": None if mae is None else min(0.0, round(float(mae), 4)),
                    "source_trade": t.get("id")})
    return out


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
    path = trades_from_stored(stored)
    return path, {"source": f"stored backtest {result_id}", "trades": len(path), "level_of_detail": DETAIL_OF_STORED,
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


def account_simulate(tk, rules: Any, trades: Any = None, result_id: Any = None, start_day: Any = None, size: Any = 1.0) -> dict:
    path, src = _path_of(tk, trades, result_id)
    return {"input": src, **_guard(simulate, rules, path, start_day=start_day, size=_num(size, "size"))}


def account_pass_rate(tk, rules: Any, trades: Any = None, result_id: Any = None, size: Any = 1.0, commissions: Any = None, sizes: Any = None,
                      control_trades: Any = None, control_result_id: Any = None, block_days: Any = None, seed: Any = 7) -> dict:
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
    return {"input": src, **_guard(pass_rate, rules, path, size=_num(size, "size"), commissions=commissions, sizes=sizes, control=control,
                                   block_days=None if block_days is None else _num(block_days, "block_days", int), seed=_num(seed, "seed", int))}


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
    return {"input": src, **_guard(monte_carlo, rules, path, method=method, n_sims=_num(n_sims, "n_sims", int), horizon_days=_num(horizon_days, "horizon_days", int),
                                   block_days=_num(block_days, "block_days", int), size=_num(size, "size"), trades_per_day=opt(trades_per_day, "trades_per_day", int),
                                   win_rate=opt(win_rate, "win_rate"), avg_win=opt(avg_win, "avg_win"), avg_loss=opt(avg_loss, "avg_loss"),
                                   payoff_sd=_num(payoff_sd, "payoff_sd"), seed=_num(seed, "seed", int),
                                   allow_iid_with_dependence=bool(allow_iid_with_dependence))}


_RULES = {"type": "object", "description": "The account's rules as one JSON object (docs/ACCOUNT.md lists every field). No firm's rules are built in: enter the account's current terms."}
_TRADES = {"type": "array", "items": {"type": "object"}, "description": "A trade path: each trade has entry_time, exit_time (ISO UTC), trade_date, pnl (net dollars), costs, contracts, "
                                                                        "and optionally mfe/mae or per-bar marks [{time, low, high, close}]."}
_RESULT = {"type": "string", "description": "The `result_id` of a stored backtest, instead of `trades`."}
ACCOUNT_TOOLS: list[dict] = [
    {"name": "account_simulate",
     "description": "Follow one account with rules (balance, profit target, static / end-of-day trailing / intraday trailing drawdown, daily loss limit, position limit, consistency, "
                    "trading days, fees, payouts) over a trade path, in the order things happen. Where the order of the best and worst unrealised values is unknown it gives a "
                    "conservative and an optimistic reading and calls the outcome decided only when both agree. Returns the outcome, the rule and day it ended, a day-by-day record and the events.",
     "parameters": {"type": "object", "properties": {"rules": _RULES, "trades": _TRADES, "result_id": _RESULT, "start_day": {"type": "string", "description": "YYYY-MM-DD; the first trading day on or after it."},
                                                     "size": {"type": "number", "description": "Multiplies every trade (default 1)."}}, "required": ["rules"]}},
    {"name": "account_pass_rate",
     "description": "The historical pass rate: an account started on every trading day of the path and followed over the trades that came after it: passed, failed (rule, day) "
                    "or unresolved when the data ended (censored, reported apart). The interval is a block bootstrap over start days because overlapping starts share trades. "
                    "Also the trading days to pass, failures by rule, daily-limit stops, and optionally the rate at other commissions, other sizes, and on a random-entry control path.",
     "parameters": {"type": "object", "properties": {"rules": _RULES, "trades": _TRADES, "result_id": _RESULT, "size": {"type": "number"},
                                                     "commissions": {"type": "array", "items": {"type": "number"}, "description": "Commissions per contract a round turn to compare (each replaces the rules' one)."},
                                                     "sizes": {"type": "array", "items": {"type": "number"}, "description": "Size multiples to compare (risk per trade)."},
                                                     "control_trades": _TRADES, "control_result_id": _RESULT, "block_days": {"type": "integer"}, "seed": {"type": "integer"}}, "required": ["rules"]}},
    {"name": "account_monte_carlo",
     "description": "Simulated accounts under the rules: block_days (whole historical days in blocks, the default), iid_trades (single trades drawn independently; run only "
                    "after the dependence of the history is measured, and refused when it is material), or parametric (win rate and payoffs). Each output states its assumptions. "
                    "Returns pass / fail / censored shares with Monte Carlo errors, risk of ruin and the trading days to the target. Not a forecast.",
     "parameters": {"type": "object", "properties": {"rules": _RULES, "trades": _TRADES, "result_id": _RESULT, "method": {"type": "string", "enum": list(METHODS)},
                                                     "n_sims": {"type": "integer"}, "horizon_days": {"type": "integer"}, "block_days": {"type": "integer"}, "size": {"type": "number"},
                                                     "trades_per_day": {"type": "integer"}, "win_rate": {"type": "number"}, "avg_win": {"type": "number"},
                                                     "avg_loss": {"type": "number", "description": "Dollars lost on a losing trade, as a positive number."},
                                                     "payoff_sd": {"type": "number"}, "seed": {"type": "integer"},
                                                     "allow_iid_with_dependence": {"type": "boolean", "description": "Run iid_trades even when the history is measurably dependent; "
                                                                                   "the output still says it is not appropriate."}}, "required": ["rules"]}},
]
