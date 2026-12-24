"""How much a figure could move by chance. Plain, named formulas; nothing here decides what an answer says.

Every interval treats the sessions as independent draws. They are not exactly (volatile days cluster, and outcomes measured
over several sessions overlap), so an interval is a floor on the uncertainty, and the notes of a result say so.
"""
from __future__ import annotations

import math

Z95 = 1.959963984540054
EXACT_BELOW = 10  # two_proportions uses Fisher's exact test when any expected count is under this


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
    when any expected count is under EXACT_BELOW. `method` says which."""
    if n1 <= 0 or n2 <= 0:
        return None
    p1, p2 = k1 / n1, k2 / n2
    pool = (k1 + k2) / (n1 + n2)
    se = math.sqrt(pool * (1 - pool) * (1 / n1 + 1 / n2))
    if se == 0:
        return {"difference_points": 100 * (p1 - p2), "z": None, "p_value": None, "method": None}
    z = (p1 - p2) / se
    # The normal approximation needs enough expected in every cell; with a handful (a few qualifying sessions, or a rare
    # outcome) it can be wrong by orders of magnitude (1 of 1 against 3% of 8,500: z gives 1e-08, the exact chance is 0.03),
    # and at exactly 5 expected it is still about 3 times too small (9 of 10 against 1 of 10: z 0.00035, exact 0.0011).
    expected = [n * q for n in (n1, n2) for q in (pool, 1 - pool)]
    if min(expected) < EXACT_BELOW:
        from scipy.stats import fisher_exact
        p = float(fisher_exact([[k1, n1 - k1], [k2, n2 - k2]], alternative="two-sided")[1])
        return {"difference_points": 100 * (p1 - p2), "z": z, "p_value": min(p, 1.0), "method": "fisher_exact"}
    return {"difference_points": 100 * (p1 - p2), "z": z, "p_value": 2 * (1 - _phi(abs(z))), "method": "z"}


def k_proportions(ks: list[int], ns: list[int]) -> dict | None:
    """Three or more groups' rates set against each other at once: Pearson's chi-square test of homogeneity on the groups x
    (happened, did not) table, {"chi2", "df", "p_value", "groups", "method"}: the chance of a spread at least this wide among
    the groups' rates if every group had one underlying rate. One figure for the whole table, so it is not the chance of the
    gap between the highest and the lowest group, which picking the extreme pair after the fact would make look rarer.
    It takes each session as an independent draw in exactly one group. None when the approximation cannot be trusted (any
    expected count under 5), when fewer than two groups have sessions, or when every session or none had the outcome."""
    if len(ks) != len(ns) or len(ks) < 2 or any(n <= 0 or k < 0 or k > n for k, n in zip(ks, ns)):
        return None
    table = [[k, n - k] for k, n in zip(ks, ns)]
    total, hits = sum(ns), sum(ks)
    if hits == 0 or hits == total:
        return None
    if min(n * q for n in ns for q in (hits / total, 1 - hits / total)) < 5:
        return None
    from scipy.stats import chi2_contingency
    r = chi2_contingency(table, correction=False)
    return {"chi2": float(r[0]), "df": int(r[2]), "p_value": min(float(r[1]), 1.0), "groups": len(ks), "method": "chi_square"}


def _t_quantile(q: float, df: float) -> float:
    """scipy.stats.t.ppf(q, df), which is this function of scipy.special: loading scipy.stats alone took half a second of the first backtest."""
    from scipy.special import stdtrit
    return float(stdtrit(df, q))


def _t_tail(t: float, df: float) -> float:
    """scipy.stats.t.sf(t, df)."""
    from scipy.special import stdtr
    return float(stdtr(df, -t))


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
        t = _t_quantile(0.975, n - 1)
        p = 2 * _t_tail(abs(m / se), n - 1) if se > 0 else None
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
        p = 2 * _t_tail(abs(t), df)
    except Exception:  # noqa: BLE001
        p = 2 * (1 - _phi(abs(t)))
    return {"difference": ma - mb, "t": t, "p_value": p}


def two_groups(a: dict, b: dict, shares: bool) -> dict | None:
    """Two groups of days set against each other, each {day: outcome} (1 or 0 where `shares`, else a value): {"difference" (percentage points, or of the averages),
    "p_value", "method"}. A day in both groups is one draw, not two; tested as if the groups had no day in common, a true gap between some days and all days was
    called chance. A group inside the other is therefore tested against the days outside it, two rules on the same days by the days they part on, and anything
    between by what each day adds to the difference."""
    if not a or not b:
        return None
    ma, mb, both = sum(a.values()) / len(a), sum(b.values()) / len(b), a.keys() & b.keys()
    out = {"difference": (100 if shares else 1) * (ma - mb), "p_value": None, "method": None}
    if not both:
        test = _two(a, b, shares)
    elif len(both) == min(len(a), len(b)) and all(a[d] == b[d] for d in both):
        inner, outer = (a, b) if len(a) <= len(b) else (b, a)
        test = _two(inner, {d: v for d, v in outer.items() if d not in inner}, shares)
        test = test and {**test, "method": f"{test['method']}_outside"}
    elif shares and len(both) == len(a) == len(b):
        first, second = sum(a[d] > b[d] for d in both), sum(a[d] < b[d] for d in both)
        test = {"p_value": min(1.0, 2 * sum(math.comb(first + second, i) for i in range(min(first, second) + 1)) / 2 ** (first + second)), "method": "sign_test"}
    else:
        pool, smaller = (sum(a.values()) + sum(b.values())) / (len(a) + len(b)), min(len(a), len(b))
        if smaller < 2 or shares and smaller * min(pool, 1 - pool) < EXACT_BELOW:
            return out
        adds = [((a[d] - ma) / len(a) if d in a else 0.0) - ((b[d] - mb) / len(b) if d in b else 0.0) for d in a.keys() | b.keys()]
        se = math.sqrt(len(adds) / (len(adds) - 1) * sum(x * x for x in adds))
        test = {"p_value": 2 * _t_tail(abs(ma - mb) / se, smaller - 1), "method": "shared_days"} if se else None
    return {**out, **({k: test[k] for k in ("p_value", "method")} if test and test["p_value"] is not None else {})}


def _two(a: dict, b: dict, shares: bool) -> dict | None:
    """The test between two groups without a day in common."""
    if shares:
        return two_proportions(int(sum(a.values())), len(a), int(sum(b.values())), len(b))
    t = two_means(list(a.values()), list(b.values()))
    return t and {**t, "method": "welch"}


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
    n = len(xs)
    s = session_mean_interval(xs, ov["lag"], "the trades overlap")
    base = {"n": len(pnl), "mean": sum(pnl) / len(pnl) if pnl else None, "method": "sessions", "overlap": ov, "sessions": n, "periods": s["periods"]}
    if s.get("withheld"):
        return {**base, "standard_error": None, "low": None, "high": None, "t": None, "p_value": None, "withheld": s["withheld"]}
    if s["standard_error"] is None:
        return {**base, "standard_error": None, "low": None, "high": None, "t": None, "p_value": None}
    scale = n / len(pnl)  # the interval of the session mean, as an average trade
    return {**base, "standard_error": s["standard_error"] * scale, "low": s["low"] * scale, "high": s["high"] * scale, "t": s["t"],
            "p_value": s["p_value"]}


def session_mean_interval(xs: list[float], lag: int, what: str = "the sessions overlap") -> dict:
    """The mean of one value a session (in date order) whose neighbours share market moves for up to `lag` later sessions,
    with a Hansen-Hodrick standard error over `lag` lags (Newey-West weights if that variance comes out negative), a 95%
    interval and a two-sided p-value against zero on t with (non-overlapping stretches - 1) degrees of freedom. With `lag` 0
    it is the ordinary t-test of the mean. With fewer than MIN_PERIODS stretches `standard_error`, the interval and the
    p-value are None and `withheld` says why (beginning with `what`)."""
    n, L = len(xs), max(int(lag), 0)
    periods = n // (L + 1)
    out = {"n": n, "mean": (sum(xs) / n) if n else None, "lag": L, "periods": periods, "standard_error": None, "low": None,
           "high": None, "t": None, "p_value": None, "withheld": None}
    if periods < MIN_PERIODS or n < 2:
        out["withheld"] = (f"{what} and give only {periods} non-overlapping stretch{'es' if periods != 1 else ''} "
                           f"(at least {MIN_PERIODS} are needed for a test)")
        return out
    m = out["mean"]
    gamma = [sum((xs[i] - m) * (xs[i - j] - m) for i in range(j, n)) / n for j in range(L + 1)]
    var = gamma[0] + 2 * sum(gamma[1:])
    if var <= 0:
        var = gamma[0] + 2 * sum((1 - j / (L + 1)) * gamma[j] for j in range(1, L + 1))
    se = math.sqrt(max(var, 0.0) / (n - 1))  # n - 1: with no overlap this is the ordinary standard error of the mean
    if not _usable(se, m):
        return out
    df = max(periods - 1, 1)
    q = _t_quantile(0.975, df)
    out.update(standard_error=se, low=m - q * se, high=m + q * se, t=m / se, p_value=2 * _t_tail(abs(m / se), df))
    return out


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
# A streak counts back for as long as its condition held, with no limit set by the plan, so the stretch of neighbouring
# sessions that share it cannot be bounded in advance. horizon() returns this for such an outcome and no range or test is given.
UNBOUNDED_SPAN = 10_000
# The most sessions a calendar period holds (a week 5, a month 23, a quarter 66, a year 253): how far a period's final close
# can lie from a session of it.
PERIOD_SESSIONS = {"week": 5, "month": 23, "quarter": 66, "year": 253}
# Values read inside a session (its open, a price at a clock time, its high or low, a window of minutes, its volume): an
# outcome that starts from one of them on an earlier session also depends on the rest of that session.
_INTRADAY = {"open", "high", "low", "volume", "highest", "lowest", "vwap", "volume_between", "time_of", "first_time", "touches", "before"}
_NOT_VALUES = ("type", "day")
_WORDS = {"anchor", "zone", "clock", "op", "stat", "unit", "side", "what", "field", "label", "order", "kind", "symbol"}  # words, not values


def _reach(x) -> tuple[int, bool, int] | None:
    """The sessions a plan node (as a dumped dict) reads, relative to the session being looked at: (earliest, whether a value
    read inside a session sits at the earliest, latest). None when it reads no session (a number, a clock time, a calendar fact)."""
    from strata.plan.schema import NAMED
    if isinstance(x, str):
        named = NAMED.get(x.strip().lower())
        return _reach(named) if named else None
    if isinstance(x, list):
        parts = [r for r in (_reach(v) for v in x) if r is not None]
        if not parts:
            return None
        lo = min(p[0] for p in parts)
        return lo, any(p[1] for p in parts if p[0] == lo), max(p[2] for p in parts)
    if not isinstance(x, dict):
        return None
    t = x.get("type")
    if t == "calendar":
        return None  # a fact of the calendar, the same in every history: shares no market move
    if t == "streak":
        return -UNBOUNDED_SPAN, True, max(0, int(x.get("ending_day", -1)))
    if t == "period_close":
        k, size = int(x.get("offset", -1)), PERIOD_SESSIONS.get(str(x.get("unit")), 253)
        return (size * k, False, 0) if k < 0 else (0, False, size * (k + 1))
    if t == "rolling":  # the value read on each of `sessions` sessions ending at `ending_day`
        e, n = int(x.get("ending_day", -1)), int(x.get("sessions") or 1)
        inner = _reach(x.get("value")) or (0, False, 0)
        return inner[0] + e - (n - 1), inner[1], inner[2] + e
    # every other node: its own session (`day`, default 0 when it reads a session), and its parts read relative to that session
    # (the study engine works a node out on day 0 and shifts the whole of it, parts included, by `day`)
    d = x.get("day")
    d = d if isinstance(d, int) and not isinstance(d, bool) else 0
    parts = [r for k, v in x.items() if k not in _NOT_VALUES and not (isinstance(v, str) and k in _WORDS) for r in [_reach(v)] if r is not None]
    if "day" in x or t in ("open", "high", "low", "close", "volume", "price", "vix"):
        at = x.get("at")
        at_close = (at.get("anchor") if isinstance(at, dict) else at) == "close"
        intraday = t in _INTRADAY or (t == "price" and not at_close) or (t == "vix" and x.get("field", "close") != "close")
        parts.append((0, intraday, 0))
    if not parts:
        return None
    lo = min(p[0] for p in parts)
    return lo + d, any(p[1] for p in parts if p[0] == lo), max(p[2] for p in parts) + d


def horizon(node) -> int:
    """How many sessions an outcome spans, so how many neighbouring sessions can share part of it: the latest session it reads
    less the earliest (the session itself counted as read), plus one when the earliest value is read inside its session (from
    today's open to tomorrow's close spans two sessions' moves). A rolling window adds its length, a calendar period's final
    close the most sessions the period can hold, and a streak has no bound (UNBOUNDED_SPAN). 0 for nothing."""
    if node is None:
        return 0
    d = node.model_dump(mode="json", by_alias=True) if hasattr(node, "model_dump") else node
    r = _reach(d)
    if r is None:
        return 0
    lo, intraday, hi = r
    if lo <= -UNBOUNDED_SPAN:
        return UNBOUNDED_SPAN
    span = hi - min(lo, 0) + (1 if intraday and lo <= 0 and hi > lo else 0)
    return min(max(span, 0), UNBOUNDED_SPAN)


def looks_ahead(node) -> int:
    """How many sessions after its own day an outcome reads: on the last that many days of the history it is not known yet."""
    r = _reach(node.model_dump(mode="json", by_alias=True) if hasattr(node, "model_dump") else node) if node is not None else None
    return max(0, r[2]) if r else 0


def span_words(span: int) -> str:
    """The outcome's span in words, for the reasons a figure is withheld."""
    if span >= UNBOUNDED_SPAN:
        return "the outcome counts a streak of sessions with no fixed length, so neighbouring sessions share it over a stretch that cannot be bounded"
    return f"the outcome spans {span} sessions, so neighbouring sessions share most of it"


def block_weeks(span: int) -> int:
    """Weeks in a block for an outcome spanning `span` sessions: three times the outcome's window, so that the sessions of one
    block share little with the next (blocks only as long as the window missed the true rate 8-10% of the time instead of 5%)."""
    return max(1, -(-3 * span // 5))


def block_mean_interval(values: list[float], dates: list[str], span: int, reps: int = BLOCK_REPS, seed: int = 7) -> dict:
    """A 95% interval for the mean of `values` that takes whole calendar blocks of `block_weeks(span)` weeks as the independent
    draws: mean +- t(G - 1) x the cluster-robust standard error sqrt(G / (G - 1) x sum over blocks of (block sum - block count x
    mean)^2 / seen) / n, with G the blocks holding an observation. `seen` is the part of the variance the blocks can show (engine
    7.3.0, second review E2-7): the sessions on either side of a block's edge still share outcomes, which no block holds. Of an
    outcome spanning s sessions, blocks of b sessions miss 2 x sum over the lags k < s of (1 - k / s) x k / b, over the whole s:
    (s^2 - 1) / (3bs), 10.7% for 5 sessions in blocks of 3 weeks. On driftless walks (42 settings of 8,000 histories) the range missed
    the truth 4.2-5.9% of the time with it and 5.2-7.4% without. When a condition leaves only a few sessions they share less, and
    the range is up to 6% wider than it need be. `low`/`high` are None, with `withheld` saying why, when fewer than MIN_PERIODS
    blocks hold an observation, when the outcome has no bound (a streak), or when the blocks show no spread. `reps` and `seed` are
    kept for callers of the resampled version; the interval no longer draws at random."""
    from datetime import date as _date

    from scipy import stats as _st
    if span >= UNBOUNDED_SPAN:
        return {"blocks": 0, "block_weeks": None, "low": None, "high": None, "withheld": span_words(span) + ", so no range can be given"}
    w = block_weeks(span)
    ref = _date(2000, 1, 3).toordinal()  # a Monday: blocks start on Mondays
    keys = [(_date.fromisoformat(str(d)[:10]).toordinal() - ref) // (7 * w) for d in dates]
    groups: dict[int, list[float]] = {}
    for k, v in zip(keys, values):
        groups.setdefault(k, []).append(float(v))
    G = len(groups)
    out = {"blocks": G, "block_weeks": w, "low": None, "high": None, "withheld": None}
    if G < MIN_PERIODS:
        out["withheld"] = (f"{span_words(span)}, and the sessions fall in only {G} separate {w}-week block{'s' if G != 1 else ''} "
                           f"(at least {MIN_PERIODS} are needed)")
        return out
    n = sum(len(g) for g in groups.values())
    m = sum(sum(g) for g in groups.values()) / n
    resid = sum((sum(g) - len(g) * m) ** 2 for g in groups.values())
    seen = 1 - (span * span - 1) / (3 * 5 * w * span)
    se = math.sqrt(G / (G - 1) * resid / seen) / n
    if not _usable(se, m):
        out["withheld"] = "every block has the same share or average, so the blocks show no spread to build a range from"
        return out
    q = float(_st.t.ppf(0.975, G - 1))
    out["low"], out["high"] = m - q * se, m + q * se
    return out


def allow_for_overlap(out: dict, m: dict, span: int) -> dict:
    """Correct the figures of one study measure (`out`, from plan.result.figures) whose outcome spans `span` sessions:
    nothing changes below OVERLAP_SPAN. Above it the 95% range comes from `block_mean_interval` (`interval_method` says so,
    `interval_withheld` says why when there is none), and the z- or t-test that takes sessions as independent is replaced by
    None with `p_value_withheld` saying why."""
    if span < OVERLAP_SPAN or not isinstance(out, dict):
        return out
    why = (f"{span_words(span)} and they are not independent draws; "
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
    out.pop("interval_basis", None)   # the independent-sessions method no longer applies: `interval_method` (blocks) replaces it, or none
    if r["low"] is not None:
        lo, hi = (max(0.0, r["low"]), min(1.0, r["high"])) if t == "frequency" else (r["low"], r["high"])  # a share stays in 0..100%
        out[key] = [round(scale * lo, 4), round(scale * hi, 4)]
        out["interval_method"] = (f"whole {r['block_weeks']}-week blocks taken as the independent draws, {r['blocks']} of them, with a "
                                  f"cluster-robust standard error that allows for what neighbouring blocks share, because {why}")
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
        diff["p_value_withheld"] = f"{span_words(span)} and they are not independent draws"
    return diff
