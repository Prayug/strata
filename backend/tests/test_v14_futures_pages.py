"""V14, where the futures work meets the pages: what a futures result says and how results are set side by side. Made-up bars throughout."""
from __future__ import annotations

from tests.test_v11_plan_api import PLAN, api  # noqa: F401
from tests.test_v14_futures import backtest, days, pages, put  # noqa: F401

import polars as pl
import pytest

from strata.data.store import MarketStore
from strata.futures import changed
from strata.futures.store import FuturesStore
from strata.plan import affected as AF
from strata.plan import toolkit as T
from strata.plan.worker import Inline


def test_futures_backtests_are_set_side_by_side_under_names_that_tell_them_apart(api, pages):  # noqa: F811
    run, _ = pages
    ids = {k: run(backtest(**kw))["result_id"] for k, kw in {
        "long": {}, "short": {"direction": "short"}, "three": {"costs": {"slippage_ticks": 3}}, "draw": {"direction": "random", "seed": 7}, "other": {"direction": "random", "seed": 8}}.items()}
    side = lambda *names: [i["name"] for i in api.get("/api/lib/compare", params={"ids": ",".join(ids[n] for n in names)}).json()["items"]]  # noqa: E731
    long, short = side("long", "short")
    assert "ell short" in short and "ell short" not in long
    assert side("long", "three") == ["1 tick slippage", "3 ticks slippage"] and side("draw", "other") == ["Draw 7", "Draw 8"]
    # beside an options result it is refused, and the reason says what can be compared
    options = run({**PLAN, "kind": "study"})["result_id"]
    r = api.get("/api/lib/compare", params={"ids": f"{ids['long']},{options}"})
    assert r.status_code == 422 and "compare futures backtests with futures backtests" in r.json()["detail"]


def test_contracts_stored_at_two_bar_sizes_can_be_practised_together(tmp_path, monkeypatch):
    from strata.practice import bars
    m = MarketStore(tmp_path / "m")
    fs = FuturesStore(m)
    put(fs, "import", "NQU2026", days("2026-09-01", "2026-09-18"), minutes=1)
    put(fs, "import", "NQZ2026", days("2026-09-01", "2026-09-30"))
    monkeypatch.setattr(bars, "MarketStore", lambda: m)
    bars.forget()
    p = bars.find("NQ", 5)
    assert (p.unit, p.kind, str(p.first), str(p.last)) == (5, "built_continuous", "2026-09-01", "2026-09-30") and "of 2 contracts, one after the other" in p.words
    bars.forget()


# ----------------------------------------------------------------------------- the notice of a result and its own page say the same of its bars
def _kit(m, tmp_path):
    return T.Toolkit(store=m, results=tmp_path / "r", runner=Inline(m.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "runs", origin={"via": "website", "conversation": None})


def _said(tk, rid: str) -> tuple:
    """(the notice, what the page says of the bars) half a minute later in the same process."""
    for memo in (AF._sessions, AF._states, changed._marks, changed._answers):
        memo.clear()
    return tk.call("get_result", {"result_id": rid})["stale"], changed.since(tk.results.load(rid), FuturesStore(tk.store))


TWO_SIZES = [("NQU2026", 1, "2026-09-01", "2026-09-18"), ("NQZ2026", 5, "2026-09-01", "2026-09-30")]
TWO_RUNS = [("NQH2026", 5, "2026-03-02", "2026-03-20"), ("NQM2026", 5, "2026-03-02", "2026-03-31"), ("NQZ2026", 5, "2026-09-21", "2026-12-18"), ("NQH2027", 5, "2026-12-01", "2027-02-26")]


@pytest.mark.parametrize("stored, period, series, on", [(TWO_SIZES, {}, "NQZ2026", "2026-09-28"), (TWO_RUNS, {"start": "2026-03-02", "end": "2026-03-31"}, "NQM2026", "2026-03-26")],
                         ids=["contracts at two bar sizes", "an older run of contracts than the longest"])
def test_a_bar_replaced_in_a_contract_the_result_read_is_said_in_its_notice_too(tmp_path, stored, period, series, on):
    m = MarketStore(tmp_path / "m")
    fs = FuturesStore(m)
    for sid, minutes, a, b in stored:
        put(fs, "import", sid, days(a, b), minutes=minutes)
    tk = _kit(m, tmp_path)
    rid = tk.call("run_backtest", {"plan": backtest(period=period)})["result_id"]
    stale, page = _said(tk, rid)
    assert stale is None and page["same"] is True
    key = next(k for k in fs.keys() if k.symbol == series)
    bars = pl.read_parquet(m.dataset_dir(key) / "data" / f"{on[:4]}.parquet")
    one = bars.filter(pl.col("ts").dt.strftime("%Y-%m-%d %H:%M") == f"{on} 14:30").with_columns(pl.col("close") + 0.25, pl.col("high") + 0.25)
    assert one.height == 1
    fs.write_bars("import", series, key.res, one)
    stale, page = _said(tk, rid)
    month = {"2026-09": "September 2026", "2026-03": "March 2026"}[on[:7]]
    assert page["dates"] == [on] and stale["level"] == "data"
    assert stale["reasons"] == [f"The stored bars of {series} in {month} are not what they were when this was calculated."]


@pytest.mark.parametrize("stored, period, series, more, last", [(TWO_SIZES, {}, "NQZ2026", ("2026-10-01", "2026-10-02"), "2026-09-30"),
                                                                (TWO_RUNS[:2] + [("NQZ2027", 5, "2027-11-01", "2027-11-12"), ("NQH2028", 5, "2027-11-01", "2027-12-10")], {"start": "2027-11-01"}, "NQH2028", ("2027-12-13", "2027-12-14"), None)],
                         ids=["contracts at two bar sizes", "a newer run of contracts than the longest"])
def test_trade_dates_stored_after_the_last_one_are_said_whichever_contracts_were_read(tmp_path, stored, period, series, more, last):
    m = MarketStore(tmp_path / "m")
    fs = FuturesStore(m)
    for sid, minutes, a, b in stored:
        put(fs, "import", sid, days(a, b), minutes=minutes)
    tk = _kit(m, tmp_path)
    rid = tk.call("run_backtest", {"plan": backtest(period=period)})["result_id"]
    last = last or tk.results.load(rid)["period"]["last"]
    assert _said(tk, rid)[0] is None
    put(fs, "import", series, days(*more))
    assert _said(tk, rid)[0]["reasons"] == [f"Its period has no end date, and 2 sessions were stored after its last one ({last})."]
