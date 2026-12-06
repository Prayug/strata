"""The independent audit of a backtest: do these trades do what THIS PLAN says, on the recorded data?

Written from the plan schema, the engine's trade records and the stored data only. It never reads the code that compiled the
plan (`strata.plan.backtest`) and never calls the engine's own margin, payoff or sizing functions: a check written from the
code it checks repeats that code's mistakes. Every figure is recomputed here from first principles.

`audit(plan, trades, moments, store=None, prices="intraday") -> dict`:
  {"ok": bool, "checks": [{"name", "ok", "checked", "failed", "detail", "examples"}], "trades": {id: {...}}, "summary": {...}}
`ok` is False when any check that can prove a mismatch failed. A check that could not look at an item counts it as "not
checkable" in its `detail` and never as passed: `checked` is the number of items actually looked at.

Rules learnt from the engine's trade records (stated here because the plan does not fix them):
  - an option's recorded price at minute T is the close of its last one-minute trade bar that ENDED by T (the bar starting at
    T-1 for T itself) and is at most 300 seconds old; a contract with no such bar has no price at T;
  - an order goes in at the plan's moment and is filled at the first minute at which every leg has such a price, at most
    300 seconds later (the record's `signal_ts` is the moment, `entry_ts` the fill);
  - commissions are charged per contract each time a contract is bought or sold by an order; nothing is charged when a leg
    expires or is settled at its value against the underlying's official close;
  - the engine's slippage of a trade is the distance between each fill and the middle of the recorded prices (the trade
    itself on trade prices), in dollars, summed over contracts; the cost figure of a result counts the distance from the price
    the fill was taken from instead (the trade; on quotes the ask when buying and the bid when selling).
"""
from __future__ import annotations

import math
import statistics
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from strata.core import calendar as cal
from strata.plan import schema as S

NY = ZoneInfo("America/New_York")
MAX_AGE = 300          # seconds a recorded option trade price stays usable
MAX_FILL_DELAY = 300   # seconds an entry may be filled after its moment
SAMPLE = 200           # trades whose option prices are read from the store
CENT = 0.01
EPS = 1e-6
SETTLED = ("expired_worthless", "cash_settled", "exercised", "assigned")
FRAMES_KEPT = 8  # sessions of stored option prices held in memory at a time (see `_Data.frame`)


# ----------------------------------------------------------------------------- small helpers
class _Check:
    def __init__(self, name: str):
        self.name, self.checked, self.failed, self.examples, self.notes, self.skipped = name, 0, 0, [], [], {}

    def ok_item(self):
        self.checked += 1

    def fail(self, example: str):
        self.checked += 1
        self.failed += 1
        if len(self.examples) < 5:
            self.examples.append(example)

    def skip(self, why: str):
        self.skipped[why] = self.skipped.get(why, 0) + 1

    def out(self, detail: str, ok: bool | None = None) -> dict:
        extra = [f"not checkable: {n} ({why})" for why, n in self.skipped.items()]
        text = " ".join(x for x in [detail, *self.notes, ("; ".join(extra) + ".") if extra else ""] if x)
        return {"name": self.name, "ok": (self.failed == 0) if ok is None else ok, "checked": self.checked, "failed": self.failed,
                "detail": text, "examples": self.examples[:5]}


def _num(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _d(x: Any) -> date:
    return x if isinstance(x, date) and not isinstance(x, datetime) else date.fromisoformat(str(x)[:10])


def _ny(ts: int) -> datetime:
    return datetime.fromtimestamp(int(ts), tz=NY)


def _minute(ts: int) -> int:
    t = _ny(ts)
    return t.hour * 60 + t.minute


def _close_minute(d: date) -> int:
    c = cal.session_close_time(d)
    return c.hour * 60 + c.minute


def _at_minute(a: S.At, d: date) -> int:
    """The New York minute of day of a moment on session d (it may lie after that session's close)."""
    if a.anchor == "open":
        return 570 + a.minutes
    if a.anchor == "close":
        return _close_minute(d) + a.minutes
    h, m = (int(x) for x in a.clock.split(":"))
    t = datetime(d.year, d.month, d.day, h, m, tzinfo=ZoneInfo(a.zone)).astimezone(NY)
    return t.hour * 60 + t.minute + (1440 if t.date() > d else -1440 if t.date() < d else 0)


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _ts(d: date, minute: int) -> int:
    return int(datetime(d.year, d.month, d.day, minute // 60, minute % 60, tzinfo=NY).timestamp())


def _session_on_or_before(d: date) -> date:
    while not cal.is_trading_day(d):
        d -= timedelta(days=1)
    return d


def _intrinsic(is_call: bool, k: float, s: float) -> float:
    return max(s - k, 0.0) if is_call else max(k - s, 0.0)


def _tid(t: dict) -> Any:
    return t.get("id")


def _sample(trades: list[dict], n: int | None = None) -> list[dict]:
    """Up to n (SAMPLE) trades spread evenly over the period (all of them when there are fewer)."""
    n = SAMPLE if n is None else n
    order = sorted(trades, key=lambda t: (int(t.get("entry_ts") or 0), str(t.get("id"))))
    if len(order) <= n:
        return order
    step = (len(order) - 1) / (n - 1)
    return [order[round(i * step)] for i in range(n)]


# ----------------------------------------------------------------------------- the stored data, read a day at a time
class _Data:
    def __init__(self, store, symbol: str, prices: str):
        self.store, self.sym, self.prices = store, symbol, prices
        self._bars: dict[date, dict[int, tuple]] = {}
        self._loaded: tuple[date, date] | None = None
        self._daily: dict[date, float] | None = None
        self._index: dict[date, list[date]] | None = None
        self._opt: dict[date, Any] = {}
        self._series: dict[tuple, dict[int, float]] = {}

    # underlying -------------------------------------------------------------
    def load_bars(self, start: date, end: date):
        import polars as pl
        if self.store is None:
            return
        df = self.store.read_bars(self.sym, "1m", start, end)
        if df is None or df.is_empty():
            self._loaded = (start, end)
            return
        df = df.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
        minute = pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)
        df = df.with_columns(pl.col("ny").dt.date().alias("d"), minute.alias("m"))
        for (d,), part in df.partition_by("d", as_dict=True).items():
            self._bars[d] = {m: (o, h, lo, c) for m, o, h, lo, c in part.select("m", "open", "high", "low", "close").iter_rows()}
        self._loaded = (start, end)

    def bars(self, d: date) -> dict[int, tuple] | None:
        return self._bars.get(d)

    def spot(self, d: date, minute: int) -> float | None:
        """The underlying's last traded price at a minute: the close of the last bar that ended by then (the open at 09:30)."""
        b = self._bars.get(d)
        if not b:
            return None
        if minute <= 570:
            first = b.get(570)
            return first[0] if first else None
        for m in range(minute - 1, 569, -1):
            if m in b:
                return b[m][3]
        return None

    def official_close(self, d: date) -> float | None:
        if self._daily is None:
            self._daily = {}
            if self.store is not None:
                df = self.store.official_closes(self.sym)
                if df is not None:
                    self._daily = {r[0]: float(r[1]) for r in df.iter_rows()}
        return self._daily.get(d)

    # options ----------------------------------------------------------------
    def expirations(self, d: date) -> list[date] | None:
        """The expirations stored for a session (from the trade-bar index, or the day's quotes)."""
        if self.prices == "intraday":
            if self._index is None:
                self._index = {}
                if self.store is not None:
                    try:
                        ix = self.store.option_bar_index(self.sym)
                    except Exception:  # noqa: BLE001  (no index stored: every expiration check is then "not checkable")
                        ix = None
                    if ix is not None and not ix.is_empty():
                        if "status" in ix.columns:
                            ix = ix.filter(ix["status"] == "ok")
                        for dd, e in ix.select("date", "expiration").unique().iter_rows():
                            self._index.setdefault(dd, []).append(e)
                        for v in self._index.values():
                            v.sort()
            return self._index.get(d)
        f = self.frame(d)
        return None if f is None else sorted(set(f["expiration"].to_list()))

    def frame(self, d: date):
        if d in self._opt:
            self._opt[d] = self._opt.pop(d)  # most recently used last
            return self._opt[d]
        while len(self._opt) >= FRAMES_KEPT:
            # a session's stored option prices are several MB, and an audit of two years of trades reads hundreds of sessions:
            # kept without limit they came to more than a GB. The checks go through the trades in date order, so the few
            # sessions around the one being read are the ones asked for again.
            self._opt.pop(next(iter(self._opt)))
        f = None
        if self.store is not None:
            try:
                if self.prices == "intraday":
                    f = self.store.read_option_bars(self.sym, d, columns=["ts", "expiration", "strike", "right", "close"])
                elif self.prices == "end_of_day":
                    f = self.store.read_option_day(self.sym, d, obs="quote")
            except Exception:  # noqa: BLE001  (an unreadable day is "not checkable", never a pass)
                f = None
        if f is not None and f.is_empty():
            f = None
        self._opt[d] = f
        return f

    def series(self, d: date, exp: date, strike: float, right: str) -> dict[int, float] | None:
        """{bar start minute: close} of one contract on one session (intraday trade bars)."""
        key = (d, exp, round(strike, 4), right)
        if key in self._series:
            return self._series[key]
        f = self.frame(d)
        out = None
        if f is not None:
            import polars as pl
            sub = f.filter((pl.col("expiration") == exp) & ((pl.col("strike") - strike).abs() < 1e-6) & (pl.col("right") == right))
            out = {}
            for ts, c in sub.select("ts", "close").iter_rows():
                t = ts.astimezone(NY)
                out[t.hour * 60 + t.minute] = float(c)
        self._series[key] = out
        return out

    def price(self, d: date, exp: date, strike: float, right: str, minute: int) -> float | None:
        """The contract's recorded trade price at a minute: the last bar that ended by then, at most 300 seconds old."""
        s = self.series(d, exp, strike, right)
        if not s:
            return None
        for m in range(minute - 1, minute - 2 - MAX_AGE // 60, -1):  # a bar ENDING up to 300 seconds before the minute
            if m in s:
                return s[m]
        return None

    def last_price(self, d: date, exp: date, strike: float, right: str, minute: int) -> float | None:
        """The contract's last recorded trade price of the session by a minute, however old (None: it has not traded that session)."""
        s = self.series(d, exp, strike, right)
        ms = [m for m in (s or {}) if m < minute]
        return s[max(ms)] if ms else None

    def quote(self, d: date, exp: date, strike: float, right: str) -> dict | None:
        f = self.frame(d)
        if f is None:
            return None
        import polars as pl
        sub = f.filter((pl.col("expiration") == exp) & ((pl.col("strike") - strike).abs() < 1e-6) & (pl.col("right") == right))
        return sub.row(0, named=True) if sub.height else None

    def chain(self, d: date, exp: date, right: str, minute: int) -> tuple[list[float], list[float], dict[float, float]] | None:
        """(strikes listed by that minute, strikes listed that session, {strike: price or |delta| source row}) for one
        expiration and right. Intraday: listed = traded earlier in the session; prices = recorded prices at the minute."""
        f = self.frame(d)
        if f is None:
            return None
        import polars as pl
        sub = f.filter((pl.col("expiration") == exp) & (pl.col("right") == right))
        if not sub.height:
            return None
        if self.prices == "intraday":
            day = sorted(set(float(k) for k in sub["strike"].to_list()))
            before, prices = set(), {}
            for k in day:
                s = self.series(d, exp, k, right) or {}
                if any(m <= minute - 1 for m in s):
                    before.add(k)
                p = self.price(d, exp, k, right, minute)
                if p is not None:
                    prices[k] = p
            return sorted(before), day, prices
        rows = {float(r["strike"]): r for r in sub.iter_rows(named=True)}
        day = sorted(rows)
        return day, day, rows


# ----------------------------------------------------------------------------- the plan
def _plan(plan) -> S.Backtest:
    if isinstance(plan, S.Backtest):
        return plan
    if isinstance(plan, dict):
        return S.Backtest.model_validate(plan)
    raise TypeError("the audit needs a backtest plan (strata.plan.schema.Backtest or its JSON form)")


def _position_of(t: dict, positions: list[S.Position]) -> S.Position | None:
    """The plan position a trade belongs to: its strategy name is the position's label, possibly followed by a suffix that
    tells apart the engine strategies of one position (one per expiration grouping)."""
    name = str(t.get("strategy") or "").strip().lower()
    best = None
    for p in positions:
        lab = p.label.strip().lower()
        if name == lab or (name.startswith(lab) and not name[len(lab):len(lab) + 1].isalnum()):
            if best is None or len(lab) > len(best.label):
                best = p
    if best is None and len(positions) == 1:
        return positions[0]  # one position: every trade is that position, whatever the engine strategy is called
    return best


def _match_legs(pos: S.Position, t: dict) -> tuple[dict[str, dict] | None, str]:
    """{plan leg id: trade leg} or (None, why). A plan leg matches the trade leg with its id, or else an unused leg with its
    side and right (whether the side, right and size are the plan's is checked afterwards)."""
    opt = [l for l in (t.get("legs") or []) if l.get("kind", "option") == "option" and l.get("id") != "_hedge"]
    if len(opt) != len(pos.legs):
        return None, f"the trade has {len(opt)} option leg{'s' if len(opt) != 1 else ''}, the plan's position {len(pos.legs)}"
    ids = {str(l.get("id", "")).lower(): i for i, l in enumerate(opt)}
    out = {p.id: opt[ids[p.id.lower()]] for p in pos.legs if p.id.lower() in ids}
    used = {ids[p.id.lower()] for p in pos.legs if p.id.lower() in ids}
    for p in pos.legs:
        if p.id in out:
            continue
        right = "C" if p.right == "call" else "P"
        cand = [i for i, l in enumerate(opt) if i not in used and l.get("side") == p.side and l.get("right") == right]
        if not cand:
            return None, f"no trade leg for plan leg {p.id!r} ({p.side} {p.right})"
        used.add(cand[0])
        out[p.id] = opt[cand[0]]
    return out, ""


def _signed(l: dict) -> float:
    r = _num(l.get("ratio"))
    if r is not None and r != 0:
        return r
    return 1.0 if l.get("side") == "buy" else -1.0


def _qty(l: dict, units: int) -> float:
    """Signed contracts (shares for a stock leg) of the leg in the trade: + bought, - sold."""
    return math.copysign(abs(_signed(l)) * units, _signed(l))


def _mult(l: dict) -> float:
    if l.get("kind") == "stock":
        return 1.0
    return _num(l.get("multiplier")) or 100.0


# ----------------------------------------------------------------------------- payoff at expiration (first principles)
def max_loss_per_unit(legs: list[tuple[bool, float, float, float]], shares: float, cash: float) -> float | None:
    """The most one unit can lose at a single expiration: legs are (is_call, strike, signed contracts, multiplier), `shares`
    signed shares, `cash` the entry cash of one unit (+ received, - paid). The payoff is linear between strikes, so its
    minimum is at 0, at a strike, or beyond the highest strike when it falls there for ever (then None: unbounded)."""
    slope_up = shares + sum(q * m for c, _k, q, m in legs if c)
    if slope_up < -1e-12:
        return None
    pts = [0.0] + sorted({k for _c, k, _q, _m in legs})
    worst = min(cash + shares * s + sum(q * m * _intrinsic(c, k, s) for c, k, q, m in legs) for s in pts)
    return max(0.0, -worst)


# ----------------------------------------------------------------------------- the audit
def audit(plan, trades: list[dict], moments: list[dict], store=None, prices: str = "intraday") -> dict:
    """Check the trades of a backtest against the plan and the stored data; see the module's docstring for the result."""
    if prices not in ("intraday", "end_of_day", "modeled"):
        raise ValueError(f"prices is one of intraday, end_of_day or modeled, not {prices!r}")
    plan = _plan(plan)
    trades = list(trades or [])
    positions = plan.alternatives()
    if store is None and trades:
        from strata.data.store import MarketStore
        store = MarketStore()
    data = _Data(store, plan.symbol, prices)
    costs = plan.costs
    per: dict[Any, dict] = {}
    info: dict[Any, dict] = {}  # what one check learns about a trade and the next uses

    for t in trades:
        per[_tid(t)] = {"problems": []}
    if trades:
        first = min(_d(t.get("entry_date") or _ny(t["entry_ts"]).date()) for t in trades)
        last = max(_ny(int(t.get("exit_ts") or t["entry_ts"])).date() for t in trades)
        data.load_bars(first - timedelta(days=7), last + timedelta(days=1))
    sample = _sample(trades)
    sampled = {_tid(t) for t in sample}

    checks = [
        _entries(plan, trades, moments, positions, per, info),
        _structure(plan, trades, positions, per, info),
        _expirations(trades, per, info, data, sampled),
        _strikes(trades, per, info, data, sampled),
    ]
    ex, late = _exits(plan, trades, per, info, data)
    checks += [ex, late,
               _missed(plan, trades, per, info, data, sample),
               _size(plan, trades, per, info),
               _pnl(plan, trades, per, info),
               _max_loss(trades, per, info, costs),
               _prices(plan, trades, per, info, data, sample, prices),
               _costs(trades, per, info)]
    summary = _summary(trades)
    past = [a["beyond_max_loss"] for a in per.values() if a.get("beyond_max_loss") is not None]
    summary["trades_beyond_max_loss"], summary["largest_loss_beyond_max"] = len(past), (max(past) if past else None)
    # the cash to open and to close one unit, from the legs' own fills (not from the record's totals); only when every trade's
    # legs could be added up
    # the largest fall of the account from its high, from the trades alone. Only when every trade is opened and closed within one
    # session: the account's value at each close is then its starting capital plus the trades closed so far. (A position held
    # overnight is worth something at the close that the trade records do not say.)
    own = [(t, per[_tid(t)].get("pnl")) for t in trades]
    if trades and all(p is not None and t.get("exit_ts") and _ny(int(t["entry_ts"])).date() == _ny(int(t["exit_ts"])).date() for t, p in own):
        by_day: dict = {}
        for t, p in own:
            d = _ny(int(t["exit_ts"])).date()
            by_day[d] = by_day.get(d, 0.0) + p
        value = peak = float(plan.account.capital)
        fall = fall_pct = 0.0
        for d in sorted(by_day):
            value += by_day[d]
            peak = max(peak, value)
            fall = max(fall, peak - value)
            if peak > 0:
                fall_pct = max(fall_pct, (peak - value) / peak * 100)
        summary["max_drawdown_dollars"], summary["max_drawdown_percent"] = fall, fall_pct
    comm_r = [per[_tid(t)].get("commissions") for t in trades]
    slip_r = [per[_tid(t)].get("slippage_from_taken_price") for t in trades]
    if trades and all(v is not None for v in comm_r) and all(v is not None for v in slip_r):
        summary["commissions_recomputed"], summary["slippage_recomputed"] = sum(comm_r), sum(slip_r)
    cash = [(per[_tid(t)].get("entry_cash"), per[_tid(t)].get("exit_cash"), int(t.get("units") or 0)) for t in trades]
    if cash and all(e is not None and x is not None and u > 0 for e, x, u in cash):
        summary["average_entry_cash_per_unit"] = sum(e / u for e, _, u in cash) / len(cash)
        summary["average_exit_cash_per_unit"] = sum(x / u for _, x, u in cash) / len(cash)
    checks.append(_Check("summary").out(
        f"recomputed from the {len(trades)} trade records alone: winners have a P&L above zero, losers below zero "
        f"({summary['flat']} at exactly zero); total costs are commissions plus slippage.", ok=True) | {"checked": len(trades)})
    for t in trades:  # every trade carries the same keys; a figure that could not be recomputed is None
        a = per[_tid(t)]
        for k in ("pnl", "max_loss", "units", "commissions", "slippage"):
            a.setdefault(k, None)
    return {"ok": all(c["ok"] for c in checks), "checks": checks, "trades": per, "summary": summary}


# ----------------------------------------------------------------------------- 1. entries
def _entries(plan, trades, moments, positions, per, info) -> dict:
    c = _Check("entries")
    want: dict[tuple, int] = {}
    labels = {p.label.strip().lower(): p.label for p in positions}
    for m in moments or []:
        lab = str(m.get("position") or positions[0].label).strip().lower()
        want[(labels.get(lab, lab), _d(m["date"]).isoformat(), int(m["minute"]))] = 0
    delayed = 0
    for t in sorted(trades, key=lambda x: int(x.get("entry_ts") or 0)):
        pos = _position_of(t, positions)
        info.setdefault(_tid(t), {})["position"] = pos
        if pos is None:
            c.fail(f"trade {_tid(t)}: its strategy {t.get('strategy')!r} is none of the plan's positions ({', '.join(p.label for p in positions)})")
            per[_tid(t)]["problems"].append("not one of the plan's positions")
            continue
        per[_tid(t)]["position"] = pos.label
        sig = int(t.get("signal_ts") or t.get("entry_ts"))
        fill = int(t.get("entry_ts") or sig)
        d, m = _ny(sig).date(), _minute(sig)
        key = (pos.label, d.isoformat(), m)
        why = ""
        if key not in want:
            why = f"opened on {d} at {_hhmm(m)}, which is not one of the plan's entry moments for {pos.label!r}"
        elif want[key]:
            why = f"a second trade at the moment {d} {_hhmm(m)}"
        elif fill - sig > MAX_FILL_DELAY or fill < sig:
            why = f"filled {fill - sig} seconds after its moment {d} {_hhmm(m)} (at most {MAX_FILL_DELAY} allowed)"
        if key in want:
            want[key] += 1
        if why:
            c.fail(f"trade {_tid(t)}: {why}")
            per[_tid(t)]["problems"].append(why)
        else:
            c.ok_item()
            delayed += fill > sig
    unused = sum(1 for v in want.values() if not v)
    return c.out(f"every trade must start at one of the {len(want)} moments of its position (the order may fill up to "
                 f"{MAX_FILL_DELAY} seconds later, when the first recorded price of every leg exists), and no moment may hold two trades; "
                 f"{delayed} trade{'s' if delayed != 1 else ''} filled after the moment's minute; {unused} moment{'s' if unused != 1 else ''} "
                 f"without a trade (the run's own count of skipped entries explains them).")


# ----------------------------------------------------------------------------- 2. structure
def _structure(plan, trades, positions, per, info) -> dict:
    c = _Check("structure")
    for t in trades:
        i = info[_tid(t)]
        pos = i.get("position")
        if pos is None:
            c.skip("the trade is not one of the plan's positions")
            continue
        units = int(t.get("units") or 0)
        legs, why = _match_legs(pos, t)
        probs = [why] if why else []
        if legs:
            for pl_ in pos.legs:
                l = legs[pl_.id]
                want = pl_.quantity * units
                if l.get("side") != pl_.side:
                    probs.append(f"leg {pl_.id} was {'bought' if l.get('side') == 'buy' else 'sold'}, the plan says {pl_.side}")
                if l.get("right") != ("C" if pl_.right == "call" else "P"):
                    probs.append(f"leg {pl_.id} is a {'call' if l.get('right') == 'C' else 'put'}, the plan says {pl_.right}")
                if abs(int(l.get("contracts") or 0) - want) or abs(abs(_signed(l)) - pl_.quantity) > EPS:
                    probs.append(f"leg {pl_.id} has {l.get('contracts')} contracts, the plan says {pl_.quantity} x {units} units = {want}")
        stock = [l for l in (t.get("legs") or []) if l.get("kind") == "stock" and l.get("id") != "_hedge"]
        shares = sum(_signed(l) for l in stock)
        if abs(shares - pos.shares) > EPS or any(abs(int(l.get("contracts") or 0) - abs(_signed(l)) * units) for l in stock):
            probs.append(f"the trade holds {shares:g} shares a unit, the plan {pos.shares}")
        if probs:
            c.fail(f"trade {_tid(t)} ({pos.label}): " + "; ".join(probs))
            per[_tid(t)]["problems"] += probs
        else:
            c.ok_item()
            i["legs"] = legs
    return c.out("each trade must hold exactly its position's legs: the same number, each with its side, call or put, and "
                 "quantity x units contracts, and quantity x units shares when the plan has shares.")


# ----------------------------------------------------------------------------- 3. expirations
def _target_expiration(e: S.Expiration, d: date) -> date | None:
    if e.days is not None:
        return d + timedelta(days=e.days)
    if e.sessions is not None:
        return cal.next_trading_day(d, e.sessions) if e.sessions else d
    if e.weekday is not None:
        x = d - timedelta(days=d.weekday()) + timedelta(days=S.WEEKDAYS.index(e.weekday) + 7 * e.weeks_ahead)
        return x
    return e.date


def _expirations(trades, per, info, data: _Data, sampled) -> dict:
    c = _Check("expirations")
    for t in trades:
        i = info[_tid(t)]
        legs = i.get("legs")
        if not legs:
            c.skip("the trade's legs do not match the plan")
            continue
        d = _ny(int(t.get("signal_ts") or t["entry_ts"])).date()
        probs, unchecked = [], False
        for pl_ in i["position"].legs:
            l = legs[pl_.id]
            got = _d(l.get("expiration"))
            target = _target_expiration(pl_.expiration, d)
            pick = pl_.expiration.picked()
            if target < d:
                probs.append(f"leg {pl_.id}: the plan's expiration {target} had passed on the entry day {d}, so no trade may be opened")
                continue
            # A contract ends on its date, or on the session before when the market turned out to be closed that day (the series
            # dated 2025-01-09, a day of mourning, stopped trading at the close of the 8th and kept its symbol). Every distance
            # below is to the session a contract really ends on: two series that end together are equally far away.
            ends = _session_on_or_before(got)
            moved = "" if ends == got else f" (it ended on {ends}: the market was closed on its date)"
            if pick == "exact":
                # a date the plan names is the series of that date; a count of days or sessions, or a weekday, is when it really ends
                if (got != target) if pl_.expiration.date is not None else (ends != target):
                    probs.append(f"leg {pl_.id} expires {got}{moved}, the plan says exactly {target}")
                continue
            exps = data.expirations(d) if (data.prices == "intraday" or _tid(t) in sampled) else None
            if not exps:
                unchecked = True
                continue
            exps = [x for x in exps if x >= d]
            if got not in exps:
                probs.append(f"leg {pl_.id} expires {got}, which is not stored for {d}")
                continue
            real = sorted({_session_on_or_before(x) for x in exps})
            if pick == "at_least":
                ok = ends >= target and not any(target <= x < ends for x in real)
            elif pick == "at_most":
                ok = ends <= target and not any(ends < x <= target for x in real)
            else:  # nearest, a tie to the later one
                best = min(real, key=lambda x: (abs((x - target).days), -x.toordinal()))
                ok = ends == best
            if not ok:
                probs.append(f"leg {pl_.id} expires {got}{moved}; {pick.replace('_', ' ')} {target} among the stored expirations is a different date")
        if probs:
            c.fail(f"trade {_tid(t)}: " + "; ".join(probs))
            per[_tid(t)]["problems"] += probs
        elif unchecked:
            c.skip("the stored expirations of the entry day were not read")
        else:
            c.ok_item()
    return c.out("each leg's expiration is recomputed from the entry date (calendar days; the n-th exchange session; the weekday of "
                 "the entry's week or a later one; the exact date) and must obey the plan's pick: exact equals it, at least / at most "
                 "is the nearest stored expiration on that side, nearest is the nearest stored one (a tie goes to the later). A "
                 "contract dated on a day the market was closed is measured by the session it really ended on, the one before.")


# ----------------------------------------------------------------------------- 4. strikes
def _strikes(trades, per, info, data: _Data, sampled) -> dict:
    c = _Check("strikes")
    for t in trades:
        i = info[_tid(t)]
        legs = i.get("legs")
        if not legs:
            c.skip("the trade's legs do not match the plan")
            continue
        fill = int(t.get("entry_ts") or t.get("signal_ts"))
        d, m = _ny(fill).date(), _minute(fill)
        spot = data.spot(d, m) if data.prices != "modeled" else None
        probs, unchecked = [], []
        for pl_ in i["position"].legs:
            l = legs[pl_.id]
            k = float(l["strike"])
            sk = pl_.strike
            right = "C" if pl_.right == "call" else "P"
            exp = _d(l["expiration"])
            if isinstance(sk, S.LegStrike) and sk.points is not None:
                ref = float(legs[[x.id for x in i["position"].legs if x.id.lower() == sk.leg.lower()][0]]["strike"])
                if abs(k - (ref + sk.points)) > EPS:
                    probs.append(f"leg {pl_.id} strike {k:g} is {k - ref:+g} dollars from leg {sk.leg} ({ref:g}); the plan says {sk.points:+g}")
                continue
            if isinstance(sk, S.AtmStrike) and sk.strikes == 0 and sk.points == 0 and spot is None:
                unchecked.append(f"leg {pl_.id}: no underlying price at {_hhmm(m)}")
                continue
            if _tid(t) not in sampled or data.prices == "modeled":
                unchecked.append(f"leg {pl_.id}: option data not read for this trade")
                continue
            ch = data.chain(d, exp, right, m)
            if ch is None:
                unchecked.append(f"leg {pl_.id}: no stored chain for {exp} on {d}")
                continue
            before, whole, px = ch
            sets = [s for s in (before, whole) if s]
            why = _strike_rule(pl_, sk, k, spot, sets, px, legs, i["position"], data.prices)
            if why is None:
                unchecked.append(f"leg {pl_.id}: {sk.type} strikes cannot be checked on {data.prices} prices (no delta is stored)")
            elif why:
                probs.append(f"leg {pl_.id}: {why}")
        if probs:
            c.fail(f"trade {_tid(t)}: " + "; ".join(probs))
            per[_tid(t)]["problems"] += probs
        elif unchecked:
            c.skip(unchecked[0].split(": ", 1)[1])
        else:
            c.ok_item()
    c.notes.append(f"Strikes that need the listed chain (at the money, fixed, percent out of the money, a number of listed strikes, "
                   f"premium, delta) are checked on the {min(SAMPLE, len(trades))} sampled trades; a strike set in dollars from another "
                   f"leg on every trade. A listed strike is one that traded in the session by the entry minute (or at all that session).")
    return c.out("each strike must follow its rule: dollars or listed strikes from another leg; the listed strike nearest the "
                 "underlying's price at the entry, moved as written; the listed strike nearest a fixed number or a percentage out of the "
                 "money; the contract with the recorded price (or delta) nearest the plan's.")


def _nearest_ok(k: float, target: float, strikes: list[float]) -> bool:
    if not strikes:
        return False
    best = min(abs(x - target) for x in strikes)
    return abs(abs(k - target) - best) <= EPS


def _strike_rule(pl_, sk, k, spot, sets, px, legs, pos, prices) -> str | None:
    """'' when the strike obeys its rule under one of the listed-strike sets, the reason when not, None when not checkable."""
    if isinstance(sk, S.LegStrike):  # listed strikes from another leg
        ref = float(legs[[x.id for x in pos.legs if x.id.lower() == sk.leg.lower()][0]]["strike"])
        for s in sets:
            if ref in s and k in s and s.index(k) - s.index(ref) == sk.strikes:
                return ""
        return f"strike {k:g} is not {sk.strikes:+d} listed strikes from leg {sk.leg} ({ref:g})"
    if isinstance(sk, S.AtmStrike):
        for s in sets:
            best = min(abs(x - spot) for x in s)
            for atm in [x for x in s if abs(abs(x - spot) - best) <= EPS]:  # a tie: either strike is at the money
                if sk.strikes:
                    j = s.index(atm) + sk.strikes
                    if 0 <= j < len(s) and abs(s[j] - k) <= EPS:
                        return ""
                elif abs(atm + sk.points - k) <= EPS:
                    return ""
        how = f"{sk.strikes:+d} listed strikes" if sk.strikes else f"{sk.points:+g} dollars"
        atm = min(sets[-1], key=lambda x: abs(x - spot))
        return f"strike {k:g} is not the listed strike nearest the underlying ({spot:.3f}: {atm:g}) moved {how}"
    if isinstance(sk, S.FixedStrike):
        if any(_nearest_ok(k, sk.strike, s) for s in sets):
            return ""
        return f"strike {k:g} is not the listed strike nearest {sk.strike:g}"
    if isinstance(sk, S.OtmStrike):
        target = spot * (1 + sk.percent / 100) if pl_.right == "call" else spot * (1 - sk.percent / 100)
        if any(_nearest_ok(k, target, s) for s in sets):
            return ""
        return f"strike {k:g} is not the listed strike nearest {target:.2f} ({sk.percent:g}% out of the money from {spot:.2f})"
    if isinstance(sk, S.PremiumStrike):
        val = {kk: (v if prices == "intraday" else _num((_num(v.get("bid")) or 0) / 2 + (_num(v.get("ask")) or 0) / 2)) for kk, v in px.items()}
        val = {kk: v for kk, v in val.items() if v is not None}
        if k not in val:
            return f"strike {k:g} has no recorded price at the entry"
        best = min(abs(v - sk.dollars) for v in val.values())
        return "" if abs(abs(val[k] - sk.dollars) - best) <= EPS else f"strike {k:g} costs {val[k]:.2f}; another listed strike was nearer {sk.dollars:.2f}"
    if isinstance(sk, S.DeltaStrike):
        if prices != "end_of_day":
            return None
        val = {kk: abs(_num(v.get("delta"))) for kk, v in px.items() if _num(v.get("delta")) is not None}
        if k not in val:
            return f"strike {k:g} has no stored delta at the entry"
        best = min(abs(v - sk.delta) for v in val.values())
        return "" if abs(abs(val[k] - sk.delta) - best) <= EPS else f"strike {k:g} has delta {val[k]:.3f}; another listed strike was nearer {sk.delta:g}"
    return None


# ----------------------------------------------------------------------------- 5. exits
def _unit_gain(t: dict, at_prints: bool) -> float | None:
    """Gross gain of one unit at the exit (no commissions): from the exit fills, or from the recorded exit prices."""
    units = int(t.get("units") or 0)
    if units < 1:
        return None
    g = 0.0
    for l in t.get("legs") or []:
        q = _qty(l, units)
        e, x = _num(l.get("entry_price")), _num(l.get("exit_mid") if at_prints else l.get("exit_price"))
        if at_prints and l.get("exit_reason") in SETTLED:
            x = _num(l.get("exit_price"))
        if e is None or x is None:
            return None
        g += q * _mult(l) * (x - e)
    return g / units


def _rule_level(rule: S.PremiumRule, basis_u: float, kind: str, credit: bool) -> tuple[float, str]:
    """(dollars per unit, problem) of a target or stop: the gain (target) or loss (stop) at which it fires."""
    if rule.percent is not None:
        return rule.percent / 100 * basis_u, ""
    if rule.dollars is not None:
        return rule.dollars, ""
    m = rule.multiple
    want_above = (kind == "target") != credit  # a bought position's target and a sold one's stop are above the entry price
    if (m > 1) != want_above:
        return abs(m - 1) * basis_u, (f"a {kind} at {m:g} times the entry price is on the wrong side for a position "
                                      f"{'sold for a credit' if credit else 'bought for a debit'}")
    return abs(m - 1) * basis_u, ""


def _time_rule(plan: S.Backtest, t: dict) -> tuple[date, int] | None:
    """The session and New York minute at which the plan's time rule closes this trade, or None (no time rule)."""
    x = plan.exits
    d0 = _ny(int(t.get("entry_ts"))).date()
    if x.time is not None:
        if x.on_expiration_day:
            exps = [_d(l["expiration"]) for l in (t.get("legs") or []) if l.get("kind", "option") == "option" and l.get("expiration")]
            if not exps:
                return None
            d = _session_on_or_before(min(exps))
        else:
            d = cal.next_trading_day(d0, x.sessions_later) if x.sessions_later else d0
        return d, _at_minute(x.time, d)
    if x.after_minutes is not None:
        ts = int(t["entry_ts"]) + 60 * x.after_minutes
        return _ny(ts).date(), _minute(ts)
    return None


def _decided_before_settlement(t: dict) -> bool:
    """A trade recorded as an expiration whose exit was decided earlier on the same session it ended on: a leg had no recorded
    price after the decision, the exit waited, and at the close the legs expiring that session were settled while the others
    (and the shares) were filled. The record calls the whole trade an expiration; the plan's rule that decided it closed it."""
    if str(t.get("exit_reason") or "") != "expiration" or not t.get("exit_signal_ts") or not t.get("exit_ts"):
        return False
    dec, ex = int(t["exit_signal_ts"]), int(t["exit_ts"])
    return dec < ex and _ny(dec).date() == _ny(ex).date()


def _same_session_rule(plan: S.Backtest, t: dict, tr: tuple[date, int] | None, data: "_Data") -> tuple[str, str, str]:
    """(the engine's name of the rule that decided the exit, a problem, why it cannot be checked) for a trade of
    `_decided_before_settlement`. The legs filled at the exit carry the name of the rule that closed them; with none left to fill,
    the rule is derived the way it is for any other exit: the plan's time rule when the decision is at its moment on that session,
    an exit on the underlying when the underlying had moved that far at the decision. Otherwise nothing in the record says which
    rule it was: ("", "", why) when a target or a stop could have, ("", "", "") when no rule of the plan could (judged as a
    settlement)."""
    x = plan.exits
    filled = {str(l.get("exit_reason") or "") for l in (t.get("legs") or [])
              if l.get("exit_reason") not in SETTLED and l.get("exit_reason") not in ("expiration", None, "")}
    dec_ts = int(t["exit_signal_ts"])
    dd, dm = _ny(dec_ts).date(), _minute(dec_ts)
    if len(filled) > 1:
        return "", (f"recorded as an expiration after an exit decided on {dd} at {_hhmm(dm)}, but the legs filled at that exit name "
                    f"different rules ({', '.join(sorted(filled))})"), ""
    if filled:
        return filled.pop(), "", ""
    if tr is not None and tr[0] == dd and dec_ts >= _ts(dd, min(tr[1], _close_minute(dd))):
        return "time_exit", "", ""
    if x.underlying_up is not None or x.underlying_down is not None:
        e_spot = data.spot(_ny(int(t["entry_ts"])).date(), _minute(int(t["entry_ts"])))
        s = data.spot(dd, dm)
        if e_spot is not None and s is not None:
            mv = (s / e_spot - 1) * 100
            if x.underlying_up is not None and mv >= x.underlying_up - 1e-9:
                return "underlying_target", "", ""
            if x.underlying_down is not None and -mv >= x.underlying_down - 1e-9:
                return "underlying_stop", "", ""
    if x.profit_target is not None or x.stop_loss is not None:
        return "", "", (f"an exit decided on {dd} at {_hhmm(dm)}, before the plan's time, and ended by the expiration of its legs that "
                         "session with no leg left to fill: the record does not say whether the target or the stop decided it, and the "
                         "prices at the decision are not in it")
    return "", "", ""


def _exits(plan: S.Backtest, trades, per, info, data: _Data) -> tuple[dict, dict]:
    c, late = _Check("exits"), _Check("late_exits")
    x = plan.exits
    has_move = x.underlying_up is not None or x.underlying_down is not None
    n_late = 0
    for t in trades:
        i = info[_tid(t)]
        if i.get("position") is None:
            c.skip("the trade is not one of the plan's positions")
            continue
        reason = str(t.get("exit_reason") or "")
        units = int(t.get("units") or 0)
        credit = bool(t.get("credit")) if t.get("credit") is not None else (_num(t.get("entry_cash")) or 0) > 0
        basis_u = abs(_num(t.get("entry_cash")) or 0.0) / max(units, 1)
        dec_ts = int(t.get("exit_signal_ts") or t.get("exit_ts") or 0)
        exit_ts = int(t.get("exit_ts") or 0)
        dd, dm = _ny(dec_ts).date(), _minute(dec_ts)
        probs: list[str] = []
        unchecked = ""
        # a `multiple` rule must point the right way for what the trade actually was (bought for a debit, sold for a credit)
        for kind, rule in (("target", x.profit_target), ("stop", x.stop_loss)):
            if rule is not None:
                wrong = _rule_level(rule, basis_u, kind, credit)[1]
                if wrong:
                    probs.append(wrong)
        tr = _time_rule(plan, t)
        timed = False  # this exit is the plan's time rule, to be checked against its moment
        overtaken = False  # an exit decided on an earlier session, never filled, and ended by an expiration
        if _decided_before_settlement(t):
            # decided on the session the position ended on, and finished by the settlement of the legs expiring that session (the
            # published convention: "a position expiring that day may instead be settled at its expiration"): judged as the rule
            # that decided it. The fills and settlements themselves are checked in `prices`, the money in `profit_and_loss`
            rule_name, prob, why = _same_session_rule(plan, t, tr, data)
            if rule_name:
                reason = rule_name
            elif prob:
                probs.append(prob)
                reason = "expiration after an exit"
            elif why:
                unchecked = why
                reason = "expiration after an exit"
        if reason == "expiration after an exit":
            pass  # judged above: no rule of the plan can be named from the record
        elif reason in ("profit_target", "stop_loss"):
            rule = x.profit_target if reason == "profit_target" else x.stop_loss
            if rule is None:
                probs.append(f"closed by a {'profit target' if reason == 'profit_target' else 'stop'}, which the plan does not have")
            elif t.get("exit_signal_ts") and int(t["exit_signal_ts"]) != exit_ts:
                unchecked = "a target or stop whose fill was deferred: the prices at the decision are not in the record"
            else:
                lvl = _rule_level(rule, basis_u, "target" if reason == "profit_target" else "stop", credit)[0]
                tol = CENT + costs_per_unit(plan, t)
                g = _unit_gain(t, at_prints=reason == "profit_target")
                if g is None:
                    unchecked = "a leg has no exit price"
                elif reason == "stop_loss" and -g < lvl - tol:
                    probs.append(f"stopped out with a loss of {-g:.2f} a unit at the exit fills, short of the plan's stop of {lvl:.2f} a unit")
                elif reason == "profit_target" and g < lvl - tol:
                    probs.append(f"closed at the target with a gain of {g:.2f} a unit at the recorded prices, short of the plan's target of {lvl:.2f} a unit")
        elif reason in ("underlying_target", "underlying_stop", "custom_exit", "time_exit", "max_hold", "dte_exit"):
            # the engine's name for an exit says how it was compiled, not which rule of the plan it is: an exit on the
            # underlying must show the move, any other must happen at the moment of the plan's time rule
            mv = None
            if has_move:
                e_spot = data.spot(_ny(int(t["entry_ts"])).date(), _minute(int(t["entry_ts"])))
                s = data.spot(dd, dm)
                mv = None if (e_spot is None or s is None) else (s / e_spot - 1) * 100
            hit = mv is not None and ((x.underlying_up is not None and mv >= x.underlying_up - 1e-9)
                                      or (x.underlying_down is not None and -mv >= x.underlying_down - 1e-9))
            at_time = tr is not None and exit_ts >= _ts(tr[0], min(tr[1], _close_minute(tr[0])))
            if hit:
                pass
            elif tr is not None and reason not in ("underlying_target", "underlying_stop") and (at_time or not has_move):
                timed = True
            elif has_move and mv is None:
                unchecked = "no underlying price at the entry or the exit"
            elif has_move:
                probs.append(f"closed by {reason} when the underlying had moved {mv:+.3f}% from the entry, short of the plan's "
                             f"{' / '.join(f'{w} {v:g}%' for w, v in (('rise', x.underlying_up), ('fall', x.underlying_down)) if v is not None)}")
            else:
                probs.append(f"closed by {reason}, but the plan has no time rule and no exit on the underlying")
        elif reason == "expiration":
            exps = [_d(l["expiration"]) for l in (t.get("legs") or []) if l.get("kind", "option") == "option" and l.get("expiration")]
            front = _session_on_or_before(min(exps)) if exps else None
            at_close = tr is not None and x.time is not None and front == tr[0] and tr[1] >= _close_minute(front)
            # the options expire on a session before the one of the plan's time rule: nothing is left to close at that time
            # (the published convention: an option still open at its expiration is settled)
            gone = tr is not None and front is not None and front < tr[0]
            # an exit decided on an earlier session that could not be filled there (an option had no recorded price for the rest of
            # that session) and was then overtaken by the expiration of a leg: the record calls the whole trade an expiration. The
            # fault is a position held longer than the plan says, the same as any other exit filled on a later session
            held_over = bool(t.get("exit_signal_ts")) and dd < _ny(exit_ts).date()
            if held_over and tr is not None and dec_ts >= _ts(tr[0], min(tr[1], _close_minute(tr[0]))):
                timed = True  # it was the plan's time rule: judged against its moment below
            elif held_over:
                overtaken = True
                unchecked = "an exit decided on an earlier session and overtaken by an expiration: failed under late_exits"
            elif not (x.hold_to_expiration or at_close or gone):
                probs.append("settled at expiration, which only `hold_to_expiration` (or a time exit at the close of the expiration day, or one that "
                             "comes after the options have expired) allows")
            if not held_over and not timed:
                # with no exit decided before the settlement, a leg (or the shares) filled rather than settled can only have been
                # closed by the plan's time exit at the close of that same session, the moment of the settlement
                for l in t.get("legs") or []:
                    r = l.get("exit_reason")
                    if r in SETTLED or r in ("expiration", None, ""):
                        continue
                    lx = int(l.get("exit_ts") or exit_ts)
                    name = "the shares" if l.get("kind") == "stock" else f"leg {l.get('id')}"
                    if not at_close or r in ("profit_target", "stop_loss", "underlying_target", "underlying_stop"):
                        probs.append(f"{name} closed by {r} at {_ny(lx):%Y-%m-%d %H:%M} while the options were settled, with no exit decided "
                                     "before the settlement and no time exit of the plan at that close")
                    elif lx != _ts(front, _close_minute(front)):
                        probs.append(f"{name} closed by the time exit at {_ny(lx):%Y-%m-%d %H:%M}, not at the close of {front} with the settlement")
        else:
            probs.append(f"closed by {reason or 'an unnamed reason'}, which is not one of the plan's exits")
        if tr is not None:
            td, tm = tr
            close_m = _close_minute(td)
            t_eff = min(tm, close_m)
            if tm > close_m:
                probs.append(f"the plan's exit time {_hhmm(tm)} does not exist on {td} (the session closes at {_hhmm(close_m)}), "
                             "so no trade may be taken that day")
            if timed:
                if exit_ts < _ts(td, t_eff):
                    probs.append(f"closed by its time rule on {_ny(exit_ts):%Y-%m-%d %H:%M}, before the plan's {td} {_hhmm(t_eff)}")
                elif dec_ts > _ts(td, t_eff):
                    # a fill may come after the moment (no recorded price yet), but the order must go in at the plan's time
                    probs.append(f"its time rule fired on {dd} {_hhmm(dm)}, after the plan's {td} {_hhmm(t_eff)}")
                elif dec_ts < _ts(td, t_eff):
                    # nor before it: a fill at or after the moment does not make an earlier decision the plan's time rule
                    probs.append(f"its time rule fired on {dd} {_hhmm(dm)}, before the plan's {td} {_hhmm(t_eff)}")
                elif exit_ts > _ts(td, close_m):
                    late.fail(f"trade {_tid(t)}: the plan closes it on {td} at {_hhmm(t_eff)}; it closed {_ny(exit_ts):%Y-%m-%d %H:%M}, "
                              "after that session's close")
                else:
                    late.ok_item()
                    n_late += exit_ts > _ts(td, t_eff)
            elif reason != "expiration" and (dd, dm) > (td, t_eff):
                probs.append(f"closed by {reason} on {dd} {_hhmm(dm)}, after the plan's time exit {td} {_hhmm(t_eff)} should have closed it")
        if overtaken:
            late.fail(f"trade {_tid(t)}: an exit was decided on {dd} at {_hhmm(dm)} and could not be filled on that session; the position was "
                      f"still open on {_ny(exit_ts):%Y-%m-%d}, a later session, when an option of it expired")
        elif not timed and reason != "expiration" and t.get("exit_signal_ts") and _ny(exit_ts).date() > dd:
            # decided on one session and filled on a later one: a leg had no recorded price at all for the rest of that session, so
            # the position was held longer than the plan says (the same fault as a time exit after its session's close)
            late.fail(f"trade {_tid(t)}: its exit ({reason.replace('_', ' ')}) was decided on {dd} at {_hhmm(dm)}; it closed "
                      f"{_ny(exit_ts):%Y-%m-%d %H:%M}, on a later session")
        if probs:
            said = str(t.get("exit_reason") or "")
            c.fail(f"trade {_tid(t)} ({said if said == reason else f'{said}, decided as {reason}'}): " + "; ".join(dict.fromkeys(probs)))
            per[_tid(t)]["problems"] += probs
        elif unchecked:
            c.skip(unchecked)
        else:
            c.ok_item()
    lout = late.out(f"{n_late} of {late.checked} time exits filled after the plan's time (a leg had no recorded price at that minute) "
                    f"but within the session; a time exit later than the session's close fails, and so does a target, a stop or an "
                    f"exit on the underlying filled on a later session than the one it was decided on, or never filled before an "
                    f"option of the position expired on a later session.")
    return c.out("each exit must be one the plan contains and happen when the plan says: a time exit decided at the plan's time on the "
                 "right session, neither before nor after it (whatever the engine calls the rule); a target or stop only when the position's gain or loss had reached the "
                 "plan's level at the exit (recomputed from the entry cash: percent of the premium, multiple of the entry price, "
                 "dollars a unit; the commissions of one unit are allowed as tolerance because the plan does not say whether the level "
                 "counts them); an exit on the underlying only when it had moved that far from its price at the entry; expiration "
                 "settlement only when the plan holds to expiration, closes at the close of the expiration day, or has its time exit "
                 "after the options have expired (a trade recorded as an expiration after an exit decided earlier on that session, its other "
                 "legs filled at the close, is judged by the rule that decided it); and nothing after "
                 "the plan's time rule."), lout


def costs_per_unit(plan: S.Backtest, t: dict) -> float:
    """Commissions of opening and closing one unit of the trade's options."""
    n = sum(abs(_signed(l)) for l in (t.get("legs") or []) if l.get("kind", "option") == "option")
    return 2 * n * plan.costs.commission_per_contract


# ----------------------------------------------------------------------------- 6. missed exits
def _close_side(data: _Data, d: date, m: int, l: dict, units: int, costs: S.Costs) -> tuple[float, float] | None:
    """(recorded price, closing fill) of a leg at a minute: the trade print, or the end-of-day quote's middle and its bid or ask."""
    exp, k, right = _d(l["expiration"]), float(l["strike"]), l["right"]
    side = -1 if _qty(l, units) > 0 else 1  # closing: a bought leg is sold
    if data.prices == "intraday":
        p = data.price(d, exp, k, right, m)
        return None if p is None else (p, _worse(p, side, costs))
    q = data.quote(d, exp, k, right)
    b, a = (_num(q.get("bid")), _num(q.get("ask"))) if q else (None, None)
    if b is None or a is None or a < b:
        return None
    return (a + b) / 2, _worse(a if side > 0 else b, side, costs)


def _missed(plan: S.Backtest, trades, per, info, data: _Data, sample) -> dict:
    c = _Check("missed_exits")
    x = plan.exits
    rules = []
    if x.underlying_up is not None or x.underlying_down is not None:
        rules.append("underlying")
    if (x.profit_target or x.stop_loss) and data.prices in ("intraday", "end_of_day"):
        rules.append("premium")
    if not rules:
        return c.out("the plan has no target, stop or underlying exit that a trade could have missed" +
                     (" that recorded prices can follow" if (x.profit_target or x.stop_loss) else "") + ".", ok=True)
    for t in sample:
        i = info[_tid(t)]
        if i.get("position") is None:
            continue
        units = int(t.get("units") or 0)
        e_ts = int(t["entry_ts"])
        dec_ts = int(t.get("exit_signal_ts") or t.get("exit_ts") or e_ts)
        dec_d, dec_m = _ny(dec_ts).date(), _minute(dec_ts)
        d0, m0 = _ny(e_ts).date(), _minute(e_ts)
        e_spot = data.spot(d0, m0)
        credit = bool(t.get("credit")) if t.get("credit") is not None else (_num(t.get("entry_cash")) or 0) > 0
        basis_u = abs(_num(t.get("entry_cash")) or 0.0) / max(units, 1)
        tol = CENT + costs_per_unit(plan, t)
        stop_l = _rule_level(x.stop_loss, basis_u, "stop", credit)[0] if x.stop_loss else None
        tgt_l = _rule_level(x.profit_target, basis_u, "target", credit)[0] if x.profit_target else None
        opt = [l for l in (t.get("legs") or []) if l.get("kind", "option") == "option"]
        stock = [l for l in (t.get("legs") or []) if l.get("kind") == "stock"]
        first_exp = min((_session_on_or_before(_d(l["expiration"])) for l in opt), default=None)
        found, unread = None, False
        d = d0
        while d <= dec_d and not found:
            if not cal.is_trading_day(d):
                d += timedelta(days=1)
                continue
            close_m = _close_minute(d)
            lo = m0 + 1 if d == d0 else 571
            hi = min(close_m, dec_m - 1) if d == dec_d else close_m
            if first_exp is not None and d == first_exp:
                hi = min(hi, close_m - 1)  # at the expiring legs' close nothing is traded any more
            if "underlying" in rules and e_spot is not None and data.bars(d):
                for m in range(lo, hi + 1):
                    s = data.spot(d, m)
                    if s is None:
                        continue
                    mv = (s / e_spot - 1) * 100
                    if x.underlying_up is not None and mv >= x.underlying_up + 1e-9:
                        found = f"the underlying was {mv:+.3f}% from the entry at {d} {_hhmm(m)}, past the plan's rise of {x.underlying_up:g}%"
                    elif x.underlying_down is not None and -mv >= x.underlying_down + 1e-9:
                        found = f"the underlying was {mv:+.3f}% from the entry at {d} {_hhmm(m)}, past the plan's fall of {x.underlying_down:g}%"
                    if found:
                        break
            elif "underlying" in rules:
                unread = True
            if "premium" in rules and not found and (first_exp is None or d <= first_exp):
                if data.frame(d) is None:
                    unread = True
                minutes = range(lo, hi + 1) if data.prices == "intraday" else ([close_m] if lo <= close_m <= hi else [])
                for m in minutes:
                    g_print = g_fill = 0.0
                    ok = True
                    for l in opt:
                        px = _close_side(data, d, m, l, units, plan.costs)
                        if px is None:
                            ok = False
                            break
                        q, mult, e = _qty(l, units), _mult(l), float(l["entry_price"])
                        g_print += q * mult * (px[0] - e)
                        g_fill += q * mult * (px[1] - e)
                    s = data.spot(d, m) if stock else None
                    if not ok or (stock and s is None):
                        continue
                    for l in stock:
                        q = _qty(l, units)
                        g_print += q * (s - float(l["entry_price"]))
                        g_fill += q * (s - float(l["entry_price"]))
                    g_print, g_fill = g_print / units, g_fill / units
                    # what the recorded prices show beyond doubt: a loss past the stop even before slippage, a gain past the target even after it
                    if stop_l is not None and -g_print >= stop_l + tol:
                        found = f"at {d} {_hhmm(m)} the position had lost {-g_print:.2f} a unit at the recorded prices, past the plan's stop of {stop_l:.2f}"
                    elif tgt_l is not None and g_fill >= tgt_l + tol:
                        found = (f"at {d} {_hhmm(m)} the position had gained {g_fill:.2f} a unit even at the closing fills, "
                                 f"past the plan's target of {tgt_l:.2f}")
                    if found:
                        break
            d += timedelta(days=1)
        if found:
            why = f"closed by {t.get('exit_reason')} at {_ny(dec_ts):%Y-%m-%d %H:%M}, but {found}"
            c.fail(f"trade {_tid(t)}: {why}")
            per[_tid(t)]["problems"].append(why)
        elif unread:
            c.skip("prices of a session in the holding period are not stored")
        else:
            c.ok_item()
    what = " and ".join({"underlying": "the underlying's move", "premium": "the position's recorded prices against the target and stop"}[r] for r in rules)
    every = "minute by minute" if data.prices == "intraday" else "at every session's close"
    return c.out(f"for {len(sample)} sampled trades (of {len(trades)}) {what} were followed {every} from the entry to the exit: none "
                 f"may have passed one of the plan's levels before the trade was closed (a stop counts when the loss at the recorded "
                 f"prices, before slippage, was past it by more than the commissions of a unit; a target when the gain after slippage was).")


def _worse(p: float, side: int, costs: S.Costs) -> float:
    """A fill at recorded price p made worse by the plan's slippage (side +1 buy, -1 sell); never below zero."""
    return max(0.0, p * (1 + side * costs.slippage_percent / 100) + side * costs.slippage_dollars)


# ----------------------------------------------------------------------------- 7. size
def _unit_legs(t: dict, use_print: bool) -> tuple[list, float, float] | None:
    """(option legs of one unit, shares of one unit, entry cash of one unit) from the record: at the fills or at the prints."""
    units = int(t.get("units") or 0)
    if units < 1:
        return None
    legs, shares, cash = [], 0.0, 0.0
    for l in t.get("legs") or []:
        r = _signed(l)
        p = _num(l.get("entry_mid") if use_print else l.get("entry_price"))
        if p is None:
            p = _num(l.get("entry_price"))
        if p is None:
            return None
        if l.get("kind") == "stock":
            shares += r
            cash -= r * p
        else:
            legs.append((l.get("right") == "C", float(l["strike"]), r, _mult(l)))
            cash -= r * _mult(l) * p
    return legs, shares, cash


def _single_expiration(t: dict) -> bool:
    return len({l.get("expiration") for l in (t.get("legs") or []) if l.get("kind", "option") == "option"}) <= 1


def _size(plan: S.Backtest, trades, per, info) -> dict:
    c = _Check("size")
    sz, acct = plan.size, plan.account
    order = sorted(trades, key=lambda t: int(t.get("entry_ts") or 0))
    for t in order:
        units = int(t.get("units") or 0)
        a = per[_tid(t)]
        if sz.type == "contracts":
            a["units"] = int(sz.value)
            if units != int(sz.value):
                c.fail(f"trade {_tid(t)}: {units} units, the plan says {int(sz.value)}")
                a["problems"].append(f"{units} units, the plan says {int(sz.value)}")
            else:
                c.ok_item()
            continue
        # the account at the entry: the starting amount plus what the trades closed by then made
        e_ts = int(t["entry_ts"])
        open_before = [o for o in order if int(o["entry_ts"]) < e_ts and int(o.get("exit_ts") or 0) > e_ts]
        if sz.type.endswith("percent") and acct.reinvest and open_before:
            c.skip("another position was open at the entry, so the account value then includes its unknown mark")
            continue
        closed = sum(_num(o.get("pnl")) or 0 for o in order if int(o.get("exit_ts") or 0) <= e_ts and o is not t)
        account = acct.capital + (closed if acct.reinvest else 0.0)
        budget = sz.value if sz.type.endswith("dollars") else sz.value / 100 * account
        slack = 1.0 if (sz.type.endswith("percent") and acct.reinvest) else 0.0  # cents of rounding in the account value
        lo_hi = _unit_risks(plan, t)
        if lo_hi is None:
            c.skip("the risk of one unit is not defined (unbounded or more than one expiration)")
            continue
        r_lo, r_hi, why = lo_hi
        if why:
            c.fail(f"trade {_tid(t)}: {why}")
            a["problems"].append(why)
            continue
        if r_hi <= 0:
            c.skip("the risk of one unit is zero")
            continue
        n_lo = math.floor((budget - slack) / r_hi + 1e-9)
        n_hi = math.floor((budget + slack) / r_lo + 1e-9) if r_lo > 0 else math.inf  # free at the recorded prices: no upper bound
        if sz.at_least_one:
            n_lo, n_hi = max(1, n_lo), max(1, n_hi)
        a["units"] = units if n_lo <= units <= n_hi else n_lo
        a["units_allowed"] = [n_lo, None if n_hi == math.inf else n_hi]
        if n_hi < 1:
            c.fail(f"trade {_tid(t)}: the budget {budget:,.2f} covers less than one unit (risk {r_lo:,.2f} to {r_hi:,.2f} a unit), so no trade may be opened")
            a["problems"].append("the budget covers less than one unit")
        elif not n_lo <= units <= n_hi:
            rng = f"{n_lo} to {n_hi}" if n_hi != math.inf else f"at least {n_lo}"
            c.fail(f"trade {_tid(t)}: {units} units; a budget of {budget:,.2f} over a risk of {r_lo:,.2f} to {r_hi:,.2f} a unit gives {rng}"
                   + (" (the engine cut the size to the displayed quantity: flag partial_fill)" if "partial_fill" in (t.get("flags") or []) else ""))
            a["problems"].append(f"{units} units, the plan's size gives {rng}")
        else:
            c.ok_item()
    return c.out("units must follow the plan's size: a fixed number; or the budget (dollars, or a percentage of the account: the "
                 "starting amount plus the P&L of the trades closed before the entry when reinvesting) over the risk of one unit, "
                 "rounded down (one unit with at_least_one). The risk of one unit is recomputed from the legs' strikes and entry "
                 "prices; because the plan does not say whether it is measured before or after slippage and commissions, any count "
                 "between the one from the recorded prices without costs and the one from the fills with opening and closing "
                 "commissions passes; a dollar of rounding in the account value is allowed when reinvesting.")


def _unit_risks(plan: S.Backtest, t: dict) -> tuple[float, float, str] | None:
    sz = plan.size
    comm = costs_per_unit(plan, t)
    a, b = _unit_legs(t, use_print=True), _unit_legs(t, use_print=False)
    if a is None or b is None:
        return None
    if sz.type.startswith("premium"):
        debits = [-a[2], -b[2]]
        if max(debits) <= 0:
            return 0.0, 0.0, "a position that takes in a credit cannot be sized by premium spent"
        return min(debits), max(debits) + comm / 2, ""
    if not _single_expiration(t):
        return None
    ml = [max_loss_per_unit(*a), max_loss_per_unit(*b)]
    if None in ml:
        return None
    lo, hi = min(ml), max(ml) + comm
    if sz.basis == "stop_loss":
        x = plan.exits
        if x.stop_loss is None:
            return 0.0, 0.0, "sized on the loss at the stop, but the plan has no stop"
        credit = b[2] > 0
        stops = [_rule_level(x.stop_loss, abs(cash), "stop", credit)[0] for cash in (a[2], b[2])]
        # the loss at the stop, or that capped at the position's maximum loss: either reading of "the loss at the stop"
        lo, hi = min(min(stops), lo), max(stops) + comm
    return lo, hi, ""


# ----------------------------------------------------------------------------- 8. profit and loss
def _pnl(plan: S.Backtest, trades, per, info) -> dict:
    c = _Check("profit_and_loss")
    rate = plan.costs.commission_per_contract
    for t in trades:
        a = per[_tid(t)]
        units = int(t.get("units") or 0)
        if any(l.get("exit_reason") in ("exercised", "assigned") for l in t.get("legs") or []):
            c.skip("a leg was exercised or assigned into shares, whose later sale is not in the trade's legs")
            continue
        cash_in = cash_out = comm = 0.0
        bad = False
        for l in t.get("legs") or []:
            q, mult = _qty(l, units), _mult(l)
            e, xp = _num(l.get("entry_price")), _num(l.get("exit_price"))
            if e is None or xp is None:
                bad = True
                break
            cash_in -= q * mult * e
            cash_out += q * mult * xp
            if l.get("kind", "option") == "option":
                comm += rate * abs(q) * (1 if l.get("exit_reason") in SETTLED else 2)
        if bad:
            c.skip("a leg has no entry or exit price")
            continue
        pnl = cash_in + cash_out - comm
        a["pnl"], a["commissions"], a["entry_cash"], a["exit_cash"] = round(pnl, 6), round(comm, 6), round(cash_in, 6), round(cash_out, 6)
        probs = []
        if abs(comm - (_num(t.get("commissions")) or 0)) > CENT / 2:
            probs.append(f"commissions {t.get('commissions'):.2f} recorded, {comm:.2f} recomputed from {rate:g} a contract")
        if abs(pnl - (_num(t.get("pnl")) or 0)) > CENT / 2:
            probs.append(f"P&L {(_num(t.get('pnl')) or 0):.2f} recorded, {pnl:.2f} recomputed from the legs' prices")
        if probs:
            c.fail(f"trade {_tid(t)}: " + "; ".join(probs))
            a["problems"] += probs
        else:
            c.ok_item()
    return c.out(f"each trade's P&L is recomputed from its legs (price x 100 x contracts in and out, shares likewise) less "
                 f"commissions of {plan.costs.commission_per_contract:g} a contract each time a contract is bought or sold; the engine "
                 f"charges nothing when a leg expires or is settled at expiration, and neither does this check. Both must equal the "
                 f"record to the cent.")


# ----------------------------------------------------------------------------- 9. maximum loss
BEYOND = 0.005  # a loss counts as beyond the maximum when it is more than half a cent past it


def _max_loss(trades, per, info, costs: S.Costs) -> dict:
    """The stated maximum loss is a payoff AT EXPIRATION. A position held to expiration cannot lose more than it (plus the
    commissions it paid): one that did is a failure. A position closed BEFORE expiration is closed at recorded prices, which
    are each leg's last trade (not made at the same moment) made worse by the plan's slippage, and can lose more: that is a
    fact of the test, counted here trade by trade so that the record must state it (the count and the largest excess are
    compared with the record's own in `summary`)."""
    c = _Check("maximum_loss")
    undefined = 0
    beyond: list[tuple[float, str]] = []
    for t in trades:
        a = per[_tid(t)]
        units = int(t.get("units") or 0)
        b = _unit_legs(t, use_print=False)
        if b is None:
            c.skip("the trade's legs have no entry prices")
            continue
        opts = [l for l in (t.get("legs") or []) if l.get("kind", "option") == "option"]
        settled = bool(opts) and all(l.get("exit_reason") in SETTLED for l in opts)
        # the commissions this trade paid: opening every contract, and closing those that were closed (expiry charges nothing)
        cost = sum(costs.commission_per_contract * abs(_qty(l, units)) * (1 if l.get("exit_reason") in SETTLED else 2) for l in opts)
        ml = max_loss_per_unit(*b) if (_single_expiration(t) and b[0]) else None
        if ml is None:
            undefined += 1
            a["max_loss"] = None
            rec = t.get("max_loss")
            if rec is not None and b[0] and _single_expiration(t):
                c.fail(f"trade {_tid(t)}: the record states a maximum loss of {rec:,.2f}, but sold calls or short shares are not "
                       "covered: the loss is unbounded")
                a["problems"].append("a maximum loss is stated for an unbounded position")
            else:
                c.ok_item()
            continue
        total = ml * units
        a["max_loss"] = round(total + cost, 6)
        probs = []
        rec = _num(t.get("max_loss"))
        if t.get("max_loss") is not None and (rec is None or abs(rec - total) > CENT):
            probs.append(f"the record's maximum loss {t.get('max_loss')} differs from {total:,.2f} recomputed at expiration")
        loss = -(_num(t.get("pnl")) or 0.0)
        if loss > total + cost + BEYOND:
            if settled:
                probs.append(f"held to expiration and lost {loss:,.2f}, more than its maximum loss of {total + cost:,.2f} (its commissions included), "
                             "which a position settled at expiration cannot do")
            else:
                a["beyond_max_loss"] = round(loss - (total + cost), 2)
                beyond.append((loss - (total + cost), _tid(t)))
        if probs:
            c.fail(f"trade {_tid(t)}: " + "; ".join(probs))
            a["problems"] += probs
        else:
            c.ok_item()
    said = ""
    if beyond:
        worst = max(beyond)
        said = (f" {len(beyond)} trade{'s' if len(beyond) != 1 else ''} closed before expiration lost more than that (the largest by "
                f"{worst[0]:,.2f}, trade {worst[1]}): not a failure of the test, and the record must state the same count and the same amount.")
    return c.out("the most a trade can lose at expiration is recomputed from its legs' strikes and entry cash (the payoff at 0, at "
                 "every strike and above the highest; unbounded when sold calls or short shares are not covered; undefined with more "
                 f"than one expiration), plus the commissions the trade paid; {undefined} trade{'s' if undefined != 1 else ''} "
                 "had no defined maximum. It must equal the record's figure, and no trade held to expiration may have lost more than it." + said)


# ----------------------------------------------------------------------------- 10. prices
def _prices(plan: S.Backtest, trades, per, info, data: _Data, sample, prices: str) -> dict:
    c = _Check("prices")
    if prices == "modeled":
        c.skipped["modeled prices are theoretical: there is no recorded price to compare with"] = len(trades)
        return c.out("the fills are not compared with stored prices.")
    pc, pd_ = plan.costs.slippage_percent, plan.costs.slippage_dollars
    for t in sample:
        units = int(t.get("units") or 0)
        e_ts = int(t["entry_ts"])
        d0, m0 = _ny(e_ts).date(), _minute(e_ts)
        probs, unread = [], False
        for l in t.get("legs") or []:
            side = 1 if _qty(l, units) > 0 else -1
            if l.get("kind") == "stock":
                # shares are bought and sold with the options: at the underlying's price at that moment, and at the official close
                # of the session on which the position's options were settled when it ended by settlement
                opts = [o for o in (t.get("legs") or []) if o.get("kind", "option") == "option"]
                # One rule: shares closed BY the settlement (recorded with the settlement's name: held to expiration) are closed at
                # the official close; shares closed by an exit of the plan (recorded with that rule's name: a time exit at the close
                # of the expiration day, or an exit decided earlier that session and finished by the settlement) were sold by that
                # exit's fill, at the underlying's price at the minute of the fill, like any other fill
                all_settled = bool(opts) and all(o.get("exit_reason") in SETTLED for o in opts)
                by_rule = l.get("exit_reason") not in SETTLED and l.get("exit_reason") not in ("expiration", None, "")
                with_settlement = all_settled and not by_rule
                for when, ts, px in (("entry", e_ts, l.get("entry_price")), ("exit", int(l.get("exit_ts") or t.get("exit_ts")), l.get("exit_price"))):
                    if when == "exit" and all_settled and by_rule:
                        last = max(_session_on_or_before(_d(o["expiration"])) for o in opts)
                        if ts != _ts(last, _close_minute(last)):
                            # the options were settled at that close, so an exit that sold the shares with them filled at that close
                            probs.append(f"the options were settled at the close of {last}, but the shares were sold by {l.get('exit_reason')} at "
                                         f"{_ny(ts):%Y-%m-%d %H:%M}: shares are bought and sold with the options")
                            continue
                    if when == "exit" and with_settlement:
                        last = max(_session_on_or_before(_d(o["expiration"])) for o in opts)
                        s = data.official_close(last)
                        if s is None:
                            unread = True
                        elif _ny(ts).date() != last:
                            probs.append(f"the options were settled on {last}, but the shares were closed on {_ny(ts).date()}: shares are bought and sold with the options")
                        elif abs(float(px) - s) > CENT / 2:
                            probs.append(f"shares closed at {float(px):.4f} when the options were settled; the official close of {last} is {s:.4f}")
                        continue
                    s = data.spot(_ny(ts).date(), _minute(ts))
                    if s is None:
                        unread = True
                    elif abs(float(px) - s) > CENT / 2:
                        probs.append(f"shares {when} filled at {float(px):.4f}, the underlying traded at {s:.4f} (the plan's slippage is for options only)")
                continue
            exp, k, right = _d(l["expiration"]), float(l["strike"]), l["right"]
            ref_in = _ref_price(data, prices, d0, m0, exp, k, right, side)
            if ref_in is None:
                unread = True if data.frame(d0) is None else unread
                if data.frame(d0) is not None:
                    probs.append(f"leg {l.get('id')}: no recorded price at the entry {d0} {_hhmm(m0)}")
            else:
                probs += _fill_ok(l, "entry", ref_in, side, pc, pd_)
            if l.get("exit_reason") in SETTLED:
                s = data.official_close(_session_on_or_before(exp))
                if s is None:
                    unread = True
                elif abs(float(l["exit_price"]) - _intrinsic(right == "C", k, s)) > CENT / 2:
                    probs.append(f"leg {l.get('id')} settled at {float(l['exit_price']):.2f}; its value against the official close "
                                 f"{s:.2f} is {_intrinsic(right == 'C', k, s):.2f}")
                continue
            x_ts = int(l.get("exit_ts") or t.get("exit_ts"))
            xd, xm = _ny(x_ts).date(), _minute(x_ts)
            ref_out = _ref_price(data, prices, xd, xm, exp, k, right, -side)
            if ref_out is None and prices == "intraday" and xm >= _close_minute(xd):
                # an exit made at the session's close for want of a recent trade: the leg's last trade of that session, however old
                ref_out = data.last_price(xd, exp, k, right, xm)
            if ref_out is None:
                if data.frame(xd) is None:
                    unread = True
                else:
                    probs.append(f"leg {l.get('id')}: no recorded price at the exit {xd} {_hhmm(xm)}")
            else:
                probs += _fill_ok(l, "exit", ref_out, -side, pc, pd_)
        if probs:
            c.fail(f"trade {_tid(t)}: " + "; ".join(probs))
            per[_tid(t)]["problems"] += probs
        elif unread:
            c.skip("the stored prices of a day of the trade could not be read")
        else:
            c.ok_item()
    src = ("the one-minute option trade bars (the close of the last bar that ended by the fill minute, at most 300 seconds old; for an exit made at "
           "the session's close for want of a recent trade, the leg's last bar of that session)"
           if prices == "intraday" else "the end-of-day quotes (the ask when buying, the bid when selling)")
    return c.out(f"for {len(sample)} trades spread over the period (of {len(trades)}) each leg's recorded price at the entry and the exit "
                 f"was read from {src}; each fill must be that price made {pc:g}% and ${pd_:g} a share worse (either order of the two, as "
                 f"the plan does not fix it), a buy never cheaper and a sale never dearer; legs settled at expiration at their value "
                 f"against the underlying's official close.")


def _ref_price(data: _Data, prices: str, d: date, m: int, exp: date, k: float, right: str, side: int) -> float | None:
    if prices == "intraday":
        return data.price(d, exp, k, right, m)
    q = data.quote(d, exp, k, right)
    if q is None:
        return None
    return _num(q.get("ask") if side > 0 else q.get("bid"))


def _fill_ok(l: dict, when: str, ref: float, side: int, pc: float, pd_: float) -> list[str]:
    out = []
    fill = _num(l.get(f"{when}_price"))
    rec = _num(l.get(f"{when}_print")) if l.get("price_source") == "trade_print" else _num(l.get(f"{when}_ask" if side > 0 else f"{when}_bid"))
    if rec is not None and abs(rec - ref) > CENT / 2:
        out.append(f"leg {l.get('id')}: the record's {when} price {rec:.2f} is not the stored {ref:.2f}")
    if fill is None:
        return out + [f"leg {l.get('id')}: no {when} fill"]
    a = max(0.0, ref * (1 + side * pc / 100) + side * pd_)
    b = max(0.0, (ref + side * pd_) * (1 + side * pc / 100))
    if min(abs(fill - a), abs(fill - b)) > 1e-6 + 1e-9 * abs(ref):
        out.append(f"leg {l.get('id')}: {when} {'bought' if side > 0 else 'sold'} at {fill:.4f}; the stored {ref:.2f} made {pc:g}% "
                   f"and ${pd_:g} worse is {a:.4f}")
    if (side > 0 and fill < ref - EPS) or (side < 0 and fill > ref + EPS):
        out.append(f"leg {l.get('id')}: {when} {'bought cheaper' if side > 0 else 'sold dearer'} ({fill:.4f}) than the recorded {ref:.2f}")
    return out


# ----------------------------------------------------------------------------- 11. costs
def _costs(trades, per, info) -> dict:
    c = _Check("costs_conformance")
    rc = rs = mc = ms = 0.0
    for t in trades:
        a = per[_tid(t)]
        units = int(t.get("units") or 0)
        slip = 0.0
        for l in t.get("legs") or []:
            q, mult = abs(_qty(l, units)), _mult(l)
            for when in ("entry", "exit"):
                if when == "exit" and l.get("exit_reason") in SETTLED:
                    continue
                ref = _num(l.get(f"{when}_mid"))
                px = _num(l.get(f"{when}_price"))
                if ref is not None and px is not None:
                    slip += abs(px - ref) * q * mult
        a["slippage"] = round(slip, 6)
        # the cost figure a result gives is measured otherwise: each option fill against the price it was taken from (the trade;
        # on quotes the ask when buying and the bid when selling), so that the half spread is part of the price, not of the cost
        taken = 0.0
        for l in t.get("legs") or []:
            if l.get("kind", "option") != "option":
                continue
            q, mult = abs(_qty(l, units)), _mult(l)
            for when in ("entry", "exit"):
                if when == "exit" and l.get("exit_reason") in SETTLED:
                    continue
                if l.get("price_source") == "trade_print":
                    ref = _num(l.get(f"{when}_print"))
                else:
                    buys = (_signed(l) > 0) == (when == "entry")
                    ref = _num(l.get(f"{when}_{'ask' if buys else 'bid'}"))
                px = _num(l.get(f"{when}_price"))
                if ref is not None and px is not None:
                    taken += abs(px - ref) * q * mult
        a["slippage_from_taken_price"] = round(taken, 6)
        rc += _num(t.get("commissions")) or 0.0
        rs += _num(t.get("slippage")) or 0.0
        mc += a.get("commissions", _num(t.get("commissions")) or 0.0)
        ms += slip
        if abs(slip - (_num(t.get("slippage")) or 0.0)) > CENT / 2:
            c.fail(f"trade {_tid(t)}: slippage {(_num(t.get('slippage')) or 0):.2f} recorded, {slip:.2f} recomputed from the fills and the recorded prices")
            a["problems"].append("slippage differs")
        else:
            c.ok_item()
    for what, rec, mine in (("commissions", rc, mc), ("slippage", rs, ms)):  # the totals are items of their own
        if abs(rec - mine) > CENT * max(1, len(trades)) / 2:
            c.fail(f"total {what}: {rec:,.2f} recorded over all trades, {mine:,.2f} recomputed")
        else:
            c.ok_item()
    return c.out(f"each trade's slippage and the two totals are compared: commissions {rc:,.2f} recorded against {mc:,.2f} "
                 f"recomputed from the plan's costs; slippage {rs:,.2f} recorded against {ms:,.2f} recomputed (each fill's distance "
                 f"from the middle of the recorded prices, which for a recorded trade is the trade itself, x 100 x contracts). The "
                 f"cost figure a result gives is recomputed apart and compared with the record's: each fill's distance from the price "
                 f"it was taken from (the trade; on quotes the ask when buying, the bid when selling).")


# ----------------------------------------------------------------------------- 12. summary
def _summary(trades) -> dict:
    p = [(_num(t.get("pnl")) or 0.0) for t in trades]
    comm = sum(_num(t.get("commissions")) or 0.0 for t in trades)
    slip = sum(_num(t.get("slippage")) or 0.0 for t in trades)
    return {"trades": len(p), "winners": sum(1 for x in p if x > 0), "losers": sum(1 for x in p if x < 0),
            "flat": sum(1 for x in p if x == 0), "net_pnl": round(sum(p), 2),
            "average_pnl": round(sum(p) / len(p), 2) if p else None, "median_pnl": round(statistics.median(p), 2) if p else None,
            "best_pnl": round(max(p), 2) if p else None, "worst_pnl": round(min(p), 2) if p else None,
            "commissions": round(comm, 2), "slippage": round(slip, 2), "total_costs": round(comm + slip, 2)}
