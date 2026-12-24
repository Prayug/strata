"""V13 account simulator, verified independently: a second, deliberately plain simulator written from the trade-path contract
(no import of the simulator's loop) is compared with strata.account.simulate on random synthetic paths and rule sets, in both
readings; the event-order cases found by that comparison are pinned down one by one; the Monte Carlo keeps whole days and is
reproducible from its seed; and the pass-rate interval is checked for coverage on dependent synthetic histories whose truth is
known. Every path and history here is synthetic."""
from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta

import numpy as np
import pytest

from strata.account import montecarlo as MC
from strata.account.montecarlo import monte_carlo
from strata.account.passrate import pass_rate
from strata.account.rules import parse_rules
from strata.account.simulate import _R, _run, compile_path, simulate

E = 1e-9


# ----------------------------------------------------------------------------- the independent reference
def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def entered_on(t: dict) -> str:
    """The trading day a trade was entered: as the path says, else its trade date, or the date of its entry when it was held over 24 hours."""
    if t.get("entry_trade_date"):
        return t["entry_trade_date"]
    return min(t["entry_time"][:10], t["trade_date"]) if ts(t["exit_time"]) - ts(t["entry_time"]) > 86400 else t["trade_date"]


def ref(rules: dict, trades: list[dict], mode: str, start: int = 0, commission: float = 0.0, data_end: str | None = None) -> dict:
    """V14: written as a diary. The account is opened on the `start`-th day on which a trade was entered. Then, day by day, what
    happened is taken in clock time: an entry (is the trade allowed?) or a close (what did its life do to the account?); after the last of the day,
    what the rules do at the end of a day. The product instead walks the closes and looks back at the entries: the two share no code."""
    S = rules["starting_balance"]
    tgt = rules.get("profit_target")
    dd = rules.get("drawdown")
    kind = dd["kind"] if dd else None
    amt = dd["amount"] if dd else None
    cap = S + dd["stops_rising_at"] if dd and dd.get("stops_rising_at") is not None else math.inf
    dl = rules.get("daily_loss_limit")
    pl = rules.get("position_limit")
    cons = rules.get("consistency")
    min_days = rules.get("min_trading_days", 0)
    max_days = rules.get("max_trading_days")
    max_cal = rules.get("max_calendar_days")
    po = rules.get("payout")

    entry_days = sorted({entered_on(t) for t in trades})
    if start >= len(entry_days):
        return {"status": "none"}
    first = entry_days[start]
    mine = [t for t in trades if entered_on(t) >= first]
    d0 = date.fromisoformat(first)
    final = None if max_cal is None else date.fromordinal(d0.toordinal() + max_cal - 1).isoformat()  # ISO dates compare as text

    bal = S
    hwm = S  # the reference of a trailing threshold
    ndays = 0
    best = 0.0
    on: list = []  # the trades that are open
    since = 0
    paid = 0.0
    taken = 0

    def thr():
        return -math.inf if kind is None else min((S if kind == "static" else hwm) - amt, cap)

    def res(status, rule, day):
        return {"status": status, "rule": rule, "day": day, "trading_days": ndays, "balance": round(bal, 2), "paid": round(paid, 2), "taken": taken}

    def ruin():  # which rule a balance at the bottom breaks: the drawdown, or no rule at all because the money is gone
        return "drawdown" if thr() >= 0 else "no_money"

    for dstr in sorted({entered_on(t) for t in mine} | {t["trade_date"] for t in mine}):
        if final is not None and dstr > final:
            return res("failed", "max_calendar_days", final)
        diary = [(ts(t["entry_time"]), 1, ts(t["exit_time"]), n, t) for n, t in enumerate(mine) if entered_on(t) == dstr]
        diary += [(ts(t["exit_time"]), 0, ts(t["entry_time"]), n, t) for n, t in enumerate(mine) if t["trade_date"] == dstr]
        day_open = bal
        lim = day_open - dl["amount"] if dl else -math.inf
        stopped = False
        traded = False
        for _, is_entry, _, _, t in sorted(diary, key=lambda e: e[:4]):
            c = t.get("contracts", 1)
            if is_entry:
                if stopped:
                    continue
                if pl and c + sum(o.get("contracts", 1) for o in on) > pl["contracts"] + E:
                    if pl.get("over_limit", "reject_trade") == "fail":
                        return res("failed", "position_limit", dstr)
                    continue
                on.append(t)
                continue
            if not any(o is t for o in on):
                continue
            on = [o for o in on if o is not t]
            taken += 1
            if not traded:
                traded = True
                ndays += 1
            fee = commission * c
            pnl = t["pnl"] - fee
            if t.get("marks"):
                bars = [(m["low"] - fee, m["high"] - fee, m["close"] - fee) for m in sorted(t["marks"], key=lambda m: ts(m["time"]))]
            elif t.get("mae") is not None and t.get("mfe") is not None:
                bars = [(min(t["mae"] - fee, pnl, 0.0), max(t["mfe"] - fee, pnl, 0.0), pnl)]
            else:
                bars = [(min(0.0, pnl), max(0.0, pnl), pnl)]
            if stopped:  # open when the day was stopped: closed then, for the worst it ever stood at in one reading, the best in the other
                worst_ever = min([0.0, pnl] + [b[0] for b in bars])
                best_ever = max([0.0, pnl] + [b[1] for b in bars])
                bal += worst_ever if mode == "con" else best_ever
                if bal <= max(thr(), 0.0) + E:
                    return res("failed", ruin(), dstr)
            else:
                entry_bal = bal
                outcome = None  # None = ran to exit; ("stop", fill) ; ("fail", rule)
                for lo, hi, cl in bars:
                    for v in ([hi, lo, cl] if mode == "con" else [lo, hi, cl]):
                        eq = entry_bal + v
                        bottom = max(thr(), 0.0)
                        hit_dd = eq <= bottom + E
                        hit_dl = eq <= lim + E
                        if hit_dd or hit_dl:
                            if hit_dd and bottom >= lim:  # the higher level is met first on the way down
                                outcome = ("fail", ruin())
                            elif dl["on_breach"] == "fail":
                                outcome = ("fail", "daily_loss_limit")
                            else:
                                outcome = ("stop", lo if mode == "con" else lim - entry_bal)
                            break
                        if kind == "trailing_intraday" and eq > hwm:
                            hwm = eq
                    if outcome:
                        break
                if outcome and outcome[0] == "fail":
                    return res("failed", outcome[1], dstr)
                if outcome:
                    bal = entry_bal + outcome[1]
                    stopped = True
                    if bal <= max(thr(), 0.0) + E:
                        return res("failed", ruin(), dstr)
                else:
                    bal = entry_bal + pnl
                    bottom = max(thr(), 0.0)
                    hit_dd, hit_dl = bal <= bottom + E, bal <= lim + E
                    if hit_dd and (bottom >= lim or dl["on_breach"] == "stop_for_day"):
                        # at or under the drawdown threshold (or $0) on the closed balance: the account is over whichever level came first,
                        # unless a daily limit set to fail is the higher level
                        return res("failed", ruin(), dstr)
                    if hit_dl:
                        if dl["on_breach"] == "fail":
                            return res("failed", "daily_loss_limit", dstr)
                        stopped = True
            if kind == "trailing_intraday" and bal > hwm:
                hwm = bal
            if tgt is not None and bal - S >= tgt - E and ndays >= min_days:
                if cons is None or max(best, bal - day_open) <= cons["max_day_percent"] / 100 * (bal - S) + E:
                    return res("passed", None, dstr)
        if not traded:
            continue
        best = max(best, bal - day_open)
        since += 1
        if kind == "trailing_end_of_day" and bal > hwm:
            hwm = bal
        if po and since >= po.get("min_trading_days_between", 0) and bal - S - po.get("buffer", 0) >= max(po.get("threshold", 0), E):
            w = bal - S - po.get("buffer", 0)
            bal -= w
            paid += w * po["profit_split_percent"] / 100
            since = 0
            if kind and bal <= thr() + E:
                return res("failed", "drawdown", dstr)
        if max_days is not None and ndays >= max_days:
            return res("failed", "max_trading_days", dstr)
    ended = max(t["trade_date"] for t in mine)
    if final is not None and final <= max(ended, data_end or ended):  # its last day is in the data, whether or not anything was traded then
        return res("failed", "max_calendar_days", final)
    return res("unresolved", None, ended)


# ----------------------------------------------------------------------------- random synthetic rules and paths
def rnd_rules(rng: random.Random, with_payout: bool = False) -> dict:
    r = {"starting_balance": 10000}
    k = rng.choice(["static", "trailing_end_of_day", "trailing_intraday", None])
    if k:
        d = {"kind": k, "amount": rng.choice([300, 500, 800, 1000])}
        if k != "static" and rng.random() < 0.4:
            d["stops_rising_at"] = rng.choice([0, 100, 200])
        r["drawdown"] = d
    if rng.random() < 0.5:
        r["daily_loss_limit"] = {"amount": rng.choice([200, 300, 400, 500]), "on_breach": rng.choice(["stop_for_day", "fail"])}
    if with_payout:
        r["payout"] = {"profit_split_percent": 80, "threshold": rng.choice([0, 100, 300]), "buffer": rng.choice([0, 200, 600, 1200]),
                       "min_trading_days_between": rng.choice([0, 2, 5])}
    elif rng.random() < 0.8:
        r["profit_target"] = rng.choice([300, 600, 1000, 1500])
        if rng.random() < 0.3:
            r["consistency"] = {"max_day_percent": rng.choice([30, 50, 80])}
        if rng.random() < 0.4:
            r["min_trading_days"] = rng.choice([1, 3, 5])
    if rng.random() < 0.2:
        r["max_trading_days"] = max(r.get("min_trading_days", 0), rng.choice([5, 10, 20]))
    if rng.random() < 0.1:
        r["max_calendar_days"] = rng.choice([7, 14, 30])
    if rng.random() < 0.2:
        r["position_limit"] = {"contracts": rng.choice([1, 2, 3]), "over_limit": rng.choice(["reject_trade", "fail"])}
    if not any(x in r for x in ("drawdown", "daily_loss_limit", "profit_target", "payout")):
        r["drawdown"] = {"kind": "static", "amount": 500}
    return r


def rnd_path(rng: random.Random, levels=("marks", "mae_mfe", "exit_only")) -> list[dict]:
    out = []
    d = date(2025, 1, 6)
    for _ in range(rng.randint(0, 25)):
        d += timedelta(days=rng.choice([1, 1, 1, 3]))
        h = 14
        for _ in range(rng.randint(1, 3)):
            lvl = rng.choice(levels)
            n = rng.randint(1, 4)
            pnl = 0.0
            t = {"trade_date": d.isoformat(), "contracts": rng.choice([1, 1, 2]), "costs": 0.0}
            m = []
            u = 0.0
            for i in range(n):
                lo = u - rng.choice([0, 50, 100, 200, 300, 400])
                hi = u + rng.choice([0, 50, 100, 200, 300, 400])
                c = rng.choice([lo, hi, (lo + hi) / 2, lo + 50 if lo + 50 <= hi else lo])
                m.append({"time": f"{d.isoformat()}T{h:02d}:{10 + i:02d}:00Z", "low": lo, "high": hi, "close": c})
                u = c
            pnl = u - rng.choice([0, 0, 0, 20, 100, 400, 900])  # sometimes an exit cost below the last mark
            t.update({"entry_time": f"{d.isoformat()}T{h:02d}:00:00Z", "exit_time": f"{d.isoformat()}T{h:02d}:50:00Z", "pnl": pnl})
            if lvl == "marks":
                t["marks"] = m
            elif lvl == "mae_mfe":
                t["mae"] = min(0.0, min(x["low"] for x in m))
                t["mfe"] = max(0.0, max(x["high"] for x in m))
            out.append(t)
            h += 1
    return out




def rnd_held(rng: random.Random) -> list[dict]:
    """Trades of any length at any hour: many are open at the same time, and some are held for days (V14)."""
    out, d = [], datetime(2025, 1, 6)
    for _ in range(rng.randint(1, 25)):
        d += timedelta(minutes=rng.choice([5, 40, 90, 300, 1500, 4000]))
        close = d + timedelta(minutes=rng.choice([10, 30, 60, 240, 1440, 5000]))
        pnl = float(rng.choice([-900, -400, -200, -100, 100, 200, 300, 600]))
        t = {"entry_time": d.isoformat() + "Z", "exit_time": close.isoformat() + "Z", "trade_date": close.date().isoformat(), "contracts": rng.choice([1, 1, 2]), "pnl": pnl, "costs": 0.0}
        if rng.random() < 0.8 or d.date() != close.date() and close - d <= timedelta(days=1):  # one held over a night says so, unless its length does
            t["entry_trade_date"] = d.date().isoformat()
        if rng.random() < 0.8:
            t["mae"], t["mfe"] = min(0.0, pnl) - rng.choice([0, 50, 200, 500]), max(0.0, pnl) + rng.choice([0, 50, 200, 500])
        out.append(t)
    rng.shuffle(out)  # a path may be given in any order
    return out


def _theirs(rules: dict, trades: list[dict], worst: bool, start: int, data_end: str | None = None) -> dict:
    r = parse_rules(rules)
    o = _run(compile_path(trades, 1.0, r.fees.commission_per_contract, data_end), start, _R(r), worst=worst)
    return {"status": o["status"], "rule": o["rule"], "day": o["day"], "trading_days": o["trading_days"], "balance": o["balance"], "paid": o.get("paid_to_trader", 0.0),
            "taken": o["trades_taken"]}


@pytest.mark.parametrize("seed,with_payout,make", [(1, False, rnd_path), (2, False, rnd_path), (3, True, rnd_path), (4, False, rnd_held), (5, True, rnd_held)])
def test_simulator_agrees_with_an_independent_reference_in_both_readings(seed, with_payout, make):
    rng = random.Random(seed)
    compared, ends = 0, set()
    for _ in range(400):
        rules, path = rnd_rules(rng, with_payout), make(rng)
        if rng.random() < 0.15:  # a small account, which can lose all it has
            rules["starting_balance"] = rng.choice([400, 900, 1500])
        n = len({entered_on(t) for t in path})
        if not n:
            continue
        data_end = rng.choice([None, "2025-03-10"])
        for start in {0, rng.randrange(n)}:
            for mode in ("con", "opt"):
                a, b = _theirs(rules, path, mode == "con", start, data_end), ref(rules, path, mode, start, data_end=data_end)
                keys = ["status", "rule", "day", "trading_days"] + (["balance", "taken"] if a["status"] != "failed" else []) + (["paid"] if with_payout else [])
                assert all(a[k] == b[k] for k in keys), (mode, start, rules, a, b)
                compared += 1
                ends.add(a["rule"] or a["status"])
    assert compared > 1000
    assert {"no_money", "drawdown", "daily_loss_limit", "position_limit", "max_calendar_days", "max_trading_days", "unresolved"} <= ends


# ----------------------------------------------------------------------------- event-order cases
def T(day: str, pnl: float, marks: list | None = None, hour: int = 15, contracts: float = 1, exit_day: str | None = None, exit_hour: int | None = None,
      trade_date: str | None = None, **kw) -> dict:
    t = {"entry_time": f"{day}T{hour:02d}:00:00Z", "exit_time": f"{exit_day or day}T{(exit_hour if exit_hour is not None else hour + 1):02d}:00:00Z",
         "trade_date": trade_date or day, "pnl": pnl, "costs": 0.0, "contracts": contracts, **kw}
    if marks is not None:
        t["marks"] = [{"time": f"{day}T{hour:02d}:{10 + i:02d}:00Z", "low": lo, "high": hi, "close": c} for i, (lo, hi, c) in enumerate(marks)]
    return t


def test_a_closed_balance_at_the_drawdown_threshold_fails_even_when_the_daily_limit_came_first():
    # the marks never reach the day's limit (9,950); the exit (its costs) closes at 9,000, the static threshold: the account is over
    path = [T("2025-03-03", -1000.0, marks=[(-40, 0, -40)]), T("2025-03-04", 50.0, marks=[(0, 50, 50)])]
    out = simulate({"starting_balance": 10000, "drawdown": {"kind": "static", "amount": 1000}, "daily_loss_limit": {"amount": 50, "on_breach": "stop_for_day"}}, path)
    assert out["decided"] and out["status"] == "failed" and out["rule"] == "drawdown" and out["day"] == "2025-03-03"


def test_a_payout_that_leaves_the_balance_on_the_threshold_ends_the_account_that_day():
    # intraday trailing locked at the start: +600 then a payout of everything above the start puts the balance on the threshold
    rules = {"starting_balance": 10000, "drawdown": {"kind": "trailing_intraday", "amount": 500, "stops_rising_at": 0}, "payout": {"profit_split_percent": 80}}
    out = simulate(rules, [T("2025-03-03", 600.0, marks=[(0, 300, 300), (300, 600, 600)])])
    assert out["status"] == "failed" and out["rule"] == "drawdown" and out["day"] == "2025-03-03" and out["paid_to_trader"] == 480
    assert any("payout" in e.get("cause", "") for e in out["events"])
    kept = simulate({**rules, "payout": {"profit_split_percent": 80, "buffer": 100}}, [T("2025-03-03", 600.0, marks=[(0, 300, 300), (300, 600, 600)])])
    assert kept["status"] == "unresolved" and kept["balance"] == 10100


def test_exit_only_record_is_of_the_run_that_decided_not_of_a_conservative_run_that_was_never_given():
    path = [T(f"2025-03-0{3 + i}", p) for i, p in enumerate([600.0, -300.0, -900.0])]
    out = simulate({"starting_balance": 10000, "drawdown": {"kind": "trailing_intraday", "amount": 500}}, path)
    assert out["decided"] and out["status"] == "failed" and out["day"] == "2025-03-05"
    assert [e["day"] for e in out["events"] if e["event"] == "failed"] == ["2025-03-05"] and len(out["daily"]) == 3
    assert out["daily_is_of"].startswith("the optimistic run")


def test_parametric_trades_straight_to_their_result_have_one_reading_under_an_intraday_trailing_drawdown():
    out = monte_carlo({"starting_balance": 10000, "profit_target": 1000, "drawdown": {"kind": "trailing_intraday", "amount": 100}}, method="parametric",
                      win_rate=0.5, avg_win=150, avg_loss=50, n_sims=300, horizon_days=100)
    assert out["accounts_where_the_two_readings_differ"] == 0 and out["conservative"] == out["optimistic"]
    assert out["conservative"]["pass_percent"] > 0


def test_a_bar_that_makes_a_new_high_and_breaches_is_not_decided():
    # one bar: high +600, low -150. High first raises the intraday threshold to 10,100 and the low ends the account; low first
    # (9,850 > 9,500) survives and the bar closes at +500 over the threshold its own high set
    out = simulate({"starting_balance": 10000, "drawdown": {"kind": "trailing_intraday", "amount": 500}}, [T("2025-03-03", 500.0, marks=[(-150, 600, 500)])])
    assert not out["decided"] and out["conservative"]["status"] == "failed" and out["optimistic"]["status"] == "unresolved"


def test_target_and_drawdown_in_one_bar_is_a_failure_because_the_target_is_never_read_on_unrealised_profit():
    out = simulate({"starting_balance": 10000, "profit_target": 500, "drawdown": {"kind": "static", "amount": 300}}, [T("2025-03-03", 600.0, marks=[(-300, 900, 600)])])
    assert out["decided"] and out["status"] == "failed" and out["rule"] == "drawdown"


def test_a_daily_loss_limit_hit_exactly_stops_the_day():
    rules = {"starting_balance": 10000, "daily_loss_limit": {"amount": 300, "on_breach": "stop_for_day"}}
    path = [T("2025-03-03", -100.0, marks=[(-300, 0, -100)]), T("2025-03-03", 200.0, hour=17), T("2025-03-04", 50.0, marks=[(0, 50, 50)])]
    out = simulate(rules, path)
    assert out["decided"] and out["daily_limit_stops"] == 1 and out["trades_not_taken_after_a_stop"] == 1
    assert out["balance"] == 9750  # closed at the limit (-300) in both readings: the low is the limit itself
    assert simulate(rules, [T("2025-03-03", -100.0, marks=[(-299.99, 0, -100)])])["daily_limit_stops"] == 0


def test_a_trade_across_midnight_counts_on_its_trade_date_and_holds_its_contracts_into_the_next_day():
    # entered 22:00 UTC on the 3rd, closed 02:00 UTC on the 4th, counted on the 4th (an exchange trade date); a second trade at
    # 01:00 on the 4th would put 2 contracts on against a limit of 1
    a = T("2025-03-03", 100.0, hour=22, exit_day="2025-03-04", exit_hour=2, trade_date="2025-03-04", mae=-50.0, mfe=120.0)
    b = T("2025-03-04", 100.0, hour=1, mae=-10.0, mfe=100.0)
    out = simulate({"starting_balance": 10000, "position_limit": {"contracts": 1}}, [a, b])
    assert out["start_day"] == "2025-03-04" and out["trading_days"] == 1 and out["trades_over_position_limit"] == 1 and out["balance"] == 10100


def test_zero_trades_one_trade_and_fees_larger_than_the_profit():
    rules = {"starting_balance": 10000, "profit_target": 1, "fees": {"commission_per_contract": 10}}
    assert simulate(rules, [])["status"] == "no_trades"
    one = simulate(rules, [T("2025-03-03", 5.0, contracts=1)])
    assert one["decided"] and one["status"] == "unresolved" and one["balance"] == 9995


# ----------------------------------------------------------------------------- Monte Carlo
def _history(days: int, per_day: int = 2) -> list[dict]:
    """Synthetic: every day's trades share one sign (+100 or -100), so the dependence inside a day is total."""
    rng = random.Random(4)
    out, d = [], date(2024, 1, 1)
    for i in range(days):
        while d.weekday() >= 5:
            d += timedelta(days=1)
        s = rng.choice([1, -1])
        out += [T(d.isoformat(), 100.0 * s, hour=14 + j, mae=min(0.0, 100.0 * s), mfe=max(0.0, 100.0 * s)) for j in range(per_day)]
        d += timedelta(days=1)
    return out


def test_block_resampling_draws_whole_historical_days_in_order_and_is_reproducible(monkeypatch):
    hist = _history(60)
    path = compile_path(hist)
    index = {ts: i for i, (_, _, ts) in enumerate(path.days)}
    made: list = []

    class Spy(MC._Days):
        def __init__(self, *a):
            super().__init__(*a)
            made.append(self.made)

    monkeypatch.setattr(MC, "_Days", Spy)
    rules = {"starting_balance": 10000, "profit_target": 1500, "drawdown": {"kind": "static", "amount": 1500}}
    a = monte_carlo(rules, hist, method="block_days", n_sims=200, horizon_days=60, block_days=5, seed=3)
    seq = [[index[ts] for _, _, ts in m] for m in made]  # every simulated day is one historical day, its trades kept together
    assert sum(map(len, seq)) > 1000
    for s in seq:
        for j in range(0, len(s) - 1):
            if j % 5 != 4:  # inside a block the days are consecutive historical days (wrapping at the end)
                assert s[j + 1] == (s[j] + 1) % len(path.days)
    assert monte_carlo(rules, hist, method="block_days", n_sims=200, horizon_days=60, block_days=5, seed=3) == a
    assert monte_carlo(rules, hist, method="block_days", n_sims=200, horizon_days=60, block_days=5, seed=4) != a


# ----------------------------------------------------------------------------- pass-rate interval coverage
def test_pass_rate_interval_is_not_understated_on_dependent_histories_with_a_known_truth():
    # trades of N(+-60, 150) whose sign of drift persists (switches with probability 0.05 a day); target 800, static 800. The truth for
    # a start at a random moment of this process is 50% by symmetry. The binomial interval covers it far less often than 95%.
    rng = np.random.default_rng(11)
    rules = {"starting_balance": 10000, "profit_target": 800, "drawdown": {"kind": "static", "amount": 800}}
    days, d = [], date(2001, 1, 1)
    while len(days) < 400:
        if d.weekday() < 5:
            days.append(d.isoformat())
        d += timedelta(days=1)
    cover = binom = 0
    H = 60
    for h in range(H):
        s, pnl = rng.integers(0, 2), []
        for _ in days:
            pnl.append(float(rng.normal(60 if s else -60, 150)))
            s = 1 - s if rng.random() < 0.05 else s
        trades = [{"entry_time": f"{dy}T15:00:00Z", "exit_time": f"{dy}T16:00:00Z", "trade_date": dy, "pnl": v, "costs": 0, "contracts": 1,
                   "mae": min(0.0, v), "mfe": max(0.0, v)} for dy, v in zip(days, pnl)]
        out = pass_rate(rules, trades, n_boot=500, seed=h)
        iv, c = out["interval_95"], out["conservative"]
        cover += iv["low_percent"] <= 50 <= iv["high_percent"]
        k, n = c["passed"], c["passed"] + c["failed"]
        se = 100 * math.sqrt(k / n * (1 - k / n) / n)
        binom += abs(100 * k / n - 50) <= 1.96 * se
    assert binom / H < 0.5          # the dependence is real: an interval that ignores it is badly too narrow
    # measured here (400 starts, about 7 blocks): 80%; the median-block percentile interval used before: 67% (68% with the t widening
    # alone). Longer histories cover better (86% to 90% at 500 starts, 96% at 1,500): few blocks still leave it somewhat narrow
    assert cover / H >= 0.75
