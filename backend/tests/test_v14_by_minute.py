"""V14: a study that needs prices by the minute can count only the days since these begin. With daily prices since 1993 and minutes since 2016 the page of the first
question of the app was headed "29 Jan 1993 to 4 Dec 2026, 8,521 trading days" above a count of 2,739. The view says from when it counts, and tells a day whose
outcome is still to come from one that lacks a price for good.

HAND-BUILT SYNTHETIC FIXTURE (not market data): SPY daily prices from 2024-05-01, minute bars from 2024-06-24 to 2024-07-10; 2024-07-03 closes at 13:00."""
from __future__ import annotations

import json
from datetime import date

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.plan import follow
from strata.plan import insight as I
from strata.plan import library as L
from strata.plan import recheck, study
from strata.plan import toolkit as T
from strata.plan.worker import Inline
from tests.helpers import UTC, make_store, minutes_to_daily

FIRST, SINCE, LAST = date(2024, 5, 1), date(2024, 6, 24), date(2024, 7, 10)
CANDLE = {"type": "change", "from": "open", "to": "09:35"}
REST = {"type": "change", "from": "09:35", "to": "close"}
SAME = {"type": "compare", "left": {"type": "math", "op": "multiply", "of": [CANDLE, REST]}, "op": ">", "right": 0}


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """run(measure, **plan): the record as it is stored and read again."""
    tmp = tmp_path_factory.mktemp("by_minute")
    st = make_store(tmp, "SPY", settlement="physical", exercise="american")
    rows, kept, price = [], [], 100.0
    for k, d in enumerate(cal.trading_days(FIRST, LAST)):
        opens = int(cal.session_bounds(d)[0].timestamp())
        for i in range(cal.session_minutes(d)):
            step = 0.02 * (1 if (k * 7 + i // 5) % 3 else -1.7)
            row = (opens + 60 * i, price, max(price, price + step), min(price, price + step), price + step, 1000.0)
            rows.append(row)
            if d >= SINCE:
                kept.append(row)
            price += step

    def frame(rs):
        return pl.DataFrame(rs, schema=["ts", "open", "high", "low", "close", "volume"], orient="row").with_columns(
            pl.from_epoch("ts", time_unit="s").dt.replace_time_zone(UTC).cast(pl.Datetime("us", UTC)))
    st.write_minutes("SPY", frame(kept))
    st.write_daily("SPY", minutes_to_daily(frame(rows)))
    kit = T.Toolkit(store=st, results=tmp / "plan_results", runner=Inline(st.root), db_path=tmp / "app.db", runs_dir=tmp / "results", origin={"via": "website", "conversation": None})

    def go(measure, **plan):
        out = kit.call("run_study", {"plan": {"kind": "study", "symbol": "SPY", "measure": measure, **plan}})
        assert out.get("result_id"), out
        return json.loads((tmp / "plan_results" / f"{out['result_id']}.json").read_text())
    yield go
    study.clear_cache()
    recheck.clear_cache()


def often(left, right, op=">"):
    return {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "price", "at": left} if isinstance(left, str) else left, "op": op,
                                             "right": {"type": "price", "at": right} if isinstance(right, str) else right}}


def test_what_needs_minutes_rests_on_the_days_since_they_begin(run):
    rec = run({"type": "frequency", "outcome": SAME}, where=[{"type": "compare", "left": {"type": "price", "at": "09:35"}, "op": "!=", "right": {"type": "price", "at": "open"}}])
    days = len(cal.trading_days(SINCE, LAST))
    assert rec["status"] == "confirmed" and rec["sessions"]["first"] == "2024-05-01" and rec["sessions"]["in_period"] > days
    assert I.by_minute(rec) == {"since": "2024-06-24", "days": days, "selected": days, "unjudged": 0}
    assert L._tested(rec) == ["2024-06-24", "2024-07-10"] and (follow.past(rec)["first"], follow.past(rec)["sessions"]) == ("2024-06-24", days)
    fig = I.study_measures(rec)[0]["figure"]
    assert (fig["n"], fig["no_outcome"], fig["not_yet"]) == (days, 0, 0)


def test_an_early_close_has_no_price_in_the_afternoon_and_never_will(run):
    rec = run(often("close", "15:00"))
    fig, by_min = I.study_measures(rec)[0]["figure"], I.by_minute(rec)
    assert (fig["no_outcome"], fig["not_yet"]) == (1, 0) and fig["n"] == by_min["days"] - 1
    assert rec["figures"]["measure"]["outcome_unknown"] > 1, "the record itself keeps every day it could not tell"


def test_a_condition_on_daily_prices_and_an_outcome_by_the_minute(run):
    rec = run(often("10:00", "open"), where=[{"type": "compare", "left": {"type": "price", "at": "close", "day": -1}, "op": ">", "right": {"type": "price", "at": "open", "day": -1}}])
    by_min = I.by_minute(rec)
    assert rec["status"] == "confirmed", rec["headline"]
    assert by_min["since"] == "2024-06-24" and by_min["selected"] == I.study_measures(rec)[0]["figure"]["n"] < rec["selected"]


def test_a_question_on_daily_prices_counts_its_whole_period(run):
    rec = run(often({"type": "price", "at": "close", "day": 1}, "close"))
    fig = I.study_measures(rec)[0]["figure"]
    assert I.by_minute(rec) is None and L._tested(rec) == ["2024-05-01", "2024-07-10"]
    assert (fig["no_outcome"], fig["not_yet"]) == (1, 1), "the day after the last one stored is still to come"


def test_a_rule_that_counts_earlier_days_as_well_keeps_the_whole_period(run):
    rec = run({"type": "statistics", "value": {"type": "change", "from": "open", "to": "close"}}, more_measures=[often("10:00", "open")])
    assert I.by_minute(rec) is None, "its first figure counts the days since May"
    assert [m["figure"]["n"] for m in I.study_measures(rec)][0] == rec["sessions"]["in_period"]


def test_minutes_for_the_whole_period_need_no_remark(run):
    rec = run(often("10:00", "open"), period={"start": "2024-06-24", "end": "2024-07-10"})
    assert I.by_minute(rec) is None and L._tested(rec) == ["2024-06-24", "2024-07-10"]
