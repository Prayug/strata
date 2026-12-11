"""V13 fix 3 (review finding S4): a session chosen through one part of an `any` while another part could not be checked.

HAND-BUILT SYNTHETIC FIXTURE (not market data). Eight sessions, four without minute bars and four with.
  c1: gap up (open > previous close)          -- needs only the daily record
  c2: the price at 10:00 is above the open    -- needs minute bars
  outcome: the close is above the open

  i  date        bars  c1       c2       any(c1,c2)  outcome
  0  2024-11-18  no    unknown  unknown  unknown     false
  1  2024-11-19  no    TRUE     unknown  TRUE        false   <- was selected although c2 could not be checked
  2  2024-11-20  no    false    unknown  unknown     TRUE
  3  2024-11-21  no    false    unknown  unknown     TRUE
  4  2024-11-22  yes   TRUE     TRUE     TRUE        TRUE
  5  2024-11-25  yes   TRUE     false    TRUE        false
  6  2024-11-26  yes   false    TRUE     TRUE        false
  7  2024-11-27  yes   TRUE     TRUE     TRUE        TRUE

Before: session 1 was selected (any is true through c1) and sessions 2-3 were not evaluable, so before the minute bars a session
was kept when it gapped up and dropped when it did not: count 5 of 5, rate 2 of 5, baseline 2 of 5. By hand, over the sessions on
which both conditions can be checked (4-7): 4 of 4 meet the condition, 2 of 4 have the outcome, baseline 2 of 4.
Both calculators are held to it (the study engine and the session-by-session recheck)."""
from __future__ import annotations

from datetime import date, datetime, timezone

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.plan import agree, recheck, study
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


def _both(store, where, measure):
    p = S.Study.model_validate({"symbol": "SPY", "where": where, "measure": measure})
    a, b = study.calculate(p, store), recheck.calculate(p, store)
    assert agree.compare(a, b)["agree"], agree.compare(a, b)
    return a, b


ANY = [{"type": "any", "of": [GAP_UP, UP_AT_10]}]
NOT_ALL_NOT = [{"type": "not", "of": {"type": "all", "of": [{"type": "not", "of": GAP_UP}, {"type": "not", "of": UP_AT_10}]}}]


@pytest.mark.parametrize("where", [ANY, NOT_ALL_NOT], ids=["any", "not_all_not"])
def test_a_session_true_through_one_part_of_an_any_with_another_part_unknown_is_not_evaluable(store, where):
    for a in _both(store, where, {"type": "frequency", "outcome": OUTCOME}):
        assert a["selected"] == ISO[4:]
        assert a["not_evaluable"] == ISO[:4]
        m = a["measure"]
        assert (m["k"], m["n"]) == (2, 4)
        assert m["baseline"]["k"] == 2 and m["baseline"]["n"] == 4


def test_the_count_is_over_the_sessions_on_which_every_part_can_be_checked(store):
    for a in _both(store, ANY, {"type": "count"}):
        m = a["measure"]
        assert m["selected"] == 4 and m["evaluable"] == 4 and m["not_evaluable"] == 4
        assert a["conditions"][0]["cumulative_true"] == 4  # the funnel ends at the selected sessions
        assert a["conditions"][0]["true"] == 5  # three-valued truth of the `any` itself: session 1 is true, but not checked


def test_an_all_with_every_part_known_is_unchanged(store):
    for a in _both(store, [GAP_UP, UP_AT_10], {"type": "count"}):
        assert a["selected"] == [ISO[4], ISO[7]] and a["not_evaluable"] == ISO[:4]
