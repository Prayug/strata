"""V11: "trades below the previous session's low" has ONE definition, whichever calculation answers it.

The V10 audit traced 3,881 (study engine) / 3,870 (Reference.frequency) / 3,824 (profile.relation_frequency and
Reference.relation) for one SPY sentence to three causes: `<=` where the reading says "below", a previous low taken from a
different feed than the session's own, and the float32 daily record deciding ties. The decision (docs/PLAN_CALCULATION.md
sections 1 and 3): a session's high / low is its whole one-minute bars' with the official close, else the daily record's;
the previous session's are its own by the same rule; above / below is strict; every price is rounded to 4 decimals where
it is loaded. The hand-made store below holds an exact tie, a session whose daily low disagrees with its minute bars and a
float32 tie, and every calculation must find the same sessions on it.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import polars as pl
import pytest

F32 = lambda x: float(np.float32(x))  # noqa: E731  the daily record as Yahoo's file holds it (280.68 -> 280.679993...)
P = 280.0
# minute sessions: {date: {minute of day: ("h" | "l", price)}}; every other bar is open = close = P, high P + 0.02, low P - 0.02
MINUTE = {
    date(2024, 1, 3): {585: ("h", 280.68), 840: ("l", 279.5)},   # high equals the float32 daily high of 01-02 (a float32 tie)
    date(2024, 1, 4): {600: ("l", 279.5)},                       # low equals 01-03's low exactly (an exact tie)
    date(2024, 1, 5): {780: ("l", 279.75), 615: ("h", 280.3)},   # the daily record says the low was 278.00 (feeds disagree)
    date(2024, 1, 8): {600: ("l", 279.6), 720: ("h", 280.2)},    # below 01-05's own low (279.75), not below its daily low
    date(2024, 1, 9): {660: ("h", 280.5)},
}
DAILY_LOW_OVERRIDE = {date(2024, 1, 5): 278.0}
PERIOD = ("2024-01-03", "2024-01-09")
# (level, end) -> the sessions where it happened, by the V11 definition
EXPECTED = {
    ("prev_low", "close"): ["2024-01-08"],
    ("prev_low", "10:30"): ["2024-01-08"],
    ("prev_high", "close"): ["2024-01-05", "2024-01-09"],
    ("prev_high", "10:30"): ["2024-01-05"],
}


@pytest.fixture
def levels(tmp_path):
    from strata.api import db
    from strata.config import get_settings, override_settings
    from strata.core import calendar as cal
    from strata.data.store import MarketStore, SymbolMeta
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    db.init_db()
    st = MarketStore(tmp_path / "market")
    days = cal.trading_days(date(2024, 1, 2), date(2024, 1, 17))
    assert date(2024, 1, 15) not in days  # Martin Luther King Jr. Day: the VIX row below is a holiday row
    daily, rows = [], []
    for d in days:
        if d not in MINUTE:
            daily.append((d, F32(P), F32(280.68), F32(279.0), F32(P), 1e7))
            continue
        t0 = int(cal.session_bounds(d)[0].timestamp())
        hi_, lo_ = P + 0.02, P - 0.02
        for k in range(390):
            h, l_ = P + 0.02, P - 0.02
            side, px = MINUTE[d].get(570 + k, (None, None))
            if side == "h":
                h = px
            elif side == "l":
                l_ = px
            hi_, lo_ = max(hi_, h), min(lo_, l_)
            rows.append((t0 + 60 * k, P, h, l_, P, 1e4))
        daily.append((d, F32(P), F32(hi_), F32(DAILY_LOW_OVERRIDE.get(d, lo_)), F32(P), 1e7))
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", vol_index="VIX"))
    st.write_daily("SPY", pl.DataFrame(daily, schema=["date", "open", "high", "low", "close", "volume"], orient="row"), provider="yahoo")
    st.write_bars("SPY", "1m", pl.DataFrame(rows, schema=["ts", "open", "high", "low", "close", "volume"], orient="row").with_columns(
        pl.from_epoch("ts", time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC"))), provider="alpaca")
    st.rebuild_manifest("SPY")
    # VIX: 25 on 01-10 (01-11 qualifies for "VIX above 20"), 15 on 01-12, and a holiday row of 30 on 01-15: the session of 01-16
    # follows 01-12, so its previous VIX close is 15, not the holiday row's 30
    vd = sorted(set(days) | {date(2024, 1, 15)})
    vc = [25.0 if x == date(2024, 1, 10) else 30.0 if x == date(2024, 1, 15) else 15.0 for x in vd]
    st.upsert_symbol(SymbolMeta(symbol="VIX", kind="volatility_index", has_options=False))
    st.write_daily("VIX", pl.DataFrame({"date": vd, "open": vc, "high": vc, "low": vc, "close": vc, "volume": [0.0] * len(vd)}), provider="cboe")
    st.rebuild_manifest("VIX")
    yield st
    override_settings(data_dir=old)


def _engine(st, lvl: str, end: str, symbol: str = "SPY", period=PERIOD) -> list[str]:
    from strata.research.study import run_study
    up = lvl == "prev_high"
    cfg = {"symbol": symbol, "start": period[0], "end": period[1], "entry_time": "open", "target": {"kind": "expr", "value": 0.0, "expr": lvl},
           "measure": "touch", "direction": "up" if up else "down", "horizon": {"kind": "session"} if end == "close" else {"kind": "time", "time": end}}
    b = run_study(cfg, st)["baseline_sessions"]
    return [d for d, o in zip(b["dates"], b["outcomes"]) if o == "t"], len(b["dates"])


def _rel(lvl: str, end: str) -> dict:
    up = lvl == "prev_high"
    a = ("high" if up else "low") if end == "close" else ("high_by:" if up else "low_by:") + end
    return {"a": a, "op": ">" if up else "<", "b": lvl}


def _all_four(st, lvl: str, end: str, symbol: str = "SPY", period=PERIOD) -> dict:
    from strata.research import profile as PR
    from strata.research.reference import Reference
    R = Reference()
    up = lvl == "prev_high"
    eng, n_e = _engine(st, lvl, end, symbol, period)
    f = R.frequency(symbol, [], {"key": "touch_level", "level": lvl, "direction": "up" if up else "down"}, "open", end, period)
    p = PR.relation_frequency(st, symbol, _rel(lvl, end), list(period))
    r = R.relation(symbol, _rel(lvl, end), None, period)
    return {"engine": (eng, n_e), "reference.frequency": (f["hits"], f["n"]), "profile.relation_frequency": (p["dates"], p["n"]), "reference.relation": (r["hits"], r["n"])}


@pytest.mark.parametrize("lvl,end", list(EXPECTED))
def test_every_calculation_finds_the_same_sessions(levels, lvl, end):
    """Exact tie (01-04 low = 01-03 low), feeds that disagree (01-05: daily low 278.00, minute low 279.75) and a float32 tie
    (01-03 high 280.68 against 01-02's daily 280.679993): the same sessions in all four calculations. Before V11: the engine
    counted the tie and the float32 tie, Reference.frequency the tie, the relation pair 01-05 (its daily low) and not 01-08."""
    got = _all_four(levels, lvl, end)
    for name, (dates, n) in got.items():
        assert n == 5, (name, n)
        assert sorted(dates) == EXPECTED[(lvl, end)], (name, lvl, end, dates)


def test_previous_level_is_the_previous_sessions_own(levels):
    """The level the engine draws and counts against: 01-05's own low from its minute bars (279.75), not its daily 278.00."""
    from strata.research.study import session_chart
    ch = session_chart(levels, "SPY", date(2024, 1, 8))
    assert ch["prev_low"] == 279.75 and ch["prev_high"] == 280.3
    ch = session_chart(levels, "SPY", date(2024, 1, 3))  # the previous session has a daily record only: rounded, not 280.679993
    assert ch["prev_high"] == 280.68


def test_a_touch_level_keeps_its_at_or_through_test(levels):
    """The previous close and the open are reached by touching them: an equal print counts (only prev_high / prev_low are
    strict). Every session here opens at 280.00 and the previous close is 280.00."""
    from strata.research.reference import Reference
    from strata.research.study import run_study
    b = run_study({"symbol": "SPY", "start": PERIOD[0], "end": PERIOD[1], "target": {"kind": "expr", "value": 0.0, "expr": "prev_close"}, "measure": "touch",
                   "direction": "up"}, levels)["stats"]
    f = Reference().frequency("SPY", [], {"key": "touch_level", "level": "prev_close", "direction": "up"}, "open", "close", PERIOD)
    assert b["target_first"] == b["qualifying_sessions"] == 5 and f["k"] == f["n"] == 5


def test_the_wording_does_not_pick_the_count(levels):
    """'previous day's low' reads as a study, 'previous session's low' as a relation: one count, and the reading says
    'below', never 'at or below'."""
    from strata.ai import draft as DR
    from strata.ai import semantics as SM
    from strata.research import profile as PR
    from strata.research.study import run_study
    counts = {}
    for text in ("how often does SPY trade below the previous day's low", "how often does SPY trade below the previous session's low"):
        r = SM.read(text, ["SPY", "QQQ", "IWM", "VIX"], "SPY")
        assert r.ok, text
        words = SM.describe(r.frame)
        assert "below the previous session's low" in words and "at or" not in words, words
        rt = SM.to_route(r)
        if rt["action"] == "profile":
            f = rt["frame"]
            res = PR.relation_frequency(levels, "SPY", f["outcome"]["rel"], f.get("period"), f.get("conditions"))
            counts[rt["action"]] = (res["k"], res["n"])
        else:
            cfg = DR.compile_draft(rt["draft"], levels)["study"]
            s = run_study(cfg, levels)["stats"]
            counts[rt["action"]] = (s["target_first"], s["qualifying_sessions"])
    # the whole store: 01-08 and 01-10 (a daily-only session whose low 279.00 is under 01-09's minute low 279.98) of 10
    assert set(counts) == {"new", "profile"} and counts["new"] == counts["profile"] == (2, 10), counts


def test_vix_previous_close_is_the_instruments_previous_session(levels):
    """01-16 follows 01-12 (VIX 15); the VIX file's previous row is the holiday row of 01-15 (30). Before V11 profile and the
    feature table took the holiday row and counted 01-16 as 'VIX above 20'."""
    from strata.research import profile as PR
    from strata.research.features import SessionFeatures
    from strata.research.reference import Reference
    out = {"a": "close", "op": ">=", "b": "prev_close"}
    p = PR.relation_frequency(levels, "SPY", out, None, [{"key": "vix", "op": ">", "value": 20}])
    r = Reference().relation("SPY", out, [{"key": "vix", "op": ">", "value": 20}])
    assert p["dates"] == r["hits"] == ["2024-01-11"]
    ft = SessionFeatures(levels, "SPY")
    v = dict(zip(ft.dates, ft.col("vix_prev")))
    assert v["2024-01-16"] == 15.0 and v["2024-01-11"] == 25.0 and np.isnan(v["2024-01-02"])
    # ">=" is applied as given (it was read as ">")
    p = PR.relation_frequency(levels, "SPY", out, None, [{"key": "vix", "op": ">=", "value": 25}])
    assert p["dates"] == ["2024-01-11"]


def test_streak_uses_its_operator_and_every_session(levels):
    """A streak is counted over all stored sessions before any filter or period cut, with the operator it was given."""
    from strata.research import profile as PR
    from strata.research.reference import Reference
    R = Reference()
    out = {"a": "close", "op": ">=", "b": "prev_close"}
    d = PR._daily(levels, "SPY")
    # closes: all 280.0 (float32 of 280.0 is exact): every close-to-close move is 0, so no streak; make one by hand instead
    assert (d["up_streak"] == 0).all()
    for conds in ([{"key": "up_streak", "op": "=", "value": 0}], [{"key": "weekday", "value": "Mon"}, {"key": "down_streak", "op": "<", "value": 1}]):
        p = PR.relation_frequency(levels, "SPY", out, ("2024-01-05", None), conds)
        r = R.relation("SPY", out, conds, ("2024-01-05", None))
        assert p["dates"] == r["hits"] and p["n"] == r["n"], conds


def test_streak_counted_before_filters(tmp_path):
    """[weekday Mon, up_streak >= 2] and the reverse order count the same sessions, and a period cut does not shorten a run."""
    from strata.config import get_settings, override_settings
    from strata.core import calendar as cal
    from strata.data.store import MarketStore, SymbolMeta
    from strata.research import profile as PR
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    try:
        st = MarketStore(tmp_path / "market")
        days = cal.trading_days(date(2024, 3, 1), date(2024, 4, 30))
        closes = 100 + np.cumsum(np.where(np.arange(len(days)) % 7 < 4, 1.0, -1.0))  # four up closes, three down, repeated
        st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf"))
        st.write_daily("SPY", pl.DataFrame({"date": days, "open": closes, "high": closes + 1, "low": closes - 1, "close": closes, "volume": [1e6] * len(days)}), provider="yahoo")
        st.rebuild_manifest("SPY")
        out = {"a": "close", "op": ">", "b": "prev_close"}
        a = PR.relation_frequency(st, "SPY", out, None, [{"key": "weekday", "value": "Mon"}, {"key": "up_streak", "op": ">=", "value": 2}])
        b = PR.relation_frequency(st, "SPY", out, None, [{"key": "up_streak", "op": ">=", "value": 2}, {"key": "weekday", "value": "Mon"}])
        assert a["dates"] == b["dates"] and a["n"] == b["n"] > 0
        d = PR._daily(st, "SPY")
        cut = days[10].isoformat()
        c = PR.relation_frequency(st, "SPY", out, [cut, None], [{"key": "up_streak", "op": "=", "value": 2}])
        want = d.filter((pl.col("date") >= days[10]) & (pl.col("up_streak") == 2) & pl.col("prev_close").is_not_null())
        assert c["n"] == want.height > 0
        # "= 2" is exactly two (it was read as ">= 2")
        e = PR.relation_frequency(st, "SPY", out, None, [{"key": "up_streak", "op": ">=", "value": 2}])
        assert e["n"] > c["n"]
    finally:
        override_settings(data_dir=old)


@pytest.mark.parametrize("call", [
    lambda st, PR: PR.timing(st, "SPY", "overnight", 30),
    lambda st, PR: PR.breakdown(st, "SPY", "weekday", "overnight"),
    lambda st, PR: PR.breakdown(st, "SPY", "quarter", "open_to_close"),
    lambda st, PR: PR.event_frequency(st, "SPY", {"key": "gap", "op": "~", "value": 1.0}),
    lambda st, PR: PR.relation_frequency(st, "SPY", {"a": "close", "op": "=", "b": "open"}),
    lambda st, PR: PR.relation_frequency(st, "SPY", {"a": "close", "op": ">", "b": "prev_vwap"}),
    lambda st, PR: PR.relation_frequency(st, "SPY", {"a": "close", "op": ">", "b": "open"}, None, [{"key": "gap", "op": "between", "value": 1.0}]),
    lambda st, PR: PR.relation_frequency(st, "SPY", {"a": "close", "op": ">", "b": "open"}, None, [{"key": "up_streak", "value": 2}]),
], ids=["timing measure", "breakdown measure", "grouping", "event operator", "relation operator", "relation price", "condition operator", "streak without operator"])
def test_unknown_inputs_are_refused_not_substituted(levels, call):
    from strata.research import profile as PR
    with pytest.raises(ValueError):
        call(levels, PR)


def test_rounding_is_numpy_round_everywhere():
    """The reference rounds in SQL with round_even; it must agree with numpy.round (half to even on the double), which the
    profile and the study use; DuckDB's round() does not (45.03125 -> 45.0313)."""
    import duckdb
    xs = [45.03125, 45.34375, 280.679993, 212.5, 289.995, F32(280.68), F32(366.57), F32(0.15625)]
    c = duckdb.connect()
    for x in xs:
        assert c.execute("select round_even(?::double, 4)", [x]).fetchone()[0] == float(np.round(x, 4)), x


# ------------------------------------------------------------------------------- the real store (read only), when it is there
REAL = __import__("pathlib").Path(__file__).resolve().parents[2] / "data" / "market" / "datasets" / "yahoo" / "SPY"


@pytest.fixture
def real_store():
    if not REAL.exists():
        pytest.skip("the real market data is not present")
    from strata.config import get_settings, override_settings
    from strata.data.store import MarketStore
    old = get_settings().data_dir
    override_settings(data_dir=REAL.parents[3])
    try:
        yield MarketStore()
    finally:
        override_settings(data_dir=old)


COUNTED_TO = "2026-11-27"  # the last stored session when the counts below were taken; the store has grown since


@pytest.mark.parametrize("sym,lvl,end,k,n", [
    ("SPY", "prev_low", "close", 3831, 8515), ("SPY", "prev_high", "close", 4592, 8515),
    ("SPY", "prev_low", "10:30", 796, 2741), ("SPY", "prev_high", "10:30", 1152, 2741),
])
def test_real_spy_counts_agree(real_store, sym, lvl, end, k, n):
    """The audit's row C (one source for both sides, strict): 3,831 of 8,515 below the previous low, 4,592 above the previous
    high, in all four calculations, session for session (V10: 3,881 / 3,870 / 3,824 and 4,664 / 4,650 / 4,579).

    V12: the counts are of the history up to COUNTED_TO. They were written for "everything stored", and failed as soon as
    the collector added a session (8,521 sessions on 2026-12-07 give 3,834). Over everything stored today the four
    calculations must still agree with one another, session for session, whatever the counts have become."""
    got = _all_four(real_store, lvl, end, sym, (None, COUNTED_TO))
    sets = {name: (sorted(d), m) for name, (d, m) in got.items()}
    assert {(len(d), m) for d, m in sets.values()} == {(k, n)}, {name: (len(d), m) for name, (d, m) in sets.items()}
    assert len({tuple(d) for d, _ in sets.values()}) == 1
    today = {name: (sorted(d), m) for name, (d, m) in _all_four(real_store, lvl, end, sym, (None, None)).items()}
    assert len({(tuple(d), m) for d, m in today.values()}) == 1, {name: (len(d), m) for name, (d, m) in today.items()}
    assert next(iter(today.values()))[1] >= n
