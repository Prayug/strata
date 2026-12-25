import sys; sys.path.insert(0, "@V15_WORK@/work/review_last_options")
from h import *
MON, TUE, WED, THU, FRI = cal.trading_days(date(2025, 6, 2), date(2025, 6, 6))
EXP = date(2025, 7, 3)
print("days to exp from TUE", (EXP - TUE).days)
# five-dollar strikes on Mon and Tue; dollars 540..580 from Wed on
listed = lambda d, e: sorted({*rng(500, 640, 5)} | ({*rng(540, 580)} if d >= WED else set()))
prices = {MON: 552.0, TUE: 556.7, WED: 562.0, THU: 565.0, FRI: 567.4}
st = massive("a1", listed, prices, [EXP])
print(asks(st, [(MON, "10:00")], [("C", 5, (EXP - MON).days, "exact")], hold=4)["result"]["errors"])
print("Tuesday, after Monday's question:", answer(of(st, TUE, days=(EXP - TUE).days)))
asks(st, [(TUE, "10:00")], [("C", 0, (EXP - TUE).days, "exact")], hold=0) if len(sys.argv) > 1 else None
asks(st, [(FRI, "10:00")], [("C", -12, (EXP - FRI).days, "exact")], hold=0)
print("Tuesday, after Friday's question:", answer(of(st, TUE, days=(EXP - TUE).days)))
print(lists(st).sort("occ", "listed_at"))
print(shown(st, TUE))
