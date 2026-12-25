"""Massive: Monday's list named 554 next below 555. On Tuesday the store trades the call at 555 for a share price of 553 and calls it confirmed. SYNTHETIC."""
import sys; sys.path.insert(0, "@V15_WORK@/work/review_last_options")
from h import *
from strata.config import ENGINE_VERSION
MON, TUE, WED, THU, FRI = cal.trading_days(date(2025, 6, 2), date(2025, 6, 6))
EXP = date(2025, 7, 3)
listed = lambda d, e: sorted({*rng(500, 640, 5), *rng(545, 556)})   # the same strikes on every day: dollars 545 to 556, five-dollar steps elsewhere
prices = {MON: 555.2, TUE: 553.1, WED: 553.3, THU: 552.9, FRI: 555.0}
for sym in ("SPY", "XYZ"):
    st = massive("f3" + sym, listed, prices, [EXP], symbol=sym)
    r = asks(st, [(MON, "10:00")], [("C", 10, (EXP - MON).days, "exact")], hold=4)   # a call ten dollars out of the money, held four sessions
    print(ENGINE_VERSION, sym, r["result"]["errors"], sorted(set(st.option_bar_index(sym)["strike"].to_list())))
    print("  at the money on Tue, Wed, Thu:", [answer(of(st, d, days=(EXP - d).days)) for d in (TUE, WED, THU)])
    if list_says: print(lists(st).filter(pl.col("occ").str.contains("C005550")).rows())
