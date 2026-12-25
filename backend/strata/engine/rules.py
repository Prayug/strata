"""RuleStrategy: executes a declarative StrategyConfig (what the builder and the AI lab produce).

Signals and fills are separate events:
  * rules are evaluated on the signal clock (the underlying's bars)
  * a passing entry rule creates an ORDER stamped with the signal time
  * the order fills at the first option quote observed at/after signal + latency that is
    still fresh, provided it arrives within `max_fill_delay_minutes`; otherwise the order
    expires and is reported - it is never filled at a later, unrelated quote
  * exits requested while no fresh quote exists are filled at the next observable quote
"""
from __future__ import annotations

import math

from strata.core import calendar as cal
from strata.engine import expr as X
from strata.engine.conditions import evaluate, explicit_minutes, walk_leaves
from strata.engine.engine import Context, Strategy, recorded_price
from strata.engine.sequence import SequenceTracker
from strata.engine.margin import MLeg, max_profit_loss, requirement
from strata.engine.selection import refusal_is_not_stored
from strata.engine.models import StrategyConfig
from strata.engine.portfolio import Position

def position_direction(pos: Position) -> tuple[float, bool]:
    """(net delta at entry, is the position direction-neutral).

    The direction decides which way an underlying move is "in favour". A position is neutral when its bullish and
    bearish legs offset each other (a straddle, an iron condor): the net delta is small RELATIVE to the gross delta.
    It is not neutral merely because its delta is small: a far out-of-the-money long call still gains when the
    underlying rises. (An absolute threshold used to make such positions "neutral", so their target never fired and
    their stop fired on a move in either direction.) Where a leg's entry delta is unknown, its sign comes from what
    the leg is: long calls and short puts are bullish."""
    net = gross = struct = 0.0
    for l in pos.legs:
        if l.kind == "option":
            dl = l.entry_greeks[0]
            unit = (1.0 if l.is_call else -1.0)
            if not math.isfinite(dl) or dl == 0.0:
                dl = 0.5 * unit  # unknown: only the sign is used, at even weight
            x = l.ratio * dl * l.multiplier
            struct += l.ratio * unit
        else:
            x = float(l.ratio)
            struct += l.ratio
        net += x
        gross += abs(x)
    if gross < 1e-6:  # every delta is vanishing (far out of the money at entry): the legs themselves say which way it leans
        return struct, struct == 0
    if abs(net) < 0.1 * gross:
        return net, True
    return net, False


PRICE_EXITS = ("profit_target", "stop_loss", "trailing_stop")  # the price exits of a whole position whose timing the record reports (7.2.3)


def _leg_words(l) -> str:
    """A leg in a reason: "575 put"."""
    return f"{l.strike:g} {'call' if l.is_call else 'put'}"


LOSS_REASONS = {"stop_loss", "trailing_stop", "underlying_stop", "greek_stop", "strike_breach"}
PROFIT_REASONS = {"profit_target", "underlying_target"}


def reached(value: float, level: float) -> bool:
    """Is `value` at or beyond `level` (a target or stop "is met" at equality)? Prices are decimals that binary floats hold only
    approximately: a gain that is exactly 50.0% in decimal arithmetic (a print of 3.09 less 3% against a fill of 1.9982) comes to
    49.99999999999998% in floats. A difference within a billionth is equality."""
    return value >= level or math.isclose(value, level, rel_tol=1e-9, abs_tol=1e-9)
PRIORITY = ["stop_loss", "trailing_stop", "strike_breach", "underlying_stop", "greek_stop", "custom_exit", "roll", "time_exit", "dte_exit", "max_hold", "underlying_target", "profit_target"]
REASON_CLASS = {"profit_target": "target", "underlying_target": "target", "stop_loss": "stop", "trailing_stop": "stop", "underlying_stop": "stop",
                "time_exit": "time", "dte_exit": "time", "max_hold": "time"}


SEQUENCE_MAX_BAR_SECONDS = 300  # the same threshold the data planner uses for step-by-step rules


def _res_label(sec: int) -> str:
    return "daily" if sec >= 86400 else f"{sec // 60}-minute"


def _said(pnl: float, open_pnl: float, units: int) -> str:
    """How a target or stop names the profit it compared (check_exits)."""
    return f"P&L {pnl:+,.2f}" if open_pnl == pnl else f"P&L of the {units} units open {open_pnl:+,.2f} (whole position {pnl:+,.2f})"


class RuleStrategy(Strategy):
    def __init__(self, cfg: StrategyConfig, idx: int = 0):
        self.cfg = cfg
        self.idx = idx
        self.name = cfg.name
        self.symbol = cfg.symbol
        self.vol_symbol = cfg.vol_symbol
        self.allocation = cfg.allocation
        self.regime = cfg.regime
        self.entries_today = 0
        self.last_exit_t = None
        self.last_exit_reason = None
        self.exit_today = False
        self.pending: dict | None = None
        self.na_today: set[str] = set()
        ex = cfg.exits
        self.entry_minutes = set()
        for leaf in walk_leaves(cfg.entry.conditions):
            if leaf.type == "entry_times":  # open / close always have a tick, so only clock times can be unobservable
                self.entry_minutes |= {cal.parse_hhmm(x) for x in str((leaf.params or {}).get("times", "")).replace(";", ",").split(",") if x.strip() and x.strip().lower() not in ("open", "close")}
        self.explicit_minutes = explicit_minutes(cfg.entry.conditions) | explicit_minutes(ex.custom)
        self.every_minute = any(leaf.type == "plan_moments" for leaf in walk_leaves(cfg.entry.conditions))  # a research plan (Backtester._signal_ticks)
        self.tracker = SequenceTracker(cfg.entry.sequence)
        self.add_pending: dict[int, int] = {}  # root position id -> tick at which an add was first attempted (for reporting)
        self.fired_system: str | None = None  # the entry system behind the signal being worked
        import ast as _ast
        for src in [s.when for s in cfg.entry.sequence] + [a.when for a in cfg.entry.adds]:
            try:
                for n in _ast.walk(X.parse(src)):
                    if isinstance(n, _ast.Call) and n.func.id == "hhmm" and all(isinstance(a, _ast.Constant) for a in n.args):
                        self.explicit_minutes.add(int(n.args[0].value) * 60 + (int(n.args[1].value) if len(n.args) > 1 else 0))
            except X.ExprError:
                pass
        if ex.time_exit.enabled:
            self.explicit_minutes.add(cal.parse_hhmm(ex.time_exit.time))
        if ex.dte_exit.enabled:
            self.explicit_minutes.add(cal.parse_hhmm(ex.dte_exit.time))

    def on_day_start(self, ctx: Context):
        self.entries_today = 0
        self.exit_today = False
        self.na_today = set()
        self.pending = None
        self.tracker.reset()
        ctx.seq = self.tracker
        # a sequence of intraday events is only meaningful on fine bars: on hourly or daily bars the
        # steps would collapse onto a handful of ticks, so such a session is excluded, never "no signal"
        self.coarse = bool(self.tracker) and ctx.session_res > SEQUENCE_MAX_BAR_SECONDS

    def on_day_end(self, ctx: Context):
        diag = ctx.bt.diag
        if self.pending:
            self._expire(ctx, "the session closed before an eligible option quote arrived")
        if getattr(self, "coarse", False):
            diag.exclude(ctx.today, f"{self.name}: the entry is a sequence of intraday events, which needs 5-minute or finer bars; only {_res_label(ctx.session_res)} bars are stored for the session")
            return
        if self.entries_today:
            return
        if self.na_today:
            for r in sorted(self.na_today):
                diag.exclude(ctx.today, f"{self.name}: rule not evaluable - {r}")
        elif self.entry_minutes and not (self.entry_minutes & ctx.day_minutes):
            times = ", ".join(cal.fmt_hhmm(m) for m in sorted(self.entry_minutes))
            diag.exclude(ctx.today, f"{self.name}: entry time {times} ET cannot be observed with {_res_label(ctx.session_res)} price bars")

    def on_position_closed(self, ctx: Context, pos: Position):
        self.last_exit_t = pos.exit_ts
        self.last_exit_reason = pos.exit_reason
        self.exit_today = True

    # ------------------------------------------------------------------ exits
    def _open_pnl(self, pos: Position, pnl: float, use_mid: bool, value: float | None) -> float:
        """The profit of the units still open at recorded prices: their share of the entry plus their value now. A dollar target or stop
        is so many dollars a unit OPEN: after an exit stage closed some units it is compared with this, not with the whole position's
        profit, which holds the cash the stage already realised (V13 fix: a profitable stage loosened the stop and tightened the
        target by that cash over the units left). Without a stage both are the same number."""
        orig = int(pos.meta.get("original_units") or pos.units)
        if pos.units >= orig:
            return pnl
        if value is None:
            value = pos.mid_value if use_mid else pos.rec_close_value
        return pos.trigger_entry_cash(use_mid) * pos.units / orig + value

    def _price_rules(self, pos: Position, pnl: float, open_pnl: float, commit: bool) -> tuple[list, float | None, float | None, float]:
        """(hits, target level, stop level, percent of premium) of the target, the stop and the trailing stop of a position whose profit
        AT RECORDED PRICES is `pnl` (`open_pnl` for the units still open). Engine 7.2.3: the profit and the premium a percent or
        multiple rule is measured against are both at the recorded prices the fills start from, before slippage
        (Position.trigger_pnl, trigger_basis); slippage and commissions are charged on the fills only and never move a trigger, so the
        same plan at other costs has the same exits. (Until 7.2.2 both were after slippage: one cent a leg turned a 0.08 to 0.10 move
        of a spread sold for 0.06 at the fills into "twice the credit".) The levels are whole-position profits. `commit` False: a look
        on the legs' last known prices for the record only (check_exits), which moves no peak."""
        ex = self.cfg.exits
        u = max(pos.units, 1)
        basis = pos.trigger_basis
        pct = pnl / basis * 100
        peak = max(pos.peak_pnl, pnl)
        if commit:
            pos.peak_pnl = peak
        orig = int(pos.meta.get("original_units") or pos.units)
        hits: list[tuple[str, str]] = []
        tgt_thr = stop_thr = None
        said = _said  # the words are made only for a rule that is hit (V13 performance: they were formatted at every minute)
        if ex.profit_target.enabled:
            thr = ex.profit_target.value if ex.profit_target.mode == "pct" else ex.profit_target.value * u
            val = pct if ex.profit_target.mode == "pct" else open_pnl
            tgt_thr = thr / 100 * basis if ex.profit_target.mode == "pct" else thr + (pnl - open_pnl)  # in whole-position terms
            if reached(val, thr):
                hits.append(("profit_target", f"{said(pnl, open_pnl, pos.units)} ({pct:+.1f}% of premium) >= target {ex.profit_target.value:g}{'%' if ex.profit_target.mode == 'pct' else ' $/unit'}"))
        tight = pos.meta.get("stop_pct_after_stage")
        if tight is not None:  # an exit stage tightened the premium stop for what is left of the position
            stop_thr = -tight / 100 * basis
            if reached(-pct, tight):
                hits.append(("stop_loss", f"P&L {pnl:+,.2f} ({pct:+.1f}% of premium) <= stop -{tight:g}% (set by exit stage {pos.meta.get('stop_stage', '')})"))
        elif ex.stop_loss.enabled:
            thr = ex.stop_loss.value if ex.stop_loss.mode == "pct" else ex.stop_loss.value * u
            val = pct if ex.stop_loss.mode == "pct" else open_pnl
            stop_thr = -thr / 100 * basis if ex.stop_loss.mode == "pct" else -thr + (pnl - open_pnl)
            if reached(-val, thr):
                hits.append(("stop_loss", f"{said(pnl, open_pnl, pos.units)} ({pct:+.1f}% of premium) <= stop -{ex.stop_loss.value:g}{'%' if ex.stop_loss.mode == 'pct' else ' $/unit'}"))
        if pos.meta.get("breakeven_after_stage") and pnl <= 0 and not any(r == "stop_loss" for r, _ in hits):
            stop_thr = 0.0 if stop_thr is None else max(stop_thr, 0.0)
            hits.append(("stop_loss", f"total P&L {pnl:+,.2f} is back at or below zero (breakeven stop set by exit stage {pos.meta.get('stop_stage', '')})"))
        ts = ex.trailing_stop
        if ts.enabled and ts.mode != "pct":
            # dollars a unit OPEN, as the dollar target and stop above (review E4): the peak is the best profit of ONE unit (all units
            # of the entry lot are alike, so it carries over an exit stage), never the whole position's peak, which holds the cash a
            # stage realised: that armed the stop at `activate` times the fewer units left though no unit had gained `activate`.
            # Only an exit stage closes part of a position, so the peak a unit is kept only where stages exist (records without
            # stages are unchanged)
            per_unit = open_pnl / u
            peak_u = per_unit
            if ex.stages:
                peak_u = max(float(pos.meta.get("trail_peak_unit", per_unit)), per_unit)
                if commit:
                    pos.meta["trail_peak_unit"] = peak_u
            if pos.units >= orig:  # no stage has closed units: the same comparison as always, in whole-position dollars
                act, trail = ts.activate * u, ts.trail * u
                if peak >= act and peak - pnl >= trail:
                    hits.append(("trailing_stop", f"peak P&L {peak:,.2f} gave back {peak - pnl:,.2f} >= trail {trail:,.2f}"))
            elif peak_u >= ts.activate and peak_u - per_unit >= ts.trail:
                hits.append(("trailing_stop", f"peak P&L of one unit {peak_u:,.2f} gave back {peak_u - per_unit:,.2f} >= trail {ts.trail:,.2f} a unit "
                                              f"({pos.units} units open)"))
        elif ts.enabled:
            scale = basis / 100
            act, trail = ts.activate * scale, ts.trail * scale
            if peak >= act and peak - pnl >= trail:
                hits.append(("trailing_stop", f"peak P&L {peak:,.2f} gave back {peak - pnl:,.2f} >= trail {trail:,.2f}"))
        return hits, tgt_thr, stop_thr, pct

    def _has_price_rules(self) -> bool:
        ex = self.cfg.exits
        return bool(ex.profit_target.enabled or ex.stop_loss.enabled or ex.trailing_stop.enabled or ex.stages)

    def _note_cross(self, ctx: Context, pos: Position, use_mid: bool) -> None:
        """While a leg has no recent trade the price rules are not carried out (no price is invented for a fill). For the record only:
        were they met on the legs' last known prices of this session? Each stale leg is valued at its last price recorded at or before
        this minute (LegState.lk_*, never a later print); a leg that has not traded yet this session leaves the question open. The
        first minute it was met in the current wait is kept (Position.price_cross) and cleared as soon as it is not met."""
        if pos.price_cross is not None and pos.price_cross.get("day") != ctx.today_num:
            pos.price_cross = None  # "the first minute of THAT session": a wait never reaches back into an earlier session
        t_open = getattr(ctx.bt, "_t_open", None)
        val = 0.0
        waited: list[str] = []
        for l in pos.legs:
            if not l.is_open:
                continue
            if l.kind == "stock":
                if not math.isfinite(l.mid):
                    return
                val += l.qty * l.mid
                continue
            if l.stale:
                if not (math.isfinite(l.lk_bid) and math.isfinite(l.lk_ask)) or l.lk_ts > ctx.t or (t_open is not None and l.lk_ts <= t_open):
                    return
                b, a = l.lk_bid, l.lk_ask
                waited.append(_leg_words(l))
            else:
                b, a = l.bid, l.ask
                if not (math.isfinite(b) and math.isfinite(a)):
                    return
            val += l.qty * l.multiplier * (0.5 * (b + a) if use_mid else recorded_price(b, a, -1 if l.qty > 0 else 1, ctx.bt.ex))
        if pos.shares:
            s = ctx.price(pos.symbol)
            if not math.isfinite(s):
                return
            val += pos.shares * s
        pnl = pos.trigger_pnl(use_mid, val)
        hits, tgt_thr, stop_thr, _ = self._price_rules(pos, pnl, self._open_pnl(pos, pnl, use_mid, val), commit=False)
        if not hits:
            pos.price_cross = None
            return
        # engine 7.2.4 (review2 E2-2, E2-6): the first minute is kept PER RULE, and a rule's entry is dropped at the first minute it is
        # not met, so the record of a stop names the minute the STOP was met (before, the first minute any target or stop was: a target
        # met at 11:00 and a stop reached when the leg traded at 11:21 was reported as "stop reached at 11:00"). waited_for gathers every
        # leg without a recent trade at any minute of that rule's wait (before, only those of its first minute)
        reasons = {r for r, _ in hits}
        pc = pos.price_cross if pos.price_cross is not None else {"day": ctx.today_num, "date": str(ctx.today)[:10], "use_mid": use_mid, "rules": {}}
        rules = pc["rules"]
        for r in [r for r in rules if r not in reasons]:
            del rules[r]
        for r in reasons:
            if r not in PRICE_EXITS:
                continue
            e = rules.get(r)
            if e is None:
                level = stop_thr if r == "stop_loss" else tgt_thr if r == "profit_target" else None
                rules[r] = {"ts": int(ctx.t), "waited_for": list(waited), "pnl": pnl, "level_pnl": level}
            else:
                e["waited_for"] += [w for w in waited if w not in e["waited_for"]]
        pos.price_cross = pc if rules else None

    @staticmethod
    def _settles_unprinted(ctx: Context, pos: Position) -> bool:
        """Whether an open option leg expiring this session has no trade within the recent-price age: at the close instant its value
        is then its settlement value, not a price it traded at."""
        max_age = ctx.bt.max_age
        for l in pos.legs:
            if l.is_open and l.kind == "option" and l.exp == ctx.today_num:
                lk = l.lk_ts
                if not (isinstance(lk, (int, float)) and math.isfinite(lk)) or ctx.t - lk > max_age:
                    return True
        return False

    def _record_price_exit(self, ctx: Context, pos: Position, chosen: str, hits: list, pnl: float, tgt_thr, stop_thr) -> list:
        """Write what the record says of a price exit decided now (Position.price_exit), and, when its condition had been met earlier on
        the legs' last known prices, say so in its reason: never the words of an exit made on time."""
        cross = pos.price_cross
        if cross is not None and cross.get("day") != ctx.today_num:
            cross = None
        cross = (cross or {}).get("rules", {}).get(chosen)  # only the rule carried out now: another rule's minute is not this one's
        first = int(cross["ts"]) if cross and int(cross["ts"]) < ctx.t else int(ctx.t)
        level = stop_thr if chosen == "stop_loss" else tgt_thr if chosen == "profit_target" else None
        pe = {"reason": chosen, "condition_ts": first, "decided_ts": int(ctx.t), "waited_for": list(cross["waited_for"]) if first < ctx.t else [],
              "level_pnl": level, "pnl_carried_out": pnl}
        if chosen == "stop_loss" and level is not None:
            pe["beyond_level_dollars"] = max(0.0, level - pnl)
        pos.price_exit = pe
        pos.price_cross = None
        if first >= ctx.t:
            return hits
        # the exit is reported as decided when its condition was met and carried out later ("delayed", strata.engine.engine.exit_kind),
        # as a time exit that waits for a price is; the fill itself is unchanged: it is made now, when every leg has a recent trade
        if pos.exit_requested_ts is None:
            pos.exit_requested_ts = first
        word = {"profit_target": "target", "stop_loss": "stop", "trailing_stop": "trailing stop"}[chosen]
        f_et, n_et = cal.to_et(first * 1_000_000_000), cal.to_et(int(ctx.t) * 1_000_000_000)
        mins = (int(ctx.t) - first) // 60
        later = (f"{mins} minute{'s' if mins != 1 else ''} later" if f_et.date() == n_et.date()
                 else f"on {n_et.date().isoformat()} at {n_et:%H:%M}")
        legs = pe["waited_for"]
        who = (" and ".join(legs) if legs else "a leg") + " had"
        lead = f"{word} reached at {f_et:%H:%M}{'' if f_et.date() == n_et.date() else ' on ' + f_et.date().isoformat()} on the legs' last known prices, carried out {later}: the {who} not traded"
        return [(r, f"{lead}; when carried out: {txt}" if r == chosen else txt) for r, txt in hits]

    def check_exits(self, ctx: Context, pos: Position):
        ex = self.cfg.exits
        if pos.pending_exit:
            ctx.close(pos, pos.pending_exit)
            return
        # price-based rules need fresh option quotes; time / underlying rules do not
        fresh = not any(l.stale for l in pos.legs if l.is_open)
        u = max(pos.units, 1)
        hits: list[tuple[str, str]] = []
        tgt_thr = stop_thr = None
        pnl = pct = float("nan")
        use_mid = ex.trigger_price == "mid"
        if fresh:
            # engine 7.2.3: at recorded prices (see _price_rules)
            pnl = pos.trigger_pnl(use_mid)
            hits, tgt_thr, stop_thr, pct = self._price_rules(pos, pnl, self._open_pnl(pos, pnl, use_mid, None), commit=True)
            if pos.price_cross is not None and ctx.is_last_tick and self._settles_unprinted(ctx, pos):
                pass  # the close instant values an expiring leg that never traded again at its settlement: that is the trade's end, not a
                # leg trading again, so a condition standing on the last known prices still stands for the record (review2 E2-4)
            elif not hits:
                pos.price_cross = None
            elif pos.price_cross is not None:  # a rule no longer met loses its first minute (E2-2); one still met keeps it
                met = {r for r, _ in hits}
                rules = pos.price_cross.get("rules", {})
                for r in [r for r in rules if r not in met]:
                    del rules[r]
                if not rules:
                    pos.price_cross = None
        elif self._has_price_rules():
            self._note_cross(ctx, pos, use_mid)
        front = pos.front_dte(ctx.today_num)
        # a time exit later than an early close fires at that session's close. The session's last snapshot can fall a minute
        # before the closing minute itself, so the last tick counts as the close: until V9 the clamp never fired there and a
        # 0 DTE position meant to be sold at 14:30 on a 13:00 close was exercised instead (QQQ 2024-11-29, found by the
        # independent re-pricing in strata.research.reference_options)
        t_exit = cal.parse_hhmm(ex.time_exit.time) if ex.time_exit.enabled else None
        # A time exit AT the close is the same case (V11 after the evaluation: a 13:00 exit on a 13:00 close fired at the
        # closing instant without the flag, sold nothing, and the same-day call was exercised into shares)
        if ex.time_exit.enabled and (ctx.minute >= min(t_exit, ctx.close_minute) or (ctx.is_last_tick and t_exit >= ctx.close_minute)) \
                and (ex.time_exit.dte_lte is None or front <= ex.time_exit.dte_lte):
            if t_exit >= ctx.close_minute:
                pos.meta["exit_at_close"] = True  # the close instant itself may trade (Engine.close_position)
            hits.append(("time_exit", f"time {cal.fmt_hhmm(ctx.minute)} >= {ex.time_exit.time} with front DTE {front}" + (" (early close)" if t_exit > ctx.close_minute else "")))
        # the days-to-expiration exit and the maximum hold follow the same rule when their time is at or after the close
        t_dte = cal.parse_hhmm(ex.dte_exit.time) if ex.dte_exit.enabled else None
        if ex.dte_exit.enabled and front <= ex.dte_exit.dte and (ctx.minute >= min(t_dte, ctx.close_minute) or (ctx.is_last_tick and t_dte >= ctx.close_minute)):
            if t_dte >= ctx.close_minute:
                pos.meta["exit_at_close"] = True
            hits.append(("dte_exit", f"front DTE {front} <= {ex.dte_exit.dte}"))
        if ex.max_hold.enabled:
            held_min = (ctx.t - pos.entry_ts) / 60
            if ex.max_hold.minutes and held_min >= ex.max_hold.minutes:
                hits.append(("max_hold", f"held {held_min:.0f} min >= {ex.max_hold.minutes}"))
            if ex.max_hold.days:
                from strata.engine.market import from_day_num
                sessions = cal.trading_days_between(from_day_num(pos.entry_day), ctx.today)
                entry_min = cal.minute_of_day_et(pos.entry_ts * 1_000_000_000)
                # N sessions later at the same time of day (or that session's close if it ends earlier)
                at_close = sessions == ex.max_hold.days and entry_min >= ctx.close_minute
                if sessions > ex.max_hold.days or (sessions == ex.max_hold.days and ctx.minute >= min(entry_min, ctx.close_minute)) or (at_close and ctx.is_last_tick):
                    if at_close:
                        pos.meta["exit_at_close"] = True
                    hits.append(("max_hold", f"held {sessions} sessions >= {ex.max_hold.days}"))
        ue = ex.underlying
        spot = ctx.price(pos.symbol)
        if ue.enabled and math.isfinite(spot):
            d0, neutral = position_direction(pos)
            mv = (spot / pos.entry_spot - 1) * 100
            directional = mv * (1 if d0 > 0 else -1)
            if ue.move_against_pct is not None:
                against = abs(mv) if neutral else -directional
                if reached(against, ue.move_against_pct):
                    hits.append(("underlying_stop", f"underlying {spot:.2f} moved {mv:+.2f}% from entry {pos.entry_spot:.2f} ({'abs' if neutral else 'against'} {against:.2f}% >= {ue.move_against_pct:g}%)"))
            if ue.move_for_pct is not None and not neutral and reached(directional, ue.move_for_pct):
                hits.append(("underlying_target", f"underlying {spot:.2f} moved {mv:+.2f}% from entry {pos.entry_spot:.2f} in favour >= {ue.move_for_pct:g}%"))
            atr = pos.meta.get("entry_atr")
            if atr and not neutral:
                sgn = 1 if d0 > 0 else -1
                dist = (spot - pos.entry_spot) * sgn  # dollars in the position's favour
                if ue.stop_atr is not None and -dist >= ue.stop_atr * atr:
                    hits.append(("underlying_stop", f"underlying {spot:.2f} is {-dist:.2f} against the position from entry {pos.entry_spot:.2f} >= {ue.stop_atr:g} x ATR({ue.atr_period}) {atr:.2f} fixed at entry"))
                if ue.target_atr is not None and dist >= ue.target_atr * atr:
                    hits.append(("underlying_target", f"underlying {spot:.2f} is {dist:.2f} in favour from entry {pos.entry_spot:.2f} >= {ue.target_atr:g} x ATR({ue.atr_period}) {atr:.2f} fixed at entry"))
            if (ue.trail_pct is not None or (ue.trail_atr is not None and atr)) and not neutral:
                ser_ = ctx.series(pos.symbol)
                hi_, lo_ = ser_.range_between(pos.entry_ts, ctx.t)
                best = max(pos.entry_spot, hi_ if math.isfinite(hi_) else pos.entry_spot) if d0 > 0 else min(pos.entry_spot, lo_ if math.isfinite(lo_) else pos.entry_spot)
                back = (best - spot) if d0 > 0 else (spot - best)
                if ue.trail_pct is not None and back >= best * ue.trail_pct / 100:
                    hits.append(("underlying_stop", f"underlying {spot:.2f} gave back {back / best * 100:.2f}% from its best level since entry {best:.2f} >= trail {ue.trail_pct:g}%"))
                elif ue.trail_atr is not None and atr and back >= ue.trail_atr * atr:
                    hits.append(("underlying_stop", f"underlying {spot:.2f} gave back {back:.2f} from its best level since entry {best:.2f} >= {ue.trail_atr:g} x ATR {atr:.2f}"))
            if ue.strike_breach:
                b = ue.breach_buffer_pct / 100
                for l in pos.legs:
                    if l.is_open and l.kind == "option" and l.qty < 0:
                        if (l.is_call and spot > l.strike * (1 + b)) or (not l.is_call and spot < l.strike * (1 - b)):
                            hits.append(("strike_breach", f"underlying {spot:.2f} breached short {l.label()}"))
                            break
        ge = ex.greeks
        if ge.enabled and fresh:
            dlt = pos.greeks()[0] / u
            if ge.max_abs_delta is not None and abs(dlt) > ge.max_abs_delta:
                hits.append(("greek_stop", f"|delta|/unit {abs(dlt):.1f} > {ge.max_abs_delta}"))
            if ge.short_leg_delta is not None:
                for l in pos.legs:
                    if l.is_open and l.kind == "option" and l.qty < 0 and math.isfinite(l.greeks[0]) and abs(l.greeks[0]) > ge.short_leg_delta:
                        hits.append(("greek_stop", f"short {l.label()} |delta| {abs(l.greeks[0]):.2f} > {ge.short_leg_delta}"))
                        break
        if ex.custom is not None and ex.custom.children:
            ok, expl, _ = evaluate(ex.custom, ctx, pos)
            if ok:
                hits.append(("custom_exit", "; ".join(e["text"] for e in expl if e.get("passed") and not e.get("group"))))
        rr = ex.roll
        if rr.enabled and pos.roll_count < rr.max_rolls and fresh:
            trig = False
            if rr.trigger == "dte" and front <= rr.value:
                trig = True
            elif rr.trigger == "short_delta":
                trig = any(l.is_open and l.qty < 0 and math.isfinite(l.greeks[0]) and abs(l.greeks[0]) >= rr.value for l in pos.legs)
            elif rr.trigger == "loss_pct" and pct <= -rr.value:
                trig = True
            elif rr.trigger == "profit_pct" and pct >= rr.value:
                trig = True
            if trig:
                hits.append(("roll", f"roll trigger {rr.trigger} {rr.value:g} hit (roll {pos.roll_count + 1}/{rr.max_rolls})"))

        # intrabar ambiguity: could the underlying's path between ticks have touched both the
        # stop and the target? (delta-gamma estimate from completed bars; flag only)
        if fresh and tgt_thr is not None and stop_thr is not None and ctx.prev_t < ctx.t:
            ser = ctx.series(pos.symbol)
            hi, lo = ser.range_between(ctx.prev_t, ctx.t)
            if math.isfinite(hi):
                d, g, _, _ = pos.greeks()
                est = [pnl + d * (x - spot) + 0.5 * g * (x - spot) ** 2 for x in (hi, lo)]
                if max(est) >= tgt_thr and min(est) <= stop_thr:
                    pos.flags.add("intrabar_ambiguous")

        if hits:
            reasons = {r for r, _ in hits}
            if reasons & LOSS_REASONS and reasons & PROFIT_REASONS:
                pos.flags.add("ambiguous_exit")
                ctx.bt.diag.ambiguous_exits += 1
            chosen = next(r for r in PRIORITY if r in reasons)
            if chosen in PRICE_EXITS and fresh:
                hits = self._record_price_exit(ctx, pos, chosen, hits, pnl, tgt_thr, stop_thr)
            explain = [{"text": txt, "passed": True, "reason": r} for r, txt in hits]
            if chosen == "roll":
                self._roll(ctx, pos, explain)
            else:
                pos.exit_explain = explain
                ctx.close(pos, chosen, explain=explain)
            return
        if not fresh:
            return
        if ex.stages and self._check_stages(ctx, pos, pct, spot):
            return
        for rule in ex.leg_rules:
            idxs = [i for i, l in enumerate(pos.legs) if l.is_open and (l.leg_id == rule.target or l.group == rule.target)]
            for i in list(idxs):
                l = pos.legs[i]
                px = l.mid if ex.trigger_price == "mid" else (l.ask if l.qty < 0 else l.bid)
                # engine 7.2.3: against the recorded price the entry fill started from (the mid with trigger_price "mid"), not the fill
                e0 = l.entry_mid if ex.trigger_price == "mid" else l.entry_rec_price
                if not math.isfinite(e0):
                    e0 = l.entry_price
                if not math.isfinite(px) or e0 <= 0:
                    continue
                short = l.qty < 0
                chg = (px / e0 - 1) * 100
                if rule.stop_pct is not None and ((short and chg >= rule.stop_pct) or (not short and -chg >= rule.stop_pct)):
                    ctx.close(pos, "leg_stop", legs=idxs, explain=[{"text": f"{l.label()} price {px:.2f} vs entry {e0:.2f} ({chg:+.0f}%) hit leg stop {rule.stop_pct:g}% on {rule.target}", "passed": True}])
                    break
                if rule.target_pct is not None and ((short and -chg >= rule.target_pct) or (not short and chg >= rule.target_pct)):
                    ctx.close(pos, "leg_target", legs=idxs, explain=[{"text": f"{l.label()} price {px:.2f} vs entry {e0:.2f} ({chg:+.0f}%) hit leg target {rule.target_pct:g}% on {rule.target}", "passed": True}])
                    break
            if not pos.is_open:
                return

    def _check_stages(self, ctx: Context, pos: Position, pct: float, spot: float) -> bool:
        """Partial exits, in order. Returns True when a stage acted at this tick."""
        done: list = pos.meta.setdefault("stages_done", [])
        for si, st in enumerate(self.cfg.exits.stages):
            if si in done:
                continue
            why = None
            if st.profit_pct is not None:
                if math.isfinite(pct) and pct >= st.profit_pct:
                    why = f"P&L {pct:+.1f}% of premium >= {st.profit_pct:g}%"
            elif st.underlying_for_pct is not None:
                d0 = sum(l.ratio * (l.entry_greeks[0] if math.isfinite(l.entry_greeks[0]) else 0) * (l.multiplier if l.kind == "option" else 1) for l in pos.legs)
                mv = (spot / pos.entry_spot - 1) * 100 * (1 if d0 > 0 else -1) if math.isfinite(spot) and abs(d0) >= 5 else float("nan")
                if math.isfinite(mv) and reached(mv, st.underlying_for_pct):
                    why = f"underlying moved {mv:+.2f}% in favour >= {st.underlying_for_pct:g}%"
            else:
                res, text = X.explain(st.when, X.Evaluator(ctx, pos))
                if res is True:
                    why = text
            if why is None:
                return False  # ordered: a later stage waits for this one
            orig = int(pos.meta.setdefault("original_units", pos.units))
            n = min(pos.units, max(1, int(orig * st.close_pct / 100)))
            name = st.name or f"stage {si + 1}"
            expl = [{"text": f"exit stage {name}: {why} -> close {n} of {pos.units} open unit{'s' if pos.units != 1 else ''}", "passed": True, "stage": True}]
            if n >= pos.units:
                done.append(si)
                pos.exit_explain = expl
                ctx.close(pos, "stage_exit", explain=expl)
                return True
            if not ctx.bt.close_position(pos, f"stage:{name}", ctx, units=n, explain=expl):
                return True  # no size or no fresh quote for the partial close: the stage stays armed and is tried again
            done.append(si)
            pos.meta.setdefault("stage_exits", []).append({"stage": name, "t": ctx.t, "units": n, "why": why, "pnl_pct_then": round(pct, 3) if math.isfinite(pct) else None})
            if st.then_stop == "breakeven":
                pos.meta["breakeven_after_stage"], pos.meta["stop_stage"] = True, name
            if st.then_stop_pct is not None:
                pos.meta["stop_pct_after_stage"], pos.meta["stop_stage"] = st.then_stop_pct, name
            return True
        return False

    def _atr(self, ctx: Context, period: int) -> float | None:
        try:
            v = X.Evaluator(ctx).eval(f'atr({int(period)}, "1d")')
        except X.ExprError:
            return None
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0 else None

    def _hedge(self, ctx: Context):
        """Move each open position's hedge shares to minus its option delta (see DeltaHedge)."""
        h = self.cfg.hedge
        for pos in ctx.positions():
            if not pos.is_open or pos.pending_exit:
                continue
            last = pos.meta.get("hedge_t")
            if last is not None and ctx.t - last < h.rebalance_minutes * 60:
                continue
            opt = [l for l in pos.legs if l.is_open and l.kind == "option"]
            if not opt or any(not math.isfinite(l.greeks[0]) or l.stale for l in opt):
                continue  # a delta that is not known now is never guessed: the hedge stays as it is
            delta = sum(l.qty * l.multiplier * l.greeks[0] for l in opt)
            have = sum(l.qty for l in pos.legs if l.kind == "stock" and l.leg_id == "_hedge")
            want = -round(delta)
            if abs(want - have) <= h.band and last is not None:
                continue
            ctx.bt.hedge_trade(pos, want - have, ctx)
            pos.meta["hedge_t"] = ctx.t

    def _roll(self, ctx: Context, pos: Position, explain):
        if not ctx.close(pos, "roll", explain=explain):
            return
        if self.phases() is not None:
            # review E5: the new position is opened in this strategy's ENTRY phase of the same minute, after every strategy's exits,
            # so that whether it fits the account (positions, buying power) does not depend on whether a strategy that frees room at
            # this minute comes before or after this one. A subclass that runs on_snapshot its own way keeps the immediate re-entry
            self.__dict__.setdefault("_rolls_due", []).append(pos)
            return
        self._reopen_roll(ctx, pos)

    def _reopen_roll(self, ctx: Context, pos: Position):
        """Open the position a roll closed `pos` for: the same legs chosen again now, the same units."""
        sel, why, _ = ctx.select(self.cfg.legs_for(pos.meta.get("system")))
        if sel is None:
            ctx.log("roll_failed", f"roll could not reselect contracts: {why}", pos)
            return
        new, why = ctx.open(sel, pos.units, explain=[{"text": f"rolled from position {pos.id}", "passed": True}], tag="roll", meta={k: pos.meta[k] for k in ("system", "entry_atr") if pos.meta.get(k) is not None})
        if new is not None:
            new.roll_group = pos.roll_group or pos.id
            new.roll_count = pos.roll_count + 1
            self.entries_today += 1
        else:
            ctx.log("roll_failed", f"roll re-entry rejected: {why}", pos)

    # ------------------------------------------------------------------ entries
    @staticmethod
    def _loss_at_stop(ctx: Context, sl, cash: float, rec_cash: float, contracts: float, bpr: float = 1.0) -> float:
        """The money one unit loses when its stop fires, for sizing by the loss at the stop (engine 7.2.4). Since 7.2.3 the stop fires
        when the loss at RECORDED prices reaches its level (value% of the recorded premium, or the dollars); the money lost then is that
        level plus the slippage the entry fills paid (recorded cash less the cash after slippage) plus the slippage the closing fills are
        charged at the stop's prices: the per-share slippage on every contract share, and the percentage of the value bought back or
        sold at the stop. Until 7.2.3 the sizing used value% of the premium AFTER slippage, which for a position sold for a credit is
        smaller, so the higher the slippage the more units were bought for the same budget (review E2-1: $600 budget, $0.01 a share,
        100 units that lost $1,200 at the stop). No commission is counted, as in the maximum-loss basis. At zero slippage the figure is
        the level itself, to the bit, as before."""
        ex = ctx.bt.ex
        basis = abs(rec_cash) if abs(rec_cash) > 1e-9 else max(bpr, 1.0)  # the premium Position.trigger_basis measures against
        level = basis * sl.value / 100 if sl.mode == "pct" else float(sl.value)
        if level <= 0:
            return level
        entry_slip = max(0.0, rec_cash - cash)
        # the value of the open legs at recorded prices when the stop fires: trigger P&L = rec_cash + value = -level
        at_stop_value = abs(level + rec_cash)
        pct, per = ex.extra_slippage_pct / 100.0, ex.slippage_per_contract
        exit_slip = max(per * contracts + pct * at_stop_value, ex.slippage_at_least * contracts)
        if not ex.slippage_percent_first:
            exit_slip += pct * per * contracts  # execution.fill_price scales the per-share slippage by the percentage too
        return level + entry_slip + exit_slip

    @staticmethod
    def _whole(units: float) -> int:
        """Whole units in what a budget pays for. 1,100 dollars at 1.10 a share are ten contracts, but 1.10 x 100 is 110.00000000000001 in the
        computer: rounded down as it stood, it bought nine."""
        return int(math.floor(units + 1e-9))

    @staticmethod
    def _too_thin(risk: float, contracts: float) -> str:
        """"" or why no size follows from this much at risk (or paid) for one unit. A recorded price is known to a cent, so what a unit of
        `contracts` option shares has at risk is known to a cent on each of them: less than that is a rounding, and a budget divided by
        it is any number at all (V14, defect A3)."""
        least = 0.01 * contracts
        if not math.isfinite(risk) or risk >= least - 1e-9:
            return ""
        return f"sizing: one unit has {max(risk, 0.0):,.2f} at risk at these prices, less than one price step of its legs ({least:,.2f}), so no number of units follows from the budget"

    def _units(self, ctx: Context, sel) -> tuple[int, str]:
        s = self.cfg.sizing
        if s.daily_loss_stop:
            # the positions of this strategy (or, with `daily_loss_account`, of the whole account) closed in this session, and what they lost
            day0 = int(cal.session_bounds(ctx.today)[0].timestamp())
            lost = -sum(p.pnl_close() for p in ctx.account.closed if (s.daily_loss_account or p.strategy_idx == self.idx) and p.exit_ts >= day0)
            if lost >= s.daily_loss_stop - 1e-9:
                return 0, f"the daily loss stop is reached: positions closed today lost {lost:,.2f} (stop {s.daily_loss_stop:,.0f})"
        if s.method == "fixed":
            return min(s.contracts, s.max_contracts), ""
        if s.method == "expr":
            ev = X.Evaluator(ctx)
            try:
                v = ev.eval(s.expr)
            except X.ExprError as e:
                return 0, f"sizing expression could not be evaluated: {e}"
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                return 0, "sizing expression not evaluable: " + (", ".join(sorted(ev.missing)) or "it is not a number")
            n = min(self._whole(v), s.max_contracts)
            return (n, "") if n >= 1 else (0, f"sizing expression gives {v:g} units (below one)")
        if s.method == "atr_risk":
            atr = self._atr(ctx, s.atr_period)
            ch0, _ = ctx.chain()
            mult0 = ctx.bt.metas[self.symbol].multiplier
            dl = 0.0
            for x in sel:
                if x.row < 0:
                    dl += x.leg.sign * x.leg.quantity
                    continue
                g = float(ch0.delta[x.row])
                if not math.isfinite(g):
                    return 0, "sizing: the contract's delta is not available at the fill, so the ATR risk of one unit is unknown"
                dl += x.leg.sign * x.leg.quantity * mult0 * g
            if atr is None:
                return 0, f"sizing: ATR({s.atr_period}) cannot be computed yet (not enough daily history)"
            risk = abs(dl) * atr * s.atr_multiple
            thin = self._too_thin(risk, sum(x.leg.quantity * mult0 for x in sel if x.row >= 0))
            if thin:
                return 0, thin
            budget = s.pct / 100 * ctx.account.equity() * self.allocation
            n = min(self._whole(budget / risk) if risk > 0 else 0, s.max_contracts)
            return (n, "") if n >= 1 else (0, f"sizing: {s.pct:g}% budget {budget:,.0f} < risk per unit {risk:,.0f} ({s.atr_multiple:g} x ATR {atr:.2f} x delta {abs(dl):.0f})")
        ch, _ = ctx.chain()
        mult = ctx.bt.metas[self.symbol].multiplier
        spot = ctx.price()
        cash = 0.0
        rec_cash = 0.0  # the same entry at the recorded prices the fills start from, before slippage (engine 7.2.4: the stop's level)
        contracts = 0.0  # shares of option contracts in one unit (contracts x multiplier): what per-share slippage is charged on
        legs = []
        shares = 0.0
        from strata.engine.engine import fill_price
        for x in sel:
            if x.row < 0:
                shares += x.leg.sign * x.leg.quantity
                cash -= x.leg.sign * x.leg.quantity * spot
                rec_cash -= x.leg.sign * x.leg.quantity * spot
                continue
            b_, a_ = float(ch.bid[x.row]), float(ch.ask[x.row])
            px = fill_price(b_, a_, x.leg.sign, ctx.bt.ex)
            q = x.leg.sign * x.leg.quantity
            cash -= q * mult * px
            rec_cash -= q * mult * recorded_price(b_, a_, x.leg.sign, ctx.bt.ex)
            contracts += abs(q) * mult
            legs.append(MLeg(bool(ch.is_call[x.row]), float(ch.strike[x.row]), q, mult, float(ch.mid[x.row])))
        R = requirement(legs, shares, spot, ctx.bt.cfg.capital.margin_model)
        bpr = max(R - cash, 1e-9)
        base = (ctx.account.equity() if s.reinvest else ctx.bt.cfg.capital.initial_capital) * self.allocation
        if s.method in ("premium_dollars", "premium_pct"):
            debit = -cash  # premium paid for one unit (a credit position pays none)
            if debit <= 0:
                return 0, "sizing by premium spent needs a position that is paid for (a debit); this one takes in a credit - size it by risk"
            thin = self._too_thin(debit, contracts)
            if thin:
                return 0, thin
            budget = s.dollars if s.method == "premium_dollars" else s.pct / 100 * base
            units = min(self._whole(budget / debit), s.max_contracts)
            if units < 1 and s.at_least_one:
                return 1, ""
            if units < 1:
                return 0, f"one contract costs {debit:,.2f} in premium, more than the {budget:,.2f} budget per trade"
            return units, ""
        if s.method in ("risk_pct", "risk_dollars"):
            single = len({x.expiration for x in sel if x.row >= 0}) <= 1
            _, ml = max_profit_loss(legs, shares, cash) if single else (None, math.inf)
            maxloss = ml if ml is not None and math.isfinite(ml) else bpr  # nothing to lose at expiration (a collar at its floor): no size follows from that
            risk = maxloss
            sl = self.cfg.exits.stop_loss
            if s.risk_basis == "stop" and sl.enabled:
                at_stop = self._loss_at_stop(ctx, sl, cash, rec_cash, contracts, bpr)
                if at_stop > 0:
                    risk = min(at_stop, maxloss)
        else:
            risk = bpr
        thin = self._too_thin(risk, contracts)
        if thin:
            return 0, thin
        budget = s.dollars if s.method == "risk_dollars" else s.pct / 100 * base
        units = self._whole(budget / risk) if math.isfinite(risk) and risk > 0 else 0
        units = min(units, s.max_contracts)
        if units < 1 and s.at_least_one and math.isfinite(risk) and risk > 0:
            return 1, ""
        if units < 1:
            what = f"{s.pct:g}% budget" if s.method != "risk_dollars" else "risk budget"
            return 0, f"sizing: {what} {budget:,.0f} < risk per unit {risk:,.0f}"
        return units, ""

    def _expire(self, ctx: Context, why: str, kind: str = "no_price"):
        pd = self.pending
        self.pending = None
        ctx.bt.diag.expired_orders += 1
        ctx.bt.diag.skip(f"order expired unfilled: {why}")
        ctx.bt.diag.skip_signal(ctx.t, pd["signal_t"], kind, why, self.name)
        ctx.log("order_expired", f"entry signal at {cal.fmt_hhmm(pd['minute'])} ET not filled: {why}")

    def _reject(self, ctx: Context, pd: dict, kind: str, why: str, log_kind: str = "entry_skipped"):
        ctx.bt.diag.skip(why if kind != "capital" else "insufficient capital for one unit")
        ctx.bt.diag.skip_signal(ctx.t, pd["signal_t"], kind, why, self.name)
        if len(ctx.bt.events_log) < 20000:
            ctx.log(log_kind, why)

    def _try_fill(self, ctx: Context):
        pd = self.pending
        ex = ctx.bt.ex
        part = ctx.bt.partial_today.get(self.symbol)
        if part is not None:
            # engine 7.1.0: the session's option record is stored only in part. Positions open on it are priced from what is stored;
            # no entry is taken (it would slide to whatever trade the provider happens to have). Same kind as before, plainer reason
            self._expire(ctx, f"the option trade history of this session is stored only in part ({part}): no entry is taken on it", "no_option_data")
            return
        ready_t = pd["signal_t"] + ex.latency_seconds
        ch, si = ctx.chain()
        trades = ctx.bt.trades
        max_age = ctx.bt.max_age
        waited_out = ctx.t - pd["signal_t"] >= ex.max_fill_delay_minutes * 60 or ctx.is_last_tick
        eligible = False
        if ch is not None and si >= 0 and ctx.t >= ready_t:
            snap_t = int(ch.snap_ts[si])
            fresh_now = ctx.t - snap_t <= max_age
            # quotes: the quote must be observed at/after the order reaches the market (or, with
            # no latency, be a still-fresh quote at the signal time).
            # trades: only prints that already exist at the execution time can be used, and
            # only while they are recent (max_trade_age_seconds) - never a later print.
            after_signal = trades or snap_t >= ready_t or (ex.latency_seconds == 0 and pd["signal_t"] - snap_t <= max_age)
            eligible = fresh_now and after_signal
        in_auction = (ex.no_entry_first_minutes and ctx.minute < 570 + ex.no_entry_first_minutes) or (ex.no_entry_last_minutes and ctx.minute >= ctx.close_minute - ex.no_entry_last_minutes)
        if in_auction:
            if waited_out:
                self._expire(ctx, f"the order could only have filled inside the {'opening' if ctx.minute < 570 + (ex.no_entry_first_minutes or 0) else 'closing'} window, where entries are not allowed under these execution assumptions", "auction_window")
            return
        if not eligible:
            if ch is None:
                self._expire(ctx, f"no option {'trade data' if trades else 'chain'} is stored for {self.symbol} on this session", "no_option_data")
            elif waited_out:
                if trades:
                    # engine 7.1.0: under the listed-strike rule the reason names the chosen contract, as when other contracts of
                    # the chain had traded (convention section 2); the older words stay where that rule does not apply
                    why = ctx.listed_not_traded(self.cfg.legs_for(pd.get("system")))
                    # the expiration asked for is not listed on this session: the index's reason. The same decision as for a refusal of
                    # the selection below (selection.refusal_is_not_stored; this reason never holds the strike-range words)
                    if refusal_is_not_stored(why):
                        self._expire(ctx, f"{why} - the required contract is not in the stored trade data for this session", "contract_not_stored")
                    elif why:
                        self._expire(ctx, f"{why} (no contract of the expirations in play had traded in the {max_age // 60:g} min before it either)", "no_recent_trade")
                    else:
                        self._expire(ctx, f"no option trade printed within {max_age // 60:g} min of the execution time during the {ex.max_fill_delay_minutes:g} min after the signal", "no_recent_trade")
                else:
                    nxt = [int(x) for x in ch.snap_ts if x > ctx.t]
                    detail = f"next option quote is {(nxt[0] - pd['signal_t']) / 60:.0f} min after the signal" if nxt else "no later option quote this session"
                    self._expire(ctx, f"no option quote within {ex.max_fill_delay_minutes:g} min of the signal ({detail})", "no_quote")
            return
        legs_spec = self.cfg.legs_for(pd.get("system"))
        sel, why, _details = ctx.select(legs_spec)
        if sel is None:
            if trades and not waited_out:
                pd["last_reason"] = why  # keep the order working: the contract may print in the next minutes
                return
            self.pending = None
            if trades:
                ctx.bt.diag.expired_orders += 1
                # distinguish "the contract is not in the stored data" from "it is stored but did not print recently"
                absent = refusal_is_not_stored(why)
                kind = "contract_not_stored" if absent else "no_recent_trade"
                tail = "the required contract is not in the stored trade data for this session" if absent else f"no usable trade print for the required contract within {ex.max_fill_delay_minutes:g} min of the signal"
                self._reject(ctx, pd, kind, f"{why} - {tail}", "order_expired")
            else:
                self._reject(ctx, pd, "no_contract", why)
            return
        no_price = ctx.bt.impossible_price(sel, ctx, self.symbol)  # before the size, which is worked out from this price
        if no_price and not waited_out:
            pd["last_reason"] = no_price  # as for a contract that has not traded: its legs may trade again in the next minutes
            return
        self.pending = None
        if no_price:
            self._reject(ctx, pd, "rejected", no_price, "entry_rejected")
            return
        ue = self.cfg.exits.underlying
        entry_atr = self._atr(ctx, ue.atr_period) if ue.needs_atr() else None
        if ue.needs_atr() and entry_atr is None:
            # an exit that cannot be computed is not replaced by another one: the entry is skipped and reported
            self._reject(ctx, pd, "no_atr", f"ATR({ue.atr_period}) cannot be computed at this entry (not enough daily history), and the exit rules depend on it")
            return
        units, why = self._units(ctx, sel)
        if units < 1:
            self._reject(ctx, pd, "capital", why)
            return
        sel_expl = []
        for x in sel:
            if x.row < 0:
                sel_expl.append({"text": f"{x.leg.id}: {x.leg.side} {x.leg.quantity} shares", "passed": True, "selection": True})
                continue
            sm = x.leg.strike
            target = {"delta": f"|delta| ~ {sm.value:g}", "premium": f"premium ~ {sm.value:g}", "pct_otm": f"{sm.value:g}% OTM",
                      "atm_offset": f"ATM {sm.value:+g} {sm.unit}", "fixed": f"strike {sm.value:g}", "leg_offset": f"{sm.ref_leg} {sm.value:+g} {sm.unit}"}[sm.method]
            sel_expl.append({"text": f"{x.leg.id}: {x.leg.side} {x.leg.right} {x.leg.dte}DTE target {target} -> {x.strike:g}{x.leg.right} exp {x.expiration - ctx.today_num}d, delta {ch.delta[x.row]:+.3f}, " + (f"last trade {ch.mid[x.row]:.2f} printed {int(ctx.t - ch.quote_ts[x.row])}-{int(ctx.t - ch.print_start[x.row])}s earlier, in the one-minute bar ending {int(ctx.t - ch.quote_ts[x.row])}s before (no bid/ask exists in trade data)" if ch.trade_based[x.row] else f"bid/ask {ch.bid[x.row]:.2f}/{ch.ask[x.row]:.2f}"), "passed": True, "selection": True})
        delay = ctx.t - pd["signal_t"]
        timing = [{"text": f"signal {cal.fmt_hhmm(pd['minute'])} ET -> filled {cal.fmt_hhmm(ctx.minute)} ET ({delay / 60:.0f} min later, first eligible option quote)", "passed": True, "selection": True}] if delay else []
        pos, why = ctx.open(sel, units, explain=pd["explain"] + timing + sel_expl, meta={"signal_ts": pd["signal_t"], "signal_price": pd.get("signal_price"), "lot": 1, **self._entry_state(ctx), **(pd.get("state") or {}),
                                                                                         **({"system": pd["system"]} if pd.get("system") else {}), **({"entry_atr": entry_atr} if entry_atr else {})})
        if pos is None:
            self._reject(ctx, pd, "rejected", why, "entry_rejected")
            return
        pos.meta["original_units"] = pos.units
        self.entries_today += 1
        if self.cfg.hedge.enabled:
            self._hedge(ctx)

    def check_entry(self, ctx: Context):
        if self.pending:
            self._try_fill(ctx)
            return
        e = self.cfg.entry
        if self.entries_today >= e.max_entries_per_day:
            return
        if len([p for p in ctx.positions() if p.meta.get("lot", 1) == 1]) >= e.max_open_positions:
            return  # lots added to an existing position are part of it, not a new position
        if self.last_exit_t is not None and (ctx.t - self.last_exit_t) < e.cooldown_minutes * 60:
            return
        if self.exit_today and "any" not in e.reentry_after:
            cls = REASON_CLASS.get(self.last_exit_reason or "", "other")
            if "none" in e.reentry_after or cls not in e.reentry_after:
                return
        ok, explain = self.entry_signal(ctx)
        if not ok:
            return
        ctx.bt.diag.signals += 1
        self.pending = {"signal_t": ctx.t, "minute": ctx.minute, "explain": explain, "signal_price": ctx.price(), "state": self.tracker.completed if self.tracker else None, "system": self.fired_system}
        self._try_fill(ctx)

    def entry_signal(self, ctx: Context) -> tuple[bool, list[dict]]:
        """Does the entry rule fire at this tick? The event sequence (if any) must complete
        at this tick AND the condition tree must hold at this tick. Shared by the backtest
        and the signal scan, so both see exactly the same signals."""
        e = self.cfg.entry
        ctx.seq = self.tracker
        if getattr(self, "coarse", False):
            return False, []
        seq_expl: list[dict] = []
        if self.tracker:
            done, seq_expl, missing = self.tracker.advance(ctx)
            if missing:
                self.na_today |= {f"sequence: missing {m}" for m in missing}
            if not done:
                return False, seq_expl
        self.fired_system = None
        # a backtest reads the explanation only when the rule fires; the day inspector reads it at every tick and says so
        ok, explain, na = evaluate(e.conditions, ctx, lazy=not getattr(self, "explain_every_tick", False))
        if na:
            self.na_today |= {x.split("[not evaluable: ")[-1].rstrip("]") if "[not evaluable: " in x else x for x in na}
        if not e.systems or not ok:
            return ok, seq_expl + explain
        # independent entry systems: the first one, in the order listed, whose own conditions hold
        for sy in e.systems:
            ok2, expl2, na2 = evaluate(sy.conditions, ctx)
            if na2:
                self.na_today |= {f"{sy.name}: " + (x.split("[not evaluable: ")[-1].rstrip("]") if "[not evaluable: " in x else x) for x in na2}
            if ok2:
                self.fired_system = sy.name
                return True, seq_expl + explain + [{"text": f"entry system: {sy.name}" + (f" - {sy.text}" if sy.text else ""), "passed": True, "system": sy.name}] + expl2
        return False, seq_expl + explain

    def _entry_state(self, ctx: Context) -> dict:
        """Facts recorded on the position at entry so exit and add rules can refer to them later."""
        ev = X.Evaluator(ctx)
        vwap = ev.name("vwap") if ctx.session_res and ctx.session_res <= 300 else None
        o = ev.name("open")
        return {"entry_vwap": vwap, "entry_session_open": o}

    # ------------------------------------------------------------------ scaling in
    def _same_contracts(self, ctx: Context, root: Position):
        """The first lot's contracts at the current snapshot (None if one has no usable price now)."""
        from strata.engine.selection import Selected
        ch, si = ctx.chain()
        if ch is None or si < 0:
            return None, "no option data at this time"
        specs = {l.id: l for l in self.cfg.legs_for(root.meta.get("system"))}
        out = []
        for l in root.legs:
            if l.leg_id == "_hedge":
                continue  # hedge shares belong to their own lot
            spec = specs.get(l.leg_id)
            if spec is None:
                return None, f"leg {l.leg_id} is not part of the strategy definition"
            if l.kind == "stock":
                out.append(Selected(spec, -1, 0.0, -1, 0))
                continue
            i = ch.find(si, l.key)
            if i < 0:
                return None, f"{l.label()} has no {'trade print' if ctx.bt.trades else 'quote'} at this time"
            if ctx.t - int(ch.print_start[i]) > ctx.bt.max_age or not (math.isfinite(ch.bid[i]) and math.isfinite(ch.ask[i])):
                return None, f"{l.label()} has no recent {'trade print' if ctx.bt.trades else 'quote'}"
            out.append(Selected(spec, int(i), float(ch.strike[i]), int(l.exp), int(l.exp - ctx.today_num)))
        return out, ""

    def check_adds(self, ctx: Context):
        """Scale-in rules: evaluated against the first lot of every open position group."""
        rules = self.cfg.entry.adds
        if not rules:
            return
        acct = ctx.bt.account
        for root in [p for p in ctx.positions() if p.meta.get("lot", 1) == 1 and p.is_open and p.entry_ts != ctx.t]:
            lots = [x for x in list(acct.positions) + list(acct.closed) if x.meta.get("group") == root.id]
            for ri, rule in enumerate(rules):
                made = sum(1 for x in lots if x.meta.get("add_rule") == ri)
                if made >= rule.max_adds:
                    continue
                ev = X.Evaluator(ctx, root)
                res, text = X.explain(rule.when, ev)
                if res is not True:
                    continue
                if rule.contract == "same":
                    sel, why = self._same_contracts(ctx, root)
                else:
                    sel, why, _ = ctx.select(self.cfg.legs_for(root.meta.get("system")))
                key = root.id * 100 + ri
                if sel is None:
                    if key not in self.add_pending:  # report once; keep trying while the rule holds
                        self.add_pending[key] = ctx.t
                        ctx.log("add_deferred", f"add to position {root.id} wanted ({rule.text or rule.when}) but {why}; retrying", root)
                    continue
                lot = len(lots) + 2
                expl = [{"text": f"add #{made + 1} to position {root.id}: {rule.text + ': ' if rule.text else ''}{text}", "passed": True, "add": True}]
                pos, why = ctx.open(sel, rule.quantity, explain=expl, tag="add",
                                    meta={"signal_ts": self.add_pending.pop(key, ctx.t), "signal_price": ctx.price(), "group": root.id, "lot": lot, "add_rule": ri,
                                          "seq": root.meta.get("seq"), "refs": root.meta.get("refs"), **self._entry_state(ctx),
                                          **{k: root.meta[k] for k in ("system", "entry_atr") if root.meta.get(k) is not None}})
                if pos is None:
                    ctx.bt.diag.skip(f"add rejected: {why}")
                    ctx.log("add_rejected", f"add to position {root.id} rejected: {why}", root)
                    continue
                root.meta.setdefault("group", root.id)
                lots.append(pos)

    def on_snapshot(self, ctx: Context):
        self.exit_phase(ctx)
        self.entry_phase(ctx)

    def exit_phase(self, ctx: Context):
        ctx.seq = self.tracker
        for pos in list(ctx.positions()):
            if pos.entry_ts == ctx.t:
                continue
            self.check_exits(ctx, pos)

    def entry_phase(self, ctx: Context):
        ctx.seq = self.tracker
        due = self.__dict__.pop("_rolls_due", None)
        for pos in due or ():  # rolls closed in the exit phase of this minute (review E5), before any new entry
            self._reopen_roll(ctx, pos)
        self.check_adds(ctx)
        self.check_entry(ctx)
        if self.cfg.hedge.enabled:
            self._hedge(ctx)

    def phases(self):
        # a subclass that redefines on_snapshot (the day explainer, the signal scanner) is run as it wrote it
        if type(self).on_snapshot is not RuleStrategy.on_snapshot:
            return None
        return self.exit_phase, self.entry_phase
