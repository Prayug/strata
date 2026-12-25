"""V15, engine 7.4.0: is the nearest stored strike the nearest listed one? One implementation for the engine and the independent check
(strata/core/ladder.py), and the store's own evidence decides: the provider's list of contracts, which a download keeps, had the one next above
the other. Before, a half dollar anywhere in the expiration made the rule ask for $0.50 strikes that did not exist, and
valid days were left out without a word (SPY 2024-04-26, 507; 570 of 573 such refusals at the money in the stored data). SYNTHETIC stores."""
from __future__ import annotations

import random
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.core.ladder import Ladder, evidence, known_strikes
from strata.data import planner
from strata.data.store import LISTED_SCHEMA, MarketStore, SymbolMeta
from strata.engine import selection as SEL
from strata.engine.models import LegSpec, StrikeSel
from strata.plan import affected as AF
from strata.plan import audit as A
from strata.plan import backtest as B
from strata.plan import schema as S
from tests import fix_a_fixture as fx
from tests.helpers import write_minutes
from tests.test_v14_options import ATM, D, PREV, Exchange, leg, one_day, rng

GAP = B.STRIKE_IN_GAP
LIST = "Alpaca /v2/options/contracts"
MADE_UP = "constructed from the OCC symbol (definition no longer listed)"


def on_ladder(root, spot, puts, strike=ATM, symbol="SPY", calls=None, request=lambda k: 1, asked=None, source=LIST, defined=(), second=None, listed=()) -> dict:
    """One entry at 10:00 with the underlying at `spot`. Every put in `puts` and call in `calls` (the same strikes unless told) trades at 10:00 and
    15:00, all fetched in one batch. `request(strike)` numbers the provider's list that named it (None: not kept, as before V15), which had the stored
    strikes and those of `listed`; `asked`: the moment of the session at which a question asked for them; `defined`: strikes the store holds a
    definition of and no price; `second`: another leg."""
    calls = puts if calls is None else calls
    prints = [(D, end, k, r, D, 1.0) for r, ks in (("P", puts), ("C", calls)) for k in ks for end in ("10:00", "15:00")]
    st = fx.build(root, [D], lambda d, i: spot, prints, symbol=symbol)
    ds = st.option_dataset(symbol, "trade")
    path = st.dataset_dir(ds) / "index.parquet"
    ix = pl.read_parquet(path).with_columns(pl.lit(datetime(2026, 1, 2, 3, tzinfo=timezone.utc)).cast(pl.Datetime("us", "UTC")).alias("fetched_at"))
    ix.write_parquet(path)
    if asked:
        ix.select("date", "occ", "fetched_at").with_columns(pl.lit(fx.et_epoch(D, asked), dtype=pl.Int64).alias("asked_ts")).write_parquet(path.with_name("asked.parquet"))
    rows = ix.select("occ", "expiration", "strike", "right")
    if defined:
        more = [{"occ": fx.SRC.occ_symbol(symbol, D, "P", float(k)), "expiration": D, "strike": float(k), "right": "P"} for k in defined]
        rows = pl.concat([rows, pl.DataFrame(more, schema=rows.schema)])
    if source:
        st.write_contracts(ds, rows.with_columns(pl.lit(100.0).alias("multiplier"), pl.lit(source).alias("source")))
        for r, ks in (("P", puts), ("C", calls)):
            for n in {request(k) for k in ks} - {None}:
                one = [fx.SRC.contract_from_occ(fx.SRC.occ_symbol(symbol, D, r, float(k)), source=source) for k in sorted({*(k for k in ks if request(k) == n), *listed})]
                st.note_listed(ds, [c for c in fx.SRC.as_listed(one) if c.strike in ks])
    legs = [leg(strike)] + ([leg(second, id_="q")] if second else [])
    return fx.run(MarketStore(st.root), fx.plan(symbol=symbol, period=one_day(), legs=legs, entry={"at": ["10:00"]}, exits={"time": "15:00"}), real_audit=True)


def answer(r: dict) -> tuple:
    """(status, the strikes traded or why there was no trade)."""
    return r["status"], [l["strike"] for t in r["_trades"] for l in t["legs"]] or [s["reason"] for s in r["entries"]["skipped"]]


QQQ = [422, 422.28, 422.78, 423, 423.78, 424, 424.78, 425]  # QQQ, 2024-01-26: strikes moved by a special distribution beside the new ones
SHOWN = {  # the price, the strikes of one list, the leg, the strikes that must be traded
    "a half dollar far away": (507.30, [497.5] + rng(500, 515), ATM, None, [507]),  # 507.50 would be nearer, and is not listed
    "half dollars in one part": (532.80, rng(500, 520, 0.5) + rng(521, 545), ATM, None, [533]),
    "a strike the exchange did not list": (548.69, [541, 544, 547, 550, 553], ATM, None, [550]),  # as on SPY 2025-03-31: 547, then 550
    "strikes moved by a distribution": (424.63, QQQ, ATM, None, [424.78]),  # the engine took it and the check withheld the whole answer
    "beside a moved strike": (423.10, QQQ, ATM, None, [423]),
    "a fixed strike": (507.0, [497.5] + rng(500, 515), {"type": "fixed", "strike": 507.4}, None, [507]),
    "counted over what is listed": (507.10, [497.5, *rng(500, 508), 510, 511], {"type": "atm", "strikes": 2}, None, [510]),
    "counted from another leg": (507.10, [497.5, *rng(500, 508), 510, 511], ATM, {"type": "from_leg", "leg": "p", "strikes": 2}, [507, 510]),
}


@pytest.mark.parametrize("name", SHOWN)
def test_neighbours_on_the_providers_list_have_nothing_between_them(tmp_path, name):
    spot, stored, strike, second, want = SHOWN[name]
    symbol = "QQQ" if stored is QQQ else "SPY"
    assert answer(on_ladder(tmp_path, spot, stored, strike, symbol, second=second)) == ("confirmed", want)


HOLES = {  # the price, the strikes stored, and what is known of them
    "two downloads": (518.61, rng(490, 496) + rng(524, 540), {"request": lambda k: 1 if k < 500 else 2}),  # SPY, 2025-04-10
    "two downloads, one dollar apart": (548.69, [545, 546, 547, 550, 551], {"request": lambda k: 1 if k < 550 else 2}),
    "a half dollar may be listed": (507.30, [497.5] + rng(500, 515), {"request": lambda k: 1 if k <= 507 else 2}),
    "the download did not record it": (548.69, [544, 547, 550, 553], {"request": lambda k: None}),
    "names the application made up": (548.69, [544, 547, 550, 553], {"source": MADE_UP}),
    "no definitions": (548.69, [544, 547, 550, 553], {"source": None}),
    "a definition without a price": (548.69, [544, 547, 550, 553], {"defined": [549]}),
    "a call that is no put": (548.69, [544, 547, 550, 553], {"calls": [544, 547, 549, 550, 553]}),
    "a question that kept some of the strikes": (548.69, [544, 547, 550, 553], {"asked": "09:45", "listed": rng(540, 560)}),  # a run around each leg
    "of any symbol": (548.71, [530, 535, 540, 545, 546, 547, 548, 550, 555], {"symbol": "XYZ", "listed": [549]}),  # dollars inside five-dollar wings
    "dollars inside wider strikes": (548.71, [530, 535, 540, 545, 546, 547, 548, 550, 555], {"symbol": "XYZ", "request": lambda k: None}),  # and no list
    "beside dollars above": (549.13, [530, 535, 540, 545, 548, 551, 552, 553, 555, 560], {"symbol": "XYZ", "source": None}),
    "below a run": (548.30, [525, 530, 535, 540, 549, 550, 555, 560, 565], {"symbol": "XYZ", "listed": rng(545, 551)}),
    "a strike moved by a distribution": (549.78, rng(545, 555), {"listed": [549.78]}),
}


def test_the_spacing_is_that_of_the_strikes_beside_the_place(tmp_path):
    """Of a symbol whose strikes are not known, without a list: in the five-dollar part a strike may be 2.50 away, among the dollars 0.50."""
    wings = Ladder([*rng(500, 540, 5), *rng(545, 555), *rng(560, 600, 5)], 550)
    assert wings.usual == 5 and [wings.nearer(x) for x in (507.4, 522.5, 548.6, 577.4)] == [None] * 4
    few = Ladder([500, 505, 510, 515, 520, 525, 530, 531, 532, 534, 535, 540, 545, 550], 532)
    assert few.usual == 5 and few.around(533) == 1 and few.around(512) == 5 and few.nearer(532.9) == 533 and few.nearer(532.4) is None and few.nearer(512.4) is None
    assert few.crossing(531, 534) == (532, 534) and few.crossing(500, 525) is None and few.nearer(552.4) is None and few.nearer(553) == 555
    end = Ladder([500, 505, 510, 515, 520, 530, 531, 532], 532)
    assert end.usual == 5 and end.nearer(532.4) is None and end.nearer(533) == 533 and end.past(532) == 1 and end.past(500) == 5
    moved = Ladder([422, 422.28, 422.78, 423, 423.78, 424, 424.78, 425], 424)
    assert all(moved.around(x) == moved.usual for x in (422.1, 423.4, 424.6)), "steps that are not even name no spacing"
    assert answer(on_ladder(tmp_path, 533.60, [530, 535, 540, 545, 546, 547, 548, 550, 555], symbol="XYZ", request=lambda k: None)) == ("confirmed", [535])


@pytest.mark.parametrize("name", HOLES)
def test_a_hole_is_still_refused(tmp_path, name):
    spot, stored, known = HOLES[name]
    assert answer(on_ladder(tmp_path, spot, stored, **known)) == ("empty", [GAP])


def test_the_list_speaks_beyond_the_last_stored_strike(tmp_path):
    """Five-dollar strikes, then 550 and 551: the usual spacing would allow 551 for a price of up to 553.50. The list had 552 next."""
    stored = [525, 530, 535, 540, 545, 550, 551]
    outside = "the strike the plan asks for lies outside the strikes stored for this session (never downloaded: it is not known whether it traded)"
    assert answer(on_ladder(tmp_path / "a", 551.60, stored, symbol="XYZ", listed=[552, 555])) == ("empty", [outside])
    assert answer(on_ladder(tmp_path / "b", 551.60, stored, {"type": "fixed", "strike": 551.8}, symbol="XYZ", listed=[552, 555])) == ("empty", [outside])
    assert answer(on_ladder(tmp_path / "c", 551.60, stored, symbol="XYZ", listed=[555])) == ("confirmed", [551])
    assert answer(on_ladder(tmp_path / "d", 524.40, stored, symbol="XYZ", listed=[524])) == ("empty", [outside])


@pytest.mark.parametrize("name", ["two downloads", "a half dollar may be listed", "a definition without a price"])
def test_the_independent_check_refuses_the_same_holes(tmp_path, monkeypatch, name):
    """The engine is made to trade across the hole: the check, which asks the same rule with its own list of strikes and its own price, withholds."""
    monkeypatch.setattr(SEL, "_in_hole", lambda *a, **k: None)
    spot, stored, known = HOLES[name]
    r = on_ladder(tmp_path, spot, stored, **known)
    assert r["status"] == "withheld" and [c["name"] for c in r["check"]["checks"] if not c["ok"]] == ["strikes"]


def test_a_question_shows_its_own_neighbours(tmp_path):
    """A question asked at 09:45 keeps some of the strikes, and what the list had next above each of them: that holds for its own neighbours too."""
    assert answer(on_ladder(tmp_path / "a", 507.30, [502.5, *rng(505, 510)], asked="09:45", calls=[])) == ("confirmed", [507])
    assert answer(on_ladder(tmp_path / "b", 507.30, [502.5, *rng(505, 510)], asked="09:45", calls=[], listed=[507.5])) == ("empty", [GAP])


# ------------------------------------------------------------------------------------------------ through the application's own download
WEEK = [date(2024, 11, 26), date(2024, 11, 27), date(2024, 11, 29), date(2024, 12, 2)]
HALVES = rng(500, 600, 0.5)


class World:
    """An exchange that lists `grid(expiration)`, behind the application's own download code."""

    def __init__(self, folder, monkeypatch, spot, grid=lambda e: rng(500, 600), sessions=(D,), ends=(D,)):
        def list_contracts(self, client, sym, as_of, exp_from, exp_to, lo, hi, rights=("C", "P")):
            return [fx.SRC.contract_from_occ(fx.SRC.occ_symbol(sym, e, r, float(k)), source=LIST) for e in ends if max(exp_from, as_of) <= e <= exp_to
                    for r in rights for k in self.grid(e) if lo <= k <= hi]
        self.store, self.spot = MarketStore(folder / "market"), spot
        self.store.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", multiplier=100.0))
        write_minutes(self.store, "SPY", [cal.prev_trading_day(sessions[0]), *sessions], spot)
        self.kind = type("Listed", (Exchange,), {"spot": staticmethod(spot), "grid": staticmethod(grid), "list_contracts": list_contracts})
        monkeypatch.setattr(fx.SRC, "option_bar_sources", lambda store=None: [self.kind(store)])

    def band(self, max_dte=0):
        source = self.kind(self.store)
        source.acquire("SPY", source.bulk_wanted("SPY", D, D, max_dte=max_dte))

    def question(self, legs, moments, hold=0):
        """`legs`: (right, dollars from the money, days to the expiration); `moments`: (session, clock) of each entry."""
        legs = [{"id": f"l{i}", "side": "buy", "right": r, "quantity": 1, "dte": dte, "dte_mode": "exact", "strike": {"method": "atm_offset", "value": v, "unit": "points"}}
                for i, (r, v, dte) in enumerate(legs)]
        signals = [{"date": d, "t": fx.et_epoch(d, t), "price": self.spot(d, fx.mk(t) - 571)} for d, t in moments]
        planner.acquire_trades(self.store, {"symbol": "SPY", "options": {"legs": legs, "hold_sessions": hold}}, signals, "testfeed", None, None, True)

    def as_before_v15(self, moments: bool = False):
        """The library as an older version leaves it: without the lists, and (before V14) without the moments."""
        base = self.store.dataset_dir(self.store.option_dataset("SPY", "trade"))
        for f in ("listed.parquet", *(() if moments else ("asked.parquet",))):
            (base / f).unlink(missing_ok=True)

    def take(self, strike=ATM, at="10:00") -> tuple:
        return answer(fx.run(MarketStore(self.store.root), fx.plan(symbol="SPY", period=one_day(), legs=[leg(strike)], entry={"at": [at]}, exits={"time": "15:00"}), real_audit=True))


@pytest.mark.parametrize("library", ["now", "before V15", "before V14"])
def test_a_hole_between_two_runs_of_one_download_is_not_traded_across(tmp_path, monkeypatch, library):
    """The review of 7.4.0: every contract of a question is fetched together, so two runs of strikes carry one `fetched_at`, and that said that nothing
    was missing between them. Three questions of the application itself; each strike left out here is listed."""
    def old(w):
        if library != "now":
            w.as_before_v15(moments=library == "before V15")
        return w
    # a put spread four dollars wide where half dollars are listed: 539.5 to 542.5 and 543.5 to 546.5
    w = World(tmp_path / "a", monkeypatch, lambda d, i: 545.0 if i < 90 else 543.10, grid=lambda e: HALVES)
    w.question([("P", 0, 0), ("P", -4, 0)], [(D, "10:00")])
    ix, ds = w.store.option_bar_index("SPY"), w.store.option_dataset("SPY", "trade")
    assert 543 not in ix["strike"].to_list() and ix["fetched_at"].n_unique() == 1
    assert w.store.read_listed(ds).filter(pl.col("occ").str.ends_with("P00542500"))["above"].to_list() == [543.0], "the list is kept as it was, not the run"
    assert [old(w).take({"type": "fixed", "strike": 543}), w.take({"type": "atm", "strikes": -4}), w.take(at="13:00")] == [("empty", [GAP])] * 3
    # a straddle entered twice the day before and held: on this day its contracts are known by the open, for calls and puts
    w = World(tmp_path / "b", monkeypatch, lambda d, i: 551.50 if d == D else 545.0 if i < 180 else 558.0, sessions=(PREV, D))
    w.question([("P", 0, 1), ("C", 0, 1)], [(PREV, "10:00"), (PREV, "14:00")], hold=1)
    assert old(w).take() == ("empty", [GAP])
    # the same on one day
    w = World(tmp_path / "c", monkeypatch, lambda d, i: 545.0 if i < 60 else 551.50 if i < 180 else 558.0)
    w.question([("P", 0, 0), ("C", 0, 0)], [(D, "10:00"), (D, "14:00")])
    assert old(w).take(at="11:30")[0] == "empty"


def test_the_download_of_a_whole_band_still_shows_it(tmp_path, monkeypatch):
    """Every contract of the week around the previous close. The first expiration lists every third dollar, as SPY did on 31 March 2025, the others all of
    them: with the list, and in a library that was filled before the lists were kept."""
    w = World(tmp_path / "a", monkeypatch, lambda d, i: 548.69, grid=lambda e: rng(500, 600, 3) if e == D else rng(500, 600), ends=WEEK)
    w.band(max_dte=7)
    assert w.take() == ("confirmed", [548])
    w.as_before_v15()
    assert w.take({"type": "fixed", "strike": 550}) == ("confirmed", [551]) and w.take({"type": "atm", "strikes": 2}) == ("confirmed", [554])
    # a half dollar far away, listed in the first expiration only
    w = World(tmp_path / "b", monkeypatch, lambda d, i: 547.40, grid=lambda e: sorted({*rng(500, 600), *([537.5] if e == D else [])}), ends=WEEK)
    w.band(max_dte=7)
    w.as_before_v15()
    assert w.take() == ("confirmed", [547])


def test_where_no_expiration_of_an_old_band_has_the_strikes_it_is_not_believed(tmp_path, monkeypatch):
    """Six legs in three expirations, entered at two prices, leave the shape of a band with the same hole in each: refused in an old library. With the
    list the hole is known; and where nothing was listed there, it is known that there is none."""
    spot = lambda d, i: 551.50 if d == D else 541.0 if i < 180 else 562.0  # noqa: E731
    w = World(tmp_path / "a", monkeypatch, spot, sessions=(PREV, D), ends=WEEK)
    w.question([(r, 0, n) for r in "PC" for n in (1, 2, 4)], [(PREV, "10:00"), (PREV, "14:00")], hold=1)
    today = w.store.option_bar_index("SPY").filter(pl.col("date") == D)
    assert today["expiration"].n_unique() == 3 and today.height == 84 and today["strike"].max() - today["strike"].min() == 27
    assert w.take() == ("empty", [GAP])
    w.as_before_v15()
    assert w.take() == ("empty", [GAP])
    w = World(tmp_path / "b", monkeypatch, lambda d, i: 551.40, grid=lambda e: [*rng(500, 544), *rng(559, 600)], ends=WEEK)
    w.band(max_dte=7)
    assert w.take()[1] == [544]
    w.as_before_v15()
    assert w.take() == ("empty", [GAP])
    w.band(max_dte=7)
    assert w.take()[1] == [544], "asking for the band again downloads no price and records the list"


def test_a_strike_that_is_traded_is_the_one_the_exchange_lists(tmp_path, monkeypatch):
    """The engine and its check ask one rule, so neither can see an error of the rule itself. Here the exchange is asked: downloads and questions put
    together at random, in libraries with the provider's list and without. A day may be left out; another strike than the nearest listed one is
    never traded, nor another one counted from it."""
    r, seen = random.Random(15), {}
    for n in range(40):
        some = sorted({*rng(500, 600), *(k + 0.5 for k in r.sample(range(520, 580), 12))})
        grids = {e: r.choice((rng(500, 600), rng(500, 600, 0.5), some, sorted({*rng(500, 600), *rng(502.5, 597.5, 5)}), rng(500, 600, 3))) for e in WEEK}
        start, day, late, eve = r.uniform(535, 560), r.uniform(-9, 9), r.uniform(-9, 9), r.uniform(-14, 14)
        spot = lambda d, i, a=start, b=day, c=late, e=eve: round(a + (b + (c if i > 120 else 0) if d == D else e if i > 180 else 0), 2)  # noqa: E731
        w = World(tmp_path / str(n), monkeypatch, spot, grid=grids.__getitem__, sessions=(PREV, D), ends=WEEK)
        if r.random() < 0.3:
            w.band(max_dte=7)
        for _ in range(r.choice((1, 1, 2))):
            before = r.random() < 0.5  # asked the day before and held over this one, or asked today
            legs = [(r.choice("PC"), r.choice((0, 0, 0, -4, 4, -7, 7)), x) for x in (r.choice(((1,), (1,), (1, 2, 4))) if before else (0,)) for _ in range(r.choice((1, 2)))]
            w.question(legs, [(PREV if before else D, t) for t in r.sample(("09:45", "10:00", "11:00", "13:30", "14:00"), r.choice((1, 2)))], hold=int(before))
        library = r.choice(("now", "before V15", "before V14"))
        if library != "now":
            w.as_before_v15(moments=library == "before V15")
        if w.store.option_bar_index("SPY").filter((pl.col("date") == D) & (pl.col("expiration") == D) & (pl.col("right") == "P")).is_empty():
            continue
        for at, count in ((r.choice(("10:00", "11:00")), 0), (r.choice(("13:30", "14:00")), r.choice((0, 1, -2)))):
            status, got = w.take({"type": "atm", "strikes": count} if count else ATM, at)
            ks, price = grids[D], spot(D, fx.mk(at) - 571)
            near = min(abs(k - price) for k in ks)
            right = {ks[i + count] for i, k in enumerate(ks) if abs(k - price) <= near + 1e-9}
            assert status != "withheld" and (status != "confirmed" or got[0] in right), (n, library, at, count, price, got, right)
            seen[library, status] = seen.get((library, status), 0) + 1
    assert all(seen.get((x, "confirmed"), 0) >= 3 for x in ("now", "before V15", "before V14")), seen


def test_a_list_speaks_for_the_sessions_that_had_closed_when_it_was_made():
    """549 was listed after the first session: the list made then does not have it, the later one does. An older list says nothing of a later session."""
    at = lambda day, hour: datetime(2024, 11, day, hour, tzinfo=timezone.utc)  # noqa: E731
    occ = lambda k: fx.SRC.occ_symbol("SPY", WEEK[2], "P", k)  # noqa: E731
    ix = pl.DataFrame([{"date": d, "occ": occ(k), "expiration": WEEK[2], "strike": float(k), "right": "P", "fetched_at": at(28, 3)} for d in WEEK[:3] for k in (547, 550)],
                      schema_overrides={"fetched_at": pl.Datetime("us", "UTC")})
    defs = pl.DataFrame({"occ": [occ(547), occ(550)], "source": [LIST] * 2})
    listed = pl.DataFrame({"occ": [occ(547)] * 3, "below": [546.0, None, None], "above": [None, 550.0, 549.0], "listed_at": [at(26, 21), at(26, 22), at(27, 22)]}, schema=LISTED_SCHEMA)
    got = evidence(ix, defs, listed).filter(pl.col("strike") == 547).sort("date")
    assert got["above"].to_list() == [550.0, 549.0, 0.0] and got["below"].to_list() == [546.0, 0.0, 0.0]
    assert evidence(ix, defs.drop("source"), listed)["above"].to_list() == got["above"].to_list()[:1] + [0.0] + [549.0, 0.0, 0.0, 0.0], "definitions may lack the column"
    assert evidence(ix, defs.drop("source"))["above"].to_list() == [0.0] * 6
    assert known_strikes(ix, defs.with_columns(pl.lit(WEEK[2]).alias("expiration"), pl.Series("strike", [547.0, 550.0])).drop("source"))[WEEK[2]] == [(547.0, WEEK[0], 0), (550.0, WEEK[0], 0)]


def test_the_list_is_part_of_what_is_stored(tmp_path, monkeypatch):
    """A question whose contracts are all stored downloads nothing and still leaves what its list said, and the data has another version for it."""
    w = World(tmp_path, monkeypatch, lambda d, i: 545.0)
    w.question([("P", 0, 0)], [(D, "10:00")])
    ds, kept = w.store.option_dataset("SPY", "trade"), lambda: w.store.read_listed(w.store.option_dataset("SPY", "trade"))
    had, version = kept(), w.store.dataset_version("SPY")
    assert had.height == 7 and "listed.parquet" in w.store.head(ds)["files"]
    w.as_before_v15(moments=True)
    assert w.store.rebuild_manifest("SPY")["version"] != version and kept().is_empty()
    w.question([("P", 0, 0)], [(D, "10:00")])
    assert kept().drop("listed_at").equals(had.drop("listed_at")) and "listed.parquet" in w.store.head(ds)["files"]
    before, was = w.store.dataset_version("SPY"), kept()
    w.question([("P", 0, 0)], [(D, "10:00")])
    assert w.store.dataset_version("SPY") == before and kept().equals(was), "the same question again changes nothing, or every saved answer would be called out of date"
    # a contract that is still alive: a later list that says the same matters once another session has closed
    at = lambda day, hour: datetime(2024, 11, day, hour, tzinfo=timezone.utc)  # noqa: E731
    live = lambda when, up=551.0: [replace(fx.SRC.contract_from_occ(fx.SRC.occ_symbol("SPY", WEEK[3], "P", 550.0), source=LIST), below=549.0, above=up, listed_at=when)]  # noqa: E731
    assert [w.store.note_listed(ds, live(at(*x))) for x in ((26, 15), (26, 20), (26, 21), (26, 23), (27, 20), (27, 22), (30, 12), (30, 13))] == [True, False, True, False, False, True, True, False]
    assert w.store.note_listed(ds, live(at(30, 14), 550.5))
    assert kept().filter(pl.col("occ").str.contains("241202"))["above"].to_list() == [551.0] * 4 + [550.5], "each stays: a session is spoken for by the first list after it"
    after = datetime(2024, 12, 3, 1, tzinfo=timezone.utc)
    assert [w.store.note_listed(ds, live(x)) for x in (after, after + timedelta(days=400))] == [True, False], "once it has expired, one list speaks for every session of it"


def test_a_later_question_does_not_take_an_earlier_entry_away(tmp_path, monkeypatch):
    """549 is listed during the day. What was known at 10:00 is what the first list had, whatever a question of 13:00 stores."""
    w = World(tmp_path, monkeypatch, lambda d, i: 548.69, grid=lambda e: rng(541, 553, 3))
    w.band()
    assert w.take() == ("confirmed", [550])
    w.kind.grid = staticmethod(lambda e: [541, 544, 547, 549, 550, 553])
    w.question([("P", 0, 0)], [(D, "13:00")])
    assert w.take() == ("confirmed", [550]) and w.take(at="13:00") == ("confirmed", [549])


def test_the_engine_and_the_check_cannot_disagree():
    """Ladders put together at random: whole dollars with holes, half dollars in a part, strikes moved by a distribution, with a list for all, for a
    part or for none of them. The strike the engine takes is one the check lets pass, and where the engine takes none the check refuses the nearest stored one."""
    r, seen = random.Random(15), {"taken": 0, "refused": 0}
    for _ in range(4000):
        whole = [float(k) for k in range(90, 111) if r.random() > r.choice((0, 0, 0.1, 0.4))]
        part = [k + 0.5 for k in range(90, 111) if k < r.randint(88, 112) and r.random() > 0.3] if r.random() < 0.5 else []
        moved = [k - 0.22 for k in whole if r.random() < 0.3] if r.random() < 0.2 else []
        lk = np.array(sorted({*whole, *part, *moved}))
        if lk.size < 3:
            continue
        cut, some = r.uniform(88, 112), r.choice((0, 1, 1, 1, -1))
        above = np.where(lk < cut, some, r.choice((some, r.choice((1, -1))))) * np.append(lk[1:], 0.0)  # the list, the extent of a download, or neither
        if r.random() < 0.3 and (i := r.randrange(lk.size - 1)) >= 0:
            above[i] = (lk[i] + lk[i + 1]) / 2  # the list had one between these two
        other = lk if r.random() < 0.6 else lk[lk < r.uniform(90, 110)]
        ladder = Ladder(lk, r.uniform(lk[0], lk[-1]), r.choice((1.0, 1.0, None)), other, above, above[:other.size], None, np.array([r.uniform(90, 110)]) if r.random() < 0.2 else None)
        near = int(np.argmin(np.abs(lk - ladder.spot)))
        for n in (0, 2):
            if near + n >= lk.size:
                continue
            put = LegSpec(id="p", side="buy", strike=StrikeSel(method="atm_offset", unit="strikes" if n else "points", value=n))
            k, _why = SEL._listed_choice(put, 0, ladder, ladder.spot, {})
            said = A._ladder_hole(S.AtmStrike(strikes=n), float(lk[near + n]), ladder.spot, ladder, {}, None, "put")
            assert k in (None, float(lk[near + n]))
            assert bool(said) == (k is None), (lk.tolist(), ladder.spot, k, said)
            seen["taken" if k is not None else "refused"] += 1
    assert min(seen.values()) > 400, seen



# ------------------------------------------------------------------------------------------------ what is said of answers saved before
def test_a_saved_answer_that_left_such_a_day_out_is_told_so(tmp_path):
    """The same prices stored twice: without the provider's list (the day is left out, as before), and with it."""
    spot, stored = SHOWN["a half dollar far away"][:2]
    left_out = on_ladder(tmp_path / "a", spot, stored, request=lambda k: None)
    assert answer(left_out) == ("empty", [GAP])
    on_ladder(tmp_path / "b", spot, stored)
    old = {**left_out, "symbol": "SPY", "engine_version": "7.3.0"}
    for root, start in (("b", "1 of its entry moments was left out"), ("a", "May be affected: an entry left out")):
        AF.clear()
        [_version, (level, said)] = AF.corrections(old, MarketStore(tmp_path / root / "market"))
        assert level == "affected" and said.startswith(start), said
    assert AF.corrections({**old, "engine_version": "7.4.0"}, MarketStore(tmp_path / "b" / "market")) == []


@pytest.mark.parametrize("engine", ["7.2.1", "7.2.3", "7.3.0"])
def test_a_saved_trade_on_the_nearest_listed_strike_is_not_called_wrong(tmp_path, engine):
    r = on_ladder(tmp_path, *SHOWN["a strike the exchange did not list"][:2])
    AF.clear()
    said = [s for _, s in AF.corrections({**r, "symbol": "SPY", "engine_version": engine}, MarketStore(tmp_path / "market"))]
    assert answer(r)[1] == [550] and not any("gap" in s or "nearer one" in s for s in said), said


@pytest.mark.parametrize("engine", ["7.2.1", "7.2.3"])
def test_a_saved_trade_on_another_strike_than_the_nearest_stays_called_wrong(tmp_path, engine):
    """Every third dollar was stored when these answers were made. The dollars between have been downloaded since: a new run takes 549, and an answer that
    traded 550, or 553 as the second strike above 547, is still told so. The review found that it no longer was."""
    thin, whole, two = [541, 544, 547, 550, 553], rng(541, 553), {"type": "from_leg", "leg": "p", "strikes": 2}
    for name, spot, second, took, takes in (("money", 548.69, None, [550], [549]), ("count", 547.10, two, [547, 553], [547, 549])):
        saved = on_ladder(tmp_path / name / "then", spot, thin, second=second)
        now = on_ladder(tmp_path / name / "now", spot, whole, second=second)
        assert (answer(saved)[1], answer(now)[1]) == (took, takes)
        AF.clear()
        said = AF.corrections({**saved, "symbol": "SPY", "engine_version": engine}, MarketStore(tmp_path / name / "now" / "market"))
        assert [level for level, s in said if "although a nearer one was listed" in s and f"traded {took[-1]}" in s] == ["affected"], said
