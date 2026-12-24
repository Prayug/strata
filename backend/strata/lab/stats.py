"""The protocol's metrics and tests.

Reused from Strata rather than written again: the stationary-bootstrap index generator (`research.robust.stationary_indices`,
Politis-Romano), Benjamini-Hochberg (`research.robust.adjust`), and the deflated Sharpe ratio
(`optimize.overfitting.deflated_sharpe`, Bailey and Lopez de Prado). New here: the session-clustered interval over a vector
with no-trade sessions, the drift-adjusted excess, matched random-entry placebos, White's reality check and Hansen's SPA.

A per-session vector holds one value per session of the split: the net return in bp of that session's trade, NaN when the
strategy did not trade. Resampling is over sessions (whole days, in blocks of mean length 5), so trades of one day and of
nearby days move together.
"""
from __future__ import annotations

import math

import numpy as np

from strata.lab import protocol as P
from strata.optimize.overfitting import deflated_sharpe
from strata.research.robust import adjust, stationary_indices

CHUNK = 4_000_000  # resampled values held at once


def _boot_means(x: np.ndarray, draws: int, mean_block: float, seed: int) -> np.ndarray:
    """Per-trade means of `draws` stationary-bootstrap resamples of the session vector x (NaN = no trade)."""
    n = x.size
    rng = np.random.default_rng(seed)
    t = np.isfinite(x)
    v = np.where(t, x, 0.0)
    out = np.empty(draws)
    per = max(1, CHUNK // max(n, 1))
    for a in range(0, draws, per):
        k = min(per, draws - a)
        idx = stationary_indices(n, mean_block, k, rng)
        cnt = t[idx].sum(axis=1)
        with np.errstate(all="ignore"):
            out[a:a + k] = np.where(cnt > 0, v[idx].sum(axis=1) / cnt, np.nan)
    return out


def bootstrap_mean(x, draws: int = P.BOOT_DRAWS, mean_block: float = P.BOOT_MEAN_BLOCK, seed: int = 7, level: float = 0.95) -> dict:
    """Mean per trade, its session-clustered percentile interval, and the one-sided p-value of mean <= 0 (share of
    recentred resampled means at or above the estimate)."""
    x = np.asarray(x, float)
    t = np.isfinite(x)
    if t.sum() < max(2, P.MIN_TRADES_FOR_P):
        # with a handful of trades the resampled means of all-winning trades are all positive and p is 1/(draws+1): no p-value
        return {"mean": float(x[t].mean()) if t.any() else None, "ci": [None, None], "p_one_sided": None, "trades": int(t.sum()),
                "reason": f"fewer than {P.MIN_TRADES_FOR_P} trades: too few for a session bootstrap"}
    est = float(x[t].mean())
    b = _boot_means(x, draws, mean_block, seed)
    b = b[np.isfinite(b)]
    lo, hi = np.quantile(b, [(1 - level) / 2, (1 + level) / 2])
    p = float((1 + np.sum(b - est >= est)) / (1 + b.size))
    return {"mean": est, "ci": [float(lo), float(hi)], "p_one_sided": p, "se": float(b.std(ddof=1)), "trades": int(t.sum()), "draws": int(b.size), "mean_block": mean_block}


def top_days_removed(x, k: int = P.TOP_DAYS_REMOVED) -> float | None:
    v = np.sort(np.asarray(x, float)[np.isfinite(x)])
    return float(v[:-k].mean()) if v.size > k else None


def by_year(x, dates) -> dict:
    x = np.asarray(x, float)
    yr = np.asarray(dates, "datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
    out = {}
    for y in np.unique(yr):
        s = (yr == y) & np.isfinite(x)
        if s.any():
            out[str(int(y))] = {"trades": int(s.sum()), "mean_bp": float(x[s].mean()), "positive": bool(x[s].mean() > 0)}
    return out


# ----------------------------------------------------------------------------- placebos
def placebo_inputs(data, spec: dict, r: dict, mask: np.ndarray) -> dict:
    """What the matched random-entry placebo needs: what the rule's own exits (stop, target, trail, clock) would have made of its entry minutes and
    directions in every session of the split (`controls.table`), and what the rule made. `r` is a run the evaluator made (strategy.run)."""
    from strata.lab import controls
    from strata.lab.strategy import _EVALUATOR
    tb = controls.table(spec, data, r, mask, _via=_EVALUATOR)
    return {"table": tb, "actual": float(tb["actual"].mean()) if tb["actual"].size else float("nan")}


def placebo(pi: dict, draws: int = P.PLACEBO_DRAWS, seed: int = 13) -> dict:
    """Matched random-entry placebo: the real trades (entry minute, direction, and the rule's own exits) made on sessions drawn at
    random from the split, net of the same costs. p = share of placebo means at or above the real mean, never 0.

    The exits are REPLAYED on each drawn session (V15). Before, the exit minutes observed on the real days were moved with the entries: a stop's losses then
    disappeared from the placebo and the stop itself looked like an edge. Inputs of that older form (`px`, `entry`, `exit`: a rule with nothing but a
    clock exit) are still read; for such a rule both give the same figures. The block-aware version is in `controls.policy_controls`."""
    if "table" in pi:
        from strata.lab import controls
        return controls.random_entries(pi["table"], draws, seed)
    px, em, xm, d = pi["px"], pi["entry"], pi["exit"], pi["dir"]
    n = em.size
    if n < 2:
        return {"p": None, "draws": 0}
    rng = np.random.default_rng(seed)
    S = px.shape[0]
    means = np.empty(draws)
    c = pi["cost_bp"]
    for i in range(draws):
        s = rng.choice(S, size=n, replace=n > S)
        with np.errstate(all="ignore"):
            rel = px[s, xm] / px[s, em]
            v = d * (rel - 1) * 1e4 - c - c * rel
        means[i] = np.nanmean(v)
    means = means[np.isfinite(means)]
    return {"p": float((1 + np.sum(means >= pi["actual"] - 1e-9)) / (1 + means.size)), "placebo_mean_bp": float(means.mean()), "placebo_95": [float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))],
            "draws": int(means.size)}


# ----------------------------------------------------------------------------- family-wise
def reality_check(M, draws: int = 2_000, mean_block: float = P.BOOT_MEAN_BLOCK, seed: int = 17) -> dict:
    """White's reality check and Hansen's SPA (consistent version) for the best of K strategies against doing nothing.
    M is [T sessions, K strategies] of per-session returns (0 on sessions without a trade). Both are one-sided p-values of
    'no strategy beats zero'. RC uses the raw means; SPA studentises each strategy and recentres only those not clearly
    bad, so adding poor strategies does not dilute it the way it dilutes the RC."""
    M = np.nan_to_num(np.asarray(M, float))
    if M.ndim == 1:
        M = M[:, None]
    T, K = M.shape
    if T < 10 or K == 0:
        return {"rc_p": None, "spa_p": None}
    rng = np.random.default_rng(seed)
    dbar = M.mean(axis=0)
    per = max(1, CHUNK // max(T * K, 1))
    bm = np.empty((draws, K))
    for a in range(0, draws, per):
        k = min(per, draws - a)
        idx = stationary_indices(T, mean_block, k, rng)
        bm[a:a + k] = M[idx].mean(axis=1)
    omega = bm.std(axis=0, ddof=1) * math.sqrt(T)
    omega = np.where(omega > 0, omega, np.inf)
    v_rc = math.sqrt(T) * dbar.max()
    rc_star = math.sqrt(T) * (bm - dbar).max(axis=1)
    thr = -np.sqrt(omega ** 2 / T * 2 * math.log(math.log(T)))
    g = np.where(dbar >= thr, dbar, 0.0)
    t_k = math.sqrt(T) * dbar / omega
    t_spa = max(0.0, float(t_k.max()))
    spa_star = np.maximum(0.0, (math.sqrt(T) * (bm - g) / omega).max(axis=1))
    # SPA answers "does the best of K beat zero"; it is not the p-value of any other column. Each configuration gets its own
    # single-step max-statistic adjusted p: the share of resampled maxima at or above ITS studentised statistic (for the best
    # column this is the SPA p itself).
    adj = [float(np.mean(spa_star >= max(0.0, float(t)))) for t in t_k]
    return {"rc_p": float(np.mean(rc_star >= v_rc)), "spa_p": float(np.mean(spa_star >= t_spa)), "best": int(dbar.argmax()), "best_mean": float(dbar.max()), "strategies": K, "sessions": T,
            "draws": draws, "adjusted_p": adj}


def benjamini_hochberg(pvals: list[float | None]) -> list[float | None]:
    return adjust(pvals, method="bh")


def deflated(daily_returns, n_trials: int, trial_sharpes) -> dict:
    """Deflated Sharpe ratio: the selected configuration's daily returns (0 on days without a trade), the number of trials
    (every configuration the program evaluated) and the per-day Sharpe of the trials."""
    return deflated_sharpe(np.nan_to_num(np.asarray(daily_returns, float)), int(n_trials), np.asarray(trial_sharpes, float))


def per_day_sharpe(v) -> float:
    d = np.nan_to_num(np.asarray(v, float))
    s = d.std(ddof=1)
    return float(d.mean() / s) if s > 0 else float("nan")


def _memo(registry, key: tuple, fn):
    """Reuse a result while the registry has not changed, when the caller asked for it (reclassify sets registry._memo)."""
    m = getattr(registry, "_memo", None)
    if m is None:
        return fn()
    k = (*key, registry.count(), len(registry._events()))
    if k not in m:
        m[k] = fn()
    return m[k]


def family_test(registry, family: str, split: str = "development", draws: int = 2_000) -> dict:
    """RC and SPA over every recorded evaluation of a family on a split (failed ones count as trials but have no returns)."""
    return _memo(registry, ("family_test", family, split, draws), lambda: _family_test(registry, family, split, draws))


def _family_test(registry, family: str, split: str, draws: int) -> dict:
    rows = registry.rows(family=family, split=split)
    ok = [r for r in rows if r.get("status") == "ok"]
    if not ok:
        return {"rc_p": None, "spa_p": None, "trials": len(rows)}
    n = {int(r["vector"]["sessions"]) for r in ok}
    if len(n) != 1:
        return {"rc_p": None, "spa_p": None, "trials": len(rows), "error": "evaluations of this family cover different sessions (different data)"}
    M = np.stack([np.asarray(registry.vector(r)[0], float) for r in ok], axis=1)
    out = reality_check(M, draws=draws)
    adj = out.pop("adjusted_p", None) or []
    out.update(trials=len(rows), best_evaluation=ok[out["best"]]["id"] if out.get("best") is not None else None,
               adjusted_p={r["id"]: a for r, a in zip(ok, adj)})
    return out


def own_family_p(ft: dict, registry, family: str, row: dict, split: str = "development") -> float | None:
    """The family-wise adjusted p-value of one configuration (its own column of the max-statistic test), not the best's.
    A configuration evaluated more than once (a grid row and its full report) has identical columns: the largest p is used."""
    adj = ft.get("adjusted_p") or {}
    if row["id"] in adj:
        return adj[row["id"]]
    same = [adj[r["id"]] for r in registry.rows(family=family, split=split, spec=row["spec_hash"]) if r["id"] in adj]
    return max(same) if same else None


# ----------------------------------------------------------------------------- the full report of one evaluation
def report(net, excess, dates, placebo_in: dict | None = None, draws: int = P.BOOT_DRAWS) -> dict:
    out = {"net": bootstrap_mean(net, draws), "excess": bootstrap_mean(excess, draws, seed=8), "top_days_removed_bp": top_days_removed(net), "by_year": by_year(net, dates),
           "years_positive": None}
    yrs = out["by_year"]
    out["years_positive"] = f"{sum(1 for y in yrs.values() if y['positive'])}/{len(yrs)}"
    if placebo_in is not None:
        out["placebo"] = placebo(placebo_in)
    return out


# ----------------------------------------------------------------------------- program-wide
# "Program-wide" means every registry of the research program. Teams that each wrote their own registry are combined with
# `python -m strata.lab merge` (merge.py); these functions then read the merged record, where a configuration evaluated by
# two teams is one trial and one hypothesis.
def program_deflated(registry, eval_id: str) -> dict:
    """Deflated Sharpe ratio of one evaluation with trials = every distinct configuration the program evaluated (on any split,
    failed or not; a configuration two teams both evaluated counts once) and the dispersion of the per-day Sharpe ratios of the
    distinct intraday configurations that produced returns."""
    row = registry.get(eval_id)

    def sharpes() -> list[float]:
        first: dict[str, dict] = {}
        for r in registry.rows():
            if r.get("status") == "ok" and r.get("asset") == "underlying" and r["spec_hash"] not in first:
                first[r["spec_hash"]] = r
        by_file: dict[str, list[dict]] = {}
        for r in first.values():
            by_file.setdefault(r["vector"]["file"], []).append(r)
        out = []
        for f, rs in by_file.items():  # each vector file read once (a registry holds tens of thousands of rows)
            block = np.load(registry.path / "vectors" / f, mmap_mode="r")
            out.extend(per_day_sharpe(np.asarray(block[r["vector"]["index"]][0], float)) for r in rs)
        return out
    out = deflated(np.asarray(registry.vector(row)[0], float), registry.trials(), _memo(registry, ("sharpes",), sharpes))
    return {**out, "trials": registry.trials(), "rows": registry.count()}


def validation_bh(registry) -> dict[str, dict]:
    return _memo(registry, ("validation_bh",), lambda: _validation_bh(registry))


def _validation_bh(registry) -> dict[str, dict]:
    """Across families and teams: Benjamini-Hochberg over the validation p-values of every candidate put forward (one-sided,
    session-clustered bootstrap of its latest validation evaluation). Candidates without a validation evaluation, or with
    fewer than MIN_TRADES_FOR_P validation trades, are listed with p None and do not enter the adjustment. The same
    configuration put forward by two teams (same spec hash) is one hypothesis: it enters once and both get its adjusted p."""
    out, by_spec = {}, {}
    for c in registry.candidates():
        rows = [r for r in registry.rows(family=c["family"], split="validation", spec=c["spec_hash"]) if r.get("status") == "ok"]
        p = None
        if rows:
            trades = int((rows[-1].get("metrics") or {}).get("trades") or 0)
            rep = (rows[-1].get("metrics") or {}).get("report") or {}
            p = (rep.get("net") or {}).get("p_one_sided") if trades >= P.MIN_TRADES_FOR_P else None
            if p is None and trades >= P.MIN_TRADES_FOR_P:
                p = bootstrap_mean(np.asarray(registry.vector(rows[-1])[0], float), draws=P.BOOT_DRAWS)["p_one_sided"]
        out[c["candidate"]] = {"family": c["family"], "p": p, "evaluation": rows[-1]["id"] if rows else None, "spec_hash": c["spec_hash"]}
        if p is not None and c["spec_hash"] not in by_spec:
            by_spec[c["spec_hash"]] = p
    keys = list(by_spec)
    adj = dict(zip(keys, benjamini_hochberg([by_spec[k] for k in keys])))
    for v in out.values():
        v["p_bh"] = adj.get(v["spec_hash"]) if v["p"] is not None else None
        v["candidates_in_adjustment"] = len(keys)
    return out
