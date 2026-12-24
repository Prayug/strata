"""V14, options backtests: what must be true of an entry (the contract, its price, its size) and of the independent check of it.

All data here is made up. Every expected number is worked out by hand in the test, or by separate code in this file, never by the
function under test. The downloads go through the application's own code; only the exchange behind it is made up (no network).
"""
from __future__ import annotations

import itertools
import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data import fill as FILL, planner as P
from strata.data.providers import sources as SRC
from strata.data.store import TRADE_SCHEMA, MarketStore, SymbolMeta
from strata.engine.engine import run_backtest
from strata.plan import affected as AF, audit as AUDIT, backtest as B, insight as INSIGHT
from strata.plan.validate import PlanError
from tests import fix_a_fixture as fx, test_v14_options_words as W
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
    every contract asked for trades every five minutes, except the strikes `quiet`. `spot(session, bar)` is the underlying."""
    name, label, tier, rate = "testfeed", "a made-up exchange", "free", 1000.0
    ends: tuple = (D,)
    quiet: tuple = ()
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
                for m in range(575, 961, 5) if c.strike not in self.quiet else ():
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


COLLECTED = {"options": {"max_strikes_each_side": 40, "strike_pct": 4.0, "dte": [0], "rights": ["P", "C"]}}


@pytest.mark.parametrize("who", ["the collector", "a request without a moment"])
def test_a_download_that_does_not_say_its_moment_decides_the_same_in_any_order(tmp_path, monkeypatch, who):
    """The collector asks for the strikes within 4% of the previous close (560: 538 to 582). It chose them before the open, so a 10:00 entry at 545
    may use them, whether a question of 13:15 had asked for some of them before it ran or only afterwards."""
    from strata.collector.service import wanted_contracts
    collected = lambda w: wanted_contracts(w.store, "SPY", [D], COLLECTED, today=D)[0]  # noqa: E731
    undated = lambda w: {D: [SRC.contract_from_occ(SRC.occ_symbol("SPY", D, "P", float(k))) for k in rng(538, 582)]}  # noqa: E731
    steps = {"it": lambda w: w.source.acquire("SPY", (collected if who == "the collector" else undated)(w)), "13:15": lambda w: w.question("13:15", 543.0)}
    seen = []
    for order in (("it", "13:15"), ("13:15", "it")):
        w = World(tmp_path / order[0].replace(":", ""), monkeypatch, 543.0)
        for name in order:
            steps[name](w)
        seen.append(w.asked())
        assert w.decide() == ("confirmed", [([(545.0, D.isoformat())], 103.0)], []), order
    assert seen[0] == seen[1] and {k for _, k in seen[0]} == set(rng(538, 582))
    assert set(seen[0].values()) == ({0} if who == "the collector" else {None}), "the collector's were chosen by the open; the other request does not say"


def test_a_session_first_seen_without_a_trade_decides_the_same_once_trades_of_it_are_stored(tmp_path, monkeypatch):
    """Nothing the usual download asks for traded that day (548 to 572, 50 options), so the session was marked as one the provider has no
    trades of. A 10:00 question then downloads 542 to 547, which did trade. In the other order the session was never marked."""
    monkeypatch.setattr(Exchange, "quiet", tuple(rng(548, 572)))
    steps = {"band": lambda w: w.band(), "10:00": lambda w: w.question("10:00", 545.0)}
    for order in itertools.permutations(steps):
        w = World(tmp_path / order[0].replace(":", ""), monkeypatch, 543.0)
        steps[order[0]](w)
        marked = w.store.session_states(w.store.option_dataset("SPY", "trade"))
        assert [v["kind"] for v in marked.values()] == (["empty"] if order[0] == "band" else [])
        steps[order[1]](w)
        assert w.decide() == ("confirmed", [([(545.0, D.isoformat())], 103.0)], []), order


@pytest.mark.parametrize("how", ["a question with nothing to download", "a download that finds every contract stored"])
def test_a_moment_noted_without_a_download_is_a_new_version_of_the_store_at_once(tmp_path, monkeypatch, how):
    """The strikes around 545 asked for at 13:15, then at 09:45: no price is downloaded, and yet a 10:00 entry has strikes now that it did
    not have. Whether a result is out of date is read from the version written last, so this one is written at once."""
    w = World(tmp_path, monkeypatch, 545.0)
    w.band()
    w.question("13:15", 545.0)
    key = w.store.option_dataset("SPY", "trade")
    was, before = w.store.head(key), w.decide()
    if how.startswith("a question"):
        got = w.question("09:45", 545.0)
    else:
        got = w.source.acquire("SPY", {D: [SRC.contract_from_occ(SRC.occ_symbol("SPY", D, "P", float(k)), asked_ts=et_epoch(D, "09:45")) for k in rng(542, 548)]})
    assert got["requests"] == 0 and before[0] == "empty"
    now = w.store.head(key)
    assert [f for f in now["files"] if now["files"][f]["sha256"] != was["files"][f]["sha256"]] == ["asked.parquet"] and now["version"] != was["version"]
    assert w.store.manifest("SPY")["datasets"][key.id] == now["version"] == w.store.dataset_versions("SPY")[key.id]
    assert w.decide()[0] == "confirmed"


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
    """The store's index as V13 wrote it: the ten columns of that time, by hand, without the file that says when a row was asked for."""
    ip = st.dataset_dir(st.option_dataset("SPY", "trade")) / "index.parquet"
    ip.with_name("asked.parquet").unlink(missing_ok=True)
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


# ============================================================================ A3: prices no order could have had
def fixed_leg(id_: str, side: str, strike: float, right: str = "P", quantity: int = 1, days: int = 0) -> dict:
    return {**leg({"type": "fixed", "strike": strike}, "put" if right == "P" else "call", side, days, id_=id_), "quantity": quantity}


def at_prices(root, legs: list[tuple], days=(D,), later: dict | None = None, **kw) -> dict:
    """SPY stands at 550. Each leg is (side, strike, "P" or "C", its last recorded price at 10:00, quantity); the first one traded four
    minutes before the entry, the others in the minute before it. At 15:00 each trades at a tenth of that. `later` gives other prices
    to a session: {session: [price of each leg]}."""
    prints = []
    for d in days:
        for i, (_, k, right, px, *_q) in enumerate(legs):
            px = (later or {}).get(d, {i: px})[i]
            prints += [(d, "09:56" if i == 0 else "10:00", k, right, d, px), (d, "15:00", k, right, d, round(px / 10, 2))]
    st = fx.build(root, list(days), lambda d, i: 550.0, prints)
    p = fx.plan(**{"period": {"start": days[0].isoformat(), "end": days[-1].isoformat()}, "entry": {"at": ["10:00"]}, "exits": {"time": "15:00"},
                   "legs": [fixed_leg(f"l{i}", side, k, right, *(q or (1,))) for i, (side, k, right, _px, *q) in enumerate(legs)], **kw})
    return fx.run(st, p, real_audit=True)


NO_SUCH_PRICE = "the legs' last recorded trades together give a price no order could have had: at that price the position could not lose, or could not earn back what it costs"
IMPOSSIBLE = {  # what the legs' prices make, by hand
    "a credit above the width": [("sell", 545, "P", 5.90), ("buy", 540, "P", 0.50)],  # 5.40 received, 5.00 the most it can owe
    "a credit of the whole width": [("sell", 545, "P", 5.50), ("buy", 540, "P", 0.50)],  # 5.00 received, 5.00 the most it can owe
    "a debit above the width": [("buy", 545, "P", 5.90), ("sell", 540, "P", 0.50)],  # 5.40 paid, 5.00 the most it can be worth
    "a condor with a credit above both wings": [("sell", 545, "P", 3.10), ("buy", 540, "P", 0.50), ("sell", 555, "C", 3.00), ("buy", 560, "C", 0.50)],  # 5.10, 5.00 a side
    "a long spread for nothing": [("buy", 545, "P", 0.50), ("sell", 540, "P", 0.50)],  # nothing paid, worth 0 to 5.00
    "a ratio whose credit covers every ending": [("sell", 545, "P", 6.20), ("buy", 540, "P", 0.50, 2)],  # 5.20 received; it owes 5.00 at 540, less below it
}
POSSIBLE = {
    "a credit just under the width": [("sell", 545, "P", 5.40), ("buy", 540, "P", 0.50)],  # 4.90 received, owes up to 5.00
    "a debit of the whole width": [("buy", 545, "P", 5.50), ("sell", 540, "P", 0.50)],  # 5.00 paid, can be worth 5.00: earned back at most
    "a condor with one wing wider than its credit": [("sell", 545, "P", 3.10), ("buy", 540, "P", 0.50), ("sell", 555, "C", 3.00), ("buy", 565, "C", 0.50)],  # 5.10; owes up to 10.00
    "a ratio that can lose at one ending": [("sell", 545, "P", 5.90), ("buy", 540, "P", 0.50, 2)],  # 4.90 received; it owes 5.00 at 540
    "one option alone": [("buy", 545, "P", 0.05)],
}


@pytest.mark.parametrize("size", [{"type": "contracts", "value": 1}, {"type": "risk_dollars", "value": 1000}], ids=["one unit", "sized by risk"])
@pytest.mark.parametrize("name", IMPOSSIBLE)
def test_prices_no_order_could_have_had_are_no_entry(tmp_path, name, size):
    r = at_prices(tmp_path, IMPOSSIBLE[name], size=size)
    assert said(r) == ("empty", [], [(NO_SUCH_PRICE, 1)])


def test_slippage_does_not_turn_an_impossible_price_into_a_possible_one(tmp_path):
    """5.50 less 5% and 0.50 plus 5% leave a credit of 4.70, which could lose 0.30; the recorded prices still say 5.00 on 5.00."""
    r = at_prices(tmp_path, IMPOSSIBLE["a credit of the whole width"], costs={"commission_per_contract": 0, "slippage_percent": 5})
    assert said(r) == ("empty", [], [(NO_SUCH_PRICE, 1)])


@pytest.mark.parametrize("name", POSSIBLE)
def test_a_poor_price_or_a_very_good_one_is_still_an_entry(tmp_path, name):
    r = at_prices(tmp_path, POSSIBLE[name])
    assert (r["status"], len(r["_trades"]), r["entries"]["skipped"]) == ("confirmed", 1, [])


@pytest.mark.parametrize("name", ["a credit above the width", "a credit of the whole width", "a debit above the width", "a condor with a credit above both wings",
                                  "a ratio whose credit covers every ending"])
def test_the_independent_check_refuses_such_a_price_by_its_own_arithmetic(tmp_path, monkeypatch, name):
    """The engine's own refusal is taken away: the check must still find the trade, and withhold the result."""
    monkeypatch.setattr("strata.engine.engine.outside_its_value", lambda *a, **k: "")
    r = at_prices(tmp_path, IMPOSSIBLE[name])
    bad = [c for c in r["check"]["checks"] if not c["ok"]]
    assert r["status"] == "withheld" and [c["name"] for c in bad] == ["maximum_loss"]
    assert "no order could have had" in bad[0]["examples"][0]


# --- a size worked out from almost nothing
@pytest.mark.parametrize("credit,units", [(4.99, None), (4.98, 500), (4.95, 200), (0.50, 2)])
def test_a_size_is_never_worked_out_from_a_risk_smaller_than_the_steps_of_the_prices(tmp_path, credit, units):
    """On a 5.00-wide spread a credit of 4.99 leaves 0.01 a share, $1 a unit, at risk. The two prices it comes from are known to a cent
    each, so that $1 is not known at all, and $1,000 of risk must not buy 1,000 units on it. From two cents on ($2 a unit) the size
    is worked out: $1,000 / $2 = 500, $1,000 / $5 = 200, $1,000 / $450 = 2."""
    r = at_prices(tmp_path, [("sell", 545, "P", round(credit + .5, 2)), ("buy", 540, "P", 0.50)], size={"type": "risk_dollars", "value": 1000})
    if units is None:
        assert said(r) == ("empty", [], [("one unit had almost nothing at risk at the entry's prices, so no number of units follows from the plan's budget", 1)])
    else:
        assert r["status"] == "confirmed" and [t["units"] for t in r["_trades"]] == [units]


@pytest.mark.parametrize("size", [{"type": "risk_percent", "value": 1}, {"type": "risk_dollars", "value": 1000, "at_least_one": True}, {"type": "risk_dollars", "value": 1000, "basis": "stop_loss"},
                                  {"type": "premium_dollars", "value": 1000}])
def test_no_way_of_sizing_divides_by_almost_nothing(tmp_path, size):
    """The same cent at risk (a credit of 4.99 on 5.00), or paid (0.51 for one option less 0.50 for the other)."""
    legs = [("buy", 545, "P", 0.51), ("sell", 540, "P", 0.50)] if size["type"].startswith("premium") else [("sell", 545, "P", 5.49), ("buy", 540, "P", 0.50)]
    r = at_prices(tmp_path, legs, size=size, exits={"time": "15:00", "stop_loss": {"percent": 100}} if size.get("basis") else {"time": "15:00"})
    assert r["status"] == "empty" and [s["reason"] for s in r["entries"]["skipped"]] == ["one unit had almost nothing at risk at the entry's prices, so no number of units follows from the plan's budget"]


@pytest.mark.parametrize("size", [{"type": "risk_dollars", "value": 1000}, {"type": "premium_dollars", "value": 1000}])
def test_the_independent_check_refuses_a_size_worked_out_from_a_rounding(tmp_path, monkeypatch, size):
    """The engine's own guard is taken away: 1,000 units on a cent must then fail the check."""
    monkeypatch.setattr("strata.engine.rules.RuleStrategy._too_thin", staticmethod(lambda *a: ""))
    legs = [("buy", 545, "P", 0.51), ("sell", 540, "P", 0.50)] if size["type"].startswith("premium") else [("sell", 545, "P", 5.49), ("buy", 540, "P", 0.50)]
    r = at_prices(tmp_path, legs, size=size)
    bad = [c for c in r["check"]["checks"] if not c["ok"]]
    assert r["status"] == "withheld" and [c["name"] for c in bad] == ["size"] and "no size follows" in bad[0]["examples"][0]


def test_one_cheap_option_is_still_bought_by_the_budget(tmp_path):
    """One option at 0.01 costs $1 a contract: a price somebody paid, not a difference of two. $1,000 buys 1,000."""
    r = at_prices(tmp_path, [("buy", 545, "P", 0.01)], size={"type": "premium_dollars", "value": 1000})
    assert r["status"] == "confirmed" and [t["units"] for t in r["_trades"]] == [1000]


# --- one trade far larger than the rest
def finding(record: dict, id_: str) -> dict | None:
    return next((f for f in INSIGHT.backtest(record)["findings"] if f["id"] == id_), None)


def test_a_trade_far_larger_than_the_usual_size_is_named_with_what_it_made(tmp_path):
    """Five sessions of the same 5.00-wide spread on $1,000 of risk. Four times it brings in 1.00 - 0.50 = 0.50: $450 at risk, 2 units, and
    bought back at 0.10 - 0.05 it makes 0.45 x 100 x 2 = $90. On 20 November its two last trades, four minutes apart, make 5.50 - 0.60 =
    4.90: $10 at risk, 100 units, and at 0.55 - 0.06 it makes 4.41 x 100 x 100 = $44,100."""
    days = [date(2024, 11, 18 + i) for i in range(5)]
    r = at_prices(tmp_path, [("sell", 545, "P", 1.00), ("buy", 540, "P", 0.50)], days, later={days[2]: [5.50, 0.60]}, size={"type": "risk_dollars", "value": 1000})
    assert r["status"] == "confirmed" and [(t["units"], round(t["pnl"], 2)) for t in r["_trades"]] == [(2, 90.0), (2, 90.0), (100, 44100.0), (2, 90.0), (2, 90.0)]
    f = finding(r, "outsized_trades")
    assert f["tone"] == "caution" and f["text"] == (
        "1 of the 5 trades was more than three times the usual size of this test (2 units, the median): the one entered 20 Nov 2024 had 100 units. "
        "Its options last traded 4 minutes apart, so the price its size was worked out from may never have existed. "
        "It made $44,100.00; without it the result would be $360.00.")
    assert f["numbers"] == {"trades": 1, "of": 5, "median_units": 2, "largest_units": 100, "largest_entry_date": "2024-11-20", "largest_trades_apart_seconds": 240,
                            "pnl": 44100.0, "without_them": 360.0}


@pytest.mark.parametrize("units,named", [([2, 2, 2, 6], 0), ([2, 2, 2, 7], 1), ([1, 1, 1, 1], 0), ([2, 2, 7, 9, 2], 2), ([100, 2], 0)])
def test_only_more_than_three_times_the_median_is_far_larger(units, named):
    """The medians, by hand: 2, 2, 1, 2 and 51."""
    trades = [{"id": i, "units": u, "pnl": 10.0 * u, "entry_date": f"2024-11-{18 + i}", "legs": []} for i, u in enumerate(units)]
    f = INSIGHT.outsized_finding(trades)
    assert (f["numbers"]["trades"] if f else 0) == named
    if named == 2:
        assert f["text"] == ("2 of the 5 trades were more than three times the usual size of this test (2 units, the median); the largest, entered 21 Nov 2024, had 9 units. "
                             "Together they made $160.00; without them the result would be $60.00.")


# ============================================================================ A4: what the exchange is known to list
IWM_DAY = rng(197, 200, 0.5) + [201, 202, 202.5, 203, 204, 205, 206, 207, 207.5]  # the puts of IWM's own day on 1 March 2024: half dollars up to 200, then dollars and 2.50s
GAP, BEYOND = B.STRIKE_IN_GAP, B.STRIKE_NOT_STORED
ATM = {"type": "atm"}


def on_ladder(root, spot: float, stored, strike: dict = ATM, symbol: str = "SPY", days: int = 0, calls=(), written_by=None, second: dict | None = None) -> dict:
    """One entry at 10:00 with the underlying at `spot`. Each put in `stored` trades at 10:00 and at 15:00, so only the ladder itself can stop
    the entry. `calls` are stored beside them; `written_by` says where the definitions of the contracts come from; `second` is another leg."""
    exp = D + timedelta(days=days)
    prints = [(D, end, k, r, exp, 1.0) for r, ks in (("P", stored), ("C", calls)) for k in ks for end in ("10:00", "15:00")]
    st = fx.build(root, [D], lambda d, i: spot, prints, symbol=symbol)
    if written_by:
        ix = st.option_bar_index(symbol)
        st.write_contracts(st.option_dataset(symbol, "trade"), ix.select("occ", "expiration", "strike", "right").with_columns(
            pl.lit(100.0).alias("multiplier"), pl.lit(written_by).alias("source")))
    legs = [leg(strike, days=days)] + ([leg(second, days=days, id_="q")] if second else [])
    return fx.run(st, fx.plan(symbol=symbol, period=one_day(), legs=legs, entry={"at": ["10:00"]}, exits={"time": "15:00"}), real_audit=True)


def taken(r: dict) -> list:
    """The strikes traded, or why there was no trade."""
    return [l["strike"] for t in r["_trades"] for l in t["legs"]] or [s["reason"] for s in r["entries"]["skipped"]]


THIN = {  # SPY, on the day a contract ends: the underlying, the strikes stored, the leg, why there is no trade; what the median spacing alone let through
    "only 547 and 550 at 548.69": (548.69, [547, 550], ATM, None, GAP),  # 549 is the money; 550 was sold as it (1.31 is less than half of 3)
    "every third strike": (548.69, [544, 547, 550, 553], ATM, None, GAP),  # the same
    "every fifth strike": (552.40, rng(540, 560, 5), ATM, None, GAP),  # 552 is the money; 550 was taken (2.40 is less than half of 5)
    "a fixed strike between two": (687.0, [685, 690, 695], {"type": "fixed", "strike": 688}, None, GAP),  # 690 was taken for 688
    "half a percent out": (550.0, [545, 549, 553], {"type": "percent_otm", "percent": 0.5}, None, GAP),  # 547.25: 549 was taken
    "just above the last strike stored": (551.20, [547, 550], ATM, None, BEYOND),  # 551 is the money; 550 was taken
    "one strike above the money": (550.0, [546, 548, 550, 552], {"type": "atm", "strikes": 1}, None, GAP),  # that is 551; 552 was taken
    "one strike above the other leg": (550.0, [546, 548, 550, 552], ATM, {"type": "from_leg", "leg": "p", "strikes": 1}, GAP),  # the same
}


@pytest.mark.parametrize("name", THIN)
def test_a_thinner_ladder_than_the_exchange_lists_gives_no_trade(tmp_path, name):
    """SPY lists every whole dollar near the money in the expirations of the coming days. Where the store holds fewer strikes than that, the
    strike asked for exists and is not stored: nothing else is taken for it."""
    spot, stored, strike, second, why = THIN[name]
    r = on_ladder(tmp_path, spot, stored, strike, second=second)
    assert said(r) == ("empty", [], [(why, 1)])
    assert r["coverage"]["entries_strike_not_stored"] == 1


def test_the_note_on_a_gap_says_which_spacing_refused_the_strike(tmp_path):
    """With 547 and 550 stored and SPY at 548.69, 550 is 1.31 away: less than half of the 3 between them. What refuses it is the dollar that is
    known to lie between two strikes there. Of another symbol nothing is known but the stored strikes."""
    note = lambda r: next(n for n in r["notes"] if "falls in a gap of the strikes stored for that session" in n)  # noqa: E731
    dollar = "near the price of SPY, in the expirations of the coming week, one dollar, because the exchange lists every whole dollar there"
    assert dollar in note(on_ladder(tmp_path / "SPY", 548.69, [547, 550]))
    other = note(on_ladder(tmp_path / "XYZ", 548.69, rng(540, 546) + rng(552, 556), symbol="XYZ"))
    assert "the median distance between neighbouring stored strikes)" in other and "one dollar" not in other


WHOLE = {  # the symbol, the days to the expiration, the underlying, the strikes stored, the leg, the strikes that must be traded
    "every dollar": ("SPY", 0, 548.69, rng(540, 560), ATM, None, [549]),
    "the two strikes around the price": ("SPY", 0, 548.69, [548, 549], ATM, None, [549]),
    "holes elsewhere": ("SPY", 0, 548.69, [530, 540, 548, 549, 560], ATM, None, [549]),
    "one strike above, across a dollar": ("SPY", 0, 550.0, [540, 549, 550, 551, 560], {"type": "atm", "strikes": 1}, None, [551]),
    "a symbol of which nothing is known": ("XYZ", 0, 552.40, rng(540, 560, 5), ATM, None, [550]),  # as before: half of its own spacing, 2.50
    "a symbol of which nothing is known, counted": ("XYZ", 0, 552.40, rng(540, 560, 5), {"type": "atm", "strikes": 1}, None, [555]),
    "eight days out": ("SPY", 8, 552.40, rng(540, 560, 5), ATM, None, [550]),  # further out the exchange lists fewer strikes
    "far from the money": ("SPY", 0, 550.0, [495, 500, 505], {"type": "fixed", "strike": 502}, None, [500]),  # 9% below the price
}


@pytest.mark.parametrize("name", WHOLE)
def test_a_ladder_that_shows_the_strike_asked_for_still_trades(tmp_path, name):
    symbol, days, spot, stored, strike, second, want = WHOLE[name]
    r = on_ladder(tmp_path, spot, stored, strike, symbol, days, second=second)
    assert (r["status"], taken(r)) == ("confirmed", want)


def test_seven_days_out_every_dollar_is_still_known(tmp_path):
    assert taken(on_ladder(tmp_path, 552.40, rng(540, 560, 5), days=7)) == [GAP]


MIXED = {  # IWM: the price, the puts stored, the calls stored, the strike that must be traded or None
    "no half dollar is listed there": (204.43, IWM_DAY, (), 204),  # 203, 204, 205 and 206 are stored without a half dollar between them
    "the half dollar is listed": (204.43, IWM_DAY + [204.5], (), 204.5),
    "nothing stored below 204": (204.43, [k for k in IWM_DAY if k != 203], (), None),
    "nothing stored above 205": (204.43, [k for k in IWM_DAY if k != 206], (), None),
    "205 is not stored": (204.43, [k for k in IWM_DAY if k != 205], (), None),
    "another half dollar is stored beside it": (204.43, IWM_DAY + [203.5], (), None),  # half dollars are listed around there after all
    "a call says the half dollar is listed": (204.43, IWM_DAY, [204, 204.5, 205], None),  # a strike is listed for calls and puts alike
    "202.50 is a strike of its own": (202.43, [k for k in IWM_DAY if k != 202.5], (), None),  # listed with no other half dollar near it
    "202.50 is stored": (202.43, IWM_DAY, (), 202.5),
    "a quarter from a stored strike": (204.20, [k for k in IWM_DAY if k != 206], (), 204),  # nothing can be nearer: the finest step is a half
    "dollars only": (204.43, rng(200, 208), (), 204),  # no half dollar stored anywhere: as before
}


@pytest.mark.parametrize("name", MIXED)
def test_a_half_dollar_ladder_is_trusted_only_where_it_shows_what_is_listed(tmp_path, name):
    """Among half dollars and dollars, the strike nearest the price is taken when the stored strikes show that no half dollar is listed there.
    A question stores a run of neighbouring strikes just as the exchange lists them, so a half dollar inside a run would be there. Where one may
    be missing there is no trade, and the words say that a nearer strike may exist."""
    price, puts, calls, want = MIXED[name]
    r = on_ladder(tmp_path, price, puts, symbol="IWM", calls=calls, written_by="Alpaca /v2/options/contracts")
    assert (r["status"], taken(r)) == (("confirmed", [want]) if want else ("empty", [GAP]))
    assert want or "a nearer strike may exist that is not stored" in GAP


@pytest.mark.parametrize("puts,want", [(IWM_DAY, 205), (IWM_DAY + [204.5], 204.5), ([k for k in IWM_DAY if k != 206], None)], ids=["shown", "listed", "not shown"])
def test_strikes_are_counted_only_where_none_can_be_missing(tmp_path, puts, want):
    """One strike above the money, which is 204 with IWM at 204.02: 205 where 203 to 206 show that no half dollar lies between."""
    r = on_ladder(tmp_path, 204.02, puts, {"type": "atm", "strikes": 1}, "IWM")
    assert (r["status"], taken(r)) == (("confirmed", [want]) if want else ("empty", [GAP]))


@pytest.mark.parametrize("puts,want", [([k for k in IWM_DAY if k != 206], False), (IWM_DAY, True)], ids=["not shown", "shown"])
def test_the_independent_check_counts_strikes_by_itself(tmp_path, monkeypatch, puts, want):
    from strata.engine import selection as SEL
    monkeypatch.setattr(SEL, "_gap_between", lambda *a: None)
    r = on_ladder(tmp_path, 204.02, puts, {"type": "atm", "strikes": 1}, "IWM")
    assert (r["status"], taken(r)) == ("confirmed" if want else "withheld", [205])


def test_symbols_the_application_made_up_show_nothing_of_what_is_listed(tmp_path):
    """Where a provider no longer lists old contracts, the application asks for whole dollars by names it puts together itself. A run of those
    holds no half dollar whatever the exchange listed."""
    made_up = "constructed from the OCC symbol (definition no longer listed)"
    assert taken(on_ladder(tmp_path / "a", 204.43, IWM_DAY, symbol="IWM", written_by=made_up)) == [GAP]
    assert taken(on_ladder(tmp_path / "b", 204.20, IWM_DAY, symbol="IWM", written_by=made_up)) == [204]


@pytest.mark.parametrize("name", THIN)
def test_the_independent_check_knows_the_ladder_by_itself(tmp_path, monkeypatch, name):
    """The engine is made to forget what the exchange lists, and trades the neighbour as it did before: the check must refuse the result."""
    monkeypatch.setattr(SRC, "STRIKE_STEP", {})
    spot, stored, strike, second, _why = THIN[name]
    r = on_ladder(tmp_path, spot, stored, strike, second=second)
    bad = [c for c in r["check"]["checks"] if not c["ok"]]
    assert r["status"] == "withheld" and [c["name"] for c in bad] == ["strikes"], bad
    assert "every whole dollar" in bad[0]["examples"][0]


@pytest.mark.parametrize("name", MIXED)
def test_the_independent_check_judges_a_half_dollar_ladder_by_itself(tmp_path, monkeypatch, name):
    """The engine takes the nearest stored strike whatever the ladder shows: the check must refuse just the trades that needed more."""
    from strata.engine import selection as SEL
    monkeypatch.setattr(SEL, "_in_hole", lambda *a: None)
    price, puts, calls, want = MIXED[name]
    r = on_ladder(tmp_path, price, puts, symbol="IWM", calls=calls, written_by="Alpaca /v2/options/contracts")
    bad = [c["name"] for c in r["check"]["checks"] if not c["ok"]]
    assert (r["status"], bad) == (("confirmed", []) if want else ("withheld", ["strikes"]))


# ============================================================================ A2, A5: a leg named by its delta or by its price
def worth(s: float, k: float, right: str, hours: float = 6.0, vol: float = 0.20) -> tuple[float, float]:
    """(price, size of the delta) of an option without interest or dividends: Black and Scholes, written here for these tests."""
    n = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))  # noqa: E731
    w = vol * math.sqrt(hours / (365 * 24))
    a = math.log(s / k) / w + w / 2
    c = s * n(a) - k * n(a - w)
    return (c, n(a)) if right == "C" else (c - s + k, n(-a))


def cents(k: float, right: str = "P", s: float = 550.0) -> float:
    return max(0.01, round(worth(s, k, right)[0], 2))


def test_the_prices_and_deltas_these_tests_rest_on():
    """SPY at 550.00 at 10:00, six hours before the close, at a volatility of 20%: what each put costs and its delta. Worked out once with
    separate code and written down here. The calls are the same picture mirrored at 550."""
    assert {k: (cents(k), round(worth(550, k, "P")[1], 2)) for k in range(544, 552)} == {
        544: (0.02, 0.02), 545: (0.05, 0.04), 546: (0.11, 0.08), 547: (0.22, 0.15), 548: (0.41, 0.24), 549: (0.72, 0.36), 550: (1.15, 0.5), 551: (1.72, 0.63)}


def by_value(root, strike: dict, stored, silent=(), never=(), right: str = "P", symbol: str = "SPY", at: str = "10:00", price=None, **desc) -> dict:
    """One option sold at 10:00 with the underlying at 550.00. Each strike in `stored` trades at 09:40, at `at` and at 15:00 for what it is worth;
    those in `silent` do not trade at `at`; those in `never` were downloaded and did not trade all day."""
    px = price or (lambda k: cents(k, right))
    prints = [(D, end, k, right, D, px(k)) for k in stored if k not in never for end in ("09:40", at, "15:00") if not (end == at and k in silent)]
    st = fx.build(root, [D], lambda d, i: 550.0, prints, [(D, k, right, D) for k in never], symbol=symbol)
    if desc:
        st.ensure_dataset("testfeed", symbol, "options", "trade", "1m", format="bars", **desc)
    p = fx.plan(symbol=symbol, period=one_day(), legs=[leg(strike, "put" if right == "P" else "call", "sell")], entry={"at": ["10:00"]}, exits={"time": "15:00"})
    return fx.run(st, p, real_audit=True)


DELTA, PRICE = (lambda x: {"type": "delta", "delta": x}), (lambda x: {"type": "premium", "dollars": x})
SILENT = "the chosen contract had not traded in the five minutes before the entry"
FULL = rng(540, 560)
NAMED = {  # the leg, the right, the strikes stored, those silent since 09:40, those that never traded, what must happen
    "a delta of 0.05": (DELTA(.05), "P", FULL, (), (), 545),
    "a delta of 0.05, stored from 547": (DELTA(.05), "P", rng(547, 560), (), (), BEYOND),  # the 547 put (0.15) was sold, and nothing was said
    "a call's delta of 0.05": (DELTA(.05), "C", FULL, (), (), 555),
    "a call's delta of 0.05, stored to 553": (DELTA(.05), "C", rng(540, 553), (), (), BEYOND),
    "a price of 0.05": (PRICE(.05), "P", FULL, (), (), 545),
    "a price of 0.06, stored from 547": (PRICE(.06), "P", rng(547, 560), (), (), BEYOND),
    "a delta of 0.22": (DELTA(.22), "P", FULL, (), (), 548),
    "a delta of 0.22, silent": (DELTA(.22), "P", FULL, (548,), (), SILENT),  # the 547 put (0.15) was sold
    "a delta of 0.22, never traded": (DELTA(.22), "P", FULL, (), (548,), SILENT),
    "a call's delta of 0.22, silent": (DELTA(.22), "C", FULL, (552,), (), SILENT),
    "a price of 0.40, silent": (PRICE(.40), "P", FULL, (548,), (), SILENT),
    "a price of 0.40, two silent": (PRICE(.40), "P", FULL, (548, 549), (), SILENT),
    "a delta of 0.40, silent": (DELTA(.40), "P", FULL, (549,), (), SILENT),  # 0.36; the 550 put (0.50) is the nearest that traded
    "a delta of 0.45, silent": (DELTA(.45), "P", FULL, (550,), (), SILENT),  # 0.50; the 549 put (0.36) is the nearest that traded, on the other side
    "a delta of 0.22 in a hole": (DELTA(.22), "P", rng(540, 546) + rng(549, 560), (), (), GAP),  # 547 and 548 are listed and not stored
    "a call's delta of 0.22 in a hole": (DELTA(.22), "C", rng(540, 551) + rng(554, 560), (), (), GAP),
    "the first strike stored is the right one": (DELTA(.15), "P", rng(547, 560), (), (), 547),
    "strikes on the other side are silent": (DELTA(.22), "P", FULL, (545, 546, 547, 549, 550), (), 548),
    "a hole on the other side": (DELTA(.22), "P", rng(540, 545) + rng(548, 560), (), (), 548),
}


@pytest.mark.parametrize("name", NAMED)
def test_a_delta_or_a_price_never_takes_a_neighbour(tmp_path, name):
    """The leg asks for the contract nearest a delta or a price. Of a contract that has not traded lately neither is known, and of a strike that
    is not stored nothing is. Where such a strike would be nearer than the best one that traded, there is no trade, and the reason says which it was."""
    strike, right, stored, silent, never, want = NAMED[name]
    r = by_value(tmp_path, strike, stored, silent, never, right)
    assert (r["status"], taken(r)) == (("empty" if isinstance(want, str) else "confirmed"), [want])
    assert r["coverage"].get("entries_strike_not_stored", 0) == (want in (GAP, BEYOND))


def test_a_ladder_of_which_nothing_more_is_known_and_a_whole_archive_give_what_they_hold(tmp_path):
    """Of a symbol with $5 strikes the nearest listed strike is the right one, however far its delta is: 545 (0.04) for 0.10. And an archive that
    says it holds every contract holds the right one, also at its end: 547 (0.15) for 0.05."""
    r = by_value(tmp_path / "a", DELTA(.10), rng(535, 565, 5), symbol="XYZ")
    assert (r["status"], taken(r)) == ("confirmed", [545])
    r = by_value(tmp_path / "b", DELTA(.05), rng(547, 560), complete_chain=True)
    assert (r["status"], taken(r)) == ("confirmed", [547])


@pytest.mark.parametrize("name", [n for n, c in NAMED.items() if isinstance(c[-1], str)])
def test_the_independent_check_works_out_the_delta_and_the_price_by_itself(tmp_path, monkeypatch, name):
    """The engine is made to take the nearest contract that traded, as before: the check must find each such trade."""
    from strata.engine import selection as SEL
    monkeypatch.setattr(SEL, "_nearer_without_a_price", lambda *a: "")
    strike, right, stored, silent, never, _want = NAMED[name]
    r = by_value(tmp_path, strike, stored, silent, never, right)
    bad = [c["name"] for c in r["check"]["checks"] if not c["ok"]]
    assert len(r["_trades"]) == 1 and r["status"] == "withheld" and bad == ["strikes"]


def test_the_independent_check_recognises_a_wrong_delta(tmp_path):
    """The 548 put sold at 0.41 has a delta of 0.24. A record that says 0.30, or one checked against a plan that asked for 0.05, is refused."""
    r = by_value(tmp_path, DELTA(.22), FULL)
    st, (t,) = MarketStore(tmp_path / "market"), r["_trades"]
    assert t["legs"][0]["entry_print"] == 0.41 and abs(abs(t["legs"][0]["entry_delta"]) - worth(550, 548, "P")[1]) < 0.002

    def checked(delta: float, trade: dict) -> dict:
        p = fx.plan(period=one_day(), legs=[leg(DELTA(delta), "put", "sell")], entry={"at": ["10:00"]}, exits={"time": "15:00"})
        out = AUDIT.audit(p, [trade], [{"position": p.alternatives()[0].label, "date": D.isoformat(), "minute": 600}], store=st, prices="intraday")
        return next(c for c in out["checks"] if c["name"] == "strikes")
    right = checked(.22, t)
    assert right["ok"] and right["checked"] == 1  # it was "cannot be checked" before
    other = checked(.05, t)
    assert not other["ok"] and "another listed strike was nearer 0.05" in other["examples"][0]
    said_ = checked(.22, {**t, "legs": [{**t["legs"][0], "entry_delta": -0.30}]})
    assert not said_["ok"] and "0.30" in said_["examples"][0] and "0.24" in said_["examples"][0]


@pytest.mark.parametrize("strike", [DELTA(.24), PRICE(.41)], ids=["delta", "price"])
def test_a_traded_contract_the_index_does_not_list_is_a_gap_in_the_data_and_not_a_fault(tmp_path, strike):
    """A download that was cut off after its prices were written leaves them without a row in the index: the contract does not count as
    downloaded. The result is withheld and says what to fetch; nothing is wrong with the trade itself."""
    assert by_value(tmp_path, strike, FULL)["status"] == "confirmed"
    st = MarketStore(tmp_path / "market")
    ip = st.dataset_dir(st.option_dataset("SPY", "trade")) / "index.parquet"
    pl.read_parquet(ip).filter(pl.col("strike") != 548).write_parquet(ip)
    p = fx.plan(period=one_day(), legs=[leg(strike, "put", "sell")], entry={"at": ["10:00"]}, exits={"time": "15:00"})
    r = fx.run(MarketStore(tmp_path / "market"), p, real_audit=True)
    assert r["status"] == "withheld" and taken(r) == [548.0] and r["coverage"]["pairs_missing"] == 1
    assert {c["name"] for c in r["check"]["checks"] if not c["ok"]} == {"coverage"}
    assert "This is a gap in the stored data, not a fault in the plan" in r["notes"][0]


DOWNLOADED = {  # SPY at 500.20 with the calls from 495 to 504 trading; the 505 call is in the store: what is known of it
    "never traded": ([], [(D, 505.0, "C", D)]),
    "first traded at 10:30": ([(D, "10:30", 505.0, "C", D, .02), (D, "15:00", 505.0, "C", D, .01)], []),
}


@pytest.mark.parametrize("strike", [PRICE(.02), DELTA(.02)], ids=["price", "delta"])
@pytest.mark.parametrize("state", DOWNLOADED)
def test_a_contract_that_was_downloaded_is_not_called_never_downloaded(tmp_path, strike, state):
    more, never = DOWNLOADED[state]
    prints = [(D, end, k, "C", D, px) for k in rng(495, 504) for end, px in (("10:00", max(500.2 - k, 0) + 1 / (1 + abs(500.2 - k))), ("15:00", .5))]
    st = fx.build(tmp_path, [D], lambda d, i: 500.2, prints + more, never)
    r = fx.run(st, fx.plan(period=one_day(), legs=[leg(strike, "call")], entry={"at": ["10:00"]}, exits={"time": "15:00"}), real_audit=True)
    assert taken(r) == [SILENT] and r["coverage"].get("entries_strike_not_stored", 0) == 0


@pytest.mark.parametrize("stored,at,why", [(rng(547, 560), "09:55", "no recorded price within five minutes"), ((), "10:00", SILENT)], ids=["all a little too old", "none has traded"])
def test_the_reason_reads_the_strikes_that_were_downloaded_not_those_that_traded(tmp_path, stored, at, why):
    """The puts from 540 to 546 were downloaded and never traded. The others last traded in the minute that ended at 09:55, just too long ago,
    or there are none, and a call is all that trades. The 0.05 delta is the 545 put, which was downloaded."""
    prints = [(D, end, k, "P", D, cents(k)) for k in stored for end in (at, "15:00")] + [(D, end, 550.0, "C", D, 1.15) for end in ("10:00", "15:00")]
    st = fx.build(tmp_path, [D], lambda d, i: 550.0, prints, [(D, k, "P", D) for k in rng(540, 546)])
    r = fx.run(st, fx.plan(period=one_day(), legs=[leg(DELTA(.05), "put", "sell")], entry={"at": ["10:00"]}, exits={"time": "15:00"}), real_audit=True)
    assert taken(r) == [why] and r["coverage"].get("entries_strike_not_stored", 0) == 0


# ============================================================================ A8: a calendar whose later option is silent on the earlier one's last day
FRIDAY, MONDAY = date(2024, 11, 29), date(2024, 12, 2)  # the 28th is Thanksgiving; the exchange closes at 13:00 on the 29th


def calendar_trade(root, far: dict, exits: dict, strikes=(100.0,), near=((D, "10:00", 1.00), (NEXT, "09:35", 0.50), (NEXT, "15:55", 0.50))) -> dict:
    """Sold on Tuesday at 10:00: the 100 call that ends on Wednesday. Bought with it: a call that ends on Monday for each of `strikes`. SPY stands at
    100.00 all along, so the sold call ends worth nothing. `far` gives the later calls' trades: {strike: [(session, minute, price)]}."""
    prints = [(d, at, 100.0, "C", NEXT, px) for d, at, px in near] + [(d, at, k, "C", MONDAY, px) for k in strikes for d, at, px in far[k]]
    silent = [(d, k, "C", MONDAY) for k in strikes for d in (NEXT, FRIDAY, MONDAY)]
    st = fx.build(root, [D, NEXT, FRIDAY, MONDAY], lambda d, i: 100.0, prints, silent)
    legs = [fixed_leg("near", "sell", 100, "C", days=1)] + [fixed_leg(f"far{int(k)}", "buy", k, "C", days=6) for k in strikes]
    return fx.run(st, fx.plan(period=one_day(), legs=legs, entry={"at": ["10:00"], "max_open": 1}, exits=exits), real_audit=True)


SILENT_DAY = {  # the later calls' strikes and trades, what the day makes, the minute at which the last option is sold
    "it trades again two days later": ((100.0,), {100.0: [(D, "10:00", 2.00), (FRIDAY, "09:35", 1.20), (MONDAY, "09:35", 0.40)]}, 20.0, (FRIDAY, "09:35")),
    "one of two is silent": ((100.0, 101.0), {100.0: [(D, "10:00", 2.00), (NEXT, "11:00", 1.50), (FRIDAY, "10:01", 1.20)], 101.0: [(D, "10:00", 1.00), (FRIDAY, "10:03", 0.70)]},
                             -10.0, (FRIDAY, "10:03")),  # +1.00, then 1.20 - 2.00 and 0.70 - 1.00: both wait for the first minute at which both have a price
    "silent on Friday too": ((100.0,), {100.0: [(D, "10:00", 2.00), (MONDAY, "09:35", 0.40)]}, -60.0, (MONDAY, "09:35")),
    "never within five minutes on Friday": ((100.0, 101.0), {100.0: [(D, "10:00", 2.00), (FRIDAY, "10:00", 1.20)], 101.0: [(D, "10:00", 1.00), (FRIDAY, "12:00", 0.70)]},
                                            -10.0, (FRIDAY, "13:00")),  # each traded that day: sold at its close at the last trades
}


@pytest.mark.parametrize("exits", [{"time": "15:30", "on_expiration_day": True}, {"time": "close", "on_expiration_day": True}, {"time": "15:30", "sessions_later": 1}], ids=["15:30", "the close", "one day later"])
@pytest.mark.parametrize("name", SILENT_DAY)
def test_a_calendar_whose_later_option_was_silent_that_day_is_confirmed(tmp_path, name, exits):
    """The position is to be closed on Wednesday. The sold call ends that day and is settled at nothing: +1.00. The bought one does not trade at all that
    day, so it cannot be sold: it is sold at the first minute afterwards at which every option left has a recent price."""
    strikes, far, made, sold = SILENT_DAY[name]
    r = calendar_trade(tmp_path, far, exits, strikes)
    assert r["status"] == "confirmed", [(c["name"], c["examples"]) for c in r["check"]["checks"] if not c["ok"]]
    (t,) = r["_trades"]
    assert round(t["pnl"], 2) == made and t["exit_ts"] == et_epoch(*sold) and t["exit_kind"] == "settlement"
    assert next(c for c in r["check"]["checks"] if c["name"] == "exits")["checked"] == 1


@pytest.mark.parametrize("change,says", [({"exit_ts": et_epoch(FRIDAY, "10:00"), "exit_requested_ts": None}, None), ({"exit_ts": et_epoch(FRIDAY, "10:00")}, "2024-11-29 09:35")], ids=["no decision", "too late"])
def test_the_independent_check_still_finds_a_later_option_sold_at_the_wrong_minute(tmp_path, change, says):
    """The same trade, said to have been sold at 10:00 on Friday, when the bought call had traded at 09:35."""
    strikes, far, _made, _sold = SILENT_DAY["it trades again two days later"]
    r = calendar_trade(tmp_path, far, {"time": "15:30", "on_expiration_day": True}, strikes)
    p = fx.plan(period=one_day(), legs=[fixed_leg("near", "sell", 100, "C", days=1), fixed_leg("far100", "buy", 100, "C", days=6)], entry={"at": ["10:00"], "max_open": 1},
                exits={"time": "15:30", "on_expiration_day": True})
    t = {**r["_trades"][0], **change}
    out = AUDIT.audit(p, [t], [{"position": p.alternatives()[0].label, "date": D.isoformat(), "minute": 600}], store=MarketStore(tmp_path / "market"), prices="intraday")
    c = next(c for c in out["checks"] if c["name"] == "exits")
    assert not c["ok"] and (says is None or says in c["examples"][0])


# ============================================================================ a result stored before: what is said of it (plan/affected.py)
@pytest.fixture
def next_engine(monkeypatch):
    """The corrections above are in the engine from 7.3.0 on: a stored result is judged here as it will be then."""
    monkeypatch.setattr(AF, "current", lambda: "7.3.0")
    AF.clear()
    yield
    AF.clear()


def told(r: dict, st=None, symbol: str = "SPY", **change) -> list[str]:
    """What is said, besides its version, of a result that engine 7.2.4 had stored."""
    rec = json.loads(json.dumps({**{k: v for k, v in r.items() if k != "_raw"}, "symbol": symbol, "engine_version": "7.2.4", **change}, default=str))
    version, *more = AF.engine_reasons(rec, st)
    assert version == "It was calculated by engine 7.2.4; the current engine is 7.3.0."
    return more


@pytest.mark.parametrize("at,who", [("13:15", "1 of its 2 entries was"), ("14:00", "2 of its 2 entries were"), ("09:45", None)], ids=["between the entries", "after both", "before both"])
def test_a_stored_result_is_told_which_entries_used_an_option_asked_for_later(tmp_path, next_engine, at, who):
    """The 549 call bought at 10:00 and at 13:30, on a store that says nothing of the moments. Another store says when it was first asked for."""
    spot = lambda d, i: 548.69  # noqa: E731
    prints = [(D, end, k, "C", D, 2.0) for k in rng(545, 552) for end in ("10:00", "11:00", "13:30", "14:30")]
    p = fx.plan(period=one_day(), legs=[leg({"type": "atm"}, "call")], entry={"at": ["10:00", "13:30"], "max_open": 1}, exits={"after_minutes": 60})
    st = fx.build(tmp_path / "made", [D], spot, prints)
    r = fx.run(st, p)
    assert [t["legs"][0]["strike"] for t in r["_trades"]] == [549.0, 549.0] and told(r, st) == []
    st = fx.build(tmp_path / "dated", [D], spot, [x for x in prints if x[2] != 549.0])
    asked_later(st, [549], et_epoch(D, at))
    AF.clear()
    said_ = told(r, st)
    assert len(said_) == (who is not None)
    if who:
        assert said_[0].startswith(f"{who} on an option that was first downloaded for a later moment of the same day (") and "2024-11-26 at 10:00" in said_[0]
        assert "every figure can change" in said_[0]


@pytest.mark.parametrize("name", NOTED)
def test_a_stored_result_is_told_how_many_entries_used_an_option_whose_moment_is_not_known(tmp_path, next_engine, name):
    """Running it again changes no figure: such an option stays in the choice. But its result said nothing of it."""
    strikes, k, days, doubted = NOTED[name]
    exp = date(2024, 12, 9) if days else D
    st = fx.build(tmp_path, [D], market(543.0), held(strikes, exp))
    r = fx.run(st, fx.plan(period=one_day(), legs=[leg({"type": "fixed", "strike": k}, days=days)], entry={"at": ["10:00"]}, exits={"time": "15:00"}))
    said_ = told(r, st, coverage={})
    assert len(said_) == doubted
    assert not doubted or said_[0].startswith("Its only entry was on an option outside what is usually downloaded for a session") and "no figure changes" in said_[0].lower()
    assert told(r, st) == []  # the result as it is made now says it itself


def test_a_stored_result_with_a_leg_set_by_delta_or_price_may_differ_now(tmp_path, next_engine):
    may = "May be affected: a leg set by its delta or its price took the nearest strike that had a recent price"
    for i, strike in enumerate((DELTA(.05), PRICE(.05))):
        r = by_value(tmp_path / str(i), strike, FULL)
        (said_,) = told(r, MarketStore(tmp_path / str(i) / "market"))
        assert said_.startswith(may) and "every figure can change" in said_
        assert told(r, MarketStore(tmp_path / str(i) / "market"), prices={"used": "end_of_day"}) == []  # there every strike has a quote
        assert told({**r, "_trades": []}, MarketStore(tmp_path / str(i) / "market")) == []
    r = by_value(tmp_path / "atm", ATM, FULL)
    assert r["_trades"] and told(r, MarketStore(tmp_path / "atm" / "market")) == []


@pytest.mark.parametrize("name", IMPOSSIBLE)
def test_a_stored_trade_at_a_price_no_order_could_have_had_is_named(tmp_path, monkeypatch, next_engine, name):
    monkeypatch.setattr("strata.engine.engine.outside_its_value", lambda *a, **k: "")  # as the engine before, which did not look
    r = at_prices(tmp_path, IMPOSSIBLE[name], days=(D, NEXT), later={NEXT: [x[3] for x in POSSIBLE["a credit just under the width"]]} if name == "a credit above the width" else None)
    (said_,) = told(r, MarketStore(tmp_path / "market"))
    who = "1 of its 2 entries was" if name == "a credit above the width" else "2 of its 2 entries were"  # 5.40 less 0.50 on the second day: it could lose 0.10
    assert said_.startswith(f"{who} made at prices no order could have had (") and "2024-11-26 at 10:00" in said_ and "every figure can change" in said_


@pytest.mark.parametrize("name", POSSIBLE)
def test_a_stored_trade_at_a_price_that_could_be_had_is_left_alone(tmp_path, next_engine, name):
    r = at_prices(tmp_path, POSSIBLE[name], size={"type": "contracts", "value": 3})
    assert len(r["_trades"]) == 1 and told(r, MarketStore(tmp_path / "market")) == []


@pytest.mark.parametrize("credit,size,named", [(4.99, {"type": "risk_dollars", "value": 1000}, True), (4.98, {"type": "risk_dollars", "value": 1000}, False),
                                               (4.99, {"type": "contracts", "value": 1000}, False), (-0.01, {"type": "premium_dollars", "value": 1000}, True)],
                         ids=["a cent at risk", "two cents at risk", "a fixed size", "a cent paid"])
def test_a_stored_trade_sized_from_almost_nothing_is_named(tmp_path, monkeypatch, next_engine, credit, size, named):
    """1,000 units, because one had $1 at risk (or cost $1): less than a cent on each of the 200 shares its two contracts cover."""
    monkeypatch.setattr("strata.engine.rules.RuleStrategy._too_thin", staticmethod(lambda *a: ""))
    legs = [("sell", 545, "P", round(credit + .5, 2)), ("buy", 540, "P", 0.50)] if credit > 0 else [("buy", 545, "P", 0.51), ("sell", 540, "P", 0.50)]
    r = at_prices(tmp_path, legs, size=size)
    assert r["_trades"][0]["units"] == (500 if credit == 4.98 else 1000)
    said_ = told(r, MarketStore(tmp_path / "market"))
    assert len(said_) == named and (not named or said_[0].startswith("Its only entry was sized from almost nothing at risk (on 2024-11-26 at 10:00)"))


@pytest.mark.parametrize("name", THIN)
def test_a_stored_trade_that_took_the_neighbour_of_a_listed_strike_is_named(tmp_path, monkeypatch, next_engine, name):
    """Told from the record alone: the strike the plan asked for, or the price it named, and the strike that was traded."""
    spot, stored, strike, second, _why = THIN[name]
    with monkeypatch.context() as before:
        before.setattr(SRC, "STRIKE_STEP", {})
        r = on_ladder(tmp_path, spot, stored, strike, second=second)
    got = taken(r)[-1]
    (said_,) = told(r, MarketStore(tmp_path / "market"))
    assert said_.startswith("Its only entry was on a strike although a nearer one was listed") and "SPY lists every whole dollar" in said_ and f"traded {got:g}" in said_
    assert "every figure can change" in said_ and said_ in told(r)


@pytest.mark.parametrize("name", WHOLE)
def test_a_stored_trade_at_the_strike_asked_for_is_left_alone(tmp_path, next_engine, name):
    symbol, days, spot, stored, strike, second, _want = WHOLE[name]
    r = on_ladder(tmp_path, spot, stored, strike, symbol, days, second=second)
    assert len(r["_trades"]) == 1 and told(r, MarketStore(tmp_path / "market"), symbol) == []


NEAR = {  # the symbol, the price, the puts stored, what the engine before did, whether the engine now may do something else
    "refused beside half dollars": ("IWM", 204.43, IWM_DAY, GAP, True),  # 204 is taken now: the stored strikes show that 204.50 is not listed
    "taken beside a half dollar": ("IWM", 204.43, rng(200, 208) + [202.5], 204, True),  # the half dollars may be listed there
    "taken, a quarter away": ("IWM", 204.20, rng(200, 208) + [202.5], 204, False),  # nothing can be nearer
    "taken among whole dollars": ("IWM", 204.43, rng(200, 208), 204, False),
    "refused among whole dollars": ("SPY", 548.69, rng(540, 546) + rng(552, 556), GAP, False),  # it is refused now too
    "refused, a symbol of which nothing is known": ("XYZ", 548.69, rng(540, 546) + rng(552, 556), GAP, False),
}


@pytest.mark.parametrize("name", NEAR)
def test_a_stored_result_beside_half_dollar_strikes_may_differ_now(tmp_path, monkeypatch, next_engine, name):
    symbol, price, puts, was, may = NEAR[name]
    with monkeypatch.context() as before:
        before.setattr(SRC, "STRIKE_STEP", {})
        r = on_ladder(tmp_path, price, puts, symbol=symbol)
    assert taken(r) == [was]
    said_ = told(r, MarketStore(tmp_path / "market"), symbol)
    assert len(said_) == may and (not may or said_[0].startswith("May be affected: near the price of SPY, QQQ and IWM every whole dollar now counts as listed"))


@pytest.mark.parametrize("name", SILENT_DAY)
def test_a_calendar_withheld_for_its_silent_day_is_told_that_it_can_be_confirmed(tmp_path, next_engine, name):
    strikes, far, _made, _sold = SILENT_DAY[name]
    r = calendar_trade(tmp_path, far, {"time": "15:30", "on_expiration_day": True}, strikes)
    st, failed = MarketStore(tmp_path / "market"), {"agree": False, "checks": [{"name": "entries", "ok": True}, {"name": "exits", "ok": False, "examples": ["trade 1 (time_exit, settlement): closed late"]}]}
    (said_,) = told(r, st, status="withheld", check=failed)
    assert said_.startswith("It was withheld because") and "can confirm it" in said_
    assert told(r, st) == []  # a confirmed one has nothing to gain
    # withheld for something else: this correction is not named, only that both calculations have been corrected since
    assert told(r, st, status="withheld", check={"agree": False, "checks": [{"name": "exits", "ok": True}, {"name": "profit", "ok": False}]}) == [AF.CHECK_CORRECTED]
    same_day = [{**t, "exit_time": "2024-11-27T16:00:00-05:00"} for t in r["_trades"]]
    assert told({**r, "_trades": same_day}, st, status="withheld", check=failed) == [AF.CHECK_CORRECTED]


@pytest.mark.parametrize("why,strike,may", [
    ("no strike near enough", {"type": "atm", "points": 5}, True), ("no strike near enough", {"type": "atm"}, True),  # "no calls for that day are stored" was put so too
    ("no contract with that expiration", {"type": "from_leg", "leg": "p", "strikes": 1}, True), ("no contract with that expiration", {"type": "atm"}, False),
    (SILENT, {"type": "atm", "points": 5}, False)])
def test_a_stored_result_whose_skipped_entries_may_be_named_wrongly_is_told_so(next_engine, why, strike, may):
    legs = [leg({"type": "atm"})] + ([leg(strike, id_="q", days=1)] if strike["type"] == "from_leg" else [])
    legs[-1] = {**legs[-1], "strike": strike}
    r = {"kind": "backtest", "status": "empty", "plan": {"kind": "backtest", "legs": legs}, "prices": {"used": "intraday"}, "_trades": [], "entries": {"skipped": [{"reason": why, "count": 3}]}}
    said_ = told(r)
    assert len(said_) == may
    assert not may or said_[0].startswith("May be affected: ") and "3 of its skipped entries" in said_[0] and "No figure changes" in said_[0]


def test_a_stored_result_with_an_open_position_is_told_that_its_headline_does_not_say_it(tmp_path, next_engine):
    r = W.silent_after(tmp_path, W.every(W.MON, 100.0, "C", W.EXPIRY, 3.00, "09:35", "15:55"), W.MON, W.MON)
    st = MarketStore(tmp_path / "market")
    (said_,) = told(r, st, headline="SPY, 2024-11-18 to 2024-11-18: no trade: its only entry moment was skipped.")
    assert said_.startswith("1 position was opened and has no exit price") and "No figure changes" in said_
    assert told(r, st) == []  # the headline as it is made now says it


@pytest.mark.parametrize("name", [None, "nothing", "quarters, the last in December"])
def test_a_stored_result_that_counts_no_dividend_is_told_when_the_store_cannot_know(tmp_path, next_engine, name):
    """Shares held overnight on 25 and 27 March 2024. The result said that no dividend was left out, whatever the store held."""
    st = W.T.make_store(tmp_path / "m")
    actions = W.STORED[name][0] if name else W.paid(*W.QUARTERS, "2024-03-15")
    if actions is not None:
        st.write_corporate_actions("SPY", actions)
    r = W.covered_call(st)
    none = {"counted_in_figures": False, "trades": 0, "ex_dates": 0, "dollars": 0.0, "examples": []}
    for stated in (none, None):
        said_ = [s for s in told(r, st, dividends_left_out=stated) if "ividend" in s]
        assert len(said_) == (name is not None) and (not name or said_[0].startswith("It held shares overnight") and "No figure changes" in said_[0])
    assert not [s for s in told(r, st) if "ividend" in s]  # the result as it is made now says it itself


def marked(w: World) -> dict:
    """A 10:00 result of the day as it would be stored, with the marks of its data."""
    from strata.config import ENGINE_VERSION
    AF.clear()
    plan = fx.plan(period=one_day(), legs=[leg({"type": "atm"})], entry={"at": ["10:00"]}, exits={"time": "15:00"})
    rec = {**fx.run(w.store, plan, real_audit=True), "symbol": "SPY", "engine_version": ENGINE_VERSION, "created": datetime.now(timezone.utc).isoformat()}
    return {**rec, "period_data": AF.period_data(rec, w.store)}


@pytest.mark.parametrize("change", ["strikes known earlier in the day", "a contract that never traded"])
def test_a_result_is_out_of_date_when_only_the_list_of_contracts_changed(tmp_path, monkeypatch, change):
    """No price is downloaded, and yet the plan has other strikes to choose from. The same contracts asked for again are no change."""
    w = World(tmp_path, monkeypatch, 545.0)
    w.band()
    w.question("13:15", 545.0)
    rec = marked(w)
    w.band()
    w.question("13:15", 545.0)
    AF.clear()
    assert AF.stale(rec, w.store) is None and AF.same_data(rec, w.store) is True
    if change.startswith("strikes"):
        w.question("09:45", 545.0)
    else:
        w.store.write_option_bars("SPY", "testfeed", pl.DataFrame(schema=TRADE_SCHEMA), [
            {"date": D, "occ": SRC.occ_symbol("SPY", D, "P", 545.5), "expiration": D, "strike": 545.5, "right": "P", "bars": 0, "status": "empty", "asked_ts": 0}])
        w.store.rebuild_manifest("SPY")
    AF.clear()
    old = AF.stale(rec, w.store)
    assert old["level"] == "data" and old["reasons"] == ["The stored option prices of SPY in November 2024 are not what they were when this was calculated."]
    assert AF.same_data(rec, w.store) is False


def test_a_moment_that_is_recorded_only_now_marks_no_result(tmp_path, monkeypatch):
    """A store of before 7.3.0 whose usual download is asked for again: its contracts are now known by the open. They counted before too."""
    w = World(tmp_path, monkeypatch, 545.0)
    w.band()
    v13_index(w.store)
    w.store.rebuild_manifest("SPY")
    rec, key = marked(w), w.store.option_dataset("SPY", "trade")
    was = w.store.head(key)["version"]
    w.band()
    AF.clear()
    assert w.store.head(key)["version"] != was and set(w.asked().values()) == {0}
    assert AF.stale(rec, w.store) is None and AF.same_data(rec, w.store) is True


def test_a_correction_of_words_alone_is_never_said_to_change_a_figure():
    """Where the list of corrections says what each one changes, these say so (`changes`, 7.3.0)."""
    by = {f.key: f for f in AF.FIXES if f.key.startswith("options-")}
    assert {f.fixed_in for f in by.values()} == {"7.3.0"} and {f.kinds for f in by.values()} == {("backtest",)}
    words = {"options-A1-not-dated", "options-A6", "options-A7", "options-A11", "options-shares-end-with-options"}
    assert {k for k, f in by.items() if "no figure changes" in f.sentence.lower()} == words
    again = {"options-A8", "options-crossed-quote", "options-half-day-close"}   # withheld before, and a new run can confirm it
    assert {getattr(by[k], "changes", "report") for k in words} == {"report"} and {getattr(by[k], "changes", "recheck") for k in again} == {"recheck"}
    assert {getattr(f, "changes", "figures") for k, f in by.items() if k not in words | again} == {"figures"}
