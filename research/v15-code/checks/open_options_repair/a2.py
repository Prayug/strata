import sys; sys.path.insert(0, "@V15_WORK@/work/review_last_options")
from h import *
from strata.config import ENGINE_VERSION
MON, TUE, WED, THU, FRI = cal.trading_days(date(2025, 6, 2), date(2025, 6, 6))
listed = lambda d, e: sorted({*rng(480, 540), 492.5, 497.5, 502.5, 507.5} - {507.5, 502.5})   # whole dollars, and 492.50 and 497.50 on their own
prices = {MON: 507.1, TUE: 507.3, WED: 507.4, THU: 507.35, FRI: 507.3}
print("engine", ENGINE_VERSION)
for hold in (0, 1, 4):
    st = massive(f"a2_{hold}", listed, prices, [FRI])
    for one in (True,):
        r = asks_exp(st, [(d, "10:00") for d in (MON, TUE, WED, THU, FRI)], FRI, hold) if False else None
    ls = [{"id": f"l{i}", "side": "buy", "right": "C", "quantity": 1, "dte": 0, "dte_mode": "exact", "expiration": FRI.isoformat(), "strike": {"method": "atm_offset", "value": v, "unit": "points"}} for i, v in enumerate((0, -10))]
    sg = [{"date": d, "t": fx.et_epoch(d, "10:00"), "price": prices[d]} for d in (MON, TUE, WED, THU, FRI)]
    r = planner.acquire_trades(st, {"symbol": "SPY", "options": {"legs": ls, "hold_sessions": hold}}, sg, "massive", None, None, True)
    print("hold", hold, r["result"]["errors"], {d.isoformat()[5:]: answer(of(st, d, days=(FRI - d).days)) for d in (MON, TUE, WED, THU, FRI)})
    if hasattr(st, "read_listed"):
        x = lists(st); print(x.filter(pl.col("occ").str.contains("C00507000")))
