"""V12, the plan layer of the execution convention (engine 7.1.0): which prices a plan is tested on, read from the store's
option-bar index (section 7); the coverage block and check (section 1); the explicit early-close policy (section 5); and the
identity of every plan stored before V12 (the new field is left out of the JSON when it is not given)."""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import polars as pl
import pytest
from pydantic import TypeAdapter
from zoneinfo import ZoneInfo

from strata.data.providers import sources as SRC
from strata.plan import backtest as B, prices as P, schema as S, validate as V
from strata.plan.result import plan_json
from strata.plan.validate import PlanError
from tests.test_v11_backtest import CALL, DAYS, FREE, make_store, plan, skipped, stub_audit
from tests.test_v11_posteval_plan import AFTER, MON, PUT, SHORT, short_session_store


NY = ZoneInfo("America/New_York")


@pytest.fixture
def store(tmp_path):
    return make_store(tmp_path / "market")


def _unindex(st, d: date, occ: str) -> None:
    """Take one (session, contract) pair out of the store's option-bar index, its bars left in place: a pair never downloaded."""
    ip = st.dataset_dir(st.option_dataset("SPY", "trade", res="1m")) / "index.parquet"
    idx = pl.read_parquet(ip)
    idx.filter(~((pl.col("date") == d) & (pl.col("occ") == occ))).write_parquet(ip)


# ----------------------------------------------------------------------------- section 7: the prices, from the index
def test_auto_at_the_close_uses_the_intraday_trades_when_the_index_holds_the_expiration(store):
    at_close = dict(entry={"at": ["close"]}, exits={"time": "close", "sessions_later": 1})
    mode, why = P.price_mode(plan([{**CALL, "expiration": {"days": 3}}], **at_close), store)
    assert mode == "intraday" and "stored on 4 of the period's 4 sessions that could have them" in why
    assert "no end-of-day option quotes are stored for the period" in why
    # the store holds expirations 0 to 8 days out: one 30 days out is on no session, so the end-of-day quotes are chosen
    mode, why = P.price_mode(plan([{**CALL, "expiration": {"days": 30}}], **at_close), store)
    assert mode == "end_of_day" and "no recorded intraday trade" in why


def _index_far(st, days: list[date], exp: date) -> None:
    """Add to the store's option-bar index, on `days`, the rows of one more expiration (copies of each session's own rows
    with the expiration changed): an expiration the index holds on those sessions and on no other."""
    ip = st.dataset_dir(st.option_dataset("SPY", "trade", res="1m")) / "index.parquet"
    idx = pl.read_parquet(ip)
    one = idx.filter(pl.col("date").is_in(days)).unique(subset=["date", "strike", "right"], keep="first")
    far = one.with_columns(pl.lit(exp).cast(idx.schema["expiration"]).alias("expiration"),
                           pl.struct("strike", "right").map_elements(lambda r: SRC.occ_symbol("SPY", exp, r["right"], r["strike"]), return_dtype=pl.Utf8).alias("occ"))
    pl.concat([idx, far.select(idx.columns)]).write_parquet(ip)


def _far(d: date) -> date:
    """The day 30 days after a session (a trading day for every session these tests index it on)."""
    from datetime import timedelta
    return d + timedelta(days=30)


def test_auto_at_the_close_uses_the_quotes_when_the_trades_of_the_expiration_are_on_a_few_sessions_only(store):
    """The trades of a far expiration stored on a few sessions would price those few and skip the rest. Under "auto" an
    all-at-the-close plan uses the trades only when the index holds its expirations on at least half of the period's sessions
    that could have them, or on at least as many sessions as end-of-day quotes are stored for in the period."""
    from tests.test_v11_backtest import EOD_EXP, eod_quotes
    at_close = dict(entry={"at": ["close"]}, exits={"time": "close", "sessions_later": 1})
    p = plan([{**CALL, "expiration": {"days": 30}}], **at_close)
    # 2024-04-26 is 30 days after 03-27 and 29 after 03-28, whose 30th day is a Saturday: the nearest a contract can be
    _index_far(store, DAYS[2:4], EOD_EXP)                     # the far expiration on 2 of the 9 sessions
    assert P.served_sessions(p, P.stored(store, "SPY"), None, None) == (2, len(DAYS))
    # with no end-of-day quotes stored, the trades are the only recorded prices there are, and the reason says so with the counts
    mode, why = P.price_mode(p, store)
    assert mode == "intraday"
    assert f"stored on only 2 of the period's {len(DAYS)} sessions that could have them" in why and "no end-of-day option quotes are stored for the period" in why
    eod_quotes(store)
    mode, why = P.price_mode(p, store)
    assert mode == "end_of_day"
    assert f"on only 2 of the period's {len(DAYS)} sessions that could have them" in why
    assert f"end-of-day option quotes are stored for {len(DAYS)} sessions of the period" in why and "every session" not in why
    # a period of two sessions, both with the expiration: the trades again
    late = plan([{**CALL, "expiration": {"days": 30}}], period={"start": "2024-03-27", "end": "2024-03-28"}, **at_close)
    mode, why = P.price_mode(late, store)
    assert mode == "intraday" and "stored on 2 of the period's 2 sessions that could have them" in why
    # on at least half of the sessions the trades are used
    for d in DAYS[:2] + DAYS[4:5]:
        _index_far(store, [d], _far(d))                       # now on 5 of the 9
    assert P.served_sessions(p, P.stored(store, "SPY"), None, None) == (5, len(DAYS))
    mode, why = P.price_mode(p, store)
    assert mode == "intraday" and f"stored on 5 of the period's {len(DAYS)} sessions that could have them" in why
    # a plan that names its prices is never moved
    assert P.price_mode(plan([{**CALL, "expiration": {"days": 30}}], prices="intraday", **at_close), store)[0] == "intraday"
    # An expiration EXACTLY 3 days out exists on 4 of these 9 sessions only (from a Wednesday it would end on a Saturday, and
    # 2024-03-29 is Good Friday). The index holds it on all 4, so the trades are used: the sessions that cannot have such a
    # contract are not counted against them.
    near = plan([{**CALL, "expiration": {"days": 3}}], **at_close)
    assert P.served_sessions(near, P.stored(store, "SPY"), None, None) == (4, 4)
    assert P.price_mode(near, store)[0] == "intraday"


def _quotes_on(st, days: list[date]) -> None:
    """End-of-day quotes of the far expiration on `days` only (the fixture's own writer, cut to those sessions)."""
    import tests.test_v11_backtest as T
    keep = T.DAYS
    try:
        T.DAYS = list(days)
        T.eod_quotes(st)
    finally:
        T.DAYS = keep


def test_auto_at_the_close_counts_the_quotes_of_the_period_and_never_takes_a_sliver_of_them(store):
    """The quotes are judged over the plan's own period: stored on fewer sessions of it than the trades hold the expiration
    on, they are not chosen (they used to be whenever one quote session lay in the period), and quotes stored only outside
    the period count for nothing."""
    at_close = dict(entry={"at": ["close"]}, exits={"time": "close", "sessions_later": 1})
    p = plan([{**CALL, "expiration": {"days": 30}}], **at_close)
    for d in DAYS[:3]:
        _index_far(store, [d], _far(d))                       # the far expiration on 3 of the 9 sessions: under half
    assert P.served_sessions(p, P.stored(store, "SPY"), None, None) == (3, len(DAYS))
    _quotes_on(store, DAYS[:1])                                # quotes on one session of the period
    assert P.quote_sessions(store, p) == 1
    mode, why = P.price_mode(p, store)
    assert mode == "intraday" and "end-of-day option quotes are stored for 1 session of the period, which is no more" in why
    assert f"on only 3 of the period's {len(DAYS)} sessions" in why
    # quotes stored outside the plan's period are not counted (the period's own sessions decide)
    later = plan([{**CALL, "expiration": {"days": 30}}], period={"start": DAYS[1].isoformat()}, **at_close)
    assert P.quote_sessions(store, later) == 0
    mode, why = P.price_mode(later, store)
    assert mode == "intraday" and "no end-of-day option quotes are stored for the period" in why and "on only 2 of the period's 8 sessions" in why
    # with quotes on more sessions of the period than the trades hold, the quotes are used, and the reason gives both counts
    _quotes_on(store, DAYS[:4])
    mode, why = P.price_mode(p, store)
    assert mode == "end_of_day" and "end-of-day option quotes are stored for 4 sessions of the period" in why and "on only 3 of" in why


def test_a_plan_of_several_positions_counts_a_session_only_when_every_position_is_held(store):
    """A plan of a 0-day position and a 30-day position is priced whole only where the index holds both; where it holds one
    of them the other's moments would give no trade."""
    at_close = dict(entry={"at": ["close"]}, exits={"hold_to_expiration": True})
    both = plan(positions=[{"label": "near", "legs": [CALL]}, {"label": "far", "legs": [{**CALL, "expiration": {"days": 30}}]}], **at_close)
    _index_far(store, DAYS[:1], _far(DAYS[0]))
    st = P.stored(store, "SPY")
    assert P.served_counts(both, st, None, None) == (len(DAYS), 1, len(DAYS))
    assert P.served_sessions(both, st, None, None) == (1, len(DAYS)) and P.served_somewhere(both, st, None, None)


def test_auto_at_the_close_counts_the_plans_own_sessions_not_those_the_index_has_rows_for(store):
    """The share is the plan's own: a session of the period that the index has no row for counts as one the trades do not
    hold. The trades stored on the last 2 of the period's 9 sessions, the quotes on all 9: the quotes are used (the count used
    to be over the 2 sessions the index covered, which gave the trades and cut the test to those 2 sessions)."""
    from tests.test_v11_backtest import eod_quotes
    eod_quotes(store)
    ip = store.dataset_dir(store.option_dataset("SPY", "trade", res="1m")) / "index.parquet"
    pl.read_parquet(ip).filter(pl.col("date").is_in(DAYS[-2:])).write_parquet(ip)
    _index_far(store, DAYS[-2:], date(2024, 5, 3))
    p = plan([{**CALL, "expiration": {"days": 29}}], entry={"at": ["close"], "max_open": 1}, exits={"time": "close", "sessions_later": 1},
             period={"start": DAYS[0].isoformat(), "end": DAYS[-1].isoformat()})
    st = P.stored(store, "SPY")
    assert P.served_counts(p, st, p.period.start, p.period.end) == (2, 2, 2)  # over the sessions the index covers, as scope reads it
    days = P.auto_sessions(p, st, B.option_sessions(store, "SPY", "end_of_day")[1])
    assert days == DAYS and P.served_counts(p, st, None, None, days) == (2, 2, len(DAYS))
    mode, why = P.price_mode(p, store)
    assert mode == "end_of_day"
    assert f"stored on only 2 of the period's {len(DAYS)} sessions that could have them" in why
    assert f"end-of-day option quotes are stored for {len(DAYS)} sessions of the period" in why
    cov = B._coverage(p, store)
    assert (cov["mode"], cov["start"], cov["end"], cov["note"]) == ("end_of_day", DAYS[0], DAYS[-1], None)


def test_auto_with_an_exit_on_the_underlyings_move_uses_the_intraday_trades_and_is_not_refused(store):
    """An exit on the underlying's move is looked at every minute of the session, which only the recorded intraday trades can
    price: "auto" uses them however the trades and quotes are stored (it used to count it as a plan at the close, choose the
    quotes, and then refuse it for that exit)."""
    from tests.test_v11_backtest import EOD_EXP, eod_quotes
    eod_quotes(store)
    _index_far(store, DAYS[2:4], EOD_EXP)                     # the far expiration on 2 of the 9 sessions, the quotes on all 9
    for exits in ({"hold_to_expiration": True, "underlying_up": 1.0}, {"time": "close", "sessions_later": 1, "underlying_down": 1.0}):
        p = plan([{**CALL, "expiration": {"days": 30}}], entry={"at": ["close"], "max_open": 1}, exits=exits)
        mode, why = P.price_mode(p, store)
        assert mode == "intraday" and "during the session" in why
        assert B.refusals(p, store) == []
        # without the underlying rule the same plan is at the close, and the counts send it to the quotes
        q = plan([{**CALL, "expiration": {"days": 30}}], entry={"at": ["close"], "max_open": 1},
                 exits={k: v for k, v in exits.items() if not k.startswith("underlying")})
        assert P.price_mode(q, store)[0] == "end_of_day"


def test_a_moment_whose_expiration_had_not_traded_by_the_entry_is_skipped_and_the_rest_confirmed(tmp_path):
    """The index holds the expiration the plan asks for (8 days out, the nearest) on Monday 2024-03-25, but none of its contracts
    had traded by the 10:00 entry (they trade later that day): the engine takes another stored expiration. That moment is
    skipped with its reason and the engine is run again; the rest of the result stands (the whole result used to be withheld)."""
    from datetime import timedelta
    mon = DAYS[0]
    st = make_store(tmp_path / "m", drop_exp=lambda d, e, m: d == mon and e == mon + timedelta(days=8) and m == 600)
    p = plan([{**CALL, "expiration": {"days": 8}}], exits={"time": "15:55"})
    rec = B.run(p, st, auditor=stub_audit)
    assert rec["status"] == "confirmed"
    s = skipped(rec)
    assert s[B.NOT_TRADED_BY_ENTRY]["examples"] == [mon.isoformat()] and s[B.NOT_TRADED_BY_ENTRY]["count"] == 1
    assert rec["entries"]["moments"] == len(DAYS) and rec["entries"]["trades"] == len(DAYS) - 1
    assert mon.isoformat() not in {t["entry_date"] for t in rec["_trades"]}
    check = {c["name"]: c for c in rec["check"]["checks"]}
    assert check["every leg's expiration is the one the plan asks for"]["ok"] and check["every leg's expiration is the one the plan asks for"]["checked"] == len(DAYS) - 1
    assert check["every entry moment is a trade or skipped with a reason"]["ok"]
    assert B.other_expirations(p, rec["_trades"], P.stored(st, "SPY"))[1] == []


def test_a_leg_is_held_only_by_the_expiration_it_asks_for_never_by_the_nearest_stored_one():
    """The trades are stored selectively, so the stored expiration nearest the days asked is not known to be the nearest listed
    one. It counts only when no trading day lies nearer to the days asked (it used to count inside the engine's tolerance of
    6 days, which put a leg asking for 10 days on a 7-day contract)."""
    mon, thu, fri = date(2024, 3, 25), date(2024, 4, 4), date(2024, 4, 5)
    week = frozenset(range(8))
    assert P.taken(week, 10, "nearest", mon) is None and not P.leg_served(week, 10, "nearest", mon)   # 8, 9 and 10 days out are trading days
    assert P.taken(week | {10}, 10, "nearest", mon) == 10
    assert P.taken(frozenset({0, 2}), 1, "nearest", mon) is None                                          # Tuesday is a trading day
    # from Thursday 2024-04-04 the 9th day is a Saturday: the Friday before it is as near as a contract can be
    assert P.taken(frozenset({0, 8}), 9, "nearest", thu) == 8
    # from Friday the 9th day is a Sunday, and the Monday after it is nearer than the Friday before
    assert P.taken(frozenset({0, 7}), 9, "nearest", fri) is None and P.taken(frozenset({0, 7, 10}), 9, "nearest", fri) == 10
    # a tie goes to the longer one, as in the engine: from Monday 2024-03-25 the 5th day is a Saturday, Good Friday is closed,
    # and Thursday (3) and the next Monday (7) are equally near
    assert P.taken(frozenset({3, 7}), 5, "nearest", mon) == 7 and P.taken(frozenset({3}), 5, "nearest", mon) is None
    # the first on or after, the last on or before: no trading day may lie between the days asked and the stored one
    wed = date(2024, 3, 27)
    assert P.taken(frozenset({0, 5}), 2, "at_least", wed) == 5       # Good Friday, Saturday, Sunday
    assert P.taken(frozenset({0, 5}), 1, "at_least", wed) is None    # Thursday is a trading day
    assert P.taken(frozenset({0, 1}), 4, "at_most", wed) == 1 and P.taken(frozenset({0}), 4, "at_most", wed) is None
    assert P.taken(frozenset({33}), 30, "at_least", mon) is None and P.taken(frozenset({30}), 30, "at_least", mon) == 30
    assert P.taken(frozenset(), 0, "exact", mon) is None and P.taken(frozenset({0, 1}), 1, "exact", mon) == 1


def test_a_moment_whose_nearest_stored_expiration_is_another_contract_is_skipped_and_never_traded(store):
    """A leg asking for the expiration nearest 9 days out, during the session: the store holds expirations up to 8 days out.
    Where the 9th day is a trading day the 8-day contract is another contract than the plan's, and the moment gives no trade
    (the engine alone would have taken it); from a Thursday the 9th day is a Saturday and the Friday before is the nearest."""
    p = plan([{**CALL, "expiration": {"days": 9}}], exits={"time": "15:55"})
    rec = B.run(p, store, auditor=stub_audit)
    s = skipped(rec)
    why = "no option trades are stored for an expiration 9 days out on this session"
    assert why in s and s[why]["count"] == 7
    trades = rec["_trades"]
    assert sorted(t["entry_date"] for t in trades) == ["2024-03-28", "2024-04-04"]
    assert all((date.fromisoformat(t["legs"][0]["expiration"]) - date.fromisoformat(t["entry_date"])).days == 8 for t in trades)
    check = {c["name"]: c for c in rec["check"]["checks"]}
    assert check["every leg's expiration is the one the plan asks for"]["ok"] and check["every leg's expiration is the one the plan asks for"]["checked"] == 2
    assert check["every entry moment is a trade or skipped with a reason"]["ok"] and rec["status"] == "confirmed"
    assert any("the store holds no option trades of the expiration the plan asks for" in n for n in rec["notes"])
    # the read-back expects the same moments in the configuration, read from the same store
    mo = B.moments(p, store)["moments"]
    assert B.read_back(p, B.compile(p, mo, store), mo, store) == []
    # a leg filled with another stored expiration than the rule gives fails the check
    t = json.loads(json.dumps(trades[0]))
    t["legs"][0]["expiration"] = "2024-04-04"
    n, other = B.other_expirations(p, [t], P.stored(store, "SPY"))
    assert n == 1 and len(other) == 1 and "expires 7 days out; the plan's rule gives 8 days out" in other[0]


def test_an_expiration_dated_on_a_closed_day_is_refused_with_the_reason(store):
    p = plan([{**CALL, "expiration": {"date": "2024-03-29"}}])       # Good Friday
    [x] = [r for r in B.refusals(p, store) if r.path == "legs[0].expiration"]
    assert "2024-03-29 is not a trading day" in x.message and "2024-03-28" in x.message
    assert not [r for r in B.refusals(plan([{**CALL, "expiration": {"date": "2024-03-28"}}]), store) if r.path == "legs[0].expiration"]


def test_auto_during_the_session_is_the_intraday_trades_whatever_the_days_and_reads_no_store():
    class NoStore:
        def __getattr__(self, name):
            raise AssertionError(f"the store was read ({name})")
    p = plan([{**CALL, "expiration": {"days": 45}}], exits={"time": "15:55"})
    assert P.price_mode(p, NoStore())[0] == "intraday"


def test_no_expiration_is_refused_for_its_number_of_days_by_the_static_check():
    for prices in ("auto", "intraday"):
        p = plan([{**CALL, "expiration": {"days": 30}}], prices=prices)
        assert V.check(p) == []


def test_a_plan_whose_expiration_is_on_no_stored_session_is_refused_with_what_is_stored(store):
    p = plan([{**CALL, "expiration": {"days": 30}}])
    with pytest.raises(PlanError) as e:
        B.run(p, store, auditor=stub_audit)
    msg = str(e.value)
    assert "expirations 0 to 8 days out" in msg and "stored from 2024-03-25" in msg
    assert "leg 'c'" in msg and "can be collected" in msg and "strata download testfeed option_trades SPY --max-dte <days>" in msg
    assert e.value.problems[0].path == "legs[0].expiration"
    assert "7 days" not in msg


def test_an_exact_expiration_on_a_closed_day_is_no_contract_not_a_gap_in_the_store(store):
    # 3 days exactly: Monday -> Thursday is stored; Tuesday -> Good Friday is not a session, so no contract can end on it. The
    # calendar decided that, not what was downloaded: the reason is "no contract with that expiration", and the note about
    # sessions the store does not hold leaves it out (it used to say the store held no trades of that expiration)
    rec = B.run(plan([{**CALL, "expiration": {"days": 3}}], period={"start": "2024-03-25", "end": "2024-03-26"}), store, auditor=stub_audit)
    s = skipped(rec)
    assert s["no contract with that expiration"]["examples"] == ["2024-03-26"]
    assert not any(r.startswith("no option trades are stored") for r in s)
    assert not any("decided by what was downloaded" in n for n in rec["notes"])
    assert rec["entries"]["moments"] == rec["entries"]["trades"] + sum(x["count"] for x in rec["entries"]["skipped"])
    # the same for a weekend: 5 days exactly from a Monday or a Tuesday is a Saturday or a Sunday
    rec = B.run(plan([{**CALL, "expiration": {"days": 5}}], exits={"time": "15:55"}), store, auditor=stub_audit)
    s = skipped(rec)
    assert s["no contract with that expiration"]["examples"] == ["2024-03-25", "2024-03-26", "2024-04-01", "2024-04-02"]
    assert not any(r.startswith("no option trades are stored") for r in s) and not any("decided by what was downloaded" in n for n in rec["notes"])
    assert B.index_reason(plan([{**CALL, "expiration": {"days": 5}}]), P.stored(store, "SPY"), "the position", date(2024, 4, 1)) is None


def test_the_reach_of_the_index_in_words(store):
    st = P.stored(store, "SPY")
    assert P.reach_words(st).startswith("the recorded one-minute option trades of SPY are of expirations 0 to ")
    assert "stored from 2024-03-25" in P.reach_words(st)
    mon = DAYS[0]
    assert P.leg_served(frozenset({0, 1, 2}), 1, "exact", mon) and not P.leg_served(frozenset({0, 2}), 1, "exact", mon)
    assert not P.leg_served(frozenset({0, 1}), 30, "at_least", mon) and P.leg_served(frozenset({30}), 30, "at_least", mon)
    # expirations outside the usual range are said as the runs they are, never as one span from the first to the last
    assert P._runs([8, 9, 10, 23, 24, 87]) == "8 to 10, 23 to 24 and 87 days" and P._runs([1]) == "1 day" and P._runs([3, 4]) == "3 to 4 days"
    for d in DAYS[:1]:
        _index_far(store, [d], _far(d))
        _index_far(store, [d], date(2024, 6, 21))
    st = P.stored(store, "SPY")
    assert P.reach_brief(st) == "expirations 0 to 8 days out (from 2024-03-25); 30 and 88 days out on 1 session only"
    assert "other expirations (30 and 88 days out) only on 1 session" in P.reach_words(st)


def test_the_usual_expirations_are_said_as_runs_never_as_one_span_over_days_not_stored(tmp_path):
    # 0 to 8 days on every session, and one expiration about 30 days out on every session (28 or 30 days, by the weekday): all
    # usual, and 9 to 27 and 29 days are not stored (both used to be said as "0 to 30 days out")
    from datetime import timedelta
    st = make_store(tmp_path / "m")
    for d in DAYS:
        _index_far(st, [d], d + timedelta(days=30) if (d + timedelta(days=30)).weekday() < 5 else d + timedelta(days=28))
    s = P.stored(st, "SPY")
    assert P.reach_words(s) == "the recorded one-minute option trades of SPY are of expirations 0 to 8, 28 and 30 days out, stored from 2024-03-25"
    assert P.reach_brief(s) == "expirations 0 to 8, 28 and 30 days out (from 2024-03-25)"


# ----------------------------------------------------------------------------- section 1: coverage
LEG2 = {**CALL, "expiration": {"sessions": 2}}  # the 500 call expiring on the Wednesday


def _held_a_session(**kw):
    return plan([LEG2], entry={"at": ["10:00"], "max_open": 1}, exits={"time": "10:30", "sessions_later": 1},
                period={"start": DAYS[0].isoformat(), "end": DAYS[0].isoformat()}, **kw)


def test_with_every_pair_stored_the_coverage_block_is_written_with_zeros_and_the_check_passes(store):
    rec = B.run(_held_a_session(), store, auditor=stub_audit)
    assert rec["status"] == "confirmed"
    assert rec["coverage"] == {"pairs_needed": 2, "pairs_missing": 0, "trades_affected": 0, "missing": [], "truncated": False,
                               "entries_strike_not_stored": 0}  # V13: the moments skipped because their strike was never downloaded
    c = next(c for c in rec["check"]["checks"] if c["name"] == "coverage")
    assert c["ok"] and c["detail"] == "every one of the 2 contract-days these trades were held through is in the store's index"


def test_a_pair_never_downloaded_withholds_the_result_and_says_which(store):
    mon, tue, wed = DAYS[0], DAYS[1], DAYS[2]
    occ = SRC.occ_symbol("SPY", wed, "C", 500.0)
    _unindex(store, tue, occ)
    rec = B.run(_held_a_session(), store, auditor=stub_audit)
    assert rec["status"] == "withheld" and not rec["figures"]
    assert rec["coverage"] == {"pairs_needed": 2, "pairs_missing": 1, "trades_affected": 1, "missing": [[tue.isoformat(), occ]], "truncated": False,
                               "entries_strike_not_stored": 0}
    [c] = [c for c in rec["check"]["checks"] if not c["ok"]]
    assert c["name"] == "coverage"
    assert c["detail"] == "1 contract-day that these trades were held through is not stored, so their exits cannot be judged: fetch them and run again"
    assert rec["headline"].startswith("Withheld: 1 contract-day that these trades were held through is not stored (never downloaded)")
    assert "Fetch them and run the plan again" in rec["headline"]
    assert rec["notes"][0].startswith("Some contract-days these trades were held through were never downloaded")


def test_a_result_withheld_for_missing_prices_is_handed_over_with_the_way_out(store):
    """What an assistant is given for such a result (strata.plan.toolkit): the reason once, in words, although two failed
    checks share the name; how many prices are missing and which come first; and what the user can do about it."""
    from strata.plan import result as RS, toolkit as T
    tue, wed = DAYS[1], DAYS[2]
    occ = SRC.occ_symbol("SPY", wed, "C", 500.0)
    _unindex(store, tue, occ)
    rec = B.run(_held_a_session(), store, auditor=stub_audit)
    rec["result_id"] = "0123456789ab"
    # the audit's own count of the same gap is a second failed check of the same name
    rec["check"]["checks"].append({"name": "coverage", "ok": False, "checked": 1, "failed": 1, "detail": "its own count", "examples": []})
    words = "the recorded prices of 1 contract-day (one option contract on one trading day) were never downloaded; 1 trade was held through it"
    assert RS.withheld_reasons(rec) == [{"name": "coverage", "in_words": words}]
    b = T._withheld_brief(rec)
    assert b["check"]["failed"] == [{"name": "coverage", "in_words": words}]
    assert b["missing_prices"] == {"contract_days": 1, "trades_held_through_them": 1, "first": [f"{tue.isoformat()} {occ}"],
                                   "what_a_contract_day_is": "one option contract on one trading day"}
    assert b["next"].startswith(T.WITHHELD_NEXT) and "strata fill-result 0123456789ab" in b["next"] and "theoretical price" in b["next"]
    assert T._batch_item(rec)["headline"] == T.BATCH_WITHHELD_MISSING and not any(ch.isdigit() for ch in T.BATCH_WITHHELD_MISSING)
    # a backtest withheld for anything else keeps the general words and has no such block
    other = {**rec, "coverage": {**rec["coverage"], "pairs_missing": 0, "trades_affected": 0, "missing": []},
             "check": {**rec["check"], "checks": [{"name": "exits", "ok": False, "checked": 4, "failed": 1}]}}
    b = T._withheld_brief(other)
    assert "missing_prices" not in b and b["next"] == T.WITHHELD_NEXT and T._batch_item(other)["headline"] == T.BATCH_WITHHELD


def test_the_audit_is_handed_the_coverage_block_to_compare(store):
    seen = {}

    def auditor(plan, trades, moments, store=None, prices="intraday", unresolved=None, coverage=None):
        seen["coverage"] = coverage
        return stub_audit(plan, trades, moments, store, prices)
    rec = B.run(_held_a_session(), store, auditor=auditor)
    assert seen["coverage"] == rec["coverage"]


def test_there_is_no_coverage_block_on_end_of_day_quotes(tmp_path):
    from tests.test_v11_backtest import EOD_EXP, eod_quotes
    st = make_store(tmp_path / "m")
    eod_quotes(st)
    p = plan([{**CALL, "expiration": {"date": EOD_EXP.isoformat()}}], entry={"at": ["close"], "max_open": 2}, exits={"time": "close", "sessions_later": 1}, prices="end_of_day",
             period={"start": DAYS[0].isoformat(), "end": DAYS[2].isoformat()})
    rec = B.run(p, st, auditor=lambda *a, **k: stub_audit(*a[:3], **{x: k[x] for x in ("store", "prices") if x in k}))
    assert "coverage" not in rec and not any(c["name"] == "coverage" for c in rec["check"]["checks"])


# ----------------------------------------------------------------------------- section 5: early closes
def _ec(exits, policy=None, where=None, at=("10:00",)):
    d = {"kind": "backtest", "symbol": "SPY", "legs": [PUT], "entry": {"at": list(at), "max_open": 3}, "exits": exits, "costs": FREE,
         "period": {"start": MON.isoformat(), "end": AFTER.isoformat()}}
    if where:
        d["entry"]["where"] = where
    if policy:
        d["early_close"] = policy
    return S.Backtest.model_validate(d)


@pytest.fixture
def short(tmp_path):
    pytest.importorskip("strata.plan.audit")
    return short_session_store(tmp_path / "short")


SAME_DAY = {"time": "15:45"}  # does not exist on 2024-07-03, which closes at 13:00
LATER = {"time": "15:45", "sessions_later": 2}  # from Monday 2024-07-01: the exit session is 2024-07-03
MONDAYS = [{"type": "weekday", "days": ["mon"]}]


def test_keep_times_is_the_default_and_opens_no_position_whose_exit_time_does_not_exist(short):
    for policy in (None, "keep_times"):
        rec = B.run(_ec(SAME_DAY, policy), short)  # the real compiler, engine and audit
        assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
        assert [t["entry_date"] for t in rec["_trades"]] == ["2024-07-01", "2024-07-02", "2024-07-05"]
        default = ", the default" if policy is None else ""
        assert skipped(rec)[f'the exit time does not exist on the exit session, which closes early, at 13:00 (the plan\'s early-close policy is "keep_times"{default})']["examples"] == [SHORT.isoformat()]
        assert rec["early_closes"] == {"policy": "keep_times", "sessions_in_period": 1, "entries_not_taken": 1, "exits_moved_to_close": 0}


def test_skip_day_opens_nothing_on_an_early_close_nor_anything_planned_to_close_on_one(short):
    rec = B.run(_ec(SAME_DAY, "skip_day"), short)
    assert rec["status"] == "confirmed" and SHORT.isoformat() not in {t["entry_date"] for t in rec["_trades"]}
    assert skipped(rec)['the session closes early, at 13:00, and the plan\'s early-close policy "skip_day" opens no position on such a session']["count"] == 1
    assert rec["early_closes"] == {"policy": "skip_day", "sessions_in_period": 1, "entries_not_taken": 1, "exits_moved_to_close": 0}
    rec = B.run(_ec(LATER, "skip_day", MONDAYS), short)
    assert rec["status"] == "empty" and not rec["_trades"]
    assert skipped(rec)['the planned exit session closes early, at 13:00, and the plan\'s early-close policy "skip_day" opens no position that is planned '
                        'to close on such a session']["examples"] == [MON.isoformat()]


@pytest.mark.parametrize("exits,where,entered", [(SAME_DAY, None, SHORT), (LATER, MONDAYS, MON)])
def test_exit_at_close_opens_the_position_and_decides_its_exit_at_that_sessions_close(short, exits, where, entered):
    p = _ec(exits, "exit_at_close", where)
    rec = B.run(p, short)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    t = next(t for t in rec["_trades"] if t["entry_date"] == entered.isoformat())
    assert t["exit_time"].startswith(f"{SHORT.isoformat()}T13:00")
    assert t["exit_requested_ts"] == int(datetime.fromisoformat(t["exit_time"]).timestamp())  # T is the close itself
    assert rec["early_closes"] == {"policy": "exit_at_close", "sessions_in_period": 1, "entries_not_taken": 0, "exits_moved_to_close": 1}
    assert not [s for s in rec["entries"]["skipped"] if "early" in s["reason"]]
    # the compiled clock reads "at the time, or at the session's close when that comes first", and reads back as the plan
    mo = B.moments(p, short)["moments"]
    cfg = B.compile(p, mo, short)
    [leaf] = cfg["strategies"][0]["exits"]["custom"]["children"]
    assert "(time >= 945 or minutes_to_close <= 0)" in leaf["params"]["expr"]
    assert B.read_back(p, cfg, mo) == []
    # the same configuration is not the plan without the policy
    q = _ec(exits, None, where)
    assert B.read_back(q, cfg, B.moments(q, short)["moments"]) != []


def test_an_exit_time_that_exists_on_the_early_close_is_not_moved(short):
    for policy in (None, "exit_at_close"):
        rec = B.run(_ec({"time": "12:30"}, policy), short)
        assert rec["status"] == "confirmed"
        t = next(t for t in rec["_trades"] if t["entry_date"] == SHORT.isoformat())
        # decided at 12:30 (no trade then in this store: made at the next recorded one, 12:45, and said so)
        assert datetime.fromtimestamp(t["exit_requested_ts"], tz=NY).strftime("%Y-%m-%d %H:%M") == f"{SHORT.isoformat()} 12:30"
        assert t["exit_time"].startswith(f"{SHORT.isoformat()}T12:45") and t["exit_kind"] == "delayed"
        assert rec["early_closes"]["exits_moved_to_close"] == 0 and rec["early_closes"]["entries_not_taken"] == 0


def test_an_entry_time_that_does_not_exist_is_counted_with_the_policy_named(short):
    rec = B.run(_ec({"time": "close"}, None, at=("10:00", "14:00")), short)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    assert rec["entries"]["moments"] == rec["entries"]["trades"] + sum(x["count"] for x in rec["entries"]["skipped"])
    named = [s for s in rec["entries"]["skipped"] if '"keep_times"' in s["reason"]]
    assert named and named[0]["examples"] == [SHORT.isoformat()] and named[0]["reason"].startswith("the entry time does not exist on this session")
    assert rec["entries"]["moments"] == 8 and rec["entries"]["entry_times_not_on_early_closes"] == 1  # 4 sessions x 2 times, one of them absent
    assert rec["early_closes"]["entries_not_taken"] == 1


def test_the_policy_is_said_in_the_reading_only_when_it_is_not_the_default():
    from strata.plan import render
    known = {"price_mode": ("intraday", "the plan enters or exits during the session")}  # so that no store is read
    for policy, said in ((None, False), ("keep_times", False), ("skip_day", True), ("exit_at_close", True)):
        p = _ec(SAME_DAY, policy)
        text = render.sentence(p, known)
        assert ("early" in text) == said, (policy, text)
        assert any("early_close" in json.dumps(x) for x in render.parts(p, known)) == said


def test_the_field_left_out_keeps_the_plan_json_unchanged():
    p = _ec(SAME_DAY)
    assert "early_close" not in plan_json(p)
    assert plan_json(_ec(SAME_DAY, "skip_day"))["early_close"] == "skip_day"


# ----------------------------------------------------------------------------- plan ids
RESULTS = Path(__file__).resolve().parents[2] / "data" / "plan_results"


def _stored_records():
    if RESULTS.is_dir():
        return sorted(f for f in RESULTS.glob("*.json") if not f.name.endswith(".head.json"))
    return []


def test_every_stored_plan_reads_back_to_the_same_json_so_its_id_is_unchanged():
    files = _stored_records()
    if not files:
        pytest.skip("no stored plan results here")
    adapter = TypeAdapter(S.Plan)
    n = 0
    for f in files:
        rec = json.loads(f.read_text())  # only read
        if not isinstance(rec, dict) or "plan" not in rec:
            continue
        assert plan_json(adapter.validate_python(rec["plan"])) == rec["plan"], f.name
        n += 1
    assert n > 0
