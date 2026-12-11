"""V13 fix (backtest-engine-6): beyond the engine's cap on kept skip signals, a moment without a recorded signal was given the reason
"the engine never reached this moment". A plan run now keeps every skip signal; and should a signal ever be lost, the moment's reason
is said to be unknown and the accounting check fails, instead of a reason being invented. SYNTHETIC fixture.
"""
from __future__ import annotations

from datetime import date

from strata.engine import engine as E
from strata.plan import backtest as B
from tests import fix_a_fixture as fx

MON = date(2024, 3, 4)


def test_the_engine_counts_skip_signals_beyond_its_cap_and_keeps_them_all_when_asked():
    d = E.Diagnostics()
    d.signal_cap = 2
    for i in range(5):
        d.skip_signal(i, i, "k", "why")
    assert len(d.skipped_signals) == 2 and d.signals_not_kept == 3
    d = E.Diagnostics()
    d.signal_cap = None
    for i in range(25000):
        d.skip_signal(i, i, "k", "why")
    assert len(d.skipped_signals) == 25000 and d.signals_not_kept == 0


def _store(tmp_path):
    # the at-the-money call has no print in the five minutes before 10:00: the engine skips the moment and records why
    return fx.build(tmp_path, [MON], lambda d, i: 500.0, [(MON, "11:00", 500, "C", MON, 1.00)])


def _plan():
    leg = {"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}
    return fx.plan(legs=[leg], entry={"at": ["10:00"]}, exits={"time": "15:00"}, period={"start": MON.isoformat(), "end": MON.isoformat()})


def test_a_plan_run_keeps_every_skip_signal(tmp_path, monkeypatch):
    seen = {}
    real = E.Backtester.__init__

    def spy(self, *a, **k):
        real(self, *a, **k)
        seen["cap"] = self.diag.signal_cap
    monkeypatch.setattr(E.Backtester, "__init__", spy)
    rec = fx.run(_store(tmp_path), _plan())
    assert seen["cap"] is None
    assert [s["reason"] for s in rec["entries"]["skipped"]] == ["the chosen contract had not traded in the five minutes before the entry"]


def test_a_lost_skip_signal_is_an_unknown_reason_and_fails_the_accounting_check(tmp_path, monkeypatch):
    def lose(self, *a, **k):  # as if the record were full
        self.signals_not_kept += 1
    monkeypatch.setattr(E.Diagnostics, "skip_signal", lose)
    rec = fx.run(_store(tmp_path), _plan())
    assert [s["reason"] for s in rec["entries"]["skipped"]] == [B.UNKNOWN_SKIP]
    acc = next(c for c in rec["check"]["checks"] if c["name"] == "every entry moment is a trade or skipped with a reason")
    assert not acc["ok"] and "was not kept by the engine" in acc["detail"]
    assert rec["status"] != "confirmed"
