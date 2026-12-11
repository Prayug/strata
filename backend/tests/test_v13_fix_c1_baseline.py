"""V13 fix (audit finding study-engine-1): a session on which one condition is false and another unknown is not evaluable.

HAND-BUILT SYNTHETIC FIXTURE (not market data). Eight sessions, four without minute bars and four with.
  where 1: gap up (open > previous close)        -- needs only the daily record
  where 2: the price at 10:00 is above the open  -- needs minute bars
  outcome: the close is above the open

  i  date        bars  prev close  open    10:00   close   c1       c2       outcome
  0  2024-11-18  no    -           100.0   -       100.0   unknown  unknown  false
  1  2024-11-19  no    100.0       101.0   -       100.5   TRUE     unknown  false
  2  2024-11-20  no    100.5       100.0   -       100.8   false    unknown  TRUE
  3  2024-11-21  no    100.8       100.5   -       101.2   false    unknown  TRUE
  4  2024-11-22  yes   101.2       101.5   101.8   101.9   TRUE     TRUE     TRUE     <- selected
  5  2024-11-25  yes   101.9       102.3   102.0   101.6   TRUE     false    false
  6  2024-11-26  yes   101.6       101.0   101.3   100.9   false    TRUE     false
  7  2024-11-27  yes   100.9       101.4   101.6   101.8   TRUE     TRUE     TRUE     <- selected

Every condition is known only on sessions 4-7. Selected: 4 and 7. Before the fix sessions 2 and 3 (c1 false, c2 unknown)
were counted evaluable: baseline 4 of 6 and count 2 of 6. By hand the answer is 2 of 4 for both.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.plan import agree, recheck, result, study
from strata.plan import schema as S
from tests.helpers import make_store

D = [date(2024, 11, 18), date(2024, 11, 19), date(2024, 11, 20), date(2024, 11, 21),
     date(2024, 11, 22), date(2024, 11, 25), date(2024, 11, 26), date(2024, 11, 27)]
ISO = [d.isoformat() for d in D]
GAP_UP = {"type": "compare", "left": "open", "op": ">", "right": "prev_close"}
UP_AT_10 = {"type": "compare", "left": {"type": "price", "at": "10:00"}, "op": ">", "right": "open"}
OUTCOME = {"type": "compare", "left": "close", "op": ">", "right": "open"}


@pytest.fixture
def store(tmp_path):
    st = make_store(tmp_path, "SPY", settlement="physical", exercise="american")
    daily = [(100.0, 100.0), (101.0, 100.5), (100.0, 100.8), (100.5, 101.2), (101.5, 101.9), (102.3, 101.6), (101.0, 100.9), (101.4, 101.8)]
    st.write_daily("SPY", pl.DataFrame([{"date": d, "open": o, "high": max(o, c) + 0.5, "low": min(o, c) - 0.5, "close": c, "volume": 1e6}
                                        for d, (o, c) in zip(D, daily)]))

    def ts(d, hhmm):
        return datetime(d.year, d.month, d.day, int(hhmm[:2]), int(hhmm[3:]), tzinfo=cal.ET).astimezone(timezone.utc)
    bars = {D[4]: [("09:30", 101.5, 101.5), ("09:59", 101.5, 101.8), ("15:59", 101.8, 101.9)],
            D[5]: [("09:30", 102.3, 102.2), ("09:59", 102.2, 102.0), ("15:59", 102.0, 101.6)],
            D[6]: [("09:30", 101.0, 101.1), ("09:59", 101.1, 101.3), ("15:59", 101.3, 100.9)],
            D[7]: [("09:30", 101.4, 101.5), ("09:59", 101.5, 101.6), ("15:59", 101.6, 101.7)]}
    rows = [{"ts": ts(d, t), "open": o, "high": max(o, c), "low": min(o, c), "close": c, "volume": 100.0} for d, bs in bars.items() for t, o, c in bs]
    st.write_minutes("SPY", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))))
    yield st
    study.clear_cache()
    recheck.clear_cache()


def both(store, plan: dict):
    p = S.Study.model_validate(plan)
    a, b = study.calculate(p, store), recheck.calculate(p, store)
    assert agree.compare(a, b)["agree"], agree.compare(a, b)["differences"]
    return a


def test_a_false_condition_beside_an_unknown_one_leaves_the_session_out_of_the_baseline(store):
    a = both(store, {"symbol": "SPY", "where": [GAP_UP, UP_AT_10], "measure": {"type": "frequency", "outcome": OUTCOME}})
    assert a["selected"] == [ISO[4], ISO[7]]
    assert a["not_evaluable"] == ISO[:4]
    assert a["measure"]["baseline"] == {"k": 2, "n": 4, "percent": 50.0}


def test_count_is_a_share_of_the_sessions_on_which_every_condition_is_known(store):
    a = both(store, {"symbol": "SPY", "where": [GAP_UP, UP_AT_10], "measure": {"type": "count"}})
    assert a["measure"] == {"type": "count", "selected": 2, "in_period": 8, "not_evaluable": 4, "evaluable": 4, "percent": 50.0}
    rec = result.run_study(S.Study.model_validate({"symbol": "SPY", "where": [GAP_UP, UP_AT_10], "measure": {"type": "count"}}), store)
    assert rec["status"] == "confirmed"
    assert "2 of the 4 sessions on which the conditions can be checked" in rec["headline"]


def test_the_same_inside_one_all_condition(store):
    # an `all` with one part false and another unknown is false, but the session is still not evaluable
    a = both(store, {"symbol": "SPY", "where": [{"type": "all", "of": [GAP_UP, UP_AT_10]}], "measure": {"type": "frequency", "outcome": OUTCOME}})
    assert a["not_evaluable"] == ISO[:4]
    assert a["measure"]["baseline"] == {"k": 2, "n": 4, "percent": 50.0}


def test_a_session_true_through_one_part_of_an_any_with_another_part_unknown_is_not_evaluable(store):
    # statistics review S4 (the old test pinned the biased rule: a session kept for the part of an `any` that could be checked)
    # any(gap up, up at 10:00): every session with a part unknown (0-3, session 1 included though its `any` is true) is not
    # evaluable; 4-7 are known and all four meet it (6: gap false, up at 10 true)
    a = both(store, {"symbol": "SPY", "where": [{"type": "any", "of": [GAP_UP, UP_AT_10]}], "measure": {"type": "count"}})
    assert a["selected"] == [ISO[4], ISO[5], ISO[6], ISO[7]]
    assert a["not_evaluable"] == [ISO[0], ISO[1], ISO[2], ISO[3]]
    assert a["measure"]["evaluable"] == 4


def test_on_day_reaching_before_the_history_is_not_known(store):
    # on_day -1 of "close above open": unknown on session 0 (no previous session) -> not evaluable even with a false part
    prev_up = {"type": "on_day", "day": -1, "condition": OUTCOME}
    a = both(store, {"symbol": "SPY", "where": [prev_up, {"type": "weekday", "days": ["fri"]}], "measure": {"type": "count"}})
    assert a["not_evaluable"] == [ISO[0]]
