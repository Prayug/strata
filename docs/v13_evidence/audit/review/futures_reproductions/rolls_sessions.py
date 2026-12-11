import sys; sys.path.insert(0, "<scratch>/code_w1/backend/tests")
from test_v13_futures_engine_cases import bars, plan, info, NQ, D1
from strata.futures import engine, studies, sessions, types as T
import polars as pl
# SYNTHETIC roll: day 1 is NQZ2026 near 100, day 2 is NQH2027 near 150 (a +50 roll gap that is not a price move).
f = bars([(100, 101, 99, 100), (100, 102, 100, 102), (102, 103, 101, 102)], day2=[(152, 153, 151, 152), (152, 160, 152, 160), (160, 160, 160, 160)], seg2=1)
for roll in ("flat", "reopen"):
    out = engine.run(f, info(), NQ, plan(exits={"overnight": True}, weekdays=["tue"], roll=roll))
    print("roll", roll, out["status"], [(t["entry_time"][5:16], t["exit_time"][5:16], t["contract"], t["entry_price"], t["exit_price"], t["exit_reason"], t["pnl"]) for t in out["conservative"]["trades"]])
# a study path across the roll: excursion over 2 days must not read 152 against 100
p = T.FuturesStudy.model_validate({"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "measure": {"type": "excursion", "entries": {"type": "at_time", "at": "09:30"}, "horizon": {"minutes": 3000}}})
o = studies.run(f, info(), NQ, p)
print("excursion across roll:", o["status"], o["result"]["rows"], o["result"]["left_out"])
# ---- real frame: odd sessions
from strata.data.store import MarketStore
from strata.futures.store import FuturesStore
fs = FuturesStore(MarketStore()); assert "sandbox/review-futures" in str(fs.m.root)
frame, inf, spec = fs.load_plan("NQ", None, 5, None)
st = sessions.session_table(frame)
with pl.Config(tbl_rows=30, tbl_cols=10, tbl_width_chars=200):
    print(st.filter((pl.col("status") != "full") | (pl.col("bars") < 270) | pl.col("nyse_holiday")))
    print(st.filter(pl.col("trade_date").is_in([__import__("datetime").date(2026, 10, 26), __import__("datetime").date(2026, 11, 2), __import__("datetime").date(2026, 9, 14)])))
print(st["bars"].value_counts().sort("count", descending=True).head(5))
from datetime import date
for d in (date(2026, 10, 23), date(2026, 10, 26), date(2026, 10, 30), date(2026, 11, 2)):
    print(d, "london", sessions.window_bounds(T.Window(session="london"), d), "asia", sessions.window_bounds(T.Window(session="asia"), d)[0], "rth", sessions.window_bounds(T.Window(session="rth"), d)[0])
print(T.SESSION_DEFS)
