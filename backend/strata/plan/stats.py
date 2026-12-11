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
    z-test (the chance of a difference at least this large if both groups had one underlying rate), or of Fisher's exact test
    when any expected count is under 5. `method` says which."""
    if n1 <= 0 or n2 <= 0:
        return None
    p1, p2 = k1 / n1, k2 / n2
    pool = (k1 + k2) / (n1 + n2)
    se = math.sqrt(pool * (1 - pool) * (1 / n1 + 1 / n2))
    if se == 0:
        return {"difference_points": 100 * (p1 - p2), "z": None, "p_value": None, "method": None}
    z = (p1 - p2) / se
    # The normal approximation needs about 5 expected in every cell; with fewer (a handful of qualifying sessions, or a rare
    # outcome) it can be wrong by orders of magnitude (1 of 1 against 3% of 8,500: z gives 1e-08, the exact chance is 0.03).
    expected = [n * q for n in (n1, n2) for q in (pool, 1 - pool)]
    if min(expected) < 5:
        from scipy.stats import fisher_exact
        p = float(fisher_exact([[k1, n1 - k1], [k2, n2 - k2]], alternative="two-sided")[1])
        return {"difference_points": 100 * (p1 - p2), "z": z, "p_value": min(p, 1.0), "method": "fisher_exact"}
    return {"difference_points": 100 * (p1 - p2), "z": z, "p_value": 2 * (1 - _phi(abs(z))), "method": "z"}


def mean_interval(values: list[float]) -> dict | None:
    """The mean of a sample with its standard error, a 95% interval (Student's t) and the t statistic against zero."""
    xs = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    n = len(xs)
    if n < 2:
        return None
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / (n - 1)
    se = math.sqrt(var / n)
    if not _usable(se, m):  # every value the same (or equal up to rounding): there is no spread to test against
        se = 0.0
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


# Trades of a backtest are independent draws only when no two of them are exposed to the same market moves. A rule that enters
# several times in a session, or holds positions across later entries, makes trades that move together; a t-test over such
# trades states far more certainty than the data holds (a driftless market held 5 sessions with an entry every session: 38%
# of histories under p 0.05 instead of 5%). Those trades are tested on their sum per entry session instead, with a
# Hansen-Hodrick standard error over as many lags as positions overlap later entry sessions.
MIN_PERIODS = 12  # fewer non-overlapping stretches than this: no test is given


def _day(v) -> str | None:
    return str(v)[:10] if v else None


def overlap(trades: list[dict]) -> dict:
    """How the trades of a backtest depend on each other: `sessions` with an entry, `crowded` sessions holding more than one
    entry, `lag` the most later entry sessions any position was still open on (by date: a position closed on the date of a
    later entry counts as open at it), and `independent` when neither happens."""
    days = sorted({d for d in (_day(t.get("entry_date")) for t in trades) if d})
    count: dict[str, int] = {}
    for t in trades:
        d = _day(t.get("entry_date"))
        if d:
            count[d] = count.get(d, 0) + 1
    crowded = sum(1 for v in count.values() if v > 1)
    first: dict[str, float] = {}  # the earliest entry moment of each session, where the trades carry one
    for t in trades:
        d, ts = _day(t.get("entry_date")), t.get("entry_ts")
        if d and isinstance(ts, (int, float)):
            first[d] = min(first.get(d, ts), ts)
    lag = 0
    for t in trades:
        d0, d1 = _day(t.get("entry_date")), _day(t.get("exit_time")) or _day(t.get("exit_date"))
        if not d0 or not d1 or d1 <= d0:
            continue
        x = t.get("exit_ts")
        later = [d for d in days if d0 < d <= d1]
        if isinstance(x, (int, float)):  # closed before the later session's first entry: not open at it
            later = [d for d in later if d not in first or first[d] < x]
        lag = max(lag, len(later))
    return {"sessions": len(days), "crowded": crowded, "lag": lag, "independent": crowded == 0 and lag == 0}


def trade_mean_interval(trades: list[dict]) -> dict | None:
    """The average trade with a 95% interval and a p-value against zero, allowing for trades that move together.

    Independent trades: `mean_interval` over the trades (method "trades"). Otherwise the per-entry-session sums are tested
    with a Hansen-Hodrick standard error over `lag` lags (Newey-West weights if that variance comes out negative), degrees of
    freedom the number of non-overlapping stretches less one, and the interval of the session mean is scaled to an average
    trade (sessions / trades). With fewer than MIN_PERIODS stretches the interval and p-value are None and `withheld` says
    why. Every result carries `method` and the `overlap` it found."""
    pnl = [float(t["pnl"]) for t in trades if t.get("pnl") is not None and math.isfinite(float(t["pnl"]))]
    ov = overlap(trades)
    if ov["independent"]:
        mi = mean_interval(pnl)
        return None if mi is None else {**mi, "method": "trades", "overlap": ov}
    sums: dict[str, float] = {}
    for t in trades:
        if t.get("pnl") is None or not _day(t.get("entry_date")):
            continue
        sums[_day(t["entry_date"])] = sums.get(_day(t["entry_date"]), 0.0) + float(t["pnl"])
    xs = [sums[d] for d in sorted(sums)]
    n, L = len(xs), ov["lag"]
    periods = n // (L + 1)
    base = {"n": len(pnl), "mean": sum(pnl) / len(pnl) if pnl else None, "method": "sessions", "overlap": ov, "sessions": n, "periods": periods}
    if periods < MIN_PERIODS or n < 2:
        return {**base, "standard_error": None, "low": None, "high": None, "t": None, "p_value": None,
                "withheld": f"the trades overlap and give only {periods} non-overlapping stretch{'es' if periods != 1 else ''} "
                            f"(at least {MIN_PERIODS} are needed for a test)"}
    m = sum(xs) / n
    gamma = [sum((xs[i] - m) * (xs[i - j] - m) for i in range(j, n)) / n for j in range(L + 1)]
    var = gamma[0] + 2 * sum(gamma[1:])
    if var <= 0:
        var = gamma[0] + 2 * sum((1 - j / (L + 1)) * gamma[j] for j in range(1, L + 1))
    se = math.sqrt(max(var, 0.0) / (n - 1))  # n - 1: with no overlap this is the ordinary standard error of the session sums
    scale = n / len(pnl)
    df = max(periods - 1, 1)
    if not _usable(se, m):
        return {**base, "standard_error": None, "low": None, "high": None, "t": None, "p_value": None}
    from scipy import stats as _st
    t = m / se
    q = float(_st.t.ppf(0.975, df))
    return {**base, "standard_error": se * scale, "low": (m - q * se) * scale, "high": (m + q * se) * scale, "t": t,
            "p_value": float(2 * _st.t.sf(abs(t), df))}


def _usable(se: float, m: float) -> bool:
    """A standard error that is floating-point noise around an exactly constant sample (every value the same amount) is not a
    spread: dividing by it gives t of 1e15. Below a few units of the mean's rounding it counts as zero."""
    return se > 0 and se > 64 * 2.220446049250313e-16 * max(abs(m), 1.0)


# A study's sessions are independent draws only when each session's outcome is its own. An outcome measured over several
# sessions ("higher a week later") is shared in most of its window by neighbouring sessions: with a driftless walk, the pooled
# z-test called 29-56% of no-effect conditions unlikely to be chance at a nominal 5%, and the Wilson range missed the true
# rate as often. For such a measure the range is taken from whole calendar blocks at least as long as the outcome's window,
# resampled (the same idea as research.robust's week resampling), and the z-test against the other sessions, which needs
# those sessions' dates that the stored baseline does not keep, is not given.
OVERLAP_SPAN = 2  # an outcome that spans this many sessions or more overlaps its neighbours'
BLOCK_REPS = 2000


def horizon(node) -> int:
    """How many sessions the day offsets of a plan node span: max(day) - min(min(day), 0). 0 for nothing."""
    if node is None:
        return 0
    d = node.model_dump(mode="json", by_alias=True) if hasattr(node, "model_dump") else node
    offs: list[int] = []

    def walk(x) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("day", "ending_day") and isinstance(v, int) and not isinstance(v, bool):
                    offs.append(v)
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(d)
    return (max(offs) - min(min(offs), 0)) if offs else 0


def block_weeks(span: int) -> int:
    return max(1, -(-span // 5))


def block_mean_interval(values: list[float], dates: list[str], span: int, reps: int = BLOCK_REPS, seed: int = 7) -> dict:
    """A 95% percentile interval for the mean of `values`, resampling whole calendar blocks of `block_weeks(span)` weeks
    (seeded). `low`/`high` are None, with `withheld` saying why, when fewer than MIN_PERIODS blocks hold an observation."""
    from datetime import date as _date

    import numpy as np
    w = block_weeks(span)
    ref = _date(2000, 1, 3).toordinal()  # a Monday: blocks start on Mondays
    keys = [(_date.fromisoformat(str(d)[:10]).toordinal() - ref) // (7 * w) for d in dates]
    groups: dict[int, list[float]] = {}
    for k, v in zip(keys, values):
        groups.setdefault(k, []).append(float(v))
    out = {"blocks": len(groups), "block_weeks": w, "low": None, "high": None, "withheld": None}
    if len(groups) < MIN_PERIODS:
        out["withheld"] = (f"the outcome spans {span} sessions, so neighbouring sessions share it, and the sessions fall in only "
                           f"{len(groups)} separate {w}-week block{'s' if len(groups) != 1 else ''} (at least {MIN_PERIODS} are needed)")
        return out
    sums = np.array([sum(g) for g in groups.values()])
    cnts = np.array([len(g) for g in groups.values()], float)
    rng = np.random.default_rng(seed)
    pick = rng.integers(0, len(sums), (reps, len(sums)))
    means = sums[pick].sum(axis=1) / cnts[pick].sum(axis=1)
    out["low"], out["high"] = float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))
    return out


def allow_for_overlap(out: dict, m: dict, span: int) -> dict:
    """Correct the figures of one study measure (`out`, from plan.result.figures) whose outcome spans `span` sessions:
    nothing changes below OVERLAP_SPAN. Above it the 95% range comes from `block_mean_interval` (`interval_method` says so,
    `interval_withheld` says why when there is none), and the z- or t-test that takes sessions as independent is replaced by
    None with `p_value_withheld` saying why."""
    if span < OVERLAP_SPAN or not isinstance(out, dict):
        return out
    why = (f"the outcome spans {span} sessions, so neighbouring sessions share most of it and are not independent draws; "
           "a test that takes them as independent would overstate the certainty several times over")
    t = out.get("type")
    if t == "frequency":
        dates = list(m.get("hits") or []) + list(m.get("misses") or [])
        vals = [1.0] * len(m.get("hits") or []) + [0.0] * len(m.get("misses") or [])
        r = block_mean_interval(vals, dates, span)
        key, scale = "interval_95", 100.0
    elif t == "statistics":
        pairs = [(d, v) for d, v in (m.get("values") or []) if v is not None]
        r = block_mean_interval([v for _, v in pairs], [d for d, _ in pairs], span)
        key, scale = "mean_interval_95", 1.0
        if "t_against_zero" in out:
            out["t_against_zero"] = None
    else:
        return out
    out.pop(key, None)
    if r["low"] is not None:
        out[key] = [round(scale * r["low"], 4), round(scale * r["high"], 4)]
        out["interval_method"] = f"whole {r['block_weeks']}-week blocks resampled ({r['blocks']} blocks), because {why}"
    else:
        out["interval_withheld"] = r["withheld"]
    other = out.get("against_other_sessions")
    if isinstance(other, dict):
        other["p_value"] = None
        other["p_value_withheld"] = why
    return out


def withhold_difference(diff: dict | None, span: int) -> dict | None:
    """The test between two groups of a study whose outcome spans `span` sessions: no p-value, and why."""
    if isinstance(diff, dict) and span >= OVERLAP_SPAN:
        diff["p_value"] = None
        diff["p_value_withheld"] = (f"the outcome spans {span} sessions, so neighbouring sessions share most of it and are not "
                                    "independent draws")
    return diff
