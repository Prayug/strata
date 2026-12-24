"""Buying-power / margin requirements.

Requirement R is the cash that must be held against a position *in addition to* the
premium already reflected in cash. Buying-power reduction (BPR) = R - entry cash flow.

  * Defined-risk structures (every short option covered by a long option of the same
    type, or calls by long stock): R = worst expiration value of the legs, with every
    leg valued at intrinsic (conservative for longer-dated long legs, which are worth at
    least intrinsic). This covers verticals, condors, butterflies, calendars, diagonals,
    ratio spreads with covered wings and covered calls.
  * Uncovered short options under "regt": CBOE/Reg-T naked formula
      call: max(20% S - OTM, 10% S) + premium ; put: max(20% S - OTM, 10% K) + premium
    per share; when both calls and puts are uncovered (strangle/straddle) the larger
    side plus the premium of the other side.
  * Under "cash": uncovered puts are cash-secured (strike x multiplier), uncovered calls
    are not permitted (infinite requirement).
  * Short shares (a delta hedge of long calls or short puts, or stock delivered by an
    assignment) that are not covered by long calls are a short sale. Under "regt" they
    need 150% of their market value: the sale proceeds, which are already in cash, plus
    Reg-T's 50%. A cash account cannot sell short (infinite requirement). The options
    are then margined as if those shares were not there, which is conservative: a short
    put is not given credit for the short shares that would offset it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date


@dataclass
class MLeg:
    is_call: bool
    strike: float
    qty: int  # signed contracts
    multiplier: float
    mid: float  # current premium per share


def _value_at(legs: list[MLeg], shares: float, S: float) -> float:
    v = shares * S
    for l in legs:
        intr = max(S - l.strike, 0.0) if l.is_call else max(l.strike - S, 0.0)
        v += l.qty * l.multiplier * intr
    return v


def defined_risk_requirement(legs: list[MLeg], shares: float) -> float:
    if not legs and shares >= 0:
        return 0.0
    strikes = sorted({l.strike for l in legs})
    pts = [0.0] + strikes + [(strikes[-1] if strikes else 1.0) * 4 + 1.0]
    worst = min(_value_at(legs, shares, S) for S in pts)
    slope = shares + sum(l.qty * l.multiplier for l in legs if l.is_call)
    if slope < -1e-9:
        return math.inf
    return max(0.0, -worst)


def naked_req(l: MLeg, spot: float) -> float:
    if l.is_call:
        otm = max(l.strike - spot, 0.0)
        per = max(0.20 * spot - otm, 0.10 * spot) + l.mid
    else:
        otm = max(spot - l.strike, 0.0)
        per = max(0.20 * spot - otm, 0.10 * l.strike) + l.mid
    return per * l.multiplier


SHORT_STOCK_RATE = 1.5  # Reg-T initial requirement for a short sale, as a multiple of market value (the proceeds plus 50%)


def requirement(legs: list[MLeg], shares: float, spot: float, model: str = "regt") -> float:
    legs = [l for l in legs if l.qty != 0]
    mult = legs[0].multiplier if legs else 100.0
    short_calls = sum(-l.qty for l in legs if l.is_call and l.qty < 0)
    long_calls = sum(l.qty for l in legs if l.is_call and l.qty > 0)
    if shares < -1e-9:
        # short shares beyond what long calls cover have no bounded loss: margin them as a short sale, then margin the rest without them
        uncovered = -shares - min(-shares, max(long_calls - short_calls, 0.0) * mult)
        if uncovered > 1e-9:
            if model == "cash" or not math.isfinite(spot):
                return math.inf
            return SHORT_STOCK_RATE * uncovered * spot + requirement(legs, shares + uncovered, spot, model)
    short_puts = sum(-l.qty for l in legs if not l.is_call and l.qty < 0)
    long_puts = sum(l.qty for l in legs if not l.is_call and l.qty > 0)
    unc_calls = max(0.0, short_calls - long_calls - max(shares, 0.0) / mult)
    unc_puts = max(0.0, short_puts - long_puts)
    if unc_calls <= 1e-9 and unc_puts <= 1e-9:
        return defined_risk_requirement(legs, shares)
    if model == "cash":
        if unc_calls > 1e-9:
            return math.inf
        return defined_risk_requirement(legs, shares)
    # Reg-T: strip the uncovered contracts (riskiest first) and margin them as naked
    rest = [MLeg(l.is_call, l.strike, l.qty, l.multiplier, l.mid) for l in legs]
    naked_c, naked_p = [], []

    def strip(is_call: bool, n: float, out: list):
        shorts = sorted([l for l in rest if l.is_call == is_call and l.qty < 0], key=lambda x: x.strike, reverse=not is_call)
        for l in shorts:
            if n <= 1e-9:
                break
            take = min(-l.qty, n)
            out.append(MLeg(l.is_call, l.strike, -int(take), l.multiplier, l.mid))
            l.qty += int(take)
            n -= take

    strip(True, unc_calls, naked_c)
    strip(False, unc_puts, naked_p)
    r_rest = defined_risk_requirement(rest, shares)
    rc = sum(naked_req(l, spot) * -l.qty for l in naked_c)
    rp = sum(naked_req(l, spot) * -l.qty for l in naked_p)
    if naked_c and naked_p:
        prem_c = sum(l.mid * l.multiplier * -l.qty for l in naked_c)
        prem_p = sum(l.mid * l.multiplier * -l.qty for l in naked_p)
        r_naked = max(rc + prem_p, rp + prem_c)
    else:
        r_naked = rc + rp
    return r_rest + r_naked


def spot_independent(legs: list[MLeg], shares: float, model: str = "regt") -> bool:
    """Whether `requirement(legs, shares, spot, model)` takes the branch that reads neither the spot nor the options' premiums
    (a covered structure, its worst value at expiration; or a cash account's refusal of an uncovered call). The engine keeps that
    value while the contracts and quantities stay the same. The tests below are `requirement`'s own, in its order."""
    legs = [l for l in legs if l.qty != 0]
    mult = legs[0].multiplier if legs else 100.0
    short_calls = sum(-l.qty for l in legs if l.is_call and l.qty < 0)
    long_calls = sum(l.qty for l in legs if l.is_call and l.qty > 0)
    if shares < -1e-9:
        uncovered = -shares - min(-shares, max(long_calls - short_calls, 0.0) * mult)
        if uncovered > 1e-9:
            return False  # a short sale: margined on the spot
    short_puts = sum(-l.qty for l in legs if not l.is_call and l.qty < 0)
    long_puts = sum(l.qty for l in legs if not l.is_call and l.qty > 0)
    unc_calls = max(0.0, short_calls - long_calls - max(shares, 0.0) / mult)
    unc_puts = max(0.0, short_puts - long_puts)
    if unc_calls <= 1e-9 and unc_puts <= 1e-9:
        return True
    return model == "cash"  # inf for an uncovered call, else the covered value; Reg-T's naked formula reads the spot


def max_profit_loss(legs: list[MLeg], shares: float, entry_cash: float) -> tuple[float, float]:
    """Expiration max profit / max loss (both in $, loss positive) for single-expiration
    structures; inf when unbounded."""
    strikes = sorted({l.strike for l in legs})
    pts = [0.0] + strikes + [(strikes[-1] if strikes else 1.0) * 4 + 1.0]
    vals = [_value_at(legs, shares, S) + entry_cash for S in pts]
    slope = shares + sum(l.qty * l.multiplier for l in legs if l.is_call)
    mp = math.inf if slope > 1e-9 else max(vals)
    ml = math.inf if slope < -1e-9 else -min(vals)
    return mp, max(ml, 0.0)


MOST_INTEREST = 0.08  # a year: more than any short-term rate of the years for which option prices are stored
ONE_SESSION = 8 * 3600  # seconds: what settles later than this settles on a later day


def least_and_most(legs: list[MLeg], shares: float) -> tuple[float, float]:
    """The least and the most (dollars) that options which expire at one moment, and shares held with them, can be worth together then, wherever the
    underlying ends; -inf or inf where nothing bounds them."""
    ends = [_value_at(legs, shares, S) for S in [0.0, *sorted({l.strike for l in legs})]]
    slope = shares + sum(l.qty * l.multiplier for l in legs if l.is_call)   # past the highest strike
    return -math.inf if slope < -1e-9 else min(ends), math.inf if slope > 1e-9 else max(ends)


def worth_now(least: float, most: float, seconds: float, dividends: bool) -> tuple[float, float]:
    """`least_and_most` some time before that moment: what is certain to be received (or owed) later is worth a little less now, by interest. Shares
    held past the day bring dividends nobody here knows (`dividends`: shares with a put, whose price carries them), so then nothing is too much."""
    kept = 1 - MOST_INTEREST * max(seconds, 0) / (365 * 86400)
    return least * kept if least > 0 else least, math.inf if dividends and seconds > ONE_SESSION else most * kept if most < 0 else most


def stood_between(trade: dict, per_contract: float = 0.0) -> tuple[float, float] | None:
    """The least and the most (dollars) a STORED trade can have stood at while it was open, `per_contract` of commission paid to enter it: what its entry
    brought or paid, and its legs at what those that expire together can be worth together, or at what they were closed at. None where nothing bounds it.
    Records made before the marks were held to it (V14, round 3) can lie outside."""
    legs = [l for l in trade.get("legs") or [] if isinstance(l, dict)]
    signed = lambda l: (1 if l.get("side") == "buy" else -1) * float(l.get("contracts") or 0)  # noqa: E731
    options, shares = [l for l in legs if (l.get("kind") or "option") == "option"], sum(signed(l) for l in legs if l.get("kind") == "stock")
    if len(legs) < 2 or not options or trade.get("hedge") or trade.get("stage_exits") or not isinstance(trade.get("entry_cash"), (int, float)):
        return None
    first, at = str(trade.get("entry_date"))[:10], {}
    for l in options:
        at.setdefault(str(l.get("expiration"))[:10], []).append(MLeg(str(l.get("right"))[:1].upper() == "C", float(l["strike"]), signed(l), float(l.get("multiplier") or 100), 0.0))
    if shares and len(at) > 1:
        return None
    paid = float(trade["entry_cash"]) - per_contract * sum(abs(signed(l)) for l in options)
    least = most = paid
    for day, group in at.items():
        seconds = max((date.fromisoformat(day) - date.fromisoformat(first)).days * 86400, ONE_SESSION)
        lo, hi = worth_now(*least_and_most(group, shares), seconds, bool(shares) and any(not l.is_call for l in group))
        least, most = least + lo, most + hi
    if not (math.isfinite(least) or math.isfinite(most)):
        return None
    out = [signed(l) * float(l.get("multiplier") or 1) * l["exit_mid"] for l in legs if isinstance(l.get("exit_mid"), (int, float))]
    closed = paid + sum(out) if len(out) == len(legs) else least if math.isfinite(least) else most
    return min(least, closed), max(most, closed)


def outside_its_value(legs: list[MLeg], shares: float, entry_cash: float, years: float = 0.0, tol: float = 1e-6) -> str:
    """What a single-expiration position opened for `entry_cash` (+ received, - paid) cannot do, wherever the underlying ends: "lose"
    or "gain"; "" when it can do both. Exactly nothing to gain is a poor price but one that can be had (a spread bought for its whole
    width can earn it back); exactly nothing to lose is not (a spread sold for its whole width).

    `years` until the options expire. Money earns interest until then, so what is paid can be a little less than the least the position
    pays, and what is taken in a little less than the least it owes: an ordinary collar held for weeks costs less than its floor (V14,
    round 2: those were refused). The dividends that shares pay until then are not known here, and they are in the price too: with
    shares held overnight no price is called too high."""
    strikes = sorted({l.strike for l in legs})
    ends = [_value_at(legs, shares, S) for S in [0.0] + strikes + [strikes[-1] * 4 + 1.0]]
    slope = shares + sum(l.qty * l.multiplier for l in legs if l.is_call)
    then = entry_cash * (1 + MOST_INTEREST * years)
    if slope >= -1e-9 and min(ends) + min(entry_cash, then) >= -tol:
        return "lose"
    return "gain" if slope <= 1e-9 and max(ends) + max(entry_cash, then) < -tol and not (shares and years > 0) else ""
