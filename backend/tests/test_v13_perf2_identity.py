"""V13 performance, second round: quiet minutes and the chain built without its two sorts give the plain loop's result, to the last
digit.

Quiet minutes (Backtester._quiet_shape): for a research plan, a minute that is not one of the session's entry moments, with no
order working, and at which no position's clock exit has been reached, is not evaluated rule by rule. The positions are still
marked and the account still recorded at every minute. STRATA_ENGINE_PLAIN_LOOP=1 evaluates every minute, as before.

The test is differential and randomised with a fixed seed: plan shapes are drawn (legs, expirations, one to four entries a day,
every kind of exit, sizes, accounts, costs), each is run on the fast paths and on the plain loop, and everything is compared: the
plan's record (trades, figures, equity curve, entries and skips, the checks), and under it the engine's own result (trades, the
daily account, the account at every minute, diagnostics, the event log) and every position as the engine left it (best profit,
flags, each leg's last prices, implied volatility and greeks).

Every price in this file is SYNTHETIC: a hand-made store of SPY one-minute bars and option trade prints (tests/fix_a_fixture.py),
nothing from the market.
"""
from __future__ import annotations

import dataclasses
import json
import math
import os
import random
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.engine import engine as E
from strata.engine import market as M
from strata.engine.models import BacktestConfig
from strata.plan import backtest as B
from tests import fix_a_fixture as fx

DAYS = cal.trading_days(date(2024, 3, 4), date(2024, 3, 15))  # two full weeks, no holiday
STRIKES = range(494, 507)
N_DRAWN = 40
N_PLANS = N_DRAWN + 6  # and the fixed shapes of _fixed()
SEED = 20261211


def _spot(d: date, i: int) -> float:
    """SYNTHETIC: a wave around 500 that differs by session, so that targets, stops and underlying moves are reached on some
    sessions and not on others."""
    k = DAYS.index(d) if d in DAYS else 0
    i = max(i, 0)
    return round(500.0 + (k % 3 - 1) * 0.9 + 2.4 * math.sin(i / (23.0 + 7 * (k % 4))) + 0.005 * i * (1 if k % 2 else -1), 2)


def _premium(spot: float, k: float, right: str, minutes_left: float) -> float:
    """SYNTHETIC option price: intrinsic value plus a time value that shrinks toward the close."""
    intr = max(spot - k, 0.0) if right == "C" else max(k - spot, 0.0)
    return round(intr + 0.6 * math.sqrt(max(minutes_left, 1.0) / 390.0) * math.exp(-abs(spot - k) / 3.0) + 0.02, 2)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    prints = []
    for di, d in enumerate(DAYS):
        nxt = DAYS[di + 1] if di + 1 < len(DAYS) else None
        fri = d + timedelta(days=4 - d.weekday())
        n = cal.session_minutes(d)
        for i in range(n):
            # a print every 2 minutes for most contracts, every 7 or 11 for the outer strikes, none at all for some stretches:
            # stale marks, missing marks and gaps happen
            end_minute = 570 + i + 1
            s = _spot(d, i)
            for k in STRIKES:
                every = 11 if abs(k - 500) >= 5 else 7 if abs(k - 500) >= 3 else 2
                if i % every or (k % 4 == 1 and 200 <= i < 230):
                    continue
                for r in ("C", "P"):
                    prints.append((d, fx.hm(end_minute), k, r, d, _premium(s, k, r, n - i - 1)))
                    if nxt is not None and i % 4 == 0:
                        prints.append((d, fx.hm(end_minute), k, r, nxt, _premium(s, k, r, n - i - 1 + 390)))
                    if fri not in (d, nxt) and i % 6 == 0:
                        prints.append((d, fx.hm(end_minute), k, r, fri, _premium(s, k, r, n - i - 1 + 390 * (fri - d).days)))
    return fx.build(tmp_path_factory.mktemp("perf2_identity"), DAYS, _spot, prints)


def _draw(rng: random.Random) -> dict:
    """One plan shape (the arguments of fix_a_fixture.plan). Most are plans that run; a few are plans the plan layer refuses, and
    both runs must then refuse with the same words."""
    exp = rng.choice([{"days": 0}, {"days": 0}, {"days": 0}, {"sessions": 1}, {"sessions": 1}, {"days": 4, "pick": "nearest"}])
    leg = lambda i, side, right, strike: {"id": i, "side": side, "right": right, "strike": strike, "expiration": exp}  # noqa: E731
    atm = {"type": "atm"}
    shape = rng.choice(["call", "put", "call", "short put", "put credit", "call debit", "straddle"])
    legs = {"call": [leg("call", "buy", "call", atm)], "put": [leg("put", "buy", "put", {"type": "atm", "strikes": rng.choice([0, 1, -1])})],
            "short put": [leg("sp", "sell", "put", {"type": "atm", "strikes": -1})],
            "put credit": [leg("sp", "sell", "put", atm), leg("lp", "buy", "put", {"type": "from_leg", "leg": "sp", "points": -rng.choice([2, 3])})],
            "call debit": [leg("lc", "buy", "call", atm), leg("sc", "sell", "call", {"type": "from_leg", "leg": "lc", "points": rng.choice([2, 4])})],
            "straddle": [leg("call", "buy", "call", atm), leg("put", "buy", "put", {"type": "from_leg", "leg": "call", "points": 0})]}[shape]
    times = sorted(rng.sample(["09:35", "09:50", "10:00", "10:30", "11:15", "12:00", "13:00", "14:00", "15:00", "15:40"], rng.choice([1, 1, 2, 3, 4])))
    last = fx.mk(times[-1])
    entry: dict = {"at": times}
    if len(times) > 1 or exp != {"days": 0} or rng.random() < 0.3:
        entry["max_open"] = rng.choice([1, 2, 3, 4])
    # a clock after the last entry and a holding time that ends inside the session, nine times in ten (the tenth is refused)
    clocks = [c for c in ("10:35", "12:30", "14:45", "15:30", "15:55") if fx.mk(c) > last or rng.random() < 0.1]
    clock = rng.choice(clocks or ["15:55"])
    after = rng.choice([m for m in (7, 20, 45, 120) if last + m <= 955 or rng.random() < 0.1] or [7])
    kind = rng.choice(["time", "time", "time", "after", "after", "hold", "hold", "target", "stop", "target+stop", "target+stop", "underlying", "next session", "close"])
    exits = {"time": {"time": clock}, "after": {"after_minutes": after}, "hold": {"hold_to_expiration": True},
             "target": {"profit_target": {"percent": rng.choice([15, 40])}, "time": clock},
             "stop": {"stop_loss": {"percent": rng.choice([15, 30])}, "after_minutes": after},
             "target+stop": {"profit_target": {"percent": rng.choice([10, 25, 50])}, "stop_loss": {"percent": rng.choice([10, 25])}, **rng.choice([{"time": clock}, {"hold_to_expiration": True}])},
             "underlying": {"underlying_up": 0.25, "underlying_down": 0.25, "time": clock},
             "next session": {"time": rng.choice(["10:00", "15:00"]), "sessions_later": 1},
             "close": {"time": "close"}}[kind]
    plan: dict = {"legs": legs, "entry": entry, "exits": exits, "period": {"start": DAYS[0].isoformat(), "end": DAYS[-1].isoformat()},
                  "costs": {"commission_per_contract": rng.choice([0, 0.65]), "slippage_percent": rng.choice([0, 0, 1.5])}}
    paid = shape in ("call", "put", "call debit", "straddle")  # a size by premium needs a position that is paid for
    size = rng.choice([None, None, {"type": "contracts", "value": rng.choice([2, 3])}, {"type": "risk_percent", "value": rng.choice([2, 5])}]
                      + ([{"type": "premium_dollars", "value": rng.choice([300, 900])}, {"type": "premium_percent", "value": rng.choice([3, 8])}] * 2 if paid else []))
    if size:
        plan["size"] = size
    if rng.random() < 0.5:
        plan["account"] = {"capital": rng.choice([15000, 40000]), "reinvest": rng.random() < 0.5, **({"daily_loss_limit": 400} if rng.random() < 0.3 else {})}
    return plan


def _fixed() -> list[dict]:
    """Shapes the draw may miss: an exit at the closing minute of the contract's own expiration (the leg is valued at its
    settlement there and keeps the implied volatility and greeks of the minute before, a quiet one), a hold over the night to the
    next session's expiration, and a naked short option, whose requirement moves with the underlying at every minute."""
    period = {"start": DAYS[0].isoformat(), "end": DAYS[-1].isoformat()}
    leg = lambda i, side, right, strike, exp: {"id": i, "side": side, "right": right, "strike": strike, "expiration": exp}  # noqa: E731
    atm, same = {"type": "atm"}, {"days": 0}
    return [
        {"legs": [leg("call", "buy", "call", atm, same)], "entry": {"at": ["10:00"]}, "exits": {"time": "close"}, "period": period},
        {"legs": [leg("sp", "sell", "put", atm, same), leg("lp", "buy", "put", {"type": "from_leg", "leg": "sp", "points": -3}, same)], "entry": {"at": ["11:15", "14:00"], "max_open": 2},
         "exits": {"time": "close"}, "period": period, "costs": {"commission_per_contract": 0.65, "slippage_percent": 1.5}},
        {"legs": [leg("call", "buy", "call", atm, {"sessions": 1})], "entry": {"at": ["15:00"], "max_open": 2}, "exits": {"hold_to_expiration": True}, "period": period,
         "size": {"type": "premium_percent", "value": 4}, "account": {"capital": 25000, "reinvest": True}},
        {"legs": [leg("sp", "sell", "put", {"type": "atm", "strikes": -1}, same)], "entry": {"at": ["10:30"]}, "exits": {"time": "15:30"}, "period": period},
        {"legs": [leg("sp", "sell", "put", {"type": "atm", "strikes": -2}, {"sessions": 1})], "entry": {"at": ["13:00"], "max_open": 2}, "exits": {"hold_to_expiration": True}, "period": period},
        {"legs": [leg("call", "buy", "call", atm, same), leg("put", "buy", "put", {"type": "from_leg", "leg": "call", "points": 0}, same)], "entry": {"at": ["09:35", "12:00"], "max_open": 2},
         "exits": {"after_minutes": 120}, "period": period, "size": {"type": "premium_dollars", "value": 900}},
    ]


def _plain(o):
    if dataclasses.is_dataclass(o) and not isinstance(o, type):
        return {**{f.name: _plain(getattr(o, f.name)) for f in dataclasses.fields(o)}, "_stale_seen": getattr(o, "_stale_seen", None)}
    if isinstance(o, dict):
        return {str(k): _plain(v) for k, v in o.items() if k not in ("runtime", "runtime_seconds", "seconds", "created")}
    if isinstance(o, (set, frozenset)):
        return sorted(str(x) for x in o)
    if isinstance(o, (list, tuple)):
        return [_plain(v) for v in o]
    if isinstance(o, (np.floating, np.integer, np.bool_)):
        return o.item()
    return o


def _text(o) -> str:
    """Everything as one text: a NaN equals a NaN, a float equals only the same float."""
    return json.dumps(_plain(o), sort_keys=True, default=str)


def _run(store, plan: dict, plain: bool, real_audit: bool = False) -> dict:
    """One run of the plan. What is compared: `record` (the plan's record) and `engine` (each engine run under it: its result and
    its positions). What is not compared, only read by the tests: `quiet` (minutes on the quiet path) and `shape`."""
    seen = []
    real = E.Backtester.run

    def run(self):
        res = real(self)
        seen.append((self, res))
        return res
    old = os.environ.get("STRATA_ENGINE_PLAIN_LOOP")
    E.Backtester.run = run
    try:
        if plain:
            os.environ["STRATA_ENGINE_PLAIN_LOOP"] = "1"
        else:
            os.environ.pop("STRATA_ENGINE_PLAIN_LOOP", None)
        try:
            rec = fx.run(store, fx.plan(**plan), real_audit=real_audit)
        except Exception as e:  # noqa: BLE001  (a plan that is refused must be refused the same way)
            rec = {"refused": f"{type(e).__name__}: {e}"}
    finally:
        E.Backtester.run = real
        if old is None:
            os.environ.pop("STRATA_ENGINE_PLAIN_LOOP", None)
        else:
            os.environ["STRATA_ENGINE_PLAIN_LOOP"] = old
    engine = [{"trades": res.trades, "unresolved": res.unresolved, "daily": res.daily.to_dicts(), "minutes": {c: res.intraday[c].to_list() for c in res.intraday.columns},
               "diagnostics": res.diagnostics, "events": res.events, "meta": res.meta,
               "positions": sorted(bt.account.closed + bt.account.positions + bt.unresolved, key=lambda p: p.id),
               "account": [bt.account.cash, bt._peak_equity, bt._day_max_bp, bt._day_max_pos]} for bt, res in seen]
    return {"record": _text(rec), "engine": _text(engine), "trades": len(rec.get("_trades") or []), "refused": rec.get("refused"),
            "quiet": [sum(bt.quiet_minutes[0] for bt, _ in seen), sum(bt.quiet_minutes[1] for bt, _ in seen)],
            "minutes": sum(res.intraday.height for _, res in seen),
            "shape": [bt._quiet_shape() for bt, _ in seen]}


@pytest.fixture(scope="module")
def drawn(store) -> list[tuple[dict, dict, dict]]:
    """(plan, the run on the fast paths, the run on the plain loop) for each of the N_PLANS drawn shapes."""
    rng = random.Random(SEED)
    out = []
    plans = [_draw(rng) for _ in range(N_DRAWN)] + _fixed()
    assert len(plans) == N_PLANS
    for i, plan in enumerate(plans):
        out.append((plan, _run(store, plan, plain=False, real_audit=i % 5 == 0), _run(store, plan, plain=True, real_audit=i % 5 == 0)))
    return out


@pytest.mark.parametrize("i", range(N_PLANS))
def test_a_drawn_plan_gives_the_same_record_engine_result_and_positions_on_the_quiet_path_as_on_the_plain_loop(drawn, i):
    plan, fast, plain = drawn[i]
    assert plain["quiet"] == [0, 0], "STRATA_ENGINE_PLAIN_LOOP=1 must evaluate every minute"
    assert fast["refused"] == plain["refused"], plan
    assert fast["trades"] == plain["trades"], plan
    assert fast["engine"] == plain["engine"], plan  # every trade, the daily account, the account at every minute, diagnostics, events, positions
    assert fast["record"] == plain["record"], plan  # every figure, the equity curve, the entries and skips, the checks


def test_the_drawn_plans_exercise_the_quiet_path_and_the_shapes_that_must_not_take_it(drawn):
    """The comparison above proves nothing if the quiet path is not taken, or if only one kind of plan is drawn."""
    ran = [(p, f) for p, f, _ in drawn if not f["refused"] and f["trades"]]
    assert len(ran) >= 36, f"only {len(ran)} of {N_PLANS} plans traded"
    held_quietly = [p for p, f in ran if f["quiet"][1] > 0]
    assert len(held_quietly) >= 10, "too few plans had a position open through quiet minutes"
    assert sum(f["quiet"][0] for _, f in ran) > 0.5 * sum(f["minutes"] for _, f in ran), "most minutes of these plans are quiet"
    never_quiet_while_held = [p for p, f in ran if f["quiet"][1] == 0]
    assert len(never_quiet_while_held) >= 8, "too few plans whose exits must be evaluated at every minute"
    for p, f in ran:
        every_minute = bool({"profit_target", "stop_loss", "underlying_up", "underlying_down", "sessions_later"} & set(p["exits"]))
        for shape in f["shape"]:
            assert shape is not None  # a research plan's entry is always the understood shape
            if every_minute:
                assert all(x is None for x in shape[1].values()), (p["exits"], shape[1])
        if every_minute:
            assert f["quiet"][1] == 0, p["exits"]  # a target, a stop, an underlying or an expression exit: never skipped
    assert any(len(p["legs"]) == 2 for p in held_quietly) and any(len(p["entry"]["at"]) >= 3 for p in held_quietly)
    assert any(p["exits"].get("hold_to_expiration") and p["legs"][0]["expiration"] != {"days": 0} for p in held_quietly), "a hold over several sessions to expiration"
    assert any((p.get("size") or {}).get("type") in ("premium_percent", "premium_dollars") for p in held_quietly)


def _config(store, exits: dict, **kw) -> dict:
    plan = fx.plan(legs=[{"id": "call", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}], entry={"at": ["10:00"]}, exits=exits,
                   period={"start": DAYS[0].isoformat(), "end": DAYS[-1].isoformat()}, **kw)
    return B.compile(plan, B.moments(plan, store)["moments"], store)


def _shape(store, cfg: dict, **kw):
    return E.Backtester(BacktestConfig.model_validate(cfg), store, record_paths=False, **kw)._quiet_shape()


def test_only_the_understood_shape_is_quiet_everything_else_takes_the_plain_loop(store, monkeypatch):
    monkeypatch.delenv("STRATA_ENGINE_PLAIN_LOOP", raising=False)
    cfg = _config(store, {"time": "15:30"})
    moments, exits = _shape(store, cfg)
    assert len(moments) == len(cfg["strategies"]) and all(x == (15 * 60 + 30, None, False) for x in exits.values())
    assert all(x == (None, 45, False) for x in _shape(store, _config(store, {"after_minutes": 45}))[1].values())
    assert all(x == (None, None, False) for x in _shape(store, _config(store, {"hold_to_expiration": True}))[1].values())
    # exits that are not a clock: the entry stays understood, the exits are evaluated at every minute
    for ex in ({"profit_target": {"percent": 20}, "time": "15:30"}, {"stop_loss": {"percent": 20}, "time": "15:30"}, {"underlying_up": 0.2, "time": "15:30"}):
        assert all(x is None for x in _shape(store, _config(store, ex))[1].values()), ex

    def changed(path: str, value):
        c = json.loads(json.dumps(cfg))
        node = c
        keys = path.split(".")
        for k in keys[:-1]:
            node = node[int(k)] if isinstance(node, list) else node[k]
        node[keys[-1]] = value
        return c
    # anything else about the run or the entry: no quiet minutes at all
    assert _shape(store, changed("capital.liquidate_on_margin_call", True)) is None
    assert _shape(store, changed("strategies.0.hedge.enabled", True)) is None
    assert _shape(store, changed("strategies.0.entry.conditions.negate", True)) is None
    assert _shape(store, changed("strategies.0.entry.conditions.op", "or")) is None
    assert _shape(store, changed("strategies.0.entry.conditions.children.0.negate", True)) is None
    assert _shape(store, changed("strategies.0.entry.conditions.children.0.type", "entry_times")) is None
    two = json.loads(json.dumps(cfg))
    two["strategies"][0]["entry"]["conditions"]["children"].append({"id": "w", "kind": "cond", "op": "and", "negate": False, "enabled": True, "children": [], "type": "day_of_week",
                                                                    "params": {"days": "mon"}})
    assert _shape(store, two) is None
    assert _shape(store, cfg, signals_only=True) is None

    class Explainer(E.RuleStrategy if hasattr(E, "RuleStrategy") else __import__("strata.engine.rules", fromlist=["RuleStrategy"]).RuleStrategy):
        pass
    bc = BacktestConfig.model_validate(cfg)
    assert E.Backtester(bc, store, strategies=[Explainer(s, i) for i, s in enumerate(bc.strategies)])._quiet_shape() is None  # a subclass runs as it wrote itself
    monkeypatch.setenv("STRATA_ENGINE_PLAIN_LOOP", "1")
    assert _shape(store, cfg) is None


def _same_chain(a: M.DayChain, b: M.DayChain) -> None:
    assert set(a.__dict__) == set(b.__dict__)
    for k, v in a.__dict__.items():
        w = b.__dict__[k]
        if isinstance(v, np.ndarray):
            assert v.dtype == w.dtype and v.shape == w.shape, k
            assert np.array_equal(v, w, equal_nan=v.dtype.kind == "f"), k
        else:
            assert v == w and type(v) is type(w), k


COLS = ["ts", "occ", "expiration", "strike", "right", "close", "volume"]
needs_sort_free = pytest.mark.skipif(not hasattr(M, "_trade_chain_arrays"), reason="the chain build without its two sorts is the second stage")


def _series(store) -> M.UnderlyingSeries:
    return M.UnderlyingSeries(store.read_best_bars("SPY", DAYS[0], DAYS[-1]), official=store.official_closes("SPY", DAYS[0], DAYS[-1]))


def _ticks(d: date, step: int = 60) -> list[int]:
    o, c = cal.session_bounds(d)
    return list(range(int(o.timestamp()), int(c.timestamp()) + 1, step))


def _three_ways(bars: pl.DataFrame, ticks: list[int], ser, d: date):
    """The chain through the data frame (the plain loop's), and from the two array builders; None for the third when the session
    is handed back. The statistics must be the same dict in the same order."""
    df, s1 = M.expand_trade_bars(bars, ticks, ser, d)
    arrs, s2 = M._expand_trade_core(bars, ticks, ser, d)
    assert list(s1.items()) == list(s2.items())
    got = M._trade_chain_arrays(bars, ticks, ser, d)
    if got is None:
        return False
    new, s3 = got
    assert list(s1.items()) == list(s3.items())
    assert all(type(x[k]) is type(y[k]) for x, y in zip(s1.values(), s3.values()) for k in x)
    if df.is_empty():
        assert arrs is None and new is None
        return True
    frame = M.DayChain(df, 0.04)
    _same_chain(frame, M.DayChain.from_trade_arrays(arrs, 0.04))
    _same_chain(frame, M.DayChain.from_trade_arrays(new, 0.04))
    return True


@needs_sort_free
def test_the_chain_built_without_the_two_sorts_equals_the_chain_built_through_the_frame(store):
    ser = _series(store)
    for d in DAYS:
        whole = store.read_option_bars("SPY", d, columns=COLS)
        assert _three_ways(whole, _ticks(d), ser, d)
        assert _three_ways(whole.filter(pl.col("expiration") == d), _ticks(d), ser, d)
        assert _three_ways(whole.filter(pl.col("expiration") > d), _ticks(d, 300)[3:], ser, d)
        assert _three_ways(whole.sample(fraction=1.0, shuffle=True, seed=DAYS.index(d)), _ticks(d), ser, d)  # rows in no order


@needs_sort_free
def test_a_file_the_sort_free_build_cannot_be_shown_to_read_the_same_is_handed_back(store):
    ser, d = _series(store), DAYS[2]
    base = store.read_option_bars("SPY", d, columns=COLS).filter(pl.col("expiration") == d)
    occs = base["occ"].unique().sort().to_list()
    row = pl.int_range(pl.len())
    even = pl.col("ts").dt.minute() % 4 < 2  # about half of a contract's bars (it prints every second minute)
    handed_back = {
        "two bars of one contract at one time": pl.concat([base, base.head(40).with_columns(pl.col("close") + 0.5)]),
        "one symbol under two strikes": base.with_columns(pl.when((pl.col("occ") == occs[3]) & even).then(pl.col("strike") + 1).otherwise(pl.col("strike")).alias("strike")),
        "two symbols for one contract": base.with_columns(pl.when((pl.col("occ") == occs[5]) & even).then(pl.lit(occs[5] + "X")).otherwise(pl.col("occ")).alias("occ")),
        "a missing strike": base.with_columns(pl.when(row == 17).then(None).otherwise(pl.col("strike")).alias("strike")),
        "a missing symbol": base.with_columns(pl.when(row == 23).then(None).otherwise(pl.col("occ")).alias("occ")),
    }
    for name, frame in handed_back.items():
        assert M._trade_chain_arrays(frame, _ticks(d), ser, d) is None, name
    taken = {
        "a missing close and a missing volume": base.with_columns(pl.when(row % 50 == 3).then(None).otherwise(pl.col("close")).alias("close"),
                                                                    pl.when(row % 40 == 1).then(None).otherwise(pl.col("volume")).alias("volume")),
        "bars before the open and after the close": pl.concat([base, base.head(30).with_columns(pl.col("ts") - pl.duration(hours=9)), base.tail(30).with_columns(pl.col("ts") + pl.duration(hours=7))]),
        "symbols whose order is not the contracts' order": base.with_columns(pl.col("occ").str.reverse().alias("occ")),
        "one contract": base.filter(pl.col("occ") == occs[0]),
        "nothing inside the session": base.with_columns(pl.col("ts") + pl.duration(hours=12)),
        "times a fraction of a second apart": pl.concat([base, base.head(60).with_columns(pl.col("ts") + pl.duration(milliseconds=250), pl.col("close") + 0.25)]),
    }
    for name, frame in taken.items():
        assert _three_ways(frame, _ticks(d), ser, d), name


EARLY = cal.trading_days(date(2024, 7, 1), date(2024, 7, 5))  # 1, 2, 3 (closes at 13:00) and 5 July 2024


@pytest.fixture(scope="module")
def early_store(tmp_path_factory):
    """SYNTHETIC: four sessions, the third an early close whose last three minute bars of the underlying are not stored, so that
    its last tick falls before its closing minute."""
    from tests import helpers as H
    short = EARLY[2]
    assert cal.session_minutes(short) == 210

    def write_minutes(st, sym, ds, price):
        rows = []
        for d in ds:
            o_ts = int(cal.session_bounds(d)[0].timestamp())
            prev = price(d, -1)
            for i in range(cal.session_minutes(d) - (3 if d == short else 0)):
                c = price(d, i)
                rows.append((o_ts + 60 * i, prev, max(prev, c), min(prev, c), c, 1000.0))
                prev = c
        df = pl.DataFrame(rows, schema=["ts", "open", "high", "low", "close", "volume"], orient="row").with_columns(
            pl.from_epoch("ts", time_unit="s").dt.replace_time_zone(H.UTC).cast(pl.Datetime("us", H.UTC)))
        st.write_minutes(sym, df)
        st.write_daily(sym, H.minutes_to_daily(df))
    spot = lambda d, i: round(500.0 + 2.0 * math.sin(max(i, 0) / 31.0) + 0.3 * EARLY.index(d) if d in EARLY else 500.0, 2)  # noqa: E731
    prints = []
    for d in EARLY:
        n = cal.session_minutes(d)
        for i in range(0, n, 2):
            for k in range(497, 505):
                for r in ("C", "P"):
                    prints.append((d, fx.hm(570 + i + 1), k, r, d, _premium(spot(d, i), k, r, n - i - 1)))
    real = fx.write_minutes
    fx.write_minutes = write_minutes
    try:
        return fx.build(tmp_path_factory.mktemp("perf2_early"), EARLY, spot, prints)
    finally:
        fx.write_minutes = real


def _engine(store, cfg: dict, plain: bool, monkeypatch) -> tuple[str, list, dict]:
    if plain:
        monkeypatch.setenv("STRATA_ENGINE_PLAIN_LOOP", "1")
    else:
        monkeypatch.delenv("STRATA_ENGINE_PLAIN_LOOP", raising=False)
    bt = E.Backtester(BacktestConfig.model_validate(cfg), store, record_paths=False, keep_every_skip=True)
    res = bt.run()
    view = {"trades": res.trades, "unresolved": res.unresolved, "daily": res.daily.to_dicts(), "minutes": {c: res.intraday[c].to_list() for c in res.intraday.columns},
            "diagnostics": res.diagnostics, "events": res.events, "meta": res.meta, "positions": sorted(bt.account.closed + bt.account.positions + bt.unresolved, key=lambda p: p.id),
            "account": [bt.account.cash, bt._peak_equity, bt._day_max_bp, bt._day_max_pos]}
    return _text(view), list(bt.quiet_minutes), json.loads(_text(view))


def test_a_position_with_a_clock_exit_later_than_an_early_close_ends_at_the_close_even_when_the_share_s_bars_stop_before_it(early_store, monkeypatch):
    """RuleStrategy.check_exits: a time exit later than the session's close fires at the session's last tick, which is never quiet for
    such a position. A plan is followed to the closing minute (V14, round 2), though the underlying's bars stop three minutes early
    here: until then this one was sold at 12:57, which the check called wrong; now the option, which expires that day, is settled at
    its close as on a session with every bar (an option that lives longer is sold then: test_v14_round2_options.py). The engine is
    run directly: its configuration enters at 10:00 on the early close too."""
    short = EARLY[2]
    plan = fx.plan(legs=[{"id": "call", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}], entry={"at": ["10:00"]}, exits={"time": "15:30"},
                   period={"start": EARLY[0].isoformat(), "end": EARLY[-1].isoformat()})
    cfg = B.compile(plan, B.moments(plan, early_store)["moments"], early_store)
    for st in cfg["strategies"]:
        st["entry"]["conditions"]["children"][0]["params"]["moments"][short.isoformat()] = [600]
        assert st["exits"]["time_exit"] == {"enabled": True, "time": "15:30", "dte_lte": None}
    fast, quiet, view = _engine(early_store, cfg, False, monkeypatch)
    plain, quiet_plain, _ = _engine(early_store, cfg, True, monkeypatch)
    assert quiet[1] > 0 and quiet_plain == [0, 0]
    assert fast == plain
    close = int(cal.session_bounds(short)[1].timestamp())
    last = max(t for t in view["minutes"]["t"] if close - 4 * 3600 < t <= close)
    assert early_store.read_minutes("SPY", short, short)["ts"].max().timestamp() + 60 == close - 180, "the fixture's bars end three minutes before the closing minute"
    assert last == close
    on_short = [t for t in view["trades"] if close - 4 * 3600 < int(t["entry_ts"]) < close]
    assert len(on_short) == 1 and on_short[0]["exit_reason"] == "expiration" and int(on_short[0]["exit_ts"]) == last, [(t["exit_reason"], t["exit_ts"]) for t in on_short]
