"""Contract selection: turn declarative leg specs into concrete contracts using only the
chain snapshot observable at the decision time."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Callable, NamedTuple

import numpy as np

from strata.core import calendar as cal
from strata.core.ladder import NEAR_PCT, SHORT_DAYS, Ladder, spacing  # noqa: F401  (NEAR_PCT: plan/affected.py reads it here)
from strata.core.pricing import bs_greeks_scalar
from strata.engine.market import DayChain, day_num, exp_close_epoch, from_day_num
from strata.engine.models import LegSpec


@dataclass
class Selected:
    leg: LegSpec
    row: int  # index into DayChain arrays (-1 for stock legs)
    strike: float
    expiration: int  # day number
    dte: int


class SelectionError(Exception):
    pass


_EFFECTIVE: dict[int, int] = {}
_MOVED: set[int] = set()


def effective_expiration(e: int) -> int:
    """The day (a day number) on which a contract dated `e` stops trading and is settled.

    Its own date when the market is open that day. When the market turned out to be closed on it, the last session before:
    the exchanges move such expirations forward and the contracts keep their symbols (2025-01-09, the national day of
    mourning: contracts dated the 9th expired at the close of the 8th). A leg dated on a closed day and left to expire "on
    its date" never expired at all: found on the stored SPY history, where one such call stayed open for two years, marked
    at intrinsic value, and put $12,823 into a run's net result that none of its trades had made."""
    e = int(e)
    v = _EFFECTIVE.get(e)
    if v is None:
        d = from_day_num(e)
        v = e if cal.is_trading_day(d) else int(day_num(cal.prev_trading_day(d)))
        _EFFECTIVE[e] = v
        if v != e:
            _MOVED.add(e)
    return v


def _effective(exps: np.ndarray) -> np.ndarray:
    """`exps` with every date on which the market is closed replaced by the session before it (the same array when none is)."""
    xs = exps.tolist()
    for x in xs:
        if x not in _EFFECTIVE:
            effective_expiration(x)
    if not _MOVED or _MOVED.isdisjoint(xs):
        return exps
    return np.array([_EFFECTIVE[x] for x in xs], dtype=exps.dtype)


def _choose_expiration(exps: np.ndarray, today: int, leg: LegSpec, dated: bool = True) -> int | None:
    """The expiration among `exps` that the leg asks for. `exps` and `today` are day numbers of real dates, unless `dated`
    is False (distances from a day nobody named: the calendar cannot be asked about those)."""
    if leg.expiration is not None:
        # an exact date is that expiration or nothing: never the nearest one that happens to be listed
        e = day_num(leg.expiration)
        return int(e) if e >= today and bool((exps == e).any()) else None
    dte = (_effective(exps) if dated else exps) - today  # days until the contract really expires, which is what "1DTE" asks about
    ok = dte >= 0
    if leg.dte_min is not None:
        ok &= dte >= leg.dte_min
    if leg.dte_max is not None:
        ok &= dte <= leg.dte_max
    cand = exps[ok]
    if cand.size == 0:
        return None
    d = dte[ok]
    if leg.dte_mode == "exact" or (leg.dte_mode == "nearest" and leg.dte == 0):
        m = d == leg.dte  # a 0DTE leg never falls through to a later expiration
        return int(cand[m][0]) if m.any() else None
    if leg.dte_mode == "at_least":
        m = d >= leg.dte
        return int(cand[m][np.argmin(d[m])]) if m.any() else None
    if leg.dte_mode == "at_most":
        m = d <= leg.dte
        return int(cand[m][np.argmax(d[m])]) if m.any() else None
    return int(cand[np.argmin(np.abs(d - leg.dte) * 2 + (d < leg.dte))])  # ties -> longer


def _filters(ch: DayChain, idx: np.ndarray, leg: LegSpec, t: int, max_age: int) -> tuple[np.ndarray, dict]:
    reasons = {}
    keep = np.ones(idx.size, bool)

    def apply(mask, name):
        nonlocal keep
        bad = keep & ~mask
        if bad.any():
            reasons[name] = int(bad.sum())
        keep &= mask

    bid, ask, mid = ch.bid[idx], ch.ask[idx], ch.mid[idx]
    apply(np.isfinite(bid) & np.isfinite(ask) & (ask >= bid) & (ask > 0), "invalid_quote")
    apply(ch.quote_ts[idx] <= t, "future_quote")
    apply((t - ch.print_start[idx]) <= max_age, "stale_quote")  # a trade print: by the start of its bar, the oldest it can be
    if leg.side == "sell":
        apply(bid > max(leg.min_bid, 0.0), "no_bid")
    elif leg.min_bid > 0:
        apply(bid >= leg.min_bid, "min_bid")
    if leg.iv_min is not None:
        apply(ch.iv[idx] * 100 >= leg.iv_min, "iv_min")
    if leg.iv_max is not None:
        apply(ch.iv[idx] * 100 <= leg.iv_max, "iv_max")
    if leg.max_spread_abs is not None:
        apply((ask - bid) <= leg.max_spread_abs + 1e-9, "spread_abs")
    if leg.max_spread_pct is not None:
        with np.errstate(divide="ignore", invalid="ignore"):
            apply(np.where(mid > 0, (ask - bid) / mid * 100, np.inf) <= leg.max_spread_pct, "spread_pct")
    if leg.min_volume is not None:
        apply(ch.volume[idx] >= leg.min_volume, "min_volume")
    if leg.min_open_interest is not None:
        apply(ch.oi[idx] >= leg.min_open_interest, "min_oi")
    return idx[keep], reasons


NOT_TRADED = "had not traded in the five minutes before the entry"  # the words of a skipped entry under the listed-strike rule

# The words that mark a refusal whose contract is not in the stored data at all (an expiration, a strike or a contract outside what
# the store holds for the session), as against one that is stored but had no usable recent print. rules.py counts the first kind as
# "contract_not_stored" and the second as "no_recent_trade" through refusal_is_not_stored, the one place the decision is made (V13
# fix 6: two copies of it had drifted apart). tests/test_v13_fix6_engine_refusal_kind.py pins every refusal this module and
# engine._inexact_offset can give, and fails when a refusal is added or reworded without being classified there.
NOT_STORED_WORDS = ("in the stored chain", "contracts for", "stored strike range")


def refusal_is_not_stored(why: str | None) -> bool:
    """True when a selection's refusal says the contract asked for is not in the stored data (see NOT_STORED_WORDS)."""
    return bool(why) and any(w in why for w in NOT_STORED_WORDS)


def _ladder_step(lk: np.ndarray) -> float:
    """The usual spacing of a listed ladder: the median distance between neighbouring listed strikes (1.0 for a single strike)."""
    return spacing(lk)


def _in_hole(lk, want: float, step: float | None = None) -> tuple[float, float] | None:
    """(stored strike below, stored strike above) when `want` lies inside the ladder and a strike that is
    listed, or may be, is nearer to it than every stored one: the nearest stored strike is then a different contract from the one asked for
    (review E1: SPY 2025-04-10 calls 490-496 then 524-566). None when the nearest stored strike is shown to be the nearest listed one, or when
    `want` is beyond either end (the callers' range check says so). What shows it: strata.core.ladder. `step`: the usual spacing of a bare
    array of strikes."""
    return (lk if isinstance(lk, Ladder) else Ladder(lk, usual=step)).hole(want)


def _beyond(ladder: Ladder, want: float) -> bool:
    """Whether a price lies beyond the stored strikes so far that the last of them is not shown to be the nearest listed one: more than half a
    spacing away, or with a strike that is known to be listed nearer to it (V15: the provider's list had one next to the last stored strike)."""
    low, high, half = float(ladder.lk[0]), float(ladder.lk[-1]), ladder.around(want) / 2 + 1e-9
    return not low - half <= want <= high + half or (not low <= want <= high and ladder.nearer(want) is not None)


def _gap_between(lk, i: int, j: int, step: float | None = None) -> tuple[float, float] | None:
    """The first pair of neighbouring stored strikes between positions i and j (both included) with a strike that may be missing between them:
    counting "N strikes" across it would count only the strikes that happen to be stored. None when there is none."""
    ladder = lk if isinstance(lk, Ladder) else Ladder(lk, usual=step)
    return ladder.crossing(float(ladder.lk[i]), float(ladder.lk[j]))


class Listing(NamedTuple):
    """What the store and the application know of the strikes of one symbol beside the stored ones, for one session and moment."""
    step: float | None  # how far apart the exchange lists them near the money in short expirations; None for a symbol of which it is not known
    rows: dict  # {(expiration day number, is call): (the strike listed next above each stored one, as far as known, whether the application made its name up)}, as `listed`
    known: Callable[[int], np.ndarray]  # expiration day number -> the strikes of it that the store knows to have been listed by this moment


def _ladder(listed: dict, e: int, is_call: bool, spot: float, today_n: int, grid: "Listing | None", traded: np.ndarray | None = None) -> Ladder | None:
    """The ladder of one expiration and right, with what is known of how its strikes came into the store (`grid`). `traded`: strikes that have
    traded, which are stored whether the index names them or not."""
    lk = own = listed.get((int(e), is_call))
    if traded is not None and traded.size:
        lk = np.unique(traded if lk is None else np.concatenate([lk, traded]))
    if lk is None or lk.size == 0:
        return None
    if grid is None:
        return Ladder(lk, spot, None, listed.get((int(e), not is_call)))
    above, made_up = grid.rows.get((int(e), is_call)) or (None, None)
    if above is not None and lk is not own:  # of a strike that only its trades name, nothing is known of what is listed above it
        at = np.minimum(np.searchsorted(own, lk), own.size - 1)
        same = own[at] == lk
        above, made_up = np.where(same, above[at], 0.0), np.where(same, made_up[at], False)
    return Ladder(lk, spot, grid.step if int(e) - today_n <= SHORT_DAYS else None, listed.get((int(e), not is_call)), above,
                  (grid.rows.get((int(e), not is_call)) or (None, None))[0], made_up, grid.known(int(e)))


def _absent(ladder: Ladder, want: float) -> str:
    """Why an exact strike is not in the ladder: beyond its ends or in a hole of it, where it may exist without being stored (V14, defect A6:
    these were not told apart from the next), or between stored strikes that show that it is not listed."""
    lk, step = ladder.lk, ladder.around(want)
    a, b = float(lk[0]), float(lk[-1])
    if want < a - step / 2 - 1e-9 or want > b + step / 2 + 1e-9:
        return f"lies beyond the stored strike range {a:g}-{b:g} for this session"
    hole = _in_hole(ladder, want)
    if hole is not None:
        return f"lies in a gap of the stored strike range, {_in_words(hole, ladder.nearer(want))}"
    return "is not in the stored chain; nothing else is taken"


def _in_words(hole: tuple[float, float], missing: float) -> str:
    # V13 fix 4 (the lead's ruling): the words say what is known (no stored strike is shown to be the nearest listed one) and not that a nearer
    # strike exists or was never downloaded
    return (f"between the stored strikes {hole[0]:g} and {hole[1]:g}: a nearer strike may exist that is not stored ({missing:g}), so no other contract "
            "is taken in its place")


def _listed_choice(leg: LegSpec, e: int, lk: "Ladder | np.ndarray | None", spot: float, chosen: dict) -> tuple[float | None, str]:
    """Engine 7.1.0, the listed-strike rule: the strike an "at the money" or offset leg asks for, counted over `lk`, the strikes
    LISTED in the store's index for the session, this expiration and right (whatever their status). (strike, "") or (None, why).
    At the money is the listed strike nearest the underlying (on an exact tie the lower one); "strikes" count listed strikes
    from it (or from the referenced leg's strike); "points" must land exactly on a listed strike. A hole in the ladder is never
    filled (review E1): the money more than half the usual spacing from every listed strike, or a count of strikes across a gap
    wider than the usual spacing, is not stored, with the words "stored strike range" so that the record counts it as such."""
    sm, ladder = leg.strike, Ladder.of(lk)
    if ladder is None:
        return None, f"leg {leg.id}: no {leg.right} contracts for {from_day_num(e)} are listed in the stored chain for this session"
    lk = ladder.lk
    if sm.method == "atm_offset":
        if _beyond(ladder, spot):
            return None, f"leg {leg.id}: the underlying ({spot:.2f}) is outside the stored strike range {float(lk[0]):g}-{float(lk[-1]):g} for this session"
        hole = _in_hole(ladder, spot)
        if hole is not None:
            return None, f"leg {leg.id}: the underlying ({spot:.2f}) lies in a gap of the stored strike range, {_in_words(hole, ladder.nearer(spot))}"
        base_i = int(np.argmin(np.abs(lk - spot)))
        what = "the money"
    else:
        ref = chosen.get(sm.ref_leg)
        if ref is None or ref.row < 0:
            return None, f"leg {leg.id}: reference leg {sm.ref_leg} unresolved"
        what = f"leg {sm.ref_leg}"
        if sm.unit == "points":
            want = ref.strike + sm.value
            hit = np.flatnonzero(np.abs(lk - want) <= 1e-6)
            if not hit.size:
                return None, f"leg {leg.id}: the strike at exactly {sm.ref_leg} {sm.value:+g} dollars ({want:g}) {_absent(ladder, want)}"
            return float(lk[hit[0]]), ""
        at = np.flatnonzero(np.abs(lk - ref.strike) <= 1e-6)
        if not at.size:
            return None, f"leg {leg.id}: the strike of leg {sm.ref_leg} ({ref.strike:g}) {_absent(ladder, ref.strike)}"
        base_i = int(at[0])
    if sm.unit == "strikes":
        ti = base_i + int(round(sm.value))
        if not 0 <= ti < lk.size:
            return None, f"leg {leg.id}: the strike {sm.value:+g} strikes from {what} lies beyond the stored strike range {float(lk[0]):g}-{float(lk[-1]):g} for this session"
        gap = _gap_between(ladder, min(base_i, ti), max(base_i, ti))
        if gap is not None:
            return None, (f"leg {leg.id}: between {what} ({float(lk[base_i]):g}) and the strike {sm.value:+g} strikes from it the stored strike range "
                          f"has a gap, {gap[0]:g} to {gap[1]:g}: strikes may exist in it that are not stored ({ladder.unstored(*gap)[0]:g}), so the count cannot be made and "
                          "no other contract is taken in its place")
        return float(lk[ti]), ""
    want = float(lk[base_i]) + sm.value
    hit = np.flatnonzero(np.abs(lk - want) <= 1e-6)
    if not hit.size:
        return None, f"leg {leg.id}: the strike at exactly ATM {sm.value:+g} dollars ({want:g}) {_absent(ladder, want)}"
    return float(lk[hit[0]]), ""


def _listed_nearest(leg: LegSpec, e: int, lk: "Ladder | np.ndarray | None", spot: float) -> tuple[float | None, str]:
    """The listed-strike rule for a percentage out of the money and a fixed strike: the strike LISTED in the store's index for the
    session, this expiration and right, nearest the target (on an exact tie the lower one; the audit accepts either). (strike, "")
    or (None, why). A target beyond the listed band by more than half a strike spacing is not stored: no neighbour is taken. Nor
    is one taken across a hole inside the band (review E1): the nearest listed strike must lie within half the usual spacing."""
    sm, ladder = leg.strike, Ladder.of(lk)
    if ladder is None:
        return None, f"leg {leg.id}: no {leg.right} contracts for {from_day_num(e)} are listed in the stored chain for this session"
    lk = ladder.lk
    if sm.method == "pct_otm":
        want = spot * (1 + sm.value / 100.0) if leg.right == "C" else spot * (1 - sm.value / 100.0)
        what = f"{sm.value:g}% out of the money is strike {want:.2f}, which"
    else:
        want, what = float(sm.value), f"strike {sm.value:g}"
    if _beyond(ladder, want):
        return None, f"leg {leg.id}: {what} lies beyond the stored strike range {float(lk[0]):g}-{float(lk[-1]):g} for this session"
    hole = _in_hole(ladder, want)
    if hole is not None:
        return None, f"leg {leg.id}: {what} lies in a gap of the stored strike range, {_in_words(hole, ladder.nearer(want))}"
    return float(lk[int(np.argmin(np.abs(lk - want)))]), ""


def _nearer_without_a_price(ch: DayChain, leg: LegSpec, e: int, t: int, cand: np.ndarray, v: np.ndarray, target: float, label: str, ladder: Ladder, whole: bool) -> str:
    """A delta or premium leg under the listed-strike rule (V14). Among the contracts with a recent price (`cand`, their deltas or prices `v`)
    the nearest to the target is chosen; but a listed strike that has not traded lately, or one that may be listed and is not stored,
    can be nearer still, and then the contract asked for is not the one chosen. What such a strike would be worth is worked out at the chosen
    contract's own implied volatility, and at that of the contract on its other side: volatility differs from strike to strike, and the
    silent one's lies between (V14, round 2: 512.5 was worth 0.57 at the 510 put's and 0.20 at the 515 put's; it had cost 0.23, 0.20 was
    asked for, and the 510 put was bought at 0.11). Where any worth in between would be nearer, it cannot be told that the chosen one is
    the nearest. The estimate can only refuse: why there is no trade (without "leg x: "), or '' when none is nearer.
    A stored strike is named before one that is not: that it has not traded is known, what is not stored is only supposed.

    The strikes looked at lie from the chosen one towards the target, up to the first contract with a recent price on its other side:
    a smaller delta and a lower price are further out of the money, which is a higher call and a lower put. `whole` is an archive of
    every contract, in which nothing can be missing."""
    p = int(np.argmin(np.abs(v - target)))
    is_call, ks, err = leg.right == "C", ch.strike[cand], abs(float(v[p]) - target)
    k0 = float(ks[p])
    way = 1 if (v[p] > target) == is_call else -1
    crossed = ks[((ks - k0) * way > 0) & ((v <= target) if v[p] > target else (v >= target))]
    stop = float(crossed.min() if way > 0 else crossed.max()) if crossed.size else None
    priced = set(ks.tolist())
    line = [x for x in (ladder.lk if way > 0 else ladder.lk[::-1]).tolist() if (x - k0) * way >= 0 and (stop is None or (stop - x) * way >= 0)]
    tries: list[tuple[float, tuple | None]] = []  # (strike, the two stored strikes it would lie between; None for a stored one)
    for a, b in zip(line, line[1:]):
        lo, hi = min(a, b), max(a, b)
        if not whole:
            tries += [(x, (lo, hi)) for x in ladder.unstored(lo, hi)]
        if b not in priced:
            tries.append((b, None))
    if stop is None and not whole:
        tries.append((line[-1] + way * ladder.past(line[-1]), ()))
    if err == 0 or not tries:
        return ""
    near = np.argsort(np.abs(ks - k0), kind="stable")  # the chosen contract first
    row = next((int(i) for i in cand[near] if np.isfinite(ch.iv[int(i)]) and ch.iv[int(i)] > 0), None)
    if row is None and leg.strike.method == "delta":
        nearer = tries  # no price says how volatile: nothing shows that the next strike is not the one asked for
    else:
        i, sigma = (int(cand[p]), 0.0) if row is None else (row, float(ch.iv[row]))  # every price at what the option is worth now: so is the next one's
        years = max((int(exp_close_epoch(np.array([e]))[0]) - t) / (365 * 86400.0), 0.0)
        beyond = None if stop is None else float(ch.iv[int(cand[ks == stop][0])])  # the volatility of the first contract with a price on the other side
        sigmas = [sigma, beyond] if beyond is not None and np.isfinite(beyond) and beyond > 0 else [sigma]

        def least(k: float) -> float:
            """How near the target the strike can be, at a volatility between those of its two neighbours."""
            worth = [bs_greeks_scalar(float(ch.under[i]), k, years, ch.r, 0.0, s, is_call)[1 if leg.strike.method == "delta" else 0] for s in sigmas]
            lo, hi = min(map(abs, worth)), max(map(abs, worth))
            return max(lo - target, target - hi, 0.0)
        off = {k: least(k) for k, _ in tries}
        nearer = sorted((x for x in tries if off[x[0]] < err - 1e-9), key=lambda x: off[x[0]])
        if not nearer:
            return ""
    k, gap = min(nearer, key=lambda x: x[1] is not None)
    if gap is None:
        return f"the contract nearest {label} can be the {k:g} {'call' if is_call else 'put'} expiring {from_day_num(e)}, which {NOT_TRADED}"
    if gap:
        return f"{label} lies in a gap of the stored strike range, {_in_words(gap, k)}"
    return f"{label} lies beyond the stored strike range {float(ladder.lk[0]):g}-{float(ladder.lk[-1]):g} for this session"


def listed_not_traded(ch: DayChain | None, si: int, t: int, legs: list[LegSpec], spot: float, today: date, max_quote_age: int, listed: dict | None,
                      grid: "Listing | None" = None) -> str | None:
    """Engine 7.1.0, the listed-strike rule when the session's chain has no recent trade at all at the entry minute (no contract of
    the expirations in play has printed in the last five minutes, or none has printed yet): the contract each leg asks for is
    still chosen over the LISTED strikes, and when a leg's chosen contract had not traded in the five minutes before `t`, the
    reason is the same words `select_contracts` gives (convention section 2), whatever else of the chain traded. None when the
    rule does not apply (no index for the session, a leg chosen another way, no listed contract to choose) or every chosen
    contract has a recent price: the caller keeps its own reason then. A leg whose expiration has no listed contract on the session
    gets the words `select_contracts` gives for it ("... expiration in the stored chain"), so that the moment is counted under the
    index's reason (section 7) whether or not the chain had traded."""
    if not listed:
        return None
    today_n = day_num(today)
    exps = np.array(sorted({int(e) for e, _ in listed}), dtype=np.int64)
    alive = exps[exp_close_epoch(exps) > t] if exps.size else exps
    chosen: dict[str, Selected] = {}
    rows = np.arange(ch.rows(si).start, ch.rows(si).stop) if ch is not None and si >= 0 else np.zeros(0, dtype=np.int64)
    order = [l for l in legs if l.strike.method != "leg_offset"] + [l for l in legs if l.strike.method == "leg_offset"]
    for leg in order:
        if leg.kind == "stock":
            continue
        by_offset = leg.strike.method in ("atm_offset", "leg_offset") and leg.strike.unit in ("points", "strikes")
        if not by_offset and leg.strike.method not in ("pct_otm", "fixed"):
            return None
        e = _choose_expiration(alive, today_n, leg) if alive.size else None
        if e is None:
            if leg.expiration is not None:
                return f"leg {leg.id}: no {leg.expiration} expiration in the stored chain"
            return f"leg {leg.id}: no {'exact ' if leg.dte_mode == 'exact' or leg.dte == 0 else ''}{leg.dte}DTE expiration in the stored chain"
        lk = _ladder(listed, int(e), leg.right == "C", spot, today_n, grid)
        target, _why = _listed_choice(leg, int(e), lk, spot, chosen) if by_offset else _listed_nearest(leg, int(e), lk, spot)
        if target is None:
            return None
        mine = rows[(ch.exp[rows] == e) & (ch.is_call[rows] == (leg.right == "C")) & (np.abs(ch.strike[rows] - target) <= 1e-6)] if rows.size else rows
        recent = mine[(ch.quote_ts[mine] <= t) & ((t - ch.print_start[mine]) <= max_quote_age)] if mine.size else mine
        if recent.size == 0:
            what = f"the {target:g} {'call' if leg.right == 'C' else 'put'} expiring {from_day_num(e)}"
            return f"leg {leg.id}: the chosen contract, {what}, {NOT_TRADED}"
        chosen[leg.id] = Selected(leg, int(recent[0]), float(target), int(e), int(effective_expiration(e) - today_n))
    return None


def select_contracts(ch: DayChain, si: int, legs: list[LegSpec], spot: float, today: date, max_quote_age: int, listed: dict | None = None,
                     grid: "Listing | None" = None, exact: bool = False) -> tuple[list[Selected] | None, str, dict]:
    """Returns (selection, failure_reason, details). With `listed` ({(expiration day number, is call): sorted strikes listed in the
    store's index for the session}), "at the money" and strike offsets in dollars or in strikes are counted over those listed
    strikes, and the contract so chosen is taken only when it has a recent recorded price (never a neighbour that has one). `grid` is
    what is known of the strikes the exchange lists beside them (see Listing). `exact` (a research plan): on a whole chain a leg chosen by its price or its delta
    is the nearest of all its contracts, or none when that one could not be traded; the Builder takes the nearest among those that can."""
    t = int(ch.snap_ts[si])
    s = ch.rows(si)
    today_n = day_num(today)
    exps_all = np.unique(ch.exp[s])
    # expirations whose close is still ahead (a 0DTE after the close is not tradable)
    alive = exps_all[exp_close_epoch(exps_all) > t]
    chosen: dict[str, Selected] = {}
    details: dict = {}
    # trade data that was downloaded selectively holds a band of strikes and a few expirations, and at any moment only the
    # contracts that have printed. A leg may be filled only with the contract it asked for: when the stored data cannot show
    # that a contract is that one, the signal is left unfilled and says why (never the nearest thing that happens to be stored).
    known = getattr(ch, "complete", None)
    selective = (ch.kind == "trades") if known is None else not known  # trade bars are a band unless the dataset says it is whole; quotes are whole unless it says it is a band
    order = [l for l in legs if l.strike.method != "leg_offset"] + [l for l in legs if l.strike.method == "leg_offset"]
    for leg in order:
        if leg.kind == "stock":
            chosen[leg.id] = Selected(leg, -1, 0.0, -1, 0)
            continue
        e = _choose_expiration(alive, today_n, leg)
        if e is None:
            listed = sorted(int(x) for x in (alive - today_n)) if alive.size else []
            if leg.expiration is not None:
                if day_num(leg.expiration) < today_n:
                    return None, f"leg {leg.id}: no {leg.expiration} expiration in the stored chain (it expired before this session)", details
                near_e = min((int(x) for x in alive), key=lambda x: abs(x - day_num(leg.expiration))) if alive.size else None
                return None, (f"leg {leg.id}: no {leg.expiration} expiration in the stored chain" + (f" (nearest stored: {from_day_num(near_e)})" if near_e is not None else "")), details
            near = min(listed, key=lambda x: abs(x - leg.dte)) if listed else None
            exact = leg.dte_mode == "exact" or leg.dte == 0
            return None, (f"leg {leg.id}: no {'exact ' if exact else ''}{leg.dte}DTE expiration in the stored chain" + (f" (nearest listed: {near}DTE)" if near is not None else "")), details
        days_left = effective_expiration(e) - today_n
        if selective and leg.expiration is None and leg.dte_mode != "exact" and leg.dte != 0 and abs(int(days_left) - leg.dte) > dte_tolerance(leg.dte):
            return None, f"leg {leg.id}: no expiration within {dte_tolerance(leg.dte)} days of {leg.dte}DTE in the stored chain (nearest stored: {int(days_left)}DTE)", details
        base = np.arange(s.start, s.stop)
        m = (ch.exp[base] == e) & (ch.is_call[base] == (leg.right == "C"))
        idx_all = base[m]
        by_offset = leg.strike.method in ("atm_offset", "leg_offset") and leg.strike.unit in ("points", "strikes")
        if listed is not None and (by_offset or leg.strike.method in ("pct_otm", "fixed")):
            ladder = _ladder(listed, int(e), leg.right == "C", spot, today_n, grid)
            # V13: a percentage out of the money and a fixed strike are the LISTED strike nearest their target too, never the nearest
            # strike that happens to have traded by the entry (which depended on what had printed in the minutes before)
            target, why = _listed_choice(leg, int(e), ladder, spot, chosen) if by_offset else _listed_nearest(leg, int(e), ladder, spot)
            if target is None:
                return None, why, details
            lk = ladder.lk
            rows = idx_all[np.abs(ch.strike[idx_all] - target) <= 1e-6]
            recent = rows[(ch.quote_ts[rows] <= t) & ((t - ch.print_start[rows]) <= max_quote_age)]
            what = f"the {target:g} {'call' if leg.right == 'C' else 'put'} expiring {from_day_num(e)}"
            if recent.size == 0:
                return None, f"leg {leg.id}: the chosen contract, {what}, {NOT_TRADED}", details
            ok, rej = _filters(ch, recent, leg, t, max_quote_age)
            if rej:
                details[leg.id] = {"filtered": rej}
            if ok.size == 0:
                return None, f"leg {leg.id}: the chosen contract, {what}, is filtered out ({', '.join(f'{k}={v}' for k, v in rej.items())})", details
            j = int(ok[0])
            chosen[leg.id] = Selected(leg, j, float(ch.strike[j]), int(e), int(days_left))
            if leg.strike.method != "leg_offset":
                details.setdefault(leg.id, {})["pick"] = {"method": leg.strike.method, "strike": float(ch.strike[j]), "stored_low": float(lk[0]), "stored_high": float(lk[-1]),
                                                          "stored_strikes": int(lk.size), "expiration": int(e), "listed": True,
                                                          "edge": None if lk.size < 2 else "low" if ch.strike[j] <= lk[0] else "high" if ch.strike[j] >= lk[-1] else None}
            continue
        # a leg named by its delta or its price: the strikes listed for it, as for the legs above. What has traded can only be fewer
        ladder = (_ladder(listed, int(e), leg.right == "C", spot, today_n, grid, ch.strike[idx_all]) if listed is not None and leg.strike.method in ("delta", "premium")
                  else None)
        if idx_all.size == 0:
            if ladder is not None:
                return None, f"leg {leg.id}: the {'calls' if leg.right == 'C' else 'puts'} expiring {from_day_num(e)} {NOT_TRADED}", details
            return None, f"leg {leg.id}: no {leg.right} contracts for {from_day_num(e)}", details
        idx, rej = _filters(ch, idx_all, leg, t, max_quote_age)
        if rej:
            details[leg.id] = {"filtered": rej}
        if idx.size == 0:
            if selective:
                # a contract beyond the stored band is not stored at all, which is the reason whatever the age of the prints of its
                # neighbours. Since prints are aged by their bar's start (V13 fix 2), an order expiring 5 min after a print in the
                # minute before its signal finds them all stale at its last minute, and "all candidates filtered" would hide that the
                # contract asked for is not stored (V13 fix 6: until then only an at-the-money leg kept the band's reason)
                out = _beyond_band_when_all_filtered(ch, idx_all, leg, spot, t, max_quote_age, chosen, None if ladder is None else ladder.lk)
                if out:
                    return None, f"leg {leg.id}: {out}", details
            return None, f"leg {leg.id}: all {idx_all.size} candidates filtered ({', '.join(f'{k}={v}' for k, v in rej.items())})", details
        K = ch.strike[idx]
        sm = leg.strike
        is_call = leg.right == "C"
        all_k = np.unique(ch.strike[idx_all])
        half = (float(np.median(np.diff(all_k))) if all_k.size > 1 else 1.0) / 2 + 1e-9
        k_lo, k_hi = float(all_k.min()), float(all_k.max())
        beyond = lambda what: (None, f"leg {leg.id}: {what} lies beyond the stored strike range {k_lo:g}-{k_hi:g} for this session", details)  # noqa: E731
        # a whole chain ends at its outermost strikes: each is the nearest one up to half the spacing there, and further out there is no such strike
        # (V14: the outermost one was taken for it, the 104 call for "10% out of the money" with the share at 100)
        end_lo, end_hi = (k_lo - max(half, float(all_k[1] - all_k[0]) / 2), k_hi + max(half, float(all_k[-1] - all_k[-2]) / 2)) if all_k.size > 1 else (k_lo - half, k_hi + half)
        past = lambda what: beyond(what) if selective else (None, f"leg {leg.id}: {what} is further out than any strike in this session's prices ({k_lo:g} to {k_hi:g})", details)  # noqa: E731

        def unusable(place: float) -> str:
            """Why the contract a rule names on a whole chain could not be traded, '' when it could. Its neighbour is another contract (V14: the 19 put, in the money, was
            sold for the 17.5 nobody bid for). A leg with a filter of its own (volume, spread) is different: it asks for the nearest strike among those that pass."""
            if selective or not rej or not set(rej) <= {"invalid_quote", "future_quote", "stale_quote", "no_bid"}:
                return ""
            named = float(all_k[np.argmin(np.abs(all_k - place))])
            if abs(named - place) >= float(np.min(np.abs(K - place))) - 1e-6:
                return ""
            return no_quote(named)

        def no_quote(named: float) -> str:
            return (f"leg {leg.id}: the chosen contract, the {named:g} {'call' if is_call else 'put'} expiring {from_day_num(e)}, had no usable quote at this time "
                    f"(candidates filtered: {', '.join(f'{k}={v}' for k, v in rej.items())})")

        if sm.method in ("delta", "premium"):
            if sm.method == "delta":
                target = abs(sm.value) if abs(sm.value) <= 1 else abs(sm.value) / 100.0
                val = np.abs(ch.delta[idx])
                label, fmt = f"|delta| {target:g}", (lambda x: f"|delta| {x:.2f}")
            else:
                target = float(sm.value)
                val = ch.mid[idx].astype(float)
                label, fmt = f"a premium near {target:g}", (lambda x: f"a last trade at {x:.2f}")
            ok = np.isfinite(val)
            if not ok.any():
                return None, f"leg {leg.id}: no {'deltas' if sm.method == 'delta' else 'prices'} available", details
            cand, v = idx[ok], val[ok]
            p = int(np.argmin(np.abs(v - target)))
            j = cand[p]
            if exact and not selective and rej and set(rej) <= {"invalid_quote", "future_quote", "stale_quote", "no_bid"}:   # a crossed quote too (round 3)
                # the put nearest four cents had no bid, and the one sold for it was the 57 in the money, at 0.74 (V14)
                rest = np.setdiff1d(idx_all, idx)
                far = np.abs((np.abs(ch.delta[rest]) if sm.method == "delta" else ch.mid[rest].astype(float)) - target)
                far = np.where(np.isfinite(far), far, np.inf)
                if far.size and float(far.min()) < abs(float(v[p]) - target) - 1e-6:
                    return None, no_quote(float(ch.strike[rest[int(np.argmin(far))]])), details
            if ladder is not None:
                why = _nearer_without_a_price(ch, leg, int(e), t, cand, v, target, label, ladder, not selective)
                if why:
                    return None, f"leg {leg.id}: {why}", details
            elif selective:
                # the band of strikes that is stored must be able to show that this IS the contract asked for
                err = abs(float(v[p]) - target)
                near = err <= 0.10 if sm.method == "delta" else (target > 0 and err / target <= 0.25)
                above, below = v >= target, v <= target
                grid_best = False
                if above.any() and below.any():
                    # prints on both sides of the target: if no stored strike lies between the two nearest, nothing closer exists
                    ka = float(ch.strike[cand[above][np.argmin(v[above])]])
                    kb = float(ch.strike[cand[below][np.argmax(v[below])]])
                    grid_best = not bool(((all_k > min(ka, kb) + 1e-9) & (all_k < max(ka, kb) - 1e-9)).any())
                if not (near or grid_best):
                    k_sel = float(ch.strike[j])
                    if not (above.any() and below.any()):
                        # every recent print is on one side of the target: the contract asked for is further out of the money
                        # (all too rich) or further in the money (all too cheap). Is a stored strike left in that direction?
                        outward = bool(above.all()) == is_call  # too rich: calls need a higher strike, puts a lower one
                        ks_c = ch.strike[cand]
                        if (outward and float(ks_c.max()) >= k_hi - 1e-9) or (not outward and float(ks_c.min()) <= k_lo + 1e-9):
                            return beyond(f"{label} (the outermost stored strike {float(ks_c.max()) if outward else float(ks_c.min()):g} has {fmt(float(v[np.argmax(ks_c)] if outward else v[np.argmin(ks_c)]))})")
                    return None, f"leg {leg.id}: no contract near {label} has a usable trade print at this time (the nearest with one is the {k_sel:g} strike, {fmt(float(v[p]))})", details
            elif getattr(ch, "modeled", False) and v.size > 1 and float(ch.strike[j]) in (k_lo, k_hi) and (bool((v > target).all()) or bool((v < target).all())):
                # modeled prices are made for the strikes a few percent around the share: the contract asked for has a price as well, only none was made for it
                by_strike = v[np.argsort(ch.strike[cand])]
                ends = by_strike[:2] if float(ch.strike[j]) == k_lo else by_strike[-2:]
                if abs(float(v[p]) - target) > abs(float(ends[1] - ends[0])) / 2 + 1e-9:
                    return past(label)
        elif sm.method == "pct_otm":
            target = spot * (1 + sm.value / 100.0) if is_call else spot * (1 - sm.value / 100.0)
            j = idx[np.argmin(np.abs(K - target))]
            if selective:
                if not (k_lo - half <= target <= k_hi + half):
                    return beyond(f"{sm.value:g}% out of the money is strike {target:.2f}, which")
                why = _next_to(all_k, target, float(ch.strike[j]), f"{sm.value:g}% out of the money (strike {target:.2f})")
                if why:
                    return None, f"leg {leg.id}: {why}", details
            elif not (end_lo <= target <= end_hi):
                return past(f"{sm.value:g}% out of the money (strike {target:.2f})")
            if why := unusable(target):
                return None, why, details
        elif sm.method == "fixed":
            j = idx[np.argmin(np.abs(K - sm.value))]
            if selective and abs(float(ch.strike[j]) - sm.value) > half:
                if k_lo - half <= sm.value <= k_hi + half:
                    return None, f"leg {leg.id}: strike {sm.value:g} has no usable trade print at this time (nearest printed: {float(ch.strike[j]):g})", details
                return beyond(f"strike {sm.value:g}")
            if not selective and not (end_lo <= sm.value <= end_hi):
                return past(f"strike {sm.value:g}")
            if why := unusable(float(sm.value)):
                return None, why, details
        elif sm.method == "atm_offset":
            if selective:
                # selectively stored data only holds a band of strikes: if the underlying has left it,
                # the at-the-money contract is not stored and a neighbour must not be passed off as ATM
                if not (k_lo - half <= spot <= k_hi + half):
                    return None, f"leg {leg.id}: the underlying ({spot:.2f}) is outside the stored strike range {k_lo:g}-{k_hi:g} for this session", details
                # V14: nor in a hole of the band, as in _listed_choice: the 480 strike asked for by a question about 13:15 is not known at 10:00,
                # and 481 was bought as "at the money" without a word
                hole = _in_hole(all_k, spot, _ladder_step(all_k))
                if hole is not None:
                    return None, (f"leg {leg.id}: the underlying ({spot:.2f}) lies in a gap of the stored strike range, between the stored strikes {hole[0]:g} and {hole[1]:g}, each "
                                  f"more than half the usual spacing ({Ladder(all_k).around(spot):g}) away: a nearer strike may exist that is not stored or has not traded yet, so no other "
                                  "contract is taken in its place"), details
            elif not (end_lo <= spot <= end_hi):
                return past(f"the strike at the money ({spot:.2f})")
            atm = all_k[np.argmin(np.abs(all_k - spot))]
            if sm.unit == "strikes" and not (0 <= int(np.argmin(np.abs(all_k - atm))) + int(round(sm.value)) < all_k.size):
                return past(f"the strike {sm.value:+g} strikes from the money")
            target = _offset(atm, sm.value, sm.unit, all_k)
            j = idx[np.argmin(np.abs(K - target))]
            if why := unusable(target):
                return None, why, details
            if sm.unit == "points" and abs(ch.strike[j] - target) > _tol(sm.value):
                return None, f"leg {leg.id}: no tradable strike at ATM {sm.value:+g} ({target:g}); nearest {ch.strike[j]:g}", details
            if selective and sm.unit == "strikes" and abs(float(ch.strike[j]) - target) > 1e-6:
                return None, f"leg {leg.id}: strike {target:g} (the money {sm.value:+g} strikes) has no usable trade print at this time (nearest printed: {float(ch.strike[j]):g})", details
            if selective and sm.unit == "pct":
                if not (k_lo - half <= target <= k_hi + half):
                    return beyond(f"the money {sm.value:+g}% is strike {target:.2f}, which")
                why = _next_to(all_k, target, float(ch.strike[j]), f"the money {sm.value:+g}% (strike {target:.2f})")
                if why:
                    return None, f"leg {leg.id}: {why}", details
            if not selective and sm.unit == "pct" and not (end_lo <= target <= end_hi):
                return past(f"the money {sm.value:+g}% (strike {target:.2f})")
        else:  # leg_offset
            ref = chosen.get(sm.ref_leg)
            if ref is None or ref.row < 0:
                return None, f"leg {leg.id}: reference leg {sm.ref_leg} unresolved", details
            if sm.unit == "strikes" and not (0 <= int(np.argmin(np.abs(all_k - ref.strike))) + int(round(sm.value)) < all_k.size):
                return past(f"the strike {sm.value:+g} strikes from leg {sm.ref_leg}")
            target = _offset(ref.strike, sm.value, sm.unit, all_k)
            j = idx[np.argmin(np.abs(K - target))]
            if why := unusable(target):
                return None, why, details
            if sm.value != 0 and np.sign(ch.strike[j] - ref.strike) != np.sign(sm.value):
                return None, f"leg {leg.id}: no strike {sm.value:+g} {sm.unit} from leg {sm.ref_leg}", details
            if sm.unit != "strikes" and abs(ch.strike[j] - target) > _tol(target - ref.strike):
                return None, f"leg {leg.id}: no tradable strike at {sm.ref_leg} {sm.value:+g} {sm.unit} ({target:g}); nearest {ch.strike[j]:g}", details
            if selective and sm.unit == "strikes" and abs(float(ch.strike[j]) - target) > 1e-6:
                return None, f"leg {leg.id}: strike {target:g} ({sm.ref_leg} {sm.value:+g} strikes) has no usable trade print at this time (nearest printed: {float(ch.strike[j]):g})", details
        chosen[leg.id] = Selected(leg, int(j), float(ch.strike[j]), int(e), int(days_left))
        if sm.method != "leg_offset":
            ks = np.unique(ch.strike[idx_all]) if ladder is None else ladder.lk
            k_sel = float(ch.strike[j])
            pick = {"method": sm.method, "strike": k_sel, "stored_low": float(ks.min()), "stored_high": float(ks.max()), "stored_strikes": int(ks.size), "expiration": int(e),
                    "edge": None if ks.size < 2 or sm.method == "fixed" else "low" if k_sel <= ks.min() else "high" if k_sel >= ks.max() else None}
            if sm.method == "delta":
                pick.update(target=float(abs(sm.value) if abs(sm.value) <= 1 else abs(sm.value) / 100.0), achieved=float(abs(ch.delta[j])) if np.isfinite(ch.delta[j]) else None)
            elif sm.method == "premium":
                pick.update(target=float(sm.value), achieved=float(ch.mid[j]) if np.isfinite(ch.mid[j]) else None)
            elif sm.method == "pct_otm":
                pick.update(target=float(spot * (1 + sm.value / 100.0) if is_call else spot * (1 - sm.value / 100.0)), achieved=k_sel)
            details.setdefault(leg.id, {})["pick"] = pick
    return [chosen[l.id] for l in legs], "", details


def dte_tolerance(dte: int) -> int:
    """On selectively stored data: how far the chosen expiration may be from the days-to-expiration a leg asked for.
    Listed expirations are at most a few days apart near the front and weeks apart further out, so the nearest LISTED one is
    within about a quarter of the request; further away than that, what is stored is simply not the expiration asked for."""
    return max(6, int(round(0.25 * dte)))


def _next_to(strikes: np.ndarray, target: float, chosen_k: float, what: str) -> str:
    """'' when the chosen strike is one of the two stored strikes either side of the target, else why it is not acceptable."""
    below, above = strikes[strikes <= target + 1e-9], strikes[strikes >= target - 1e-9]
    a = float(below.max()) if below.size else float(strikes.min())
    b = float(above.min()) if above.size else float(strikes.max())
    if abs(chosen_k - a) < 1e-9 or abs(chosen_k - b) < 1e-9:
        return ""
    return f"neither stored strike next to {what} ({a:g}{'' if a == b else f' and {b:g}'}) has a usable trade print at this time (the nearest with one is {chosen_k:g})"


def _beyond_band_when_all_filtered(ch: DayChain, idx_all: np.ndarray, leg: LegSpec, spot: float, t: int, max_age: int, chosen: dict, lk: np.ndarray | None = None) -> str:
    """select_contracts on selectively stored data when every candidate of a leg was filtered out: the words "... lies beyond / is
    outside the stored strike range ..." (without "leg x: ") when the contract the leg asks for is outside the band of strikes stored
    for the session, else ''. The same tests, in the same order and with the same words, as select_contracts makes when some
    candidate is usable, so that the reason of a contract that is not stored does not depend on how old its neighbours' prints are.
    Strikes, the money and percentages need no price. A delta or a premium does: it is read, for these words only (nothing is filled
    from it), from the prints that may still be within the age limit (their bar ENDED at most `max_age` before), the prints that
    were usable before V13 fix 2 aged them by their bar's start; with none of those it is not judged (''). `lk`: the strikes listed in the
    store, where they are known; else those that have traded."""
    sm = leg.strike
    all_k = np.unique(ch.strike[idx_all]) if lk is None else lk
    if all_k.size == 0:
        return ""
    half = (float(np.median(np.diff(all_k))) if all_k.size > 1 else 1.0) / 2 + 1e-9
    k_lo, k_hi = float(all_k.min()), float(all_k.max())
    beyond = lambda what: f"{what} lies beyond the stored strike range {k_lo:g}-{k_hi:g} for this session"  # noqa: E731
    is_call = leg.right == "C"
    if sm.method == "pct_otm":
        target = spot * (1 + sm.value / 100.0) if is_call else spot * (1 - sm.value / 100.0)
        return "" if k_lo - half <= target <= k_hi + half else beyond(f"{sm.value:g}% out of the money is strike {target:.2f}, which")
    if sm.method == "fixed":
        return "" if k_lo - half <= sm.value <= k_hi + half else beyond(f"strike {sm.value:g}")
    if sm.method == "atm_offset":
        if not (k_lo - half <= spot <= k_hi + half):
            return f"the underlying ({spot:.2f}) is outside the stored strike range {k_lo:g}-{k_hi:g} for this session"
        atm = all_k[np.argmin(np.abs(all_k - spot))]
        if sm.unit == "strikes" and not (0 <= int(np.argmin(np.abs(all_k - atm))) + int(round(sm.value)) < all_k.size):
            return beyond(f"the strike {sm.value:+g} strikes from the money")
        if sm.unit == "pct":
            target = _offset(atm, sm.value, sm.unit, all_k)
            if not (k_lo - half <= target <= k_hi + half):
                return beyond(f"the money {sm.value:+g}% is strike {target:.2f}, which")
        return ""
    if sm.method == "leg_offset":
        ref = chosen.get(sm.ref_leg)
        if ref is not None and ref.row >= 0 and sm.unit == "strikes" and not (0 <= int(np.argmin(np.abs(all_k - ref.strike))) + int(round(sm.value)) < all_k.size):
            return beyond(f"the strike {sm.value:+g} strikes from leg {sm.ref_leg}")
        return ""
    if sm.method not in ("delta", "premium"):
        return ""
    # the prints whose bar ended within the age limit, through the same filters (the start-of-bar age widened by the bar's length,
    # then the bar-end age itself, so that a quote row keeps its own limit)
    rows, _ = _filters(ch, idx_all, leg, t, max_age + int(np.max(ch.quote_ts[idx_all] - ch.print_start[idx_all])))
    rows = rows[(t - ch.quote_ts[rows]) <= max_age]
    if rows.size == 0:
        return ""
    if sm.method == "delta":
        target = abs(sm.value) if abs(sm.value) <= 1 else abs(sm.value) / 100.0
        val = np.abs(ch.delta[rows])
        label, fmt = f"|delta| {target:g}", (lambda x: f"|delta| {x:.2f}")
    else:
        target = float(sm.value)
        val = ch.mid[rows].astype(float)
        label, fmt = f"a premium near {target:g}", (lambda x: f"a last trade at {x:.2f}")
    ok = np.isfinite(val)
    if not ok.any():
        return ""
    cand, v = rows[ok], val[ok]
    p = int(np.argmin(np.abs(v - target)))
    err = abs(float(v[p]) - target)
    near = err <= 0.10 if sm.method == "delta" else (target > 0 and err / target <= 0.25)
    above, below = v >= target, v <= target
    if near or (above.any() and below.any()):
        return ""  # inside what the band can show: the contract may be stored, and its prints are only too old
    outward = bool(above.all()) == is_call
    ks_c = ch.strike[cand]
    if (outward and float(ks_c.max()) >= k_hi - 1e-9) or (not outward and float(ks_c.min()) <= k_lo + 1e-9):
        return beyond(f"{label} (the outermost stored strike {float(ks_c.max()) if outward else float(ks_c.min()):g} has "
                      f"{fmt(float(v[np.argmax(ks_c)] if outward else v[np.argmin(ks_c)]))})")
    return ""


def _tol(offset: float) -> float:
    """Accept a strike within 10% of the requested offset (min $0.50): spreads keep their
    intended width instead of silently collapsing to a narrower one."""
    return max(0.5, 0.1 * abs(offset))


def _offset(base: float, value: float, unit: str, strikes: np.ndarray) -> float:
    if unit == "points":
        return base + value
    if unit == "pct":
        return base * (1 + value / 100.0)
    i = int(np.argmin(np.abs(strikes - base)))
    j = int(np.clip(i + int(round(value)), 0, len(strikes) - 1))
    return float(strikes[j])
