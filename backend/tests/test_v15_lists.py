"""V15, engine 7.4.0: the provider's list of contracts that a download keeps (store.LISTED_SCHEMA), and for which session it speaks. The second review
of the repaired engine found five faults, each reproduced here through the application's own code, with a control beside it that must stay as it
was. SYNTHETIC exchanges and stores; the expected strikes follow from what each exchange lists, never from the code under test."""
from __future__ import annotations

import math
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import polars as pl
import pytest

from strata.config import ENGINE_VERSION
from strata.core import calendar as cal
from strata.core.ladder import Ladder, evidence
from strata.data import planner
from strata.data.providers import sources as SRC
from strata.data.store import LISTED_SCHEMA, MarketStore, SymbolMeta
from strata.plan import affected as AF
from tests import fix_a_fixture as fx
from tests.helpers import write_minutes
from tests.test_v14_options import D, PREV, rng
from tests.test_v15_ladder import GAP, LIST, World, answer, on_ladder

ATM = {"type": "atm"}


def of(store, day: date, right: str = "call", days: int = 0, strike=None, at: str = "10:00", symbol: str = "SPY") -> dict:
    """A backtest of one entry on `day`, with the independent check."""
    leg = {"id": "x", "side": "buy", "right": right, "strike": strike or ATM, "expiration": {"days": days}}
    return fx.run(MarketStore(store.root), fx.plan(symbol=symbol, period={"start": day.isoformat(), "end": day.isoformat()}, legs=[leg], entry={"at": [at]}, exits={"time": "15:00"}), real_audit=True)


def evening(day: date, hours: int = 2) -> datetime:
    return cal.session_bounds(day)[1].astimezone(timezone.utc) + timedelta(hours=hours)


# ------------------------------------------------------------------------------------------------ 1. a list that is made as of a date
MON, WED, FRI = date(2025, 6, 2), date(2025, 6, 4), date(2025, 6, 6)


def on_massive(folder, monkeypatch) -> MarketStore:
    """The real Massive source; only the pages it reads are made up. One expiration, Friday's: dollars to 560 and five-dollar steps above are listed on
    Monday and Tuesday, and dollars to 580 from Wednesday on, after the share has risen from 552 to 567.40."""
    week = cal.trading_days(MON, FRI)
    prices = dict(zip(week, (552.0, 556.0, 562.0, 565.0, 567.4)))
    listed = lambda d: sorted({*rng(500, 560), *rng(560, 620, 5)} if d < WED else {*rng(500, 580), *rng(580, 620, 5)})  # noqa: E731

    class Pages(SRC.Massive):
        rate = 1e6

        def __init__(self, store=None):
            super().__init__(store)
            self.cache = folder / "cache"

        def available(self):
            return True, "made up"

        def bars_window(self, today=None):
            return date(2025, 1, 2), date(2025, 12, 31)

        def _pages(self, client, url, params):
            if "reference" in url:
                ks = [k for k in listed(date.fromisoformat(params["as_of"])) if params["strike_price.gte"] <= k <= params["strike_price.lte"]]
                yield {"results": [{"ticker": "O:" + SRC.occ_symbol("SPY", FRI, r[0].upper(), k), "expiration_date": FRI.isoformat(), "strike_price": k, "contract_type": r,
                                    "shares_per_contract": 100} for r in ("call", "put") for k in ks if params["expired"] == "false"]}
                return
            occ, (first, last) = url.split("O:")[1].split("/")[0], url.split("/")[-2:]
            k, sign = int(occ[-8:]) / 1000, 1 if occ[-9] == "C" else -1
            yield {"results": [{"t": fx.et_epoch(d, fx.hm(m - 1)) * 1000, "v": 10, **dict.fromkeys("ohlc", round(max(sign * (prices[d] - k), 0) + 2 * math.exp(-abs(prices[d] - k) / 3), 2))}
                               for d in cal.trading_days(date.fromisoformat(first), date.fromisoformat(last)) if k in listed(d) for m in range(575, 961, 5)]}
    store = MarketStore(folder / "market")
    store.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", multiplier=100.0))
    write_minutes(store, "SPY", [cal.prev_trading_day(MON), *week], lambda d, i: prices.get(d, 552.0))
    monkeypatch.setattr(SRC, "option_bar_sources", lambda store=None: [Pages(store)])
    return store


def asks(store, day: date, price: float, points: float, days: int, hold: int = 0) -> dict:
    legs = [{"id": "c", "side": "buy", "right": "C", "quantity": 1, "dte": days, "dte_mode": "exact", "strike": {"method": "atm_offset", "value": points, "unit": "points"}}]
    return planner.acquire_trades(store, {"symbol": "SPY", "options": {"legs": legs, "hold_sessions": hold}}, [{"date": day, "t": fx.et_epoch(day, "10:00"), "price": price}], "massive", None, None, True)


def test_a_list_as_of_a_date_does_not_speak_for_a_later_session(tmp_path, monkeypatch):
    """Monday's question about a call held to Friday keeps Monday's neighbours: 565, then 570. On Friday 566 to 569 were listed too, and at 567.40 the call
    at 565 was traded and confirmed, because the list was dated by the day it was read. For Monday it does speak: 565 is the nearest to 563 there."""
    st = on_massive(tmp_path, monkeypatch)
    assert asks(st, MON, 552.0, 15, 4, hold=4)["result"]["errors"] == []
    held = st.option_bar_index("SPY").filter(pl.col("right") == "C")
    assert {565.0, 570.0} <= set(held.filter(pl.col("date") == FRI)["strike"]) and not {566.0, 567.0} & set(held["strike"])
    assert st.read_listed(st.option_dataset("SPY", "trade"))["listed_at"].unique().to_list() == [cal.session_bounds(MON)[1]]
    assert answer(of(st, FRI)) == ("empty", [GAP])
    assert answer(of(st, MON, days=4, strike={"type": "fixed", "strike": 563})) == ("confirmed", [565])
    asks(st, FRI, 567.4, 0, 0)
    assert answer(of(st, FRI)) == ("confirmed", [567]), "once Friday's own list is asked for"


# ------------------------------------------------------------------------------------------------ 2. 517.50 among whole dollars
def test_a_lone_multiple_of_2_50_names_no_half_dollar_steps(tmp_path):
    """As SPY calls a month out on 11 April 2024: 516, 517, 517.50, 518 were stored. The two half steps around 517.50 were taken for the spacing there, so
    516.50 might be missing and a share price of 516.30 bought nothing. V14 had bought the call at 516."""
    stored = [*rng(513, 517), 517.5, 518]
    lone = Ladder(stored, 516.3)
    assert [lone.nearer(x) for x in (516.3, 516.6, 515.4, 517.2, 517.6)] == [None] * 5 and lone.crossing(513, 517) is None
    assert Ladder([512, 512.5, 513, 514, 515, 516, 517, 518], 514).nearer(513.6) is None, "from above as well"
    assert answer(on_ladder(tmp_path / "a", 516.30, stored, symbol="XYZ", request=lambda k: None)) == ("confirmed", [516])


@pytest.mark.parametrize("stored, price, missing", [
    ([*rng(513, 517), 517.5, 518, 518.5, 519, 520], 516.6, 516.5),  # other half dollars are listed around it
    ([*rng(512, 515), 515.5, 516, 517, 517.5, 518, 519], 516.6, 516.5),
    ([50, 52.5, 55, 57.5, 60, 65, 70, 75, 80, 85, 90], 62.3, 62.5),  # steps of 2.50 are steps
    ([530, 535, 540, 545, 546, 547, 548, 550, 555], 548.71, 549),  # dollars among five-dollar steps
])
def test_steps_that_are_really_finer_still_hold(tmp_path, stored, price, missing):
    assert Ladder(stored, price).nearer(price) == missing
    assert answer(on_ladder(tmp_path, price, stored, symbol="XYZ", request=lambda k: None)) == ("empty", [GAP])


def test_a_saved_trade_beside_finer_steps_is_told_and_one_beside_517_50_is_not(tmp_path, monkeypatch):
    """Version 7.3.0 held the usual spacing against both. The first is refused now, and its saved answer was told no more than the number of its engine."""
    before = lambda self, i: self.usual  # noqa: E731  (the rule of 7.3.0)
    for name, stored, price, takes in (("wings", [530, 535, 540, 545, 546, 547, 548, 550, 555], 548.71, None), ("lone", [*rng(513, 517), 517.5, 518], 516.30, 516)):
        with monkeypatch.context() as m:
            m.setattr(Ladder, "_step_at", before)
            old = on_ladder(tmp_path / name, price, stored, symbol="XYZ", request=lambda k: None)
        assert answer(old) == ("confirmed", [takes or 548])
        AF.clear()
        old = {**old, "symbol": "XYZ", "engine_version": "7.3.0"}
        assert AF.corrections(old)[1][1].startswith("May be affected: an entry is now left out where the strikes stored beside"), "undecided without the stored strikes"
        said = AF.corrections(old, MarketStore(tmp_path / name / "market"))
        assert [level for level, _ in said] == (["older"] if takes else ["older", "affected"]), said
        if not takes:
            assert said[1][1].startswith("Its only entry was on a strike although a nearer one may be missing from the stored prices (2024-11-26 at 10:00, leg p: the money (548.71), "
                                         "traded 548, and 549 may be listed)."), said
