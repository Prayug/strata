"""The independent audit of a backtest (strata.plan.audit), on hand-made plans, trade records and a small in-memory store.

The store holds two sessions of SPY: one-minute bars of the underlying (640 until 11:00, then down to 636 by 12:00) and
one-minute trade bars of same-day options whose price is their value against that path plus a time value that falls to
zero at the close. `_trade` writes an engine-like trade record whose prices are exactly what that store holds, so the
records it builds pass; every test then changes one thing and looks for the check that must catch it.
"""
from __future__ import annotations

import copy
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from strata.plan import audit as A

NY = ZoneInfo("America/New_York")
D1, D2 = date(2025, 9, 2), date(2025, 9, 3)  # a Tuesday and a Wednesday
NEXT_FRI = date(2025, 9, 5)
STRIKES = [float(k) for k in range(630, 651)]


def path(d: date, t: int) -> float:
    """The underlying's price at the end of minute t (minute of day) of session d."""
    if d == D2:
        return 650.0 + (t - 570) * 0.01  # a steady rise: +3.9 dollars over the day
    if t <= 660:
        return 640.0
    if t >= 720:
        return 636.0
    return round(640.0 - 4.0 * (t - 660) / 60, 4)


def value(d: date, k: float, right: str, t: int, exp: date) -> float:
    s = path(d, t)
    intr = max(s - k, 0.0) if right == "C" else max(k - s, 0.0)
    tv = max(0.0, (960 - t) / 360) + (exp - d).days * 0.5
    return round(intr + tv, 2)


def _ts(d: date, minute: int) -> int:
    return int(datetime(d.year, d.month, d.day, minute // 60, minute % 60, tzinfo=NY).timestamp())


class FakeStore:
    def __init__(self, days=(D1, D2), exps=None, quotes=False):
        self.exps = exps or {D1: [D1, NEXT_FRI], D2: [D2, NEXT_FRI]}
        rows = []
        for d in days:
            for m in range(570, 960):
                rows.append((datetime.fromtimestamp(_ts(d, m), tz=timezone.utc), path(d, m), max(path(d, m), path(d, m + 1)),
                             min(path(d, m), path(d, m + 1)), path(d, m + 1), 1000.0))
        self.bars = pl.DataFrame(rows, schema={"ts": pl.Datetime("us", "UTC"), "open": pl.Float64, "high": pl.Float64, "low": pl.Float64,
                                               "close": pl.Float64, "volume": pl.Float64}, orient="row")
        self.days = days
        self.quotes = quotes
        self.option_reads = 0

    def read_bars(self, sym, res, start=None, end=None, provider=None, with_provider=False):
        return self.bars

    def official_closes(self, sym, start=None, end=None):
        return pl.DataFrame({"date": list(self.days), "close": [path(d, 960) for d in self.days]})

    def option_bar_index(self, sym, provider=None, dataset=None):
        rows = [(d, e, "ok") for d in self.days for e in self.exps[d]]
        return pl.DataFrame(rows, schema={"date": pl.Date, "expiration": pl.Date, "status": pl.String}, orient="row")

    def read_option_bars(self, sym, d, provider=None, dataset=None, columns=None, where=None):
        self.option_reads += 1
        if d not in self.days:
            return None
        rows = []
        for e in self.exps[d]:
            for k in STRIKES:
                for r in ("C", "P"):
                    for m in range(570, 960 if e > d else 960):
                        rows.append((datetime.fromtimestamp(_ts(d, m), tz=timezone.utc), e, k, r, value(d, k, r, m + 1, e)))
        return pl.DataFrame(rows, schema={"ts": pl.Datetime("us", "UTC"), "expiration": pl.Date, "strike": pl.Float64, "right": pl.String,
                                          "close": pl.Float64}, orient="row")

    def read_option_day(self, sym, d, obs="quote", provider=None, dataset=None):
        if d not in self.days:
            return None
        rows = []
        for e in self.exps[d]:
            for k in STRIKES:
                for r in ("C", "P"):
                    v = value(d, k, r, 960, e) + 0.5
                    delta = max(0.01, min(0.99, 0.5 + (path(d, 960) - k) / 20)) * (1 if r == "C" else -1)
                    rows.append((e, k, r, round(v - 0.05, 2), round(v + 0.05, 2), delta))
        return pl.DataFrame(rows, schema={"expiration": pl.Date, "strike": pl.Float64, "right": pl.String, "bid": pl.Float64, "ask": pl.Float64,
                                          "delta": pl.Float64}, orient="row")


COST = {"commission_per_contract": 0.7, "slippage_percent": 3.0, "slippage_dollars": 0.0}


def worse(p: float, side: int, pct=3.0, dollars=0.0) -> float:
    return max(0.0, p * (1 + side * pct / 100) + side * dollars)


def _trade(legs, units=1, d=D1, entry=600, exit=900, reason="time_exit", tid=1, strategy="the position", settle=False,
           exp=None, pct=3.0, dollars=0.0, rate=0.7, fill_delay=0, exit_signal=None, exit_day=None):
    """An engine-like trade record. legs: (id, side, right, strike, quantity)."""
    exp = exp or d
    xd = exit_day or d
    out, cin, cout, comm, slip = [], 0.0, 0.0, 0.0, 0.0
    t_in = entry + fill_delay // 60
    for lid, side, right, k, q in legs:
        sg = 1 if side == "buy" else -1
        n = q * units
        p_in = value(d, k, right, t_in, exp)
        f_in = worse(p_in, sg, pct, dollars)
        if settle:
            s = path(exp, 960)
            p_out = f_out = max(s - k, 0.0) if right == "C" else max(k - s, 0.0)
            lreason = "expired_worthless" if p_out < 0.01 else "cash_settled"
            x_ts = _ts(exp, 960)
        else:
            p_out = value(xd, k, right, exit, exp)
            f_out = worse(p_out, -sg, pct, dollars)
            lreason = reason
            x_ts = _ts(xd, exit)
        cin -= sg * n * 100 * f_in
        cout += sg * n * 100 * f_out
        comm += rate * n * (1 if settle else 2)
        slip += abs(f_in - p_in) * n * 100 + (0 if settle else abs(f_out - p_out) * n * 100)
        out.append({"id": lid, "kind": "option", "right": right, "strike": k, "expiration": exp.isoformat(), "ratio": sg * q, "contracts": n,
                    "side": side, "multiplier": 100.0, "price_source": "trade_print", "entry_print": p_in, "exit_print": None if settle else p_out,
                    "entry_price": f_in, "entry_mid": p_in, "exit_price": f_out, "exit_mid": p_out, "exit_ts": x_ts, "exit_reason": lreason,
                    "entry_delta": 0.5, "pnl": sg * n * 100 * (f_out - f_in)})
    opt = [(l["right"] == "C", l["strike"], l["ratio"], 100.0) for l in out]
    ml = A.max_loss_per_unit(opt, 0.0, cin / units)
    sig = _ts(d, entry)
    return {"id": tid, "strategy": strategy, "symbol": "SPY", "units": units, "signal_ts": sig, "entry_ts": sig + fill_delay,
            "fill_delay_seconds": fill_delay, "exit_signal_ts": exit_signal, "exit_ts": _ts(exp, 960) if settle else _ts(xd, exit),
            "entry_date": d.isoformat(), "entry_minute": entry, "exit_reason": "expiration" if settle else reason,
            "entry_cash": cin, "exit_cash": cout, "commissions": comm, "slippage": slip, "pnl": cin + cout - comm,
            "max_loss": None if ml is None else ml * units, "credit": cin > 0, "entry_spot": path(d, t_in), "flags": ["trade_based_fill"], "legs": out}


def _leg(id_, side, right, strike, qty=1, exp=None):
    return {"id": id_, "side": side, "right": right, "quantity": qty, "strike": strike, "expiration": exp or {"days": 0}}


BUTTERFLY = [_leg("lo", "buy", "call", {"type": "atm", "points": -5}), _leg("body", "sell", "call", {"type": "atm"}, 2),
             _leg("hi", "buy", "call", {"type": "from_leg", "leg": "body", "points": 5})]
FLY_LEGS = [("lo", "buy", "C", 635.0, 1), ("body", "sell", "C", 640.0, 2), ("hi", "buy", "C", 645.0, 1)]
FLY_D2 = [("lo", "buy", "C", 645.0, 1), ("body", "sell", "C", 650.0, 2), ("hi", "buy", "C", 655.0, 1)]  # at the money on D2 at 10:00


def _plan(legs=None, exits=None, size=None, at="10:00", **kw):
    p = {"kind": "backtest", "symbol": "SPY", "legs": legs or BUTTERFLY, "entry": {"at": [at]},
         "exits": exits or {"time": "15:00"}, "size": size or {"type": "contracts", "value": 1}, "costs": dict(COST)}
    p.update(kw)
    return p


def _moments(days=(D1,), minute=600, label="the position"):
    return [{"position": label, "date": d.isoformat(), "minute": minute} for d in days]


def _check(res, name):
    return next(c for c in res["checks"] if c["name"] == name)


def _run(plan, trades, moments=None, store=None, prices="intraday"):
    return A.audit(plan, trades, _moments() if moments is None else moments, store or FakeStore(), prices=prices)


# ----------------------------------------------------------------------------- the baseline passes
def test_a_faithful_butterfly_passes_every_check():
    res = _run(_plan(), [_trade(FLY_LEGS)])
    bad = [(c["name"], c["examples"]) for c in res["checks"] if not c["ok"]]
    assert res["ok"], bad
    names = [c["name"] for c in res["checks"]]
    # V12: "coverage" (section 1 of the execution convention) comes first
    assert names == ["coverage", "entries", "structure", "expirations", "strikes", "exits", "late_exits", "missed_exits", "size", "profit_and_loss",
                     "maximum_loss", "prices", "costs_conformance", "summary"]
    for n in ("entries", "structure", "expirations", "strikes", "exits", "size", "profit_and_loss", "maximum_loss", "prices"):
        assert _check(res, n)["checked"] == 1, n
    a = res["trades"][1]
    assert a["position"] == "the position" and a["units"] == 1 and a["problems"] == []
    assert a["pnl"] == pytest.approx(res["summary"]["net_pnl"], abs=0.01)


# ----------------------------------------------------------------------------- 1. entries
def test_entries_fail_on_a_session_that_is_not_a_moment_and_on_a_second_trade_at_one_moment():
    t1, t2 = _trade(FLY_LEGS, tid=1), _trade(FLY_D2, tid=2, d=D2)
    res = _run(_plan(), [t1, t2])  # moments only on D1
    c = _check(res, "entries")
    assert not c["ok"] and c["failed"] == 1 and "not one of the plan's entry moments" in c["examples"][0]
    assert not res["ok"] and any("entry moments" in p for p in res["trades"][2]["problems"])
    twice = _run(_plan(), [_trade(FLY_LEGS, tid=1), _trade(FLY_LEGS, tid=2)])
    assert "a second trade" in _check(twice, "entries")["examples"][0]


def test_entries_allow_a_fill_up_to_five_minutes_after_the_moment_and_no_later():
    ok = _run(_plan(), [_trade(FLY_LEGS, fill_delay=120)])
    assert _check(ok, "entries")["ok"] and "1 trade filled after" in _check(ok, "entries")["detail"]
    late = _trade(FLY_LEGS, fill_delay=360)
    c = _check(_run(_plan(), [late]), "entries")
    assert not c["ok"] and "360 seconds" in c["examples"][0]


# ----------------------------------------------------------------------------- 2. structure
def test_structure_fails_a_butterfly_plan_run_as_one_call():
    res = _run(_plan(), [_trade([("body", "buy", "C", 640.0, 1)])])
    c = _check(res, "structure")
    assert not c["ok"] and c["failed"] == 1 and "the trade has 1 option leg, the plan's position 3" in c["examples"][0]
    # the checks that need the legs say they could not look, never that they passed
    assert _check(res, "strikes")["checked"] == 0 and "not checkable: 1" in _check(res, "strikes")["detail"]


def test_structure_fails_a_leg_on_the_wrong_side_and_a_wrong_count_of_contracts():
    wrong_side = [("lo", "buy", "C", 635.0, 1), ("body", "buy", "C", 640.0, 2), ("hi", "buy", "C", 645.0, 1)]
    c = _check(_run(_plan(), [_trade(wrong_side)]), "structure")
    assert not c["ok"] and "leg body was bought, the plan says sell" in c["examples"][0]
    one_body = [("lo", "buy", "C", 635.0, 1), ("body", "sell", "C", 640.0, 1), ("hi", "buy", "C", 645.0, 1)]
    c = _check(_run(_plan(), [_trade(one_body)]), "structure")
    assert not c["ok"] and "leg body has 1 contracts, the plan says 2 x 1 units = 2" in c["examples"][0]
    put = [("lo", "buy", "C", 635.0, 1), ("body", "sell", "P", 640.0, 2), ("hi", "buy", "C", 645.0, 1)]
    assert "is a put, the plan says call" in _check(_run(_plan(), [_trade(put)]), "structure")["examples"][0]


def test_structure_matches_alternative_positions_by_strategy_name_with_a_suffix():
    legs = lambda r: [_leg("o", "buy", r, {"type": "atm"})]  # noqa: E731
    plan = _plan(legs=[], positions=[{"label": "calls", "legs": legs("call")}, {"label": "calls two", "legs": legs("put")}],
                 entry={"at": ["10:00"], "max_open": 2})
    plan.pop("legs")
    t1 = _trade([("o", "buy", "C", 640.0, 1)], tid=1, strategy="calls [0d]")
    t2 = _trade([("o", "buy", "P", 640.0, 1)], tid=2, strategy="calls two #2")
    m = _moments(label="calls") + _moments(label="calls two")
    res = _run(plan, [t1, t2], m)
    assert res["ok"], [c["examples"] for c in res["checks"] if not c["ok"]]
    assert res["trades"][1]["position"] == "calls" and res["trades"][2]["position"] == "calls two"
    t2["strategy"] = "something else"
    assert "none of the plan's positions" in _check(_run(plan, [t1, t2], m), "entries")["examples"][0]


# ----------------------------------------------------------------------------- 3. expirations
def test_expiration_one_day_off_fails():
    plan = _plan(legs=[dict(l, expiration={"days": 1}) for l in BUTTERFLY])
    c = _check(_run(plan, [_trade(FLY_LEGS)]), "expirations")
    assert not c["ok"] and "expires 2025-09-02, the plan says exactly 2025-09-03" in c["examples"][0]


def test_expiration_picks_against_the_stored_expirations():
    legs = lambda e: [_leg("o", "buy", "call", {"type": "atm"}, exp=e)]  # noqa: E731
    t = _trade([("o", "buy", "C", 640.0, 1)], exp=NEXT_FRI)
    assert _check(_run(_plan(legs=legs({"days": 2, "pick": "at_least"})), [t]), "expirations")["ok"]   # D1+2 = Thu: Friday is the first after
    assert _check(_run(_plan(legs=legs({"weekday": "fri"})), [t]), "expirations")["ok"]
    assert _check(_run(_plan(legs=legs({"sessions": 3})), [t]), "expirations")["ok"]
    assert not _check(_run(_plan(legs=legs({"days": 2, "pick": "at_most"})), [t]), "expirations")["ok"]  # at most Thu is today's
    c = _check(_run(_plan(legs=legs({"days": 1, "pick": "nearest"})), [t]), "expirations")
    assert not c["ok"] and "nearest" in c["examples"][0]  # Wed: today (1 day) is nearer than Friday (2 days)
    # a stored expiration that is not stored for the day cannot be the one picked
    st = FakeStore(exps={D1: [D1], D2: [D2]})
    assert "not stored" in _check(_run(_plan(legs=legs({"days": 3, "pick": "nearest"})), [t], store=st), "expirations")["examples"][0]


def test_an_expiration_dated_on_a_closed_day_is_measured_by_the_session_it_really_ended_on():
    """2025-01-09 was a day of mourning: the series dated the 9th stopped trading at the close of the 8th and kept its symbol. The
    engine counts days to the session a contract really ends on; the check used to compare the printed dates, and withheld every
    backtest whose pick fell next to that day (found on the stored SPY history: "at most 7 days" from 2025-01-02)."""
    w, th, f = date(2025, 1, 8), date(2025, 1, 9), date(2025, 1, 10)
    legs = lambda e: [_leg("o", "buy", "call", {"type": "atm"}, exp=e)]  # noqa: E731

    def check(e, exp, d=w, stored=(w, th, f)):
        st = FakeStore(days=(d,), exps={d: [x for x in stored if x >= d]})
        return _check(_run(_plan(legs=legs(e)), [_trade([("o", "buy", "C", 640.0, 1)], d=d, exp=exp)], moments=_moments(days=(d,)), store=st), "expirations")

    # one day from the 8th is the 9th, when nothing ended: the 8th (both series) and the 10th are a day away each, the later wins
    assert check({"days": 1, "pick": "nearest"}, f)["ok"]
    assert not check({"days": 1, "pick": "nearest"}, w)["ok"]
    # at most a day: the last contract to end by the 9th ends on the 8th, whichever of the two series it is
    assert check({"days": 1, "pick": "at_most"}, w)["ok"] and check({"days": 1, "pick": "at_most"}, th)["ok"]
    assert not check({"days": 1, "pick": "at_most"}, f)["ok"]
    # at least a day: the series dated the 9th ended the same day, so the first that qualifies is the 10th
    assert check({"days": 1, "pick": "at_least"}, f)["ok"]
    c = check({"days": 1, "pick": "at_least"}, th)
    assert not c["ok"] and "it ended on 2025-01-08: the market was closed on its date" in c["examples"][0]
    # exactly: a count of days is when the contract really ends; a date the plan names is the series of that date
    assert check({"days": 0}, w)["ok"] and check({"days": 0}, th)["ok"]
    assert not check({"days": 1, "pick": "exact"}, th)["ok"]
    assert check({"date": "2025-01-09"}, th)["ok"] and not check({"date": "2025-01-09"}, w)["ok"]
    assert not check({"date": "2025-01-08"}, th)["ok"]
    # seven days from the 2nd, as it was found: the series of the 8th is the last to end by the 9th
    d2 = date(2025, 1, 2)
    stored = (d2, date(2025, 1, 3), date(2025, 1, 6), date(2025, 1, 7), w, th, f)
    assert check({"days": 7, "pick": "at_most"}, w, d=d2, stored=stored)["ok"]
    assert not check({"days": 7, "pick": "at_most"}, date(2025, 1, 7), d=d2, stored=stored)["ok"]
    # an ordinary week is untouched: the printed date is the day it ends
    assert check({"days": 2, "pick": "at_most"}, f, d=w, stored=(w, f, date(2025, 1, 13)))["ok"]


def test_expiration_targets_are_recomputed_from_the_entry_day():
    from strata.plan import schema as S
    assert A._target_expiration(S.Expiration(weekday="fri", weeks_ahead=1), D1) == date(2025, 9, 12)
    assert A._target_expiration(S.Expiration(weekday="mon"), D1) == date(2025, 9, 1)  # passed: no trade may be opened
    assert A._target_expiration(S.Expiration(sessions=1), date(2025, 8, 29)) == date(2025, 9, 2)  # over Labor Day
    assert A._target_expiration(S.Expiration(days=30), D1) == date(2025, 10, 2)
    t = _trade([("o", "buy", "C", 640.0, 1)], exp=NEXT_FRI)
    c = _check(_run(_plan(legs=[_leg("o", "buy", "call", {"type": "atm"}, exp={"weekday": "mon"})]), [t]), "expirations")
    assert not c["ok"] and "had passed" in c["examples"][0]


# ----------------------------------------------------------------------------- 4. strikes
def test_strikes_follow_their_rules():
    ok = [("o", "buy", "C", 643.0, 1)]
    assert _check(_run(_plan(legs=[_leg("o", "buy", "call", {"type": "atm", "points": 3})]), [_trade(ok)]), "strikes")["ok"]
    assert _check(_run(_plan(legs=[_leg("o", "buy", "call", {"type": "atm", "strikes": 3})]), [_trade(ok)]), "strikes")["ok"]
    assert _check(_run(_plan(legs=[_leg("o", "buy", "call", {"type": "fixed", "strike": 642.8})]), [_trade(ok)]), "strikes")["ok"]
    assert _check(_run(_plan(legs=[_leg("o", "buy", "call", {"type": "percent_otm", "percent": 0.5})]), [_trade(ok)]), "strikes")["ok"]  # 643.2
    put = [("o", "buy", "P", 637.0, 1)]
    assert _check(_run(_plan(legs=[_leg("o", "buy", "put", {"type": "percent_otm", "percent": 0.5})]), [_trade(put)]), "strikes")["ok"]  # 636.8
    # 640 at 10:00 costs 1.00 + 0 intrinsic; the 641 call 1.00 too (time value), the 639 call 2.00: premium 2.0 is the 639
    assert _check(_run(_plan(legs=[_leg("o", "buy", "call", {"type": "premium", "dollars": 2.0})]), [_trade([("o", "buy", "C", 639.0, 1)])]), "strikes")["ok"]


def test_strikes_fail_when_the_rule_is_not_followed():
    c = _check(_run(_plan(legs=[_leg("o", "buy", "call", {"type": "atm", "points": 2})]), [_trade([("o", "buy", "C", 643.0, 1)])]), "strikes")
    assert not c["ok"] and "nearest the underlying (640.000: 640) moved +2 dollars" in c["examples"][0]
    wide = [dict(l) for l in BUTTERFLY]
    wide[2] = _leg("hi", "buy", "call", {"type": "from_leg", "leg": "body", "points": 10})
    c = _check(_run(_plan(legs=wide), [_trade(FLY_LEGS)]), "strikes")
    assert not c["ok"] and "+5 dollars from leg body (640); the plan says +10" in c["examples"][0]
    c = _check(_run(_plan(legs=[_leg("o", "buy", "call", {"type": "percent_otm", "percent": 1})]), [_trade([("o", "buy", "C", 643.0, 1)])]), "strikes")
    assert not c["ok"] and "646.40" in c["examples"][0]
    c = _check(_run(_plan(legs=[_leg("o", "buy", "call", {"type": "premium", "dollars": 3.0})]), [_trade([("o", "buy", "C", 639.0, 1)])]), "strikes")
    assert not c["ok"]


def test_a_delta_strike_on_trade_prints_is_not_checkable_and_never_counted_as_passed():
    res = _run(_plan(legs=[_leg("o", "buy", "call", {"type": "delta", "delta": 0.5})]), [_trade([("o", "buy", "C", 640.0, 1)])])
    c = _check(res, "strikes")
    assert c["ok"] and c["checked"] == 0 and "not checkable: 1" in c["detail"] and "no delta is stored" in c["detail"]


# ----------------------------------------------------------------------------- 5. exits
def test_time_exit_at_the_plans_time_passes_and_earlier_fails():
    assert _check(_run(_plan(exits={"time": "15:00"}), [_trade(FLY_LEGS, exit=900)]), "exits")["ok"]
    c = _check(_run(_plan(exits={"time": "15:30"}), [_trade(FLY_LEGS, exit=900)]), "exits")
    assert not c["ok"] and "before the plan's 2025-09-02 15:30" in c["examples"][0]
    c = _check(_run(_plan(exits={"time": "14:30"}), [_trade(FLY_LEGS, exit=900)]), "exits")
    assert not c["ok"] and "after the plan's" in c["examples"][0]


def test_a_time_exit_filled_late_is_counted_apart_and_fails_only_after_the_close():
    t = _trade(FLY_LEGS, exit=903, exit_signal=_ts(D1, 900))
    res = _run(_plan(), [t])
    assert _check(res, "exits")["ok"] and _check(res, "late_exits")["ok"]
    assert _check(res, "late_exits")["detail"].startswith("1 of 1 time exits filled after")
    t = _trade(FLY_LEGS, exit=575, exit_day=D2, exit_signal=_ts(D1, 900))
    c = _check(_run(_plan(), [t]), "late_exits")
    assert not c["ok"] and "after that session's close" in c["examples"][0]


def test_a_target_or_an_exit_on_the_underlying_filled_on_a_later_session_fails_like_a_late_time_exit():
    """Decided on one session, filled on the next: a leg had no recorded price for the rest of the day, and the position was held
    longer than the plan says. A late time exit was already failed for this; a target, a stop or an exit on the underlying was not."""
    legs = [_leg("o", "buy", "call", {"type": "atm"}, exp={"weekday": "fri"})]
    one = [("o", "buy", "C", 640.0, 1)]
    for exits, reason in (({"profit_target": {"percent": 10}, "time": "15:00", "sessions_later": 1}, "profit_target"),
                          ({"underlying_up": 1.0, "time": "15:00", "sessions_later": 1}, "underlying_target")):
        plan = _plan(legs=legs, exits=exits)
        t = _trade(one, exp=NEXT_FRI, reason=reason, exit=600, exit_day=D2, exit_signal=_ts(D1, 900))  # decided D1 15:00, filled D2 10:00
        res = _run(plan, [t])
        late = _check(res, "late_exits")
        assert not late["ok"] and late["failed"] == 1 and "on a later session" in late["examples"][0] and "decided on 2025-09-02 at 15:00" in late["examples"][0], late
        same = _trade(one, exp=NEXT_FRI, reason=reason, exit=905, exit_signal=_ts(D1, 900))  # filled five minutes later, the same session
        assert _check(_run(plan, [same]), "late_exits")["ok"]


def test_an_exit_decided_on_one_session_and_overtaken_by_an_expiration_is_a_late_exit_not_a_forbidden_settlement():
    """The plan's exit fired on D1, an option had no recorded price for the rest of that session, and on D2 the options expired
    before the position could be closed: the record calls the trade an expiration. It is the same fault as an exit filled on
    a later session (the position was held longer than the plan says), and it was reported as a settlement the plan does not
    allow, which turns a limit of the recorded prices into "a defect"."""
    week = [_leg(l["id"], l["side"], l["right"], l["strike"], l["quantity"], {"sessions": 1}) for l in BUTTERFLY]
    store = FakeStore(exps={D1: [D1, D2, NEXT_FRI], D2: [D2, NEXT_FRI]})
    # the time rule at 15:00 on the entry day, decided then, never filled, settled the next day
    res = _run(_plan(week, exits={"time": "15:00"}), [_trade(FLY_LEGS, settle=True, exp=D2, exit_signal=_ts(D1, 900))], store=store)
    late, ex = _check(res, "late_exits"), _check(res, "exits")
    assert not late["ok"] and "the plan closes it on 2025-09-02 at 15:00; it closed 2025-09-03 16:00, after that session's close" in late["examples"][0], late
    assert ex["ok"] and ex["failed"] == 0, ex
    # with no decision recorded the engine simply never closed it: that stays a settlement the plan does not allow
    res = _run(_plan(week, exits={"time": "15:00"}), [_trade(FLY_LEGS, settle=True, exp=D2)], store=store)
    assert _check(res, "late_exits")["ok"] and "only `hold_to_expiration`" in _check(res, "exits")["examples"][0]
    # a decision later than the plan's time is not the time rule on time: a fault of the exits, whatever happened after
    res = _run(_plan(week, exits={"time": "15:00"}), [_trade(FLY_LEGS, settle=True, exp=D2, exit_signal=_ts(D1, 930))], store=store)
    assert "after the plan's 2025-09-02 15:00" in _check(res, "exits")["examples"][0]
    # a target decided on D1 and never filled before the expiration: late, and the exits check does not count the trade as passed
    plan = _plan(week, exits={"profit_target": {"percent": 10}, "time": "15:00", "sessions_later": 1})
    res = _run(plan, [_trade(FLY_LEGS, settle=True, exp=D2, exit_signal=_ts(D1, 840))], store=store)
    late, ex = _check(res, "late_exits"), _check(res, "exits")
    assert not late["ok"] and "an exit was decided on 2025-09-02 at 14:00 and could not be filled on that session" in late["examples"][0], late
    assert ex["failed"] == 0 and ex["checked"] == 0 and "overtaken by an expiration" in str(ex), ex


# ----------------------------------------------------------------------------- an exit decided on the day a leg expires
class _OffCloseStore(FakeStore):
    """The same store, with an official close one cent above the last one-minute bar (as in the stored history, where the
    two often differ by a cent): shares sold at 16:00 by a fill and shares closed with a settlement then differ."""

    def official_closes(self, sym, start=None, end=None):
        return pl.DataFrame({"date": list(self.days), "close": [path(d, 960) + 0.01 for d in self.days]})


def _settled_and_filled(decided=_ts(D1, 958), shares=False, other_reason="time_exit"):
    """The time exit of 15:58 decided on D1, deferred for want of a recent price, and finished at the 16:00 tick: the call
    sold for D1 is settled against the official close, and either a call bought for Friday is sold at 16:00 at its recorded
    price (two expirations) or 100 shares are sold at the underlying's price at 16:00 (a covered call). The engine records the
    whole trade as an expiration."""
    t = _trade([("a", "sell", "C", 640.0, 1)], settle=True)
    s_off = path(D1, 960) + 0.01
    for l in t["legs"]:  # settled against the official close of _OffCloseStore (636.01): still worthless
        assert l["exit_price"] == 0.0 and max(s_off - l["strike"], 0.0) == 0.0
    if shares:
        s_in, s_out = path(D1, 600), path(D1, 960)  # the underlying's price at 16:00: the close of the 15:59 bar
        t["legs"].append({"id": "_shares", "kind": "stock", "side": "buy", "ratio": 100.0, "contracts": 100, "multiplier": 1.0,
                          "entry_price": s_in, "entry_mid": s_in, "exit_price": s_out, "exit_mid": s_out, "exit_ts": _ts(D1, 960),
                          "exit_reason": other_reason, "pnl": 100 * (s_out - s_in)})
        t["entry_cash"] -= 100 * s_in
        t["exit_cash"] += 100 * s_out
        t["pnl"] += 100 * (s_out - s_in)
        t["max_loss"] = A.max_loss_per_unit([(True, 640.0, -1, 100.0)], 100.0, t["entry_cash"])
        t["credit"] = False
    else:
        o = _trade([("b", "buy", "C", 645.0, 1)], exp=NEXT_FRI, exit=960, reason=other_reason)
        t["legs"] += o["legs"]
        for k in ("entry_cash", "exit_cash", "commissions", "slippage", "pnl"):
            t[k] += o[k]
        t["max_loss"] = None  # two expirations: no maximum loss at one expiration
        t["credit"] = t["entry_cash"] > 0
    t["exit_signal_ts"] = decided
    return t


TWO_EXP = [_leg("a", "sell", "call", {"type": "atm"}), _leg("b", "buy", "call", {"type": "from_leg", "leg": "a", "points": 5}, exp={"weekday": "fri"})]


def test_a_time_exit_decided_at_its_moment_on_the_day_a_leg_expires_is_the_time_exit_not_a_forbidden_settlement():
    """The time exit fired at 15:58; a leg had no recent price, so the exit waited; at 16:00 the leg expiring that day was
    settled and the rest (the Friday call, or the shares of a covered call) filled at 16:00. The record calls the trade an
    expiration. It is the plan's time exit, filled late within its session ("A position expiring that day may instead be
    settled at its expiration"), and was withheld as "settled at expiration, which only hold_to_expiration allows", with the
    covered call's shares compared with the official close as if they had been closed with the settlement."""
    store = _OffCloseStore()
    for shares in (False, True):
        legs = [_leg("a", "sell", "call", {"type": "atm"})] if shares else TWO_EXP
        plan = _plan(legs=legs, exits={"time": "15:58"}, **({"shares": 100} if shares else {}))
        res = _run(plan, [_settled_and_filled(shares=shares)], store=store)
        bad = [(c["name"], c["examples"]) for c in res["checks"] if not c["ok"]]
        assert res["ok"], (shares, bad)
        for n in ("exits", "late_exits", "prices", "profit_and_loss", "size", "costs_conformance"):
            assert _check(res, n)["checked"] >= 1, (shares, n, _check(res, n))
        assert _check(res, "late_exits")["detail"].startswith("1 of 1 time exits filled after"), shares
        # every fill is still compared with the store: the Friday call's 16:00 print, the shares at the underlying's price at 16:00
        t = _settled_and_filled(shares=shares)
        if shares:
            t["legs"][-1]["exit_price"] += 0.25
            c = _check(_run(plan, [t], store=store), "prices")
            assert not c["ok"] and "shares exit filled at 636.2500, the underlying traded at 636.0000" in c["examples"][0], c
        else:
            t["legs"][-1]["exit_print"] += 0.05
            c = _check(_run(plan, [t], store=store), "prices")
            assert not c["ok"] and "leg b: the record's exit price" in c["examples"][0], c
            t = _settled_and_filled(shares=shares)
            t["legs"][0]["exit_price"] = 0.5  # the settled call: worthless against the official close
            c = _check(_run(plan, [t], store=store), "prices")
            assert not c["ok"] and "leg a settled at 0.50" in c["examples"][0], c
        t = _settled_and_filled(shares=shares)
        t["pnl"] += 1.0
        assert not _check(_run(plan, [t], store=store), "profit_and_loss")["ok"]


def test_what_still_fails_around_an_exit_decided_on_the_day_a_leg_expires():
    store = _OffCloseStore()
    cc_plan = _plan(legs=[_leg("a", "sell", "call", {"type": "atm"})], exits={"time": "15:58"}, shares=100)
    # no exit decided and no hold_to_expiration: a settlement the plan does not allow
    t = _settled_and_filled(decided=None, shares=True)
    assert "only `hold_to_expiration`" in _check(_run(cc_plan, [t], store=store), "exits")["examples"][0]
    # the shares "sold" at a price that is not the underlying's price at that minute (here: the official close)
    t = _settled_and_filled(shares=True)
    t["legs"][-1]["exit_price"] = path(D1, 960) + 0.01
    c = _check(_run(cc_plan, [t], store=store), "prices")
    assert not c["ok"] and "shares exit filled at 636.0100, the underlying traded at 636.0000" in c["examples"][0], c
    # a decision after the plan's time is not the time rule on time
    two = _plan(legs=TWO_EXP, exits={"time": "15:00"})
    c = _check(_run(two, [_settled_and_filled()], store=store), "exits")
    assert not c["ok"] and "(expiration, decided as time_exit): its time rule fired on 2025-09-02 15:58, after the plan's 2025-09-02 15:00" in c["examples"][0], c
    # the filled leg names a rule the plan does not have
    c = _check(_run(_plan(legs=TWO_EXP, exits={"time": "15:58"}), [_settled_and_filled(other_reason="stop_loss")], store=store), "exits")
    assert not c["ok"] and "closed by a stop, which the plan does not have" in c["examples"][0], c
    # legs filled by different rules
    t = _settled_and_filled(shares=True)
    t["legs"].insert(1, copy.deepcopy(t["legs"][-1]) | {"exit_reason": "profit_target"})
    c = _check(_run(cc_plan, [t], store=store), "exits")
    assert not c["ok"] and "name different rules (profit_target, time_exit)" in c["examples"][0], c


def test_a_target_or_an_underlying_exit_decided_on_the_day_a_leg_expires_is_judged_by_that_rule():
    """With nothing left to fill (one leg, settled), the record does not name the rule: the time rule is recognised by its moment,
    an exit on the underlying by the move at the decision; a target or a stop cannot be told apart, and the prices at the
    decision are not in the record, so the exit is not checkable (never counted as passed)."""
    store = _OffCloseStore()
    one = [_leg("o", "buy", "put", {"type": "atm"})]
    put = [("o", "buy", "P", 640.0, 1)]
    t = _trade(put, settle=True, exit_signal=_ts(D1, 840))  # decided at 14:00 (the underlying 636: -0.625% from 640)
    c = _check(_run(_plan(legs=one, exits={"profit_target": {"percent": 50}, "time": "15:30"}), [t], store=store), "exits")
    assert c["ok"] and c["checked"] == 0 and "does not say whether the target or the stop decided it" in str(c), c
    assert _check(_run(_plan(legs=one, exits={"underlying_down": 0.5, "time": "15:30"}), [t], store=store), "exits")["checked"] == 1
    # no move that far at the decision, and no target or stop: no rule of the plan decided it, and the plan does not settle
    c = _check(_run(_plan(legs=one, exits={"underlying_down": 1.0, "time": "15:30"}), [t], store=store), "exits")
    assert not c["ok"] and "only `hold_to_expiration`" in c["examples"][0], c
    # the plan's time rule, decided at its moment with the one leg then settled: the time exit filled late within its session
    t = _trade(put, settle=True, exit_signal=_ts(D1, 930))
    res = _run(_plan(legs=one, exits={"time": "15:30"}), [t], store=store)
    assert _check(res, "exits")["ok"] and _check(res, "exits")["checked"] == 1 and _check(res, "late_exits")["ok"]


def test_a_time_exit_decided_before_the_plans_time_fails_even_when_its_fill_comes_after_it():
    """The `timed` branch checked that the fill was at or after the plan's moment and the decision not after it, never that the
    decision was AT it: a time exit fired at 11:00 against a plan's 15:58, filled at 16:00, passed (verifier's tamper.py, on a
    real covered call and on an ordinary deferred time exit)."""
    store = _OffCloseStore()
    cc_plan = _plan(legs=[_leg("a", "sell", "call", {"type": "atm"})], exits={"time": "15:58"}, shares=100)
    assert _check(_run(cc_plan, [_settled_and_filled(shares=True)], store=store), "exits")["ok"]  # decided at 15:58: the time exit
    c = _check(_run(cc_plan, [_settled_and_filled(decided=_ts(D1, 660), shares=True)], store=store), "exits")
    assert not c["ok"] and "its time rule fired on 2025-09-02 11:00, before the plan's 2025-09-02 15:58" in c["examples"][0], c
    c = _check(_run(_plan(legs=TWO_EXP, exits={"time": "15:58"}), [_settled_and_filled(decided=_ts(D1, 660))], store=store), "exits")
    assert not c["ok"] and "before the plan's 2025-09-02 15:58" in c["examples"][0], c
    # an ordinary deferred time exit (no expiration involved): decided at 15:00 and filled at 15:02 passes; decided at 11:00 fails
    plan = _plan(exits={"time": "15:00"})
    assert _check(_run(plan, [_trade(FLY_LEGS, exit=902, exit_signal=_ts(D1, 900))]), "exits")["ok"]
    c = _check(_run(plan, [_trade(FLY_LEGS, exit=902, exit_signal=_ts(D1, 660))]), "exits")
    assert not c["ok"] and "its time rule fired on 2025-09-02 11:00, before the plan's 2025-09-02 15:00" in c["examples"][0], c


def test_shares_beside_settled_options_follow_one_rule_whether_or_not_the_exit_waited():
    """The shares of a covered call whose call is settled: recorded with the settlement's name (held to expiration), they are
    closed at the official close; recorded with the time exit's name, they were sold by that exit at the close at the
    underlying's price of that minute. A covered call closed "at the close" (no exit_signal_ts) was withheld because its
    shares were held to the official close while the same fill after a 15:58 decision was accepted."""
    store = _OffCloseStore()
    one = [_leg("a", "sell", "call", {"type": "atm"})]
    for exits in ({"time": "close"}, {"time": "16:00"}):
        plan = _plan(legs=one, exits=exits, shares=100)
        res = _run(plan, [_settled_and_filled(decided=None, shares=True)], store=store)
        assert res["ok"], (exits, [(c["name"], c["examples"]) for c in res["checks"] if not c["ok"]])
        assert _check(res, "prices")["checked"] == 1 and _check(res, "exits")["checked"] == 1
        # the same trade with its shares at the official close (636.01) while the record says the time exit sold them: wrong price
        t = _settled_and_filled(decided=None, shares=True)
        t["legs"][-1]["exit_price"] = path(D1, 960) + 0.01
        c = _check(_run(plan, [t], store=store), "prices")
        assert not c["ok"] and "shares exit filled at 636.0100, the underlying traded at 636.0000" in c["examples"][0], c
        # sold by the time exit, but not at the close at which the call was settled
        t = _settled_and_filled(decided=None, shares=True)
        t["legs"][-1]["exit_ts"] = _ts(D1, 959)
        c = _check(_run(plan, [t], store=store), "prices")
        assert not c["ok"] and "the options were settled at the close of 2025-09-02, but the shares were sold by time_exit at 2025-09-02 15:59" in c["examples"][0], c
    # held to expiration: the shares are recorded with the settlement and closed at the official close, nothing else
    hold = _plan(legs=one, exits={"hold_to_expiration": True}, shares=100)
    t = _settled_and_filled(decided=None, shares=True, other_reason="expiration")
    t["legs"][-1]["exit_price"] = t["legs"][-1]["exit_mid"] = path(D1, 960) + 0.01
    t["exit_cash"] += 1.0
    t["pnl"] += 1.0
    res = _run(hold, [t], store=store)
    assert res["ok"], [(c["name"], c["examples"]) for c in res["checks"] if not c["ok"]]
    t["legs"][-1]["exit_price"] = t["legs"][-1]["exit_mid"] = path(D1, 960)
    c = _check(_run(hold, [t], store=store), "prices")
    assert not c["ok"] and "shares closed at 636.0000 when the options were settled; the official close of 2025-09-02 is 636.0100" in c["examples"][0], c
    # shares recorded as sold by a time exit the plan does not have at that close (held to expiration, no decision): an exit fault
    c = _check(_run(hold, [_settled_and_filled(decided=None, shares=True)], store=store), "exits")
    assert not c["ok"] and "the shares closed by time_exit at 2025-09-02 16:00 while the options were settled, with no exit decided before the settlement" in c["examples"][0], c
    # and a time exit at 15:00 with no decision recorded: the call should have been closed before it expired, the shares too
    c = _check(_run(_plan(legs=one, exits={"time": "15:00"}, shares=100), [_settled_and_filled(decided=None, shares=True)], store=store), "exits")
    assert not c["ok"] and "only `hold_to_expiration`" in c["examples"][0] and "no time exit of the plan at that close" in c["examples"][0], c


def test_an_exit_the_plan_does_not_contain_fails():
    c = _check(_run(_plan(), [_trade(FLY_LEGS, exit=700, reason="stop_loss")]), "exits")
    assert not c["ok"] and "closed by a stop, which the plan does not have" in c["examples"][0]
    c = _check(_run(_plan(), [_trade(FLY_LEGS, exit=700, reason="margin_call")]), "exits")
    assert not c["ok"] and "not one of the plan's exits" in c["examples"][0]
    c = _check(_run(_plan(), [_trade(FLY_LEGS, settle=True)]), "exits")
    assert not c["ok"] and "only `hold_to_expiration`" in c["examples"][0]
    assert _check(_run(_plan(exits={"hold_to_expiration": True}), [_trade(FLY_LEGS, settle=True)]), "exits")["ok"]
    assert _check(_run(_plan(exits={"time": "close"}), [_trade(FLY_LEGS, settle=True)]), "exits")["ok"]  # a same-day position at the close


def test_options_that_expire_before_the_plans_time_exit_are_settled_and_that_is_no_fault():
    """"Out at the next session's close" on options that expire on the entry day: nothing is left to close then. The
    published convention (an option still open at its expiration is settled) covers it; a time exit that comes BEFORE
    the expiration still has to happen."""
    later = {"time": "close", "sessions_later": 1}
    assert _check(_run(_plan(exits=later), [_trade(FLY_LEGS, settle=True)]), "exits")["ok"]
    assert _check(_run(_plan(exits={"time": "10:30", "sessions_later": 1}), [_trade(FLY_LEGS, settle=True)]), "exits")["ok"]
    assert _check(_run(_plan(exits={"stop_loss": {"percent": 50}, **later}), [_trade(FLY_LEGS, settle=True)]), "exits")["ok"]
    # the same exits on options that expire the NEXT session: the plan's close is the expiration day's close
    week = [_leg(l["id"], l["side"], l["right"], l["strike"], l["quantity"], {"sessions": 1}) for l in BUTTERFLY]
    store = FakeStore(exps={D1: [D1, D2, NEXT_FRI], D2: [D2, NEXT_FRI]})
    assert _check(_run(_plan(week, exits=later), [_trade(FLY_LEGS, settle=True, exp=D2)], store=store), "exits")["ok"]
    # ...but a time exit at 15:00 on the entry day is before the expiration: a settlement in its place is a missed exit
    c = _check(_run(_plan(week, exits={"time": "15:00"}), [_trade(FLY_LEGS, settle=True, exp=D2)], store=store), "exits")
    assert not c["ok"] and "only `hold_to_expiration`" in c["examples"][0]
    c = _check(_run(_plan(exits={"time": "15:00"}), [_trade(FLY_LEGS, settle=True)]), "exits")
    assert not c["ok"], "same day, 15:00: the position had to be closed an hour before it expired"


def test_a_stop_that_fired_at_the_wrong_level_fails():
    # the 640 call bought at 10:00 for 1.00 (+3%) is worth 0.67 at 12:00 (spot 636, 4 hours of time value left): a loss near 37%
    call = [("o", "buy", "C", 640.0, 1)]
    legs = [_leg("o", "buy", "call", {"type": "atm"})]
    t = _trade(call, exit=720, reason="stop_loss")
    assert _check(_run(_plan(legs=legs, exits={"time": "15:00", "stop_loss": {"percent": 30}}), [t]), "exits")["ok"]
    c = _check(_run(_plan(legs=legs, exits={"time": "15:00", "stop_loss": {"percent": 60}}), [t]), "exits")
    assert not c["ok"] and "short of the plan's stop of 61.80 a unit" in c["examples"][0]
    c = _check(_run(_plan(legs=legs, exits={"time": "15:00", "stop_loss": {"multiple": 0.4}}), [t]), "exits")
    assert not c["ok"]
    # a stop given as a multiple above the entry price is on the wrong side for a bought position
    c = _check(_run(_plan(legs=legs, exits={"time": "15:00", "stop_loss": {"multiple": 1.5}}), [t]), "exits")
    assert not c["ok"] and "wrong side for a position bought for a debit" in c["examples"][0]


def test_a_target_needs_the_gain_at_the_recorded_prices():
    put = [("o", "buy", "P", 640.0, 1)]  # 1.00 at 10:00; at 12:00 4.00 intrinsic + 0.67
    legs = [_leg("o", "buy", "put", {"type": "atm"})]
    t = _trade(put, exit=720, reason="profit_target")
    assert _check(_run(_plan(legs=legs, exits={"time": "15:00", "profit_target": {"multiple": 3}}), [t]), "exits")["ok"]
    assert not _check(_run(_plan(legs=legs, exits={"time": "15:00", "profit_target": {"percent": 400}}), [t]), "exits")["ok"]
    assert _check(_run(_plan(legs=legs, exits={"time": "15:00", "profit_target": {"dollars": 300}}), [t]), "exits")["ok"]


def test_an_underlying_exit_needs_the_move():
    call = [("o", "buy", "C", 640.0, 1)]
    legs = [_leg("o", "buy", "call", {"type": "atm"})]
    t = _trade(call, exit=690, reason="custom_exit")  # 11:30: the underlying is at 638, -0.3125%
    assert _check(_run(_plan(legs=legs, exits={"time": "15:00", "underlying_down": 0.3}), [t]), "exits")["ok"]
    c = _check(_run(_plan(legs=legs, exits={"time": "15:00", "underlying_down": 0.5}), [t]), "exits")
    assert not c["ok"] and "moved -0.313% from the entry, short of the plan's fall 0.5%" in c["examples"][0]


# ----------------------------------------------------------------------------- 6. missed exits
def test_a_stop_or_an_underlying_level_passed_before_the_exit_is_a_missed_exit():
    call = [("o", "buy", "C", 640.0, 1)]
    legs = [_leg("o", "buy", "call", {"type": "atm"})]
    t = _trade(call, exit=900)
    res = _run(_plan(legs=legs, exits={"time": "15:00", "stop_loss": {"percent": 20}}), [t])
    c = _check(res, "missed_exits")
    assert not c["ok"] and "past the plan's stop of 20.60" in c["examples"][0]
    assert _check(_run(_plan(legs=legs, exits={"time": "15:00", "stop_loss": {"percent": 90}}), [t]), "missed_exits")["ok"]
    c = _check(_run(_plan(legs=legs, exits={"time": "15:00", "underlying_down": 0.5}), [t]), "missed_exits")
    assert not c["ok"] and "past the plan's fall of 0.5%" in c["examples"][0]
    assert _check(_run(_plan(legs=legs, exits={"time": "15:00", "underlying_up": 0.5}), [t]), "missed_exits")["checked"] == 1


# ----------------------------------------------------------------------------- 7. size
def test_wrong_unit_count_fails():
    res = _run(_plan(size={"type": "contracts", "value": 3}), [_trade(FLY_LEGS, units=2)])
    c = _check(res, "size")
    assert not c["ok"] and "2 units, the plan says 3" in c["examples"][0]
    assert res["trades"][1]["units"] == 3


def test_risk_budget_sizing_is_recomputed_from_the_maximum_loss():
    # butterfly at 10:00: 635C 6.00 bought, 640C 1.00 sold twice, 645C 1.00 bought: a debit (and maximum loss) of 500 a unit at the
    # recorded prices, 527 at the fills plus 5.60 of commissions: any count between budget / 532.60 and budget / 500 passes
    t = _trade(FLY_LEGS, units=2)
    assert _check(_run(_plan(size={"type": "risk_dollars", "value": 1100}), [t]), "size")["ok"]
    c = _check(_run(_plan(size={"type": "risk_dollars", "value": 1600}), [t]), "size")
    assert not c["ok"] and "a risk of 500.00 to 532.60 a unit gives 3 to 3" in c["examples"][0]
    one = _trade(FLY_LEGS, units=1)
    c = _check(_run(_plan(size={"type": "risk_dollars", "value": 300}), [one]), "size")
    assert not c["ok"] and "covers less than one unit" in c["examples"][0]
    assert _check(_run(_plan(size={"type": "risk_dollars", "value": 300, "at_least_one": True}), [one]), "size")["ok"]
    assert _check(_run(_plan(size={"type": "premium_dollars", "value": 1100}), [t]), "size")["ok"]
    assert not _check(_run(_plan(size={"type": "premium_dollars", "value": 500}), [t]), "size")["ok"]


def test_percent_sizing_reinvests_the_closed_trades_pnl():
    t1 = _trade(FLY_LEGS, units=2, tid=1)
    t1["pnl"] = -50_000.0  # the account halves before the second entry (the P&L check fails it; the size check reads it)
    t2 = _trade(FLY_D2, units=1, tid=2, d=D2)  # 470 to 502.50 a unit
    m = _moments(days=(D1, D2))
    size = {"type": "risk_percent", "value": 1.1}  # 1,100 of 100,000, then 550 of 50,000
    c = _check(_run(_plan(size=size), [t1, t2], m), "size")
    assert c["ok"] and c["checked"] == 2
    c = _check(_run(_plan(size=size, account={"reinvest": False}), [t1, t2], m), "size")
    assert not c["ok"] and c["examples"][0].startswith("trade 2: 1 units; a budget of 1,100.00")


# ----------------------------------------------------------------------------- 8. profit and loss
def test_pnl_and_commissions_are_recomputed_to_the_cent():
    t = _trade(FLY_LEGS)
    t["pnl"] += 1.0
    c = _check(_run(_plan(), [t]), "profit_and_loss")
    assert not c["ok"] and "recomputed from the legs' prices" in c["examples"][0]
    c = _check(_run(_plan(costs=dict(COST, commission_per_contract=0.65)), [_trade(FLY_LEGS)]), "profit_and_loss")
    assert not c["ok"] and "commissions 5.60 recorded, 5.20 recomputed" in c["examples"][0]
    # nothing is charged for a leg that expires
    res = _run(_plan(exits={"hold_to_expiration": True}), [_trade(FLY_LEGS, settle=True)])
    assert _check(res, "profit_and_loss")["ok"] and res["trades"][1]["commissions"] == pytest.approx(2.8)


# ----------------------------------------------------------------------------- 9. maximum loss
def test_max_loss_at_expiration_from_first_principles():
    fly = [(True, 635.0, 1, 100.0), (True, 640.0, -2, 100.0), (True, 645.0, 1, 100.0)]
    assert A.max_loss_per_unit(fly, 0, -400.0) == pytest.approx(400.0)
    credit_put_spread = [(False, 600.0, -1, 100.0), (False, 595.0, 1, 100.0)]
    assert A.max_loss_per_unit(credit_put_spread, 0, 150.0) == pytest.approx(350.0)
    assert A.max_loss_per_unit([(False, 600.0, -1, 100.0)], 0, 300.0) == pytest.approx(59_700.0)
    assert A.max_loss_per_unit([(True, 600.0, -1, 100.0)], 0, 300.0) is None
    assert A.max_loss_per_unit([(True, 600.0, -1, 100.0)], 100, 300.0 - 59_000.0) == pytest.approx(59_000.0 - 300.0)  # covered call
    assert A.max_loss_per_unit([(True, 600.0, 1, 100.0), (True, 603.0, -2, 100.0)], 0, -71.0) is None  # ratio: extra short call


def test_a_loss_beyond_the_maximum_is_counted_when_closed_early_and_fails_when_held_to_expiration():
    """The maximum loss is a payoff at expiration. A position closed before expiration at the recorded prices can lose more:
    the audit counts it and says by how much (the record must state the same). One settled at expiration cannot."""
    t = _trade(FLY_LEGS)
    t["pnl"] = -(t["max_loss"] + t["commissions"] + 50.0)
    res = _run(_plan(), [t])
    c = _check(res, "maximum_loss")
    assert c["ok"] and "1 trade closed before expiration lost more than that (the largest by 50.00" in c["detail"]
    assert res["trades"][1]["beyond_max_loss"] == pytest.approx(50.0)
    assert res["summary"]["trades_beyond_max_loss"] == 1 and res["summary"]["largest_loss_beyond_max"] == pytest.approx(50.0)
    fine = _run(_plan(), [_trade(FLY_LEGS)])
    assert fine["summary"]["trades_beyond_max_loss"] == 0 and fine["summary"]["largest_loss_beyond_max"] is None
    assert "beyond_max_loss" not in fine["trades"][1] and "closed before expiration lost more" not in _check(fine, "maximum_loss")["detail"]
    held = _trade(FLY_LEGS, settle=True)
    held["pnl"] = -(held["max_loss"] + held["commissions"] + 50.0)
    res = _run(_plan(exits={"hold_to_expiration": True}), [held])
    c = _check(res, "maximum_loss")
    assert not c["ok"] and "held to expiration and lost" in c["examples"][0] and res["summary"]["trades_beyond_max_loss"] == 0
    t = _trade(FLY_LEGS)
    t["max_loss"] = 100.0
    c = _check(_run(_plan(), [t]), "maximum_loss")
    assert not c["ok"] and "the record's maximum loss 100.0 differs" in c["examples"][0]
    naked = _trade([("o", "sell", "C", 640.0, 1)])
    naked["max_loss"] = 5000.0
    res = _run(_plan(legs=[_leg("o", "sell", "call", {"type": "atm"})]), [naked])
    assert "unbounded" in _check(res, "maximum_loss")["examples"][0] and res["trades"][1]["max_loss"] is None


# ----------------------------------------------------------------------------- 10. prices
def test_fills_are_the_stored_price_made_worse_by_the_plans_slippage():
    t = _trade(FLY_LEGS)
    t["legs"][1]["entry_price"] = t["legs"][1]["entry_mid"] * 1.03  # a sale made at a better price than recorded
    c = _check(_run(_plan(), [t]), "prices")
    assert not c["ok"] and "sold dearer" in c["examples"][0]
    t = _trade(FLY_LEGS)
    t["legs"][0]["entry_print"] = t["legs"][0]["entry_mid"] = 4.50
    c = _check(_run(_plan(), [t]), "prices")
    assert not c["ok"] and "the record's entry price 4.50 is not the stored 6.00" in c["examples"][0]
    t = _trade(FLY_LEGS, pct=3.0, dollars=0.05)
    assert _check(_run(_plan(costs=dict(COST, slippage_dollars=0.05)), [t]), "prices")["ok"]
    assert not _check(_run(_plan(), [t]), "prices")["ok"]


def test_settled_legs_are_checked_against_the_official_close():
    t = _trade([("o", "buy", "P", 640.0, 1)], settle=True)  # 636 at the close: worth 4.00
    plan = _plan(legs=[_leg("o", "buy", "put", {"type": "atm"})], exits={"hold_to_expiration": True})
    assert _check(_run(plan, [t]), "prices")["ok"]
    t["legs"][0]["exit_price"] = 4.5
    c = _check(_run(plan, [t]), "prices")
    assert not c["ok"] and "official close 636.00 is 4.00" in c["examples"][0]


def _covered_call(shares_out=None, out_day=None, out_minute=960):
    """A covered call held to expiration: one call sold at the money at 10:00 on D1 and settled against the official close
    (636), with 100 shares bought at the underlying's price then (640) and sold at that same close."""
    t = _trade([("c", "sell", "C", 640.0, 1)], settle=True)
    s_in = path(D1, 600)
    s_out = path(D1, 960) if shares_out is None else shares_out
    t["legs"].append({"id": "_shares", "kind": "stock", "side": "buy", "ratio": 100.0, "contracts": 100, "multiplier": 1.0,
                      "entry_price": s_in, "entry_mid": s_in, "exit_price": s_out, "exit_mid": s_out,
                      "exit_ts": _ts(out_day or D1, out_minute), "exit_reason": "expiration", "pnl": 100 * (s_out - s_in)})
    return t


def test_shares_end_with_the_options_at_the_official_close_and_nowhere_else():
    plan = _plan(legs=[_leg("c", "sell", "call", {"type": "atm"})], exits={"hold_to_expiration": True}, shares=100)
    assert _check(_run(plan, [_covered_call()]), "prices")["ok"]
    # sold a dollar above the close the call was settled against
    c = _check(_run(plan, [_covered_call(shares_out=637.0)]), "prices")
    assert not c["ok"] and "shares closed at 637.0000 when the options were settled; the official close of 2025-09-02 is 636.0000" in c["examples"][0]
    # kept after the call was settled and sold on the next session, at that session's own price
    c = _check(_run(plan, [_covered_call(shares_out=path(D2, 960), out_day=D2)]), "prices")
    assert not c["ok"] and "the options were settled on 2025-09-02, but the shares were closed on 2025-09-03" in c["examples"][0]
    # bought away from the underlying's price at the entry
    t = _covered_call()
    t["legs"][-1]["entry_price"] = 639.0
    c = _check(_run(plan, [t]), "prices")
    assert not c["ok"] and "shares entry filled at 639.0000, the underlying traded at 640.0000" in c["examples"][0]


def test_shares_closed_with_the_options_before_expiration_are_checked_at_the_underlyings_price_then():
    """Closed at 15:00 with its option, a position's shares are sold at the underlying's price at 15:00 (636), not at the close."""
    t = _trade([("c", "sell", "C", 640.0, 1)])
    s_in, s_out = path(D1, 600), path(D1, 900)
    t["legs"].append({"id": "_shares", "kind": "stock", "side": "buy", "ratio": 100.0, "contracts": 100, "multiplier": 1.0,
                      "entry_price": s_in, "entry_mid": s_in, "exit_price": s_out, "exit_mid": s_out, "exit_ts": _ts(D1, 900),
                      "exit_reason": "time_exit", "pnl": 100 * (s_out - s_in)})
    plan = _plan(legs=[_leg("c", "sell", "call", {"type": "atm"})], shares=100)
    assert _check(_run(plan, [t]), "prices")["ok"]
    t["legs"][-1]["exit_price"] = s_out + 0.25
    c = _check(_run(plan, [t]), "prices")
    assert not c["ok"] and "shares exit filled at 636.2500, the underlying traded at 636.0000" in c["examples"][0]


def test_prices_not_stored_are_not_checkable_and_modeled_prices_are_never_compared():
    st = FakeStore(days=(D1,))
    t = _trade([("o", "buy", "C", 645.0, 1)], d=D2)
    t["legs"][0]["strike"] = 645.0
    res = A.audit(_plan(legs=[_leg("o", "buy", "call", {"type": "atm", "points": -5})]), [t], _moments(days=(D2,)), st)
    c = _check(res, "prices")
    assert c["ok"] and c["checked"] == 0 and "not checkable: 1" in c["detail"]
    res = _run(_plan(), [_trade(FLY_LEGS)], prices="modeled")
    c = _check(res, "prices")
    assert c["ok"] and c["checked"] == 0 and "theoretical" in c["detail"]


def test_end_of_day_quotes_fill_at_the_ask_and_the_bid():
    # the fake chain's put deltas: |delta| = 0.5 + (close - strike) / 20, so 0.30 is the 640 put at a 636 close
    plan = _plan(legs=[_leg("sp", "sell", "put", {"type": "delta", "delta": 0.3}, exp={"days": 3, "pick": "nearest"})],
                 at="close", exits={"time": "close", "sessions_later": 1}, prices="end_of_day")
    st = FakeStore(quotes=True)

    def quote(d, k):
        r = st.read_option_day("SPY", d).filter((pl.col("strike") == k) & (pl.col("right") == "P") & (pl.col("expiration") == NEXT_FRI))
        return r.row(0, named=True)["bid"], r.row(0, named=True)["ask"]
    (b1, a1), (b2, a2) = quote(D1, 640.0), quote(D2, 640.0)
    f_in, f_out = worse(b1, -1), worse(a2, 1)  # sold at the bid, bought back at the ask, each 3% worse
    t = {"id": 1, "strategy": "the position", "units": 1, "signal_ts": _ts(D1, 960), "entry_ts": _ts(D1, 960), "exit_signal_ts": None,
         "exit_ts": _ts(D2, 960), "exit_reason": "custom_exit", "entry_cash": 100 * f_in, "exit_cash": -100 * f_out,
         "commissions": 1.4, "slippage": 100 * (abs(f_in - (a1 + b1) / 2) + abs(f_out - (a2 + b2) / 2)),
         "pnl": 100 * (f_in - f_out) - 1.4, "max_loss": 100 * (640.0 - f_in), "credit": True, "flags": [],
         "legs": [{"id": "sp", "kind": "option", "right": "P", "strike": 640.0, "expiration": NEXT_FRI.isoformat(), "ratio": -1, "contracts": 1,
                   "side": "sell", "multiplier": 100.0, "price_source": "quote", "entry_price": f_in, "entry_bid": b1, "entry_ask": a1,
                   "entry_mid": (a1 + b1) / 2, "exit_price": f_out, "exit_bid": b2, "exit_ask": a2, "exit_mid": (a2 + b2) / 2,
                   "exit_ts": _ts(D2, 960), "exit_reason": "custom_exit"}]}
    m = _moments(minute=960)
    res = A.audit(plan, [t], m, st, prices="end_of_day")
    assert res["ok"], [c["examples"] for c in res["checks"] if not c["ok"]]
    assert _check(res, "strikes")["checked"] == 1 and _check(res, "prices")["checked"] == 1 and _check(res, "expirations")["checked"] == 1
    # the cost figure a result gives: each fill against the price it was taken from (sold at the bid, bought back at the ask),
    # which is less than the engine's own slippage, measured from the middle of the quote
    assert res["summary"]["slippage_recomputed"] == pytest.approx(100 * ((b1 - f_in) + (f_out - a2)))
    assert res["summary"]["slippage_recomputed"] < res["summary"]["slippage"] and res["summary"]["commissions_recomputed"] == pytest.approx(1.4)
    bad = copy.deepcopy(t)
    bad["legs"][0]["exit_price"] = a2  # bought back at the ask without the plan's 3%
    assert "made 3% and $0 worse" in _check(A.audit(plan, [bad], m, st, prices="end_of_day"), "prices")["examples"][0]
    plan["legs"][0]["strike"] = {"type": "delta", "delta": 0.4}
    c = _check(A.audit(plan, [t], m, st, prices="end_of_day"), "strikes")
    assert not c["ok"] and "has delta 0.300; another listed strike was nearer 0.4" in c["examples"][0]


# ----------------------------------------------------------------------------- 11. costs, 12. summary
def test_costs_conformance_and_summary():
    t1, t2 = _trade(FLY_LEGS, tid=1), _trade(FLY_D2, tid=2, d=D2)
    res = _run(_plan(), [t1, t2], _moments(days=(D1, D2)))
    s = res["summary"]
    pnls = [t1["pnl"], t2["pnl"]]
    assert s["trades"] == 2 and s["net_pnl"] == pytest.approx(sum(pnls), abs=0.01)
    assert s["winners"] == sum(p > 0 for p in pnls) and s["losers"] == sum(p < 0 for p in pnls)
    assert s["best_pnl"] == pytest.approx(max(pnls), abs=0.01) and s["median_pnl"] == pytest.approx(sum(pnls) / 2, abs=0.01)
    assert s["total_costs"] == pytest.approx(t1["commissions"] + t2["commissions"] + t1["slippage"] + t2["slippage"], abs=0.01)
    assert _check(res, "costs_conformance")["ok"] and _check(res, "costs_conformance")["checked"] == 4
    # on recorded trades the price a fill is taken from is the trade, which is also the middle: one number
    assert s["slippage_recomputed"] == pytest.approx(t1["slippage"] + t2["slippage"]) and s["commissions_recomputed"] == pytest.approx(t1["commissions"] + t2["commissions"])
    t1["slippage"] += 5
    c = _check(_run(_plan(), [t1, t2], _moments(days=(D1, D2))), "costs_conformance")
    assert not c["ok"] and c["failed"] == 2  # the trade and the total


def test_the_largest_fall_of_the_account_is_worked_out_from_the_trades_only_when_none_is_held_overnight():
    t1, t2 = _trade(FLY_LEGS, tid=1), _trade(FLY_D2, tid=2, d=D2)
    s = _run(_plan(), [t1, t2], _moments(days=(D1, D2)))["summary"]
    cap, v, peak, fall = 100_000.0, 100_000.0, 100_000.0, 0.0
    for p in (t1["pnl"], t2["pnl"]):
        v += p
        peak = max(peak, v)
        fall = max(fall, peak - v)
    assert s["max_drawdown_dollars"] == pytest.approx(fall, abs=0.01) and (fall > 0) == (s["max_drawdown_percent"] > 0)
    # held to the next session: the account's value at the first close is not in the trade records, so nothing is claimed
    legs = [_leg("o", "buy", "call", {"type": "atm"}, exp={"weekday": "fri"})]
    over = _trade([("o", "buy", "C", 640.0, 1)], exp=NEXT_FRI, exit=600, exit_day=D2)
    s = _run(_plan(legs=legs, exits={"time": "10:00", "sessions_later": 1}), [over])["summary"]
    assert "max_drawdown_dollars" not in s


def test_no_trades_gives_an_empty_summary_and_reads_nothing():
    res = A.audit(_plan(), [], _moments(), None)
    assert res["ok"] and res["summary"]["trades"] == 0 and res["summary"]["average_pnl"] is None


def test_option_data_is_read_only_for_sampled_trades(monkeypatch):
    monkeypatch.setattr(A, "SAMPLE", 2)
    st = FakeStore()
    trades = [_trade(FLY_LEGS, tid=i) for i in range(1, 6)]  # five trades on one moment: entries fails, the rest still runs
    res = A.audit(_plan(), trades, _moments(), st)
    assert _check(res, "entries")["failed"] == 4
    assert _check(res, "prices")["checked"] == 2 and "for 2 trades spread over the period (of 5)" in _check(res, "prices")["detail"]
    assert st.option_reads == 1  # one session, read once
    c = _check(res, "strikes")  # the at-the-money strikes need the chain, which is read for the sampled trades only
    assert c["checked"] == 2 and "not checkable: 3 (option data not read for this trade)" in c["detail"]
