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
from contextlib import contextmanager

import numpy as np

from strata.lab import protocol as P
from strata.optimize.overfitting import deflated_sharpe
from strata.research.robust import adjust, stationary_indices

CHUNK = 4_000_000  # resampled values held at once
# Evidence version 15: every resampled p-value is (1 + k) / (1 + n), k of n draws at or beyond the estimate. Before it the family-wise
# tests gave k / n, which is exactly 0 when no draw reaches the estimate: no finite resampling can show that.
P_RULE = "(1+k)/(1+n)"
P_RULE_VERSION = 15
EXCESS_SEED, TRAILING_SEED = 8, 9  # of the bootstrap of a result in excess of the split's average path, and of that of earlier sessions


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
    share = lambda k: float((1 + int(k)) / (1 + draws))  # P_RULE: never 0
    adj = [share(np.sum(spa_star >= max(0.0, float(t)))) for t in t_k]
    # each column alone, without the search: what one more rule nobody has figures for can add at most (`own_family_p`)
    alone = [share(np.sum(np.maximum(0.0, math.sqrt(T) * (bm[:, k] - g[k]) / omega[k]) >= max(0.0, float(t)))) for k, t in enumerate(t_k)]
    return {"rc_p": share(np.sum(rc_star >= v_rc)), "spa_p": share(np.sum(spa_star >= t_spa)), "best": int(dbar.argmax()), "best_mean": float(dbar.max()), "strategies": K, "sessions": T,
            "draws": draws, "adjusted_p": adj, "marginal_p": alone, "p_rule": P_RULE, "p_version": P_RULE_VERSION}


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


@contextmanager
def remembering(registry):
    """Inside this block a family's test, the correction over the candidates and a verdict are worked out once while the registry has not changed."""
    if getattr(registry, "_memo", None) is not None:
        yield
        return
    registry._memo = {}
    try:
        yield
    finally:
        registry._memo = None


def family_test(registry, family: str, split: str = "development", draws: int = 2_000) -> dict:
    """RC and SPA over every recorded configuration of a family on a split (failed ones count as trials but have no returns)."""
    return _memo(registry, ("family_test", family, split, draws), lambda: _family_test(registry, family, split, draws))


class Unalignable(ValueError):
    """Vectors that cannot be laid side by side day by day: other units, other sessions, or sessions the record does not name."""


def align(registry, rows: list[dict], min_common: float = 0.9, vectors: dict | None = None) -> tuple[np.ndarray, dict]:
    """The net vectors of these evaluations as one matrix [sessions, rows], every line of it one session, and how they were laid side by side.
    Equal length is not enough: two vectors of 245 values may be two different years. Rows with one provenance (unit, split, data revision, period,
    number of sessions: `registry.provenance`) cover the same sessions by construction; others are lined up by the dates the record names
    (`registry.sessions_of`) on the sessions they all have, when that is at least `min_common` of the longest. Dollars (options plans) and basis
    points (share rules) are never put in one matrix. Raises Unalignable with the reason."""
    if not rows:
        raise Unalignable("no evaluation with returns")
    units = {registry.unit_of(r) for r in rows}
    if len(units) > 1:
        raise Unalignable("evaluations in dollars (options plans) and in basis points of the amount traded (share rules) are not put in one test")
    vecs = [np.nan_to_num(np.asarray((vectors or {}).get(r["id"]) if r["id"] in (vectors or {}) else registry.trade_vector(r), float)) for r in rows]
    keys = {registry.provenance(r) for r in rows}
    if len(keys) == 1 and len({d for r in rows if (d := (r.get("vector") or {}).get("dates"))}) <= 1:
        return np.stack(vecs, axis=1), {"basis": "one data revision and split", "sessions": int(vecs[0].size), "left_out": 0}
    dates = [registry.sessions_of(r) for r in rows]
    if any(d is None for d in dates):
        n = sum(d is None for d in dates)
        raise Unalignable(f"the evaluations cover different sessions ({len(keys)} data revisions or periods) and the record does not name the sessions of {n} of them: "
                          "they cannot be lined up day by day")
    common = sorted(set(dates[0]).intersection(*dates[1:]))
    longest = max(len(d) for d in dates)
    if len(common) < max(10, min_common * longest):
        raise Unalignable(f"the evaluations have only {len(common)} sessions in common of up to {longest}: they are not tested together")
    at = [{d: i for i, d in enumerate(ds)} for ds in dates]
    M = np.stack([v[[a[d] for d in common]] for v, a in zip(vecs, at)], axis=1)
    return M, {"basis": "session dates", "sessions": len(common), "left_out": longest - len(common)}


def _family_test(registry, family: str, split: str, draws: int) -> dict:
    """One column per configuration: a configuration evaluated again (its full report after a grid row, a rerun) with the same trades adds no column,
    and one whose second evaluation came out otherwise is said (`conflicting`) and keeps both columns, the larger search being the cautious one.
    A cost stress of a plan (`variant_of`) is a diagnostic of it, not a configuration the family tried, when it is one: at twice the slippage or more,
    of a plan with figures of its own. Anything else run under that name was a look at the plan and has its column.
    A configuration that was run and gave no figures (its program raised, the engine did not answer) has no column. It was tried all the same, and what it
    would have shown is unknown: every p is raised by the chance that one of them had done as well (Bonferroni, `without_figures`)."""
    from strata.lab.registry import configuration_of, count_configurations
    rows = registry.rows(family=family, split=split)
    own = {r.get("spec_hash") for r in rows if not r.get("variant_of") and r.get("status") == "ok"}
    rows = [r for r in rows if not (r.get("variant_of") in own and float((r.get("variant") or {}).get("slippage_mult") or 0) >= 2)]
    ok = [r for r in rows if r.get("status") == "ok"]
    seen = {configuration_of(r) for r in ok}
    silent = len({configuration_of(r) for r in rows if r.get("status") != "invalid" and configuration_of(r) not in seen})  # "invalid" was refused before it ran
    base = {"trials": len(rows), "configurations": count_configurations(rows), "evaluations": len(ok), **({"without_figures": silent} if silent else {})}
    if not ok:
        return {"rc_p": None, "spa_p": None, **base}
    cols: list[dict] = []
    column_of: dict[str, int] = {}
    conflicting: list[str] = []
    by_spec: dict[str, list[int]] = {}
    vecs: dict[str, np.ndarray] = {}
    for r in ok:
        mine = registry.trade_vector(r)
        hit = None
        for k in by_spec.get(r.get("spec_hash"), []):
            if _same_vector(mine, vecs[cols[k]["id"]]):
                hit = k
                break
        if hit is None:
            if by_spec.get(r.get("spec_hash")):
                conflicting.append(r.get("spec_hash"))
            cols.append(r)
            vecs[r["id"]] = mine
            hit = len(cols) - 1
            by_spec.setdefault(r.get("spec_hash"), []).append(hit)
        column_of[r["id"]] = hit
    try:
        M, how = align(registry, cols, vectors=vecs)
    except Unalignable as e:
        return {"rc_p": None, "spa_p": None, **base, "columns": len(cols), "error": f"not tested together: {e}"}
    out = reality_check(M, draws=draws)
    adj, alone = out.pop("adjusted_p", None) or [], out.pop("marginal_p", None) or []
    if silent and adj:
        adj = [min(1.0, p + silent * q) for p, q in zip(adj, alone)]
        out.update(spa_p=min(adj), rc_p=min(1.0, out["rc_p"] * (1 + silent)))
    out.update(**base, columns=len(cols), reruns=len(ok) - len(cols), aligned=how, best_evaluation=cols[out["best"]]["id"] if out.get("best") is not None else None,
               adjusted_p={i: adj[k] for i, k in column_of.items()} if adj else {}, **({"conflicting": sorted(set(conflicting))} if conflicting else {}))
    return out


def _same_vector(a: np.ndarray, b: np.ndarray) -> bool:
    a, b = np.nan_to_num(np.asarray(a, float)), np.nan_to_num(np.asarray(b, float))
    return a.shape == b.shape and bool(np.allclose(a, b, rtol=0, atol=1e-6))


def own_family_p(ft: dict, registry, family: str, row: dict, split: str = "development") -> float | None:
    """The family-wise adjusted p-value of one configuration (its own column of the max-statistic test), not the best's.
    A configuration whose evaluations came out differently has several columns: the largest p is used."""
    adj = ft.get("adjusted_p") or {}
    same = [adj[r["id"]] for r in registry.rows(family=family, split=split, spec=row["spec_hash"]) if r["id"] in adj]
    if row["id"] in adj:
        same.append(adj[row["id"]])
    return max(same) if same else None


def searched_family_p(registry, family: str, row: dict, split: str = "development") -> tuple[float | None, dict[str, float | None]]:
    """The configuration's own family-wise p, and the largest it has anywhere: the same rules, or the same trades or nearly (`Registry.twins`), tried under
    another family name belong to that family's search too, and calling them something else does not undo it. Returns (p, {the other family: its p there})."""
    p = own_family_p(family_test(registry, family, split), registry, family, row, split)
    other: dict[str, float | None] = {}
    tests: dict[str, dict] = {}
    for t in registry.twins(row):
        if t["family"] not in tests:
            tests[t["family"]] = family_test(registry, t["family"], split)
        q = own_family_p(tests[t["family"]], registry, t["family"], t, split)
        was = other.get(t["family"])
        other[t["family"]] = q if was is None else was if q is None else max(was, q)
    known = [q for q in (p, *other.values()) if q is not None]
    return (max(known) if p is not None else None), other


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
def distinct_sharpes(rows: list[dict], file_of) -> list[float]:
    """The per-day Sharpe ratio of every distinct set of trades among the share evaluations with figures. The same trades under another spelling add no
    new Sharpe ratio: a thousand spellings of one flat rule would make the trials look alike, and the hurdle for the best of them low. `file_of`: the
    vector file of a row; each is read once."""
    from strata.lab.registry import trades_sha
    first: dict[tuple, dict] = {}
    for r in rows:
        if r.get("status") == "ok" and r.get("asset") == "underlying":
            first.setdefault((r["spec_hash"], r.get("signal_sha")), r)
    files: dict = {}
    for r in first.values():
        files.setdefault(file_of(r), []).append(r)
    out, seen = [], set()
    for f, rs in files.items():
        block = np.load(f, mmap_mode="r")
        for r in rs:
            v = np.asarray(block[r["vector"]["index"]][0], float)
            k = (r.get("split"), trades_sha(v))
            if k[1] is not None and k not in seen:
                seen.add(k)
                out.append(per_day_sharpe(v))
    return [x for x in out if math.isfinite(x)]


def spread_of(sharpes: list[float], sessions: int) -> np.ndarray:
    """The trials' Sharpe ratios as the deflated Sharpe reads them, spread at least as widely as rules without any skill are by chance over this many
    sessions (1 / sqrt(sessions) a day): a hurdle below that would say the search could not have found by luck what luck finds."""
    x, floor = np.asarray(sharpes, float), 1 / math.sqrt(max(sessions, 2))
    if x.size < 2 or x.std(ddof=1) == 0:
        m = float(x.mean()) if x.size else 0.0
        return np.array([m - floor / math.sqrt(2), m + floor / math.sqrt(2)])
    sd = float(x.std(ddof=1))
    return x if sd >= floor else x.mean() + (x - x.mean()) * (floor / sd)


def program_deflated(registry, eval_id: str) -> dict:
    """Deflated Sharpe ratio of one evaluation with trials = every distinct configuration the program evaluated (on any split,
    failed or not; a configuration two teams both evaluated counts once; the older records this registry follows included) and the dispersion of the
    per-day Sharpe ratios of the distinct sets of trades (`distinct_sharpes`, `spread_of`)."""
    row = registry.get(eval_id)
    older = registry.older()
    of = lambda reg: distinct_sharpes(reg.rows(), lambda r: reg._vector_folder(r) / r["vector"]["file"].rsplit("/", 1)[-1])
    spread = [*_memo(registry, ("sharpes",), lambda: of(registry)), *(x for reg in older for x in of(reg))]
    trials, v = registry.program_trials(), np.asarray(registry.vector(row)[0], float)
    out = deflated(v, trials, spread_of(spread, v.size))
    return {**out, "trials": trials, "rows": registry.count(), **({"trials_counted_over": [*(str(reg.path) for reg in older), str(registry.path)]} if older else {})}


def benchmark_of(registry, row: dict, load: bool = True) -> dict:
    """What the verdict of version 15 compares a share evaluation with: {"excess": [sessions] or None, "boot": its stored bootstrap or None, "seed", "basis", "words"}.
    The average path of the sessions BEFORE each trade when the row holds it (`Registry.trailing`): the comparison then knows nothing that was not known at the time. A row
    written without it has the average path of its whole split only, later sessions included; the class reads that one in every row, as it did when it was written.
    `load=False` answers from the row alone (`excess` None): a record can be read without its vector files as far as its stored figures go."""
    m = row.get("metrics") or {}
    rep = m.get("report") or {}
    if "excess_trailing" in ((row.get("vector") or {}).get("holds") or ()) and m.get("excess_trailing_trades") != 0:
        x = registry.trailing(row) if load else None
        if not load or np.isfinite(x).any():
            return {"excess": x, "boot": rep.get("excess_trailing"), "seed": TRAILING_SEED, "basis": "earlier sessions",
                    "words": "the symbol's average move between the same two minutes over the sessions before each trade, times the direction"}
    v = np.asarray(registry.vector(row), float) if load else None
    return {"excess": v[1] if v is not None and v.shape[0] > 1 and np.isfinite(v[1]).any() else None, "boot": rep.get("excess"), "seed": EXCESS_SEED, "basis": "whole split",
            "words": "the symbol's average move between the same two minutes over the split's sessions, later ones included, times the direction"}


def validation_bh(registry) -> dict[str, dict]:
    return _memo(registry, ("validation_bh",), lambda: _validation_bh(registry))


def _validation_ps(registry) -> tuple[dict[str, dict], dict[str, float], dict[str, float]]:
    """({candidate: its own figures}, {strategy: p against zero}, {strategy: p against its benchmark}) of every strategy whose validation was looked at."""
    out: dict[str, dict] = {}
    zero: dict[str, float] = {}
    bench: dict[str, float] = {}

    def enter(box: dict, h: str, p: float | None) -> None:
        box[h] = max(box.get(h, 0.0), 1.0 if p is None else float(p))
    for reg in (registry, *registry.older()):
        tried, put_forward = reg.tried("validation"), set()
        for c in reg.candidates():
            h = c["spec_hash"]
            put_forward.add(h)
            rows = [r for r in reg.rows(family=c["family"], split="validation", spec=h) if r.get("status") == "ok"]
            p = q = None
            if rows:
                m = rows[0].get("metrics") or {}
                enough, rep = int(m.get("trades") or 0) >= P.MIN_TRADES_FOR_P, m.get("report") or {}
                p = (rep.get("net") or {}).get("p_one_sided") if enough else None
                if p is None and enough:
                    p = bootstrap_mean(reg.trade_vector(rows[0]), draws=P.BOOT_DRAWS)["p_one_sided"]
                if enough and (c.get("spec") or {}).get("kind") != "options_plan":
                    q = (benchmark_of(reg, rows[0], load=False)["boot"] or {}).get("p_one_sided")
                    if q is None and (bm := benchmark_of(reg, rows[0]))["excess"] is not None:
                        q = bootstrap_mean(bm["excess"], draws=P.BOOT_DRAWS, seed=bm["seed"])["p_one_sided"]
            if rows or h in tried:
                enter(zero, h, p)
                if not (c.get("spec") or {}).get("kind") == "options_plan":  # nothing compares an options plan with a benchmark
                    enter(bench, h, q)
            if reg is registry:
                out[c["candidate"]] = {"family": c["family"], "p": p, "p_benchmark": q, "evaluation": rows[0]["id"] if rows else None, "spec_hash": h,
                                       **({"evaluations": len(rows)} if len(rows) > 1 else {})}
        for h in tried - put_forward:  # a validation without a candidate line was a look too
            enter(zero, h, None)
    return out, zero, bench


def _validation_bh(registry) -> dict[str, dict]:
    """Across families, teams and the older records this one follows: Benjamini-Hochberg over the validation p-values of every candidate whose validation
    was looked at (one-sided, session-clustered bootstrap of its FIRST validation evaluation with figures: a later one is a rerun, and a validation cannot
    be run again until it passes). A validation that failed, was interrupted, or has fewer than MIN_TRADES_FOR_P trades was a look all the same: it is listed
    with p None and enters with 1. A candidate not taken to validation does not enter. The same configuration put forward by two teams (same spec hash) is
    one hypothesis: it enters once, with the largest of their p-values, and both get its adjusted p. `p_benchmark_bh`: the same for the p against the benchmark."""
    figures, zero, bench = _memo(registry, ("validation_ps",), lambda: _validation_ps(registry))
    out = {k: dict(v) for k, v in figures.items()}
    adj = {k: dict(zip(box, benjamini_hochberg(list(box.values())))) for k, box in (("p_bh", zero), ("p_benchmark_bh", bench))}
    for v in out.values():
        v["p_bh"] = adj["p_bh"].get(v["spec_hash"]) if v["p"] is not None else None
        v["p_benchmark_bh"] = adj["p_benchmark_bh"].get(v["spec_hash"]) if v["p_benchmark"] is not None else None
        v["candidates_in_adjustment"] = len(zero)
    return out


def benchmark_bh(registry, shash: str, p: float | None) -> float | None:
    """The Benjamini-Hochberg-adjusted p of a comparison with another benchmark than the stored one (a matched control), in the place of the strategy's own."""
    if p is None:
        return None
    _, _, bench = _memo(registry, ("validation_ps",), lambda: _validation_ps(registry))
    box = {**bench, shash: float(p)}
    return dict(zip(box, benjamini_hochberg(list(box.values()))))[shash]
