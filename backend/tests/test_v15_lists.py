"""V15, engine 7.4.0: the provider's list of contracts that a download keeps (store.LISTED_SCHEMA), and for which session it speaks. The second review
of the repaired engine found five faults, each reproduced here through the application's own code, with a control beside it that must stay as it
was. SYNTHETIC exchanges and stores; the expected strikes follow from what each exchange lists, never from the code under test."""
from __future__ import annotations

import math
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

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


# ------------------------------------------------------------------------------------------------ 3. a list made after another day
END = date(2024, 12, 27)  # an expiration a month after D


def test_a_list_made_later_shows_only_that_nothing_lies_between(tmp_path, monkeypatch):
    """Five-dollar steps on the 25th, dollars from the 26th on. A question of the 26th brought the list with 551 next above 550, and the 25th, with the
    share at 551.90 and stored before lists were kept, was refused for it. Had it been downloaded after the expiration, when nothing is listed any more,
    551 would have been on the list then too: it is missing."""
    seen = {}
    for name, downloaded in (("the same evening", evening(PREV)), ("after the expiration", evening(END, 30))):
        w = World(tmp_path / name, monkeypatch, lambda d, i: 551.90 if d == PREV else 550.60, grid=lambda e: rng(500, 600, 5), sessions=(PREV, D), ends=(END,))
        w.question([("C", 0, (END - PREV).days)], [(PREV, "10:00")])
        w.as_before_v15()
        index = w.store.dataset_dir(w.store.option_dataset("SPY", "trade")) / "index.parquet"
        pl.read_parquet(index).with_columns(pl.lit(downloaded).cast(pl.Datetime("us", "UTC")).alias("fetched_at")).write_parquet(index)
        assert answer(of(w.store, PREV, days=(END - PREV).days)) == ("confirmed", [550])
        w.kind.grid = w.grid = staticmethod(lambda e: sorted({*rng(500, 600, 5), *rng(540, 560)}))
        w.question([("C", 0, (END - D).days)], [(D, "10:00")])
        assert answer(of(w.store, D, days=(END - D).days)) == ("confirmed", [551]), "the day the list was made for"
        seen[name] = answer(of(w.store, PREV, days=(END - PREV).days))
    assert seen == {"the same evening": ("confirmed", [550]), "after the expiration": ("empty", [GAP])}


def test_what_a_list_says_of_a_session_by_when_it_was_made():
    """550 and 560 stored for three sessions. A list has 555 next above 550 and nothing next below 560 but 550's neighbour 555 (`above`, `below`)."""
    days, exp = [date(2024, 11, 25), date(2024, 11, 26), date(2024, 11, 27)], date(2024, 11, 27)
    occ = lambda k: SRC.occ_symbol("SPY", exp, "C", k)  # noqa: E731
    defs = pl.DataFrame({"occ": [occ(550), occ(560)], "source": [LIST] * 2})

    def said(fetched, *lists) -> list[tuple]:
        ix = pl.DataFrame([{"date": d, "occ": occ(k), "expiration": exp, "strike": float(k), "right": "C", "fetched_at": fetched or evening(d)} for d in days for k in (550, 560)],
                          schema_overrides={"fetched_at": pl.Datetime("us", "UTC")})
        told = pl.DataFrame([(occ(550), None, float(up), at) for up, at in lists], schema=LISTED_SCHEMA, orient="row")
        return evidence(ix, defs, told).filter(pl.col("strike") == 550).sort("date")["above"].to_list()
    own = [(555, evening(d, 1)) for d in days]
    assert said(None, *own) == [555, 555, 555], "its own list, made just before the prices were fetched: 555 is missing"
    assert said(None, (555, evening(days[2], 1))) == [0, 0, 555], "made on the last day: 555 may have been listed since the first two were downloaded"
    assert said(None, (560, evening(days[2], 1))) == [560, 560, 560], "but nothing lay between two strikes that are stored"
    assert said(evening(exp, 30), (555, evening(exp, 90))) == [555] * 3, "downloaded after the expiration, when nothing was listed any more"
    assert said(None, own[0], (552, evening(days[1], 1)), (552, evening(days[2], 1))) == [555, 552, 552], "each session by the first list after it"


def test_asking_again_on_a_later_day_leaves_what_was_known_of_the_day_before(tmp_path, monkeypatch):
    """The list of the 26th says of 547 what the list of the 25th had said. It is kept beside that one and not in its place: the 25th would have lost the
    list it was downloaded with."""
    w = World(tmp_path, monkeypatch, lambda d, i: 545.0, sessions=(PREV, D), ends=(END,))
    w.question([("C", 0, (END - PREV).days)], [(PREV, "10:00")])
    ds, index = w.store.option_dataset("SPY", "trade"), w.store.dataset_dir(w.store.option_dataset("SPY", "trade")) / "index.parquet"
    pl.read_parquet(index).with_columns(pl.lit(evening(PREV)).cast(pl.Datetime("us", "UTC")).alias("fetched_at")).write_parquet(index)
    words = [SRC.Contract(o, "SPY", END, k, "C", source=LIST, below=low, above=high) for o, low, high in w.store.read_listed(ds).select("occ", "below", "above").iter_rows()
             for k in (SRC.parse_occ(o)[3],)]
    pl.DataFrame(schema=LISTED_SCHEMA).write_parquet(index.with_name("listed.parquet"))
    known = lambda: evidence(w.store.option_bar_index("SPY"), w.store.read_contracts(ds), w.store.read_listed(ds)).select("strike", "above", "below").rows()  # noqa: E731
    assert w.store.note_listed(ds, [replace(c, listed_at=evening(PREV, 1)) for c in words])
    first = known()
    assert max(first)[1] == max(first)[0] + 1, "the strike beyond the last stored one is known to be listed"
    assert w.store.note_listed(ds, [replace(c, listed_at=evening(D, 1)) for c in words]) and w.store.read_listed(ds).height == 2 * len(words)
    assert known() == first


# ------------------------------------------------------------------------------------------------ 4. an answer is told of a new list
def saved(w: World, r: dict) -> dict:
    r = {**r, "symbol": "SPY", "engine_version": ENGINE_VERSION, "created": datetime.now(timezone.utc).isoformat()}
    return {**r, "period_data": AF.period_data(r, MarketStore(w.store.root))}


def test_a_saved_answer_is_told_when_only_the_list_changed(tmp_path, monkeypatch):
    """Nothing is listed between 544 and 559, which a library filled before V15 cannot show. Asked for the band again, the application stores no price and
    keeps the list, and the day that was left out is traded. The saved answer said nothing of it."""
    w = World(tmp_path, monkeypatch, lambda d, i: 551.40, grid=lambda e: [*rng(500, 544), *rng(559, 600)])
    w.band()
    w.as_before_v15()
    w.store.rebuild_manifest("SPY")
    old = saved(w, of(w.store, D, "put"))
    AF.clear()
    assert answer(old) == ("empty", [GAP]) and AF.stale(old, MarketStore(w.store.root)) is None
    prices = {p: p.read_bytes() for p in w.store.dataset_dir(w.store.option_dataset("SPY", "trade")).rglob("data/*/*.parquet")}
    w.band()
    AF.clear()
    assert prices and all(p.read_bytes() == b for p, b in prices.items())
    new = saved(w, of(w.store, D, "put"))
    got = AF.stale(old, MarketStore(w.store.root))
    assert answer(new) == ("confirmed", [544]) and got["level"] == "data", got
    assert got["reasons"] == ["The stored option prices of SPY in November 2024 are not what they were when this was calculated."]
    # what is asked again and says the same marks nothing, and neither does a list of another day's contracts
    w.band()
    ds, other = w.store.option_dataset("SPY", "trade"), SRC.occ_symbol("SPY", END, "P", 550.0)
    assert w.store.note_listed(ds, [SRC.Contract(other, "SPY", END, 550.0, "P", source=LIST, below=545.0, above=555.0, listed_at=evening(D))])
    AF.clear()
    assert AF.stale(new, MarketStore(w.store.root)) is None


# ------------------------------------------------------------------------------------------------ 5. a file beside the index that is damaged
def cut(p):
    p.write_bytes(p.read_bytes()[:p.stat().st_size // 2])


def garbled(p):
    b = bytearray(p.read_bytes())
    b[8:len(b) // 2] = bytes(255 - x for x in b[8:len(b) // 2])
    p.write_bytes(bytes(b))


def other_columns(p):
    x = pl.read_parquet(p)
    x.rename({x.columns[1]: "something"}).write_parquet(p)


HARM = {"without a byte": lambda p: p.write_bytes(b""), "cut in half": cut, "garbled": garbled, "with other columns": other_columns}


@pytest.mark.parametrize("harm", HARM)
@pytest.mark.parametrize("file", ["listed.parquet", "asked.parquet"])
def test_a_damaged_file_beside_the_index_counts_as_missing(tmp_path, monkeypatch, file, harm):
    """The prices are whole, and a plan, a question and the download of the Data page all stopped with an error of the file format."""
    w = World(tmp_path, monkeypatch, lambda d, i: 548.69 if i < 120 else 550.4)
    w.question([("P", 0, 0)], [(D, "10:00")])
    path = w.store.dataset_dir(w.store.option_dataset("SPY", "trade")) / file
    whole = pl.read_parquet(path)
    HARM[harm](path)
    assert w.take() == ("confirmed", [549])
    w.question([("P", 0, 0)], [(D, "13:00")])
    w.band()
    assert len(MarketStore(w.store.root).dataset_version("SPY")) == 16 and w.take() == ("confirmed", [549])
    assert pl.read_parquet(path).columns == whole.columns, "written anew"


@pytest.mark.parametrize("change", [lambda x: x.with_columns(pl.lit("x").alias("more")), lambda x: x.with_columns(pl.col(pl.Datetime).dt.cast_time_unit("ns"))], ids=["one more column", "another unit of time"])
@pytest.mark.parametrize("file", ["listed.parquet", "asked.parquet"])
def test_a_file_that_a_later_version_wrote_is_read(tmp_path, monkeypatch, file, change):
    w = World(tmp_path, monkeypatch, lambda d, i: 548.69 if i < 120 else 550.4)
    w.question([("P", 0, 0)], [(D, "10:00")])
    ds = w.store.option_dataset("SPY", "trade")
    path, read = w.store.dataset_dir(ds) / file, lambda: (w.store.read_listed(ds) if file == "listed.parquet" else w.store.option_bar_index("SPY").sort("occ"))
    before = read()
    change(pl.read_parquet(path)).write_parquet(path)
    assert before.height and read().equals(before)
    w.question([("P", 0, 0)], [(D, "13:00")])
    w.band()
    assert w.take() == ("confirmed", [549])


def test_an_error_of_the_disk_is_not_taken_for_a_damaged_file(tmp_path, monkeypatch):
    """Too many files open, say. Were the file taken for damaged then, the next note would write it anew with nothing else in it."""
    w = World(tmp_path, monkeypatch, lambda d, i: 548.69)
    w.question([("P", 0, 0)], [(D, "10:00")])
    ds, read = w.store.option_dataset("SPY", "trade"), Path.read_bytes
    occ = w.store.option_bar_index("SPY")["occ"][0]
    notes = {"listed.parquet": lambda: w.store.note_listed(ds, [SRC.Contract(occ, "SPY", D, 548.0, "P", source=LIST, below=1.0, above=999.0, listed_at=evening(D))]),
             "asked.parquet": lambda: w.store.note_asked(ds, {(D, occ): fx.et_epoch(D, "09:50")})}
    for file, note in notes.items():
        path = w.store.dataset_dir(ds) / file
        held = pl.read_parquet(path)

        def refuses(p, file=file):
            if p.name == file:
                raise OSError(24, "Too many open files")
            return read(p)
        with monkeypatch.context() as m:
            m.setattr(Path, "read_bytes", refuses)
            with pytest.raises(OSError, match="Too many"):
                note()
        assert pl.read_parquet(path).equals(held)
        note()
        now = pl.read_parquet(path)
        assert now.height == held.height + (file == "listed.parquet") and not now.equals(held), "and with the disk well again"


def test_damaged_prices_are_still_an_error(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, lambda d, i: 548.69)
    w.question([("P", 0, 0)], [(D, "10:00")])
    base = w.store.dataset_dir(w.store.option_dataset("SPY", "trade"))
    cut(base / "index.parquet")
    with pytest.raises(Exception, match="(?i)parquet"):
        w.take()
