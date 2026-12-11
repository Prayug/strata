"""Runs the same questions as Strata study plans through the toolkit on the sandbox (step c).

Run with cwd backend/ and
  STRATA_DATA_DIR=<sandbox> STRATA_NO_DOTENV=1 STRATA_OFFLINE=1 STRATA_SECRET_STORE=file .venv/bin/python <this file> [names...]
Writes strata_<name>.json (the tool's answer) and rec_<name>.json (the stored record, with the lists of sessions) beside this file.
"""
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SANDBOX = "<scratch>/sandbox/recompute-studies"
assert os.environ.get("STRATA_DATA_DIR") == SANDBOX, "point STRATA_DATA_DIR at the sandbox"

from strata.data.store import MarketStore  # noqa: E402
from strata.plan.toolkit import Toolkit  # noqa: E402

PERIOD = {"start": "2016-01-04", "end": "2026-12-10"}


def study(**kw):
    return {"kind": "study", "symbol": "SPY", "period": PERIOD, **kw}


def cmp(left, op, right):
    return {"type": "compare", "left": left, "op": op, "right": right}


def lvl(base, pct):
    return {"type": "level", "base": base, "percent": pct}


def reach(level, side):
    return {"type": "reaches", "level": level, "side": side}


def race(stop, tgt, side="long"):
    if side == "long":
        a, b = reach(lvl("open", tgt), "at_or_above"), reach(lvl("open", -stop), "at_or_below")
    else:
        a, b = reach(lvl("open", -tgt), "at_or_below"), reach(lvl("open", stop), "at_or_above")
    return study(measure={"type": "race", "a": a, "b": b, "from": "open", "to": "close"})


P1030, P1500 = {"type": "price", "at": "10:30"}, {"type": "price", "at": "15:00"}
FH = {"type": "change", "from": "open", "to": P1030}
RED = cmp("day_change_percent", "<", 0)
STREAK = {"type": "streak", "of": RED, "ending_day": -1}

PLANS = {
    "1a_green_close_gt_open": study(measure={"type": "frequency", "outcome": cmp("close", ">", "open")}),
    "1b_green_close_gt_prev_close": study(measure={"type": "frequency", "outcome": cmp("day_change_percent", ">", 0)}),
    "2_weekday": study(measure={"type": "statistics", "value": "day_change_percent"}, split_by={"type": "weekday"}),
    "3_time_of_high": study(measure={"type": "time_distribution", "value": {"type": "time_of", "what": "high"}, "bucket_minutes": 30}),
    "4_time_of_low": study(measure={"type": "time_distribution", "value": {"type": "time_of", "what": "low"}, "bucket_minutes": 30}),
    "5_gap": study(measure=[{"type": "statistics", "value": "gap_percent"}, {"type": "statistics", "value": {"type": "math", "op": "abs", "of": ["gap_percent"]}}]),
    "6a_gap_up_fill": study(where=[cmp("gap_percent", ">", 0)], measure=[{"type": "count"}, {"type": "frequency", "outcome": {"type": "touches", "level": "prev_close", "side": "at_or_below", "from": "open", "to": "close"}}]),
    "6b_gap_down_fill": study(where=[cmp("gap_percent", "<", 0)], measure=[{"type": "count"}, {"type": "frequency", "outcome": {"type": "touches", "level": "prev_close", "side": "at_or_above", "from": "open", "to": "close"}}]),
    "7_first_vs_last_hour": study(measure=[{"type": "frequency", "outcome": cmp("close", ">", P1500)}, {"type": "statistics", "value": {"type": "change", "from": P1500, "to": "close"}}],
                                  groups=[{"label": "first hour up", "where": [cmp(FH, ">", 0)]}, {"label": "first hour down", "where": [cmp(FH, "<", 0)]}]),
    "7b_last_hour_all": study(measure=[{"type": "frequency", "outcome": cmp("close", ">", P1500)}, {"type": "statistics", "value": {"type": "change", "from": P1500, "to": "close"}}]),
    "8x_close_within_0.1pct_of_high": study(measure={"type": "frequency", "outcome": cmp("close", ">=", lvl("high", -0.1))}),
    "8y_close_top_tenth_of_range": study(measure={"type": "frequency", "outcome": cmp({"type": "math", "op": "divide", "of": [{"type": "math", "op": "subtract", "of": ["close", "low"]}, {"type": "math", "op": "subtract", "of": ["high", "low"]}]}, ">=", 0.9)}),
    "9_monday_after_red_friday": study(where=[{"type": "weekday", "days": ["mon"]}, {"type": "weekday", "days": ["fri"], "day": -1}, cmp("prev_day_change_percent", "<", 0)],
                                       measure={"type": "statistics", "value": "day_change_percent"}),
    "10_after_2pct_down": study(where=[cmp("prev_day_change_percent", "<=", -2)], measure=[{"type": "frequency", "outcome": cmp("day_change_percent", ">", 0)}, {"type": "statistics", "value": "day_change_percent"}]),
    "10h_after_2pct_down_whole_history": {"kind": "study", "symbol": "SPY", "where": [cmp("prev_day_change_percent", "<=", -2)],
                                          "measure": [{"type": "frequency", "outcome": cmp("day_change_percent", ">", 0)}, {"type": "statistics", "value": "day_change_percent"}]},
    "11a_after_3_red_at_least": study(where=[cmp(STREAK, ">=", 3)], measure={"type": "statistics", "value": "day_change_percent"}),
    "11b_after_3_red_exactly": study(where=[cmp(STREAK, "==", 3)], measure={"type": "statistics", "value": "day_change_percent"}),
    "12_break_prev_high": study(where=[{"type": "touches", "level": "prev_high", "side": "above", "from": "open", "to": "close"}],
                                measure=[{"type": "count"}, {"type": "frequency", "outcome": cmp("close", ">", "prev_high")}]),
    "13_long_1to1": race(0.5, 0.5), "13_long_1to2": race(0.5, 1.0), "13_long_2to1": race(1.0, 0.5),
    "13_short_1to2": race(0.5, 1.0, "short"), "13_short_1to1": race(0.5, 0.5, "short"),
    "14_tight_0.1": race(0.1, 0.1), "14_tight_0.05": race(0.05, 0.05), "14_tight_0.2": race(0.2, 0.2),
    "16_decline_1pct_recover": study(where=[{"type": "touches", "level": lvl("open", -1), "side": "at_or_below", "from": "open", "to": "close"}],
                                     measure=[{"type": "count"}, {"type": "frequency", "outcome": cmp("close", ">=", "open")}]),
}


def main():
    tk = Toolkit(store=MarketStore(Path(SANDBOX) / "market"), results=HERE / "results")
    names = sys.argv[1:] or list(PLANS)
    for name in names:
        t0 = time.time()
        out = tk.call("run_study", {"plan": PLANS[name]})
        dt = time.time() - t0
        (HERE / f"strata_{name}.json").write_text(json.dumps(out, indent=1, default=str))
        rid = out.get("result_id")
        if rid:
            try:
                rec = tk.results.load(rid)
                (HERE / f"rec_{name}.json").write_text(json.dumps(rec, indent=1, default=str))
            except Exception as e:  # noqa: BLE001
                print("   (record not loaded:", e, ")")
        if "error" in out:
            print(f"## {name}: ERROR {json.dumps(out['error'])[:1500]}")
            continue
        print(f"## {name}: {out.get('status')} [{dt:.1f}s] id={rid}")
        print("   reading:", out.get("reading"))
        print("   headline:", out.get("headline"))
        for n in out.get("notes") or []:
            print("   note:", n)
        fig = json.dumps(out.get("figures"), default=str)
        print("   figures:", fig[:1500])
        for m in out.get("more") or []:
            print("   more:", m.get("measure"), "|", m.get("headline"), "|", json.dumps(m.get("figures"), default=str)[:1500])


if __name__ == "__main__":
    main()
