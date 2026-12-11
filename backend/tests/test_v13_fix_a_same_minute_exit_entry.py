"""V13 fix (backtest-engine-1): at one tick every strategy's exits come before any strategy's entries.

A plan compiles to one engine strategy per group of expirations (and per alternative). When a position of one group is sold at
the very minute another group's entry is due, with one position allowed at a time, the entry used to be taken or refused
depending on the order of the groups in the configuration. SYNTHETIC fixtures: every price is chosen by hand.
"""
from __future__ import annotations

from datetime import date

import pytest

from strata.core import calendar as cal
from tests import fix_a_fixture as fx

WEEKS = cal.trading_days(date(2024, 3, 4), date(2024, 3, 22))  # three full weeks, no holiday


@pytest.fixture
def next_session_store(tmp_path):
    # the at-the-money call expiring the next session prints 2.00 before its 15:00 entry and 2.50 before its 15:00 exit
    prints = []
    for i, d in enumerate(WEEKS[:-1]):
        prints += [(d, "15:00", 500, "C", WEEKS[i + 1], 2.00), (WEEKS[i + 1], "15:00", 500, "C", WEEKS[i + 1], 2.50)]
    return fx.build(tmp_path, WEEKS, lambda d, i: 500.0, prints)


@pytest.mark.parametrize("start", ["2024-03-04", "2024-03-08"])  # a Monday, then a Friday: the Friday group comes first
def test_an_entry_at_the_minute_another_groups_position_is_sold_is_taken_whatever_weekday_the_period_starts(next_session_store, start):
    leg = {"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"sessions": 1}}
    p = fx.plan(legs=[leg], entry={"at": ["15:00"], "max_open": 1}, exits={"time": "15:00", "sessions_later": 1}, period={"start": start, "end": "2024-03-21"})
    rec = fx.run(next_session_store, p)
    assert len(rec["_raw"]["config"]["strategies"]) == 2  # Mon-Thu (1 calendar day) and Friday (3 calendar days)
    want = [d.isoformat() for d in WEEKS[:-1] if d.isoformat() >= start]
    assert sorted(t["entry_date"] for t in rec["_trades"]) == want
    assert not [s for s in rec["entries"]["skipped"] if "already open" in s["reason"]]
    assert sum(t["pnl"] for t in rec["_trades"]) == pytest.approx(50.0 * len(want))


def test_two_alternatives_give_the_same_trades_whichever_is_written_first(tmp_path):
    days = WEEKS[:5]
    up = {days[0], days[2]}

    def spot(d, i):
        if d not in days:
            return 500.0
        return (501.0 if d in up else 499.0) if i < 0 else 500.0

    prints = []
    for i, d in enumerate(days[:-1]):
        for r in ("C", "P"):
            prints += [(d, "15:00", 500, r, days[i + 1], 2.00), (days[i + 1], "15:00", 500, r, days[i + 1], 2.50)]
    st = fx.build(tmp_path, days, spot, prints)
    call = {"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"sessions": 1}}
    put = {"id": "p", "side": "buy", "right": "put", "strike": {"type": "atm"}, "expiration": {"sessions": 1}}
    alts = [{"label": "call", "legs": [call], "when": [{"type": "compare", "left": "gap_percent", "op": ">", "right": 0}]},
            {"label": "put", "legs": [put], "when": [{"type": "compare", "left": "gap_percent", "op": "<", "right": 0}]}]
    got = []
    for order in (alts, alts[::-1]):
        p = fx.plan(positions=order, entry={"at": ["15:00"], "max_open": 1}, exits={"time": "15:00", "sessions_later": 1},
                    period={"start": "2024-03-04", "end": "2024-03-07"})
        rec = fx.run(st, p)
        got.append(sorted((t["entry_date"], t["pnl"]) for t in rec["_trades"]))
    assert got[0] == got[1]
    assert [d for d, _ in got[0]] == [d.isoformat() for d in days[:4]]
    assert sum(x for _, x in got[0]) == pytest.approx(200.0)
