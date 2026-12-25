"""SPY in the week of the expiration, Massive. Whole dollars and 507.50 are listed all week. A condor of Monday is held to Friday (its strikes 501 to 514 are stored, 507.50 is
not); its list named 507.50 beside 507 and 508. An entry at the money on Tuesday at 507.40 must not take 507. SYNTHETIC."""
import sys; sys.path.insert(0, "@V15_WORK@/work/review_last_options")
from h import *
MON, TUE, WED, THU, FRI = WEEK = cal.trading_days(date(2025, 6, 2), date(2025, 6, 6))
prices = {MON: 507.1, TUE: 507.4, WED: 507.4, THU: 507.42, FRI: 507.4}
for name, days in (("asked for Monday only", [MON]), ("asked for every day", WEEK)):
    st = massive("f3spy", lambda d, e: sorted({*rng(480, 540), 507.5}), prices, [FRI])
    ls = [{"id": f"l{i}", "side": "buy", "right": "C", "quantity": 1, "dte": 0, "dte_mode": "exact", "expiration": FRI.isoformat(), "strike": {"method": "atm_offset", "value": v, "unit": "points"}} for i, v in enumerate((-3, 4))]
    r = planner.acquire_trades(st, {"symbol": "SPY", "options": {"legs": ls, "hold_sessions": 4}}, [{"date": d, "t": fx.et_epoch(d, "10:00"), "price": prices[d]} for d in days], "massive", None, None, True)
    ks = sorted(set(st.option_bar_index("SPY").filter(pl.col("date") == TUE)["strike"].to_list()))
    print(name, r["result"]["errors"], "stored for Tuesday:", ks[0], "to", ks[-1], "507.5 stored:", 507.5 in ks)
    print("   at the money:", {d.isoformat()[5:]: answer(of(st, d, days=(FRI - d).days)) for d in (TUE, WED, FRI)})
    if list_says: print("   lists of 507:", [(a, t.isoformat()[:16]) for _, _, a, t in lists(st).filter(pl.col("occ").str.contains("C00507000")).rows()])
