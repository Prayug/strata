"""Break-even costs of a backtest: how much commission, or how much slippage, its recorded trades could have paid and still
not lost money.

Pure arithmetic on a stored record, by re-costing the recorded trades (`compare.recost_trade`: the recorded trade prints,
filled the way the engine fills them) at other costs. Only where other costs cannot change which trades happen or how they
are managed (`compare.recostable`): a plan with a stop or a target, a budget-sized plan, quotes-priced legs and the rest get
the reason in words and no number. Each axis moves one cost and holds the others at the plan's own:

  commission per contract, each side (each buy and each sell), from $0 to $50, slippage as planned
  slippage in percent of each fill price, from 0% to 100%, commission as planned (and slippage in dollars as planned)

The net profit falls as either cost rises, so the break-even point is found by bisection, to within $1 of net profit. The
point found is then re-costed once more through `compare.recost`, which also walks the account at those costs: if the
account could not have afforded every recorded trade there, the figure would need a new run and none is given.

    break_even(record) -> dict | None
"""
from __future__ import annotations

from strata.plan import compare
from strata.plan.insight import confirmed

COMMISSION_MAX = 50.0  # dollars per contract per side: past this, "more than $50"
SLIPPAGE_MAX = 100.0   # percent of the fill price
WITHIN = 1.0           # dollars of net profit: the promise
STOP = 0.005           # dollars of net profit: where the bisection stops (well inside the promise, so the shown cents are right)
GUIDE = {"commission_per_contract": 0.70, "slippage_percent": 3.0, "slippage_dollars": 0.0}  # the plan guide's defaults


def _net(trades: list[dict], commission: float, slip_pct: float, slip_usd: float) -> float:
    return sum(compare.recost_trade(t, commission, slip_pct, slip_usd)["pnl"] for t in trades)


def _bisect(f, lo: float, hi: float) -> float:
    """The x in [lo, hi] at which the falling function f crosses 0, to within WITHIN dollars of f (f(lo) > 0 >= f(hi)).
    None if 200 halvings do not get there (a jump in f, which the fills here do not have)."""
    for _ in range(200):
        x = (lo + hi) / 2
        v = f(x)
        if abs(v) < STOP:
            return x
        if v > 0:
            lo = x
        else:
            hi = x
    x = (lo + hi) / 2
    return x if abs(f(x)) < WITHIN else None


def _checked(record: dict, commission: float, slip_pct: float, slip_usd: float) -> tuple[float | None, str]:
    """(net profit through compare.recost, "") or (None, why): recost also checks the account could afford every trade."""
    try:
        return sum(r["pnl"] for r in compare.recost(record, commission, slip_pct, slip_usd)), ""
    except ValueError as e:
        return None, str(e)


def break_even(record: dict) -> dict | None:
    """The break-even costs of a confirmed backtest, or None for a withheld result, a study, or a backtest without trades.

    {"recostable": bool, "why": str (when not), "before_costs": float, "loses_before_costs": bool,
     "plan": {commission_per_contract, slippage_percent, slippage_dollars, and slippage_at_least where the plan sets one: kept at every slippage},
     "commission": {"value": float | None, "above_max": bool, "none": bool, "why": str},
     "slippage_percent": {... the same},
     "guide": {"net": float | None, "why": str} | None   (only when the plan's costs are below the guide's)}"""
    if not confirmed(record) or record.get("kind") != "backtest":
        return None
    trades = [t for t in record.get("_trades") or [] if isinstance(t, dict)]
    if not trades:
        return None
    ok, why = compare.recostable(record)
    if not ok:
        return {"recostable": False, "why": why}
    c = compare.costs_setting(record)
    comm, spct, susd, least = c["commission_per_contract"] or 0.0, c["slippage_percent"] or 0.0, c["slippage_dollars"] or 0.0, c.get("slippage_at_least") or 0.0
    before = _net(trades, 0.0, 0.0, 0.0)
    out: dict = {"recostable": True, "why": "", "before_costs": round(before, 2), "loses_before_costs": round(before, 2) <= 0,
                 "plan": {"commission_per_contract": comm, "slippage_percent": spct, "slippage_dollars": susd, **({"slippage_at_least": least} if least else {})}, "guide": None}
    if comm < GUIDE["commission_per_contract"] or spct < GUIDE["slippage_percent"]:
        net, gwhy = _checked(record, GUIDE["commission_per_contract"], GUIDE["slippage_percent"], GUIDE["slippage_dollars"])
        out["guide"] = {"net": None if net is None else round(net, 2), "why": gwhy, **GUIDE}
    if out["loses_before_costs"]:
        out["commission"] = out["slippage_percent"] = {"value": None, "above_max": False, "none": False, "why": "it loses before any cost"}
        return out

    def axis(f, top: float, at, low: float = 0.0) -> dict:
        if f(0.0) <= 0:
            return {"value": None, "above_max": False, "none": True, "why": "the other cost alone already takes the whole profit"}
        if low and f(low) <= 0:  # the least slippage is paid as soon as there is any: from nothing to it the result jumps
            return {"value": None, "above_max": False, "none": False, "why": f"the plan's least slippage of ${least:g} a share already takes what is left of the profit, however low the percentage"}
        if f(top) > 0:
            return {"value": None, "above_max": True, "none": False, "why": ""}
        x = _bisect(f, low, top)
        if x is None:
            return {"value": None, "above_max": False, "none": False, "why": "the break-even point could not be found to within $1"}
        net, cwhy = _checked(record, *at(x))
        if net is None:
            return {"value": None, "above_max": False, "none": False, "why": cwhy}
        return {"value": x, "net_there": round(net, 2), "above_max": False, "none": False, "why": ""}

    out["commission"] = axis(lambda x: _net(trades, x, spct, susd), COMMISSION_MAX, lambda x: (x, spct, susd))
    out["slippage_percent"] = axis(lambda x: _net(trades, comm, x, susd), SLIPPAGE_MAX, lambda x: (comm, x, susd), 1e-9 if least else 0.0)
    return out
