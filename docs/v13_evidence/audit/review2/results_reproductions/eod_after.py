# An end-of-day (or modeled) backtest over an open period, tested to the last stored end-of-day quote: does the staleness notice
# count sessions of a different price source as "stored after its last one"? Real sandbox store; SYNTHETIC record.
from strata.data.store import MarketStore
from strata.plan import affected as A
from strata.plan.backtest import option_sessions
st = MarketStore()
for mode in ("end_of_day", "intraday"):
    ds, days = option_sessions(st, "SPY", mode)
    print(mode, "dataset", ds.id if ds else None, "sessions", len(days), "last", days[-1] if days else None)
ds, eod = option_sessions(st, "SPY", "end_of_day")
if eod:
    rec = {"kind": "backtest", "symbol": "SPY", "engine_version": "7.2.3", "status": "confirmed",
           "plan": {"kind": "backtest", "symbol": "SPY", "period": {}, "prices": "end_of_day"},
           "period": {"tested": {"start": str(eod[0]), "end": str(eod[-1])}}}
    A.clear()
    print("EOD backtest tested to the last EOD quote", eod[-1], "->", A.stale(rec, st))
daily = st.read_daily("SPY")["date"].to_list()
rec2 = {"kind": "backtest", "symbol": "SPY", "engine_version": "7.2.3", "status": "confirmed",
        "plan": {"kind": "backtest", "symbol": "SPY", "period": {}, "prices": "modeled"}, "period": {"tested": {"start": str(daily[0]), "end": str(daily[-1])}}}
A.clear()
print("modeled backtest tested to the last daily bar", daily[-1], "->", A.stale(rec2, st))
