"""V14, second round of repairs of the options engine, its independent check and the store of option prices. All prices are made up; every
expected figure is worked out by hand or by separate code in this file, never taken from the program."""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import polars as pl
import pytest

from strata.audit import reference as R
from strata.core import calendar as cal
from strata.data.providers import sources as SRC
from strata.data.store import MarketStore, SymbolMeta, minutes_to_daily
from strata.engine import engine as E
from strata.plan import audit as A
from strata.plan import backtest as B
from strata.plan import compare as CP
from strata.plan import insight as I
from tests import fix_a_fixture as fx
from tests.helpers import et_epoch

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


# ============================================================================ a minute in which the share did not trade, and the option did
FIVE = cal.trading_days(date(2024, 3, 4), date(2024, 3, 8))
WEDNESDAY, THURSDAY = FIVE[2], FIVE[3]


def without_minutes(st: MarketStore, days: list[date], price: float, missing: set[tuple[date, str]], symbol: str = "SPY") -> None:
    """One-minute prices of a share that stands still, without the bars that end at `missing` (session, "HH:MM")."""
    rows = [(et_epoch(d, fx.hm(570 + i)), price, price, price, price, 1000.0) for d in days for i in range(cal.session_minutes(d)) if (d, fx.hm(571 + i)) not in missing]
    df = pl.DataFrame(rows, schema=["ts", "open", "high", "low", "close", "volume"], orient="row").with_columns(
        pl.from_epoch("ts", time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC")))
    st.write_minutes(symbol, df)
    st.write_daily(symbol, minutes_to_daily(df))


def gap_store(tmp_path: Path, monkeypatch, missing: set[tuple[date, str]], quiet: dict | None = None) -> MarketStore:
    """The share stands at 500.11 on five sessions. Every same-day option costs 1.00 each minute; on Wednesday 1.50 at 11:00 alone and 1.10 from 11:40
    on, on Thursday 0.45 at 11:00 alone. `quiet`: {session: (from, to)}, the minutes in which no option trades."""
    def price(d, m):
        return 1.50 if (d, m) == (WEDNESDAY, 660) else 0.45 if (d, m) == (THURSDAY, 660) else 1.10 if d == WEDNESDAY and m >= 700 else 1.00
    silent = {d: range(fx.mk(a), fx.mk(b) + 1) for d, (a, b) in (quiet or {}).items()}
    prints = [(d, fx.hm(m), k, r, d, price(d, m)) for d in FIVE for m in range(571, 961) if m not in silent.get(d, ()) for k in range(497, 504) for r in "CP"]
    monkeypatch.setattr(fx, "write_minutes", lambda st, sym, days, spot: without_minutes(st, days, 500.11, missing, sym))
    return fx.build(tmp_path, FIVE, None, prints)


def ask_gap(st: MarketStore, **kw) -> dict:
    d = {"period": {"start": FIVE[0].isoformat(), "end": FIVE[-1].isoformat()}, "legs": [leg()], "entry": {"at": ["10:00"]}}
    return fx.run(st, fx.plan(**{**d, **kw}), real_audit=True)


def one(rec: dict, day: date) -> tuple:
    """(minute of the entry, minute of the exit, how it ended, profit) of the trade of a session."""
    t = next(t for t in rec["_trades"] if t["entry_time"].startswith(day.isoformat()))
    return t["entry_time"][11:16], t["exit_time"][11:16], t["exit_reason"], round(t["pnl"], 2)


@pytest.fixture(params=["", "1"], ids=["fast", "plain loop"])
def each_path(request, monkeypatch):
    monkeypatch.setenv("STRATA_ENGINE_PLAIN_LOOP", request.param) if request.param else monkeypatch.delenv("STRATA_ENGINE_PLAIN_LOOP", raising=False)


@pytest.mark.parametrize("missing", [set(), {(WEDNESDAY, "11:00"), (THURSDAY, "11:00")}, {(WEDNESDAY, "11:00"), (WEDNESDAY, "10:59"), (THURSDAY, "11:00")}], ids=["every bar", "one bar absent", "two in a row"])
def test_a_target_or_stop_reached_while_the_share_did_not_trade_is_carried_out(tmp_path, monkeypatch, each_path, missing):
    """Target and stop at half of the 1.00 paid: 1.50 on Wednesday at 11:00 is the target met exactly, +50; 0.45 on Thursday at 11:00 is past the stop,
    -55; Monday, Tuesday and Friday end at 15:45 where they began."""
    rec = ask_gap(gap_store(tmp_path, monkeypatch, missing), exits={"time": "15:45", "profit_target": {"percent": 50}, "stop_loss": {"percent": 50}})
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    assert (one(rec, WEDNESDAY), one(rec, THURSDAY)) == (("10:00", "11:00", "profit_target", 50.0), ("10:00", "11:00", "stop_loss", -55.0))
    assert round(rec["figures"]["net_pnl"], 2) == -5.00


def test_an_exit_some_minutes_after_the_entry_does_not_wait_for_the_share(tmp_path, monkeypatch, each_path):
    rec = ask_gap(gap_store(tmp_path, monkeypatch, {(WEDNESDAY, "11:00"), (THURSDAY, "11:00")}), exits={"after_minutes": 60})
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    assert (one(rec, WEDNESDAY)[1::2], one(rec, THURSDAY)[1::2]) == (("11:00", 50.0), ("11:00", -55.0))


def test_a_delayed_exit_is_made_at_the_option_s_first_trade(tmp_path, monkeypatch, each_path):
    """On Wednesday no option trades from 15:38 to 15:46, so the 15:45 exit is made at 15:47, a minute in which the share has no bar."""
    rec = ask_gap(gap_store(tmp_path, monkeypatch, {(WEDNESDAY, "15:47")}, quiet={WEDNESDAY: ("15:38", "15:46")}), exits={"time": "15:45"})
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    assert (one(rec, WEDNESDAY), round(rec["figures"]["net_pnl"], 2)) == (("10:00", "15:47", "time_exit", 10.0), 10.0)  # 1.00 to 1.10


def test_an_exit_at_an_early_close_is_made_at_the_close_though_the_share_s_bars_stop_before_it(tmp_path, monkeypatch, each_path):
    """3 July 2024 closes at 13:00. The share has no bar after 12:57; the call expiring on 5 July trades each minute, at 1.00 until 12:57 and then at 1.10,
    1.20 and 1.30. The plan sells at 15:30, on such a day at the close: +30."""
    early, end = date(2024, 7, 3), date(2024, 7, 5)
    prints = [(early, fx.hm(m), k, "C", end, round(1.00 + 0.10 * max(0, m - 777), 2)) for m in range(571, 781) for k in range(497, 504)]
    monkeypatch.setattr(fx, "write_minutes", lambda st, sym, days, spot: without_minutes(st, days, 500.11, {(early, x) for x in ("12:58", "12:59", "13:00")}, sym))
    rec = fx.run(fx.build(tmp_path, [early], None, prints), fx.plan(period={"start": early.isoformat(), "end": early.isoformat()}, legs=[leg(days=2)], entry={"at": ["10:00"]},
                                                                    exits={"time": "15:30"}, early_close="exit_at_close"), real_audit=True)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    begun, ended, _rule, profit = one(rec, early)
    assert (begun, ended, profit) == ("10:00", "13:00", 30.0)


def test_the_check_finds_a_target_met_exactly_that_was_not_carried_out(tmp_path, monkeypatch):
    """The check is not the engine: an engine that passes over the 11:00 minute sells on Wednesday at 15:45 for 1.10, +10. The option was worth exactly the
    target at 11:00, so that result is not confirmed."""
    monkeypatch.setattr(E.Backtester, "_signal_ticks", lambda self, d, a, b: {a + 60 * k for k in range((b - a) // 60 + 1) if (d, k) != (WEDNESDAY, 90)})
    rec = ask_gap(gap_store(tmp_path, monkeypatch, {(WEDNESDAY, "11:00")}), exits={"time": "15:45", "profit_target": {"percent": 50}})
    assert one(rec, WEDNESDAY) == ("10:00", "15:45", "time_exit", 10.0)
    assert (rec["status"], [c["name"] for c in rec["check"]["checks"] if not c["ok"]]) == ("withheld", ["missed_exits"])


@pytest.mark.parametrize("rule, at, profit", [("underlying_up", "11:00", 50.0), ("underlying_down", "12:00", -50.0)])
def test_an_exit_on_the_share_s_own_move_met_exactly_is_carried_out(tmp_path, each_path, rule, at, profit):
    """From 100.00 to 100.50 (at 11:00 alone) is half a percent, and so is 100.00 to 99.50 (at 12:00 alone). The call bought at 1.00 trades at 1.50 and at
    0.50 in those minutes and at 1.00 in every other."""
    prints = [(MON, fx.hm(m), k, "C", MON, {660: 1.50, 720: 0.50}.get(m, 1.00)) for m in range(571, 961) for k in range(97, 104)]
    st = fx.build(tmp_path, [MON], lambda d, i: {660: 100.50, 720: 99.50}.get(571 + i, 100.00), prints)
    rec = fx.run(st, fx.plan(period={"start": MON.isoformat(), "end": MON.isoformat()}, legs=[leg()], entry={"at": ["10:00"]}, exits={"time": "15:45", rule: 0.5}), real_audit=True)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    assert one(rec, MON)[1::2] == (at, profit)


# ============================================================================ one library, used by Strata 13 and by Strata 14
TEN = ["date", "occ", "expiration", "strike", "right", "bars", "status", "pages", "fetched_at", "window"]  # Strata 13's list of contracts, by hand
IN_THE_AFTERNOON = et_epoch(MON, "13:15")


def at_noon(k: int) -> datetime:
    return datetime(2024, 3, 9, 12, k, tzinfo=timezone.utc)


def contracts(strikes, fetched: int, **more) -> list[dict]:
    """Rows of the list of contracts: Monday's same-day calls, fetched at this minute of a later noon."""
    return [{"date": MON, "occ": SRC.occ_symbol("SPY", MON, "C", float(k)), "expiration": MON, "strike": float(k), "right": "C", "bars": 0, "status": "empty", "pages": 1,
             "fetched_at": at_noon(fetched), "window": "09:30-16:00 ET", **more} for k in strikes]


def strata_13_writes(st: MarketStore, rows: list[dict]) -> None:
    """What Strata 13 (engine 7.2.9) does to the file, copied from its store.write_option_bars: it adds its ten columns under those that are there."""
    ip = the_list(st)
    new = pl.DataFrame(rows).select(TEN).cast({"bars": pl.Int32, "pages": pl.Int32, "fetched_at": pl.Datetime("us", "UTC")})
    pl.concat([pl.read_parquet(ip), new]).unique(subset=["date", "occ"], keep="last").sort(["date", "expiration", "right", "strike"]).write_parquet(ip, compression="zstd")


def the_list(st: MarketStore) -> Path:
    return st.dataset_dir(st.option_dataset("SPY", "trade")) / "index.parquet"


def moments(st: MarketStore) -> dict[float, int | None]:
    x = st.option_bar_index("SPY")
    return dict(zip(x["strike"].to_list(), x["asked_ts"].to_list()))


@pytest.fixture()
def library(tmp_path) -> MarketStore:
    """Strikes 500 and 501 known by the open, 502 asked for at 13:15, 503 stored without its moment."""
    st = MarketStore(tmp_path / "market")
    st.write_option_bars("SPY", "testfeed", None, contracts([500, 501], 0, asked_ts=0))
    st.write_option_bars("SPY", "testfeed", None, contracts([502], 1, asked_ts=IN_THE_AFTERNOON) + contracts([503], 1))
    return st


def test_strata_13_can_go_on_storing_option_trades_in_a_library_strata_14_has_used(library):
    was = {500.0: 0, 501.0: 0, 502.0: IN_THE_AFTERNOON, 503.0: None}
    assert pl.read_parquet(the_list(library)).columns == TEN and moments(library) == was
    strata_13_writes(library, contracts([504], 2))
    assert moments(library) == {**was, 504.0: None}  # Strata 13 does not say when it asked
    library.write_option_bars("SPY", "testfeed", None, contracts([505], 3, asked_ts=IN_THE_AFTERNOON))
    strata_13_writes(library, contracts([506], 4))
    assert moments(library) == {**was, 504.0: None, 505.0: IN_THE_AFTERNOON, 506.0: None}
    assert pl.read_parquet(the_list(library)).columns == TEN


def test_a_contract_strata_13_has_fetched_again_may_have_been_asked_for_at_any_time(library):
    """A day imported whole says nothing of the moment, in Strata 14 too: the later second gives way. One known by the open stays known by the open."""
    strata_13_writes(library, contracts([500, 502], 5))
    assert moments(library) == {500.0: 0, 501.0: 0, 502.0: None, 503.0: None}
    library.write_option_bars("SPY", "testfeed", None, contracts([507], 6, asked_ts=IN_THE_AFTERNOON))
    assert moments(library) == {500.0: 0, 501.0: 0, 502.0: None, 503.0: None, 507.0: IN_THE_AFTERNOON}


def test_a_list_with_the_moments_in_it_is_read_and_brought_back_to_ten_columns_at_the_next_write(tmp_path):
    """Strata 14 kept them in the list itself for a while (24 December 2026)."""
    for name, write in {"a download": lambda st: st.write_option_bars("SPY", "testfeed", None, contracts([504], 7, asked_ts=IN_THE_AFTERNOON)),
                        "a moment noted": lambda st: st.note_asked(st.option_dataset("SPY", "trade"), {(MON, SRC.occ_symbol("SPY", MON, "C", 502.0)): et_epoch(MON, "10:00")}),
                        "old sessions removed": lambda st: st.remove_sessions_before(st.option_dataset("SPY", "trade"), MON)}.items():
        st = MarketStore(tmp_path / name / "market")
        st.write_option_bars("SPY", "testfeed", pl.DataFrame([{"ts": at_noon(0).replace(day=1), "occ": "x", "expiration": MON, "strike": 1.0, "right": "C", "close": 1.0}]),
                             contracts([500, 502, 503], 1) + [{**contracts([500], 1)[0], "date": date(2024, 3, 1)}])
        own = pl.read_parquet(the_list(st)).with_columns(pl.col("strike").replace_strict({500.0: 0, 502.0: IN_THE_AFTERNOON}, default=None, return_dtype=pl.Int64).alias("asked_ts"))
        own.write_parquet(the_list(st))
        assert {k: v for k, v in moments(st).items()} == {500.0: 0, 502.0: IN_THE_AFTERNOON, 503.0: None}, name
        assert the_list(st).read_bytes() and pl.read_parquet(the_list(st)).columns == [*TEN, "asked_ts"], f"{name}: reading changes nothing"
        write(st)
        assert pl.read_parquet(the_list(st)).columns == TEN, name
        assert moments(st) == {**({504.0: IN_THE_AFTERNOON} if name == "a download" else {}), 500.0: 0, 503.0: None,
                               502.0: et_epoch(MON, "10:00") if name == "a moment noted" else IN_THE_AFTERNOON}, name


def test_a_removed_session_leaves_no_moment_behind(tmp_path):
    st = MarketStore(tmp_path / "market")
    old = [{**r, "date": date(2024, 3, 1)} for r in contracts([500], 0, asked_ts=et_epoch(date(2024, 3, 1), "13:15"))]
    st.write_option_bars("SPY", "testfeed", pl.DataFrame([{"ts": datetime(2024, 3, 1, 15, tzinfo=timezone.utc), "occ": old[0]["occ"], "expiration": MON, "strike": 500.0,
                                                           "right": "C", "close": 1.0}]), old + contracts([500], 0, asked_ts=IN_THE_AFTERNOON))
    key = st.option_dataset("SPY", "trade")
    st.remove_sessions_before(key, MON)
    assert pl.read_parquet(the_list(st).with_name("asked.parquet"))["date"].to_list() == [MON]
    st.write_option_bars("SPY", "testfeed", None, [{k: v for k, v in old[0].items() if k != "asked_ts"}])  # fetched again, without a moment
    assert dict(st.option_bar_index("SPY").select("date", "asked_ts").iter_rows()) == {date(2024, 3, 1): None, MON: IN_THE_AFTERNOON}


def test_the_moments_are_part_of_the_version_of_the_data_whoever_wrote_last(library):
    """Results are kept by the version of the data. Strata 13 lists the files of a dataset without this one, which it does not know: the list it leaves is
    completed before the version is read, or two states of the moments would have one version."""
    key = library.option_dataset("SPY", "trade")
    first = library.dataset_versions("SPY")[key.id]
    files = library.head(key)["files"]
    assert "asked.parquet" in files and "index.parquet" in files
    # Strata 13 writes its own list of the same files
    import json
    head = library.dataset_dir(key) / "HEAD"
    (head.parent / "manifests" / "000009-13.json").write_text(json.dumps({**library.head(key), "seq": 9, "version": "13", "files": {f: v for f, v in files.items() if f != "asked.parquet"}}))
    head.write_text("000009-13.json")
    assert library.dataset_versions("SPY")[key.id] == first
    assert library.note_asked(key, {(MON, SRC.occ_symbol("SPY", MON, "C", 502.0)): et_epoch(MON, "10:00")}) == 1
    assert library.dataset_versions("SPY")[key.id] not in (first, "13")


def test_an_expiration_asked_for_earlier_is_offered_at_once(tmp_path):
    """The summary of the list is kept while the list is unchanged. A moment noted without a download changes only the moments."""
    prints = [(MON, "10:00", 500, "C", TUE, 1.0)]
    st = fx.build(tmp_path, [MON], lambda d, i: 500.0, prints)
    row = {"date": MON, "occ": SRC.occ_symbol("SPY", TUE, "C", 500.0), "expiration": TUE, "strike": 500.0, "right": "C", "bars": 1, "status": "ok", "pages": 1}
    the_list(st).unlink()
    st.write_option_bars("SPY", "testfeed", None, [{**row, "asked_ts": IN_THE_AFTERNOON}])
    days = lambda: sorted(B.stored_expirations(st, "SPY").at(MON, 600).by_session[MON])  # noqa: E731  (what an entry at 10:00 is offered)
    assert days() == []
    assert st.note_asked(st.option_dataset("SPY", "trade"), {(MON, row["occ"]): et_epoch(MON, "09:45")}) == 1
    assert days() == [1]


# ============================================================================ the Builder and the second simulator, when the strike at the money is not known yet
def around_480(tmp_path: Path, later: set[float] = frozenset(), absent: set[float] = frozenset()) -> MarketStore:
    """SPY stands at 480.11 on Monday. The same-day calls and puts from 477 to 483 trade every minute; those of `later` were asked for by a question about
    13:15, those of `absent` are not stored. A call costs what it is worth plus 2.00 x (1 - minutes since 9:31 / 400)."""
    level, days = 480.11, [MON]
    prints = [(MON, fx.hm(m), k, r, MON, round(max((level - k) * (1 if r == "C" else -1), 0) + 2.0 * (1 - (m - 571) / 400), 2))
              for m in range(571, 961) for k in range(477, 484) if k not in absent for r in "CP"]
    st = fx.build(tmp_path, days, lambda d, i: level, prints)
    the_list(st).unlink()
    st.write_option_bars("SPY", "testfeed", None, [{"date": MON, "occ": SRC.occ_symbol("SPY", MON, r, float(k)), "expiration": MON, "strike": float(k), "right": r, "bars": 390, "status": "ok",
                                                   "pages": 1, "asked_ts": IN_THE_AFTERNOON if k in later else 0} for k in range(477, 484) if k not in absent for r in "CP"])
    return st


BUILDER = {"start": MON.isoformat(), "end": MON.isoformat(), "pricing": {"mode": "trades"}, "execution": {"signal_interval_minutes": 1},
           "strategies": [{"name": "ATM call", "symbol": "SPY", "legs": [{"id": "c", "side": "buy", "right": "C", "dte": 0, "dte_mode": "exact", "strike": {"method": "atm_offset", "value": 0.0}}],
                           "entry": {"conditions": {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "entry_times", "params": {"times": "10:00"}}]}},
                           "exits": {"profit_target": {"enabled": False}, "stop_loss": {"enabled": False}, "time_exit": {"enabled": True, "time": "15:00", "dte_lte": None}}}]}


def built(st: MarketStore) -> tuple:
    """(strikes bought, reasons of the signals not filled) of the Builder's question."""
    r = E.run_backtest(BUILDER, store=st, record_paths=False)
    return [t["legs"][0]["strike"] for t in r.trades], " ".join(str(x.get("reason") or x) for x in (r.diagnostics or {}).get("skipped_signals") or [])


def second(st: MarketStore) -> tuple:
    """The same question in the second simulator: (strike and entry price, or None; why not)."""
    out = R.simulate_session(R.load_session(st, "SPY", MON, "trade"), R.Spec(legs=[R.Leg("buy", "C")], entry="10:00", time_exit="15:00", observation="trade", signal_interval_min=1))
    leg_ = (out["trade"] or {}).get("legs")
    return (leg_[0]["strike"], round(leg_[0]["entry_price"], 2)) if leg_ else None, out["skipped"]


def test_the_builder_buys_the_strike_at_the_money_or_none(tmp_path):
    """At 10:00 the 480 call costs 0.11 + 2.00 x (1 - 29/400) = 1.965, so 1.96 or 1.97. Where 480 was asked for at 13:15 only, or was never downloaded, the 481 call
    is a different contract: the plan refuses it, and so do the Builder and the second simulator."""
    st = around_480(tmp_path / "known")
    assert built(st) == ([480.0], "")
    assert second(st)[0] in ((480.0, 1.96), (480.0, 1.97))
    for name, kw in {"asked for later": {"later": {480}}, "not stored": {"absent": {480}}}.items():
        st = around_480(tmp_path / name, **kw)
        strikes, why = built(st)
        assert strikes == [] and "lies in a gap of the stored strike range, between the stored strikes 479 and 481" in why, (name, strikes, why)
        assert second(st) == (None, "no_contract"), name


def test_a_ladder_of_wider_steps_has_no_hole_at_the_money(tmp_path):
    """Strikes 477, 479, 481 and 483 are two apart: 481 is 0.89 from the price, less than half a step, and is the strike at the money."""
    st = around_480(tmp_path, absent={478, 480, 482})
    assert built(st) == ([481.0], "") and second(st)[0][0] == 481.0


def test_the_second_simulator_knows_a_session_s_strikes_from_the_moment_they_were_asked_for(tmp_path):
    st = around_480(tmp_path, later=set(range(477, 484)))
    assert second(st) == (None, "no_contract")
    session = R.load_session(st, "SPY", MON, "trade")
    late = R.simulate_session(session, R.Spec(legs=[R.Leg("buy", "C")], entry="13:20", time_exit="15:00", observation="trade", signal_interval_min=1))
    assert late["trade"]["legs"][0]["strike"] == 480.0


# ============================================================================ how many contracts a budget buys
@pytest.mark.parametrize("kind, value, price, bought", [
    ("premium_dollars", 1100, 1.10, 10), ("premium_dollars", 1099.99, 1.10, 9), ("premium_dollars", 700, 0.07, 100), ("premium_dollars", 1100, 0.55, 20), ("premium_dollars", 1150, 2.30, 5),
    ("risk_dollars", 1100, 1.10, 10), ("risk_dollars", 1099.99, 1.10, 9), ("premium_percent", 1.1, 1.10, 10), ("risk_percent", 1.1, 1.10, 10)])
def test_a_budget_that_pays_for_a_whole_number_of_contracts_exactly_buys_them_all(tmp_path, kind, value, price, bought):
    """1,100 dollars at 1.10 a share, 110 a contract, are ten contracts, and 1,099.99 are nine. 1.1% of the 100,000 account is 1,100. No costs."""
    st = fx.build(tmp_path, [MON], lambda d, i: 500.11, [(MON, fx.hm(m), k, "C", MON, price) for m in range(571, 961) for k in range(498, 503)])
    rec = fx.run(st, fx.plan(period={"start": MON.isoformat(), "end": MON.isoformat()}, legs=[leg()], entry={"at": ["10:00"]}, exits={"time": "11:00"}, size={"type": kind, "value": value}),
                 real_audit=True)
    assert (rec["status"], [t["units"] for t in rec["_trades"]]) == ("confirmed", [bought]), [c for c in rec["check"]["checks"] if not c["ok"]]


# ============================================================================ prices that can exist only because money earns interest
APRIL = date(2024, 4, 18)  # 45 days after MON


def held_for_weeks(tmp_path: Path, prices: dict[tuple[float, str], float], expires: date = APRIL) -> MarketStore:
    """The share stands at 500.11 for the week. Each option of `prices` {(strike, "C" or "P"): price} trades every minute at that price."""
    return fx.build(tmp_path, FIVE, lambda d, i: 500.11, [(d, fx.hm(m), k, r, expires, px) for d in FIVE if d <= expires for m in range(571, 961) for (k, r), px in prices.items()])


def ask_weeks(st: MarketStore, legs: list[dict], expires: date = APRIL, **kw) -> dict:
    dated = [{**x, "expiration": {"date": expires.isoformat()}} for x in legs]
    d = {"period": {"start": MON.isoformat(), "end": MON.isoformat()}, "legs": dated, "entry": {"at": ["10:00"]}, "exits": {"time": "15:00"}}
    return fx.run(st, fx.plan(**{**d, **kw}), real_audit=True)


COLLAR = [leg({"type": "atm"}, "put", "buy", id="put"), leg({"type": "from_leg", "leg": "put", "points": 2}, "call", "sell", id="call")]
NO_ORDER = "a price no order could have had"


def test_an_ordinary_collar_held_for_weeks_is_an_entry(tmp_path):
    """100 shares at 500.11, the 500 put bought at 6.80 and the 502 call sold at 8.15: 498.76 a share for something worth at least 500 in 45 days. That is
    1.24, or 2% a year, on the money tied up: an ordinary price, as nobody lends for nothing. Sold again at the same prices it makes 0.00."""
    rec = ask_weeks(held_for_weeks(tmp_path, {(500, "P"): 6.80, (502, "C"): 8.15}), COLLAR, shares=100)
    assert rec["status"] == "confirmed", (rec["headline"], [c for c in (rec.get("check") or {"checks": []})["checks"] if not c["ok"]])
    assert [(t["units"], round(t["pnl"], 2)) for t in rec["_trades"]] == [(1, 0.0)]


@pytest.mark.parametrize("put, call, expires, taken", [
    (6.80, 11.70, APRIL, True),     # 495.21 for at least 500: 4.79 in 45 days are 7.8% a year
    (6.80, 12.00, APRIL, False),    # 494.91: 5.09 are 8.3% a year, more than any rate of the stored years
    (0.10, 0.60, MON, False),       # the same day: 499.61 for at least 500 at the close; no interest is earned by then
    (0.60, 0.40, MON, True),        # 500.31 can lose 0.31
    (0.30, 0.46, date(2024, 3, 5), True),   # overnight: 499.95 for at least 500: 0.05, and a day of 8% a year is 0.11
    (0.10, 0.60, date(2024, 3, 5), False)])  # 499.61: 0.39 overnight is no interest
def test_only_interest_makes_a_price_below_the_least_a_position_pays(tmp_path, put, call, expires, taken):
    rec = ask_weeks(held_for_weeks(tmp_path, {(500, "P"): put, (502, "C"): call}, expires), COLLAR, expires, shares=100)
    assert (len(rec["_trades"]) == 1) == taken, rec["headline"]
    assert rec["status"] == ("confirmed" if taken else "empty") and (NO_ORDER in str(rec["entries"]["skipped"]) or "could not lose" in rec["headline"]) == (not taken)


BOX = [leg({"type": "fixed", "strike": 500}, "call", "buy", id="a"), leg({"type": "fixed", "strike": 510}, "call", "sell", id="b"),
       leg({"type": "fixed", "strike": 510}, "put", "buy", id="c"), leg({"type": "fixed", "strike": 500}, "put", "sell", id="d")]


def test_money_lent_or_borrowed_through_a_box_of_options_is_an_ordinary_price(tmp_path):
    """The 500 and 510 calls and puts together pay exactly 10.00 on 18 April. At 5% a year they cost 9.94 today: 10.10 - 5.30 + 12.04 - 6.90."""
    st = held_for_weeks(tmp_path, {(500, "C"): 10.10, (510, "C"): 5.30, (510, "P"): 12.04, (500, "P"): 6.90})
    other_way = [{**x, "side": {"buy": "sell", "sell": "buy"}[x["side"]]} for x in BOX]
    assert [ask_weeks(st, x)["status"] for x in (BOX, other_way)] == ["confirmed", "confirmed"]


def test_shares_bought_before_a_dividend_cost_more_than_they_pay_back_at_expiration(tmp_path):
    """Shares at 500.11, the 500 put bought at 8.00, the 500 call sold at 6.50: 501.61 for exactly 500 on 18 April. The 1.61 is the dividend paid on the way, which the
    options' prices know and the record does not. On the day of the expiration there is no dividend to come: 500.61 for 500 is refused."""
    same = [COLLAR[0], leg({"type": "from_leg", "leg": "put", "points": 0}, "call", "sell", id="call")]
    assert ask_weeks(held_for_weeks(tmp_path / "weeks", {(500, "P"): 8.00, (500, "C"): 6.50}), same, shares=100)["status"] == "confirmed"
    assert "could not earn back what it costs" in ask_weeks(held_for_weeks(tmp_path / "day", {(500, "P"): 1.00, (500, "C"): 0.50}, MON), same, MON, shares=100)["headline"]


def test_no_size_follows_from_a_risk_of_nothing(tmp_path):
    """The collar that pays at least 500 for 498.76 can lose nothing at expiration: "at most $2,000 at risk" is no number of units. It is not opened, and the reason is said."""
    rec = ask_weeks(held_for_weeks(tmp_path, {(500, "P"): 6.80, (502, "C"): 8.15}), COLLAR, shares=100, size={"type": "risk_dollars", "value": 2000})
    assert (rec["status"], rec["_trades"]) == ("empty", []) and "no number of units follows" in str(rec["entries"]["skipped"]), rec["headline"]


def test_no_interest_pays_for_a_credit_as_large_as_the_spread(tmp_path):
    """The 495 put sold at 6.00 and the 490 put bought at 0.90 bring in 5.10 for at most 5.00: free money at any rate, 45 days before it ends or not."""
    legs = [leg({"type": "fixed", "strike": 495}, "put", "sell", id="short"), leg({"type": "fixed", "strike": 490}, "put", "buy", id="long")]
    rec = ask_weeks(held_for_weeks(tmp_path, {(495, "P"): 6.00, (490, "P"): 0.90}), legs)
    assert rec["status"] == "empty" and "could not lose" in rec["headline"], rec["headline"]


def test_the_check_calls_an_impossible_price_by_its_own_reading(tmp_path, monkeypatch):
    """With the engine's own test switched off, the check withholds the collar at 494.91 and leaves the one at 495.21 alone; and it withholds a spread sold for
    exactly its width, 45 days before it ends, but not one sold for a cent less."""
    monkeypatch.setattr("strata.engine.engine.outside_its_value", lambda *a, **k: "")
    for call, status in ((11.70, "confirmed"), (12.00, "withheld")):
        rec = ask_weeks(held_for_weeks(tmp_path / str(call), {(500, "P"): 6.80, (502, "C"): call}), COLLAR, shares=100)
        assert rec["status"] == status, (call, rec["headline"])
    legs = [leg({"type": "fixed", "strike": 495}, "put", "sell", id="short"), leg({"type": "fixed", "strike": 490}, "put", "buy", id="long")]
    for low, status in ((1.00, "withheld"), (1.01, "confirmed")):
        assert ask_weeks(held_for_weeks(tmp_path / f"spread{low}", {(495, "P"): 6.00, (490, "P"): low}), legs)["status"] == status, low


# ============================================================================ shares sold in the last minute beside an option settled at the official close
LAST_CENTS = 499.26  # the official close of Monday: six cents above the last minute's price


def closing_auction(tmp_path: Path, monkeypatch) -> MarketStore:
    """The share stands at 500.11 all Monday and at 499.20 in its last minute; the official close is 499.26. The same-day 500 put costs 1.20 each minute,
    the 503 call 0.30."""
    monkeypatch.setattr(fx, "write_minutes", lambda st, sym, days, spot: last_minute_store(st, days))
    return fx.build(tmp_path, [MON], None, [(MON, fx.hm(m), k, r, MON, px) for m in range(571, 961) for k, r, px in ((500, "P", 1.20), (503, "C", 0.30), (500, "C", 1.30), (503, "P", 3.20))])


def last_minute_store(st: MarketStore, days: list[date]) -> None:
    rows = [(et_epoch(d, fx.hm(570 + i)), *([499.20 if d == MON and i == 389 else 500.11] * 4), 1000.0) for d in days for i in range(cal.session_minutes(d))]
    df = pl.DataFrame(rows, schema=["ts", "open", "high", "low", "close", "volume"], orient="row").with_columns(
        pl.from_epoch("ts", time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC")))
    st.write_minutes("SPY", df)
    st.write_daily("SPY", minutes_to_daily(df).with_columns(pl.when(pl.col("date") == MON).then(LAST_CENTS).otherwise(pl.col("close")).alias("close")))


@pytest.mark.parametrize("collar, most, shown", [(False, 131.0, 137.0), (True, 101.0, 107.0)], ids=["put", "collar"])
def test_shares_held_with_a_put_that_settles_at_the_close_end_at_the_official_close_with_it(tmp_path, monkeypatch, collar, most, shown):
    """Shares 500.11 to the official 499.26, -85; the put 1.20 to 500 - 499.26 = 0.74, -46; the 503 call sold at 0.30 ends worthless, +30: -131.00 (or -101.00), the
    most it can lose. Until the third round "close" sold the shares at the last minute's 499.20 beside options settled at 499.26, six dollars more."""
    legs = [leg({"type": "atm"}, "put", "buy", id="put")] + ([leg({"type": "from_leg", "leg": "put", "points": 3}, "call", "sell", id="call")] if collar else [])
    st = closing_auction(tmp_path, monkeypatch)
    p = fx.plan(period={"start": MON.isoformat(), "end": MON.isoformat()}, legs=legs, shares=100, entry={"at": ["10:00"]}, exits={"time": "close"})
    rec = fx.run(st, p, real_audit=True)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    f = rec["figures"]
    assert (round(f["net_pnl"], 2), f["largest_max_loss"], f["trades_beyond_max_loss"]) == (-most, most, 0)
    assert "last minute's price" not in " ".join(rec["notes"])
    # a record that sold them apart is no longer confirmed: at the last minute's price, or by a rule at all
    t = rec["_trades"][0]
    apart = {**t, "pnl": -shown, "gross_pnl": -shown, "exit_reason": "time_exit", "exit_cash": t["exit_cash"] - 6.0, "legs": [l if l["kind"] == "option" else {**l, "exit_reason": "time_exit", "exit_price": 499.20, "exit_mid": 499.20, "pnl": l["pnl"] - 6.0} for l in t["legs"]]}
    checks = {c["name"]: c for c in A.audit(p, [apart], B.moments(p, st)["moments"], st)["checks"]}
    assert not checks["prices"]["ok"] and "shares closed at 499.2000 when the options were settled; the official close" in checks["prices"]["examples"][0]
    assert not checks["maximum_loss"]["ok"]
    # what is stored of the time before still says how it came to lose more
    finding = I.beyond_max_loss_finding([{**apart, "max_loss": most}])
    assert "its options were settled at the official close and its shares sold at the last minute's price" in finding["text"] and "$6.00" in finding["text"]


def test_a_position_settled_as_a_whole_still_cannot_lose_more_than_its_maximum(tmp_path, monkeypatch):
    """The same shares and put held to expiration end at the official close together: 500.11 to 499.26 and 1.20 to 0.74 are -131.00, the maximum. A record that
    shows six dollars more is wrong."""
    st, p = closing_auction(tmp_path, monkeypatch), fx.plan(period={"start": MON.isoformat(), "end": MON.isoformat()}, legs=[leg({"type": "atm"}, "put", "buy", id="put")], shares=100,
                                                            entry={"at": ["10:00"]}, exits={"hold_to_expiration": True})
    rec = fx.run(st, p, real_audit=True)
    assert (rec["status"], round(rec["figures"]["net_pnl"], 2)) == ("confirmed", -131.0)
    worse = [{**t, "pnl": t["pnl"] - 6.0} for t in rec["_trades"]]
    c = next(c for c in A.audit(p, worse, B.moments(p, st)["moments"], st)["checks"] if c["name"] == "maximum_loss")
    assert not c["ok"] and "held to expiration and lost 137.00, more than its maximum loss of 131.00" in c["examples"][0]


# ============================================================================ an entry at 13:00 on a day that closes at 13:00
HALF_DAY = date(2024, 11, 29)  # the Friday after Thanksgiving
AROUND = [date(2024, 11, 26), date(2024, 11, 27), HALF_DAY, date(2024, 12, 2), date(2024, 12, 3)]


def around_a_half_day(tmp_path: Path) -> MarketStore:
    """The share stands at 500.11. A call costs its intrinsic value plus 2.00 when it expires the next session and plus 1.00 on its last day."""
    after = {a: b for a, b in zip(AROUND, AROUND[1:] + [date(2024, 12, 4)])}
    return fx.build(tmp_path, AROUND, lambda d, i: 500.11, [(d, fx.hm(m), k, "C", e, round(max(500.11 - k, 0) + (1.0 if e == d else 2.0), 2)) for d in AROUND
                                                            for m in range(571, 571 + cal.session_minutes(d)) for k in range(497, 504) for e in (d, after[d])])


@pytest.mark.parametrize("policy", [None, "keep_times", "exit_at_close", "skip_day"])
@pytest.mark.parametrize("at", ["13:00", "12:59", {"clock": "10:00", "zone": "America/Los_Angeles"}], ids=["13:00", "12:59", "10:00 Pacific"])
def test_an_entry_at_one_o_clock_is_a_result_also_when_the_period_holds_a_half_day(tmp_path, each_path, at, policy):
    """The next session's 500 call is bought at 2.11 and sold at 10:00 on its last day at 1.11: -100 each. Friday's session ends at 13:00: that minute is its last, and
    the day is left out only when the plan says so. The last entry, on 3 December, has no later session in the period's prices."""
    rec = fx.run(around_a_half_day(tmp_path), fx.plan(period={"start": AROUND[0].isoformat(), "end": AROUND[-1].isoformat()}, legs=[leg(days={"sessions": 1})], entry={"at": [at], "max_open": 2},
                                                      exits={"time": "10:00", "sessions_later": 1}, early_close=policy), real_audit=True)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    entered = [d for d in AROUND[:4] if not (policy == "skip_day" and d == HALF_DAY)]
    if policy == "skip_day":
        entered.remove(AROUND[1])  # it would be sold on the half day
    assert [(t["entry_date"], round(t["pnl"], 2)) for t in rec["_trades"]] == [(d.isoformat(), -100.0) for d in entered]


# ============================================================================ what a position with shares costs, on end-of-day quotes
def at_the_close(tmp_path: Path, days: list[date], spot, quotes: list[tuple]) -> MarketStore:
    """End-of-day bid and ask only. `quotes`: (session, expiration, strike, "C" or "P", bid, ask); spot(d): the share's price all day."""
    st = MarketStore(tmp_path / "market")
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", multiplier=100.0))
    fx.write_minutes(st, "SPY", [cal.prev_trading_day(days[0])] + days, lambda d, i: spot(d))
    for d in days:
        end = int(cal.session_bounds(d)[1].timestamp())  # 13:00 on 3 July 2024
        rows = [{"ts": end, "expiration": e, "strike": float(k), "right": r, "bid": bid, "ask": ask, "bid_size": 100, "ask_size": 100, "volume": 10, "open_interest": 10, "iv": 0.2, "delta": 0.5 if r == "C" else -0.5,
                 "gamma": 0.0, "theta": 0.0, "vega": 0.0, "underlying_price": spot(d), "quote_ts": end} for x, e, k, r, bid, ask in quotes if x == d]
        df = pl.DataFrame(rows).with_columns([pl.from_epoch(c, time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC")) for c in ("ts", "quote_ts")])
        st.write_option_day("SPY", d, df, provider="testeod", res="EOD")
    return st


def test_the_costs_of_a_covered_call_are_one_number_everywhere(tmp_path):
    """100 shares bought at 500 and sold at 502 two sessions later: +200. The 505 call sold at the bid of 4.50 less 2%, 4.41, and bought back at the ask of 5.50 plus 2%,
    5.61: slippage 0.09 + 0.11 a share, 20.00; commissions 2.00. Before costs 200 - 100 = +100, after them +78."""
    days, expires = cal.trading_days(date(2024, 3, 4), date(2024, 3, 6)), date(2024, 4, 5)
    level = dict(zip(days, (500.0, 501.0, 502.0)))
    st = at_the_close(tmp_path, days, lambda d: level.get(d, 500.0), [(d, expires, k, r, 4.50, 5.50) for d in days for k in range(500, 511) for r in "CP"])
    rec = fx.run(st, fx.plan(period={"start": days[0].isoformat(), "end": days[-1].isoformat()}, prices="end_of_day", shares=100, entry={"at": ["close"], "max_open": 1},
                             legs=[leg({"type": "fixed", "strike": 505}, "call", "sell", {"date": expires.isoformat()})], exits={"time": "close", "sessions_later": 2},
                             costs={"commission_per_contract": 1.0, "slippage_percent": 2}), real_audit=True)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    f, line, row = rec["figures"], I.costs(rec["_trades"]), CP.trade_row(rec["_trades"][0])
    assert [round(x, 2) for x in (f["net_pnl"], f["slippage"], f["commissions"], f["total_costs"])] == [78.0, 20.0, 2.0, 22.0]
    assert [round(line[k], 2) for k in ("before_costs", "slippage", "commissions", "net")] == [100.0, 20.0, 2.0, 78.0]
    assert [round(row[k], 2) for k in ("before_costs", "slippage", "commissions", "pnl")] == [100.0, 20.0, 2.0, 78.0]


# ============================================================================ the last entries before the stored prices end
TO_JULY = cal.trading_days(date(2024, 6, 24), date(2024, 7, 12))  # fourteen sessions; 4 July is a holiday
FRIDAYS = [date(2024, 6, 28), date(2024, 7, 5), date(2024, 7, 12), date(2024, 7, 19), date(2024, 7, 26)]


@pytest.mark.parametrize("exits", [{"hold_to_expiration": True}, {"time": "close", "sessions_later": 12}, {"time": "close", "on_expiration_day": True}], ids=["held", "twelve sessions", "on its last day"])
def test_a_position_that_ends_inside_the_stored_prices_is_a_trade(tmp_path, exits):
    """Only Fridays are listed. The one nearest 14 days out is 5 July from 24 June (three days off, 12 July is four), and 12 July from 25, 26, 27, 28 June and 1 July; from
    2 July on it is 19 July. The prices end on 12 July, so six positions end inside them and eight do not. Each call costs 5.00 and is worth 500.11 - 500 = 0.11
    at its end, also where the plan would sell it later than that: -489."""
    quotes = [(d, e, k, r, 4.90, 5.00) for d in TO_JULY for e in FRIDAYS if e >= d for k in (490, 495, 500, 505, 510) for r in "CP"]
    rec = fx.run(at_the_close(tmp_path, TO_JULY, lambda d: 500.11, quotes), fx.plan(period={"start": TO_JULY[0].isoformat(), "end": TO_JULY[-1].isoformat()}, prices="end_of_day", exits=exits,
                 legs=[leg(days={"days": 14, "pick": "nearest"})], entry={"at": ["close"], "max_open": 20}), real_audit=True)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    assert [(t["entry_date"], t["legs"][0]["expiration"], round(t["pnl"], 2)) for t in rec["_trades"]] == [
        (d, e, -489.0) for d, e in [("2024-06-24", "2024-07-05")] + [(d, "2024-07-12") for d in ("2024-06-25", "2024-06-26", "2024-06-27", "2024-06-28", "2024-07-01")]]
    assert [(x["count"], x["reason"]) for x in rec["entries"]["skipped"]] == [(8, "the position would still be open when the stored option prices end (2024-07-12)")]


def test_an_intraday_position_that_ends_on_the_last_stored_day_is_a_trade(tmp_path):
    """Every weekday is listed. The expiration nearest 3 days out: Thursday from Monday, Friday from Tuesday and, one day off, from Wednesday; Monday the 11th from Thursday
    and Friday. The prices end on Friday the 8th, when the 500 call is worth 0.11: 1.11 less than the 1.22 paid."""
    after = FIVE + [date(2024, 3, 11), date(2024, 3, 12)]
    st = fx.build(tmp_path, FIVE, lambda d, i: 500.11, [(d, fx.hm(m), k, "C", e, 1.22) for d in FIVE for m in range(571, 961) for k in (499, 500, 501) for e in after if e >= d and (e - d).days <= 5])
    rec = fx.run(st, fx.plan(period={"start": FIVE[0].isoformat(), "end": FIVE[-1].isoformat()}, legs=[leg(days={"days": 3, "pick": "nearest"})], entry={"at": ["10:00"], "max_open": 5},
                             exits={"hold_to_expiration": True}), real_audit=True)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    assert [(t["entry_date"][8:], t["legs"][0]["expiration"][8:], round(t["pnl"], 2)) for t in rec["_trades"]] == [("04", "07", -111.0), ("05", "08", -111.0), ("06", "08", -111.0)]
    assert [(x["count"], x["reason"]) for x in rec["entries"]["skipped"]] == [(2, "the position would still be open when the stored option prices end (2024-03-08)")]


def ask_at_the_close(tmp_path: Path, listed: list[date], days: int, exits: dict) -> dict:
    quotes = [(d, e, k, r, 4.90, 5.00) for d in TO_JULY for e in listed if e >= d for k in (490, 495, 500, 505, 510) for r in "CP"]
    return fx.run(at_the_close(tmp_path, TO_JULY, lambda d: 500.11, quotes), fx.plan(period={"start": TO_JULY[0].isoformat(), "end": TO_JULY[-1].isoformat()}, prices="end_of_day", exits=exits,
                  legs=[leg(days={"days": days, "pick": "nearest"})], entry={"at": ["close"], "max_open": 20}), real_audit=True)


@pytest.mark.parametrize("exits", [{"time": "close", "sessions_later": 1}, {"time": "close", "on_expiration_day": True}], ids=["next session", "on its last day"])
def test_at_the_close_an_option_that_ends_that_day_is_not_the_nearest_one(tmp_path, exits):
    """"The expiration nearest 3 days out", with Fridays only: this Friday's from Monday to Thursday, and next Friday's at Friday's close, when this one has ended. Bought at
    5.00: sold at 4.90 the next session, -10, and -489 where that is its last day or it is held until then."""
    rec = ask_at_the_close(tmp_path, FRIDAYS, 3, exits)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    taken = ["2024-06-28"] * 4 + ["2024-07-05"] * 4 + ["2024-07-12"] * 5
    ends_next = {"2024-06-27", "2024-07-03", "2024-07-11"}
    assert [(t["entry_date"], t["legs"][0]["expiration"], round(t["pnl"], 2)) for t in rec["_trades"]] == [
        (d.isoformat(), e, -489.0 if "sessions_later" not in exits or d.isoformat() in ends_next else -10.0) for d, e in zip(TO_JULY[:13], taken)]
    assert [(x["count"], x["reason"]) for x in rec["entries"]["skipped"]] == [(1, "the position would still be open when the stored option prices end (2024-07-12)")]


def test_no_position_is_opened_that_the_stored_prices_cannot_close(tmp_path):
    """Only 19 July and 16 August are listed: "nearest 14 days out" is 19 July on every session, a week after the prices end."""
    rec = ask_at_the_close(tmp_path, [date(2024, 7, 19), date(2024, 8, 16)], 14, {"hold_to_expiration": True})
    assert (rec["_trades"], rec.get("_unresolved") or []) == ([], [])
    assert [(x["count"], x["reason"]) for x in rec["entries"]["skipped"]] == [(14, "the position would still be open when the stored option prices end (2024-07-12)")]


# ============================================================================ how much of the account a position tied up
def test_the_largest_share_of_the_account_counts_what_the_day_lost_before(tmp_path):
    """1,000 dollars. At 10:00 four calls at 1.00, sold at 10:40 for 0.10: -360. At 11:00 two at 2.00: 400 of the 640 that are left, 62.5%."""
    def price(m):
        return 1.00 if m < 630 else 0.10 if m < 660 else 2.00
    st = fx.build(tmp_path, [MON], lambda d, i: 500.11, [(MON, fx.hm(m), k, "C", MON, price(m)) for m in range(571, 961) for k in range(498, 503)])
    rec = fx.run(st, fx.plan(period={"start": MON.isoformat(), "end": MON.isoformat()}, legs=[leg()], entry={"at": ["10:00", "11:00"], "max_open": 1}, exits={"after_minutes": 40},
                             size={"type": "premium_dollars", "value": 400}, account={"capital": 1000, "reinvest": True}), real_audit=True)
    assert (rec["status"], [(t["units"], round(t["pnl"], 2)) for t in rec["_trades"]]) == ("confirmed", [(4, -360.0), (2, 0.0)])
    assert [n for n in rec["notes"] if "tied up" in n] == ["The largest position tied up 62.5% of the account at its entry (2024-03-04, 2 units, buying power $400.00)."]


# ============================================================================ the contract nearest a price or a delta, when a strike beside it is silent
PUTS = {500: .01, 502.5: .01, 505: .03, 507.5: .05, 510: .11, 512.5: .23, 515: 1.36, 517.5: 3.72, 520: 6.14}


def one_hour_left(tmp_path: Path, silent: float | None = None, stored: bool = True) -> MarketStore:
    """An ETF at 513.92, an hour before its puts expire. Each put of PUTS trades every minute; `silent` not between 14:50 and 15:05, or, not `stored`, never.
    What the prices say of the volatility differs from strike to strike: 52% from the 510 put, 31% from the 515 put, 33% from the 512.5 put between them. At
    52% the 512.5 put would cost 0.57 and have a delta of 0.31, at 31% 0.20 and 0.21; it costs 0.23 and has 0.22 (Black and Scholes, worked out apart)."""
    prints = [(MON, fx.hm(m), k, "P", MON, px) for m in range(600, 961) for k, px in PUTS.items() if k != silent or (stored and not 890 <= m <= 905)]
    return fx.build(tmp_path, [MON], lambda d, i: 513.92, prints, symbol="XYZ")


def nearest(st: MarketStore, strike: dict) -> tuple:
    rec = fx.run(st, fx.plan(symbol="XYZ", period={"start": MON.isoformat(), "end": MON.isoformat()}, legs=[leg(strike, "put")], entry={"at": ["15:00"]}, exits={"time": "15:30"}), real_audit=True)
    assert rec["status"] in ("confirmed", "empty"), [c for c in rec["check"]["checks"] if not c["ok"]]
    return [t["legs"][0]["strike"] for t in rec["_trades"]], [x["reason"] for x in rec["entries"]["skipped"]]


NEAREST = {"a price of 0.20": {"type": "premium", "dollars": 0.20}, "a delta of 0.16": {"type": "delta", "delta": 0.16}}


@pytest.mark.parametrize("name", NEAREST)
def test_a_neighbour_is_not_taken_while_a_silent_strike_can_be_nearer(tmp_path, name):
    """0.20 is nearest 0.23, the 512.5 put, and a delta of 0.16 is nearest its 0.22 (the 510 put has 0.08). While that one is silent the 510 put was bought instead, for 0.11."""
    assert nearest(one_hour_left(tmp_path / "all"), NEAREST[name]) == ([512.5], [])
    assert nearest(one_hour_left(tmp_path / "silent", 512.5), NEAREST[name]) == ([], ["the chosen contract had not traded in the five minutes before the entry"])
    assert nearest(one_hour_left(tmp_path / "absent", 512.5, stored=False), NEAREST[name]) == ([], [B.STRIKE_IN_GAP])


def test_a_silent_strike_that_cannot_be_nearer_changes_nothing(tmp_path):
    """0.12 is a cent from the 510 put's 0.11, and the silent 512.5 put is worth at least 0.20; 0.05 is the 507.5 put exactly."""
    st = one_hour_left(tmp_path, 512.5)
    assert nearest(st, {"type": "premium", "dollars": 0.12}) == ([510.0], []) and nearest(st, {"type": "premium", "dollars": 0.05}) == ([507.5], [])


@pytest.mark.parametrize("name", NEAREST)
def test_the_check_finds_by_itself_that_a_silent_strike_can_be_nearer(tmp_path, monkeypatch, name):
    from strata.engine import selection as SEL
    monkeypatch.setattr(SEL, "_nearer_without_a_price", lambda *a: "")
    rec = fx.run(one_hour_left(tmp_path, 512.5), fx.plan(symbol="XYZ", period={"start": MON.isoformat(), "end": MON.isoformat()}, legs=[leg(NEAREST[name], "put")], entry={"at": ["15:00"]},
                                                         exits={"time": "15:30"}), real_audit=True)
    assert [t["legs"][0]["strike"] for t in rec["_trades"]] == [510.0]
    assert [c["name"] for c in rec["check"]["checks"] if not c["ok"]] == ["strikes"]


# ============================================================================ a count of strikes that goes past the last one quoted
@pytest.mark.parametrize("legs, bought", [
    ([leg({"type": "atm", "strikes": 2})], [510.0]), ([leg({"type": "atm", "strikes": 3})], None), ([leg({"type": "atm", "strikes": -3}, "put")], None),
    ([leg(id="a"), leg({"type": "from_leg", "leg": "a", "strikes": 2}, side="sell", id="b")], [500.0, 510.0]),
    ([leg(id="a"), leg({"type": "from_leg", "leg": "a", "strikes": 3}, side="sell", id="b")], None)], ids=["2 up", "3 up", "3 down", "2 from a leg", "3 from a leg"])
def test_a_count_of_strikes_past_the_last_one_quoted_is_no_trade(tmp_path, legs, bought):
    """End-of-day quotes of the 490, 495, 500, 505 and 510 strikes, the share at 500.11: two strikes up is 510, and there is no third. The 510 was taken for it, and the
    check withheld the result."""
    days = TO_JULY[:3]
    quotes = [(d, FRIDAYS[1], k, r, round(9.0 - abs(k - 500) / 5, 2), round(9.1 - abs(k - 500) / 5, 2)) for d in days for k in (490, 495, 500, 505, 510) for r in "CP"]
    dated = [{**x, "expiration": {"date": FRIDAYS[1].isoformat()}} for x in legs]
    rec = fx.run(at_the_close(tmp_path, days, lambda d: 500.11, quotes), fx.plan(period={"start": days[0].isoformat(), "end": days[0].isoformat()}, prices="end_of_day", legs=dated,
                 entry={"at": ["close"], "max_open": 1}, exits={"time": "close", "sessions_later": 1}), real_audit=True)
    assert rec["status"] == ("empty" if bought is None else "confirmed"), [c for c in (rec.get("check") or {"checks": []})["checks"] if not c["ok"]]
    assert [[l["strike"] for l in t["legs"]] for t in rec["_trades"]] == ([] if bought is None else [bought])
    assert [x["reason"] for x in rec["entries"]["skipped"]] == (["the strike the plan asks for is further out than any strike in this session's prices"] if bought is None else [])


@pytest.mark.parametrize("strike, bought", [({"type": "fixed", "strike": 512}, 510.0), ({"type": "fixed", "strike": 525}, None), ({"type": "percent_otm", "percent": 2.4}, 510.0),
                                            ({"type": "percent_otm", "percent": 5}, None)], ids=["512", "525", "2.4 percent", "5 percent"])
def test_a_strike_far_past_the_last_one_quoted_is_no_trade(tmp_path, strike, bought):
    """The same five strikes, five dollars apart. 510 is the strike nearest 512, and nearest 512.11 (2.4% above 500.11); 525 and 525.12 (5%) are three steps past it."""
    days = TO_JULY[:3]
    quotes = [(d, FRIDAYS[1], k, "C", round(9.0 - abs(k - 500) / 5, 2), round(9.1 - abs(k - 500) / 5, 2)) for d in days for k in (490, 495, 500, 505, 510)]
    question = fx.plan(period={"start": days[0].isoformat(), "end": days[0].isoformat()}, prices="end_of_day", legs=[{**leg(strike), "expiration": {"date": FRIDAYS[1].isoformat()}}],
                       entry={"at": ["close"], "max_open": 1}, exits={"time": "close", "sessions_later": 1})
    rec = fx.run(at_the_close(tmp_path, days, lambda d: 500.11, quotes), question, real_audit=True)
    assert [t["legs"][0]["strike"] for t in rec["_trades"]] == ([] if bought is None else [bought])
    assert [x["reason"] for x in rec["entries"]["skipped"]] == (["the strike the plan asks for is further out than any strike in this session's prices"] if bought is None else [])


@pytest.mark.parametrize("side, traded", [("sell", None), ("buy", 505.0)])
@pytest.mark.parametrize("strike", [{"type": "fixed", "strike": 505}, {"type": "percent_otm", "percent": 1}, {"type": "atm", "strikes": 1}, {"type": "atm", "points": 5}, {"type": "premium", "dollars": 0.03}],
                         ids=lambda x: " ".join(map(str, x.values())))
def test_a_contract_nobody_bid_for_is_not_sold_and_nor_is_its_neighbour(tmp_path, strike, side, traded):
    """The same five strikes; for the 505 call 0.05 is asked and nothing is bid, which makes its price 0.025, and the others cost 7 to 9 dollars. It can be bought. It cannot be
    sold, and the 500 or the 510 is another contract."""
    days = TO_JULY[:3]
    quotes = [(d, FRIDAYS[1], k, "C", *((0.0, 0.05) if k == 505 else (round(9.0 - abs(k - 500) / 5, 2), round(9.1 - abs(k - 500) / 5, 2)))) for d in days for k in (490, 495, 500, 505, 510)]
    question = fx.plan(period={"start": days[0].isoformat(), "end": days[0].isoformat()}, prices="end_of_day", legs=[{**leg(strike, side=side), "expiration": {"date": FRIDAYS[1].isoformat()}}],
                       entry={"at": ["close"], "max_open": 1}, exits={"time": "close", "sessions_later": 1})
    rec = fx.run(at_the_close(tmp_path, days, lambda d: 500.11, quotes), question, real_audit=True)
    assert [t["legs"][0]["strike"] for t in rec["_trades"]] == ([] if traded is None else [traded])
    assert [x["reason"] for x in rec["entries"]["skipped"]] == (["no usable recorded price for the contract (no bid, or a crossed quote)"] if traded is None else [])


# ============================================================================ modeled prices: the strikes the program makes prices for end a few percent from the share's price
def ask_modeled(st: MarketStore, strike="atm", first: date = MON, last: date = THU, weekdays: list[str] | None = None) -> dict:
    return fx.run(st, fx.plan(symbol="TQQQ", prices="modeled", period={"start": first.isoformat(), "end": last.isoformat()}, legs=[leg(strike)], exits={"time": "15:00"},
                              entry={"at": ["10:00"], **({"where": [{"type": "weekday", "days": weekdays}]} if weekdays else {})}), real_audit=True)


def failed_checks(rec: dict) -> dict:
    return {c["name"]: " ".join(c.get("examples") or []) for c in rec["check"]["checks"] if not c["ok"]}


@pytest.mark.parametrize("shape", list(SPLIT_SHAPES))
def test_modeled_prices_around_a_split_are_made_for_the_shares_of_each_day(after_a_split, shape):
    """The share opens at 100, 101, 51 and 51.50 and has risen by 0.04 (twice that before the split) at 10:00: the strikes at the money are 100, 101, 51 and 52."""
    first, last, weekdays, which = SPLIT_SHAPES[shape]
    for _ in range(2):
        rec = ask_modeled(after_a_split, first=first, last=last, weekdays=weekdays)
        assert (rec["status"], [t["legs"][0]["strike"] for t in rec["_trades"]]) == ("confirmed", [(100.0, 101.0, 51.0, 52.0)[k] for k in which]), failed_checks(rec)


@pytest.mark.parametrize("strike, bought", [
    ({"type": "atm", "strikes": 2}, [102.0, 103.0, 53.0, 54.0]), ({"type": "atm", "strikes": 40}, []), ({"type": "atm", "points": 2}, [102.0, 103.0, 53.0, 54.0]), ({"type": "percent_otm", "percent": 2}, [102.0, 103.0, 52.0, 53.0]),
    ({"type": "percent_otm", "percent": 10}, []), ({"type": "fixed", "strike": 102}, [102.0, 102.0]), ({"type": "fixed", "strike": 160}, []),
    ({"type": "premium", "dollars": 2}, [98.0, 99.0, 49.0, 50.0]), ({"type": "premium", "dollars": 30}, [])], ids=lambda x: " ".join(map(str, x.values())) if isinstance(x, dict) else "")
def test_a_strike_no_modeled_price_was_made_for_is_no_trade(after_a_split, strike, bought):
    """The share stands at 100.07, 101.07, 51.04 and 51.54. 10% above 100.07 is 110.08: the 104 call was bought for it, the last one of the ladder, and called confirmed. A call that
    ends the same day is worth its intrinsic value when it is far in the money: 2.07 at two dollars, 2.04 on Wednesday, and on Thursday 1.54 for the 50 and 2.54 for the 49."""
    rec = ask_modeled(after_a_split, strike)
    got = [t["legs"][0]["strike"] for t in rec["_trades"]]
    assert got[:len(bought)] == bought and len(got) == len(bought), (got, rec["entries"]["skipped"])
    assert rec["status"] == ("confirmed" if bought else "empty"), failed_checks(rec)
    assert sum(x["count"] for x in rec["entries"]["skipped"]) == 4 - len(bought)
    assert {x["reason"] for x in rec["entries"]["skipped"]} <= {"the strike the plan asks for is further out than any strike in this session's prices"}


def test_the_check_finds_a_modeled_strike_that_is_not_where_the_plan_puts_it(after_a_split, monkeypatch):
    """The check has no list of modeled strikes; it holds each strike against the share's stored price. The engine is made to answer wrongly here: once it forgets the split, once it takes
    the last strike of the ladder."""
    with monkeypatch.context() as m:
        m.setattr(E.Backtester, "apply_splits", lambda self, d: None)
        assert "strike 102 " in failed_checks(ask_modeled(after_a_split))["strikes"]
    choose = E.select_contracts

    def the_last_one(ch, si, legs, *a, **kw):
        nearer = [x.model_copy(update={"strike": x.strike.model_copy(update={"method": "atm_offset", "value": 3.0, "unit": "strikes"})}) for x in legs]
        return choose(ch, si, nearer, *a, **kw)
    monkeypatch.setattr(E, "select_contracts", the_last_one)
    for strike in ({"type": "percent_otm", "percent": 10}, {"type": "fixed", "strike": 160}, {"type": "premium", "dollars": 30}, {"type": "atm", "strikes": 40}, {"type": "atm", "points": 40}):
        assert "strikes" in failed_checks(ask_modeled(after_a_split, strike, last=TUE)), strike


# ============================================================================ a trade that comes out exactly even
def test_a_trade_that_comes_out_even_is_neither_a_winner_nor_a_loser(tmp_path):
    """The 498 put sold and the 495 put bought: on Monday at 4.72 and 3.00, both five cents dearer an hour later; on Tuesday at 4.70 and 3.00, both three cents dearer. Nothing
    is won and nothing lost. The computer's sums are 0.00000000000006 and -0.00000000000006: one was counted as a winner (50% profitable) and one as a loser."""
    at = {MON: ((4.72, 3.00), (4.77, 3.05)), TUE: ((4.70, 3.00), (4.73, 3.03))}
    prints = [(d, fx.hm(m), k, "P", d, px) for d, (first, then) in at.items() for m in range(571, 961) for k, px in zip((498, 495), first if m < 660 else then)]
    rec = fx.run(fx.build(tmp_path, [MON, TUE], lambda d, i: 497.40, prints), fx.plan(period={"start": MON.isoformat(), "end": TUE.isoformat()}, entry={"at": ["10:00"]}, exits={"time": "11:00"},
                 legs=[leg({"type": "fixed", "strike": 498}, "put", "sell", id="short"), leg({"type": "fixed", "strike": 495}, "put", "buy", id="long")]), real_audit=True)
    assert rec["status"] == "confirmed" and [t["pnl"] for t in rec["_trades"]] == [0.0, 0.0]
    assert [rec["figures"][k] for k in ("trades", "winners", "losers", "win_rate_percent", "net_pnl")] == [2, 0, 0, 0.0, 0.0]
