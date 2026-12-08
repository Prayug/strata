"""V11, corrected after the sealed evaluation (not evaluated): an exit "at the close, N sessions later" is made at the close
of the N-th session itself, 13:00 when that session closes early.

Found on SPY end-of-day quotes (a put bought every Monday at the close, sold at the close 21 sessions later): the trade
entered 2024-06-03 has its 21st session on 2024-07-03, which closes at 13:00. The compiled exit read "time >= 960" (16:00),
which never holds on that session, so the position was sold at the first moment of 2024-07-05 and the audit withheld the
whole backtest."""
from __future__ import annotations

import copy
import json
import os
from datetime import date, datetime, timezone
from pathlib import Path

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.providers import sources as SRC
from strata.data.store import MarketStore, SymbolMeta
from strata.plan import backtest as B, schema as S
from tests.helpers import et_epoch, write_minutes

MON, SHORT, AFTER = date(2024, 7, 1), date(2024, 7, 3), date(2024, 7, 5)  # 2024-07-03 closes at 13:00; 07-04 is a holiday
SESSIONS = [date(2024, 7, 1), date(2024, 7, 2), SHORT, AFTER]
EXP = date(2024, 7, 8)  # seven days out: within the recorded intraday trades
PUT = {"id": "p", "side": "buy", "right": "put", "strike": {"type": "atm"}, "expiration": {"date": EXP.isoformat()}}


def price(d: date, m: int) -> float:
    """A put's recorded price at minute m of session d: it loses a little every session and every minute, so a sale at the
    wrong moment has a different price."""
    return round(3.0 - 0.1 * SESSIONS.index(d) - 0.001 * (m - 570), 2)


def short_session_store(root) -> MarketStore:
    assert cal.session_minutes(SHORT) == 210 and [cal.session_minutes(d) for d in SESSIONS if d != SHORT] == [390, 390, 390]
    st = MarketStore(root)
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", multiplier=100.0))
    write_minutes(st, "SPY", [date(2024, 6, 28)] + SESSIONS, lambda d, i: 500.0)
    rows, index = [], []
    for d in SESSIONS:
        close = 570 + cal.session_minutes(d)
        for k in (495.0, 500.0, 505.0):
            for r in ("C", "P"):
                occ = SRC.occ_symbol("SPY", EXP, r, k)
                for m in (600, 631, close - 15, close - 1, close):  # bars END at these minutes
                    px = price(d, m)
                    rows.append({"ts": datetime.fromtimestamp(et_epoch(d, f"{(m - 1) // 60:02d}:{(m - 1) % 60:02d}"), tz=timezone.utc), "occ": occ, "expiration": EXP,
                                 "strike": k, "right": r, "open": px, "high": px, "low": px, "close": px, "volume": 10})
                index.append({"date": d, "occ": occ, "expiration": EXP, "strike": k, "right": r, "bars": 5, "status": "ok", "pages": 1})
    st.write_option_bars("SPY", "testfeed", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))), index)
    return st


def plan(time="close", sessions_later=2) -> S.Backtest:
    return S.Backtest.model_validate({"kind": "backtest", "symbol": "SPY", "legs": [PUT], "entry": {"at": ["10:00"], "max_open": 1, "where": [{"type": "weekday", "days": ["mon"]}]},
                                     "exits": {"time": time, "sessions_later": sessions_later}, "costs": {"commission_per_contract": 0, "slippage_percent": 0},
                                     "period": {"start": MON.isoformat(), "end": AFTER.isoformat()}})


@pytest.mark.parametrize("time,minute", [("close", 780), ("close-15", 765)])
def test_an_exit_n_sessions_later_measured_from_the_close_is_made_on_an_early_close_session_at_its_own_close(tmp_path, time, minute):
    pytest.importorskip("strata.plan.audit")
    st = short_session_store(tmp_path / "market")
    rec = B.run(plan(time), st)  # the real compiler, engine and independent audit
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    [t] = rec["_trades"]
    assert t["entry_date"] == MON.isoformat()
    hhmm = f"{minute // 60:02d}:{minute % 60:02d}"
    assert t["exit_time"].startswith(f"{SHORT.isoformat()}T{hhmm}"), t["exit_time"]  # not 2024-07-05 at the open
    if time == "close":  # the bar that ends at 13:00 is the close's price
        assert t["legs"][0]["exit_price"] == pytest.approx(price(SHORT, 780))
        assert t["pnl"] == pytest.approx((price(SHORT, 780) - price(MON, 600)) * 100)


def test_the_read_back_accepts_the_compiled_close_exit_and_rejects_another_clock(tmp_path):
    st = short_session_store(tmp_path / "market")
    p = plan("close")
    mo = B.moments(p, st)["moments"]
    cfg = B.compile(p, mo, st)
    assert B.read_back(p, cfg, mo) == []
    [leaf] = cfg["strategies"][0]["exits"]["custom"]["children"]
    assert leaf["params"]["expr"] == "position.sessions_held > 2 or (position.sessions_held >= 2 and minutes_to_close <= 0)"
    for other in ("position.sessions_held > 2 or (position.sessions_held >= 2 and time >= 960)",  # 16:00 fixed: misses a 13:00 close
                  "position.sessions_held > 2 or (position.sessions_held >= 2 and minutes_to_close <= 15)",  # 15 minutes before the close
                  "position.sessions_held > 3 or (position.sessions_held >= 3 and minutes_to_close <= 0)"):  # one session later
        bad = copy.deepcopy(cfg)
        bad["strategies"][0]["exits"]["custom"]["children"][0]["params"]["expr"] = other
        assert [d["path"] for d in B.read_back(p, bad, mo)] == ["exits"], other
    # the same plan at 15 minutes before the close reads back too (its form was already measured from the session's close)
    p15 = plan("close-15")
    mo15 = B.moments(p15, st)["moments"]
    assert B.read_back(p15, B.compile(p15, mo15, st), mo15) == []


# ----------------------------------------------------------------------------- V11, after the evaluation: the read-back compares an exit's structure
# The read-back used to reduce an exit expression to the set of its comparisons, which loses "and", "or" and "not". For
# "close it at the close 2 sessions later" it accepted each of these, and none of them says that: the first closes at the
# open of the second session.
REWRITTEN = [
    "position.sessions_held >= 2 or (position.sessions_held > 2 and minutes_to_close <= 0)",  # the two operators swapped
    "position.sessions_held > 2 or (position.sessions_held >= 2 and not minutes_to_close <= 0)",  # the clock negated
    "position.sessions_held > 2 or position.sessions_held >= 2 or minutes_to_close <= 0",  # all three joined by "or"
    "(position.sessions_held > 2 or position.sessions_held >= 2) and minutes_to_close <= 0",  # the "and" outside
    "minutes_to_close <= 0 or (position.sessions_held >= 2 and position.sessions_held > 2)",  # the parts in other places
]


def _with_time_leaf(cfg: dict, expr: str) -> dict:
    out = copy.deepcopy(cfg)
    for s in out["strategies"]:
        for ch in s["exits"]["custom"]["children"]:
            if ch["params"]["label"] == "time":
                ch["params"]["expr"] = expr
    return out


@pytest.mark.parametrize("expr", REWRITTEN)
def test_the_read_back_refuses_an_exit_with_the_same_comparisons_in_another_structure(tmp_path, expr):
    st = short_session_store(tmp_path / "market")
    p = plan("close")
    mo = B.moments(p, st)["moments"]
    diffs = B.read_back(p, _with_time_leaf(B.compile(p, mo, st), expr), mo)
    assert [d["path"] for d in diffs] == ["exits"], diffs
    # the difference names both forms
    assert "position.sessions_held > 2 or (position.sessions_held >= 2 and minutes_to_close <= 0)" in diffs[0]["message"], diffs[0]["message"]


@pytest.mark.parametrize("expr", REWRITTEN)
def test_a_run_stops_on_an_exit_with_the_same_comparisons_in_another_structure(tmp_path, monkeypatch, expr):
    """In the path a run takes: B.run reads back what B.compile gives it, before the engine runs."""
    st = short_session_store(tmp_path / "market")
    real = B.compile
    monkeypatch.setattr(B, "compile", lambda plan_, moments_, store_=None: _with_time_leaf(real(plan_, moments_, store_), expr))
    with pytest.raises(B.CompileDefect) as e:
        B.run(plan("close"), st)
    assert [d["path"] for d in e.value.differences] == ["exits"]


@pytest.mark.parametrize("expr", [
    "position.sessions_held > 2 or (position.sessions_held >= 2 and minutes_to_close <= -0)",
    "position.sessions_held>2 or ((position.sessions_held >= 2) and (minutes_to_close <= 0.0))",
    "(position.sessions_held > 2) or (position.sessions_held >= 2 and minutes_to_close <= 0)",
])
def test_the_read_back_still_accepts_the_compiled_exit_spelled_otherwise(tmp_path, expr):
    st = short_session_store(tmp_path / "market")
    p = plan("close")
    mo = B.moments(p, st)["moments"]
    assert B.read_back(p, _with_time_leaf(B.compile(p, mo, st), expr), mo) == []


def test_the_read_back_compares_the_structure_of_a_clock_exit_on_the_expiration_day(tmp_path):
    st = short_session_store(tmp_path / "market")
    d = plan("close-15").model_dump(mode="json", exclude_none=True)
    d["legs"] = [{**PUT, "expiration": {"date": SHORT.isoformat()}}]  # within the stored sessions, so the moments are run
    p = S.Backtest.model_validate({**d, "exits": {"time": "close-15", "on_expiration_day": True}})
    # V12: a plan whose expiration the store's index holds on no session of its period is refused before it runs (the execution
    # convention, section 7), so the index lists that expiration here (no bars are needed: only the configuration is read back)
    st.write_option_bars("SPY", "testfeed", None, [{"date": x, "occ": SRC.occ_symbol("SPY", SHORT, "P", k), "expiration": SHORT, "strike": k, "right": "P",
                                                    "bars": 0, "status": "empty", "pages": 1} for x in SESSIONS if x <= SHORT for k in (495.0, 500.0, 505.0)])
    mo = B.moments(p, st)["moments"]
    cfg = B.compile(p, mo, st)
    [leaf] = cfg["strategies"][0]["exits"]["custom"]["children"]
    assert leaf["params"]["expr"] == "position.dte <= 0 and minutes_to_close <= 15"
    assert B.read_back(p, cfg, mo) == []
    for other in ("position.dte <= 0 or minutes_to_close <= 15", "minutes_to_close <= 15 and position.dte <= 0", "position.dte <= 0 and not minutes_to_close <= 15",
                  "not (position.dte <= 0 and minutes_to_close <= 15)"):
        assert [d["path"] for d in B.read_back(p, _with_time_leaf(cfg, other), mo)] == ["exits"], other


# Every backtest plan of the V10 regression set compiles, on the stored history, to a configuration the read-back accepts.
REGRESSION = Path(__file__).parent / "data" / "v10_regression.jsonl"
HISTORY = Path(os.environ.get("STRATA_REGRESSION_DATA") or Path(__file__).resolve().parents[2] / "data").expanduser() / "market"


@pytest.mark.skipif(os.environ.get("STRATA_REGRESSION", "") not in ("studies", "all"),
                    reason="set STRATA_REGRESSION=studies or all to compile the regression plans on the stored history")
def test_every_backtest_plan_of_the_regression_set_reads_back_as_compiled(tmp_path):
    from strata.plan import toolkit as T
    from strata.plan import validate as V
    if not (HISTORY / "LAYOUT").is_file():
        pytest.skip(f"the stored market history is not here ({HISTORY})")
    st = MarketStore(HISTORY)
    if not st.has_daily("SPY"):
        pytest.skip(f"the stored market history is not here ({HISTORY})")
    kit = T.Toolkit(store=st, results=tmp_path / "results")  # only to turn "the last N years" into dates, as a run does
    rows = [json.loads(x) for x in REGRESSION.read_text().splitlines() if x.strip()]
    plans = [(f"{r['key']}|{i}", g["plan"]) for r in rows for i, g in enumerate(r["gold_plans"]) if g["kind"] == "backtest"]
    assert len(plans) == 79
    structured = 0
    for tag, raw in plans:
        p = S.Backtest.model_validate(kit._prepare(raw))
        V.require(p)
        mo = B.moments(p, st)["moments"]
        cfg = B.compile(p, mo, st)
        assert B.read_back(p, cfg, mo) == [], tag
        structured += any(" or " in c["params"]["expr"] for s in cfg["strategies"] if s["exits"]["custom"] for c in s["exits"]["custom"]["children"])
    assert structured >= 5  # the "N sessions later" form is among them
