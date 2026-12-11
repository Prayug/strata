"""V13 fix 7, users r2 A14: an opening-range level_break study said "Broken on 76.6% of 128 trade dates" for 64 trade dates with both
levels measured (128 side-days), and led with "reversal first" when continuation was asked; a 66-trade backtest page said "132 trades
compared". Both are said from the stored record when it is read; no figure changes. Every record below is synthetic."""
from __future__ import annotations

import copy


def _level_break_record() -> dict:
    """SYNTHETIC: 3 trade dates, both levels of each measured (6 side-days)."""
    rows = [{"trade_date": d, "side": s} for d in ("2026-11-02", "2026-11-03", "2026-11-04") for s in ("high", "low")]
    figs = {"all": {"dates": 6, "broken": 5, "broken_percent": 83.3, "reversal_first": 1, "continuation_first": 1, "reversal_percent": 50.0,
                    "continuation_percent": 50.0, "undecided_in_break_bar": 3, "both_in_one_bar": 0, "reversal_percent_low": 20.0,
                    "reversal_percent_high": 80.0}}
    return {"result_id": "eeeeeeeeeeee", "kind": "study", "asset_class": "future", "status": "confirmed", "symbol": "ES", "check": {"agree": True},
            "plan": {"kind": "futures_study", "symbol": "ES", "measure": {"type": "level_break", "side": "both"}},
            "headline": "Broken on 83.3% of 6 trade dates; of the breaks, reversal first 50.0% and continuation first 50.0% of the 2 decided.",
            "figures": figs, "trade_dates": {"in_period": 3, "used": 3}, "_rows": rows, "notes": ["Data: SYNTHETIC."], "series": {}}


def test_a_level_break_headline_counts_side_days_and_trade_dates_and_leads_with_continuation():
    from strata.futures.run import headline
    s = headline(_level_break_record())
    assert s.startswith("Broken on 83.3% of 6 side-days (3 trade dates); of the breaks, continuation first 50.0%")
    assert s.index("continuation first") < s.index("reversal first")
    assert "of 6 trade dates" not in s


def test_a_level_break_on_one_level_a_date_still_counts_trade_dates():
    from strata.futures.run import headline
    rec = _level_break_record()
    rec["_rows"] = rec["_rows"][::2]
    rec["figures"]["all"]["dates"] = 3
    assert headline(rec).startswith("Broken on 83.3% of 3 trade dates;")


def test_a_stored_level_break_record_reads_with_the_corrected_words_and_is_not_rewritten(monkeypatch):
    from strata.futures import web
    rec = _level_break_record()
    before = copy.deepcopy(rec)
    monkeypatch.setattr(web, "_record", lambda rid: rec)
    page = web.result_page("eeeeeeeeeeee")
    assert "6 side-days (3 trade dates)" in page["headline"]
    assert rec == before, "the stored record is read, never rewritten"


def test_a_backtest_page_says_each_trade_was_compared_under_both_conventions(monkeypatch):
    from strata.futures import web
    rec = {"result_id": "ffffffffffff", "kind": "backtest", "asset_class": "future", "status": "confirmed", "symbol": "ES",
           "check": {"agree": True, "trades_compared": 132, "differences_total": 0}, "plan": {"account": {"equity": 50_000.0}, "exits": {}},
           "headline": "66 trades.", "figures": {"trades": 66, "max_drawdown_dollars": 0.0}, "equity": [], "_trades": [], "series": {}}
    monkeypatch.setattr(web, "_record", lambda rid: copy.deepcopy(rec))
    assert web.result_page("ffffffffffff")["check"]["trades_compared_words"] == "66 trades × 2 conventions, 132 compared"
    rec["check"]["trades_compared"] = 131
    assert web.result_page("ffffffffffff")["check"]["trades_compared_words"] == (
        "66 trades under the conservative convention and 65 under the optimistic, 131 compared")


def test_each_distance_of_the_plan_is_given_in_dollars_for_the_contract_and_its_micro_or_mini():
    """Users r2 B5: asked three times for "10 points = $500 on ES, $50 on MES", the tools gave only dollars a point."""
    from strata.futures.web import distance_dollars
    got = distance_dollars({"kind": "futures_study", "symbol": "ES", "measure": {"type": "level_break", "continuation": {"points": 10.0}}})
    assert got == [{"part": "measure.continuation", "label": "the continuation distance", "points": 10.0,
                    "per_contract": [{"root": "ES", "dollars": 500.0}, {"root": "MES", "dollars": 50.0}],
                    "words": "The continuation distance: 10 points (40 ticks) = $500 a contract on ES, $50 on MES"}]
    bt = distance_dollars({"kind": "futures_backtest", "symbol": "MNQ", "exits": {"stop": {"ticks": 8}, "targets": [{"distance": {"percent": 0.5}}]}})
    assert bt[0]["per_contract"] == [{"root": "MNQ", "dollars": 4.0}, {"root": "NQ", "dollars": 40.0}] and bt[0]["points"] == 2.0
    assert bt[1]["points"] is None and "differs from entry to entry" in bt[1]["words"], "a percent distance has no fixed dollar value"


def _rth_frame(overnight: bool):
    """SYNTHETIC 1-minute NQ bars, 09:30-16:00 New York on 1-4 Dec 2026 (390 a day), plus 30 bars from 03:00 when `overnight`."""
    from datetime import datetime, timedelta, timezone

    import polars as pl

    from strata.futures import sessions
    rows = []
    for day in (1, 2, 3, 4):
        t0 = datetime(2026, 12, day, 14, 30, tzinfo=timezone.utc)  # 09:30 New York (EST)
        rows += [t0 + timedelta(minutes=i) for i in range(390)]
        if overnight:
            rows += [datetime(2026, 12, day, 8, 0, tzinfo=timezone.utc) + timedelta(minutes=i) for i in range(30)]
    rows.sort()
    f = pl.DataFrame({"ts": rows, "open": [100.0] * len(rows), "high": [100.25] * len(rows), "low": [99.75] * len(rows),
                      "close": [100.0] * len(rows), "volume": [5.0] * len(rows)}).with_columns(pl.col("ts").dt.cast_time_unit("us"))
    return f.with_columns(sessions.trade_date_expr().alias("trade_date"))


def test_the_import_check_warns_when_a_file_holds_regular_hours_only():
    """Users r2 A14: a June file without overnight bars showed "3 short sessions (early closes)" and the check said nothing to warn about."""
    from strata.futures import quality, specs
    from strata.futures import types as T
    info = T.SeriesInfo(provider="import", series_id="NQZ2026", root="NQ", kind="contract", res="1m", bar_seconds=60)
    rth = quality.report(_rth_frame(False), info, specs.get("NQ"))
    assert rth["bars_outside_regular_hours"] == 0
    assert any(w.startswith("no bars outside 09:30-16:00 New York") for w in rth["warnings"]), rth["warnings"]
    full = quality.report(_rth_frame(True), info, specs.get("NQ"))
    assert full["bars_outside_regular_hours"] == 120 and not any("09:30-16:00" in w for w in full["warnings"])
