"""V14: what a finished backtest would have made with fewer of its trades, or at other costs.

Arithmetic on the recorded trades, never a new test: the same trades are kept, so a rule that would have traded differently
(a stop on the net price, a size that depends on the account) needs a real run, and then no cost row is given. The answer
to three questions a trader asks first: was it one lucky trade, was it three, and does it survive worse fills.
"""
from __future__ import annotations

from strata.plan import compare as CP
from strata.plan import insight as I
from strata.plan import words as W

SLIPPAGE = (0.0, 1.0, 3.0, 5.0, 10.0)


def _g(x: float) -> str:
    return f"{x:g}"


def _slip(percent: float, dollars: float | None) -> str:
    """One slippage in a sentence. A plan that also pays dollars a share pays them at every percentage, at 0% too."""
    return f"{_g(percent)}% slippage" + (f" plus {W._dollars(dollars)} a share" if dollars else "")


def _why_not(rec: dict, why: str) -> str:
    """The reason no other costs are worked out, true of this plan: only a stop, a target or a trailing stop is placed from a filled price."""
    x = (rec.get("plan") or {}).get("exits") or {}
    if CP._is_future(rec) and not any(x.get(k) for k in ("stop", "targets", "trail")):
        return "Other costs of a futures backtest are not worked out on paper. Change its costs and run it again."
    return why


def turned(rec: dict, percent: float, dollars: float) -> int:
    """How many trades would have opened the other way round at this slippage: for a debit where the plan's target or stop is a multiple meant
    for a credit, or the reverse. A run at these costs gives no figure then (strata.plan.backtest withholds it), so none is given here."""
    x = (rec.get("plan") or {}).get("exits") or {}
    target, stop = ((x.get(k) or {}).get("multiple") for k in ("profit_target", "stop_loss"))
    if target is None and stop is None:
        return 0
    credit = target < 1 if target is not None else stop > 1
    n = 0
    for t in CP._trades(rec):
        cash = sum((-1 if l.get("side") == "buy" else 1) * abs(float(l.get("contracts") or 0)) * float(l.get("multiplier") or 100)
                   * CP.fill(float(l["entry_print"]), 1 if l.get("side") == "buy" else -1, percent, dollars) for l in t.get("legs") or [])
        n += (cash > 0) != credit
    return n


def rows(rec: dict, costs: dict | None = None, days: set[str] | None = None) -> dict | None:
    """{"asked", "trades": [...], "costs": [...], "why_not"} with every net in dollars after costs, or None without trades. `costs`: the
    rows without the best trades at these costs instead of the run's own, as the page that asks shows its other figures. `days`: only the
    trades entered on them."""
    kept = lambda rs: [r for r in rs if r.get("pnl") is not None and (days is None or str(r.get("date")) in days)]  # noqa: E731
    own = kept([CP.trade_row(t) for t in I._trades(rec)])
    if not own:
        return None
    shown = kept(CP.rows_of(rec, costs)[0]) if costs else own
    pnls = sorted(((float(r["pnl"]), str(r.get("date") or "")) for r in shown), reverse=True)
    net, fewer = sum(p for p, _ in pnls), []
    for n, label in ((1, "Without the best trade"), (3, "Without the best three")):
        if len(pnls) > n and sum(p for p, _ in pnls[:n]) > 0:  # without trades that lost money together, the rest would look better than the whole
            fewer.append({"id": f"best{n}", "label": label, "net": net - sum(p for p, _ in pnls[:n]), "dates": [d for _, d in pnls[:n]]})
    c = CP.costs_setting(rec)
    more = c["slippage_dollars"] or 0
    out = {"asked": {"net": sum(float(r["pnl"]) for r in own), "trades": len(own), "slippage_percent": c["slippage_percent"], "slippage_dollars": more or None, "commission": c["commission_per_contract"]},
           "trades": fewer, "costs": [], "why_not": None}
    ok, why = CP.recostable(rec)
    if not ok or c["slippage_percent"] is None:
        return {**out, "why_not": _why_not(rec, why) or "Its costs are not recorded."}
    for s in sorted({*SLIPPAGE, float(c["slippage_percent"])}):
        if n := turned(rec, s, more):
            out["why_not"] = out["why_not"] or (f"At {_slip(s, more)}, {n:,} of its trades would have opened for a debit where its target or stop is written for a credit (or the reverse). "
                                                "A run at that slippage gives no figure either.")
            continue
        try:
            got = kept(CP.recost(rec, c["commission_per_contract"] or 0, s, more))
        except ValueError as e:  # the account could not have taken every trade at these costs
            out["why_not"] = str(e)
            continue
        out["costs"].append({"id": f"slip{_g(s)}", "label": _slip(s, more).replace(" slippage plus", " plus"), "slippage_percent": s, "net": sum(r["pnl"] for r in got), "asked": s == float(c["slippage_percent"])})
    return out


def sentence(w: dict | None) -> str | None:
    """The one thing the rows say, or None when nothing changes sign. An amount counts as the cent it is: exactly nothing is no loss."""
    if not w:
        return None
    asked, more = w["asked"], w["asked"].get("slippage_dollars")
    net, at, made = round(asked["net"], 2), lambda r: _slip(r["slippage_percent"], more), lambda r: round(r["net"], 2)  # noqa: E731
    if net > 0:
        for r in w["trades"]:
            if made(r) <= 0:
                who = "One trade" if r["id"] == "best1" else "Three trades"
                return f"{who} {'makes' if r['id'] == 'best1' else 'make'} the difference between a gain and a loss." if made(r) < 0 else f"{who} made all of the gain."
        worse = [r for r in w["costs"] if r["slippage_percent"] > (asked["slippage_percent"] or 0) and made(r) <= 0]
        even, lost = [r for r in worse if made(r) == 0], [r for r in worse if made(r) < 0]
        if even:
            return f"It would have broken even at {at(even[0])}" + (f" and lost money at {at(lost[0])}." if lost else ".")
        return f"It would have lost money at {at(lost[0])}." if lost else None
    if net < 0 and w["costs"]:
        none = lambda r: not r["slippage_percent"] and not more  # noqa: E731
        better, even = ([r for r in w["costs"] if f(made(r))] for f in (lambda x: x > 0, lambda x: x == 0))
        if better:
            best = max(better, key=lambda r: r["slippage_percent"])
            return "It would have made money only without slippage." if none(best) else f"It would have made money at {at(best)}{' or less' if best['slippage_percent'] else ''}."
        if even:
            best = max(even, key=lambda r: r["slippage_percent"])
            return "It breaks even without slippage and loses at every other one shown." if none(best) else f"It breaks even at {at(best)} and makes money at no slippage shown."
        if not any(r["slippage_percent"] == 0 for r in w["costs"]):
            return None
        return f"It loses at every slippage shown, each with its {W._dollars(more)} a share on top." if more else "It loses at every slippage shown, and also with none."
    return None
