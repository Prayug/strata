"""V13 fix 6 (w6-backend): what the pages and the assistant say of engine 7.2.3's new fields, the lab list the assistant reads, and
stored futures results. Every record here is SYNTHETIC, written by hand to the shapes the engine and the futures runner store.

- a target or stop carried out later than the minute its level was reached (the trade's `price_exit`, engine 7.2.3) is said so on
  its row, in its trade view and to the assistant, never as made at the planned time (users r1 A2);
- "what to be careful about" counts the late price exits, says when the slippage charged averaged under a cent a share (in cents,
  with the break-even beside it, from the engine's `fill_slippage_per_share`), and states the trigger basis (ranks 1, 2, 14);
- the assistant's list of lab findings has the Discover page's rows, order and counts;
- a futures record that names flat_at on a trade the end of the stored data closed carries a notice; the record is not rewritten;
- a futures run in which nothing qualified is a confirmed "none" whose lead says why.
"""
from __future__ import annotations

import copy
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from strata.plan import insight as I
from strata.plan import library as L
from strata.plan import toolkit as TK

NY = ZoneInfo("America/New_York")


def ts(h: int, m: int, day: int = 19) -> int:
    return int(datetime(2024, 11, day, h, m, tzinfo=NY).timestamp())


def late_stop() -> dict:
    """The users' 3b9f44c8130f trade 164 as engine 7.2.3 records it (figures from w5-ENG-exits.md): the stop's level was reached at
    13:43 on the legs' last known prices; the 575 put had not traded, so it was carried out at 13:54."""
    return {"id": 164, "entry_date": "2024-11-19", "entry_ts": ts(10, 0), "exit_ts": ts(13, 54), "exit_requested_ts": ts(13, 43),
            "exit_kind": "delayed", "exit_reason": "stop_loss", "pnl": -183.52, "commissions": 5.2, "slippage": 2.0, "units": 1,
            "strategy": "iron_condor", "legs": [], "flags": [], "trigger_basis": "recorded",
            "price_exit": {"reason": "stop_loss", "condition_ts": ts(13, 43), "decided_ts": ts(13, 54), "carried_out_ts": ts(13, 54),
                           "late_seconds": 660, "late": True, "waited_for": ["575 put"], "level_pnl": -74.0, "pnl_carried_out": -170.0,
                           "beyond_level_dollars": 96.0}}


def on_time_target() -> dict:
    return {"id": 2, "entry_date": "2024-01-26", "entry_ts": ts(10, 0, 26), "exit_ts": ts(10, 29, 26), "exit_requested_ts": ts(10, 29, 26),
            "exit_kind": "on_time", "exit_reason": "profit_target", "pnl": 3.4, "commissions": 2.6, "slippage": 4.0, "units": 1,
            "strategy": "put_credit_spread", "legs": [], "flags": [], "trigger_basis": "recorded",
            "price_exit": {"reason": "profit_target", "condition_ts": ts(10, 29, 26), "decided_ts": ts(10, 29, 26),
                           "carried_out_ts": ts(10, 29, 26), "late_seconds": 0, "late": False, "waited_for": [], "level_pnl": 4.0,
                           "pnl_carried_out": 5.0}}


LATE = {"recorded": True, "price_exits": 148, "count": 10, "stops": 10, "median_wait_minutes": 2.5, "longest_wait_minutes": 82.0,
        "loss_beyond_stop_dollars": 378.0, "example": {"trade": 164, "entry_date": "2024-11-19", "reason": "stop_loss", "waited_for": ["575 put"]}}


def record(**fig) -> dict:
    return {"result_id": "aaaaaaaaaaaa", "kind": "backtest", "status": "confirmed", "check": {"agree": True, "checks": []},
            "plan": {"exits": {"stop_loss": {"percent": 200}}, "costs": {"slippage_percent": 3}},
            "figures": {"trigger_basis": "recorded", "late_price_exits": LATE, "fill_slippage_per_share": 0.004745, **fig}}


# ----------------------------------------------------------------------------- one trade's exit
def test_a_stop_carried_out_late_says_when_it_was_reached_and_which_leg_was_waited_for_never_on_time():
    d = I.exit_detail(late_stop())
    assert d["kind"] == "delayed" and d["label"] == "carried out late"
    assert d["late_price_exit"]["words"] == "reached 13:43, carried out 11 minutes later: the 575 put had not traded"
    assert d["late_price_exit"]["minutes_later"] == 11 and d["late_price_exit"]["beyond_level_dollars"] == 96.0
    assert "reached at 13:43" in d["note"] and "575 put" in d["note"] and "11 minutes later" in d["note"] and "13:54" in d["note"]
    assert "planned time" not in d["note"] and "on time" not in d["note"]


def test_the_trade_row_and_the_assistants_row_carry_the_same_exit_words():
    row = L.trade_row(late_stop())
    assert row["exit_words"] == "stop, reached 13:43, carried out 11 minutes later: the 575 put had not traded"
    assert row["exit_late"]["waited_for"] == ["575 put"]
    mine = TK._trade_row(late_stop())
    assert mine["exit_words"] == row["exit_words"] and mine["exit_late"] == row["exit_late"]
    assert "exit_late" in TK.exit_kinds_words([late_stop()])


def test_a_price_exit_made_at_the_minute_its_level_was_reached_has_no_late_exit():
    t = on_time_target()
    assert I.late_exit(t) is None and L.trade_row(t)["exit_late"] is None
    assert L.trade_row(t)["exit_words"] == "profit target, on time"
    assert "exit_late" not in TK._trade_row(t)


def test_a_record_made_before_engine_7_2_3_gets_no_late_exit_guessed():
    t = late_stop()
    del t["price_exit"], t["trigger_basis"]
    assert I.late_exit(t) is None and I.exit_detail(t)["label"] == "later than planned"


# ----------------------------------------------------------------------------- what to be careful about
def test_the_late_price_exits_finding_gives_the_count_the_median_and_longest_wait_and_the_loss_beyond_the_stops():
    f = I.late_exits_finding(record())
    assert f["id"] == "late_price_exits" and f["tone"] == "caution"
    assert "10 of the 148" in f["text"] and "median wait 2.5 minutes" in f["text"] and "longest 82 minutes" in f["text"]
    assert "$378.00 more than their stop levels" in f["text"] and "575 put" in f["text"]
    assert I.late_exits_finding(record(late_price_exits={**LATE, "count": 0})) is None
    assert I.late_exits_finding(record(late_price_exits={**LATE, "recorded": False})) is None  # not known is not none


def test_slippage_under_a_cent_is_said_in_cents_from_the_engines_figure_with_the_break_even_beside_it():
    f = I.sub_tick_slippage([], record(), 1.25)
    assert f["numbers"]["basis"] == "engine" and f["numbers"]["slippage_cents_per_share"] == 0.47
    assert "$0.005 a share ($0.47 a contract of 100 shares)" in f["text"] and "(0.47 of a cent a share)" in f["text"] and "about 1.2% of each price" in f["text"]
    assert I.sub_tick_slippage([], record(fill_slippage_per_share=0.01)) is None
    assert "break-even" in I.sub_tick_slippage([], record())["text"]


def test_the_trigger_basis_is_stated_only_when_the_record_says_it():
    assert I.trigger_basis_words(record()) == "Targets and stops are checked on recorded prices; slippage is charged on the fills."
    assert I.trigger_basis_words(record(trigger_basis=None)) is None
    assert "prices after slippage" in I.trigger_basis_words(record(trigger_basis="mixed"))


def test_the_exits_finding_counts_late_targets_and_stops_apart_and_never_as_made_at_the_planned_time():
    rec = record()
    rec["_trades"] = [late_stop(), on_time_target()]
    got = {f["id"]: f for f in I.backtest(rec)["findings"]}
    assert "late_price_exits" in got and "trigger_basis" in got and "slippage_under_a_tick" in got
    ex = got["exits"]
    assert ex["numbers"]["price_exits_carried_out_late"] == 1
    assert "1 was a target or stop carried out later than the minute the level was reached" in ex["text"]
    assert "made later than planned, at the first recent trade" not in ex["text"]


# ----------------------------------------------------------------------------- the lab list the assistant reads
def _finding(fid: str, cls: str, dev: float, val: float, trades: int = 150) -> dict:
    return {"id": fid, "classification": cls, "hypothesis": f"synthetic hypothesis {fid}", "family": f"fam-{fid}",
            "development": {"id": f"ev-{fid}-d", "metrics": {"trades": trades, "mean_bp": dev}},
            "validation": {"id": f"ev-{fid}-v", "metrics": {"trades": 60, "mean_bp": val}}}


def test_the_assistants_lab_list_has_the_discover_pages_rows_order_and_counts(tmp_path):
    from strata.api.lab_api import listing
    from strata.lab import investigate as LI
    from strata.lab import tools as LT
    lab = LI.Lab(tmp_path / "lab", data=None)
    (lab.root / "findings").mkdir(parents=True)
    rows = [_finding("A-reversed", "Exploratory", 30.0, -5.0), _finding("B-kept", "Exploratory", 10.0, 4.0),
            _finding("C-weaker-class", "Inconclusive", 50.0, 2.0)]
    for r in rows:
        (lab.root / "findings" / f"{r['id']}.json").write_text(json.dumps(r))
    page = listing(lab)
    told = LT.call(lab, "lab_findings", {})
    assert [f["id"] for f in told["findings"]] == [f["id"] for f in page["findings"]]
    assert told["total"] == page["total"] and told["trials_program"] == page["trials_program"]
    # the reversed finding is after the one that kept its sign, though its development mean is higher (the old list put it first)
    ids = [f["id"] for f in told["findings"]]
    assert ids.index("B-kept") < ids.index("A-reversed")
    assert next(f for f in told["findings"] if f["id"] == "A-reversed")["reversed_in_validation"] is True


# ----------------------------------------------------------------------------- futures records
def _futures_cut_record() -> dict:
    """A futures backtest stored before engine rule 9: its last trade ended at 12:05 UTC (07:05 New York) when the bars stopped,
    but is named flat_at, whose clock is 09:30 New York."""
    return {"result_id": "bbbbbbbbbbbb", "kind": "backtest", "asset_class": "future", "status": "confirmed", "check": {"agree": True},
            "plan": {"bar_minutes": 5, "exits": {"flat_at": {"clock": "09:30", "zone": "America/New_York"}}},
            "notes": ["Data: synthetic."], "figures": {"trades": 2},
            "_trades": [{"id": 1, "trade_date": "2026-12-09", "entry_time": "2026-12-09T13:00:00Z", "exit_time": "2026-12-09T14:30:00Z",
                         "exit_reason": "flat_at", "pnl": 10.0},
                        {"id": 2, "trade_date": "2026-12-10", "entry_time": "2026-12-10T11:00:00Z", "exit_time": "2026-12-10T12:05:00Z",
                         "exit_reason": "flat_at", "pnl": -5.0}]}


def test_a_futures_record_naming_flat_at_on_a_trade_the_end_of_the_data_closed_carries_a_notice_and_is_not_rewritten():
    from strata.futures import tools as FT
    rec = _futures_cut_record()
    before = copy.deepcopy(rec)
    assert FT.cut_by_data_end(rec) == {2}
    b = FT.brief(rec)
    assert FT.END_OF_DATA_NOTICE in b["notes"] and b["exits"]["end_of_data"]["trades"] == 1 and b["exits"]["flat_at"]["trades"] == 1
    assert b["closed_by_end_of_data"]["trades"][0]["id"] == 2
    rows = {t["id"]: t for t in FT.trades(rec)["items"]}
    assert rows[2]["exit_reason"] == "end_of_data" and rows[2]["exit_reason_stored"] == "flat_at" and rows[1]["exit_reason"] == "flat_at"
    assert FT.trade(rec, 2)["notice"] == FT.END_OF_DATA_NOTICE and "notice" not in FT.trade(rec, 1)
    assert FT.END_OF_DATA_NOTICE in FT.library_view(rec)["notes"]
    assert rec == before


def test_a_futures_study_in_which_no_date_qualified_is_a_confirmed_none_whose_lead_says_why():
    from strata.futures import tools as FT
    rec = {"result_id": "cccccccccccc", "kind": "study", "asset_class": "future", "status": "empty", "check": {"agree": True},
           "headline": "On 0 qualifying dates the later window rose on n/a, mean change n/a points.",
           "trade_dates": {"in_period": 67, "used": 0}, "left_out": {"windows_overlap": 67}, "figures": {"dates": 0}}
    lead = FT.empty_lead(rec)
    assert lead.startswith("No trade date qualified: of the 67 trade dates in the period, none could be used (67 because")
    assert "overlap" in lead and "n/a" not in lead
    v = FT.library_view(rec)
    assert v["empty"] is True and v["empty_lead"] == lead
    b = FT.brief(rec)
    assert b["empty"] is True and b["answer"] == lead and "unconfirmed" not in b
    assert FT.library_view({**rec, "status": "withheld", "check": {"agree": False}}).get("empty") is None


def test_a_late_stop_that_ended_in_a_settlement_is_said_settled_and_counted_once():
    # the users' 3b9f44c8130f has 10 late stops, 2 of them carried out by the settlement (exit_kind settlement): the exits finding
    # once read "-2 were made later than planned" (seen on the engineer's 7.2.3 record, fixed here)
    t = late_stop()
    t.update({"id": 7, "exit_kind": "settlement"})
    assert I.late_exit(t)["settled"] is True
    assert I.exit_words(t) == "stop, reached 13:43; the 575 put did not trade again, so it was settled at expiration"
    rec = record()
    rec["_trades"] = [late_stop(), t, on_time_target()]
    ex = next(f for f in I.backtest(rec)["findings"] if f["id"] == "exits")
    assert ex["numbers"]["price_exits_carried_out_late"] == 1 and "-" not in ex["text"].replace("one-", "")
