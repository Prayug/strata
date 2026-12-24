"""The independent audit (strata.plan.audit) against engine 7.1.0's records: the written convention's sections 1 to 6.

A tiny store: SPY flat at 640, the listed strikes 635 to 645 of a same-day and a Friday expiration, every listed contract trading
every minute unless a test cuts holes in its bars (a contract with no bar at all on a session is in the index as "empty"). `_rec`
writes a 7.1.0 trade record from what the store holds, for a fill minute and an exit kind that the TEST states (the expected
answer is written in each test, not worked out by a second copy of the rules). Every case is shown passing when the record is
right and failing when one thing in it is wrong.
"""
from __future__ import annotations

import copy
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.plan import audit as A

NY = ZoneInfo("America/New_York")
D1, D2, D3, FRI = date(2025, 9, 2), date(2025, 9, 3), date(2025, 9, 4), date(2025, 9, 5)  # Tuesday to Friday
EC = date(2025, 11, 28)  # the day after Thanksgiving: the session closes at 13:00
STRIKES = [float(k) for k in range(635, 646)]
SPOT = 640.0
COST = {"commission_per_contract": 0.7, "slippage_percent": 3.0, "slippage_dollars": 0.0}


def _ts(d: date, minute: int) -> int:
    return int(datetime(d.year, d.month, d.day, minute // 60, minute % 60, tzinfo=NY).timestamp())


def _close(d: date) -> int:
    c = cal.session_close_time(d)
    return c.hour * 60 + c.minute


def px(d: date, k: float, r: str, b: int) -> float:
    """The close of the bar that STARTS at minute b: a different price nearly every minute, so a wrong bar shows. A call costs a cent less
    at each higher strike and a put a cent more (V14: until then a call cost more at the higher strike, so the spread below was opened at
    a price that could not lose, which the audit now refuses)."""
    return round(1.0 + ((b * 7 + d.day + (int(k) if r == "P" else -int(k))) % 37) / 100 + (0.5 if r == "P" else 0.0), 2)


class Store:
    """days: sessions stored; exps: {session: [expirations]}; holes: {(d, exp, k, r): set of bar start minutes removed, or "all"};
    unindexed: pairs left out of the index; partial: sessions marked as stored in part."""

    def __init__(self, days=(D1, D2, D3, FRI), exps=None, holes=None, unindexed=(), partial=()):
        self.days = list(days)
        self.exps = exps or {d: sorted({d, FRI}) if d <= FRI else [d] for d in self.days}
        self.holes = holes or {}
        self.unindexed = set(unindexed)
        self.partial = set(partial)

    def bars_of(self, d, e, k, r) -> dict[int, float]:
        h = self.holes.get((d, e, k, r), set())
        if h == "all":
            return {}
        return {b: px(d, k, r, b) for b in range(570, _close(d)) if b not in h}

    # the store interface the audit reads
    def read_bars(self, sym, res, start=None, end=None, provider=None, with_provider=False):
        rows = [(datetime.fromtimestamp(_ts(d, m), tz=timezone.utc), SPOT, SPOT, SPOT, SPOT, 1000.0) for d in self.days for m in range(570, _close(d))]
        return pl.DataFrame(rows, schema={"ts": pl.Datetime("us", "UTC"), "open": pl.Float64, "high": pl.Float64, "low": pl.Float64,
                                          "close": pl.Float64, "volume": pl.Float64}, orient="row")

    def official_closes(self, sym, start=None, end=None):
        return pl.DataFrame({"date": self.days, "close": [SPOT] * len(self.days)})

    def option_bar_index(self, sym, provider=None, dataset=None):
        rows = []
        for d in self.days:
            for e in self.exps[d]:
                for k in STRIKES:
                    for r in ("C", "P"):
                        if (d, e, k, r) in self.unindexed:
                            continue
                        n = len(self.bars_of(d, e, k, r))
                        rows.append((d, f"SPY{e:%y%m%d}{r}{int(k * 1000):08d}", e, k, r, n, "ok" if n else "empty"))
        return pl.DataFrame(rows, schema={"date": pl.Date, "occ": pl.String, "expiration": pl.Date, "strike": pl.Float64, "right": pl.String,
                                          "bars": pl.Int32, "status": pl.String}, orient="row")

    def read_option_bars(self, sym, d, provider=None, dataset=None, columns=None, where=None):
        if d not in self.days:
            return None
        rows = [(datetime.fromtimestamp(_ts(d, b), tz=timezone.utc), e, k, r, c)
                for e in self.exps[d] for k in STRIKES for r in ("C", "P") for b, c in self.bars_of(d, e, k, r).items()]
        return pl.DataFrame(rows, schema={"ts": pl.Datetime("us", "UTC"), "expiration": pl.Date, "strike": pl.Float64, "right": pl.String,
                                          "close": pl.Float64}, orient="row")

    def option_dataset(self, sym, obs="quote", provider=None, res=None):
        return "trade-bars"

    def session_states(self, key):
        return {d.isoformat(): {"status": "partial"} for d in self.partial}


def worse(p: float, side: int) -> float:
    return max(0.0, p * (1 + side * 3.0 / 100))


def _recent_bar(st: Store, d, e, k, r, m):
    bars = st.bars_of(d, e, k, r)
    for b in range(m - 1, m - 7, -1):
        if b in bars:
            return b, bars[b]
    return None


def _last_bar(st: Store, d, e, k, r):
    bars = st.bars_of(d, e, k, r)
    b = max(x for x in bars if x + 1 <= _close(d))
    return b, bars[b]


ONE = (("c", "buy", "C", 640.0, 1, D1),)
WEEK = (("c", "buy", "C", 640.0, 1, FRI),)


def _rec(st: Store, legs=ONE, d=D1, entry=600, T=(D1, 900), fill=(D1, 900), kind="on_time", how="b", tid=1, reason="time_exit",
         flags=(), strategy="the position"):
    """A 7.1.0 record. how: "b" (each leg at its last bar at most 300 s old at the fill minute), "c" (each leg at its last bar of the
    fill session), "settle" (each leg settled against the official close), "none" (an unresolved position: no exit)."""
    out, cin, cout, comm, slip = [], 0.0, 0.0, 0.0, 0.0
    e_ts = _ts(d, entry)
    fd, fm = fill if fill else (None, None)
    x_ts = _ts(fd, fm) if fill else None
    for lid, side, r, k, q, exp in legs:
        sg = 1 if side == "buy" else -1
        b_in, p_in = _recent_bar(st, d, exp, k, r, entry)
        f_in = worse(p_in, sg)
        leg = {"id": lid, "kind": "option", "right": r, "strike": k, "expiration": exp.isoformat(), "ratio": sg * q, "contracts": q,
               "side": side, "multiplier": 100.0, "price_source": "trade_print", "entry_print": p_in, "entry_price": f_in, "entry_mid": p_in,
               "entry_print_ts": _ts(d, b_in + 1), "entry_print_age_seconds": e_ts - _ts(d, b_in + 1), "entry_delta": 0.5}
        cin -= sg * q * 100 * f_in
        comm += 0.7 * q
        slip += abs(f_in - p_in) * q * 100
        if how == "none":
            leg.update(exit_print=None, exit_price=None, exit_mid=None, exit_ts=None, exit_reason=None, exit_print_ts=None, exit_print_age_seconds=None)
        elif how == "settle":
            v = max(SPOT - k, 0.0) if r == "C" else max(k - SPOT, 0.0)
            leg.update(exit_print=None, exit_price=v, exit_mid=v, exit_ts=x_ts, exit_reason="expired_worthless" if v < 0.01 else "cash_settled",
                       exit_print_ts=None, exit_print_age_seconds=None, exit_basis="expiration_value")
            cout += sg * q * 100 * v
        else:
            b_out, p_out = _recent_bar(st, fd, exp, k, r, fm) if how == "b" else _last_bar(st, fd, exp, k, r)
            f_out = worse(p_out, -sg)
            leg.update(exit_print=p_out, exit_price=f_out, exit_mid=p_out, exit_ts=x_ts, exit_reason=reason,
                       exit_print_ts=_ts(fd, b_out + 1), exit_print_age_seconds=x_ts - _ts(fd, b_out + 1))
            cout += sg * q * 100 * f_out
            comm += 0.7 * q
            slip += abs(f_out - p_out) * q * 100
        out.append(leg)
    opt = [(l["right"] == "C", l["strike"], l["ratio"], 100.0) for l in out]
    ml = A.max_loss_per_unit(opt, 0.0, cin)
    T_ts = _ts(*T) if T else None
    rec = {"id": tid, "strategy": strategy, "symbol": "SPY", "units": 1, "signal_ts": e_ts, "entry_ts": e_ts, "fill_delay_seconds": 0,
           "exit_signal_ts": T_ts, "entry_date": d.isoformat(), "entry_minute": entry, "entry_cash": cin, "commissions": comm, "slippage": slip,
           "max_loss": None if ml is None else ml, "credit": cin > 0, "entry_spot": SPOT, "flags": ["trade_based_fill", *flags], "legs": out,
           "exit_kind": "unavailable" if how == "none" else kind, "exit_requested_ts": T_ts,
           "exit_reason": None if how == "none" else ("expiration" if how == "settle" else reason)}
    if how == "none":
        rec.update(exit_ts=None, exit_time=None, exit_cash=None, pnl=None, gross_pnl=None, exit_sessions_late=None)
    else:
        rec.update(exit_ts=x_ts, exit_time=_ny_iso(x_ts), exit_cash=cout, pnl=cin + cout - comm, gross_pnl=cin + cout,
                   exit_sessions_late=(len(cal.trading_days(T[0], fd)) - 1) if T else None)  # null with no exit decided (R4)
    return rec


def _ny_iso(ts):
    return datetime.fromtimestamp(ts, tz=NY).isoformat()


def _plan(exp=None, exits=None, at="10:00", **kw):
    p = {"kind": "backtest", "symbol": "SPY", "legs": [{"id": "c", "side": "buy", "right": "call", "quantity": 1, "strike": {"type": "atm"},
                                                         "expiration": exp or {"days": 0}}],
         "entry": {"at": [at]}, "exits": exits or {"time": "15:00"}, "size": {"type": "contracts", "value": 1}, "costs": dict(COST)}
    p.update(kw)
    return p


WEEK_PLAN = {"weekday": "fri"}


def _moments(days=(D1,), minute=600):
    return [{"position": "the position", "date": d.isoformat(), "minute": minute} for d in days]


def _run(plan, trades, st, moments=None, unresolved=None, coverage=None):
    return A.audit(plan, trades, _moments() if moments is None else moments, st, prices="intraday", unresolved=unresolved, coverage=coverage)


def _check(res, name):
    return next(c for c in res["checks"] if c["name"] == name)


def _bad(res):
    return [(c["name"], c["examples"]) for c in res["checks"] if not c["ok"]]


# ----------------------------------------------------------------------------- the baseline
def test_an_on_time_exit_recorded_as_such_passes_every_check():
    st = Store()
    res = _run(_plan(), [_rec(st)], st, unresolved=[])
    assert res["ok"], _bad(res)
    assert [c["name"] for c in res["checks"]][:2] == ["coverage", "entries"] and res["checks"][-2]["name"] == "unresolved"
    assert _check(res, "exits")["checked"] == 1 and _check(res, "coverage")["checked"] == 1
    assert res["summary"]["exit_kinds"] == {"on_time": 1, "older_trade": 0, "delayed": 0, "settlement": 0, "unavailable": 0}


# ----------------------------------------------------------------------------- section 3: the five kinds
def _gap(minutes, d=D1, exp=D1, k=640.0, r="C"):
    return {(d, exp, k, r): set(minutes)}


def test_a_price_120_seconds_old_is_an_older_trade_and_fails_when_recorded_on_time():
    st = Store(holes=_gap({898, 899}))  # at 15:00 the last bar ended 14:58: 120 seconds old
    good = _rec(st, kind="older_trade")
    assert good["legs"][0]["exit_print_age_seconds"] == 120
    res = _run(_plan(), [good], st)
    assert res["ok"], _bad(res)
    lie = _rec(st, kind="older_trade")
    lie["exit_kind"] = "on_time"
    c = _check(_run(_plan(), [lie], st), "exits")
    assert not c["ok"] and "recorded as on time, but a leg's price was 120 seconds old" in c["examples"][0]
    # the record hides the age too (age 0, print time 15:00): the stored bars still show it
    lie["legs"][0].update(exit_print_ts=_ts(D1, 900), exit_print_age_seconds=0)
    c = _check(_run(_plan(), [lie], st), "exits")
    assert not c["ok"] and "recorded as on_time, but the stored bars make it older_trade" in c["examples"][0], c


def test_a_delayed_exit_passes_when_labelled_and_earliest_and_fails_labelled_on_time():
    st = Store(holes=_gap(range(890, 906)))  # no bar starts 14:50 to 15:05: the first recent price is at 15:07 (bar 15:06)
    good = _rec(st, fill=(D1, 907), kind="delayed")
    res = _run(_plan(), [good], st)
    assert res["ok"], _bad(res)
    assert "1 delayed" in _check(res, "late_exits")["detail"]
    lie = copy.deepcopy(good)
    lie["exit_kind"] = "on_time"
    res = _run(_plan(), [lie], st)
    assert not _check(res, "exits")["ok"] and not _check(res, "late_exits")["ok"]
    assert "labelled on time" in _check(res, "late_exits")["examples"][0]
    assert "not closed at the minute its exit was decided" in _check(res, "exits")["examples"][0]


def test_a_delayed_exit_that_skipped_an_earlier_qualifying_minute_fails():
    st = Store(holes=_gap(range(890, 906)))
    skipped = _rec(st, fill=(D1, 915), kind="delayed")  # 15:15, but 15:07 already had a recent price
    c = _check(_run(_plan(), [skipped], st), "exits")
    assert not c["ok"] and "the earliest minute the rules allow is 2025-09-02 15:07" in c["examples"][0], c
    # and a fill at the decision itself, with an old price beyond 300 seconds, is no exit the rules allow
    stale = _rec(st, fill=(D1, 907), kind="delayed")
    stale.update(exit_ts=_ts(D1, 900), exit_kind="older_trade")
    stale["legs"][0].update(exit_ts=_ts(D1, 900), exit_print_ts=_ts(D1, 890), exit_print_age_seconds=600, exit_print=px(D1, 640.0, "C", 889))
    assert not _check(_run(_plan(), [stale], st), "exits")["ok"]


def test_a_close_of_session_exit_at_the_last_trades_passes_and_fails_when_mislabelled():
    # rule c on a session that is NOT the leg's last (decided D1 15:00, the leg expires Friday): the contract stops trading at
    # 14:00, so there is no recent price from 15:00 on and the position is closed at D1's close from the leg's last trade.
    # (Before amendment A1 this test used a same-day leg; on its last session that is now a settlement, see the A1 tests below.)
    st = Store(holes=_gap(range(840, 960), exp=FRI))
    plan = _plan(exp=WEEK_PLAN)
    good = _rec(st, legs=WEEK, fill=(D1, 960), kind="older_trade", how="c")
    assert good["legs"][0]["exit_print_ts"] == _ts(D1, 840)
    res = _run(plan, [good], st)
    assert res["ok"], _bad(res)
    for other in ("delayed", "settlement", "on_time"):
        wrong = copy.deepcopy(good)
        wrong["exit_kind"] = other
        c = _check(_run(plan, [wrong], st), "exits")
        assert not c["ok"] and f"recorded as {other}, but the stored bars make it older_trade" in c["examples"][0], (other, c)
    # and a settlement of the leg instead, labelled so: rule c was available on D1, so it fails too
    settled = _rec(st, legs=WEEK, fill=(D1, 960), kind="settlement", how="settle")
    c = _check(_run(plan, [settled], st), "exits")
    assert not c["ok"] and "recorded as settlement, but the stored bars make it older_trade" in str(c["examples"]), c


def test_an_exit_carried_to_the_next_session_is_delayed_with_its_sessions_late():
    # decided D2 15:00 (one session after the entry); the contract has no trade at all on D2, so the exit waits for D3's first bar
    st = Store(holes={(D2, FRI, 640.0, "C"): "all"})
    plan = _plan(exp=WEEK_PLAN, exits={"time": "15:00", "sessions_later": 1})
    good = _rec(st, legs=WEEK, T=(D2, 900), fill=(D3, 571), kind="delayed")
    assert good["exit_sessions_late"] == 1
    res = _run(plan, [good], st)
    assert res["ok"], _bad(res)
    off = copy.deepcopy(good)
    off["exit_sessions_late"] = 0
    assert "exit_sessions_late 0 recorded; 1 sessions lie between" in _check(_run(plan, [off], st), "exits")["examples"][0]


def test_a_settlement_after_a_decided_exit_passes_only_when_no_minute_qualified():
    plan = _plan(exp=WEEK_PLAN, exits={"time": "15:00", "sessions_later": 3})  # decided Friday 15:00, the expiration day
    quiet = Store(holes={(FRI, FRI, 640.0, "C"): "all"})  # no trade at all on Friday: nothing can close it, it is settled
    t = _rec(quiet, legs=WEEK, T=(FRI, 900), fill=(FRI, 960), kind="settlement", how="settle")
    res = _run(plan, [t], quiet)
    assert res["ok"], _bad(res)
    # Changed by amendment A1 (this test used to assert the opposite): where Friday had trades until 14:00, the leg's last
    # trades of its LAST session are not an exit, so the same settlement still passes (more in the A1 tests below)
    traded = Store(holes={(FRI, FRI, 640.0, "C"): set(range(840, 960))})
    res = _run(plan, [t], traded)
    assert res["ok"], _bad(res)


# ----------------------------------------------------------------------------- amendment A1: a waiting exit on a leg's LAST session
A1_PLAN = _plan(exp=WEEK_PLAN, exits={"time": "15:00", "sessions_later": 3})  # entered D1, decided Friday 15:00, the expiration day
A1_STORE = Store(holes={(FRI, FRI, 640.0, "C"): set(range(840, 960))})  # Friday: the leg traded until 14:00, none from 15:00 on


def test_a1_a_settlement_after_a_decided_exit_on_the_legs_last_session_passes():
    # (a) the real case of the amendment: the leg traded earlier that session but not from T to the close; it is settled
    t = _rec(A1_STORE, legs=WEEK, T=(FRI, 900), fill=(FRI, 960), kind="settlement", reason="custom_exit", how="settle",
             flags=("deferred_exit", "settled_after_deferred_exit"))
    t["exit_reason"] = "custom_exit"  # the trade keeps the rule that decided the exit; the leg carries its settlement
    assert t["legs"][0]["exit_basis"] == "expiration_value" and t["legs"][0]["exit_print_ts"] is None and t["exit_sessions_late"] == 0
    res = _run(A1_PLAN, [t], A1_STORE)
    assert res["ok"], _bad(res)
    assert res["summary"]["exit_kinds"]["settlement"] == 1
    # the detail shown to people states the order in plain words
    d = _check(res, "exits")["detail"]
    assert "on a leg's last session its last trades are never an exit, so that leg is settled at its expiration" in d, d
    # a spread of one expiration, decided on an EARLIER session: Thursday 15:00, the 641 call has no trade at all on Thursday
    # (rule c not available there), so the exit is carried to Friday, the legs' last session. There each leg traded, but never
    # both within 300 seconds of one minute (640 only 09:30 to 09:31, 641 only 15:00 to 15:01): before A1 that was the close at
    # the last trades (delayed); now both legs are settled, one session late
    plan = _plan(exp=WEEK_PLAN, exits={"time": "15:00", "sessions_later": 2})
    plan["legs"] = [{"id": "l", "side": "buy", "right": "call", "quantity": 1, "strike": {"type": "atm"}, "expiration": WEEK_PLAN},
                    {"id": "s", "side": "sell", "right": "call", "quantity": 1, "strike": {"type": "atm", "strikes": 1}, "expiration": WEEK_PLAN}]
    legs = (("l", "buy", "C", 640.0, 1, FRI), ("s", "sell", "C", 641.0, 1, FRI))
    st = Store(holes={(D3, FRI, 641.0, "C"): "all", (FRI, FRI, 640.0, "C"): set(range(571, 960)),
                      (FRI, FRI, 641.0, "C"): set(range(570, 960)) - {900}})
    late = _rec(st, legs=legs, T=(D3, 900), fill=(FRI, 960), kind="settlement", how="settle")
    assert late["exit_sessions_late"] == 1
    res = _run(plan, [late], st)
    assert res["ok"], _bad(res)
    old_reading = _rec(st, legs=legs, T=(D3, 900), fill=(FRI, 960), kind="delayed", how="c")
    c = _check(_run(plan, [old_reading], st), "exits")
    assert not c["ok"] and "recorded as delayed, but the stored bars make it settlement" in c["examples"][0], c


def test_a1_an_older_trade_at_the_close_of_the_legs_last_session_fails():
    # (b) the same bars, the record closing the leg at the close from its last trade of the session (the reading before A1)
    t = _rec(A1_STORE, legs=WEEK, T=(FRI, 900), fill=(FRI, 960), kind="older_trade", how="c", reason="custom_exit")
    assert t["legs"][0]["exit_print_ts"] == _ts(FRI, 840)  # the bar 13:59 to 14:00, its last trade of the session
    res = _run(A1_PLAN, [t], A1_STORE)
    c = _check(res, "exits")
    assert not c["ok"] and c["failed"] == 1, c
    assert "recorded as older_trade, but the stored bars make it settlement" in c["examples"][0], c
    assert "its last trades of the session are not an exit" in c["examples"][0], c
    assert "exits" in [n for n, _ in _bad(res)]
    # labelled delayed instead, it fails the same way
    t["exit_kind"] = "delayed"
    c = _check(_run(A1_PLAN, [t], A1_STORE), "exits")
    assert not c["ok"] and "the stored bars make it settlement" in str(c["examples"]), c


def test_a1_a_settlement_where_a_minute_from_the_decision_qualified_fails():
    # (c) a minute from T to the close had a recent price for every leg: the exit is made there (a or b), not settled
    t = _rec(A1_STORE, legs=WEEK, T=(FRI, 900), fill=(FRI, 960), kind="settlement", how="settle")
    at_t = Store()  # the leg trades every minute: case a at 15:00
    c = _check(_run(A1_PLAN, [t], at_t), "exits")
    assert not c["ok"] and "recorded as settlement, but the stored bars make it on_time" in c["examples"][0], c
    later = Store(holes={(FRI, FRI, 640.0, "C"): set(range(840, 930))})  # a trade again in the bar 15:30 to 15:31: case b at 15:31
    c = _check(_run(A1_PLAN, [t], later), "exits")
    assert not c["ok"] and "recorded as settlement, but the stored bars make it delayed" in c["examples"][0], c
    assert "2025-09-05 15:31" in c["examples"][0], c
    last_minute = Store(holes={(FRI, FRI, 640.0, "C"): set(range(840, 959))})  # only the bar 15:59 to 16:00, which ends AT the close
    # of the leg's last session: reaching that close is the leg's settlement (ruling R1, amendment A1; V13 fix 3, review E2), never a
    # delayed sale from the bar that ends at the close
    assert _run(A1_PLAN, [t], last_minute)["ok"]
    bad = _rec(last_minute, legs=WEEK, T=(FRI, 900), fill=(FRI, 960), kind="delayed")
    c = _check(_run(A1_PLAN, [bad], last_minute), "exits")
    assert not c["ok"] and "recorded as delayed, but the stored bars make it settlement" in c["examples"][0], c


def test_a1_rule_c_still_holds_on_a_session_that_is_not_the_legs_last():
    # (d) decided Thursday 15:00 (the leg expires Friday): Thursday traded until 14:00, so the waiting exit is closed at
    # Thursday's close from the last trade, an older trade; labelled any other way it fails
    st = Store(holes={(D3, FRI, 640.0, "C"): set(range(840, 960))})
    plan = _plan(exp=WEEK_PLAN, exits={"time": "15:00", "sessions_later": 2})
    good = _rec(st, legs=WEEK, T=(D3, 900), fill=(D3, 960), kind="older_trade", how="c")
    res = _run(plan, [good], st)
    assert res["ok"], _bad(res)
    for other in ("delayed", "settlement", "on_time"):
        bad = copy.deepcopy(good)
        bad["exit_kind"] = other
        c = _check(_run(plan, [bad], st), "exits")
        assert not c["ok"] and f"recorded as {other}, but the stored bars make it older_trade" in c["examples"][0], (other, c)
    # carried to Friday and settled there instead: rule c was available on Thursday, so it fails
    carried = _rec(st, legs=WEEK, T=(D3, 900), fill=(FRI, 960), kind="settlement", how="settle")
    c = _check(_run(plan, [carried], st), "exits")
    assert not c["ok"] and "recorded as settlement, but the stored bars make it older_trade" in str(c["examples"]), c


def _money(t: dict) -> dict:
    """Recompute a record's exit cash, commissions, slippage and P&L from its legs (after legs were swapped between records)."""
    cin, cout, comm, slip = 0.0, 0.0, 0.0, 0.0
    for l in t["legs"]:
        sg = 1 if l["side"] == "buy" else -1
        q = l["contracts"]
        cin -= sg * q * 100 * l["entry_price"]
        comm += 0.7 * q
        slip += abs(l["entry_price"] - l["entry_print"]) * q * 100
        cout += sg * q * 100 * l["exit_price"]
        if l.get("exit_basis") != "expiration_value":
            comm += 0.7 * q
            slip += abs(l["exit_price"] - l["exit_print"]) * q * 100
    t.update(entry_cash=cin, exit_cash=cout, commissions=comm, slippage=slip, pnl=cin + cout - comm, gross_pnl=cin + cout)
    return t


def test_a1_legs_with_different_last_sessions():
    # a calendar spread: a same-day call sold, a Friday call bought; decided D1 15:00 (the same-day leg's last session). The
    # same-day leg traded until 14:00 only: no minute from 15:00 qualifies, so it is settled; the Friday leg is closed at D1's
    # close from its own last trade of the session (rule c on its own); the trade's kind is settlement
    plan = _plan(exits={"time": "15:00"})
    plan["legs"] = [{"id": "s", "side": "sell", "right": "call", "quantity": 1, "strike": {"type": "atm"}, "expiration": {"days": 0}},
                    {"id": "l", "side": "buy", "right": "call", "quantity": 1, "strike": {"type": "atm"}, "expiration": WEEK_PLAN}]
    legs = (("s", "sell", "C", 640.0, 1, D1), ("l", "buy", "C", 640.0, 1, FRI))
    st = Store(holes={(D1, D1, 640.0, "C"): set(range(840, 960)), (D1, FRI, 640.0, "C"): set(range(950, 960))})  # Friday leg: last 15:50
    settled = _rec(st, legs=legs, fill=(D1, 960), kind="settlement", how="settle")
    at_c = _rec(st, legs=legs, fill=(D1, 960), kind="older_trade", how="c")
    t = copy.deepcopy(settled)
    t["legs"][1] = at_c["legs"][1]
    _money(t)
    assert t["legs"][1]["exit_print_ts"] == _ts(D1, 950)
    res = _run(plan, [t], st)
    assert res["ok"], _bad(res)
    # the Friday leg's print one bar older than its last trade of the session (age kept consistent, that bar's own close) fails
    off = copy.deepcopy(t)
    off["legs"][1].update(exit_print_ts=_ts(D1, 949), exit_print_age_seconds=_ts(D1, 960) - _ts(D1, 949), exit_print=px(D1, 640.0, "C", 948))
    c = _check(_run(plan, [_money(off)], st), "exits")
    assert not c["ok"] and "leg l: exit_print_ts 2025-09-02 15:49, but the bar the rules use ends 2025-09-02 15:50" in c["examples"][0], c
    # the reading before A1: both legs closed at the close from their last trades, an older trade: fails
    c = _check(_run(plan, [at_c], st), "exits")
    assert not c["ok"] and "recorded as older_trade, but the stored bars make it settlement" in c["examples"][0], c


def test_a_kind_outside_the_five_and_an_unavailable_trade_inside_the_trades_fail():
    st = Store()
    t = _rec(st)
    t["exit_kind"] = "late"
    assert "is none of" in _check(_run(_plan(), [t], st), "exits")["examples"][0]
    t["exit_kind"] = "unavailable"
    assert "belongs in `_unresolved`" in _check(_run(_plan(), [t], st), "exits")["examples"][0]


def test_a_time_exit_decided_away_from_the_plans_moment_fails():
    st = Store()
    t = _rec(st, T=(D1, 899), fill=(D1, 899))
    c = _check(_run(_plan(), [t], st), "exits")
    assert not c["ok"] and "the plan's moment is 2025-09-02 15:00" in c["examples"][0]


def test_an_older_record_without_exit_kind_is_judged_by_the_older_rules():
    st = Store()
    t = _rec(st, legs=WEEK, T=(D1, 900), fill=(D2, 600), kind="delayed")
    for k in ("exit_kind", "exit_requested_ts", "exit_sessions_late"):
        t.pop(k)
    res = _run(_plan(exp=WEEK_PLAN), [t], st)
    late = _check(res, "late_exits")  # decided on D1, filled on D2: the older rules fail it as late
    assert not late["ok"] and "after that session's close" in late["examples"][0]
    assert "exit_kinds" not in res["summary"]


# ----------------------------------------------------------------------------- section 4: unresolved positions
def test_an_unresolved_position_is_accepted_only_when_the_stored_data_ends_first():
    # the store ends on D2; the contract had no trade on D2 after the decision; nothing is known after D2
    st = Store(days=(D1, D2), holes={(D2, FRI, 640.0, "C"): "all"})
    plan = _plan(exp=WEEK_PLAN, exits={"time": "15:00", "sessions_later": 1})
    u = _rec(st, legs=WEEK, T=(D2, 900), fill=None, how="none", tid=9)
    res = _run(plan, [], st, unresolved=[u])
    assert res["ok"], _bad(res)
    assert _check(res, "unresolved")["checked"] == 1
    assert res["summary"]["trades"] == 0 and res["summary"]["net_pnl"] == 0 and res["summary"]["exit_kinds"]["unavailable"] == 1
    # the same position on a store where D2 traded: it could have been closed at the decision
    full = Store(days=(D1, D2))
    c = _check(_run(plan, [], full, unresolved=[u]), "unresolved")
    assert not c["ok"] and "the stored data allows an exit (on_time at 2025-09-03 15:00)" in c["examples"][0], c


def test_an_unresolved_position_must_be_in_no_figure_and_in_one_list_only():
    st = Store(days=(D1, D2), holes={(D2, FRI, 640.0, "C"): "all"})
    plan = _plan(exp=WEEK_PLAN, exits={"time": "15:00", "sessions_later": 1})
    u = _rec(st, legs=WEEK, T=(D2, 900), fill=None, how="none", tid=9)
    priced = copy.deepcopy(u)
    priced["pnl"] = -12.0
    c = _check(_run(plan, [], st, unresolved=[priced]), "unresolved")
    assert not c["ok"] and "pnl is -12.0; it must be null" in c["examples"][0]
    t = _rec(Store(), legs=WEEK, T=(D2, 900), fill=(D2, 900), tid=9)  # the same moment also in the trades
    c = _check(_run(plan, [t], st, unresolved=[u]), "unresolved")
    assert not c["ok"] and "its id is also in the trades" in c["examples"][0] and "also holds a trade" in c["examples"][0]
    # the check is absent for a record of an older engine (no `_unresolved` list at all)
    assert "unresolved" not in [x["name"] for x in _run(plan, [], st)["checks"]]


# ----------------------------------------------------------------------------- section 1: coverage
def test_coverage_counts_the_needed_pairs_and_fails_a_missing_one_and_a_block_that_differs():
    plan = _plan(exp=WEEK_PLAN, exits={"time": "15:00", "sessions_later": 1})
    st = Store()
    t = _rec(st, legs=WEEK, T=(D2, 900), fill=(D2, 900))
    ok_block = {"pairs_needed": 2, "pairs_missing": 0, "trades_affected": 0, "missing": [], "truncated": False}
    res = _run(plan, [t], st, coverage=ok_block)
    assert res["ok"], _bad(res)
    assert res["summary"]["coverage"] == {"pairs_needed": 2, "pairs_missing": 0, "trades_affected": 0, "truncated": False}
    hole = Store(unindexed={(D2, FRI, 640.0, "C")})  # D2 of the contract was never downloaded
    c = _check(_run(plan, [t], hole), "coverage")
    assert not c["ok"] and "1 contract-day it was held through is not stored, the first 2025-09-03 SPY250905C00640000" in c["examples"][0], c
    c = _check(_run(plan, [t], hole, coverage=ok_block), "coverage")
    assert c["failed"] == 2 and any("pairs_missing 0 recorded, 1 recomputed" in e for e in c["examples"])
    right = {"pairs_needed": 2, "pairs_missing": 1, "trades_affected": 1, "missing": [["2025-09-03", "SPY250905C00640000"]], "truncated": False}
    c = _check(_run(plan, [t], hole, coverage=right), "coverage")
    assert c["failed"] == 1 and "agrees" in c["detail"]  # the block is right, the missing pair still fails the check


# ----------------------------------------------------------------------------- section 2: entries
def test_entry_print_fields_are_checked_from_the_record_and_against_the_stored_bar():
    st = Store(holes=_gap({598, 599}))  # at 10:00 the last bar ended 09:58
    t = _rec(st)
    assert t["legs"][0]["entry_print_age_seconds"] == 120
    assert _run(_plan(), [t], st)["ok"]
    bad = copy.deepcopy(t)
    bad["legs"][0]["entry_print_age_seconds"] = 0
    assert "is not entry_ts minus entry_print_ts" in _check(_run(_plan(), [bad], st), "entries")["examples"][0]
    early = copy.deepcopy(t)  # a print two bars earlier than the last one, with that bar's own price
    early["legs"][0].update(entry_print_ts=_ts(D1, 597), entry_print_age_seconds=180)
    c = _check(_run(_plan(), [early], st), "prices")
    assert not c["ok"] and "is not its last by the entry" in str(c["examples"])
    delayed = copy.deepcopy(t)
    delayed["entry_ts"] += 60
    assert "an entry of engine 7.1.0 is filled at the moment" in _check(_run(_plan(), [delayed], st), "entries")["examples"][0]


def test_a_neighbouring_strike_taken_because_the_listed_one_had_not_traded_fails():
    st = Store(holes={(D1, D1, 640.0, "C"): set(range(570, 600))})  # 640 is listed but had not traded by 10:00
    nb = _rec(st, legs=(("c", "buy", "C", 641.0, 1, D1),))
    c = _check(_run(_plan(), [nb], st), "strikes")
    assert not c["ok"] and "strike 641 is not the listed strike nearest the underlying (640.000: 640)" in c["examples"][0], c
    # the older reading (strikes that had traded) is kept for a record without exit_kind: there 641 was the nearest traded one
    old = copy.deepcopy(nb)
    old.pop("exit_kind")
    assert _check(_run(_plan(), [old], st), "strikes")["ok"]


# ----------------------------------------------------------------------------- section 5: early closes
def test_each_early_close_policy():
    st = Store(days=(EC,), exps={EC: [EC]})
    m = _moments((EC,))
    legs = (("c", "buy", "C", 640.0, 1, EC),)
    at_close = _rec(st, legs=legs, d=EC, T=(EC, 780), fill=(EC, 780))  # exit at the 13:00 close
    # keep_times (also null): 15:00 does not exist on that session, so no such trade may exist
    for policy in (None, "keep_times"):
        c = _check(_run(_plan(early_close=policy), [at_close], st, m), "exits")
        assert not c["ok"] and "does not exist on 2025-11-28" in c["examples"][0]
    # exit_at_close: the exit is decided at that session's close, and only there; the leg expires that session, so (ruling R1)
    # that close is its settlement, not a sale at the last bar
    settled = _rec(st, legs=legs, d=EC, T=(EC, 780), fill=(EC, 780), kind="settlement", how="settle")
    res = _run(_plan(early_close="exit_at_close"), [settled], st, m)
    assert res["ok"], _bad(res)
    assert "ruling R1" in _check(_run(_plan(early_close="exit_at_close"), [at_close], st, m), "exits")["examples"][0]
    before = _rec(st, legs=legs, d=EC, T=(EC, 779), fill=(EC, 779))
    c = _check(_run(_plan(early_close="exit_at_close"), [before], st, m), "exits")
    assert not c["ok"] and "the plan's moment is 2025-11-28 13:00" in c["examples"][0]
    # skip_day: nothing is opened on an early-close session (an exit time that exists there changes nothing)
    noon = _rec(st, legs=legs, d=EC, T=(EC, 720), fill=(EC, 720))
    res = _run(_plan(early_close="skip_day", exits={"time": "12:00"}), [noon], st, m)
    assert "an early-close session, which the plan's early_close skip_day leaves out" in _check(res, "entries")["examples"][0]
    assert "is an early close, which the plan's early_close skip_day leaves out" in _check(res, "exits")["examples"][0]
    assert _run(_plan(exits={"time": "12:00"}), [noon], st, m)["ok"]
    # an entry at a moment the early-close session does not have fails under every policy
    late_in = copy.deepcopy(at_close)  # moved to 13:10, a minute the session does not have
    late_in.update(signal_ts=_ts(EC, 790), entry_ts=_ts(EC, 790), entry_minute=790)
    c = _check(_run(_plan(early_close="exit_at_close", at="13:10"), [late_in], st, _moments((EC,), 790)), "entries")
    assert not c["ok"] and "the moment does not exist that day" in c["examples"][0]
    with pytest.raises(ValueError):
        _run(_plan(early_close="sometimes"), [at_close], st, m)


# ----------------------------------------------------------------------------- ruling R1: an exit at the close of the expiration session
def test_an_exit_at_the_close_of_a_legs_last_session_is_its_settlement_and_never_an_on_time_sale(monkeypatch):
    # the arbiter's forgery, in both forms R1 names: a "time: close" exit on the expiration day (16:00), and an exit_at_close
    # early-close exit of a leg expiring that day (13:00). The forged record sells the leg at the bar ending at the close (age 0,
    # labelled on_time, money consistent, no settled flag): every other check accepts it, R1 alone rejects it
    cases = ((Store(), D1, _plan(exits={"time": "close"}), 960),
             (Store(days=(EC,), exps={EC: [EC]}), EC, _plan(early_close="exit_at_close"), 780))
    for st, d, plan, close in cases:
        legs = (("c", "buy", "C", 640.0, 1, d),)
        m = _moments((d,))
        good = _rec(st, legs=legs, d=d, T=(d, close), fill=(d, close), kind="settlement", how="settle")
        res = _run(plan, [good], st, m)
        assert res["ok"], (d, _bad(res))
        forged = _rec(st, legs=legs, d=d, T=(d, close), fill=(d, close), kind="on_time", reason="custom_exit")
        assert forged["legs"][0]["exit_print_age_seconds"] == 0 and forged["legs"][0]["exit_print_ts"] == _ts(d, close)
        res = _run(plan, [forged], st, m)
        c = _check(res, "exits")
        assert not c["ok"] and c["failed"] == 1, (d, c)
        assert "(ruling R1), so the kind is settlement, not on_time" in c["examples"][0], c
        assert "was not settled against the official close" in c["examples"][0], c
        assert [n for n, _ in _bad(res)] == ["exits"], _bad(res)
        with monkeypatch.context() as mp:  # without the R1 check the scan of the stored bars still rejects it: reaching the close of
            # the leg's last session is its settlement there too (V13 fix 3, review E2), so two independent rules catch the forgery
            mp.setattr(A, "_close_of_expiration", lambda *a, **k: [])
            c = _check(_run(plan, [forged], st, m), "exits")
            assert not c["ok"] and "recorded as on_time, but the stored bars make it settlement" in c["examples"][0], c
        # relabelled a settlement but still priced from the bar: no leg was settled
        half = copy.deepcopy(forged)
        half.update(exit_kind="settlement", exit_reason="expiration")
        c = _check(_run(plan, [half], st, m), "exits")
        assert not c["ok"] and "was not settled against the official close" in c["examples"][0], c
    # a leg that expires on a later session is not touched by R1: a close of D1 is then an ordinary on-time exit
    st = Store()
    week = _rec(st, legs=WEEK, T=(D1, 960), fill=(D1, 960), kind="on_time")
    res = _run(_plan(exp=WEEK_PLAN, exits={"time": "close"}), [week], st)
    assert res["ok"], _bad(res)


# ----------------------------------------------------------------------------- section 6: sessions stored in part
def test_a_position_open_through_a_partial_session_carries_the_flag():
    plan = _plan(exp=WEEK_PLAN, exits={"time": "15:00", "sessions_later": 2})
    st = Store(partial={D2})
    t = _rec(st, legs=WEEK, T=(D3, 900), fill=(D3, 900))
    c = _check(_run(plan, [t], st), "exits")
    assert not c["ok"] and "open on 2025-09-03, a session stored only in part, without the flag held_through_partial_session" in c["examples"][0]
    flagged = _rec(st, legs=WEEK, T=(D3, 900), fill=(D3, 900), flags=("held_through_partial_session",))
    assert _run(plan, [flagged], st)["ok"]
    assert "no session it was open on" in _check(_run(plan, [flagged], Store()), "exits")["examples"][0]
    # it is judged from the bars that are stored: an exit waiting on the partial session closes there by the usual rules
    part = Store(partial={D2}, holes={(D2, FRI, 640.0, "C"): set(range(600, 960))})  # D2 stored only until 10:00
    plan1 = _plan(exp=WEEK_PLAN, exits={"time": "15:00", "sessions_later": 1})
    c_exit = _rec(part, legs=WEEK, T=(D2, 900), fill=(D2, 960), kind="older_trade", how="c", flags=("held_through_partial_session",))
    assert _run(plan1, [c_exit], part)["ok"]
    # and no entry is taken on such a session
    on = _rec(st, legs=WEEK, d=D2, T=(D3, 900), fill=(D3, 900), flags=("held_through_partial_session",))
    assert "stored only in part" in _check(_run(_plan(exp=WEEK_PLAN, exits={"time": "15:00", "sessions_later": 1}), [on], st,
                                                _moments((D2,))), "entries")["examples"][0]


# ----------------------------------------------------------------------------- section 3 on EVERY trade, not only the sample
def _three(st: Store, kind2="on_time"):
    """Three same-day trades on D1, D2, D3 (the middle one outside a sample of two), each exiting at 15:00."""
    out = []
    for i, d in enumerate((D1, D2, D3), start=1):
        out.append(_rec(st, legs=(("c", "buy", "C", 640.0, 1, d),), d=d, T=(d, 900), fill=(d, 900), tid=i,
                        kind=kind2 if i == 2 else "on_time"))
    return out


def test_an_older_trade_relabelled_on_time_with_a_consistent_record_fails_outside_the_sample(monkeypatch):
    # the arbiter's case: on an unsampled trade the record said on_time, age 0, exit_print_ts = exit_ts, exit_print the real
    # older close; the stored bar ending at 15:00 does not exist (the last ends 14:58), so it is an older trade
    monkeypatch.setattr(A, "SAMPLE", 2)
    st = Store(holes=_gap({898, 899}, d=D2, exp=D2))
    trades = _three(st, kind2="older_trade")
    assert [t["id"] for t in A._sample(trades)] == [1, 3]  # the middle trade is not sampled
    m = _moments((D1, D2, D3))
    res = _run(_plan(), trades, st, m)
    assert res["ok"], _bad(res)
    lie = copy.deepcopy(trades)
    lie[1]["exit_kind"] = "on_time"
    lie[1]["legs"][0].update(exit_print_age_seconds=0, exit_print_ts=lie[1]["exit_ts"])
    c = _check(_run(_plan(), lie, st, m), "exits")
    assert not c["ok"] and c["failed"] == 1, c
    assert "trade 2" in c["examples"][0] and "recorded as on_time, but the stored bars make it older_trade" in c["examples"][0], c


def test_an_exit_print_one_cent_off_fails_outside_the_sample(monkeypatch):
    monkeypatch.setattr(A, "SAMPLE", 2)
    st = Store()
    trades = _three(st)
    m = _moments((D1, D2, D3))
    assert _run(_plan(), trades, st, m)["ok"]
    bad = copy.deepcopy(trades)
    bad[1]["legs"][0]["exit_print"] = round(bad[1]["legs"][0]["exit_print"] + 0.01, 2)
    res = _run(_plan(), bad, st, m)
    c = _check(res, "exits")
    assert not c["ok"] and "trade 2" in c["examples"][0] and "the stored bar's close is" in c["examples"][0], c
    assert _check(res, "prices")["ok"]  # the prices check reads the sample only: the exits check is what catches it
    # and an exit_print_ts pointing at an older bar than the last one, with that bar's own close
    early = copy.deepcopy(trades)
    early[1]["legs"][0].update(exit_print_ts=_ts(D2, 898), exit_print_age_seconds=120, exit_print=px(D2, 640.0, "C", 897))
    early[1]["exit_kind"] = "older_trade"
    c = _check(_run(_plan(), early, st, m), "exits")
    assert not c["ok"] and "trade 2" in c["examples"][0], c


# ----------------------------------------------------------------------------- rulings R4 and R12: no exit decided, no session late
def test_a_settlement_with_no_exit_decided_must_have_exit_sessions_late_null():
    # the arbiter's case: a position that simply reached expiration (exit_requested_ts null) with exit_sessions_late 0 or 2
    st = Store()
    plan = _plan(exits={"hold_to_expiration": True})
    t = _rec(st, T=None, fill=(D1, 960), kind="settlement", how="settle")
    assert t["exit_requested_ts"] is None and t["exit_sessions_late"] is None
    res = _run(plan, [t], st)
    assert res["ok"], _bad(res)
    for v in (0, 2):
        bad = copy.deepcopy(t)
        bad["exit_sessions_late"] = v
        res = _run(plan, [bad], st)
        c = _check(res, "exits")
        assert not c["ok"] and c["failed"] == 1, c
        assert c["examples"][0].startswith("trade 1 ") and f"exit_sessions_late {v} recorded with no exit decided" in c["examples"][0], c
        assert "ruling R12" in c["examples"][0], c
        assert [n for n, _ in _bad(res)] == ["exits"], _bad(res)


# ----------------------------------------------------------------------------- ruling R11: entry prints on EVERY trade
def test_an_entry_print_that_is_not_the_stored_bar_fails_outside_the_sample(monkeypatch):
    monkeypatch.setattr(A, "SAMPLE", 2)
    st = Store(holes=_gap({596}, d=D2, exp=D2))  # on D2 no bar ends at 09:57
    trades = _three(st)
    assert [t["id"] for t in A._sample(trades)] == [1, 3]  # the middle trade is not sampled
    m = _moments((D1, D2, D3))
    res = _run(_plan(), trades, st, m)
    assert res["ok"], _bad(res)
    good_detail = _check(res, "entries")["detail"]

    def tampered(fn):
        tt = copy.deepcopy(trades)
        fn(tt[1]["legs"][0])
        res = _run(_plan(), tt, st, m)
        c = _check(res, "entries")
        assert not c["ok"] and c["failed"] == 1 and c["examples"][0].startswith("trade 2: "), c
        assert "(ruling R11)" in c["examples"][0], c
        assert _check(res, "prices")["ok"]  # the prices check reads the sample only: the entries check is what catches it
        return c["examples"][0]

    # the entry print one cent above the stored bar's close
    msg = tampered(lambda l: l.update(entry_print=round(l["entry_print"] + 0.01, 2)))
    assert "the stored bar ending at entry_print_ts 10:00 closed at" in msg
    # entry_print_ts one bar earlier with the age kept consistent (+60) and that bar's own close: not the last bar by the entry
    msg = tampered(lambda l: l.update(entry_print_ts=l["entry_print_ts"] - 60, entry_print_age_seconds=l["entry_print_age_seconds"] + 60,
                                      entry_print=px(D2, 640.0, "C", 598)))
    assert "is not its last by the entry 10:00 (one ends 10:00)" in msg
    # entry_print_ts at a minute where no stored bar ends (age consistent)
    msg = tampered(lambda l: l.update(entry_print_ts=_ts(D2, 597), entry_print_age_seconds=180))
    assert "no stored bar ends at entry_print_ts 09:57" in msg
    # an older record (no exit_kind, no entry_print_ts) is not touched by R11
    old = copy.deepcopy(trades)
    for t in old:
        t.pop("exit_kind")
        for l in t["legs"]:
            l.pop("entry_print_ts")
            l.pop("entry_print_age_seconds")
    old[1]["legs"][0]["entry_print"] = round(old[1]["legs"][0]["entry_print"] + 0.01, 2)
    c = _check(_run(_plan(), old, st, m), "entries")
    assert c["ok"] and "Ruling R11" not in c["detail"], c
    assert "Ruling R11, on every trade (not only the price sample): 3 trades" in good_detail
