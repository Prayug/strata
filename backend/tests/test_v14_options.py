"""V14, options backtests: what must be true of an entry (the contract, its price, its size) and of the independent check of it.

All data here is made up. Every expected number is worked out by hand in the test, or by separate code in this file, never by the
function under test. The downloads go through the application's own code; only the exchange behind it is made up (no network).
"""
from __future__ import annotations

import itertools
import math
from datetime import date, datetime, timezone
from pathlib import Path

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data import fill as FILL, planner as P
from strata.data.providers import sources as SRC
from strata.data.store import TRADE_SCHEMA, MarketStore, SymbolMeta
from strata.engine.engine import run_backtest
from strata.plan import audit as AUDIT, backtest as B
from strata.plan.validate import PlanError
from tests import fix_a_fixture as fx
from tests.helpers import et_epoch, write_minutes

D = date(2024, 11, 26)  # a Tuesday
NEXT = date(2024, 11, 27)
PREV = date(2024, 11, 25)


def rng(a: float, b: float, step: float = 1.0) -> list[float]:
    return [round(a + i * step, 2) for i in range(int(round((b - a) / step)) + 1)]


def one_day(d: date = D) -> dict:
    return {"start": d.isoformat(), "end": d.isoformat()}


def leg(strike: dict, right: str = "put", side: str = "buy", days: int = 0, pick: str | None = None, id_: str = "p") -> dict:
    return {"id": id_, "side": side, "right": right, "strike": strike, "expiration": {"days": days, **({"pick": pick} if pick else {})}}


def said(r: dict) -> tuple:
    """What a backtest decided: its status, each trade's contracts and result, and why each skipped moment was skipped."""
    return (r["status"], [([(l["strike"], l["expiration"]) for l in t["legs"]], round(t["pnl"], 2)) for t in r["_trades"]],
            sorted((s["reason"], s["count"]) for s in r["entries"]["skipped"]))


# ============================================================================ A1: what was asked for later is not known earlier
def put_price(k: float, s: float) -> float:
    return round(max(k - s, 0) + 2.0 * math.exp(-abs(s - k) / 3), 2)


def market(late: float):
    """SPY closed at 560 the day before, opens at 556, is at 545.00 from 09:50 to 12:30 and at `late` after that."""
    return lambda d, i: 560.0 if d < D else 556.0 if i < 20 else 545.0 if i < 180 else late


class Exchange(SRC.OptionBarSource):
    """A made-up exchange behind the application's own download code: $1 strikes from 500 to 600 for each expiration in `ends`, and
    every contract asked for trades every five minutes. `spot(session, bar)` is the underlying."""
    name, label, tier, rate = "testfeed", "a made-up exchange", "free", 1000.0
    ends: tuple = (D,)
    spot = staticmethod(market(545.0))

    def available(self):
        return True, "local"

    def bars_window(self, today=None):
        return date(2024, 1, 2), date(2024, 12, 31)

    def list_contracts(self, client, sym, as_of, exp_from, exp_to, strike_lo, strike_hi, rights=("C", "P")):
        return [SRC.contract_from_occ(SRC.occ_symbol(sym, e, r, float(k)), source="provider listing") for e in self.ends if max(exp_from, as_of) <= e <= exp_to
                for r in rights for k in range(max(500, math.ceil(strike_lo)), min(600, math.floor(strike_hi)) + 1)]

    def fetch_batch(self, client, sym, contracts, sessions):
        rows, done = [], {}
        for d in sessions:
            for c in contracts:
                for m in range(575, 961, 5):
                    s = self.spot(d, m - 571)
                    px = put_price(c.strike, s) if c.right == "P" else round(max(s - c.strike, 0) + 0.5, 2)
                    rows.append({"ts": datetime.fromtimestamp(et_epoch(d, fx.hm(m - 1)), tz=timezone.utc), "occ": c.occ, "expiration": c.expiration, "strike": c.strike,
                                 "right": c.right, "open": px, "high": px, "low": px, "close": px, "volume": 10, "trade_count": 1, "vwap": px})
                done[(d, c.occ)] = "ok"
        return pl.DataFrame(rows, schema=TRADE_SCHEMA), done, 1


class World:
    """A store of made-up SPY minutes and the exchange above. `band` is the download of the Data page and of the collector (strikes
    around the previous close and the open), `question` what a study with a signal at that moment downloads."""

    def __init__(self, folder: Path, monkeypatch, late: float, sessions=(D,), ends=(D,)):
        self.store = MarketStore(Path(folder) / "market")
        self.store.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", multiplier=100.0))
        write_minutes(self.store, "SPY", [cal.prev_trading_day(sessions[0])] + list(sessions), market(late))
        kind = type("Exchange_", (Exchange,), {"spot": staticmethod(market(late)), "ends": tuple(ends)})
        monkeypatch.setattr(SRC, "option_bar_sources", lambda store=None: [kind(store)])
        self.source = kind(self.store)

    def band(self, first: date = D, last: date = D, max_dte: int = 0):
        self.source.acquire("SPY", self.source.bulk_wanted("SPY", first, last, max_dte=max_dte))

    def question(self, hhmm: str, price: float, d: date = D, dte: int = 0, hold: int = 0):
        req = {"symbol": "SPY", "options": {"legs": [{"id": "a", "side": "buy", "right": "P", "quantity": 1, "dte": dte, "dte_mode": "exact",
                                                      "strike": {"method": "atm_offset", "value": 0, "unit": "points"}}], "hold_sessions": hold}}
        return P.acquire_trades(self.store, req, [{"date": d, "t": et_epoch(d, hhmm), "price": price}], "testfeed", None, None, True)["result"]

    def asked(self, d: date = D, right: str = "P") -> dict:
        x = self.store.option_bar_index("SPY").filter((pl.col("date") == d) & (pl.col("right") == right))
        return dict(zip(zip(x["expiration"].to_list(), x["strike"].to_list()), x["asked_ts"].to_list()))

    def decide(self, at: str = "10:00", strike: dict | None = None, period=None, **kw) -> tuple:
        plan = fx.plan(period=period or one_day(), legs=[leg(strike or {"type": "atm"}, **kw)], entry={"at": [at]}, exits={"time": "15:00"})
        return said(fx.run(self.store, plan, real_audit=True))


@pytest.mark.parametrize("late", [543.0, 558.0], ids=["the price stays down", "the price recovers"])
def test_a_strike_that_only_a_later_moment_asked_for_is_not_traded_at_an_earlier_one(tmp_path, monkeypatch, late):
    """At 10:00 both days look the same, and the download around the previous close holds no strike near 545. A study with a signal at
    13:15 then downloads the strikes near the price of 13:15. That must not put a 10:00 trade into the day that went on falling."""
    w = World(tmp_path, monkeypatch, late)
    w.band()
    before = w.decide()
    assert before[0] == "empty" and before[1] == [] and before[2] == [(B.STRIKE_NOT_STORED, 1)]
    w.question("13:15", late)
    assert w.decide() == before


@pytest.mark.parametrize("late,pnl", [(543.0, 103.0), (558.0, -197.0)], ids=["the price stays down", "the price recovers"])
def test_the_order_of_downloads_and_questions_never_changes_a_decision(tmp_path, monkeypatch, late, pnl):
    """The same three downloads in all six orders. By hand: the 545 put costs 2.00 at 10:00 (545.00); at 15:00 it is worth
    2 + 2 e^(-2/3) = 3.03 with SPY at 543, and 2 e^(-13/3) = 0.03 with SPY at 558. The band is 548 to 572 (2% around 560 is 548.80 to
    571.20, taken out to whole strikes; 1% around the open of 556 lies inside it); each question asks for the four strikes up to the
    money and the three above it."""
    at10, at1315 = et_epoch(D, "10:00"), et_epoch(D, "13:15")
    band, early, later = rng(548, 572), rng(542, 548), rng(540, 546) if late == 543.0 else rng(555, 561)
    by_hand = {(D, k): (0 if k in band else at10 if k in early else at1315) for k in {*band, *early, *later}}
    steps = {"band": lambda w: w.band(), "10:00": lambda w: w.question("10:00", 545.0), "13:15": lambda w: w.question("13:15", late)}
    for n, order in enumerate(itertools.permutations(steps)):
        w = World(tmp_path / str(n), monkeypatch, late)
        for name in order:
            steps[name](w)
        assert w.asked() == by_hand, order
        assert w.decide() == ("confirmed", [([(545.0, D.isoformat())], pnl)], []), order


@pytest.mark.parametrize("pick", ["exact", "nearest", "at_least", "at_most"])
def test_an_expiration_that_only_a_later_moment_asked_for_is_not_traded_at_an_earlier_one(tmp_path, monkeypatch, pick):
    """The band holds the contracts of the day itself. A 13:15 study asks for tomorrow's. At 10:00 a leg for tomorrow's expiration
    still finds nothing, whichever way it picks its expiration."""
    w = World(tmp_path, monkeypatch, 543.0, ends=(D, NEXT))
    w.band()
    with pytest.raises(PlanError, match="No recorded intraday option trades are stored for SPY for the expiration the plan asks for"):
        w.decide(days=1, pick=pick)
    w.question("13:15", 543.0, dte=1)
    assert w.decide(days=1, pick=pick) == ("empty", [], [("no option trades are stored for an expiration 1 day out on this session", 1)])


def test_a_session_that_only_a_later_moment_asked_for_changes_nothing_earlier(tmp_path, monkeypatch):
    """Three sessions; the middle one was never downloaded. A 13:15 study downloads a few of its contracts. The 10:00 entries of all
    three days, and the words for the one that is skipped, stay as they were."""
    days = (D, NEXT, date(2024, 12, 2))
    w = World(tmp_path, monkeypatch, 545.0, sessions=cal.trading_days(D, days[2]), ends=cal.trading_days(D, days[2]))
    for d in (days[0], days[2]):
        w.band(d, d)
    period = {"start": days[0].isoformat(), "end": days[2].isoformat()}
    before = w.decide(strike={"type": "fixed", "strike": 550}, period=period)
    w.question("13:15", 545.0, d=NEXT)
    assert w.decide(strike={"type": "fixed", "strike": 550}, period=period) == before


def test_contracts_held_from_an_earlier_day_were_known_by_the_open(tmp_path, monkeypatch):
    """A study that holds its position over night asks, at 13:15 of the first day, for the same contracts on the next day: on that day
    they were known by the open, so a 10:00 entry there may use them."""
    w = World(tmp_path, monkeypatch, 545.0, sessions=(D, NEXT), ends=(D, NEXT))
    w.question("13:15", 545.0, dte=1, hold=1)
    assert set(w.asked(D).values()) == {et_epoch(D, "13:15")}
    assert set(w.asked(NEXT).values()) == {0}
    assert w.decide(period=one_day(NEXT))[1] == [([(545.0, NEXT.isoformat())], 0.0)]


def call_price(k: float, s: float) -> float:
    return round(max(s - k, 0) + 2.0 * math.exp(-abs(s - k) / 3), 2)


def asked_later(st: MarketStore, strikes, asked: int | None, right: str = "C", exp: date = D):
    """Contracts of the whole session (their prints of 10:00 and of 15:00), stored with the moment they were asked for."""
    bars, rows = [], []
    for k in strikes:
        occ = SRC.occ_symbol("SPY", exp, right, float(k))
        for end, s in (("10:00", 548.69), ("15:00", 551.0)):
            px = call_price(k, s)
            bars.append({"ts": datetime.fromtimestamp(et_epoch(D, fx.hm(fx.mk(end) - 1)), tz=timezone.utc), "occ": occ, "expiration": exp, "strike": float(k),
                         "right": right, "open": px, "high": px, "low": px, "close": px, "volume": 10})
        rows.append({"date": D, "occ": occ, "expiration": exp, "strike": float(k), "right": right, "bars": 2, "status": "ok", "pages": 1, "asked_ts": asked})
    st.write_option_bars("SPY", "testfeed", pl.DataFrame(bars).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))), rows)


LATER = {  # the strikes stored by the open, the strikes a 13:15 signal adds, how the 10:00 leg names its strike
    "at the money, in a gap": (rng(542, 547) + rng(550, 556), [548, 549], {"type": "atm"}),
    "at the money, among $5 strikes": (rng(530, 570, 5), [548, 549, 551, 552, 553, 554], {"type": "atm"}),
    "half a percent out": (rng(540, 560), [549.5, 550.5, 551.5, 552.5], {"type": "percent_otm", "percent": 0.5}),
    "two strikes out": (rng(540, 560), [549.5, 550.5, 551.5, 552.5], {"type": "atm", "strikes": 2}),
    "a price of 0.40": (rng(542, 552), [553, 554, 555], {"type": "premium", "dollars": 0.40}),
    "a delta of 0.20": (rng(542, 552), [553, 554, 555], {"type": "delta", "delta": 0.20}),
    "half dollars far away": (rng(545, 555), rng(555.5, 570, 0.5), {"type": "atm"}),
}


@pytest.mark.parametrize("name", LATER)
def test_no_way_of_naming_a_strike_sees_what_was_asked_for_later(tmp_path, name):
    first, more, strike = LATER[name]
    spot = lambda d, i: 548.69 if i < 180 else 551.0  # noqa: E731
    prints = [(D, end, k, "C", D, call_price(k, s)) for k in first for end, s in (("10:00", 548.69), ("15:00", 551.0))]
    plan = fx.plan(period=one_day(), legs=[leg(strike, "call")], entry={"at": ["10:00"]}, exits={"time": "15:00"})
    got = []
    for tag in ("before", "after"):
        st = fx.build(tmp_path / tag, [D], spot, prints)
        if tag == "after":
            asked_later(st, [k for k in more if k not in first], et_epoch(D, "13:15"))
        got.append(said(fx.run(st, plan, real_audit=True)))
    assert got[0] == got[1]


@pytest.mark.parametrize("dte,first,later,strike,out", [(0, (rng(530, 570, 5), D), ([548, 549, 551, 552], D), 550.0, 0),
                                                         (2, (rng(545, 552), NEXT), (rng(545, 552), date(2024, 11, 29)), 549.0, 1)], ids=["a strike", "an expiration"])
def test_the_older_backtests_do_not_see_what_was_asked_for_later_either(tmp_path, dte, first, later, strike, out):
    """The older kind of run (the strategy builder's) chooses among the contracts that have traded, not among the listed strikes. At
    10:00 SPY is at 548.69. With 530, 535, ... 570 stored it takes the 550 call; the 549 call that a 13:15 signal asked for is not there
    yet. And a leg for the expiration nearest to 2 days takes tomorrow's while it is the only one; the one 3 days out is as near and
    would win the tie, but only a 13:15 signal asked for it."""
    prints = [(D, end, k, "C", first[1], call_price(k, s)) for k in first[0] for end, s in (("10:00", 548.69), ("15:00", 551.0))]
    st = fx.build(tmp_path, [D], lambda d, i: 548.69 if i < 180 else 551.0, prints)
    cfg = {"start": D.isoformat(), "end": D.isoformat(), "pricing": {"mode": "trades"}, "execution": {"signal_interval_minutes": 5, "trade_bar_slippage_pct": 0.0},
           "strategies": [{"name": "s", "symbol": "SPY", "legs": [{"id": "c", "side": "buy", "right": "C", "dte": dte, "strike": {"method": "atm_offset", "value": 0}}],
                           "entry": {"conditions": {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "time_window", "params": {"start": "10:00", "end": "10:00"}}]}},
                           "exits": {"profit_target": {"enabled": False}, "stop_loss": {"enabled": False}, "time_exit": {"enabled": True, "time": "15:00"}}}]}
    traded = lambda: [(t["legs"][0]["strike"], t["legs"][0]["expiration"]) for t in run_backtest(cfg, store=st, record_paths=False).trades]  # noqa: E731
    expected = [(strike, first[1].isoformat())]
    assert (first[1] - D).days == out and traded() == expected
    asked_later(st, later[0], et_epoch(D, "13:15"), exp=later[1])
    assert traded() == expected


def test_a_signal_whose_contracts_were_only_asked_for_later_still_asks_for_them(tmp_path, monkeypatch):
    """Before it downloads, a study works out which of its signals are priced already. A signal at 10:00 is not priced by contracts
    that a 13:15 signal asked for: it must ask for them itself, which costs nothing (they are stored) and makes them known at 10:00.
    They are then counted as obtained, not as contracts it had already: the study looks at its signals again only when it got some."""
    w = World(tmp_path, monkeypatch, 545.0)
    w.question("13:15", 545.0)
    cfg = {"start": D.isoformat(), "end": D.isoformat(), "pricing": {"mode": "trades"},
           "strategies": [{"name": "s", "symbol": "SPY", "legs": [{"id": "p", "side": "buy", "right": "P", "dte": 0, "strike": {"method": "atm_offset", "value": 0}}],
                           "exits": {"profit_target": {"enabled": False}, "stop_loss": {"enabled": False}, "time_exit": {"enabled": True, "time": "15:00"}}}]}
    early, late = ([{"date": D, "t": et_epoch(D, at), "price": 545.0}] for at in ("10:00", "13:15"))
    assert P.unpriced_signals(w.store, cfg, early) == early and P.unpriced_signals(w.store, cfg, late) == []
    assert P.unpriced_signals(w.store, cfg, early + late) == early  # the later signal does not answer for the earlier one of its day
    got = w.question("10:00", 545.0)
    assert (got["requests"], got["pairs_ok"], got["pairs_cached"]) == (0, 7, 0)
    assert P.unpriced_signals(w.store, cfg, early + late) == []
    again = w.question("10:00", 545.0)
    assert (again["requests"], again["pairs_ok"], again["pairs_cached"]) == (0, 0, 7)
    assert w.decide()[1] == [([(545.0, D.isoformat())], 0.0)]


def test_the_independent_check_refuses_a_contract_that_was_only_asked_for_later(tmp_path):
    """The check reads the moment itself. The trades are made on a store that says nothing about the moments; the same trades are then
    checked against the same prices with the traded strike marked as asked for at 13:15, and at 09:45."""
    spot = lambda d, i: 548.69  # noqa: E731
    prints = [(D, end, k, "C", D, 2.0) for k in rng(545, 552) for end in ("10:00", "15:00")]
    plan = fx.plan(period=one_day(), legs=[leg({"type": "atm"}, "call")], entry={"at": ["10:00"]}, exits={"time": "15:00"})
    r = fx.run(fx.build(tmp_path / "made", [D], spot, prints), plan, real_audit=True)
    assert r["status"] == "confirmed" and r["_trades"][0]["legs"][0]["strike"] == 549.0

    def checked(tag: str, at: str) -> dict:
        st = fx.build(tmp_path / tag, [D], spot, [p for p in prints if p[2] != 549.0])
        asked_later(st, [549], et_epoch(D, at))
        out = AUDIT.audit(plan, r["_trades"], [{"position": plan.alternatives()[0].label, "date": D.isoformat(), "minute": 600}], store=st, prices="intraday")
        return {c["name"]: c for c in out["checks"]}
    late = checked("late", "13:15")["strikes"]
    assert not late["ok"] and "13:15" in str(late["examples"]) and "549" in str(late["examples"])
    assert checked("early", "09:45")["strikes"]["ok"]


def v13_index(st: MarketStore) -> Path:
    """The store's index as V13 wrote it: the ten columns of that time, by hand, without the one that says when a row was asked for."""
    ip = st.dataset_dir(st.option_dataset("SPY", "trade")) / "index.parquet"
    pl.read_parquet(ip).select("date", "occ", "expiration", "strike", "right", "bars", "status", "pages", "fetched_at", "window").write_parquet(ip)
    return ip


def test_a_store_written_before_is_read_as_not_recorded_and_left_as_it_is(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, 543.0)
    w.band()
    w.question("13:15", 543.0)
    ip = v13_index(w.store)
    file = ip.read_bytes()
    assert set(w.asked().values()) == {None}
    assert w.decide() == ("confirmed", [([(545.0, D.isoformat())], 103.0)], [])  # counted, as before: nothing says it was asked for later
    assert ip.read_bytes() == file
    # asked for again by a signal: still not recorded (it may have been known earlier). Asked for by the band: known by the open
    w.question("13:15", 543.0)
    assert ip.read_bytes() == file
    w.band()
    assert {k for (_, k), t in w.asked().items() if t == 0} == set(rng(548, 572)) and w.asked()[(D, 545.0)] is None


def test_what_a_stored_result_was_missing_is_marked_with_the_moment_its_trades_needed_it(tmp_path, monkeypatch):
    """A trade entered at 10:00 and held over night needs its contract on both sessions: at 10:00 on the first, by the open on the next."""
    monkeypatch.delenv("STRATA_OFFLINE", raising=False)
    w = World(tmp_path, monkeypatch, 545.0, sessions=(D, NEXT), ends=(D, NEXT))
    occ = SRC.occ_symbol("SPY", NEXT, "P", 545.0)
    trade = {"entry_date": D.isoformat(), "entry_ts": et_epoch(D, "10:00"), "exit_ts": et_epoch(NEXT, "15:00"),
             "legs": [{"id": "p", "kind": "option", "right": "P", "strike": 545.0, "expiration": NEXT.isoformat(), "exit_ts": et_epoch(NEXT, "15:00")}]}
    record = {"kind": "backtest", "symbol": "SPY", "_trades": [trade]}
    pairs = FILL.missing_pairs(record, w.store)
    assert pairs == [(D, occ), (NEXT, occ)]
    FILL.fill(w.store, "SPY", pairs, source=w.source, asked=FILL.moments_asked(record))
    assert w.asked(D) == {(NEXT, 545.0): et_epoch(D, "10:00")} and w.asked(NEXT) == {(NEXT, 545.0): 0}


# ---------------------------------------------------------------------------- the note when it is not recorded
def held(strikes, exp: date = D, days=(D,)) -> list:
    return [(d, end, float(k), "P", exp, 2.0) for d in days for k in strikes for end in ("10:00", "15:00")]


NOTED = {  # the strikes stored without their moment, the strike and the days to expiration of the entry, whether it is doubted
    "inside the usual band": (rng(544, 572), 550, 0, 0),
    "beyond the usual band": (rng(544, 572), 545, 0, 1),
    "an archive that reaches as far on both sides": (rng(543, 577), 545, 0, 0),
    "an expiration no usual download asks for": (rng(553, 559), 556, 13, 1),
    "an archive of far expirations": (rng(548, 572), 556, 13, 0),
}


@pytest.mark.parametrize("name", NOTED)
def test_an_entry_on_an_option_whose_moment_is_not_recorded_is_counted_and_said(tmp_path, name):
    """SPY closed at 560 and opened at 556. A usual download holds 548 to 572 for the expirations of the coming week. The rows here do
    not say when they were asked for. 545 is 15 dollars from the previous close: stored strikes that end at 572 (12 dollars on the other
    side) are no archive that wide, strikes from 543 to 577 (17 dollars both ways) are."""
    strikes, k, days, doubted = NOTED[name]
    exp = date(2024, 12, 9) if days else D
    st = fx.build(tmp_path, [D], market(543.0), held(strikes, exp))
    p = fx.plan(period=one_day(), legs=[leg({"type": "fixed", "strike": k}, days=days)], entry={"at": ["10:00"]}, exits={"time": "15:00"})
    r = fx.run(st, p, real_audit=True)
    said_ = [n for n in r["notes"] if "does not say when that option was asked for" in n]
    assert r["status"] == "confirmed" and r["coverage"].get("entries_moment_not_recorded", 0) == doubted and len(said_) == doubted
    # once the store says it was known by the open, there is nothing to say
    st.note_asked(st.option_dataset("SPY", "trade"), {(D, SRC.occ_symbol("SPY", exp, "P", float(x))): 0 for x in strikes})
    r = fx.run(st, p, real_audit=True)
    assert "entries_moment_not_recorded" not in r["coverage"] and not [n for n in r["notes"] if "does not say when" in n]


def test_the_note_counts_entries_not_days_or_contracts(tmp_path):
    """Two entries a day (10:00 and 11:00) on two days, on the 545 put. The first day SPY closed at 560 the evening before and opened at
    556 (a usual download ends at 548); the second day it had closed at 545 (534 to 556). So 2 of the 4 entries are doubted."""
    spot = lambda d, i: 560.0 if d < D else 556.0 if d == D and i < 20 else 545.0  # noqa: E731
    prints = [(d, end, k, "P", d, 2.0) for d in (D, NEXT) for k in rng(544, 550) for end in ("10:00", "10:30", "11:00", "11:30")]
    p = fx.plan(period={"start": D.isoformat(), "end": NEXT.isoformat()}, legs=[leg({"type": "fixed", "strike": 545})], entry={"at": ["10:00", "11:00"], "max_open": 1},
                exits={"after_minutes": 30})
    r = fx.run(fx.build(tmp_path, [D, NEXT], spot, prints), p, real_audit=True)
    assert r["status"] == "confirmed" and len(r["_trades"]) == 4 and r["coverage"]["entries_moment_not_recorded"] == 2
    assert [n for n in r["notes"] if n.startswith("2 of the 4 entries use an option outside what is usually downloaded")]
