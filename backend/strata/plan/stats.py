"""How much a figure could move by chance. Plain, named formulas; nothing here decides what an answer says.

Every interval treats the sessions as independent draws. They are not exactly (volatile days cluster, and outcomes measured
over several sessions overlap), so an interval is a floor on the uncertainty, and the notes of a result say so.
"""
from __future__ import annotations

import math

Z95 = 1.959963984540054


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float] | None:
    """The Wilson score interval for a proportion, in percent."""
    if n <= 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, 100 * (c - h)), min(100.0, 100 * (c + h))


def _phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def two_proportions(k1: int, n1: int, k2: int, n2: int) -> dict | None:
    """Two groups' rates set against each other: the difference in percentage points and the two-sided p-value of a pooled
    z-test (the chance of a difference at least this large if both groups had one underlying rate)."""
    if n1 <= 0 or n2 <= 0:
        return None
    p1, p2 = k1 / n1, k2 / n2
    pool = (k1 + k2) / (n1 + n2)
    se = math.sqrt(pool * (1 - pool) * (1 / n1 + 1 / n2))
    if se == 0:
        return {"difference_points": 100 * (p1 - p2), "z": None, "p_value": None}
    z = (p1 - p2) / se
    return {"difference_points": 100 * (p1 - p2), "z": z, "p_value": 2 * (1 - _phi(abs(z)))}


def mean_interval(values: list[float]) -> dict | None:
    """The mean of a sample with its standard error, a 95% interval (Student's t) and the t statistic against zero."""
    xs = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    n = len(xs)
    if n < 2:
        return None
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / (n - 1)
    se = math.sqrt(var / n)
    try:
        from scipy import stats as _st
        t = float(_st.t.ppf(0.975, n - 1))
        p = float(2 * _st.t.sf(abs(m / se), n - 1)) if se > 0 else None
    except Exception:  # noqa: BLE001  (scipy is a declared dependency; the normal value is the fallback of last resort)
        t, p = Z95, (2 * (1 - _phi(abs(m / se))) if se > 0 else None)
    return {"n": n, "mean": m, "standard_error": se, "low": m - t * se, "high": m + t * se, "t": (m / se if se > 0 else None), "p_value": p}


def two_means(a: list[float], b: list[float]) -> dict | None:
    """Welch's test for the difference between two groups' means."""
    xa = [float(v) for v in a if v is not None and math.isfinite(float(v))]
    xb = [float(v) for v in b if v is not None and math.isfinite(float(v))]
    if len(xa) < 2 or len(xb) < 2:
        return None
    ma, mb = sum(xa) / len(xa), sum(xb) / len(xb)
    va = sum((x - ma) ** 2 for x in xa) / (len(xa) - 1)
    vb = sum((x - mb) ** 2 for x in xb) / (len(xb) - 1)
    se = math.sqrt(va / len(xa) + vb / len(xb))
    if se == 0:
        return {"difference": ma - mb, "t": None, "p_value": None}
    t = (ma - mb) / se
    df = (va / len(xa) + vb / len(xb)) ** 2 / ((va / len(xa)) ** 2 / (len(xa) - 1) + (vb / len(xb)) ** 2 / (len(xb) - 1))
    try:
        from scipy import stats as _st
        p = float(2 * _st.t.sf(abs(t), df))
    except Exception:  # noqa: BLE001
        p = 2 * (1 - _phi(abs(t)))
    return {"difference": ma - mb, "t": t, "p_value": p}
