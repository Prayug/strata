"""HAND-BUILT SYNTHETIC FIXTURE (the engineers' own, tests/test_v13_fix_c1_baseline.py) with the two conditions joined by ANY.
c1 gap up (daily record, known from session 1), c2 price at 10:00 above the open (minute bars: only sessions 4-7).
  i  c1       c2       any(c1,c2)  outcome(close>open)
  0  unknown  unknown  unknown     false
  1  TRUE     unknown  TRUE        false      <- selected although c2 could not be checked
  2  false    unknown  unknown     TRUE
  3  false    unknown  unknown     TRUE
  4  TRUE     TRUE     TRUE        TRUE
  5  TRUE     false    TRUE        false
  6  false    TRUE     TRUE        false
  7  TRUE     TRUE     TRUE        TRUE
Sessions where every condition is known: 4..7 only. By hand, over those: selected 4 of 4, outcome 2 of 4 (baseline 2 of 4)."""
import tempfile, pathlib, sys
from datetime import date, datetime, timezone
import polars as pl
from strata.core import calendar as cal
from strata.plan import agree, recheck, result, study
from strata.plan import schema as S
from tests.helpers import make_store
D = [date(2024, 11, 18), date(2024, 11, 19), date(2024, 11, 20), date(2024, 11, 21), date(2024, 11, 22), date(2024, 11, 25), date(2024, 11, 26), date(2024, 11, 27)]
GAP_UP = {"type": "compare", "left": "open", "op": ">", "right": "prev_close"}
UP_AT_10 = {"type": "compare", "left": {"type": "price", "at": "10:00"}, "op": ">", "right": "open"}
OUTCOME = {"type": "compare", "left": "close", "op": ">", "right": "open"}
tmp = pathlib.Path(tempfile.mkdtemp(dir="<scratch>/review/statistics"))
st = make_store(tmp, "SPY", settlement="physical", exercise="american")
daily = [(100.0, 100.0), (101.0, 100.5), (100.0, 100.8), (100.5, 101.2), (101.5, 101.9), (102.3, 101.6), (101.0, 100.9), (101.4, 101.8)]
st.write_daily("SPY", pl.DataFrame([{"date": d, "open": o, "high": max(o, c) + 0.5, "low": min(o, c) - 0.5, "close": c, "volume": 1e6} for d, (o, c) in zip(D, daily)]))
def ts(d, hhmm): return datetime(d.year, d.month, d.day, int(hhmm[:2]), int(hhmm[3:]), tzinfo=cal.ET).astimezone(timezone.utc)
bars = {D[4]: [("09:30", 101.5, 101.5), ("09:59", 101.5, 101.8), ("15:59", 101.8, 101.9)], D[5]: [("09:30", 102.3, 102.2), ("09:59", 102.2, 102.0), ("15:59", 102.0, 101.6)],
        D[6]: [("09:30", 101.0, 101.1), ("09:59", 101.1, 101.3), ("15:59", 101.3, 100.9)], D[7]: [("09:30", 101.4, 101.5), ("09:59", 101.5, 101.6), ("15:59", 101.6, 101.7)]}
rows = [{"ts": ts(d, t), "open": o, "high": max(o, c), "low": min(o, c), "close": c, "volume": 100.0} for d, bs in bars.items() for t, o, c in bs]
st.write_minutes("SPY", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))))
for name, where in (("ANY(c1,c2)", [{"type": "any", "of": [GAP_UP, UP_AT_10]}]), ("NOT ALL(not c1, not c2)  (the same statement by De Morgan)", [{"type": "not", "of": {"type": "all", "of": [{"type": "not", "of": GAP_UP}, {"type": "not", "of": UP_AT_10}]}}])):
    for meas in ({"type": "frequency", "outcome": OUTCOME}, {"type": "count"}):
        p = S.Study.model_validate({"symbol": "SPY", "where": where, "measure": meas})
        a, b = study.calculate(p, st), recheck.calculate(p, st)
        print(name, meas["type"], "| agree:", agree.compare(a, b)["agree"], "| selected:", [d[-2:] for d in a["selected"]], "| not_evaluable:", [d[-2:] for d in a["not_evaluable"]], "|", {k: v for k, v in a["measure"].items() if k in ("k", "n", "baseline", "evaluable", "percent", "count")})
