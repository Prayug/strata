"""V12: the research library (strata.plan.library), on hand-made records in a throw-away data folder, and, when the owner's
results are present, on those (read only).

The builders at the top (`backtest_record`, `study_record`, `save`, `make_market`, ...) are shared with test_v12_lib_api.py.
"""
from __future__ import annotations

import asyncio
import copy
import json
import os
import re
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from strata.plan import insight as I
from strata.plan import library as L
from tests.conftest import REAL_DATA_DIR

NY = ZoneInfo("America/New_York")
DAYS = ["2024-02-01", "2024-02-02", "2024-02-05"]
OPEN = {"2024-02-01": 484.63, "2024-02-02": 490.00, "2024-02-05": 492.00}
REAL = REAL_DATA_DIR / "plan_results"
needs_real = pytest.mark.skipif(not REAL.is_dir(), reason="the owner's stored results are not on this computer")


# ----------------------------------------------------------------------------- builders
def ts(day: str, hhmm: str) -> int:
    h, m = (int(x) for x in hhmm.split(":"))
    d = date.fromisoformat(day)
    return int(datetime(d.year, d.month, d.day, h, m, tzinfo=NY).timestamp())


def trade(n: int, day: str, right: str, strike: float, entry_print: float, exit_print: float, signal_price: float, *, exit_at: str = "15:30",
          flags: list | None = None, settled: bool = False, exit_spot: float | None = None, commission: float = 0.7) -> dict:
    """One stored trade of one bought option, at no slippage and `commission` a contract, booked the way the engine books it."""
    entry, exit_ = ts(day, "09:35"), ts(day, exit_at)
    exit_price = exit_print
    comm = commission * (1 if settled else 2)
    pnl = (exit_price - entry_print) * 100 - comm
    leg = {"id": "call" if right == "C" else "put", "kind": "option", "right": right, "strike": strike, "expiration": day, "ratio": 1, "contracts": 1,
           "side": "buy", "multiplier": 100.0, "price_source": "trade_print", "entry_print": entry_print, "exit_print": None if settled else exit_print,
           "entry_price": entry_print, "exit_price": exit_price, "entry_delta": 0.5 if right == "C" else -0.5, "exit_ts": exit_,
           "exit_reason": "expired_worthless" if settled else "time_exit", "exit_basis": "expiration_value" if settled else None, "pnl": pnl + comm}
    return {"id": n, "strategy": "call after a green first candle" if right == "C" else "put after a red first candle", "symbol": "SPY",
            "signal_ts": entry, "fill_delay_seconds": 0, "exit_signal_ts": ts(day, "15:30") if exit_at != "15:30" else None,
            "exit_delay_seconds": ts(day, exit_at) - ts(day, "15:30"), "entry_ts": entry, "exit_ts": exit_, "entry_time": f"{day}T09:35:00-05:00",
            "exit_time": f"{day}T{exit_at}:00-05:00", "entry_date": day, "entry_minute": 575, "units": 1, "entry_cash": -entry_print * 100,
            "exit_cash": exit_price * 100, "commissions": comm, "slippage": 0.0, "pnl": pnl, "gross_pnl": pnl + comm, "max_risk": entry_print * 100,
            "exit_reason": "time_exit", "entry_spot": signal_price, "exit_spot": exit_spot if exit_spot is not None else signal_price + 1,
            "flags": ["trade_based_fill"] + list(flags or []), "stage_exits": [], "legs": [leg],
            "entry_explain": [{"id": "moments", "text": "time 09:35 is the plan's entry moment for this session (09:35)", "passed": True, "type": "plan_moments"},
                              {"text": f"{leg['id']}: buy {right} 0DTE target ATM +0 points -> {strike:g}{right} exp 0d", "passed": True, "selection": True}],
            "exit_explain": [{"text": "time 15:30 >= 15:30 with front DTE 0", "passed": True, "reason": "time_exit"}],
            "meta": {"signal_ts": entry, "signal_price": signal_price, "entry_session_open": OPEN[day], "entry_print_age_seconds": 120}}


def three_trades() -> list[dict]:
    return [trade(1, DAYS[0], "C", 486.0, 1.16, 2.68, 485.53, exit_spot=487.0),
            trade(2, DAYS[1], "P", 489.0, 1.00, 0.40, 489.10, exit_at="15:32", flags=["deferred_exit"]),
            trade(3, DAYS[2], "C", 492.0, 0.90, 0.0, 492.50, settled=True)]


PLAN = {"kind": "backtest", "symbol": "SPY", "period": {}, "legs": [], "shares": 0,
        "positions": [{"label": "call after a green first candle", "legs": [{"id": "call", "side": "buy", "right": "call", "quantity": 1}],
                       "when": [{"type": "compare", "left": {"type": "price", "at": {"clock": "09:35", "zone": "America/New_York", "minutes": 0}, "day": 0},
                                 "op": ">", "right": {"type": "open", "day": 0}}]},
                      {"label": "put after a red first candle", "legs": [{"id": "put", "side": "buy", "right": "put", "quantity": 1}],
                       "when": [{"type": "compare", "left": {"type": "price", "at": {"clock": "09:35", "zone": "America/New_York", "minutes": 0}, "day": 0},
                                 "op": "<", "right": {"type": "open", "day": 0}}]}],
        "entry": {"at": [{"clock": "09:35", "zone": "America/New_York", "minutes": 0}], "where": [], "max_open": 1},
        "exits": {"time": {"clock": "15:30", "zone": "America/New_York", "minutes": 0}},
        "size": {"type": "contracts", "value": 1.0}, "account": {"capital": 100000.0}, "costs": {"commission_per_contract": 0.7, "slippage_percent": 0.0, "slippage_dollars": 0.0}}
PARTS = [{"path": "positions[0]", "role": "position", "text": "[call after a green first candle] buy 1 call at the at-the-money strike, expiring the same day"},
         {"path": "positions[0].when[0]", "role": "condition", "text": "the price at 09:35 New York time is above the open"},
         {"path": "positions[1]", "role": "position", "text": "[put after a red first candle] buy 1 put at the at-the-money strike, expiring the same day"},
         {"path": "positions[1].when[0]", "role": "condition", "text": "the price at 09:35 New York time is below the open"},
         {"path": "entry.at[0]", "role": "entry", "text": "at 09:35 New York time"},
         {"path": "exits.time", "role": "exit", "text": "close it at 15:30 New York time on the entry day"}]


def backtest_record(rid: str, trades: list[dict] | None = None, created: str = "2026-12-07T20:00:00+00:00", origin: dict | None = None,
                    question: str = "Follow the first candle", plan: dict | None = None, status: str = "confirmed") -> dict:
    trades = copy.deepcopy(three_trades() if trades is None else trades)
    pnl = [t["pnl"] for t in trades]
    cap, run, equity = 100000.0, 100000.0, []
    for t in trades:
        run += t["pnl"]
        equity.append([t["entry_date"], run])
    rec = {"result_id": rid, "created": created, "question": question, "symbol": "SPY", "kind": "backtest", "plan": plan or copy.deepcopy(PLAN),
           "reading": "On SPY, a call after a green first candle and a put after a red one, 09:35 to 15:30.", "parts": copy.deepcopy(PARTS),
           "assumptions": [], "conventions": [], "prices": {"used": "intraday", "why": "recorded trades"},
           "period": {"asked": {"start": None, "end": None}, "tested": {"start": DAYS[0], "end": DAYS[-1], "sessions": 3}, "note": None},
           "entries": {"trades": len(trades), "moments": len(trades), "skipped": []},
           "headline": f"SPY: {len(trades)} trades.", "status": status, "notes": [],
           "figures": {"trades": len(trades), "net_pnl": sum(pnl), "average_pnl_interval_95": [-50.0, 150.0], "p_value": 0.42, "t_stat": 0.9,
                       "underlying_change_percent": 1.5, "max_drawdown_dollars": 91.4, "max_drawdown_percent": 0.09,
                       "by_position": [{"label": "call after a green first candle", "trades": 2, "net_pnl": 0.0, "win_rate_percent": 50.0}]},
           "check": {"method": "x", "agree": True, "checks": [{"name": "the two calculations of the entry moments agree", "ok": True, "checked": len(trades), "failed": 0},
                                                              {"name": "the engine configuration read back equals the plan", "ok": True},
                                                              {"name": "prices", "ok": True, "checked": len(trades), "failed": 0}]},
           "_trades": trades, "_raw": {"moments": [], "config": {"capital": {"initial_capital": cap}, "execution": {}}, "equity": equity}}
    if origin is not None:
        rec["origin"] = origin
    return rec


STUDY_PLAN = {"kind": "study", "symbol": "SPY", "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}}


def study_record(rid: str, created: str = "2026-12-07T19:00:00+00:00", origin: dict | None = None, hits=None, misses=None) -> dict:
    hits = hits if hits is not None else ["2023-01-03", "2023-01-04", "2024-01-02", "2024-01-03", "2024-01-05"]
    misses = misses if misses is not None else ["2023-01-05", "2024-01-04"]
    k, n = len(hits), len(hits) + len(misses)
    rec = {"result_id": rid, "created": created, "question": "How often does SPY close above its open?", "symbol": "SPY", "kind": "study",
           "plan": copy.deepcopy(STUDY_PLAN), "reading": "On SPY, how often the close is above the open.", "parts": [], "assumptions": [], "conventions": [],
           "sessions": {"in_period": n, "first": "2023-01-03", "last": "2024-01-05", "with_minute_bars": n},
           "conditions": [], "selected": n, "not_evaluable": 0, "check": {"method": "twice", "agree": True, "differences": [], "differences_total": 0},
           "status": "confirmed", "headline": f"SPY. {100 * k / n:.1f}% ({k} of {n}).",
           "figures": {"measure": {"type": "frequency", "k": k, "n": n, "percent": 100 * k / n, "interval_95": [30.0, 90.0],
                                   "baseline": {"k": k, "n": n, "percent": 100 * k / n}}},
           "notes": [], "measure": "how often the close is above the open", "more": [],
           "_raw": {"first": {"measure": {"type": "frequency", "k": k, "n": n, "hits": hits, "misses": misses, "unknown": []}}}}
    if origin is not None:
        rec["origin"] = origin
    return rec


def withheld_backtest(rid: str) -> dict:
    """A backtest withheld because two exits could not be priced (the frozen record of tests/test_v11_posteval_withheld.py)."""
    rec = backtest_record(rid, status="withheld")
    rec.update({"figures": {}, "unconfirmed_figures": {"trades": 9, "net_pnl": 123.45},
                "headline": "Withheld: 2 of the 9 trades could not be closed on the session the plan closes them on.",
                "notes": ["Only 9 trades: too few.", "This is a limit of the recorded prices."],
                "check": {"method": "x", "agree": False, "checks": [{"name": "late_exits", "ok": False, "checked": 9, "failed": 2, "detail": "2 of 9 time exits", "examples": []}]}})
    return rec


def withheld_study(rid: str) -> dict:
    rec = study_record(rid)
    rec.update({"status": "withheld", "headline": "Withheld: the two calculations differ: 0.0216 against 0.2716.",
                "check": {"method": "twice", "agree": False, "differences_total": 1,
                          "differences": [{"where": "measure.percent", "what": "the two calculations give different figures", "first": 71.4, "second": 57.1}]}})
    return rec


def head_of(rec: dict) -> dict:
    h = {k: rec.get(k) for k in ("result_id", "kind", "created", "question", "symbol", "status", "reading", "headline")}
    for k in ("origin", "engine_version"):
        if k in rec:
            h[k] = rec[k]
    return h


def save(root: Path, rec: dict) -> None:
    from strata.plan.toolkit import ResultStore
    ResultStore(root).save(rec["result_id"], rec, head_of(rec))


def make_market(root: Path) -> None:
    """SPY: daily bars, the one-minute bars of DAYS, and the recorded trades of the contracts the hand-made trades hold."""
    import numpy as np
    import polars as pl

    from strata.core import calendar as cal
    from strata.data.store import MarketStore, SymbolMeta
    st = MarketStore(root / "market")
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf"))
    rows, daily = [], [(date(2024, 1, 31), 482.0, 485.0, 480.0, 482.88, 1e7)]
    for day in DAYS:
        d = date.fromisoformat(day)
        t0 = int(cal.session_bounds(d)[0].timestamp())
        path = OPEN[day] + np.linspace(0, 2, 390)
        rows += [(t0 + 60 * k, float(path[k]), float(path[k]) + 0.1, float(path[k]) - 0.1, float(path[k]) + 0.05, 1e4) for k in range(390)]
        daily.append((d, OPEN[day], float(path.max()) + 0.1, OPEN[day] - 0.1, float(path[-1]) + 0.05, 1e7))
    st.write_daily("SPY", pl.DataFrame(daily, schema=["date", "open", "high", "low", "close", "volume"], orient="row"), provider="yahoo")
    st.write_bars("SPY", "1m", pl.DataFrame(rows, schema=["ts", "open", "high", "low", "close", "volume"], orient="row").with_columns(
        pl.from_epoch("ts", time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC"))), provider="alpaca")
    opt, index = [], []
    for day, right, strike, a, b in ((DAYS[0], "C", 486.0, 1.16, 2.68), (DAYS[1], "P", 489.0, 1.00, 0.40)):
        d = date.fromisoformat(day)
        occ = f"SPY{d:%y%m%d}{right}{int(strike * 1000):08d}"
        for k, hhmm in enumerate(("09:33", "10:00", "12:00", "15:29")):
            p = a + (b - a) * k / 3
            opt.append({"ts": datetime.fromtimestamp(ts(day, hhmm), ZoneInfo("UTC")), "occ": occ, "expiration": d, "strike": strike, "right": right,
                        "open": p, "high": p, "low": p, "close": p, "volume": 10, "trade_count": 3, "vwap": p})
        index.append({"date": d, "occ": occ, "expiration": d, "strike": strike, "right": right, "bars": 4, "status": "ok"})
    st.write_option_bars("SPY", "alpaca", pl.DataFrame(opt).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))), index)
    st.rebuild_manifest("SPY")


@pytest.fixture
def folder(tmp_path):
    """A throw-away data folder the application (and the library) points at."""
    from strata.api import db
    from strata.config import get_settings, override_settings
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    db.init_db()
    L.clear_cache()
    yield tmp_path
    L.clear_cache()
    override_settings(data_dir=old)


def results(folder: Path) -> Path:
    return folder / "plan_results"


def digits_outside(view: dict, allowed: tuple) -> list[str]:
    return [k for k, v in view.items() if k not in allowed and re.search(r"\d", json.dumps(v))]


# ----------------------------------------------------------------------------- one result
def test_a_backtest_view_holds_the_answer_charts_and_checks_and_never_the_stored_trades(folder):
    save(results(folder), backtest_record("aaaaaaaaaaa1"))
    v = L.result_view("aaaaaaaaaaa1")
    text = json.dumps(v)
    assert "_trades" not in text and "_raw" not in text and "entry_explain" not in text
    b = v["backtest"]
    assert v["status"] == "confirmed" and v["study"] is None and v["unconfirmed"] is None
    assert abs(b["costs"]["before_costs"] - b["costs"]["slippage"] - b["costs"]["commissions"] - b["costs"]["net"]) < 1e-9
    assert round(b["costs"]["net"], 2) == round(sum(t["pnl"] for t in three_trades()), 2) and b["account"]["start"] == 100000.0
    assert [k["kind"] for k in b["exit_kinds"]] == ["on_time", "delayed", "settlement"]
    assert b["recost"]["ok"] is True and b["insight"]["findings"][-1]["id"] == "not_an_edge"
    assert v["answer"]["lead"].startswith("Over 3 trades from 1 Feb 2024 to 5 Feb 2024")
    assert v["check"]["agree"] and v["check"]["line"].startswith("Checked: ") and "all 3 trades" in v["check"]["line"]
    assert v["source"] == "not_recorded" and v["origin"] is None and "not recorded" in v["source_label"]


def test_a_study_view_has_each_measure_with_its_years_and_weekdays(folder):
    save(results(folder), study_record("bbbbbbbbbbb1"))
    v = L.result_view("bbbbbbbbbbb1")
    m = v["study"]["measures"][0]
    assert v["backtest"] is None and m["figure"]["k"] == 5 and m["figure"]["n"] == 7
    assert [(y["year"], y["k"], y["n"]) for y in m["by_year"]] == [(2023, 2, 3), (2024, 3, 4)]
    assert sum(w["n"] for w in m["by_weekday"]) == 7
    assert v["answer"]["lead"].startswith("On 5 of 7 sessions (71.4%)") and v["check"]["line"].startswith("Checked: ")
    assert v["study"]["insight"]["findings"][-1]["id"] == "not_an_edge"


def test_a_withheld_backtest_shows_the_toolkits_withheld_brief_and_no_figure_elsewhere(folder):
    from strata.plan.toolkit import _withheld_brief
    rec = withheld_backtest("ccccccccccc1")
    save(results(folder), rec)
    save(results(folder), backtest_record("aaaaaaaaaaa1", created="2026-12-07T19:00:00+00:00"))
    v = L.result_view("ccccccccccc1")
    brief = json.loads(json.dumps(_withheld_brief(rec)))
    assert v["status"] == "withheld" and v["study"] is None and v["backtest"] is None
    assert v["unconfirmed"] == brief["unconfirmed"] and v["headline"] == brief["headline"] and v["reading"] == brief["reading"]
    assert v["parts"] == brief["parts"] and v["notes"] == brief["notes"] == ["This is a limit of the recorded prices."]
    assert not re.search(r"\d", v["check"]["line"]) and not re.search(r"\d", json.dumps(v["answer"]))
    assert v["check"]["failed"] == [{"name": x["name"], "detail": x["in_words"]} for x in brief["check"]["failed"]] and v["check"]["agree"] is False
    assert [f["name"] for f in v["check"]["failed"]] == ["late_exits"] and not re.search(r"\d", v["check"]["method"])
    # what was asked (plan, reading, parts) and the record's own id, date and question may hold digits; the headline and the failed
    # checks are the brief's own words (a count of failures, as the toolkit gives it)
    # V13 staleness contract: `stale` names engine versions and a count of sessions stored since, never a figure of the result
    assert digits_outside(v, ("id", "created", "question", "plan", "reading", "parts", "unconfirmed", "headline", "neighbours", "check", "stale",
                              "subtitle", "title")) == []   # the subtitle and the title are the plan's own words (an exit time), like `parts`
    for call in (lambda: L.trade_rows("ccccccccccc1"), lambda: L.trade_view("ccccccccccc1", 1), lambda: L.session_rows("ccccccccccc1"),
                 lambda: L.compare_view(["ccccccccccc1", "aaaaaaaaaaa1"])):
        with pytest.raises(L.LibraryError) as e:
            call()
        assert e.value.kind == "withheld" and "withheld" in e.value.message
    listed = L.entries()["entries"][0]
    assert listed["status"] == "withheld" and not re.search(r"\d", listed["headline"])


def test_a_withheld_study_has_no_measures_and_its_sessions_are_refused(folder):
    save(results(folder), withheld_study("ccccccccccc2"))
    v = L.result_view("ccccccccccc2")
    assert v["study"] is None and v["unconfirmed"]["figures"]["measure"]["k"] == 5
    assert v["check"]["failed"] and not re.search(r"\d", json.dumps(v["check"]["failed"]))
    with pytest.raises(L.LibraryError) as e:
        L.session_rows("ccccccccccc2")
    assert e.value.kind == "withheld"


def test_ids_are_checked_with_the_toolkits_pattern_before_any_path_is_made(folder):
    for bad in ("../../etc/passwd", "ABCDEF123456", "abc", "aaaaaaaaaaa1/../x", "", None):
        with pytest.raises(L.LibraryError) as e:
            L.result_view(bad)
        assert e.value.kind == "not_found"
    with pytest.raises(L.LibraryError):
        L.result_view("0123456789ab")  # the right shape, but not stored
    with pytest.raises(L.LibraryError):
        L.group("../t")


def test_a_parsed_record_is_kept_and_read_again_only_when_its_file_changes(folder):
    save(results(folder), backtest_record("aaaaaaaaaaa1"))
    a = L.record("aaaaaaaaaaa1")
    assert L.record("aaaaaaaaaaa1") is a
    v1 = L.result_view("aaaaaaaaaaa1")
    rec = backtest_record("aaaaaaaaaaa1", question="A changed question, longer than before")
    save(results(folder), rec)
    p = results(folder) / "aaaaaaaaaaa1.json"
    os.utime(p, ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
    assert L.record("aaaaaaaaaaa1") is not a and L.result_view("aaaaaaaaaaa1")["question"] != v1["question"]
    for i in range(10):
        save(results(folder), study_record(f"bbbbbbbbbb{i:02d}"))
        L.record(f"bbbbbbbbbb{i:02d}")
    assert len(L._records) == L.RECORDS_KEPT


# ----------------------------------------------------------------------------- the list and its groups
def test_results_without_origin_are_grouped_by_time_and_a_gap_of_more_than_thirty_minutes_starts_a_new_group(folder):
    for rid, at in (("a00000000001", "2026-12-07T20:00:00+00:00"), ("a00000000002", "2026-12-07T20:29:00+00:00"),
                    ("a00000000003", "2026-12-07T20:58:00+00:00"), ("a00000000004", "2026-12-07T21:29:01+00:00")):
        save(results(folder), study_record(rid, created=at))
    out = L.entries()
    assert [e["ref"] for e in out["entries"]] == ["result:a00000000004", "result:a00000000003", "result:a00000000002", "result:a00000000001"]
    groups = {g["id"]: g for g in out["groups"]}
    assert set(groups) == {"ta00000000001", "ta00000000004"} and groups["ta00000000001"]["count"] == 3
    g = groups["ta00000000001"]
    assert g["how"] == "time" and g["label"].startswith("Grouped by time") and g["source"] == "not_recorded"
    assert (g["started"], g["ended"]) == ("2026-12-07T20:00:00+00:00", "2026-12-07T20:58:00+00:00")
    assert [e["ref"] for e in L.group("ta00000000001")["entries"]] == ["result:a00000000001", "result:a00000000002", "result:a00000000003"]


def test_results_with_origin_are_grouped_by_conversation_or_session_in_the_order_of_seq(folder):
    def origin(seq, session="5e55105e5510", conversation=None, via="mcp", uses=()):
        return {"via": via, "session": session, "seq": seq, "conversation": conversation, "consulted": ["a00000000009"], "uses": list(uses), "batch": None}
    save(results(folder), study_record("a00000000001", created="2026-12-07T20:10:00+00:00", origin=origin(2)))
    save(results(folder), study_record("a00000000002", created="2026-12-07T20:10:00+00:00", origin=origin(1)))
    save(results(folder), study_record("a00000000003", created="2026-12-07T20:11:00+00:00", origin=origin(1, session="0123456789ab", conversation="c0ffeec0ffee")))
    save(results(folder), study_record("a00000000004", created="2026-12-07T20:12:00+00:00", origin=origin(1, via="command_line", session="feedfeedfeed")))
    out = L.entries()
    groups = {g["id"]: g for g in out["groups"]}
    assert groups["s5e55105e5510"]["how"] == "session" and groups["s5e55105e5510"]["count"] == 2 and groups["s5e55105e5510"]["source"] == "claude_code"
    assert groups["cc0ffeec0ffee"]["how"] == "conversation" and groups["sfeedfeedfeed"]["source"] == "command_line"
    assert [e["ref"] for e in L.group("s5e55105e5510")["entries"]] == ["result:a00000000002", "result:a00000000001"]
    e3 = next(e for e in out["entries"] if e["ref"] == "result:a00000000003")
    assert e3["source"] == "claude_code" and e3["source_label"] == L.ASKED_FROM_WEBSITE and e3["seq"] == 1 and e3["consulted"] == ["a00000000009"]
    v = L.result_view("a00000000001")
    assert v["neighbours"]["previous"]["ref"] == "result:a00000000002" and v["neighbours"]["next"] is None


def test_without_origin_the_uses_come_from_the_dates_conditions_of_the_plan(folder):
    plan = copy.deepcopy(PLAN)
    plan["entry"]["where"] = [{"type": "dates", "dates": DAYS, "day": 0, "label": "the entry days of result aaaaaaaaaaa1"}]
    save(results(folder), backtest_record("aaaaaaaaaaa1"))
    save(results(folder), backtest_record("aaaaaaaaaaa2", plan=plan, created="2026-12-07T20:05:00+00:00"))
    e = {x["ref"]: x for x in L.entries()["entries"]}
    assert e["result:aaaaaaaaaaa2"]["uses"] == ["aaaaaaaaaaa1"] and e["result:aaaaaaaaaaa1"]["uses"] == []
    assert [x["ref"] for x in L.result_view("aaaaaaaaaaa1")["neighbours"]["used_by"]] == ["result:aaaaaaaaaaa2"]
    assert [x["ref"] for x in L.result_view("aaaaaaaaaaa2")["neighbours"]["uses"]] == ["result:aaaaaaaaaaa1"]


def test_the_database_gives_claude_code_conversations_notebooks_with_messages_and_finished_runs(folder):
    from strata.api import db
    conv = db.create_session("Asked through Claude Code", {"engine": "claude_code"})["id"]
    nb = db.create_session("An older notebook")["id"]
    db.add_message(nb, "user", "text", {"text": "hello"})
    db.create_session("Never used")
    done = db.create_run("backtest", "An older backtest", {})
    db.update_run(done, status="done", summary={"net_pnl": -12.5, "trades": 4, "win_rate": 0.25, "symbols": ["QQQ"]})
    failed = db.create_run("backtest", "A failed one", {})
    db.update_run(failed, status="error")
    save(results(folder), study_record("a00000000001", origin={"via": "mcp", "session": "5e55105e5510", "seq": 1, "conversation": conv,
                                                                  "consulted": [], "uses": [], "batch": None}))
    out = L.entries()
    by = {e["ref"]: e for e in out["entries"]}
    assert set(by) == {f"conversation:{conv}", f"notebook:{nb}", f"run:{done}", "result:a00000000001"}
    assert by[f"conversation:{conv}"]["href"] == f"/c/{conv}" and by[f"notebook:{nb}"]["href"] == f"/ask/{nb}" and by[f"run:{done}"]["href"] == f"/results/{done}"
    assert by[f"run:{done}"]["headline"] == "4 trades, -$12.50 after costs, 25.0% of trades profitable." and by[f"run:{done}"]["symbol"] == "QQQ"
    assert by["result:a00000000001"]["group"] == by[f"conversation:{conv}"]["group"] == f"c{conv}"
    assert L.group(f"c{conv}")["group"]["count"] == 2
    assert {e["kind"] for e in L.entries(kind="run")["entries"]} == {"run"}


def test_the_search_looks_at_title_headline_symbol_id_and_reading(folder):
    save(results(folder), study_record("a00000000001"))
    save(results(folder), backtest_record("aaaaaaaaaaa1", created="2026-12-07T21:00:00+00:00"))
    assert [e["ref"] for e in L.entries(q="FIRST CANDLE")["entries"]] == ["result:aaaaaaaaaaa1"]
    assert L.entries(q="aaaaaaaaaaa1")["total"] == 1 and L.entries(q="close is above")["total"] == 1 and L.entries(q="spy")["total"] == 2
    assert L.entries(kind="study")["total"] == 1 and L.entries(kind="result")["total"] == 2 and L.entries(limit=1, offset=1)["entries"][0]["kind"] == "study"
    with pytest.raises(L.LibraryError):
        L.entries(kind="everything")


# ----------------------------------------------------------------------------- trades
def test_the_trades_of_a_backtest_are_compact_rows(folder):
    save(results(folder), backtest_record("aaaaaaaaaaa1"))
    out = L.trade_rows("aaaaaaaaaaa1")
    r = out["rows"][0]
    assert out["total"] == 3 and r["what"] == "486 call" and (r["entry_time"], r["exit_time"]) == ("09:35", "15:30")
    assert r["entry_price"] == 1.16 and r["exit_price"] == 2.68 and r["contracts"] == 1 and r["win"]
    assert round(r["pnl"], 2) == 150.6 and round(r["before_costs"], 2) == 152.0 and round(r["costs"], 2) == 1.4
    assert [x["exit_kind"] for x in out["rows"]] == ["on_time", "delayed", "settlement"]
    save(results(folder), study_record("bbbbbbbbbbb1"))
    with pytest.raises(L.LibraryError) as e:
        L.trade_rows("bbbbbbbbbbb1")
    assert e.value.kind == "invalid"


def test_one_trade_says_in_sentences_why_it_was_opened_and_closed_and_shows_the_stored_bars(folder):
    make_market(folder)
    save(results(folder), backtest_record("aaaaaaaaaaa1"))
    v = L.trade_view("aaaaaaaaaaa1", 1)
    entered = " ".join(v["why"]["entered"])
    assert ("At 09:35 SPY was at 485.53, above the session's open of 484.63, so the plan's condition for this position "
            "(the price at 09:35 New York time is above the open) held.") in v["why"]["entered"]
    assert "It bought 1 SPY 486 call expiring 1 Feb 2024 (the same day), at the recorded trade price of $1.16 (a trade recorded 120 seconds before the entry)" in entered
    assert "The plan's choice of contract: buy 1 call at the at-the-money strike, expiring the same day." in v["why"]["entered"]
    exited = " ".join(v["why"]["exited"])
    assert "closed by the plan's clock rule (close it at 15:30 New York time on the entry day)" in exited and "at 15:30 New York time" in exited
    assert "sold at the recorded trade price of $2.68" in exited and "Closed at the planned time, 15:30" in exited
    assert "exact age is not known" in exited          # an older record does not say how old the price was, and the page does not guess
    assert all(s[0].isupper() and s.endswith(".") for s in v["why"]["entered"] + v["why"]["exited"])
    u = v["underlying"]
    assert len(u["bars"]) == 390 and u["bars"][0][0] == ts(DAYS[0], "09:30") and u["date"] == DAYS[0]
    assert [m["label"] for m in u["marks"]] == ["entry", "first candle ends", "exit"]
    c = v["contracts"][0]
    assert c["label"] == "486 call exp 2024-02-01" and len(c["bars"]) == 4 and c["note"] == ""
    assert c["bars"][0][0] <= c["entry"]["t"] <= c["bars"][-1][0] + 60 and c["entry"]["recorded"] == 1.16 and c["exit"]["recorded"] == 2.68
    assert v["exit"]["kind"] == "on_time" and abs(v["costs"]["net"] - 150.6) < 1e-9 and v["legs"][0]["label"] == "bought 1 SPY 486 call exp 2024-02-01"


def test_a_delayed_and_a_settled_exit_are_said_as_such(folder):
    make_market(folder)
    save(results(folder), backtest_record("aaaaaaaaaaa1"))
    late = L.trade_view("aaaaaaaaaaa1", 2)
    assert late["exit"]["kind"] == "delayed" and late["exit"]["delay_seconds"] == 120
    assert late["exit"]["rule"].startswith("It was closed by ") and late["why"]["exited"][0] == late["exit"]["rule"]
    assert late["why"]["exited"][-1] == late["exit"]["note"] == (
        "The plan asked to close at 15:30. No trade had been recorded in the five minutes before, so it waited and closed 2 minutes "
        "later, at 15:32, the first minute with a recent trade.")
    row = late["row"]
    assert (row["exit_kind"], row["exit_delay_seconds"], row["exit_sessions_late"], row["exit_age_recorded"]) == ("delayed", 120, None, False)
    assert row["units"] == 1 and row["legs"] and {"side", "contracts", "strike", "right", "kind", "expiration"} <= set(row["legs"][0])
    assert "below the session's open of 490.00" in " ".join(late["why"]["entered"])
    settled = L.trade_view("aaaaaaaaaaa1", 3)
    assert "The SPY 492 call was settled at expiration at $0.00 a share, its value against the official close." in settled["why"]["exited"]
    assert settled["contracts"][0]["bars"] == [] and "No recorded" in settled["contracts"][0]["note"]
    with pytest.raises(L.LibraryError) as e:
        L.trade_view("aaaaaaaaaaa1", 9)
    assert e.value.kind == "not_found" and "numbered 1 to 3" in e.value.message


# ----------------------------------------------------------------------------- sessions, bars, comparison
def test_the_sessions_of_a_measure_come_from_its_stored_lists(folder):
    save(results(folder), study_record("bbbbbbbbbbb1"))
    out = L.session_rows("bbbbbbbbbbb1")
    assert out["total"] == 7 and [r["date"] for r in out["rows"]] == sorted(r["date"] for r in out["rows"])
    assert sum(r["outcome"] == "hit" for r in out["rows"]) == 5 and all(r["value"] is None for r in out["rows"])
    assert L.session_rows("bbbbbbbbbbb1", outcome="miss")["total"] == 2 and L.session_rows("bbbbbbbbbbb1", offset=5, limit=10)["rows"][0]["date"] == "2024-01-04"
    for bad in ({"measure": 1}, {"outcome": "maybe"}, {"limit": 0}):
        with pytest.raises(L.LibraryError):
            L.session_rows("bbbbbbbbbbb1", **bad)


def test_the_bars_of_one_session_with_the_previous_close(folder):
    make_market(folder)
    out = L.bars("spy", "2024-02-01")
    assert out["symbol"] == "SPY" and len(out["bars"]) == 390 and out["previous_close"] == 482.88
    assert L.bars("SPY", "2024-02-02")["previous_close"] == round(OPEN[DAYS[0]] + 2 + 0.05, 4)
    for args, kind in ((("QQQ", "2024-02-01"), "not_found"), (("SPY", "2024-02-03"), "not_found"), (("SPY", "1 Feb"), "invalid"), (("../x", "2024-02-01"), "invalid")):
        with pytest.raises(L.LibraryError) as e:
            L.bars(*args)
        assert e.value.kind == kind


def test_a_comparison_has_both_scopes_and_refuses_what_cannot_be_compared(folder):
    save(results(folder), backtest_record("aaaaaaaaaaa1"))
    save(results(folder), backtest_record("aaaaaaaaaaa2", trades=three_trades()[:2], question="Only two of them"))
    save(results(folder), study_record("bbbbbbbbbbb1"))
    c = L.compare_view(["aaaaaaaaaaa1", "aaaaaaaaaaa2"])
    assert c["scopes"]["full"]["sessions"] == 3 and c["scopes"]["common"]["sessions"] == 2 and len(c["pairs"]) == 1
    recosted = L.compare_view(["aaaaaaaaaaa1", "aaaaaaaaaaa2"], {"commission_per_contract": 0.0})
    assert all(i["recosted"] for i in recosted["items"]) and round(recosted["scopes"]["full"]["items"]["aaaaaaaaaaa1"]["net"], 2) == round(152.0 - 60.0 - 90.0, 2)
    for ids, kind in ((["aaaaaaaaaaa1"], "invalid"), (["aaaaaaaaaaa1", "aaaaaaaaaaa1"], "invalid"), (["aaaaaaaaaaa1", "bbbbbbbbbbb1"], "invalid"),
                      (["aaaaaaaaaaa1", "../../x"], "not_found")):
        with pytest.raises(L.LibraryError) as e:
            L.compare_view(ids)
        assert e.value.kind == kind


# ----------------------------------------------------------------------------- the live feed
def test_the_feed_says_hello_then_sends_a_head_when_one_appears_or_changes_and_stops_when_the_client_goes(folder):
    root = results(folder)
    save(root, study_record("a00000000001"))
    state = {"gone": False}

    async def gone():
        return state["gone"]

    async def run():
        got = []
        gen = L.stream_events(gone, root=root, every=0.01, keep_alive=0.05)
        assert (await gen.__anext__()) == "retry: 1000\n\n"  # first the page is told how soon to connect again after the stream ends
        got.append(await gen.__anext__())
        save(root, backtest_record("aaaaaaaaaaa1"))
        got.append(await gen.__anext__())
        save(root, withheld_backtest("ccccccccccc1"))
        got.append(await gen.__anext__())
        got.append(await gen.__anext__())  # nothing new: a keep-alive comment
        state["gone"] = True
        with pytest.raises(StopAsyncIteration):
            await gen.__anext__()
        return got
    got = asyncio.run(run())
    assert json.loads(got[0][len("data: "):]) == {"type": "hello", "count": 1}
    assert json.loads(got[1][len("data: "):])["head"]["result_id"] == "aaaaaaaaaaa1"
    withheld = json.loads(got[2][len("data: "):])["head"]
    assert withheld["result_id"] == "ccccccccccc1" and not re.search(r"\d", withheld["headline"])
    assert got[3] == ": keep-alive\n\n" and all(g.endswith("\n\n") for g in got)


# ----------------------------------------------------------------------------- the owner's own results (read only)
@pytest.fixture
def real(monkeypatch, tmp_path):
    monkeypatch.setattr(L, "results_dir", lambda: REAL)
    monkeypatch.setattr(L, "db_path", lambda: tmp_path / "no.db")  # the real database is not opened by the tests
    L.clear_cache()
    yield
    L.clear_cache()


@needs_real
def test_every_one_of_the_owners_results_gives_a_result_view(real):
    ids = sorted(p.name[:12] for p in REAL.glob("*.head.json"))
    assert len(ids) >= 39
    for rid in ids:
        v = L.result_view(rid)
        assert v["id"] == rid and v["answer"]["lead"] and (v["study"] or v["backtest"] or v["unconfirmed"])
    out = L.entries(kind="result", limit=1000)
    assert out["total"] == len(ids) and sum(g["count"] for g in out["groups"]) == len(ids)
    assert {e["ref"]: e for e in out["entries"]}["result:42581c8b3156"]["uses"] == ["573f04b44c79", "71be377dbe2a"]


@needs_real
def test_the_owners_first_candle_backtest_its_trades_and_one_trade_with_its_bars(real):
    from strata.data.store import MarketStore
    assert L.trade_rows("a056957201e7")["total"] == 706
    t1 = time.time()
    L.result_view("a056957201e7")
    assert time.time() - t1 < 0.5
    if not (REAL_DATA_DIR / "market").is_dir():
        pytest.skip("the owner's market store is not on this computer")
    v = L.trade_view("a056957201e7", 1, store=MarketStore(REAL_DATA_DIR / "market"))
    assert 380 <= len(v["underlying"]["bars"]) <= 390
    c = v["contracts"][0]
    assert c["bars"] and c["bars"][0][0] <= c["entry"]["t"] <= c["bars"][-1][0] and c["bars"][0][0] <= c["exit"]["t"] <= c["bars"][-1][0] + 60
    assert any("below the session's open of 477.65" in s for s in v["why"]["entered"])


@needs_real
def test_the_owners_study_sessions_and_four_strategy_comparison(real):
    s = L.session_rows("48f1880a8146", limit=20000)
    assert s["total"] == 2720 and sum(r["outcome"] == "hit" for r in s["rows"]) == 1385
    c = L.compare_view(["86c630f46065", "155f0c393fc0", "12c6f24bce80", "c4b95a2c9fb5"])
    common = {k: round(v["net"], 2) for k, v in c["scopes"]["common"]["items"].items()}
    assert c["scopes"]["full"]["sessions"] > c["scopes"]["common"]["sessions"] == 706
    assert common == {"86c630f46065": 5988.0, "155f0c393fc0": 1116.0, "12c6f24bce80": 1964.0, "c4b95a2c9fb5": -2908.0}


# ----------------------------------------------------------------------------- group titles, cards and the comparison offer
@pytest.fixture
def pacific(monkeypatch):
    """The server's clock in the owner's time zone (titles of groups made by time are in local time)."""
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_a_group_has_a_short_title_and_a_quiet_note_beside_its_label(folder, pacific):
    for rid, at in (("a00000000001", "2026-12-07T20:37:03+00:00"), ("a00000000002", "2026-12-07T21:05:27+00:00")):
        save(results(folder), study_record(rid, created=at))
    long_q = "Compare the first 5, 15, 30 and 60-minute candles against the direction of the rest of the session, " \
             "separately for each year since 2016"
    rec = study_record("a00000000003", created="2026-12-08T02:00:00+00:00",
                       origin={"via": "mcp", "session": "0123456789ab", "seq": 1, "conversation": "c0ffeec0ffee",
                               "consulted": [], "uses": [], "batch": None})
    rec["question"] = long_q
    save(results(folder), rec)
    groups = {g["id"]: g for g in L.entries()["groups"]}
    t = groups["ta00000000001"]
    assert t["title"] == "7 Dec 2026, 12:37 to 13:05" and t["label"].startswith("Grouped by time")
    assert t["note"] == "Saved within half an hour of each other. The conversation that made them was not recorded."
    c = groups["cc0ffeec0ffee"]
    assert c["title"].endswith("…") and len(c["title"]) <= 91 and long_q.startswith(c["title"][:-1])
    assert c["note"] == "A conversation with Claude Code, asked from this website."
    assert L.group("ta00000000001")["group"]["title"] == t["title"]
    assert L.time_title("2026-12-08T07:50:00+00:00", "2026-12-08T08:20:00+00:00") == "7 Dec 2026, 23:50 to 8 Dec 2026, 00:20"
    assert L.time_title("2026-12-07T20:37:03+00:00", "2026-12-07T20:37:50+00:00") == "7 Dec 2026, 12:37"


def facts(rid: str, rule: str, costs=(0.0, 0.0, 0.0), *, uses=False, created="2026-12-07T20:00:00+00:00", start="2024-01-18", **kw) -> dict:
    return {"id": rid, "kind": "backtest", "confirmed": True, "symbol": "SPY", "start": start, "end": "2026-12-04", "costs": costs,
            "rule": rule, "uses": uses, "created": created, **kw}


def test_the_comparison_offered_is_one_cost_setting_of_rules_that_share_symbol_and_period_preferring_no_costs():
    paid = (0.7, 3.0, 0.0)
    fs = [facts("a1", "A", paid), facts("b1", "B", paid), facts("c1", "C", paid), facts("a2", "A"), facts("b2", "B"),
          facts("a3", "A"),                                  # the same rule at the same costs again: kept once
          facts("s1", "A", uses=True), facts("s2", "B", uses=True),   # limited to the sessions of another result: left out
          facts("x1", "X", start="2020-01-02"), facts("w1", "W", confirmed=False), {**facts("st", "S"), "kind": "study"}]
    o = L.comparison_offer(fs)
    assert o["ids"] == ["a2", "b2"] and o["no_costs"] and o["count"] == o["of"] == 2
    assert o["what"] == "the 2 strategies tested on SPY from 18 Jan 2024 to 4 Dec 2026, with no costs"
    assert o["note"] == "The same strategies were also run at 1 other cost setting; the comparison page recalculates costs itself."
    # without a set at no cost: the largest set, said with its costs
    o = L.comparison_offer([f for f in fs if f["id"] not in ("a2", "b2", "a3")])
    assert o["ids"] == ["a1", "b1", "c1"] and not o["no_costs"] and o["what"].endswith("at $0.70 a contract and 3% slippage")
    # one rule only, or nothing comparable: no offer
    assert L.comparison_offer([facts("a1", "A"), facts("a2", "A", (0.7, 0.0, 0.0))]) is None
    assert L.comparison_offer([]) is None
    many = L.comparison_offer([facts(f"r{i:02d}", f"R{i}", created=f"2026-12-07T20:{i:02d}:00+00:00") for i in range(15)])
    assert many["count"] == 12 and many["of"] == 15 and many["ids"][0] == "r00" and "At most 12" in many["note"]


def test_a_small_curve_keeps_its_ends_its_lowest_and_its_highest_point():
    pts = [[f"d{i}", float(i % 50) - (500 if i == 333 else 0) + (900 if i == 777 else 0)] for i in range(1000)]
    out = L._thin(pts, 100)
    assert len(out) <= 104 and out[0] == pts[0] and out[-1] == pts[-1] and pts[333] in out and pts[777] in out
    assert L._thin(pts[:5], 100) == pts[:5]


def test_of_sets_of_the_same_size_the_comparison_offered_is_the_one_with_the_lowest_costs():
    # five rules run at three slippage settings, as one batch does: the five at the lowest costs, never "the first twelve"
    settings = ((0.7, 3.0, 0.0), (0.7, 1.0, 0.0), (0.7, 0.0, 0.0))
    fs = [facts(f"{r}{i}", r.upper(), c, created=f"2026-12-07T20:0{i}:00+00:00") for r in "abcde" for i, c in enumerate(settings)]
    o = L.comparison_offer(fs)
    assert o["ids"] == ["a2", "b2", "c2", "d2", "e2"] and o["count"] == o["of"] == 5 and not o["no_costs"]
    assert o["what"].endswith("at $0.70 a contract and no slippage")
    assert o["note"] == "The same strategies were also run at 2 other cost settings; the comparison page recalculates costs itself."
    # a larger set still wins over a cheaper, smaller one
    o = L.comparison_offer([f for f in fs if f["id"] not in ("d2", "e2")])
    assert len(o["ids"]) == 5 and o["what"].endswith("at $0.70 a contract and 1% slippage")


def test_a_card_names_the_batch_a_result_was_run_in_and_a_set_of_results_gets_the_offer_a_group_gets(folder):
    free = copy.deepcopy(PLAN)
    free["costs"] = {"commission_per_contract": 0.0, "slippage_percent": 0.0, "slippage_dollars": 0.0}
    other = copy.deepcopy(free)
    other["positions"] = other["positions"][:1]
    rec = backtest_record("a00000000002", created="2026-12-07T20:01:00+00:00", plan=free)
    rec["origin"] = {"via": "website", "batch": {"id": "5ad17da6d369", "index": 1, "of": 15, "label": " A 1% "}}
    assert L.card_of(rec)["batch"] == {"id": "5ad17da6d369", "index": 1, "of": 15, "label": "A 1%"}
    assert L.card_of(backtest_record("a00000000003"))["batch"] is None
    # one row of a table: the figures the answer sentence is made of, from the same trades, rounded as the sentence rounds
    row, trades = L.card_of(rec)["row"], rec["_trades"]
    net = sum(t["pnl"] for t in trades)
    took = sum((t.get("commissions") or 0) + (t.get("slippage") or 0) for t in trades)
    assert row["trades"] == len(trades) == 3 and row["after_costs"] == round(net, 2) and row["costs"] == round(took, 2)
    assert row["before_costs"] == round(net + took, 2)
    assert row["made_money_percent"] == round(100 * sum(1 for t in trades if t["pnl"] > 0) / 3, 1)
    assert L.card_of(study_record("a00000000001"))["row"] is None and L.card_of(withheld_backtest("a00000000004"))["row"] is None
    empty = copy.deepcopy(rec)
    empty["_trades"] = []
    assert L.card_of(empty)["row"] is None
    odd = copy.deepcopy(rec)
    odd["origin"]["batch"] = {"id": 7, "label": "x"}          # not a batch as the toolkit writes it
    assert L.card_of(odd)["batch"] is None
    odd["origin"]["batch"] = {"id": "5ad17da6d369", "index": "1", "label": ""}
    assert L.card_of(odd)["batch"] == {"id": "5ad17da6d369", "index": None, "of": None, "label": None}
    save(results(folder), rec)
    save(results(folder), backtest_record("a00000000003", created="2026-12-07T20:02:00+00:00", plan=other, question="Only the calls"))
    out = L.offer_for(["a00000000002", "a00000000003", "a00000000002", "ffffffffffff"])   # a repeat and one not stored
    assert out["offer"]["ids"] == ["a00000000002", "a00000000003"] and out["offer"]["no_costs"]
    assert L.offer_for(["a00000000002"]) == {"offer": None} and L.offer_for([]) == {"offer": None}
    with pytest.raises(L.LibraryError):
        L.offer_for(["a00000000002", "../etc/passwd"])


def test_the_cards_of_a_group_come_in_one_answer_with_the_offer_and_say_the_answer_without_the_wording(folder):
    free = copy.deepcopy(PLAN)
    free["costs"] = {"commission_per_contract": 0.0, "slippage_percent": 0.0, "slippage_dollars": 0.0}
    other = copy.deepcopy(free)
    other["positions"] = other["positions"][:1]
    save(results(folder), study_record("a00000000001", created="2026-12-07T20:00:00+00:00"))
    save(results(folder), backtest_record("a00000000002", created="2026-12-07T20:01:00+00:00", plan=free))
    save(results(folder), backtest_record("a00000000003", created="2026-12-07T20:02:00+00:00", plan=other, question="Only the calls"))
    w = withheld_backtest("a00000000004")
    w["created"] = "2026-12-07T20:03:00+00:00"
    save(results(folder), w)
    out = L.group_cards("ta00000000001")
    assert [e["ref"] for e in out["entries"]] == [f"result:a0000000000{i}" for i in range(1, 5)] and out["group"]["count"] == 4
    assert set(out["cards"]) == {f"a0000000000{i}" for i in range(1, 5)}
    s = out["cards"]["a00000000001"]
    assert s["answer"]["figure"]["value"] == "71.4%" and "5 of 7" in s["answer"]["figure"]["caption"]
    assert "close is above the open" not in json.dumps(s["answer"]) and s["question"] == "How often does SPY close above its open?"
    b = out["cards"]["a00000000002"]
    assert b["answer"]["lead"].startswith("Over 3 trades") and b["line"]
    assert b["picture"]["type"] == "equity" and len(b["picture"]["points"]) == 3
    wc = out["cards"]["a00000000004"]
    assert wc["status"] == "withheld" and wc["why"] and wc["picture"] is None
    assert not re.search(r"\d", json.dumps({k: wc[k] for k in ("answer", "why")}))
    assert out["offer"]["ids"] == ["a00000000002", "a00000000003"] and out["offer"]["no_costs"]
    assert L.result_card("a00000000002") == b
    # kept per file: asked again, nothing is read again until the file changes
    key = str(results(folder) / "a00000000002.json")
    kept = L._cards[key][2]
    # the card is kept per file; its `stale` is not (data added since and the engine change it while the file does not: w4 fix 4)
    # `subtitle` is worked out from every record file (V13 fix 6, w5-shell patch 3), so it is not kept with the card either
    assert "stale" not in kept and {**kept, "stale": b["stale"], "subtitle": b["subtitle"]} == b and "stale" in b
    L.group_cards("ta00000000001")
    assert L._cards[key][2] is kept
    with pytest.raises(L.LibraryError):
        L.result_card("../etc/passwd")


def test_a_study_by_groups_says_two_groups_in_words_and_draws_three_or_more_as_bars(folder):
    rec = study_record("a00000000001")
    rec["figures"]["groups"] = [
        {"label": "first 5-min candle green", "measure": {"type": "frequency", "k": 765, "n": 1392, "percent": 54.956896551724135}},
        {"label": "first 5-min candle red", "measure": {"type": "frequency", "k": 705, "n": 1328, "percent": 53.08734939759036}}]
    c = L.card_of(rec)
    assert c["answer"]["figure"] is None and c["picture"] is None
    text = " ".join(c["answer"]["short"])
    assert "55.0%" in text and "53.1%" in text and "765 of 1,392" in text
    rec["figures"]["groups"] += [{"label": "a group whose label is far too long to sit beside a bar on a card", "measure":
                                  {"type": "frequency", "k": 40, "n": 100, "percent": 40.0}},
                                 {"label": "tiny", "measure": {"type": "frequency", "k": 1, "n": 1, "percent": 100.0}}]
    c = L.card_of(rec)
    p = c["picture"]
    if p is not None:   # drawn unless the view model's sentences already say every group's figure
        assert p["type"] == "bars" and [x["label"] for x in p["items"]] == ["first 5-min candle green", "first 5-min candle red", "Group 3"]
        assert all(len(x["label"]) <= 40 and "..." not in x["label"] for x in p["items"]) and "far too long" in p["items"][2]["note"]


@needs_real
def test_the_owners_investigation_of_37_results_comes_in_one_quick_answer_offering_the_five_strategies_without_costs(real):
    t0 = time.time()
    out = L.group_cards("t9728d814db29")
    cold = time.time() - t0
    t0 = time.time()
    L.group_cards("t9728d814db29")
    warm = time.time() - t0
    assert len(out["cards"]) == 37 and cold < 3.0 and warm < 0.3
    assert out["offer"]["ids"] == ["86c630f46065", "155f0c393fc0", "12c6f24bce80", "c4b95a2c9fb5", "43c08969200c"]
    assert out["offer"]["no_costs"]
    assert out["group"]["title"] and len(out["group"]["title"]) < 40 and "not recorded" in out["group"]["note"]
    assert len(json.dumps(out)) < 400_000
    for c in out["cards"].values():
        assert "either (" not in json.dumps(c["answer"])
        if c["picture"] and c["picture"]["type"] == "bars":
            assert all(len(x["label"]) <= 40 for x in c["picture"]["items"])
    s = L.group_cards("t48f1880a8146")["cards"]["48f1880a8146"]
    assert s["answer"]["figure"]["value"] == "50.9%" and "1,385 of 2,720" in s["answer"]["figure"]["caption"]


def _sessions(year: int, n: int) -> list[str]:
    """`n` weekdays of a year, from its first Monday on (dates of a made-up study: only their year and order matter)."""
    from datetime import date, timedelta
    d = date(year, 1, 1)
    out = []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def test_a_share_with_nothing_drawn_beside_it_is_drawn_year_by_year_when_the_years_are_big_enough(folder):
    """Three years of 40 sessions each and one of 5: the three are drawn, each with its own count, the small year has no bar and
    the caption says so, and the line is the share over every session (the small year included)."""
    hits, misses = [], []
    for year, k in ((2021, 24), (2022, 20), (2023, 30)):
        days = _sessions(year, 40)
        hits += days[:k]
        misses += days[k:]
    small = _sessions(2024, 5)
    hits += small[:1]
    misses += small[1:]
    rec = study_record("a00000000001", hits=hits, misses=misses)
    ms = L.I.study_measures(rec)
    assert [(y["year"], y["n"]) for y in ms[0]["by_year"]] == [(2021, 40), (2022, 40), (2023, 40), (2024, 5)]
    p = L.card_of(rec)["picture"]
    assert p["type"] == "bars" and p["orientation"] == "vertical"
    assert [(x["label"], round(x["value"], 1), x["note"]) for x in p["items"]] == [
        ("2021", 60.0, "24 of 40 sessions."), ("2022", 50.0, "20 of 40 sessions."), ("2023", 75.0, "30 of 40 sessions.")]
    whole = 100 * 75 / 125
    assert p["reference"] == {"value": pytest.approx(whole), "label": "all years 60.0%"}
    # V13 fix 8 (users r2 contract C-2): the card uses the server's one year cutoff, 20 sessions (insight.YEAR_MIN_SESSIONS), as
    # the analysis and the answer do; it said 30 (the group cutoff). The years drawn here are the same (40, 40, 40; not 5).
    assert p["caption"] == "The 60.0% year by year (years of 20 sessions or more). The line marks all years together."
    # every year big enough: the caption has no such remark
    rec = study_record("a00000000001", hits=hits[:-1], misses=misses[:-4])
    assert L.card_of(rec)["picture"]["caption"] == "The 61.7% year by year. The line marks all years together."   # 74 of 120


def test_a_card_draws_a_year_at_the_same_cutoff_the_analysis_uses(folder):
    """V13 fix 8 (users r2 contract C-2): three years of 25 sessions each are drawn on the card, as the analysis's year sentence
    counts them (at least insight.YEAR_MIN_SESSIONS = 20); with the old card cutoff of 30 there was no picture at all."""
    hits, misses = [], []
    for year, k in ((2021, 10), (2022, 15), (2023, 20)):
        days = _sessions(year, 25)
        hits += days[:k]
        misses += days[k:]
    rec = study_record("a00000000001", hits=hits, misses=misses)
    p = L.card_of(rec)["picture"]
    assert p is not None and p["type"] == "bars" and [x["label"] for x in p["items"]] == ["2021", "2022", "2023"]
    assert L.I.YEAR_MIN_SESSIONS == 20


def test_a_share_over_too_few_years_of_thirty_sessions_has_no_picture(folder):
    rec = study_record("a00000000001")                        # two years, of 3 and 4 sessions
    assert [(y["year"], y["n"]) for y in L.I.study_measures(rec)[0]["by_year"]] == [(2023, 3), (2024, 4)]
    assert L.card_of(rec)["picture"] is None
    two = study_record("a00000000001", hits=_sessions(2021, 40)[:20] + _sessions(2022, 40)[:20], misses=_sessions(2021, 40)[20:] + _sessions(2022, 40)[20:])
    assert L.card_of(two)["picture"] is None                  # two big years are still fewer than three


@needs_real
def test_the_owners_first_candle_study_has_its_years_on_the_card(real):
    cards = [L.result_card(e["ref"].split(":", 1)[1]) for e in L.entries(kind="study", limit=200)["entries"]]
    drawn = [c for c in cards if c["picture"] and c["picture"].get("orientation") == "vertical"]
    assert drawn, "a study of one share over eleven years is among the owner's results"
    for c in drawn:
        assert len(c["picture"]["items"]) >= L.CARD_MIN_YEARS and all(0 <= x["value"] <= 100 for x in c["picture"]["items"])


def test_a_rows_figures_are_rounded_as_its_answer_sentence_rounds_them():
    # 49 of 400 trades made money (12.25%) and the costs were $0.125: both exact ties, which Python rounds to even and a
    # browser would round up; the row carries the sentence's rounding, so the browser has nothing left to round
    trades = [{"id": i, "entry_date": f"2024-01-{1 + i % 28:02d}", "pnl": (10.0 if i < 49 else -5.0), "commissions": 0.0,
               "slippage": (0.125 if i == 0 else 0.0)} for i in range(400)]
    rec = backtest_record("a0000000000f", trades=trades)
    card = L.card_of(rec)
    row, lead = card["row"], card["answer"]["lead"]
    assert row["costs"] == 0.12 and "costs took $0.12" in lead
    assert row["made_money_percent"] == 12.2 and "(12.2%)" in card["line"]
    assert f"lost {I.money(-row['after_costs'])} after costs" in lead and f"Before costs it lost {I.money(-row['before_costs'])}" in lead


def test_a_rows_cost_setting_is_said_in_words():
    free = copy.deepcopy(PLAN)
    free["costs"] = {"commission_per_contract": 0.0, "slippage_percent": 0.0, "slippage_dollars": 0.0}
    paid = copy.deepcopy(PLAN)
    paid["costs"] = {"commission_per_contract": 0.65, "slippage_percent": 1.0, "slippage_dollars": 0.0}
    assert L.card_of(backtest_record("a0000000000e", plan=free))["row"]["costs_words"] == "with no costs"
    assert L.card_of(backtest_record("a0000000000d", plan=paid))["row"]["costs_words"] == "at $0.65 a contract and 1% slippage"


def test_among_sets_with_no_costs_the_largest_is_offered_then_the_latest_made():
    fs = [facts("a1", "A"), facts("b1", "B")] + [{**facts(f"q{k}", f"Q{k}"), "symbol": "QQQ"} for k in range(5)]
    o = L.comparison_offer(fs)
    assert o["symbol"] == "QQQ" and o["of"] == 5
    late = [facts("c1", "C", start="2020-01-02", created="2026-12-07T21:00:00+00:00"),
            facts("d1", "D", start="2020-01-02", created="2026-12-07T21:01:00+00:00")]
    o = L.comparison_offer([facts("a1", "A"), facts("b1", "B")] + late)
    assert o["ids"] == ["c1", "d1"]


def test_the_note_names_other_cost_settings_only_when_the_chosen_strategies_were_run_there():
    paid, more = (0.65, 0.0, 0.0), (0.65, 1.0, 0.0)
    abc = [facts("a1", "A"), facts("b1", "B"), facts("c1", "C")]
    # an unrelated rule at another setting: nothing is said of it
    o = L.comparison_offer(abc + [facts("z1", "Z", paid)])
    assert o["ids"] == ["a1", "b1", "c1"] and o["note"] == ""
    # one of the three at another setting: some of them were
    o = L.comparison_offer(abc + [facts("a2", "A", paid)])
    assert o["note"] == "Some of these strategies were also run at other cost settings; the comparison page recalculates costs itself."
    # all three at one setting, one of them at another: only the setting at which every one was run is counted
    o = L.comparison_offer(abc + [facts("a2", "A", paid), facts("b2", "B", paid), facts("c2", "C", paid), facts("a3", "A", more)])
    assert o["note"] == "The same strategies were also run at 1 other cost setting; the comparison page recalculates costs itself."


def test_plans_that_differ_only_in_their_assumptions_are_one_rule():
    a = backtest_record("a0000000000c", created="2026-12-07T20:00:00+00:00")
    b = backtest_record("a0000000000b", created="2026-12-07T20:05:00+00:00")
    a["plan"]["assumptions"] = ["the whole stored history"]
    b["plan"]["assumptions"] = ["the whole stored history", "at the open: 09:31"]
    assert L._facts(a)["rule"] == L._facts(b)["rule"]
    assert L.comparison_offer([L._facts(a), L._facts(b)]) is None
