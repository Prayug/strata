"""Saved results, second round (V14): a plan asked again is answered from the data as it is stored now, whatever part of it changed; what an
assistant reads of a futures study is what it asked for; a finished result is not lost, and what changed between two plans is said rightly."""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from strata.data.store import MarketStore, minutes_to_daily
from strata.futures import specs
from strata.futures import tools as FT
from strata.futures.store import FuturesStore
from strata.plan import affected as AF
from strata.plan import followup as FU
from strata.plan import library as L
from strata.plan import toolkit as T
from strata.plan.worker import Inline
from tests.test_v13_futures_plan_tools import BT, ST, _bars
from tests.test_v14_results import DAYS, PLAN, SYM, _backtest_kit, _nothing_kept, closed, kit, library_routes, put_daily, read_table, stale_now  # noqa: F401  (fixtures, and a small options kit)

PRICES = ("open", "high", "low", "close")
FREE = {"commission_per_side": 0, "slippage_ticks": 0}
# long at the open of the bar at 10:00 New York: it first falls 1 point and closes 6 higher, or first rises: a five-minute bar cannot say
OPEN_BAR = {**BT, "direction": "long", "entry": {"type": "at_time", "at": "10:00"}, "exits": {"stop": 1, "targets": [{"distance": 4}], "flat_at": "16:00"}, "costs": FREE}


def minutes_of(five: pl.DataFrame) -> pl.DataFrame:
    """Five one-minute bars inside each five-minute one: at its open, up to its high, down to its low, back to its close, and there."""
    legs = [("open", "open"), ("open", "high"), ("high", "low"), ("low", "close"), ("close", "close")]
    return pl.concat([five.select((pl.col("ts") + pl.duration(minutes=k)).alias("ts"), pl.col(a).alias("open"), pl.max_horizontal(a, b).alias("high"),
                                  pl.min_horizontal(a, b).alias("low"), pl.col(b).alias("close"), pl.lit(20.0).alias("volume"), pl.col("open_interest"))
                      for k, (a, b) in enumerate(legs)]).sort("ts")


def whole(df: pl.DataFrame, minutes: int) -> pl.DataFrame:
    """The same prices in bars of `minutes`."""
    return df.with_columns(pl.col("ts").dt.truncate(f"{minutes}m").alias("b")).group_by("b", maintain_order=True).agg(
        pl.col("open").first(), pl.col("high").max(), pl.col("low").min(), pl.col("close").last(), pl.col("volume").sum()).rename({"b": "ts"})


def put_bars(store: MarketStore, series: str, res: str, df: pl.DataFrame, provider: str = "synthetic", expires: str = "2026-12-18") -> None:
    FuturesStore(store).write_bars(provider, series, res, df, root=series[:2], asset_class="future", series_kind="contract", contract=series, expiration=expires,
                                   synthetic=True, adjustment="none")
    AF.clear()


@pytest.fixture
def futures(tmp_path) -> T.Toolkit:
    """Five trade dates of five-minute NQ bars, 30 November to 4 December 2026."""
    root = tmp_path / "futures"
    m = MarketStore(root / "market")
    put_bars(m, "NQZ2026", "5m", _bars(6))
    return T.Toolkit(store=m, results=root / "plan_results", runner=Inline(m.root), db_path=root / "app.db", runs_dir=root / "results", origin={"via": "website", "conversation": None})


def ask(tk, plan: dict) -> tuple[dict, dict]:
    """(the answer, the stored record) of a futures plan."""
    got = tk.call("run_study" if plan["kind"] == "futures_study" else "run_backtest", {"plan": plan, "question": "asked"})
    assert "error" not in got, got
    return got, json.loads((tk.results.root / f"{got['result_id']}.json").read_text())


# ----------------------------------------------------------------------------- what a futures result is a calculation of
def test_a_futures_test_asked_again_after_finer_bars_were_stored_is_calculated_with_them(futures):
    first, was = ask(futures, OPEN_BAR)
    assert was["ambiguous"]["bars"] == 5 and was["figures"]["net_pnl"] == 5 * -1 * 20, "the stop is assumed on each of the five dates"
    before = (futures.results.root / f"{first['result_id']}.json").read_bytes()
    put_bars(futures.store, "NQZ2026", "1m", minutes_of(_bars(6)))  # each bar rises first: the target came first
    again, now = ask(futures, OPEN_BAR)
    assert now["figures"]["net_pnl"] == 5 * 4 * 20 and again["result_id"] != first["result_id"] and "reused" not in again
    third, _ = ask(futures, OPEN_BAR)
    assert third["result_id"] == again["result_id"] and "reused" in third, "asked once more on the same bars, the stored one is handed back"
    assert (futures.results.root / f"{first['result_id']}.json").read_bytes() == before


def test_a_study_beside_another_instrument_is_calculated_again_when_that_one_s_bars_are_others(futures):
    plan = {"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "period": {"start": "2026-11-30"}, "measure": {"type": "relationship", "other": "ES", "lags": 0}}
    nq = _bars(6)
    put_bars(futures.store, "ESZ2026", "5m", nq)
    first, was = ask(futures, plan)
    assert was["figures"]["correlation"] == pytest.approx(1.0), "the same bars under two names"
    base = nq["open"][0]
    turned = nq.with_columns(*[(2 * base - pl.col(b)).alias(a) for a, b in zip(PRICES, ("open", "low", "high", "close"))])
    put_bars(futures.store, "ESZ2026", "5m", turned)
    again, now = ask(futures, plan)
    assert now["figures"]["correlation"] == pytest.approx(-1.0, abs=0.001) and again["result_id"] != first["result_id"] and "reused" not in again
    assert stale_now(futures, first["result_id"])["level"] == "data"
    assert ask(futures, plan)[0]["result_id"] == again["result_id"]


def test_a_contract_that_is_worth_another_amount_a_point_gives_a_new_result(futures):
    """A micro without bars of its own reads its mini's: the bars, and all that is set for the mini, stay the same."""
    plan = {**OPEN_BAR, "symbol": "MNQ"}
    first, was = ask(futures, plan)
    specs.save_user_spec(futures.store, replace(specs.get("MNQ", futures.store), multiplier=5.0))
    again, now = ask(futures, plan)
    assert (was["figures"]["net_pnl"], now["figures"]["net_pnl"]) == (5 * -1 * 2, 5 * -1 * 5)
    assert again["result_id"] != first["result_id"] and "reused" not in again


def test_the_futures_tools_of_their_own_name_a_result_by_all_it_read_too(futures):
    results = futures.results.root
    one = FT.run(OPEN_BAR, futures.store, results=results)["record"]
    assert FT.run(OPEN_BAR, futures.store, results=results)["record"]["result_id"] == one["result_id"]
    put_bars(futures.store, "NQZ2026", "1m", minutes_of(_bars(6)))
    two = FT.run(OPEN_BAR, futures.store, results=results)["record"]
    assert two["result_id"] != one["result_id"] and (one["figures"]["net_pnl"], two["figures"]["net_pnl"]) == (-100, 400)


def test_a_stored_answer_is_not_handed_back_when_the_calculation_just_made_says_another(futures):
    """Whatever it was that changed: a futures plan is calculated each time it is asked, so the two answers can be compared."""
    first, was = ask(futures, OPEN_BAR)
    p = futures.results.root / f"{first['result_id']}.json"
    was["figures"]["net_pnl"] = 12345.0
    p.write_text(json.dumps(was))
    again, now = ask(futures, OPEN_BAR)
    assert again["result_id"] != first["result_id"] and now["figures"]["net_pnl"] == -100 and "reused" not in again
    assert json.loads(p.read_text())["figures"]["net_pnl"] == 12345.0, "what is stored is never written over"
    assert ask(futures, OPEN_BAR)[0]["result_id"] == again["result_id"]


def test_the_same_futures_plan_on_the_same_bars_is_handed_back_whatever_its_kind(futures):
    put_bars(futures.store, "ESZ2026", "5m", _bars(6))
    put_bars(futures.store, "NQZ2026", "1m", minutes_of(_bars(6)))
    window = {"session": "london"}
    plans = [OPEN_BAR, BT, ST, *({"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "measure": m} for m in (
        {"type": "relationship", "other": "ES"}, {"type": "opening_range", "minutes": 30}, {"type": "sessions", "windows": [window]},
        {"type": "level_break", "of": {"session": "asia"}, "watch": window, "continuation": 4}))]
    for plan in plans:
        first, _ = ask(futures, plan)
        again, _ = ask(futures, plan)
        assert again["result_id"] == first["result_id"] and "reused" in again, plan
    assert len(list(futures.results.root.glob("*.head.json"))) == len(plans)


def test_a_study_beside_another_instrument_says_when_that_one_s_bars_were_stored_for_more_of_its_dates(futures):
    """NQ has five trade dates and ES the first four: the study uses four. The ES bars of the fifth put it into the same study."""
    beside = {"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "measure": {"type": "relationship", "other": "ES"}}
    put_bars(futures.store, "ESZ2026", "5m", _bars(4))
    first, was = ask(futures, beside)
    assert stale_now(futures, first["result_id"]) is None
    put_bars(futures.store, "ESZ2026", "5m", _bars(6))
    said = stale_now(futures, first["result_id"])
    now, is_ = ask(futures, beside)
    assert (was["trade_dates"]["used"], is_["trade_dates"]["used"]) == (4, 5) and now["result_id"] != first["result_id"]
    assert said["level"] == "data" and "ESZ2026" in said["reasons"][0], said
    assert stale_now(futures, now["result_id"]) is None


def test_bars_stored_while_a_futures_plan_is_calculated_are_part_of_its_answer(futures):
    run, wrote = futures.runner.run, []

    def go(name, payload, seconds):
        out = run(name, payload, seconds)
        if len(wrote) < most:
            wrote.append(name)
            put_bars(futures.store, "NQZ2026", "5m", _bars(6).with_columns(*[(pl.col(c) + len(wrote)).alias(c) for c in PRICES]))
        return out
    futures.runner.run, most = go, 1
    got, rec = ask(futures, OPEN_BAR)
    assert not rec.get("data_changed_during_run") and stale_now(futures, got["result_id"]) is None, "calculated again on the bars as they are now"
    most = 99  # they never stay the same while it is calculated
    got, rec = ask(futures, {**OPEN_BAR, "size": {"contracts": 2}})
    assert rec["data_changed_during_run"] is True and "period_data" not in rec
    assert stale_now(futures, got["result_id"])["reasons"][0] == "The stored data changed while this was calculated; run it again."
    futures.runner.run = run
    again, rec = ask(futures, {**OPEN_BAR, "size": {"contracts": 2}})
    assert again["result_id"] != got["result_id"] and not rec.get("data_changed_during_run")


# ----------------------------------------------------------------------------- the age note: what the plan would read now
def forget_what_was_read(tk, rid: str) -> None:
    """The stored record as an engine before V14 left it: without the list of what it read, and without marks."""
    p = tk.results.root / f"{rid}.json"
    rec = json.loads(p.read_text())
    del rec["bars_read"], rec["period_data"]
    p.write_text(json.dumps(rec))
    AF.clear()


UNDECIDED = ("The bars stored then could not say what came first inside {} of its bars. Finer ones were stored since, NQZ2026 (1-minute bars from synthetic): "
             "calculated again with them, its figures can differ.")


def test_a_result_says_when_finer_bars_that_can_decide_its_open_bars_were_stored_since(futures):
    plans = {"open": OPEN_BAR, "older": {**OPEN_BAR, "size": {"contracts": 2}}, "decided": BT, "without": {**OPEN_BAR, "finer_bars": False}, "a path": ST}
    ids = {name: ask(futures, plan)[0]["result_id"] for name, plan in plans.items()}
    forget_what_was_read(futures, ids["older"])
    assert [stale_now(futures, r) for r in ids.values()] == [None] * 5
    put_bars(futures.store, "NQZ2026", "1m", minutes_of(_bars(6)))
    for name in ("open", "older"):
        assert stale_now(futures, ids[name]) == {"engine": AF.current(), "current": AF.current(), "reasons": [UNDECIDED.format(5)], "can_rerun": True, "level": "data"}, name
    assert [stale_now(futures, ids[name]) for name in ("decided", "without", "a path")] == [None] * 3, "nothing in them was left open, or they do not look into finer bars"
    again = {name: ask(futures, plan)[1] for name, plan in plans.items()}
    assert again["open"]["figures"]["net_pnl"] == 400 and stale_now(futures, again["open"]["result_id"]) is None
    for name in ("decided", "without", "a path"):
        assert again[name]["figures"] == json.loads((futures.results.root / f"{ids[name]}.json").read_text())["figures"], "calculated again they are what they were"


def test_finer_bars_stored_for_more_of_the_dates_are_said_too(futures):
    fine = minutes_of(_bars(6))
    put_bars(futures.store, "NQZ2026", "1m", fine.filter(pl.col("ts") < pl.datetime(2026, 12, 1, 12, time_zone="UTC")))  # the first of the five trade dates, and a night
    got, was = ask(futures, OPEN_BAR)
    assert (was["ambiguous"]["bars"], was["ambiguous"]["resolved_with_finer_bars"], was["figures"]["net_pnl"]) == (5, 1, 80 - 4 * 20)
    assert stale_now(futures, got["result_id"]) is None
    put_bars(futures.store, "NQZ2026", "1m", fine)
    said = stale_now(futures, got["result_id"])
    assert said["level"] == "data" and UNDECIDED.format(4) in said["reasons"]
    assert ask(futures, OPEN_BAR)[1]["figures"]["net_pnl"] == 400


def test_a_result_says_when_its_plan_would_read_bars_of_another_size_or_source_now(futures):
    fifteen = {**OPEN_BAR, "bar_minutes": 15}
    beside = {"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "period": {"start": "2026-11-30"}, "measure": {"type": "relationship", "other": "ES", "lags": 0}}
    put_bars(futures.store, "ESZ2026", "5m", _bars(6))
    test, study = (ask(futures, p)[0]["result_id"] for p in (fifteen, beside))
    assert stale_now(futures, test) is None and stale_now(futures, study) is None
    put_bars(futures.store, "NQZ2026", "15m", whole(_bars(6), 15))
    put_bars(futures.store, "ESZ2026", "5m", _bars(6), provider="import")
    AF.clear()
    assert stale_now(futures, test)["reasons"] == ["Calculated again, it would read NQZ2026 (15-minute bars from synthetic) and no longer read NQZ2026 (5-minute bars from synthetic)."]
    assert stale_now(futures, study)["reasons"] == ["Calculated again, it would read ESZ2026 (5-minute bars from your import) and no longer read ESZ2026 (5-minute bars from synthetic)."]
    assert {x["dataset"] for x in ask(futures, beside)[1]["bars_read"]} == {"synthetic/NQZ2026/futures/trade/5m/v1", "import/ESZ2026/futures/trade/5m/v1"}


def test_a_joined_result_says_when_it_would_change_contracts_on_another_day(futures):
    """The December contract gives way to the March one eight days before it expires, on Thursday 10 December, or when that one's bars begin."""
    march = _bars(24).with_columns(*[(pl.col(c) + 150).alias(c) for c in PRICES])
    put_bars(futures.store, "NQZ2026", "5m", _bars(24))
    put_bars(futures.store, "NQH2027", "5m", march.filter(pl.col("ts") >= pl.datetime(2026, 12, 13, 23, time_zone="UTC")), expires="2027-03-19")
    joined = {**ST, "period": {"start": "2026-11-30", "end": "2026-12-18"}}
    got, was = ask(futures, joined)
    assert was["series"]["kind"] == "built_continuous" and stale_now(futures, got["result_id"]) is None
    put_bars(futures.store, "NQH2027", "5m", march, expires="2027-03-19")
    assert stale_now(futures, got["result_id"])["reasons"] == ["Calculated again, its series would change to NQH2027 on 2026-12-10, not on 2026-12-14."]
    again, now = ask(futures, joined)
    assert again["result_id"] != got["result_id"] and {x["dataset"].split("/")[1]: min(x["days"]) for x in now["bars_read"]} == {"NQZ2026": "2026-11-30", "NQH2027": "2026-12-10"}


@pytest.mark.parametrize("adjust", ["none", "difference"])
def test_a_joined_result_says_when_the_days_missing_before_its_change_of_contract_were_stored(futures, adjust):
    """The December contract's bars end on Monday 7 December and the March one takes over on Thursday the 10th: the 8th and the 9th are in the study only
    once they are stored. March bars of a day before it takes over are not read by a study of the prices as they were traded."""
    march, between = _bars(24).with_columns(*[(pl.col(c) + 150).alias(c) for c in PRICES]), lambda a, b: pl.col("ts").is_between(pl.datetime(*a, 23, time_zone="UTC"), pl.datetime(*b, 22, time_zone="UTC"))
    put_bars(futures.store, "NQZ2026", "5m", _bars(24).filter(between((2026, 11, 29), (2026, 12, 7))))
    put_bars(futures.store, "NQH2027", "5m", march.filter(between((2026, 12, 6), (2026, 12, 14))), expires="2027-03-19")
    joined = {**ST, "period": {}, "series": {"adjust": adjust}}
    got, was = ask(futures, joined)
    assert was["series"]["kind"] == "built_continuous" and was["trade_dates"]["used"] == 6 + 3 and stale_now(futures, got["result_id"]) is None
    if adjust == "none":
        put_bars(futures.store, "NQH2027", "5m", march.filter(between((2026, 12, 2), (2026, 12, 14))), expires="2027-03-19")
        assert stale_now(futures, got["result_id"]) is None and T._said_by(ask(futures, joined)[1]) == T._said_by(was)
    put_bars(futures.store, "NQZ2026", "5m", _bars(24).filter(between((2026, 11, 29), (2026, 12, 9))))
    assert stale_now(futures, got["result_id"])["reasons"] == ["The stored bars of NQZ2026 in December 2026 are not what they were when this was calculated."]
    again, now = ask(futures, joined)
    assert now["trade_dates"]["used"] == 6 + 2 + 3 and again["result_id"] != got["result_id"] and stale_now(futures, again["result_id"]) is None


def test_the_bars_a_plan_is_said_to_read_now_are_those_its_run_reads(futures):
    """The choice is worked out here without a calculation: it must be the run's own, for every kind of series, size and period."""
    fine = minutes_of(_bars(24))
    day = lambda d: pl.datetime(2026, 12, d, 23, time_zone="UTC")  # noqa: E731
    december, march = "2026-12-18", "2027-03-19"
    for series, res, part, expires in (("NQZ2026", "5m", fine.filter(pl.col("ts") < day(16)), december), ("NQZ2026", "1m", fine.filter(pl.col("ts").is_between(day(2), day(8))), december),
                                       ("NQH2027", "5m", fine.filter(pl.col("ts") > day(6)), march), ("NQH2027", "10m", fine, march), ("ESZ2026", "1m", fine, december), ("ESH2027", "15m", fine, march)):
        put_bars(futures.store, series, res, whole(part, int(res[:-1])), expires=expires)
    checked = 0
    for minutes in (5, 15):
        for period in ({}, {"start": "2026-12-01", "end": "2026-12-09"}):
            for series in (None, {"roll": {"type": "volume"}}, {"roll": {"type": "calendar", "days": 5}, "adjust": "difference"}, {"id": "NQZ2026"}, {"id": "NQH2027"}):
                test = {**OPEN_BAR, "bar_minutes": minutes, "period": period, **({"series": series} if series else {})}
                beside = {"kind": "futures_study", "symbol": "NQ", "bar_minutes": minutes, "period": period, "measure": {"type": "relationship", "other": "ES", "lags": 0}, **({"series": series} if series else {})}
                for plan in (test, beside):
                    got = futures.call("run_study" if plan is beside else "run_backtest", {"plan": plan})
                    if "error" in got:
                        assert got["error"]["kind"] in ("invalid_plan", "not_stored", "unsupported"), got
                        continue
                    rec = futures.results.load(got["result_id"])
                    a, z = rec["period"]["first"], rec["period"]["last"]
                    now = AF._reads_now(futures.store, AF._futures_facts(rec), a, z)
                    read = {(x["for"], x["dataset"]): [d for d in x["days"] if a <= d <= z] for x in rec["bars_read"]}
                    assert {k: v for k, v in now.items() if k[0] != "finer" or plan is test} == {k: (min(v), max(v)) for k, v in read.items() if v}, plan
                    assert AF.same_series(rec, futures.store) and stale_now(futures, got["result_id"]) is None, plan
                    checked += 1
    assert checked > 25


# ----------------------------------------------------------------------------- what else a result is a calculation of
def test_the_code_that_decides_a_figure_or_a_note_counts_as_calculation_code(tmp_path, monkeypatch):
    """The market-wide halts stand in audit/bars.py, and whether a trade closed as planned is said in plan/insight.py: both run inside a calculation."""
    import shutil
    from pathlib import Path

    from strata.plan import worker as W
    monkeypatch.setattr("strata.config.CARRIED", True)  # as an application that carries its code: the tests can run on a copy without its history
    was = W.calculation_code()
    shutil.copytree(Path(W.__file__).resolve().parents[1], tmp_path / "strata", ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(W, "__file__", str(tmp_path / "strata" / "plan" / "worker.py"))
    assert W.calculation_code() == was != ""

    def with_a_line_more(rel: str) -> str:
        f = tmp_path / "strata" / rel
        text = f.read_text()
        f.write_text(text + "\n# changed\n")
        got = W.calculation_code()
        f.write_text(text)
        return got
    for rel in ("audit/bars.py", "plan/insight.py", "plan/study.py", "futures/engine.py", "data/store.py"):
        assert with_a_line_more(rel) != was, rel
    for rel in ("plan/words.py", "plan/affected.py", "audit/options.py", "account/tools.py"):
        assert with_a_line_more(rel) == was, rel


def test_everything_the_calculations_import_counts_as_calculation_code():
    import ast
    from pathlib import Path

    import strata
    from strata.plan import worker as W
    root = Path(strata.__file__).parent

    def imported(f: Path):
        for n in ast.walk(ast.parse(f.read_text())):
            for name in [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module, *(f"{n.module}.{a.name}" for a in n.names)] if isinstance(n, ast.ImportFrom) and n.module else []:
                p = root.parent / (name.replace(".", "/") + ".py")
                if name.startswith("strata.") and p.is_file():
                    yield p.relative_to(root).as_posix()
    jobs = [root / x for x in ("plan/study.py", "plan/backtest.py", "plan/recheck.py", "plan/audit.py")] + [f for f in (root / "engine").glob("*.py") if f.stem != "hires"] + [
        root / "futures" / x for x in ("run.py", "engine.py", "engine_ref.py", "studies.py", "studies_ref.py", "store.py", "continuous.py", "sessions.py", "specs.py")]
    left_out = {(f.relative_to(root).as_posix(), x) for f in jobs if f.is_file() for x in imported(f)
                if x != "config.py" and not (x in W.CODE_FILES or x.split("/")[0] in W.CODE_PACKAGES and x not in W.NOT_CALCULATION)}
    assert not left_out


def test_an_instrument_set_otherwise_or_prices_declared_otherwise_give_a_new_result(kit):
    from dataclasses import replace
    first = kit.call("run_study", {"plan": PLAN})["result_id"]
    assert kit.call("run_study", {"plan": PLAN})["result_id"] == first
    kit.store.upsert_symbol(replace(kit.store.symbol_meta(SYM), settlement="cash", exercise="european"))
    second = kit.call("run_study", {"plan": PLAN})
    assert second["result_id"] != first and "reused" not in second
    daily = next(k for k in kit.store.datasets(SYM, "underlying") if k.res == "1d")
    kit.store.ensure_dataset(daily.provider, SYM, daily.dtype, daily.obs, daily.res, adjustment="split")
    third = kit.call("run_study", {"plan": PLAN})
    assert third["result_id"] not in (first, second["result_id"]) and kit.call("run_study", {"plan": PLAN})["result_id"] == third["result_id"]


def test_an_option_result_says_when_its_instrument_is_set_otherwise_now(tmp_path):
    """An option on 10 shares brings a tenth of the money at the same prices: the old result says so, and so does the conversation."""
    tk, store, first, plan = _backtest_kit(tmp_path)
    period = {"start": "2024-03-25", "end": "2024-04-02"}
    prices = tk.call("run_study", {"plan": {"kind": "study", "symbol": "SPY", "measure": {"type": "statistics", "value": "day_change_percent"}, "period": period}})["result_id"]
    assert stale_now(tk, first) is None and stale_now(tk, prices) is None
    store.upsert_symbol(replace(store.symbol_meta("SPY"), multiplier=10.0))
    AF.clear()  # a look at the store is kept for 30 seconds
    otherwise = "a contract is worth its price times 10, not times 100"
    assert stale_now(tk, first) == {"engine": AF.current(), "current": AF.current(), "level": "data", "can_rerun": True,
                                    "reasons": [f"SPY is set otherwise now than when this was calculated: {otherwise}."]}
    assert stale_now(tk, prices) is None, "a study of its prices counts no contracts"
    second = tk.call("run_backtest", {"plan": plan})["result_id"]
    was, now = tk.results.load(first), tk.results.load(second)
    assert [t["pnl"] for t in now["_trades"]] == pytest.approx([t["pnl"] / 10 for t in was["_trades"]]) and any(t["pnl"] for t in was["_trades"])
    assert differ(tk, was, now)["also"] == [f"calculated after SPY was set otherwise: {otherwise}"] and stale_now(tk, second) is None
    store.upsert_symbol(replace(store.symbol_meta("SPY"), vol_index="VXN"))
    AF.clear()
    assert stale_now(tk, second) is None and stale_now(tk, prices) is None, "neither plan asks for the volatility index"
    store.upsert_symbol(replace(store.symbol_meta("SPY"), settlement="cash", exercise="european", settlement_time="AM"))
    AF.clear()
    assert stale_now(tk, second)["reasons"] == ["SPY is set otherwise now than when this was calculated: its options settle in cash, not in shares; its options can be exercised "
                                                "only when they expire, not on any day; its options settle at the open, not at the close."]


def test_a_new_dataset_beside_the_old_ones_is_not_said_to_be_an_instrument_set_otherwise(tmp_path):
    tk, store, first, _ = _backtest_kit(tmp_path)
    store.ensure_dataset("other", "SPY", "underlying", "trade", "1d", adjustment="split")
    AF.clear()
    assert stale_now(tk, first) is None
    daily = next(k for k in store.datasets("SPY", "underlying") if k.res == "1d" and k.provider != "other")
    store.ensure_dataset(daily.provider, "SPY", daily.dtype, daily.obs, daily.res, adjustment="split")
    AF.clear()
    assert stale_now(tk, first)["reasons"] == ["SPY is set otherwise now than when this was calculated: its stored prices are described otherwise."]


def test_a_damaged_description_of_a_dataset_stops_no_result_from_being_shown(tmp_path):
    tk, store, first, _ = _backtest_kit(tmp_path)
    daily = next(k for k in store.datasets("SPY", "underlying") if k.res == "1d")
    (store.dataset_dir(daily) / "dataset.json").write_text('{"id": ')
    AF.clear()
    assert stale_now(tk, first) is None and first in json.dumps(tk.call("list_research", {}))


def test_data_stored_while_a_result_is_marked_is_not_said_to_be_what_it_read(kit, monkeypatch):
    """The marks are made after the calculation: prices stored at that moment were not read by it, so it is calculated once more."""
    made, period_data = [], AF.period_data

    def slow(rec, store):
        got = period_data(rec, store)
        if not made:
            put_daily(kit.store, 60, up_when=lambda i: i % 2 == 0)
        made.append(rec["headline"])
        return got
    monkeypatch.setattr(AF, "period_data", slow)
    got = kit.call("run_study", {"plan": PLAN})
    rec = kit.results.load(got["result_id"])
    assert len(made) == 2 and made[0] != made[1] == rec["headline"] and rec["data_fingerprint"] == kit._mark(rec["symbol"]) and not rec.get("data_changed_during_run")
    AF.clear()
    assert stale_now(kit, got["result_id"]) is None


# ----------------------------------------------------------------------------- the rows of a futures study, as an assistant asks for them
MORNING, LONDON = {"session": "ny_morning"}, {"session": "london"}
STUDIES = {
    "sessions": {"type": "sessions", "windows": [LONDON, MORNING]},
    "first_passage": {"type": "first_passage", "entries": {"type": "every", "minutes": 60, "window": {"session": "ny_morning"}}, "target": 4, "stop": 2, "side": "both", "horizon": {"minutes": 60}},
    "excursion": {"type": "excursion", "entries": {"type": "at_time", "at": "09:30"}, "horizon": {"minutes": 60}},
    "time_to_move": {"type": "time_to_move", "entries": {"type": "at_time", "at": "09:30"}, "moves": [3, 9000]},
    "session_conditional": {"type": "session_conditional", "given": LONDON, "move": {"op": ">=", "points": 0}, "then": MORNING},
    "level_break": {"type": "level_break", "of": LONDON, "watch": MORNING, "continuation": 4},
    "opening_range": {"type": "opening_range", "minutes": 30},
    "time_profile": {"type": "time_profile", "bucket_minutes": 60, "window": MORNING},
    "relationship": {"type": "relationship", "other": "ES", "lags": 0},
}


@pytest.fixture
def studied(tmp_path_factory) -> tuple:
    """A futures study of each kind on 23 trade dates whose days differ: (the toolkit, {kind: its stored record})."""
    m = MarketStore(tmp_path_factory.mktemp("studied") / "market")
    day = pl.col("ts").dt.ordinal_day()
    bars = _bars(24).with_columns(*[(pl.col(c) + (pl.col("ts").dt.hour() - 12) * ((day * 7) % 11 - 5) + (0.25 if c == "high" else 0)).alias(c) for c in PRICES])
    bars = bars.with_columns(pl.max_horizontal(*PRICES).alias("high"), pl.min_horizontal(*PRICES).alias("low"))
    put_bars(m, "NQZ2026", "5m", bars)
    put_bars(m, "ESZ2026", "5m", _bars(24))
    root = m.root.parent
    tk = T.Toolkit(store=m, results=root / "plan_results", runner=Inline(m.root), db_path=root / "app.db", runs_dir=root / "results", origin={"via": "website", "conversation": None})
    return tk, {name: ask(tk, {"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "period": {"end": "2026-12-16"}, "measure": measure})[1] for name, measure in STUDIES.items()}


def got_rows(tk, rec, **how) -> dict:
    got = tk.call("get_rows", {"result_id": rec["result_id"], **how})
    assert "error" not in got, got
    return got


def test_the_largest_smallest_and_latest_rows_of_a_futures_study_are_what_was_asked_for(studied):
    tk, recs = studied
    rec = recs["sessions"]
    mornings = [r for r in rec["_rows"] if r["window"] == "ny_morning"]
    assert len({r["range_points"] for r in mornings}) > 5 and len(mornings) >= 10, "days that differ"
    for how in ({"which": "ny_morning"}, {"group": "ny_morning"}):
        got = got_rows(tk, rec, **how, sort="value_desc", limit=5)
        assert [r["range_points"] for r in got["items"]] == sorted((r["range_points"] for r in mornings), reverse=True)[:5]
        assert got["sorted_by"] == "range_points" and got["total"] == len(mornings) and got["more"].startswith(f"{len(mornings) - 5} more")
        got = got_rows(tk, rec, **how, sort="value", limit=5)
        assert [r["range_points"] for r in got["items"]] == sorted(r["range_points"] for r in mornings)[:5]
        got = got_rows(tk, rec, **how, sort="date_desc", limit=2)
        assert [r["trade_date"] for r in got["items"]] == sorted((r["trade_date"] for r in mornings), reverse=True)[:2] and "sorted_by" not in got
    got = got_rows(tk, rec, sort="value_desc", by="down_points", limit=3)
    assert [r["down_points"] for r in got["items"]] == sorted((r["down_points"] for r in rec["_rows"]), reverse=True)[:3] and got["sorted_by"] == "down_points"
    whole = got_rows(tk, rec, limit=500)
    assert whole["items"] == rec["_rows"] and "more" not in whole and whole["returned"] == whole["total"] == len(rec["_rows"])


def test_the_rows_of_every_futures_study_can_be_chosen_by_how_they_came_out_and_where(studied):
    tk, recs = studied
    say = {"first_passage": (lambda r: r["outcome"], lambda r: r["side"], "minutes"), "sessions": (None, lambda r: r["window"], "range_points"),
           "time_to_move": (lambda r: "reached" if r["reached"] else "not_reached", lambda r: f"{r['move']:g}", "minutes"),
           "session_conditional": (lambda r: "qualified" if r["qualifies"] else "not_qualified", None, "then_change_points"),
           "level_break": (lambda r: r["outcome"] or "not_broken", lambda r: r["side"], "minutes"), "opening_range": (lambda r: r["first"] or "neither", None, "range_points"),
           "excursion": (None, lambda r: r["entry_clock"], "up_points"), "time_profile": (None, lambda r: r["start_window_zone"], "abs_change"), "relationship": (None, None, "first_change")}
    assert set(say) == set(recs)
    for name, (came_out, where, value) in say.items():
        rows, seen = recs[name]["_rows"], []
        assert rows, name
        for key, of in (("which", came_out), ("group", where)):
            if of is None:
                continue
            labels = {of(r) for r in rows}
            for label in labels:
                mine = [r for r in rows if of(r) == label]
                got = got_rows(tk, recs[name], **{key: label}, limit=500)
                assert got["items"] == mine[:len(got["items"])] and got["total"] == len(mine), (name, key, label)
            seen += labels
        got = got_rows(tk, recs[name], sort="value_desc", limit=4)
        with_value = sorted((r[value] for r in rows if r[value] is not None), reverse=True)
        assert [r[value] for r in got["items"]] == (with_value + [None] * 4)[:min(4, len(rows))] and got["sorted_by"] == value, name
        for key in ("which", "group", "sort", "by"):
            said = tk.call("get_rows", {"result_id": recs[name]["result_id"], key: "nonsense", **({"sort": "value"} if key == "by" else {})})["error"]
            assert said["kind"] == "invalid_arguments" and said["message"].startswith(f"`{key}` must be one of: ") and "'nonsense' was given" in said["message"], (name, key)
            assert key not in ("which", "group") or all(x in said["message"] for x in ("all", *seen)), name
    said = tk.call("get_rows", {"result_id": recs["first_passage"]["result_id"], "which": "hits"})["error"]["message"]
    assert "target, stop, both_in_one_bar, neither" in said, "the words of an option study are refused with those of this one"
    assert got_rows(tk, recs["first_passage"], which="target", group="long", limit=500)["items"] == [r for r in recs["first_passage"]["_rows"] if (r["outcome"], r["side"]) == ("target", "long")]
    assert "one measure" in tk.call("get_rows", {"result_id": recs["sessions"]["result_id"], "measure": 2})["error"]["message"]


def test_the_chart_of_a_long_futures_study_says_how_many_rows_it_leaves_out(studied):
    tk, recs = studied
    long = recs["relationship"]
    got = tk.call("chart_data", {"result_id": long["result_id"]})
    n = len(long["_rows"])
    assert n > 1000 and got["total"] == n and got["rows"] == long["_rows"][:got["returned"]] and got["more"].startswith(f"{n - got['returned']:,} more")
    short = tk.call("chart_data", {"result_id": recs["sessions"]["result_id"]})
    assert short["total"] == short["returned"] == len(recs["sessions"]["_rows"]) and "more" not in short


def test_the_rows_of_an_option_study_can_be_sorted_by_any_of_their_columns(kit):
    from datetime import date
    days = kit.store.read_daily(SYM).sort("date")
    kit.store.write_daily(SYM, days.with_columns(high=pl.col("high") + (pl.int_range(pl.len()) * 7) % 13, close=pl.col("close") + (pl.int_range(pl.len()) * 5) % 9), provider="import")
    kit.store.rebuild_manifest(SYM)
    columns = [{"label": "Close", "value": {"type": "close"}}, {"label": "High", "value": {"type": "high"}}]
    rid = kit.call("run_study", {"plan": {"kind": "study", "symbol": SYM, "measure": {"type": "rows", "columns": columns}}})["result_id"]
    whole = kit.call("get_rows", {"result_id": rid, "limit": 500})
    names = [c["label"] for c in whole["columns"]]
    stored = {str(d): (c, h) for d, c, h in kit.store.read_daily(SYM).select("date", "close", "high").iter_rows()}
    assert len(names) >= 2 and len(stored) == 60 and isinstance(date.fromisoformat(whole["rows"][0]["date"]), date) and "sorted_by" not in whole
    first = kit.call("get_rows", {"result_id": rid, "sort": "value_desc", "limit": 5})
    assert [r["values"][0] for r in first["rows"]] == pytest.approx(sorted((v[0] for v in stored.values()), reverse=True)[:5]) and first["sorted_by"] == names[0]
    high = next(n for n in names if "high" in n.lower())
    got = kit.call("get_rows", {"result_id": rid, "sort": "value_desc", "limit": 5, "by": high.upper()})
    assert [r["values"][names.index(high)] for r in got["rows"]] == pytest.approx(sorted((v[1] for v in stored.values()), reverse=True)[:5]) and got["sorted_by"] == high
    assert high.lower() in kit.call("get_rows", {"result_id": rid, "sort": "value", "by": "volume"})["error"]["message"]


# ----------------------------------------------------------------------------- a finished result is not lost
def unlisted(tk, rid: str) -> dict:
    """What is left when the program ended between the two files of a result: the record without its listing entry (which is returned)."""
    p = tk.results.root / f"{rid}.head.json"
    was = json.loads(p.read_text())
    p.unlink()
    return was


def test_a_result_whose_listing_entry_was_never_written_is_listed(kit, futures, monkeypatch):
    from strata.api import lib_api
    for tk, plan in ((kit, PLAN), (futures, BT), (futures, ST)):
        monkeypatch.setattr(L, "results_dir", lambda: tk.results.root)
        run = "run_backtest" if plan["kind"] == "futures_backtest" else "run_study"
        rid = tk.call(run, {"plan": plan, "question": "is it kept?"})["result_id"]
        record, entry = tk.results.root / f"{rid}.json", tk.results.root / f"{rid}.head.json"
        whole, was = record.read_bytes(), unlisted(tk, rid)
        assert f"result:{rid}" in [x["ref"] for x in tk.call("list_research", {"kind": "result"})["items"]] and json.loads(entry.read_text()) == was
        unlisted(tk, rid)
        assert rid in json.dumps(json.loads(lib_api.lib_entries().body)["entries"]) and json.loads(entry.read_text()) == was, "the page's own list"
        unlisted(tk, rid)
        assert "reused" in tk.call(run, {"plan": plan}) and json.loads(entry.read_text()) == was, "handed back, and listed from then on"
        assert record.read_bytes() == whole


@pytest.mark.parametrize("left", [lambda was: was[:40], lambda was: "", lambda was: "[]"], ids=["cut off", "empty", "not an entry"])
def test_a_listing_entry_that_a_power_cut_left_damaged_is_written_again_from_its_record(kit, monkeypatch, left):
    from strata.api import lib_api
    monkeypatch.setattr(L, "results_dir", lambda: kit.results.root)
    rid = kit.call("run_study", {"plan": PLAN, "question": "is it kept?"})["result_id"]
    record, entry = kit.results.root / f"{rid}.json", kit.results.root / f"{rid}.head.json"
    whole, was = record.read_bytes(), entry.read_text()
    entry.write_text(left(was))
    assert rid in json.dumps(json.loads(lib_api.lib_entries().body)["entries"]) and json.loads(entry.read_text()) == json.loads(was)
    entry.write_text(left(was))
    assert [h["result_id"] for h in kit.results.heads()] == [rid] and record.read_bytes() == whole


def test_a_record_that_cannot_be_read_gets_no_listing_entry_and_stops_no_list(kit):
    rid = kit.call("run_study", {"plan": PLAN})["result_id"]
    (kit.results.root / "0123456789ab.json").write_text('{"result_id": "0123456789ab", "kind": ')
    assert [h["result_id"] for h in kit.results.heads()] == [rid] and not (kit.results.root / "0123456789ab.head.json").exists()
    (kit.results.root / "0123456789ab.head.json").write_text("{")
    assert [h["result_id"] for h in kit.results.heads()] == [rid] and (kit.results.root / "0123456789ab.head.json").read_text() == "{"


def test_a_damaged_record_is_said_to_be_damaged_and_its_plan_is_calculated_again(kit):
    rid = kit.call("run_study", {"plan": PLAN})["result_id"]
    p = kit.results.root / f"{rid}.json"
    p.write_bytes(half := p.read_bytes()[:900])
    for tool, args in (("get_result", {"result_id": rid}), ("get_rows", {"result_id": rid}), ("chart_data", {"result_id": rid}), ("get_research", {"ref": f"result:{rid}"})):
        said = kit.call(tool, args)["error"]
        assert said["kind"] == "unreadable" and f"The stored result {rid} cannot be read" in said["message"] and "inside Strata" not in said["message"], tool
    again = kit.call("run_study", {"plan": PLAN})
    assert again["status"] == "confirmed" and again["result_id"] != rid and p.read_bytes() == half


def test_a_futures_result_without_its_listing_entry_is_still_a_futures_result(futures, monkeypatch):
    from fastapi import HTTPException

    from strata.api import lib_api
    monkeypatch.setattr(L, "results_dir", lambda: futures.results.root)
    rid = ask(futures, BT)[0]["result_id"]
    unlisted(futures, rid)
    assert lib_api._future(rid)["asset_class"] == "future"
    with pytest.raises(HTTPException) as e:
        lib_api.lib_trades(rid)
    assert "This is a futures result" in str(e.value.detail)
    assert b"entry price ($ per share)" not in lib_api.lib_trades_table(rid).body


def test_a_disk_that_is_full_for_the_listing_entry_does_not_lose_the_result(kit, monkeypatch):
    import errno
    write = T.ResultStore._write

    def full(self, rid, part, obj):
        if part == ".head":
            raise OSError(errno.ENOSPC, "No space left on device")
        write(self, rid, part, obj)
    monkeypatch.setattr(T.ResultStore, "_write", full)
    got = kit.call("run_study", {"plan": PLAN})
    assert got["status"] == "confirmed" and not list(kit.results.root.glob("*.head.json"))
    assert kit.results.heads() == [], "looked for while the disk is still full"
    monkeypatch.setattr(T.ResultStore, "_write", write)
    assert [h["result_id"] for h in kit.results.heads()] == [got["result_id"]]


def test_a_result_that_cannot_be_saved_says_so_and_why(kit, futures, monkeypatch):
    import errno
    import os
    link = os.link

    def full(*a, **k):
        raise OSError(errno.ENOSPC, "No space left on device")
    for tk, tool, plan in ((kit, "run_study", PLAN), (futures, "run_backtest", BT)):
        monkeypatch.setattr(os, "link", full)
        said = tk.call(tool, {"plan": plan})["error"]
        assert said["message"] == ("The calculation finished, but its result could not be saved: there is no space left on the disk. Make room on it and run this again. "
                                   "The results saved before are untouched.") and said["kind"] == "not_saved"
        monkeypatch.setattr(os, "link", link)
        assert not list(tk.results.root.glob("*.json")) and tk.call(tool, {"plan": plan})["status"] == "confirmed"
    folder, calls = futures.results.root, []
    held = ask(futures, BT)[0]["result_id"]
    run = kit.runner.run
    monkeypatch.setattr(kit.runner, "run", lambda *a: calls.append(a[0]) or run(*a))
    other = {**PLAN, "period": {"start": "2024-03-01"}}
    for f in (kit.results.root, folder):
        f.chmod(0o555)
    try:
        if os.access(folder, os.W_OK):
            pytest.skip("this user can write into a read-only folder")
        why = "its result could not be saved: the folder Strata keeps its results in cannot be written. Make it writable and run this again. The results saved before are untouched."
        assert kit.call("run_study", {"plan": other})["error"]["message"] == f"Nothing was calculated, because {why}" and not calls
        assert kit.call("run_study", {"plan": PLAN})["status"] == "confirmed", "what is stored is still handed back"
        many = futures.call("run_backtests", {"plans": [{**BT, "direction": "long"}, {**BT, "direction": "short"}]})
        assert [x["error"]["message"] for x in many["results"]] == [f"Nothing was calculated, because {why}"] * 2
        assert futures.call("get_result", {"result_id": held})["status"] == "confirmed"
        assert "could not be saved" in futures.call("run_study", {"plan": ST})["error"]["message"]
    finally:
        for f in (kit.results.root, folder):
            f.chmod(0o755)


# ----------------------------------------------------------------------------- days that come from another result
def test_a_result_that_is_out_of_date_only_by_the_days_it_was_given_is_not_offered_to_be_run_again(kit):
    """Its plan holds the days themselves: run again it uses the same ones and is handed back, still out of date, however often."""
    first = kit.call("run_study", {"plan": closed(0, 40)})["result_id"]
    on_it = {**closed(0, 40), "where": [{"type": "dates", "from_result": first, "which": "hits"}]}
    second = kit.call("run_study", {"plan": on_it})["result_id"]
    put_daily(kit.store, 60, up_when=lambda i: i % 4 != 0)
    assert stale_now(kit, first)["can_rerun"] and stale_now(kit, second)["can_rerun"], "each has prices of its own that changed"
    again = kit.call("run_study", {"plan": kit.results.load(second)["plan"]})["result_id"]
    now = stale_now(kit, again)
    assert again != second and now["level"] == "data" and now["can_rerun"] is False and now["reasons"] == [
        f"Its days come from result {first}, which is out of date. Run that one again, then ask this question on the days of the new result: this one, run again, would keep the old days."]
    assert kit.call("run_study", {"plan": kit.results.load(again)["plan"]})["result_id"] == again
    new = kit.call("run_study", {"plan": closed(0, 40)})["result_id"]
    asked = kit.call("run_study", {"plan": {**on_it, "where": [{"type": "dates", "from_result": new, "which": "hits"}]}})["result_id"]
    assert stale_now(kit, new) is None and stale_now(kit, asked) is None


# ----------------------------------------------------------------------------- what is said to differ between two results
CONVERSATION = {"via": "website", "conversation": "a" * 12}
MOVED = "calculated on stored data that has changed since"


def differ(tk, one: dict, two: dict) -> dict:
    """What the page of a conversation is told of two results made one after the other."""
    (got,) = FU.turn_changes([one["result_id"]], [two["result_id"]], lambda rid: FU.stored(tk.results.root, rid))
    assert (got["id"], got["from"]) == (two["result_id"], one["result_id"])
    return {"changed": got["changes"], "also": got["also"]}


def test_a_futures_plan_asked_again_on_other_stored_bars_is_said_to_rest_on_other_data(futures):
    futures.origin = CONVERSATION
    beside = {"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "period": {"start": "2026-11-30"}, "measure": {"type": "relationship", "other": "ES", "lags": 0}}
    nq = _bars(6)
    put_bars(futures.store, "ESZ2026", "5m", nq)

    def bars_of_its_own():
        put_bars(futures.store, "NQZ2026", "5m", nq.with_columns(*[(pl.col(c) + 2).alias(c) for c in PRICES]))

    def finer_bars():
        put_bars(futures.store, "NQZ2026", "1m", minutes_of(nq))

    def the_other_instrument_s_bars():
        put_bars(futures.store, "ESZ2026", "5m", nq.with_columns(*[(pl.col(c) * 2).alias(c) for c in PRICES]))

    def what_a_point_is_worth():
        specs.save_user_spec(futures.store, replace(specs.get("NQ", futures.store), multiplier=5.0))

    for change, plan in ((bars_of_its_own, OPEN_BAR), (finer_bars, OPEN_BAR), (the_other_instrument_s_bars, beside), (what_a_point_is_worth, OPEN_BAR)):
        one, _ = ask(futures, plan)
        change()
        two, _ = ask(futures, plan)
        assert two["result_id"] != one["result_id"], change.__name__
        assert differ(futures, one, two) == {"changed": [], "also": [MOVED]}, change.__name__
        told = two["changed_from_previous"]
        assert (told["previous_result"], told["changed"], told["also_different"]) == (one["result_id"], ["nothing: the plan is the same"], [MOVED]), change.__name__


def test_a_futures_plan_that_asks_for_other_bars_is_not_said_to_rest_on_changed_data(futures):
    put_bars(futures.store, "NQZ2026", "1m", minutes_of(_bars(6)))
    one, _ = ask(futures, OPEN_BAR)
    for more, said in (({"bar_minutes": 1}, "bar size 5 \u2192 1 min"), ({"period": {"start": "2026-12-02"}}, "dates from 30 Nov 2026 on \u2192 from 2 Dec 2026 on"),
                       ({"finer_bars": False}, "finer bars yes \u2192 no"), ({"direction": "short"}, "side long \u2192 short")):
        two, _ = ask(futures, {**OPEN_BAR, **more})
        assert differ(futures, one, two) == {"changed": [said], "also": []}, more
    put_bars(futures.store, "NQZ2026", "5m", _bars(6).with_columns(*[(pl.col(c) + 2).alias(c) for c in PRICES]))
    two, _ = ask(futures, {**OPEN_BAR, "direction": "short"})
    assert differ(futures, one, two) == {"changed": ["side long \u2192 short"], "also": [MOVED]}, "another plan, and the bars both read were stored again in between"


def test_dates_stored_since_are_said_of_a_futures_plan_without_dates_too(futures):
    one, was = ask(futures, OPEN_BAR)
    put_bars(futures.store, "NQZ2026", "5m", _bars(8))
    two, now = ask(futures, OPEN_BAR)
    assert (was["period"]["last"], now["period"]["last"]) == ("2026-12-04", "2026-12-07")
    said = "tested on 30 Nov 2026 to 4 Dec 2026 \u2192 30 Nov 2026 to 7 Dec 2026, the days stored for each"
    assert differ(futures, one, two) == {"changed": [], "also": [said, MOVED]}
    three, _ = ask(futures, {**OPEN_BAR, "period": {"start": "2026-11-30", "end": "2026-12-04"}})
    assert differ(futures, one, three)["changed"] == ["dates from 30 Nov 2026 on \u2192 30 Nov 2026 to 4 Dec 2026"] and not any("tested on" in x for x in differ(futures, one, three)["also"])


def test_an_older_futures_result_that_does_not_say_what_it_read_is_judged_by_its_series(futures):
    one, _ = ask(futures, OPEN_BAR)
    put_bars(futures.store, "NQZ2026", "5m", _bars(6).with_columns(*[(pl.col(c) + 2).alias(c) for c in PRICES]))
    two, _ = ask(futures, OPEN_BAR)
    coarser, _ = ask(futures, {**OPEN_BAR, "bar_minutes": 15})
    for x in (one, two, coarser):
        p = futures.results.root / f"{x['result_id']}.json"
        p.write_text(json.dumps({k: v for k, v in json.loads(p.read_text()).items() if k not in ("bars_read", "data_fingerprint", "period_data")}))
    assert differ(futures, one, two)["also"] == [MOVED]
    assert differ(futures, two, coarser) == {"changed": ["bar size 5 \u2192 15 min"], "also": []}


def test_the_result_before_is_the_one_made_before_whatever_the_clock_says(kit, monkeypatch):
    kit.origin = CONVERSATION
    made = []
    for day, last in ((24, 30), (23, 31), (23, 32), (22, 30), (22, 33)):
        monkeypatch.setattr(T, "_now", lambda day=day: f"2026-12-{day}T10:00:00+00:00")
        made.append(kit.call("run_study", {"plan": closed(0, last)}))
    assert "reused" in made[3] and made[3]["result_id"] == made[0]["result_id"], "the first plan once more"
    assert [x["changed_from_previous"]["previous_result"] for x in made[1:]] == [x["result_id"] for x in made[:4]]


# ----------------------------------------------------------------------------- the days of a study as a file
def race_minutes(first: list[str]) -> pl.DataFrame:
    """SYNTHETIC one-minute bars at 100 from 09:30 New York on one session for each word of `first`: "up" is 2 higher at 10:00 and 2 lower at 11:00,
    "down" the other way round, "both" has the two in the minute of 10:00, "neither" stays at 100."""
    rows = []
    for d, what in zip(DAYS, first):
        t0 = datetime.combine(d, time(9, 30), ZoneInfo("America/New_York")).astimezone(timezone.utc)
        for i in range(390):
            up, down = (i == 30 and what in ("up", "both")) or (i == 90 and what == "down"), (i == 30 and what in ("down", "both")) or (i == 90 and what == "up")
            rows.append({"ts": t0 + timedelta(minutes=i), "open": 100.0, "high": 102.0 if up else 100.0, "low": 98.0 if down else 100.0, "close": 100.0, "volume": 100.0})
    return pl.DataFrame(rows)


def test_the_days_a_study_was_asked_to_list_are_all_in_its_file(kit):
    """The page shows the first twenty rows; the file has every row that was asked for, each value under its label and unit."""
    listed = {"type": "rows", "order": "first_column_desc", "limit": 30, "columns": [{"label": "move", "value": {"type": "change", "from": "open", "to": "close", "unit": "percent"}},
                                                                                   {"label": "session", "value": "volume"}, {"label": "result id", "value": "high"}]}
    rid = kit.call("run_study", {"plan": {**closed(0, 49), "measure": listed}})["result_id"]
    head, rows = read_table(library_routes().get(f"/api/lib/results/{rid}/sessions.csv"))
    assert head == ["session", "move (%)", "session, column 2 (shares)", "result id, column 3 ($)", "result id"]
    up = [str(d) for i, d in enumerate(DAYS[:50]) if i % 3]
    assert [x["session"] for x in rows] == up[:30] and {float(x["move (%)"]) for x in rows} == {1.0} and {float(x["result id, column 3 ($)"]) for x in rows} == {101.5}
    assert {x["result id"] for x in rows} == {rid}


def test_what_came_first_on_each_day_of_a_race_is_in_its_file(kit):
    first = ["up", "down", "neither", "up", "both", "down"]
    kit.store.write_minutes(SYM, race_minutes(first))
    kit.store.write_daily(SYM, minutes_to_daily(race_minutes(first)), provider="import")
    kit.store.rebuild_manifest(SYM)
    level = lambda pct: {"type": "level", "base": "open", "percent": pct}  # noqa: E731
    race = {"type": "race", "a": {"type": "reaches", "level": level(1), "side": "at_or_above"}, "b": {"type": "reaches", "level": level(-1), "side": "at_or_below"}}
    groups = [{"label": "Tuesdays", "where": [{"type": "weekday", "days": ["tue"]}]}, {"label": "the rest", "where": [{"type": "not", "of": {"type": "weekday", "days": ["tue"]}}]}]
    made = kit.call("run_study", {"plan": {**closed(0, 5), "measure": race, "groups": groups}})
    assert made.get("status") == "confirmed", made
    at_ = f"/api/lib/results/{made['result_id']}/sessions.csv"
    head, rows = read_table(library_routes().get(at_))
    assert head == ["session", "what came first", "group", "result id"]
    words = {"up": "trades at or above the level 1% above the open", "down": "trades at or below the level 1% below the open", "both": "both in the same minute", "neither": "neither"}
    assert [(x["session"], x["what came first"], x["group"]) for x in rows] == [(str(d), words[w], "Tuesdays" if d.weekday() == 1 else "the rest") for d, w in zip(DAYS, first)]
    _, tuesday = read_table(library_routes().get(at_, params={"group": "Tuesdays"}))
    assert [x["session"] for x in tuesday] == [str(d) for d in DAYS[:6] if d.weekday() == 1]
    said = library_routes().get(at_, params={"outcome": "hit"})
    assert said.status_code == 422 and said.json()["detail"] == "This measure is a list of days, not an outcome: ask for outcome=all."


@pytest.mark.parametrize("measure", [{"type": "count"}, {"type": "path"}])
def test_a_count_and_a_course_over_the_day_have_no_list_of_days(kit, measure):
    kit.store.write_minutes(SYM, race_minutes(["up", "down", "up"]))
    kit.store.rebuild_manifest(SYM)
    rid = kit.call("run_study", {"plan": {**closed(0, 2), "measure": measure}})["result_id"]
    said = library_routes().get(f"/api/lib/results/{rid}/sessions.csv")
    assert said.status_code == 422 and said.json()["detail"] == "This measure is a count or a course over the day: it has no list of sessions."


# ----------------------------------------------------------------------------- what is set for a contract
def test_a_futures_result_says_when_its_contract_is_set_otherwise_now(futures):
    """A file imported again with the right value of a point leaves the same bars: without this the results in the wrong dollars looked up to date."""
    micro, _ = ask(futures, {**OPEN_BAR, "symbol": "MNQ"})
    own, _ = ask(futures, OPEN_BAR)
    assumed, _ = ask(futures, {**OPEN_BAR, "symbol": "MNQ", "costs": {"slippage_ticks": 0}})
    study, _ = ask(futures, {**ST, "symbol": "MNQ"})
    assert [stale_now(futures, x["result_id"]) for x in (micro, own, assumed, study)] == [None] * 4
    was = specs.get("MNQ", futures.store)
    specs.save_user_spec(futures.store, replace(was, name="called otherwise"))
    AF.clear()
    assert stale_now(futures, micro["result_id"]) is None, "its name changes no figure"
    specs.save_user_spec(futures.store, replace(was, multiplier=5.0, commission_per_side=0.95))
    AF.clear()
    said = stale_now(futures, micro["result_id"])
    assert (said["level"], said["reasons"]) == ("data", ["The MNQ contract is set otherwise now than when this was calculated: a point is worth $5.00, not $2.00."])
    assert stale_now(futures, assumed["result_id"])["reasons"] == ["The MNQ contract is set otherwise now than when this was calculated: a point is worth $5.00, not $2.00, "
                                                                 "and the commission a side is $0.95, not $0.60."]
    assert stale_now(futures, own["result_id"]) is None and stale_now(futures, study["result_id"]) is None, "another contract, and a study in points"
    specs.save_user_spec(futures.store, replace(was, tick_size=0.5))
    AF.clear()
    assert "the price moves in steps of 0.5, not 0.25" in stale_now(futures, study["result_id"])["reasons"][0]
    specs.save_user_spec(futures.store, was)
    AF.clear()
    assert [stale_now(futures, x["result_id"]) for x in (micro, own, assumed, study)] == [None] * 4, "set as it was again"
