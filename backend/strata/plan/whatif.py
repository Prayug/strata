"""V14: what a finished backtest would have made with fewer of its trades, or at other costs.

Arithmetic on the recorded trades, never a new test: the same trades are kept, so a rule that would have traded differently
(a stop on the net price, a size that depends on the account) needs a real run, and then no cost row is given. The answer
to three questions a trader asks first: was it one lucky trade, was it three, and does it survive worse fills.
"""
from __future__ import annotations

from strata.plan import compare as CP
from strata.plan import insight as I

SLIPPAGE = (0.0, 1.0, 3.0, 5.0, 10.0)


def _g(x: float) -> str:
    return f"{x:g}"


def rows(rec: dict) -> dict | None:
    """{"asked", "trades": [...], "costs": [...], "why_not"} with every net in dollars after costs, or None without trades."""
    trades = [CP.trade_row(t) for t in I._trades(rec)]
    pnls = sorted(((float(t["pnl"]), str(t.get("date") or t.get("entry_date") or "")) for t in trades if t.get("pnl") is not None), reverse=True)
    if not pnls:
        return None
    net = sum(p for p, _ in pnls)
    fewer = []
    for n, label in ((1, "Without the best trade"), (3, "Without the best three")):
        if len(pnls) > n:
            fewer.append({"id": f"best{n}", "label": label, "net": net - sum(p for p, _ in pnls[:n]), "dates": [d for _, d in pnls[:n]]})
    c = CP.costs_setting(rec)
    out = {"asked": {"net": net, "trades": len(pnls), "slippage_percent": c["slippage_percent"], "commission": c["commission_per_contract"]}, "trades": fewer, "costs": [], "why_not": None}
    ok, why = CP.recostable(rec)
    if not ok or c["slippage_percent"] is None:
        return {**out, "why_not": why or "Its costs are not recorded."}
    for s in sorted({*SLIPPAGE, float(c["slippage_percent"])}):
        try:
            got = CP.recost(rec, c["commission_per_contract"] or 0, s, c["slippage_dollars"] or 0)
        except ValueError as e:  # the account could not have taken every trade at these costs
            out["why_not"] = str(e)
            continue
        out["costs"].append({"id": f"slip{_g(s)}", "label": f"{_g(s)}% slippage", "slippage_percent": s, "net": sum(r["pnl"] for r in got), "asked": s == float(c["slippage_percent"])})
    return out


def sentence(w: dict | None) -> str | None:
    """The one thing the rows say, or None when nothing changes sign."""
    if not w:
        return None
    net = w["asked"]["net"]
    if net > 0:
        for r in w["trades"]:
            if r["net"] <= 0:
                return f"{'One trade makes' if r['id'] == 'best1' else 'Three trades make'} the difference between a gain and a loss."
        worse = [r for r in w["costs"] if r["slippage_percent"] > (w["asked"]["slippage_percent"] or 0) and r["net"] <= 0]
        return f"It would have lost money at {worse[0]['label'].replace(' slippage', '')} slippage." if worse else None
    if net < 0 and w["costs"]:
        better = [r for r in w["costs"] if r["net"] > 0]
        if better:
            return f"It would have made money at {max(better, key=lambda r: r['slippage_percent'])['label'].replace(' slippage', '')} slippage or less."
        return "It loses at every slippage shown, and also with none." if any(r["slippage_percent"] == 0 for r in w["costs"]) else None
    return None
