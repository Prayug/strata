"""V14, second review, the Library: a figure is found as it is shown, a second line says only what the name does not, and the price of a position that
holds shares is a price a share. Hand-made records only."""
import copy

import pytest

from strata.plan import library as L
from tests.test_v12_library import backtest_record, save, study_record


@pytest.fixture
def lib(tmp_path, monkeypatch):
    from strata.config import get_settings, override_settings
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    for memo in (L._facts_of_file, L._subs):
        memo.clear()
    monkeypatch.setattr(L, "stale_of", lambda rid, rec=None: None)
    monkeypatch.setattr(L, "_db_entries", lambda: [])
    monkeypatch.setattr(L, "_practice_entries", lambda: [])
    yield L.results_dir()
    override_settings(data_dir=old)


def ids(q):
    return [e["ref"].split(":")[1] for e in L.entries(q)["entries"]]


def test_a_figure_is_found_the_way_it_is_shown_and_the_way_it_is_typed(lib, monkeypatch):
    a, b = backtest_record("aaaaaaaaaaaa"), backtest_record("bbbbbbbbbbbb", created="2026-12-07T21:00:00+00:00")
    a["headline"], b["headline"] = "SPY: 474 trades, net loss of $13,974.92 after $4,776.92 of costs.", "SPY: 12 trades, net -$1,397.40."
    save(lib, a), save(lib, b)
    shown = {"aaaaaaaaaaaa": "It lost $13,975 after costs on 474 trades.", "bbbbbbbbbbbb": "It lost $1,397 after costs on 12 trades."}
    monkeypatch.setattr(L, "_figure_of", shown.get)
    for q in ("13,975", "$13,975", "13975", "lost $13,975", "13,974.92", "$4,776.92"):
        assert ids(q) == ["aaaaaaaaaaaa"], q
    assert ids("-$1,397.40") == ids("−1,397.40") == ["bbbbbbbbbbbb"]
    assert ids("999,999") == []


def test_words_that_do_not_stand_together_are_looked_for_one_by_one(lib, monkeypatch):
    save(lib, backtest_record("aaaaaaaaaaaa", question="Follow the first candle on SPY")), save(lib, study_record("cccccccccccc"))
    assert ids("candle first follow") == ["aaaaaaaaaaaa"]                       # apart
    assert ids("the first candle") == ["aaaaaaaaaaaa"]                          # together
    assert ids("candle nonsense") == []


def test_a_second_line_stands_beside_another_result_of_the_same_name_only(lib):
    a, b, c = backtest_record("aaaaaaaaaaaa"), backtest_record("bbbbbbbbbbbb", created="2026-12-07T21:00:00+00:00"), backtest_record("cccccccccccc", created="2026-12-07T22:00:00+00:00")
    b["plan"]["costs"] = {**b["plan"].get("costs", {}), "commission_per_contract": 1.0}          # a commission is in the name
    c["plan"]["account"] = {"capital": 50_000}                                                   # what an account began with is not
    c["parts"] = [{**p, "text": "$50,000 at the start"} if p["path"] == "account" else p for p in c["parts"]] + ([] if any(p["path"] == "account" for p in c["parts"]) else [{"path": "account", "text": "$50,000 at the start"}])
    for r in (a, b, c):
        save(lib, r)
    e = {x["ref"].split(":")[1]: x for x in L.entries()["entries"]}
    assert e["bbbbbbbbbbbb"]["title"] != e["aaaaaaaaaaaa"]["title"] == e["cccccccccccc"]["title"]
    assert e["bbbbbbbbbbbb"]["subtitle"] == "" and "$50,000" in e["cccccccccccc"]["subtitle"]


def test_a_period_is_the_days_that_were_tested_not_the_ones_asked_for():
    me = {"id": "a", "parts": {"period": "since 2020", "size": "1 contract"}, "tested": ["2025-01-02", "2026-12-04"], "costs": {}}
    other = {"id": "b", "parts": {"period": "from 2025-06-02 to 2025-12-31", "size": "1 contract"}, "tested": ["2025-06-02", "2025-12-31"], "costs": {}}
    assert L.subtitle_between(me, other) == "2 Jan 2025 to 4 Dec 2026"
    whole = {**other, "parts": {**other["parts"], "period": "over the whole stored history"}, "tested": me["tested"]}
    assert L.subtitle_between(me, whole) == "2 Jan 2025 to 4 Dec 2026, all that is stored of what was asked"


def test_the_tested_days_are_read_from_every_kind_of_record():
    assert L._tested(backtest_record("aaaaaaaaaaaa")) == ["2024-02-01", "2024-02-05"]
    assert L._tested(study_record("cccccccccccc")) == ["2023-01-03", "2024-01-05"]
    assert L._tested({"period": {"first": "2026-09-10", "last": "2026-12-11"}}) == ["2026-09-10", "2026-12-11"]
    assert L._tested({}) is None and L._tested({"period": None, "sessions": 5}) is None


def test_the_price_of_shares_with_a_call_sold_on_them_is_a_price_a_share():
    share = {"kind": "stock", "side": "buy", "ratio": 100, "multiplier": 1.0, "entry_price": 336.23, "exit_price": 336.46}
    call = {"kind": "option", "side": "sell", "ratio": -1, "multiplier": 100.0, "entry_price": 1.25, "exit_price": 0.47}
    t = {"legs": [call, share]}
    assert L._unit_price(t, "entry_price") == pytest.approx(334.98) and L._unit_price(t, "exit_price") == pytest.approx(335.99)
    spread = {"legs": [{**call, "side": "buy", "ratio": 1, "entry_price": 3.0}, {**call, "ratio": -2, "entry_price": 1.0}]}
    assert L._unit_price(spread, "entry_price") == pytest.approx(1.0)
    old = copy.deepcopy(spread)                                                                  # a record without the contract's size: 100 shares a contract
    for leg in old["legs"]:
        del leg["multiplier"]
    assert L._unit_price(old, "entry_price") == pytest.approx(1.0)
