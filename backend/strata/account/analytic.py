"""Closed forms the simulations are checked against: a walk of independent trades that each win `win` with probability `p`
or lose `loss`, followed until it is up `target` or down `drawdown` (a fixed threshold). Nothing here knows the simulator."""
from __future__ import annotations

import math
from fractions import Fraction

import numpy as np

MAX_STATES = 4000


def unit_walk(p: float, a: int, b: int) -> dict:
    """Steps of +1 (probability p) and -1: the probability of reaching +a before -b, and the expected number of steps.
    The textbook gambler's ruin formulas."""
    q = 1.0 - p
    if abs(p - 0.5) < 1e-12:
        return {"reach_target": b / (a + b), "expected_steps": float(a * b)}
    r = q / p
    reach = (1 - r ** b) / (1 - r ** (a + b))
    return {"reach_target": reach, "expected_steps": b / (q - p) - (a + b) / (q - p) * reach}


def _lattice(values: list[float]) -> tuple[list[int], Fraction] | None:
    """The values as whole multiples of one unit, or None when they have no common unit worth solving on."""
    fr = [Fraction(v).limit_denominator(1000) for v in values]
    if any(abs(float(f) - v) > 1e-9 * max(1.0, abs(v)) for f, v in zip(fr, values)):
        return None
    den = math.lcm(*(f.denominator for f in fr))
    ints = [int(f * den) for f in fr]
    g = math.gcd(*ints[:2])  # the walk only ever stands on multiples of gcd(win, loss)
    return ints, Fraction(g, den)


def fixed_payoff_walk(p: float, win: float, loss: float, target: float, drawdown: float) -> dict | None:
    """Each trade wins `win` with probability p or loses `loss`. The probability of being up `target` or more before being
    down `drawdown` or more, and the expected number of trades until either, from the linear recurrence
    h(x) = p h(x + win) + (1 - p) h(x - loss) solved exactly on the lattice the walk stands on. None when `win` and `loss`
    have no common unit, or the lattice is too large to solve."""
    if not (0 < p < 1 and win > 0 and loss > 0 and target > 0 and drawdown > 0):
        return None
    lat = _lattice([win, loss])
    if lat is None:
        return None
    (w, l), unit = lat
    g = math.gcd(w, l)
    w, l = w // g, l // g
    a = math.ceil(Fraction(target).limit_denominator(10**6) / unit)     # the first lattice point at or above the target
    b = math.ceil(Fraction(drawdown).limit_denominator(10**6) / unit)   # the first at or below the threshold
    n = a + b - 1
    if n > MAX_STATES:
        return None
    A = np.eye(n)
    reach, steps = np.zeros(n), np.ones(n)
    for i in range(n):  # state x = i - (b - 1), from -(b - 1) to a - 1
        x = i - (b - 1)
        up, down = x + w, x - l
        if up >= a:
            reach[i] += p
        else:
            A[i, up + b - 1] -= p
        if down > -b:
            A[i, down + b - 1] -= 1 - p
    h = np.linalg.solve(A, reach)
    d = np.linalg.solve(A, steps)
    return {"reach_target": float(h[b - 1]), "expected_trades": float(d[b - 1]), "method": "linear recurrence solved exactly on the lattice of win and loss sizes"}
