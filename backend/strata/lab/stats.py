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
    if t.sum() < 2:
        return {"mean": float(x[t].mean()) if t.any() else None, "ci": [None, None], "p_one_sided": None, "trades": int(t.sum())}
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
    """What the matched random-entry placebo needs: the split's price path per session (bar opens, then the last close as
    column 390) and each real trade's entry minute, exit minute and direction."""
    from strata.lab.data import MINUTES
    b = data.symbols[spec["symbol"]]
    S = len(data)
    lc = np.where(b.last_bar >= 0, b.close[np.arange(S), np.maximum(b.last_bar, 0)], np.nan)
    px = np.concatenate([np.asarray(b.open), lc[:, None]], axis=1)[mask]
    ex = r["ex"]
    t = np.isfinite(r["net"][1.0])[mask]
    em = ex["entry_min"][mask][t]
    xm = np.where(ex["reason"][0] == 4, MINUTES, ex["exit_min"][0])[mask][t]
    return {"px": px, "entry": em, "exit": xm, "dir": ex["direction"][mask][t], "cost_bp": P.COST_BP[spec["symbol"]], "actual": float(np.nanmean(r["net"][1.0][mask]))}


def placebo(pi: dict, draws: int = P.PLACEBO_DRAWS, seed: int = 13) -> dict:
    """Matched random-entry placebo: the real trades' (entry minute, exit minute, direction) moved to sessions drawn at
    random from the split, net of the same per-side costs. p = share of placebo means at or above the real mean."""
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
    return {"p": float((1 + np.sum(means >= pi["actual"])) / (1 + means.size)), "placebo_mean_bp": float(means.mean()), "placebo_95": [float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))],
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
    t_spa = max(0.0, float((math.sqrt(T) * dbar / omega).max()))
    spa_star = np.maximum(0.0, (math.sqrt(T) * (bm - g) / omega).max(axis=1))
    return {"rc_p": float(np.mean(rc_star >= v_rc)), "spa_p": float(np.mean(spa_star >= t_spa)), "best": int(dbar.argmax()), "best_mean": float(dbar.max()), "strategies": K, "sessions": T,
            "draws": draws}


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


def family_test(registry, family: str, split: str = "development", draws: int = 2_000) -> dict:
    """RC and SPA over every recorded evaluation of a family on a split (failed ones count as trials but have no returns)."""
    rows = registry.rows(family=family, split=split)
    ok = [r for r in rows if r.get("status") == "ok"]
    if not ok:
        return {"rc_p": None, "spa_p": None, "trials": len(rows)}
    n = {int(r["vector"]["sessions"]) for r in ok}
    if len(n) != 1:
        return {"rc_p": None, "spa_p": None, "trials": len(rows), "error": "evaluations of this family cover different sessions (different data)"}
    M = np.stack([np.asarray(registry.vector(r)[0], float) for r in ok], axis=1)
    out = reality_check(M, draws=draws)
    out.update(trials=len(rows), best_evaluation=ok[out["best"]]["id"] if out.get("best") is not None else None)
    return out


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
def program_deflated(registry, eval_id: str) -> dict:
    """Deflated Sharpe ratio of one evaluation with trials = every configuration the program evaluated (every registry row)
    and the dispersion of the per-day Sharpe ratios of the intraday evaluations that produced returns."""
    row = registry.get(eval_id)
    sharpes = [per_day_sharpe(registry.vector(r)[0]) for r in registry.rows() if r.get("status") == "ok" and r.get("asset") == "underlying"]
    return deflated(np.asarray(registry.vector(row)[0], float), registry.count(), sharpes)


def validation_bh(registry) -> dict[str, dict]:
    """Across families: Benjamini-Hochberg over the validation p-values of every candidate put forward (one-sided,
    session-clustered bootstrap of its latest validation evaluation). Candidates without a validation evaluation are listed
    with p None and do not enter the adjustment."""
    out, ps = {}, []
    for c in registry.candidates():
        rows = [r for r in registry.rows(family=c["family"], split="validation", spec=c["spec_hash"]) if r.get("status") == "ok"]
        p = None
        if rows:
            rep = (rows[-1].get("metrics") or {}).get("report") or {}
            p = (rep.get("net") or {}).get("p_one_sided")
            if p is None:
                p = bootstrap_mean(np.asarray(registry.vector(rows[-1])[0], float), draws=P.BOOT_DRAWS)["p_one_sided"]
        out[c["candidate"]] = {"family": c["family"], "p": p, "evaluation": rows[-1]["id"] if rows else None}
        ps.append(p)
    for (k, v), adj in zip(out.items(), benjamini_hochberg(ps)):
        v["p_bh"] = adj
    return out
