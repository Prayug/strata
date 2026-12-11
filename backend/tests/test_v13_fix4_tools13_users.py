"""V13 fix4 (users round r1), the futures, account and lab tools: a plan that names a provider is never run on another dataset,
an imported daily file is told apart from the built-in series and the way to import is the page's form, a sessions study gives
counts of days, a pass rate says in which years its passes came, and the lab's program count is distinct configurations with
working page links. All bars and trades here are SYNTHETIC."""
from __future__ import annotations

import json

import polars as pl
import pytest

from strata.account import tools as AT
from strata.data.store import MarketStore
from strata.futures import tools as FT
from strata.futures.store import FuturesStore
from tests.test_v13_account_tools import RULES, FakeToolkit, stored_trade
from tests.test_v13_futures_plan_tools import _bars


@pytest.fixture()
def store(tmp_path):
    m = MarketStore(tmp_path / "market")
    fs = FuturesStore(m)
    fs.write_bars("synthetic", "NQZ2026", "5m", _bars(), root="NQ", asset_class="future", series_kind="contract", contract="NQZ2026",
                  expiration="2026-12-18", synthetic=True, adjustment="none")
    b = _bars()
    daily = b.group_by_dynamic("ts", every="1d").agg(pl.col("open").first(), pl.col("high").max(), pl.col("low").min(), pl.col("close").last(),
                                                    pl.col("volume").sum(), pl.col("open_interest").first())
    fs.write_bars("import", "NQ.c", "1d", daily, root="NQ", asset_class="future", series_kind="provider_continuous", synthetic=True, adjustment="none")
    return m


SESSIONS = {"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "period": {"start": "2026-11-30"}, "measure": {"type": "sessions", "windows": ["rth"]}}


def test_a_plan_naming_a_provider_that_holds_only_daily_bars_is_refused_and_never_run_on_another_dataset(store, tmp_path):
    plan = {**SESSIONS, "series": {"provider": "import"}}
    chk = FT.check_plan(plan, store)
    assert chk["valid"] is False and "reading" not in chk
    words = json.dumps(chk)
    assert "import" in words and "daily" in words
    out = FT.run(plan, store, tmp_path / "plan_results")
    assert "error" in out and "brief" not in out and not (tmp_path / "plan_results").exists()
    # the same plan without a provider still runs, on the synthetic intraday contract, and its brief names that dataset
    ok = FT.run(SESSIONS, store, tmp_path / "plan_results")
    assert ok["brief"]["series"]["provider"] == "synthetic" and ok["brief"]["series"]["id"] == "NQZ2026"


def test_daily_series_lines_name_their_provider_so_an_import_is_told_apart(store):
    d = FT.describe(store)
    nq = next(i for i in d["instruments"] if i["root"] == "NQ")
    lines = FT.series_lines(nq["series"])
    daily = [x for x in lines if x.startswith("daily bars only")]
    assert daily and "import NQ.c" in daily[0] and "the user's own import" in daily[0]


def test_the_way_to_import_is_the_futures_page_form_not_a_terminal_command(store):
    words = " ".join(FT.describe(store)["data"]) + FT.guide()
    assert "Futures page" in words and "strata futures import" not in words


def test_a_sessions_study_brief_gives_counts_of_days_that_agree_with_its_percentage(store):
    rec = FT.run(SESSIONS, store)["record"]
    b = FT.brief(rec)
    c = b["counts"]["rth"]
    f = rec["figures"]["rth"]
    assert c["dates"] == f["dates"] and c["closed_higher"] + c["closed_lower"] + c["unchanged"] == c["dates"]
    assert round(100.0 * c["closed_higher"] / c["dates"], 6) == round(f["up_days_percent"], 6)


def test_pass_rate_says_by_start_year_where_its_passes_came_from(tmp_path):
    (tmp_path / "plan_results").mkdir()
    days = ["2024-12-26", "2024-12-27", "2024-12-30", "2024-12-31", "2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07"]
    trades = [stored_trade(i + 1, d, (150 if i % 3 else -90), 180, -120, units=2) for i, d in enumerate(days)]
    (tmp_path / "plan_results" / "aaaaaaaaaaaa.json").write_text(json.dumps({"kind": "backtest", "status": "confirmed", "reading": "synthetic", "_trades": trades}))
    pr = AT.account_pass_rate(FakeToolkit(tmp_path), RULES, result_id="aaaaaaaaaaaa")
    years = pr["by_start_year"]
    assert set(years) == {"2024", "2025"} and "starts_by_day" not in pr
    main = pr["conservative"] or pr["optimistic"]
    assert sum(y["passed"] for y in years.values()) == main["passed"] and sum(y["failed"] for y in years.values()) == main["failed"]
    if main["passed"]:
        assert pr["passing_starts"]["count"] == main["passed"] and pr["passing_starts"]["first"] <= pr["passing_starts"]["last"]


def test_lab_findings_count_distinct_configurations_as_trials_with_rows_beside_and_give_page_links(tmp_path):
    from strata.lab import investigate as I
    from strata.lab import tools as LT
    from tests.test_v13_lab_app_investigation import GAP, GAP_GRID, WORDS, synthetic_data
    lab = I.Lab(tmp_path / "lab", data=synthetic_data())
    inv = LT.call(lab, "lab_start", {"question": "Find intraday strategies for SPY", "title": "synthetic fix4 test"})["investigation"]
    g = LT.call(lab, "lab_run_family", {"investigation": inv, "name": "gap-down", "base": GAP, "grid": GAP_GRID, **WORDS})
    LT.call(lab, "lab_validate", {"investigation": inv, "family": "gap-down", "spec": g["centre"]["spec"]})  # the centre again, on validation: a second row
    LT.call(lab, "lab_conclude", {"investigation": inv})
    out = LT.findings_list(lab)
    assert out["trials_program"] == lab.registry.trials() and out["rows_program"] == lab.registry.count()
    assert out["rows_program"] > out["trials_program"]
    f = out["findings"][0]
    assert f["page"] == f"/discover?finding={f['id']}" and LT.finding_brief(lab, f["id"])["page"] == f["page"]
