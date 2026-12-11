"""The historical pass rate: an account started on every historical start day of a trade path, each followed to its end.

Every trading day of the path is a start. From it the account is followed (both readings, see strata.account.simulate) to
one of: passed (with the trading days it took), failed (the rule and the day), or unresolved: the data ended first. An
unresolved start is censored: it is reported apart and counted neither as a pass nor as a failure. Leaving it out is not
neutral either (the starts near the end of the data can only resolve if they resolve quickly), which is why its count is
always given.

The starts are NOT independent: two starts a day apart share almost all their trades. A binomial interval would treat 700
starts as 700 independent trials and be far too narrow. The interval given is a moving-block bootstrap over the start days:
blocks of consecutive starts are drawn with replacement, so starts that share trades are kept together. The block length
defaults to the longer of two spans over which outcomes are dependent: the 90th percentile of the trading days a resolved
start took, and twice the lag at which the pass/fail series of the starts stops being autocorrelated (at least 5). With so
long a block there are few independent blocks in a history, and a percentile interval from few blocks is too narrow, so the
interval is the estimate plus or minus Student's t on (blocks - 1) degrees of freedom times the bootstrap standard error.
Measured on synthetic dependent histories with a known truth (tests/test_v13_account_verify.py and the V13 verifier's
notes): the median-length percentile interval used before covered the truth about 70% of the time for a nominal 95%; this
one covered it 80% with 400 starts, 86% to 90% with 500 and 96% with 1,500. With few blocks it can still be too narrow: `effective_blocks`
says how many there were.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from strata.account.rules import parse_rules, reading
from strata.account.simulate import Path, _R, compile_path, judge

INDEPENDENCE_NOTE = ("Starts on neighbouring days share most of their trades, so they are not independent trials. The interval comes from a moving-block "
                     "bootstrap over start days (blocks of consecutive starts drawn with replacement) widened by Student's t on the number of blocks; it is "
                     "not a binomial interval, which would be far too narrow. A history holds only `effective_blocks` independent pieces: with fewer than "
                     "about 10 the interval may still be too narrow (on synthetic dependent histories of 400 to 500 starts it covered the truth 80% to 90% of the "
                     "time for a nominal 95%).")


def _starts(path: Path, R: _R) -> list[dict]:
    """One row per start day: the decided outcome when both readings agree, and each reading's own outcome."""
    rows = []
    for i in range(len(path.days)):
        con, opt, why = judge(path.days, i, R)
        rows.append({"start": path.days[i][0].isoformat(), "decided": not why,
                     "con": None if con is None else (con["status"], con["rule"], con["day"], con["trading_days"], con["daily_limit_stops"]),
                     "opt": (opt["status"], opt["rule"], opt["day"], opt["trading_days"], opt["daily_limit_stops"])})
    return rows


def _rate(outcomes: list) -> dict:
    """Passes among the resolved starts of one reading; the censored are counted apart."""
    p = sum(o[0] == "passed" for o in outcomes)
    f = sum(o[0] == "failed" for o in outcomes)
    u = sum(o[0] == "unresolved" for o in outcomes)
    n = p + f + u
    # what the censored starts could change: the rate if every one of them had failed, and if every one had passed
    return {"passed": p, "failed": f, "unresolved_censored": u, "pass_rate_percent": round(100.0 * p / (p + f), 2) if p + f else None,
            "pass_rate_range_over_censored_percent": [round(100.0 * p / n, 2), round(100.0 * (p + u) / n, 2)] if n else None}


def _dependence_span(outcome: np.ndarray) -> int:
    """Twice the smallest lag at which the autocorrelation of the pass (1) / fail (0) series falls inside +/-2/sqrt(n)."""
    x = outcome - outcome.mean()
    d, n = float(x @ x), len(x)
    if d == 0 or n < 4:
        return 1
    for k in range(1, n // 2):
        if float(x[:-k] @ x[k:]) / d < 2.0 / math.sqrt(n):
            return 2 * k
    return n // 2


def _block_interval(passed: np.ndarray, resolved: np.ndarray, block: int, n_boot: int, seed: int) -> dict | None:
    """95% interval of passes / resolved over the start days, in percent: the moving-block bootstrap standard error, widened
    by Student's t on (blocks - 1) degrees of freedom because a history holds few independent blocks."""
    n = len(passed)
    if n == 0 or resolved.sum() == 0:
        return None
    block = max(1, min(block, n))
    rng = np.random.default_rng(seed)
    k = math.ceil(n / block)
    starts = rng.integers(0, n - block + 1, size=(n_boot, k))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n_boot, -1)[:, :n]
    p, r = passed[idx].sum(axis=1), resolved[idx].sum(axis=1)
    rates = np.where(r > 0, p / np.maximum(r, 1), np.nan) * 100.0
    rates = rates[~np.isnan(rates)]
    from scipy.stats import t as student
    est = 100.0 * passed.sum() / resolved.sum()
    blocks = max(2.0, n / block)
    half = float(student.ppf(0.975, blocks - 1)) * float(rates.std()) * math.sqrt(blocks / (blocks - 1))
    return {"low_percent": round(max(0.0, est - half), 2), "high_percent": round(min(100.0, est + half), 2), "block_days": block,
            "effective_blocks": round(n / block, 1), "resamples": int(n_boot), "seed": seed,
            "method": "estimate +/- Student t(blocks - 1) x moving-block bootstrap standard error"}


def _summary(rows: list[dict], block: int | None, n_boot: int, seed: int) -> dict:
    con_ok = all(r["con"] is not None for r in rows)
    out: dict[str, Any] = {"starts": len(rows), "decided_starts": sum(r["decided"] for r in rows)}
    decided = [r["opt"] for r in rows if r["decided"]]
    out["decided"] = _rate(decided)
    out["conservative"] = _rate([r["con"] for r in rows]) if con_ok else None
    out["optimistic"] = _rate([r["opt"] for r in rows])
    main = [r["con"] for r in rows] if con_ok else [r["opt"] for r in rows]
    out["figures_below_are_of"] = "the conservative reading" if con_ok else "the optimistic reading (the conservative one cannot be given: trades without a path)"
    days = sorted(o[3] for o in main if o[0] == "passed")
    if days:
        q = np.quantile(days, [0.1, 0.25, 0.5, 0.75, 0.9])
        out["trading_days_to_pass"] = {"median": float(q[2]), "p10": float(q[0]), "p25": float(q[1]), "p75": float(q[3]), "p90": float(q[4]),
                                       "min": days[0], "max": days[-1], "counts": {str(d): days.count(d) for d in sorted(set(days))}}
    fails: dict[str, int] = {}
    for o in main:
        if o[0] == "failed":
            fails[o[1]] = fails.get(o[1], 0) + 1
    out["failed_by_rule"] = fails
    out["failures"] = [{"start": r["start"], "rule": o[1], "day": o[2]} for r, o in zip(rows, main) if o[0] == "failed"][:400]
    out["starts_where_daily_limit_stopped_trading"] = sum(o[4] > 0 for o in main)
    out["daily_limit_stops_total"] = int(sum(o[4] for o in main))
    resolved_days = [o[3] for o in main if o[0] != "unresolved"]
    if block is not None:
        blk = block
    elif resolved_days:  # the longer of the two spans over which the outcomes of neighbouring starts depend on each other
        span = _dependence_span(np.array([o[0] == "passed" for o in main if o[0] != "unresolved"], dtype=float))
        blk = max(5, int(np.quantile(resolved_days, 0.9)), span)
    else:
        blk = 5
    blk = max(1, min(blk, len(main) // 2))
    passed = np.array([o[0] == "passed" for o in main], dtype=float)
    resolved = np.array([o[0] != "unresolved" for o in main], dtype=float)
    out["interval_95"] = _block_interval(passed, resolved, blk, n_boot, seed)
    out["interval_is"] = INDEPENDENCE_NOTE
    return out


def pass_rate(rules: Any, trades: Any, size: float = 1.0, commissions: list[float] | None = None, sizes: list[float] | None = None,
              control: Any = None, block_days: int | None = None, n_boot: int = 2000, seed: int = 7) -> dict:
    """The historical pass rate of `rules` over the trade path `trades`, with its block-bootstrap interval, the days to pass,
    the failures by rule, how often the daily loss limit stopped trading, and optionally: the same at other commissions per
    contract (`commissions`, each REPLACING the rules' commission), at other sizes (`sizes`, multiplying every trade), and on a
    random-entry control path (`control`, a second trade path under the same rules)."""
    r = parse_rules(rules)
    R = _R(r)
    path = trades if isinstance(trades, Path) else compile_path(trades, size, r.fees.commission_per_contract)
    if not path.days:
        return {"status": "no_trades", "reading": reading(r), "note": "The path has no trades: nothing was simulated."}
    rows = _starts(path, R)
    out = {"reading": reading(r), "what_this_is": "Historical: an account started on every trading day of the path and followed over the trades that really came after it. "
           "Not a Monte Carlo simulation and not a forecast.",
           "path": {"first_day": path.days[0][0].isoformat(), "last_day": path.days[-1][0].isoformat(), "trading_days": len(path.days), "trades": path.trades,
                    "level_of_detail": path.level(), "trades_by_level": {k: v for k, v in path.levels.items() if v}, "trades_open_together": path.overlapping},
           "size": size, **_summary(rows, block_days, n_boot, seed)}
    out["censoring"] = (f"{(out['conservative'] or out['optimistic'])['unresolved_censored']} starts were still running when the data ended (censored): they are reported apart and not "
                        "counted as passes or failures. They are mostly the late starts, so the rate is of starts that resolved within the data; "
                        "`pass_rate_range_over_censored_percent` gives the rate if every censored start had failed and if every one had passed.")
    if out["decided_starts"] < out["starts"]:
        out["not_decided"] = (f"{out['starts'] - out['decided_starts']} starts end differently under the two orders of the unknown values inside a bar or a trade "
                              "(or have trades without a path, or trades open together): the conservative and optimistic rates bound the answer.")
    sens = {}
    if commissions:
        rows_c = []
        for c in commissions:
            rr = r.model_copy(update={"fees": r.fees.model_copy(update={"commission_per_contract": float(c)})})
            p = compile_path(trades, size, float(c)) if not isinstance(trades, Path) else None
            if p is None:
                break
            s = _summary(_starts(p, _R(rr)), block_days, max(200, n_boot // 4), seed)
            rows_c.append({"commission_per_contract": c, "conservative": s["conservative"], "optimistic": s["optimistic"], "interval_95": s["interval_95"]})
        sens["commission"] = rows_c
    if sizes:
        rows_s = []
        for k in sizes:
            p = compile_path(trades, size * float(k), r.fees.commission_per_contract) if not isinstance(trades, Path) else None
            if p is None:
                break
            s = _summary(_starts(p, R), block_days, max(200, n_boot // 4), seed)
            rows_s.append({"size_multiple": k, "conservative": s["conservative"], "optimistic": s["optimistic"], "interval_95": s["interval_95"],
                           "median_trading_days_to_pass": (s.get("trading_days_to_pass") or {}).get("median")})
        sens["size"] = rows_s
        sens["size_assumes"] = "every trade's result, costs and unrealised values scale with its contracts and the fills do not change; fractional multiples are not whole contracts"
    if sens:
        out["sensitivity"] = sens
    if control is not None:
        cp = control if isinstance(control, Path) else compile_path(control, size, r.fees.commission_per_contract)
        if cp.days:
            cs = _summary(_starts(cp, R), block_days, n_boot, seed)
            out["control"] = {"path": {"first_day": cp.days[0][0].isoformat(), "last_day": cp.days[-1][0].isoformat(), "trades": cp.trades},
                              **{k: cs[k] for k in ("starts", "decided", "conservative", "optimistic", "interval_95", "failed_by_rule")},
                              "trading_days_to_pass": cs.get("trading_days_to_pass")}
            a = (out["conservative"] or out["optimistic"])["pass_rate_percent"]
            b = (cs["conservative"] or cs["optimistic"])["pass_rate_percent"]
            out["control"]["difference_percent_points"] = None if a is None or b is None else round(a - b, 2)
            out["control"]["note"] = ("The two rates come from different paths, each with its own block-bootstrap interval; overlapping intervals mean the "
                                      "difference is within what these data can tell apart.")
    return out
