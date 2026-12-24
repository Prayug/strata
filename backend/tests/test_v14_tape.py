"""V14 performance: the session tape, the pieces of quiet minutes and the audit's one read of a session give what V13's chain, minute loop and audit
gave, to the last digit. Copy to backend/tests/. Every price here is SYNTHETIC (tests/fix_a_fixture.py, a hand-made store of SPY bars and prints).

On V13 every test of this file fails: there is no session tape, a related plan reads every session again, and the audit reads each one twice."""
from __future__ import annotations

import json
import os
import random
from collections import Counter
from datetime import date

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.store import MarketStore
from strata.engine import engine as E, market as M
from tests import fix_a_fixture as fx, helpers
from tests.test_v13_perf_identity import DAYS, _premium, _spot

try:
    from strata.engine import tape
except ImportError:  # V13: the tests that need it fail, the count of the reads can still be made
    tape = None
COLS = ["ts", "occ", "expiration", "strike", "right", "close", "volume"]
FIELDS = ("ts", "exp", "strike", "is_call", "key", "trade_based", "bid", "ask", "bid_size", "ask_size", "volume", "oi", "quote_ts", "print_start", "under", "mid")
GREEKS = ("_iv", "_delta", "_gamma", "_theta", "_vega")


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    """Irregular prints: some contracts trade every minute, some a few times a session, some start late, two expirations."""
    rng, prints = random.Random(14), []
    for di, d in enumerate(DAYS):
        nxt = DAYS[di + 1] if di + 1 < len(DAYS) else None
        n = cal.session_minutes(d)
        for k in range(494, 507):
            for r in ("C", "P"):
                near = abs(k - 500) <= 4  # the strikes a plan takes trade often; the others now and then, some of them late
                every, first = rng.choice([1, 2] if near else [2, 5, 17, 60]), 0 if near else rng.choice([0, 3, 40, 200])
                for i in range(first, n):
                    if rng.random() < 1 / every:
                        prints.append((d, fx.hm(570 + i + 1), k, r, d, _premium(_spot(d, i), k, r, n - i - 1)))
                        if nxt is not None and i % 4 == 0:
                            prints.append((d, fx.hm(570 + i + 1), k, r, nxt, _premium(_spot(d, i), k, r, n - i - 1 + 390)))
    return fx.build(tmp_path_factory.mktemp("tape"), DAYS, _spot, prints)


def _series(store):
    return M.UnderlyingSeries(store.read_best_bars("SPY", DAYS[0], DAYS[-1]), official=store.official_closes("SPY", DAYS[0], DAYS[-1]))


def _same(a, b, what):
    a, b = np.asarray(a), np.asarray(b)
    assert a.dtype == b.dtype and np.array_equal(a, b, equal_nan=a.dtype.kind == "f"), what


@pytest.mark.parametrize("d", DAYS)
def test_a_row_made_when_it_is_read_is_the_row_of_the_whole_chain(store, d):
    ser = _series(store)
    o, c = (int(x.timestamp()) for x in cal.session_bounds(d))
    bars = store.read_option_bars("SPY", d, columns=COLS)
    for ticks in (list(range(o, c + 1, 60)), [o + 300, o + 5400, c], [c]):
        arrs, stats = M._trade_chain_arrays(bars, ticks, ser, d)
        whole = M.DayChain.from_trade_arrays(arrs, 0.04)
        mine = tape.TapeChain(tape.make_tape(bars, d), ticks, ser, 0.04)
        assert np.array_equal(whole.snap_ts, mine.snap_ts)
        for si in random.Random(3).sample(range(len(whole.snap_ts)), min(25, len(whole.snap_ts))):
            a, b = whole.rows(si), mine.rows(si)
            for f in FIELDS:
                _same(getattr(whole, f)[a], getattr(mine, f)[b], (f, si))
            ra, rb = np.arange(a.start, a.stop), np.arange(b.start, b.stop)
            whole._fill_missing_greeks(ra), mine._fill_missing_greeks(rb)
            for f in GREEKS:
                _same(getattr(whole, f)[ra], getattr(mine, f)[rb], (f, si))
            assert whole.snapshot_at(int(whole.snap_ts[si])) == mine.snapshot_at(int(mine.snap_ts[si])) == si
        for key in np.unique(whole.key).tolist():
            for si in range(0, len(whole.snap_ts), 7):
                i, j = whole.find(si, key), mine.find(si, key)
                assert (i < 0) == (j < 0)
                if i >= 0:
                    for f in FIELDS:
                        _same(getattr(whole, f)[i], getattr(mine, f)[j], (f, si, key))
            assert mine.contract_stats.get(key) == stats.get(key)
        assert mine.find(0, 1) == -1 and mine.contract_stats.get(1) is None


def test_a_file_the_tape_cannot_be_shown_to_read_alike_takes_the_old_way(store):
    d = DAYS[0]
    bars = store.read_option_bars("SPY", d, columns=COLS)
    assert tape.make_tape(bars.head(0), d) == "empty" and tape.make_tape(None, d) == "empty"
    assert tape.make_tape(pl.concat([bars, bars.head(1)]), d) is None  # two bars of one contract at one time
    assert tape.make_tape(bars.with_columns(pl.when(pl.int_range(pl.len()) == 5).then(None).otherwise(pl.col("right")).alias("right")), d) is None
    assert tape.make_tape(bars.with_columns(pl.lit("X").alias("occ")), d) is None  # one symbol for many contracts
    shuffled = tape.make_tape(bars.sample(fraction=1.0, shuffle=True, seed=1), d)
    whole = tape.make_tape(bars, d)
    for f in ("key", "exp", "strike", "is_call", "start", "stop", "end", "px", "cum"):
        _same(getattr(whole, f), getattr(shuffled, f), f)
        assert not getattr(whole, f).flags.writeable


def test_a_session_written_again_is_read_again_and_the_cache_keeps_its_limit(store, tmp_path, monkeypatch):
    prints = [(d, fx.hm(m), 500, "C", d, 2.0) for d in DAYS[:3] for m in range(571, 960)]
    st = fx.build(tmp_path, DAYS[:3], _spot, prints)
    ds = st.option_dataset("SPY", "trade")
    monkeypatch.setattr(tape, "TAPES", tape.TapeCache(10 ** 9))
    a = tape.session_tape(st, "SPY", DAYS[0], ds, ({DAYS[0]}, []))
    assert tape.session_tape(st, "SPY", DAYS[0], ds, ({DAYS[0]}, [])) is a
    p = st.option_path("SPY", DAYS[0], "trade")
    t = os.stat(p)
    pl.read_parquet(p).with_columns(pl.lit(3.0).alias("close")).write_parquet(p)
    os.utime(p, ns=(t.st_atime_ns, t.st_mtime_ns))  # even with the old time: the file's number or size says it is another
    b = tape.session_tape(st, "SPY", DAYS[0], ds, ({DAYS[0]}, []))
    assert b is not a and set(b.px.tolist()) == {3.0} or os.stat(p).st_ino == t.st_ino and os.stat(p).st_size == t.st_size
    small = tape.TapeCache(int(a.nbytes * 1.5))
    monkeypatch.setattr(tape, "TAPES", small)
    for d in DAYS[:3] * 2:
        tape.session_tape(st, "SPY", d, ds, ({d}, []))
        assert small.bytes <= small.limit and small.bytes == sum(v[2] for v in small.kept.values())
    assert len(small.kept) == 1


def _count_reads(monkeypatch):
    seen, real = Counter(), MarketStore.read_option_bars

    def read(self, sym, d, *a, **k):
        import sys
        f, who = sys._getframe(1), "engine"
        while f is not None:
            who = "audit" if f.f_code.co_filename.endswith("audit.py") else who
            f = f.f_back
        seen[(who, d)] += 1
        return real(self, sym, d, *a, **k)
    monkeypatch.setattr(MarketStore, "read_option_bars", read)
    return seen


def _text(rec):
    return json.dumps({k: v for k, v in rec.items() if k != "seconds"}, sort_keys=True, default=str)


def test_a_session_is_read_once_by_the_engine_and_once_by_the_audit_and_not_again_by_a_related_plan(store, monkeypatch):
    period = {"start": DAYS[0].isoformat(), "end": DAYS[-1].isoformat()}
    leg = {"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}
    first = fx.plan(legs=[leg], entry={"at": ["10:00"]}, exits={"profit_target": {"percent": 30}, "stop_loss": {"percent": 30}, "time": "15:30"}, period=period)
    other = fx.plan(legs=[leg], entry={"at": ["10:00"]}, exits={"time": "15:30"}, period=period, costs={"commission_per_contract": 1, "slippage_percent": 2})
    alone = _text(fx.run(store, other, real_audit=True))
    _clear()
    seen = _count_reads(monkeypatch)
    rec = fx.run(store, first, real_audit=True)
    assert rec["status"] == "confirmed" and len(rec["_trades"]) > 8  # more sessions than V13's audit held at once
    assert max(seen.values()) == 1, seen  # V13: the audit's look for missed exits read every session a second time
    seen.clear()
    assert _text(fx.run(store, other, real_audit=True)) == alone and not seen  # the same record as in a process that had read nothing


def test_the_minutes_done_in_one_piece_are_most_of_them_and_the_plain_loop_takes_none(store, monkeypatch):
    runs = []
    real = E.Backtester.run
    monkeypatch.setattr(E.Backtester, "run", lambda self: (runs.append(self), real(self))[1])
    p = fx.plan(legs=[{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}], entry={"at": ["10:00"]},
                exits={"profit_target": {"percent": 300}, "stop_loss": {"percent": 95}, "time": "15:30"}, period={"start": DAYS[0].isoformat(), "end": DAYS[-1].isoformat()})
    fast = fx.run(store, p, real_audit=True)
    monkeypatch.setenv("STRATA_ENGINE_PLAIN_LOOP", "1")
    plain = fx.run(store, p, real_audit=True)
    assert _text(fast) == _text(plain)
    assert runs[0].stretch_minutes[1] > 0.5 * sum(cal.session_minutes(d) for d in DAYS) * 0.5 and runs[1].stretch_minutes == [0, 0]


def _clear():
    from strata.plan import audit as A
    for c in (getattr(tape, "TAPES", None), getattr(A, "KEPT", None)):
        if c is not None:
            c.kept.clear()
            c.bytes = 0
    getattr(E, "SERIES", {}).clear()


def test_prices_stored_again_while_the_process_lives_are_seen_by_the_engine_the_audit_and_the_underlying(tmp_path):
    """A calculation worker lives for hours; the owner downloads a repaired session meanwhile. (Holds on V13, which kept nothing between runs.)"""
    days = DAYS[:6]
    def build(shift):
        return fx.build(tmp_path, days, lambda d, i: _spot(d, i) + shift, [(d, fx.hm(m), k, "C", d, 2.0 + shift / 10 + (m % 7) * 0.05) for d in days for k in range(494, 512) for m in range(571, 960)])
    p = fx.plan(legs=[{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}], entry={"at": ["10:00"]},
                exits={"profit_target": {"percent": 300}, "stop_loss": {"percent": 95}, "time": "15:30"}, period={"start": days[0].isoformat(), "end": days[-1].isoformat()})
    old = fx.run(build(0.0), p, real_audit=True)
    st = build(3.0)
    new = fx.run(st, p, real_audit=True)
    assert old["status"] == new["status"] == "confirmed" and new["_trades"][0]["legs"][0]["strike"] == old["_trades"][0]["legs"][0]["strike"] + 3
    _clear()
    assert _text(new) == _text(fx.run(st, p, real_audit=True))


def _both(monkeypatch, st, p):
    """The run as it is and minute by minute: (record, engine) of each; the records must be equal."""
    runs, real = [], E.Backtester.run
    monkeypatch.setattr(E.Backtester, "run", lambda self: (runs.append(self), real(self))[1])
    fast = fx.run(st, p, real_audit=True)
    monkeypatch.setenv("STRATA_ENGINE_PLAIN_LOOP", "1")
    plain = fx.run(st, p, real_audit=True)
    monkeypatch.delenv("STRATA_ENGINE_PLAIN_LOOP")
    assert _text(fast) == _text(plain) and fast["status"] == "confirmed" and runs[0].stretch_minutes[1] > 0 == runs[1].stretch_minutes[1]
    assert [(x.flags, x.mfe, x.mae, x.peak_pnl) for x in runs[0].account.closed] == [(x.flags, x.mfe, x.mae, x.peak_pnl) for x in runs[1].account.closed]
    return fast, runs[0], runs[1]


def test_a_contract_that_starts_to_trade_late_on_the_next_session_is_counted_minute_by_minute(tmp_path, monkeypatch):
    a, b = DAYS[0], DAYS[1]
    prints = [(a, fx.hm(m), 500, "C", b, 2.0 + (m % 5) * 0.05) for m in range(571, 961)] + [(b, fx.hm(m), 500, "C", b, 2.5 - (m - 630) * 0.004) for m in range(630, 961, 7)]
    prints += [(b, fx.hm(m), 505, "C", b, 0.5) for m in range(571, 961)]  # another contract trades from the first minute
    st = fx.build(tmp_path, [a, b], lambda d, i: 500.0, prints)
    p = fx.plan(legs=[{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"sessions": 1}}], entry={"at": ["15:00"], "max_open": 2},
                exits={"profit_target": {"percent": 300}, "stop_loss": {"percent": 95}, "hold_to_expiration": True}, period={"start": a.isoformat(), "end": b.isoformat()})
    _, fast, plain = _both(monkeypatch, st, p)
    assert fast.diag.missing_marks == plain.diag.missing_marks == 630 - 571  # 09:31 to 10:29: no price yet that session
    assert fast.diag.stale_marks == plain.diag.stale_marks > 0 and "missing_quotes" in fast.account.closed[0].flags


def test_a_minute_whose_prices_may_have_touched_the_target_and_the_stop_is_flagged(tmp_path, monkeypatch):
    days = DAYS[:3]

    def wide(store, sym, ds, price):  # tests.helpers.write_minutes, with one bar a day whose high and low lie 3 dollars beyond its prices
        rows = []
        for d in ds:
            t, prev = int(cal.session_bounds(d)[0].timestamp()), price(d, -1)
            for i in range(cal.session_minutes(d)):
                c, w = price(d, i), 3.0 if i == 120 and d != days[1] else 0.0
                rows.append((t + 60 * i, prev, max(prev, c) + w, min(prev, c) - w, c, 1000.0))
                prev = c
        df = pl.DataFrame(rows, schema=["ts", "open", "high", "low", "close", "volume"], orient="row").with_columns(
            pl.from_epoch("ts", time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC")))
        store.write_minutes(sym, df)
        store.write_daily(sym, helpers.minutes_to_daily(df))
    monkeypatch.setattr(fx, "write_minutes", wide)
    st = fx.build(tmp_path, days, lambda d, i: 500.0, [(d, fx.hm(m), 500, "C", d, 2.0 + (m % 3) * 0.01) for d in days for m in range(571, 961)])
    p = fx.plan(legs=[{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}], entry={"at": ["10:00"]},
                exits={"profit_target": {"percent": 40}, "stop_loss": {"percent": 40}, "time": "15:30"}, period={"start": days[0].isoformat(), "end": days[-1].isoformat()})
    _, fast, plain = _both(monkeypatch, st, p)
    assert ["intrabar_ambiguous" in x.flags for x in fast.account.closed] == [True, False, True]


def test_the_audit_reads_every_stored_bar_of_a_contract_at_its_own_minute(store):
    from strata.plan import audit as A
    data = A._Data(store, "SPY", "intraday")
    for d in DAYS[:3]:
        f = store.read_option_bars("SPY", d, columns=["ts", "expiration", "strike", "right", "close"]).with_columns(pl.col("ts").dt.convert_time_zone("America/New_York"))
        want: dict = {}
        for ts, e, k, r, c in f.iter_rows():
            want.setdefault((e, k, r), {})[ts.hour * 60 + ts.minute] = c
        assert len(want) > 40 and all(data.series(d, e, k, r) == v for (e, k, r), v in want.items())
        assert data.series(d, d, 700.0, "C") == {} and data.series(date(2024, 3, 2), d, 500.0, "C") is None  # not listed; a Saturday
        for e in {e for e, _, _ in want}:
            for r in ("C", "P"):
                assert data.prints(d, e).strikes(r) == sorted(k for e2, k, r2 in want if (e2, r2) == (e, r))


def test_reading_ahead_changes_when_something_is_read_and_never_what(tmp_path):
    ahead = pytest.importorskip("strata.core.ahead", reason="only when the reading ahead was taken")
    import threading
    asked, gate = [], threading.Semaphore(0)

    def read(k, fail):
        asked.append(k)
        gate.acquire()
        if fail:
            raise OSError("no such file")
        return k * 10
    a = ahead.Ahead(read, [(k, (k, k == 5)) for k in range(100)])
    try:
        gate.release(1000)
        assert a.get(0, (0, False)) == 0 and len(a.out) <= a.WINDOW
        assert a.get(3, (3, False)) == 30 and min(a.out) > 3  # 1 and 2 were passed over
        assert a.get(5, (5, True)) is ahead.NOT_READ  # the caller reads it itself and meets the error
        assert a.get(6, (6, True)) is ahead.NOT_READ and a.get(777, ()) is ahead.NOT_READ  # asked for differently, or not at all
        assert [a.get(k, (k, False)) for k in range(7, 100)] == [k * 10 for k in range(7, 100)]
        assert max(asked) == 99 and len(asked) == len(set(asked))
    finally:
        a.close()
