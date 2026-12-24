"""V14, second round of repairs of the options engine, its independent check and the store of option prices. All prices are made up; every
expected figure is worked out by hand or by separate code in this file, never taken from the program."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.store import MarketStore
from strata.engine import engine as E
from strata.plan import backtest as B
from tests import fix_a_fixture as fx

COSTLESS = {"commission_per_contract": 0, "slippage_percent": 0}


def leg(strike="atm", right="call", side="buy", days=0, id="call", **kw) -> dict:
    return {"id": id, "side": side, "right": right, "strike": {"type": "atm"} if strike == "atm" else strike, "expiration": {"days": days} if isinstance(days, int) else days, **kw}


def trades_of(rec: dict) -> list[tuple]:
    """(session, strike of the first option, profit in dollars) of each trade."""
    return [(t["entry_time"][5:10], next(x["strike"] for x in t["legs"] if x.get("strike")), round(t["pnl"], 2)) for t in rec["_trades"]]


# ============================================================================ a split of the shares, with prices stored split-adjusted (Yahoo, Alpaca)
MON, TUE, WED, THU = (date(2024, 3, x) for x in (4, 5, 6, 7))


def split_store(tmp_path: Path) -> MarketStore:
    """An ETF that split 2 for 1 on Wednesday. It traded at about 100 before and about 51 after; the stored share prices are divided by the split
    since, as those providers deliver them: 50.00, 50.50, 51.00, 51.50 at the four opens, half a dollar higher at each close. Every same-day option
    costs its intrinsic value plus 0.40, in the shares of its day: strikes 45 to 110 before the split and 20 to 56 after it.

    By hand, the at-the-money call bought at 10:00 (0.037 of the day's half dollar) and held to the close:
    Monday    100.07: the 100 call, 0.07 + 0.40 = 0.47, ends at 101.00 - 100 = 1.00: +53
    Tuesday   101.07: the 101 call, 0.47, ends at 102.00 - 101 = 1.00: +53
    Wednesday  51.04: the 51 call, 0.44, ends at 51.50 - 51 = 0.50: +6
    Thursday   51.54: the 52 call, 0.40, ends at 52.00: -40"""
    level = {MON: 50.0, TUE: 50.5, WED: 51.0, THU: 51.5}

    def spot(d, i):
        return round(level.get(d, 49.5) + 0.5 * max(i, 0) / 390, 4)
    prints = [(d, fx.hm(571 + i), k, "C", d, round(max(spot(d, i) * m - k, 0) + 0.40, 2))
              for d in level for m, strikes in [(2, range(45, 111)) if d < WED else (1, range(20, 57))] for i in range(cal.session_minutes(d)) for k in strikes]
    st = fx.build(tmp_path, list(level), spot, prints, symbol="TQQQ")
    for key in st.datasets("TQQQ", "underlying"):
        st.ensure_dataset(key.provider, "TQQQ", "underlying", key.obs, key.res, adjustment="split")
    st.write_corporate_actions("TQQQ", pl.DataFrame([{"ex_date": WED, "action": "split", "ratio": 2.0}]))
    return st


def ask_split(st: MarketStore, first: date, last: date, weekdays: list[str] | None = None) -> dict:
    return fx.run(st, fx.plan(symbol="TQQQ", period={"start": first.isoformat(), "end": last.isoformat()}, legs=[leg()], exits={"hold_to_expiration": True},
                              entry={"at": ["10:00"], **({"where": [{"type": "weekday", "days": weekdays}]} if weekdays else {})}), real_audit=True)


SPLIT_DAYS = [("03-04", 100.0, 53.0), ("03-05", 101.0, 53.0), ("03-06", 51.0, 6.0), ("03-07", 52.0, -40.0)]
SPLIT_SHAPES = {"the whole period": (MON, THU, None, [0, 1, 2, 3]), "no entry on the day of the split": (MON, THU, ["mon", "tue", "thu"], [0, 1, 3]),
                "it begins on the day of the split": (WED, THU, None, [2, 3]), "it begins after the split": (THU, THU, None, [3]), "it ends before the split": (MON, TUE, None, [0, 1])}


@pytest.fixture(scope="module")
def after_a_split(tmp_path_factory):
    return split_store(tmp_path_factory.mktemp("split"))


@pytest.mark.parametrize("plain", ["", "1"], ids=["fast", "plain loop"])
@pytest.mark.parametrize("shape", list(SPLIT_SHAPES))
def test_a_period_around_a_split_is_answered_with_the_strikes_of_each_day(after_a_split, monkeypatch, shape, plain):
    """The strikes and option prices are written in the shares of their day, the stored share prices in today's: engine and check both allow for that."""
    monkeypatch.setenv("STRATA_ENGINE_PLAIN_LOOP", plain) if plain else monkeypatch.delenv("STRATA_ENGINE_PLAIN_LOOP", raising=False)
    first, last, weekdays, which = SPLIT_SHAPES[shape]
    rec = ask_split(after_a_split, first, last, weekdays)
    assert (rec["status"], trades_of(rec)) == ("confirmed", [SPLIT_DAYS[k] for k in which]), [c for c in rec["check"]["checks"] if not c["ok"]]


def test_the_same_question_about_a_split_has_the_same_answer_every_time(after_a_split):
    """One program answers one question after the other, and keeps the share prices it has read."""
    E.SERIES.clear()
    answers = [trades_of(ask_split(after_a_split, MON, THU, days)) for days in (None, None, ["mon", "tue", "thu"], None)]
    assert answers == [SPLIT_DAYS, SPLIT_DAYS, [SPLIT_DAYS[k] for k in (0, 1, 3)], SPLIT_DAYS]
