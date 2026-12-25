"""Harness: the real Massive (or an Alpaca-like) source with made-up pages. SYNTHETIC."""
import math, os, sys, tempfile, shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import polars as pl
from strata.core import calendar as cal
try:
    from strata.core.ladder import Ladder, evidence, known_strikes
except ImportError:  # version 14
    Ladder = evidence = known_strikes = None
try:
    from strata.core.ladder import list_says
except ImportError:
    list_says = None
from strata.data import planner
from strata.data.providers import sources as SRC
from strata.data.store import MarketStore, SymbolMeta
from strata.plan import affected as AF, backtest as B
from tests import fix_a_fixture as fx
from tests.helpers import write_minutes

HERE = Path("@V15_WORK@/work/review_last_options")
os.environ["TMPDIR"] = str(HERE / "tmp"); (HERE / "tmp").mkdir(exist_ok=True); tempfile.tempdir = str(HERE / "tmp")
ATM = {"type": "atm"}
rng = lambda a, b, s=1: [round(a + i * s, 3) for i in range(int(round((b - a) / s)) + 1)]

def massive(name, listed, prices, ends, symbol="SPY", minute=None, log=None):
    """listed(day, exp) -> strikes listed on that day; prices {day: price} (or a function of (day, i))."""
    folder = HERE / "tmp" / name
    shutil.rmtree(folder, ignore_errors=True)
    spot = prices if callable(prices) else (lambda d, i: prices.get(d, next(iter(prices.values()))))
    days = sorted(prices) if not callable(prices) else prices.days
    class Pages(SRC.Massive):
        rate = 1e6
        def __init__(self, store=None):
            super().__init__(store); self.cache = folder / "cache"
        def available(self): return True, "made up"
        def bars_window(self, today=None): return date(2024, 1, 2), date(2026, 12, 20)
        def _pages(self, client, url, params):
            if "reference" in url:
                if log is not None: log.append((params["as_of"], params["strike_price.gte"], params["strike_price.lte"], params["expired"]))
                a, b = date.fromisoformat(params["expiration_date.gte"]), date.fromisoformat(params["expiration_date.lte"])
                yield {"results": [{"ticker": "O:" + SRC.occ_symbol(symbol, e, r[0].upper(), k), "expiration_date": e.isoformat(), "strike_price": k, "contract_type": r, "shares_per_contract": 100}
                                   for e in ends if a <= e <= b for r in ("call", "put") for k in listed(date.fromisoformat(params["as_of"]), e)
                                   if params["strike_price.gte"] <= k <= params["strike_price.lte"] and params["expired"] == "false"]}
                return
            occ, (first, last) = url.split("O:")[1].split("/")[0], url.split("/")[-2:]
            _, e, r, k = SRC.parse_occ(occ); sign = 1 if r == "C" else -1
            yield {"results": [{"t": fx.et_epoch(d, fx.hm(m - 1)) * 1000, "v": 10, **dict.fromkeys("ohlc", round(max(sign * (spot(d, m - 571) - k), 0) + 2 * math.exp(-abs(spot(d, m - 571) - k) / 3) + 0.05, 2))}
                               for d in cal.trading_days(date.fromisoformat(first), date.fromisoformat(last)) if k in listed(d, e) for m in range(575, 961, 5)]}
    store = MarketStore(folder / "market")
    store.upsert_symbol(SymbolMeta(symbol=symbol, kind="etf", multiplier=100.0))
    write_minutes(store, symbol, [cal.prev_trading_day(days[0]), *days], spot)
    SRC.option_bar_sources = lambda store=None: [Pages(store)]
    store.source = Pages(store); store.spot = spot; store.sym = symbol
    return store

def asks(store, signals, legs, hold=0):
    """signals [(day, 'HH:MM')]; legs [(right, points from the money, dte, mode)]"""
    ls = [{"id": f"l{i}", "side": "buy", "right": r, "quantity": 1, "dte": dte, "dte_mode": mode, "strike": {"method": "atm_offset", "value": v, "unit": "points"}} for i, (r, v, dte, mode) in enumerate(legs)]
    sg = [{"date": d, "t": fx.et_epoch(d, t), "price": store.spot(d, fx.mk(t) - 571)} for d, t in signals]
    return planner.acquire_trades(store, {"symbol": store.sym, "options": {"legs": ls, "hold_sessions": hold}}, sg, "massive", None, None, True)

def of(store, day, right="call", days=0, strike=None, at="10:00", end=None, exits=None, **leg):
    l = {"id": "x", "side": "buy", "right": right, "strike": strike or ATM, "expiration": {"days": days}, **leg}
    return fx.run(MarketStore(store.root), fx.plan(symbol=store.sym, period={"start": day.isoformat(), "end": (end or day).isoformat()}, legs=[l], entry={"at": [at]}, exits=exits or {"time": "15:00"}), real_audit=True)

def answer(r):
    return r["status"], [l["strike"] for t in r["_trades"] for l in t["legs"]] or [s["reason"][:90] for s in r["entries"]["skipped"]]

def lists(store):
    return store.read_listed(store.option_dataset(store.sym, "trade"))

def shown(store, day, right="C"):
    ds = store.option_dataset(store.sym, "trade"); ix = store.option_bar_index(store.sym)
    x = evidence(ix, store.read_contracts(ds), store.read_listed(ds)) if hasattr(store, "read_listed") else ix
    return x.filter((pl.col("date") == day) & (pl.col("right") == right)).sort("expiration", "strike").select("expiration", "strike", *[c for c in ("above", "below", "asked_ts") if c in x.columns])
